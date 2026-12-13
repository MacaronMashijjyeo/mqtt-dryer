# 오늘 측정한 건조기용 프로토타입

## 범위

2026-12-11 마지막 USB 전원 측정 세션의 건조기/설치 조건에 한정합니다.
사용자가 보고한 작동/정지 라벨을 이용합니다. 다른 건조기, 재부착 위치, 다음 설치 회차로 자동 일반화하지 않습니다.
물리 장비 번호/정확한 부착 위치는 확인되지 않았고, 설치 ID dryer-prototype-20261211-usb는 이번 데이터 묶음의 임시 이름입니다.
웹에는 작동 중/작동 중 아님/확인 불가와 수신 상태만 표시합니다. 반복적인 ‘실험용·정확도 검증 전’ 문구는 넣지 않습니다.
측정 공백이나 품질 불량을 정지로 표시하지 않는 안전 동작은 유지합니다.

## 판별 규칙

- 기존 필터 그대로: 50Hz, 축별 0.5Hz HP / 15Hz LP, 벡터 크기, 2초 RMS.
- 품질이 정상이며 창이 준비된 특징을 약 1초마다 평가.
- RMS >= 0.00986863g가 5초 동안 확인되면 running.
- RMS <= 0.00635127g가 8초 동안 확인되면 available (기존 API의 **작동 중 아님** 코드).
- available은 빈 건조기/사용 가능/건조 완료를 뜻하지 않음. complete는 생성하지 않음.
- 두 기준 사이에서는 기존 상태를 유지하고 새 전환 후보의 연속 확인 시간을 초기화.
- 최초 정착/판정 전에는 unknown. 이미 확정된 상태는 짧은 샘플 공백·클리핑·handling 뒤 재정착 동안 최대 15초 유지 (quality_hold_seconds).
- 품질 불량 시 연속 확인 증거는 즉시 초기화하지만 상태까지 즉시 지우지는 않음. 기존 gyro/클리핑 감지 기준은 그대로.
- 이전 상태를 뒷받침하는 유효 특징이 15초 넘게 없으면 unknown. 반대 방향의 짧은 조각 데이터로 이전 상태를 무기한 연장하지 않음.
- 유효한 1초 평가 간격이 1.5초를 넘으면 연속 확인 증거를 초기화. 확정 상태는 위 15초 범위 안에서만 유지.
- 실제 네트워크 단절 중 API는 offline. 같은 boot의 짧은 재접속은 판별기 자체의 공백 처리에 맡기고, 30초 초과 미수신/새 boot에는 전체 이력 초기화.

기준은 아래 데이터의 정지 RMS 최대값과 작동 RMS 최소값 사이를 로그 간격으로 3등분해서 정했습니다.
**고정된 보편 상수가 아니라 오늘 자료로 만든 초기 설정**입니다. 장시간 저진동/일시 정지 동작은 추가 운전에서 확인해야 합니다.

## 사용 데이터와 재생 결과

recordings/vibration/ 아래 실제 raw CSV를 다시 필터링해 특징을 계산했습니다. 기존 CSV의 파생값을 그냥 정답으로 쓰지 않았습니다.

- 20261211T111541-real-dryer_running-9e2b3b.csv: 대상 작동. 이 구간 주변 장비 상태는 미확인.
- 20261211T112947-real-dryer_stopped-62f0c5.csv: 대상 정지. 사용자 후속 보고로 주변 장비 작동 조건 기록.
- 20261211T113247-real-dryer_stopped-dff15f.csv: 사용자 보고상 대상·주변 모두 정지.

각 파일을 별도로 초기화한 재생에서:

| 파일 조건 | 첫 판단까지 기록 내 시간 | 판단된 샘플 비율 | 판단 이후 출력 |
|---|---:|---:|---|
| 대상 작동 | 약 9초 | 74.2% | running |
| 대상 정지·주변 작동 | 약 12.0초 | 73.3% | available |
| 모두 정지 | 약 12.1초 | 13.9% | available |

나머지는 초기 정착/연속 확인 대기 상태의 unknown입니다.
표의 시간은 **기록 재생 시작 후 첫 판단까지**이며 실제 운전 시작/종료 감지 지연이 아닙니다.
기준을 만든 동일 데이터의 재생 확인이지 독립된 정확도 평가가 아닙니다.
파일 사이의 실제 상태 전환 구간은 기록되지 않았으므로 이 자료만으로 전체 45분 사이클 동작을 검증했다고 하지 않습니다.
상세 보고서/판단 trace/프로필은 recordings/prototype/20261211-usb에 저장하며 Git에 포함하지 않습니다.

## 재현

저장소 루트에서:

```bash
python3 tools/prototype_replay.py fit --installation dryer-prototype-20261211-usb --running recordings/vibration/20261211T111541-real-dryer_running-9e2b3b.csv --stopped recordings/vibration/20261211T112947-real-dryer_stopped-62f0c5.csv recordings/vibration/20261211T113247-real-dryer_stopped-dff15f.csv --output recordings/prototype/20261211-usb
```

다른 기록은 `replay --profile 파일 --installation ID --csv 파일들 --output 폴더`로 확인합니다.
real/simulation 출처·장치·사람이 지정한 라벨이 다르거나 비어 있는 파일은 거부합니다.
보정용 파일별로 최소 5초분의 유효 특징을 요구하며, 작동/정지 RMS 범위가 겹치면 기준 생성을 거부합니다.
재생은 MQTT/USB/보드에 접근하지 않습니다.

## 서버에서 명시적으로 켜기

기존 gateway/run.py의 계정/비공개 설정/CA 옵션에 다음 두 옵션을 추가합니다.

```text
--experimental-profile recordings/prototype/20261211-usb/prototype-profile.json --installation dryer-prototype-20261211-usb
```

또는 DORMDRY_EXPERIMENTAL_PROFILE / DORMDRY_INSTALLATION_ID를 서버 환경에 함께 설정합니다.
생략하면 기존처럼 unknown-only. 프로필에 기록된 장치/설치 회차와 다르면 시작을 거부합니다.
설치 ID는 사람이 관리하는 검증 장치이지, 센서가 실제 부착 변경을 자동 감지한다는 뜻은 아닙니다.
새로 부착하면 같은 물리 건조기라도 기준을 다시 확인하세요.

API는 schema=1을 유지하며 프로토타입 활성 시에만 기기별 classifier={id,validated:false} 메타데이터를 추가합니다.
프런트 표시 상태는 기존 3상태 그대로이며 새 경고 배너를 추가하지 않습니다.

## 다음 공개 연결

후속 작업으로 Mac 임시 HTTPS API를 app-config.json에 설정하고, 화면 대상 이름을 센서 부착 건조기로 변경했습니다.
현재 실행·종료·배포 확인은 LIVE_SERVICE.md 참고. 공개 웹에 별도 검증 안내 배너는 표시하지 않습니다.
상시 운영용 구독 전용 계정/고정 주소와 다른 부착 조건의 기준 확인은 별도입니다.
별도 Linux API 배포 준비는 gateway/deploy/README.md 참고.
