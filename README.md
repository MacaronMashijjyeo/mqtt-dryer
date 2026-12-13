# DormDry — 기숙사 건조기 디지털 트윈

**GitHub Pages 실행 화면 → [DormDry 웹 열기](https://macaronmashijjyeo.github.io/mqtt-dryer/)**

## 01. 프로젝트 소개

기숙사 건조기가 작동 중인지 방에서도 확인하기 위해 만든 IoT 디지털 트윈입니다.<br>
세탁실까지 갔다가 건조기가 작동 중이라 다시 돌아오는 불편을 줄이는 것이 목표입니다.<br>
실제 건조기 한 대에 부착한 MPU6050의 진동을 ESP32-S3로 측정하고, MQTT를 통해 웹에 전달합니다.<br>
웹에서는 실제 세탁실을 스캔한 3D 공간과 함께 ‘작동 중 / 작동 중 아님 / 확인 불가’를 표시합니다.

## 02. 실생활 유용 기능

- **원격 작동 확인:** 보조배터리로 전원을 공급받는 ESP32가 저장된 Wi-Fi 또는 휴대폰 핫스팟에 연결해 실제 진동 데이터를 전송합니다.
- **보기 쉬운 상태 표시:** 웹의 상태 문구·색·3D 대상 테두리로 센서가 부착된 건조기 한 대의 상태를 확인합니다. 3D의 흔들림은 상태를 설명하는 시각 효과이며 실제 진동 변위가 아닙니다.
- **실제 데이터와 시뮬레이션 분리:** 실제 모드에서 통신이 끊기거나 판단할 근거가 부족하면 ‘확인 불가’로 표시합니다. 시뮬레이션은 화면 동작 확인용으로 별도 구분합니다.
- **주의:** ‘작동 중 아님’은 **빈 건조기·사용 가능·건조 완료를 보장하는 뜻이 아닙니다.** 내부의 빨래 유무는 측정하지 않습니다.

### 현장 사용 결과

2026년 12월 13일, 실제 기숙사 건조기에 센서를 계속 부착한 상태로 사용했습니다. 건조기의 작동·정지 상태를 현장에서 직접 확인하며 웹 표시와 비교했고, **확인한 상태들이 ‘작동 중 / 작동 중 아님’ 표시와 일치했습니다.** 인접 세탁기·건조기가 작동하는 조건에서도 상태 구분을 확인하고 시연 영상에 기록했습니다.

## 03. 사용법

### 웹과 소스 경로

| 항목 | 경로 |
|---|---|
| DormDry 웹 | **https://macaronmashijjyeo.github.io/mqtt-dryer/** |
| GitHub 전체 소스 | https://github.com/MacaronMashijjyeo/mqtt-dryer |
| 전체 펌웨어 `main.py` | [`esp32/main.py`](esp32/main.py) |
| 웹 HTML / JavaScript | [`index.html`](index.html), [`app/`](app/) |
| 실제 커밋 이력 | https://github.com/MacaronMashijjyeo/mqtt-dryer/commits/main/ |
| 이전 양방향 통신 실습 | https://macaronmashijjyeo.github.io/mqtt-dryer/lab.html |

### 시연 영상

- [시연 영상 1](https://youtu.be/Ism0D9oq0Vs?si=fh0ZLLa3B0fUiu7t)
- [시연 영상 2](https://youtu.be/gB_hwV7blHU?si=EI_vOd8VH5rfs4XY)

### 센서 부착 사진

![실제 건조기 외부에 부착한 MPU6050·ESP32와 보조배터리](docs/images/sensor-installation.jpg)

실제 설치 사진입니다. 건조기 외부의 MPU6050, 연결된 ESP32와 보조배터리를 볼 수 있습니다. 절연테이프를 사용했으며 이번 설치·탈착에서 외관 손상이나 제거 문제는 관찰되지 않았습니다.

<details>
<summary>설치 전경과 현장 시연 사진 더 보기</summary>

![대상 건조기와 보조배터리 설치 전경](docs/images/sensor-installation-overview.jpg)

![실제 웹의 작동 중 표시와 현장 안내 메모](docs/images/sensor-field-demo.jpg)

사진 원본은 사용자 제공 `IMG_7502.jpg`, `IMG_7501.jpg`, `IMG_7500.jpg`입니다. 공개용 사본은 JPEG로 변환하고 EXIF/GPS 메타데이터를 제거했습니다.

</details>

### 실제 사용 순서

1. 센서는 허가된 건조기 외부에 절연·고정합니다. 전원을 끈 상태에서 MPU6050을 **3.3V / GND / SDA GPIO8 / SCL GPIO9**에 연결하고, 기기 내부·고온부·통풍구에는 손대지 않습니다.
2. 최초 1회 USB로 펌웨어와 지원 파일을 설치합니다. 설치 명령과 비공개 설정 방법은 [`docs/BUILD_AND_RUN.md`](docs/BUILD_AND_RUN.md)를 참고합니다.
3. PC에서 `esp32/wifi_control.py`를 실행해 BLE로 Wi-Fi를 설정합니다. 메뉴 2에서 연결하고 **기본 또는 예비로 저장**합니다. 아이폰 핫스팟은 ‘호환성 최대화’를 켜고 보드 가까이에 둡니다.
4. 연결·저장 성공을 확인한 뒤 전원 케이블을 보조배터리로 옮깁니다. 재부팅 시 기본 → 예비 순으로 자동 연결하므로 연결과 최초 판정까지 약 1분이 걸릴 수 있습니다.
5. **Mac의 MQTT 수신/API 서버·인터넷·HTTPS 터널은 계속 실행**합니다. 보드가 보조배터리를 쓰더라도 현재 배포의 웹 중계 서버는 Mac이므로 Mac을 잠재우면 안 됩니다.
6. 웹의 실제 모드에서 `LIVE`와 상태를 확인합니다. 최초에는 `Checking status`가 표시될 수 있습니다. `In motion`은 작동 중, `At rest`는 작동 중 아님입니다.

> 공개 웹을 보는 사람은 MQTT 비밀번호가 필요 없습니다. 재설치자는 별도의 비공개 연결 설정이 필요하며, 비밀번호·Wi-Fi 프로필·생성된 설치 파일은 Git에 포함하지 않습니다.

## 04. 시스템 구조

```text
MPU6050 ─I²C→ ESP32-S3 ─Wi-Fi/핫스팟, MQTT/TLS 8883→ EMQX
                  ↑ 보조배터리                         ↓ 구독
                                             Mac Python API
                                                     ↓ HTTPS 터널
                                      GitHub Pages 웹 / Three.js 3D
```

현재 보조배터리 모드는 **보드가 직접 MQTT를 발행**합니다. `usb_main.py`와 `usb_mqtt_bridge.py`는 Wi-Fi가 불안정할 때 사용했던 대안이며 현재 기본 경로가 아닙니다.

### 파일별 역할

| 파일 | 역할 |
|---|---|
| `esp32/main.py` | 실제 MicroPython 전체 진입점. 부팅·BLE 설정·Wi-Fi 자동 연결·센서/MQTT 태스크 실행 |
| `esp32/wifi_reconnect.py` | 기본/예비 Wi-Fi 저장, 재부팅 자동 연결, 연결 실패 재시도 |
| `esp32/mqtt_telemetry.py` | MPU6050 목표 50Hz 수집, JSON 배치, 인증서 검증 TLS, QoS 1 전송·연결 상태 |
| `esp32/led_control.py` | GPIO48 NeoPixel RGB 명령 처리 및 오래된 명령 방지 |
| `esp32/wifi_control.py`, `prepare_install.py` | **PC용** BLE 설정 도구와 지원 파일 설치 코드 생성기 |
| `esp32/usb_main.py`, `usb_telemetry.py`, `usb_mqtt_bridge.py` | 선택적 USB 전송 대안. 보드 → USB → Mac → MQTT |
| `esp32/mqtt_monitor.py`, `pose_bridge.py`, `dashboard.html` | 보존한 이전 실습의 수신·자세 변환·그래프 도구 |
| `index.html`, `app/main.mjs`, `app/styles.css` | 웹 진입점, DOM/모드 연결, 스타일 |
| `app/real-source.mjs`, `state.mjs`, `display.mjs` | 읽기 전용 API 조회, 데이터 검증·시각 만료, 화면 상태 변환 |
| `app/viewer.mjs`, `room.mjs`, `target-dryer.mjs`, `gap-fill.mjs` | Three.js 공간, 스캔 모델, 대상 표시와 빈 공간 보정 |
| `app/simulation.mjs` | 실제 데이터와 분리된 시뮬레이션 |
| `gateway/run.py`, `runtime_config.py`, `server.py` | MQTT 구독, 비공개 실행 설정, 장치/부팅 세션 검증, GET 전용 상태 API |
| `gateway/vibration.py`, `prototype_classifier.py` | 축별 필터·RMS·품질 검사와 프로토타입 상태 판정 |
| `gateway/local_service.py`, `app-config.json` | Mac API/터널 관리, 공개 API 주소 설정 |
| `profiles/dryer-1.prototype.json` | 현재 한 대의 설치 조건에서 얻은 판정 임계값·필터 설정 |
| `tools/prototype_replay.py`, `vibration_monitor.py` | 측정 데이터 분석·재생 검증 도구 |
| `tests/`, `gateway/test_*.py`, `esp32/test_*.py` | 웹·API·펌웨어 로직·호스트 도구의 자동 테스트 |

### MQTT 토픽과 API

대상 물리 장치 ID는 `e072a1e79cd0`, 웹의 논리 ID는 `dryer-1`입니다.

| 토픽 | 용도 |
|---|---|
| `esp32/e072a1e79cd0/telemetry` | 실제 가속도·자이로·온도 배치, QoS 1 |
| `esp32/e072a1e79cd0/status` | 연결·센서 상태, retained / Last Will |
| `esp32/e072a1e79cd0/led/set` | 이전 실습용 RGB 명령. DormDry 실제 모드에서는 발행하지 않음 |
| `khu/pcomp/dryer/pose` | 이전 `lab.html`의 자세 시각화용 별도 토픽 |

웹은 MQTT에 직접 접속하거나 명령을 발행하지 않고 HTTPS `GET /api/status`만 조회합니다. API는 장치별 상태와 실제 수신 시각 등을 제공하며 원본 센서값·비밀번호·부팅 ID는 공개하지 않습니다. MQTT 상세는 [`docs/BUILD_AND_RUN.md`](docs/BUILD_AND_RUN.md)를 참고합니다.

### 상태 판정 기준

생성형 AI가 상태를 추론하는 방식이 아니라, 실측 데이터에 맞춘 **RMS 임계값·히스테리시스 규칙**입니다.

- 각 가속도 축에 **0.5Hz 하이패스 → 15Hz 로우패스**를 먼저 적용하고, 합성 진동의 **2초 RMS**를 약 1초마다 평가합니다.
- RMS **≥ 0.0098686g가 5초 지속**하면 작동 중, **≤ 0.0063513g가 8초 지속**하면 작동 중 아님입니다. 두 임계값 사이에서는 기존 판정을 유지합니다.
- 초기 정착·과도한 흔들림·클리핑·샘플 공백을 품질 검사합니다. 짧은 품질 공백은 최근 확정 상태를 **최대 15초** 유지하되 연속 확인 증거는 초기화하며, 반대 데이터 조각으로 이전 상태를 무기한 연장하지 않습니다.
- 근거가 계속 부족하면 `unknown`, 실제 연결 단절 또는 **30초 초과 미수신**이면 `offline`으로 처리합니다. 웹에서는 둘 다 확인 불가이며, 신선한 데이터의 최초 판정 대기는 `Checking status`로 구분합니다.
- API의 `available`은 내부 호환 이름이며 **작동 중 아님**만 의미합니다. 상세: [`docs/PROTOTYPE.md`](docs/PROTOTYPE.md), [`docs/VIBRATION_PIPELINE.md`](docs/VIBRATION_PIPELINE.md).

### 3D 모델·이미지 출처

- **세탁실:** 사용자가 Scaniverse로 만든 `서천동.glb` 기반. [`tools/room_glb.mjs`](tools/room_glb.mjs)로 텍스처를 경량화한 [`assets/laundry-room.glb`](assets/laundry-room.glb)를 사용합니다.
- **대상 건조기:** 제공된 정면 이미지 `Front-Facing LG Dryer with Payment Reader.png`를 크롭한 [`assets/target-dryer-front.jpg`](assets/target-dryer-front.jpg)와 `app/target-dryer.mjs`의 코드 생성 박스를 사용합니다. 실제 3D 진동 변위를 재현하는 것은 아닙니다.
- **이전 실습 모델:** `dryer.glb`는 초기 저장소부터 있던 실습 파일로 `lab.html`에 보존했습니다. 현재 DormDry의 스캔 공간에는 사용하지 않습니다. 상세 출처·변환 기록: [`docs/MODEL_SOURCES.md`](docs/MODEL_SOURCES.md).

## 05. 알려진 한계

임계값은 **측정한 건조기 한 대·부착 조건**용으로 재부착 시 재측정이 필요하며, Mac 서버·Wi-Fi·임시 HTTPS에 의존하므로 상시 무인 서비스는 아닙니다.<br>
**짝 피드백 반영:** 인접 기기 가동 조건과 대상 건조기 가동 조건을 비교했고, 오늘 시험한 조건에서는 인접 진동으로 인한 판정 혼동이 관찰되지 않았습니다. 해당 비교는 시연 영상에도 기록했습니다.<br>
**설치 피드백 반영·대체:** 한·영 안내 메모를 부착했습니다. 자석·벨크로 대신 절연테이프를 사용한 이유는 이번 부착·탈착에서 외관 손상이나 제거 문제가 없었기 때문입니다. 항목별 반영 내용은 [짝 피드백 반영 기록](docs/PEER_FEEDBACK.md)에 정리했습니다.

## 06. 생성형 AI 사용 내역

**ChatGPT(Pi 코딩 에이전트)**로 펌웨어·MQTT·필터/판별기·API·테스트 작성과 오류 분석을 보조받고, 실제 센서 수신과 테스트 결과로 구현을 확인했습니다.<br>
**Claude Code**로 웹 UI·Three.js 공간/대상 표시·반응형 화면을 구현하고 사용자 피드백을 반영했습니다.<br>
**Meshy AI** 모델은 초기 시도 후 최종본에서 제외했으며, 최종 3D는 Scaniverse 스캔과 제공 이미지를 코드로 구성했습니다.
