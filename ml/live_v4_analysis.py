#!/usr/bin/env python3
"""Aşama 10 - CatBoost v4 SHADOW dört gerçek canlı test: ÇEVRİMDIŞI analiz + sunum grafikleri.

YALNIZCA dosya okur (ml/results/live_v4, datasets/manual_runs, olay günlüğü); ağa/GNS3/Docker/Controller'a dokunmaz,
model eğitmez/değiştirmez, veri setine yazmaz. Gerçek etiket yalnız deney işaretlerinden (annotations.csv) gelir.
Etiketli ve etiketsiz (geçiş/ön/son) pencereler AYRI sayılır.

Çalıştırma:  ml/.venv/bin/python ml/live_v4_analysis.py
Çıktı: ml/results/live_v4/ozet_canli_test_metrikleri.json  +  ml/results/v4_presentation/live_tests/*.{png,pdf}, grafik_verileri/*.csv
"""
import csv
import datetime
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parent.parent
SESSION = "v4live_20261207T200520Z"
EXPS = ["normal", "load", "congestion", "failure"]
TYPES = {"normal": "NORMAL", "load": "LOAD", "congestion": "CONGESTION", "failure": "FAILURE"}
RUNS = ROOT / "datasets" / "manual_runs"
LIVE = ROOT / "ml" / "results" / "live_v4"
OUT = ROOT / "ml" / "results" / "v4_presentation" / "live_tests"
DATAOUT = OUT / "grafik_verileri"
EVENTS = RUNS / "_raw" / (SESSION + ".events.jsonl")
THRESH = 0.9
W = 5
CLASSES = ["NORMAL", "LOAD", "CONGESTION", "FAILURE"]
CCOL = {"NORMAL": "#257de0", "LOAD": "#f47230", "CONGESTION": "#00b894", "FAILURE": "#6a4ce2", "UNKNOWN": "#9e9e9e"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 13, "axes.titlesize": 16, "axes.labelsize": 14, "xtick.labelsize": 12, "ytick.labelsize": 12,
                     "legend.fontsize": 11, "axes.edgecolor": "#bbbbbb", "axes.labelcolor": INK, "text.color": INK,
                     "xtick.color": INK, "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False,
                     "savefig.dpi": 300, "font.family": "DejaVu Sans"})


def ts(s):
    s = s.replace("Z", "")
    fmt = "%Y-%m-%dT%H:%M:%S.%f" if "." in s else "%Y-%m-%dT%H:%M:%S"
    return datetime.datetime.strptime(s, fmt).replace(tzinfo=datetime.timezone.utc).timestamp()


def jl(p):
    return [json.loads(x) for x in open(p, encoding="utf-8") if x.strip()]


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


def save(fig, name):
    fig.savefig(OUT / (name + ".png"), dpi=300, bbox_inches="tight", facecolor="white")
    fig.savefig(OUT / (name + ".pdf"), bbox_inches="tight", facecolor="white")
    plt.close(fig)


def grid(ax, axis="y"):
    ax.grid(axis=axis, color=GRID, lw=0.8)
    ax.set_axisbelow(True)


def load_exp(e):
    eid = "%s_%s_1" % (SESSION, e)
    d = RUNS / eid
    marks = {m["event"]: m["t_utc"] for m in jl(d / "marks.jsonl")}
    ann = list(csv.DictReader(open(d / "annotations.csv", encoding="utf-8")))
    truth = [(ts(r["start_utc"]), ts(r["end_utc"]), r["label"]) for r in ann]
    preds = jl(LIVE / eid / "predictions.jsonl")
    ping = jl(d / "ping.jsonl")
    psum = json.load(open(d / "ping_summary.json"))
    return dict(eid=eid, marks=marks, truth=truth, preds=preds, ping=ping, psum=psum)


def classify(r, true):
    """Etiketli pencere için sonuç: dogru | yanlis | UNKNOWN_unavailable | UNKNOWN_dusuk_guven."""
    if r["status"] != "ok":
        return "UNKNOWN_unavailable"
    if r["predicted_label"] == "UNKNOWN":
        return "UNKNOWN_dusuk_guven"
    return "dogru" if r["predicted_label"] == true else "yanlis"


def analyse(X):
    rows = []
    for r in X["preds"]:
        w = ts(r["window_start_utc"])
        true = next((l for a, b, l in X["truth"] if w >= a and w + W <= b), None)
        rows.append((w, true, r))
    out = {"labeled": Counter(), "labeled_pred": Counter(), "unlabeled_pred": Counter(), "unlabeled_status": Counter(),
           "raw_argmax_correct_among_lowconf": 0, "lowconf_labeled": 0, "windows_unlabeled": 0}
    conf_ok, lat = [], []
    for w, true, r in rows:
        if r.get("inference_ms") is not None:
            lat.append(r["inference_ms"])
        if true is None:
            out["windows_unlabeled"] += 1
            out["unlabeled_pred"][r["predicted_label"]] += 1
            out["unlabeled_status"]["unavailable" if r["status"] != "ok" else ("dusuk_guven" if r["predicted_label"] == "UNKNOWN" else "karar")] += 1
            continue
        c = classify(r, true)
        out["labeled"][c] += 1
        out["labeled_pred"][r["predicted_label"]] += 1
        if c == "UNKNOWN_dusuk_guven":
            out["lowconf_labeled"] += 1
            out["raw_argmax_correct_among_lowconf"] += int(r["model_label"] == true)
        if r["status"] == "ok" and r.get("confidence") is not None and c == "dogru":
            conf_ok.append(r["confidence"])
    return rows, out, conf_ok, lat


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    DATAOUT.mkdir(exist_ok=True)
    X = {e: load_exp(e) for e in EXPS}
    ev = jl(EVENTS)
    S = {"session": SESSION, "threshold_unknown": THRESH, "experiments": {}}
    all_lat, all_conf = [], []
    for e in EXPS:
        rows, o, conf_ok, lat = analyse(X[e])
        X[e]["rows"] = rows
        n_l = sum(o["labeled"].values())
        d = {"type": TYPES[e], "windows_total": len(rows), "windows_labeled": n_l, "windows_unlabeled": o["windows_unlabeled"],
             "labeled_outcome": dict(o["labeled"]), "labeled_predicted": dict(o["labeled_pred"]),
             "unlabeled_predicted": dict(o["unlabeled_pred"]), "unlabeled_status": dict(o["unlabeled_status"]),
             "correct": o["labeled"]["dogru"], "wrong": o["labeled"]["yanlis"],
             "unknown_unavailable_labeled": o["labeled"]["UNKNOWN_unavailable"],
             "unknown_lowconf_labeled": o["labeled"]["UNKNOWN_dusuk_guven"],
             "lowconf_raw_argmax_correct": o["raw_argmax_correct_among_lowconf"],
             "strict_accuracy": round(o["labeled"]["dogru"] / n_l, 4) if n_l else None,
             "wilson95_strict": wilson(o["labeled"]["dogru"], n_l),
             "coverage": round((o["labeled"]["dogru"] + o["labeled"]["yanlis"]) / n_l, 4) if n_l else None,
             "precision_when_answered": (round(o["labeled"]["dogru"] / (o["labeled"]["dogru"] + o["labeled"]["yanlis"]), 4)
                                         if (o["labeled"]["dogru"] + o["labeled"]["yanlis"]) else None),
             "confidence_correct": ({"mean": round(float(np.mean(conf_ok)), 3), "min": round(min(conf_ok), 3), "max": round(max(conf_ok), 3)}
                                    if conf_ok else None),
             "inference_ms": {"n": len(lat), "median": round(float(np.median(lat)), 2), "p95": round(float(np.percentile(lat, 95)), 2),
                              "max": round(max(lat), 2)},
             "ping": {k: X[e]["psum"][k] for k in ("sent", "received", "loss_pct", "rtt_avg_ms", "rtt_max_ms")}}
        rt = [p["rtt_ms"] for p in X[e]["ping"] if not p["lost"]]
        d["ping"]["rtt_median_ms"] = round(float(np.median(rt)), 2)
        d["ping"]["rtt_p95_ms"] = round(float(np.percentile(rt, 95)), 2)
        S["experiments"][e] = d
        all_lat += lat
        all_conf += conf_ok
    tot = Counter()
    for e in EXPS:
        tot.update(S["experiments"][e]["labeled_outcome"])
    nl = sum(tot.values())
    S["totals_labeled"] = {"windows": nl, "correct": tot["dogru"], "wrong": tot["yanlis"],
                           "unknown_unavailable": tot["UNKNOWN_unavailable"], "unknown_lowconf": tot["UNKNOWN_dusuk_guven"],
                           "strict_accuracy": round(tot["dogru"] / nl, 4), "wilson95_strict": wilson(tot["dogru"], nl),
                           "coverage": round((tot["dogru"] + tot["yanlis"]) / nl, 4),
                           "precision_when_answered": round(tot["dogru"] / (tot["dogru"] + tot["yanlis"]), 4)}
    S["inference_ms_all"] = {"n": len(all_lat), "median": round(float(np.median(all_lat)), 2),
                            "p95": round(float(np.percentile(all_lat, 95)), 2), "max": round(max(all_lat), 2)}
    # ---- eş-sınıf (sınıf bazlı) karışıklık: yalnız etiketli pencereler ----
    # ---- FAILURE ayrıntısı ----
    F = X["failure"]
    m = F["marks"]
    pings = F["ping"]
    lost = [p for p in pings if p["lost"]]
    first_lost, last_lost = ts(lost[0]["t_utc"]), ts(lost[-1]["t_utc"])
    last_ok_before = max(ts(p["t_utc"]) for p in pings if not p["lost"] and ts(p["t_utc"]) < first_lost)
    fe = {e_["event"]: [] for e_ in ev}
    for e_ in ev:
        if e_["t_utc"] >= "2026-12-07T20:23:30" and e_["t_utc"] <= "2026-12-07T20:25:41":
            fe.setdefault(e_["event"], []).append(e_["t_utc"])
    t_down, t_path, t_up = ts(fe["LINK_DOWN"][0]), ts(fe["PATH_ACTIVE"][0]), ts(fe["LINK_UP"][0])
    t_fbp, t_fbs, t_fbc = ts(fe["FAILBACK_PENDING"][0]), ts(fe["FAILBACK_START"][0]), ts(fe["FAILBACK_COMPLETE"][0])
    preds = [(ts(r["window_start_utc"]), r) for r in F["preds"]]
    first_fail = next(r for w, r in preds if r["predicted_label"] == "FAILURE")
    pre_fail = [r for w, r in preds if ts(r["predicted_at_utc"]) < first_lost and r["predicted_label"] == "FAILURE"]
    last_fail = [r for w, r in preds if r["predicted_label"] == "FAILURE"][-1]
    after = [(w, r) for w, r in preds if w >= ts(last_fail["window_start_utc"]) + W]
    first_norm_raw = next(r for w, r in after if r["model_label"] == "NORMAL")
    first_norm_acc = next(r for w, r in after if r["predicted_label"] == "NORMAL")
    pa = lambda r: ts(r["predicted_at_utc"])
    lost_after_path = [p for p in lost if ts(p["t_utc"]) > t_path]
    rt_before = [p["rtt_ms"] for p in pings if not p["lost"] and ts(p["t_utc"]) < first_lost]
    rt_alt = [p["rtt_ms"] for p in pings if not p["lost"] and t_path < ts(p["t_utc"]) < t_up]
    rt_after = [p["rtt_ms"] for p in pings if not p["lost"] and ts(p["t_utc"]) > t_fbc + 5]
    rule_conf = [r for w, r in preds if r["rule_confirmed_failure"]]
    dis = [r for w, r in preds if r.get("model_agrees_with_rule") is False]
    S["failure_detail"] = {
        "ping_first_lost_utc": lost[0]["t_utc"], "ping_last_lost_utc": lost[-1]["t_utc"], "ping_lost_count": len(lost),
        "ping_lost_consecutive": all(lost[i + 1]["seq"] == lost[i]["seq"] + 1 for i in range(len(lost) - 1)),
        "ping_loss_duration_s_approx": round(last_lost - first_lost + 1, 1),
        "ping_lost_after_path_active": len(lost_after_path),
        "ping_time_basis": "ping_start+seq*1s (busybox ping zaman damgası yok; ±~1 sn belirsizlik)",
        "marks": {k: m[k] for k in ("suspend_before", "suspend_after", "resume_before", "resume_after")},
        "controller": {"LINK_DOWN": fe["LINK_DOWN"][0], "ALTERNATIVE_PATH": fe["ALTERNATIVE_PATH"][0], "PATH_ACTIVE": fe["PATH_ACTIVE"][0],
                       "LINK_UP": fe["LINK_UP"][0], "FAILBACK_PENDING": fe["FAILBACK_PENDING"][0],
                       "FAILBACK_START": fe["FAILBACK_START"][0], "FAILBACK_COMPLETE": fe["FAILBACK_COMPLETE"][0]},
        "controller_delay_after_first_lost_ping_s": round(t_down - first_lost, 1),
        "path_active_after_link_down_ms": round((t_path - t_down) * 1000),
        "failback_wait_s": round(t_fbs - t_fbp, 2),
        "model_first_failure_window": first_fail["window_start_utc"], "model_first_failure_predicted_at": first_fail["predicted_at_utc"],
        "model_detect_after_first_lost_ping_s": round(pa(first_fail) - first_lost, 1),
        "model_detect_vs_controller_link_down_s": round(pa(first_fail) - t_down, 1),
        "model_failure_before_physical_break": len(pre_fail),
        "window_40_failure_prob": next(r["probabilities"]["FAILURE"] for w, r in preds if r["window_start_utc"].endswith("20:23:40Z")),
        "model_last_failure_window": last_fail["window_start_utc"],
        "model_first_normal_rawlabel_window": first_norm_raw["window_start_utc"], "model_first_normal_raw_conf": round(first_norm_raw["confidence"], 3),
        "model_first_normal_raw_after_link_up_s": round(pa(first_norm_raw) - t_up, 1),
        "model_first_accepted_normal_window": first_norm_acc["window_start_utc"],
        "model_first_accepted_normal_after_link_up_s": round(pa(first_norm_acc) - t_up, 1),
        "model_first_accepted_normal_after_failback_complete_s": round(pa(first_norm_acc) - t_fbc, 1),
        "rule_confirmed_windows": len(rule_conf), "disagreement_windows": [
            {"window": r["window_start_utc"], "predicted_at": r["predicted_at_utc"], "model_label": r["model_label"],
             "confidence": round(r["confidence"], 3), "rule_confirmed": r["rule_confirmed_failure"]} for r in dis],
        "rtt_ms_median": {"before": round(float(np.median(rt_before)), 2), "alt_path_while_link_down": round(float(np.median(rt_alt)), 2),
                          "after_failback": round(float(np.median(rt_after)), 2)},
        "alt_path_pings_received": len(rt_alt),
        "labeled_failure_windows": S["experiments"]["failure"]["windows_labeled"],
    }
    # ---- Spontane (planlanmamış) olaylar: NORMAL/LOAD deneylerindeki LINK_DOWN ----
    spont = []
    for e in ("normal", "load"):
        a, b = ts(X[e]["marks"]["exp_start"]), ts(X[e]["marks"]["exp_end"])
        ld = [x for x in ev if x["event"] == "LINK_DOWN" and a <= x["t_epoch"] <= b]
        lu = [x for x in ev if x["event"] == "LINK_UP" and a <= x["t_epoch"] <= b + 5]
        if ld:
            spont.append({"experiment": e, "link_down_events": len(ld), "first": ld[0]["t_utc"],
                          "last_link_up": max(x["t_utc"] for x in lu), "outage_s": round(max(x["t_epoch"] for x in lu) - ld[0]["t_epoch"], 2)})
    S["spontaneous_link_events"] = spont
    # eksik pencere (5 sn atlaması)
    gaps = []
    allp = jl(ROOT / "logs" / ("ai_predictions_v4_%s.jsonl" % SESSION))
    allp = [r for r in allp if "2026-12-07T20:06:00Z" <= r["window_start_utc"] <= "2026-12-07T20:25:40Z"]
    for a_, b_ in zip(allp, allp[1:]):
        dt = ts(b_["window_start_utc"]) - ts(a_["window_start_utc"])
        if dt != W:
            gaps.append({"after_window": a_["window_start_utc"], "next_window": b_["window_start_utc"], "missing_windows": int(dt / W) - 1})
    S["missing_prediction_windows"] = gaps
    S["congestion_evidence"] = {"tc_rate_kbit": 1000, "tc_dropped_pkts": 111, "bytes_received": 7400000,
                                "goodput_mbps_60s": round(7400000 * 8 / 60 / 1e6, 3),
                                "load_bytes_received": 14375000, "load_goodput_mbps_60s": round(14375000 * 8 / 60 / 1e6, 3),
                                "same_traffic_command": True}
    for e, (a, b) in {"load": ("20:13:59", "20:14:59"), "congestion": ("20:19:59", "20:21:00")}.items():
        inn = [p["rtt_ms"] for p in X[e]["ping"] if not p["lost"] and a <= p["t_utc"][11:19] <= b]
        outn = [p["rtt_ms"] for p in X[e]["ping"] if not p["lost"] and not (a <= p["t_utc"][11:19] <= b)]
        S["congestion_evidence"][e + "_rtt_ms_during_median"] = round(float(np.median(inn)), 2)
        S["congestion_evidence"][e + "_rtt_ms_outside_median"] = round(float(np.median(outn)), 2)
        S["congestion_evidence"][e + "_rtt_ms_during_mean"] = round(float(np.mean(inn)), 2)
    json.dump(S, open(LIVE / "ozet_canli_test_metrikleri.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    plots(S, X, ev, dict(first_lost=first_lost, last_lost=last_lost, t_down=t_down, t_path=t_path, t_up=t_up, t_fbc=t_fbc))
    print(json.dumps(S, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- grafikler
FOOT = "Veri: gerçek GNS3 canlı SHADOW testi %s · tek deney/sınıf · CatBoost v4 (eşik 0,9) · tahminler yalnızca gözlem amaçlı" % SESSION


def plots(S, X, ev, T):
    ex = S["experiments"]
    # 01 sınıf bazlı canlı sonuç (yalnız etiketli pencereler)
    fig, ax = plt.subplots(figsize=(11.5, 5.8))
    cats = [("dogru", "Doğru", "#2e9e5b"), ("yanlis", "Yanlış sınıf", "#d6362b"),
            ("UNKNOWN_dusuk_guven", "UNKNOWN (güven < 0,9)", "#c7c7c7"), ("UNKNOWN_unavailable", "UNKNOWN (unavailable / ısınma-geçmiş yok)", "#8a8a8a")]
    xs = np.arange(4)
    bottom = np.zeros(4)
    rows = [["sinif", "etiketli_pencere", "dogru", "yanlis", "unknown_dusuk_guven", "unknown_unavailable"]]
    for key, lab, col in cats:
        v = np.array([ex[e]["labeled_outcome"].get(key, 0) for e in EXPS], float)
        ax.bar(xs, v, 0.6, bottom=bottom, color=col, label=lab)
        for i, (b0, x) in enumerate(zip(bottom, v)):
            if x:
                ax.text(i, b0 + x / 2, "%d" % x, ha="center", va="center", color="white" if col != "#c7c7c7" else INK, fontsize=13, fontweight="bold")
        bottom += v
    for e in EXPS:
        o = ex[e]["labeled_outcome"]
        rows.append([TYPES[e], ex[e]["windows_labeled"], o.get("dogru", 0), o.get("yanlis", 0), o.get("UNKNOWN_dusuk_guven", 0), o.get("UNKNOWN_unavailable", 0)])
    for i, e in enumerate(EXPS):
        n = ex[e]["windows_labeled"]
        ax.text(i, n + 0.5, "%d/%d doğru\n(%%%.0f)" % (ex[e]["correct"], n, 100 * ex[e]["strict_accuracy"]), ha="center", va="bottom", fontsize=12)
    ax.set_xticks(xs)
    ax.set_xticklabels(["NORMAL", "LOAD", "CONGESTION", "FAILURE"])
    ax.set_ylabel("Etiketli 5 sn pencere sayısı")
    ax.set_ylim(0, 30)
    grid(ax)
    ax.legend(loc="upper right", frameon=False)
    ax.set_title("Canlı testte gerçek (etiketli) pencerelerde sınıf bazlı sonuç")
    fig.text(0.5, -0.03, FOOT + "\nYalnız etiketli pencereler (toplam %d); geçiş/ön/son pencereler dahil değil. Yanlış sınıf = 0; kayıplar yalnız UNKNOWN." % S["totals_labeled"]["windows"],
             ha="center", fontsize=10, color=INK2)
    import csv as _csv
    _csv.writer(open(DATAOUT / "01_sinif_bazli_canli.csv", "w", newline="", encoding="utf-8")).writerows(rows)
    save(fig, "01_dort_sinif_canli_sonuc")

    # 02 doğru/yanlış/UNKNOWN dağılımı: etiketli (sol) ve etiketsiz (sağ) AYRI
    fig, axs = plt.subplots(1, 2, figsize=(13.5, 5.6), gridspec_kw={"width_ratios": [1, 1.25]})
    t = S["totals_labeled"]
    vals = [t["correct"], t["wrong"], t["unknown_lowconf"], t["unknown_unavailable"]]
    labs = ["Doğru", "Yanlış sınıf", "UNKNOWN\n(düşük güven)", "UNKNOWN\n(unavailable)"]
    cols = ["#2e9e5b", "#d6362b", "#c7c7c7", "#8a8a8a"]
    b = axs[0].bar(range(4), vals, color=cols, width=0.62)
    for r, v in zip(b, vals):
        axs[0].text(r.get_x() + r.get_width() / 2, v + 0.6, "%d\n(%%%.1f)" % (v, 100 * v / t["windows"]), ha="center", va="bottom", fontsize=12)
    axs[0].set_xticks(range(4))
    axs[0].set_xticklabels(labs, fontsize=11)
    axs[0].set_ylabel("Pencere sayısı")
    axs[0].set_ylim(0, max(vals) * 1.25)
    axs[0].set_title("Etiketli pencereler (n=%d)" % t["windows"], fontsize=14)
    grid(axs[0])
    # sağ: etiketsiz pencereler, tahmin edilen sınıfa göre (deney bazında)
    un = {e: ex[e]["unlabeled_predicted"] for e in EXPS}
    order = ["NORMAL", "LOAD", "CONGESTION", "FAILURE", "UNKNOWN"]
    left = np.zeros(4)
    for c in order:
        v = np.array([un[e].get(c, 0) for e in EXPS], float)
        axs[1].barh(range(4), v, left=left, color=CCOL[c], label=c)
        for i, (l0, x) in enumerate(zip(left, v)):
            if x:
                axs[1].text(l0 + x / 2, i, "%d" % x, ha="center", va="center", color="white", fontsize=11, fontweight="bold")
        left += v
    axs[1].set_yticks(range(4))
    axs[1].set_yticklabels(["%s deneyi" % TYPES[e] for e in EXPS])
    axs[1].invert_yaxis()
    axs[1].set_xlabel("Etiketsiz (geçiş/ön/son) pencere sayısı")
    axs[1].set_title("Etiketsiz pencereler: tahmin dağılımı (doğruluğa katılmaz)", fontsize=14)
    axs[1].legend(frameon=False, ncol=5, loc="lower center", bbox_to_anchor=(0.45, -0.28), fontsize=10)
    grid(axs[1], "x")
    fig.suptitle("Canlı testlerde doğru / yanlış / UNKNOWN dağılımı", fontsize=17, y=1.02)
    fig.text(0.5, -0.1, FOOT + "\nUNKNOWN: güven < 0,9 ya da geçmiş pencere eksik (status=unavailable). Etiketli ve etiketsiz pencereler karıştırılmamıştır.", ha="center", fontsize=10, color=INK2)
    fig.tight_layout()
    import csv as _csv
    w = _csv.writer(open(DATAOUT / "02_dogru_yanlis_unknown.csv", "w", newline="", encoding="utf-8"))
    w.writerow(["grup", "dogru", "yanlis", "unknown_dusuk_guven", "unknown_unavailable"])
    w.writerow(["etiketli_toplam"] + vals)
    w2 = _csv.writer(open(DATAOUT / "02b_etiketsiz_tahmin_dagilimi.csv", "w", newline="", encoding="utf-8"))
    w2.writerow(["deney"] + order)
    for e in EXPS:
        w2.writerow([e] + [un[e].get(c, 0) for c in order])
    save(fig, "02_dogru_yanlis_unknown")

    # 03 FAILURE zaman ekseni
    F = X["failure"]
    t0 = T["first_lost"]                    # t=0: ilk kaybolan ping (gerçek kopma tahmini)
    rel = lambda s: ts(s) - t0
    fig, axs = plt.subplots(3, 1, figsize=(14, 9.6), sharex=True, gridspec_kw={"height_ratios": [3, 1, 1.6]})
    ax = axs[0]
    wins = [(ts(r["window_start_utc"]) - t0, r) for r in F["preds"]]
    for c in CLASSES:
        ax.plot([w + W / 2 for w, r in wins], [r["probabilities"][c] for w, r in wins], "-o", ms=4, lw=1.6, color=CCOL[c], label="P(%s)" % c)
    ax.axhline(THRESH, color=INK2, ls=":", lw=1)
    ax.text(rel("2026-12-07T20:25:42Z") - 3, THRESH + 0.015, "UNKNOWN eşiği 0,9", ha="right", fontsize=10, color=INK2)
    ax.set_ylabel("CatBoost sınıf olasılığı")
    ax.set_ylim(-0.03, 1.08)
    grid(ax)
    ax.legend(ncol=2, frameon=False, loc="center right", bbox_to_anchor=(1.0, 0.55))
    ax.set_title("FAILURE canlı testi: gerçek arıza ve CatBoost tahminleri (t=0: ilk kaybolan ping)")
    # şerit: tahmin sınıfı + etiketli pencere
    ax = axs[1]
    for w, r in wins:
        ax.add_patch(plt.Rectangle((w, 0.5), W, 0.45, color=CCOL[r["predicted_label"]], ec="white"))
        lab = next((l for a, b, l in F["truth"] if ts(r["window_start_utc"]) >= a and ts(r["window_start_utc"]) + W <= b), None)
        ax.add_patch(plt.Rectangle((w, 0.0), W, 0.45, color=CCOL[lab] if lab else "#f0f0f0", ec="white"))
    ax.set_yticks([0.22, 0.72])
    ax.set_yticklabels(["Gerçek etiket", "Tahmin"])
    ax.set_ylim(0, 1)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    # ping
    ax = axs[2]
    pp = F["ping"]
    ax.plot([ts(p["t_utc"]) - t0 for p in pp if not p["lost"]], [p["rtt_ms"] for p in pp if not p["lost"]], ".", color="#257de0", ms=5)
    ax.scatter([ts(p["t_utc"]) - t0 for p in pp if p["lost"]], [0.5] * sum(p["lost"] for p in pp), marker="x", color="#d6362b", s=36, label="Kaybolan ping (12/150)")
    ax.set_ylabel("Ping RTT (ms)")
    ax.set_xlabel("Zaman (sn, t=0: ilk kaybolan ping ≈ 20:23:43 UTC; ping zamanı seq×1 sn ile tahmin)")
    grid(ax)
    ax.legend(frameon=False, loc="upper right")
    m = F["marks"]
    for a in axs:
        a.axvspan(rel(m["suspend_before"]) , rel(m["suspend_after"]), color="#bdbdbd", alpha=0.35, lw=0)
        a.axvspan(rel(m["resume_before"]), rel(m["resume_after"]), color="#bdbdbd", alpha=0.35, lw=0)
        a.axvspan(T["first_lost"] - t0, T["t_path"] - t0, color="#d6362b", alpha=0.10, lw=0)
        for x, ls in ((T["t_down"], "-"), (T["t_up"], "-"), (T["t_fbc"], "--")):
            a.axvline(x - t0, color="#444444", lw=1.1, ls=ls)
    ytxt = 1.3
    axs[0].text(rel(m["suspend_before"]) - 0.5, 0.3, "GNS3 Suspend\n(38,8→48,9)", fontsize=9, color=INK2, va="center", ha="right")
    axs[0].text(rel(m["resume_before"]) - 0.5, 0.3, "GNS3 Resume\n(24:19,1→27,5)", fontsize=9, color=INK2, va="center", ha="right")
    axs[0].text(T["t_down"] - t0 + 0.6, 0.35, "LINK_DOWN +\nPATH_ACTIVE\n(54,46)", fontsize=9)
    axs[0].text(T["t_up"] - t0 + 0.6, 0.3, "LINK_UP\n(24:24,8)", fontsize=9)
    axs[0].text(T["t_fbc"] - t0 + 0.6, 0.4, "FAILBACK\n_COMPLETE\n(24:39,5)", fontsize=9)
    handles = [Patch(color=CCOL[c], label=c) for c in CLASSES + ["UNKNOWN"]] + [Patch(color="#f0f0f0", label="etiketsiz pencere")]
    axs[1].legend(handles=handles, ncol=6, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.1), fontsize=10)
    fig.text(0.5, 0.0, FOOT + "\nKırmızı alan: ilk kayıp ping → PATH_ACTIVE (≈11,5 sn kesinti). Etiketli FAILURE penceresi 4 (konservatif: Suspend sonrası + 3 sn pay).", ha="center", fontsize=10, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    import csv as _csv
    w = _csv.writer(open(DATAOUT / "03_failure_zaman_ekseni.csv", "w", newline="", encoding="utf-8"))
    w.writerow(["pencere_baslangic_utc", "predicted_at_utc", "gercek_etiket", "tahmin", "model_etiketi", "guven", "P_NORMAL", "P_LOAD", "P_CONGESTION", "P_FAILURE", "kural_onayli_failure", "model_kural_uyumlu", "inference_ms"])
    for wv, r in wins:
        lab = next((l for a, b, l in F["truth"] if ts(r["window_start_utc"]) >= a and ts(r["window_start_utc"]) + W <= b), "")
        pr = r["probabilities"]
        w.writerow([r["window_start_utc"], r["predicted_at_utc"], lab, r["predicted_label"], r["model_label"], round(r["confidence"], 4)] +
                   [round(pr[c], 4) for c in CLASSES] + [r["rule_confirmed_failure"], r["model_agrees_with_rule"], r["inference_ms"]])
    save(fig, "03_failure_zaman_ekseni")

    # 04 LOAD ve CONGESTION zaman içinde
    fig, axs = plt.subplots(2, 1, figsize=(13, 8.4), sharex=False)
    for ax, e in zip(axs, ("load", "congestion")):
        Xe = X[e]
        a0 = ts(Xe["marks"]["load_start"])
        wins = [(ts(r["window_start_utc"]) - a0, r) for r in Xe["preds"]]
        for c in CLASSES:
            ax.plot([w + W / 2 for w, r in wins if r["probabilities"]], [r["probabilities"][c] for w, r in wins if r["probabilities"]], "-o", ms=4, lw=1.5, color=CCOL[c], label="P(%s)" % c)
        ax.axhline(THRESH, color=INK2, ls=":", lw=1)
        ax.axvspan(0, ts(Xe["marks"]["load_end"]) - a0, color="#f6c9a8" if e == "load" else "#a8e6d3", alpha=0.4, lw=0)
        for a_, b_, l in Xe["truth"]:
            ax.axvspan(a_ - a0, b_ - a0, ymin=0, ymax=0.04, color=CCOL[l], lw=0)
        ax.set_ylim(-0.03, 1.08)
        ax.set_ylabel("Sınıf olasılığı")
        grid(ax)
        extra = "" if e == "load" else " + tc 1 Mbit"
        ax.set_title("%s deneyi: yük%s aralığı (renkli alan) ve tahminler  [ping ort. RTT %.1f ms, kayıp %%%.0f]" % (
            TYPES[e], extra, ex[e]["ping"]["rtt_avg_ms"], ex[e]["ping"]["loss_pct"]), fontsize=13.5)
        ax.set_xlabel("Zaman (sn, 0 = yük başlangıcı işareti)")
        if e == "load":
            ax.legend(ncol=4, frameon=False, loc="center", bbox_to_anchor=(0.5, 0.5), fontsize=10)
    fig.text(0.5, -0.01, FOOT + "\nAlt kenardaki ince renkli şerit: etiketli aralık (±3 sn paylı). LOAD işaretleri operatör tarafından sonradan girildi (backfilled); CONGESTION işaretleri canlı. Her iki deney aynı trafik komutunu kullandı; fark tc 1 Mbit sınırı.",
             ha="center", fontsize=10, color=INK2)
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    import csv as _csv
    w = _csv.writer(open(DATAOUT / "04_load_congestion_zaman.csv", "w", newline="", encoding="utf-8"))
    w.writerow(["deney", "pencere_baslangic_utc", "gercek_etiket", "tahmin", "model_etiketi", "guven", "P_NORMAL", "P_LOAD", "P_CONGESTION", "P_FAILURE"])
    for e in ("load", "congestion"):
        for r in X[e]["preds"]:
            lab = next((l for a, b, l in X[e]["truth"] if ts(r["window_start_utc"]) >= a and ts(r["window_start_utc"]) + W <= b), "")
            pr = r["probabilities"] or {}
            w.writerow([e, r["window_start_utc"], lab, r["predicted_label"], r["model_label"], "" if r["confidence"] is None else round(r["confidence"], 4)] + [round(pr[c], 4) if pr else "" for c in CLASSES])
    save(fig, "04_load_congestion_zaman")

    # 05 tahmin gecikmesi
    fig, axs = plt.subplots(1, 2, figsize=(13, 5.4), gridspec_kw={"width_ratios": [1.1, 1]})
    data = [[r["inference_ms"] for r in X[e]["preds"] if r.get("inference_ms") is not None] for e in EXPS]
    allv = np.concatenate([np.array(d) for d in data])
    axs[0].hist(allv, bins=np.logspace(np.log10(0.005), np.log10(5), 30), color="#257de0", edgecolor="white")
    axs[0].set_xscale("log")
    axs[0].set_xlabel("Tahmin süresi (ms, log ölçek)")
    axs[0].set_ylabel("Pencere sayısı")
    axs[0].set_title("Tüm pencereler (n=%d)\nmedyan %.2f · p95 %.2f · maks %.2f ms" % (len(allv), np.median(allv), np.percentile(allv, 95), allv.max()), fontsize=12.5)
    axs[0].text(0.07, 0.62, "~0,01 ms kümesi:\nunavailable pencereler\n(model çağrılmadı)", transform=axs[0].transAxes, fontsize=10, color=INK2, va="top")
    grid(axs[0])
    okd = [[r["inference_ms"] for r in X[e]["preds"] if r["status"] == "ok"] for e in EXPS]
    bp = axs[1].boxplot(okd, labels=[TYPES[e] for e in EXPS], patch_artist=True, medianprops=dict(color=INK), showfliers=True)
    for p_, e in zip(bp["boxes"], EXPS):
        p_.set_facecolor(CCOL[TYPES[e]])
        p_.set_alpha(0.75)
    axs[1].set_ylabel("Tahmin süresi (ms)")
    axs[1].set_title("Deney bazında (status=ok)", fontsize=13)
    grid(axs[1])
    fig.suptitle("CatBoost canlı tahmin gecikmesi: pencere süresine (5 sn) göre ihmal edilebilir", fontsize=16, y=1.02)
    fig.text(0.5, -0.08, FOOT + "\nÖlçüm yalnızca ajanın _predict() süresidir (predict_proba); özellik hesaplama ve 5 sn pencere/15 sn geçmiş bekleme süresi dahil değildir.", ha="center", fontsize=10, color=INK2)
    fig.tight_layout()
    import csv as _csv
    w = _csv.writer(open(DATAOUT / "05_tahmin_gecikmesi.csv", "w", newline="", encoding="utf-8"))
    w.writerow(["deney", "pencere_baslangic_utc", "status", "inference_ms"])
    for e in EXPS:
        for r in X[e]["preds"]:
            w.writerow([e, r["window_start_utc"], r["status"], r["inference_ms"]])
    save(fig, "05_tahmin_gecikmesi_dagilimi")

    # 06 ping gecikmesi ve kayıp
    fig, axs = plt.subplots(1, 3, figsize=(15.5, 5.6), gridspec_kw={"width_ratios": [1.5, 1, 1]})
    rtts = [[p["rtt_ms"] for p in X[e]["ping"] if not p["lost"]] for e in EXPS]
    bp = axs[0].boxplot(rtts, labels=[TYPES[e] for e in EXPS], patch_artist=True, medianprops=dict(color=INK))
    for p_, e in zip(bp["boxes"], EXPS):
        p_.set_facecolor(CCOL[TYPES[e]])
        p_.set_alpha(0.75)
    axs[0].set_yscale("log")
    axs[0].set_ylabel("Ping RTT (ms, log ölçek)")
    axs[0].set_title("RTT dağılımı (alınan ping'ler)", fontsize=13.5)
    for i, e in enumerate(EXPS):
        axs[0].text(i + 1, max(rtts[i]) * 1.15, "ort. %.1f" % ex[e]["ping"]["rtt_avg_ms"], ha="center", fontsize=10)
    grid(axs[0])
    lossv = [ex[e]["ping"]["loss_pct"] for e in EXPS]
    b = axs[1].bar(range(4), lossv, color=[CCOL[TYPES[e]] for e in EXPS], width=0.6)
    for i, e in enumerate(EXPS):
        axs[1].text(i, lossv[i] + 0.2, "%%%.0f\n(%d/%d)" % (lossv[i], ex[e]["ping"]["sent"] - ex[e]["ping"]["received"], ex[e]["ping"]["sent"]), ha="center", fontsize=11)
    axs[1].set_xticks(range(4))
    axs[1].set_xticklabels([TYPES[e][:4] if e != "congestion" else "CONG" for e in EXPS])
    axs[1].set_ylabel("Paket kaybı (%)")
    axs[1].set_ylim(0, 12)
    axs[1].set_title("Paket kaybı", fontsize=13.5)
    grid(axs[1])
    ce = S["congestion_evidence"]
    seg = ["NORMAL\n(tüm deney)", "LOAD\nyük içi", "CONG\nyük içi", "FAILURE\nalt yol"]
    fd = S["failure_detail"]
    med = [ex["normal"]["ping"]["rtt_median_ms"], ce["load_rtt_ms_during_median"], ce["congestion_rtt_ms_during_median"], fd["rtt_ms_median"]["alt_path_while_link_down"]]
    cols = [CCOL["NORMAL"], CCOL["LOAD"], CCOL["CONGESTION"], CCOL["FAILURE"]]
    axs[2].bar(range(4), med, color=cols, width=0.6)
    for i, v in enumerate(med):
        axs[2].text(i, v + 2, "%.1f" % v, ha="center", fontsize=11)
    axs[2].set_xticks(range(4))
    axs[2].set_xticklabels(seg, fontsize=10)
    axs[2].set_ylabel("Medyan RTT (ms)")
    axs[2].set_title("Durum içi medyan RTT", fontsize=13.5)
    grid(axs[2])
    fig.suptitle("Ping gecikmesi ve paket kaybı (1 pps ping, Alpine-1 → Alpine-2)", fontsize=16, y=1.02)
    fig.text(0.5, -0.06, FOOT + "\nTek paket kaybı olayı: FAILURE'da ardışık 12 ping (≈11,5 sn; ilk kayıp → PATH_ACTIVE). Ping zamanı seq×1 sn ile tahmin edilmiştir. 1 pps ping <1 sn kesintileri göstermez.", ha="center", fontsize=10, color=INK2)
    fig.tight_layout()
    import csv as _csv
    w = _csv.writer(open(DATAOUT / "06_ping_ozet.csv", "w", newline="", encoding="utf-8"))
    w.writerow(["deney", "gonderilen", "alinan", "kayip_yuzde", "rtt_ort_ms", "rtt_medyan_ms", "rtt_p95_ms", "rtt_maks_ms"])
    for e in EXPS:
        p = ex[e]["ping"]
        w.writerow([e, p["sent"], p["received"], p["loss_pct"], p["rtt_avg_ms"], p["rtt_median_ms"], p["rtt_p95_ms"], p["rtt_max_ms"]])
    save(fig, "06_ping_gecikme_kayip")


if __name__ == "__main__":
    main()
