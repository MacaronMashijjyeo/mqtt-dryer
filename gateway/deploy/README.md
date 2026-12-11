# DormDry API 초기 배포 준비 기록 / 2026-12-11 (f319c5f)

이 문서의 ‘이번 작업’은 초기 로컬 API 준비 단계를 뜻합니다.
후속 Mac 임시 HTTPS 연결의 현재 설정은 [LIVE_SERVICE.md](../../docs/LIVE_SERVICE.md)를 참고하세요.

## 이번에 확인한 범위

- 현재 센서 e072a1e79cd0 → 기존 EMQX TLS8883 → 로컬 GET /api/status 경로를 실제 데이터로 유한 테스트.
- 실제 수신 시각 observedAt이 3회 달라지는 것을 확인. schema=1, source=real, id=dryer-1, state=unknown.
- 비밀번호/원본 samples/boot_id/물리 장치 ID가 API 응답에 없음. POST=405, Cache-Control=no-store, 정확한 CORS origin 확인.
- Python 43개, Node 22개 + RGB 회귀 테스트, 브라우저 11개 통과.
- 펌웨어/보드/Wi-Fi/실습 웹/공개 앱 설정은 변경하지 않음.
- 로컬 실측 테스트 프로세스는 종료함. 공개 URL/상시 서비스가 이미 실행 중이라는 의미가 아님.
- 소스 작업은 feat/vibration-pipeline 브랜치. main/push/Pages 배포 없음.

## 공개 연결 전에 필요한 것

1. **실행 서버 선택**: Raspberry Pi/Linux 상시 서버 권장. 개발용 Mac을 쓰면 Mac이 켜져 있고 인터넷에 연결돼 있어야 함.
2. **EMQX 구독 전용 계정**: e072a1e79cd0의 telemetry/status 구독만 허용하고 모든 publish 금지.
   기존 owner 자격증명으로 로컬 수신 경로는 시험했지만, 그것이 구독 전용 ACL 검증을 의미하지는 않음.
   비밀번호는 채팅/소스에 붙이지 말고 서버 비밀 파일/환경 설정으로 보관.
3. **안정적인 HTTPS 주소**: DNS/서버와 TLS reverse proxy 준비. Mac 임시 터널은 별도 승인/설치가 필요하고 중단·URL 변경 가능.
4. **대상 표시 합의**: 현재 API의 논리 ID는 호환성을 위해 dryer-1이지만 실제로 이전과 다른 건조기를 측정하고 있음.
   기존 웹의 ‘5층 왼쪽 고정 대상’과 자동으로 동일한 장비라고 간주하면 안 됨.
   공개 전 프런트 담당과 ‘현재 측정 대상’/설치 회차 표시 및 ID 매핑을 합의.
5. 외부 네트워크에서 HTTPS/API/CORS/최신 수신/끊김을 확인한 다음에만 app-config.json의 snapshotUrl을 설정하고 Pages 배포.
   로컬 HTTP 주소/토큰/비밀번호를 공개 설정에 넣지 않음.

## Linux 상시 서버 예제

실제 서버와 DNS는 아직 구성하지 않았습니다. 아래 파일은 설치 템플릿입니다.

- dormdry-api.service.example: systemd 비권한 사용자 실행, 장애 재시작, 읽기 위주 샌드박스.
- Caddyfile.example: HTTPS 종료, GET /api/status만 Python의 loopback:8787로 전달.

운영자가 준비할 배치 경로:

- /opt/dormdry/gateway/: 서버 코드 (run.py, runtime_config.py, server.py, classifier.py).
- /opt/dormdry/.venv/: gateway/requirements.txt로 설치한 Python 환경.
- /etc/dormdry/api.env: gateway/.env.example을 기반으로 실제 서버 값 주입.
- /etc/dormdry/private.json: MQTT_CONFIG_FILE을 사용하는 경우에만 배치. 공개 저장소 밖에 보관.
- /etc/dormdry/emqx-ca.der: 선택적 MQTT 신뢰 CA. 웹 서버 인증서/개인 키가 아님.

별도 dormdry 사용자를 만들고 해당 서비스 계정만 비밀 파일을 읽도록 소유권·권한을 설정합니다.
Python 포트 8787을 외부 방화벽에 개방하지 않습니다. 외부는 Caddy의 80/443만 사용합니다.
EnvironmentFile은 systemd가 읽으며 Python은 셸 파일을 실행하거나 source하지 않습니다.
보호된 JSON의 mqtt_password를 사용하려면 env의 MQTT_PASSWORD 자리표시자를 삭제합니다.
서버에 저장소를 복제할 때 private 설정/recordings를 공개 디렉터리에 복사하지 마세요.

예제 파일을 실제 도메인·서버 경로에 맞춘 뒤 서비스/Caddy 설정을 설치하고 다음을 검증합니다:

```bash
curl --fail http://127.0.0.1:8787/api/status
```

외부 확인은 실제 HTTPS 도메인의 /api/status로 수행합니다. 예제 도메인은 동작하지 않습니다.
CORS origin은 https://macaronmashijjyeo.github.io 이며 /mqtt-dryer 경로를 붙이지 않습니다.
CORS는 브라우저 정책이지 인증/방화벽이 아니며 API 상태 JSON은 공개 정보로 취급합니다.

## 기대하는 화면 / 아직 하지 않은 것

정상 데이터가 오면 웹은 ‘센서 신호 수신 중’, 최근 수신 시각, 작동 상태 ‘확인 불가’를 표시할 수 있습니다.
신호가 오래되면 offline/unknown으로 유지하며, 네트워크 단절을 정지로 해석하지 않습니다.
43~45분이 지났다는 이유로 종료 시각을 발명하지 않습니다.

이번 작업에는 실제 작동/정지 판별기 배포, 여러 건조기 검증, 공개 서버 개설,
DNS/HTTPS 인증서 발급, EMQX 계정/ACL 생성, 프런트 대상 변경 및 Pages 재배포가 포함되지 않습니다.
API schema=1과 기존 프런트 계약을 유지하며 changedAt은 추가하지 않았습니다.
후속 구현된 프로토타입은 명시적 옵션으로만 활성화하며, 활성화 시 classifier={id,validated:false} 메타데이터를 추가합니다.
현재 프런트는 반복적인 검증 안내 문구를 표시하지 않습니다. 실행/재생 방법은 ../../docs/PROTOTYPE.md 참고.
