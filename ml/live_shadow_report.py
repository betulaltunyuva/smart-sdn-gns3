#!/usr/bin/env python3
"""Aşama 10 canlı doğrulama: CatBoost v4 SHADOW tahminlerini GERÇEK deney kayıtlarıyla karşılaştırır (ÇEVRİMDIŞI).

Ağa/Docker'a/Controller'a dokunmaz; yalnızca dosya okur. Gerçek etiket, deney kaydındaki işaretlerden
(utils.experiment_record plan-annotations -> annotations.csv) gelir; model tahmini ASLA etiket olarak kullanılmaz.

  python3 ml/live_shadow_report.py <DENEY_ID> [--jsonl logs/ai_predictions_v4.jsonl] [--out-dir ml/results/live_v4]

Çıktı (ml/results/live_v4/<ID>/): predictions.jsonl (yalnız deney aralığındaki pencereler), report.json, report.txt
Pencere [w, w+5) yalnızca tamamen etiketli aralığın içindeyse değerlendirilir; geçiş pencereleri "aralık dışı" sayılır.
"""
import argparse
import collections
import csv
import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W = 5
CLASSES = ["NORMAL", "LOAD", "CONGESTION", "FAILURE"]


def ts(s):
    return datetime.datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp()


def jsonl(p):
    out = []
    if not os.path.isfile(p):
        return out
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("exp_id")
    ap.add_argument("--jsonl", default=os.path.join(ROOT, "logs", "ai_predictions_v4.jsonl"))
    ap.add_argument("--root", default=os.path.join(ROOT, "datasets", "manual_runs"))
    ap.add_argument("--events", default=None, help="olay günlüğü (varsayılan: <root>/_raw/<ID>.events.jsonl)")
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "ml", "results", "live_v4"))
    a = ap.parse_args(argv)
    d = os.path.join(a.root, a.exp_id)
    meta = json.load(open(os.path.join(d, "meta.json"), encoding="utf-8"))
    marks = {m["event"]: m["t_utc"] for m in jsonl(os.path.join(d, "marks.jsonl")) if m["event"] != "note"}
    if "exp_start" not in marks or "exp_end" not in marks:
        sys.exit("exp_start/exp_end işareti yok; önce işaretleri kaydedin")
    ann_p = os.path.join(d, "annotations.csv")
    if not os.path.isfile(ann_p):
        sys.exit("annotations.csv yok; önce: python3 -m utils.experiment_record plan-annotations %s" % a.exp_id)
    ann = list(csv.DictReader(open(ann_p, encoding="utf-8")))
    truth = [(ts(r["start_utc"]), ts(r["end_utc"]), r["label"]) for r in ann]
    t0, t1 = ts(marks["exp_start"]), ts(marks["exp_end"])

    rows = [r for r in jsonl(a.jsonl) if t0 - W <= ts(r["window_start_utc"]) <= t1]
    rows.sort(key=lambda r: r["window_start_utc"])
    outd = os.path.join(a.out_dir, a.exp_id)
    os.makedirs(outd, exist_ok=True)
    with open(os.path.join(outd, "predictions.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    conf = collections.defaultdict(collections.Counter)      # gerçek -> tahmin
    outside = collections.Counter()
    unavailable = collections.Counter()
    lat, timeline = [], []
    for r in rows:
        w = ts(r["window_start_utc"])
        pred = r.get("predicted_label") or "UNKNOWN"
        if r.get("status") != "ok":
            unavailable[r.get("reason", "")[:50]] += 1
        if r.get("inference_ms") is not None:
            lat.append(r["inference_ms"])
        true = next((l for a_, b_, l in truth if w >= a_ and w + W <= b_), None)
        timeline.append((r["window_start_utc"], true or "-", pred, r.get("model_label"),
                         None if r.get("confidence") is None else round(r["confidence"], 3), r.get("status")))
        if true is None:
            outside[pred] += 1
        else:
            conf[true][pred] += 1
    summary = {}
    for true, c in conf.items():
        n = sum(c.values())
        ok = c.get(true, 0)
        summary[true] = {"windows": n, "correct": ok, "accuracy": round(ok / n, 4) if n else None, "predicted": dict(c)}
    lat_s = sorted(lat)
    rep = {"experiment_id": a.exp_id, "type": meta.get("type"), "ground_truth_source": "marks.jsonl -> annotations.csv",
           "annotated_intervals": [{"start": x, "end": y, "label": l} for x, y, l in
                                   [(r["start_utc"], r["end_utc"], r["label"]) for r in ann]],
           "n_prediction_windows": len(rows), "labeled_windows": sum(sum(c.values()) for c in conf.values()),
           "per_true_class": summary, "outside_labeled_interval_predictions": dict(outside),
           "unavailable_windows": dict(unavailable),
           "inference_ms": {"n": len(lat), "median": lat_s[len(lat_s) // 2] if lat_s else None,
                            "p95": lat_s[int(len(lat_s) * 0.95) - 1] if lat_s else None, "max": lat_s[-1] if lat_s else None},
           "rule_confirmed_failure_windows": sum(1 for r in rows if r.get("rule_confirmed_failure")),
           "model_agrees_with_rule_false": sum(1 for r in rows if r.get("model_agrees_with_rule") is False)}
    # FAILURE deneyleri: Recovery/Failback olayları (SDN_EVENT_LOG ile yazılan olay günlüğünden; salt okunur)
    ev_p = a.events or os.path.join(a.root, "_raw", a.exp_id + ".events.jsonl")
    if os.path.isfile(ev_p):
        keep = ("LINK_DOWN", "LINK_FAILURE", "LINK_UP", "PORT_FAILED", "PORT_RECOVERED", "ALTERNATIVE_PATH", "NO_ALTERNATIVE_PATH",
                "RECOVERY_REQUEST", "FLOW_INSTALL_START", "PATH_ACTIVE", "FAILBACK_PENDING", "FAILBACK_START", "FAILBACK_COMPLETE")
        evs = [(e["t_utc"], e["event"]) for e in jsonl(ev_p) if e.get("event") in keep and t0 <= e.get("t_epoch", 0) <= t1 + 90]
        rep["controller_events"] = evs
    json.dump(rep, open(os.path.join(outd, "report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    lines = ["Deney %s (%s)  pencere=%d  etiketli=%d" % (a.exp_id, meta.get("type"), len(rows), rep["labeled_windows"]), ""]
    for true in CLASSES:
        if true in summary:
            s = summary[true]
            lines.append("GERÇEK %-10s doğru %d/%d (%.1f%%)  tahmin dağılımı: %s" % (
                true, s["correct"], s["windows"], 100 * (s["accuracy"] or 0), s["predicted"]))
    lines += ["Aralık dışı (geçiş/ön/son) tahminler: %s" % dict(outside), "UNKNOWN/unavailable nedenleri: %s" % dict(unavailable),
              "Gecikme ms: %s" % rep["inference_ms"], "Kural-onaylı FAILURE pencere: %d; model/kural uyuşmazlığı: %d" % (
                  rep["rule_confirmed_failure_windows"], rep["model_agrees_with_rule_false"]), ""]
    if "controller_events" in rep:
        lines.append("Controller olayları (Recovery/Failback doğrulaması için):")
        lines += ["  %s %s" % e for e in rep["controller_events"]]
        lines.append("")
    lines.append("pencere (UTC)         gerçek      tahmin      model_etiketi  güven  durum")
    for t, tr, pr, ml, cf, st in timeline:
        lines.append("%s %-11s %-11s %-13s %-6s %s" % (t, tr, pr, ml, cf, st))
    txt = "\n".join(lines)
    open(os.path.join(outd, "report.txt"), "w", encoding="utf-8").write(txt + "\n")
    print(txt)
    print("\nKaydedildi: %s" % outd)


if __name__ == "__main__":
    main()
