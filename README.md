# Make Debian look like Ubuntu

Debian sid(unstable)의 GNOME 데스크톱을 Ubuntu처럼 꾸미는 스크립트입니다.
**snap은 전혀 사용하지 않으며**, 앞으로도 설치되지 않도록 APT에서 차단합니다.

설정 값은 Ubuntu 26.04가 실제로 쓰는 기본값을 그대로 옮겼습니다.

- `ubuntu-settings` 26.04.6 (`debian/ubuntu-settings.gsettings-override`)
- `gnome-shell-extension-ubuntu-dock` 102ubuntu1 (`schemas/10_ubuntu-dock.gschema.override`)

필요한 패키지는 모두 Debian 공식 저장소에 있는 것을 사용합니다.

## 바뀌는 것

| 항목 | 내용 |
|---|---|
| snap 차단 | `snapd`, `gnome-software-plugin-snap` 설치 금지 (APT pin). 이미 설치되어 있으면 제거할지 물어봄 |
| APT 소스 | Debian 저장소에 `contrib non-free non-free-firmware`를 자동으로 추가 (Ubuntu 폰트가 non-free에 있음) |
| 테마 | Yaru 테마 (창, 아이콘, 커서, 소리, 셸), 주황 강조색 |
| 폰트 | Ubuntu Sans 11, Ubuntu Sans Mono 11, 창 제목 Ubuntu Sans Bold 11. Noto 컬러 이모지, Liberation 글꼴도 설치 |
| Dock | 왼쪽에 고정, 화면 높이 전체, 실행 중 앱은 점 표시, 클릭하면 창 펼치기 (Ubuntu Dock과 같은 설정) |
| 확장 | AppIndicator(트레이 아이콘), 바탕화면 아이콘(오른쪽 아래부터), Tiling Assistant(창 타일링), User Themes |
| 창 | 최소화·최대화·닫기 버튼, 핫코너 끔, 터치패드 탭 클릭 |
| 단축키 | Ctrl+Alt+T 터미널, Super+Tab 앱 전환, Alt+Tab 창 전환, Super+D 바탕화면 보기 등 (아래 표) |
| 배경화면 | Ubuntu 공식 배경화면 |

### 단축키

| 단축키 | 동작 | 출처 |
|---|---|---|
| Ctrl+Alt+T | 새 터미널 창 열기 | 이 스크립트 (`terminal` 모듈) |
| Super+D, Ctrl+Super+D, Ctrl+Alt+D | 바탕화면 보기 | Ubuntu 기본 설정 |
| Super+Tab / Shift+Super+Tab | 앱 전환 | Ubuntu 기본 설정 |
| Alt+Tab / Shift+Alt+Tab | 창 전환 (Debian 기본은 앱 전환) | Ubuntu 기본 설정 |
| Super+← / Super+→ / Super+↑ | 왼쪽 절반 / 오른쪽 절반 / 최대화 | Tiling Assistant |
| Super+숫자패드 1~9 | 4분할·절반 배치 | Tiling Assistant |
| Super+1~9 | Dock의 앱 실행·전환 | GNOME / Dock |
| Super+L, Super+A, Super+V, PrintScreen | 잠금, 앱 목록, 알림, 스크린샷 | GNOME 기본 (Debian과 Ubuntu가 같음) |

Ctrl+Alt+T는 GNOME 설정 > 키보드 > 사용자 지정 단축키에 "터미널"로 등록되므로 거기서 바꿀 수 있습니다.
터미널은 `xdg-terminal-exec`가 있으면 그것을 쓰고, 없으면 Ptyxis, GNOME Console(`kgx`),
GNOME Terminal, `x-terminal-emulator`, xterm 순서로 찾습니다.

## 요구 사항

- Debian sid (다른 버전은 `--force`로 실행할 수 있지만 시험하지 않았습니다)
- GNOME (`sudo apt install gnome-core`)
- 인터넷 연결 (패키지, 배경화면, Flatpak 앱을 내려받습니다)

Ubuntu 폰트는 Debian의 `non-free`에 있습니다. APT 소스에 `contrib`/`non-free`가 없으면
`sources` 모듈이 바뀔 내용을 보여 주고 물어본 뒤 자동으로 추가합니다 (`-y`면 묻지 않음).
직접 하려면 Components를 다음처럼 바꾸면 됩니다.

```
Components: main contrib non-free non-free-firmware
```

## 사용법

```bash
git clone https://github.com/amane1234/Make-Debian-look-like-Ubuntu.git
```

```bash
cd Make-Debian-look-like-Ubuntu
```

먼저 무엇이 바뀌는지 미리 봅니다. 아무것도 변경하지 않습니다.

```bash
sudo ./ubuntu-look.sh --dry-run
```

적용합니다.

```bash
sudo ./ubuntu-look.sh
```

적용한 뒤 **로그아웃했다가 다시 로그인**하세요. Wayland에서는 셸을 재시작할 수 없어서
Dock 등 확장은 다시 로그인해야 켜집니다.

### 옵션

| 옵션 | 설명 |
|---|---|
| `--dry-run` | 변경 없이 할 일만 표시 |
| `--revert` | 이 스크립트가 바꾼 것을 되돌림 |
| `--accent=색` | Yaru 강조색. `orange`(기본) `blue` `magenta` `olive` `prussiangreen` `purple` `red` `sage` `wartybrown` `yellow` |
| `--dark` | 어두운 테마 |
| `--user=이름` | 설정을 적용할 사용자 (기본: `sudo`를 실행한 사용자) |
| `--no-user` | 시스템 기본값만 바꾸고 현재 사용자 설정은 건드리지 않음 |
| `--with-apps` | Ubuntu 기본 앱의 deb 버전 설치: Firefox, Thunderbird, Rhythmbox, LibreOffice Writer, GNOME 소프트웨어, 도움말 |
| `--with-flatpak` | snap 대신 Flatpak + Flathub + GNOME 소프트웨어 연동. Flathub에서 Firefox를 내려받아 기본 브라우저로 지정 |
| `--with-mscorefonts` | Microsoft 핵심 글꼴(Arial, Times New Roman 등) 설치. 이 옵션을 주면 Microsoft EULA에 동의한 것으로 처리합니다 |
| `--skip=모듈,...` | 지정한 모듈 건너뛰기 |
| `--only=모듈,...` | 지정한 모듈만 실행 |
| `-y`, `--yes` | 확인 질문 없이 진행 |
| `--force` | Debian sid가 아니어도 진행 |

예시:

```bash
sudo ./ubuntu-look.sh --accent=blue --dark --with-flatpak
```

```bash
sudo ./ubuntu-look.sh --skip=wallpaper
```

### 모듈

| 모듈 | 기본 실행 | 내용 |
|---|---|---|
| `nosnap` | O | snap 차단 |
| `sources` | O | APT 소스에 `contrib non-free non-free-firmware` 추가 |
| `packages` | O | Yaru 테마, Ubuntu 폰트, GNOME 확장, gnome-tweaks, Extension Manager, curl 설치 |
| `mscorefonts` | `--with-mscorefonts` | Microsoft 핵심 글꼴 (`ttf-mscorefonts-installer`가 인터넷에서 내려받음) |
| `wallpaper` | O | Ubuntu 배경화면 설치 |
| `defaults` | O | 시스템 기본값 변경 (새 사용자, 로그인 화면) |
| `terminal` | O | Ctrl+Alt+T 터미널 단축키 |
| `user` | O | 현재 사용자 계정에 같은 설정 적용 (Ctrl+Alt+T 포함) |
| `apps` | `--with-apps` | Ubuntu 기본 앱 (deb) |
| `flatpak` | `--with-flatpak` | Flatpak + Flathub, Flathub Firefox (`--with-apps`로 deb Firefox를 쓰면 설치하지 않음) |

## 동작 방식

- **APT 소스**: `/etc/apt/sources.list`, `sources.list.d/*.list`(한 줄 형식), `sources.list.d/*.sources`(deb822 형식)에서
  `main`이 있는 Debian 저장소 항목에만 빠진 구성요소를 덧붙입니다. `*.debian.org`이거나,
  미러(`…/debian`)이면서 배포판 이름이 Debian 코드명(`sid`, `trixie` 등)인 항목이 대상입니다.
  다른 저장소, cdrom, `Enabled: no` 항목, 주석은 건드리지 않습니다. 원본은 백업했다가 `--revert` 때 복원합니다.
  Debian 저장소가 하나도 없으면(DVD로만 설치한 경우) `sources.list.d/debian.sources`를 새로 만들지 물어봅니다.
- **Flathub Firefox**: 시스템 전체(`--system`)에 설치하고, 대상 사용자의
  `~/.var/app/org.mozilla.firefox/config/fontconfig/fonts.conf`에 비트맵 글꼴을 끄는 설정을 넣습니다
  (사용자 권한으로 작성). 기본 브라우저를 바꾸기 전 값은 `/var/lib/ubuntu-look/browser-<이름>`에 기록합니다.
  Dock에는 deb Firefox, Flatpak Firefox, Firefox ESR 순서로 있는 것을 넣습니다.
- **시스템 기본값**: Ubuntu와 같은 방식으로
  `/usr/share/glib-2.0/schemas/90_ubuntu-look.gschema.override`를 만들고 스키마를 다시 컴파일합니다.
  새 사용자와 로그인 화면에 적용됩니다.
- **현재 사용자**: 이미 자기 설정이 있는 사용자는 시스템 기본값이 보이지 않으므로,
  같은 값을 `gsettings`로 직접 적용합니다. 바꾸기 전 상태는
  `/var/lib/ubuntu-look/user-<이름>.tsv`에 기록해 두었다가 `--revert` 때 되돌립니다.
  사용자가 직접 정해 둔 값은 그 값으로, 정한 적 없는 값은 기본값으로 되돌립니다.
  켜져 있던 GNOME 확장 목록과 사용자 지정 단축키 목록은 덮어쓰지 않고 추가만 합니다.
- **Ctrl+Alt+T**: GNOME의 사용자 지정 단축키는 gschema override로 기본값을 줄 수 없어서,
  새 사용자용 기본값은 dconf 시스템 DB(`/etc/dconf/db/local.d/90-ubuntu-look-terminal`)에 넣습니다.
  `/etc/dconf/profile/user`가 없으면 만들고, 이미 있는데 `system-db:local`이 없으면
  새 사용자 기본값만 건너뜁니다. 실행기는 `/usr/local/bin/ubuntu-look-terminal`입니다.
- **배경화면**: curl이 없으면 먼저 설치하고, archive.ubuntu.com에서 최신 LTS의 `ubuntu-wallpapers` 패키지를 받아
  그림 파일만 `/usr/share/backgrounds/ubuntu-look/`에 넣습니다. Ubuntu 패키지 자체는 설치하지 않습니다.
  배경화면 라이선스(CC-BY-SA 등)는 `/usr/share/doc/ubuntu-look-wallpapers/copyright`에 함께 넣습니다.
- **snap 차단**: `/etc/apt/preferences.d/no-snap.pref`에 우선순위 -10 pin을 둡니다.
  패키지를 설치하다 snap이 끼어들면 스크립트가 중단됩니다.
- 바꾼 파일은 모두 `/var/lib/ubuntu-look/manifest`에 기록하고,
  덮어쓴 파일은 `/var/backups/ubuntu-look/`에 백업합니다.

## 되돌리기

```bash
sudo ./ubuntu-look.sh --revert
```

되돌리는 것:
- 사용자 설정 (기록해 둔 이전 상태로. Ctrl+Alt+T 단축키도 제거)
- 기본 브라우저 (Flathub Firefox로 바꿨다면 이전 브라우저로)
- 스크립트가 만든 파일 (덮어쓴 파일은 백업에서 복원). APT 소스도 원래대로 돌아갑니다
- snap 차단 (`no-snap.pref` 삭제)

설치한 패키지와 Flatpak 앱은 그대로 남습니다. APT 소스가 돌아갔으니 `sudo apt-get update`를 실행하세요.

## 추가 도구: macOS 트랙패드 가속과 스크롤·제스처 속도

`macos_touchpad_gnome.py`는 터치패드에 두 가지를 적용합니다. `ubuntu-look.sh`와는 별개이며, 실행하지 않으면 아무것도 바뀌지 않습니다.

- **포인터 가속**: macOS 기본 트랙패드 곡선(이동 속도 0.6875). GNOME 설정으로 바로 반영됩니다.
- **스크롤·제스처 배율 (선택)**: 두 손가락 가로·세로 스크롤, 세 손가락 이상 쓸기(작업 공간 전환·개요),
  핀치 확대·축소, 핀치 회전의 속도. 배율은 모두 **GNOME 기본 상태를 1.0**으로 한 값입니다.

요구 사항: GNOME 51 이상 (Wayland). 스크롤·제스처 배율을 쓰려면 C 컴파일러도 필요합니다 (`sudo apt install gcc`).

`sudo` 없이 **일반 사용자로** 실행하세요. 장치를 읽을 권한이 없을 때만 그 부분을 `sudo`로 실행하며 암호를 묻습니다.

먼저 값을 확인합니다. 아무것도 변경하지 않습니다.

```bash
./macos_touchpad_gnome.py --dry-run
```

옵션 없이 실행하면 하나씩 물어봅니다. 포인터 가속을 바꿀지, 스크롤·제스처 속도를 조절할지 고른 뒤
세로 스크롤, 가로 스크롤, 세 손가락 쓸기, 핀치 확대·축소, 핀치 회전 배율을 입력합니다.
Enter를 누르면 지금 값을 그대로 둡니다. 다시 실행하면 지난번에 입력한 값이 기본값으로 나옵니다.

```bash
./macos_touchpad_gnome.py
```

```
포인터 가속을 macOS 트랙패드 곡선으로 바꿀까요? [Y/n]
스크롤·제스처 속도를 조절할까요? [y/N] y

배율을 입력하세요. 1.0 = GNOME 기본 속도, 작으면 느리고 크면 빠릅니다. Enter = 지금 값 유지
  세로 스크롤 [0.05~20, 지금 1]: 0.6
  가로 스크롤 [0.05~20, 지금 1]: 1.2
  세 손가락 쓸기 [0.05~20, 지금 1]:
  핀치 확대·축소 [0.1~5, 지금 1]: 1.5
  핀치 회전 [0.05~20, 지금 1]:
```

스크롤·제스처 배율은 처음 한 번은 **로그아웃했다가 다시 로그인**해야 적용되고,
그다음부터는 배율을 바꾸면 바로 반영됩니다.

같은 설정을 옵션으로 줄 수도 있습니다 (묻지 않고 바로 적용하려면 `-y`).

```bash
./macos_touchpad_gnome.py --scroll-y 0.6 --scroll-x 1.2 --pinch-zoom 1.5
```

현재 상태를 봅니다.

```bash
./macos_touchpad_gnome.py --status
```

모두 되돌립니다.

```bash
./macos_touchpad_gnome.py --reset
```

| 옵션 | 설명 |
|---|---|
| `--dry-run` | 해상도와 계산한 값, 적용할 내용만 표시 |
| `-i`, `--interactive` | 값을 하나씩 물어보며 설정 (옵션 없이 실행하면 기본으로 이 모드) |
| `-y`, `--yes` | 묻지 않고 적용. 배율 옵션이 없으면 포인터 가속과 저장된 배율(있으면)만 적용 |
| `--status` | 포인터 가속, 배율, gnome-shell에 라이브러리가 로드됐는지 표시 |
| `--reset` | 포인터 가속을 GNOME 기본으로 되돌리고 스크롤·제스처 배율 라이브러리를 제거 |
| `--no-accel` | 포인터 가속 곡선은 건드리지 않음 (스크롤·제스처 배율만 바꿀 때) |
| `--gestures` | 스크롤·제스처 배율을 모두 1.0으로 설치 (포인터 가속을 바꿔도 GNOME 기본 속도 유지) |
| `--scroll=배율` | 두 손가락 스크롤 (가로·세로 모두). 0.05~20 |
| `--scroll-x=배율`, `--scroll-y=배율` | 가로 / 세로 스크롤만. 0.05~20 |
| `--swipe=배율` | 세 손가락 이상 쓸기. 0.05~20 |
| `--pinch-zoom=배율` | 핀치 확대·축소 민감도. 0.1~5 |
| `--pinch-rotate=배율` | 핀치 회전 민감도. 0.05~20 |
| `--device=/dev/input/eventN` | 터치패드를 직접 지정 (기본: 자동으로 찾은 첫 번째 터치패드) |
| `--width-mm=길이` | 커널이 해상도를 보고하지 않을 때(0 또는 1) 자로 잰 터치패드 가로 길이(mm)로 해상도를 계산 |

배율 옵션을 한 번 쓴 뒤에는 저장된 값이 유지되므로, 바꿀 항목만 다시 주면 됩니다.

동작 방식:

- **포인터 가속**: udev가 터치패드로 분류한 장치(`ID_INPUT_TOUCHPAD=1`)를 찾고, 커널에서 X축 해상도(1mm당 단위 수)를 읽습니다.
  멀티터치 축이 있으면 libinput처럼 그 축을 씁니다. libinput의 사용자 지정 곡선은 장치 단위를 그대로 받으므로
  곡선 점 간격(step)을 `0.011 × 해상도`로 맞춥니다 (점 하나가 손가락 속도 11 mm/s).
  `org.gnome.desktop.peripherals.touchpad`의 `custom-accel-config`와 `accel-profile 'custom'`을 설정합니다.
  해상도로 계산한 터치패드 가로 길이도 보여 줍니다. 실제 길이와 크게 다르면 `--width-mm`를 쓰세요.
- **스크롤·제스처 배율**: GNOME 51의 mutter에는 터치패드 스크롤 속도 설정이 없습니다
  (`scroll-speed` 키는 스키마에만 있고 mutter가 읽지 않습니다). 그래서 작은 라이브러리를 빌드해
  사용자 계정의 gnome-shell에만 `LD_PRELOAD`로 로드하고, mutter가 libinput에서 읽는 값에 배율을 곱합니다.
  - 라이브러리: `~/.local/lib/macos-touchpad-gnome/libmacos-touchpad-gestures.so`
  - 배율 파일: `~/.config/macos-touchpad-gnome/gestures.conf` (바꾸면 1초 안에 반영)
  - gnome-shell 드롭인: `~/.config/systemd/user/org.gnome.Shell@*.service.d/macos-touchpad-gnome.conf`
  - gnome-shell이 아닌 프로그램에서는 아무것도 하지 않고, gnome-shell이 실행하는 앱에는 물려주지 않습니다.
  - 마우스 휠, 트랙포인트 스크롤, 포인터 이동은 건드리지 않습니다.

포인터 가속과 제스처의 관계 (mutter 51 · libinput · gnome-shell 소스 기준):

- libinput의 사용자 지정 프로파일(GNOME의 `custom`)은 두 손가락 스크롤과 "가속 없는" 이동 값을
  해상도 그대로(1mm당 해상도만큼) 보냅니다. GNOME 기본(adaptive)은 1mm당 약 10.5로 맞춥니다.
  그래서 `custom`을 쓰면 **두 손가락 스크롤**과 **세 손가락 이상 쓸기**(gnome-shell은 가속 없는 값을 씀)가
  GNOME 기본의 `해상도 ÷ 10.5`배 속도가 됩니다. 스크롤·제스처 배율을 설치하면 이 차이를 자동으로 보정하므로,
  1.0이 언제나 GNOME 기본 속도입니다.
- **핀치 확대·축소와 회전**은 손가락 사이 거리와 각도로 계산되어 가속 프로파일의 영향을 받지 않습니다.
- 앱에 전달되는 쓸기·핀치의 이동 값은 포인터 가속 곡선(macOS 곡선)을 따릅니다.

로그인이 안 되면 (라이브러리 문제로 gnome-shell이 시작되지 않을 때):
Ctrl+Alt+F3으로 TTY에 로그인해 드롭인 파일을 지우고 다시 로그인하세요.

```bash
rm ~/.config/systemd/user/org.gnome.Shell@wayland.service.d/macos-touchpad-gnome.conf
```

제한:

- 포인터 가속은 macOS 이동 속도 0.6875(기본값)의 곡선만 있습니다. 출력 값은 macOS 포인트를 GNOME 논리 픽셀로 본 것이라,
  화면 배율에 따라 체감 속도가 조금 다를 수 있습니다.
- 스크롤·제스처 배율은 mutter 내부 동작에 기대는 우회 방법입니다. 나중에 GNOME이 `scroll-speed`를 지원하면
  배율이 겹치지 않도록 이 기능은 `--reset`으로 끄고 GNOME 설정을 쓰세요.
- Wayland Scroll Factor 같은 비슷한 도구와 함께 쓰면 배율이 겹칩니다.

## 추가 도구: macOS식 스크롤 가속 (scroll-accel)

`scroll-accel/`은 터치패드 두 손가락 스크롤에 macOS처럼 **빠르게 쓸수록 더 멀리 가는 비선형 가속**을 줍니다.
Wayland(libinput)에는 스크롤 가속이 없어서, 실제 터치패드를 grab하고 uinput 가상 터치패드로 이벤트를 다시 내보내면서
손가락이 정확히 두 개일 때만 속도에 따라 움직임을 키웁니다. 탭, 클릭, 자연 스크롤, 관성 스크롤은 그대로 동작합니다.

| 파일 | 설명 |
| --- | --- |
| `scroll-accel/scroll_accel.py` | 가속 데몬 본체 |
| `scroll-accel/scroll-accel.service` | systemd 서비스 예시 |
| `scroll-accel/test_transform.py` | 변환 로직 테스트 (`python3 scroll-accel/test_transform.py`) |

### 설치와 사용

root 권한(`/dev/input` grab, `/dev/uinput`)과 `python3-evdev`(1.6 이상)가 필요합니다.

```bash
sudo apt install python3-evdev

# 1) 먼저 직접 실행해서 느낌 확인 (Ctrl+C로 끝내면 원래대로 돌아옵니다)
sudo python3 scroll-accel/scroll_accel.py
sudo python3 scroll-accel/scroll_accel.py --list               # 입력 장치 목록
sudo python3 scroll-accel/scroll_accel.py --device /dev/input/event5   # 자동 감지가 틀릴 때
sudo python3 scroll-accel/scroll_accel.py --gmax 6 --v1 300    # 값 조절

# 2) 마음에 들면 상시 실행 (systemd 서비스)
sudo install -m 755 scroll-accel/scroll_accel.py /usr/local/bin/scroll_accel.py
sudo cp scroll-accel/scroll-accel.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now scroll-accel.service
```

설정을 바꾸려면 `/etc/systemd/system/scroll-accel.service`의 `ExecStart` 옵션을 고치고
`sudo systemctl daemon-reload && sudo systemctl restart scroll-accel`을 실행하세요.
끄려면 `sudo systemctl disable --now scroll-accel.service`(서비스 파일도 지우려면 `/etc/systemd/system/scroll-accel.service`와
`/usr/local/bin/scroll_accel.py`를 삭제)를 실행합니다.

### 옵션

| 옵션 | 기본값 | 설명 |
| --- | --- | --- |
| `--device` | 자동 감지 | `/dev/input/eventN` 직접 지정 |
| `--list` | | 입력 장치를 나열하고 종료 |
| `--wait` | 0 | 터치패드가 나타날 때까지 최대 N초 기다림 (부팅 직후용, 서비스는 30 사용) |
| `--base` | 1.0 | 느리게 움직일 때의 배율 |
| `--gmax` | 4.0 | 최대 배율 |
| `--v0` | 30 | 가속이 시작되는 속도 (mm/s) |
| `--v1` | 400 | 최대 배율에 도달하는 속도 (mm/s) |
| `--power` | 1.5 | 곡선 가파르기 (클수록 빠를 때만 가속) |
| `--smooth` | 0.4 | 속도 평활화 계수 (0–1) |
| `--inertia` | 끔 | 두 손가락을 뗀 뒤 macOS처럼 관성 스크롤을 이어 줌 (아래 참고) |
| `--inertia-tau` | 0.35 | 관성 감쇠 시간 상수(초). 클수록 오래 미끄러짐 |
| `--inertia-scale` | 100 | 손가락 1mm당 휠 단위(120 = 한 칸). 클수록 멀리 감 |
| `--inertia-start` | 40 | 손가락을 뗄 때 이 속도(mm/s) 이상이어야 관성 시작 |
| `--inertia-invert` | | 관성 방향 반전 (마우스에 자연 스크롤을 켰을 때) |
| `--margin` | 20 | 가상 패드 좌표 범위를 넓히는 정도 (패드 크기의 배수) |

- 속도가 `--v0` 이하면 `--base`배, `--v1` 이상이면 `--gmax`배이고, 그 사이는 `--power` 곡선으로 올라갑니다.
- 너무 빠르면 `--gmax`를 낮추고, 가속이 늦게 붙는 느낌이면 `--v0`/`--v1`을 낮추세요.

### 관성 스크롤 (`--inertia`)

GNOME은 관성 스크롤을 앱에 맡기기 때문에 GTK3, 터미널, 일부 Electron 앱 등은 손가락을 떼면 바로 멈춥니다.
`--inertia`를 켜면 두 손가락으로 움직이다 뗄 때의 속도에서 시작해 지수로 줄어드는 휠 이벤트를
가상 마우스(`scroll-accel inertia`)로 계속 내보내 모든 앱에서 같은 감속감을 만듭니다.
패드에 손가락이 닿으면 즉시 멈춥니다.

```bash
sudo python3 scroll-accel/scroll_accel.py --inertia
sudo python3 scroll-accel/scroll_accel.py --inertia --inertia-tau 0.5 --inertia-scale 150   # 더 길고 멀리
```

서비스로 쓰려면 `scroll-accel.service`의 `ExecStart`에 `--inertia`를 추가하세요.

- 방향은 GNOME 터치패드 기본값인 자연 스크롤(손가락을 따라감) 기준입니다.
  반대로 가면 `--inertia-invert`를 쓰세요. 휠 이벤트는 터치패드가 아니라 마우스 설정(`natural-scroll`)을 따릅니다.
- GTK4, Firefox처럼 자체 관성이 있는 앱은 두 번 미끄러져 너무 멀리 갈 수 있습니다. `--inertia-tau`를 줄이거나 끄세요.
- 멈춘 채로 손가락을 떼면(마지막 움직임 후 약 0.06초 이상) 관성이 시작되지 않습니다.
- `--inertia-scale` 기본값은 추정치입니다. 실제 체감에 맞게 조절하세요. 실기에서 아직 테스트하지 않았습니다.

### 주의

- 가상 터치패드의 좌표 범위를 넓히기 때문에 libinput의 **가장자리 팜 거부가 꺼집니다**.
- 터치스크린은 자동 감지에서 제외됩니다. 터치패드가 여러 개면 첫 번째만 쓰니 `--device`로 지정하세요.
- 입력 이벤트가 유실되면(`SYN_DROPPED`) 가상 패드의 모든 접촉을 한 번 뗀 것으로 처리해 좌표가 튀지 않게 합니다.
- 서비스는 터치패드가 없거나 사라지면 2초 간격으로 계속 다시 시작합니다. 문제가 있으면 `journalctl -u scroll-accel`을 보세요.
- 가상 장치 이름은 원래 이름 뒤에 `(accel)`이 붙습니다. 실제 장치는 grab되어 이 데몬이 켜져 있는 동안 직접 쓸 수 없습니다.
- `macos_touchpad_gnome.py`의 스크롤 배율과 함께 쓰면 배율이 겹칩니다. 둘 중 하나만 쓰세요.
- 리눅스 실기에서 아직 테스트하지 않았습니다.

## 추가 도구: 세 손가락 드래그

`three_finger_drag_gnome.py`는 터치패드에서 **세 손가락으로 드래그**(버튼을 누른 채 이동)할 수 있게 합니다.
libinput 1.28 이상에 이 기능(3fg drag)이 있지만 GNOME(mutter)은 켜 주지 않아서, gnome-shell에만 작은 라이브러리를
`LD_PRELOAD`로 로드해 터치패드가 추가될 때 `libinput_device_config_3fg_drag_set_enabled()`를 호출합니다.

```bash
./three_finger_drag_gnome.py --dry-run   # 하는 일만 보기
./three_finger_drag_gnome.py             # 세 손가락 드래그 켜기 (다시 로그인하면 적용)
./three_finger_drag_gnome.py --mode 4    # 네 손가락 드래그로 켜기
./three_finger_drag_gnome.py --status
./three_finger_drag_gnome.py --reset
```

**제스처 충돌**: 세 손가락 드래그를 켜면 libinput은 세 손가락 움직임을 포인터 이동으로만 보내므로,
GNOME의 세 손가락 쓸기(작업 공간 전환·개요)는 오지 않습니다.

| 모드 | 드래그 | GNOME 쓸기 |
| --- | --- | --- |
| `--mode 3` (기본) | 세 손가락 | 네 손가락 |
| `--mode 4` | 네 손가락 | 세 손가락 (GNOME 기본 유지) |

- 요구 사항: libinput 1.28 이상, 손가락 3개(`--mode 4`는 4개) 이상을 추적하는 터치패드, Wayland, C 컴파일러.
  지원하지 않는 터치패드는 건드리지 않습니다.
- `macos_touchpad_gnome.py`와 함께 써도 됩니다. 두 도구는 같은 드롭인 파일에 라이브러리를 함께 적습니다.
- 로그인이 안 되면 TTY(Ctrl+Alt+F3)에서 `~/.config/systemd/user/org.gnome.Shell@*.service.d/macos-touchpad-gnome.conf`를 지우세요.
  (유닛 이름은 실행 중인 gnome-shell에서 자동으로 찾습니다. Debian은 `@user`, Ubuntu는 `@ubuntu` 등 배포판마다 다릅니다.)
- 나중에 GNOME이 이 설정을 직접 지원하면 `--reset`으로 끄고 GNOME 설정을 쓰세요.
- 주의: 리눅스 실기에서 아직 테스트하지 않았습니다.

### 세 손가락 드래그 (고급): 드래그가 쓸기로 오인될 때

`three_finger_drag_gnome.py`로 세 손가락 드래그를 켰는데 **창 제목 표시줄을 잡고 보통 속도로 움직이면 드래그가 끊기거나 작업 공간이 전환되는** 경우의 해결 방법입니다.
[rawneo/3-finger-drag](https://github.com/rawneo/3-finger-drag)의 방식을 Debian sid(GNOME 51, libinput 1.32.0)에서 적용해 확인한 내용입니다.

#### 왜 이런 일이 생기나

1. libinput에는 세 손가락 드래그가 있지만 mutter가 켜 주지 않습니다. (`three_finger_drag_gnome.py`가 해결하는 부분)
2. libinput은 세 손가락이 닿고 80 ms 뒤에 얼마나 움직였는지 보고 **드래그인지 쓸기인지** 추측합니다. 5 mm(`DRAG_3FG_OR_SWIPE_MOVE_THRESHOLD`) 이상 움직이면 쓸기로 판단하므로, 보통 속도로 제목 표시줄을 잡으면 쓸기로 오인됩니다.
3. gnome-shell은 세 손가락 이상의 쓸기를 모두 작업 공간 전환에 사용하므로, 쓸기로 오인되면 드래그가 가로채집니다.

#### 해결: 3개를 모두 적용

| 구성 요소 | 하는 일 |
|---|---|
| shim (`LD_PRELOAD`) | gnome-shell에서 libinput의 세 손가락 드래그를 켭니다 |
| 패치한 libinput (개인 복사본) | 임계값을 크게 올려 **세 손가락은 항상 드래그**로 처리합니다. 시스템 libinput은 건드리지 않습니다 |
| GNOME 확장 | 4손가락 미만 쓸기를 gnome-shell의 제스처 처리 전에 버립니다. 네 손가락 쓸기는 그대로 작업 공간을 전환합니다 |

#### 설치 (Debian sid)

```bash
git clone https://github.com/rawneo/3-finger-drag.git
cd 3-finger-drag

# 1) 빌드 도구. 소스를 받으려면 deb-src가 필요합니다 (/etc/apt/sources.list 또는 sources.list.d)
sudo apt install build-essential libinput-dev meson ninja-build

# 2) shim
mkdir -p ~/.local/lib
gcc -shared -fPIC -O2 -o ~/.local/lib/3fgdrag.so shim/3fgdrag.c -ldl

# 3) 패치한 libinput (버전은 시스템 libinput과 같아야 합니다)
mkdir -p ~/src-libinput && cd ~/src-libinput && apt-get source libinput
cd libinput-*/
# 패치가 맞지 않으면 아래 줄을 직접 고칩니다 (#define 한 줄)
#   DRAG_3FG_OR_SWIPE_MOVE_THRESHOLD 5  ->  1000000
sed -i 's/^#define DRAG_3FG_OR_SWIPE_MOVE_THRESHOLD .*/#define DRAG_3FG_OR_SWIPE_MOVE_THRESHOLD 1000000/' src/evdev-mt-touchpad-gestures.c
meson setup build --prefix=$HOME/.local/lib/libinput-3fg \
  -Dtests=false -Ddocumentation=false -Ddebug-gui=false -Dbuildtype=release
ninja -C build && ninja -C build install
cd -

# 4) 확장. GNOME 51이면 metadata.json의 shell-version에 "51"을 추가해야 로드됩니다
cp -r extension/threefingerdrag@local ~/.local/share/gnome-shell/extensions/
sed -i 's/"50"/"50", "51"/' ~/.local/share/gnome-shell/extensions/threefingerdrag@local/metadata.json
gsettings get org.gnome.shell disable-user-extensions   # false 여야 합니다
gnome-extensions enable threefingerdrag@local
```

#### 5) gnome-shell에 연결 (systemd drop-in)

**유닛 이름을 먼저 확인하세요.** 레포의 예시는 Ubuntu용 `@ubuntu`이고, 이 저장소의 스크립트는 `@wayland`를 가정하지만, Debian에서는 `@user`였습니다.

```bash
systemctl --user list-units 'org.gnome.Shell*'
# 예) org.gnome.Shell@user.service
```

```bash
UNIT=org.gnome.Shell@user.service      # 위에서 확인한 이름으로 바꾸세요
mkdir -p ~/.config/systemd/user/$UNIT.d
cat > ~/.config/systemd/user/$UNIT.d/zz-3fgdrag.conf <<'EOF'
[Service]
Environment="LD_PRELOAD=%h/.local/lib/3fgdrag.so"
Environment="LD_LIBRARY_PATH=%h/.local/lib/libinput-3fg/lib/x86_64-linux-gnu"
EOF
systemctl --user daemon-reload
```

그 다음 **로그아웃 후 다시 로그인**합니다.

##### 이미 다른 `LD_PRELOAD` drop-in이 있을 때 (예: `macos_touchpad_gnome.py`)

`LD_PRELOAD`는 한 값만 남습니다. 같은 유닛의 drop-in은 파일 이름 순으로 적용되고 **나중 것이 앞 것을 덮어씁니다**. 두 drop-in이 모두 `LD_PRELOAD`를 설정하면 한쪽 라이브러리가 로드되지 않습니다.
해결: 내 파일 이름이 나중에 오도록 `zz-`로 시작하게 하고, `LD_PRELOAD`에 **공백으로 구분해 모두** 적습니다.

```ini
[Service]
Environment="LD_PRELOAD=%h/.local/lib/3fgdrag.so %h/.local/lib/macos-touchpad-gnome/libmacos-touchpad-gestures.so"
Environment="LD_LIBRARY_PATH=%h/.local/lib/libinput-3fg/lib/x86_64-linux-gnu"
```

`systemctl --user show org.gnome.Shell@user.service -p Environment`로 최종 값을 확인할 수 있습니다.

#### 확인

```bash
journalctl --user -b | grep 3fgdrag
# [3fgdrag] set 3fg=1 ...            (shim)
# capture-phase filter installed     (확장)
```

세 손가락을 올려놓고 움직여서 창, 텍스트, 파일을 드래그해 봅니다. 네 손가락 쓸기는 작업 공간을 전환합니다.

#### 주의

- **변경할 때마다 로그아웃이 필요합니다.** 라이브러리는 gnome-shell이 시작될 때 로드되고, GNOME 50 이후에는 확장을 다시 불러올 수 없습니다.
- **`disable-user-extensions=true`면 조용히 실패합니다.** `gnome-extensions enable`은 성공으로 보이지만 확장이 `INITIALIZED`에 머뭅니다.
- **libinput 메이저 업데이트 뒤에는 3)을 다시 빌드하세요.** gnome-shell은 이전에 빌드한 복사본을 계속 쓰므로 업데이트 때문에 망가지지는 않습니다.
- **로그인 후 화면이 안 뜨면** TTY(Ctrl+Alt+F3)에서 drop-in 파일을 지우세요.

#### 되돌리기

```bash
rm ~/.config/systemd/user/org.gnome.Shell@user.service.d/zz-3fgdrag.conf
systemctl --user daemon-reload
gnome-extensions disable threefingerdrag@local
# 로그아웃 후 다시 로그인
```

#### 검증 환경

Debian sid, GNOME Shell 51.0, libinput 1.32.0, Wayland.

## 추가 도구: 최대 절전과 suspend-then-hibernate (btrfs)

`setup-hibernate.sh`는 btrfs를 쓰는 Debian(sid)에서 최대 절전(hibernation)을 켜고, 절전 후 일정 시간이 지나면 최대 절전으로 넘어가게 합니다.

```bash
./setup-hibernate.sh --dry-run     # 하는 일만 보기
./setup-hibernate.sh               # 적용 (확인을 물음), 이후 재부팅
./setup-hibernate.sh --swap-size 24G --sleep-after 20min --hibernate-after 2h
./setup-hibernate.sh --status
./setup-hibernate.sh --revert
```

기본 동작:

| 상황 | 동작 |
| --- | --- |
| 노트북 덮개를 덮음 | 바로 suspend-then-hibernate |
| 화면이 꺼진(세션 유휴) 채 30분 (`--sleep-after`) | suspend-then-hibernate |
| 절전 상태로 1시간 (`--hibernate-after`) | 깨어나 hibernate |

하는 일:

1. `/swap` btrfs 서브볼륨을 만들고 `btrfs filesystem mkswapfile`로 swapfile을 만듭니다 (NoCOW, 무압축, 스냅샷에서 제외). 기본 크기는 RAM 크기이고 `/etc/fstab`에 등록합니다.
2. `btrfs inspect-internal map-swapfile -r`로 `resume_offset`을 구해 GRUB 드롭인(`/etc/default/grub.d/99-hibernate-resume.cfg`)에 `resume=UUID=... resume_offset=...`을 넣고 `update-grub`을 실행합니다.
   `/etc/initramfs-tools/conf.d/resume`에는 `RESUME=UUID=...`를 쓰고 `update-initramfs`를 실행합니다.
3. `/etc/systemd/logind.conf.d/50-hibernate.conf`(덮개, `IdleAction`)와 `/etc/systemd/sleep.conf.d/50-hibernate.conf`(`HibernateDelaySec`)를 만듭니다.
4. GNOME이면 gnome-settings-daemon의 자체 유휴 절전(`sleep-inactive-*-type`)을 `nothing`으로 바꿔 logind 설정과 겹치지 않게 합니다. 원래 값은 `--revert` 때 복원합니다 (`--no-gnome`으로 건너뜀).

주의:

- logind의 `IdleAction`은 GNOME이 화면을 끈 시점(`idle-delay`, 기본 5분)부터 센다고 보면 됩니다. 마지막 입력 후 약 35분에 절전합니다.
- Secure Boot로 커널 lockdown이 켜져 있으면 최대 절전이 막힙니다. 스크립트가 경고합니다.
- 여러 장치로 된 btrfs는 swapfile 최대 절전을 지원하지 않습니다. 암호화(LUKS)를 쓰면 initramfs에서 복호화한 뒤 resume하는지 확인하세요.
- GRUB과 initramfs-tools 기준입니다. 다른 부트로더는 출력된 `resume=` 매개변수를 직접 추가하세요.
- 적용 후 `sudo systemctl hibernate`로 실제로 꺼졌다가 복원되는지 먼저 확인하세요. 리눅스 실기에서 아직 테스트하지 않았습니다.

## 알려진 제한

- Debian의 Yaru 셸 테마는 GNOME 버전보다 늦게 따라오는 경우가 있습니다.
  상단바나 메뉴가 어색하면 Extension Manager에서 **User Themes** 확장만 끄세요.
- GTK4/libadwaita 앱은 Yaru 테마를 따르지 않고 강조색만 따릅니다. Ubuntu도 마찬가지입니다.
- 로그인 화면(GDM)은 시스템 기본값을 따르는 부분(아이콘, 커서, 폰트 등)만 바뀔 수 있습니다.
  `/etc/gdm3/greeter.dconf-defaults`에 설정된 값이 우선하며, GDM 셸 테마와 Ubuntu 로고는 바꾸지 않습니다.

## 라이선스

[0BSD](LICENSE) (BSD Zero Clause License). 누구나 자유롭게 사용, 복사, 수정, 배포할 수 있으며
상업적 이용도 가능합니다. 저작권 표시도 남기지 않아도 됩니다.

스크립트가 내려받는 Ubuntu 배경화면은 이 저장소에 포함되어 있지 않으며 각자의 라이선스(CC-BY-SA 등)를 따릅니다.

`macos_touchpad_gnome.py`의 트랙패드 곡선 값은 [omarchy-mac](https://github.com/omacom/omarchy-mac)
(MIT License, Copyright (c) David Heinemeier Hansson)에서 가져왔습니다.

## 상표

Ubuntu는 Canonical Ltd.의 상표입니다. 이 프로젝트는 Canonical과 관련이 없으며
Canonical이 보증하지도 않습니다.
