# DormDry 분리 검증 결과

## 범위

이번 작업은 웹/호스트 코드와 GitHub Pages 배포만 대상으로 합니다.
손상 의심 ESP32 전원 연결, USB/serial 도구, 펌웨어 업로드/복구, 실제 하드웨어 테스트를 수행하지 않았습니다.
실제 EMQX에 애플리케이션 명령을 발행하는 테스트도 수행하지 않았습니다.

## 보존 및 백업

- 기준 커밋: 7c5e92244125fa17a4a9cbcbfd1919d3d896d68f.
- 백업 브랜치: backup/pre-dormdry-20261130.
- lab.html은 기준 index.html과 바이트 동일.
- 기존 led-remote.mjs/controller.html/dryer.glb/test-led.mjs도 바이트 동일.
- 보드·기존 노트북 프로젝트 소스는 이번 작업에서 수정하지 않음.

## 통과한 테스트

### 기존 RGB / 신규 상태 / 정적 보안

`npm test`

- 기존 test-led.mjs RGB 매핑·TTL 전송·rate limit·세션/펌웨어 gating 테스트 통과.
- Node 테스트 9개 통과: 전체 실습 소스 보존, 실제 모드 기본 unknown,
  실제 스키마/시각/장비 검증, stale→offline, 시뮬레이션 격리,
  HTTPS URL 검증, credentials=omit GET, 실패 시 닫힌 처리,
  공개 앱의 MQTT client/로그인/발행 코드 부재.

### gateway 호스트 테스트

`npm run test:gateway`

- Python 6개 통과: 관측 전 unknown, 중복·retained·stale·단절 처리,
  독립 판별기 확장/예외 처리, 잘못된 숫자/샘플 거부,
  RMS 특징 추출, 정제된 GET API/CORS 및 POST 거부.
- 이 테스트는 로컬 HTTP 서버만 사용하며 실제 MQTT 연결을 하지 않음.

### 모바일 브라우저 회귀 / 신규 기능 / 실제 3D

`npm run test:browser`

- Playwright 5개 통과 (390×844 모바일 viewport).
- 실제 기본 미연결/unknown, 명시적 시뮬레이션, 모드 복귀 초기화, 가로 넘침 없음.
- 모의 실제 API의 오래된 관측은 offline; 시뮬레이션 중 실제 API polling 중지;
  장애 시 가상 데이터로 자동 전환하지 않음.
- 늦은 실제 응답이 시뮬레이션을 덮어쓰지 않음.
- 실습 회귀: 가짜 MQTT로 pose 구독·자세 반영, RGB pulse 발행,
  off 요청, 수동 모드의 센서 무시/센서 모드 복귀 확인.
- 실제 Three.js 0.180.0/WebGL로 기존 dryer.glb 렌더링 확인.
  이 테스트만 CDN 경로를 동일 버전 로컬 dev dependency로 대체해 외부 CDN 변동을 배제함.
- 공개 앱 시뮬레이션에서 WebSocket 연결 0건, 보드로 명령 발행 없음.
- CDN/WebGL 실패 폴백 경로도 별도 테스트.
- 브라우저 엔진 다운로드 지연으로 설치된 Chromium 캐시를
  PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH로 지정해 실행. 기본 재현법은 npx playwright install chromium.

### 기존 ESP32 프로젝트의 호스트 회귀

원 프로젝트에서 아래 명령 수행 (모의 장치/호스트 전용):

`python -m unittest -q test_wifi_control test_mqtt_telemetry test_mqtt_monitor test_pose_bridge test_led_control`

65개 통과. 실제 장비 테스트가 아니며 보드에는 접근하지 않음.

## 배포 확인

구현 커밋 `9ac4860`의 main push 및 Pages built 이후 다음 항목을 외부 HTTP로 확인했고 `deployment-check.json`에 기록했습니다.
호스트 Python 기본 CA 저장소의 인증서 오류는 검증을 끄지 않고 OS 신뢰 저장소를 사용하는 curl로 전환해 확인했습니다.

- /mqtt-dryer/ 응답 200 및 DormDry HTML과 로컬 소스 일치.
- /mqtt-dryer/lab.html 응답 200 및 원 실습 HTML과 일치.
- app/main.mjs, app-config.json, led-remote.mjs, dryer.glb 응답 및 해시 일치.
- JS 모듈의 JavaScript Content-Type 확인.
- 모두 HTTP 200이며 로컬 소스/자산과 바이트 동일.
- 실제 공개 URL 브라우저 확인(`public-browser-check.json`): DormDry 타이틀 및 명시적 시뮬레이션 전환 성공,
  WebSocket 0건, lab.html의 기존 제어 UI 표시 확인. 실습 브로커 연결 버튼은 누르지 않음.
- 스크린샷: images/dormdry-real-unconfigured.png, images/dormdry-simulation.png (로컬 모바일 테스트 화면).

## 미검증 / 후속 구성 필요

- 실제 HTTPS 중계 서버 운영 배포, 계정/ACL 설정: 아직 하지 않음.
- 실제 센서 스트림 → gateway → 공개 앱 전체 경로: 하드웨어 없이 모의 API로만 검증.
- 진동 기반 건조기 작동 상태 판별: 확장 인터페이스만 제공, 기본 unknown. 임계값/모델 미보정.
- 기숙사 현장 장비 수/장소 이름/사용 가능 상태: UI 프로토타입이며 실시간 시설 정보가 아님.
- 예약/남은 시간/푸시 알림/원격 건조기 제어: 제공하지 않음.
- 실습의 실제 센서/RGB 물리 연동: 기존 구현 보존 및 모의 회귀만 확인; 이번에 재시험하지 않음.
- 공개 서버가 real로 표시한 데이터의 신뢰/운영 보안은 HTTPS 서버·ACL 구성에 의존.
