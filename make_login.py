"""웹 데모(streamlit_app.py) 로그인 계정 만들기. 비밀번호는 저장하지 않고 해시(PBKDF2)만 출력한다.

실행:  python make_login.py            # 아이디·이름·비밀번호를 물어봄
출력된 내용을 붙여 넣는다:
  - 내 PC:            .streamlit/secrets.toml  (git에 올리지 않음)
  - Streamlit Cloud:  앱 화면 오른쪽 아래 Manage app -> Settings -> Secrets
"""
import getpass
import hashlib
import re
import secrets

ITERATIONS = 200_000


def hash_pw(password: str, salt_hex: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), ITERATIONS).hex()


def main():
    uid = input("아이디 (영문 소문자·숫자, 예: seojun): ").strip().lower()
    if not re.fullmatch(r"[a-z0-9_]{3,20}", uid):
        raise SystemExit("아이디는 영문 소문자·숫자·밑줄 3~20자")
    name = input("화면에 보일 이름 (예: 서준): ").strip() or uid
    pw = getpass.getpass("비밀번호 (8자 이상, 화면에 안 보임): ")
    if len(pw) < 8 or pw != getpass.getpass("비밀번호 확인: "):
        raise SystemExit("비밀번호가 8자 미만이거나 확인과 달라요")
    salt = secrets.token_hex(16)
    print("\n# ---- 아래를 secrets.toml / Streamlit Secrets에 붙여 넣기 ----")
    print(f'[auth.users.{uid}]\nname = "{name}"\nsalt = "{salt}"\nhash = "{hash_pw(pw, salt)}"')


if __name__ == "__main__":
    main()
