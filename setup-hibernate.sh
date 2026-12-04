#!/usr/bin/env bash
# btrfs 를 쓰는 Debian(sid)에서 최대 절전(hibernation)과 suspend-then-hibernate 를 설정합니다.
#
# 하는 일:
#   1. btrfs 서브볼륨(/swap)에 swapfile 생성 (btrfs filesystem mkswapfile, NoCOW·무압축·스냅샷 제외)
#   2. 부팅 매개변수 resume=UUID=... resume_offset=... 추가 (GRUB 드롭인) 와 initramfs RESUME 설정
#   3. systemd 설정:
#        - 덮개를 덮으면 suspend-then-hibernate
#        - 화면이 꺼진 채(세션 유휴) 30분이 지나면 suspend-then-hibernate  (--sleep-after)
#        - 절전 상태로 1시간이 지나면 깨어나 hibernate                     (--hibernate-after)
#   4. GNOME 이면 gnome-settings-daemon 의 자체 유휴 절전을 꺼서 logind 설정과 겹치지 않게 함
#
# 쓰는 법 (일반 사용자로 실행, 필요할 때만 sudo 를 부릅니다):
#   ./setup-hibernate.sh --dry-run          # 하는 일만 보기
#   ./setup-hibernate.sh                    # 적용 (확인을 물음)
#   ./setup-hibernate.sh --swap-size 24G --sleep-after 20min --hibernate-after 2h
#   ./setup-hibernate.sh --status
#   ./setup-hibernate.sh --revert
# 적용 후 재부팅하세요. 확인: sudo systemctl hibernate
set -euo pipefail

SLEEP_AFTER="30min"
HIBERNATE_AFTER="1h"
SWAP_SIZE=""              # 비우면 RAM 크기(GiB 올림)
SWAP_DIR="/swap"
SWAPFILE="$SWAP_DIR/swapfile"
DRY=0; YES=0; ACTION="apply"; DO_GNOME=1

GRUB_DROPIN="/etc/default/grub.d/99-hibernate-resume.cfg"
INITRAMFS_CONF="/etc/initramfs-tools/conf.d/resume"
LOGIND_DROPIN="/etc/systemd/logind.conf.d/50-hibernate.conf"
SLEEP_DROPIN="/etc/systemd/sleep.conf.d/50-hibernate.conf"
FSTAB="/etc/fstab"
FSTAB_TAG="# setup-hibernate.sh"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/setup-hibernate"
GSCHEMA="org.gnome.settings-daemon.plugins.power"
GKEYS=(sleep-inactive-ac-type sleep-inactive-battery-type)

die() { echo "오류: $*" >&2; exit 1; }
info() { echo "==> $*"; }

while [ $# -gt 0 ]; do
	case "$1" in
	--swap-size) SWAP_SIZE="${2:-}"; shift 2 ;;
	--sleep-after) SLEEP_AFTER="${2:-}"; shift 2 ;;
	--hibernate-after) HIBERNATE_AFTER="${2:-}"; shift 2 ;;
	--no-gnome) DO_GNOME=0; shift ;;
	--dry-run) DRY=1; shift ;;
	-y|--yes) YES=1; shift ;;
	--status) ACTION="status"; shift ;;
	--revert) ACTION="revert"; shift ;;
	-h|--help) sed -n '2,22p' "$0"; exit 0 ;;
	*) die "알 수 없는 옵션: $1" ;;
	esac
done

[ "$(id -u)" != 0 ] || die "sudo 없이 일반 사용자로 실행하세요 (필요할 때만 sudo 를 부릅니다)."
[[ "$SLEEP_AFTER" =~ ^[0-9]+(s|min|h)$ ]] || die "--sleep-after 는 30min, 1h 같은 형식이어야 합니다."
[[ "$HIBERNATE_AFTER" =~ ^[0-9]+(s|min|h)$ ]] || die "--hibernate-after 는 1h, 90min 같은 형식이어야 합니다."
[ -z "$SWAP_SIZE" ] || [[ "$SWAP_SIZE" =~ ^[0-9]+[GM]$ ]] || die "--swap-size 는 16G 같은 형식이어야 합니다."

# 실행/쓰기 도우미 (--dry-run 이면 출력만)
run() {
	if [ "$DRY" = 1 ]; then echo "[dry-run] $*"; else "$@"; fi
}
sudo_run() { run sudo "$@"; }
put_file() { # put_file 경로 (내용은 stdin)
	local path="$1" content; content="$(cat)"
	if [ "$DRY" = 1 ]; then
		echo "[dry-run] 쓰기: $path"; printf '%s\n' "$content" | sed 's/^/    | /'
	else
		sudo mkdir -p "$(dirname "$path")"
		printf '%s\n' "$content" | sudo tee "$path" >/dev/null
	fi
}
confirm() {
	[ "$YES" = 1 ] || [ "$DRY" = 1 ] && return 0
	local a; read -r -p "$1 [y/N] " a; [[ "$a" =~ ^[yY]([eE][sS])?$ ]]
}

# 시간 문자열을 초로
to_sec() {
	local n="${1%%[a-z]*}" u="${1##*[0-9]}"
	case "$u" in s) echo "$n" ;; min) echo $((n * 60)) ;; h) echo $((n * 3600)) ;; esac
}

# ---------- 상태 ----------
cmd_status() {
	echo "루트 파일시스템: $(findmnt -no FSTYPE / 2>/dev/null || echo ?)"
	echo "swap:"; swapon --show 2>/dev/null | sed 's/^/  /' || true
	echo "커널 매개변수: $(grep -oE '(^| )resume(_offset)?=[^ ]*' /proc/cmdline | tr -d '\n' || true)"
	[ -n "$(grep -oE 'resume=' /proc/cmdline || true)" ] || echo "  (resume= 없음: 재부팅 전이거나 설정 안 됨)"
	for f in "$GRUB_DROPIN" "$INITRAMFS_CONF" "$LOGIND_DROPIN" "$SLEEP_DROPIN"; do
		echo "$([ -e "$f" ] && echo 있음 || echo 없음)  $f"
	done
	echo "/sys/power/state: $(cat /sys/power/state 2>/dev/null || echo ?)"
	echo "/sys/power/disk:  $(cat /sys/power/disk 2>/dev/null || echo ?)"
	echo "lockdown: $(cat /sys/kernel/security/lockdown 2>/dev/null || echo 알 수 없음)"
}

# ---------- 되돌리기 ----------
cmd_revert() {
	info "설정 파일 제거"
	sudo_run rm -f "$GRUB_DROPIN" "$LOGIND_DROPIN" "$SLEEP_DROPIN"
	if [ -e "$INITRAMFS_CONF.bak-hibernate" ]; then
		sudo_run mv -f "$INITRAMFS_CONF.bak-hibernate" "$INITRAMFS_CONF"
	else
		sudo_run rm -f "$INITRAMFS_CONF"
	fi
	if command -v update-grub >/dev/null; then sudo_run update-grub; fi
	if command -v update-initramfs >/dev/null; then sudo_run update-initramfs -u -k all; fi
	sudo_run systemctl kill -s HUP systemd-logind || true
	if [ -f "$STATE_DIR/gsettings.orig" ] && command -v gsettings >/dev/null; then
		info "GNOME 설정 복원"
		while read -r key value; do run gsettings set "$GSCHEMA" "$key" "$value" || true; done <"$STATE_DIR/gsettings.orig"
		run rm -f "$STATE_DIR/gsettings.orig"
	fi
	if grep -qF "$SWAPFILE" "$FSTAB" 2>/dev/null && confirm "swapfile($SWAPFILE)과 fstab 항목도 지울까요?"; then
		sudo_run swapoff "$SWAPFILE" || true
		sudo_run sed -i "\|^$SWAPFILE[[:space:]]|d" "$FSTAB"
		sudo_run rm -f "$SWAPFILE"
		sudo_run btrfs subvolume delete "$SWAP_DIR" || true
	fi
	info "되돌렸습니다. 재부팅하세요."
}

[ "$ACTION" = status ] && { cmd_status; exit 0; }
[ "$ACTION" = revert ] && { cmd_revert; exit 0; }

# ---------- 점검 ----------
[ "$(uname -s)" = Linux ] || die "리눅스에서만 쓸 수 있습니다."
[ -r /etc/debian_version ] || echo "주의: Debian 계열이 아닙니다. initramfs-tools/GRUB 단계가 맞지 않을 수 있습니다." >&2
[ "$(findmnt -no FSTYPE /)" = btrfs ] || die "루트 파일시스템이 btrfs 가 아닙니다."
command -v btrfs >/dev/null || die "btrfs-progs 가 없습니다: sudo apt install btrfs-progs"
btrfs filesystem mkswapfile --help >/dev/null 2>&1 || die "btrfs-progs 가 너무 오래됐습니다 (mkswapfile 은 6.1 이상)."
grep -qw disk /sys/power/state 2>/dev/null || echo "주의: /sys/power/state 에 disk 가 없습니다. 커널이 최대 절전을 막고 있을 수 있습니다." >&2
if [ -r /sys/kernel/security/lockdown ] && ! grep -q '\[none\]' /sys/kernel/security/lockdown; then
	echo "경고: 커널 lockdown 이 켜져 있습니다 ($(cat /sys/kernel/security/lockdown)). Secure Boot 상태에서는 최대 절전이 막힙니다." >&2
fi
if [ "$(sudo btrfs filesystem show / 2>/dev/null | grep -c 'devid')" -gt 1 ]; then
	echo "경고: 여러 장치로 된 btrfs 는 swapfile 최대 절전을 지원하지 않습니다." >&2
fi
command -v dracut >/dev/null && echo "주의: dracut 이 설치되어 있습니다. 이 스크립트는 initramfs-tools 기준입니다 (resume= 매개변수는 dracut 도 읽습니다)." >&2

mem_kib=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)
[ -n "$SWAP_SIZE" ] || SWAP_SIZE="$(( (mem_kib + 1048575) / 1048576 ))G"
want_bytes=$(numfmt --from=iec "$SWAP_SIZE" 2>/dev/null || true)
[ -n "$want_bytes" ] || die "swap 크기를 해석하지 못했습니다: $SWAP_SIZE"
if [ "$(to_sec "$HIBERNATE_AFTER")" -le 0 ] || [ "$(to_sec "$SLEEP_AFTER")" -le 0 ]; then die "시간은 0 보다 커야 합니다."; fi

echo "설정 요약"
echo "  swapfile:        $SWAPFILE ($SWAP_SIZE, RAM $(( (mem_kib + 1048575) / 1048576 ))GiB)"
echo "  덮개 덮음:       즉시 suspend-then-hibernate"
echo "  화면 꺼진 뒤:    $SLEEP_AFTER 후 suspend-then-hibernate"
echo "  절전 후:         $HIBERNATE_AFTER 뒤 hibernate"
confirm "적용할까요?" || { echo "취소했습니다."; exit 0; }

# ---------- 1. swapfile ----------
avail=$(df -B1 --output=avail / | tail -1 | tr -d ' ')
need_swap=1
if [ -f "$SWAPFILE" ]; then
	have=$(stat -c %s "$SWAPFILE")
	if [ "$have" -ge "$want_bytes" ]; then need_swap=0; info "기존 swapfile 을 그대로 씁니다 ($have 바이트)"; else
		confirm "기존 swapfile($have 바이트)이 작습니다. 지우고 다시 만들까요?" || die "swapfile 이 작아서 중단합니다."
		sudo_run swapoff "$SWAPFILE" || true; sudo_run rm -f "$SWAPFILE"
	fi
fi
if [ "$need_swap" = 1 ]; then
	[ "$avail" -gt $((want_bytes + want_bytes / 10)) ] || die "여유 공간이 부족합니다 (필요 $SWAP_SIZE)."
	if ! sudo btrfs subvolume show "$SWAP_DIR" >/dev/null 2>&1; then
		[ ! -e "$SWAP_DIR" ] || die "$SWAP_DIR 가 이미 있지만 서브볼륨이 아닙니다. 옮기거나 지워 주세요."
		info "서브볼륨 $SWAP_DIR 생성 (스냅샷에서 제외됨)"
		sudo_run btrfs subvolume create "$SWAP_DIR"
	fi
	info "swapfile 생성 ($SWAP_SIZE)"
	sudo_run btrfs filesystem mkswapfile --size "$SWAP_SIZE" "$SWAPFILE"
fi
if ! grep -qE "^$SWAPFILE[[:space:]]" "$FSTAB"; then
	info "fstab 에 swapfile 등록"
	[ -e "$FSTAB.bak-hibernate" ] || sudo_run cp -a "$FSTAB" "$FSTAB.bak-hibernate"
	if [ "$DRY" = 1 ]; then echo "[dry-run] fstab 추가: $SWAPFILE none swap defaults 0 0"; else
		echo "$SWAPFILE none swap defaults 0 0 $FSTAB_TAG" | sudo tee -a "$FSTAB" >/dev/null; fi
fi
swapon --show=NAME --noheadings | grep -qxF "$SWAPFILE" || sudo_run swapon "$SWAPFILE"

# ---------- 2. resume 매개변수 ----------
if [ "$DRY" = 1 ] && [ ! -f "$SWAPFILE" ]; then
	uuid="<파일시스템 UUID>"; offset="<resume_offset>"
else
	uuid=$(findmnt -no UUID -T "$SWAPFILE") || true
	offset=$(sudo btrfs inspect-internal map-swapfile -r "$SWAPFILE")
	[ -n "$uuid" ] && [[ "$offset" =~ ^[0-9]+$ ]] || die "resume UUID/offset 을 얻지 못했습니다 (uuid='$uuid', offset='$offset')."
fi
info "resume=UUID=$uuid resume_offset=$offset"

if [ -e /etc/default/grub ] && command -v update-grub >/dev/null; then
	info "GRUB 부팅 매개변수 추가"
	put_file "$GRUB_DROPIN" <<EOF
# setup-hibernate.sh 가 만든 파일입니다.
GRUB_CMDLINE_LINUX_DEFAULT="\${GRUB_CMDLINE_LINUX_DEFAULT:+\$GRUB_CMDLINE_LINUX_DEFAULT }resume=UUID=$uuid resume_offset=$offset"
EOF
	sudo_run update-grub
else
	echo "GRUB 이 아닙니다. 부트로더 설정에 직접 추가하세요: resume=UUID=$uuid resume_offset=$offset" >&2
fi

if command -v update-initramfs >/dev/null; then
	info "initramfs RESUME 설정"
	if [ -e "$INITRAMFS_CONF" ] && [ ! -e "$INITRAMFS_CONF.bak-hibernate" ] && ! grep -q setup-hibernate "$INITRAMFS_CONF"; then
		sudo_run cp -a "$INITRAMFS_CONF" "$INITRAMFS_CONF.bak-hibernate"
	fi
	put_file "$INITRAMFS_CONF" <<EOF
# setup-hibernate.sh 가 만든 파일입니다. resume_offset 은 커널 매개변수로 전달됩니다.
RESUME=UUID=$uuid
EOF
	sudo_run update-initramfs -u -k all
fi

# ---------- 3. systemd ----------
info "systemd 절전 설정"
put_file "$LOGIND_DROPIN" <<EOF
# setup-hibernate.sh 가 만든 파일입니다.
[Login]
HandleLidSwitch=suspend-then-hibernate
HandleLidSwitchExternalPower=suspend-then-hibernate
IdleAction=suspend-then-hibernate
IdleActionSec=$SLEEP_AFTER
EOF
put_file "$SLEEP_DROPIN" <<EOF
# setup-hibernate.sh 가 만든 파일입니다.
[Sleep]
AllowSuspend=yes
AllowHibernation=yes
AllowSuspendThenHibernate=yes
HibernateDelaySec=$HIBERNATE_AFTER
EOF
sudo_run systemctl kill -s HUP systemd-logind || true

# ---------- 4. GNOME ----------
if [ "$DO_GNOME" = 1 ] && command -v gsettings >/dev/null && gsettings list-keys "$GSCHEMA" >/dev/null 2>&1; then
	info "GNOME 의 자체 유휴 절전 끄기 (logind 가 대신 처리)"
	if [ "$DRY" != 1 ]; then
		mkdir -p "$STATE_DIR"
		if [ ! -e "$STATE_DIR/gsettings.orig" ]; then
			for k in "${GKEYS[@]}"; do echo "$k $(gsettings get "$GSCHEMA" "$k")"; done >"$STATE_DIR/gsettings.orig"
		fi
	fi
	for k in "${GKEYS[@]}"; do run gsettings set "$GSCHEMA" "$k" nothing; done
fi

cat <<EOF

완료했습니다. 재부팅하면 적용됩니다.
확인:
  cat /proc/cmdline | tr ' ' '\n' | grep resume    # resume=, resume_offset= 이 보여야 함
  sudo systemctl hibernate                         # 저장된 뒤 전원이 꺼지고, 켜면 세션이 복원되어야 함
  sudo systemctl suspend-then-hibernate            # 절전 후 $HIBERNATE_AFTER 뒤 hibernate
되돌리기: ./setup-hibernate.sh --revert
EOF
