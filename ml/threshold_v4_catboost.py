"""UNKNOWN eşiği (CatBoost v4, SHADOW): yalnızca Leave-One-Group-Out OOF olasılıklarıyla (eğitimde görülmeyen gruplar).
Kural (RF çalışmasıyla aynı): kapsama >= 0,70 koşuluyla kabul edilen Balanced Accuracy en yüksek eşik.
Çıktı: ml/models/catboost_v4.shadow.json (eşik; model dosyalarına dokunmaz), ml/results/v4_models/threshold_study_catboost.json
"""
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parent))
import train_v4_models as T
from sklearn.metrics import balanced_accuracy_score, f1_score

df = T.load(); y = df.y.values
oof = np.load(T.RES / "oof_catboost_all49_P3.npy"); pred = oof.argmax(1); conf = oof.max(1)
rows = []
for t in (0.0, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
    m = conf >= t
    rows.append({"threshold": t, "coverage": float(m.mean()), "accepted_ba": float(balanced_accuracy_score(y[m], pred[m])),
                 "accepted_macro_f1": float(f1_score(y[m], pred[m], labels=range(4), average="macro", zero_division=0)),
                 "failure_recall_unknown_as_miss": float(((pred == 3) & m & (y == 3)).sum() / (y == 3).sum()),
                 "unknown_share_by_class": {c: float(((~m) & (y == i)).sum() / (y == i).sum()) for i, c in enumerate(T.CLASSES)}})
ok = [r for r in rows if r["coverage"] >= 0.70]
best = max(ok, key=lambda r: (r["accepted_ba"], -r["threshold"]))
json.dump({"rule": "coverage>=0.70, max accepted BA (LOGO OOF)", "chosen": best["threshold"], "rows": rows},
          open(T.RES / "threshold_study_catboost.json", "w"), indent=1)
json.dump({"unknown_threshold": best["threshold"], "source": "ml/threshold_v4_catboost.py (LOGO OOF, kural: kapsama>=0.70 maks. kabul edilen BA)",
           "dataset_sha256": T.sha256(T.DATA), "note": "Gerçek ağda doğrulanmadı; yalnızca SHADOW."},
          open(T.MODELS / "catboost_v4.shadow.json", "w"), indent=1, ensure_ascii=False)
for r in rows: print(r["threshold"], round(r["coverage"], 3), round(r["accepted_ba"], 3), round(r["failure_recall_unknown_as_miss"], 3))
print("seçilen", best["threshold"])
