# 빌드·설치·실행

현재 기본은 **보조배터리 + 보드 Wi-Fi/핫스팟 직접 MQTT 전송**입니다.
USB 대안과 혼동하지 마세요. 이미 동작 중인 보드는 README 정리를 위해 다시 설치할 필요가 없습니다.

## 1. 환경과 소스

- 보드: ESP32-S3 Super Mini, 4MB flash, MicroPython v1.29.0 사용.
- 센서: MPU6050, I²C 주소 0x68. 3.3V / GND / SDA GPIO8 / SCL GPIO9.
- 내장 LED: GPIO48 NeoPixel. 일반 GPIO LED가 아님.
- 호스트: 촬영·시연에서는 macOS/Python, Python MQTT/API 서버와 HTTPS 터널 사용.
- 프런트: 정적 HTML/CSS/ES Modules, Three.js, GitHub Pages.
- 전원을 끄고 배선하며 절연·외부 고정. 손상된 보드/의심 배선은 재사용하지 않음.

아래 명령은 저장소 루트 기준이며 한 줄씩 실행합니다. `.venv`를 활성화하지 않아도 실행 경로를 명시했습니다.

```sh
git clone https://github.com/MacaronMashijjyeo/mqtt-dryer.git
cd mqtt-dryer
python3 -m venv .venv
.venv/bin/python -m pip install -r esp32/requirements.txt -r gateway/requirements.txt
```

`git clone`에는 이력이 포함됩니다. GitHub의 **Download ZIP에는 `.git`과 커밋 이력이 없으므로** 이력 확인은 GitHub Commits 또는 clone을 이용합니다.

## 2. 보드 최초 설치

MicroPython이 이미 설치된 정상 보드에서 진행합니다. 보드 전용 `esp32/main.py`를 Mac의 CPython으로 직접 실행하지 않습니다.

연결 브로커/사용자명은 현재 프로젝트의 `esp32/mqtt_telemetry.py` 상수입니다. 다른 계정·브로커로 재현한다면 `HOST`, `USERNAME`, TLS CA와 API 실행 인수를 본인 환경에 맞춰야 합니다. 실제 MQTT 비밀번호는 아래 숨김 입력으로만 준비하며 저장소에 포함하지 않습니다.

```sh
.venv/bin/python esp32/prepare_install.py --configure
```

생성되는 `esp32/device_config.json`, `esp32/.deploy/install_support.py`는 **비공개 파일**입니다. `.deploy`에는 비밀번호가 포함될 수 있으므로 Git·공유 ZIP·화면 캡처에 넣지 않습니다. 원본 템플릿은 `esp32/device_config.example.json`입니다.

다음 포트는 예시입니다. `connect list`로 확인한 본인 보드 포트를 사용합니다. USB 브리지가 실행 중이면 먼저 종료합니다.

```sh
.venv/bin/python -m mpremote connect list
.venv/bin/python -m mpremote connect /dev/cu.usbmodem1101 run esp32/.deploy/install_support.py
.venv/bin/python -m mpremote connect /dev/cu.usbmodem1101 fs cp esp32/main.py :main.py
.venv/bin/python -m mpremote connect /dev/cu.usbmodem1101 reset
```

지원 파일 설치기는 `mqtt_telemetry.py`, `led_control.py`, `wifi_reconnect.py`, `usb_telemetry.py`, `emqx-ca.der`, 준비된 비공개 설정을 복사합니다. 기존 보드 `main.py`는 백업하고, Wi-Fi 프로필은 삭제하지 않습니다. 예기치 않은 멈춤이 있으면 반복 업로드/무단 전체 삭제 대신 원인부터 확인합니다.

## 3. Wi-Fi와 보조배터리

부팅 후 BLE 설정 창은 약 5분입니다. Mac의 Bluetooth 접근 권한이 필요할 수 있습니다.

```sh
.venv/bin/python esp32/wifi_control.py
```

1. 대상 ESP32를 선택합니다.
2. 메뉴 **2 Wi-Fi 연결** → AP/핫스팟 선택 → **기본/예비/이번만** 중 선택 → 비밀번호 숨김 입력.
3. `connected: true`, `saved: true`와 저장 역할을 확인합니다. ‘이번만’은 재부팅 후 저장되지 않습니다.
4. 보드를 보조배터리로 옮깁니다. 기본 → 예비 순으로 자동 시도하므로 기본 AP가 없으면 수십 초가 걸릴 수 있습니다.
5. 핫스팟은 보드 가까이에 유지합니다. 아이폰은 ‘호환성 최대화’를 켭니다. 보조배터리가 저전류 자동 종료되는 제품인지도 확인합니다.

Wi-Fi 자격 정보는 보드의 `wifi_profiles.json`에 저장됩니다. 플래시 암호화를 적용하지 않았으므로 장치 파일도 공개하지 않습니다. 정상 재접속에서는 BLE/PC를 통한 재입력이 필요하지 않습니다.

## 4. API와 공개 웹

보드 → EMQX → API → 웹 경로이므로, **USB 연결은 불필요하지만 Mac의 인터넷/API/터널은 계속 필요**합니다.

먼저 로컬 API만 테스트하는 예시입니다. `YOUR_MQTT_USER`는 실제 구독 계정명으로 바꿉니다. 비밀번호는 비공개 JSON에서 읽습니다.

```sh
.venv/bin/python gateway/run.py --config esp32/device_config.json --username YOUR_MQTT_USER --ca esp32/emqx-ca.der --experimental-profile profiles/dryer-1.prototype.json --installation dryer-prototype-20261211-usb
```

로컬 조회: `http://127.0.0.1:8787/api/status`. 위 명령은 API만 실행하며 public HTTPS를 만들지 않습니다. 운영 중에는 같은 포트로 두 번째 API를 실행하지 않습니다.

공개 시연용 Mac 서비스/임시 HTTPS 터널을 함께 시작하려면 별도 실행 중인 API를 종료한 뒤 공식 `cloudflared` 바이너리를 준비하고 실행합니다.

```sh
.venv/bin/python gateway/local_service.py start --config esp32/device_config.json --username YOUR_MQTT_USER --ca esp32/emqx-ca.der --experimental-profile profiles/dryer-1.prototype.json --installation dryer-prototype-20261211-usb
.venv/bin/python gateway/local_service.py status
```

출력된 HTTPS `/api/status` 주소를 `app-config.json`의 API 주소에 반영하고 GitHub Pages에 배포해야 합니다. **임시 터널 주소는 재시작/만료 시 바뀔 수 있습니다.** 공개 웹에는 MQTT 비밀번호를 넣지 않습니다. 서버/터널 관리 파일은 Mac의 `~/Library/Application Support/DormDry/`에 저장됩니다.

`profiles/dryer-1.prototype.json`은 특정 장치/부착 조건용입니다. 설치 ID에 붙은 `usb`는 보정 데이터를 얻었던 세션 이름이지 현재 전송 방식이 아닙니다. 기본 실행은 unknown 전용이며 프로필 옵션 없이 실행해 놓고 자동으로 작동 판정을 기대하면 안 됩니다. 다른 보드·위치는 장치 ID 일치와 재측정/재보정이 필요합니다.

```sh
.venv/bin/python gateway/local_service.py stop
```

종료하면 공개 웹은 실제 상태를 더 이상 조회할 수 없습니다. CORS는 인증 수단이 아니며 현재 API 자체는 공개 GET 전용입니다. 실제 배포 이력/상세는 `docs/LIVE_SERVICE.md`를 참고하되, 현재 주소는 `app-config.json`이 기준입니다.

## 5. 웹 개발·테스트

```sh
npm ci
npm test
.venv/bin/python -m unittest discover -s gateway -p 'test_*.py' -v
.venv/bin/python -m unittest discover -s esp32 -p 'test_*.py' -v
npx playwright install chromium
npm run test:browser
```

테스트는 가짜 하드웨어/브라우저 입력을 포함합니다. 자동 테스트 통과를 실생활 분류 정확도로 해석하지 않습니다. 실제 Wi-Fi 확인 기록은 보조배터리로 옮겼다는 사용자 확인 후 새 부팅 세션에서 45초/2,168개 샘플 수신, 별도의 실제 웹 20초 LIVE/작동 중 유지입니다. 중간 재연결도 관찰했으므로 무중단 운용을 보장하지 않습니다.

## 6. 선택적 USB 대안

Wi-Fi와 구분해서 사용합니다. `esp32/usb_main.py`를 보드 `:main.py`로 설치하면 Wi-Fi를 사용하지 않고 USB로 실제 센서 배치를 출력합니다. 이후 Mac에서 릴레이를 시작합니다.

```sh
.venv/bin/python esp32/usb_mqtt_bridge.py run --config esp32/device_config.json --username YOUR_MQTT_USER --ca esp32/emqx-ca.der
.venv/bin/python esp32/usb_mqtt_bridge.py status
.venv/bin/python esp32/usb_mqtt_bridge.py stop
```

이때는 **보드 → USB → Mac 발행 → EMQX → API → 웹**입니다. 보조배터리만 연결해서는 전송되지 않습니다. 보조배터리/Wi-Fi로 돌아갈 때는 `esp32/main.py`를 다시 보드 `:main.py`로 설치해야 합니다.
