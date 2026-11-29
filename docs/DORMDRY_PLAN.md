# DormDry 분리 구현 계획

## 변경 전 분석

- 기준 커밋: 7c5e92244125fa17a4a9cbcbfd1919d3d896d68f.
- 백업 브랜치: backup/pre-dormdry-20261130 (기준 커밋 보존).
- 기존 파일: index.html, led-remote.mjs, controller.html, dryer.glb, test-led.mjs, README.md.
- 기존 의존성: Three.js 0.180.0 / MQTT.js 5.15.2 CDN. 빌드 단계 없음.
- 배포: GitHub Pages legacy, main 브랜치 루트, 기존 /mqtt-dryer/ URL 유지.
- ESP32/호스트 프로젝트는 별도 경로에 있으며 이번 변경 대상이 아님.
- lab.html을 기존 index.html에서 바이트 동일하게 복사. RGB 테스트 변경 전 통과.

## 보존 범위

lab.html의 전체 코드, led-remote.mjs, controller.html, dryer.glb, test-led.mjs를 그대로 유지.
실습 MQTT 토픽/양방향 자세/RGB 규칙/사용자 인증 입력을 변경하지 않는다.
공개 실습 페이지라는 사실 자체는 권한 경계가 아니다. 실제 MQTT 권한은 EMQX 인증·ACL로 제한해야 한다.
기존 비밀번호는 소스에 없으며 이번에도 추가하지 않는다.

## 구현 범위

- index.html + app/: 모바일 DormDry. 실제 조회/명시적 시뮬레이션 모드 분리.
- app-config.json: 인증정보 없는 HTTPS 읽기 전용 API 주소. 기본 null.
- gateway/: 서버 전용 MQTT 구독·상태 API 예제. 비밀번호는 환경변수로만 주입.
- 판별기 인터페이스는 기본 unknown. 실측 근거 없이 작동/정지 임계값을 발명하지 않는다.
- 테스트 의존성은 개발 전용 Node/Playwright. Pages 빌드나 사용자 앱에는 npm 설치 불필요.
- docs/: 실제/시뮬레이션 계약, 보안 경계, 테스트·배포 결과, 미검증 항목.

## 테스트 및 배포 기준

1. lab.html과 기준 index.html의 바이트 동일성, 보존 모듈 해시 확인.
2. 기존 RGB 테스트와 가짜 MQTT/GLTF 브라우저 회귀 테스트.
3. 신규 상태 계약/오래된 데이터/모드 전환/시뮬레이션 비발행/모바일 UI 테스트.
4. 실제 화면에는 브로커 계정·비밀번호·발행 연결이 없어야 함.
5. 손상 의심 보드 전원/USB/업로드/실제 센서 테스트 금지.
6. main push 후 Pages 배포와 두 HTML 및 정적 자산 외부 HTTP 검증.
7. 실제 서버 미배포/진동 판별 미구현/하드웨어 미검증을 결과 문서에 명시.
