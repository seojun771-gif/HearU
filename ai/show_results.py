"""저장된 평가 결과(results/<이름>.json)를 터미널에 보기 좋게 출력한다 (보고서 캡처용).

  python show_results.py esp32_1122          # 모델 1 (ESP32 마이크)
  python show_results.py phone               # 모델 2 (폰 마이크)
  python show_results.py esp32_1122 phone    # 둘 다
"""
import json
import sys

from common import ROOT

sys.stdout.reconfigure(encoding="utf-8")
TITLE = {"esp32_1122": "Model 1: ESP32 mic", "phone": "Model 2: Phone mic", "esp32": "ESP32 (all data)"}


def table(e, title):
    print(f"\n[{title}]  accuracy = {e['accuracy']:.2f}   macro F1 = {e['macro_f1']:.2f}\n")
    print(f"{'class':>10s} {'precision':>10s} {'recall':>8s} {'f1-score':>9s} {'support':>8s}")
    for n, v in e["per_class"].items():
        print(f"{n:>10s} {v['precision']:10.2f} {v['recall']:8.2f} {v['f1']:9.2f} {v['n']:8d}")
    labs = e["confusion"]["labels"]
    short = [l[:8] for l in labs]
    print("\nconfusion matrix (row = true, col = predicted)")
    print(" " * 11 + "".join(f"{s:>9s}" for s in short))
    for s, row in zip(short, e["confusion"]["matrix"]):
        if sum(row):
            print(f"{s:>10s} " + "".join(f"{x:9d}" for x in row))


def show(name):
    r = json.loads((ROOT / "results" / f"{name}.json").read_text(encoding="utf-8"))
    print("=" * 62)
    print(f" HearU sound classifier - {TITLE.get(name, name)}")
    print(f" features: MFCC 120 + frequency change 10 + loudness change 6 = {r['feature_dims']}")
    print(f" model: MLP (128, 64)   evaluation: {r['folds']}-fold cross validation")
    print(f" data: {r['total']} files  " + ", ".join(f"{k} {v}" for k, v in r["counts"].items()))
    print("=" * 62)
    table(r["eval_session"], "Evaluation (session-level 5-fold CV)")
    if r.get("cross_test"):
        c = r["cross_test"]
        table(c, f"Cross-device test: {', '.join(c['devices'])} recordings ({c['n']} files, not used in training)")
    print()


if __name__ == "__main__":
    for n in sys.argv[1:] or ["esp32_1122", "phone"]:
        show(n)
