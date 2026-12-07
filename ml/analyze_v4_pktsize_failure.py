"""Aşama 11 hazırlığı - (A) paket boyutu bağımlılığı, (B) FAILURE (özellikle yük altında) hata analizi.

Aynı gruplar (grup_cift_duyarli), aynı protokol (iç içe HPO -> P1; modal yapılandırma ile 5x5 tekrarlı grup CV -> P2 ve
Leave-One-Group-Out -> P3). HPO yalnızca dış katın eğitim grupları içinde. Veri seti değişmez.
Çıktı: ml/results/v4_models/pktsize_failure_analysis.json (+ csv). Çalıştırma: ml/.venv/bin/python ml/analyze_v4_pktsize_failure.py
"""
import json, sys, time
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import train_v4_models as T
from sklearn.metrics import confusion_matrix, balanced_accuracy_score, f1_score
from sklearn.model_selection import StratifiedGroupKFold, LeaveOneGroupOut

RES, CLASSES, SEED = T.RES, T.CLASSES, T.SEED
LINK_HEALTH = ["link_mismatch_sum_pps", "link_mismatch_max_pps", "link_mismatch_ratio_max", "isl_tx_only_ports", "isl_rx_pps_min",
               "isl_tx_pps_min", "link_unreceived_pkts_15s_sum", "link_unreceived_pkts_15s_max", "isl_rx_silent_ports_15s",
               "isl_rx_pkts_15s_min", "stalled_active_ports_15s", "n_links_dropped", "link_drop_max", "link_rise_max", "link_shift_l1"]


def summarize(y, oof, groups):
    pred = oof.argmax(1); cm = confusion_matrix(y, pred, labels=range(4))
    rec = {c: float(cm[i, i] / max(cm[i].sum(), 1)) for i, c in enumerate(CLASSES)}
    return {"balanced_accuracy": float(balanced_accuracy_score(y, pred)),
            "macro_f1": float(f1_score(y, pred, labels=range(4), average="macro", zero_division=0)),
            "recall": rec, "failure_recall": rec["FAILURE"], "load_to_cong": int(cm[1, 2]), "cong_to_load": int(cm[2, 1]),
            "load_cong_confusion_rate": float((cm[1, 2] + cm[2, 1]) / (cm[1].sum() + cm[2].sum())),
            "failure_to_load": int(cm[3, 1]), "confusion": cm.tolist()}


def pipeline(kind, cols, df, y, groups, name):
    X = df[cols]; t0 = time.time()
    outer = list(StratifiedGroupKFold(5, shuffle=True, random_state=SEED).split(X, y, groups))
    fn = lambda Xt, yt, gt, k: T.inner_select(kind, Xt, yt, gt, SEED + k)
    oof1, folds1, chosen, _, _ = T.run_cv(kind, X, y, groups, outer, fn, kind)
    cnt = {}
    for cfg, s in chosen:
        k = T.cfg_key(cfg); cnt.setdefault(k, [0, 0.0, cfg]); cnt[k][0] += 1; cnt[k][1] += s
    modal = sorted(cnt.values(), key=lambda v: (-v[0], -v[1]))[0][2]
    fixed = lambda Xt, yt, gt, k: (modal, 0.0)
    reps, fold_ba, fold_f1, fold_fr = [], [], [], []
    for s in range(5):
        sp = list(StratifiedGroupKFold(5, shuffle=True, random_state=SEED + s).split(X, y, groups))
        o, fl, _, _, _ = T.run_cv(kind, X, y, groups, sp, fixed, kind)
        reps.append(summarize(y, o, groups))
        fold_ba += [f["balanced_accuracy"] for f in fl]; fold_f1 += [f["macro_f1"] for f in fl]
        fold_fr += [f["recall"]["FAILURE"] for f in fl if "FAILURE" in f["classes_in_test"]]
    lo = list(LeaveOneGroupOut().split(X, y, groups))
    o3, _, _, _, _ = T.run_cv(kind, X, y, groups, lo, fixed, kind)
    np.save(RES / f"oof_{name}_P3.npy", o3)
    m = lambda k: float(np.mean([r[k] for r in reps]))
    out = {"model": kind, "n_features": len(cols), "modal_cfg": modal, "seconds": round(time.time() - t0),
           "P1_nested": summarize(y, oof1, groups),
           "P2_rep5x5": {"balanced_accuracy": m("balanced_accuracy"), "ba_std_seeds": float(np.std([r["balanced_accuracy"] for r in reps])),
                         "macro_f1": m("macro_f1"), "failure_recall": m("failure_recall"),
                         "recall": {c: float(np.mean([r["recall"][c] for r in reps])) for c in CLASSES},
                         "load_cong_confusion_rate": m("load_cong_confusion_rate"),
                         "fold_ba_mean": float(np.mean(fold_ba)), "fold_ba_std": float(np.std(fold_ba)), "fold_ba_min": float(np.min(fold_ba)),
                         "fold_f1_mean": float(np.mean(fold_f1)), "fold_f1_std": float(np.std(fold_f1)),
                         "fold_failure_recall_mean": float(np.mean(fold_fr)), "fold_ba_all": fold_ba, "fold_f1_all": fold_f1},
           "P3_logo": summarize(y, o3, groups)}
    print(name, round(out["P2_rep5x5"]["balanced_accuracy"], 3), round(out["P3_logo"]["balanced_accuracy"], 3),
          "FAIL", round(out["P3_logo"]["failure_recall"], 3), "LC", round(out["P3_logo"]["load_cong_confusion_rate"], 3), flush=True)
    return out


def failure_binary(df, y, groups, cols, tag):
    """FAILURE-vs-diğer (eşik 0,5 SABİT; ayar yok). Özellik grubu fizikten a priori tanımlı, test sonucuna göre seçilmedi."""
    X = df[cols]; yb = (y == 3).astype(int); o = np.zeros(len(y))
    cfg = dict(iterations=200, depth=4, lr=0.05, l2=10, cw="balanced")
    from catboost import CatBoostClassifier
    for tr, te in LeaveOneGroupOut().split(X, yb, groups):
        w = len(tr) / (2 * np.bincount(yb[tr], minlength=2).clip(1))
        m = CatBoostClassifier(iterations=200, depth=4, learning_rate=0.05, l2_leaf_reg=10, class_weights=list(w), random_seed=SEED, verbose=0,
                               thread_count=4, allow_writing_files=False)
        m.fit(X.iloc[tr], yb[tr]); o[te] = m.predict_proba(X.iloc[te])[:, 1]
    pred = o >= 0.5
    per = df.assign(p=o, hit=pred).query("label=='FAILURE'").groupby("group").agg(n=("hit", "size"), recall=("hit", "mean"), p_mean=("p", "mean"))
    fp = {c: int(pred[y == i].sum()) for i, c in enumerate(CLASSES) if c != "FAILURE"}
    return {"tag": tag, "n_features": len(cols), "failure_recall": float(pred[yb == 1].mean()), "false_alarms_by_class": fp,
            "false_alarm_rate_non_failure": float(pred[yb == 0].mean()), "loaded_failure_group_recall": float(per.loc["v4_fail_new_t2", "recall"]),
            "per_failure_group": per.round(3).reset_index().to_dict("records")}


def main():
    df = T.load(); fs = T.feature_sets(df); y = df.y.values; groups = df.group.values
    out = {"dataset_sha256": T.sha256(T.DATA)}
    configs = [("catboost", fs["all49"], "catboost_all49"), ("catboost", fs["no_pktsize"], "catboost_no_pktsize"),
               ("catboost", T.PKT, "catboost_only_pktsize"), ("xgboost", fs["no_pktsize"], "xgboost_no_pktsize"),
               ("xgboost", fs["all49"], "xgboost_all49")]
    out["pktsize"] = {name: pipeline(k, c, df, y, groups, name) for k, c, name in configs}
    # ---- B: FAILURE analizi ----
    fa = {}
    f = df[df.label == "FAILURE"].copy()
    f["loaded"] = f.sum_rx_mbps > 1.0
    fa["failure_windows_total"] = int(len(f)); fa["failure_windows_with_traffic_gt_1mbps"] = int(f.loaded.sum())
    fa["failure_groups_with_traffic"] = f[f.loaded].groupby("group").size().to_dict()
    cols = ["sum_rx_mbps", "mean_rx_pkt_bytes", "link_mismatch_ratio_max", "link_mismatch_max_pps", "isl_rx_silent_ports_15s",
            "link_unreceived_pkts_15s_max", "isl_rx_pps_min", "n_links_dropped"]
    tab = {"LOAD": df[df.label == "LOAD"], "FAILURE_idle": f[~f.loaded], "FAILURE_under_load(v4_fail_new_t2)": f[f.loaded]}
    rows = []
    for nm, g in tab.items():
        for c in cols:
            rows.append({"grup": nm, "ozellik": c, "n": len(g), "min": g[c].min(), "median": g[c].median(), "max": g[c].max()})
    pd.DataFrame(rows).round(3).to_csv(RES / "failure_vs_load_feature_ranges.csv", index=False)
    load = df[df.label == "LOAD"]
    sep = {}
    for c in cols[2:]:
        lo, hi = load[c].min(), load[c].max(); v = f[f.loaded][c]
        sep[c] = {"LOAD_range": [float(lo), float(hi)], "failure_under_load_values": v.round(3).tolist(),
                  "windows_outside_LOAD_range": int(((v < lo) | (v > hi)).sum()), "n": int(len(v))}
    fa["feature_separation_failure_under_load_vs_LOAD"] = sep
    fa["link_health_binary_logo"] = failure_binary(df, y, groups, [c for c in LINK_HEALTH], "yalniz_baglanti_sagligi_ozellikleri")
    fa["all49_binary_logo"] = failure_binary(df, y, groups, fs["all49"], "tum_ozellikler")
    fa["traffic_only_binary_logo"] = failure_binary(df, y, groups, [c for c in fs["all49"] if c not in LINK_HEALTH], "baglanti_sagligi_ozellikleri_cikarilmis")
    out["failure_analysis"] = fa
    json.dump(out, open(RES / "pktsize_failure_analysis.json", "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in fa.items() if k != "feature_separation_failure_under_load_vs_LOAD"}, indent=1, ensure_ascii=False)[:3500])


if __name__ == "__main__":
    main()
