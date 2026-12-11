# 기능·데이터·권한 분리

## 실습 (기존 전체 보존)

`lab.html → MQTT.js → 기존 EMQX Cloud ↔ ESP32`

- telemetry: `esp32/<device>/telemetry` (목표 50Hz 측정, 약 1초 배치).
- pose: 노트북 변환 후 `khu/pcomp/<id>/pose` → 실습 모델.
- LED: 실습 웹 → `esp32/<device>/led/set`, 상태 `esp32/<device>/status`.
- 기준 HTML 전체 복사. 기존 RGB 모듈/컨트롤러/모델 변경 없음.
- 사용자 자신의 MQTT 인증 입력은 실습에만 존재하며 비밀번호는 소스/스토리지에 저장하지 않음.
- 실습 URL이 공개인 것은 MQTT 권한을 부여하는 것이 아님. EMQX 인증/ACL이 실제 권한 경계.

## 공개 앱 (읽기 전용)

```
ESP32 → 동일 EMQX Cloud → 구독 전용 서버(gateway) → HTTPS GET /api/status → DormDry
                                                  ↑
                                독립 VibrationClassifier (기본 unknown)
```

- 브라우저에는 MQTT 라이브러리/로그인/토큰/발행 메서드 없음.
- gateway 코드는 예제이며 이번에 서버를 별도로 배포하거나 운영 자격증명을 구성하지 않음.
- Pages는 정적 사이트이므로 서버 프로세스/비밀 환경변수를 호스팅할 수 없음.
- 서버 전용 계정은 subscribe-only ACL을 강제해야 함. 단순히 브라우저에서 publish 버튼을 숨기는 접근이 아님.
- 서버는 공개용 dryer-1 등 ID로 정제하고 원시 샘플/보드 세션/내부 계정을 응답에 포함하지 않음.
- 실제 API URL은 인증정보/쿼리/해시 없는 HTTPS만 허용, GET / credentials=omit / no-store / redirect=error.
- API 운영 시 HTTPS reverse proxy, rate limit, 보안 업데이트, 모니터링은 운영자가 추가 구성해야 함.
- CORS는 지정 Pages origin만 허용하나 공개 상태 API에 대한 인증 수단은 아님.

## 공개 실제 데이터 계약

```json
{
  "schema": 1,
  "source": "real",
  "machines": [
    {"id": "dryer-1", "state": "unknown", "observedAt": "2026-11-30T00:00:00+00:00"}
  ]
}
```

위 응답은 형식 예시이며 현재 관측값이 아님.
상태는 available/running/complete/offline/unknown. machine ID는 dryer-1~3.
관측이 없는 장비는 목록에서 생략하면 브라우저에서 unknown으로 표시.
관측이 30초를 초과하면 offline, 미래 5초를 초과한 시각/중복 ID/잘못된 상태는 거부.
API 장애 시 최근 실제 관측도 시간 만료 후 offline 처리, 시뮬레이션으로 자동 대체하지 않음.
source=real은 운영자가 신뢰할 서버의 계약이지 원격 데이터의 진위를 암호학적으로 증명하는 기능이 아님.

## 공개 앱 표시 계층

`state.mjs`(계약) → `display.mjs`(표시) → `main.mjs`(DOM)

- 계약 상태 5종은 그대로 두고, 화면에서만 3종으로 바꿉니다.
  running → 작동 중 / available·complete → 작동 중 아님 / offline·unknown → 확인 불가(이유 포함).
- "작동 중 아님"은 비어 있음·사용 가능을 뜻하지 않습니다. 화면 어디에도 "사용 가능" 문구가 없습니다.
- 표시 계층도 30초 기준을 한 번 더 확인합니다. 관측이 없거나 오래된 실제 데이터는 확인 불가로 표시합니다.
- 대상은 `room.mjs`의 `dryer-1` = 5층 세탁실 2단 타워 옆 건조기입니다. 다른 ID의 데이터는 받아도 화면에 쓰지 않습니다.
- 상태 변경 시각(`changedAt`)은 현재 계약에 없습니다. 확장 제안(v3)은 [API_PROPOSAL.md](API_PROPOSAL.md)에 있습니다.
  - 표시 규칙: 없음이면 "서버 미제공", 잘못됨이면 "확인 불가", 정상이면 시각과 "약 n분". `offline`·`unknown`에서는 시각 칸을 표시하지 않습니다.
  - `observedAt`(마지막 관측)과 `changedAt`(현재 상태로 바뀐 시각)은 의미가 다릅니다. 브라우저의 30초 만료는 표시 규칙일 뿐, `changedAt`을 바꾸거나 작동 종료로 해석하지 않습니다.
- `dryer-1` = 2단 타워 옆 건조기(선반 아래 4대 중 오른쪽 끝)는 2026-12-11 사용자가 사진으로 지정한 대상입니다. 센서를 다시 부착하면 위치를 다시 확인합니다.

## 시뮬레이션

`app/simulation.mjs → 브라우저 내 상태 → DormDry`

- source=simulation, 실제 observedAt 없음.
- 명시적 버튼 선택으로만 활성화. 실제 모드 기본값.
- 가상 사용 가능/사용 중/완료/오프라인/12초 사이클.
- simulation 모드에서는 실제 API polling 중지 및 진행 중 요청 abort.
- epoch로 이전 비동기 실제 응답이 시뮬레이션을 덮어쓰지 못하게 방지.
- 실제 모드 복귀 시 가상 상태 전부 제거. source 플래그와 배너·카드·상세 모두 표시.
- MQTT를 구독/발행하지 않음. 애니메이션은 실제 측정된 자세나 장비 동작을 의미하지 않음.

## 미래 진동 판별

`gateway/classifier.py`는 서버 전용 독립 인터페이스.
`vibration_features()`는 중력/평균을 제거한 가속도 RMS 특징을 계산하지만 상태 임계값은 정하지 않음.
기본 `VibrationClassifier.update()`는 항상 unknown. 실제 건조기 진동 데이터 확보/보정/분류 검증 후 교체.
잘못된 반환값이나 판별기 예외는 unknown으로 처리하며 자동으로 사용 가능 상태를 만들지 않음.

## 3D와 자산 재사용

- lab.html: 기존 GLTFLoader/OrbitControls/RGB 모듈 그대로.
- app/viewer.mjs: 같은 고정 버전 Three.js(0.180.0) + Spark 2.4.0(jsDelivr, importmap). 앱에서 LED 모듈이나 `dryer.glb`를 로드하지 않음.
  - 3D 세탁실: 실제 세탁실 촬영본(SPZ v3, 461,669개, SH 3차) + 구멍 메움 막 54,478개 = `assets/laundry-room.spz`(516,147개, 약 10MB, gzip 내장). 좌표는 미터 단위, +y 위, 바닥 y≈-0.70.
  - 구멍 메움(`tools/splat_fill.mjs`): 방을 상자로 맞춤(수평 회전 -74.7°, 바닥 -0.70, 천장 2.04). 각 면 3cm 뒤에 4cm 간격의 얇은 원반 스플랫을 깔고,
    색은 그 면 근처 촬영 점의 불투명도 가중 평균, 빈 칸은 이웃 칸에서 한 겹씩 퍼뜨려 채움(천장은 밝은 점만 색 기준). 촬영 점은 바이트 그대로 복사.
    재생성: `node tools/splat_fill.mjs <원본.spz> assets/laundry-room.spz`. 원본은 사용자 제공 `DormDry-LaundryRoom.spz`(sha256 835eeed6…defb4), 저장소에는 넣지 않음.
  - 대상 건조기 위치(`viewer.mjs`의 `TARGET`): 중심 (0.981, -0.23, 4.147), 크기 0.62×1.04×0.75, 정면 방향 (-0.936, 0, -0.351).
    스플랫 광선 교차와 위에서 본 단면으로 구한 뒤, 겹친 상자를 사용자 사진과 대조했습니다. 촬영본을 바꾸면 다시 측정해야 합니다.
  - Spark `SplatEdit`(곱하기)로 대상 상자 안의 색만 상태 쪽으로 옮깁니다(작동 중 빨강, 확인 불가 주황, 작동 중 아님 무채색). 질감은 유지하고 나머지 공간은 손대지 않습니다. HTML 말풍선을 추가.
  - 시점: 대상 건조기 앞 눈높이(-0.51, 0.8, 3.2) — 정면 축에서 15° 옆, 1.4m — 에서 제자리 둘러보기(좌우 360°, 상하 -40°~25°, 포인터 드래그, 부드럽게 따라감).
    촬영 동선에서 멀어지면 급격히 흐려집니다. 정면 0°(0.9m·1.4m)와 반대쪽 -25°는 흐리고, +12°~+25°가 선명해서 15°를 골랐습니다. 위치는 고정합니다.
    처음엔 대상 정면 쪽을 보고, 대상이 화면 밖이면 말풍선을 숨기고 "대상 건조기 보기" 버튼을 보여줍니다. 터치는 세로 스크롤을 유지(touch-action: pan-y)하므로 휴대폰에서는 좌우 회전만 됩니다.
    좁은 화면에서는 화각을 넓힙니다(세로 52° 이상, 가로 62° 이상). 픽셀 비율은 최대 2.
  - 시뮬레이션의 작동 중일 때만 색이 천천히 깜빡입니다(감소된 움직임 설정이면 정지). 실제 모드에서는 움직임 효과가 없습니다.
  - 지연 로딩(IntersectionObserver), 데이터 절약 모드는 버튼, 화면 밖에서는 렌더링 정지.
  - 배치도 데이터는 `room.mjs`의 `SHELF_ROW`(선반 아래 4대)와 `TOWER`(2단 타워).
  - 드럼 회전 효과는 스플랫으로는 분리할 수 없어, 문 위치에 겹치는 오버레이가 필요합니다(다음 단계).
- 상태가 바뀌어도 실제 기기에 제어 명령을 보내지 않음.
- WebGL/CDN 실패 시 그림으로 폴백. 감소된 움직임 설정을 존중.
