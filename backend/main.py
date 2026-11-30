"""HearU 백엔드 (FastAPI): AI 감지 이벤트를 받아 기록하고, 앱(PWA)에 실시간으로 전달한다.

실행 (hearu/backend 폴더에서):
  .venv\\Scripts\\python.exe main.py            -> http://<PC IP>:8000  (같은 Wi-Fi의 폰에서 접속)
API 문서: http://localhost:8000/docs

흐름: AI(net_input.py / infer.py --mic, --api 옵션) --POST /api/events--> 백엔드 --WebSocket /ws/events--> 앱
"""
import asyncio
import io
import json
import socket
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import database as db

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "shared" / "labels.json").read_text(encoding="utf-8"))
LABELS = {l["name"]: l for l in CFG["labels"]}
BY_ID = {l["id"]: l for l in CFG["labels"]}
CONFIRM, WEAK = CFG["thresholds"]["confirm"], CFG["thresholds"]["weak"]
COOLDOWN = CFG["cooldown_sec"]
KST = timezone(timedelta(hours=9))
PORT = 8000
AI_TIMEOUT_SEC = 15                         # 이 시간 동안 AI 신호가 없으면 '연결 끊김'

DEFAULT_SETTINGS = {
    "enabled_labels": ["FIRE", "BABY_CRY", "DOORBELL", "KNOCK", "CALL"],
    "confidence_threshold": CONFIRM,        # 이 값 이상만 알림 (0.60~0.95)
    "night_mode": False,                    # 앱: 화면 깜빡임 대신 어두운 화면 + 진동, 위험 소리만 소리 알림
    "vibrate": True,
}

@asynccontextmanager
async def lifespan(_app):
    task = asyncio.create_task(status_watch())
    yield
    task.cancel()


app = FastAPI(title="HearU API", version="0.1.0", lifespan=lifespan)
db.init()
state = {"last_ai_seen": None, "last_device_id": None, "last_by_label": {}}
clients: set = set()


def now():
    return datetime.now(KST)


# ---------- 스키마 ----------
class EventIn(BaseModel):
    """AI가 보내는 감지 결과. label 또는 class_id 중 하나."""
    label: Optional[str] = None
    class_id: Optional[int] = None
    confidence: float = Field(ge=0, le=1)
    device_id: str = "hearu-001"
    duration_ms: Optional[int] = None
    detected_at: Optional[str] = None


class TestIn(BaseModel):
    label: str = "DOORBELL"


class FeedbackIn(BaseModel):
    is_correct: bool
    correct_label: Optional[str] = None


class SettingsIn(BaseModel):
    enabled_labels: Optional[list[str]] = None
    confidence_threshold: Optional[float] = Field(default=None, ge=WEAK, le=0.99)
    night_mode: Optional[bool] = None
    vibrate: Optional[bool] = None


# ---------- 공통 ----------
def lan_ips() -> list:
    ips = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))        # 경로만 조회, 실제 전송 없음
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        ips.update(a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith("127."))


def new_event_id(t: datetime) -> str:
    prefix = "evt_" + t.strftime("%Y%m%d_%H%M%S") + "_"
    return f"{prefix}{db.count_today_prefix(prefix) + 1:03d}"


async def broadcast(msg: dict):
    dead = []
    for ws in clients:
        try:
            await ws.send_json(msg)
        except Exception:
            dead.append(ws)
    for ws in dead:
        clients.discard(ws)


def make_event(label: str, conf: float, device_id: str, duration_ms=None, detected_at=None, is_test=False):
    t = datetime.fromisoformat(detected_at) if detected_at else now()
    info = LABELS[label]
    return {"event_id": new_event_id(t), "class_id": info["id"], "label": label, "ko": info["ko"],
            "confidence": round(conf, 3), "level": "CONFIRMED" if conf >= CONFIRM else "WEAK",
            "detected_at": t.isoformat(timespec="seconds"), "duration_ms": duration_ms,
            "device_id": device_id, "priority": info["priority"], "acknowledged": False, "is_test": is_test}


# ---------- REST ----------
@app.post("/api/events", status_code=201)
async def receive_event(e: EventIn):
    """AI 감지 결과 수신 -> 설정·임계값·쿨다운 적용 -> 기록 + 앱에 실시간 전송."""
    label = e.label or (BY_ID[e.class_id]["name"] if e.class_id in BY_ID else None)
    if label not in LABELS:
        raise HTTPException(400, f"알 수 없는 라벨: {e.label or e.class_id}")
    state["last_ai_seen"], state["last_device_id"] = now(), e.device_id
    await announce_status()
    s = db.load_settings(DEFAULT_SETTINGS)
    if label == "UNKNOWN":
        return {"stored": False, "reason": "UNKNOWN은 알림 대상이 아님"}
    if label not in s["enabled_labels"]:
        return {"stored": False, "reason": f"{label} 알림이 꺼져 있음"}
    if e.confidence < s["confidence_threshold"]:
        return {"stored": False, "reason": f"신뢰도 {e.confidence:.2f} < 임계값 {s['confidence_threshold']:.2f}"}
    last = state["last_by_label"].get(label)
    if last and (now() - last).total_seconds() < COOLDOWN:
        return {"stored": False, "reason": f"같은 소리 {COOLDOWN}초 쿨다운"}
    state["last_by_label"][label] = now()
    ev = make_event(label, e.confidence, e.device_id, e.duration_ms, e.detected_at)
    db.insert_event(ev)
    await broadcast({"type": "event", "event": ev})
    return {"stored": True, "event": ev}


@app.post("/api/heartbeat")
async def heartbeat(device_id: str = "hearu-001"):
    """AI 프로그램이 주기적으로 호출 -> 앱의 '연결됨' 표시."""
    state["last_ai_seen"], state["last_device_id"] = now(), device_id
    await announce_status()
    return {"ok": True}


async def announce_status():
    """AI 연결 상태가 바뀌었을 때만 앱에 한 번 알린다."""
    st = status()
    if st["ai_connected"] != state.get("announced"):
        state["announced"] = st["ai_connected"]
        await broadcast({"type": "status", "status": st})


@app.get("/api/status")
def status():
    seen = state["last_ai_seen"]
    connected = seen is not None and (now() - seen).total_seconds() <= AI_TIMEOUT_SEC
    last = db.list_events(limit=1)
    return {"server": "ok", "ai_connected": connected, "device_id": state["last_device_id"],
            "ai_last_seen": seen.isoformat(timespec="seconds") if seen else None,
            "last_event": last[0] if last else None, "app_clients": len(clients),
            "urls": [f"http://{ip}:{PORT}" for ip in lan_ips()]}


@app.get("/api/events")
def get_events(label: Optional[str] = None, date: Optional[str] = Query(None, description="YYYY-MM-DD"),
               limit: int = Query(50, ge=1, le=500)):
    return db.list_events(label, date, limit)


@app.post("/api/events/{event_id}/ack")
async def acknowledge(event_id: str):
    if not db.update_event(event_id, acknowledged=1):
        raise HTTPException(404, "기록 없음")
    await broadcast({"type": "ack", "event_id": event_id})
    return db.get_event(event_id)


@app.post("/api/events/{event_id}/feedback")
def feedback(event_id: str, f: FeedbackIn):
    ev = db.get_event(event_id)
    if not ev:
        raise HTTPException(404, "기록 없음")
    if not f.is_correct and f.correct_label not in LABELS:
        raise HTTPException(400, "correct_label이 필요합니다")
    db.update_event(event_id, feedback_label=ev["label"] if f.is_correct else f.correct_label)
    return db.get_event(event_id)


@app.get("/api/settings")
def get_settings():
    return db.load_settings(DEFAULT_SETTINGS)


@app.put("/api/settings")
async def put_settings(s: SettingsIn):
    cur = db.load_settings(DEFAULT_SETTINGS)
    upd = s.model_dump(exclude_none=True)
    bad = [l for l in upd.get("enabled_labels", []) if l not in LABELS]
    if bad:
        raise HTTPException(400, f"알 수 없는 라벨: {bad}")
    cur.update(upd)
    db.save_settings(cur)
    await broadcast({"type": "settings", "settings": cur})
    return cur


@app.post("/api/test-alert", status_code=201)
async def test_alert(t: TestIn):
    """설정 화면의 '테스트 알림'. 기록에는 테스트로 표시된다."""
    if t.label not in LABELS:
        raise HTTPException(400, "알 수 없는 라벨")
    ev = make_event(t.label, 0.99, "test", 1500, is_test=True)
    db.insert_event(ev)
    await broadcast({"type": "event", "event": ev})
    return ev


@app.get("/api/labels")
def labels():
    return CFG


@app.get("/api/qr")
def qr(url: Optional[str] = None):
    """같은 Wi-Fi의 폰이 접속할 주소 QR 코드 (SVG, 이미지 라이브러리 불필요)."""
    import qrcode
    import qrcode.image.svg
    target = url or (f"http://{lan_ips()[0]}:{PORT}" if lan_ips() else f"http://localhost:{PORT}")
    buf = io.BytesIO()
    qrcode.make(target, image_factory=qrcode.image.svg.SvgPathFillImage, box_size=10, border=2).save(buf)
    return Response(buf.getvalue(), media_type="image/svg+xml")


# ---------- WebSocket ----------
@app.websocket("/ws/events")
async def ws_events(ws: WebSocket):
    await ws.accept()
    clients.add(ws)
    await ws.send_json({"type": "hello", "status": status(), "settings": db.load_settings(DEFAULT_SETTINGS)})
    try:
        while True:
            await ws.receive_text()           # 앱의 ping. 내용은 쓰지 않음
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(ws)


async def status_watch():
    """AI 신호가 끊기면(AI_TIMEOUT_SEC) 앱에 알림."""
    while True:
        await announce_status()
        await asyncio.sleep(3)


# ---------- 앱(PWA) 정적 파일 ----------
APP_DIR = ROOT / "app"


@app.get("/sw.js")
def sw():                                    # 서비스 워커는 루트 범위에서 제공
    return FileResponse(APP_DIR / "sw.js", media_type="text/javascript")


app.mount("/", StaticFiles(directory=APP_DIR, html=True), name="app")


if __name__ == "__main__":
    import uvicorn
    print("HearU 백엔드 시작")
    print(f"  이 PC:  http://localhost:{PORT}")
    for u in [f"http://{ip}:{PORT}" for ip in lan_ips()]:
        print(f"  폰(같은 Wi-Fi): {u}   (처음 실행 시 Windows 방화벽 '허용' 필요)")
    print(f"  API 문서: http://localhost:{PORT}/docs\n")
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")
