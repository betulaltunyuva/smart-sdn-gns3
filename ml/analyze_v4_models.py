"""Aşama 10 - train_v4_models.py çıktılarının analizi, nihai modellerin kaydı ve sunum verileri.

Girdi : ml/results/v4_models/results_summary.json + oof_*.npy (train_v4_models.py)
Çıktı : ml/results/v4_models/analysis.json, *.csv, ml/models/{catboost_v4.cbm, xgboost_v4.json}+*.meta.json
Çalıştırma: ml/.venv/bin/python ml/analyze_v4_models.py
Veri seti DEĞİŞTİRİLMEZ. Özellik önemleri YALNIZCA her dış katın eğitim verisinde eğitilen modellerden alınır.
Nihai modeller tüm 579 gözlemle eğitilir (canlı kullanım adayı); başarıları OOF sonuçlarıdır, nihai modelin kendi
eğitim başarısı raporlanmaz.
"""
import json, platform, subprocess, sys, time
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import train_v4_models as T
from sklearn.metrics import confusion_matrix, balanced_accuracy_score, f1_score
from sklearn.model_selection import StratifiedGroupKFold

RES, MODELS, CLASSES, SEED = T.RES, T.MODELS, T.CLASSES, T.SEED


def pick_best(S):
    """Yalnızca Accuracy'ye göre DEĞİL: P2 (5x5 tekrarlı) Balanced Accuracy ve Macro F1 ortalaması, LOGO ile tutarlılık."""
    rows = []
    for kind in ("catboost", "xgboost", "rf"):
        p2 = S[f"{kind}|all49|P2_rep5x5"]; p3 = S[f"{kind}|all49|P3_logo"]["pooled"]
        rows.append({"model": kind, "p2_ba": p2["ba_mean"], "p2_f1": p2["f1_mean"], "logo_ba": p3["balanced_accuracy"],
                     "logo_f1": p3["macro_f1"], "score": np.mean([p2["ba_mean"], p2["f1_mean"], p3["balanced_accuracy"], p3["macro_f1"]])})
    return sorted(rows, key=lambda r: -r["score"])


def importances(kind, cfg, df, fs, outer):
    y = df.y.values; X = df[fs]
    imps = []
    for tr, te in outer:
        m, _, _, _ = T.fit_predict(kind, cfg, X.iloc[tr], y[tr], X.iloc[te])
        if kind == "catboost":
            v = np.asarray(m.get_feature_importance())
        elif kind == "xgboost":
            v = np.asarray(m.feature_importances_)
        else:
            v = np.asarray(m.feature_importances_)
        imps.append(v / max(v.sum(), 1e-12))
    A = np.array(imps)
    return A.mean(0), A.std(0)


def main():
    doc = json.load(open(RES / "results_summary.json")); S = doc["summary"]; modal = doc["modal_cfg"]
    df = T.load(); fs = T.feature_sets(df); y = df.y.values; groups = df.group.values
    ranking = pick_best(S); best = ranking[0]["model"]
    out = {"ranking": ranking, "best_model": best, "modal_cfg": modal}
    print(ranking)

    # --- karışıklık matrisleri (P1 iç içe OOF, P2 tohum-42, P3 LOGO) ---
    cms = {}
    for kind in ("catboost", "xgboost", "rf"):
        for proto, f in (("P1", f"oof_{kind}_all49_P1.npy"), ("P2", f"oof_{kind}_all49_P2_seed42.npy"), ("P3", f"oof_{kind}_all49_P3.npy")):
            oof = np.load(RES / f); cms[f"{kind}|{proto}"] = confusion_matrix(y, oof.argmax(1), labels=range(4)).tolist()
    out["confusion_matrices"] = cms

    # --- LOAD<->CONGESTION karışması ve FAILURE hata analizi (P3/P1) ---
    err = {}
    for kind in ("catboost", "xgboost", "rf"):
        cm = np.array(cms[f"{kind}|P3"])
        err[kind] = {"LOAD->CONGESTION": int(cm[1, 2]), "CONGESTION->LOAD": int(cm[2, 1]),
                     "load_cong_confusion_rate": float((cm[1, 2] + cm[2, 1]) / (cm[1].sum() + cm[2].sum())),
                     "FAILURE->NORMAL": int(cm[3, 0]), "NORMAL->FAILURE": int(cm[0, 3]),
                     "FAILURE_row": cm[3].tolist(), "LOAD_row": cm[1].tolist()}
    out["error_analysis_logo"] = err
    # hatalı gruplar (best, LOGO): hangi deneyler yanlış
    oof = np.load(RES / f"oof_{best}_all49_P3.npy"); pred = oof.argmax(1)
    gdf = pd.DataFrame({"group": groups, "exp": df.experiment_id, "true": df.label, "pred": [CLASSES[i] for i in pred]})
    pg = gdf.groupby("group").apply(lambda g: pd.Series({"true": "+".join(sorted(set(g.true))), "n": len(g), "acc": float((g.true == g.pred).mean()),
                                                         "pred_mode": g.pred.mode().iloc[0]}), include_groups=False).reset_index()
    pg.to_csv(RES / f"per_group_logo_{best}.csv", index=False)
    pd.DataFrame({"experiment_id": df.experiment_id, "group": groups, "y_true": df.label, "y_pred_logo": gdf.pred,
                  **{f"p_{c}": oof[:, i] for i, c in enumerate(CLASSES)}}).to_csv(RES / f"oof_predictions_{best}_logo.csv", index=False)

    # --- özellik önemleri: yalnız eğitim verisi (dış katların eğitim kısmı) ---
    X = df[fs["all49"]]
    outer = list(StratifiedGroupKFold(5, shuffle=True, random_state=SEED).split(X, y, groups))
    imp_rows = {}
    for kind in ("catboost", "xgboost"):
        mean, sd = importances(kind, modal[kind], df, fs["all49"], outer)
        imp_rows[kind] = pd.DataFrame({"feature": fs["all49"], "importance_mean": mean, "importance_std_over_folds": sd}).sort_values("importance_mean", ascending=False)
        imp_rows[kind].to_csv(RES / f"feature_importance_{kind}_train_folds.csv", index=False)
    cat_of = {f: c for c, fl in T.CATEGORY.items() for f in fl}
    catsum = {}
    for kind, d in imp_rows.items():
        d = d.assign(category=d.feature.map(lambda f: cat_of.get(f, "Diğer")))
        catsum[kind] = d.groupby("category").importance_mean.sum().sort_values(ascending=False).round(4).to_dict()
        d.to_csv(RES / f"feature_importance_{kind}_train_folds.csv", index=False)
    out["importance_by_category"] = catsum
    out["top10"] = {k: d.head(10)[["feature", "importance_mean"]].round(4).to_dict("records") for k, d in imp_rows.items()}
    top2 = set(imp_rows["catboost"].head(10).feature) & set(imp_rows["xgboost"].head(10).feature)
    out["top10_overlap_catboost_xgboost"] = sorted(top2)

    # --- NaN örüntüsü sahte öğrenme testi ---
    nan_ind = pd.DataFrame({"nan_hist": df[T.HIST_NAN].isna().any(axis=1).astype(int),
                            "nan_isl": df[["isl_rx_silent_ports_15s"]].isna().any(axis=1).astype(int)})
    nan_by_class = df[T.HIST_NAN].isna().any(axis=1).groupby(df.label).mean().round(3).to_dict()
    res = {}
    for name, Xs in (("yalniz_NaN_gostergeleri", nan_ind),):
        accs = []
        for s in range(5):
            sp = list(StratifiedGroupKFold(5, shuffle=True, random_state=SEED + s).split(Xs, y, groups))
            oofn = np.zeros(len(y), int)
            for tr, te in sp:
                _, P, _, _ = T.fit_predict("catboost", T.GRIDS["catboost"][3], Xs.iloc[tr], y[tr], Xs.iloc[te]); oofn[te] = P.argmax(1)
            accs.append((balanced_accuracy_score(y, oofn), f1_score(y, oofn, labels=range(4), average="macro", zero_division=0)))
        res[name] = {"balanced_accuracy": float(np.mean([a[0] for a in accs])), "macro_f1": float(np.mean([a[1] for a in accs]))}
    out["nan_pattern"] = {"nan_rate_by_class_any_history_feature": nan_by_class, "indicator_only_model": res,
                          "note": "Şans düzeyi Balanced Accuracy = 0.25"}
    t_first = df.groupby("experiment_id").cumcount()
    out["nan_pattern"]["nan_only_in_first_windows_of_experiment"] = bool(df[T.HIST_NAN].isna().any(axis=1)[t_first >= 4].sum() == 0) \
        if True else None
    out["nan_pattern"]["nan_rows_with_cumcount_ge_4"] = int(df[T.HIST_NAN].isna().any(axis=1)[t_first >= 4].sum())

    # --- LOAD vs CONGESTION ikili: paket boyutu / hız bağımlılığı ---
    lc = df[df.label.isin(["LOAD", "CONGESTION"])].reset_index(drop=True)
    ylc = (lc.label == "CONGESTION").astype(int).values; glc = lc.group.values
    sets = {"tum_ozellikler": fs["all49"], "paket_boyutu_yok": fs["no_pktsize"], "yalniz_paket_boyutu": T.PKT,
            "yalniz_hiz": T.CATEGORY["Trafik hızı"], "paket_ve_hiz_yok": fs["no_pkt_no_rate"],
            "yalniz_iki_uc_tutarsizligi": T.CATEGORY["İki-uç tutarsızlığı"], "yalniz_gecmis": T.CATEGORY["Geçmiş pencere"]}
    lcres = {}
    for sname, cols in sets.items():
        r = []
        for s in range(5):
            sp = list(StratifiedGroupKFold(5, shuffle=True, random_state=SEED + s).split(lc[cols], ylc, glc))
            o = np.zeros(len(lc), int)
            for tr, te in sp:
                cfg = dict(iterations=200, depth=4, lr=0.1, l2=3, cw="balanced")
                yy = np.where(ylc[tr] == 1, 2, 1)       # LOAD=1, CONG=2 sınıf kodlarına eşle (fit_predict 4 sınıf bekler)
                _, P, _, _ = T.fit_predict("catboost", cfg, lc[cols].iloc[tr], yy, lc[cols].iloc[te]); o[te] = (P[:, 2] > P[:, 1]).astype(int)
            r.append((balanced_accuracy_score(ylc, o), (o[ylc == 0] == 0).mean(), (o[ylc == 1] == 1).mean()))
        lcres[sname] = {"n_features": len(cols), "balanced_accuracy": float(np.mean([a[0] for a in r])), "std": float(np.std([a[0] for a in r])),
                        "load_recall": float(np.mean([a[1] for a in r])), "cong_recall": float(np.mean([a[2] for a in r]))}
    out["load_vs_congestion_binary"] = lcres
    out["load_vs_congestion_groups"] = {"LOAD_obs": int((ylc == 0).sum()), "CONG_obs": int((ylc == 1).sum()),
                                        "groups": int(len(set(glc)))}


    # --- ek bağımsızlık/döngüsellik kontrolleri (sabit yapılandırma) ---
    FREEZE = ["stalled_active_ports_15s", "isl_rx_silent_ports_15s", "link_unreceived_pkts_15s_sum", "link_unreceived_pkts_15s_max", "isl_rx_pkts_15s_min"]
    gm = pd.read_csv(T.GMAP)[["experiment_id", "ortam_gunu"]]
    day = df.merge(gm, on="experiment_id", how="left").ortam_gunu.values
    extra = {}
    for kind in ("catboost", "xgboost"):
        for sname, cols in (("all49", fs["all49"]), ("no_freeze_rx_features", [c for c in fs["all49"] if c not in FREEZE])):
            Xs = df[cols]
            # (a) tekrarlı grup CV, (b) Leave-One-Day-Out (aynı gün/oturumdaki hiçbir deney eğitimde yok)
            ba, f1, rc = [], [], []
            for sd in range(3):
                o = np.zeros(len(y), int)
                for tr, te in StratifiedGroupKFold(5, shuffle=True, random_state=SEED + sd).split(Xs, y, groups):
                    _, P, _, _ = T.fit_predict(kind, modal[kind], Xs.iloc[tr], y[tr], Xs.iloc[te]); o[te] = P.argmax(1)
                ba.append(balanced_accuracy_score(y, o)); f1.append(f1_score(y, o, labels=range(4), average="macro", zero_division=0))
                rc.append([(o[y == c] == c).mean() for c in range(4)])
            od = np.zeros(len(y), int)
            for d in sorted(set(day)):
                te = np.where(day == d)[0]; tr = np.where(day != d)[0]
                _, P, _, _ = T.fit_predict(kind, modal[kind], Xs.iloc[tr], y[tr], Xs.iloc[te]); od[te] = P.argmax(1)
            extra[f"{kind}|{sname}"] = {"grupCV_3tohum_BA": float(np.mean(ba)), "grupCV_3tohum_F1": float(np.mean(f1)),
                                        "grupCV_recall": dict(zip(CLASSES, np.mean(rc, 0).round(3).tolist())),
                                        "leave_one_day_out_BA": float(balanced_accuracy_score(y, od)),
                                        "leave_one_day_out_F1": float(f1_score(y, od, labels=range(4), average="macro", zero_division=0)),
                                        "leave_one_day_out_recall": {CLASSES[c]: float((od[y == c] == c).mean()) for c in range(4)},
                                        "days": sorted(set(day))}
    out["ek_kontroller"] = extra

    # --- nihai modeller (tüm veri) + kayıt + yeniden yükleme doğrulaması ---
    sha = T.sha256(T.DATA)
    Xall = df[fs["all49"]]
    pk = {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__}
    import catboost, xgboost
    pk.update(catboost=catboost.__version__, xgboost=xgboost.__version__)
    models_meta = {}
    for kind, fname in (("catboost", "catboost_v4.cbm"), ("xgboost", "xgboost_v4.json")):
        cfg = modal[kind]
        t0 = time.perf_counter(); m, P, tf, tp = T.fit_predict(kind, cfg, Xall, y, Xall); fit_s = time.perf_counter() - t0
        path = MODELS / fname
        if kind == "catboost":
            m.save_model(str(path))
            from catboost import CatBoostClassifier
            m2 = CatBoostClassifier(); m2.load_model(str(path)); P2 = m2.predict_proba(Xall)
        else:
            m.save_model(str(path))
            from xgboost import XGBClassifier
            m2 = XGBClassifier(); m2.load_model(str(path)); P2 = m2.predict_proba(Xall)
        reload_ok = bool(np.allclose(P, P2, atol=1e-6))
        # tek satır tahmin gecikmesi (canlı kullanım için)
        t0 = time.perf_counter()
        for i in range(200):
            m2.predict_proba(Xall.iloc[[i]])
        lat_ms = (time.perf_counter() - t0) / 200 * 1000
        meta = {"model_file": f"ml/models/{fname}", "model_sha256": T.sha256(path), "bytes": path.stat().st_size,
                "classes_order": CLASSES, "features": fs["all49"], "n_features": len(fs["all49"]),
                "nan_handling": "yerel (NaN doğrudan modele verilir; geçmiş özellikler ilk pencerelerde NaN)",
                "train_params": cfg, "seed": SEED, "class_weight_mode": cfg["cw"],
                "dataset": str(T.DATA.relative_to(T.ROOT)), "dataset_sha256": sha, "group_map_sha256": T.sha256(T.GMAP),
                "n_train_rows": int(len(df)), "n_experiment_ids": int(df.experiment_id.nunique()), "n_groups": int(df.group.nunique()),
                "evaluation": {"P2_rep5x5_all49": {k: S[f"{kind}|all49|P2_rep5x5"][k] for k in ("ba_mean", "ba_std_seeds", "f1_mean", "f1_std_seeds", "recall_mean")},
                               "P3_logo_all49": S[f"{kind}|all49|P3_logo"]["pooled"],
                               "P1_nested5_all49": S[f"{kind}|all49|P1_nested5"]["pooled"]},
                "evaluation_note": "Başarı değerleri grup-bazlı çapraz doğrulama (OOF) sonuçlarıdır; bu dosyadaki nihai model tüm 579 gözlemle eğitildi, kendi eğitim başarısı raporlanmaz.",
                "timing": {"fit_all_rows_s": round(fit_s, 3), "predict_latency_ms_single_row": round(lat_ms, 3)},
                "reload_check_max_abs_diff_ok": reload_ok, "packages": pk,
                "retrain_command": "ml/.venv/bin/python ml/train_v4_models.py && ml/.venv/bin/python ml/analyze_v4_models.py",
                "status": "ARAŞTIRMA ADAYI - canlı Controller/Agent'a BAĞLI DEĞİL; veri seti FINAL değil"}
        json.dump(meta, open(MODELS / (fname.rsplit(".", 1)[0] + ".meta.json"), "w"), indent=1, ensure_ascii=False)
        models_meta[kind] = {"bytes": meta["bytes"], "reload_ok": reload_ok, "latency_ms": meta["timing"]["predict_latency_ms_single_row"], "fit_s": meta["timing"]["fit_all_rows_s"]}
    out["saved_models"] = models_meta
    json.dump(out, open(RES / "analysis.json", "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: out[k] for k in ("best_model", "saved_models", "nan_pattern", "load_vs_congestion_binary", "importance_by_category", "error_analysis_logo", "ek_kontroller")}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
