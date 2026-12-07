"""Aşama 10 - v4 aday veri seti hazırlığı (YALNIZCA veri işleme; model eğitimi yok).

Akış:
  1) Doğrulanmış zaman aralıklarından anotasyon dosyası yazar (ham dosyalara dokunmaz).
  2) utils.dataset_labels.apply_annotations ile ham port CSV'sinden AYRI etiketli kopya üretir.
  3) 5 sn UTC pencerelerinde (port başına SON örnek, >=50 port) ağ düzeyi 13 sütunlu gözlem üretir.
     Pencere etiketi yalnızca penceredeki TÜM port satırları aynı etiketi taşıyorsa verilir; aksi UNKNOWN.
  4) Mevcut v3 (441 satır) dosyasını DEĞİŞTİRMEDEN yeni gözlemlerle birleştirip v4 aday dosyasını yazar.
Kullanım: ml/.venv/bin/python ml/build_v4_candidate.py [--selftest-v3]
"""
import csv
import datetime as dt
import os
import sys

import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from utils import dataset_labels as L  # noqa: E402

ACTIVE_MBPS = 0.2
WINDOW_SEC = 5
MIN_PORTS = 50
COLS = ["experiment_id", "window_start_utc", "label", "port_count", "switch_count", "active_port_count",
        "sum_rx_mbps", "sum_tx_mbps", "max_rx_mbps", "max_tx_mbps", "max_port_throughput_mbps",
        "link_down_port_count", "admin_down_port_count"]


def to_epoch(s):
    return L.parse_utc(s).timestamp()


def iso(b):
    return dt.datetime.fromtimestamp(b, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def aggregate_windows(raw_csv, labeled_csv=None, annotations=None):
    """Ham port CSV -> pencere satırları (+ denetim sütunları). Etiket labeled_csv'den (varsa) gelir."""
    d = pd.read_csv(raw_csv)
    d["_t"] = d["timestamp_utc"].map(to_epoch)
    d["_b"] = (d["_t"] // WINDOW_SEC * WINDOW_SEC).astype(int)
    if labeled_csv:
        lab = pd.read_csv(labeled_csv)
        assert len(lab) == len(d) and (lab["timestamp_utc"].values == d["timestamp_utc"].values).all()
        d["_label"] = lab["label"].values
    else:
        d["_label"] = d["label"]
    rows = []
    for b, g in d.groupby("_b", sort=True):
        last = g.sort_values("_t").groupby(["dpid", "port_no"], sort=False).tail(1)
        # hız alanı boş olan (ölçülemeyen) örnek atlanır; uydurma yok
        ok = last.dropna(subset=["rx_mbps", "tx_mbps", "throughput_mbps"])
        labels = set(g["_label"])
        label = labels.pop() if len(labels) == 1 else L.UNKNOWN
        fit = True
        if annotations is not None and label != L.UNKNOWN:
            # v3 kuralı: 5 sn'lik pencerenin TAMAMI doğrulanmış aralığa sığmalı
            fit = any(a["experiment_id"] == g["experiment_id"].iloc[0] and a["label"] == label
                      and a["start"].timestamp() <= b and b + WINDOW_SEC <= a["end"].timestamp() for a in annotations)
            if not fit:
                label = L.UNKNOWN
        rows.append({
            "experiment_id": g["experiment_id"].iloc[0], "window_start_utc": iso(b), "label": label,
            "port_count": len(ok), "switch_count": ok["dpid"].nunique(),
            "active_port_count": int((ok["throughput_mbps"] > ACTIVE_MBPS).sum()),
            "sum_rx_mbps": ok["rx_mbps"].sum(), "sum_tx_mbps": ok["tx_mbps"].sum(),
            "max_rx_mbps": ok["rx_mbps"].max(), "max_tx_mbps": ok["tx_mbps"].max(),
            "max_port_throughput_mbps": ok["throughput_mbps"].max(),
            "link_down_port_count": int((ok["link_up"] == 0).sum()),
            "admin_down_port_count": int((ok["admin_up"] == 0).sum()),
            # denetim sütunları (aday CSV'ye yazılmaz)
            "_raw_rows_in_window": len(g), "_isl_down_ports": int((ok["isl_port"] == 0).sum()),
            "_labels_in_window": "|".join(sorted(set(g["_label"]))), "_window_fits_annotation": fit,
            "_min_sample_interval_start_utc": iso(float((last["_t"] - last["interval_sec"].fillna(WINDOW_SEC)).min())),
        })
    return pd.DataFrame(rows)


def selftest_v3():
    """Aynı toplama kodunun v3'ün bilinen satırlarını birebir yeniden üretip üretmediğini sınar."""
    base = os.path.join(ROOT, "datasets", "stage9_v3_experiments")
    v3 = pd.read_csv(os.path.join(ROOT, "datasets", "stage9_ag_duzeyi_v3.csv"))
    total = mism = 0
    for exp in sorted(v3["experiment_id"].unique()):
        p = os.path.join(base, exp + "_port.csv")
        if not os.path.exists(p):
            continue
        w = aggregate_windows(p)
        ref = v3[v3["experiment_id"] == exp].set_index("window_start_utc")
        w = w.set_index("window_start_utc")
        common = ref.index.intersection(w.index)
        for c in COLS[3:]:
            bad = int(((ref.loc[common, c] - w.loc[common, c]).abs() > 1e-5).sum())
            mism += bad
        total += len(common)
        print("%-34s ref=%2d bulunan=%2d uyusmazlik_sutun_toplam=%d" % (exp, len(ref), len(common), mism))
    print("v3 kendi kendine sinama: karsilastirilan satir=%d, uyusmazlik=%d" % (total, mism))
    return mism == 0 and total > 0


MARGIN = 3  # sn; v3 ile aynı kural: başlangıç +3 sn, bitiş -3 sn (elle işlem belirsizliği payı)
V4 = os.path.join(ROOT, "datasets", "stage10_v4_manual")


def read_ts(name):
    """'anahtar=ISO' veya yalnızca ISO içeren küçük zaman dosyasından UTC döner."""
    return L.parse_utc(open(os.path.join(V4, name)).read().strip().split("=")[-1])


def fmt(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def plan_annotations():
    """Gerçek deney zamanlarından anotasyon aralıkları (id, start, end, label, kanıt, not)."""
    sec = lambda n: dt.timedelta(seconds=n)
    out = []
    a, b = read_ts("v4_pair01_load_load_start.txt"), read_ts("v4_pair01_load_load_end.txt")
    out.append(("v4_pair01", a + sec(MARGIN), b - sec(MARGIN), L.LOAD, "traffic_generator",
                "nc TCP yuk %s-%s UTC; alicida olculen 18112500 bayt/50 sn = 2.898 Mbps; ping 75/75 yanit; tc/limit yok"
                % (fmt(a), fmt(b))))
    a, b = read_ts("v4_pair01_congestion_limit_start.txt"), read_ts("v4_pair01_congestion_limit_end.txt")
    out.append(("v4_pair01", a + sec(MARGIN), b - sec(MARGIN), L.CONGESTION, "drop_counters",
                "tc TBF 1 Mbit (limit %s-%s UTC); tc dropped=101 paket; alicida 6112500 bayt/50 sn = 0.978 Mbps; "
                "ping ort. RTT 96.5 ms (taban ~5 ms), 74/75 yanit" % (fmt(a), fmt(b))))
    for t, last_isl0 in (("v4_fail_t2_retry1", None), ("v4_fail_t3", None)):
        d, u = read_ts(t + "_down.txt"), read_ts(t + "_up.txt")
        out.append((t, d + sec(MARGIN), u - sec(MARGIN), L.FAILURE, "physical_link_down",
                    "GNS3 manuel Suspend/Resume; down=%s up=%s UTC (operator kaydi); Controller LINK_FAILURE confirmed, "
                    "LINK_UP, FAILBACK_COMPLETE (events.txt); collector isl_port=0 gecisi" % (fmt(d), fmt(u))))
    # v4_fail_t1: Resume zamani kaydi YOK. Kanitlanabilir ust sinir: collector'in Controller durumundan yazdigi
    # isl_port=0 olan SON port ornegi (link o ana kadar kesinlikle down). Daha sonrasi UNKNOWN.
    d = read_ts("v4_fail_t1_down.txt")
    raw = pd.read_csv(os.path.join(V4, "v4_fail_t1_port.csv"))
    last_down = raw[raw["isl_port"] == 0]["timestamp_utc"].map(to_epoch).max()
    end = dt.datetime.fromtimestamp(last_down, dt.timezone.utc)
    out.append(("v4_fail_t1", d + sec(MARGIN), end, L.FAILURE, "physical_link_down",
                "GNS3 manuel Suspend; down=%s UTC (operator); Resume zamani KAYITLI DEGIL -> bitis, collector'in "
                "isl_port=0 gozledigi son ornek (%s) ile sinirlandi; Controller LINK_FAILURE confirmed (events.txt)"
                % (fmt(d), end.strftime("%H:%M:%S.%f")[:-3] + "Z")))
    return out


def write_annotations(path, plan):
    with open(path, "x", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(L.ANNOTATION_COLUMNS)
        for eid, a, b, lab, ev, note in plan:
            ts = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S") + (".%03dZ" % (t.microsecond // 1000) if t.microsecond else "Z")
            w.writerow([eid, ts(a), ts(b), lab, ev, note])


def main():
    os.makedirs(os.path.join(V4, "labeled"), exist_ok=True)
    ann = os.path.join(V4, "annotations_v4.csv")
    write_annotations(ann, plan_annotations())
    stats, parts = {}, []
    for exp in ("v4_pair01", "v4_fail_t1", "v4_fail_t2_retry1", "v4_fail_t3"):      # v4_fail_t2 GECERSIZ: islenmez
        raw = os.path.join(V4, exp + "_port.csv")
        lab = os.path.join(V4, "labeled", exp + "_port_labeled.csv")
        stats[exp] = L.apply_annotations(raw, ann, lab)
        w = aggregate_windows(raw, lab, L.load_annotations(ann))
        w["experiment_id"] = exp
        parts.append(w)
    allw = pd.concat(parts, ignore_index=True)
    allw.to_csv(os.path.join(V4, "labeled", "v4_new_windows_all_with_unknown.csv"), index=False, mode="x")
    for e, s in stats.items():
        print(e, s)
    print(allw.groupby(["experiment_id", "label"]).size())
    merge(allw)


def merge(allw):
    """v3 (441) DEĞİŞTİRİLMEDEN + yeni etiketli (>=50 port) pencereler -> v4 aday. Var olan dosyanın üzerine yazmaz."""
    v3_path = os.path.join(ROOT, "datasets", "stage9_ag_duzeyi_v3.csv")
    out_path = os.path.join(ROOT, "datasets", "stage10_ag_duzeyi_v4_aday.csv")
    v3 = pd.read_csv(v3_path)
    new = allw[(allw["label"] != L.UNKNOWN) & (allw["port_count"] >= MIN_PORTS)]
    dropped = allw[(allw["label"] != L.UNKNOWN) & (allw["port_count"] < MIN_PORTS)]
    assert not len(dropped), dropped
    assert not set(new["experiment_id"]) & set(v3["experiment_id"]), "deney kimligi cakismasi"
    new = new[COLS].copy()
    for c in COLS[3:]:
        new[c] = new[c].astype(v3[c].dtype)
    # v3 satırları ham metin olarak aynen yazılır (sayı biçimi değişmesin)
    with open(v3_path, newline="", encoding="utf-8") as f:
        v3_lines = f.read().splitlines()
    with open(out_path, "x", newline="", encoding="utf-8") as f:
        f.write("\n".join(v3_lines) + "\n")
        new.to_csv(f, index=False, header=False, lineterminator="\n", float_format="%.6f")
    print("yazildi:", out_path, "v3=%d yeni=%d" % (len(v3), len(new)))


if __name__ == "__main__":
    if "--selftest-v3" in sys.argv:
        sys.exit(0 if selftest_v3() else 1)
    main()

