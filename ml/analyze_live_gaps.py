#!/usr/bin/env python3
"""Aşama 10 - canlı UNKNOWN / eksik 5 sn'lik pencere analizi (ÇEVRİMDIŞI; yalnızca dosya okur).

1) v4live oturumunun tahmin günlüğünden eksik kovalar, geç kapanan pencereler ve 12 UNKNOWN etiketli pencerenin nedeni.
2) Önceden KAYDEDİLMİŞ gerçek port akışlarının (datasets/manual_runs/_raw/*_port.csv, ms zaman damgalı) düzeltilmiş
   LiveV4Features'tan yeniden geçirilmesi: doğal veri boşluklarının artık "olcum_yok" satırı olarak görünmesi.
   (Model çağrılmaz; kaydedilmemiş hiçbir tahmin üretilmez/gösterilmez.)
Çalıştırma: ml/.venv/bin/python ml/analyze_live_gaps.py   ->  ml/results/live_v4/eksik_pencere_analizi.json
"""
import csv, datetime, glob, json, os, sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "ml"))
from live_v4_features import LiveV4Features, load_meta, GAP_REASON
SESSION = "v4live_20261207T200520Z"
W = 5


def ts(s):
    s = s.replace("Z", "")
    f = "%Y-%m-%dT%H:%M:%S.%f" if "." in s else "%Y-%m-%dT%H:%M:%S"
    return datetime.datetime.strptime(s, f).replace(tzinfo=datetime.timezone.utc).timestamp()


def live_session():
    rows = [json.loads(l) for l in open(os.path.join(ROOT, "logs", "ai_predictions_v4_%s.jsonl" % SESSION)) if l.strip()]
    rows = [r for r in rows if "2026-12-07T20:06:00Z" <= r["window_start_utc"] <= "2026-12-07T20:26:00Z"]
    out = {"windows": len(rows), "missing_buckets": [], "late_windows": [], "unknown_labeled": []}
    for a, b in zip(rows, rows[1:]):
        d = ts(b["window_start_utc"]) - ts(a["window_start_utc"])
        if d != W:
            out["missing_buckets"] += [datetime.datetime.utcfromtimestamp(ts(a["window_start_utc"]) + W * k).strftime("%H:%M:%S")
                                       for k in range(1, int(d / W))]
    for r in rows:
        lag = ts(r["predicted_at_utc"]) - ts(r["window_start_utc"])
        if lag > 8:
            out["late_windows"].append({"window": r["window_start_utc"][11:19], "predicted_at": r["predicted_at_utc"][11:19], "lag_s": lag})
    gaps = [ts("2026-12-07T" + g + "Z") for g in out["missing_buckets"]]
    # 12 UNKNOWN etiketli NORMAL penceresi: neden (yalnızca kayıtlı alanlar + eksik kova konumundan çıkarım)
    for e in ("normal",):
        eid = "%s_%s_1" % (SESSION, e)
        pr = [json.loads(l) for l in open(os.path.join(ROOT, "ml/results/live_v4", eid, "predictions.jsonl"))]
        ann = list(csv.DictReader(open(os.path.join(ROOT, "datasets/manual_runs", eid, "annotations.csv"))))
        a0, a1 = ts(ann[0]["start_utc"]), ts(ann[0]["end_utc"])
        for r in pr:
            w = ts(r["window_start_utc"])
            if not (w >= a0 and w + W <= a1) or r["predicted_label"] != "UNKNOWN":
                continue
            if r["status"] != "ok":
                after = [g for g in gaps if g < w and w - g <= W * 6]
                cause = "veri_bosluğu_sonrasi_gecmis_eksik(kova %s eksik)" % datetime.datetime.utcfromtimestamp(after[0]).strftime("%H:%M:%S") if after else "isinma"
            else:
                cause = "dusuk_guven(%.3f<0.9; ham_etiket=%s)" % (r["confidence"], r["model_label"])
            out["unknown_labeled"].append({"window": r["window_start_utc"][11:19], "status": r["status"], "recorded_reason": r["reason"],
                                           "cause": cause, "predicted_at": r["predicted_at_utc"][11:19]})
    out["unknown_labeled_by_cause"] = dict(Counter(x["cause"].split("(")[0] for x in out["unknown_labeled"]))
    return out


def replay_port_csv(path, order):
    rows = list(csv.DictReader(open(path)))
    if not rows:
        return None
    live = LiveV4Features(order); out = []
    for r in rows:
        m = {"dpid": int(r["dpid"]), "port_no": int(r["port_no"]), "link_up": int(r["link_up"]) if r["link_up"] != "" else None,
             "admin_up": int(r["admin_up"]) if r["admin_up"] != "" else None}
        for k_csv, k in (("rx_bytes", "rx_bytes"), ("tx_bytes", "tx_bytes"), ("rx_packets", "rx_packets"), ("tx_packets", "tx_packets"),
                         ("rx_bytes_per_sec", "rx_bytes_per_sec"), ("tx_bytes_per_sec", "tx_bytes_per_sec"), ("rx_mbps", "rx_mbps"),
                         ("tx_mbps", "tx_mbps"), ("throughput_mbps", "throughput_mbps"), ("rx_pps", "rx_pps"), ("tx_pps", "tx_pps"),
                         ("packet_rate_pps", "packet_rate")):
            m[k] = float(r[k_csv]) if r[k_csv] != "" else None
        out += live.add(m, ts(r["timestamp_utc"]))
    out += live.close(ts(rows[-1]["timestamp_utc"]) + 10)
    c = Counter("gap" if x["reason"] == GAP_REASON else ("veri_boslugu" if "veri_boslugu" in x["reason"] else
                ("isinma" if "ısınma" in x["reason"] else x["status"])) for x in out)
    return {"rows": len(out), "by_kind": dict(c), "gap_buckets": [x["window_start_utc"][11:19] for x in out if x["reason"] == GAP_REASON]}


def main():
    order = load_meta(os.path.join(ROOT, "ml/models/catboost_v4.meta.json"))["features"]
    res = {"live_session": live_session(), "replay_recorded_port_streams": {}}
    for f in sorted(glob.glob(os.path.join(ROOT, "datasets/manual_runs/_raw/*_port.csv"))):
        try:
            r = replay_port_csv(f, order)
        except Exception as e:                      # bozuk/boş dosya: atla, uydurma yok
            r = {"error": str(e)[:80]}
        if r:
            res["replay_recorded_port_streams"][os.path.basename(f).replace("_port.csv", "")] = r
    json.dump(res, open(os.path.join(ROOT, "ml/results/live_v4/eksik_pencere_analizi.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps(res["live_session"], ensure_ascii=False, indent=1))
    for k, v in res["replay_recorded_port_streams"].items():
        print(k[:50].ljust(50), v)


if __name__ == "__main__":
    main()
