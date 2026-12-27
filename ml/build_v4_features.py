"""Aşama 10 - v4 için ek özellikler (YALNIZCA çevrimdışı özellik mühendisliği; model eğitimi yok).

Girdi : datasets/stage10_ag_duzeyi_v4_aday.csv (479 gözlem, DEĞİŞTİRİLMEZ) + ham port CSV'leri (27 deney)
Çıktı : datasets/stage10_ag_duzeyi_v4_ozellikli_aday.csv  (13 sütun + yeni özellikler; boş = ölçülemedi, doldurulmaz)
        datasets/stage10_v4_ozellik_denetim.csv          (YALNIZ ANALİZ: kontrolcü fazı, isl_port durumu; model girdisi DEĞİL)
        datasets/stage10_v4_ozellik_katalogu.csv          (özellik başına tanım, gerçek zaman, kullanılabilirlik, ayrışma)
        datasets/stage10_controller_timeline_recovered.csv (state_*.json içindeki ZAMAN DAMGALI olaylar; yalnız denetim)

Kurallar:
  * Her özellik yalnızca PORT_METRICS yükündeki alanlardan (dpid, port_no, rx/tx_packets, rx/tx_bytes_per_sec,
    rx/tx_pps, rx/tx_mbps, link_up, admin_up) ve STATİK topolojiden (4 anahtar, 4 ISL bağlantısı) hesaplanır.
  * Geçmiş özellikler yalnızca ÖNCEKİ pencerelerden (nedensel); eksik geçmişte NaN (doldurma yok).
  * Controller olayları (LINK_FAILURE, LINK_DOWN, PORT_FAILED...) ve isl_port sütunu model özelliği DEĞİLDİR.
Kullanım: ml/.venv/bin/python ml/build_v4_features.py
"""
import glob
import io
import json
import os
import sys
import datetime as dt

import numpy as np
import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
D = os.path.join(ROOT, "datasets")
V3, V4 = os.path.join(D, "stage9_v3_experiments"), os.path.join(D, "stage10_v4_manual")
W = 5
HIST = 6                       # ref. için önceki pencere sayısı (30 sn)
CNT_BACK = 3                   # sayaç farkı penceresi (15 sn)

# ---- statik topoloji (state_*.json 'links' ve 'switches[].isl_ports' ile 27 deneyin hepsinde tutarlı) ----
LINKS = [(("8f46", 4), ("ae4b", 6)), (("ae4b", 7), ("c544", 6)), (("3841", 4), ("8f46", 17)), (("3841", 6), ("c544", 7))]
ISL = {p for l in LINKS for p in l}
HOSTS_DOC = {("3841", 18), ("8f46", 18)}   # yalnız belgeleme; özellikler ana makine portunu kullanmaz

SRC = {e: os.path.join(D, "port_metrics.csv") for e in
       ["stage9_normal_t1", "stage9_load_t2", "stage9_congestion_t1", "stage9_failure_t1"]}
for e in ["normal_t2", "normal_t3", "congestion_t3", "failure_t3_retry1", "s98_load_t3_retry2", "s98_load_t4", "s98_load_t5"]:
    SRC[e] = os.path.join(D, e + "_port.csv")
for p in glob.glob(os.path.join(V3, "*_port.csv")):
    SRC[os.path.basename(p)[:-9]] = p
for e in ["v4_pair01", "v4_fail_t1", "v4_fail_t2_retry1", "v4_fail_t3"]:
    SRC[e] = os.path.join(V4, e + "_port.csv")

FIELDS = ["rx_pps", "tx_pps", "rx_bytes_per_sec", "tx_bytes_per_sec", "rx_mbps", "tx_mbps",
          "rx_packets", "tx_packets", "link_up", "admin_up", "isl_port"]   # isl_port YALNIZ denetim (özellikte kullanılmaz)


def epoch(s):
    return pd.to_datetime(s, utc=True, format="ISO8601").map(lambda t: t.timestamp())


def read_raw(path, exps):
    txt = open(path, "rb").read().replace(b"\0", b"")        # bozuk (NUL) bayt: düzeltilmez, yalnız atılır
    df = pd.read_csv(io.BytesIO(txt), on_bad_lines="skip", low_memory=False)
    return df[df["experiment_id"].isin(exps)].copy()


def frame_to_panel(last, port_order):
    """Her (kova, port) için SON örneği içeren satırlardan {kova: {alan: (N,) dizi}}; <50 ölçülü port olan kova atılır.
    Saf fonksiyon: sentetik veriyle de test edilir. `last` sütunları: _b, _k, port_no + FIELDS."""
    idx = {p: i for i, p in enumerate(port_order)}
    panel = {}
    for b, gb in last.groupby("_b"):
        arrs = {f: np.full(len(port_order), np.nan) for f in FIELDS}
        for k, pn, *vals in zip(gb["_k"], gb["port_no"].astype(int), *[gb[f] for f in FIELDS]):
            i = idx[(k, pn)]
            for f, v in zip(FIELDS, vals):
                arrs[f][i] = v
        ok = ~np.isnan(arrs["rx_mbps"]) & ~np.isnan(arrs["tx_mbps"])    # v3 toplama kuralı: hızı ölçülemeyen port yok
        if ok.sum() < 50:
            continue
        for f in FIELDS:
            arrs[f] = np.where(ok, arrs[f], np.nan)
        panel[int(b)] = arrs
    return panel


def build_panels():
    """deney -> {bucket_epoch: {alan: (59,) dizi}} ; port sırası sabit."""
    panels, port_order = {}, None
    by_path = {}
    for e, p in SRC.items():
        by_path.setdefault(p, []).append(e)
    for path, exps in by_path.items():
        raw = read_raw(path, exps)
        raw["_t"] = epoch(raw["timestamp_utc"])
        raw["_b"] = (raw["_t"] // W * W).astype(int)
        raw["_k"] = raw["dpid_hex"].str[-4:]
        for e in exps:
            g = raw[raw["experiment_id"] == e]
            last = g.sort_values("_t").groupby(["_b", "_k", "port_no"], sort=False).tail(1)
            order = sorted(set(zip(last["_k"], last["port_no"].astype(int))))
            if port_order is None:
                port_order = order
            assert order == port_order, "port kümesi deneyler arasında farklı: %s" % e
            panel = frame_to_panel(last, port_order)
            panels[e] = panel
    return panels, port_order


def _stat(x, fn):
    x = x[~np.isnan(x)]
    return fn(x) if len(x) else np.nan

""" Bunlar aktif port sayısı, toplam alış ve gönderiş hızları,
    maksimum alış ve gönderiş hızları, maksimum port trafik hızı, 
    bağlantısı kapalı port sayısı ve yönetimsel olarak kapalı port sayısıdır."""

""" Bu gelişmiş özellikler arasında paket boyutları, saniyelik paket sayıları,
 bağlantıların iki ucundaki trafik farklılıkları, switchler arasındaki trafik dağılımları 
 ve geçmiş zaman pencerelerine göre meydana gelen değişimler bulunmaktadır. """
 
def window_features(panel, b, order):
    """Tek pencere için özellik sözlüğü. Eksik girdi -> NaN (uydurma yok)."""
    cur = panel[b]
    idx = {p: i for i, p in enumerate(order)}
    isl_i = [idx[p] for p in sorted(ISL)]
    non_i = [i for i in range(len(order)) if i not in set(isl_i)]
    link_i = [(idx[a], idx[c]) for a, c in LINKS]
    sw_of = np.array([k for k, _ in order])
    f = {}
    ns = lambda a: np.nansum(a)
    rxp, txp, rxB, txB = cur["rx_pps"], cur["tx_pps"], cur["rx_bytes_per_sec"], cur["tx_bytes_per_sec"]
    sum_rxp, sum_txp = ns(rxp), ns(txp)
    div = lambda a, b_: a / b_ if b_ and b_ > 0 else np.nan
    # --- A: paket hızı / boyut / korunum ---
    f["sum_rx_pps"], f["sum_tx_pps"], f["sum_pps"] = sum_rxp, sum_txp, sum_rxp + sum_txp
    f["max_pps"] = _stat(rxp + txp, np.max)              # eğitimdeki ext tanımıyla aynı (port başına rx+tx)
    f["rx_tx_pps_asym"] = div(sum_rxp - sum_txp, sum_rxp + sum_txp)
    f["rx_tx_bytes_asym"] = div(ns(rxB) - ns(txB), ns(rxB) + ns(txB))
    f["mean_rx_pkt_bytes"] = div(ns(rxB), sum_rxp)
    f["mean_tx_pkt_bytes"] = div(ns(txB), sum_txp)
    f["isl_mean_pkt_bytes"] = div(ns(rxB[isl_i]) + ns(txB[isl_i]), ns(rxp[isl_i]) + ns(txp[isl_i]))
    f["nonisl_mean_pkt_bytes"] = div(ns(rxB[non_i]) + ns(txB[non_i]), ns(rxp[non_i]) + ns(txp[non_i]))
    isl_pps, non_pps = ns(rxp[isl_i]) + ns(txp[isl_i]), ns(rxp[non_i]) + ns(txp[non_i])
    f["isl_pps_sum"], f["nonisl_pps_sum"] = isl_pps, non_pps
    f["isl_to_nonisl_pps_ratio"] = div(isl_pps, non_pps)           # yol uzunluğu vekili (her paket ISL'den h kez geçer)
    # --- L: bağlantı (iki uç) özellikleri ---
    lp, mm, mr = [], [], []
    for a, c in link_i:
        tr = (rxp[a] + txp[a] + rxp[c] + txp[c]) / 2
        mis = abs(txp[a] - rxp[c]) + abs(txp[c] - rxp[a])
        lp.append(tr); mm.append(mis); mr.append(mis / (tr + 1.0))
    lp, mm, mr = np.array(lp), np.array(mm), np.array(mr)
    f["link_pps_max"], f["link_pps_min"], f["link_pps_std"] = _stat(lp, np.max), _stat(lp, np.min), _stat(lp, np.std)
    f["link_top_share"] = div(_stat(lp, np.max), np.nansum(lp))
    f["n_links_pps_gt1"] = int((lp > 1.0).sum()) if not np.isnan(lp).any() else np.nan
    f["link_mismatch_sum_pps"], f["link_mismatch_max_pps"] = np.nansum(mm), _stat(mm, np.max)
    f["link_mismatch_ratio_max"] = _stat(mr, np.max)
    f["isl_tx_only_ports"] = int(((rxp[isl_i] == 0) & (txp[isl_i] > 0)).sum())
    f["isl_rx_pps_min"], f["isl_tx_pps_min"] = _stat(rxp[isl_i], np.min), _stat(txp[isl_i], np.min)
    # --- S: anahtar bazlı (anonim; dpid'e bağlı değil) ---
    swp = np.array([np.nansum((rxp + txp)[sw_of == k]) for k in sorted(set(sw_of))])
    f["switch_pps_max"], f["switch_pps_min"], f["switch_pps_std"] = swp.max(), swp.min(), swp.std()
    pr = swp / swp.sum() if swp.sum() > 0 else None
    f["switch_traffic_entropy"] = float(-(pr[pr > 0] * np.log(pr[pr > 0])).sum() / np.log(len(swp))) if pr is not None else np.nan
    f["switch_top_share"] = float(pr.max()) if pr is not None else np.nan
    # --- H: geçmiş (nedensel) ---
    prev = [panel.get(b - W * k) for k in range(1, HIST + 1)]
    have6 = all(p is not None for p in prev)
    nan = np.nan
    keys = ["sum_pps_ratio_ref", "rx_mbps_ratio_ref", "rx_mbps_cv6", "link_shift_l1", "link_drop_max", "link_rise_max",
            "n_links_dropped", "stalled_active_ports_15s"]
    for k in keys:
        f[k] = nan
    cnt_ok = panel.get(b - W * CNT_BACK) is not None
    for k in ["isl_rx_silent_ports_15s", "link_unreceived_pkts_15s_sum", "link_unreceived_pkts_15s_max", "isl_rx_pkts_15s_min"]:
        f[k] = nan
    if cnt_ok:
        old = panel[b - W * CNT_BACK]
        drx, dtx = cur["rx_packets"] - old["rx_packets"], cur["tx_packets"] - old["tx_packets"]
        if not ((drx < 0).any() or (dtx < 0).any()):                # sayaç sıfırlanması: eksik say
            f["isl_rx_silent_ports_15s"] = int(((drx[isl_i] == 0) & (dtx[isl_i] > 0)).sum())
            f["isl_rx_pkts_15s_min"] = _stat(drx[isl_i], np.min)
            un = [max(0.0, dtx[a] - drx[c]) + max(0.0, dtx[c] - drx[a]) for a, c in link_i]
            f["link_unreceived_pkts_15s_sum"], f["link_unreceived_pkts_15s_max"] = float(np.nansum(un)), _stat(np.array(un), np.max)
    if have6:
        ref_pps = np.array([ns(p["rx_pps"]) + ns(p["tx_pps"]) for p in prev])
        f["sum_pps_ratio_ref"] = div(sum_rxp + sum_txp, np.median(ref_pps))
        ref_rx = np.array([ns(p["rx_mbps"]) for p in prev])
        f["rx_mbps_ratio_ref"] = div(ns(cur["rx_mbps"]), np.median(ref_rx))
        ser = np.append(ref_rx[::-1][-5:], ns(cur["rx_mbps"]))
        f["rx_mbps_cv6"] = div(ser.std(), ser.mean())
        ref_l = np.array([[(p["rx_pps"][a] + p["tx_pps"][a] + p["rx_pps"][c] + p["tx_pps"][c]) / 2 for a, c in link_i] for p in prev])
        med = np.median(ref_l, axis=0)
        f["link_shift_l1"] = float(np.nansum(np.abs(lp - med)))
        f["link_drop_max"] = _stat((med - lp) / (med + 1.0), np.max)
        f["link_rise_max"] = _stat((lp - med) / (med + 1.0), np.max)
        f["n_links_dropped"] = int(((lp < 0.5 * med) & (med > 1.0)).sum())
        if cnt_ok and np.isfinite(f["isl_rx_silent_ports_15s"]):
            act = np.mean([np.nan_to_num(p["rx_pps"] + p["tx_pps"]) for p in prev[3:6]], axis=0) > 0.3
            f["stalled_active_ports_15s"] = int((act & (np.nan_to_num(drx) + np.nan_to_num(dtx) == 0)).sum())
    return f


KEEP_EXPS = set()


def recover_timeline():
    """state_*.json 'events[].t' (epoch) -> zaman damgalı Controller olayları (yalnız denetim)."""
    rows = []
    for p in sorted(glob.glob(os.path.join(V3, "*state*.json")) + glob.glob(os.path.join(V4, "*state*.json"))
                    + glob.glob(os.path.join(D, "*state*.json"))):
        name = os.path.basename(p)
        exp = name.split("_state_")[0] if "_state_" in name else name
        if exp.startswith("v4_pair01"):
            exp = "v4_pair01"                       # load/congestion aynı Controller oturumu (tek grup)
        if exp not in KEEP_EXPS:                    # geçersiz v4_fail_t2 ve aday dışı deneyler alınmaz
            continue
        try:
            d = json.load(open(p))
        except (OSError, ValueError):
            continue
        for e in d.get("events", []):
            if e.get("event") in ("LINK_REMOVED", "LINK_DOWN", "LINK_FAILURE", "LINK_ADDED", "LINK_UP", "PORT_FAILED",
                                  "PORT_RECOVERED", "PATH_ACTIVE", "FAILBACK_PENDING", "FAILBACK_START", "FAILBACK_COMPLETE",
                                  "ALTERNATIVE_PATH", "CONTROLLER_STARTED"):
                rows.append({"experiment_id": exp, "state_file": name, "t_utc": dt.datetime.fromtimestamp(
                    e["t"], dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z", "source": e.get("source"),
                    "event": e.get("event"), "message": (e.get("message") or "")[:160]})
    t = pd.DataFrame(rows).drop_duplicates(["experiment_id", "t_utc", "event", "message"])
    return t.sort_values(["experiment_id", "t_utc"])


def main():
    v4 = pd.read_csv(os.path.join(D, "stage10_ag_duzeyi_v4_aday.csv"))
    panels, order = build_panels()
    feats = []
    for _, r in v4.iterrows():
        b = int(pd.Timestamp(r["window_start_utc"]).timestamp())
        feats.append(window_features(panels[r["experiment_id"]], b, order))
    F = pd.DataFrame(feats)
    out = pd.concat([v4.reset_index(drop=True), F], axis=1)
    out_path = os.path.join(D, "stage10_ag_duzeyi_v4_ozellikli_aday.csv")
    out.to_csv(out_path, index=False, mode="x", float_format="%.8g")
    print("yazildi", out_path, out.shape)
    KEEP_EXPS.update(v4["experiment_id"].unique())
    tl = recover_timeline()
    tl.to_csv(os.path.join(D, "stage10_controller_timeline_recovered.csv"), index=False, mode="x")
    print("zaman damgali olay satiri:", len(tl), "deney:", tl["experiment_id"].nunique())
    pd.to_pickle((panels, order), os.environ.get("V4_PANEL_CACHE", "/dev/null")) if os.environ.get("V4_PANEL_CACHE") else None


if __name__ == "__main__":
    main()
