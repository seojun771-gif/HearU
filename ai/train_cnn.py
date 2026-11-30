"""로그 멜 스펙트로그램 + 작은 CNN 학습·평가. MLP(train_features.py)와 같은 데이터·같은 평가 방식으로 비교한다.

실행 예:
  python train_cnn.py --name cnn_esp32                       # ai/data 전체 (MLP의 esp32와 비교)
  python train_cnn.py --exclude esp32_20261117 --name cnn_esp32_1122 --test-on data_phone
  python train_cnn.py --name cnn_esp32 --compare esp32        # 학습 후 MLP 결과와 비교표 -> docs/CNN_VS_MLP.md

평가는 train_features.py와 같다 (A 파일 단위, B 녹음 묶음 단위 5겹 교차검증, 증강은 학습 폴드에만).
증강: 파형 증강 3개(볼륨·시간 이동·잡음, MLP와 동일) + 학습 중 SpecAugment(주파수 띠·시간 구간 가리기).
결과: models/<이름>.pt, results/<이름>.md·json (compare_models.py와 같은 형식)
"""
import argparse
import json
import time
import warnings
from datetime import datetime
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import precision_recall_fscore_support
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold
from torch import nn

import train
from cnn import N_MELS, SmallCNN, logmel, spec_augment
from common import LABELS, ROOT, load_wav
from train_features import (CONDITIONS, FOLDS, N_AUG, SEED, _eval_md, device_of, load_files, rel, session_of,
                            summarize)

warnings.filterwarnings("ignore")
EPOCHS = 40
BATCH = 32
LR = 2e-3
WEIGHT_DECAY = 1e-3
ARCH = {"width": 16, "dropout": 0.3}
torch.set_num_threads(max(1, (torch.get_num_threads() or 4)))


def specs_for(paths, n_aug):
    """파일마다 [원본, 증강1..N] 스펙트로그램."""
    return [[logmel(y)] + [logmel(train.augment(y)) for _ in range(n_aug)] for y in map(load_wav, paths)]


def fit(X, y, classes, seed=SEED, epochs=EPOCHS):
    """X: (N, 64, T), y: class_id. 클래스 수가 적은 쪽에 가중치(균형)를 준다."""
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    idx = {c: i for i, c in enumerate(classes)}
    yi = torch.tensor([idx[c] for c in y])
    Xt = torch.from_numpy(np.asarray(X, dtype=np.float32))[:, None]
    counts = np.bincount(yi.numpy(), minlength=len(classes)).astype(np.float32)
    weight = torch.tensor(counts.sum() / (len(classes) * np.maximum(counts, 1)))
    net = SmallCNN(len(classes), **ARCH)
    opt = torch.optim.AdamW(net.parameters(), lr=LR, weight_decay=WEIGHT_DECAY)
    steps = epochs * int(np.ceil(len(Xt) / BATCH))
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=LR, total_steps=steps)
    loss_fn = nn.CrossEntropyLoss(weight=weight, label_smoothing=0.05)
    net.train()
    for _ in range(epochs):
        perm = torch.from_numpy(rng.permutation(len(Xt)))
        for b in range(0, len(Xt), BATCH):
            j = perm[b:b + BATCH]
            if len(j) < 2:                      # BatchNorm은 배치 1개로 학습 불가
                continue
            opt.zero_grad()
            loss_fn(net(spec_augment(Xt[j], rng)), yi[j]).backward()
            opt.step()
            sched.step()
    net.eval()
    return net


def predict(net, X, classes):
    with torch.no_grad():
        p = torch.softmax(net(torch.from_numpy(np.asarray(X, dtype=np.float32))[:, None]), 1).numpy()
    return np.array(classes)[p.argmax(1)]


def cross_validate(specs, labels, classes, groups=None):
    if groups is None:
        splits = StratifiedKFold(FOLDS, shuffle=True, random_state=0).split(labels, labels)
    else:
        splits = StratifiedGroupKFold(FOLDS, shuffle=True, random_state=0).split(labels, labels, groups)
    pred = np.zeros_like(labels)
    for k, (tr, te) in enumerate(splits, 1):
        t = time.time()
        X = [s for i in tr for s in specs[i]]
        net = fit(X, np.repeat(labels[tr], N_AUG + 1), classes)
        pred[te] = predict(net, [specs[i][0] for i in te], classes)
        print(f"   폴드 {k}/{FOLDS}: 시험 {len(te)}개 정확도 {(pred[te] == labels[te]).mean():.2f} ({time.time() - t:.0f}초)")
    return pred


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", nargs="+", default=["data"])
    ap.add_argument("--exclude", nargs="*", default=[])
    ap.add_argument("--test-on", nargs="*", default=[])
    ap.add_argument("--test-match", default=None)
    ap.add_argument("--name", default="cnn_esp32")
    ap.add_argument("--compare", metavar="MLP_NAME", help="같은 데이터로 학습한 MLP 결과 이름 (예: esp32) -> docs/CNN_VS_MLP.md")
    ap.add_argument("--skip-file-cv", action="store_true", help="A(파일 단위) 평가를 건너뜀 (시간 절약)")
    args = ap.parse_args()
    data_dirs = [(ROOT / d).resolve() for d in args.data]

    train.rng = np.random.default_rng(SEED)
    paths, labels = load_files(data_dirs, args.exclude)
    classes = sorted(set(labels.tolist()))
    names = [LABELS[i]["name"] for i in classes]
    counts = {n: int((labels == i).sum()) for n, i in zip(names, classes)}
    devices = {}
    for q, l in zip(paths, labels):
        devices.setdefault(device_of(Path(q).name), {}).setdefault(LABELS[l]["name"], 0)
        devices[device_of(Path(q).name)][LABELS[l]["name"]] += 1
    groups = np.array([session_of(q) for q in paths])
    print("데이터:", counts, "\n녹음 묶음 수:", len(set(groups)))

    t = time.time()
    specs = specs_for(paths, N_AUG)
    print(f"스펙트로그램 {len(specs)}개 x {N_AUG + 1} ({time.time() - t:.0f}초), 크기 {specs[0][0].shape}")

    eval_a = None
    if not args.skip_file_cv:
        print("[A] 파일 단위 교차검증")
        eval_a = summarize(paths, labels, cross_validate(specs, labels, classes), classes, data_dirs)
        print(f"[A] acc={eval_a['accuracy']:.3f} macroF1={eval_a['macro_f1']:.3f}")
    print("[B] 녹음 묶음 단위 교차검증")
    eval_b = summarize(paths, labels, cross_validate(specs, labels, classes, groups), classes, data_dirs)
    print(f"[B] acc={eval_b['accuracy']:.3f} macroF1={eval_b['macro_f1']:.3f}")

    print("최종 모델: 전체 데이터로 학습")
    net = fit([s for fl in specs for s in fl], np.repeat(labels, N_AUG + 1), classes)
    (ROOT / "models").mkdir(exist_ok=True)
    model_path = ROOT / "models" / f"{args.name}.pt"
    torch.save({"state_dict": net.state_dict(), "classes": classes, "arch": ARCH, "n_mels": N_MELS,
                "data": [rel(d) for d in data_dirs], "exclude": args.exclude, "counts": counts}, model_path)

    # 추론 시간 (1.5초 소리 1개: 스펙트로그램 + CNN)
    y = load_wav(paths[0])
    times = []
    for _ in range(20):
        t0 = time.perf_counter()
        predict(net, [logmel(y)], classes)
        times.append((time.perf_counter() - t0) * 1000)
    infer_ms = float(np.median(times))

    cross = None
    if args.test_on:
        test_dirs = [(ROOT / d).resolve() for d in args.test_on]
        train_devs = set(devices) - {"esc50", "기타"}
        tp, tl = load_files(test_dirs, [])
        want = (lambda n: args.test_match in n) if args.test_match else \
               (lambda n: device_of(n) not in train_devs | {"esc50", "기타"})
        keep = np.array([want(Path(q).name) for q in tp])
        tp, tl = tp[keep], tl[keep]
        if len(tp):
            tpred = predict(net, [s[0] for s in specs_for(tp, 0)], classes)
            cross = summarize(tp, tl, tpred, classes, test_dirs)
            cross["per_class"] = {k: v for k, v in cross["per_class"].items() if v["n"] > 0}
            cross.update({"data": [rel(d) for d in test_dirs], "n": int(len(tl)),
                          "devices": sorted({device_of(Path(q).name) for q in tp})})
            print(f"[교차 시험] {cross['devices']} {len(tl)}개 acc={cross['accuracy']:.3f}")

    n_params = sum(p.numel() for p in net.parameters())
    result = {"name": args.name, "model_type": "CNN", "date": datetime.now().isoformat(timespec="seconds"),
              "data": [rel(d) for d in data_dirs], "exclude": args.exclude, "counts": counts,
              "devices": devices, "total": int(len(labels)), "sessions": int(len(set(groups))),
              "input": f"로그 멜 스펙트로그램 {specs[0][0].shape[0]}x{specs[0][0].shape[1]}",
              "params": int(n_params), "infer_ms": infer_ms, "epochs": EPOCHS, "n_aug": N_AUG, "folds": FOLDS,
              "ablation": {}, "eval_file": eval_a, "eval_session": eval_b, "cross_test": cross,
              "model_path": rel(model_path)}
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    (out / f"{args.name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / f"{args.name}.md").write_text(report_md(result, names), encoding="utf-8")
    print(f"모델: {rel(model_path)} (파라미터 {n_params:,}개, 추론 {infer_ms:.0f}ms)\n결과: {rel(out / (args.name + '.md'))}")
    if args.compare:
        write_comparison(args.compare, result)


def report_md(r, names):
    L = [f"# 학습 결과: {r['name']} (CNN)", "", f"- 날짜: {r['date']}",
         f"- 데이터: {', '.join('`' + d + '`' for d in r['data'])} (총 {r['total']}개, 녹음 묶음 {r['sessions']}개)"
         + (f", 제외: {r['exclude']}" if r["exclude"] else ""),
         f"- 입력: {r['input']} (n_fft 512, hop 256, 1.5초), 학습 파일당 증강 {r['n_aug']}개 + SpecAugment",
         f"- 모델: 합성곱 3단(16-32-64) + 평균·최대 풀링, 파라미터 {r['params']:,}개, {r['epochs']} epoch",
         f"- 추론 시간: {r['infer_ms']:.0f}ms (CPU, 스펙트로그램 포함)",
         f"- 모델 파일: `{r['model_path']}` (git 제외)", "",
         "## 데이터 수", "", "| 장치 | " + " | ".join(names) + " |", "|" + "---|" * (1 + len(names))]
    for d, c in r["devices"].items():
        L.append(f"| {d} | " + " | ".join(str(c.get(n, 0)) for n in names) + " |")
    L.append("| **합계** | " + " | ".join(f"**{r['counts'][n]}**" for n in names) + " |")
    L += ["", "## 평가", ""]
    if r["eval_file"]:
        L += _eval_md(f"A. 파일 단위 {r['folds']}겹 교차검증", r["eval_file"], names)
    L += _eval_md(f"B. 녹음 묶음 단위 {r['folds']}겹 교차검증 (주 지표)", r["eval_session"], names)
    if r["cross_test"]:
        c = r["cross_test"]
        L += _eval_md(f"C. 다른 장치 녹음으로 시험 ({', '.join(c['devices'])} {c['n']}개)", c, names)
    return "\n".join(L)


def write_comparison(mlp_name, cnn):
    """같은 데이터의 MLP 결과와 나란히 -> docs/CNN_VS_MLP.md"""
    p = ROOT / "results" / f"{mlp_name}.json"
    if not p.exists():
        print(f"비교할 MLP 결과가 없습니다: results/{mlp_name}.json")
        return
    mlp = json.loads(p.read_text(encoding="utf-8"))
    ko = {"UNKNOWN": "기타", "FIRE": "화재", "BABY_CRY": "아기 울음", "DOORBELL": "초인종", "KNOCK": "노크"}

    def f(x):
        return "—" if x is None else f"{x:.2f}"

    def g(r, *k):
        for key in k:
            r = r.get(key) if isinstance(r, dict) else None
        return r

    rows = [("B. 정확도", ("eval_session", "accuracy")), ("B. Macro F1", ("eval_session", "macro_f1")),
            ("A. 정확도 (참고)", ("eval_file", "accuracy")), ("A. Macro F1 (참고)", ("eval_file", "macro_f1"))]
    L = [f"# CNN vs MLP ({mlp_name} 데이터)", "",
         f"같은 데이터(`{', '.join(cnn['data'])}`, 총 {cnn['total']}개)와 같은 평가(5겹, 증강은 학습 폴드에만)로 비교.",
         "주 지표는 B(녹음 묶음 단위: 처음 보는 녹음 환경).", "",
         "| 항목 | MLP (MFCC+주파수·크기 변화 136차원) | CNN (로그 멜 64x94) |", "|---|---|---|"]
    L += [f"| {t} | {f(g(mlp, *k))} | {f(g(cnn, *k))} |" for t, k in rows]
    for n in cnn["counts"]:
        L.append(f"| B. {ko.get(n, n)} 재현율 | {f(g(mlp, 'eval_session', 'per_class', n, 'recall'))} | "
                 f"{f(g(cnn, 'eval_session', 'per_class', n, 'recall'))} |")
    for c, ck in CONDITIONS.items():
        for n in ("FIRE", "DOORBELL"):
            a, b = g(mlp, "eval_session", "by_condition", c, n, "recall"), g(cnn, "eval_session", "by_condition", c, n, "recall")
            if a is not None or b is not None:
                L.append(f"| B. {ko[n]} 재현율 ({ck}) | {f(a)} | {f(b)} |")
    if mlp.get("cross_test") or cnn.get("cross_test"):
        L.append(f"| C. 다른 마이크 정확도 | {f(g(mlp, 'cross_test', 'accuracy'))} | {f(g(cnn, 'cross_test', 'accuracy'))} |")
    L.append(f"| 파라미터 수 | 약 {136 * 128 + 128 * 64 + 64 * 5:,} | {cnn['params']:,} |")
    L.append(f"| 추론 시간 | 수 ms | {cnn['infer_ms']:.0f}ms |")
    L += ["", f"상세: [ai/results/{mlp_name}.md](../ai/results/{mlp_name}.md), "
          f"[ai/results/{cnn['name']}.md](../ai/results/{cnn['name']}.md)", ""]
    out = ROOT.parent / "docs" / "CNN_VS_MLP.md"
    out.write_text("\n".join(L), encoding="utf-8")
    print("비교표:", out.relative_to(ROOT.parent).as_posix())


if __name__ == "__main__":
    main()
