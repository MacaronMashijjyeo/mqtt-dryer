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

1. 루트 URL을 열면 기본은 **실제 데이터** 모드입니다. API 미설정 시 장비는 ‘확인 필요’이며 가상 사용 가능 상태를 보여주지 않습니다.
2. **시뮬레이션 체험**을 선택하면 가상 건조기 3대와 시나리오(모두 사용 중/사용 가능/오프라인/상태 전환)를 체험할 수 있습니다.
3. 기기 카드를 선택하면 같은 `dryer.glb`로 만든 3D 모델과 상태 상세가 표시됩니다. 모델 회전은 화면 보기 전용입니다.
4. 시뮬레이션에는 실제 장비 데이터가 아니라는 배너·카드 표기를 유지합니다. MQTT 연결/발행이나 실제 장비 제어를 하지 않습니다.
5. 실제 모드로 돌아오면 가상 상태를 제거하고 새 실제 API 결과를 기다립니다.

**현재 실제 API는 미설정(`app-config.json`의 snapshotUrl=null), 진동 판별기는 unknown을 반환하는 확장 지점입니다.**
운영 중인 실제 건조기 상태/남은 시간/예약/알림을 제공한다고 주장하지 않습니다.
3D/WebGL/CDN 로딩 실패 시 기본 그림을 표시하며 상태 화면은 계속 작동합니다.

## 인증정보·권한 경계

- 공개 DormDry는 MQTT.js/LED 발행 모듈을 로드하지 않고 HTTPS 상태 API를 **GET으로만** 조회합니다.
- 공개 코드/설정에 실제 MQTT 계정 비밀번호·토큰·쓰기 권한을 포함하지 않습니다.
- 읽기 전용 MQTT 구독은 **별도 서버**에서만 수행합니다. `gateway/`는 배포 가능한 예제이며 GitHub Pages에서 실행되지 않습니다.
- 서버는 환경변수로 구독 전용 계정을 받아야 하며, EMQX ACL로 telemetry/status 구독만 허용하고 모든 publish를 거부해야 합니다.
- 정적 사이트/숨긴 버튼/공개 lab.html URL은 권한 경계가 아닙니다. 실습의 쓰기는 사용자가 본인 계정으로 직접 인증한 경우에만 가능합니다. 실습 계정을 공개하거나 저장하지 마세요.
- 공개 API는 원시 센서/기기 자격증명 대신 장비 상태와 관측 시각만 노출합니다. 세부 사항: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## 파일 구조

- `index.html`, `app/`: 모바일 UI, 순수 상태 계약, 독립 시뮬레이션, 읽기 전용 실제 데이터 어댑터, 3D 뷰어.
- `app-config.json`: 비밀 없는 실제 API URL 설정.
- `lab.html`, `led-remote.mjs`, `controller.html`: 기존 실습 페이지/모듈.
- `dryer.glb`: 두 페이지가 공유하는 기존 모델 (중복 복사 없음).
- `gateway/server.py`, `gateway/classifier.py`: MQTT 서버 구독/정제 API와 독립 진동 판별 인터페이스.
- `tests/`, `test-led.mjs`, `gateway/test_gateway.py`: 기존 회귀/신규 상태/보안/모바일/3D 테스트.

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
- 향후 판별기 교체는 `VibrationClassifier.update(samples)`에 구현하고 실측 데이터로 보정·검증해야 합니다.
- 이번 작업에서는 손상 의심 보드의 전원/USB/펌웨어/실제 하드웨어 테스트를 수행하지 않습니다.
