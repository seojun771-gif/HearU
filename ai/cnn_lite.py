"""CNN 추론을 torch 없이 numpy만으로 한다 (Streamlit 배포용). 전처리 logmel()은 학습(cnn.py)도 여기서 가져다 쓴다.

가중치 파일: models/<이름>.npz  (python export_cnn_numpy.py 로 .pt에서 만든다)
BatchNorm은 내보낼 때 합성곱 가중치에 합쳐 두므로(fold) 여기서는 합성곱 + ReLU + 최대 풀링만 계산한다.
"""
import librosa
import numpy as np

from common import SR
from features import prepare

N_MELS = 64
N_FFT = 512
HOP = 256


def logmel(y: np.ndarray) -> np.ndarray:
    """파형 -> (64, 94) float32, 값 0~1."""
    y = prepare(y)
    S = librosa.feature.melspectrogram(y=y, sr=SR, n_fft=N_FFT, hop_length=HOP, n_mels=N_MELS, fmax=SR // 2)
    db = librosa.power_to_db(S, ref=np.max(S) if S.max() > 0 else 1.0, top_db=80)
    return (db / 80 + 1).astype(np.float32)


def _conv3x3(x: np.ndarray, w: np.ndarray, b: np.ndarray) -> np.ndarray:
    """x: (C, H, W), w: (O, C, 3, 3), padding 1 -> (O, H, W)."""
    c, h, wd = x.shape
    p = np.pad(x, ((0, 0), (1, 1), (1, 1)))
    cols = np.empty((c, 3, 3, h, wd), dtype=np.float32)
    for i in range(3):
        for j in range(3):
            cols[:, i, j] = p[:, i:i + h, j:j + wd]
    out = w.reshape(w.shape[0], -1) @ cols.reshape(-1, h * wd)
    return out.reshape(-1, h, wd) + b[:, None, None]


def _maxpool2(x: np.ndarray) -> np.ndarray:
    c, h, w = x.shape
    h2, w2 = h // 2, w // 2
    return x[:, :h2 * 2, :w2 * 2].reshape(c, h2, 2, w2, 2).max(axis=(2, 4))


class NumpyCNN:
    """cnn.CNNClassifier와 같은 사용법: predict_proba(specs), classes_."""

    def __init__(self, path):
        z = np.load(path)
        self.classes_ = z["classes"]
        n = int(z["n_conv"])
        self.convs = [(z[f"w{i}"], z[f"b{i}"]) for i in range(n)]
        self.head_w, self.head_b = z["head_w"], z["head_b"]

    def _forward(self, spec: np.ndarray) -> np.ndarray:
        h = spec[None].astype(np.float32)
        for k, (w, b) in enumerate(self.convs):
            h = np.maximum(_conv3x3(h, w, b), 0)
            if k % 2 == 1:                 # 블록마다 합성곱 2번 뒤 최대 풀링
                h = _maxpool2(h)
        f = np.concatenate([h.mean(axis=(1, 2)), h.max(axis=(1, 2))])
        return self.head_w @ f + self.head_b

    def predict_proba(self, specs: np.ndarray) -> np.ndarray:
        logits = np.stack([self._forward(s) for s in np.asarray(specs, dtype=np.float32)])
        e = np.exp(logits - logits.max(axis=1, keepdims=True))
        return e / e.sum(axis=1, keepdims=True)


def load(path) -> NumpyCNN:
    return NumpyCNN(path)
