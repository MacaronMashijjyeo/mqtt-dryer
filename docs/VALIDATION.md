# DormDry 검증 결과

## 3D 세탁실을 스캔 메시로 교체 (커밋 `4d3c304`, 2026-12-12 배포)

- 사용자 피드백 "스플래팅이 너무 지직거린다"로, 사용자가 만든 Scaniverse 메시 `서천동.glb`(12.8MB, 점 90,675·삼각형 163,262, 8192² JPEG 1장, 확장 없음)로 배경 교체.
  같은 시점 비교에서 메시는 깜빡임·흐림 없이 선명. 렌더링 부담도 스플랫 51만 개보다 작음(헤드리스 3D 테스트 약 40초 → 3초).
- 텍스처 8192² → 4096²(`tools/room_glb.mjs`), 파일 6.3MB. 휴대폰에서 8192² 텍스처는 GPU 메모리 약 256MB가 필요해 위험.
- 대상 건조기 좌표를 메시 기준으로 다시 측정, 스캔된 대상 면 3,066개를 잘라내고 정면 사진 상자로 대체. Spark·`laundry-room.spz`·`tools/splat_fill.mjs` 제거.
- 브라우저 패널(실제 GPU, 375px): 정면 시점에서 큰 건조기·대상(사진)·2단 타워가 나란히 보이고, 확인 불가 주황 테두리 확인.
- 스캔에 천장이 없어 위를 보면 검게 비어 보이던 것을 배경색(밝은 회색)으로 채움. 1.7m 위치는 맞은편 선반이 너무 가까워 1.45m로 당김.
- 기계 벽을 정면 사진(`Straight-on commercial laundry wall.png`)으로 다시 세우는 파사드도 시험했으나, 사용자 판단("사진 씌우기 전이 더 낫다")으로 커밋 전에 제거.
- 사용자 피드백("하얗게 찢어진 것, 찢어진 천장"): 대상 둘레의 흰 틈은 잘라낸 경계 사이로 비친 배경색이었음 → 어두운 받침 상자를 깔고, 앞쪽 자르기를 문 돌출 부분으로 좁혀 바닥이 빠지지 않게 함.
  천장은 2.3m 평면으로 덮고, 벽이 낮게 끝나는 구석은 벽색 띠를 천장까지 세움. 브라우저 패널에서 대상 정면, 창문 쪽 구석, 출입문 쪽, 타워 위쪽을 확인(구석 벽 윗선은 색이 비슷해 약하게만 보임).
- 사용자 피드백("대상 위쪽이 깨졌다"): 앞면보다 살짝 튀어나온 스캔 조작부 띠(0.89~0.99m)가 남아 사진과 같은 깊이에서 겹쳐 그려진 것 → 앞면 6cm 앞까지 높이와 관계없이 잘라 해결.
- 사용자 피드백("천장이 전혀 달라진 게 없다, 자연스럽냐"): 포스터 위 하얀 면은 벽 앞으로 비스듬히 튀어나온 스캔 천장 조각이었고, 그 뒤에 깐 띠는 색이 회색이라 실제 베이지 벽과 달랐음.
  천장 조각을 잘라내고, 띠 색을 벽별 최빈 색으로 칠하고, 천장을 2.6m 흰색으로 올림. 띠를 빨간색으로 칠해 위치를 확인한 뒤 원래 색으로 되돌림.
- 사용자 피드백("벽 위쪽이 다 깨졌다, 올려다보는 각도를 제한하자"): 화면 위쪽 끝이 수평선 위 12°를 넘지 않도록 상한을 화각에 맞춰 계산.
  브라우저 패널에서 최대로 올려다봤을 때 정면·출입문·선반 방향 모두 포스터 높이까지만 보이고 깨진 윗부분·천장이 보이지 않음을 확인.
- 천장을 가우시안 스플래팅으로 덮자는 제안은, 스플랫 촬영본에도 천장이 없어(당시 천장은 주변 색으로 만든 막) 실익이 없어 대신 천장 면에 은은한 그러데이션을 넣음.
- 미검증: 실제 휴대폰 성능·메모리, 진동 세기(정지 화면으로 확인 불가).

---

### 병합과 배포 (2026-12-12)

- 사용자 승인 후 `main`을 `4d3c304`로 fast-forward 병합(origin/main `c329e37`에서 변경 없음). `npm test` 22, `npm run test:gateway` OK, `npm run test:browser` 14 재통과 후 push.
- GitHub Pages 빌드 `built 4d3c304`. 공개 URL의 `index.html`, `lab.html`, `app/*.mjs` 6개, `app/styles.css`, `app-config.json`, `dryer.glb`, `assets/laundry-room.glb`, `assets/target-dryer-front.jpg` 13개 파일이 HTTP 200이고 로컬 `main`과 바이트 동일. 이전 `assets/laundry-room.spz`는 404.
- 공개 URL 확인(headless Chromium, 390×844): 스크롤 전 스캔 요청 0건·후 1건, 대상 사진 1건, 스플랫·`dryer.glb` 요청 0건, `data-target-model=photo`,
  대상 면 2,561개 잘림, 시뮬레이션 작동 중 `data-motion=vibrating`, WebSocket 0건, GET 외 요청 0건, 페이지 오류 0건.

---

## 대상 건조기 정면 사진과 진동 (커밋 `4d3c304`, 2026-12-12 배포)

- 처음에는 사용자 제공 Meshy AI 모델(OBJ)로 대상을 바꾸고 드럼을 돌렸으나, 사용자 피드백("비주얼이 별로, 돌아가는 것 말고 진동")으로 교체.
  AI 모델 파일과 드럼 코드는 커밋 전에 제거.
- 사용자 제공 정면 사진(`Front-Facing LG Dryer with Payment Reader.png`, 1079×1458 RGBA, 배경 투명)을 본체 경계로 잘라 JPEG로 저장하고, 앞면에 붙인 상자로 대상 자리를 채움.
- 상태는 앞면 테두리 빛으로 표시하고 건조기 본체는 칠하지 않음. 작동 중에만 진동, 동작 줄이기면 정지. 사진 로드 실패 시 기존 스플랫 색 방식.
- `viewer.spec.mjs`: 사진 요청 1건, `data-target-model=photo`, 확인 불가·작동 중 아님 `data-motion=still`, 작동 중 `vibrating`, 동작 줄이기 설정에서 작동 중이어도 `still`.
- 브라우저 패널(실제 GPU, 375px): 사진 건조기가 양옆 기계 사이에 맞게 놓이고, 확인 불가 주황·작동 중 빨강 테두리 확인. 진동은 정지 화면으로는 확인할 수 없어 사용자 확인 필요.
- 미검증: 실제 휴대폰 성능. 사진은 촬영본과 조명이 달라 경계가 티 날 수 있음(밝기 0.86으로 맞춤).

---

## 3D 세탁실 실사 촬영본 교체 (커밋 `becb7fe`, 2026-12-11 배포)

기준: `main` `51f7cb4`(백엔드 측 임시 API 연결·대상 표기 변경 포함) 위에서 작업.

### 변경 내용

- 3D 세탁실을 `dryer.glb` 복제본에서 실제 세탁실 가우시안 스플래팅 촬영본으로 교체(`assets/laundry-room.spz`, Spark 2.4.0).
  - 사용자가 보낸 SPZ 3개 중 `DormDry-LaundryRoom.spz`를 사용. `서천동.spz`(같은 촬영의 자르기 전 판본, 바깥 잡점 ±16m)와
    `서천동.spz 2`(점 38만 개, 잡점 ±57m)는 쓰지 않음. 파일은 그대로 복사했고 수정하지 않음.
  - 대상 건조기 위치를 스플랫 광선 교차·위에서 본 단면으로 측정하고, 겹친 상자를 사용자 사진과 대조. 좌표는 `docs/ARCHITECTURE.md`.
  - 대상 영역에만 상태 색을 곱해 질감 유지. "대상 건조기" 말풍선.
  - 화질 개선(사용자 피드백 "퀄리티가 떨어진다"): 처음 판은 ① 주변을 어둡게 하고 대상에 주황을 더하는 효과가 질감을 뭉갰고,
    ② 촬영 동선에서 먼 뒤쪽 시점이라 흐렸고, ③ 픽셀 비율을 1.5로 제한했습니다. 어둡게·더하기·테두리를 없애고 곱하기 색만 남겼고,
    픽셀 비율 최대 2로 바꿨습니다.
  - 시점(사용자 피드백 "각도가 불편하다, 반대편도 잘 찍혀 있지 않나"): 기계 줄에 바짝 붙은 비스듬한 고정 시점을 없애고,
    세탁실 가운데 눈높이에서 360° 둘러보기로 변경.
  - 정면 시점(사용자 요청 "대상 건조기 앞이 정면으로 보였으면"): 메움 적용본으로 거리·높이·각도를 비교. 완전 정면(0°)은 흐리고 +12°~+25°가 선명해서
    대상 앞 1.4m, 정면에서 15° 옆, 눈높이 약 1.5m로 이동. 같은 위치에서 출입문·창문 방향은 선명하고, 뒤쪽 선반 방향은 너무 가까워 흐림.
  - 검은 구멍(사용자 피드백 "주변 이미지로 재구성할 수 없냐"): 배경을 자홍색으로 바꿔 보니 검은 부분은 어두운 점이 아니라 빈 곳·반투명한 곳이었음
    (천장 전체, 바닥 일부, 문 가운데, 창문). 자르기 전 원본(`서천동.spz`)도 같음. `tools/splat_fill.mjs`로 바닥·천장·벽 뒤에 주변 색을 퍼뜨린 막을 덧대
    자홍색이 비치는 곳이 사라진 것을 대상 쪽·출입문·자판기·선반·천장 방향에서 확인. 촬영 점은 그대로이며, 메운 부분은 주변 색의 부드러운 면이라 디테일은 없음. 촬영본 자체는 이미 잡점이 거의 정리돼 있어(불투명도 0.1 미만 944개) 파일은 손대지 않았습니다.
- 장소·대상 표기 변경(사용자 지시): 장소 "기숙사 5층 세탁실", 대상 "2단 타워 옆 건조기".
  백엔드 측 커밋 `51f7cb4`의 "센서 부착 건조기 / 대표 모형" 표기를 사용자 지정 위치 기준으로 되돌림.
- 2D 배치도를 실제 벽면 구성으로 다시 그림: 선반 아래 4대 + 오른쪽 2단 타워. 대상은 선반 아래 오른쪽 끝. 대상 외 5대는 종류를 단정하지 않음.
- `app/display.mjs`, `app/state.mjs`, `app-config.json`, `gateway/`, `tools/`, `lab.html`, `dryer.glb` 등은 수정하지 않음.

### 실행한 검증 (2026-12-11, 로컬)

- `npm test` 22, `npm run test:gateway` 61, `npm run test:browser` 13 통과.
- `viewer.spec.mjs`: 스크롤 전 SPZ 요청 0건, 스크롤 후 1건, 스플랫 516,147개(촬영 461,669 + 메움 54,478) 로드, GLB 요청 0건,
  대상 상태 연동(작동 중/작동 중 아님/확인 불가), 말풍선이 패널 안 위쪽 절반, WebSocket 0건, 페이지 오류 0건, 데이터 절약 모드 버튼.
- 헤드리스 테스트 브라우저(소프트웨어 WebGL)는 46만 개 스플랫을 계속 그리면 클릭·스크린샷이 멈춰서,
  테스트는 패널을 화면 밖으로 스크롤해 렌더링을 멈춘 상태에서 상태 연동을 확인함. 화면 확인은 GPU가 있는 브라우저 패널에서 함.
  메움 막을 더한 뒤(51만 개) 한 번의 프레임이 더 느려져 이 테스트만 제한 시간을 150초로 늘림(로컬 실행은 약 30~60초).
- 브라우저 패널(실제 GPU) 확인: 375px·360px 모바일, 1280px 데스크톱. 확인 불가(주황)·작동 중(빨강)·작동 중 아님(무채색) 색, 가로 넘침 없음.

### 병합과 배포 (2026-12-11)

- 사용자 승인 후 `main`을 `becb7fe`로 fast-forward 병합(origin/main `51f7cb4`에서 변경 없음). `npm test` 22, `npm run test:gateway` 61, `npm run test:browser` 13 재통과 후 push.
- GitHub Pages 빌드 `built becb7fe`. 공개 URL의 `index.html`, `lab.html`, `app/*.mjs` 5개, `app/styles.css`, `app-config.json`, `dryer.glb`, `assets/laundry-room.spz` 11개 파일이 HTTP 200이고 로컬 `main`과 바이트 동일.
  Spark 2.4.0(jsDelivr `spark.module.min.js`) HTTP 200.
- 공개 URL 확인(headless Chromium, 390×844): 장소 "기숙사 5층 세탁실", 대상 "2단 타워 옆 건조기", 스크롤 전 SPZ 요청 0건·후 1건, GLB 0건,
  스플랫 516,147개 로드, 시뮬레이션 작동 중 연동, WebSocket 0건, GET 외 요청 0건, 페이지 오류 0건. 브라우저 패널(실제 GPU)에서 정면 시점 화면 확인.

### 미검증 / 다음 단계

- 실제 휴대폰 GPU의 프레임률·발열·배터리, iOS Safari WebGL2.
- 촬영본 바닥(특히 창문 쪽)과 가장자리는 여전히 얼룩져 보임. 더 나은 화질은 재촬영(기계 벽 중심, 사진 수·학습 반복 증가)이 필요.
- 촬영본에 사람·개인정보가 없는지는 화면으로 둘러본 범위에서만 확인함. 공개 배포 전에 사용자 확인 필요.
- 드럼 회전 효과(문 위치 오버레이)는 다음 단계.

---

## 프런트엔드 리디자인 1단계 (커밋 `45759f9`, 2026-11-30 배포)

범위: `index.html`, `app/main.mjs`, `app/styles.css`, 신규 `app/display.mjs`·`app/room.mjs`, 브라우저 테스트, 문서.
`state.mjs`·`real-source.mjs`·`simulation.mjs`·`app-config.json`·`gateway/`·`lab.html`·`led-remote.mjs`·`controller.html`·`dryer.glb`·`test-led.mjs`·`tests/state.test.mjs`는 수정하지 않았습니다.
하드웨어·MQTT 브로커에는 접근하지 않았습니다.

### 변경 내용

- 잘못된 정보 수정: B1 → 5층 세탁실, 장비 3대 → 대상 건조기 1대 + 대상 외 건조기 3대, 사용 가능 대수 표시 삭제.
- 상태 3종(작동 중 / 작동 중 아님 / 확인 불가) 표시. 작동 중 아님은 회색, 초록색 없음, "사용 가능" 문구 없음.
- 마지막 수신(상대 시각), 상태 변경 시각(서버 미제공 시 그대로 표시), 데이터 신뢰도, 확인 불가 이유.
- 5층 세탁실 2D 배치도(세탁기 4 + 건조기 4, 왼쪽 위 대상 강조), 제안서 디자인(남색 브랜드, Pretendard, 상태 색).
- 시뮬레이션: 상단 고정 바, SIMULATION 배지, 상태 카드·세탁실·3D의 가상 표시, 가상 시각에 "(가상)" 표기.
- API 확장 제안 문서: [API_PROPOSAL.md](API_PROPOSAL.md) v3 (미합의, 백엔드 미변경).
  백엔드 피드백 반영: 시각 칸 이름을 "상태 변경 시각 / 현재 상태 경과"로 변경, 필드 없음("서버 미제공")과 잘못된 값("확인 불가") 구분,
  시간대 없는 날짜·미래 시각·`observedAt`보다 늦은 값 거부, 실제 경과 시간은 "약"으로 표시.
  v3: `offline`·`unknown`에서는 `changedAt`이 와도 시각 칸을 표시하지 않음, `classifier`를 검증 정보 미제공 / 검증 전 / 검증 완료 표기 / 확인 불가로 구분,
  검증 순서(형식 → 근사 서버 시각 → 신선도·미래 시각) 명시, 현재 구현 상태를 코드로 확인해 명세 8절에 기록.

### 실행한 검증 (2026-11-30, 로컬)

- `npm test`: 기존 RGB 테스트 + Node 테스트 22개 통과 (기존 `state.test.mjs` 9개는 그대로, 신규 `display.test.mjs` 13개).
- `npm run test:gateway`: Python 6개 통과 (gateway 코드 변경 없음).
- `npm run test:browser`: Playwright 7개 통과 (390×844).
  - 기본 미연결 → 확인 불가 / NOT CONNECTED, 세탁실 4열·대상 1대·대상 외 3대.
  - 시뮬레이션 네 가지 시나리오, 모든 화면에서 "사용 가능"·B1·장비 3대 문구 없음.
  - 실제 API: 작동 중 + LIVE, `dryer-2`·`dryer-3` 데이터를 보내도 화면에 표시하지 않음, 시뮬레이션 중 polling 중지,
    503 → 확인 불가 / SERVER ERROR, 가상 데이터로 대체하지 않음.
  - 60초 지난 관측 → 확인 불가 / SIGNAL LOST, 새 관측 → 작동 중 아님(회색 점 확인).
  - 설정 파일 404 → 확인 불가와 설명 문구.
  - 늦은 실제 응답이 시뮬레이션을 덮어쓰지 않음.
  - 실습 회귀 테스트는 **수정 없이** 통과. 실제 Three.js/WebGL로 `dryer.glb` 렌더링 확인.
  - 360px 폭에서도 가로 넘침 없음. WebSocket 0건, 비밀번호 입력 없음.
- 보존 확인: `lab.html`이 기준 `7c5e922:index.html`과 바이트 동일. `led-remote.mjs`·`controller.html`·`dryer.glb`·`test-led.mjs` 동일.
- 공개 앱 소스 검사: MQTT 연결·발행·계정·토큰 코드 없음.
- 브라우저는 캐시된 Chromium headless shell 1248을 `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`로 지정해 실행했습니다.
  Playwright 1.65.1 기본 빌드(1255)는 이 컴퓨터에 설치되어 있지 않습니다.
- 스크린샷: `images/dormdry-real-unconfigured.png`, `images/dormdry-simulation.png`,
  `images/dormdry-real-not-running.png`(모의 API), `images/dormdry-signal-lost.png`(모의 API).

### 미검증 / 다음 단계

- 실제 휴대폰 기기(iOS Safari, Android Chrome)에서 확인하지 않았습니다. headless Chromium 모바일 크기로만 확인했습니다.
- 3D 세탁실(GLB 4대 배치), 드럼 회전, 3D 지연 로딩은 2·3단계에서 진행합니다. 지금은 12.7MB GLB를 자동으로 불러옵니다.
- 상태 변경 시각은 API에 필드가 없어 "서버 미제공"으로 표시합니다. 백엔드 합의 전입니다.
  `normalizeSnapshot`이 `changedAt`·`classifier`·`generatedAt`을 버리므로, 실제 데이터에서는 항상 "서버 미제공"·"검증 정보 미제공"입니다.
  선택 필드 검증, 검증 순서 변경, `generatedAt` 시계 보정은 합의 후에 구현합니다.
  지금은 미래 시각·신선도를 브라우저 시계로 판단하므로, 기기 시계가 틀리면 결과가 "확인 불가"로 기울 수 있습니다.
- `dryer-1` = 5층 가장 왼쪽 건조기는 기획상 대응이며, 센서 설치 위치는 확인하지 않았습니다.
- 판단 근거가 되는 장비 대응(`dryer-1` = 5층 가장 왼쪽)은 화면과 README에는 적지 않고 문서(API_PROPOSAL 9절, ARCHITECTURE)에만 둡니다(사용자 결정).

### 병합 전 확인과 배포 (2026-11-30)

- 병합 전: 최신 `origin/main`(`5e19ffa`)에 `feat/ui-3state`를 임시 작업 폴더에서 병합(커밋 없음)해 `npm test`(22)·`npm run test:gateway`(6)·`npm run test:browser`(7) 통과.
  보존 대상 16개 파일(`lab.html`, RGB 모듈, `gateway/`, `app/state.mjs`, `dryer.glb` 등)의 git blob이 `main`과 동일.
- 사용자 승인 후 `main`을 `45759f9`로 fast-forward 병합, 같은 세 가지 테스트 재통과 후 push.
- GitHub Pages 빌드 `built 45759f9`. 공개 URL의 `index.html`, `lab.html`, `app/*.mjs`, `app/styles.css`, `app-config.json`, `led-remote.mjs`, `controller.html`, `dryer.glb` 14개 파일이 HTTP 200이고 로컬 `main`과 바이트 동일.
- 공개 URL 브라우저 확인(headless Chromium, 390×844, 네트워크 사용):
  - 확인 불가 / NOT CONNECTED 표시, "사용 가능" 문구 없음, 가로 넘침 없음.
  - Pretendard 글꼴 로드 확인, 실제 3D 캔버스 렌더링(대체 그림 숨김).
  - 시뮬레이션 전환 시 SIMULATION 배지·상단 바·작동 중 표시.
  - WebSocket 0건, GET 외 요청 0건, 페이지 오류 0건.
  - `lab.html` 제어 UI 표시 확인. 브로커 연결 버튼은 누르지 않음.
- 실제 휴대폰 기기 확인은 아직 하지 않았습니다.

---

## 2단계: 3D 세탁실 (커밋 `af5606c`, 2026-11-30 배포)

- 3D 패널을 "3D 세탁실"로 변경: 세탁기 4대 위 건조기 4대, 대상(가장 왼쪽 위)만 실제 질감·상태 색·테두리·말풍선, 나머지 회색.
- `dryer.glb` 1회 다운로드 후 복제. 원본 GLB는 수정하지 않음(정면 +z, 단일 메시 확인).
- 지연 로딩: 상태 카드가 먼저 뜨고, 3D는 패널이 화면에 가까워질 때 요청. 데이터 절약 모드는 버튼으로만 요청. 화면 밖에서 렌더링 정지.
- 테스트: `viewer.spec.mjs` 2개로 교체. 스크롤 전 GLB 요청 0건, 스크롤 후 1건, 건조기 4·세탁기 4,
  대상 상태 연동(작동 중/작동 중 아님/확인 불가), 말풍선이 대상 쪽(왼쪽 절반)에 표시, WebSocket 0건, 페이지 오류 0건, 데이터 절약 모드 버튼.
- `npm test` 22, `npm run test:gateway` 6, `npm run test:browser` 9 통과. 보존 대상 파일 변경 없음.
- 미검증: 실제 휴대폰의 GPU 성능·발열, iOS Safari WebGL. 드럼 회전은 3단계.
- 배포(2026-11-30): 사용자 승인 후 `main`을 `af5606c`로 fast-forward 병합, 세 가지 테스트 재통과 후 push.
  GitHub Pages 빌드 `built af5606c`. 공개 URL의 `index.html`, `lab.html`, `app/*.mjs` 5개, `app/styles.css`, `app-config.json`, `dryer.glb`가 HTTP 200이고 로컬 `main`과 바이트 동일.
- 공개 URL 브라우저 확인(headless Chromium, 390×844): 스크롤 전 GLB 요청 0건, 스크롤 후 1건, 3D 장면 준비·"대상 건조기" 말풍선 표시,
  실제 모드 확인 불가 → 시뮬레이션 작동 중 연동, WebSocket 0건, GET 외 요청 0건, 페이지 오류 0건.

---

## 레이아웃 조정 (커밋 `1173fe7`, 2026-11-30 배포)

- 데이터 모드를 화면 맨 위로 이동. 모바일 순서: 데이터 모드 → 세탁실 배치도 → 상태 카드 → 3D → 설명.
- 900px 이상: 왼쪽 열(데이터 모드 → 배치도 → 3D → 설명)과 오른쪽 열(상태 카드)을 분리해 배치도 아래 빈 공간 제거.
  상태 카드는 스크롤해도 위쪽에 고정(실제 모드 20px, 시뮬레이션 모드는 상단 바 아래 72px).
- "다른 건조기 3대" 카드 삭제(사용자 결정). 대상 외 표시는 배치도의 "대상 외" 라벨로 유지.
- 레이아웃 브라우저 테스트 추가: 모바일 순서, 데스크톱 왼쪽 열 간격 24px 이하, 가로 넘침 없음.

---

## 이전 작업: 실습·DormDry 분리

### 범위

이번 작업은 웹/호스트 코드와 GitHub Pages 배포만 대상으로 합니다.
손상 의심 ESP32 전원 연결, USB/serial 도구, 펌웨어 업로드/복구, 실제 하드웨어 테스트를 수행하지 않았습니다.
실제 EMQX에 애플리케이션 명령을 발행하는 테스트도 수행하지 않았습니다.

### 보존 및 백업

- 기준 커밋: 7c5e92244125fa17a4a9cbcbfd1919d3d896d68f.
- 백업 브랜치: backup/pre-dormdry-20261130.
- lab.html은 기준 index.html과 바이트 동일.
- 기존 led-remote.mjs/controller.html/dryer.glb/test-led.mjs도 바이트 동일.
- 보드·기존 노트북 프로젝트 소스는 이번 작업에서 수정하지 않음.

### 통과한 테스트

#### 기존 RGB / 신규 상태 / 정적 보안

`npm test`

- 기존 test-led.mjs RGB 매핑·TTL 전송·rate limit·세션/펌웨어 gating 테스트 통과.
- Node 테스트 9개 통과: 전체 실습 소스 보존, 실제 모드 기본 unknown,
  실제 스키마/시각/장비 검증, stale→offline, 시뮬레이션 격리,
  HTTPS URL 검증, credentials=omit GET, 실패 시 닫힌 처리,
  공개 앱의 MQTT client/로그인/발행 코드 부재.

#### gateway 호스트 테스트

`npm run test:gateway`

- Python 6개 통과: 관측 전 unknown, 중복·retained·stale·단절 처리,
  독립 판별기 확장/예외 처리, 잘못된 숫자/샘플 거부,
  RMS 특징 추출, 정제된 GET API/CORS 및 POST 거부.
- 이 테스트는 로컬 HTTP 서버만 사용하며 실제 MQTT 연결을 하지 않음.

#### 모바일 브라우저 회귀 / 신규 기능 / 실제 3D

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

#### 기존 ESP32 프로젝트의 호스트 회귀

원 프로젝트에서 아래 명령 수행 (모의 장치/호스트 전용):

`python -m unittest -q test_wifi_control test_mqtt_telemetry test_mqtt_monitor test_pose_bridge test_led_control`

65개 통과. 실제 장비 테스트가 아니며 보드에는 접근하지 않음.

### 배포 확인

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

### 미검증 / 후속 구성 필요

- 실제 HTTPS 중계 서버 운영 배포, 계정/ACL 설정: 아직 하지 않음.
- 실제 센서 스트림 → gateway → 공개 앱 전체 경로: 하드웨어 없이 모의 API로만 검증.
- 진동 기반 건조기 작동 상태 판별: 확장 인터페이스만 제공, 기본 unknown. 임계값/모델 미보정.
- 기숙사 현장 장비 수/장소 이름/사용 가능 상태: UI 프로토타입이며 실시간 시설 정보가 아님.
- 예약/남은 시간/푸시 알림/원격 건조기 제어: 제공하지 않음.
- 실습의 실제 센서/RGB 물리 연동: 기존 구현 보존 및 모의 회귀만 확인; 이번에 재시험하지 않음.
- 공개 서버가 real로 표시한 데이터의 신뢰/운영 보안은 HTTPS 서버·ACL 구성에 의존.
