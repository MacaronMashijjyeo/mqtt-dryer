# 모델·이미지 출처와 변환

## 현재 DormDry

| 최종 파일 | 확보 경로 / 사용 방식 |
|---|---|
| `assets/laundry-room.glb` | 사용자 본인이 Scaniverse로 만든 세탁실 스캔 `서천동.glb`가 원본. `tools/room_glb.mjs`로 텍스처를 8192²에서 4096²로 줄인 메시 |
| `assets/target-dryer-front.jpg` | 사용자가 제공한 `Front-Facing LG Dryer with Payment Reader.png`의 본체 영역을 크롭·변환한 이미지. 직접 촬영 여부나 별도 AI 이미지 편집 도구는 확인 없이 단정하지 않음 |
| `app/target-dryer.mjs` | 위 정면 이미지를 Three.js 박스 앞면에 적용하고, 측면·상태 테두리를 코드로 생성. 수 mm의 화면 흔들림은 연출이지 센서 변위 복원이 아님 |
| `app/gap-fill.mjs`, `app/viewer.mjs` | 스캔의 빈 영역/대상 중첩을 보정하고 배치·시점을 조절한 자체 코드 |

Scaniverse: https://scaniverse.com/<br>
Three.js: https://threejs.org/ (라이브러리 버전은 `package.json`과 import map 참고)

원본 스캔/이미지를 제공받았다는 사실과 직접 제작·라이선스 확인은 구분합니다. 위 표는 확보 경로를 기록한 것이며 외부 제작물에 임의의 공개 재배포 라이선스를 부여하지 않습니다. 개발 기록은 `docs/VALIDATION.md`의 스캔 메시 교체/대상 정면 이미지 항목을 참고합니다.

## 초기 시도와 보존된 실습

- 사용자 제공 Meshy AI OBJ 모델은 초기 실험 후 제거했으며 최종 DormDry는 해당 모델을 로드하지 않습니다.
- `dryer.glb`는 초기 커밋 `96a1e6d`부터 있던 실습 파일이며 `lab.html`에 보존돼 있습니다. 최종 DormDry는 이 파일을 요청하지 않습니다. 최초 외부 제작자/배포 URL은 확인되지 않아 임의로 적지 않습니다.
- 기존 실습 원형: https://github.com/MacaronMashijjyeo/mqtt-dryer/commit/96a1e6d
- 사용자 피드백과 짝 피드백은 같은 것으로 간주하지 않습니다. README의 짝 피드백은 실제 내용을 받은 뒤 작성합니다.
