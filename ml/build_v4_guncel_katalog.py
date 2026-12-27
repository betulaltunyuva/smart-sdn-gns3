"""Aşama 10 - v4 GÜNCEL özellik kataloğu (model eğitimi YOK; yalnızca tek değişkenli betimleyici ayrışma ve eksik-değer örüntüsü).
Girdi : datasets/stage10_ag_duzeyi_v4_guncel_ozellikli_aday.csv, eski katalog/uyumluluk dosyaları (değişmez)
Çıktı : datasets/stage10_v4_guncel_ozellik_katalogu.csv (yeni dosya; var olanı ezmez)
AUC burada bir MODEL başarısı değil, tek özelliğin iki küme arasındaki sıralama ayrımıdır (0,5 = ayrım yok).
"""
import os
import numpy as np
import pandas as pd
from scipy.stats import rankdata

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "datasets")
o = pd.read_csv(os.path.join(D, "stage10_ag_duzeyi_v4_guncel_ozellikli_aday.csv"))
cat = pd.read_csv(os.path.join(D, "stage10_v4_ozellik_katalogu.csv")).set_index("feature")
live = pd.read_csv(os.path.join(D, "stage10_v4_canli_uyumluluk.csv")).set_index("feature")
F = list(o.columns[13:])
NEWG = ["v4_fail_new_t1", "v4_fail_new_t2", "v4_fail_new_t3"]


def auc(a, b):
    if len(a) == 0 or len(b) == 0:
        return np.nan
    r = rankdata(np.concatenate([a, b]))
    return (r[len(a):].sum() - len(b) * (len(b) + 1) / 2) / (len(a) * len(b))


rows = []
rest = o[o.label != "FAILURE"]
for f in F:
    fa = o[o.label == "FAILURE"]
    r = {"feature": f, "group": cat.loc[f, "group"], "definition": cat.loc[f, "definition"],
         "live_status": live.loc[f, "live_status"], "produced_by_agent_today": bool(live.loc[f, "produced_by_agent_today"]),
         "needs_per_port_buffer": bool(live.loc[f, "needs_per_port_buffer"]), "min_history_windows": int(live.loc[f, "min_history_windows"]),
         "prev_verdict_479": cat.loc[f, "verdict"]}
    for lab in ("NORMAL", "LOAD", "CONGESTION", "FAILURE"):
        r["nan_rate_" + lab] = round(float(o[o.label == lab][f].isna().mean()), 3)
    x = fa[f].dropna().values
    y = rest[f].dropna().values
    r["auc_FAIL_vs_REST_509"] = round(auc(x, y), 3)
    gs = []
    for e in fa.experiment_id.unique():
        gs.append(auc(fa[fa.experiment_id == e][f].dropna().values, y))
    gs = np.array(gs, float)
    r["auc_FAIL_group_min_12"], r["auc_FAIL_group_max_12"] = round(np.nanmin(gs), 3), round(np.nanmax(gs), 3)
    for e in NEWG:
        r["auc_" + e] = round(auc(fa[fa.experiment_id == e][f].dropna().values, y), 3)
    # sınıflar arası: LOAD/CONGESTION vs NORMAL (yeni LOAD/CONG gruplarının eskilerle tutarlılığı)
    for lab, e in (("LOAD", "v4_load_20261206T171713Z"), ("CONGESTION", "v4_congestion_20261206T171935Z")):
        n = o[o.label == "NORMAL"][f].dropna().values
        r["auc_%s_yeni_grup_vs_NORMAL" % lab] = round(auc(o[o.experiment_id == e][f].dropna().values, n), 3)
    # tüm 3 yeni FAILURE grubunda ayrışma gücü >=0,9 mu? (yön fark etmez)
    strength = [max(r["auc_" + e], 1 - r["auc_" + e]) for e in NEWG]
    r["yeni3_fail_grup_tutarli"] = bool(min(strength) >= 0.9)
    rows.append(r)
out = pd.DataFrame(rows)
out.to_csv(os.path.join(D, "stage10_v4_guncel_ozellik_katalogu.csv"), index=False, mode="x")
pd.set_option("display.width", 250)
print(out[out.yeni3_fail_grup_tutarli][["feature", "prev_verdict_479", "auc_FAIL_vs_REST_509", "auc_FAIL_group_min_12", "auc_FAIL_group_max_12",
                                        "nan_rate_FAILURE", "nan_rate_NORMAL"]].to_string())
print("yeni 3 FAILURE grubunda tutarli:", int(out.yeni3_fail_grup_tutarli.sum()), "/ 41")
print(out.groupby("prev_verdict_479").yeni3_fail_grup_tutarli.sum())
