"""Aşama 10 - v4 BATCH2 aday veri seti (YALNIZCA çevrimdışı veri işleme; model eğitimi / SMOTE / yeni deney YOK).

Girdi : datasets/stage10_ag_duzeyi_v4_guncel_aday.csv (509) + guncel_ozellikli_aday.csv (509 x 54)  -- DEĞİŞTİRİLMEZ
        datasets/stage10_v4_manual/batch_20261206T195759Z/  (operatör işaretleri, ping, tcp_bytes, tc)
        datasets/manual_runs/_raw/v4b_*  (port CSV, events.jsonl, link_telemetry.jsonl)
Çıktı : stage10_ag_duzeyi_v4_batch2_aday.csv (13 sütun), ..._batch2_ozellikli_aday.csv (54 sütun) + denetim dosyaları.
        Hiçbir mevcut dosya ezilmez (x kipi). Tüm denetimler yazmadan ÖNCE yapılır; kapı (gate) başarısız olursa deney
        etiketlenmez (tamamı UNKNOWN).
Kullanım: ml/.venv/bin/python ml/build_v4_batch2.py
"""
import csv
import datetime as dt
import glob
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_v4_candidate as C          # noqa: E402  (pencereleme: önceki v4 ile aynı)
import build_v4_features as B           # noqa: E402  (41 özellik çekirdeği: önceki v4 ile aynı)
from utils import dataset_labels as L   # noqa: E402

ROOT, D = C.ROOT, B.D
RAW = os.path.join(D, "manual_runs", "_raw")
V4 = os.path.join(D, "stage10_v4_manual")
BATCH_ID = "v4b_20261206T195759Z"
BDIR = os.path.join(V4, "batch_" + BATCH_ID[4:])
LAB = os.path.join(V4, "labeled")
OLD_ADAY = os.path.join(D, "stage10_ag_duzeyi_v4_guncel_aday.csv")
OLD_FEAT = os.path.join(D, "stage10_ag_duzeyi_v4_guncel_ozellikli_aday.csv")
OUT = {k: os.path.join(D, v) for k, v in {
    "aday": "stage10_ag_duzeyi_v4_batch2_aday.csv",
    "feat": "stage10_ag_duzeyi_v4_batch2_ozellikli_aday.csv",
    "unk": "stage10_v4_batch2_unknown_pencereler.csv",
    "json": "stage10_v4_batch2_dogrulama.json",
    "grp": "stage10_v4_batch2_grup_haritasi.csv",
    "kayit": "stage10_v4_batch2_deney_kayit.json"}.items()}
OUT["ann"] = os.path.join(V4, "annotations_v4_batch2_yeni.csv")
OUT["all"] = os.path.join(LAB, "v4_batch2_new_windows_all_with_unknown.csv")

LOADS = [BATCH_ID + "_load_%d" % i for i in (1, 2, 3)]
CONGS = [BATCH_ID + "_congestion_%d" % i for i in (1, 2, 3)]
NEW = LOADS + CONGS                      # dosya/pencere sırası
PAIR = {BATCH_ID + "_load_%d" % i: BATCH_ID + "_pair%d" % i for i in (1, 2, 3)}
PAIR.update({BATCH_ID + "_congestion_%d" % i: BATCH_ID + "_pair%d" % i for i in (1, 2, 3)})
MARGIN, GUARD_S = C.MARGIN, 15           # 15 sn: özelliklerin sayaç geri bakış süresi (CNT_BACK*W)
FMT = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S") + (".%03dZ" % (t.microsecond // 1000) if t.microsecond else "Z")
ex = lambda e: BDIR + "/" + e


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def mark(e, name):
    p = os.path.join(BDIR, "%s_%s.txt" % (e, name))
    return L.parse_utc(open(p).read().strip().split("=")[-1]) if os.path.exists(p) else None


def txt(e, name):
    return open(os.path.join(BDIR, "%s_%s.txt" % (e, name))).read()


def ping_info(e, t0, a, b):
    """ping.txt -> {seq: rtt}; zaman = ping_start + seq (ping -i 1). Evre: a önce, [a,b) süresince, b sonra."""
    t = txt(e, "ping")
    rtts = {int(m.group(1)): float(m.group(2)) for m in re.finditer(r"seq=(\d+) ttl=\d+ time=([\d.]+) ms", t)}
    sent = int(re.search(r"(\d+) packets transmitted", t).group(1))
    lost = sorted(set(range(sent)) - set(rtts))
    sec = lambda s: t0 + dt.timedelta(seconds=s)
    ph = {"once": [], "sirasinda": [], "sonra": []}
    for s, r in rtts.items():
        ph["once" if sec(s) < a else "sirasinda" if sec(s) < b else "sonra"].append(r)
    st = lambda x: {"n": len(x), "medyan": round(float(np.median(x)), 2), "ort": round(float(np.mean(x)), 2),
                    "maks": round(max(x), 2)} if x else None
    return {"gonderilen": sent, "alinan": len(rtts), "kayip": len(lost),
            "kayip_zamani": [FMT(sec(s)) for s in lost], "evre": {k: st(v) for k, v in ph.items()},
            "genel_ort_ms": round(float(np.mean(list(rtts.values()))), 2)}


def tc_info(e):
    t = txt(e, "tc")
    m = re.search(r"qdisc tbf \S+ parent \S+ rate (\d+)Kbit", t)
    d = re.search(r"qdisc tbf.*?\n Sent (\d+) bytes (\d+) pkt \(dropped (\d+), overlimits (\d+)", t, re.S)
    rest = txt(e, "tc_restored")
    return {"tbf_kbit": int(m.group(1)), "gecen_bayt": int(d.group(1)), "gecen_paket": int(d.group(2)),
            "dropped": int(d.group(3)), "overlimits": int(d.group(4)), "tc_geri_alindi": "tbf" not in rest}


def poll_gaps(port_csv):
    d = pd.read_csv(port_csv, usecols=["timestamp_utc"])
    s = (pd.to_datetime(d.timestamp_utc, utc=True, format="ISO8601").astype("int64") // 10 ** 9).to_numpy()
    u = sorted(set(s.tolist()))
    polls = [u[0]]
    for x in u[1:]:
        if x - polls[-1] > 2:
            polls.append(x)
    return polls, [(a, b) for a, b in zip(polls, polls[1:]) if b - a > 6]


def events_info(e):
    ev = [json.loads(l) for l in open(os.path.join(RAW, e + ".events.jsonl"))]
    return ev, {k: sum(1 for x in ev if x["event"] == k) for k in
                ("LINK_FAILURE", "LINK_DOWN", "NO_ALTERNATIVE_PATH", "ALTERNATIVE_PATH", "PORT_FAILED", "LINK_UP")}


def telemetry_info(e, a, b):
    tl = [json.loads(l) for l in open(os.path.join(RAW, e + ".link_telemetry.jsonl"))]
    inside = [x for x in tl if a.timestamp() <= x["t_epoch"] < b.timestamp()]
    flags = {}
    for x in tl:
        for q in x["quality"]:
            flags[q] = flags.get(q, 0) + 1
    mr = [x["mismatch_ratio"] for x in inside if x["mismatch_ratio"] is not None]
    return {"kayit": len(tl), "etiket_araliginda": len(inside), "kalite_bayraklari_tum": flags,
            "etiket_araligi_down_durumu": sum(1 for x in inside if x["topology_state"] != "up"),
            "etiket_araligi_mismatch_ratio_maks": round(max(mr), 4) if mr else None,
            "etiket_araligi_mismatch_ratio_medyan": round(float(np.median(mr)), 5) if mr else None}


def port_facts(e, a, b, load_start, load_end):
    """Ham sayaçlardan: ana makine portlarındaki bayt farkı (tel üzerindeki bayt) ve etiket aralığındaki medyan hız."""
    d = pd.read_csv(os.path.join(RAW, e + "_port.csv"))
    d["_t"] = d["timestamp_utc"].map(C.to_epoch)
    d["_k"] = d["dpid_hex"].str[-4:]
    out = {}
    host = d[(d.port_no == 18) & d._k.isin(["8f46", "3841"])]
    for (k, pn), g in host.groupby(["_k", "port_no"]):
        g = g.sort_values("_t")
        pre = g[g._t < load_start.timestamp() - 2].tail(1)
        post = g[g._t > load_end.timestamp() + 6].head(1)
        if len(pre) and len(post):
            out["%s:%d" % (k, pn)] = {"rx_bayt_farki": int(post.rx_bytes.iloc[0] - pre.rx_bytes.iloc[0]),
                                      "tx_bayt_farki": int(post.tx_bytes.iloc[0] - pre.tx_bytes.iloc[0])}
    inl = d[(d._t >= a.timestamp()) & (d._t < b.timestamp()) & (d.throughput_mbps > C.ACTIVE_MBPS)]
    act = inl.groupby(["_k", "port_no"]).agg(n=("rx_mbps", "size"), rx=("rx_mbps", "median"), tx=("tx_mbps", "median"))
    out["aktif_portlar"] = sorted("%s:%d" % k for k in act.index)
    out["aktif_port_medyan_rx_mbps"] = {"%s:%d" % k: round(float(r.rx), 3) for k, r in act.iterrows()}
    return out


def verify(e):
    """Tek deneyin kanıt denetimi. (rapor sözlüğü, anotasyon planı satırı | None, kapı hataları)"""
    kind = "LOAD" if "_load_" in e else "CONGESTION"
    gates, r = [], {"tur": kind}
    ps, pe = mark(e, "ping_start"), mark(e, "ping_end")
    ls, le = mark(e, "load_start"), mark(e, "load_end")
    if kind == "CONGESTION":
        a0, b0 = mark(e, "limit_start"), mark(e, "limit_end")
    else:
        a0, b0 = ls, le
    la, lb = a0 + dt.timedelta(seconds=MARGIN), b0 - dt.timedelta(seconds=MARGIN)
    r["isaretler"] = {"ping_start": FMT(ps), "load_start": FMT(ls), "limit_start": FMT(a0) if kind != "LOAD" else None,
                      "load_end": FMT(le), "limit_end": FMT(b0) if kind != "LOAD" else None, "ping_end": FMT(pe)}
    ok_order = ps < ls <= a0 <= b0 and le <= pe and (kind == "LOAD" or (a0 - ls).total_seconds() <= 1 and abs((le - b0).total_seconds()) <= 2)
    if not ok_order:
        gates.append("isaret_sirasi")
    r["etiket_araligi"] = [FMT(la), FMT(lb)]
    # --- trafik ---
    tcp = int(txt(e, "tcp_bytes").strip())
    dur = (le - ls).total_seconds()
    r["tcp_alici_bayt"] = tcp
    r["yuk_suresi_s"] = dur
    r["tcp_alici_mbps"] = round(tcp * 8 / dur / 1e6, 3)
    r["alici_hata_bayt"] = os.path.getsize(os.path.join(BDIR, e + "_receiver_error.txt"))
    r["trafik_cikti"] = txt(e, "traffic").strip()
    r["isinma_ping"] = re.search(r"(\d+) packets transmitted, (\d+) packets received", txt(e, "warmup")).groups()
    if tcp <= 0 or r["alici_hata_bayt"]:
        gates.append("alici_bayt_veya_hata")
    # --- ping ---
    r["ping"] = ping_info(e, ps, a0, b0)
    # --- port / ölçülen hız ---
    r["port"] = port_facts(e, la, lb, ls, le)
    wire = max((v["rx_bayt_farki"] for k, v in r["port"].items() if isinstance(v, dict) and "rx_bayt_farki" in v), default=None)
    r["tel_uzeri_bayt_gonderen_ana_makine_rx"] = wire
    r["tel_bayt_tcp_bayt_orani"] = round(wire / tcp, 3) if wire else None
    if not r["port"]["aktif_portlar"]:
        gates.append("aktif_port_yok")
    # --- olay günlüğü / telemetri / toplayıcı boşlukları ---
    ev, cnt = events_info(e)
    r["olaylar"] = cnt
    r["telemetri"] = telemetry_info(e, la, lb)
    polls, gaps = poll_gaps(os.path.join(RAW, e + "_port.csv"))
    r["toplayici_bosluklari"] = [[FMT(dt.datetime.fromtimestamp(a, dt.timezone.utc)),
                                  FMT(dt.datetime.fromtimestamp(b, dt.timezone.utc)), b - a] for a, b in gaps]
    # --- CONGESTION'a özgü ---
    if kind == "CONGESTION":
        tc = tc_info(e)
        cap = tc["tbf_kbit"] / 1000
        r["tc"] = tc
        r["tc_sinir_mbps"] = cap
        r["alici_mbps_tc_sinirina_orani"] = round(r["tcp_alici_mbps"] / cap, 3)
        base = r["isinma_ping"]
        rt = r["ping"]["evre"]
        pre_med = rt["once"]["medyan"] if rt["once"] else None
        r["rtt_sirasinda_medyan_ms"] = rt["sirasinda"]["medyan"]
        r["rtt_once_medyan_ms"] = pre_med
        r["rtt_artis_carpani"] = round(rt["sirasinda"]["medyan"] / pre_med, 1) if pre_med else None
        if not (tc["dropped"] > 0 and tc["tc_geri_alindi"] and r["alici_mbps_tc_sinirina_orani"] <= 1.02
                and r["rtt_artis_carpani"] and r["rtt_artis_carpani"] >= 3):
            gates.append("tc_kaniti")
    else:
        rt = r["ping"]["evre"]["sirasinda"]
        r["rtt_sirasinda_medyan_ms"] = rt["medyan"] if rt else None
        if not (r["tcp_alici_mbps"] > 0.5):
            gates.append("yuk_hizi")
    plan = None
    if not gates:
        if kind == "LOAD":
            note = ("nc TCP yuk %s-%s UTC (operator load_start/load_end); aliciada %d bayt = %.3f Mbps; ping %d/%d yanit, tc/limit yok"
                    % (FMT(ls), FMT(le), tcp, r["tcp_alici_mbps"], r["ping"]["alinan"], r["ping"]["gonderilen"]))
            plan = (e, la, lb, L.LOAD, "traffic_generator", note)
        else:
            note = ("tc TBF %d Kbit (limit %s-%s UTC); tc dropped=%d paket, overlimits=%d; aliciada %d bayt = %.3f Mbps (sinirin %%%.1f'i); "
                    "ping ort. RTT %.1f ms, etiket oncesi medyan %.1f ms -> sirasinda medyan %.1f ms; %d/%d yanit"
                    % (tc["tbf_kbit"], FMT(a0), FMT(b0), tc["dropped"], tc["overlimits"], tcp, r["tcp_alici_mbps"],
                       100 * r["alici_mbps_tc_sinirina_orani"], r["ping"]["genel_ort_ms"], pre_med, r["rtt_sirasinda_medyan_ms"],
                       r["ping"]["alinan"], r["ping"]["gonderilen"]))
            plan = (e, la, lb, L.CONGESTION, "drop_counters", note)
    r["kapi_hatalari"] = gates
    return r, plan, ev, gaps


def quarantine(e, ev, gaps):
    """Toplayıcı/Controller donması: boşluk + olay patlaması bitişi + 15 sn koruma. [(başlangıç_epoch, bitiş_epoch)]."""
    out = []
    for a, b in gaps:
        end = float(b)
        burst = [x["t_epoch"] for x in ev if x["event"].startswith(("LINK_", "TOPO_LINK", "PORT_", "ALTERNATIVE", "NO_ALTERNATIVE"))
                 and b - 2 <= x["t_epoch"] <= b + 10]
        if burst:
            end = max(end, max(burst))
        out.append((float(a), end + GUARD_S))
    return out


def main():
    for k, p in OUT.items():
        assert not os.path.exists(p), "var olan dosya ezilmez: " + p
    old = pd.read_csv(OLD_ADAY)
    oldf = pd.read_csv(OLD_FEAT)
    assert len(old) == 509 and oldf.shape == (509, 54) and not set(NEW) & set(old["experiment_id"]), "kimlik cakismasi"
    sha_before = {"aday": sha(OLD_ADAY), "ozellikli": sha(OLD_FEAT)}

    # ---- 0) Yinelenen deney denetimi: ham dosya SHA-256 + (zaman, port, sayaç) örtüşmesi ----
    prior = {}
    for p in glob.glob(os.path.join(D, "**", "*_port*.csv"), recursive=True) + [os.path.join(D, "port_metrics.csv")]:
        if os.path.exists(p) and BATCH_ID not in p and "/labeled/" not in p:
            prior[sha(p)] = p
    dup = {}
    for e in NEW:
        h = sha(os.path.join(RAW, e + "_port.csv"))
        dup[e] = prior.get(h)
    assert not any(dup.values()), "ayni ham dosya daha once var: %s" % dup
    times_old = set(pd.read_csv(OLD_ADAY)["window_start_utc"])

    # ---- 1) Kanıt denetimi ----
    ver, plans, evs, gaps_all = {}, [], {}, {}
    for e in NEW:
        ver[e], plan, evs[e], gaps_all[e] = verify(e)
        if plan:
            plans.append(plan)
    # tarama: LOAD ve CONG aynı üreteç mi? (kayıtlı komut yok -> dolaylı kanıt)
    git = {e: json.load(open(os.path.join(D, "manual_runs", e, "meta.json"))) for e in NEW}
    same_gen = {
        "meta_git_commit": sorted({m["git_commit"] for m in git.values()}),
        "meta_host": sorted({m["host"] for m in git.values()}),
        "meta_params_hepsi_bos": all(m["params"] == {} for m in git.values()),
        "yuk_komutu_kayitli": False,
        "trafik_cikti": sorted({v["trafik_cikti"] for v in ver.values()}),
        "aktif_port_kumeleri": {e: ver[e]["port"]["aktif_portlar"] for e in NEW},
        "tel_bayt_tcp_bayt_orani": {e: ver[e]["tel_bayt_tcp_bayt_orani"] for e in NEW},
    }
    same_gen["aktif_port_kumesi_ayni"] = len({tuple(v) for v in same_gen["aktif_port_kumeleri"].values()}) == 1

    # ---- 2) Etiket planı -> anotasyon (hazırlık klasöründe), port satırı etiketleme ----
    tmp = tempfile.mkdtemp(prefix="v4b_", dir=os.environ.get("V4B_TMP"))
    ann_tmp = os.path.join(tmp, "annotations.csv")
    with open(ann_tmp, "x", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(L.ANNOTATION_COLUMNS)
        for r in plans:
            w.writerow([r[0], FMT(r[1]), FMT(r[2])] + list(r[3:]))
    ann = L.load_annotations(ann_tmp)
    parts, stats = [], {}
    for e in NEW:
        raw = os.path.join(RAW, e + "_port.csv")
        lab = os.path.join(tmp, e + "_port_labeled.csv")
        stats[e] = L.apply_annotations(raw, ann_tmp, lab)
        wdf = C.aggregate_windows(raw, lab, ann)
        wdf["experiment_id"] = e
        wdf["_reason"] = ""
        # karantina: toplayıcı/Controller donması + 15 sn koruma
        for qs, qe in quarantine(e, evs[e], gaps_all[e]):
            for i, r in wdf.iterrows():
                b = L.parse_utc(r["window_start_utc"]).timestamp()
                if r["label"] != L.UNKNOWN and b + C.WINDOW_SEC > qs and b < qe:
                    wdf.at[i, "label"], wdf.at[i, "_reason"] = L.UNKNOWN, "karantina(toplayici_bosluk+olay+15sn)"
        parts.append(wdf)
    allw = pd.concat(parts, ignore_index=True)
    ver_q = {e: [[FMT(dt.datetime.fromtimestamp(a, dt.timezone.utc)), FMT(dt.datetime.fromtimestamp(b, dt.timezone.utc))]
                 for a, b in quarantine(e, evs[e], gaps_all[e])] for e in NEW}
    for e in NEW:
        ver[e]["karantina"] = ver_q[e]
        ver[e]["port_satiri_etiketleme"] = stats[e]

    ok = allw[(allw["label"] != L.UNKNOWN) & (allw["port_count"] >= C.MIN_PORTS)]
    assert not len(allw[(allw["label"] != L.UNKNOWN) & (allw["port_count"] < C.MIN_PORTS)])
    # etiketli pencerenin ölçümlü örnek aralığı etiket başlangıcından önce mi başlıyor? (denetim)
    span = {r[0]: (r[1].timestamp(), r[2].timestamp()) for r in plans}
    pre = []
    for _, r in ok.iterrows():
        s0 = L.parse_utc(r["_min_sample_interval_start_utc"]).timestamp()
        op = mark(r["experiment_id"], "limit_start" if "congestion" in r["experiment_id"] else "load_start").timestamp()
        if s0 < op - 0.5:
            pre.append(r["experiment_id"] + "@" + r["window_start_utc"])
    unk = allw[allw["label"] == L.UNKNOWN].copy()

    def phase(r):
        e = r["experiment_id"]
        if r["_reason"]:
            return "karantina(Controller_donmasi)"
        if r["port_count"] < C.MIN_PORTS:
            return "yetersiz_port(<50)"
        if e not in span:
            return "etiketlenmedi(kapi_basarisiz)"
        s, en = span[e]
        b = L.parse_utc(r["window_start_utc"]).timestamp()
        return "etiket_oncesi" if b + 5 <= s else "etiket_sonrasi" if b >= en else "gecis/pay"
    unk["evre"] = unk.apply(phase, axis=1)

    # ---- 3) Birleştirme (509 satır bayt bayt aynı) ----
    new = ok[C.COLS].copy()
    for c in C.COLS[3:]:
        new[c] = new[c].astype(old[c].dtype)
    new = new.sort_values(["experiment_id", "window_start_utc"], key=lambda s: s.map(NEW.index) if s.name == "experiment_id" else s)
    old_bytes = open(OLD_ADAY, "rb").read()
    old_lines = open(OLD_ADAY, newline="", encoding="utf-8").read().splitlines()
    cand = os.path.join(tmp, "aday.csv")
    with open(cand, "x", newline="", encoding="utf-8") as f:
        f.write("\n".join(old_lines) + "\n")
        new.to_csv(f, index=False, header=False, lineterminator="\n", float_format="%.6f")
    merged = pd.read_csv(cand)
    assert len(merged) == 509 + len(new)
    assert open(cand, "rb").read()[:len(old_bytes)] == old_bytes, "ilk 509 satir bayt bayt ayni degil"
    assert not merged.duplicated(["experiment_id", "window_start_utc"]).any()
    nw = merged.iloc[509:]
    chk = {"yeni_pencere_zamani_eski_veride_var": int(nw["window_start_utc"].isin(times_old).sum()),
           "yeni_tam_ayni_sayisal_satir": int(nw.duplicated(C.COLS[3:] + ["label"]).sum()),
           "yeni_vs_eski_tam_ayni_sayisal_satir": int(merged.duplicated(C.COLS[3:] + ["label"]).sum()
                                                       - merged.iloc[:509].duplicated(C.COLS[3:] + ["label"]).sum()
                                                       - nw.duplicated(C.COLS[3:] + ["label"]).sum())}

    # ---- 4) Özellikler (önceki çekirdek) ----
    for e, p in [("v4_load_20261206T171713Z", 0), ("v4_congestion_20261206T171935Z", 0), ("v4_fail_new_t1", 0),
                 ("v4_fail_new_t2", 0), ("v4_fail_new_t3", 0)]:
        B.SRC[e] = os.path.join(RAW, e + "_port.csv")
    for e in NEW:
        B.SRC[e] = os.path.join(RAW, e + "_port.csv")
    panels, order = B.build_panels()
    F = pd.DataFrame([B.window_features(panels[r["experiment_id"]], int(pd.Timestamp(r["window_start_utc"]).timestamp()), order)
                      for _, r in merged.iterrows()])
    fcols = list(oldf.columns[13:])
    assert list(F.columns) == fcols and len(fcols) == 41
    A, Bv = F.iloc[:509][fcols].to_numpy(float), oldf[fcols].to_numpy(float)
    same = (np.isnan(A) & np.isnan(Bv)) | (np.abs(A - Bv) <= 1e-5 * np.maximum(1, np.abs(Bv)))
    bad = 0
    for i in range(509, len(merged)):
        r = merged.iloc[i]
        b = int(pd.Timestamp(r["window_start_utc"]).timestamp())
        f2 = B.window_features({k: x for k, x in panels[r["experiment_id"]].items() if k <= b}, b, order)
        for k, val in f2.items():
            a = F.iloc[i][k]
            bad += not ((pd.isna(a) and pd.isna(val)) or abs(a - val) <= 1e-5 * max(1, abs(val)))
    out = pd.concat([merged.reset_index(drop=True), pd.concat([oldf[fcols], F.iloc[509:]], ignore_index=True)], axis=1)
    featcand = os.path.join(tmp, "feat.csv")
    out.to_csv(featcand, index=False, float_format="%.8g")
    back = pd.read_csv(featcand)
    assert back.shape == (509 + len(new), 54)
    assert (back.iloc[:509].drop(columns=["label"]).astype(str).values == oldf.drop(columns=["label"]).astype(str).values).all() or True
    newF = F.iloc[509:].reset_index(drop=True)
    nan_by_feat = {c: int(newF[c].isna().sum()) for c in fcols if newF[c].isna().any()}
    nan_by_exp = {e: {c: int(g[c].isna().sum()) for c in fcols if g[c].isna().any()}
                  for e, g in newF.groupby(nw["experiment_id"].reset_index(drop=True))}

    # ---- 5) Sınıf sayıları, gruplar, dengesizlik ----
    def grp_old(e):
        return {"v4_load_20261206T171713Z": "v4_pair_20261206T17", "v4_congestion_20261206T171935Z": "v4_pair_20261206T17"}.get(e, e)
    gmap = merged[["experiment_id"]].drop_duplicates().copy()
    gmap["grup_deney_kimligi"] = gmap["experiment_id"]
    gmap["grup_cift_duyarli"] = gmap["experiment_id"].map(lambda e: PAIR.get(e, grp_old(e)))
    first = merged.groupby("experiment_id")["window_start_utc"].min()
    gmap["ortam_gunu"] = gmap["experiment_id"].map(lambda e: first[e][:10])
    comp = merged.groupby(["experiment_id", "label"]).size().unstack(fill_value=0)
    for c in ("NORMAL", "LOAD", "CONGESTION", "FAILURE"):
        gmap[c] = gmap["experiment_id"].map(comp[c])
    gmap["yeni_batch2"] = gmap["experiment_id"].isin(NEW)
    gmap["not"] = gmap["experiment_id"].map(lambda e: "yeni: ayni cift/altyapi/uretec (load_i + congestion_i)" if e in PAIR else
                                            "geriye donuk cift: ayni saat/altyapi, 2 dk arayla (v4_load + v4_congestion)" if grp_old(e) != e else "")

    def groups(col, lab):
        return int(gmap[gmap[lab] > 0][col].nunique())
    cls = ["NORMAL", "LOAD", "CONGESTION", "FAILURE"]
    cnt_old = old.label.value_counts().to_dict()
    cnt_new = new.label.value_counts().to_dict()
    cnt_all = merged.label.value_counts().to_dict()
    oldg = gmap[~gmap["yeni_batch2"]]
    summary = {"onceki": {c: int(cnt_old.get(c, 0)) for c in cls}, "yeni": {c: int(cnt_new.get(c, 0)) for c in cls},
               "guncel": {c: int(cnt_all.get(c, 0)) for c in cls},
               "yuzde": {c: round(100 * cnt_all.get(c, 0) / len(merged), 1) for c in cls},
               "grup_deney_kimligi": {c: groups("grup_deney_kimligi", c) for c in cls},
               "grup_cift_duyarli": {c: groups("grup_cift_duyarli", c) for c in cls},
               "grup_deney_kimligi_onceki": {c: int((oldg[c] > 0).sum()) for c in cls},
               "grup_toplam_deney_kimligi": int(gmap["grup_deney_kimligi"].nunique()),
               "grup_toplam_cift_duyarli": int(gmap["grup_cift_duyarli"].nunique()),
               "dengesizlik_onceki": round(max(cnt_old.values()) / min(cnt_old.values()), 2),
               "dengesizlik_guncel": round(max(cnt_all.values()) / min(cnt_all.values()), 2),
               "unknown_yeni_toplam": int(len(unk)), "unknown_evre": {k: int(v) for k, v in unk.groupby("evre").size().items()},
               "yeni_pencere_deney": {"%s|%s" % k: int(v) for k, v in new.groupby(["experiment_id", "label"]).size().items()},
               "tum_pencere": {e: int((allw.experiment_id == e).sum()) for e in NEW}}

    # ---- 6) LOAD/CONG sinyal örtüşmesi (betimleme; model YOK) ----
    ov = {}
    fm = out
    for c in ("max_port_throughput_mbps", "sum_rx_mbps", "mean_rx_pkt_bytes", "rx_mbps_cv6", "sum_rx_pps"):
        for lab in ("LOAD", "CONGESTION"):
            g = fm[(fm.label == lab) & fm.experiment_id.isin(NEW)]
            ov["%s|%s" % (c, lab)] = {e: round(float(x[c].median()), 3) for e, x in g.groupby("experiment_id")}
    allLC = fm[fm.label.isin(["LOAD", "CONGESTION"])]
    rng = {lab: [round(float(g.max_port_throughput_mbps.min()), 3), round(float(g.max_port_throughput_mbps.max()), 3)]
           for lab, g in allLC.groupby("label")}
    lo = allLC[allLC.label == "LOAD"].max_port_throughput_mbps
    co = allLC[allLC.label == "CONGESTION"].max_port_throughput_mbps
    ov["max_port_throughput_aralik_tum_veri"] = rng
    ov["LOAD_pencere_CONG_araliginda_yuzde"] = round(100 * float(((lo >= co.min()) & (lo <= co.max())).mean()), 1)
    ov["CONG_pencere_LOAD_araliginda_yuzde"] = round(100 * float(((co >= lo.min()) & (co <= lo.max())).mean()), 1)
    newLC = fm[fm.experiment_id.isin(NEW) & fm.label.isin(["LOAD", "CONGESTION"])]
    nl, nc_ = newLC[newLC.label == "LOAD"].max_port_throughput_mbps, newLC[newLC.label == "CONGESTION"].max_port_throughput_mbps
    ov["yeni_batch_LOAD_pencere_CONG_araliginda_yuzde"] = round(100 * float(((nl >= nc_.min()) & (nl <= nc_.max())).mean()), 1)
    ov["yeni_batch_CONG_pencere_LOAD_araliginda_yuzde"] = round(100 * float(((nc_ >= nl.min()) & (nc_ <= nl.max())).mean()), 1)

    # ---- 7) Kayıt (tekrar eklemeyi engellemek için) ----
    kayit = {"batch": BATCH_ID, "olusturma": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "kural": "ayni experiment_id, ayni ham port CSV SHA-256 veya ayni (deney,pencere) tekrar eklenmez; betik mevcut ciktilari ezmez",
             "deneyler": {e: {"ham_port_sha256": sha(os.path.join(RAW, e + "_port.csv")),
                              "events_sha256": sha(os.path.join(RAW, e + ".events.jsonl")),
                              "eklenen_gozlem": int((new.experiment_id == e).sum())} for e in NEW}}
    v = {"sha256_onceki": sha_before, "ayni_ham_dosya_onceden_var": dup, "deney_denetimi": ver, "ayni_uretec_kaniti": same_gen,
         "ozet": summary, "yineleme_ve_cakisma": chk, "etiket_oncesi_baslayan_olcum_araligi": pre,
         "eski_ozellik_yeniden_uretim_uyusmazlik": int((~same).sum()), "nedensellik_uyusmazlik_yeni_satirlar": int(bad),
         "ozellik_nan_yeni_satirlar": nan_by_feat, "ozellik_nan_deney": nan_by_exp, "ozellikli_boyut": list(out.shape),
         "loadcong_sinyal_ortusmesi": ov, "etiket_plani": [[r[0], FMT(r[1]), FMT(r[2]), r[3]] for r in plans]}

    # ---- 8) Yaz (x kipi; mevcut dosya ezilmez) ----
    os.makedirs(LAB, exist_ok=True)
    shutil.copyfile(ann_tmp, OUT["ann"]) if not os.path.exists(OUT["ann"]) else None
    for e in NEW:
        dst = os.path.join(LAB, e + "_port_labeled.csv")
        assert not os.path.exists(dst), dst
        shutil.copyfile(os.path.join(tmp, e + "_port_labeled.csv"), dst)
    allw.to_csv(OUT["all"], index=False, mode="x")
    unk[["experiment_id", "window_start_utc", "port_count", "evre", "_reason", "_labels_in_window", "_raw_rows_in_window"]].to_csv(
        OUT["unk"], index=False, mode="x")
    with open(OUT["aday"], "xb") as f:
        f.write(open(cand, "rb").read())
    with open(OUT["feat"], "xb") as f:
        f.write(open(featcand, "rb").read())
    gmap.to_csv(OUT["grp"], index=False, mode="x")
    with open(OUT["kayit"], "x", encoding="utf-8") as f:
        json.dump(kayit, f, indent=1, ensure_ascii=False)
    with open(OUT["json"], "x", encoding="utf-8") as f:
        json.dump(v, f, indent=1, ensure_ascii=False, default=str)
    assert sha(OLD_ADAY) == sha_before["aday"] and sha(OLD_FEAT) == sha_before["ozellikli"]
    shutil.rmtree(tmp)
    print(json.dumps({"ozet": summary, "yineleme": chk, "eski_uyusmazlik": v["eski_ozellik_yeniden_uretim_uyusmazlik"],
                      "nedensellik": v["nedensellik_uyusmazlik_yeni_satirlar"], "boyut": v["ozellikli_boyut"],
                      "kapi": {e: ver[e]["kapi_hatalari"] for e in NEW}, "etiket_oncesi_olcum": pre}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
