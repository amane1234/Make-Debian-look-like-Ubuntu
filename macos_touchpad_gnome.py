#!/usr/bin/env python3
"""macOS 기본 트랙패드 가속 곡선을 GNOME 51+ 터치패드에 적용합니다.

1) 터치패드를 찾아 해상도(1mm당 단위 수)를 커널에서 직접 읽고
2) step = 0.011 x 해상도 를 계산한 뒤
3) gsettings로 custom-accel-config 와 accel-profile 'custom' 을 설정합니다.

사용법 (sudo 없이 일반 사용자로 실행하세요. 장치를 읽을 때만 sudo 암호를 묻습니다):
  ./macos_touchpad_gnome.py              # 확인 후 적용
  ./macos_touchpad_gnome.py -y           # 묻지 않고 적용
  ./macos_touchpad_gnome.py --dry-run    # 값만 보고 적용하지 않음
  ./macos_touchpad_gnome.py --reset      # GNOME 기본 가속으로 되돌림
  ./macos_touchpad_gnome.py --device /dev/input/event7   # 터치패드 직접 지정
  ./macos_touchpad_gnome.py --width-mm 105  # 해상도가 0으로 나올 때: 터치패드 가로 길이(mm)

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
import struct
import subprocess
import sys

SCHEMA = "org.gnome.desktop.peripherals.touchpad"
MM_PER_MS_PER_POINT = 0.011  # 11 mm/s 간격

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


# ---------- GNOME 설정 ----------

def gsettings(*args, check=True):
    return subprocess.run(["gsettings", *args], check=check,
                          capture_output=True, text=True)


def gvariant(step):
    pts = ", ".join(f"{p:g}" if p else "0.0" for p in MACOS_TRACKPAD_POINTS)
    return f"{{'pointer-step': <{step:.4f}>, 'pointer-speeds': <@ad [{pts}]>}}"


def check_gnome():
    keys = gsettings("list-keys", SCHEMA, check=False).stdout.split()
    if "custom-accel-config" not in keys:
        sys.exit("이 GNOME에는 custom-accel-config 키가 없습니다 (GNOME 51 이상 필요).")


def main():
    ap = argparse.ArgumentParser(description="macOS 트랙패드 가속을 GNOME 터치패드에 적용")
    ap.add_argument("-y", "--yes", action="store_true", help="묻지 않고 적용")
    ap.add_argument("--dry-run", action="store_true", help="값만 출력")
    ap.add_argument("--reset", action="store_true", help="GNOME 기본 가속으로 되돌림")
    ap.add_argument("--device", help="터치패드 장치 경로 (예: /dev/input/event7)")
    ap.add_argument("--width-mm", type=float, help="해상도가 0일 때 쓸 터치패드 가로 길이(mm)")
    ap.add_argument("--probe", help=argparse.SUPPRESS)
    a = ap.parse_args()

    if a.probe:  # sudo로 다시 실행된 경우: 장치 정보만 출력
        print(json.dumps(probe(a.probe)))
        return

    if os.geteuid() == 0:
        sys.exit("sudo 없이 일반 사용자로 실행하세요. (root로 실행하면 root의 GNOME 설정이 바뀝니다)")

    check_gnome()

    if a.reset:
        gsettings("reset", SCHEMA, "custom-accel-config")
        gsettings("reset", SCHEMA, "accel-profile")
        print("터치패드를 GNOME 기본 가속으로 되돌렸습니다.")
        return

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

    width = (x["max"] - x["min"]) / res
    step = MM_PER_MS_PER_POINT * res
    print(f"계산된 가로 길이: 약 {width:.0f}mm (실제와 크게 다르면 해상도 값이 틀린 것)")
    print(f"step = 0.011 x {res:g} = {step:.4f}")

    value = gvariant(step)
    if a.dry_run:
        print("\n적용할 명령:")
        print(f'gsettings set {SCHEMA} custom-accel-config "{value}"')
        print(f"gsettings set {SCHEMA} accel-profile 'custom'")
        return

    if not a.yes:
        if input("\n적용할까요? [y/N] ").strip().lower() not in ("y", "yes"):
            print("취소했습니다.")
            return

    gsettings("set", SCHEMA, "custom-accel-config", value)
    gsettings("set", SCHEMA, "accel-profile", "custom")
    print("적용했습니다. 되돌리려면: ./macos_touchpad_gnome.py --reset")


if __name__ == "__main__":
    main()
