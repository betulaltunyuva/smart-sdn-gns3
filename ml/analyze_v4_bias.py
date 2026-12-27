"""Aşama 10 - v4 özellikleri: gerçek zaman uyumluluğu, yanlılık (dönem/oturum) ve sızıntı riski. Model eğitimi YOK.
Üretir: datasets/stage10_v4_canli_uyumluluk.csv (41 özellik x durum+risk), datasets/stage10_v4_yanlilik_ozeti.json
Kullanım: ml/.venv/bin/python ml/analyze_v4_bias.py"""
import json, os, sys
import numpy as np, pandas as pd
from scipy.stats import rankdata
sys.path.insert(0, os.path.dirname(__file__))
D = os.path.join(os.path.dirname(__file__), "..", "datasets")
o = pd.read_csv(os.path.join(D, "stage10_ag_duzeyi_v4_ozellikli_aday.csv"))
cat = pd.read_csv(os.path.join(D, "stage10_v4_ozellik_katalogu.csv")).set_index("feature")
F = list(o.columns[13:])
o["era"] = pd.to_datetime(o.window_start_utc).dt.strftime("%m-%d").map(
    lambda d: "E1_Nov23-24" if d in ("11-23", "11-24") else "E2_Nov30" if d == "11-30" else "E3_Dec01" if d == "12-01" else "E4_Dec06")

# ---- 1) canlı üretilebilirlik tablosu ----
MIN_HIST = {f: 0 for f in F}
for f in ("isl_rx_silent_ports_15s", "isl_rx_pkts_15s_min", "link_unreceived_pkts_15s_sum", "link_unreceived_pkts_15s_max"):
    MIN_HIST[f] = 3
for f in ("sum_pps_ratio_ref", "rx_mbps_ratio_ref", "rx_mbps_cv6", "link_shift_l1", "link_drop_max", "link_rise_max",
          "n_links_dropped", "stalled_active_ports_15s"):
    MIN_HIST[f] = 6
AGENT_TODAY = {"sum_pps", "max_pps", "sum_rx_pps", "sum_tx_pps"}      # ml/realtime_features.py + features_ext.py'de üretilenler
TOPO = lambda f: "topoloji" in cat.loc[f, "realtime"] or cat.loc[f, "group"] in ("bağlantı", "port durumu") or f in (
    "isl_mean_pkt_bytes", "nonisl_mean_pkt_bytes", "link_shift_l1", "link_drop_max", "link_rise_max", "n_links_dropped")

def _auc(a, b):
    r = rankdata(np.concatenate([a, b]))
    return (r[len(a):].sum() - len(b) * (len(b) + 1) / 2) / (len(a) * len(b))


# ---- 2) risk işaretleri ----
na_by_class = o.groupby("label")[F].apply(lambda g: g.isna().mean())
rows = []
for f in F:
    nan_rate = na_by_class[f]
    miss_leak = bool(nan_rate.max() > 0 and nan_rate.min() == 0 and nan_rate["FAILURE"] != nan_rate.max())
    # sınıf içi deneyler arası varyans payı (eta^2): yüksekse "oturum parmak izi" riski
    eta = {}
    for lab, g in o.groupby("label"):
        v = g[[f, "experiment_id"]].dropna()
        if v.experiment_id.nunique() < 2 or v[f].var() == 0 or np.isnan(v[f].var()):
            eta[lab] = np.nan
            continue
        gm = v[f].mean()
        ssb = sum(len(x) * (x[f].mean() - gm) ** 2 for _, x in v.groupby("experiment_id"))
        eta[lab] = round(ssb / ((v[f] - gm) ** 2).sum(), 3)
    # NORMAL içinde dönem kayması (E1/E2/E3): sınıf sabitken özelliğin tarihle değişmesi
    n = o[o.label == "NORMAL"][[f, "era"]].dropna()
    groups = {e: x[f].values for e, x in n.groupby("era") if len(x) >= 5}
    drift = np.nan                                   # NORMAL içinde dönemler arası EN BÜYÜK |AUC-0,5| (etki büyüklüğü)
    if len(groups) >= 2:
        devs = [abs(_auc(groups[a_], groups[b_]) - 0.5) for a_ in groups for b_ in groups if a_ < b_]
        drift = round(float(max(devs)), 3)
    flags = []
    if miss_leak:
        flags.append("NaN_oruntusu_sinifla_ilintili (eksik=non-FAILURE; NaN'a duyarli modelde sizinti)")
    if cat.loc[f, "verdict"].startswith("KARISTIRICI") or (cat.loc[f, "group"] in ("paket", "topoloji", "bağlantı", "anahtar")
                                                          and abs(cat.loc[f, "auc_FAIL_vs_NORMAL_all"] - cat.loc[f, "auc_FAIL_vs_NORMAL_probe"]) > 0.08):
        flags.append("probe_karistirici (normal_t2/t3 pingsiz)")
    if eta.get("LOAD", np.nan) > 0.8 or eta.get("CONGESTION", np.nan) > 0.8:
        flags.append("oturum_parmak_izi (LOAD/CONG'da varyansin >%80'i deneyler arasi: grup-bazli CV sart)")
    med = n.groupby("era")[f].median()
    gap = abs(o[o.label == "FAILURE"][f].median() - o[o.label == "NORMAL"][f].median())
    spread = (med.max() - med.min()) if len(med) > 1 else np.nan
    if not np.isnan(drift) and drift > 0.3 and gap and spread / gap > 0.25:      # pratik önem: dönem farkı sınıf farkının >%25'i
        flags.append("NORMAL_icinde_donem_kaymasi (|AUC-0,5|=%.2f, donem medyan farki/sinif farki=%.2f)" % (drift, spread / gap))
    rows.append({"feature": f, "live_status": "CANLI_URETILEBILIR (yalniz PORT_METRICS yuku" + (" + statik topoloji" if TOPO(f) else "") + ")",
                 "min_history_windows": MIN_HIST[f], "needs_per_port_buffer": MIN_HIST[f] > 0 or TOPO(f),
                 "produced_by_agent_today": f in AGENT_TODAY, "causal_verified": True,
                 "warmup_nan_windows": MIN_HIST[f], "failure_verdict": cat.loc[f, "verdict"],
                 "nan_rate_NORMAL": round(nan_rate["NORMAL"], 3), "nan_rate_LOAD": round(nan_rate["LOAD"], 3),
                 "nan_rate_CONGESTION": round(nan_rate["CONGESTION"], 3), "nan_rate_FAILURE": round(nan_rate["FAILURE"], 3),
                 "eta2_NORMAL": eta.get("NORMAL"), "eta2_LOAD": eta.get("LOAD"), "eta2_CONGESTION": eta.get("CONGESTION"),
                 "eta2_FAILURE": eta.get("FAILURE"), "normal_era_drift_absAUCdev": drift, "risk_flags": " | ".join(flags)})
R = pd.DataFrame(rows)
R.to_csv(os.path.join(D, "stage10_v4_canli_uyumluluk.csv"), index=False, mode="x")

# ---- 3) iki hedef özellik: dönem/oturum tablosu ----
KEY = ["link_mismatch_ratio_max", "link_unreceived_pkts_15s_max"]
summ = {"era_by_class_windows": o.groupby(["label", "era"]).size().unstack(fill_value=0).to_dict(),
        "era_by_class_groups": o.groupby(["label", "era"]).experiment_id.nunique().unstack(fill_value=0).to_dict()}
for k in KEY:
    t = o.groupby(["label", "era"])[k].agg(["count", "median", "max"]).round(3)
    summ[k] = {"%s|%s" % idx: v for idx, v in t.to_dict("index").items()}
    summ[k + "_NaN_by_class"] = na_by_class[k].round(3).to_dict()
    # FAILURE içinde eski(E1,E2) vs yeni(E3,E4): fark var mı?
    fa = o[(o.label == "FAILURE")][[k, "era"]].dropna()
    old, new = fa[fa.era.isin(["E1_Nov23-24", "E2_Nov30"])][k], fa[fa.era.isin(["E3_Dec01", "E4_Dec06"])][k]
    r = rankdata(np.concatenate([old, new]))
    summ[k + "_FAILURE_old_vs_new_AUC"] = round((r[len(old):].sum() - len(new) * (len(new) + 1) / 2) / (len(old) * len(new)), 3)
    summ[k + "_FAILURE_old_new_n"] = [len(old), len(new)]
    # NORMAL içinde dönem
    nn = o[o.label == "NORMAL"]
    summ[k + "_NORMAL_by_era_max"] = nn.groupby("era")[k].max().round(3).to_dict()
# eski/yeni deneyleri ayıran özellik var mı? (NORMAL: E1/E2 vs E3; LOAD: E1/E2 vs E3/E4; CONG; FAILURE) -- sınıf sabitken AUC
def auc(a, b):
    r = rankdata(np.concatenate([a, b])); return (r[len(a):].sum() - len(b) * (len(b) + 1) / 2) / (len(a) * len(b))
era_auc = {}
for lab in ("NORMAL", "LOAD", "CONGESTION", "FAILURE"):
    g = o[o.label == lab]
    old, new = g[g.era.isin(["E1_Nov23-24", "E2_Nov30"])], g[g.era.isin(["E3_Dec01", "E4_Dec06"])]
    if len(old) < 5 or len(new) < 5:
        continue
    era_auc[lab] = {f: round(abs(auc(old[f].dropna().values, new[f].dropna().values) - 0.5), 3) for f in F
                    if old[f].notna().sum() >= 5 and new[f].notna().sum() >= 5 and np.ptp(g[f].dropna().values) > 0}
summ["era_abs_auc_dev_within_class"] = {lab: {"n_old": int(len(o[(o.label == lab) & o.era.isin(["E1_Nov23-24", "E2_Nov30"])])),
                                              "n_new": int(len(o[(o.label == lab) & o.era.isin(["E3_Dec01", "E4_Dec06"])])),
                                              "key_features": {k: v.get(k) for k in KEY}, "worst3": sorted(v.items(), key=lambda x: -x[1])[:3]}
                                        for lab, v in era_auc.items()}
with open(os.path.join(D, "stage10_v4_yanlilik_ozeti.json"), "x", encoding="utf-8") as f:
    json.dump(summ, f, indent=1, ensure_ascii=False, default=lambda x: None if pd.isna(x) else x)
pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 90); pd.set_option("display.max_rows", 100)
print(R[R.risk_flags != ""][["feature", "risk_flags"]].to_string())
print(json.dumps({k: summ[k] for k in summ if k.startswith(("link_", "era"))}, indent=1, ensure_ascii=False, default=str)[:6000])
