# 앱·백엔드 (초기 버전 0.1)

AI가 감지한 소리를 폰 화면에 전체 화면 알림 + 진동으로 보여 주는 PWA와, 이를 중계·기록하는 FastAPI 백엔드.

```
INMP441 → 장치 → (Wi-Fi UDP) → ai/net_input.py ──POST /api/events──▶ backend/main.py ──WebSocket──▶ 폰 앱(PWA)
                                 ai/infer.py --mic ─┘                   └─ SQLite 기록(hearu.db)
```

## 실행

```powershell
# 1) 처음 한 번: 백엔드 환경
cd hearu\backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2) 백엔드 + 앱 서버
.venv\Scripts\python.exe main.py
#   PC: http://localhost:8000   폰: 화면에 나온 http://<PC IP>:8000 (같은 Wi-Fi, 처음엔 Windows 방화벽 '허용')
#   API 문서: http://localhost:8000/docs

# 3) 소리 감지 연결 (택1, 다른 터미널에서 hearu\ai)
.venv\Scripts\python.exe net_input.py --api http://localhost:8000      # 장치(ESP32)에서 받은 소리
.venv\Scripts\python.exe infer.py --mic --api http://localhost:8000    # PC 마이크

# 장치·AI 없이 시험
python simulate.py              # 8초마다 무작위 소리 (backend 폴더, 표준 라이브러리만 사용)
python simulate.py FIRE         # 화재 한 번
```

> 소리 분류 모델은 저장소에 들어 있다(`ai/models/cnn_esp32.npz`). `git clone` 후 `pip install -r ai\requirements.txt`만 하면 되고 torch는 필요 없다(모델을 다시 학습할 때만 필요).

앱 설정 화면의 **테스트 알림** 버튼으로도 시험할 수 있다. 폰에서는 브라우저 메뉴의 '홈 화면에 추가'로 앱처럼 설치한다.

## 화면

| 화면 | 구현한 것 |
|---|---|
| 홈 | 서버·감지 장치 연결 상태, 마지막으로 들린 소리(아이콘·이름·몇 분 전·신뢰도), 오늘 알림 수 |
| 알림 | 확인하지 않은 알림 목록 (위험 소리 우선 정렬), 확인 버튼, 하단 탭 숫자 배지 |
| 기록 | 날짜·소리 종류 필터, 확인 여부·약한 알림·테스트 표시, **잘못 분류 신고**(실제 소리 선택 → 재학습용) |
| 설정 | 소리별 알림 켜기/끄기, 최소 신뢰도(60~95%), 진동, 야간 모드, 소리별 테스트 알림, 다른 폰 접속용 QR 코드 |
| 전체 화면 알림 | 소리별 색 + 큰 아이콘·이름 + 깜빡임 + 소리별 진동 패턴, '확인했어요' 버튼 |

접근성: 색만으로 구분하지 않음(아이콘·글자 함께), 큰 글씨·큰 버튼, 쉬운 문장, 화면 읽기 프로그램용 표시, 움직임 줄이기 설정이면 깜빡임 끔, 다크 모드.

## 알림 규칙 (백엔드 `POST /api/events`)

| 규칙 | 동작 |
|---|---|
| UNKNOWN(기타) | 기록·알림 안 함 |
| 설정에서 끈 소리 | 기록·알림 안 함 (예: 아기 울음 OFF) |
| 신뢰도 < 최소 신뢰도(기본 80%) | 기록·알림 안 함. 60~80%를 허용하면 '약한 알림'으로 표시 |
| 같은 소리 5초 안에 다시 | 하나로 묶음 (쿨다운) |
| 화재 알림 중 초인종 | 화재 화면을 덮지 않고 대기 → 화재 확인 후 표시 (우선순위 FIRE > BABY_CRY > DOORBELL > KNOCK > CALL) |
| AI 신호 15초 없음 | 앱 상단 '장치 대기 중', 홈 '연결 안 됨' |
| 앱 연결 끊김 | 1·2·4…최대 15초 간격 자동 재연결, 다시 연결되면 기록을 새로 받음 |

## API

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/api/events` | AI 감지 결과 수신 `{label 또는 class_id, confidence, device_id, duration_ms}` |
| POST | `/api/heartbeat?device_id=` | AI 연결 신호 (5초마다, `ai/app_link.py`가 보냄) |
| GET | `/api/status` | 서버·AI 연결, 마지막 감지, 접속 주소 |
| GET | `/api/events?label=&date=YYYY-MM-DD&limit=` | 기록 조회 |
| POST | `/api/events/{id}/ack` | 알림 확인 |
| POST | `/api/events/{id}/feedback` | 오분류 신고 `{is_correct, correct_label}` |
| GET / PUT | `/api/settings` | `{enabled_labels, confidence_threshold, night_mode, vibrate}` |
| POST | `/api/test-alert` | 테스트 알림 `{label}` (기록에 '테스트' 표시) |
| GET | `/api/qr?url=` | 접속 주소 QR (SVG) |
| WS | `/ws/events` | `hello`(상태·설정) / `event` / `ack` / `status` / `settings` 메시지 |

## 파일

| 파일 | 역할 |
|---|---|
| `backend/main.py` | API, WebSocket, 알림 규칙, 앱 파일 제공 |
| `backend/database.py` | SQLite (`events`, `settings`). 원본 소리는 저장하지 않음 |
| `backend/simulate.py` | 가짜 감지기 (시험용) |
| `app/index.html`, `app.js`, `style.css` | 화면 4개 + 전체 화면 알림 |
| `app/sw.js`, `manifest.webmanifest`, `icon.svg` | PWA(홈 화면 설치, 오프라인 화면) |
| `ai/app_link.py` | AI → 백엔드 전송 (백그라운드, 백엔드가 꺼져도 AI는 계속 동작) |

## 아직 안 된 것 (다음 단계)

- **화면 꺼짐·백그라운드 알림:** 지금은 앱이 열려 있을 때만 알림. 꺼진 화면에 알리려면 Web Push(HTTPS + 푸시 서버)나 네이티브 앱이 필요.
- **아이폰 진동:** iOS 브라우저는 진동 API를 지원하지 않음 → 화면 깜빡임으로만 알림. 안드로이드 크롬은 진동 동작.
- **보호자 알림:** 같은 Wi-Fi에서만 접속 가능. 외부에서 받으려면 외부 서버 필요.
- **장치 설정 전송:** LED 색·진동 패턴을 장치로 보내는 `CONFIG` 명령 규격 미정.
- **로그인·여러 장치:** 없음. 같은 Wi-Fi의 누구나 접속 가능 → 시연용.
- **장치 위치**(예: '현관 초인종') 표시 없음.
