# 학습 결과: cnn_esp32 (CNN)

- 날짜: 2026-11-30T19:37:05
- 데이터: `ai/data` (총 244개, 녹음 묶음 131개)
- 입력: 로그 멜 스펙트로그램 64x94 (n_fft 512, hop 256, 1.5초), 학습 파일당 증강 3개 + SpecAugment
- 모델: 합성곱 3단(16-32-64) + 평균·최대 풀링, 파라미터 72,661개, 40 epoch
- 추론 시간: 4ms (CPU, 스펙트로그램 포함)
- 모델 파일: `ai/models/cnn_esp32.pt` (git 제외)

## 데이터 수

| 장치 | UNKNOWN | FIRE | BABY_CRY | DOORBELL | KNOCK |
|---|---|---|---|---|---|
| esc50 | 80 | 0 | 20 | 0 | 23 |
| esp32 | 0 | 40 | 0 | 40 | 10 |
| 기타 | 0 | 0 | 0 | 21 | 10 |
| **합계** | **80** | **40** | **20** | **61** | **43** |

## 평가

### A. 파일 단위 5겹 교차검증

정확도 0.84 · Macro F1 0.83

| 종류 | 개수 | 정밀도 | 재현율 | F1 |
|---|---|---|---|---|
| UNKNOWN | 80 | 0.89 | 0.71 | 0.79 |
| FIRE | 40 | 0.90 | 0.93 | 0.91 |
| BABY_CRY | 20 | 0.53 | 0.85 | 0.65 |
| DOORBELL | 61 | 0.91 | 0.85 | 0.88 |
| KNOCK | 43 | 0.84 | 0.98 | 0.90 |

녹음 조건별 재현율

| 조건 | 종류 | 개수 | 재현율 |
|---|---|---|---|
| 조용함 30cm | FIRE | 10 | 1.00 |
| 조용함 30cm | DOORBELL | 10 | 1.00 |
| 조용함 2m | FIRE | 10 | 1.00 |
| 조용함 2m | DOORBELL | 10 | 1.00 |
| TV 소리 1m | FIRE | 10 | 1.00 |
| TV 소리 1m | DOORBELL | 10 | 0.90 |

혼동 행렬 (행=정답, 열=예측)

| 정답＼예측 | UNKNOWN | FIRE | BABY_CRY | DOORBELL | KNOCK |
|---|---|---|---|---|---|
| UNKNOWN | 57 | 1 | 12 | 3 | 7 |
| FIRE | 0 | 37 | 2 | 1 | 0 |
| BABY_CRY | 2 | 0 | 17 | 1 | 0 |
| DOORBELL | 4 | 3 | 1 | 52 | 1 |
| KNOCK | 1 | 0 | 0 | 0 | 42 |

<details><summary>틀린 파일 39개</summary>

| 파일 | 정답 | 예측 |
|---|---|---|
| unknown/esc50_1-118206-A-31_mouse_click.wav | UNKNOWN | KNOCK |
| unknown/esc50_1-155858-A-25_footsteps.wav | UNKNOWN | KNOCK |
| unknown/esc50_1-1791-A-26_laughing.wav | UNKNOWN | KNOCK |
| unknown/esc50_1-21934-A-38_clock_tick.wav | UNKNOWN | KNOCK |
| unknown/esc50_1-31482-A-42_siren.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_1-34094-A-5_cat.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_1-51805-A-33_door_wood_creaks.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_2-64962-A-15_water_drops.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_2-70936-A-42_siren.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_2-76408-A-22_clapping.wav | UNKNOWN | KNOCK |
| unknown/esc50_2-78562-A-37_clock_alarm.wav | UNKNOWN | FIRE |
| unknown/esc50_2-82274-A-5_cat.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_3-132340-A-37_clock_alarm.wav | UNKNOWN | DOORBELL |
| unknown/esc50_3-132747-A-26_laughing.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_3-159347-A-36_vacuum_cleaner.wav | UNKNOWN | KNOCK |
| unknown/esc50_3-58772-A-42_siren.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_3-95695-B-5_cat.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_4-108352-A-33_door_wood_creaks.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_4-121532-A-42_siren.wav | UNKNOWN | DOORBELL |
| unknown/esc50_4-133047-C-5_cat.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_4-191687-A-0_dog.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_4-194981-A-25_footsteps.wav | UNKNOWN | KNOCK |
| unknown/esc50_4-218199-D-35_washing_machine.wav | UNKNOWN | DOORBELL |
| fire/fire_esp32_20261117_150305_01.wav | FIRE | BABY_CRY |
| fire/fire_esp32_20261117_150305_06.wav | FIRE | DOORBELL |
| fire/fire_esp32_20261117_150305_08.wav | FIRE | BABY_CRY |
| baby_cry/esc50_1-211527-A-20_crying_baby.wav | BABY_CRY | UNKNOWN |
| baby_cry/esc50_2-66637-A-20_crying_baby.wav | BABY_CRY | UNKNOWN |
| baby_cry/esc50_5-198411-F-20_crying_baby.wav | BABY_CRY | DOORBELL |
| doorbell/doorbell_20261117_06.wav | DOORBELL | UNKNOWN |
| doorbell/doorbell_esp32_20261117_150305_01.wav | DOORBELL | FIRE |
| doorbell/doorbell_esp32_20261117_150305_03.wav | DOORBELL | KNOCK |
| doorbell/doorbell_esp32_20261117_150305_04.wav | DOORBELL | UNKNOWN |
| doorbell/doorbell_esp32_20261117_150305_05.wav | DOORBELL | UNKNOWN |
| doorbell/doorbell_esp32_20261117_150305_06.wav | DOORBELL | BABY_CRY |
| doorbell/doorbell_esp32_20261117_150305_07.wav | DOORBELL | FIRE |
| doorbell/doorbell_esp32_20261117_150305_08.wav | DOORBELL | FIRE |
| doorbell/doorbell_esp32_20261122_175419_tv_03.wav | DOORBELL | UNKNOWN |
| knock/esc50_3-170574-A-30_door_wood_knock.wav | KNOCK | UNKNOWN |

</details>

### B. 녹음 묶음 단위 5겹 교차검증 (주 지표)

정확도 0.83 · Macro F1 0.82

| 종류 | 개수 | 정밀도 | 재현율 | F1 |
|---|---|---|---|---|
| UNKNOWN | 80 | 0.82 | 0.76 | 0.79 |
| FIRE | 40 | 0.87 | 0.85 | 0.86 |
| BABY_CRY | 20 | 0.53 | 0.85 | 0.65 |
| DOORBELL | 61 | 0.93 | 0.87 | 0.90 |
| KNOCK | 43 | 0.88 | 0.86 | 0.87 |

녹음 조건별 재현율

| 조건 | 종류 | 개수 | 재현율 |
|---|---|---|---|
| 조용함 30cm | FIRE | 10 | 1.00 |
| 조용함 30cm | DOORBELL | 10 | 1.00 |
| 조용함 2m | FIRE | 10 | 0.80 |
| 조용함 2m | DOORBELL | 10 | 1.00 |
| TV 소리 1m | FIRE | 10 | 1.00 |
| TV 소리 1m | DOORBELL | 10 | 0.90 |

혼동 행렬 (행=정답, 열=예측)

| 정답＼예측 | UNKNOWN | FIRE | BABY_CRY | DOORBELL | KNOCK |
|---|---|---|---|---|---|
| UNKNOWN | 61 | 2 | 10 | 2 | 5 |
| FIRE | 0 | 34 | 4 | 2 | 0 |
| BABY_CRY | 3 | 0 | 17 | 0 | 0 |
| DOORBELL | 4 | 3 | 1 | 53 | 0 |
| KNOCK | 6 | 0 | 0 | 0 | 37 |

<details><summary>틀린 파일 42개</summary>

| 파일 | 정답 | 예측 |
|---|---|---|
| unknown/esc50_1-100210-A-36_vacuum_cleaner.wav | UNKNOWN | FIRE |
| unknown/esc50_1-118206-A-31_mouse_click.wav | UNKNOWN | KNOCK |
| unknown/esc50_1-1791-A-26_laughing.wav | UNKNOWN | KNOCK |
| unknown/esc50_1-21934-A-38_clock_tick.wav | UNKNOWN | KNOCK |
| unknown/esc50_1-31482-A-42_siren.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_1-34094-A-5_cat.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_1-51805-A-33_door_wood_creaks.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_2-64962-A-15_water_drops.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_2-70936-A-42_siren.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_2-82274-A-5_cat.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_3-132340-A-37_clock_alarm.wav | UNKNOWN | DOORBELL |
| unknown/esc50_3-149448-A-17_pouring_water.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_3-170383-A-38_clock_tick.wav | UNKNOWN | KNOCK |
| unknown/esc50_3-182710-A-35_washing_machine.wav | UNKNOWN | KNOCK |
| unknown/esc50_3-58772-A-42_siren.wav | UNKNOWN | FIRE |
| unknown/esc50_3-95695-B-5_cat.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_4-108352-A-33_door_wood_creaks.wav | UNKNOWN | BABY_CRY |
| unknown/esc50_4-121532-A-42_siren.wav | UNKNOWN | DOORBELL |
| unknown/esc50_4-133047-C-5_cat.wav | UNKNOWN | BABY_CRY |
| fire/fire_esp32_20261117_150305_01.wav | FIRE | BABY_CRY |
| fire/fire_esp32_20261117_150305_07.wav | FIRE | BABY_CRY |
| fire/fire_esp32_20261117_150305_08.wav | FIRE | BABY_CRY |
| fire/fire_esp32_20261117_150305_10.wav | FIRE | BABY_CRY |
| fire/fire_esp32_20261122_174248_quiet_far_07.wav | FIRE | DOORBELL |
| fire/fire_esp32_20261122_174248_quiet_far_09.wav | FIRE | DOORBELL |
| baby_cry/esc50_1-211527-A-20_crying_baby.wav | BABY_CRY | UNKNOWN |
| baby_cry/esc50_2-66637-A-20_crying_baby.wav | BABY_CRY | UNKNOWN |
| baby_cry/esc50_5-198411-F-20_crying_baby.wav | BABY_CRY | UNKNOWN |
| doorbell/doorbell_20261117_06.wav | DOORBELL | UNKNOWN |
| doorbell/doorbell_esp32_20261117_150305_03.wav | DOORBELL | UNKNOWN |
| doorbell/doorbell_esp32_20261117_150305_04.wav | DOORBELL | UNKNOWN |
| doorbell/doorbell_esp32_20261117_150305_05.wav | DOORBELL | BABY_CRY |
| doorbell/doorbell_esp32_20261117_150305_06.wav | DOORBELL | UNKNOWN |
| doorbell/doorbell_esp32_20261117_150305_07.wav | DOORBELL | FIRE |
| doorbell/doorbell_esp32_20261117_150305_08.wav | DOORBELL | FIRE |
| doorbell/doorbell_esp32_20261122_175419_tv_03.wav | DOORBELL | FIRE |
| knock/esc50_3-170574-A-30_door_wood_knock.wav | KNOCK | UNKNOWN |
| knock/esc50_5-250026-A-30_door_wood_knock.wav | KNOCK | UNKNOWN |
| knock/knock_esp32_20261117_150305_03.wav | KNOCK | UNKNOWN |
| knock/knock_esp32_20261117_150305_06.wav | KNOCK | UNKNOWN |
| knock/knock_esp32_20261117_150305_07.wav | KNOCK | UNKNOWN |
| knock/knock_esp32_20261117_150305_08.wav | KNOCK | UNKNOWN |

</details>
