# 선택적 실제 데이터 중계 서버 — GitHub Pages와 별도 배포

이 디렉터리는 서버 운영을 위한 예제입니다. 이번 웹 배포만으로 서버가 실행되지는 않습니다.
실제 API가 구성되기 전 공개 앱은 미연결/unknown으로 표시합니다.
기본 진동 판별기는 항상 unknown을 반환하며 실제 작동 상태 검증은 후속 작업입니다.

## 서버 설정

1. EMQX Cloud의 기존 배포에서 **별도 구독 전용 사용자** 생성.
2. ACL: 대상 `esp32/<device>/telemetry`, `esp32/<device>/status`의 subscribe만 허용;
   모든 publish를 거부. 기존 실습 owner 계정을 공개 앱에 복사하지 않음.
3. 별도 서버에 Python/paho-mqtt를 설치하고 아래 환경변수를 **서버 비밀 설정**으로 주입.
   예시 `.env.example`에는 실제 값이 없으며 Python은 .env를 자동 로드하지 않음.
4. `python server.py` 실행. localhost:8787에서 GET `/api/status`만 노출.
5. HTTPS reverse proxy로 API를 공개하고 정확한 CORS origin을 설정.
6. 공개 `app-config.json`의 snapshotUrl에 인증정보 없는 HTTPS API 경로만 기입.

환경변수:

- `MQTT_USERNAME`, `MQTT_PASSWORD`: 서버 전용 비밀. 필수. 명령행/URL/공개 설정에 넣지 않음.
- `MQTT_DEVICE_ID`: 기본 e072a1e6e010. 다른 정상 장비 사용 시 변경.
- `MQTT_CA_FILE`: 선택적 신뢰 CA 파일. 지정하지 않으면 OS 인증서 저장소 사용.
- `DORMDRY_ALLOWED_ORIGIN`: 기본 https://macaronmashijjyeo.github.io (경로/끝 슬래시 제외).
- `PORT`: 기본 8787. bind는 localhost 고정.

브로커는 기존 k2f27fd8.ala.asia-southeast1.emqxsl.com:8883 TLS 유지.
이 서버 코드는 애플리케이션 MQTT publish를 하지 않습니다. 인증서·호스트 검증을 끄지 않습니다.
상태 API 응답은 장비 ID(dryer-1)/분류 상태/서버 수신 시각만 포함합니다.
원시 가속도·비밀번호·boot_id는 공개하지 않습니다.

## 판별기 교체

`classifier.py`의 `VibrationClassifier.update(samples)`만 확장합니다.
장비 재실행 시 reset() 호출. 입력 유효성·중복 seq는 Store에서 확인.
현재 한 센서가 dryer-1에만 매핑되며 나머지는 관측 없음.
반환 상태 unknown/running/available/complete 외에는 unknown으로 처리합니다.
실측 데이터와 검증 없이는 RMS 값에 임의 임계값을 붙여 ‘사용 가능’으로 표시하지 마세요.
모든 API·데이터 보안 정책과 운영 환경은 배포자가 점검해야 합니다.

## 호스트 테스트 (MQTT 연결/물리 장비 없음)

```bash
python3 -m unittest discover -s gateway -p 'test_*.py' -v
```

손상 의심 장비를 재가동하거나 테스트하지 않습니다.
