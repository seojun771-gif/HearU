"""AI 감지 결과를 HearU 백엔드(앱)로 보낸다. 분류를 멈추지 않도록 백그라운드 스레드에서 전송한다.

  link = AppLink("http://localhost:8000")
  link.send(result_dict)       # infer.classify() 결과
백엔드가 꺼져 있어도 AI는 계속 동작한다 (전송 실패만 표시).
"""
import json
import queue
import threading
import time
import urllib.request

HEARTBEAT_SEC = 5


class AppLink:
    def __init__(self, base_url: str, device_id: str = "hearu-001"):
        self.base = base_url.rstrip("/")
        self.device_id = device_id
        self.q = queue.Queue(maxsize=100)
        self.failed = False
        threading.Thread(target=self._sender, daemon=True).start()
        threading.Thread(target=self._heartbeat, daemon=True).start()

    def _post(self, path, body=None):
        req = urllib.request.Request(self.base + path, data=json.dumps(body or {}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.loads(r.read() or b"{}")

    def _ok(self):
        if self.failed:
            print(f"[앱 연결] 다시 연결됨: {self.base}")
        self.failed = False

    def _fail(self, e):
        if not self.failed:
            print(f"[앱 연결] 백엔드에 보낼 수 없음 ({e}). AI는 계속 동작합니다.")
        self.failed = True

    def _sender(self):
        while True:
            body = self.q.get()
            try:
                r = self._post("/api/events", body)
                self._ok()
                if not r.get("stored"):
                    print(f"[앱 연결] 기록 안 함: {r.get('reason')}")
            except Exception as e:
                self._fail(e)

    def _heartbeat(self):
        while True:
            try:
                self._post(f"/api/heartbeat?device_id={self.device_id}")
                self._ok()
            except Exception as e:
                self._fail(e)
            time.sleep(HEARTBEAT_SEC)

    def send(self, r: dict, duration_ms: int = 1500):
        try:
            self.q.put_nowait({"label": r["label"], "confidence": round(float(r["confidence"]), 3),
                               "device_id": self.device_id, "duration_ms": duration_ms})
        except queue.Full:
            pass
