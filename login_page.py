"""웹 데모 로그인 화면 (애니메이션 포함). streamlit_app.py가 맨 먼저 호출한다.

계정은 st.secrets의 [auth.users.<아이디>] (name, salt, hash)에서 읽는다 -> make_login.py로 만든다.
계정이 없어도 '게스트로 체험하기'로 들어갈 수 있다. 로그인 상태는 브라우저 탭(세션)에만 유지된다.
"""
import hmac
import time

import streamlit as st

from make_login import hash_pw

MAX_FAIL = 5          # 연속 실패 허용 횟수
LOCK_SEC = 30         # 넘으면 잠깐 잠금

EAR_SVG = ('<svg viewBox="0 0 24 24" width="46" height="46" fill="none" stroke="#fff" stroke-width="2" '
           'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
           '<path d="M6 8.5a6.5 6.5 0 1 1 13 0c0 6-6 6-6 10a3.5 3.5 0 1 1-7 0"/>'
           '<path d="M15 8.5a2.5 2.5 0 0 0-5 0v1a2 2 0 1 1 0 4"/></svg>')

# 앱처럼 보이게: 좁은 화면 폭, 머리말·메뉴 숨김. 로그인 뒤 화면에도 쓴다.
BASE_CSS = """
<style>
[data-testid="stHeader"], [data-testid="stToolbar"], footer, #MainMenu {display:none !important;}
.block-container, [data-testid="stMainBlockContainer"] {max-width: 460px; padding-top: 2.2rem; padding-bottom: 3rem;}
/* 폰 폭에서도 가로 칸을 위아래로 쌓지 않는다 (앱 화면처럼) */
[data-testid="stHorizontalBlock"] {flex-wrap: nowrap !important; gap: .6rem;}
[data-testid="stColumn"] {min-width: 0 !important;}
@keyframes hu-fade-up {from {opacity:0; transform: translateY(18px);} to {opacity:1; transform:none;}}
@keyframes hu-fade {from {opacity:0;} to {opacity:1;}}
@media (prefers-reduced-motion: reduce) {*, *::before, *::after {animation: none !important; transition: none !important;}}
</style>
"""

LOGIN_CSS = """
<style>
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"] {display:none !important;}
.stApp {background: linear-gradient(135deg, #eef2ff, #f5f3ff, #ecfeff, #eef2ff); background-size: 300% 300%;
        animation: hu-bg 18s ease infinite;}
@keyframes hu-bg {0%,100% {background-position: 0% 50%;} 50% {background-position: 100% 50%;}}

/* 떠다니는 소리 아이콘 (배경) */
.hu-float {position: fixed; inset: 0; pointer-events: none; z-index: 0; overflow: hidden;}
.hu-float span {position: absolute; font-size: 30px; opacity: .16; animation: hu-drift 14s ease-in-out infinite;}
.hu-float span:nth-child(1) {left: 8%;  top: 18%; animation-delay: 0s;}
.hu-float span:nth-child(2) {right: 9%; top: 26%; animation-delay: -3s;}
.hu-float span:nth-child(3) {left: 12%; bottom: 16%; animation-delay: -6s;}
.hu-float span:nth-child(4) {right: 12%; bottom: 22%; animation-delay: -9s;}
@keyframes hu-drift {0%,100% {transform: translateY(0) rotate(0);} 50% {transform: translateY(-26px) rotate(8deg);}}

/* 로고: 귀 + 퍼져 나가는 소리 고리 */
.hu-hero {text-align: center; position: relative; z-index: 1; animation: hu-fade-up .7s ease both;}
.hu-logo {position: relative; width: 132px; height: 132px; margin: 6px auto 10px;}
.hu-core {position: absolute; inset: 30px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
          background: linear-gradient(135deg, #1d4ed8, #7c3aed); box-shadow: 0 12px 30px rgba(29,78,216,.35);
          animation: hu-beat 2.4s ease-in-out infinite;}
.hu-ring {position: absolute; inset: 30px; border-radius: 50%; border: 3px solid #6366f1; opacity: 0;
          animation: hu-ripple 2.4s cubic-bezier(.2,.6,.4,1) infinite;}
.hu-ring.r2 {animation-delay: .8s;} .hu-ring.r3 {animation-delay: 1.6s;}
@keyframes hu-ripple {0% {transform: scale(1); opacity: .7;} 100% {transform: scale(2.1); opacity: 0;}}
@keyframes hu-beat {0%,100% {transform: scale(1);} 12% {transform: scale(1.07);} 24% {transform: scale(1);}}
.hu-title {font-size: 42px; font-weight: 900; letter-spacing: -1px; margin: 0; color: #14213d;
           background: linear-gradient(90deg, #14213d, #1d4ed8, #7c3aed, #14213d); background-size: 300% 100%;
           -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent;
           animation: hu-shine 6s linear infinite;}
@keyframes hu-shine {to {background-position: 300% 0;}}
.hu-sub {color: #475569; font-size: 17px; margin: 4px 0 14px;}

/* 이퀄라이저 막대 */
.hu-eq {display: flex; gap: 5px; justify-content: center; align-items: flex-end; height: 26px; margin-bottom: 18px;}
.hu-eq i {width: 5px; border-radius: 3px; background: linear-gradient(#7c3aed, #1d4ed8); animation: hu-bar 1.1s ease-in-out infinite;}
.hu-eq i:nth-child(1) {animation-delay: -.9s;} .hu-eq i:nth-child(2) {animation-delay: -.3s;}
.hu-eq i:nth-child(3) {animation-delay: -.6s;} .hu-eq i:nth-child(4) {animation-delay: -.1s;}
.hu-eq i:nth-child(5) {animation-delay: -.75s;} .hu-eq i:nth-child(6) {animation-delay: -.45s;}
.hu-eq i:nth-child(7) {animation-delay: -.2s;}
@keyframes hu-bar {0%,100% {height: 6px;} 50% {height: 26px;}}

/* 로그인 카드 */
[data-testid="stForm"] {position: relative; z-index: 1; background: rgba(255,255,255,.82); backdrop-filter: blur(10px);
  border: 1px solid #e0e7ff !important; border-radius: 22px; padding: 22px 20px 18px;
  box-shadow: 0 18px 40px rgba(20,33,61,.10); animation: hu-fade-up .7s .15s ease both;}
[data-testid="stTextInput"] label p {font-size: 15px; font-weight: 700; color: #14213d;}
[data-testid="stTextInput"] div[data-baseweb="input"] {border-radius: 12px; transition: box-shadow .2s, transform .2s;}
[data-testid="stTextInput"] div[data-baseweb="input"]:focus-within {box-shadow: 0 0 0 4px rgba(99,102,241,.22); transform: translateY(-1px);}
[data-testid="stTextInput"] input {font-size: 17px; padding: 12px 14px;}

[data-testid="stFormSubmitButton"] button {width: 100%; height: 52px; border: 0; border-radius: 14px; font-size: 18px; font-weight: 800;
  color: #fff; background: linear-gradient(90deg, #1d4ed8, #7c3aed); position: relative; overflow: hidden;
  box-shadow: 0 10px 22px rgba(29,78,216,.30); transition: transform .15s, box-shadow .15s;}
[data-testid="stFormSubmitButton"] button::after {content: ""; position: absolute; top: 0; left: -60%; width: 40%; height: 100%;
  background: linear-gradient(100deg, transparent, rgba(255,255,255,.45), transparent); animation: hu-sweep 3.2s ease-in-out infinite;}
@keyframes hu-sweep {0%,60% {left: -60%;} 100% {left: 130%;}}
[data-testid="stFormSubmitButton"] button:hover {transform: translateY(-2px); box-shadow: 0 14px 28px rgba(29,78,216,.38); color: #fff;}
[data-testid="stFormSubmitButton"] button:active {transform: scale(.97);}

.hu-or {display: flex; align-items: center; gap: 10px; color: #94a3b8; font-size: 14px; margin: 16px 0 10px;
        position: relative; z-index: 1; animation: hu-fade .6s .35s both;}
.hu-or::before, .hu-or::after {content: ""; flex: 1; height: 1px; background: #cbd5e1;}
[data-testid="stButton"] button {width: 100%; height: 48px; border-radius: 14px; font-size: 16px; font-weight: 700;
  border: 2px solid #c7d2fe; background: rgba(255,255,255,.7); color: #1d4ed8; transition: transform .15s, background .15s;
  animation: hu-fade-up .6s .4s ease both;}
[data-testid="stButton"] button:hover {background: #eef2ff; transform: translateY(-1px); border-color: #818cf8; color: #1d4ed8;}
.hu-foot {text-align: center; color: #64748b; font-size: 13px; line-height: 1.6; margin-top: 14px; animation: hu-fade .6s .5s both;}

/* 오류: 흔들기 */
.hu-err {background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; border-radius: 12px; padding: 10px 14px;
         font-weight: 600; margin-bottom: 10px; position: relative; z-index: 1; animation: hu-shake .45s ease both;}
@keyframes hu-shake {0%,100% {transform: none;} 20% {transform: translateX(-9px);} 40% {transform: translateX(8px);}
                     60% {transform: translateX(-6px);} 80% {transform: translateX(4px);}}

/* 로그인 성공 화면 */
.hu-welcome {position: fixed; inset: 0; z-index: 9999; display: flex; flex-direction: column; align-items: center; justify-content: center;
             background: linear-gradient(135deg, #1d4ed8, #7c3aed); color: #fff; animation: hu-fade .35s ease both;}
.hu-check {width: 96px; height: 96px;}
.hu-check circle {stroke-dasharray: 290; stroke-dashoffset: 290; animation: hu-draw .6s .1s ease forwards;}
.hu-check path {stroke-dasharray: 60; stroke-dashoffset: 60; animation: hu-draw .35s .65s ease forwards;}
@keyframes hu-draw {to {stroke-dashoffset: 0;}}
.hu-welcome h2 {color: #fff; font-size: 28px; margin: 18px 0 4px; animation: hu-fade-up .5s .8s both;}
.hu-welcome p {opacity: .9; animation: hu-fade-up .5s .95s both;}
</style>
"""


def _html(s: str):
    """줄 앞 공백이 있으면 마크다운이 코드로 보므로 한 줄로 만들어 넣는다."""
    st.markdown("".join(line.strip() for line in s.splitlines()), unsafe_allow_html=True)


def _users() -> dict:
    try:
        return {k.lower(): dict(v) for k, v in st.secrets["auth"]["users"].items()}
    except Exception:          # secrets 파일·항목이 없음
        return {}


def _check(uid: str, pw: str):
    users = _users()
    u = users.get(uid.strip().lower())
    if u is None:
        hash_pw(pw, "00" * 16)  # 없는 아이디도 같은 시간이 걸리게
        return None
    if hmac.compare_digest(hash_pw(pw, u["salt"]), u["hash"]):
        return {"id": uid.strip().lower(), "name": u.get("name", uid), "guest": False}
    return None


def _welcome(name: str):
    _html(f"""
    <div class="hu-welcome" role="status">
      <svg class="hu-check" viewBox="0 0 100 100" fill="none" stroke="#fff" stroke-width="6" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="50" cy="50" r="45"/><path d="M30 52 L45 66 L71 38"/>
      </svg>
      <h2>환영해요, {name}님</h2>
      <p>소리 알림 화면으로 이동하고 있어요</p>
    </div>""")


def _enter(user: dict):
    st.session_state.user = user
    st.session_state.fails = 0
    _welcome(user["name"])
    time.sleep(1.6)
    st.rerun()


def require_login() -> dict:
    """로그인돼 있으면 사용자 정보를 돌려주고, 아니면 로그인 화면을 그리고 여기서 멈춘다."""
    _html(BASE_CSS)
    if st.session_state.get("user"):
        return st.session_state.user

    st.session_state.setdefault("fails", 0)
    st.session_state.setdefault("lock_until", 0.0)
    _html(LOGIN_CSS)
    _html('<div class="hu-float" aria-hidden="true"><span>🔔</span><span>🔥</span><span>🚪</span><span>👶</span></div>')
    _html(f"""
    <div class="hu-hero">
      <div class="hu-logo"><span class="hu-ring"></span><span class="hu-ring r2"></span><span class="hu-ring r3"></span>
        <div class="hu-core">{EAR_SVG}</div></div>
      <h1 class="hu-title">HearU</h1>
      <p class="hu-sub">들리지 않는 소리를, 눈으로 알려 드려요</p>
      <div class="hu-eq" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>
    </div>""")

    msg = st.empty()
    with st.form("login", clear_on_submit=False):
        uid = st.text_input("아이디", placeholder="아이디를 입력하세요", autocomplete="username")
        pw = st.text_input("비밀번호", type="password", placeholder="비밀번호를 입력하세요",
                           autocomplete="current-password")
        submitted = st.form_submit_button("로그인", type="primary", width="stretch")
    _html('<div class="hu-or">또는</div>')
    guest = st.button("게스트로 체험하기", key="guest", width="stretch")
    _html('<div class="hu-foot">계정은 팀 관리자가 만들어 드려요. 비밀번호를 잊었다면 관리자에게 문의해 주세요.<br>'
          '녹음한 소리는 분석에만 쓰고 저장하지 않아요.</div>')

    def error(text):
        msg.markdown(f'<div class="hu-err" role="alert">{text}</div>', unsafe_allow_html=True)

    if guest:
        _enter({"id": "guest", "name": "게스트", "guest": True})
    if submitted:
        left = st.session_state.lock_until - time.time()
        if left > 0:
            error(f"로그인을 여러 번 실패했어요. {left:.0f}초 뒤에 다시 시도해 주세요.")
        elif not uid.strip() or not pw:
            error("아이디와 비밀번호를 모두 입력해 주세요.")
        elif not _users():
            error("아직 등록된 계정이 없어요. 아래 '게스트로 체험하기'를 눌러 주세요.")
        else:
            user = _check(uid, pw)
            if user:
                _enter(user)
            st.session_state.fails += 1
            if st.session_state.fails >= MAX_FAIL:
                st.session_state.fails = 0
                st.session_state.lock_until = time.time() + LOCK_SEC
                error(f"{MAX_FAIL}번 틀렸어요. {LOCK_SEC}초 뒤에 다시 시도해 주세요.")
            else:
                error(f"아이디 또는 비밀번호가 맞지 않아요. (남은 기회 {MAX_FAIL - st.session_state.fails}번)")
    st.stop()


def logout():
    for k in ("user", "history"):
        st.session_state.pop(k, None)
    st.rerun()
