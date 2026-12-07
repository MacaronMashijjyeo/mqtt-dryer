# 설치 전 진동 처리 도구 / 백엔드 인수인계

## 범위와 상태

부착 전 완성할 수 있는 신호 처리·수집·저장·시각화 경로를 추가합니다.
**건조기 작동/정지 판별 정확도를 검증한 것은 아닙니다.** 상태 임계값·디바운스는 현장 데이터로 후속 보정해야 합니다.
기존 실습, 공개 앱, ESP32 펌웨어, API schema, gateway/server.py와 classifier.py는 수정하지 않습니다.
main과 Pages에 자동 반영하지 않고 feat/vibration-pipeline에서 개발합니다.
사용자가 언급한 dfd321은 현재 mqtt-dryer 로컬/원격 이력에서 찾지 못했습니다. 이 문서는 해당 커밋을 구현·검증했다고 주장하지 않습니다.

## 계산 방법

원본 3축 값은 g 단위로 보존합니다.

1. `magnitude_g = sqrt(ax²+ay²+az²)` : 방향을 합친 원본 가속도. 정지 시 대략 1g이며 중력도 포함합니다.
2. 각 축을 동일한 1차 high-pass(기본 0.5Hz) → low-pass(15Hz)로 처리합니다.
3. `vibration_g = sqrt(dynamic_x²+dynamic_y²+dynamic_z²)` : 방향에 의존하지 않는 **비음수 1차원 진동 세기**.
4. 기본 2초 창으로 RMS/peak를 계산합니다. 누락/초기 정착/움직임/클리핑을 품질 플래그로 기록합니다.
5. 정지 보정 프로필이 있을 때만 `noise_excess_g=max(vibration_g-noise_floor,0)`를 계산합니다.
   노이즈 기준은 정지 구간의 p99입니다. 프로필이 없으면 None이며 임의 기준으로 자르지 않습니다.
6. `rms_above_noise_g=sqrt(max(RMS²-rest_noise_RMS²,0))`는 비상관 노이즈를 가정한 에너지 보정 **추정값**입니다.

### 왜 합성부터 하지 않나요?

중력과 수직인 작은 진동은 `sqrt(1+작은진동²)`가 되어, 원본 norm에서 변동이 2차 크기로 약해집니다.
그래서 원본 합성도 참고로 표시하지만, 분석용은 **축별 DC 제거 후 norm**을 주 신호로 사용합니다.
같은 필터를 각 축에 적용하므로 고정된 좌표계 회전에 대해 결과가 같습니다 (회전 불변성 테스트 포함).

### 한계

- 1차원 값은 부호 없는 진동 세기이지 특정 물리 축의 원래 파형은 아닙니다. norm/절댓값의 FFT는 배주파수 성분을 만들 수 있으므로, 주파수 분석이 필요하면 보존된 dynamic_x/y/z를 사용합니다.
- 부착 **방향** 회전과 부착 **위치·접촉 강도** 변화는 다릅니다. 후자는 기계적 전달 특성이 달라 재보정해야 합니다.
- 시간에 따라 센서를 돌리거나 손으로 만지면 중력이 동적 신호로 들어옵니다. gyro>20deg/s는 handling으로 표시하지만 느린 자세 변화까지 완전히 구분하지 못합니다.
- 주파수가 겹치는 노이즈·충격·옆 건조기 진동은 단순 필터로 완전히 분리할 수 없습니다.
- noise_excess는 보기용 게이트이지 ‘남은 것은 모두 건조기 진동’이라는 판정이 아닙니다.
- 기본 입력 50Hz, 분석 대역 약 0.5~15Hz에 한정. 25Hz 초과 정보는 복구할 수 없으며
  더 높은 대역이 필요하면 ESP32 샘플링·MPU 하드웨어 필터·전송 배치도 함께 변경/검증해야 합니다.
- 필터는 1차이며 날카로운 주파수 절단이 아닙니다. 저진동 작동을 노이즈로 지우지 않는지 실측 검증이 필요합니다.

## 빠른 체험 (하드웨어 필요 없음)

Finder에서 `tools/run_vibration_demo.command`를 실행하면 120초 합성 데이터 그래프를 엽니다.
터미널에서는 저장소 루트에서:

```bash
python3 tools/vibration_monitor.py --demo --seconds 30 --open
```

종료 후에도 `recordings/vibration/`에 CSV, `.snapshot.json`, 독립 실행 HTML 그래프가 남습니다.
HTML을 열면 ‘저장된 분석 스냅샷’으로 표시되며 현재 실측으로 오인하지 않습니다.
생성 데이터는 Git에서 제외하며 MQTT 비밀번호를 저장하지 않습니다.

## 실제 MQTT 수집

기존 펌웨어의 아래 계약을 그대로 구독합니다.

- `esp32/e072a1e79cd0/telemetry`
- fields: uptime_ms, ax_g, ay_g, az_g, gx_dps, gy_dps, gz_dps, temp_c
- 1초 배치, 최대 100행, boot_id/seq 포함. 상태·LED 토픽에는 발행하지 않습니다.

설치 장소를 확정하기 전에는 책상 위 `sensor_rest` 보정을 할 수 있습니다.
이는 센서 자체의 정지 노이즈 참고값이지 건조기 정지/작동 경계의 검증이 아닙니다.

서버 환경변수 `MQTT_USERNAME`, `MQTT_PASSWORD`를 비공개로 주입하고 구독 전용 ACL 계정을 권장합니다.
프로세스 인자에 비밀번호를 넣는 옵션은 없습니다. 기존 로컬 비밀번호 파일을 쓰려면:

```bash
../esp32-ble-wifi/.venv/bin/python tools/vibration_monitor.py --mqtt --config ../esp32-ble-wifi/device_config.json --username YOUR_MQTT_USER --device e072a1e79cd0 --label sensor_rest --seconds 15 --calibrate-noise --open
```

YOUR_MQTT_USER를 본인의 사용자명으로 바꿉니다. 설정 파일은 이 저장소/제출 ZIP/브라우저에 복사하지 않습니다.
config 파일에는 mqtt_password가 필요하며 mqtt_username은 선택입니다.
또는 환경변수만 쓰고 --config/--username을 생략할 수 있습니다.
TLS CA는 --ca로 지정하거나 기존 형제 프로젝트 emqx-ca.der/OS 신뢰 저장소를 사용합니다. 인증서 검증을 끄지 않습니다.

출력된 `.noise.json` 경로를 다음 수집의 `--noise-profile 경로`에 전달하면 노이즈 초과량을 함께 계산합니다.
정지 보정은 필터 정착과 2초 창 준비 이후 **연속 5초 이상**이 필요하므로 15초 이상 권장.
명시적 sensor_rest 또는 dryer_stopped 라벨만 허용하며 handling/클리핑/공백 구간은 사용하지 않습니다.
p99나 RMS가 0.05g를 넘는 정지 보정은 숨기지 않고 거부합니다. 이는 작동 판별 임계값이 아닌 보정 건전성 검사입니다.
프로필은 장치 ID·필터 설정·real/simulation 출처가 일치해야 사용 가능합니다.
시뮬레이션 프로필은 실제 센서에 적용할 수 없습니다.

## 라벨별 현장 수집

--label은 **사람이 지정한 정답 라벨**이며 프로그램이 추정한 상태가 아닙니다.

- unknown: 미확인
- sensor_rest: 센서 자체 정지/책상 위
- dryer_stopped: 실제 대상 건조기 정지
- dryer_running: 실제 대상 작동
- neighbor_running: 대상은 정지, 옆 장비 작동
- handling: 이동·부착·문 충격 등 처리 중

상황마다 별도 수집을 실행하고 회차·부착 상태를 함께 기록하세요.
CSV에는 수신 UTC·출처·라벨·장치/boot/seq·원본 8필드·필터 3축·합성·RMS·노이즈 처리·품질을 함께 보존합니다.
초기 정착/클리핑/관측 공백/심한 움직임이 들어간 창은 window_ready=false입니다.
데이터는 기본 유한 시간 (--seconds 60)만 수집하고 매 배치 flush합니다.
장시간 수집은 디스크 용량·전원·보존 정책을 별도 점검해야 합니다. fsync/자동 파일 순환은 제공하지 않습니다.

## 기존 CSV 분석

```bash
python3 tools/vibration_monitor.py --replay PATH_TO_CSV --device e072a1e79cd0 --seconds 60
```

source=replay로 표시하고 새 실측이라고 하지 않습니다. 재생은 오프라인 계산 후 종료하며 저장된 HTML로 결과를 확인합니다.
기존 실습의 손 기울임 CSV는 데이터 경로 테스트에는 쓸 수 있지만 건조기 작동 판별 정답 데이터가 아닙니다.
레거시 CSV에서 노이즈 보정/프로필 적용을 하려면 원본 출처를 확인한 뒤 --recording-origin real 또는 simulation을 명시합니다.
이를 생략하면 출처를 임의로 실측이라고 추정하지 않습니다.

## Raspberry Pi 담당과 공유할 코드

- gateway/vibration.py: 표준 라이브러리만 사용하는 독립 신호 처리 모듈.
- gateway/vibration_adapter.py: 기존 Store에 주입할 수 있는 선택적 어댑터.
- tools/vibration_monitor.py: 수집·CSV 재생·시뮬레이션·로컬 그래프. MQTT는 구독만 수행.
- 기존 server.py / classifier.py / 공개 API 필드는 자동 변경하지 않음.

예시 (서버 gateway 경로에서):

```python
from vibration import FilterConfig, VibrationPipeline
pipeline = VibrationPipeline(FilterConfig())
for row in samples:
    features = pipeline.push(row)
# features['window_rms_g'] 등으로 후속 판별기를 개발
```

기존 Store의 주입 경로를 시험하려면 `Store(classifier=FeatureOnlyVibrationClassifier())`를 사용할 수 있습니다.
이 어댑터는 특징만 보관하고 **항상 unknown**을 반환합니다. 동작/정지 상태를 발명하지 않습니다.
API의 changedAt/generatedAt/classifier 확장, 운영 HTTPS 서버 배포, 실제 임계값 적용은 담당자 합의 후 별도 작업입니다.

## 부착 전/후 남은 준비

이번에 완료: 1차원 신호·품질 처리, 출처 분리, 노이즈 프로필, CSV/그래프, 과거 데이터 재생, 서버 인수인계 인터페이스.

부착 전 실제 환경에서 확인해야 할 항목:
- 보조배터리의 저전류 자동 차단 여부 (필요하면 제조사 제공 저전류 모드 사용), 충분한 연속 운전 시간, 안정적인 USB 케이블.
- 현재 실습 펌웨어는 재부팅 후 Wi-Fi 자격증명을 코드에서 재로드하지 않으므로 BLE 재설정이 필요함.
  무인 운용용 안전한 자격증명 저장/자동 복귀는 별도 펌웨어 과제이며 이번에 변경하지 않음.
- 설치 장소의 2.4GHz 인터넷 연결, 장시간 재접속, Raspberry Pi 서비스의 운영·HTTPS/API·ACL 배포.
- 정상 장비의 절연·고정·배선 당김 방지와 전원 사용 조건.

부착 후에만 검증 가능한 항목:
- 실제 작동/정지·옆 장비·저진동 구간 데이터와 정답 라벨 확보.
- 필터 대역·샘플링 적합성, 노이즈 기준·히스테리시스·디바운스 보정.
- 별도 운전 회차로 오탐/누락/감지 지연 평가 후 검증 상태 표시.

소프트웨어 신호 경로가 준비돼도 위 항목을 완료하기 전 전체 무인 운영이 검증됐다고 하지 않습니다.
