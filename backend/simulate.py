"""장치·AI 없이 앱을 시험하는 가짜 감지기. 백엔드에 감지 이벤트와 연결 신호를 보낸다.

  python simulate.py                 # 8초마다 무작위 소리
  python simulate.py DOORBELL        # 초인종 한 번
  python simulate.py FIRE --conf 0.7 # 약한 알림(0.60~0.80)은 설정 임계값에 따라 무시될 수 있음
표준 라이브러리만 사용 (backend/.venv 없이 실행 가능).
"""
import argparse
import json
import random
import time
import urllib.request

LABELS = ["FIRE", "BABY_CRY", "DOORBELL", "KNOCK", "CALL"]


def post(base, path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body or {}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("label", nargs="?", choices=LABELS)
    ap.add_argument("--conf", type=float, default=None)
    ap.add_argument("--every", type=float, default=8.0)
    ap.add_argument("--url", default="http://localhost:8000")
    a = ap.parse_args()

    def one(label):
        conf = a.conf if a.conf is not None else round(random.uniform(0.82, 0.99), 2)
        post(a.url, "/api/heartbeat?device_id=sim-001")
        r = post(a.url, "/api/events", {"label": label, "confidence": conf, "device_id": "sim-001", "duration_ms": 1500})
        print(f"{label} {conf:.2f} ->", "기록됨 " + r["event"]["event_id"] if r["stored"] else "기록 안 함: " + r["reason"])

    if a.label:
        one(a.label)
        return
    print("Ctrl+C로 종료")
    try:
        while True:
            for _ in range(int(a.every)):
                post(a.url, "/api/heartbeat?device_id=sim-001")
                time.sleep(1)
            one(random.choice(LABELS))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
