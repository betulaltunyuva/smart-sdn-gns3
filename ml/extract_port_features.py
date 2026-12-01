"""Aşama 10.4 - ham port kayıtlarından ek pencere özellikleri (v3 CSV'ye dokunmaz).

Her (deney, pencere) için v3 CSV'deki pencereler korunur; ek özellikler aynı 5 sn'lik
pencerenin port kayıtlarından ve YALNIZCA geçmiş örneklerden (önceki örnek ile fark) hesaplanır.
Sayaç sıfırlanması (negatif fark) ve boşluk (>7.5 sn) eksik sayılır, uydurulmaz.
Çıktı: ml/data/stage9_v3_ext_features.csv, ml/reports/feature_availability.md
"""
import csv, glob, sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import common as c

D = c.ROOT / "datasets"; V3 = D / "stage9_v3_experiments"
# deney -> ham port CSV (yerel; depoda yok)
SRC = {"stage9_normal_t1": D / "port_metrics.csv", "stage9_load_t2": D / "port_metrics.csv",
       "stage9_congestion_t1": D / "port_metrics.csv", "stage9_failure_t1": D / "port_metrics.csv"}
for e in ["normal_t2", "normal_t3", "congestion_t3", "failure_t3_retry1", "s98_load_t3_retry2", "s98_load_t4", "s98_load_t5"]:
    SRC[e] = D / f"{e}_port.csv"
for p in V3.glob("*_port.csv"):
    SRC[p.name[:-9]] = p
SKIPPED = []
CNT = ["rx_dropped", "tx_dropped", "rx_errors", "tx_errors", "rx_packets", "tx_packets"]


def ts(s):
    s = s.replace("Z", ""); f = "%Y-%m-%dT%H:%M:%S.%f" if "." in s else "%Y-%m-%dT%H:%M:%S"
    return datetime.strptime(s, f).replace(tzinfo=timezone.utc).timestamp()


def load_port_rows(exp, path, t0, t1):
    rows = []
    with open(path, newline="", errors="replace") as f:
        # NUL içeren (bozuk) satırlar atlanır ve sayılır; düzeltme/tahmin yapılmaz
        lines = (ln for ln in f if "\0" not in ln or SKIPPED.append(1))
        for r in csv.DictReader(l for l in lines if l is not None):
            if r["experiment_id"] != exp or None in r or r["timestamp_utc"] is None: continue
            t = ts(r["timestamp_utc"])
            if t0 - 30 <= t <= t1 + 5: rows.append((t, r))   # 30 sn geçmiş: ilk pencere için önceki örnek
    return rows


def extract(df):
    out = []
    for exp, g in df.groupby(c.GROUP):
        wins = sorted(int(ts(w)) for w in g[c.TIME])
        rows = load_port_rows(exp, SRC[exp], wins[0], wins[-1] + 5)
        per_port = defaultdict(list)
        for t, r in rows: per_port[(r["dpid"], r["port_no"])].append((t, r))
        for k in per_port: per_port[k].sort(key=lambda x: x[0])
        for w in wins:
            feat = defaultdict(float); n_delta = n_reset = n_missing = 0
            lat = []; loss = []; pps = []; txp = []; rxp = []
            for k, lst in per_port.items():
                idx = [i for i, (t, _) in enumerate(lst) if w <= t < w + 5]
                if not idx: continue
                i = idx[-1]; t, r = lst[i]
                pps.append(float(r["packet_rate_pps"] or 0)); rxp.append(float(r["rx_pps"] or 0)); txp.append(float(r["tx_pps"] or 0))
                if r["latency_ms"]: lat.append(float(r["latency_ms"]))
                if r["e2e_loss_percent"]: loss.append(float(r["e2e_loss_percent"]))
                if i == 0: n_missing += 1; continue
                tp, rp = lst[i - 1]
                if t - tp > 7.5: n_missing += 1; continue
                dpk = {cn: int(r[cn]) - int(rp[cn]) for cn in CNT}
                active = dpk["rx_packets"] > 0 or dpk["tx_packets"] > 0   # pencerede paket taşıyan port
                if min(dpk["tx_dropped"], dpk["rx_dropped"]) >= 0:
                    feat["act_tx_dropped_delta_sum" if active else "idle_tx_dropped_delta_sum"] += dpk["tx_dropped"]
                    feat["act_rx_dropped_delta_sum" if active else "idle_rx_dropped_delta_sum"] += dpk["rx_dropped"]
                for cn in CNT:
                    d = dpk[cn]
                    if d < 0:
                        if cn == CNT[0]: n_reset += 1
                        continue
                    feat[cn + "_delta_sum"] += d; feat[cn + "_delta_max"] = max(feat[cn + "_delta_max"], d)
                n_delta += 1
            row = {c.GROUP: exp, c.TIME: datetime.fromtimestamp(w, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "n_ports_with_delta": n_delta, "n_counter_reset": n_reset, "n_delta_missing": n_missing,
                   "sum_pps": sum(pps), "max_pps": max(pps) if pps else 0.0, "sum_rx_pps": sum(rxp), "sum_tx_pps": sum(txp),
                   "e2e_latency_n": len(lat), "e2e_latency_mean": float(np.mean(lat)) if lat else np.nan,
                   "e2e_loss_n": len(loss), "e2e_loss_mean": float(np.mean(loss)) if loss else np.nan}
            for extra in ("act_tx_dropped_delta_sum", "act_rx_dropped_delta_sum", "idle_tx_dropped_delta_sum", "idle_rx_dropped_delta_sum"):
                row[extra] = feat[extra] if n_delta else np.nan
            for cn in CNT:
                row[cn + "_delta_sum"] = feat[cn + "_delta_sum"] if n_delta else np.nan
                row[cn + "_delta_max"] = feat[cn + "_delta_max"] if n_delta else np.nan
            out.append(row)
    return pd.DataFrame(out)


if __name__ == "__main__":
    df = c.load(); ext = extract(df)
    m = df.merge(ext, on=[c.GROUP, c.TIME], how="left", validate="1:1")
    assert len(m) == 441 and m["sum_pps"].notna().all()
    (c.OUT / "data").mkdir(exist_ok=True); m.to_csv(c.OUT / "data" / "stage9_v3_ext_features.csv", index=False)
    print(m.shape, "NUL içeren atlanan satır:", len(SKIPPED))
