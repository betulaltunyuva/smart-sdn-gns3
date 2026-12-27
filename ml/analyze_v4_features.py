"""Aşama 10 - v4 ek özelliklerinin denetimi ve kataloğu (model eğitimi YOK; tek değişkenli ayrışma ölçümü).

Üretir: datasets/stage10_v4_ozellik_denetim.csv  (YALNIZ ANALİZ: kontrolcü fazı + isl_port durumu; model girdisi değil)
        datasets/stage10_v4_ozellik_katalogu.csv
Ayrıca nedensellik (gelecek verisi kullanılmıyor) ve deney-kimliği/etiket bağımsızlığı testlerini çalıştırır.
"""
import os, sys
import numpy as np, pandas as pd
from scipy.stats import rankdata
sys.path.insert(0, os.path.dirname(__file__))
import build_v4_features as B

D = B.D
o = pd.read_csv(os.path.join(D, "stage10_ag_duzeyi_v4_ozellikli_aday.csv"))
BASE = list(o.columns[:13]); F = list(o.columns[13:])
panels, order = B.build_panels()
tl = pd.read_csv(os.path.join(D, "stage10_controller_timeline_recovered.csv"))

# ---------------- 1) nedensellik + bağımsızlık testleri ----------------
bad = 0
for _, r in o.iterrows():
    b = int(pd.Timestamp(r["window_start_utc"]).timestamp())
    trunc = {k: v for k, v in panels[r["experiment_id"]].items() if k <= b}      # gelecek pencereler SİLİNDİ
    f2 = B.window_features(trunc, b, order)
    for k, v in f2.items():
        a = r[k]
        if not ((pd.isna(a) and pd.isna(v)) or abs(a - v) <= 1e-5 * max(1, abs(v))):
            bad += 1
print("nedensellik testi (gelecek pencereler silinince ozellik degisti mi): uyusmazlik =", bad)
assert bad == 0

# ---------------- 2) denetim dosyası (model dışı) ----------------
rows = []
down = tl[tl.event == "LINK_REMOVED"].groupby("experiment_id").t_utc.min()
for _, r in o.iterrows():
    e, b = r["experiment_id"], int(pd.Timestamp(r["window_start_utc"]).timestamp())
    isl_down = int((panels[e][b]["isl_port"] == 0).sum())
    phase, avail = "", 0
    if e in down.index:
        td = pd.Timestamp(down[e]).timestamp()
        up = tl[(tl.experiment_id == e) & (tl.event == "LINK_ADDED") & (pd.to_datetime(tl.t_utc).map(lambda t: t.timestamp()) > td)].t_utc.min()
        tu = pd.Timestamp(up).timestamp() if isinstance(up, str) else np.nan
        avail = 1
        if r["label"] == "FAILURE":
            phase = ("pre_detect" if b + 5 <= td else "detect_window" if b <= td < b + 5 else
                     "down_detected" if (np.isnan(tu) or b + 5 <= tu) else "up_window" if b <= tu < b + 5 else "post_up")
    rows.append({"experiment_id": e, "window_start_utc": r["window_start_utc"], "label": r["label"],
                 "ctrl_timeline_available": avail, "ctrl_phase": phase, "isl_state_down_ports": isl_down})
aud = pd.DataFrame(rows)
aud.to_csv(os.path.join(D, "stage10_v4_ozellik_denetim.csv"), index=False, mode="x")
print(aud[aud.label == "FAILURE"].groupby(["ctrl_phase"]).size().to_dict())

# ---------------- 3) katalog ----------------
DEF = {
 "sum_rx_pps": ("paket", "Σ port rx_pps", "evet"), "sum_tx_pps": ("paket", "Σ port tx_pps", "evet"),
 "sum_pps": ("paket", "Σ port (rx+tx) pps", "evet"), "max_pps": ("paket", "max port (rx+tx) pps", "evet"),
 "rx_tx_pps_asym": ("paket", "(Σrx_pps−Σtx_pps)/(Σrx_pps+Σtx_pps)", "evet"),
 "rx_tx_bytes_asym": ("paket", "(Σrx_Bps−Σtx_Bps)/(Σrx_Bps+Σtx_Bps)", "evet"),
 "mean_rx_pkt_bytes": ("paket", "Σrx_bytes_per_sec/Σrx_pps (ort. rx paket boyutu)", "evet"),
 "mean_tx_pkt_bytes": ("paket", "Σtx_bytes_per_sec/Σtx_pps", "evet"),
 "isl_mean_pkt_bytes": ("paket", "ISL portlarında ort. paket boyutu", "evet + statik topoloji"),
 "nonisl_mean_pkt_bytes": ("paket", "ISL-dışı portlarda ort. paket boyutu", "evet + statik topoloji"),
 "isl_pps_sum": ("topoloji", "ISL portları Σ(rx+tx) pps", "evet + statik topoloji"),
 "nonisl_pps_sum": ("topoloji", "ISL-dışı portlar Σ(rx+tx) pps", "evet + statik topoloji"),
 "isl_to_nonisl_pps_ratio": ("topoloji", "ISL pps / ISL-dışı pps (yol uzunluğu vekili)", "evet + statik topoloji"),
 "link_pps_max": ("bağlantı", "4 ISL bağlantısında ort. (iki uç rx+tx)/2 pps: maks", "evet + statik topoloji"),
 "link_pps_min": ("bağlantı", "... min", "evet + statik topoloji"),
 "link_pps_std": ("bağlantı", "... standart sapma", "evet + statik topoloji"),
 "link_top_share": ("bağlantı", "en yüklü bağlantı payı", "evet + statik topoloji"),
 "n_links_pps_gt1": ("bağlantı", "pps>1 olan bağlantı sayısı (eşik 1,0 pps)", "evet + statik topoloji"),
 "link_mismatch_sum_pps": ("bağlantı", "Σ_L |tx_a−rx_b|+|tx_b−rx_a| (bağlantı uçları paket korunumu)", "evet + statik topoloji"),
 "link_mismatch_max_pps": ("bağlantı", "... bağlantı başına maks", "evet + statik topoloji"),
 "link_mismatch_ratio_max": ("bağlantı", "max_L uyuşmazlık/(bağlantı pps+1)", "evet + statik topoloji"),
 "isl_tx_only_ports": ("port durumu", "ISL portu: rx_pps=0 ve tx_pps>0 (anlık)", "evet + statik topoloji"),
 "isl_rx_pps_min": ("port durumu", "ISL portları min rx_pps", "evet + statik topoloji"),
 "isl_tx_pps_min": ("port durumu", "ISL portları min tx_pps", "evet + statik topoloji"),
 "switch_pps_max": ("anahtar", "anahtar başına Σ(rx+tx) pps: maks (anonim)", "evet"),
 "switch_pps_min": ("anahtar", "... min", "evet"), "switch_pps_std": ("anahtar", "... std", "evet"),
 "switch_traffic_entropy": ("anahtar", "anahtarlar arası trafik dağılımı entropisi (0-1)", "evet"),
 "switch_top_share": ("anahtar", "en yoğun anahtar payı", "evet"),
 "sum_pps_ratio_ref": ("geçmiş", "sum_pps / önceki 6 pencere medyanı", "evet (6 pencere tampon)"),
 "rx_mbps_ratio_ref": ("geçmiş", "Σrx_mbps / önceki 6 pencere medyanı", "evet (6 pencere tampon)"),
 "rx_mbps_cv6": ("geçmiş", "son 6 pencere Σrx_mbps değişim katsayısı", "evet (6 pencere tampon)"),
 "link_shift_l1": ("geçmiş", "Σ_L |bağlantı pps − önceki 6 pencere medyanı|", "evet (6 pencere + topoloji)"),
 "link_drop_max": ("geçmiş", "max_L (ref−x)/(ref+1)", "evet (6 pencere + topoloji)"),
 "link_rise_max": ("geçmiş", "max_L (x−ref)/(ref+1)", "evet (6 pencere + topoloji)"),
 "n_links_dropped": ("geçmiş", "pps'i ref'in yarısının altına düşen bağlantı sayısı", "evet (6 pencere + topoloji)"),
 "stalled_active_ports_15s": ("geçmiş", "geçmişte aktif olup 15 sn'dir paketsiz port sayısı", "evet (6 pencere)"),
 "isl_rx_silent_ports_15s": ("port durumu", "ISL portu: 15 sn'de rx paket farkı=0, tx>0 (kümülatif sayaç)", "evet (4 pencere + topoloji)"),
 "isl_rx_pkts_15s_min": ("port durumu", "ISL portları min 15 sn rx paket farkı", "evet (4 pencere + topoloji)"),
 "link_unreceived_pkts_15s_sum": ("bağlantı", "Σ_L karşı uca ulaşmayan paket (15 sn sayaç farkı)", "evet (4 pencere + topoloji)"),
 "link_unreceived_pkts_15s_max": ("bağlantı", "... bağlantı başına maks", "evet (4 pencere + topoloji)"),
}
miss = set(F) - set(DEF); assert not miss, miss

def auc(x, y):
    m = ~np.isnan(x); x, y = x[m], y[m]
    if y.sum() == 0 or (~y).sum() == 0: return np.nan
    r = rankdata(x); n1 = y.sum(); n0 = len(y) - n1
    return (r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)

normal = o[o.label == "NORMAL"]
med = o.groupby("experiment_id")["nonisl_pps_sum"].median()
probe_matched = [e for e in normal.experiment_id.unique() if med[e] >= 3.0]      # FAILURE deneylerinin arka plan (ping) düzeyi ~5 pps
print("probe-eslesmis NORMAL deneyleri:", probe_matched, "| probesiz:", sorted(set(normal.experiment_id) - set(probe_matched)))
nm = normal[normal.experiment_id.isin(probe_matched)]
cat = []
for c in F:
    def a_vs(label, ref, grp=None):
        d = pd.concat([o[(o.label == label) & ((o.experiment_id == grp) if grp else True)], ref])
        return auc(d[c].values.astype(float), (d.label == label).values)
    row = {"feature": c, "group": DEF[c][0], "definition": DEF[c][1], "realtime": DEF[c][2],
           "leakage": "yok (ham sayaç/hız; olay veya etiket kullanılmaz)"}
    row["avail_all"] = round(1 - o[c].isna().mean(), 3)
    for lab in ["NORMAL", "LOAD", "CONGESTION", "FAILURE"]:
        row["avail_" + lab] = round(1 - o.loc[o.label == lab, c].isna().mean(), 3)
    row["n_exp_full"] = int((o.groupby("experiment_id")[c].apply(lambda s: s.notna().all())).sum())
    row["auc_FAIL_vs_NORMAL_all"] = round(a_vs("FAILURE", normal), 3)
    row["auc_FAIL_vs_NORMAL_probe"] = round(a_vs("FAILURE", nm), 3)
    g = [a_vs("FAILURE", nm, e) for e in o[o.label == "FAILURE"].experiment_id.unique()]
    row["auc_FAIL_group_min"], row["auc_FAIL_group_max"] = round(np.nanmin(g), 3), round(np.nanmax(g), 3)
    rest = pd.concat([nm, o[o.label.isin(["LOAD", "CONGESTION"])]])             # FAILURE'a karşı diğer 3 sınıf
    row["auc_FAIL_vs_REST"] = round(a_vs("FAILURE", rest), 3)
    gr = [a_vs("FAILURE", rest, e) for e in o[o.label == "FAILURE"].experiment_id.unique()]
    row["auc_FAIL_vs_REST_group_min"], row["auc_FAIL_vs_REST_group_max"] = round(np.nanmin(gr), 3), round(np.nanmax(gr), 3)
    row["auc_LOAD_vs_NORMAL_probe"] = round(a_vs("LOAD", nm), 3)
    row["auc_CONG_vs_NORMAL_probe"] = round(a_vs("CONGESTION", nm), 3)
    sep = lambda a: abs(a - 0.5)
    consistent = (np.nanmin(g) >= 0.75) or (np.nanmax(g) <= 0.25)
    consistent_r = (np.nanmin(gr) >= 0.75) or (np.nanmax(gr) <= 0.25)
    if sep(row["auc_FAIL_vs_NORMAL_probe"]) >= 0.4 and consistent and sep(row["auc_FAIL_vs_REST"]) >= 0.4 and consistent_r:
        v = "GUVENILIR (FAILURE)"
    elif sep(row["auc_FAIL_vs_NORMAL_probe"]) >= 0.4 and consistent:
        v = "FAILURE-NORMAL ayirir, LOAD/CONGESTION ile karisir"
    elif sep(row["auc_FAIL_vs_NORMAL_all"]) >= 0.3 and sep(row["auc_FAIL_vs_NORMAL_probe"]) < 0.2:
        v = "KARISTIRICI (arka plan/probe farki)"
    elif max(sep(row["auc_LOAD_vs_NORMAL_probe"]), sep(row["auc_CONG_vs_NORMAL_probe"])) >= 0.4:
        v = "BILGILI (LOAD/CONGESTION)"
    else:
        v = "ZAYIF"
    if row["avail_all"] < 0.85:
        v += " + KISMI (gecmis eksik)"
    row["verdict"] = v
    cat.append(row)
cat = pd.DataFrame(cat)
cat.to_csv(os.path.join(D, "stage10_v4_ozellik_katalogu.csv"), index=False, mode="x")
pd.set_option("display.width", 250); pd.set_option("display.max_rows", 100)
print(cat[["feature", "group", "avail_all", "auc_FAIL_vs_NORMAL_all", "auc_FAIL_vs_NORMAL_probe", "auc_FAIL_group_min", "auc_FAIL_group_max", "auc_FAIL_vs_REST", "auc_FAIL_vs_REST_group_min",
           "auc_LOAD_vs_NORMAL_probe", "auc_CONG_vs_NORMAL_probe", "verdict"]].to_string())
print(cat.verdict.value_counts())
