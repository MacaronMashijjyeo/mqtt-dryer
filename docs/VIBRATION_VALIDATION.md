# 진동 신호 처리 검증 — 2026-12-07

## 변경 범위

기준 main: 0fa834e. 로컬 백업: backup/pre-vibration-20261207.
작업 브랜치: feat/vibration-pipeline. main 병합·push·Pages 배포 없음.

추가: gateway/vibration.py, vibration_adapter.py, test_vibration.py,
tools/vibration_monitor.py, vibration_dashboard.html, run_vibration_demo.command,
tests/vibration.spec.mjs, 사용/인수인계 문서.
수정: README의 도구 안내 링크와 .gitignore의 recordings/ 제외만 추가.

기존 lab.html, led-remote.mjs, controller.html, dryer.glb, app/*,
app-config.json, gateway/server.py, gateway/classifier.py, 기존 API 계약과
별도 ESP32/노트북 실습 프로젝트 소스는 수정하지 않음.

## 테스트 결과

- npm test: 기존 RGB 테스트 + Node 테스트 22개 통과.
- npm run test:gateway: 기존 6개 + 신규 27개 = 33개 통과.
- npm run test:browser: 기존 9개 + 신규 2개 = 11개 통과.
- Python 문법 검사, git diff --check 통과.

### 신규 자동 검증

- 여러 고정 회전행렬로 같은 가속도 신호를 회전시켜도 1차원 진동과 RMS가 동일함.
- 중력에 수직인 진동을 norm-first 처리보다 보존함.
- 정지 1g·초기 정착·느린 변화 완화·고주파 감쇠.
- 관측 공백 시 필터 재정착, 누락 슬롯 기록, 가짜 보간 샘플 생성 없음.
- 뒤로 가는 시각·중복·잘못된 숫자·NaN·과도한 값 거부.
- clipping/handling 창 제외, 메모리 상한.
- 정지 라벨·연속 길이·노이즈 기준 보정 건전성 검사.
- 프로필 설정 불일치 및 simulation 프로필의 real 입력 사용 거부.
- 실제 계약 호환, CSV에 원본+특징 보존, 늦은 이전 boot 배치 거부.
- 선택적 기존 Store 어댑터는 특징을 계산해도 unknown 유지.
- 로컬 GET 그래프에 인증정보/기기 제어 없음.
- 합성 도구의 CSV·JSON·독립 HTML 내보내기, 오프라인 표시.
- 모의 실제 데이터 그래프와 시뮬레이션 스냅샷의 출처 표시, WebSocket 없음.

### 수동 유한 소프트웨어 스모크 테스트

- --demo --label sensor_rest --calibrate-noise --seconds 12: 600개 합성 샘플,
  정지 프로필 생성 성공. origin=simulation, 안정 구간 약 7.98초, p99 약 0.001645g.
- 이 simulation 프로필로 --demo --seconds 2: 100개 샘플, 필터+게이트 출력·저장 성공.
- 기존 실제 실습 CSV 20261130T110809-03dc2c.csv를 --replay --seconds 20 분석:
  854개 샘플/18개 배치, 잘못된 배치 0. source=replay, origin 미지정, 상태 unknown.
  이 파일은 손으로 움직인 실습 기록이며 건조기 작동/정지 학습 데이터가 아님.
- 테스트 출력은 /tmp/dormdry-vibration-smoke, /tmp/dormdry-vibration-historical에 생성.
  소스/공개 웹에 실제 수집 기록을 포함하지 않음.

## 수행하지 않은 것

- 실제 MQTT 센서 스트림으로 신규 도구를 시험하지 않음 (구독 코드와 계약은 모의/기존 CSV로 검증).
- ESP32 USB/전원/업로드/펌웨어 변경 또는 손상 장비 접근 없음.
- 건조기 부착·실측·옆 장비 간섭·판별 정확도·전원/장시간 Wi-Fi 복구 검증 없음.
- Raspberry Pi 운영 서버/공개 실제 API 배포 또는 토픽 발행 없음.
- 실제 상태 판별 기준·학습된 모델 없음. 모든 분석 결과는 미검증 특징값이며 machine_state=unknown.

## 해석상 주의

필터와 정지 노이즈 게이트는 완전한 잡음 분리기가 아닙니다.
고정 방향 회전 불변성은 부착 위치/접촉 변화나 시간에 따라 센서를 돌리는 동작까지 보장하지 않습니다.
noise_excess와 RMS 에너지 보정은 참고 특징이며 약한 실제 진동이 제거되지 않는지 현장에서 검증해야 합니다.
부착 전 무인 운영 준비(전원 자동 차단, Wi-Fi 재부팅 자동 복귀, 서버 서비스 배포)는 별도 확인이 필요합니다.
