"""Aşama 10 - v4 (batch4) ileri model karşılaştırması: CatBoost, XGBoost, RandomForest (aynı protokol).

Yalnızca ÇEVRİMDIŞI; veri setini DEĞİŞTİRMEZ, gözlem çoğaltmaz/dengelemez. Sınıf ağırlığı yalnızca eğitim katında
uygulanır; test katının sınıf dağılımı gerçek kalır. Tüm ön işleme/özellik seçimi/HPO yalnızca eğitim katında yapılır.

Gruplama: datasets/stage10_v4_batch4_grup_haritasi.csv -> grup_cift_duyarli (LOAD-CONG çiftleri tek grup).
Protokoller:
  P1  iç içe (nested) 5-kat StratifiedGroupKFold (seed 42); HPO yalnızca dış katın eğitim grupları içinde (3-kat iç CV)
  P2  tekrarlı 5-kat StratifiedGroupKFold (5 tohum), P1'de en sık seçilen yapılandırma sabit (kararlılık)
  P3  Leave-One-Group-Out (37 grup), aynı sabit yapılandırma (havuzlanmış tahminler)
Çıktı: ml/results/v4_models/*.json|csv ; ml/models/{catboost_v4.cbm,xgboost_v4.json}+meta
Çalıştırma: ml/.venv/bin/python ml/train_v4_models.py
"""
import hashlib, itertools, json, platform, random, sys, time
from pathlib import Path
import numpy as np, pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (balanced_accuracy_score, f1_score, precision_recall_fscore_support, confusion_matrix,
                             accuracy_score)
from sklearn.model_selection import StratifiedGroupKFold, LeaveOneGroupOut

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "datasets" / "stage10_ag_duzeyi_v4_batch4_ozellikli_aday.csv"
GMAP = ROOT / "datasets" / "stage10_v4_batch4_grup_haritasi.csv"
RES = ROOT / "ml" / "results" / "v4_models"
MODELS = ROOT / "ml" / "models"
CLASSES = ["NORMAL", "LOAD", "CONGESTION", "FAILURE"]
CI = {c: i for i, c in enumerate(CLASSES)}
SEED = 42
NJOB = 4

EXCLUDED = ["experiment_id", "window_start_utc", "label", "group"]        # kimlik/zaman/hedef: ASLA özellik değil
CONSTANT = ["port_count", "switch_count"]                                 # tüm satırlarda sabit (59/4)
BASE8 = ["active_port_count", "sum_rx_mbps", "sum_tx_mbps", "max_rx_mbps", "max_tx_mbps", "max_port_throughput_mbps",
         "link_down_port_count", "admin_down_port_count"]
HIST_NAN = ["sum_pps_ratio_ref", "rx_mbps_ratio_ref", "rx_mbps_cv6", "link_shift_l1", "link_drop_max", "link_rise_max",
            "n_links_dropped", "stalled_active_ports_15s", "isl_rx_silent_ports_15s", "link_unreceived_pkts_15s_sum",
            "link_unreceived_pkts_15s_max", "isl_rx_pkts_15s_min"]       # geçmiş penceresi gerektirir; sınıfa göre NaN oranı farklı
PKT = ["mean_rx_pkt_bytes", "mean_tx_pkt_bytes", "isl_mean_pkt_bytes", "nonisl_mean_pkt_bytes"]
CATEGORY = {   # sunum/analiz için özellik kategorileri
    "Paket boyutu": PKT,
    "İki-uç tutarsızlığı": ["link_mismatch_sum_pps", "link_mismatch_max_pps", "link_mismatch_ratio_max", "isl_tx_only_ports",
                            "isl_rx_pps_min", "isl_tx_pps_min", "rx_tx_pps_asym", "rx_tx_bytes_asym"],
    "Trafik hızı": ["sum_rx_mbps", "sum_tx_mbps", "max_rx_mbps", "max_tx_mbps", "max_port_throughput_mbps", "sum_rx_pps",
                    "sum_tx_pps", "sum_pps", "max_pps"],
    "Geçmiş pencere": HIST_NAN,
    "Topoloji/bağlantı dağılımı": ["isl_pps_sum", "nonisl_pps_sum", "isl_to_nonisl_pps_ratio", "link_pps_max", "link_pps_min",
                                   "link_pps_std", "link_top_share", "n_links_pps_gt1", "switch_pps_max", "switch_pps_min",
                                   "switch_pps_std", "switch_traffic_entropy", "switch_top_share"],
    "Port durumu": ["active_port_count", "link_down_port_count", "admin_down_port_count"],
}


def sha256(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def load():
    df = pd.read_csv(DATA)
    g = pd.read_csv(GMAP)[["experiment_id", "grup_cift_duyarli"]].rename(columns={"grup_cift_duyarli": "group"})
    assert g.experiment_id.is_unique
    df = df.merge(g, on="experiment_id", how="left", validate="m:1")
    assert df.group.notna().all(), "grup haritasında olmayan deney"
    df = df.sort_values(["experiment_id", "window_start_utc"]).reset_index(drop=True)
    df["y"] = df.label.map(CI)
    return df


def feature_sets(df):
    allf = [c for c in df.columns if c not in EXCLUDED + CONSTANT + ["y"]]
    return {
        "all49": allf,
        "base8": BASE8,
        "no_history": [c for c in allf if c not in HIST_NAN],               # NaN örüntüsü kontrolü
        "no_pktsize": [c for c in allf if c not in PKT],                    # LOAD/CONG paket boyutu bağımsızlığı
        "no_portstate": [c for c in allf if c not in ("link_down_port_count", "admin_down_port_count")],
        "no_pkt_no_rate": [c for c in allf if c not in PKT + CATEGORY["Trafik hızı"]],
    }


# ---------- modeller ----------
def class_weights(ytr, mode):
    cnt = np.bincount(ytr, minlength=4).astype(float)
    w = len(ytr) / (4 * np.maximum(cnt, 1))
    return {"none": np.ones(4), "balanced": w, "sqrt": np.sqrt(w)}[mode]

#Oluşturulan veri seti üzerinde Random Forest, XGBoost ve CatBoost olmak üzere üç farklı makine öğrenmesi algoritmasını karşılaştırıldı.
def make(kind, cfg, ytr):
    cw = class_weights(ytr, cfg["cw"])
    if kind == "catboost":
        from catboost import CatBoostClassifier
        return CatBoostClassifier(iterations=cfg["iterations"], depth=cfg["depth"], learning_rate=cfg["lr"],
                                  l2_leaf_reg=cfg["l2"], loss_function="MultiClass", class_weights=[float(cw[k]) for k in np.unique(ytr)],
                                  random_seed=SEED, verbose=0, thread_count=NJOB, allow_writing_files=False)
    if kind == "xgboost":
        from xgboost import XGBClassifier
        return XGBClassifier(n_estimators=cfg["n_estimators"], max_depth=cfg["max_depth"], learning_rate=cfg["lr"],
                             min_child_weight=cfg["mcw"], subsample=0.8, colsample_bytree=0.8, objective="multi:softprob",
                             tree_method="hist", random_state=SEED, n_jobs=NJOB, verbosity=0), cw
    if kind == "rf":
        return RandomForestClassifier(n_estimators=300, min_samples_leaf=2, class_weight=None if cfg["cw"] == "none" else "balanced_subsample",
                                      random_state=SEED, n_jobs=NJOB)
    raise ValueError(kind)


def fit_predict(kind, cfg, Xtr, ytr, Xte):
    t0 = time.perf_counter()
    if kind == "xgboost":
        m, cw = make(kind, cfg, ytr)
        present = np.unique(ytr); remap = {int(c): i for i, c in enumerate(present)}   # eğitimde eksik sınıf olabilir
        m.fit(Xtr, np.array([remap[int(v)] for v in ytr]), sample_weight=cw[ytr])
        xg_classes = present
    else:
        m = make(kind, cfg, ytr)
        m.fit(Xtr, ytr)
    t_fit = time.perf_counter() - t0
    t0 = time.perf_counter()
    P = np.asarray(m.predict_proba(Xte))
    t_pred = time.perf_counter() - t0
    full = np.zeros((len(Xte), 4))
    for j, k in enumerate(xg_classes if kind == "xgboost" else getattr(m, "classes_", range(P.shape[1]))):
        full[:, int(k)] = P[:, j]
    return m, full, t_fit, t_pred


GRIDS = {
    "catboost": [dict(iterations=200, depth=d, lr=lr, l2=l2, cw=cw) for d, lr, l2, cw in
                 itertools.product((3, 4, 6), (0.05, 0.1), (3, 10), ("none", "balanced", "sqrt"))],
    "xgboost": [dict(n_estimators=n, max_depth=d, lr=lr, mcw=mcw, cw=cw) for n, d, lr, mcw, cw in
                itertools.product((150, 300), (2, 3, 5), (0.05, 0.1), (1, 3), ("none", "balanced", "sqrt"))],
    "rf": [dict(cw="balanced")],
}
DEFAULT_CFG = {"rf": dict(cw="balanced")}
N_CAND = 8


def candidates(kind):
    g = GRIDS[kind]
    return random.Random(0).sample(g, min(N_CAND, len(g)))


def metrics(y, p):
    present = sorted(set(y))
    pr, rc, f1, sup = precision_recall_fscore_support(y, p, labels=range(4), zero_division=0)
    return {"balanced_accuracy": float(balanced_accuracy_score(y, p)),
            "macro_f1": float(f1_score(y, p, labels=present, average="macro", zero_division=0)),
            "accuracy": float(accuracy_score(y, p)),
            "per_class": {c: {"precision": float(pr[i]), "recall": float(rc[i]), "f1": float(f1[i]), "support": int(sup[i])}
                          for i, c in enumerate(CLASSES)}}


def cfg_key(c):
    return json.dumps(c, sort_keys=True)


def inner_select(kind, X, y, groups, seed):
    """Dış katın EĞİTİM grupları içinde 3-kat grup-bazlı CV ile yapılandırma seçimi (macro F1, havuzlanmış)."""
    cands = candidates(kind)
    if len(cands) == 1:
        return cands[0], 0.0
    sk = StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=seed)
    splits = list(sk.split(X, y, groups))
    best, bs = None, -1
    for cfg in cands:
        oof = np.zeros(len(y), int)
        for tr, te in splits:
            _, P, _, _ = fit_predict(kind, cfg, X.iloc[tr], y[tr], X.iloc[te])
            oof[te] = P.argmax(1)
        s = f1_score(y, oof, labels=range(4), average="macro", zero_division=0)
        if s > bs:
            best, bs = cfg, s
    return best, float(bs)


def run_cv(kind, X, y, groups, splits, cfg_fn, tag):
    oof = np.zeros((len(y), 4)); folds = []; tfit = []; tpred = []; chosen = []
    for k, (tr, te) in enumerate(splits):
        cfg, inner = cfg_fn(X.iloc[tr], y[tr], groups[tr], k)
        _, P, tf, tp = fit_predict(kind, cfg, X.iloc[tr], y[tr], X.iloc[te])
        oof[te] = P; tfit.append(tf); tpred.append(tp / max(len(te), 1)); chosen.append((cfg, inner))
        pred = P.argmax(1); m = metrics(y[te], pred)
        folds.append({"fold": k, "n_test": int(len(te)), "test_groups": sorted(set(groups[te])),
                      "classes_in_test": [CLASSES[i] for i in sorted(set(y[te]))], "cfg": cfg, "inner_macro_f1": inner,
                      **{k2: m[k2] for k2 in ("balanced_accuracy", "macro_f1", "accuracy")},
                      "recall": {c: m["per_class"][c]["recall"] for c in CLASSES}})
    return oof, folds, chosen, float(np.mean(tfit)), float(np.mean(tpred))


def main():
    RES.mkdir(parents=True, exist_ok=True); MODELS.mkdir(exist_ok=True)
    df = load()
    fs = feature_sets(df)
    y = df.y.values; groups = df.group.values
    info = {"dataset": str(DATA.relative_to(ROOT)), "dataset_sha256": sha256(DATA), "group_map_sha256": sha256(GMAP),
            "n_obs": int(len(df)), "n_experiment_ids": int(df.experiment_id.nunique()), "n_groups_pair_aware": int(df.group.nunique()),
            "class_counts": df.label.value_counts().to_dict(),
            "groups_per_class": {c: int(df[df.label == c].group.nunique()) for c in CLASSES},
            "feature_sets": {k: len(v) for k, v in fs.items()},
            "versions": {"python": platform.python_version(), "sklearn": sklearn.__version__, "numpy": np.__version__,
                         "pandas": pd.__version__}}
    import catboost, xgboost
    info["versions"].update(catboost=catboost.__version__, xgboost=xgboost.__version__)
    json.dump(info, open(RES / "dataset_info.json", "w"), indent=1, ensure_ascii=False)
    print(info)

    X = df[fs["all49"]]
    sk5 = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    outer = list(sk5.split(X, y, groups))
    json.dump([{"fold": i, "test_groups": sorted(set(groups[te])), "n_test": len(te),
                "test_class_counts": {CLASSES[c]: int((y[te] == c).sum()) for c in range(4)}} for i, (tr, te) in enumerate(outer)],
              open(RES / "outer_folds.json", "w"), indent=1, ensure_ascii=False)
    # sızıntı kontrolü: hiçbir grup hem eğitim hem testte olamaz
    for tr, te in outer:
        assert not (set(groups[tr]) & set(groups[te]))

    summary = {}; modal = {}
    for kind in ("catboost", "xgboost", "rf"):
        t0 = time.time()
        fn = (lambda Xt, yt, gt, k, kind=kind: inner_select(kind, Xt, yt, gt, SEED + k)) if kind != "rf" else \
             (lambda Xt, yt, gt, k: (DEFAULT_CFG["rf"], 0.0))
        oof, folds, chosen, tf, tp = run_cv(kind, X, y, groups, outer, fn, kind)
        cnt = {}
        for cfg, s in chosen:
            cnt.setdefault(cfg_key(cfg), [0, 0.0, cfg]); cnt[cfg_key(cfg)][0] += 1; cnt[cfg_key(cfg)][1] += s
        mcfg = sorted(cnt.values(), key=lambda v: (-v[0], -v[1]))[0][2]
        modal[kind] = mcfg
        m = metrics(y, oof.argmax(1))
        summary[f"{kind}|all49|P1_nested5"] = {"pooled": m, "folds": folds, "fit_s_mean": tf, "pred_s_per_row": tp,
                                             "modal_cfg": mcfg, "protocol": "P1 nested 5-kat SGKF"}
        np.save(RES / f"oof_{kind}_all49_P1.npy", oof)
        print(kind, "P1", round(m["balanced_accuracy"], 3), round(m["macro_f1"], 3), f"{time.time()-t0:.0f}s", mcfg, flush=True)

    # P2 tekrarlı SGKF (sabit yapılandırma) ve P3 LOGO; ayrıca özellik ablasyonları (sabit yapılandırma)
    def fixed(kind):
        return lambda Xt, yt, gt, k: (modal[kind], 0.0)
    for kind in ("catboost", "xgboost", "rf"):
        for name in ("all49", "base8", "no_history", "no_pktsize", "no_portstate", "no_pkt_no_rate"):
            Xs = df[fs[name]]
            reps = []; oofs = []
            for s in range(5 if name == "all49" else 2):      # ablasyonlarda 2 tohum (süre)
                sp = list(StratifiedGroupKFold(5, shuffle=True, random_state=SEED + s).split(Xs, y, groups))
                oof, folds, _, tf, tp = run_cv(kind, Xs, y, groups, sp, fixed(kind), kind)
                reps.append({"seed": SEED + s, "pooled": metrics(y, oof.argmax(1)), "folds": folds}); oofs.append(oof)
            fold_ba = [f["balanced_accuracy"] for r in reps for f in r["folds"]]
            fold_f1 = [f["macro_f1"] for r in reps for f in r["folds"]]
            summary[f"{kind}|{name}|P2_rep5x5"] = {
                "pooled_per_seed": [r["pooled"] for r in reps],
                "ba_mean": float(np.mean([r["pooled"]["balanced_accuracy"] for r in reps])),
                "ba_std_seeds": float(np.std([r["pooled"]["balanced_accuracy"] for r in reps])),
                "f1_mean": float(np.mean([r["pooled"]["macro_f1"] for r in reps])),
                "f1_std_seeds": float(np.std([r["pooled"]["macro_f1"] for r in reps])),
                "recall_mean": {c: float(np.mean([r["pooled"]["per_class"][c]["recall"] for r in reps])) for c in CLASSES},
                "fold_ba_mean": float(np.mean(fold_ba)), "fold_ba_std": float(np.std(fold_ba)),
                "fold_f1_mean": float(np.mean(fold_f1)), "fold_f1_std": float(np.std(fold_f1)),
                "fold_ba_all": fold_ba, "fold_f1_all": fold_f1, "cfg": modal[kind], "fit_s_mean": tf, "pred_s_per_row": tp}
            np.save(RES / f"oof_{kind}_{name}_P2_seed42.npy", oofs[0])
            # P3 LOGO
            lo = list(LeaveOneGroupOut().split(Xs, y, groups))
            oof3, folds3, _, tf3, tp3 = run_cv(kind, Xs, y, groups, lo, fixed(kind), kind)
            m3 = metrics(y, oof3.argmax(1))
            summary[f"{kind}|{name}|P3_logo"] = {"pooled": m3, "n_folds": len(lo), "cfg": modal[kind],
                                                 "per_group_accuracy": {str(f["test_groups"][0]): f["accuracy"] for f in folds3}}
            np.save(RES / f"oof_{kind}_{name}_P3.npy", oof3)
            print(kind, name, "P2 BA", round(summary[f'{kind}|{name}|P2_rep5x5']['ba_mean'], 3), "F1",
                  round(summary[f'{kind}|{name}|P2_rep5x5']['f1_mean'], 3), "| LOGO BA", round(m3["balanced_accuracy"], 3),
                  "F1", round(m3["macro_f1"], 3), flush=True)
        json.dump({"modal_cfg": modal, "summary": summary}, open(RES / "results_summary.json", "w"), indent=1, ensure_ascii=False)

    pd.DataFrame({"row": range(len(df)), "experiment_id": df.experiment_id, "group": df.group, "y_true": df.label}).to_csv(
        RES / "rows_index.csv", index=False)
    print("modal", modal)
    json.dump({"modal_cfg": modal, "summary": summary}, open(RES / "results_summary.json", "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
