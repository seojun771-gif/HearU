"""HearU 웹 데모 (Streamlit Community Cloud 배포용).

녹음하거나 소리 파일을 올리면 CNN 모델이 생활소리를 분류하고, 앱과 같은 방식으로 알림을 보여 준다.
실제 시스템(ESP32 마이크 -> 노트북 AI -> 장치 OLED·폰 앱)과 같은 전처리·모델·신뢰도 기준을 쓴다.

로컬 실행:  pip install -r requirements.txt  ->  streamlit run streamlit_app.py
"""
import io
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent / "ai"))
import librosa  # noqa: E402

import cnn_lite  # noqa: E402
from common import CONFIRM, LABELS, N_SAMPLES, ROOT, SR, UNKNOWN_ID, WEAK, _cfg  # noqa: E402

MODEL_PATH = ROOT / "models" / "cnn_esp32.npz"
HOP = SR // 2                 # 긴 소리는 1.5초 창을 0.5초씩 옮기며 본다 (실시간 감지와 같은 방식)
MAX_SECONDS = 60

# 앱(app/app.js, style.css)과 같은 아이콘·색
SOUND = {
    "FIRE": ("🔥", "#dc2626"), "BABY_CRY": ("👶", "#db2777"), "DOORBELL": ("🔔", "#2563eb"),
    "KNOCK": ("🚪", "#b45309"), "CALL": ("🗣️", "#7c3aed"), "UNKNOWN": ("❔", "#6b7280"),
}
LEVEL_TEXT = {"CONFIRMED": "알림", "WEAK": "약한 알림 · 확인 필요", "UNKNOWN": "알림 없음 (기타 소리)"}

st.set_page_config(page_title="HearU 소리 알림 데모", page_icon="👂", layout="centered")

from login_page import logout, require_login  # noqa: E402

USER = require_login()          # 로그인 전이면 로그인 화면을 그리고 여기서 멈춘다


@st.cache_resource
def get_model():
    return cnn_lite.load(MODEL_PATH)


def decode(data: bytes) -> np.ndarray:
    """오디오 파일 바이트 -> 16kHz mono float32."""
    y, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
    y = y.mean(axis=1)
    if sr != SR:
        y = librosa.resample(y, orig_sr=sr, target_sr=SR)
    return y[: SR * MAX_SECONDS]


def classify(y: np.ndarray) -> dict:
    """infer.classify와 같은 판정: 0.80 이상 알림, 0.60~0.80 약한 알림, 그 아래는 기타."""
    model = get_model()
    proba = model.predict_proba(cnn_lite.logmel(y)[None])[0]
    classes = [int(c) for c in model.classes_]
    best = int(np.argmax(proba))
    cid, conf = classes[best], float(proba[best])
    level = "CONFIRMED" if conf >= CONFIRM else "WEAK" if conf >= WEAK else "UNKNOWN"
    if level == "UNKNOWN" or cid == UNKNOWN_ID:   # 기타 소리는 확실해도 알리지 않는다
        level, cid = "UNKNOWN", UNKNOWN_ID
    return {"class_id": cid, "label": LABELS[cid]["name"], "ko": LABELS[cid]["ko"], "confidence": conf,
            "level": level, "priority": LABELS[cid]["priority"],
            "proba": {classes[i]: float(p) for i, p in enumerate(proba)}}


def timeline(y: np.ndarray) -> list[dict]:
    """긴 소리: 창을 옮기며 분류, 같은 소리는 쿨다운(5초) 안에 한 번만 (net_input.py와 같은 규칙)."""
    rms = [np.sqrt(np.mean(y[s:s + N_SAMPLES] ** 2)) for s in range(0, len(y) - N_SAMPLES + 1, HOP)]
    gate = max(rms) * 0.1 if rms else 0
    events, last = [], {}
    for i, level in enumerate(rms):
        if level < gate:                      # 조용한 구간은 건너뜀
            continue
        t = i * HOP / SR
        r = classify(y[i * HOP: i * HOP + N_SAMPLES])
        if r["level"] == "UNKNOWN" or t - last.get(r["label"], -1e9) < _cfg["cooldown_sec"]:
            continue
        last[r["label"]] = t
        events.append({**r, "time": t})
    return events


def alert_card(r: dict):
    icon, color = SOUND[r["label"]]
    if r["level"] == "UNKNOWN":
        color = SOUND["UNKNOWN"][1]
    border = "border: 4px dashed #ffffff;" if r["level"] == "WEAK" else ""
    cls = "hu-card hu-fire" if r["label"] == "FIRE" and r["level"] != "UNKNOWN" else "hu-card"
    st.markdown(
        f"""<div role="alert" class="{cls}" style="background:{color};color:#fff;border-radius:20px;padding:28px 20px;
        text-align:center;{border}">
          <div style="font-size:72px;line-height:1">{icon}</div>
          <div style="font-size:40px;font-weight:800;margin-top:8px">{r['ko']}</div>
          <div style="font-size:18px;margin-top:6px;opacity:.95">{LEVEL_TEXT[r['level']]} · 신뢰도 {r['confidence']:.0%}</div>
        </div>""",
        unsafe_allow_html=True)


def proba_rows(r: dict):
    """소리별 확률 막대 (왼쪽에서 차오르는 애니메이션)."""
    rows = []
    for i, (cid, p) in enumerate(sorted(r["proba"].items(), key=lambda kv: -kv[1])):
        icon, color = SOUND[LABELS[cid]["name"]]
        rows.append(f"<div class='hu-row'><span class='n'>{icon} {LABELS[cid]['ko']}</span>"
                    f"<span class='t'><i style='width:{max(p * 100, 0.5):.1f}%;background:{color};"
                    f"animation-delay:{i * 0.08:.2f}s'></i></span><span class='v'>{p:.1%}</span></div>")
    st.markdown("<div class='hu-probs'><b>소리별 확률</b>" + "".join(rows) + "</div>", unsafe_allow_html=True)


def analyze(data: bytes, source: str):
    try:
        y = decode(data)
    except Exception as e:                    # 지원하지 않는 형식 등
        st.error(f"소리 파일을 읽지 못했어요 (WAV·FLAC·OGG·MP3만 가능): {e}")
        return
    if len(y) < SR * 0.3 or np.max(np.abs(y)) < 1e-4:
        st.warning("소리가 너무 짧거나 조용해요. 다시 녹음해 주세요.")
        return

    with st.spinner("분석 중..."):
        r = classify(y)                       # 가장 큰 1.5초 구간
        events = timeline(y) if len(y) > SR * 3 else []

    alert_card(r)
    st.write("")
    proba_rows(r)

    if events:
        st.markdown("**시간별 감지** (실시간 장치라면 이 순서로 알림이 갔을 거예요)")
        for e in events:
            st.markdown(f"- `{e['time']:5.1f}초` {SOUND[e['label']][0]} {e['ko']} · {e['confidence']:.0%}"
                        f"{' (약한 알림)' if e['level'] == 'WEAK' else ''}")

    st.session_state.history.insert(0, {"소리": f"{SOUND[r['label']][0]} {r['ko']}", "판정": LEVEL_TEXT[r["level"]],
                                        "신뢰도": f"{r['confidence']:.0%}", "입력": source,
                                        "길이": f"{len(y) / SR:.1f}초"})


# ---------------- 화면 ----------------
st.session_state.setdefault("history", [])

st.markdown(
    "<style>[data-testid='stMainBlockContainer'], .block-container {animation: hu-fade-up .6s ease both;}"
    ".hu-top{display:flex;align-items:center;gap:12px;margin-bottom:6px}"
    ".hu-top .logo{width:44px;height:44px;border-radius:50%;display:flex;align-items:center;justify-content:center;"
    "font-size:22px;background:linear-gradient(135deg,#1d4ed8,#7c3aed)}"
    ".hu-top b{font-size:24px;color:#14213d} .hu-top small{display:block;color:#5b6474;font-size:14px}"
    # 결과 카드: 튀어나오며 등장, 화재는 깜빡임 / 확률 막대: 차오름
    ".hu-card{animation:hu-pop .5s cubic-bezier(.2,1.4,.4,1) both;box-shadow:0 14px 30px rgba(0,0,0,.15)}"
    ".hu-fire{animation:hu-pop .5s cubic-bezier(.2,1.4,.4,1) both, hu-blink 1s .5s ease-in-out 6}"
    "@keyframes hu-pop{from{opacity:0;transform:scale(.85)}to{opacity:1;transform:none}}"
    "@keyframes hu-blink{50%{filter:brightness(1.35)}}"
    ".hu-probs{margin-top:8px} .hu-probs b{display:block;margin-bottom:6px}"
    ".hu-row{display:grid;grid-template-columns:7.5em 1fr 3.6em;align-items:center;gap:8px;margin:7px 0;font-size:15px}"
    ".hu-row .n{white-space:nowrap} .hu-row .v{text-align:right;color:#5b6474;font-variant-numeric:tabular-nums}"
    ".hu-row .t{height:10px;border-radius:6px;background:#eef1f6;overflow:hidden}"
    ".hu-row .t i{display:block;height:100%;border-radius:6px;transform-origin:left;animation:hu-grow .8s ease both}"
    "@keyframes hu-grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}</style>",
    unsafe_allow_html=True)
top_l, top_r = st.columns([3, 1], vertical_alignment="center")
with top_l:
    badge = " · 게스트 체험 중" if USER["guest"] else ""
    st.markdown(f"<div class='hu-top'><div class='logo'>👂</div><div><b>HearU</b>"
                f"<small>안녕하세요, {USER['name']}님{badge}</small></div></div>", unsafe_allow_html=True)
with top_r:
    if st.button("로그아웃", key="logout_top", width="stretch"):
        logout()

st.markdown("소리를 녹음하거나 파일을 올리면 화재경보기·아기 울음·초인종·문 두드림을 구분해 **눈으로 보이게** 알려 드려요.")

tab_rec, tab_file = st.tabs(["🎙️ 녹음하기", "📁 파일 올리기"])
with tab_rec:
    rec = st.audio_input("마이크 버튼을 누르고 소리를 들려주세요 (1~3초면 충분해요)")
    if rec is not None:
        analyze(rec.getvalue(), "녹음")
with tab_file:
    up = st.file_uploader("소리 파일 (WAV, FLAC, OGG, MP3 · 최대 60초)", type=["wav", "flac", "ogg", "mp3"])
    if up is not None:
        st.audio(up)
        analyze(up.getvalue(), up.name)

if st.session_state.history:
    with st.expander(f"이번 접속 기록 ({len(st.session_state.history)})"):
        st.table(st.session_state.history)

with st.sidebar:
    st.header("이 데모에 대해")
    trained = [f"{SOUND[LABELS[int(c)]['name']][0]} {LABELS[int(c)]['ko']}" for c in get_model().classes_]
    st.markdown("**모델**: 소형 CNN (로그 멜 스펙트로그램 64×94, 약 7만 파라미터)  \n"
                f"**학습한 소리**: {', '.join(trained)}  \n"
                f"**판정 기준**: {CONFIRM:.0%} 이상 알림 · {WEAK:.0%}~{CONFIRM:.0%} 약한 알림 · 그 아래는 기타")
    st.markdown("**실제 시스템 구성**")
    st.code("ESP32 + INMP441 마이크\n  │ Wi-Fi UDP (16kHz 소리)\n  ▼\n노트북 AI (CNN, 약 10ms)\n"
            "  ├─▶ 장치 OLED 알림\n  └─▶ FastAPI ─▶ 스마트폰 앱", language=None)
    st.caption("이 웹 데모는 같은 모델을 클라우드에서 실행해요. 장치 실시간 연결과 폰 진동 알림은 "
               "실제 시스템에서만 동작해요. 녹음한 소리는 분석에만 쓰고 저장하지 않아요.")
    st.caption("'사람 호출'은 데이터를 모으는 중이라 아직 학습하지 않았어요.")
