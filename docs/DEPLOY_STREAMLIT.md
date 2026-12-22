# 웹 데모 배포 (Streamlit Community Cloud)

> 제품은 **모바일 앱 기준**으로 개발한다. 이 웹 데모는 심사·시연용으로 모델을 바로 써 볼 수 있게 한 것이고, 화면 구성은 앱처럼(폰 폭, 로그인 → 알림) 맞췄다.

녹음하거나 소리 파일을 올리면 CNN이 분류해 알림 화면을 보여 주는 웹 데모(`streamlit_app.py`). 무료이고 HTTPS 주소가 생겨 폰 브라우저에서 바로 마이크 녹음이 된다.

## 로그인 화면 (`login_page.py`)
- 첫 화면: 귀 로고 + 퍼지는 소리 고리, 이퀄라이저 막대, 떠다니는 소리 아이콘, 움직이는 배경, 카드·버튼 순차 등장, 버튼 빛 지나감
- 틀리면 오류 상자가 흔들리고 남은 기회 표시. 5번 틀리면 30초 잠금
- 성공하면 체크 표시가 그려지는 환영 화면 → 알림 화면으로 이동. **게스트로 체험하기**는 계정 없이 입장
- 기기 설정이 '동작 줄이기'면 애니메이션을 끈다 (접근성)
- 계정 만들기: `python make_login.py` → 출력을 Streamlit Cloud **Manage app → Settings → Secrets**에 붙여 넣기 (내 PC는 `.streamlit/secrets.toml`, git 제외). 비밀번호 원문은 어디에도 저장하지 않고 PBKDF2 해시만 저장
- 한계: 회원가입·비밀번호 찾기는 없다(계정은 관리자가 만듦). 로그인은 브라우저 탭을 새로 고치면 풀린다. 실제 회원 기능은 앱 + 백엔드에서 만든다

| 파일 | 역할 |
|---|---|
| `streamlit_app.py` | 데모 화면 (녹음·파일 올리기 → 알림 카드, 소리별 확률, 긴 소리는 시간별 감지) |
| `login_page.py`, `make_login.py` | 로그인 화면(애니메이션), 계정 해시 만들기 |
| `requirements.txt` (저장소 맨 위) | 배포용 패키지: streamlit, numpy, librosa, soundfile. **torch 없음** |
| `ai/cnn_lite.py` | CNN을 numpy만으로 계산 (전처리 `logmel`도 여기 한 곳) |
| `ai/models/cnn_esp32.npz` | 배포용 가중치 (약 270KB, git에 올림). `.pt`·데이터는 올리지 않음 |
| `.streamlit/config.toml` | 업로드 최대 20MB, 강조색 |

## 배포 순서
1. 코드가 GitHub `main`에 올라가 있어야 한다.
2. https://share.streamlit.io 에 GitHub 계정으로 로그인 → **Create app** → **Deploy a public app from GitHub**
3. Repository `seojun771-gif/HearU`, Branch `main`, Main file path `streamlit_app.py`
4. (선택) App URL에 원하는 이름 입력, Advanced settings에서 Python 3.12
5. **Deploy** → 첫 설치 2~5분. 이후 `main`에 push하면 자동으로 다시 배포된다.

## 모델을 다시 학습했을 때
```powershell
cd hearu\ai
python train_cnn.py ...            # models/cnn_esp32.pt 갱신
python export_cnn_numpy.py         # -> models/cnn_esp32.npz + torch와 결과 일치 검사
git add models/cnn_esp32.npz; git commit; git push   # 클라우드 자동 재배포
```

## 로컬에서 미리 보기
```powershell
pip install -r requirements.txt
streamlit run streamlit_app.py     # http://localhost:8501
```

## 한계 (발표 때 구분해서 설명)
- 웹 데모는 **모델 시연용**이다. ESP32 장치 실시간 연결(UDP), 장치 OLED, 폰 진동·전체 화면 알림(PWA)은 노트북 로컬 서버(`backend/main.py`)에서만 동작한다.
- 녹음한 소리는 분석에만 쓰고 저장하지 않는다.
- 사용자가 없으면 앱이 잠들고, 다시 열 때 30초쯤 깨우는 시간이 걸린다 → 발표 전에 한 번 열어 둘 것.
- '사람 호출(CALL)'은 아직 학습하지 않았다.
