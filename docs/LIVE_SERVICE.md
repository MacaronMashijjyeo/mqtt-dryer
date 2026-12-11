# Mac용 임시 HTTPS API

## 연결 구조

ESP32 → 기존 EMQX → Mac gateway → Cloudflare HTTPS → GitHub Pages DormDry.
클라이언트는 GET /api/status만 조회합니다. MQTT 비밀번호/원본 samples/boot_id는 응답하지 않습니다.
공개 앱에는 자격증명이나 발행 기능을 넣지 않습니다. 다른 경로는 404, 쓰기는 405입니다.

설정한 API:
https://metres-bay-ensuring-surfaces.trycloudflare.com/api/status

이 주소는 Mac과 터널 프로세스가 살아 있는 동안 사용하는 임시 주소입니다.
Mac 잠자기/전원 종료/네트워크 중단 시 사이트는 연결 오류 또는 확인 불가를 표시합니다.
터널 재시작으로 URL이 바뀌면 app-config.json을 다시 설정하고 배포해야 합니다.
자동 로그인 실행/상시 서버/고정 도메인을 구성한 것은 아닙니다.

## 설치와 비밀 정보

Homebrew 빌드는 저장 공간/소스 의존성 문제로 실패하여 공식 사전 빌드를 사용했습니다.
Cloudflare cloudflared 2026.12.0 macOS arm64 공식 릴리스의 tgz SHA256:
898c3fbb9660b56c1badc03e9cb978e9c503c206dc9ce611126da681de726d60

확인 후 실행 파일만 ~/.local/share/dormdry/bin/cloudflared에 설치했습니다.
상태/PID/로그는 ~/Library/Application Support/DormDry/에 두며 디렉터리 권한 700, 상태 파일 권한 600입니다.
기존 비공개 device_config.json을 서버에서 직접 읽고 소스나 브라우저로 복사하지 않습니다.
현재 로컬 프로토타입은 기존 MQTT 계정을 서버에서만 사용합니다. 구독 전용 ACL 계정을 새로 생성/검증한 것은 아닙니다.
상시 운영 전에는 gateway/deploy/README.md에 따라 구독 전용 계정으로 교체하세요.
CORS는 인증 장치가 아닙니다. 사이트와 이 상태 API는 URL을 아는 사람이 조회 가능한 공개 정보입니다.

## 실행과 종료

프로젝트 루트에서 사용하는 Python은 paho-mqtt가 설치된 ../esp32-ble-wifi/.venv/bin/python입니다.

상태:

```bash
../esp32-ble-wifi/.venv/bin/python gateway/local_service.py status
```

종료:

```bash
../esp32-ble-wifi/.venv/bin/python gateway/local_service.py stop
```

다시 시작 (YOUR_MQTT_USER 교체, 비밀번호는 명령행에 입력하지 않음):

```bash
../esp32-ble-wifi/.venv/bin/python gateway/local_service.py start --config ../esp32-ble-wifi/device_config.json --username YOUR_MQTT_USER --ca ../esp32-ble-wifi/emqx-ca.der --experimental-profile recordings/prototype/20261211-usb/prototype-profile.json --installation dryer-prototype-20261211-usb
```

부착 조건을 확인하지 않은 상태에서는 두 prototype 옵션을 생략해 unknown-only로 실행합니다.
예제 설치 ID는 오늘 자료에 한정합니다. 설치 회차 문자열이 실제 부착 상태를 자동 확인해주는 것은 아닙니다.

도구는 PID뿐 아니라 프로세스 명령의 경로도 확인한 뒤 종료 신호를 보내며, 관련 없는 PID는 종료하지 않습니다.
시작 실패 시 자신이 시작한 프로세스만 정리합니다. 새 URL DNS 전파는 최대 90초 기다립니다.
기존 Cloudflare config가 있으면 덮어쓰지 않고 시작을 거부합니다.

## 웹 표시

- API 미설정: NOT CONNECTED.
- API 연결됨, 아직 센서 패킷 없음: SENSOR WAIT / API 연결됨 · 센서 대기.
- 신호가 있으면 마지막 수신과 작동/정지/확인 불가 표시.
- 신호가 끊기거나 오래되면 확인 불가. 센서를 떼어둔 상태를 정지로 추정하지 않음.
- 기존 ‘5층 왼쪽’ 위치 단정을 제거하고 센서 부착 건조기로 표시. 3D와 도식은 대표 모형.
- 별도 검증 안내 배너는 표시하지 않음. 실제/시뮬레이션 출처 구분은 유지.

센서가 꺼져 있는 동안 빈 machines 응답은 정상입니다. 저장된 과거 CSV를 최신 신호처럼 API에 넣지 않습니다.
API 시작 전 수집한 CSV는 API 서버의 수신 이력에 자동으로 들어가지 않습니다.

## 배포 확인

app-config.json에는 인증정보/쿼리 없는 HTTPS API 주소만 설정합니다.
배포 전 확인: 실제 HTTPS 응답 200, Cache-Control=no-store, 정확한 CORS origin, POST 405, 비밀 설정 경로 404.
Pages 빌드의 commit이 배포 커밋과 일치하는지 확인하고 실제 공개 사이트에서 API 연결/대기 화면을 확인합니다.
기존 lab.html과 실습 주소는 보존합니다. 센서 펌웨어는 변경하지 않습니다.
