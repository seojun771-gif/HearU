"""CNN 모델: 로그 멜 스펙트로그램(64 x 94) -> 작은 2D CNN. 학습(train_cnn.py)과 추론(infer.py)이 같이 쓴다.

MLP는 MFCC의 '평균·표준편차'만 보므로 소리가 시간에 따라 어떻게 반복되는지(딩-동, 삐-삐-삐) 정보를 잃는다.
CNN은 시간 x 주파수 그림을 그대로 보므로 반복 패턴·음 높이 변화를 직접 학습할 수 있다.

입력: features.prepare()와 같은 전처리 (1.5초 가장 큰 구간 + 최대값 1로 정규화)
     -> 멜 64개, n_fft 512, hop 256 -> dB(최대값 기준, -80~0) -> /80 + 1 (0~1)
"""
import librosa
import numpy as np
import torch
from torch import nn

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


def block(cin, cout):
    return nn.Sequential(nn.Conv2d(cin, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(),
                         nn.Conv2d(cout, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(),
                         nn.MaxPool2d(2))


class SmallCNN(nn.Module):
    """3단 합성곱(16-32-64) + 시간·주파수 평균/최대 풀링 + 완전연결. 파라미터 약 7만 개."""

    def __init__(self, n_classes: int, width: int = 16, dropout: float = 0.3):
        super().__init__()
        self.features = nn.Sequential(block(1, width), block(width, width * 2), block(width * 2, width * 4))
        self.head = nn.Sequential(nn.Dropout(dropout), nn.Linear(width * 4 * 2, n_classes))

    def forward(self, x):                      # x: (배치, 1, 64, 94)
        h = self.features(x)
        h = torch.cat([h.mean(dim=(2, 3)), h.amax(dim=(2, 3))], dim=1)
        return self.head(h)


def spec_augment(x: torch.Tensor, rng: np.random.Generator) -> torch.Tensor:
    """학습할 때만: 주파수 띠 1개(최대 8칸) + 시간 구간 1개(최대 12칸)를 가린다."""
    x = x.clone()
    for i in range(len(x)):
        f = rng.integers(0, 9)
        f0 = rng.integers(0, N_MELS - f + 1)
        x[i, :, f0:f0 + f, :] = 0
        t = rng.integers(0, 13)
        t0 = rng.integers(0, x.shape[-1] - t + 1)
        x[i, :, :, t0:t0 + t] = 0
    return x


class CNNClassifier:
    """sklearn처럼 predict_proba / classes_ 를 제공 -> infer.py가 MLP와 같은 방식으로 쓴다."""

    def __init__(self, state: dict):
        self.classes_ = np.array(state["classes"])
        self.net = SmallCNN(len(self.classes_), **state.get("arch", {}))
        self.net.load_state_dict(state["state_dict"])
        self.net.eval()

    def predict_proba(self, specs: np.ndarray) -> np.ndarray:
        with torch.no_grad():
            x = torch.from_numpy(np.asarray(specs, dtype=np.float32))[:, None]
            return torch.softmax(self.net(x), dim=1).numpy()


def load(path) -> CNNClassifier:
    return CNNClassifier(torch.load(path, map_location="cpu", weights_only=False))
