"""CNN(.pt)을 numpy 가중치(.npz)로 내보낸다 -> torch 없이 cnn_lite.py로 추론 (Streamlit 배포용).

실행:  python export_cnn_numpy.py                 # models/cnn_esp32.pt -> models/cnn_esp32.npz
       python export_cnn_numpy.py --name cnn_xxx
내보낸 뒤 torch 모델과 출력이 같은지 학습 데이터 몇 개로 비교해 출력한다.
"""
import argparse

import numpy as np
import torch

from common import ROOT


def export(pt_path, npz_path):
    state = torch.load(pt_path, map_location="cpu", weights_only=False)
    sd = {k: v.numpy() for k, v in state["state_dict"].items()}
    out, n = {"classes": np.array(state["classes"])}, 0
    for blk in range(3):
        for conv, bn in ((0, 1), (3, 4)):
            w = sd[f"features.{blk}.{conv}.weight"]
            g, beta = sd[f"features.{blk}.{bn}.weight"], sd[f"features.{blk}.{bn}.bias"]
            mean, var = sd[f"features.{blk}.{bn}.running_mean"], sd[f"features.{blk}.{bn}.running_var"]
            scale = g / np.sqrt(var + 1e-5)                      # BatchNorm을 합성곱에 합침
            out[f"w{n}"] = (w * scale[:, None, None, None]).astype(np.float32)
            out[f"b{n}"] = (beta - mean * scale).astype(np.float32)
            n += 1
    out["n_conv"] = np.array(n)
    out["head_w"], out["head_b"] = sd["head.1.weight"], sd["head.1.bias"]
    np.savez_compressed(npz_path, **out)
    print(f"저장: {npz_path}")


def check(pt_path, npz_path, k=20):
    import cnn
    import cnn_lite
    from common import DATA_DIR, load_wav
    wavs = sorted(DATA_DIR.glob("*/*.wav"))[::max(1, len(list(DATA_DIR.glob('*/*.wav'))) // k)][:k]
    if not wavs:
        print("비교할 wav가 없어 검사를 건너뜀")
        return
    specs = np.stack([cnn_lite.logmel(load_wav(p)) for p in wavs])
    a = cnn.load(pt_path).predict_proba(specs)
    b = cnn_lite.load(npz_path).predict_proba(specs)
    same = (a.argmax(1) == b.argmax(1)).mean()
    print(f"검사 {len(wavs)}개: 결과 일치 {same:.0%}, 확률 최대 차이 {np.abs(a - b).max():.2e}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="cnn_esp32")
    a = ap.parse_args()
    pt, npz = ROOT / "models" / f"{a.name}.pt", ROOT / "models" / f"{a.name}.npz"
    export(pt, npz)
    check(pt, npz)
