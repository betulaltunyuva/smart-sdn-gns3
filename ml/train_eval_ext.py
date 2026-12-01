"""Aşama 10.4 - yeni özelliklerle yeniden değerlendirme (aynı fold'lar, aynı yöntem).
Çalıştır: ml/.venv/bin/python ml/train_eval_ext.py  -> ml/reports/ext/ (results.json, rapor.md)"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.base import clone
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from sklearn.model_selection import LeaveOneGroupOut
sys.path.insert(0, str(Path(__file__).parent))
import common as c
import train_eval as te
from features_ext import load_ext, build_ext

SETS = ["base", "temporal", "ext", "ext_temporal", "ext_confounded"]
SEEDS = [42, 43, 44, 45, 46]


def mk(name, seed):
    cls = RandomForestClassifier if name == "RandomForest" else ExtraTreesClassifier
    return cls(n_estimators=300, class_weight="balanced", min_samples_leaf=2, random_state=seed, n_jobs=1)


def main():
    df = load_ext(); seed, folds = c.find_valid_folds(df)
    logo = list(LeaveOneGroupOut().split(df, df[c.TARGET], df[c.GROUP]))
    res = {"fold_seed": seed, "model_seeds": SEEDS, "sets": {}}
    for fs in SETS:
        X, feats = build_ext(df, fs); res["sets"][fs] = {"features": feats, "models": {}}
        for name in ("RandomForest", "ExtraTrees"):
            runs = []
            for ms in SEEDS:
                pred, pf = te.run_cv(df, X, folds, name, mk(name, ms)); s = te.summarize(pf)
                pooled = te.metrics(df[c.TARGET], pred)
                lp = pd.Series(index=df.index, dtype=object)
                for tr, t_ in logo: lp.iloc[t_] = clone(mk(name, ms)).fit(X.iloc[tr], df.loc[tr, c.TARGET]).predict(X.iloc[t_])
                lg = te.metrics(df[c.TARGET], lp)
                cm = np.array(pooled["confusion_matrix"])  # satır=gerçek, sütun=tahmin (NORMAL,LOAD,CONG,FAIL)
                runs.append({"seed": ms, "cv3": s, "pooled_cv3": pooled, "logo": lg,
                             "load_to_cong": int(cm[1][2]), "cong_to_load": int(cm[2][1]),
                             "per_experiment": te.per_experiment(df, pred)})
            agg = lambda f: (float(np.mean([f(r) for r in runs])), float(np.std([f(r) for r in runs])))
            res["sets"][fs]["models"][name] = {"runs": runs,
                "bal_acc": agg(lambda r: r["cv3"]["balanced_accuracy"]["mean"]), "macro_f1": agg(lambda r: r["cv3"]["macro_f1"]["mean"]),
                "failure_recall": agg(lambda r: r["cv3"]["failure_recall"]["mean"]),
                "fold_std_bal_acc": agg(lambda r: r["cv3"]["balanced_accuracy"]["std"]),
                "logo_bal_acc": agg(lambda r: r["logo"]["balanced_accuracy"]), "logo_macro_f1": agg(lambda r: r["logo"]["macro_f1"]),
                "logo_failure_recall": agg(lambda r: r["logo"]["per_class"]["FAILURE"]["recall"]),
                "load_to_cong": agg(lambda r: r["load_to_cong"]), "cong_to_load": agg(lambda r: r["cong_to_load"]),
                "failure_precision": agg(lambda r: r["pooled_cv3"]["per_class"]["FAILURE"]["precision"])}
            m = res["sets"][fs]["models"][name]
            print(f"{fs:15s} {name:12s} BA {m['bal_acc'][0]:.3f}±{m['bal_acc'][1]:.3f} F1 {m['macro_f1'][0]:.3f} FR {m['failure_recall'][0]:.3f} "
                  f"FP {m['failure_precision'][0]:.3f} | LOGO BA {m['logo_bal_acc'][0]:.3f} F1 {m['logo_macro_f1'][0]:.3f} FR {m['logo_failure_recall'][0]:.3f} "
                  f"| L→C {m['load_to_cong'][0]:.0f} C→L {m['cong_to_load'][0]:.0f}")
    out = c.OUT / "reports" / "ext"; out.mkdir(parents=True, exist_ok=True)
    json.dump(res, open(out / "results.json", "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
