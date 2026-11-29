#!/usr/bin/env bash
#
# ubuntu-look.sh
#
# Debian sid 의 GNOME 을 Ubuntu 데스크톱처럼 꾸미는 스크립트입니다.
# snap 은 사용하지 않으며, 앞으로도 설치되지 않도록 APT 에서 차단합니다.
#
# 설정 값은 Ubuntu 26.04 의 실제 기본값을 옮겨 왔습니다.
#   - ubuntu-settings 26.04.6       (debian/ubuntu-settings.gsettings-override)
#   - gnome-shell-extension-ubuntu-dock 102ubuntu1 (schemas/10_ubuntu-dock.gschema.override)
#
# 모듈 (기본 실행):
#   nosnap     snapd 를 APT 에서 차단 (설치되어 있으면 제거 제안)
#   sources    APT 소스에 contrib non-free non-free-firmware 추가 (Ubuntu 폰트가 non-free 에 있음)
#   packages   Yaru 테마, Ubuntu 폰트, Dock·AppIndicator·데스크톱 아이콘·타일링 확장, curl
#   wallpaper  Ubuntu 기본 배경화면 (archive.ubuntu.com 의 .deb 에서 그림만 추출)
#   defaults   시스템 기본값(gschema override) — 새 사용자·로그인 화면에 적용
#   terminal   Ctrl+Alt+T 로 터미널 열기 (Ubuntu 와 같은 단축키)
#   user       현재 사용자 계정에 같은 설정 적용 (이전 값은 기록해 두었다가 되돌림)
# 모듈 (선택):
#   mscorefonts Microsoft 핵심 글꼴 (ttf-mscorefonts-installer 가 인터넷에서 내려받음)
#   apps       Ubuntu 기본 앱 (deb 버전): Firefox, Thunderbird, Rhythmbox, LibreOffice Writer...
#   flatpak    snap 대신 Flatpak + Flathub + GNOME 소프트웨어 연동, Flathub 에서 Firefox 설치
#
set -Eeuo pipefail
umask 022

readonly VERSION="1.1.0"
readonly SELF="${0##*/}"
readonly STATE_DIR="/var/lib/ubuntu-look"
readonly MANIFEST="$STATE_DIR/manifest"
BACKUP_DIR="/var/backups/ubuntu-look/$(date +%Y%m%d-%H%M%S)"
readonly BACKUP_DIR
readonly OVERRIDE="/usr/share/glib-2.0/schemas/90_ubuntu-look.gschema.override"
readonly WALL_DIR="/usr/share/backgrounds/ubuntu-look"
readonly WALL_POOL="https://archive.ubuntu.com/ubuntu/pool/main/u/ubuntu-wallpapers/"
readonly DEFAULT_MODULES="nosnap sources packages wallpaper defaults terminal user"
readonly ALL_MODULES="nosnap sources packages mscorefonts apps flatpak wallpaper defaults terminal user"
readonly APT_WANT_COMPONENTS="contrib non-free non-free-firmware"
readonly FLATHUB_URL="https://dl.flathub.org/repo/flathub.flatpakrepo"
readonly FF_FLATPAK="org.mozilla.firefox"

# Ctrl+Alt+T (사용자 지정 단축키)
readonly TERM_LAUNCHER="/usr/local/bin/ubuntu-look-terminal"
readonly KB_SCHEMA="org.gnome.settings-daemon.plugins.media-keys"
readonly KB_DIR="org/gnome/settings-daemon/plugins/media-keys"
readonly KB_PATH="/$KB_DIR/custom-keybindings/ubuntu-look-terminal/"
readonly KB_NAME="터미널"
readonly KB_BINDING="<Primary><Alt>t"
readonly DCONF_PROFILE="/etc/dconf/profile/user"
readonly DCONF_KEYFILE="/etc/dconf/db/local.d/90-ubuntu-look-terminal"

MODE="apply"
DRY_RUN=0
ASSUME_YES=0
FORCE=0
SKIP=""
ONLY=""
EXTRA=""
ACCENT="orange"
DARK=0
TARGET_USER="${SUDO_USER:-}"
NO_USER=0

WRITE_CHANGED=0
TMP_ROOT=""
APT_UPDATED=0

# 확장 UUID (Debian 패키지 기준)
readonly EXT_DOCK="dash-to-dock@micxgx.gmail.com"
readonly EXT_APPIND="ubuntu-appindicators@ubuntu.com"
readonly EXT_DING="ding@rastersoft.com"
readonly EXT_TILING="tiling-assistant@leleat-on-github"
readonly EXT_THEME="user-theme@gnome-shell-extensions.gcampax.github.com"

PKGS=(
  yaru-theme-gtk
  yaru-theme-icon
  yaru-theme-sound
  yaru-theme-gnome-shell
  "gnome-shell-extension-user-theme|gnome-shell-extensions"
  gnome-shell-extension-dashtodock
  gnome-shell-extension-appindicator
  gnome-shell-extension-desktop-icons-ng
  gnome-shell-extension-tiling-assistant
  fonts-ubuntu-sans        # non-free
  fonts-ubuntu-sans-mono   # non-free
  fonts-ubuntu             # non-free (Ubuntu Mono 등)
  fonts-noto-color-emoji   # Ubuntu 기본 이모지 글꼴
  "fonts-liberation2|fonts-liberation"
  gnome-tweaks
  gnome-shell-extension-manager
  dconf-cli
  curl                     # 배경화면 내려받기에 필요 (Debian 기본 설치에는 없음)
  ca-certificates
)

APP_PKGS=(
  firefox
  thunderbird
  rhythmbox
  libreoffice-writer
  libreoffice-gnome
  gnome-software
  yelp
)

# ---------------------------------------------------------------- 출력 도우미
if [[ -t 1 ]]; then
  C_R=$'\e[31m' C_G=$'\e[32m' C_Y=$'\e[33m' C_B=$'\e[1;35m' C_0=$'\e[0m'
else
  C_R="" C_G="" C_Y="" C_B="" C_0=""
fi

log()  { printf '\n%s==> %s%s\n' "$C_B" "$*" "$C_0"; }
ok()   { printf '  %s✓%s %s\n' "$C_G" "$C_0" "$*"; }
info() { printf '  - %s\n' "$*"; }
warn() { printf '  %s!%s %s\n' "$C_Y" "$C_0" "$*" >&2; }
die()  { printf '%s✗ %s%s\n' "$C_R" "$*" "$C_0" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

cleanup() { [[ -n $TMP_ROOT && -d $TMP_ROOT ]] && rm -rf "$TMP_ROOT"; return 0; }
trap cleanup EXIT
trap 'die "예상치 못한 오류 (줄 $LINENO): $BASH_COMMAND"' ERR

# 주의: $(tmpdir) 는 서브셸이므로 TMP_ROOT 는 main 에서 미리 만들어 둠
tmpdir() {
  mktemp -d "$TMP_ROOT/XXXXXX"
}

run() {
  if (( DRY_RUN )); then
    printf '    [dry-run] %s\n' "$*"
    return 0
  fi
  "$@"
}

try() {
  run "$@" || warn "실패했지만 계속 진행: $*"
}

confirm() {
  (( ASSUME_YES )) && return 0
  [[ -t 0 ]] || return 1
  local answer
  read -r -p "  $1 [y/N] " answer
  [[ $answer == [yY]* ]]
}

module_enabled() {
  local m=$1
  if [[ -n $ONLY ]]; then
    [[ ",$ONLY," == *",$m,"* ]]
    return
  fi
  [[ ",$SKIP," == *",$m,"* ]] && return 1
  [[ " $DEFAULT_MODULES " == *" $m "* || ",$EXTRA," == *",$m,"* ]]
}

# ---------------------------------------------------------------- 변경 기록
manifest_has() {
  [[ -f $MANIFEST ]] &&
    awk -F'\t' -v t="$1" -v k="$2" '$1==t && $2==k {f=1} END {exit !f}' "$MANIFEST"
}

manifest_add() {
  (( DRY_RUN )) && return 0
  manifest_has "$1" "$2" && return 0
  mkdir -p "$STATE_DIR"
  printf '%s\t%s\t%s\n' "$1" "$2" "$3" >>"$MANIFEST"
}

# 파일 설치 (원본 파일 → 대상). 기존 파일은 백업.
put_file() {
  local src=$1 dest=$2 show_diff=${3:-0} mode=${4:-0644}
  WRITE_CHANGED=0
  if [[ -f $dest ]] && cmp -s "$src" "$dest"; then
    ok "이미 적용됨: $dest"
    return 0
  fi
  WRITE_CHANGED=1

  if (( DRY_RUN )); then
    printf '    [dry-run] %s 작성\n' "$dest"
    if (( show_diff )); then
      if [[ -f $dest ]]; then
        diff -u "$dest" "$src" | sed 's/^/      /' || true
      else
        sed 's/^/      + /' "$src"
      fi
    fi
    return 0
  fi

  if ! manifest_has FILE "$dest"; then
    if [[ -e $dest ]]; then
      mkdir -p "$BACKUP_DIR$(dirname "$dest")"
      cp -a "$dest" "$BACKUP_DIR$dest"
      manifest_add FILE "$dest" "$BACKUP_DIR$dest"
    else
      manifest_add FILE "$dest" NEW
    fi
  fi
  install -D -m "$mode" "$src" "$dest"
  ok "작성: $dest"
}

# 표준입력 → 파일 (텍스트, dry-run 에서 diff 표시): write_file 경로 [권한]
write_file() {
  local dest=$1 mode=${2:-0644} tmp
  tmp=$(mktemp)
  cat >"$tmp"
  put_file "$tmp" "$dest" 1 "$mode"
  rm -f "$tmp"
}

# ---------------------------------------------------------------- 패키지 도우미
pkg_installed() {
  dpkg-query -W -f='${db:Status-Status}' "$1" 2>/dev/null | grep -qx installed
}

pkg_available() {
  local cand
  cand=$(apt-cache policy "$1" 2>/dev/null | awk '/Candidate:/ {print $2}')
  [[ -n $cand && $cand != "(none)" ]]
}

# "a|b" 형식 대안 지원. 설치되지 않은 것만 골라 설치.
install_pkgs() {
  local spec alt chosen
  local -a alts to_install=() unavailable=()
  for spec in "$@"; do
    IFS='|' read -ra alts <<<"$spec"
    chosen=""
    for alt in "${alts[@]}"; do
      if pkg_installed "$alt"; then chosen="-"; break; fi
    done
    [[ $chosen == "-" ]] && continue
    for alt in "${alts[@]}"; do
      if pkg_available "$alt"; then chosen=$alt; break; fi
    done
    if [[ -n $chosen ]]; then to_install+=("$chosen"); else unavailable+=("$spec"); fi
  done

  if (( ${#unavailable[@]} )); then
    warn "설치 후보가 없는 패키지: ${unavailable[*]}"
    if [[ " ${unavailable[*]} " == *" fonts-ubuntu"* || " ${unavailable[*]} " == *" ttf-mscorefonts"* ]]; then
      warn "Ubuntu 폰트는 non-free, Microsoft 글꼴은 contrib 에 있습니다. sources 모듈을 실행하거나 APT 소스 Components 에 'main contrib non-free non-free-firmware' 를 넣으세요."
    fi
    (( DRY_RUN )) && module_enabled sources &&
      info "(dry-run 이라 APT 소스를 바꾸기 전 기준입니다. 실제 실행에서는 sources 모듈 뒤에 다시 확인합니다)"
  fi
  if (( ${#to_install[@]} == 0 )); then
    (( ${#unavailable[@]} )) || ok "모두 설치되어 있습니다"
    return 0
  fi

  info "설치할 패키지: ${to_install[*]}"

  local sim removals
  sim=$(apt-get -s install "${to_install[@]}" 2>/dev/null || true)
  if grep -qE '^Inst snapd|^Inst gnome-software-plugin-snap' <<<"$sim"; then
    die "설치 과정에 snap 이 끼어 있습니다. 중단합니다 (nosnap 모듈을 먼저 실행하세요)"
  fi
  removals=$(awk '/^Remv / {print $2}' <<<"$sim" | tr '\n' ' ')
  if [[ -n $removals ]]; then
    warn "설치하면 다음 패키지가 제거됩니다: $removals"
    if (( ! DRY_RUN )) && ! confirm "그래도 설치할까요?"; then
      warn "설치를 건너뜁니다"
      return 0
    fi
  fi

  try env DEBIAN_FRONTEND=noninteractive \
          APT_LISTBUGS_FRONTEND=none APT_LISTCHANGES_FRONTEND=none \
          apt-get install -y "${to_install[@]}"
}

# ---------------------------------------------------------------- 테마 이름
accent_gnome() {
  case $ACCENT in
    orange)        echo orange ;;
    blue)          echo blue ;;
    magenta)       echo pink ;;
    olive|sage)    echo green ;;
    prussiangreen) echo teal ;;
    purple)        echo purple ;;
    red)           echo red ;;
    yellow)        echo yellow ;;
    wartybrown)    echo slate ;;
  esac
}

theme_name() {
  local n="Yaru"
  [[ $ACCENT != orange ]] && n+="-$ACCENT"
  (( DARK )) && n+="-dark"
  echo "$n"
}

ext_installed() {
  (( DRY_RUN )) && return 0
  [[ -d /usr/share/gnome-shell/extensions/$1 ]]
}

font_installed() {
  (( DRY_RUN )) && return 0
  have fc-list && fc-list : family | grep -qxF "$1"
}

# 즐겨찾기(Dock) — Ubuntu 순서, 실제로 있는 앱만
favorites() {
  local -a cands=(
    "firefox.desktop org.mozilla.firefox.desktop firefox-esr.desktop"
    "thunderbird.desktop org.mozilla.Thunderbird.desktop"
    "org.gnome.Nautilus.desktop"
    "org.gnome.Rhythmbox3.desktop"
    "libreoffice-writer.desktop"
    "org.gnome.Software.desktop"
    "org.gnome.Yelp.desktop yelp.desktop"
  )
  local group f out=""
  for group in "${cands[@]}"; do
    for f in $group; do
      if [[ -e /usr/share/applications/$f || -e /var/lib/flatpak/exports/share/applications/$f ]]; then
        out+="${out:+, }'$f'"
        break
      fi
    done
  done
  echo "[$out]"
}

# ---------------------------------------------------------------- 설정 목록
# 출력: 스키마<TAB>키<TAB>GVariant 값
gen_settings() {
  local theme shell_theme exts="" e
  theme=$(theme_name)
  shell_theme="Yaru"; (( DARK )) && shell_theme="Yaru-dark"

  for e in "$EXT_APPIND" "$EXT_DING" "$EXT_DOCK" "$EXT_TILING" "$EXT_THEME"; do
    ext_installed "$e" && exts+="${exts:+, }'$e'"
  done

  local t=$'\t'
  cat <<EOF
org.gnome.shell${t}enabled-extensions${t}[$exts]
org.gnome.shell${t}disable-user-extensions${t}false
org.gnome.shell${t}favorite-apps${t}$(favorites)
org.gnome.shell${t}always-show-log-out${t}true
org.gnome.desktop.interface${t}gtk-theme${t}'$theme'
org.gnome.desktop.interface${t}icon-theme${t}'$theme'
org.gnome.desktop.interface${t}cursor-theme${t}'Yaru'
org.gnome.desktop.interface${t}accent-color${t}'$(accent_gnome)'
org.gnome.desktop.interface${t}color-scheme${t}'$( (( DARK )) && echo prefer-dark || echo default )'
org.gnome.desktop.interface${t}enable-hot-corners${t}false
org.gnome.desktop.interface${t}font-antialiasing${t}'rgba'
org.gnome.desktop.sound${t}theme-name${t}'Yaru'
org.gnome.desktop.sound${t}input-feedback-sounds${t}true
org.gnome.desktop.wm.preferences${t}button-layout${t}':minimize,maximize,close'
org.gnome.desktop.wm.preferences${t}action-middle-click-titlebar${t}'lower'
org.gnome.desktop.wm.keybindings${t}show-desktop${t}['<Primary><Super>d', '<Primary><Alt>d', '<Super>d']
org.gnome.desktop.wm.keybindings${t}switch-applications${t}['<Super>Tab']
org.gnome.desktop.wm.keybindings${t}switch-applications-backward${t}['<Shift><Super>Tab']
org.gnome.desktop.wm.keybindings${t}switch-windows${t}['<Alt>Tab']
org.gnome.desktop.wm.keybindings${t}switch-windows-backward${t}['<Shift><Alt>Tab']
org.gnome.mutter${t}attach-modal-dialogs${t}true
org.gnome.mutter${t}edge-tiling${t}true
org.gnome.mutter${t}dynamic-workspaces${t}true
org.gnome.mutter${t}workspaces-only-on-primary${t}true
org.gnome.mutter${t}focus-change-on-pointer-rest${t}true
org.gnome.desktop.peripherals.touchpad${t}tap-to-click${t}true
org.gnome.desktop.peripherals.touchpad${t}click-method${t}'default'
org.gnome.settings-daemon.plugins.power${t}power-button-action${t}'interactive'
org.gtk.Settings.FileChooser${t}sort-directories-first${t}true
org.gtk.Settings.FileChooser${t}startup-mode${t}'cwd'
org.gtk.gtk4.Settings.FileChooser${t}sort-directories-first${t}true
org.gnome.nautilus.preferences${t}open-folder-on-dnd-hover${t}false
org.gnome.nautilus.icon-view${t}default-zoom-level${t}'small'
org.gnome.Terminal.Legacy.Settings${t}theme-variant${t}'dark'
org.gnome.shell.extensions.user-theme${t}name${t}'$shell_theme'
org.gnome.shell.extensions.dash-to-dock${t}disable-overview-on-startup${t}true
org.gnome.shell.extensions.dash-to-dock${t}show-mounts-only-mounted${t}false
org.gnome.shell.extensions.dash-to-dock${t}show-mounts-network${t}true
org.gnome.shell.extensions.dash-to-dock${t}dock-position${t}'LEFT'
org.gnome.shell.extensions.dash-to-dock${t}dock-fixed${t}true
org.gnome.shell.extensions.dash-to-dock${t}intellihide-mode${t}'ALL_WINDOWS'
org.gnome.shell.extensions.dash-to-dock${t}intellihide${t}true
org.gnome.shell.extensions.dash-to-dock${t}icon-size-fixed${t}true
org.gnome.shell.extensions.dash-to-dock${t}custom-theme-shrink${t}true
org.gnome.shell.extensions.dash-to-dock${t}running-indicator-style${t}'DOTS'
org.gnome.shell.extensions.dash-to-dock${t}extend-height${t}true
org.gnome.shell.extensions.dash-to-dock${t}scroll-action${t}'switch-workspace'
org.gnome.shell.extensions.dash-to-dock${t}click-action${t}'focus-or-appspread'
org.gnome.shell.extensions.dash-to-dock${t}shift-click-action${t}'launch'
org.gnome.shell.extensions.dash-to-dock${t}middle-click-action${t}'launch'
org.gnome.shell.extensions.dash-to-dock${t}shift-middle-click-action${t}'minimize'
org.gnome.shell.extensions.ding${t}show-trash${t}false
org.gnome.shell.extensions.ding${t}show-volumes${t}false
org.gnome.shell.extensions.ding${t}start-corner${t}'bottom-right'
org.gnome.shell.extensions.ding${t}arrangeorder${t}'DESCENDINGNAME'
org.gnome.shell.extensions.ding${t}icon-size${t}'small'
EOF

  # 폰트: 설치된 경우에만 (없으면 대체 글꼴로 보기 흉해짐)
  if font_installed "Ubuntu Sans"; then
    printf '%s\t%s\t%s\n' \
      org.gnome.desktop.interface font-name "'Ubuntu Sans 11'" \
      org.gnome.desktop.interface document-font-name "'Sans 11'" \
      org.gnome.desktop.wm.preferences titlebar-font "'Ubuntu Sans Bold 11'" \
      org.gnome.desktop.wm.preferences titlebar-uses-system-font "false"
  else
    warn "Ubuntu Sans 폰트가 없어 글꼴 설정은 건너뜁니다"
  fi
  if font_installed "Ubuntu Sans Mono"; then
    printf '%s\t%s\t%s\n' org.gnome.desktop.interface monospace-font-name "'Ubuntu Sans Mono 11'"
  elif font_installed "Ubuntu Mono"; then
    printf '%s\t%s\t%s\n' org.gnome.desktop.interface monospace-font-name "'Ubuntu Mono 13'"
  fi

  # 배경화면: 받아 둔 경우에만
  local light="$WALL_DIR/warty-final-ubuntu.png" dark="$WALL_DIR/ubuntu-wallpaper-d.png"
  if (( DRY_RUN )) || [[ -f $light ]]; then
    [[ -f $dark ]] || (( DRY_RUN )) || dark=$light
    printf '%s\t%s\t%s\n' \
      org.gnome.desktop.background picture-uri "'file://$light'" \
      org.gnome.desktop.background picture-uri-dark "'file://$dark'" \
      org.gnome.desktop.background picture-options "'zoom'" \
      org.gnome.desktop.screensaver picture-uri "'file://$light'"
  fi
}

# ================================================================ 모듈

mod_nosnap() {
  write_file /etc/apt/preferences.d/no-snap.pref <<'EOF'
# ubuntu-look 가 생성한 파일입니다.
# snapd 와 GNOME 소프트웨어의 snap 플러그인을 절대 설치하지 않습니다.
Package: snapd gnome-software-plugin-snap
Pin: release a=*
Pin-Priority: -10
EOF

  local p found=()
  for p in snapd gnome-software-plugin-snap; do
    pkg_installed "$p" && found+=("$p")
  done
  if (( ${#found[@]} )); then
    warn "이미 설치된 snap 관련 패키지: ${found[*]}"
    if (( DRY_RUN )) || confirm "제거(purge)할까요? 설치된 snap 앱도 함께 사라집니다"; then
      try env DEBIAN_FRONTEND=noninteractive apt-get purge -y "${found[@]}"
      info "남은 데이터는 직접 지우세요: /var/lib/snapd, 각 사용자 홈의 ~/snap"
    fi
  else
    ok "snap 이 설치되어 있지 않습니다"
  fi
}

# APT 소스 파일(표준입력)의 Debian 저장소 항목에 빠진 구성요소를 덧붙여 출력.
# fix_sources 형식(list|sources) 표시파일
#   - 'main' 이 있는 Debian 저장소 항목만 고침:
#     *.debian.org 이거나, 미러(…/debian)인데 배포판 이름이 Debian 코드명(sid, trixie …)인 것
#   - 다른 저장소, cdrom, 'Enabled: no' 항목, 주석은 그대로 둠
#   - Debian 항목을 하나라도 찾으면 표시파일에 기록
fix_sources() {
  awk -v fmt="$1" -v flag="$2" -v want="$APT_WANT_COMPONENTS" '
    # Debian 코드명/별칭 (뒤에 -updates, -security, -backports 등이 붙을 수 있음)
    function debian_suite(suites,   n, a, i, b) {
      n = split(suites, a, /[ \t]+/)
      for (i = 1; i <= n; i++) {
        b = a[i]; sub(/-.*/, "", b)
        if (b ~ /^(sid|unstable|testing|experimental|rc-buggy|buster|bullseye|bookworm|trixie|forky|duke)$/) return 1
      }
      return 0
    }
    function is_debian(uris, suites,   n, a, i) {
      n = split(uris, a, /[ \t]+/)
      for (i = 1; i <= n; i++) {
        if (a[i] ~ /^cdrom:/ || a[i] !~ /\/debian(-security)?\/?$/) continue
        if (a[i] ~ /^[a-z+]+:\/\/([^\/]*\.)?debian\.org(:[0-9]+)?\// || debian_suite(suites)) return 1
      }
      return 0
    }
    # 빠진 구성요소 (" contrib non-free ..."), main 이 없으면 ""
    function missing(comps,   n, a, i, has, out) {
      n = split(comps, a, /[ \t]+/)
      for (i = 1; i <= n; i++) has[a[i]] = 1
      if (!("main" in has)) return ""
      print "1" > flag
      out = ""
      n = split(want, a, " ")
      for (i = 1; i <= n; i++) if (!(a[i] in has)) out = out " " a[i]
      return out
    }
    function flush(   i, l, uris, suites, ci, en, comps, add) {
      uris = ""; suites = ""; ci = 0; en = 1
      for (i = 1; i <= nb; i++) {
        l = buf[i]
        if (l ~ /^[Uu][Rr][Ii][Ss]:/)                 { uris = l; sub(/^[^:]*:[ \t]*/, "", uris) }
        else if (l ~ /^[Ss][Uu][Ii][Tt][Ee][Ss]:/)    { suites = l; sub(/^[^:]*:[ \t]*/, "", suites) }
        else if (l ~ /^[Cc][Oo][Mm][Pp][Oo][Nn][Ee][Nn][Tt][Ss]:/) ci = i
        else if (l ~ /^[Ee][Nn][Aa][Bb][Ll][Ee][Dd]:[ \t]*[Nn][Oo]/) en = 0
      }
      if (ci && en && is_debian(uris, suites)) {
        comps = buf[ci]; sub(/^[^:]*:[ \t]*/, "", comps); sub(/[ \t]+$/, "", comps)
        add = missing(comps)
        if (add != "") { sub(/[ \t]+$/, "", buf[ci]); buf[ci] = buf[ci] add }
      }
      for (i = 1; i <= nb; i++) print buf[i]
      nb = 0
    }
    fmt == "sources" {
      if ($0 ~ /^[ \t]*$/) { flush(); print; next }
      buf[++nb] = $0
      next
    }
    fmt == "list" {
      line = $0
      if (line ~ /^[ \t]*deb(-src)?[ \t]/) {
        body = line; cmt = ""
        if ((p = index(body, "#")) > 0) { cmt = substr(body, p); body = substr(body, 1, p - 1) }
        sub(/[ \t]+$/, "", body)
        rest = body; sub(/^[ \t]*deb(-src)?[ \t]+/, "", rest)
        ok = 1
        if (rest ~ /^\[/) ok = sub(/^\[[^]]*\][ \t]*/, "", rest)
        n = split(rest, f, /[ \t]+/)
        if (ok && n >= 3 && is_debian(f[1], f[2])) {
          comps = ""
          for (i = 3; i <= n; i++) comps = comps " " f[i]
          add = missing(comps)
          if (add != "") line = body add (cmt != "" ? " " cmt : "")
        }
      }
      print line
    }
    END { if (fmt == "sources") flush() }
  '
}

# Debian 항목이 하나도 없을 때(예: DVD 로만 설치) 쓸 기본 소스
default_sources() {
  local c=sid
  if ! grep -qs sid /etc/debian_version; then
    # shellcheck disable=SC1091
    c=$(. /etc/os-release 2>/dev/null; echo "${VERSION_CODENAME:-}")
  fi
  [[ -n $c ]] || return 1
  local comps="main $APT_WANT_COMPONENTS" key=/usr/share/keyrings/debian-archive-keyring.gpg
  echo "# ubuntu-look 가 생성한 파일입니다."
  if [[ $c == sid ]]; then
    printf 'Types: deb\nURIs: http://deb.debian.org/debian/\nSuites: sid\nComponents: %s\nSigned-By: %s\n' "$comps" "$key"
  else
    printf 'Types: deb\nURIs: http://deb.debian.org/debian/\nSuites: %s %s-updates\nComponents: %s\nSigned-By: %s\n\n' "$c" "$c" "$comps" "$key"
    printf 'Types: deb\nURIs: http://security.debian.org/debian-security/\nSuites: %s-security\nComponents: %s\nSigned-By: %s\n' "$c" "$comps" "$key"
  fi
}

apt_update() {
  (( APT_UPDATED )) && return 0
  info "패키지 목록 갱신"
  try apt-get update
  APT_UPDATED=1
}

mod_sources() {
  local d f fmt out flag
  local -a files=() outs=()
  d=$(tmpdir); flag="$d/found"
  for f in /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
    [[ -f $f ]] || continue
    case $f in *.sources) fmt=sources ;; *) fmt=list ;; esac
    out="$d/${#files[@]}"
    fix_sources "$fmt" "$flag" <"$f" >"$out"
    if ! cmp -s "$f" "$out"; then
      files+=("$f"); outs+=("$out")
    fi
  done

  if [[ ! -s $flag ]]; then
    warn "APT 소스에 Debian 공식 저장소가 없습니다 (DVD 로만 설치한 경우 등)"
    out="$d/default.sources"
    if ! default_sources >"$out"; then
      warn "Debian 버전을 알 수 없어 건너뜁니다"
      return 0
    fi
    sed 's/^/      /' "$out"
    if (( DRY_RUN )) || confirm "/etc/apt/sources.list.d/debian.sources 를 위 내용으로 만들까요?"; then
      put_file "$out" /etc/apt/sources.list.d/debian.sources
      APT_UPDATED=0; (( DRY_RUN )) || apt_update
    else
      warn "건너뜁니다. Ubuntu 폰트 등 일부 패키지를 설치할 수 없습니다"
    fi
    return 0
  fi

  if (( ${#files[@]} == 0 )); then
    ok "이미 $APT_WANT_COMPONENTS 가 켜져 있습니다"
    return 0
  fi

  info "Debian 저장소에 '$APT_WANT_COMPONENTS' 를 추가합니다 (Ubuntu 폰트가 non-free 에 있음)"
  local i
  for i in "${!files[@]}"; do
    diff -u "${files[i]}" "${outs[i]}" | sed 's/^/      /' || true
  done
  if (( ! DRY_RUN )) && ! confirm "APT 소스를 이렇게 바꿀까요? (원본은 백업되며 --revert 로 되돌립니다)"; then
    warn "건너뜁니다. Ubuntu 폰트 등 non-free 패키지는 설치되지 않습니다"
    return 0
  fi
  for i in "${!files[@]}"; do
    put_file "${outs[i]}" "${files[i]}"
  done
  APT_UPDATED=0
  (( DRY_RUN )) || apt_update
}

mod_packages() {
  have apt-get || { warn "apt-get 없음 — 건너뜀"; return 0; }
  apt_update
  install_pkgs "${PKGS[@]}"
}

# Microsoft 핵심 글꼴 (Arial, Times New Roman, Verdana 등).
# 패키지는 contrib 에 있고, 설치할 때 글꼴 파일을 인터넷에서 내려받습니다.
# --with-mscorefonts 를 직접 지정한 것을 Microsoft EULA 동의로 보고 미리 답해 둡니다.
mod_mscorefonts() {
  have apt-get || { warn "apt-get 없음 — 건너뜀"; return 0; }
  apt_update
  if pkg_installed ttf-mscorefonts-installer; then
    ok "이미 설치되어 있습니다"
    return 0
  fi
  info "Microsoft 글꼴 사용권(EULA)에 동의한 것으로 설정합니다 (--with-mscorefonts)"
  local answer="ttf-mscorefonts-installer msttcorefonts/accepted-mscorefonts-eula select true"
  if (( DRY_RUN )); then
    printf '    [dry-run] debconf-set-selections <<< "%s"\n' "$answer"
  else
    printf '%s\n' "$answer" | debconf-set-selections || warn "EULA 답을 미리 넣지 못했습니다"
  fi
  info "글꼴 파일을 인터넷에서 내려받습니다 (몇 분 걸릴 수 있음)"
  install_pkgs ttf-mscorefonts-installer
}

mod_apps() {
  info "Ubuntu 기본 앱의 deb 버전을 설치합니다 (snap 아님)"
  install_pkgs "${APP_PKGS[@]}"
}

target_user_ok() {
  (( ! NO_USER )) && [[ -n $TARGET_USER && $TARGET_USER != root ]] &&
    id "$TARGET_USER" >/dev/null 2>&1
}

# 대상 사용자 권한으로 명령 실행 (flatpak 내보내기 경로를 찾을 수 있게 XDG_DATA_DIRS 지정)
as_user() {
  runuser -u "$TARGET_USER" -- env \
    XDG_CURRENT_DESKTOP=GNOME \
    XDG_DATA_DIRS="/var/lib/flatpak/exports/share:/usr/local/share:/usr/share" \
    "$@"
}

mod_flatpak() {
  apt_update
  install_pkgs flatpak gnome-software-plugin-flatpak
  if ! have flatpak && (( ! DRY_RUN )); then
    warn "flatpak 이 설치되지 않아 건너뜁니다"
    return 0
  fi
  try flatpak remote-add --if-not-exists flathub "$FLATHUB_URL"

  # Firefox: deb(--with-apps) 를 쓰면 Flatpak 은 설치하지 않음
  if pkg_installed firefox || module_enabled apps; then
    info "Firefox deb 를 사용하므로 Flathub Firefox 는 설치하지 않습니다"
    return 0
  fi
  if (( ! DRY_RUN )) && flatpak info --system "$FF_FLATPAK" >/dev/null 2>&1; then
    ok "Flathub Firefox 가 이미 설치되어 있습니다"
  else
    info "Flathub 에서 Firefox 를 내려받아 설치합니다"
    try flatpak install --system -y --noninteractive flathub "$FF_FLATPAK"
  fi
  if (( ! DRY_RUN )) && ! flatpak info --system "$FF_FLATPAK" >/dev/null 2>&1; then
    warn "Firefox Flatpak 이 없어 기본 브라우저 설정은 건너뜁니다"
    return 0
  fi
  target_user_ok || { info "대상 사용자가 없어 Firefox 사용자 설정은 건너뜁니다"; return 0; }
  firefox_flatpak_user
}

# Firefox Flatpak 의 사용자 설정: 비트맵 글꼴 끄기, 기본 브라우저로 지정
firefox_flatpak_user() {
  local home dir conf
  home=$(getent passwd "$TARGET_USER" | cut -d: -f6)
  dir="$home/.var/app/$FF_FLATPAK/config/fontconfig"
  conf="$dir/fonts.conf"

  # 사용자 홈 안의 파일은 사용자 권한으로 만듦 (root 소유 폴더가 생기지 않게)
  if (( DRY_RUN )); then
    printf '    [dry-run] %s 작성 (비트맵 글꼴 끄기, 사용자 %s)\n' "$conf" "$TARGET_USER"
  elif [[ -e $conf ]]; then
    ok "이미 있음: $conf"
  else
    as_user mkdir -p "$dir"
    # shellcheck disable=SC2016  # $1 은 sh 안에서 풀림
    as_user sh -c 'cat >"$1"' sh "$conf" <<'EOF'
<?xml version='1.0'?>
<!DOCTYPE fontconfig SYSTEM 'fonts.dtd'>
<!-- ubuntu-look 가 생성한 파일입니다. Firefox Flatpak 에서 비트맵 글꼴을 쓰지 않습니다. -->
<fontconfig>
  <selectfont><rejectfont><pattern>
    <patelt name="scalable"><bool>false</bool></patelt>
  </pattern></rejectfont></selectfont>
</fontconfig>
EOF
    manifest_add FILE "$conf" NEW
    ok "작성: $conf"
  fi

  if ! have xdg-settings; then
    info "xdg-settings 가 없어 기본 브라우저 설정은 건너뜁니다 (xdg-utils 패키지)"
    return 0
  fi
  local want="$FF_FLATPAK.desktop" cur rec="$STATE_DIR/browser-$TARGET_USER"
  if (( DRY_RUN )); then
    printf '    [dry-run] %s 의 기본 브라우저를 %s 로 지정\n' "$TARGET_USER" "$want"
    return 0
  fi
  cur=$(as_user xdg-settings get default-web-browser 2>/dev/null || true)
  if [[ $cur == "$want" ]]; then
    ok "기본 브라우저가 이미 Firefox Flatpak 입니다"
    return 0
  fi
  # 처음 바꿀 때의 값만 기록 (--revert 때 되돌림)
  if [[ ! -f $rec ]]; then
    mkdir -p "$STATE_DIR"
    printf '%s\n' "$cur" >"$rec"
  fi
  if as_user xdg-settings set default-web-browser "$want"; then
    ok "기본 브라우저: Firefox (Flatpak)"
  else
    warn "기본 브라우저를 바꾸지 못했습니다"
  fi
}

mod_wallpaper() {
  if [[ -f $WALL_DIR/warty-final-ubuntu.png ]]; then
    ok "배경화면이 이미 있습니다: $WALL_DIR"
    return 0
  fi
  if ! have curl; then
    info "curl 이 없어 먼저 설치합니다"
    apt_update
    install_pkgs curl ca-certificates
    have curl || (( DRY_RUN )) || { warn "curl 을 설치하지 못해 배경화면은 건너뜁니다"; return 0; }
  fi

  local listing deb
  info "Ubuntu 배경화면 패키지 찾는 중: $WALL_POOL"
  listing=$(curl -fsSL --connect-timeout 20 --max-time 120 --retry 3 "$WALL_POOL" 2>/dev/null || true)
  # 최신 LTS(짝수 해 .04) 버전을 우선 사용 — 개발 버전은 배경화면이 아직 바뀌는 중일 수 있음
  deb=$(grep -oE 'ubuntu-wallpapers_[0-9]*[02468]\.04\.[0-9.]*_all\.deb' <<<"$listing" | sort -uV | tail -n1 || true)
  [[ -n $deb ]] || deb=$(grep -oE 'ubuntu-wallpapers_[0-9][0-9.]*_all\.deb' <<<"$listing" | sort -uV | tail -n1 || true)
  if [[ -z $deb ]]; then
    warn "배경화면 목록을 가져오지 못했습니다 — 건너뜀 (나중에 다시 실행하면 됩니다)"
    return 0
  fi
  info "최신 패키지: $deb"

  if (( DRY_RUN )); then
    run curl -fL -o "<임시폴더>/$deb" "$WALL_POOL$deb"
    info "그림 파일만 추출해 $WALL_DIR 에 설치 (패키지 자체는 설치하지 않음)"
    return 0
  fi

  # 내려받은 파일은 별도 빈 폴더에서만 다룸
  local dl ex
  dl=$(tmpdir); ex=$(tmpdir)
  if ! curl -fL --connect-timeout 20 --max-time 600 --retry 3 -o "$dl/$deb" "$WALL_POOL$deb"; then
    warn "다운로드 실패 — 건너뜀"
    return 0
  fi
  if ! dpkg-deb -I "$dl/$deb" >/dev/null 2>&1; then
    warn "올바른 .deb 가 아닙니다 — 건너뜀"
    return 0
  fi
  dpkg-deb -x "$dl/$deb" "$ex"

  local name src n=0
  for name in warty-final-ubuntu.png ubuntu-wallpaper-d.png; do
    src="$ex/usr/share/backgrounds/$name"
    # 심볼릭 링크는 다른 패키지를 가리키므로 실제 파일만 사용
    if [[ -f $src && ! -L $src && $(head -c 4 "$src" | od -An -tx1 | tr -d ' \n') == 89504e47 ]]; then
      put_file "$src" "$WALL_DIR/$name"
      n=$((n + 1))
    fi
  done
  if (( n == 0 )); then
    warn "패키지 안에서 배경화면을 찾지 못했습니다"
    return 0
  fi
  [[ -f $ex/usr/share/doc/ubuntu-wallpapers/copyright ]] &&
    put_file "$ex/usr/share/doc/ubuntu-wallpapers/copyright" /usr/share/doc/ubuntu-look-wallpapers/copyright

  # GNOME 설정 > 모양 에 표시
  write_file /usr/share/gnome-background-properties/ubuntu-look.xml <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE wallpapers SYSTEM "gnome-wp-list.dtd">
<wallpapers>
  <wallpaper deleted="false">
    <name>Ubuntu</name>
    <filename>$WALL_DIR/warty-final-ubuntu.png</filename>
    <filename-dark>$WALL_DIR/ubuntu-wallpaper-d.png</filename-dark>
    <options>zoom</options>
    <shade_type>solid</shade_type>
    <pcolor>#2c001e</pcolor>
    <scolor>#2c001e</scolor>
  </wallpaper>
</wallpapers>
EOF
  info "배경화면 라이선스(CC-BY-SA 등): /usr/share/doc/ubuntu-look-wallpapers/copyright"
}

# Ctrl+Alt+T 로 터미널 열기.
# GNOME 의 '사용자 지정 단축키'는 경로가 있는 스키마라서 gschema override 로는
# 기본값을 줄 수 없습니다. 그래서 새 사용자용 기본값은 dconf 시스템 DB 에 넣고,
# 현재 사용자에게는 user 모듈이 gsettings 로 적용합니다.
mod_terminal() {
  write_file "$TERM_LAUNCHER" 0755 <<'LAUNCHER'
#!/bin/sh
# ubuntu-look 가 생성한 파일입니다.
# Ctrl+Alt+T 로 새 터미널 창을 엽니다. 기본 터미널(xdg-terminal-exec)이 있으면
# 그것을 쓰고, 없으면 설치된 터미널을 차례로 찾습니다.
if command -v xdg-terminal-exec >/dev/null 2>&1; then
  exec xdg-terminal-exec "$@"
fi
if command -v ptyxis >/dev/null 2>&1; then
  exec ptyxis --new-window "$@"
fi
for t in kgx gnome-terminal x-terminal-emulator xterm; do
  if command -v "$t" >/dev/null 2>&1; then
    exec "$t" "$@"
  fi
done
if command -v notify-send >/dev/null 2>&1; then
  notify-send "터미널을 찾을 수 없습니다" "예: sudo apt install gnome-console"
fi
exit 1
LAUNCHER

  # 새 사용자 기본값 (dconf 시스템 DB). 사용자가 직접 정한 값이 있으면 그쪽이 우선.
  if [[ -f $DCONF_PROFILE ]] && ! grep -qx 'system-db:local' "$DCONF_PROFILE"; then
    warn "$DCONF_PROFILE 에 'system-db:local' 이 없어 새 사용자 기본값은 건너뜁니다"
    return 0
  fi
  if [[ ! -f $DCONF_PROFILE ]]; then
    printf 'user-db:user\nsystem-db:local\n' | write_file "$DCONF_PROFILE"
  fi
  write_file "$DCONF_KEYFILE" <<EOF
# ubuntu-look 가 생성한 파일입니다. Ctrl+Alt+T 로 터미널 열기 (새 사용자 기본값)
[$KB_DIR]
custom-keybindings=['$KB_PATH']

[${KB_PATH:1:${#KB_PATH}-2}]
name='$KB_NAME'
command='$TERM_LAUNCHER'
binding='$KB_BINDING'
EOF

  if have dconf; then
    try dconf update
  elif (( ! DRY_RUN )); then
    warn "dconf 명령이 없습니다 (dconf-cli 패키지). 'sudo dconf update' 후 새 사용자에게 적용됩니다"
  fi
}

# 현재 사용자에게 적용할 Ctrl+Alt+T 설정 (작업<TAB>스키마<TAB>키<TAB>값)
# 단축키 내용을 먼저 넣고, 마지막에 목록에 추가해야 바로 동작합니다.
gen_terminal_user() {
  if [[ ! -x $TERM_LAUNCHER ]]; then
    (( DRY_RUN )) && module_enabled terminal || return 0
  fi
  local t=$'\t' rs="$KB_SCHEMA.custom-keybinding:$KB_PATH"
  cat <<EOF
set${t}$rs${t}name${t}'$KB_NAME'
set${t}$rs${t}command${t}'$TERM_LAUNCHER'
set${t}$rs${t}binding${t}'$KB_BINDING'
add${t}$KB_SCHEMA${t}custom-keybindings${t}['$KB_PATH']
EOF
}

mod_defaults() {
  local data
  data=$(gen_settings)

  local f
  f=$(tmpdir)/override
  awk -F'\t' '
    BEGIN { print "# ubuntu-look 가 생성한 파일입니다. Ubuntu 26.04 기본값을 옮겨 왔습니다.\n" }
    !($1 in seen) { order[++n] = $1; seen[$1] = 1 }
    { kv[$1] = kv[$1] $2 "=" $3 "\n" }
    END { for (i = 1; i <= n; i++) printf "[%s]\n%s\n", order[i], kv[order[i]] }
  ' <<<"$data" >"$f"
  put_file "$f" "$OVERRIDE" 1

  if (( WRITE_CHANGED )); then
    if have glib-compile-schemas; then
      # 없는 스키마/키는 경고만 내고 무시됨
      run glib-compile-schemas /usr/share/glib-2.0/schemas/ 2>&1 |
        grep -v '^$' | sed 's/^/    /' || true
      ok "시스템 기본값 갱신 (새 사용자와 로그인 화면에 적용)"
    else
      warn "glib-compile-schemas 없음"
    fi
  fi
}

# 사용자 세션에서 gsettings 를 실행하는 작은 스크립트
write_user_runner() {
  cat >"$1" <<'RUNNER'
#!/usr/bin/env bash
# 입력: 작업<TAB>스키마<TAB>키<TAB>값   (작업 = set | add | del | reset)
# REC 가 지정되면 바꾸기 전 값을 기록
set -u

# 사용자 DB 만 보는 dconf 프로필. 사용자가 직접 정한 값인지 확인하는 데 씀.
# (gsettings get 은 시스템 기본값까지 섞어서 보여 주므로 구분할 수 없음)
UP=$(mktemp)
echo 'user-db:user' >"$UP"
trap 'rm -f "$UP"' EXIT

# 스키마의 dconf 경로. 경로가 붙은 스키마(id:path)는 그 경로를 그대로 사용.
schema_path() {
  case $1 in *:*) echo "${1#*:}"; return ;; esac
  grep -hoE "<schema [^>]*id=\"$1\"[^>]*>" /usr/share/glib-2.0/schemas/*.gschema.xml 2>/dev/null |
    grep -oE 'path="[^"]+"' | head -n1 | cut -d'"' -f2
}

# 바꾸기 전 상태 기록: 사용자가 정한 값이면 그 값, 아니면 reset
record() {
  local s=$1 k=$2 cur=$3 p uv
  awk -F'\t' -v s="$s" -v k="$k" '$2==s && $3==k {f=1} END {exit !f}' "$REC" && return 0
  p=$(schema_path "$s")
  if [[ -n $p ]] && command -v dconf >/dev/null 2>&1; then
    uv=$(DCONF_PROFILE=$UP dconf read "$p$k" 2>/dev/null)
    if [[ -z $uv ]]; then
      printf 'reset\t%s\t%s\t-\n' "$s" "$k" >>"$REC"
    else
      printf 'set\t%s\t%s\t%s\n' "$s" "$k" "$uv" >>"$REC"
    fi
  else
    printf 'set\t%s\t%s\t%s\n' "$s" "$k" "$cur" >>"$REC"
  fi
}
items() {
  sed -e 's/^@as //' -e 's/^\[//' -e 's/\]$//' <<<"$1" | tr ',' '\n' |
    sed -e "s/^ *'//" -e "s/' *\$//" | grep -v '^$'
}
to_list() {
  local out="" x
  while IFS= read -r x; do out+="${out:+, }'$x'"; done
  echo "[$out]"
}
while IFS=$'\t' read -r op s k v; do
  [[ -z $op ]] && continue
  if ! gsettings range "$s" "$k" >/dev/null 2>&1; then
    echo "  ! 이 시스템에 없는 설정이라 건너뜀: $s $k"
    continue
  fi
  if [[ $op == reset ]]; then
    gsettings reset "$s" "$k" || echo "  ! 초기화 실패: $s $k"
    continue
  fi
  cur=$(gsettings get "$s" "$k")
  # 처음 바꿀 때의 상태만 기록 (다시 실행해도 원래 값이 유지되도록)
  [[ -n ${REC:-} ]] && record "$s" "$k" "$cur"
  case $op in
    set) new=$v ;;
    add) new=$( { items "$cur"; items "$v"; } | awk '!seen[$0]++' | to_list ) ;;
    del) new=$( items "$cur" | grep -vxF -f <(items "$v"; echo '#') | to_list ) ;;
  esac
  gsettings set "$s" "$k" "$new" || echo "  ! 설정 실패: $s $k = $new"
done <"$DATA"
RUNNER
}

# 사용자 계정으로 runner 실행: user_apply 데이터파일 [기록파일]
user_apply() {
  local data=$1 rec=${2:-} user=$TARGET_USER uid work
  uid=$(id -u "$user")
  work=$(tmpdir)
  chmod 755 "$TMP_ROOT" "$work"
  write_user_runner "$work/runner.sh"
  cp "$data" "$work/data.tsv"
  chmod 644 "$work/runner.sh" "$work/data.tsv"
  local -a envs=("DATA=$work/data.tsv")
  if [[ -n $rec ]]; then
    install -m 666 /dev/null "$work/rec.tsv"
    [[ -f $rec ]] && cat "$rec" >"$work/rec.tsv"
    envs+=("REC=$work/rec.tsv")
  fi

  if [[ -S /run/user/$uid/bus ]]; then
    runuser -u "$user" -- env "${envs[@]}" \
      XDG_RUNTIME_DIR="/run/user/$uid" \
      DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" \
      bash "$work/runner.sh"
  elif have dbus-run-session; then
    info "$user 가 로그인해 있지 않아 임시 세션으로 저장합니다"
    runuser -u "$user" -- env "${envs[@]}" dbus-run-session -- bash "$work/runner.sh"
  else
    warn "$user 의 D-Bus 세션이 없습니다. 로그인한 상태에서 다시 실행하세요"
    return 1
  fi

  if [[ -n $rec ]]; then
    mkdir -p "$STATE_DIR"
    install -m 600 "$work/rec.tsv" "$rec"
  fi
}

mod_user() {
  if (( NO_USER )); then info "--no-user — 건너뜀"; return 0; fi
  if [[ -z $TARGET_USER || $TARGET_USER == root ]]; then
    warn "적용할 사용자를 모르겠습니다. 'sudo' 로 실행하거나 --user=이름 을 지정하세요"
    return 0
  fi
  id "$TARGET_USER" >/dev/null 2>&1 || die "사용자 없음: $TARGET_USER"
  have gsettings || (( DRY_RUN )) || { warn "gsettings 없음 — 건너뜀"; return 0; }

  # 확장 목록은 덮어쓰지 않고 '추가', 꺼 둔 목록에서는 '제거'
  local data
  data=$(gen_settings | awk -F'\t' -v OFS='\t' '
    $1 == "org.gnome.shell" && $2 == "enabled-extensions" {
      print "add", $1, $2, $3
      print "del", $1, "disabled-extensions", $3
      next
    }
    { print "set", $1, $2, $3 }')
  local term
  term=$(gen_terminal_user)
  [[ -n $term ]] && data+=$'\n'"$term"

  if (( DRY_RUN )); then
    info "[dry-run] 사용자 '$TARGET_USER' 에게 적용할 설정:"
    awk -F'\t' '{ printf "      %s %s %s = %s\n", $1, $2, $3, $4 }' <<<"$data"
    return 0
  fi

  local f restore="$STATE_DIR/user-$TARGET_USER.tsv"
  f=$(tmpdir)/data.tsv
  printf '%s\n' "$data" >"$f"
  # 이미 기록된 키는 처음 값을 유지하고, 새로 추가된 키만 기록
  user_apply "$f" "$restore"
  ok "사용자 '$TARGET_USER' 에 적용 완료"
  [[ -n $term ]] && info "Ctrl+Alt+T: 터미널 열기 (설정 > 키보드 > 사용자 지정 단축키 에서 바꿀 수 있음)"
  return 0
}

# ================================================================ 되돌리기

do_revert() {
  log "변경 사항 되돌리기"

  local restore u
  for restore in "$STATE_DIR"/user-*.tsv; do
    [[ -f $restore ]] || continue
    u=${restore##*/user-}; u=${u%.tsv}
    if id "$u" >/dev/null 2>&1 && (( ! DRY_RUN )); then
      TARGET_USER=$u
      if user_apply "$restore"; then
        mv "$restore" "$restore.reverted"
        ok "사용자 '$u' 설정 복원"
      fi
    else
      run echo "사용자 '$u' 설정 복원"
    fi
  done

  local rec old
  for rec in "$STATE_DIR"/browser-*; do
    [[ -f $rec && $rec != *.reverted ]] || continue
    u=${rec##*/browser-}
    old=$(head -n1 "$rec")
    if [[ -z $old ]]; then
      info "사용자 '$u' 의 이전 기본 브라우저 기록이 비어 있어 그대로 둡니다"
    elif id "$u" >/dev/null 2>&1 && (( ! DRY_RUN )) && have xdg-settings; then
      TARGET_USER=$u
      if as_user xdg-settings set default-web-browser "$old"; then
        mv "$rec" "$rec.reverted"
        ok "사용자 '$u' 기본 브라우저 복원: $old"
      fi
    else
      run echo "사용자 '$u' 기본 브라우저 복원: $old"
    fi
  done

  if [[ -f $MANIFEST ]]; then
    local type key val
    while IFS=$'\t' read -r type key val; do
      [[ $type == FILE ]] || continue
      if [[ $val == NEW ]]; then
        run rm -f "$key" && ok "삭제: $key"
      elif [[ -e $val ]]; then
        run cp -a "$val" "$key" && ok "복원: $key"
      fi
    done < <(tac "$MANIFEST")
    (( DRY_RUN )) || mv "$MANIFEST" "$MANIFEST.reverted.$(date +%Y%m%d-%H%M%S)"
    run rmdir --ignore-fail-on-non-empty "$WALL_DIR" 2>/dev/null || true
  else
    warn "파일 변경 기록이 없습니다"
  fi

  have glib-compile-schemas && try glib-compile-schemas /usr/share/glib-2.0/schemas/
  have dconf && [[ -d /etc/dconf/db/local.d ]] && try dconf update
  ok "완료. 설치한 패키지와 Flatpak 앱은 남아 있습니다. 로그아웃 후 다시 로그인하세요."
  info "snap 차단도 해제되었습니다 (/etc/apt/preferences.d/no-snap.pref 삭제)"
  info "APT 소스를 바꿨다면 원래대로 되돌렸습니다. 'sudo apt-get update' 를 실행하세요"
}

# ================================================================ 시작

usage() {
  cat <<EOF
$SELF $VERSION — Debian sid GNOME 을 Ubuntu 처럼 (snap 없이)

사용법: sudo ./$SELF [옵션]

  --dry-run            변경 없이 할 일만 표시 (root 불필요)
  --revert             되돌리기
  --accent=색          Yaru 강조색 (기본 orange)
                       orange blue magenta olive prussiangreen purple red sage wartybrown yellow
  --dark               어두운 테마
  --user=이름          설정을 적용할 사용자 (기본: sudo 를 실행한 사용자)
  --no-user            시스템 기본값만 바꾸고 현재 사용자는 건드리지 않음
  --with-apps          Ubuntu 기본 앱(deb) 설치: Firefox, Thunderbird, Rhythmbox, LibreOffice Writer...
  --with-flatpak       snap 대신 Flatpak + Flathub 설정, Flathub 에서 Firefox 설치
  --with-mscorefonts   Microsoft 핵심 글꼴 설치 (Microsoft EULA 에 동의하는 것으로 처리)
  --skip=모듈,...      건너뛸 모듈
  --only=모듈,...      이 모듈만 실행
  -y, --yes            확인 질문 없이 진행
  --force              Debian sid 가 아니어도 진행
  -h, --help

모듈: $ALL_MODULES
      (mscorefonts, apps, flatpak 은 선택)

예시:
  sudo ./$SELF --dry-run
  sudo ./$SELF
  sudo ./$SELF --accent=blue --dark --with-flatpak
  sudo ./$SELF --revert
EOF
}

parse_args() {
  local a m
  for a in "$@"; do
    case $a in
      --dry-run)       DRY_RUN=1 ;;
      --revert)        MODE=revert ;;
      --accent=*)      ACCENT=${a#*=} ;;
      --dark)          DARK=1 ;;
      --user=*)        TARGET_USER=${a#*=} ;;
      --no-user)       NO_USER=1 ;;
      --with-apps)     EXTRA+=",apps" ;;
      --with-flatpak)  EXTRA+=",flatpak" ;;
      --with-mscorefonts) EXTRA+=",mscorefonts" ;;
      --skip=*)        SKIP=${a#*=} ;;
      --only=*)        ONLY=${a#*=} ;;
      -y|--yes)        ASSUME_YES=1 ;;
      --force)         FORCE=1 ;;
      -h|--help)       usage; exit 0 ;;
      *)               usage >&2; die "알 수 없는 옵션: $a" ;;
    esac
  done
  for m in ${SKIP//,/ } ${ONLY//,/ }; do
    [[ " $ALL_MODULES " == *" $m "* ]] || die "알 수 없는 모듈: $m"
  done
  [[ -n $(accent_gnome) ]] || die "알 수 없는 강조색: $ACCENT"
}

check_system() {
  if grep -qs sid /etc/debian_version; then
    ok "OS: Debian $(cat /etc/debian_version)"
  elif (( FORCE )); then
    warn "Debian sid 가 아닙니다 (--force 로 계속)"
  else
    die "Debian sid 가 아닙니다. 그래도 실행하려면 --force"
  fi

  if pkg_installed gnome-shell; then
    ok "GNOME Shell $(dpkg-query -W -f='${Version}' gnome-shell)"
  elif (( DRY_RUN || FORCE )); then
    warn "gnome-shell 이 설치되어 있지 않습니다"
  else
    die "GNOME 이 필요합니다: sudo apt install gnome-core"
  fi

  if have snap; then
    warn "snap 명령이 있습니다 — nosnap 모듈이 제거를 제안합니다"
  fi
}

main() {
  parse_args "$@"
  TMP_ROOT=$(mktemp -d)
  (( EUID == 0 || DRY_RUN )) || die "root 권한이 필요합니다: sudo ./$SELF  (미리보기는 --dry-run)"

  if [[ $MODE == revert ]]; then
    do_revert
    exit 0
  fi

  log "확인"
  check_system

  local m plan=()
  for m in $ALL_MODULES; do
    module_enabled "$m" && plan+=("$m")
  done
  info "실행할 모듈: ${plan[*]}"
  info "테마: $(theme_name), 강조색: $ACCENT, 대상 사용자: ${TARGET_USER:-없음}"
  (( DRY_RUN )) && info "dry-run 모드: 아무것도 변경하지 않습니다"

  if (( ! DRY_RUN )) && ! confirm "진행할까요?"; then
    die "취소했습니다"
  fi

  for m in "${plan[@]}"; do
    log "[$m]"
    "mod_$m"
  done

  log "완료"
  info "로그아웃 후 다시 로그인해야 확장(Dock 등)이 켜집니다 (Wayland 에서는 셸 재시작 불가)."
  info "세부 조정: 'GNOME 기능 개선(gnome-tweaks)', '확장 관리자(Extension Manager)'"
  info "Yaru 셸 테마가 GNOME 버전과 맞지 않아 어색하면 User Themes 확장만 끄세요."
  (( DRY_RUN )) || info "되돌리기: sudo ./$SELF --revert"
}

main "$@"
