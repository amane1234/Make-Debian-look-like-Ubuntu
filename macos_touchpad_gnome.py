#!/usr/bin/env python3
"""macOS 기본 트랙패드 가속 곡선과 스크롤·제스처 배율을 GNOME 51+ 터치패드에 적용합니다.

포인터 가속 (gsettings, 바로 반영):
  터치패드 해상도(1mm당 단위 수)를 커널에서 읽어 step = 0.011 x 해상도 를 계산하고
  custom-accel-config 와 accel-profile 'custom' 을 설정합니다.

스크롤·제스처 배율 (선택, gnome-shell 에 작은 라이브러리를 로드):
  GNOME 51 의 mutter 에는 터치패드 스크롤 속도 설정이 없어서, 사용자 계정의
  gnome-shell 에만 LD_PRELOAD 로 라이브러리를 넣어 libinput 값을 조절합니다.
  가로·세로 스크롤, 세 손가락 이상 쓸기(swipe), 핀치 확대·축소, 핀치 회전을 따로 정할 수 있습니다.
  모든 배율은 GNOME 기본 상태(가속 곡선을 바꾸기 전)를 1.0 으로 한 값입니다.
  처음 설치한 뒤에는 다시 로그인해야 하고, 그다음부터 배율 변경은 1초 안에 반영됩니다.

사용법 (sudo 없이 일반 사용자로 실행하세요. 장치를 읽을 때만 sudo 암호를 묻습니다):
  ./macos_touchpad_gnome.py                       # 하나씩 물어보며 설정 (대화형)
  ./macos_touchpad_gnome.py -y                    # 묻지 않고 가속 곡선만 적용
  ./macos_touchpad_gnome.py --scroll 0.5          # + 스크롤을 GNOME 기본의 절반 속도로
  ./macos_touchpad_gnome.py --scroll-y 0.6 --scroll-x 1.2 --pinch-zoom 1.5
  ./macos_touchpad_gnome.py --gestures            # + 스크롤·제스처를 GNOME 기본 속도로 유지
  ./macos_touchpad_gnome.py --no-accel --scroll 0.7   # 가속 곡선은 그대로, 스크롤만
  ./macos_touchpad_gnome.py --status              # 현재 상태
  ./macos_touchpad_gnome.py --dry-run             # 값만 보고 적용하지 않음
  ./macos_touchpad_gnome.py --reset               # 모두 되돌림
  ./macos_touchpad_gnome.py --device /dev/input/event7   # 터치패드 직접 지정
  ./macos_touchpad_gnome.py --width-mm 105        # 해상도가 0으로 나올 때: 터치패드 가로 길이(mm)

로그인이 안 되면: Ctrl+Alt+F3 으로 TTY 에 로그인해
  rm ~/.config/systemd/user/org.gnome.Shell@*.service.d/macos-touchpad-gnome.conf

곡선 값: omarchy-mac 프로젝트가 macOS 27의 기본 트랙패드 곡선(이동 속도 0.6875)을
libinput 64개 점으로 맞춘 값. 점은 손가락 속도 11mm/s 간격이라 step만 해상도에 맞추면 됩니다.
(출처: https://github.com/omacom/omarchy-mac default/hypr/input.lua,
 MIT License, Copyright (c) David Heinemeier Hansson)
"""

import argparse
import fcntl
import glob
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile

SCHEMA = "org.gnome.desktop.peripherals.touchpad"
MM_PER_MS_PER_POINT = 0.011  # 11 mm/s 간격

# libinput 의 adaptive 프로파일은 터치패드 스크롤과 '가속 없는' 이동값을
# 0.9 x 0.2968 x 1000 / (해상도 x 25.4) 배로 바꿉니다 (filter-touchpad.c).
# custom 프로파일은 이 값을 1 로 둡니다 (mutter 는 이동 곡선만 넘기므로 나머지는 항등 함수).
# 그래서 custom 일 때 GNOME 기본과 같은 속도를 내려면 ADAPTIVE_UNITS_PER_MM / 해상도 를 곱합니다.
ADAPTIVE_UNITS_PER_MM = 0.9 * 0.2968 * 1000 / 25.4  # = 10.5165

MACOS_TRACKPAD_POINTS = [
    0.0, 0.04425, 0.10053, 0.19062, 0.28687, 0.39515, 0.51815, 0.65609,
    0.80915, 0.97743, 1.161, 1.3598, 1.574, 1.8035, 2.0482, 2.3082,
    2.5833, 2.8736, 3.179, 3.4993, 3.8344, 4.1838, 4.547, 4.9234,
    5.3124, 5.7132, 6.1251, 6.5475, 6.9798, 7.4211, 7.8708, 8.3283,
    8.7928, 9.2636, 9.7401, 10.222, 10.707, 11.197, 11.689, 12.183,
    12.679, 13.176, 13.673, 14.169, 14.664, 15.157, 15.648, 16.135,
    16.618, 17.096, 17.569, 18.036, 18.495, 18.948, 19.392, 19.827,
    20.252, 20.668, 21.072, 21.464, 21.844, 22.211, 22.564, 22.903,
]

HOME = os.path.expanduser("~")
CONFIG_HOME = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
if not CONFIG_HOME.startswith("/"):
    CONFIG_HOME = os.path.join(HOME, ".config")
LIB_DIR = os.path.join(HOME, ".local", "lib", "macos-touchpad-gnome")
LIB_PATH = os.path.join(LIB_DIR, "libmacos-touchpad-gestures.so")
CONF_DIR = os.path.join(CONFIG_HOME, "macos-touchpad-gnome")
CONF_PATH = os.path.join(CONF_DIR, "gestures.conf")


def detect_shell_unit():
    """실행 중인 gnome-shell 이 속한 systemd 사용자 유닛 이름을 찾습니다.
    (org.gnome.Shell@wayland.service 또는 org.gnome.Shell@user.service 등 배포판마다 다릅니다)"""
    uid = os.getuid()
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        pids = []
    for pid in pids:
        try:
            if os.stat(f"/proc/{pid}").st_uid != uid:
                continue
            if open(f"/proc/{pid}/comm").read().strip() != "gnome-shell":
                continue
            unit = open(f"/proc/{pid}/cgroup").read().strip().rsplit("/", 1)[-1]
        except OSError:
            continue
        if unit.startswith("org.gnome.Shell@") and unit.endswith(".service"):
            return unit
    return "org.gnome.Shell@wayland.service"


SHELL_UNIT = detect_shell_unit()
DROPIN_DIR = os.path.join(CONFIG_HOME, "systemd", "user", SHELL_UNIT + ".d")
DROPIN_PATH = os.path.join(DROPIN_DIR, "macos-touchpad-gnome.conf")
# three_finger_drag_gnome.py 의 라이브러리. LD_PRELOAD 는 한 파일에 같이 적어야 둘 다 로드됩니다.
TFD_LIB = os.path.join(HOME, ".local", "lib", "three-finger-drag-gnome", "libthree-finger-drag.so")
WSF_ENV = os.path.join(CONFIG_HOME, "environment.d", "wayland-scroll-factor.conf")

USER_KEYS = ("scroll_x", "scroll_y", "swipe", "pinch_zoom", "pinch_rotate")
RANGES = {"scroll_x": (0.05, 20), "scroll_y": (0.05, 20), "swipe": (0.05, 20),
          "pinch_zoom": (0.1, 5), "pinch_rotate": (0.05, 20)}

# gnome-shell 에 로드되는 라이브러리 소스. 스크립트가 cc 로 빌드합니다.
SHIM_SOURCE = r'''/*
 * macos-touchpad-gnome gesture shim
 *
 * Loaded into gnome-shell only (LD_PRELOAD from a systemd user drop-in for
 * org.gnome.Shell@wayland.service). It wraps the libinput getters that mutter
 * calls and scales touchpad values:
 *   two-finger scroll   libinput_event_pointer_get_scroll_value  (SCROLL_FINGER)
 *   swipe               libinput_event_gesture_get_d{x,y}[_unaccelerated] (SWIPE_UPDATE)
 *   pinch zoom          libinput_event_gesture_get_scale  (PINCH_UPDATE, scale^k)
 *   pinch rotate        libinput_event_gesture_get_angle_delta (PINCH_UPDATE)
 * Factors come from $XDG_CONFIG_HOME/macos-touchpad-gnome/gestures.conf
 * (key=value) and are re-read within a second after the file changes.
 * In any other process it does nothing. It removes itself from LD_PRELOAD so
 * programs started by gnome-shell do not inherit it.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <locale.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>

struct libinput_event;
struct libinput_event_pointer;
struct libinput_event_gesture;

/* enum values from libinput.h (stable ABI) */
#define EV_POINTER_SCROLL_FINGER 405
#define EV_GESTURE_SWIPE_UPDATE 801
#define EV_GESTURE_PINCH_UPDATE 804
#define AXIS_SCROLL_HORIZONTAL 1

static int active;
static char conf_path[4096];
static double scroll_x = 1, scroll_y = 1, swipe = 1, swipe_unaccel = 1,
              pinch_zoom = 1, pinch_rotate = 1;
static struct timespec conf_mtime;
static int conf_exists = -1;
static locale_t c_locale;
static double last_check = -10;

static double clampf(double v, double lo, double hi)
{
	if (isnan(v))
		return 1.0;
	return v < lo ? lo : v > hi ? hi : v;
}

/* gnome-shell calls setlocale(LC_ALL, ""), so plain strtod/sscanf would reject
 * "0.5" in locales that use a decimal comma. Always parse with the C locale. */
static double parse_double(const char *s, char **end)
{
	return c_locale ? strtod_l(s, end, c_locale) : strtod(s, end);
}

static void load_config(void)
{
	double sx = 1, sy = 1, sw = 1, swu = 1, pz = 1, pr = 1;
	FILE *fp = fopen(conf_path, "re");
	if (fp) {
		char line[256];
		while (fgets(line, sizeof line, fp)) {
			char key[64], *end;
			int n = 0;
			double v;
			if (line[0] == '#' || sscanf(line, " %63[a-z_] =%n", key, &n) < 1 || n == 0)
				continue;
			v = parse_double(line + n, &end);
			if (end == line + n)
				continue;
			if (!strcmp(key, "pinch_zoom")) {
				pz = clampf(v, 0.1, 5.0);
				continue;
			}
			/* user range 0.05~20 times the custom-accel compensation can leave 0.05~20 */
			v = clampf(v, 0.001, 1000.0);
			if (!strcmp(key, "scroll_x")) sx = v;
			else if (!strcmp(key, "scroll_y")) sy = v;
			else if (!strcmp(key, "swipe")) sw = v;
			else if (!strcmp(key, "swipe_unaccel")) swu = v;
			else if (!strcmp(key, "pinch_rotate")) pr = v;
		}
		fclose(fp);
	}
	scroll_x = sx; scroll_y = sy; swipe = sw; swipe_unaccel = swu;
	pinch_zoom = pz; pinch_rotate = pr;
}

static void maybe_reload(void)
{
	struct timespec now;
	struct stat st;
	double t;
	int exists;

	clock_gettime(CLOCK_MONOTONIC_COARSE, &now);
	t = now.tv_sec + now.tv_nsec / 1e9;
	if (t - last_check < 1.0)
		return;
	last_check = t;

	exists = stat(conf_path, &st) == 0;
	if (exists == conf_exists && (!exists ||
	    (st.st_mtim.tv_sec == conf_mtime.tv_sec &&
	     st.st_mtim.tv_nsec == conf_mtime.tv_nsec)))
		return;
	conf_exists = exists;
	if (exists)
		conf_mtime = st.st_mtim;
	load_config();
}

/* Remove this library from LD_PRELOAD so children do not inherit it. */
static void strip_preload(const char *self)
{
	const char *env = getenv("LD_PRELOAD");
	const char *base = strrchr(self, '/');
	char *copy, *tok, *save, *out;
	size_t len;

	if (!env)
		return;
	base = base ? base + 1 : self;
	len = strlen(env);
	copy = strdup(env);
	out = calloc(len + 1, 1);
	if (!copy || !out) {
		free(copy);
		free(out);
		return;
	}
	for (tok = strtok_r(copy, " :", &save); tok; tok = strtok_r(NULL, " :", &save)) {
		const char *tb = strrchr(tok, '/');
		tb = tb ? tb + 1 : tok;
		if (!strcmp(tok, self) || !strcmp(tb, base))
			continue;
		if (*out)
			strcat(out, " ");
		strcat(out, tok);
	}
	if (*out)
		setenv("LD_PRELOAD", out, 1);
	else
		unsetenv("LD_PRELOAD");
	free(copy);
	free(out);
}

__attribute__((constructor)) static void shim_init(void)
{
	Dl_info info;
	const char *cfg, *home;

	if (dladdr((void *)shim_init, &info) && info.dli_fname)
		strip_preload(info.dli_fname);

	c_locale = newlocale(LC_NUMERIC_MASK, "C", (locale_t)0);

	active = program_invocation_short_name &&
		 strcmp(program_invocation_short_name, "gnome-shell") == 0;
	if (!active)
		return;

	cfg = getenv("XDG_CONFIG_HOME");
	home = getenv("HOME");
	if (cfg && *cfg == '/')
		snprintf(conf_path, sizeof conf_path, "%s/macos-touchpad-gnome/gestures.conf", cfg);
	else if (home)
		snprintf(conf_path, sizeof conf_path, "%s/.config/macos-touchpad-gnome/gestures.conf", home);
	else
		active = 0;
}

/* ---- helpers resolved from libinput itself ---- */

static int pointer_type(struct libinput_event_pointer *e)
{
	static struct libinput_event *(*base)(struct libinput_event_pointer *);
	static int (*type)(struct libinput_event *);
	if (!base) base = dlsym(RTLD_DEFAULT, "libinput_event_pointer_get_base_event");
	if (!type) type = dlsym(RTLD_DEFAULT, "libinput_event_get_type");
	return base && type ? type(base(e)) : -1;
}

static int gesture_type(struct libinput_event_gesture *e)
{
	static struct libinput_event *(*base)(struct libinput_event_gesture *);
	static int (*type)(struct libinput_event *);
	if (!base) base = dlsym(RTLD_DEFAULT, "libinput_event_gesture_get_base_event");
	if (!type) type = dlsym(RTLD_DEFAULT, "libinput_event_get_type");
	return base && type ? type(base(e)) : -1;
}

#define REAL(ret, name, ...)                                   \
	static ret (*real)(__VA_ARGS__);                      \
	if (!real) real = dlsym(RTLD_NEXT, #name);            \
	if (!real) return 0

/* ---- wrapped libinput functions ---- */

double libinput_event_pointer_get_scroll_value(struct libinput_event_pointer *e, int axis)
{
	REAL(double, libinput_event_pointer_get_scroll_value, struct libinput_event_pointer *, int);
	double v = real(e, axis);
	if (!active || v == 0.0 || pointer_type(e) != EV_POINTER_SCROLL_FINGER)
		return v;
	maybe_reload();
	return v * (axis == AXIS_SCROLL_HORIZONTAL ? scroll_x : scroll_y);
}

static double swipe_value(struct libinput_event_gesture *e, double v, int unaccel)
{
	if (!active || v == 0.0 || gesture_type(e) != EV_GESTURE_SWIPE_UPDATE)
		return v;
	maybe_reload();
	return v * (unaccel ? swipe_unaccel : swipe);
}

double libinput_event_gesture_get_dx(struct libinput_event_gesture *e)
{
	REAL(double, libinput_event_gesture_get_dx, struct libinput_event_gesture *);
	return swipe_value(e, real(e), 0);
}

double libinput_event_gesture_get_dy(struct libinput_event_gesture *e)
{
	REAL(double, libinput_event_gesture_get_dy, struct libinput_event_gesture *);
	return swipe_value(e, real(e), 0);
}

double libinput_event_gesture_get_dx_unaccelerated(struct libinput_event_gesture *e)
{
	REAL(double, libinput_event_gesture_get_dx_unaccelerated, struct libinput_event_gesture *);
	return swipe_value(e, real(e), 1);
}

double libinput_event_gesture_get_dy_unaccelerated(struct libinput_event_gesture *e)
{
	REAL(double, libinput_event_gesture_get_dy_unaccelerated, struct libinput_event_gesture *);
	return swipe_value(e, real(e), 1);
}

double libinput_event_gesture_get_scale(struct libinput_event_gesture *e)
{
	REAL(double, libinput_event_gesture_get_scale, struct libinput_event_gesture *);
	double s = real(e);
	if (!active || s <= 0.0 || gesture_type(e) != EV_GESTURE_PINCH_UPDATE)
		return s;
	maybe_reload();
	return pinch_zoom == 1.0 ? s : pow(s, pinch_zoom);
}

double libinput_event_gesture_get_angle_delta(struct libinput_event_gesture *e)
{
	REAL(double, libinput_event_gesture_get_angle_delta, struct libinput_event_gesture *);
	double a = real(e);
	if (!active || a == 0.0 || gesture_type(e) != EV_GESTURE_PINCH_UPDATE)
		return a;
	maybe_reload();
	return a * pinch_rotate;
}
'''

ABS_X, ABS_Y = 0x00, 0x01
ABS_MT_POSITION_X, ABS_MT_POSITION_Y = 0x35, 0x36
ABSINFO = struct.Struct("6i")  # value, minimum, maximum, fuzz, flat, resolution


def eviocgabs(axis):
    # _IOR('E', 0x40 + axis, struct input_absinfo)
    return (2 << 30) | (ABSINFO.size << 16) | (ord("E") << 8) | (0x40 + axis)


def eviocgbit_abs(length):
    # _IOC(_IOC_READ, 'E', 0x20 + EV_ABS, length)
    return (2 << 30) | (length << 16) | (ord("E") << 8) | (0x20 + 0x03)


# ---------- 장치 읽기 (root 권한 필요할 수 있음) ----------

def probe(path):
    """터치패드의 X/Y 축 정보를 dict로 돌려줍니다. libinput처럼 MT 축이 있으면 그것을 씁니다."""
    with open(path, "rb", buffering=0) as f:
        bits = bytearray(8)
        fcntl.ioctl(f, eviocgbit_abs(len(bits)), bits)
        has = lambda axis: bool(bits[axis // 8] & (1 << (axis % 8)))
        x_axis = ABS_MT_POSITION_X if has(ABS_MT_POSITION_X) else ABS_X
        y_axis = ABS_MT_POSITION_Y if has(ABS_MT_POSITION_Y) else ABS_Y
        out = {}
        for key, axis in (("x", x_axis), ("y", y_axis)):
            buf = bytearray(ABSINFO.size)
            fcntl.ioctl(f, eviocgabs(axis), buf)
            _, lo, hi, _, _, res = ABSINFO.unpack(buf)
            out[key] = {"min": lo, "max": hi, "res": res}
        out["mt"] = x_axis == ABS_MT_POSITION_X
        return out


def probe_with_sudo(path):
    if os.access(path, os.R_OK):
        return probe(path)
    print(f"{path} 를 읽으려면 권한이 필요해 sudo로 읽습니다.")
    r = subprocess.run(["sudo", sys.executable, "-I", os.path.abspath(__file__),
                        "--probe", path], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("장치 정보를 읽지 못했습니다:\n" + r.stderr.strip())
    return json.loads(r.stdout)


# ---------- 터치패드 찾기 ----------

def find_touchpads():
    if not shutil.which("udevadm"):
        sys.exit("udevadm 을 찾지 못했습니다. --device 로 터치패드를 직접 지정하세요.")
    pads = []
    for dev in sorted(glob.glob("/dev/input/event*"),
                      key=lambda p: int(p.rsplit("event", 1)[1])):
        r = subprocess.run(["udevadm", "info", "-q", "property", "-n", dev],
                           capture_output=True, text=True)
        if "ID_INPUT_TOUCHPAD=1" in r.stdout.splitlines():
            name_file = f"/sys/class/input/{os.path.basename(dev)}/device/name"
            try:
                name = open(name_file).read().strip()
            except OSError:
                name = "?"
            pads.append((dev, name))
    return pads


def touchpad_resolution(a):
    """(장치 경로, 이름, X축 정보, 해상도) 를 돌려줍니다."""
    if a.device:
        device, name = a.device, "(직접 지정)"
    else:
        pads = find_touchpads()
        if not pads:
            sys.exit("터치패드를 찾지 못했습니다. --device 로 직접 지정하세요.")
        if len(pads) > 1:
            print("터치패드가 여러 개입니다. 첫 번째를 씁니다 (다르면 --device 로 지정):")
            for d, n in pads:
                print(f"  {d}  {n}")
        device, name = pads[0]

    info = probe_with_sudo(device)
    x = info["x"]
    res = x["res"]
    print(f"터치패드: {name} ({device})")
    print(f"X축: 범위 {x['min']}~{x['max']}, 해상도 {res} 단위/mm"
          f"{' (멀티터치 축)' if info['mt'] else ''}")

    if res <= 1:
        if not a.width_mm:
            sys.exit("커널이 해상도를 보고하지 않습니다(0 또는 1). 터치패드 가로 길이를 자로 재서\n"
                     "  --width-mm <길이>  로 다시 실행하세요.")
        res = (x["max"] - x["min"]) / a.width_mm
        print(f"가로 {a.width_mm}mm 기준으로 계산한 해상도: {res:.2f} 단위/mm")
    elif a.width_mm:
        print("참고: 커널이 해상도를 보고하므로 --width-mm 는 무시합니다.")
    print(f"계산된 가로 길이: 약 {(x['max'] - x['min']) / res:.0f}mm "
          "(실제와 크게 다르면 해상도 값이 틀린 것)")
    return res


# ---------- GNOME 설정 ----------

def gsettings(*args, check=True):
    return subprocess.run(["gsettings", *args], check=check,
                          capture_output=True, text=True)


def gvariant(step):
    pts = ", ".join(f"{p:g}" if p else "0.0" for p in MACOS_TRACKPAD_POINTS)
    return f"{{'pointer-step': <{step:.4f}>, 'pointer-speeds': <@ad [{pts}]>}}"


def check_gnome():
    if not shutil.which("gsettings"):
        sys.exit("gsettings 가 없습니다 (libglib2.0-bin 패키지).")
    keys = gsettings("list-keys", SCHEMA, check=False).stdout.split()
    if "custom-accel-config" not in keys:
        sys.exit("이 GNOME에는 custom-accel-config 키가 없습니다 (GNOME 51 이상 필요).")


# ---------- 스크롤·제스처 라이브러리 ----------

def read_gesture_config():
    """저장된 사용자 배율 dict 를 돌려줍니다. 없으면 None."""
    try:
        lines = open(CONF_PATH).read().splitlines()
    except OSError:
        return None
    for line in lines:
        if line.startswith("# user "):
            vals = dict(kv.split("=", 1) for kv in line[7:].split() if "=" in kv)
            try:
                return {k: float(vals[k]) for k in USER_KEYS}
            except (KeyError, ValueError):
                return None
    return None


def effective_factors(user, comp):
    return {
        "scroll_x": user["scroll_x"] * comp,
        "scroll_y": user["scroll_y"] * comp,
        "swipe": user["swipe"],                 # 가속된 값: 이동 곡선을 이미 따름
        "swipe_unaccel": user["swipe"] * comp,  # GNOME 작업 공간·개요 제스처가 쓰는 값
        "pinch_zoom": user["pinch_zoom"],       # 핀치 배율·회전은 가속 프로파일과 무관
        "pinch_rotate": user["pinch_rotate"],
    }


def atomic_write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_gesture_config(user, eff, res, comp):
    text = ("# macos_touchpad_gnome.py 가 만든 파일입니다. 아래 key=value 값은 바꾸면 1초 안에 반영됩니다.\n"
            "# (스크립트를 다시 실행하면 '# user' 줄의 값으로 다시 계산해 덮어씁니다)\n"
            "# user " + " ".join(f"{k}={user[k]:g}" for k in USER_KEYS) + "\n"
            f"# resolution={res:g} compensation={comp:.4f}\n"
            + "".join(f"{k}={v:.6g}\n" for k, v in eff.items()))
    atomic_write(CONF_PATH, text)


def build_shim():
    cc = shutil.which("cc") or shutil.which("gcc")
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "shim.c")
        out = os.path.join(tmp, "shim.so")
        with open(src, "w") as f:
            f.write(SHIM_SOURCE)
        r = subprocess.run([cc, "-O2", "-Wall", "-shared", "-fPIC", "-o", out, src,
                            "-ldl", "-lm"], capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit("라이브러리를 빌드하지 못했습니다:\n" + r.stderr.strip())
        os.makedirs(LIB_DIR, exist_ok=True)
        tmp_dst = LIB_PATH + ".new"
        shutil.copyfile(out, tmp_dst)
        os.chmod(tmp_dst, 0o755)
        os.replace(tmp_dst, LIB_PATH)  # gnome-shell 이 쓰던 파일은 그대로 남아 안전


def install_dropin():
    text = ("# macos_touchpad_gnome.py: 터치패드 스크롤·제스처 배율 라이브러리를 gnome-shell 에만 로드합니다.\n"
            "# 로그인이 안 되면 TTY(Ctrl+Alt+F3)에서 이 파일을 지우세요.\n"
            "[Service]\n"
            f'Environment="LD_PRELOAD={" ".join([LIB_PATH] + ([TFD_LIB] if os.path.exists(TFD_LIB) else []))}"\n')
    atomic_write(DROPIN_PATH, text)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)


def shell_has_shim():
    """실행 중인 gnome-shell 에 라이브러리가 로드됐으면 True, 아니면 False, 알 수 없으면 None."""
    uid = os.getuid()
    found = None
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            if os.stat(f"/proc/{pid}").st_uid != uid:
                continue
            if open(f"/proc/{pid}/comm").read().strip() != "gnome-shell":
                continue
            maps = open(f"/proc/{pid}/maps").read()
        except OSError:
            continue
        if "libmacos-touchpad-gestures.so" in maps:
            return True
        found = False
    return found


def systemd_unit_ok():
    if not shutil.which("systemctl"):
        return False
    r = subprocess.run(["systemctl", "--user", "cat", SHELL_UNIT],
                       capture_output=True, text=True)
    return r.returncode == 0


# ---------- 명령 ----------

def cmd_reset():
    gsettings("reset", SCHEMA, "custom-accel-config")
    gsettings("reset", SCHEMA, "accel-profile")
    print("터치패드 포인터 가속을 GNOME 기본으로 되돌렸습니다.")
    removed = False
    for path in (DROPIN_PATH, CONF_PATH):
        if os.path.exists(path):
            os.remove(path)
            removed = True
    if os.path.exists(TFD_LIB):  # 세 손가락 드래그 라이브러리는 계속 로드되게 드롭인을 다시 만듦
        atomic_write(DROPIN_PATH, "[Service]\n" f'Environment="LD_PRELOAD={TFD_LIB}"\n')
    for d in (DROPIN_DIR, CONF_DIR):
        try:
            os.rmdir(d)
        except OSError:
            pass
    if os.path.isdir(LIB_DIR):
        shutil.rmtree(LIB_DIR)
        removed = True
    if removed:
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
        print("스크롤·제스처 배율을 지웠습니다. 배율은 지금부터 1.0 으로 동작하고, "
              "라이브러리는 다음 로그인부터 로드되지 않습니다.")


def cmd_status():
    prof = gsettings("get", SCHEMA, "accel-profile", check=False).stdout.strip()
    cfg = gsettings("get", SCHEMA, "custom-accel-config", check=False).stdout.strip()
    try:
        step = f'{float(cfg.split("<", 1)[1].split(">", 1)[0]):.4f}'
    except (IndexError, ValueError):
        step = "-"
    print(f"포인터 가속: accel-profile {prof}, step {step}")
    user = read_gesture_config()
    if user is None:
        print("스크롤·제스처 배율: 설치 안 됨")
        return
    print_factors("스크롤·제스처 배율 (GNOME 기본 = 1.0):", user)
    print(f"  설정 파일: {CONF_PATH}")
    print(f"  드롭인: {'있음' if os.path.exists(DROPIN_PATH) else '없음'}, "
          f"라이브러리: {'있음' if os.path.exists(LIB_PATH) else '없음'}")
    loaded = shell_has_shim()
    print("  gnome-shell 로드: " + {True: "됨", False: "안 됨 (다시 로그인하면 로드됩니다)",
                                    None: "확인 못 함 (실행 중인 gnome-shell 을 찾지 못함)"}[loaded])


def gesture_prechecks():
    if os.environ.get("XDG_SESSION_TYPE", "wayland") != "wayland":
        sys.exit("스크롤·제스처 배율은 Wayland 세션에서만 쓸 수 있습니다.")
    if not systemd_unit_ok():
        sys.exit(f"{SHELL_UNIT} 를 찾지 못했습니다. 이 환경에서는 스크롤·제스처 배율을 쓸 수 없습니다.")
    if not (shutil.which("cc") or shutil.which("gcc")):
        sys.exit("라이브러리를 빌드할 C 컴파일러가 없습니다: sudo apt install gcc")
    if os.path.exists(WSF_ENV):
        print("주의: Wayland Scroll Factor 가 켜져 있습니다. 둘 다 쓰면 배율이 겹치니 하나만 쓰세요.")


# ---------- 대화형 입력 ----------

ORDER = ("scroll_y", "scroll_x", "swipe", "pinch_zoom", "pinch_rotate")
LABELS = {"scroll_y": "세로 스크롤", "scroll_x": "가로 스크롤", "swipe": "세 손가락 쓸기",
          "pinch_zoom": "핀치 확대·축소", "pinch_rotate": "핀치 회전"}


def ask(prompt):
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        sys.exit("취소했습니다.")


def ask_yes_no(question, default):
    hint = "[Y/n]" if default else "[y/N]"
    while True:
        answer = ask(f"{question} {hint} ").lower()
        if not answer:
            return default
        if answer in ("y", "yes", "ㅛ", "예", "네"):
            return True
        if answer in ("n", "no", "ㅜ", "아니오", "아니요"):
            return False
        print("  y 또는 n 으로 답해 주세요.")


def ask_factor(key, current):
    lo, hi = RANGES[key]
    while True:
        answer = ask(f"  {LABELS[key]} [{lo:g}~{hi:g}, 지금 {current:g}]: ")
        if not answer:
            return current
        try:
            value = float(answer)
        except ValueError:
            print("  숫자를 입력해 주세요.")
            continue
        if lo <= value <= hi:
            return value
        print(f"  {lo:g}~{hi:g} 사이로 입력해 주세요.")


def print_factors(title, user):
    print(title)
    for k in ORDER:
        print(f"  {LABELS[k]}: {user[k]:g}")


def interactive_choices(saved, current_profile):
    """(포인터 가속을 바꿀지, 스크롤·제스처 배율을 쓸지, 사용자 배율) 을 물어서 돌려줍니다."""
    print()
    already = current_profile == "'custom'"
    accel = ask_yes_no("포인터 가속을 macOS 트랙패드 곡선으로 "
                       + ("다시 적용할까요?" if already else "바꿀까요?"), True)

    user = {k: (saved or {}).get(k, 1.0) for k in USER_KEYS}
    if saved is not None:
        print()
        print_factors("지금 스크롤·제스처 배율 (GNOME 기본 = 1.0):", user)
        if not ask_yes_no("스크롤·제스처 속도를 바꿀까요?", False):
            return accel, True, user
    else:
        print("\n스크롤·제스처 속도 조절은 gnome-shell 에 작은 라이브러리를 로드합니다"
              " (사용자 계정에만, 처음 한 번은 다시 로그인 필요).")
        if not ask_yes_no("스크롤·제스처 속도를 조절할까요?", True):
            return accel, False, user

    print("\n배율을 입력하세요. 1.0 = GNOME 기본 속도, 작으면 느리고 크면 빠릅니다.")
    print("Enter = 지금 값 유지 (처음이면 1.0, 속도가 바뀌지 않음). 예: 스크롤을 느리게 하려면 0.5")
    print("(스크롤은 두 손가락, 세 손가락 쓸기는 작업 공간 전환·개요 제스처)")
    for key in ORDER:
        user[key] = ask_factor(key, user[key])
    return accel, True, user


def positive(v):
    try:
        f = float(v)
    except ValueError:
        raise argparse.ArgumentTypeError(f"숫자가 아닙니다: {v}")
    if f <= 0:
        raise argparse.ArgumentTypeError("0보다 커야 합니다")
    return f


def main():
    ap = argparse.ArgumentParser(
        description="macOS 트랙패드 가속과 스크롤·제스처 배율을 GNOME 51+ 터치패드에 적용")
    ap.add_argument("-y", "--yes", action="store_true", help="묻지 않고 적용")
    ap.add_argument("--dry-run", action="store_true", help="값만 출력")
    ap.add_argument("--reset", action="store_true", help="가속 곡선과 스크롤·제스처 배율을 모두 되돌림")
    ap.add_argument("--status", action="store_true", help="현재 상태 표시")
    ap.add_argument("--device", help="터치패드 장치 경로 (예: /dev/input/event7)")
    ap.add_argument("--width-mm", type=positive, help="해상도가 0일 때 쓸 터치패드 가로 길이(mm)")
    ap.add_argument("--no-accel", action="store_true", help="포인터 가속 곡선은 건드리지 않음")
    ap.add_argument("-i", "--interactive", action="store_true",
                    help="값을 하나씩 물어보며 설정 (옵션 없이 실행하면 기본으로 이 모드)")
    g = ap.add_argument_group("스크롤·제스처 배율 (GNOME 기본 = 1.0, 하나라도 주면 라이브러리 설치)")
    g.add_argument("--gestures", action="store_true", help="배율을 모두 1.0 으로 설치 (GNOME 기본 속도 유지)")
    g.add_argument("--scroll", type=positive, help="두 손가락 스크롤 (가로·세로 모두)")
    g.add_argument("--scroll-x", type=positive, help="가로 스크롤")
    g.add_argument("--scroll-y", type=positive, help="세로 스크롤")
    g.add_argument("--swipe", type=positive, help="세 손가락 이상 쓸기 (작업 공간 전환·개요)")
    g.add_argument("--pinch-zoom", type=positive, help="핀치 확대·축소 민감도")
    g.add_argument("--pinch-rotate", type=positive, help="핀치 회전 민감도")
    ap.add_argument("--probe", help=argparse.SUPPRESS)
    a = ap.parse_args()

    if a.probe:  # sudo로 다시 실행된 경우: 장치 정보만 출력
        print(json.dumps(probe(a.probe)))
        return

    if os.geteuid() == 0:
        sys.exit("sudo 없이 일반 사용자로 실행하세요. (root로 실행하면 root의 GNOME 설정이 바뀝니다)")

    check_gnome()
    if a.reset:
        cmd_reset()
        return
    if a.status:
        cmd_status()
        return

    # 사용자 배율: 옵션 > 저장된 값 > 1.0
    saved = read_gesture_config()
    flags = {"scroll_x": a.scroll_x if a.scroll_x is not None else a.scroll,
             "scroll_y": a.scroll_y if a.scroll_y is not None else a.scroll,
             "swipe": a.swipe, "pinch_zoom": a.pinch_zoom, "pinch_rotate": a.pinch_rotate}
    any_option = a.gestures or a.no_accel or any(v is not None for v in flags.values())
    interactive = a.interactive or (not any_option and not a.yes and not a.dry_run
                                    and sys.stdin.isatty())
    current_profile = gsettings("get", SCHEMA, "accel-profile", check=False).stdout.strip()

    if interactive:
        res = touchpad_resolution(a)
        accel, want_gestures, user = interactive_choices(saved, current_profile)
        a.no_accel = not accel
        if want_gestures:
            gesture_prechecks()
    else:
        want_gestures = a.gestures or saved is not None or any(v is not None for v in flags.values())
        user = {k: (flags[k] if flags[k] is not None else (saved or {}).get(k, 1.0)) for k in USER_KEYS}
        for k, (lo, hi) in RANGES.items():
            if not lo <= user[k] <= hi:
                sys.exit(f"{k} 값 {user[k]:g} 는 {lo}~{hi} 범위여야 합니다.")
        if want_gestures:
            gesture_prechecks()
        res = touchpad_resolution(a)

    if a.no_accel and not want_gestures:
        print("\n바꿀 것이 없습니다.")
        return

    step = MM_PER_MS_PER_POINT * res
    custom = (not a.no_accel) or current_profile == "'custom'"
    comp = ADAPTIVE_UNITS_PER_MM / res if custom else 1.0

    print()
    if a.no_accel:
        print(f"포인터 가속: 바꾸지 않음 (현재 {current_profile})")
    else:
        print(f"포인터 가속: macOS 곡선, step = 0.011 x {res:g} = {step:.4f}")
    if want_gestures:
        eff = effective_factors(user, comp)
        print_factors("스크롤·제스처 배율 (GNOME 기본 = 1.0):", user)
        if custom:
            print(f"  custom 가속 보정 {comp:.3f} 을 곱해 libinput 값에 적용합니다.")
    elif custom and abs(comp - 1) > 0.15:
        print(f"참고: custom 가속을 쓰면 두 손가락 스크롤과 세 손가락 쓸기가 GNOME 기본의 약 "
              f"{1 / comp:.1f}배 속도가 됩니다.\n      원래 속도를 유지하려면 스크롤·제스처 조절을 켜세요"
              " (--gestures).")

    value = gvariant(step)
    if a.dry_run:
        print("\n적용할 명령:")
        if not a.no_accel:
            print(f'gsettings set {SCHEMA} custom-accel-config "{value}"')
            print(f"gsettings set {SCHEMA} accel-profile 'custom'")
        if want_gestures:
            print(f"라이브러리 빌드: {LIB_PATH}")
            print(f"설정 파일: {CONF_PATH}")
            for k, v in eff.items():
                print(f"  {k}={v:.6g}")
            print(f"gnome-shell 드롭인: {DROPIN_PATH}")
        return

    if want_gestures and not os.path.exists(DROPIN_PATH):
        print("\n스크롤·제스처 배율은 gnome-shell 에 라이브러리를 로드합니다 (사용자 계정에만, 다시 로그인 후 적용).")
        print("로그인이 안 되면 TTY(Ctrl+Alt+F3)에서 아래 파일을 지우면 복구됩니다:")
        print(f"  {DROPIN_PATH}")
    if not a.yes:
        if not ask_yes_no("\n적용할까요?", False):
            print("취소했습니다.")
            return

    if not a.no_accel:
        gsettings("set", SCHEMA, "custom-accel-config", value)
        gsettings("set", SCHEMA, "accel-profile", "custom")
        print("포인터 가속을 적용했습니다.")

    if want_gestures:
        build_shim()
        write_gesture_config(user, eff, res, comp)
        install_dropin()
        if shell_has_shim():
            print("스크롤·제스처 배율을 적용했습니다 (바로 반영).")
        else:
            print("스크롤·제스처 배율을 설치했습니다. 로그아웃했다가 다시 로그인하면 적용됩니다.")
    print("되돌리려면: ./macos_touchpad_gnome.py --reset")


if __name__ == "__main__":
    main()
