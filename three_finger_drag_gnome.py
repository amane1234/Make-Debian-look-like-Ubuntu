#!/usr/bin/env python3
"""GNOME(Wayland)에서 터치패드 세 손가락 드래그를 켭니다.

libinput 1.28 이상에는 세 손가락 드래그(3fg drag)가 있지만 GNOME(mutter)은 이 설정을 켜 주지 않습니다.
이 스크립트는 gnome-shell 에만 작은 라이브러리를 LD_PRELOAD 로 로드해, 터치패드가 추가될 때
libinput_device_config_3fg_drag_set_enabled() 를 호출합니다.

제스처 충돌: 세 손가락 드래그를 켜면 libinput 은 세 손가락 움직임을 포인터 이동으로 보내므로
GNOME 의 세 손가락 쓸기(작업 공간 전환·개요)는 더 이상 오지 않습니다. 이 스크립트는 그 제스처를
네 손가락 쓸기로 옮겨 두는 것이 목적입니다(gnome-shell 은 세 손가락 이상 쓸기를 처리합니다).
  --mode 3   세 손가락 드래그 + 네 손가락 쓸기 (기본)
  --mode 4   네 손가락 드래그 + 세 손가락 쓸기 (GNOME 기본 제스처를 그대로 유지)

사용법:
  ./three_finger_drag_gnome.py            # 세 손가락 드래그 켜기 (확인을 물음)
  ./three_finger_drag_gnome.py --mode 4   # 네 손가락 드래그로 켜기
  ./three_finger_drag_gnome.py --status   # 현재 상태
  ./three_finger_drag_gnome.py --reset    # 끄고 모두 제거
"""

import argparse
import ctypes
import ctypes.util
import os
import shutil
import subprocess
import sys
import tempfile

HOME = os.path.expanduser("~")
CONFIG_HOME = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
if not CONFIG_HOME.startswith("/"):
    CONFIG_HOME = os.path.join(HOME, ".config")
LIB_DIR = os.path.join(HOME, ".local", "lib", "three-finger-drag-gnome")
LIB_NAME = "libthree-finger-drag.so"
LIB_PATH = os.path.join(LIB_DIR, LIB_NAME)
CONF_DIR = os.path.join(CONFIG_HOME, "three-finger-drag-gnome")
CONF_PATH = os.path.join(CONF_DIR, "drag.conf")


def detect_shell_unit():
    """실행 중인 gnome-shell 이 속한 systemd 사용자 유닛 이름을 찾습니다.
    (org.gnome.Shell@wayland.service 또는 org.gnome.Shell@user.service 등 배포판마다 다릅니다)
    macos_touchpad_gnome.py 와 같은 유닛을 가리켜야 같은 드롭인 파일을 공유합니다."""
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
# macos_touchpad_gnome.py 와 같은 파일을 씁니다. LD_PRELOAD 는 한 줄만 유효해서, 둘 다 있으면 한 파일에 같이 적어야 합니다.
DROPIN_PATH = os.path.join(DROPIN_DIR, "macos-touchpad-gnome.conf")
OTHER_LIB = os.path.join(HOME, ".local", "lib", "macos-touchpad-gnome", "libmacos-touchpad-gestures.so")

SHIM_SOURCE = r'''/*
 * three-finger-drag-gnome shim
 * Loaded only into gnome-shell. When libinput reports a new device it enables
 * libinput's 3-finger drag (3 or 4 fingers, from drag.conf) on touchpads that support it.
 * Everything else is passed through unchanged.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct libinput;
struct libinput_event;
struct libinput_device;

#define EV_DEVICE_ADDED 1          /* LIBINPUT_EVENT_DEVICE_ADDED (stable ABI) */
#define DRAG_ENABLED_3FG 1         /* LIBINPUT_CONFIG_3FG_DRAG_ENABLED_3FG */
#define DRAG_ENABLED_4FG 2         /* LIBINPUT_CONFIG_3FG_DRAG_ENABLED_4FG */

static int active;
static char conf_path[4096];

static int read_mode(void)
{
	int mode = 3;
	char line[128];
	FILE *fp = fopen(conf_path, "re");
	if (!fp)
		return mode;
	while (fgets(line, sizeof line, fp)) {
		int v;
		if (line[0] != '#' && sscanf(line, " mode = %d", &v) == 1 && (v == 3 || v == 4))
			mode = v;
	}
	fclose(fp);
	return mode;
}

static void enable_drag(struct libinput_event *ev)
{
	static int (*get_type)(struct libinput_event *);
	static struct libinput_device *(*get_device)(struct libinput_event *);
	static int (*finger_count)(struct libinput_device *);
	static int (*set_enabled)(struct libinput_device *, int);
	struct libinput_device *dev;
	int mode, max;

	if (!get_type) get_type = dlsym(RTLD_DEFAULT, "libinput_event_get_type");
	if (!get_device) get_device = dlsym(RTLD_DEFAULT, "libinput_event_get_device");
	if (!finger_count) finger_count = dlsym(RTLD_DEFAULT, "libinput_device_config_3fg_drag_get_finger_count");
	if (!set_enabled) set_enabled = dlsym(RTLD_DEFAULT, "libinput_device_config_3fg_drag_set_enabled");
	if (!get_type || !get_device || !finger_count || !set_enabled)
		return;                    /* libinput older than 1.28 */
	if (get_type(ev) != EV_DEVICE_ADDED)
		return;
	dev = get_device(ev);
	if (!dev)
		return;
	max = finger_count(dev);       /* 0 = not supported on this device */
	mode = read_mode();
	if (max >= mode)
		set_enabled(dev, mode == 4 ? DRAG_ENABLED_4FG : DRAG_ENABLED_3FG);
}

struct libinput_event *libinput_get_event(struct libinput *li)
{
	static struct libinput_event *(*real)(struct libinput *);
	struct libinput_event *ev;
	if (!real) real = dlsym(RTLD_NEXT, "libinput_get_event");
	if (!real) return NULL;
	ev = real(li);
	if (active && ev)
		enable_drag(ev);
	return ev;
}

/* Remove this library from LD_PRELOAD so children do not inherit it. */
static void strip_preload(const char *self)
{
	const char *env = getenv("LD_PRELOAD");
	const char *base = strrchr(self, '/');
	char *copy, *tok, *save, *out;

	if (!env)
		return;
	base = base ? base + 1 : self;
	copy = strdup(env);
	out = calloc(strlen(env) + 1, 1);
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

	active = program_invocation_short_name &&
		 strcmp(program_invocation_short_name, "gnome-shell") == 0;
	if (!active)
		return;
	cfg = getenv("XDG_CONFIG_HOME");
	home = getenv("HOME");
	if (cfg && cfg[0] == '/')
		snprintf(conf_path, sizeof conf_path, "%s/three-finger-drag-gnome/drag.conf", cfg);
	else if (home)
		snprintf(conf_path, sizeof conf_path, "%s/.config/three-finger-drag-gnome/drag.conf", home);
	else
		active = 0;
}
'''


def libinput_supports_3fg():
    """시스템 libinput 에 3fg drag API 가 있으면 True, 없으면 False, 찾지 못하면 None."""
    name = ctypes.util.find_library("input")
    if not name:
        return None
    try:
        lib = ctypes.CDLL(name)
    except OSError:
        return None
    return hasattr(lib, "libinput_device_config_3fg_drag_set_enabled")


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


def read_mode():
    try:
        with open(CONF_PATH) as f:
            for line in f:
                line = line.strip()
                if line.startswith("mode") and "=" in line:
                    v = line.split("=", 1)[1].strip()
                    if v in ("3", "4"):
                        return int(v)
    except OSError:
        pass
    return None


def build_shim():
    cc = shutil.which("cc") or shutil.which("gcc")
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "shim.c")
        out = os.path.join(tmp, "shim.so")
        with open(src, "w") as f:
            f.write(SHIM_SOURCE)
        r = subprocess.run([cc, "-O2", "-Wall", "-shared", "-fPIC", "-o", out, src, "-ldl"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit("라이브러리를 빌드하지 못했습니다:\n" + r.stderr.strip())
        os.makedirs(LIB_DIR, exist_ok=True)
        dst = LIB_PATH + ".new"
        shutil.copyfile(out, dst)
        os.chmod(dst, 0o755)
        os.replace(dst, LIB_PATH)


def write_dropin():
    """있는 라이브러리를 모두 LD_PRELOAD 에 적습니다. 하나도 없으면 파일을 지웁니다."""
    libs = [p for p in (OTHER_LIB, LIB_PATH) if os.path.exists(p)]
    if not libs:
        if os.path.exists(DROPIN_PATH):
            os.remove(DROPIN_PATH)
    else:
        text = ("# 터치패드 도구(macos_touchpad_gnome.py, three_finger_drag_gnome.py)의 라이브러리를 gnome-shell 에만 로드합니다.\n"
                "# 로그인이 안 되면 TTY(Ctrl+Alt+F3)에서 이 파일을 지우세요.\n"
                "[Service]\n"
                f'Environment="LD_PRELOAD={" ".join(libs)}"\n')
        atomic_write(DROPIN_PATH, text)
    try:
        os.rmdir(DROPIN_DIR)
    except OSError:
        pass
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)


def shell_has_shim():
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
        if LIB_NAME in maps:
            return True
        found = False
    return found


def prechecks():
    if os.environ.get("XDG_SESSION_TYPE", "wayland") != "wayland":
        sys.exit("Wayland 세션에서만 쓸 수 있습니다.")
    if not shutil.which("systemctl") or subprocess.run(
            ["systemctl", "--user", "cat", SHELL_UNIT], capture_output=True).returncode != 0:
        sys.exit(f"{SHELL_UNIT} 를 찾지 못했습니다. 이 환경에서는 쓸 수 없습니다.")
    if not (shutil.which("cc") or shutil.which("gcc")):
        sys.exit("라이브러리를 빌드할 C 컴파일러가 없습니다: sudo apt install gcc")
    sup = libinput_supports_3fg()
    if sup is False:
        sys.exit("이 시스템의 libinput 에는 세 손가락 드래그가 없습니다 (1.28 이상 필요).")
    if sup is None:
        print("주의: libinput 버전을 확인하지 못했습니다. 1.28 미만이면 아무 효과가 없습니다.")


def cmd_status():
    sup = libinput_supports_3fg()
    print("libinput 3fg drag API: " + {True: "있음", False: "없음 (1.28 이상 필요)", None: "확인 못 함"}[sup])
    mode = read_mode()
    if mode is None or not os.path.exists(LIB_PATH):
        print("세 손가락 드래그: 설치 안 됨")
        return
    print(f"세 손가락 드래그: {mode}손가락 드래그, 쓸기는 {'4손가락' if mode == 3 else '3손가락'}")
    print(f"  설정 파일: {CONF_PATH}")
    loaded = shell_has_shim()
    print("  gnome-shell 로드: " + {True: "됨", False: "안 됨 (다시 로그인하면 로드됩니다)",
                                    None: "확인 못 함"}[loaded])


def cmd_reset():
    removed = False
    for path in (CONF_PATH,):
        if os.path.exists(path):
            os.remove(path)
            removed = True
    for d in (CONF_DIR,):
        try:
            os.rmdir(d)
        except OSError:
            pass
    if os.path.isdir(LIB_DIR):
        shutil.rmtree(LIB_DIR)
        removed = True
    write_dropin()
    print("세 손가락 드래그를 제거했습니다. 다음 로그인부터 GNOME 기본 동작으로 돌아갑니다."
          if removed else "제거할 것이 없습니다.")


def main():
    ap = argparse.ArgumentParser(description="GNOME 터치패드 세 손가락 드래그 (libinput 3fg drag)")
    ap.add_argument("--mode", type=int, choices=(3, 4), default=None,
                    help="3: 세 손가락 드래그 + 네 손가락 쓸기 (기본), 4: 네 손가락 드래그 + 세 손가락 쓸기")
    ap.add_argument("-y", "--yes", action="store_true", help="묻지 않고 적용")
    ap.add_argument("--dry-run", action="store_true", help="하는 일만 출력")
    ap.add_argument("--status", action="store_true", help="현재 상태 표시")
    ap.add_argument("--reset", action="store_true", help="끄고 모두 제거")
    a = ap.parse_args()

    if a.status:
        cmd_status()
        return
    if a.reset:
        cmd_reset()
        return

    mode = a.mode or read_mode() or 3
    swipe = 4 if mode == 3 else 3
    print(f"{mode}손가락 드래그를 켭니다. GNOME 쓸기(작업 공간·개요)는 {swipe}손가락으로 씁니다.")
    if a.dry_run:
        print(f"라이브러리 빌드: {LIB_PATH}\n설정 파일: {CONF_PATH} (mode={mode})\ngnome-shell 드롭인: {DROPIN_PATH}")
        return
    prechecks()
    if not a.yes and sys.stdin.isatty():
        print("gnome-shell 에 라이브러리를 로드합니다 (사용자 계정에만, 다시 로그인 후 적용).")
        print(f"로그인이 안 되면 TTY(Ctrl+Alt+F3)에서 {DROPIN_PATH} 를 지우세요.")
        if input("적용할까요? [y/N] ").strip().lower() not in ("y", "yes", "ㅛ"):
            print("취소했습니다.")
            return
    build_shim()
    atomic_write(CONF_PATH, "# three_finger_drag_gnome.py 가 만든 파일입니다. 3 또는 4 (바꾼 뒤 다시 로그인).\n"
                            f"mode={mode}\n")
    write_dropin()
    if shell_has_shim():
        print("설치했습니다. 이미 로드된 gnome-shell 에는 터치패드를 다시 연결하거나 다시 로그인하면 적용됩니다.")
    else:
        print("설치했습니다. 로그아웃했다가 다시 로그인하면 적용됩니다.")
    print("되돌리려면: ./three_finger_drag_gnome.py --reset")


if __name__ == "__main__":
    main()
