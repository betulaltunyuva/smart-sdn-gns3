"""Aşama 10.5 - ajan için son model: ext_temporal + RandomForest, UNKNOWN eşiği çalışması.

Eşik YALNIZCA Leave-One-Group-Out dışı (OOF) olasılıklarla seçilir (deney bazlı), tüm veriyle eğitilen
son model ise eşik seçiminde kullanılmaz. Çıktı: ml/models/anomaly_rf_ext_temporal.joblib,
ml/reports/anomaly_agent/threshold_study.{json,md}
"""
import json, sys, hashlib, platform
from pathlib import Path
import numpy as np, pandas as pd, sklearn, joblib
from sklearn.base import clone
from sklearn.metrics import balanced_accuracy_score, accuracy_score, f1_score
from sklearn.model_selection import LeaveOneGroupOut
sys.path.insert(0, str(Path(__file__).parent))
import common as c
from features_ext import load_ext, build_ext
from train_eval_ext import mk

FEATURE_SET, SEED = "ext_temporal", 42
THRESHOLDS = [0.0, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]


def main():
    df = load_ext(); X, feats = build_ext(df, FEATURE_SET); y = df[c.TARGET]
    oof = np.zeros((len(df), 4)); classes = None
    for tr, te in LeaveOneGroupOut().split(X, y, df[c.GROUP]):
        m = clone(mk("RandomForest", SEED)).fit(X.iloc[tr], y.iloc[tr])
        P = m.predict_proba(X.iloc[te]); classes = list(m.classes_)
        full = np.zeros((len(te), 4)); 
        for j, k in enumerate(m.classes_): full[:, c.CLASSES.index(k)] = P[:, j]   # eğitimde sınıf eksikse 0
        oof[te] = full
    pred = np.array(c.CLASSES)[oof.argmax(1)]; conf = oof.max(1)
    rows = []
    for t in THRESHOLDS:
        acc_mask = conf >= t
        fin = np.where(acc_mask, pred, "UNKNOWN")
        sel = acc_mask.sum()
        rows.append({"threshold": t, "coverage": float(acc_mask.mean()),
                     "accepted_accuracy": float(accuracy_score(y[acc_mask], pred[acc_mask])),
                     "accepted_balanced_accuracy": float(balanced_accuracy_score(y[acc_mask], pred[acc_mask])),
                     "accepted_macro_f1": float(f1_score(y[acc_mask], pred[acc_mask], labels=c.CLASSES, average="macro", zero_division=0)),
                     "failure_recall_unknown_as_miss": float(((fin == "FAILURE") & (y == "FAILURE")).sum() / (y == "FAILURE").sum()),
                     "failure_unknown_share": float(((fin == "UNKNOWN") & (y == "FAILURE")).sum() / (y == "FAILURE").sum()),
                     "unknown_by_true_class": {k: float(((fin == "UNKNOWN") & (y == k)).sum() / (y == k).sum()) for k in c.CLASSES}})
    # seçim: kapsama >= 0.70 koşuluyla kabul edilen Balanced Accuracy en yüksek eşik
    ok = [r for r in rows if r["coverage"] >= 0.70]
    chosen = max(ok, key=lambda r: r["accepted_balanced_accuracy"])["threshold"]
    out = c.OUT / "reports" / "anomaly_agent"; out.mkdir(parents=True, exist_ok=True)
    json.dump({"feature_set": FEATURE_SET, "selection_rule": "coverage>=0.70 koşuluyla accepted balanced accuracy maksimum",
               "chosen_threshold": chosen, "rows": rows}, open(out / "threshold_study.json", "w"), indent=1)
    L = ["# UNKNOWN eşiği çalışması (LOGO OOF olasılıkları, ext_temporal RF)", "", f"Seçim kuralı: kapsama ≥ 0,70 koşuluyla kabul edilen Balanced Accuracy en yüksek → **eşik {chosen}**", "",
         "| Eşik | Kapsama | Kabul edilen Acc | Kabul edilen Bal.Acc | Kabul edilen Macro F1 | FAILURE recall (UNKNOWN=kaçırma) | FAILURE UNKNOWN payı |", "|--:|--:|--:|--:|--:|--:|--:|"]
    L += [f"| {r['threshold']} | {r['coverage']:.3f} | {r['accepted_accuracy']:.3f} | {r['accepted_balanced_accuracy']:.3f} | {r['accepted_macro_f1']:.3f} | {r['failure_recall_unknown_as_miss']:.3f} | {r['failure_unknown_share']:.3f} |" for r in rows]
    (out / "threshold_study.md").write_text("\n".join(L) + "\n"); print("\n".join(L))
    final = mk("RandomForest", SEED).fit(X, y)
    (c.OUT / "models").mkdir(exist_ok=True)
    joblib.dump({"model": final, "features": feats, "classes": list(final.classes_), "feature_set": FEATURE_SET,
                 "unknown_threshold": chosen, "seed": SEED, "n_train": len(df), "n_experiments": int(df[c.GROUP].nunique()),
                 "train_csv_sha256": hashlib.sha256(open(c.DATA, "rb").read()).hexdigest(),
                 "versions": {"python": platform.python_version(), "sklearn": sklearn.__version__, "numpy": np.__version__, "pandas": pd.__version__},
                 "note": "Araştırma modeli; yalnızca gözlem/tahmin. Aktif yol dışı FAILURE'ı ve farklı trafik üreticilerini genelleme iddiası yok."},
                c.OUT / "models" / "anomaly_rf_ext_temporal.joblib")


if __name__ == "__main__":
    main()
