# DormDry / MQTT 실습 페이지

같은 GitHub Pages 저장소에서 **실습용 양방향 MQTT 트윈**과 **공개 사용자용 DormDry**를 분리합니다.

| 페이지 | URL | 목적 |
| --- | --- | --- |
| DormDry | https://macaronmashijjyeo.github.io/mqtt-dryer/ | 모바일 건조 현황·3D 모델·명시적 시뮬레이션 |
| 실습 | https://macaronmashijjyeo.github.io/mqtt-dryer/lab.html | 기존 ESP32 자세 연동·MQTT 구독·웹 조작/RGB 발행 |

## 보존한 기존 기능

- 기준 커밋 `7c5e922`의 index.html 전체를 **바이트 동일하게 lab.html로 복사**했습니다.
- `led-remote.mjs`, `controller.html`, `dryer.glb`, `test-led.mjs`는 변경하지 않았습니다.
- 기존 실습 브로커/토픽/실행 구조 유지. 실습 가이드는 [docs/LAB_GUIDE.md](docs/LAB_GUIDE.md).
- 기준 버전 백업 브랜치: `backup/pre-dormdry-20261130`.
- 펌웨어·노트북 중계 코드는 이번 웹 분리 작업의 수정 대상이 아닙니다.

## DormDry 체험

대상: **2026-12-11 측정한 센서 부착 건조기 1대**입니다. 다른 건조기까지 자동 일반화하지 않습니다.
화면의 세탁실 배치와 3D는 대표 모형이며, 표시 위치가 실제 부착 위치를 뜻하지 않습니다.
목적: 방에서 작동 여부를 먼저 확인해 확인용 왕복을 줄이는 것입니다.

1. 화면은 대상 건조기 1대 중심입니다. 상태는 **작동 중(RUNNING) / 작동 중 아님(NOT RUNNING) / 확인 불가(UNKNOWN)** 세 가지만 씁니다.
   - 데이터 계약의 `available`·`complete`는 "작동 중 아님"으로 표시합니다. **"사용 가능"이라고 표시하지 않습니다.** 작동이 멈춰도 안에 빨래가 남아 있을 수 있습니다.
   - 작동 중 아님에는 초록색을 쓰지 않습니다(회색).
   - `offline`·`unknown`·미연결·서버 오류는 "확인 불가"로 표시하고 이유를 함께 보여줍니다.
2. 마지막 수신 시각, 상태 변경 시각, 현재 상태 경과, 데이터 신뢰도(실시간 ≤10초 / 지연 10–30초 / 확인 불가 >30초 / 가상)를 표시합니다.
   상태 변경 시각은 현재 API에 없어서 "서버 미제공"으로 표시하고 추정하지 않습니다. 값이 있어도 잘못된 형식이면 "확인 불가"로 표시합니다.
   이 시각은 현재 상태로 바뀐 시각 하나라서, 작동 시작·종료·전체 작동 시간을 모두 알려주지는 않습니다.
   확장 제안(v3, 미합의)은 [docs/API_PROPOSAL.md](docs/API_PROPOSAL.md)에 있습니다.
3. 나머지 건조기 3대는 세탁실 배치도에 "대상 외"로만 표시하고, 세탁기 4대에도 상태를 그리지 않습니다. 사용 가능 대수 표시는 없앴습니다.
4. 화면 순서: 데이터 모드 → 세탁실 배치도 → 대상 건조기 상태 → 3D → 설명. 넓은 화면(900px 이상)에서는 왼쪽에 데이터 모드·배치도·3D·설명, 오른쪽에 상태 카드를 둡니다.
5. 루트 URL의 기본은 **실제 데이터** 모드입니다. **시뮬레이션 체험**을 고르면 상단 고정 바, SIMULATION 배지, 카드·세탁실·3D의 가상 표시가 함께 나타납니다.
   실제 모드로 돌아오면 가상 상태를 모두 지웁니다. 시뮬레이션은 MQTT 연결·발행이나 실제 장비 제어를 하지 않습니다.
6. **3D 세탁실**: 같은 `dryer.glb`를 한 번만 내려받아 건조기 4대로 복제하고, 단순 형상의 세탁기 4대 위에 올립니다.
   대상 건조기(가장 왼쪽 위)만 실제 질감·상태 색·테두리·"대상 건조기" 말풍선을 쓰고, 나머지는 회색입니다. 회전은 보기 전용입니다.
   3D(약 13MB)는 패널이 화면에 가까워질 때 불러오고, 데이터 절약 모드에서는 버튼을 눌러야 불러옵니다. 화면 밖에서는 렌더링을 멈춥니다.
   드럼 회전은 다음 단계 작업입니다. GLB가 단일 메시라 드럼이 분리돼 있지 않습니다.

**app-config.json은 Mac 기반 임시 HTTPS API에 연결하도록 설정했습니다.**
판별기는 오늘 자료 기반 프로토타입을 명시적으로 켜서 사용합니다. 센서 데이터가 없으면 확인 불가로 표시하며, 과거 기록을 최신 신호로 넣지 않습니다.
Mac이 꺼지거나 터널이 종료되면 API를 조회할 수 없습니다. 남은 시간/예약/알림 기능은 없습니다.
실행·종료·주소 갱신: [docs/LIVE_SERVICE.md](docs/LIVE_SERVICE.md). 판별기/재생: [docs/PROTOTYPE.md](docs/PROTOTYPE.md).
3D/WebGL/CDN 로딩 실패 시 기본 그림을 표시하며 상태 화면은 계속 작동합니다.

## 인증정보·권한 경계

- 공개 DormDry는 MQTT.js/LED 발행 모듈을 로드하지 않고 HTTPS 상태 API를 **GET으로만** 조회합니다.
- 공개 코드/설정에 실제 MQTT 계정 비밀번호·토큰·쓰기 권한을 포함하지 않습니다.
- 읽기 전용 MQTT 구독은 **별도 서버**에서만 수행합니다. `gateway/`는 배포 가능한 예제이며 GitHub Pages에서 실행되지 않습니다.
- 상시 운영은 EMQX ACL로 telemetry/status 구독만 허용하고 모든 publish를 거부하는 전용 계정을 사용해야 합니다.
  현재 Mac 프로토타입은 기존 계정을 서버 비공개 파일에서 읽고 API 코드에서는 구독만 수행합니다. 별도 구독 전용 ACL 생성/검증은 아직 하지 않았습니다.
- 정적 사이트/숨긴 버튼/공개 lab.html URL은 권한 경계가 아닙니다. 실습의 쓰기는 사용자가 본인 계정으로 직접 인증한 경우에만 가능합니다. 실습 계정을 공개하거나 저장하지 마세요.
- 공개 API는 원시 센서/기기 자격증명 대신 장비 상태와 관측 시각만 노출합니다. 세부 사항: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## 파일 구조

- `index.html`, `app/`: 모바일 UI, 순수 상태 계약(`state.mjs`), 독립 시뮬레이션, 읽기 전용 실제 데이터 어댑터, 3D 뷰어.
- `app/display.mjs`: 계약 상태 5종 → 화면 상태 3종 변환, 신뢰도·시각 문구 (순수 함수). `app/room.mjs`: 대표 세탁실 모형과 센서 부착 대상.
- `app-config.json`: 비밀 없는 실제 API URL 설정.
- `lab.html`, `led-remote.mjs`, `controller.html`: 기존 실습 페이지/모듈.
- `dryer.glb`: 두 페이지가 공유하는 기존 모델 (중복 복사 없음).
- `gateway/server.py`, `gateway/classifier.py`: MQTT 서버 구독/정제 API와 독립 진동 판별 인터페이스.
- `tests/`, `test-led.mjs`, `gateway/test_gateway.py`: 기존 회귀/신규 상태/보안/모바일/3D 테스트.

## 설치 전 진동 신호 분석 도구

`tools/run_vibration_demo.command` 또는 `python3 tools/vibration_monitor.py --demo --seconds 30 --open`으로
원본 XYZ·합성 가속도·방향 독립 1차원 진동·RMS를 로컬에서 확인할 수 있습니다.
실제 MQTT 구독·기존 CSV 재생·정지 노이즈 프로필을 지원하며 원본과 처리값을 함께 저장합니다.
이는 작동 상태 판별기가 아닌 독립 신호 처리 단계입니다. 실습/공개 앱/API에는 자동 적용하지 않습니다.
사용법·백엔드 인수인계·미검증 항목은 [docs/VIBRATION_PIPELINE.md](docs/VIBRATION_PIPELINE.md)를 참고하세요.

## 로컬 실행과 테스트

정적 페이지는 빌드 없이 실행됩니다.

```bash
python3 -m http.server 8766 --bind 127.0.0.1
# DormDry: http://127.0.0.1:8766/
# 실습: http://127.0.0.1:8766/lab.html
```

테스트 의존성은 개발 전용입니다. 실제 페이지는 npm 없이 GitHub Pages에서 실행됩니다.

```bash
npm ci
npm test
npm run test:gateway
npx playwright install chromium
npm run test:browser
```

브라우저 다운로드가 어려운 환경에서는 설치된 호환 Chromium 경로를
`PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` 환경변수로 지정할 수 있습니다.
3D 테스트는 동일 버전 Three.js 0.180.0을 로컬 dev dependency로 대체 공급하며 실제 WebGL/GLB를 렌더링합니다.
실습 회귀 테스트는 가짜 MQTT를 사용해 실제 발행/보드 접근을 하지 않습니다.

## 배포·후속 작업

- Pages 배포는 기존과 같이 **main 브랜치 루트**입니다. 기존 루트 URL은 유지하고 lab.html만 추가합니다.
- 계획: [docs/DORMDRY_PLAN.md](docs/DORMDRY_PLAN.md).
- 검증 결과/미검증 항목: [docs/VALIDATION.md](docs/VALIDATION.md).
- 실제 API 연결: [gateway/README.md](gateway/README.md).
- 기본 판별기는 unknown-only이며 오늘 건조기용 `PrototypeClassifier`는 프로필·설치 ID 옵션으로 활성화합니다. 새 부착 조건에서는 기준을 다시 확인합니다.
- 이번 작업에서는 손상 의심 보드의 전원/USB/펌웨어/실제 하드웨어 테스트를 수행하지 않습니다.
