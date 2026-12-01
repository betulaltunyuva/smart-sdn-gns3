"""Aşama 10.2/10.3 - grup bazlı çapraz doğrulama ile model karşılaştırma.

Çalıştır:  ml/.venv/bin/python ml/train_eval.py [--feature-set base|temporal]
Çıktılar:  ml/reports/<feature_set>/ (metrikler JSON/CSV/MD), ml/models/
"""
import argparse, json, sys, platform
from pathlib import Path
import numpy as np, pandas as pd, sklearn
from sklearn.base import clone
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, confusion_matrix,
                             f1_score, precision_recall_fscore_support)
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
sys.path.insert(0, str(Path(__file__).parent))
import common as c
from features import build_features


def models():
    log = lambda: FunctionTransformer(lambda a: np.sign(a) * np.log1p(np.abs(a)), validate=False)  # durumsuz; öğrenilecek parametre yok
    return {
        "Dummy(most_frequent)": DummyClassifier(strategy="most_frequent"),
        "LogisticRegression": make_pipeline(log(), StandardScaler(), LogisticRegression(
            class_weight="balanced", max_iter=2000, random_state=c.SEED)),
        "RandomForest": RandomForestClassifier(n_estimators=300, class_weight="balanced",
                                               min_samples_leaf=2, random_state=c.SEED, n_jobs=1),
        "ExtraTrees": ExtraTreesClassifier(n_estimators=300, class_weight="balanced",
                                           min_samples_leaf=2, random_state=c.SEED, n_jobs=1),
    }


def metrics(y, p):
    pr, rc, f1, sup = precision_recall_fscore_support(y, p, labels=c.CLASSES, zero_division=0)
    present = sorted(set(y))
    return {"accuracy": accuracy_score(y, p),
            "balanced_accuracy": balanced_accuracy_score(y, p),
            "macro_f1": f1_score(y, p, labels=c.CLASSES, average="macro", zero_division=0),
            "per_class": {k: {"precision": float(a), "recall": float(b), "f1": float(d), "support": int(s)}
                          for k, a, b, d, s in zip(c.CLASSES, pr, rc, f1, sup)},
            "confusion_matrix": confusion_matrix(y, p, labels=c.CLASSES).tolist()}


def run_cv(df, X, folds, name, model):
    pred = pd.Series(index=df.index, dtype=object); per_fold = []
    for k, (tr, te) in enumerate(folds):
        c.check_fold(df, tr, te, k)
        m = clone(model).fit(X.iloc[tr], df.loc[tr, c.TARGET])   # ön işleme yalnızca eğitimde öğrenilir
        pred.iloc[te] = m.predict(X.iloc[te])
        mt = metrics(df.loc[te, c.TARGET], pred.iloc[te]); mt["fold"] = k
        mt["test_groups"] = sorted(set(df.loc[te, c.GROUP])); per_fold.append(mt)
    return pred, per_fold


def summarize(per_fold):
    keys = ["accuracy", "balanced_accuracy", "macro_f1"]
    s = {k: {"mean": float(np.mean([f[k] for f in per_fold])), "std": float(np.std([f[k] for f in per_fold]))} for k in keys}
    s["failure_recall"] = {"mean": float(np.mean([f["per_class"]["FAILURE"]["recall"] for f in per_fold])),
                           "std": float(np.std([f["per_class"]["FAILURE"]["recall"] for f in per_fold]))}
    return s


def per_experiment(df, pred):
    rows = []
    for g, d in df.groupby(c.GROUP):
        rows.append({"experiment_id": g, "true_label": d[c.TARGET].iloc[0], "n": len(d),
                     "correct_rate": float((pred[d.index] == d[c.TARGET]).mean()),
                     "pred_counts": pred[d.index].value_counts().to_dict()})
    return rows


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--feature-set", default="base", choices=["base", "temporal"])
    a = ap.parse_args()
    df = c.load(); X, feats = build_features(df, a.feature_set)
    seed, folds = c.find_valid_folds(df)
    out = c.OUT / "reports" / a.feature_set; out.mkdir(parents=True, exist_ok=True)
    fold_info = [{"fold": k, "n_train": len(tr), "n_test": len(te),
                  "train_classes": df.loc[tr, c.TARGET].value_counts().to_dict(),
                  "test_classes": df.loc[te, c.TARGET].value_counts().to_dict(),
                  "test_groups": sorted(set(df.loc[te, c.GROUP])),
                  "group_overlap": sorted(set(df.loc[tr, c.GROUP]) & set(df.loc[te, c.GROUP]))}
                 for k, (tr, te) in enumerate(folds)]
    res = {"meta": {"feature_set": a.feature_set, "features": feats, "excluded": c.EXCLUDED,
                    "constant_dropped": c.CONSTANT_FEATURES, "fold_seed": seed, "model_seed": c.SEED,
                    "default_seed_42_valid": seed == c.SEED,
                    "versions": {"python": platform.python_version(), "sklearn": sklearn.__version__,
                                 "numpy": np.__version__, "pandas": pd.__version__},
                    "n_rows": len(df), "n_groups": int(df[c.GROUP].nunique())},
           "folds": fold_info, "models": {}}
    logo = list(LeaveOneGroupOut().split(df, df[c.TARGET], df[c.GROUP]))
    for name, mdl in models().items():
        pred, pf = run_cv(df, X, folds, name, mdl)
        pooled = metrics(df[c.TARGET], pred)
        lp = pd.Series(index=df.index, dtype=object)  # LOGO: yardımcı, deney başına 1 test
        for tr, te in logo:
            lp.iloc[te] = clone(mdl).fit(X.iloc[tr], df.loc[tr, c.TARGET]).predict(X.iloc[te])
        res["models"][name] = {"cv3_summary": summarize(pf), "cv3_per_fold": pf, "cv3_pooled": pooled,
                               "cv3_per_experiment": per_experiment(df, pred),
                               "logo_pooled": metrics(df[c.TARGET], lp),
                               "logo_per_experiment": per_experiment(df, lp)}
        print(f"{name:22s} BalAcc {res['models'][name]['cv3_summary']['balanced_accuracy']['mean']:.3f}"
              f"±{res['models'][name]['cv3_summary']['balanced_accuracy']['std']:.3f}  "
              f"MacroF1 {res['models'][name]['cv3_summary']['macro_f1']['mean']:.3f}  "
              f"FAILURE recall {res['models'][name]['cv3_summary']['failure_recall']['mean']:.3f}  "
              f"| LOGO BalAcc {res['models'][name]['logo_pooled']['balanced_accuracy']:.3f} "
              f"F-recall {res['models'][name]['logo_pooled']['per_class']['FAILURE']['recall']:.3f}")
    json.dump(res, open(out / "results.json", "w"), indent=1, default=str)
    write_md(res, out / "rapor.md")
    # özellik önemi (yalnızca bilgi): tüm veriyle RF
    rf = clone(models()["RandomForest"]).fit(X, df[c.TARGET])
    pd.Series(rf.feature_importances_, index=feats).sort_values(ascending=False).to_csv(out / "rf_feature_importance_full_data.csv", header=["importance"])
    # model kaydı: değerlendirme sonucu zayıfsa bile araştırma amaçlı; yeniden eğitim tüm veriyle
    import joblib; (c.OUT / "models").mkdir(exist_ok=True)
    joblib.dump({"model": rf, "features": feats, "classes": list(rf.classes_), "feature_set": a.feature_set,
                 "versions": res["meta"]["versions"], "seed": c.SEED,
                 "note": "Tüm 441 gözlemle yeniden eğitilmiş ARAŞTIRMA modeli; üretim kullanımı için değildir."},
                c.OUT / "models" / f"random_forest_{a.feature_set}.joblib")


def write_md(res, path):
    L = [f"# Aşama 10 - model değerlendirme ({res['meta']['feature_set']} özellikleri)", "",
         f"Özellikler: `{', '.join(res['meta']['features'])}`  ",
         f"Fold tohumu: {res['meta']['fold_seed']} (42 geçerli mi: {res['meta']['default_seed_42_valid']}); model tohumu {res['meta']['model_seed']}  ",
         f"Sürümler: {res['meta']['versions']}", "", "## 3 katlı StratifiedGroupKFold (ortalama ± std, katmanlar arası)", "",
         "| Model | Accuracy | Balanced Acc | Macro F1 | FAILURE recall |", "|:--|--:|--:|--:|--:|"]
    for n, m in res["models"].items():
        s = m["cv3_summary"]; f = lambda k: f"{s[k]['mean']:.3f} ± {s[k]['std']:.3f}"
        L.append(f"| {n} | {f('accuracy')} | {f('balanced_accuracy')} | {f('macro_f1')} | {f('failure_recall')} |")
    L += ["", "## Fold dağılımı", ""]
    for fo in res["folds"]:
        L.append(f"- fold {fo['fold']}: eğitim {fo['train_classes']}; test {fo['test_classes']}; test deneyleri {fo['test_groups']}; grup kesişimi {fo['group_overlap']}")
    for n, m in res["models"].items():
        for key, title in (("cv3_pooled", "3 katlı birleştirilmiş tahminler"), ("logo_pooled", "Leave-One-Group-Out (yardımcı)")):
            p = m[key]; L += ["", f"## {n} - {title}", "",
                f"Accuracy {p['accuracy']:.3f}, Balanced Acc {p['balanced_accuracy']:.3f}, Macro F1 {p['macro_f1']:.3f}", "",
                "| Sınıf | Precision | Recall | F1 | Destek |", "|:--|--:|--:|--:|--:|"]
            for k, v in p["per_class"].items():
                L.append(f"| {k} | {v['precision']:.3f} | {v['recall']:.3f} | {v['f1']:.3f} | {v['support']} |")
            L += ["", "Karışıklık matrisi (satır=gerçek, sütun=tahmin; " + ", ".join(c.CLASSES) + "):", "", "```"]
            L += [" ".join(f"{x:4d}" for x in r) for r in p["confusion_matrix"]] + ["```"]
        L += ["", f"### {n} - deney bazında (3 katlı) doğru oran", "", "| Deney | Gerçek | n | Doğru oran | Tahminler |", "|:--|:--|--:|--:|:--|"]
        for r in m["cv3_per_experiment"]:
            L.append(f"| {r['experiment_id']} | {r['true_label']} | {r['n']} | {r['correct_rate']:.2f} | {r['pred_counts']} |")
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
