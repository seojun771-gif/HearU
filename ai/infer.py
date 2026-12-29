"""추론 + 신뢰도 판정 + UART 메시지 생성.

파일 분류:   python infer.py sample.wav
마이크 실시간: python infer.py --mic
모델 선택:    python infer.py --model esp32 sample.wav   (기본: models/cnn_esp32.pt, 없으면 models/esp32.joblib)
"""
import sys
import time

import joblib
import numpy as np

from common import (CONFIRM, LABELS, MODEL_PATH, N_SAMPLES, ROOT, SR, UNKNOWN_ID, WEAK, extract,
                    load_wav)

# 기본 모델 (있는 것 중 앞쪽): CNN(.pt, torch 필요) -> CNN(.npz, git에 포함·torch 불필요)
#                            -> MLP 136차원(train_features.py) -> 예전 model.joblib
DEFAULT_MODELS = [ROOT / "models" / "cnn_esp32.pt", ROOT / "models" / "cnn_esp32.npz",
                  ROOT / "models" / "esp32.joblib", MODEL_PATH]
_model = None
_extract = extract


def load_model(name_or_path=None):
    """모델 선택. 이름(esp32, esp32_1122, phone, cnn_esp32…) 또는 파일 경로. 생략하면 DEFAULT_MODEL."""
    global _model, _extract
    if name_or_path is None:
        path = next((p for p in DEFAULT_MODELS if p.exists()), MODEL_PATH)
    else:
        from pathlib import Path
        cands = [ROOT / "models" / f"{name_or_path}{ext}" for ext in (".joblib", ".pt", ".npz")]
        path = next((p for p in cands if p.exists()), Path(name_or_path))
    if path.suffix == ".pt":                      # train_cnn.py 형식: 로그 멜 스펙트로그램 + CNN
        import cnn
        _model, _extract = cnn.load(path), cnn.logmel
        print(f"모델: {path.name} (CNN)")
        return _model
    if path.suffix == ".npz":                     # export_cnn_numpy.py 형식: 같은 CNN을 numpy로 (torch 없이)
        import cnn_lite
        _model, _extract = cnn_lite.load(path), cnn_lite.logmel
        print(f"모델: {path.name} (CNN, numpy)")
        return _model
    obj = joblib.load(path)
    if isinstance(obj, dict):                     # train_features.py 형식: {"model": ..., "feature_names": ...}
        from features import extract_features
        _model, _extract = obj["model"], extract_features
    else:                                         # train.py 형식: Pipeline
        _model, _extract = obj, extract
    print(f"모델: {path.name}")
    return _model


def _get_model():
    if _model is None:
        load_model()
    return _model


def classify(y: np.ndarray) -> dict:
    model = _get_model()
    proba = model.predict_proba(_extract(y)[None])[0]
    classes = model.classes_
    cid = int(classes[int(np.argmax(proba))])
    conf = float(np.max(proba))

    if conf >= CONFIRM:
        level = "CONFIRMED"
    elif conf >= WEAK:
        level = "WEAK"
    else:
        level, cid = "UNKNOWN", UNKNOWN_ID   # 신뢰도 낮으면 기타 처리

    label = LABELS[cid]
    return {"class_id": cid, "label": label["name"], "ko": label["ko"],
            "confidence": conf, "level": level, "priority": label["priority"]}


def to_uart(r: dict) -> str:
    """RESULT,class_id,label,confidence(0~100),priority\\n"""
    return f"RESULT,{r['class_id']},{r['label']},{round(r['confidence'] * 100)},{r['priority']}\n"


def run_mic(rms_gate=0.01, on_result=None):
    """1.5초 창을 0.5초 간격으로 슬라이딩. 같은 클래스는 쿨다운 동안 재알림 안 함.

    on_result(r): 알림 대상 결과가 나올 때마다 호출되는 함수 (serial_bridge.py가 UART 전송에 사용).
    """
    import sounddevice as sd
    from common import _cfg
    cooldown = _cfg["cooldown_sec"]
    buf = np.zeros(N_SAMPLES, dtype=np.float32)
    last = {}
    hop = SR // 2
    with sd.InputStream(samplerate=SR, channels=1, dtype="float32") as stream:
        print("듣는 중... (Ctrl+C 종료)")
        while True:
            chunk, _ = stream.read(hop)
            buf = np.concatenate([buf[hop:], chunk[:, 0]])
            if np.sqrt(np.mean(buf ** 2)) < rms_gate:   # 무음 구간은 건너뜀
                continue
            t0 = time.perf_counter()
            r = classify(buf)
            ms = (time.perf_counter() - t0) * 1000
            if r["level"] == "UNKNOWN" or time.time() - last.get(r["label"], 0) < cooldown:
                continue
            last[r["label"]] = time.time()
            print(f"[{r['level']}] {r['ko']} {r['confidence']:.2f} ({ms:.0f}ms) -> {to_uart(r).strip()}")
            if on_result:
                on_result(r)


if __name__ == "__main__":
    if "--model" in sys.argv:                     # python infer.py --model esp32_1122 x.wav
        i = sys.argv.index("--model")
        load_model(sys.argv[i + 1])
        del sys.argv[i:i + 2]
    if len(sys.argv) > 1 and sys.argv[1] == "--mic":
        # python infer.py --mic --api http://localhost:8000  -> 감지 결과를 앱 백엔드로도 보냄
        link = None
        if "--api" in sys.argv:
            from app_link import AppLink
            link = AppLink(sys.argv[sys.argv.index("--api") + 1])
        run_mic(on_result=link.send if link else None)
    elif len(sys.argv) > 1:
        r = classify(load_wav(sys.argv[1]))
        print(r)
        print(to_uart(r), end="")
    else:
        print(__doc__)
