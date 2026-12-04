#!/usr/bin/env bash
# GNOME(Wayland)에서 libinput 세 손가락 드래그를 켭니다.
# joaodriessen/enable-3fg-drag (MIT) 의 shim 을 그대로 쓰는 방법입니다 (enable-3fg-drag/ 에 복사해 둠).
#
# three_finger_drag_gnome.py 와 같은 일을 하는 다른 방법입니다. 둘 중 하나만 쓰세요.
#   three_finger_drag_gnome.py     sudo 없이, 사용자 계정에만, 3/4손가락 선택 가능
#   enable_3fg_drag_gnome.sh       sudo 필요. 라이브러리를 /usr/lib 에 설치 (setuid 4755)
#                                  gnome-shell 에 파일 권한(capability)이 있어도 로드됨
#
# 쓰는 법:
#   ./enable_3fg_drag_gnome.sh                    # gnome-shell 에만 로드 (systemd 사용자 드롭인)
#   ./enable_3fg_drag_gnome.sh --method global    # /etc/ld.so.preload (모든 Wayland 컴포지터, 덜 정밀함)
#   ./enable_3fg_drag_gnome.sh --uninstall
#   ./enable_3fg_drag_gnome.sh --status
# 설치 후 로그아웃했다가 다시 로그인하면 적용됩니다. 세 손가락이 드래그가 되고, 네 손가락 쓸기가 GNOME 제스처가 됩니다.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
src="$here/enable-3fg-drag/enable-3fg-drag.c"
soname="libenable-3fg-drag.so"
sofile="/usr/lib/$soname"
preload_file="/etc/ld.so.preload"
config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
dropin_dir="$config_home/systemd/user/org.gnome.Shell@wayland.service.d"
# 파일 이름 순으로 합쳐지므로, macos-touchpad-gnome.conf 의 LD_PRELOAD 보다 나중에 와야 이깁니다.
dropin="$dropin_dir/zz-enable-3fg-drag.conf"
macos_dropin="$dropin_dir/macos-touchpad-gnome.conf"

method="gnome"; action="install"
while [ $# -gt 0 ]; do
	case "$1" in
	--method) method="${2:-}"; shift 2 ;;
	--method=*) method="${1#*=}"; shift ;;
	--uninstall) action="uninstall"; shift ;;
	--status) action="status"; shift ;;
	-h|--help) sed -n '2,15p' "$0"; exit 0 ;;
	*) echo "알 수 없는 옵션: $1" >&2; exit 2 ;;
	esac
done
case "$method" in gnome|global) ;; *) echo "--method 는 gnome 또는 global" >&2; exit 2 ;; esac

if [ "$(id -u)" = 0 ]; then
	echo "sudo 없이 일반 사용자로 실행하세요 (필요할 때만 sudo 를 부릅니다)." >&2
	exit 1
fi

if [ "$action" = status ]; then
	echo "라이브러리: $([ -e "$sofile" ] && echo "$sofile" || echo 없음)"
	echo "드롭인: $([ -e "$dropin" ] && echo "$dropin" || echo 없음)"
	echo "ld.so.preload: $(grep -qxF "$sofile" "$preload_file" 2>/dev/null && echo 등록됨 || echo 없음)"
	echo "확인: journalctl --user -b | grep enable-3fg-drag"
	exit 0
fi

if [ "$action" = uninstall ]; then
	rm -f "$dropin"
	rmdir "$dropin_dir" 2>/dev/null || true
	systemctl --user daemon-reload || true
	if [ -f "$preload_file" ] && grep -qxF "$sofile" "$preload_file" 2>/dev/null; then
		grep -vxF "$sofile" "$preload_file" | sudo tee "$preload_file.tmp" >/dev/null
		sudo mv "$preload_file.tmp" "$preload_file"
	fi
	sudo rm -f "$sofile"
	sudo ldconfig
	echo "제거했습니다. 로그아웃했다가 다시 로그인하세요."
	exit 0
fi

# --- 점검 ---
[ -f "$src" ] || { echo "$src 가 없습니다." >&2; exit 1; }
if [ "${XDG_SESSION_TYPE:-wayland}" != wayland ]; then
	echo "Wayland 세션에서만 쓸 수 있습니다." >&2; exit 1
fi
cc="$(command -v cc || command -v gcc || true)"
[ -n "$cc" ] || { echo "C 컴파일러가 없습니다: sudo apt install gcc" >&2; exit 1; }
if ! pkg-config --exists libinput 2>/dev/null; then
	echo "libinput 헤더가 없습니다: sudo apt install libinput-dev pkg-config" >&2; exit 1
fi
ver="$(pkg-config --modversion libinput 2>/dev/null | grep -oE '^[0-9]+\.[0-9]+' || true)"
if [ -n "$ver" ] && [ "$(printf '%s\n1.28\n' "$ver" | sort -V | head -1)" != "1.28" ]; then
	echo "libinput $ver 에는 세 손가락 드래그가 없습니다 (1.28 이상 필요)." >&2; exit 1
fi
if [ "$method" = gnome ]; then
	systemctl --user cat org.gnome.Shell@wayland.service >/dev/null 2>&1 || {
		echo "org.gnome.Shell@wayland.service 를 찾지 못했습니다. --method global 을 쓰세요." >&2; exit 1; }
fi

tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
echo "==> shim 빌드"
# shellcheck disable=SC2046
"$cc" -O2 -Wall -Wextra -fPIC $(pkg-config --cflags libinput) -shared -o "$tmp/$soname" "$src" -ldl

echo "==> $sofile 설치 (mode 4755, sudo)"
sudo install -m 4755 -o root -g root "$tmp/$soname" "$sofile"
sudo ldconfig

if [ "$method" = gnome ]; then
	preload="$soname"
	# macos_touchpad_gnome.py 가 쓰는 라이브러리가 있으면 함께 적습니다 (LD_PRELOAD 는 한 줄만 유효).
	if [ -f "$macos_dropin" ]; then
		other="$(sed -n 's/^Environment="\?LD_PRELOAD=\([^"]*\)"\?$/\1/p' "$macos_dropin" | head -1)"
		[ -n "$other" ] && preload="$other $soname"
	fi
	mkdir -p "$dropin_dir"
	cat >"$dropin" <<EOF
# enable_3fg_drag_gnome.sh: gnome-shell 에만 shim 을 로드합니다. 로그인이 안 되면 TTY(Ctrl+Alt+F3)에서 이 파일을 지우세요.
# soname 만 적는 이유: 파일 권한이 있는 프로세스의 로더는 /usr/lib 의 setuid 라이브러리만 받습니다.
[Service]
Environment="LD_PRELOAD=$preload"
EOF
	systemctl --user daemon-reload
else
	grep -qxF "$sofile" "$preload_file" 2>/dev/null || echo "$sofile" | sudo tee -a "$preload_file" >/dev/null
fi

cat <<EOF

설치했습니다 (방법: $method). 로그아웃했다가 다시 로그인하면 적용됩니다.
세 손가락은 드래그가 되고, GNOME 쓸기(작업 공간·개요)는 네 손가락으로 옮겨집니다.
확인:   journalctl --user -b | grep enable-3fg-drag
되돌리기: ./enable_3fg_drag_gnome.sh --uninstall
EOF
