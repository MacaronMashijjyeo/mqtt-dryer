# MQTT 모델 ↔ ESP32

기존 센서 자세 구독을 유지하고, 웹 슬라이더로 모델을 직접 조작할 때
ESP32-S3 Super Mini의 GPIO48 NeoPixel에 회전각에 따른 RGB LED 펄스를 보냅니다.
카메라 OrbitControls 회전/센서 수신 자체는 LED를 켜지 않습니다.

## 공개 페이지 사용법 (3줄)

1. https://macaronmashijjyeo.github.io/mqtt-dryer/lab.html 에서 브로커를 클라우드로 선택하고 본인의 MQTT 계정으로 연결합니다 (내 ID: `dryer`).
2. `센서 따라가기` 모드에서는 ESP32 Wi-Fi 연결 후 노트북의 `mqtt_monitor.py --pose-id dryer`를 실행하고 보드를 기울입니다.
3. `웹에서 직접 조작 (LED)` 모드에서는 회전 슬라이더/색 테스트 버튼으로 모델을 조작하면 보드 RGB LED가 변하고, 멈추면 자동 소등됩니다.

비밀번호는 페이지의 입력칸에서만 입력하며 공개 소스나 URL에 포함하지 않습니다.

## 로컬 확인

```bash
cd /Users/sy/mqtt-dryer
python3 -m http.server 8766 --bind 127.0.0.1
```

http://127.0.0.1:8766/lab.html 를 열고:

1. 보드 Wi-Fi 연결 / EMQX 배포 Running 확인.
2. ① 브로커: 클라우드 선택. 기본 주소 `wss://k2f27fd8.ala.asia-southeast1.emqxsl.com:8084/mqtt`, 사용자 `tkfk_mqtt`, MQTT 비밀번호 입력.
3. ② ID `dryer` → 연결하고 구독.
4. ④ ESP32 기기 ID `e072a1e6e010`, `RGB 명령 준비됨` 확인 (새 RGB 펌웨어 설치 필요).
5. 제어 모드를 `웹에서 직접 조작 (LED)`로 바꾸고 **rx/ry/rz 회전 슬라이더** 조작.
6. rx=180°만 설정하면 빨강, ry=180°만 설정하면 초록, rz=180°만 설정하면 파랑.
   여러 축은 혼합색. 색 테스트 버튼도 해당 자세로 모델을 회전시킵니다.
   모두 0°면 소등, 위치(x/y/z)만 바꾸면 색은 바뀌지 않습니다.
   멈추면 약 0.35~0.6초 내 자동 소등.
7. `센서 따라가기`로 전환하면 기존 센서 모델 연동으로 복귀.

직접 조작 모드에서는 수신 pose를 모델에 반영하지 않아 제어 충돌을 방지합니다.
원본 센서 전송/노트북 CSV 저장은 계속됩니다. 수동 슬라이더는 현재 브라우저 모델을 조작하며
pose 토픽에 다시 발행하지 않습니다. 웹 직접 조작 → LED에는 노트북 pose 변환 프로세스가 필요 없습니다.

## 제출용 색 매핑 규칙 (1줄)

`R=round(24×min(|rx|,180)/180), G=round(24×min(|ry|,180)/180), B=round(24×min(|rz|,180)/180)` — 회전각은 도 단위, 음/양 각도의 밝기는 동일, 각 채널 0~24로 제한.

`회전각 RGB 계산값`은 전송할 계산값의 미리보기이며 실제 수신 확인이 아닙니다.
`마지막 수신 RGB`는 보드가 수락한 마지막 색, `현재 RGB`는 상태 발행 시점의 색입니다.
상태는 최대 15초 주기라 TTL 소등 후 현재 RGB가 0으로 보이는 것이 정상입니다.

## MQTT 계약

- 보드 상태 구독: `esp32/e072a1e6e010/status` (retained; 상태 최대 15초 주기).
- LED 명령 발행: `esp32/e072a1e6e010/led/set` (QoS0, retain=false).
- 명령 예: `{"cmd":"pulse","boot_id":"현재 status의 boot_id","t":UNIX밀리초,"ttl_ms":600,"rgb":[24,0,0]}`.
- rgb는 정수 3개의 배열이며 각 값 0~24. 누락/범위 초과/실수/bool은 보드에서 거부하며 기존 TTL도 연장하지 않음.
- `status.led.rgb_max=24`인 펌웨어에서만 웹이 명령 준비 상태로 전환.
- `status.led.rgb`는 현재 출력, `last_rgb`는 마지막 수락 색(자동 소등 후에도 유지).
- `cmd=off`는 즉시 소등. firmware에서 ttl 범위 100~1000ms 강제.
- firmware는 현재 boot_id와 발행 시간(과거 3초/미래 2초 허용)을 검사하고 retained 명령을 무시.
- 브라우저는 초당 최대 10회 pulse, 오프라인 QoS0 큐 비활성화.
- 페이지 숨김/종료/모드전환 시 off를 시도하지만 전달 보장은 없으므로 firmware TTL이 최종 안전장치.
- 보드 MQTT 단절/실행 종료 시 즉시 소등. 연결이 복구돼도 새 조작 전에는 점등하지 않음.
- `status.led.commands`는 보드가 수락한 명령 수. 웹의 전송만으로 처리 완료라고 표시하지 않음.
- EMQX ACL에서 브라우저의 명령 발행/상태 구독과 보드의 명령 구독/상태 발행을 허용해야 함.
- 명령은 인증된 브로커 내 토픽 ACL에 의존하며, 별도 서명/공격자 차단 프로토콜이 아님.
- MQTT 비밀번호를 소스/URL/localStorage에 저장하지 않음. 페이지 입력칸에서만 사용.

## 펌웨어

`/Users/sy/esp32-ble-wifi/`의 `wifi-mqtt-rgb-1` 펌웨어와
`mqtt_telemetry.py`, `led_control.py`, 기존 CA/설정 파일이 필요합니다.
`prepare_install.py`가 LED 모듈까지 설치하도록 갱신되어 있습니다.
변경 전 펌웨어 백업: `/Users/sy/esp32-ble-wifi/backups/pre-led/`.
녹색 단색에서 RGB로 바꾸기 전 파일: `/Users/sy/esp32-ble-wifi/backups/pre-rgb/`.

## 검증과 배포

```bash
node test-led.mjs
```

- RGB 변경 후 파이썬 자동 테스트 65개 통과 (기존 CSV/센서/pose 포함).
- 웹 명령 모듈 테스트: 각도별 RGB/범위 제한/잘못된 각도/구 펌웨어 차단/session gating/pulse rate/no-retain/offline 처리 통과.
- RGB 펌웨어 `wifi-mqtt-rgb-1` 보드 설치 완료. GPIO48에서 빨강/초록/파랑/노랑 출력 및 각 색의 TTL 자동 소등 유한 테스트 통과.
- 새 펌웨어 8초 실행: 센서 샘플 390개, 정상 종료 확인.
- 이후 로컬 웹 → EMQX → 보드 RGB 경로 확인: 보드 명령 처리 175→291회 증가, 출력 RGB `[6,4,24]` 보고. 사용자도 로컬 동작 확인.
- 아래 실물 검증 기록은 **이전 녹색 단색 버전**에 대한 결과임.
- 실제 GPIO48 LED 3회 점등/TTL 자동 소등 유한 테스트 통과.
- 실제 8084 WSS 명령 발행 → 보드 처리 카운터 증가 → 자동 소등 상태 확인.
  동시 센서 데이터 23개 배치 발행, 폐기 0개.
- 사용자가 로컬 페이지에서 모델/LED 동작 확인. 공개 페이지에서도 연결 후 양방향 최종 확인 필요.
- 배포 대상: GitHub Pages `main` 브랜치 루트. 웹 파일 `index.html`, `led-remote.mjs` (GLB/기존 controller.html 유지).
