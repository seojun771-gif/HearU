# HearU

생활소리(화재경보기·아기 울음·초인종·문 두드림·사람 호출)를 AI로 분류하고, ESP32 장치(OLED)와 스마트폰 앱으로 알려주는 청각 보조 시스템.

> **현재 상태**: AI 분류 MVP(MFCC + MLP)와 화재경보 규칙 검출기 구현. 데이터는 직접 녹음 doorbell 21개·knock 10개 + 공개 데이터(ESC-50) knock 23·baby_cry 20·unknown 80이고 fire는 아직 없음. 학습 정확도 0.74(테스트 31개, 참고용. knock·doorbell 100%는 녹음 환경 차이 가능성). 백엔드·앱·ESP32 장치 연동은 이후 구현(아래 표 참고).
> **문서**: 코드 1분 요약 [docs/OVERVIEW.md](docs/OVERVIEW.md) · 파일별 상세 설명 [docs/CODE_GUIDE.md](docs/CODE_GUIDE.md) · 녹음 수집 [docs/DATA_COLLECTION.md](docs/DATA_COLLECTION.md)
> 개발 원칙: 최고 정확도보다 **위험 소리를 놓치지 않는 Recall**, 불필요한 알림을 줄이는 Precision, **1초 이내 반응**, **폰이 끊겨도 유지되는 장치 알림**을 우선한다.

## 1. MVP 목표

마이크로 수집한 생활소리를 AI가 분류하고 결과를 장치와 앱에 전달한다.

**완료 조건**
- 입력 오디오를 5종 + 기타로 분류
- 분류 결과와 신뢰도를 장치에 Wi-Fi(UDP)로 반환
- 앱에서 실시간 알림과 감지 기록 표시
- 화재경보기는 다른 알림보다 우선 처리
- 앱·네트워크가 끊겨도 장치 기본 알림 유지

### 클래스

`shared/labels.json`이 클래스·우선순위·임계값의 **단일 기준**이다. AI·장치·앱은 이 파일의 `class_id`/`label`/`priority`를 따른다.

| ID | label | 의미 | 우선순위 | 비고 |
|---|---|---|---|---|
| 0 | `UNKNOWN` | 기타 소리 | 6 | 신뢰도가 낮거나 미학습 소리 |
| 1 | `FIRE` | 화재경보기 | 1 | 최우선 위험 알림 |
| 2 | `BABY_CRY` | 아기 울음 | 2 | 사용자 설정으로 ON/OFF |
| 3 | `DOORBELL` | 초인종 | 3 | 일상 알림 |
| 4 | `KNOCK` | 문 두드림 | 4 | 초인종이 없는 상황 보완 |
| 5 | `CALL` | 사람 호출 | 5 | MVP는 통제된 호출음 중심 |

## 2. 시스템 구조

```
INMP441 마이크
      ↓ I2S
ESP32 장치  · 소리 수집 · Wi-Fi(UDP)로 PC에 전송 · OLED 알림 표시
      ↓ Wi-Fi UDP (16kHz PCM)
Python AI 서비스  · 버퍼 수신 · 전처리/특징 추출 · 분류 · 신뢰도
      ├────────→ UDP 5바이트 결과 → ESP32 OLED 알림
      └────────→ FastAPI → WebSocket → 스마트폰 앱
```

| 영역 | 담당 기능 | 상태 |
|---|---|---|
| 장치 OLED (`device/`) | ESP32 + INMP441: 소리를 PC로 전송, AI 판단 결과를 OLED에 표시 | 펌웨어 작성 (보드 시험 전, [docs/DEVICE_OLED.md](docs/DEVICE_OLED.md)) |
| 웹 데모 (`streamlit_app.py`) | 녹음·파일 → CNN 분류 → 알림 화면. Streamlit Cloud로 배포 | 작성·로컬 확인 ([docs/DEPLOY_STREAMLIT.md](docs/DEPLOY_STREAMLIT.md)) |
| AI (`ai/`) | 전처리, 특징 추출, 분류, 신뢰도·성능 평가 | **MVP 구현** |
| 백엔드 (`backend/`) | 실시간 결과 중계, 기록 저장, 설정 API | 초기 버전 ([docs/APP.md](docs/APP.md)) |
| 앱 (`app/`) | 알림 표시, 기록 조회, 감지 설정, 연결 상태 | 초기 버전 (PWA) |

## 3. AI (`ai/`)

### 입력 사양

| 항목 | 값 |
|---|---|
| 샘플링 레이트 | 16 kHz |
| 채널 / 형식 | Mono / 16-bit PCM (내부에서 -1.0~1.0 float) |
| 입력 구간 | 1.5초 (길면 에너지 최대 구간을 자르고, 짧으면 0 패딩) |

초기 개발은 장치 없이 WAV 파일 또는 PC 마이크로 진행했다. 지금은 ESP32가 PCM 원본을 Wi-Fi(UDP)로 보내고 분류는 PC에서 한다(`ai/net_input.py`).

### 파이프라인

```
WAV/PCM → 길이 맞춤 → 피크 정규화 → MFCC(40) → mean·std + delta mean (120차원)
        → StandardScaler → MLP(128, 64) → Softmax 확률 → 신뢰도 판정
```

- 증강(학습 데이터만): 볼륨 변경, 시간 이동, 배경 잡음. **파일 단위로 split한 뒤 증강**해 같은 원본의 변형이 학습·테스트에 동시에 들어가지 않게 한다.
- 비교 모델: Mel-spectrogram + 소형 CNN (데이터가 충분해진 뒤 실험)

| 파일 | 역할 |
|---|---|
| `ai/common.py` | 설정, 오디오 로딩, 특징 추출 (학습·추론 공용) |
| `ai/train.py` | 학습, 평가(클래스별 P/R/F1, 혼동행렬), `model.joblib` 저장 |
| `ai/features.py` | 기준 모델 특징 추출: MFCC 120 + 주파수 변화 10 + 소리 크기 변화 6 (계산 방법은 [docs/FEATURES.md](docs/FEATURES.md)) |
| `ai/train_features.py` | 위 특징으로 MLP 학습, 5겹 교차검증, 특징 조합 비교, `models/<이름>.joblib`·`results/<이름>.md` 저장 |
| `ai/cnn.py`, `ai/train_cnn.py` | 로그 멜 스펙트로그램(64x94) + 작은 CNN 학습·평가, MLP와 비교표 → [docs/CNN_VS_MLP.md](docs/CNN_VS_MLP.md). **실시간 기본 모델** |
| `ai/results/` | 학습 결과 표 (조합별·종류별·녹음 조건별 성능, 혼동행렬, 틀린 파일) |
| `ai/record_laptop.py` | 노트북 마이크로 비교 녹음 (ESP32 비교 녹음과 같은 조건 30cm/2m/TV, 16kHz 5초) → `ai/data_laptop/` |
| `ai/import_phone.py` | 폰 음성 메모(m4a 등)를 학습용 16kHz WAV로 변환 → `ai/data_phone/` (PyAV 필요) |
| `ai/compare_models.py` | 학습 결과 여러 개를 비교표로 → [docs/MODEL_COMPARISON.md](docs/MODEL_COMPARISON.md) |
| `ai/infer.py` | 파일/마이크 추론, 신뢰도 판정, UART 메시지 생성 |
| `ai/fire_rule.py` | 화재경보 규칙 검출기 (3kHz대 대역 + T-3/T-4 반복 주기). 모델과 독립적인 안전망 |
| `ai/test_fire_rule.py` | 규칙 검출기 테스트 (합성 소리) |
| `ai/check_data.py` | 수집한 녹음의 개수(단계별 목표 대비)·품질(형식·크기·잘림·중복) 점검 |
| `ai/net_input.py` | **Wi-Fi(UDP)로 장치가 보내는 PCM을 받아 분류하고 5바이트 결과를 장치에 회신** (장치 없이 시험 가능) |
| `ai/device_test.py` | AI 없이 장치(ESP32 OLED)에 결과 패킷을 보내 화면 시험 |
| `device/esp32_hearu/` | ESP32 펌웨어: INMP441 → UDP, 결과 → OLED ([docs/DEVICE_OLED.md](docs/DEVICE_OLED.md)) |
| `streamlit_app.py`, `ai/cnn_lite.py`, `ai/export_cnn_numpy.py` | 웹 데모 + torch 없이 numpy로 CNN 추론 (`.pt` → `.npz` 변환·일치 검사) → [docs/DEPLOY_STREAMLIT.md](docs/DEPLOY_STREAMLIT.md) |
| `shared/protocol.md` | 장치 ↔ PC 패킷 규격 (소리, 결과 5바이트, 하트비트) |
| `ai/fake_device.py` | 가짜 장치: wav를 UDP로 실시간 전송하고 회신을 출력 (`net_input.py` 시험·패킷 형식 참고용) |
| `ai/serial_bridge.py` | 분류 결과를 5바이트 패킷으로 장치(USB 시리얼)에 전송 (pyserial, `--dry-run`으로 보드 없이 점검) |
| `ai/fetch_public_data.py` | 공개 데이터셋(ESC-50)에서 knock·baby_cry·unknown 녹음 다운로드·변환 (비영리 라이선스, fire·doorbell·대화는 없음) |
| `shared/labels.json` | 클래스·임계값 정의 |

### 신뢰도 처리

```
confidence >= 0.80            → 해당 클래스 확정
0.60 <= confidence < 0.80     → 약한 알림 또는 재확인
confidence < 0.60             → UNKNOWN
```

화재경보기는 단일 AI 확률만 쓰지 않고 반복 주기·지속시간 규칙을 함께 확인한다. `fire_rule.py`가 2.7~3.8kHz 대역 고음의 울림 길이와 간격을 보고 판정한다.

| 판정 | 조건 | 합성 소리 기준 알림 시점 |
|---|---|---|
| `CONFIRMED` | T-3 울림 3회 또는 T-4 울림 4회가 규칙적으로 이어짐 | 경보 시작 후 약 2.4초 |
| `CANDIDATE` | 규칙적인 울림 2회, 또는 대역 고음이 1초 이상 지속 (주전자 휘파람 등 오경보 가능) | 경보 시작 후 약 1.4초 |

```powershell
python fire_rule.py alarm.wav               # 파일 판정
python fire_rule.py --mic                   # 마이크 실시간
python -m unittest test_fire_rule -v        # 테스트
```

> 임계값은 합성 소리로만 맞췄다. 실제 경보기 녹음(학교 설비·공개 음원)으로 다시 조정해야 하며, 520Hz 저주파 경보기와 음성 안내형 경보기는 아직 다루지 않는다.

## 4. 시작하기

Python **3.12** 권장 (librosa/numba가 3.14에서 설치되지 않을 수 있음).

```powershell
cd ai
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 데이터 준비

`ai/data/<label>/` 폴더에 오디오(`.wav` `.flac` `.ogg` `.mp3`)를 넣는다. 폴더명은 소문자 label이며 `ai/data/`는 git에 올라가지 않는다.

```
ai/data/
├─ fire/        ├─ knock/
├─ baby_cry/    ├─ call/
├─ doorbell/    └─ unknown/   # 대화·TV·음악·키보드·청소기·물소리·반려동물 등 다양하게
```

| 구분 | 최소 권장량 |
|---|---|
| 클래스별 원본 녹음 | 100개 이상 |
| 기타(unknown) | 300개 이상 |
| 총 데이터 | 800개 이상 |

수집 조건: 조용한 방 / TV 켜짐 / 대화 중, 거리 0.5·1·3m, 음량 소·중·대, 스마트폰·노트북·실제 장치 등 다양한 음원, 문 열림·닫힘.
`unknown`이 부족하면 문 두드림·사람 호출을 오인식하기 쉬우므로 목표 클래스보다 다양하게 확보한다.
단계별 목표 개수와 녹음 방법은 [docs/DATA_COLLECTION.md](docs/DATA_COLLECTION.md), 진행 상황은 `python check_data.py`로 확인한다.

### 학습 / 추론

```powershell
python train.py                # 학습 + 평가 + model.joblib 저장
python train_features.py       # 기준 모델(MFCC+주파수 변화+소리 크기 변화) 학습 → results/baseline.md
python train_features.py --data data_laptop --name laptop   # 다른 녹음 폴더로 두 번째 모델
python train_cnn.py --name cnn_esp32 --compare esp32   # CNN 학습 + MLP 비교 (torch 필요)
python infer.py sample.wav     # 파일 분류
python infer.py --mic          # 마이크 실시간 (1.5초 창, 0.5초 간격, 쿨다운 적용)
```

## 5. 평가 기준

전체 정확도만 보지 않고 안전성과 오경보를 함께 평가한다.

| 지표 | 목표 |
|---|---|
| 화재경보기 Recall | ≥ 95% |
| 아기 울음 Recall | ≥ 95% |
| Macro F1-score | ≥ 0.85 |
| 전체 Precision | ≥ 90% |
| UNKNOWN 오인식률 | ≤ 10% |
| AI 추론시간 | ≤ 500ms (전체 알림 ≤ 1초) |

**필수 산출물**: Confusion Matrix, 클래스별 P/R/F1, 환경별 성능(조용/잡음/문 닫힘), 평균·최대 추론시간, 임계값별 Precision-Recall, 실패 사례 목록과 원인 분석.

> 현재 `train.py`는 Confusion Matrix와 클래스별 P/R/F1까지 출력한다. 나머지는 `evaluate.py`로 추가할 예정이다.

## 6. 인터페이스

### AI 이벤트 (WebSocket / 기록 공통)

```json
{
  "event_id": "evt_20260929_142301_001",
  "class_id": 3,
  "label": "DOORBELL",
  "confidence": 0.94,
  "detected_at": "2026-09-29T14:23:01+09:00",
  "duration_ms": 1450,
  "device_id": "hearu-001",
  "priority": 3
}
```

### 결과 메시지 (AI → 장치)

```
RESULT,class_id,label,confidence(0~100),priority\n
예) RESULT,3,DOORBELL,94,3
```

위 텍스트는 로그·디버깅용이다. **장치로 실제 보내는 것은 5바이트 고정 패킷**(`shared/protocol.md`, Wi-Fi UDP 또는 USB 시리얼)이다.

| 바이트 | 내용 |
|---|---|
| 0 | 시작 `0xAA` |
| 1 | class_id (0~5) |
| 2 | confidence (0~100) |
| 3 | priority (1~6) |
| 4 | 체크섬 (앞 4바이트 XOR) |

예) DOORBELL 95% → `AA 03 5F 03 F5`. 신뢰도 80% 이상만 전송(`--weak`로 60% 이상). 앱 → 장치 설정(`CONFIG`) 명령은 아직 미정.

### 장치 → PC 오디오 전송 (Wi-Fi/UDP, 제안안)

현재 방식은 **장치가 PCM을 PC로 보내고, PC가 분류한 뒤 위 5바이트를 회신**한다. 분류 코드와 모델은 PC에만 있고 장치는 분류하지 않는다. (UART는 16kHz·16bit PCM에 최소 약 320kbps가 필요해 115200bps로는 부족하다. Wi-Fi/UDP나 460800bps 이상이 필요.)

| 방향 | 내용 |
|---|---|
| 장치 → PC (UDP, 기본 포트 5005) | `[seq 2바이트 빅엔디언, 0~65535 순환]` + `[PCM int16 리틀엔디언 mono 16kHz, 패킷당 320샘플(20ms) 권장]` |
| PC → 장치 | 위 5바이트 결과 패킷을 PCM을 보낸 주소·포트로 회신 |

- PC 실행: `python net_input.py` (Windows 방화벽 허용 필요, 같은 Wi-Fi여야 함)
- 장치 없이 시험: 다른 터미널에서 `python fake_device.py data/doorbell/<파일>.wav`
- 지연: 소리 시작 후 약 1~2초 뒤 회신 (1.5초 창, 0.5초 간격 분류, 같은 결과 2회 연속 확인). 목표 1초 이내에는 못 미침 → 실제 장치에서 측정·튜닝 필요.

### REST / WebSocket API (`backend/main.py`, 상세는 [docs/APP.md](docs/APP.md))

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/status` | 장치 연결·AI 준비 상태, 마지막 감지 시각 |
| GET | `/api/events?label=FIRE&limit=50` | 감지 기록 조회 |
| GET / PUT | `/api/settings` | 감지 소리 ON/OFF, 신뢰도 임계값, 야간 모드 |
| POST | `/api/events/{event_id}/feedback` | 오분류 신고 `{is_correct, correct_label}` |
| WS | `/ws/events` | 위 AI 이벤트 JSON을 그대로 전송 |

설정 예: `{"enabled_labels": ["FIRE","BABY_CRY","DOORBELL","KNOCK","CALL"], "confidence_threshold": 0.80, "night_mode": false}`

### 기록 DB (SQLite `events`)

| 필드 | 형식 | 설명 |
|---|---|---|
| event_id | TEXT | 이벤트 고유값 |
| device_id | TEXT | 감지 장치 ID |
| label | TEXT | 분류 결과 |
| confidence | REAL | AI 신뢰도 |
| detected_at | DATETIME | 감지 시각 |
| duration_ms | INTEGER | 소리 길이 |
| priority | INTEGER | 알림 우선순위 |
| acknowledged | BOOLEAN | 사용자 확인 여부 |
| feedback_label | TEXT/NULL | 오분류 수정값 |

원본 오디오는 기본적으로 저장하지 않는다. 모델 개선용으로 저장해야 하면 사용자의 명시적 동의, 저장 여부 표시, 삭제 기능을 제공한다.

## 7. 앱 (PWA, 초기 버전)

실행 방법·화면·알림 규칙: [docs/APP.md](docs/APP.md). `backend/main.py`를 실행하고 같은 Wi-Fi의 폰에서 `http://<PC IP>:8000` 접속.

같은 Wi-Fi에서 QR 코드로 접속하는 PWA로 시작하고, 검증 후 Flutter 확장을 검토한다.

| 화면 | 내용 |
|---|---|
| 홈 | 장치 연결 상태, 마지막 감지 소리, 신뢰도, 최근 알림 시각 |
| 실시간 알림 | 소리 종류·아이콘, 신뢰도, 감지 시각, 우선순위, 확인 버튼 |
| 기록 | 날짜별 목록, 소리 종류 필터, 확인 여부, 잘못된 분류 신고 |
| 설정 | 감지 소리 ON/OFF, 클래스별 최소 신뢰도, LED 색·진동 패턴, 야간 모드, 테스트 알림 |

## 8. 예외·우선순위 처리

- 우선순위: `FIRE > BABY_CRY > DOORBELL > KNOCK > CALL > UNKNOWN`
- 화재경보기 발생 중에는 낮은 우선순위 알림이 출력을 덮어쓰지 않는다.
- 동일 클래스는 5초 쿨다운 동안 하나의 이벤트로 묶는다. (`infer.py --mic`에 구현)
- `UNKNOWN`은 기본적으로 진동 알림을 내지 않는다.
- 아기 울음이 사용자 설정 OFF이면 기록·알림을 생략한다.
- 연결 장애: AI 서버 실패 시 장치 상단에 'AI --' 표시(하트비트 6초 없음) / 앱 실패 시 서버에 기록 후 재연결 때 표시 / UART 오류는 재전송·오류 카운터 / WebSocket 종료 시 앱 자동 재연결.

## 9. 개발 순서와 체크리스트

| 단계 | 내용 |
|---|---|
| 1. 인터페이스 모의 | AI는 WAV로 가짜 결과 생성, 앱은 샘플 JSON으로 화면 구현, 장치 없이 패킷 송수신 테스트 |
| 2. 기준 모델 | 데이터 폴더·라벨 확정, MFCC + MLP 학습, 평가 리포트, 모델 저장/로드 ← **현재** |
| 3. 실시간 추론 | PC 마이크 → 버퍼 추론 → 임계값·UNKNOWN 처리 → FastAPI·WebSocket 연결 |
| 4. 장치 통합 | ESP32에서 Wi-Fi로 PCM 수신, 결과 5바이트 회신, OLED 표시와 class_id 확인 |
| 5. 검증·개선 | 클래스별 20회 이상 시연, 잡음·거리·문 닫힘 테스트, 실패 데이터 재학습, 지연·오경보 최적화 |

**AI**
- [x] 5종 + UNKNOWN 라벨 구조 확정 (`shared/labels.json`)
- [x] MFCC + MLP 기준 모델 학습 (`train.py`)
- [x] 클래스별 평가 리포트 (P/R/F1, Confusion Matrix)
- [x] 실시간 추론 함수, 신뢰도 임계값·UNKNOWN 처리 (`infer.py`)
- [x] 화재경보 규칙 검출기 (`fire_rule.py`, 합성 소리 테스트만 통과)
- [ ] 화재경보 규칙 검출기를 실제 경보음 녹음으로 검증·임계값 조정, `infer.py --mic`에 연결
- [x] 녹음 점검 스크립트 (`check_data.py`)
- [ ] 실제 녹음 수집: 1단계 목표 doorbell 30 · fire 30 · unknown 60 (현재 doorbell 21, knock 직접 10, 모두 소리가 작음. fire 0개. unknown은 ESC-50뿐이라 같은 마이크로 녹음 필요)
- [ ] 데이터 수집·분리 스크립트 (현재 train.py가 8:2 단순 분할, 가이드는 70/15/15)
- [ ] 클래스 가중치 MLP, Mel-spectrogram + CNN 비교
- [ ] `evaluate.py`: 환경별 성능, 추론시간, 임계값별 PR, 실패 사례
- [x] 결과 → UART 5바이트 패킷 전송 (`ai/serial_bridge.py`, `--dry-run`·`--test`까지 확인, **실제 보드 연결 테스트는 아직**)
- [x] 장치 → PC PCM 수신(UDP) + 분류 + 회신 (`ai/net_input.py`, 가짜 장치로 실시간 시험 통과, **실제 장치 시험은 아직**)
- [ ] 팀원 장치 쪽: Wi-Fi 접속, PCM UDP 전송, 5바이트 수신 후 LED 제어

**앱·백엔드**
- [x] FastAPI 서버, WebSocket 실시간 이벤트, SQLite 저장 (`backend/`)
- [x] 홈·알림·기록·설정 화면, 감지 항목 ON/OFF (`app/`, PWA)
- [x] 연결 끊김·재연결, 오분류 피드백
- [ ] 화면 꺼짐·백그라운드 알림(Web Push), 보호자 알림, 장치 `CONFIG` 명령
- [x] 실행 방법 문서화 ([docs/APP.md](docs/APP.md))

**통합**
- [ ] class_id·label·priority 일치 확인, 화재경보기 우선순위 테스트
- [ ] 전체 알림 지연 1초 이내, 앱 미연결 상태에서 장치 알림 확인
- [ ] 30분 연속 동작 테스트, 시연 시나리오 리허설

## 10. 미정 사항

- 개인 맞춤 소리 등록(녹음 UI, 업로드 API, 커스텀 라벨, 학습 방식)
- 백그라운드 알림: WebSocket은 화면 꺼짐 시 끊기므로 Web Push(HTTPS) 필요. iOS는 홈 화면에 설치한 PWA만 가능
- 앱 → 장치 `CONFIG` 명령 규격(LED 색·진동 패턴·야간 모드)
- 위치 정보·다중 장치 지원
- 오분류 피드백의 재학습 반영 방식

## 11. 디렉터리

```
hearu/
├─ ai/            # 분류 모델, 화재 규칙 검출기, 데이터 점검. 이후 evaluate.py, models/ 추가
├─ docs/          # OVERVIEW.md, CODE_GUIDE.md, DATA_COLLECTION.md, FEATURES.md(특징 계산·학습 결과 표)
├─ shared/        # labels.json, (예정) protocol.md
├─ backend/       # main.py(API·WebSocket), database.py(SQLite), simulate.py(가짜 감지기)
├─ app/           # PWA: index.html, app.js, style.css, sw.js
└─ README.md
```

> 화재는 센서 직접 감지가 표준이므로 HearU의 음향 인식은 **보조 수단**이다.
