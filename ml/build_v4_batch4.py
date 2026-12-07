"""Aşama 10 - v4 BATCH4 aday veri seti (YALNIZCA çevrimdışı; model eğitimi / SMOTE / yeni deney YOK).

Girdi : datasets/stage10_ag_duzeyi_v4_batch3_aday.csv (565) + batch3_ozellikli_aday.csv (565 x 54) -- DEĞİŞTİRİLMEZ
        datasets/stage10_v4_manual/v4_cmp_tcp_*  (operatör işaretleri, ping, tc, alıcı baytı)
        datasets/manual_runs/_raw/v4_cmp_tcp_*   (port CSV, events.jsonl, link_telemetry.jsonl)
Yeni  : v4_cmp_tcp_load_20261207T165602Z (LOAD) + v4_cmp_tcp_congestion_20261207T165943Z (CONGESTION): karşılaştırmalı ÇİFT.
Etiket: operatör işaretleri +3 sn / -3 sn pay (önceki LOAD/CONGESTION kuralı). Kapıları geçmeyen deney tamamen UNKNOWN.
Hiçbir mevcut dosya ezilmez (x kipi). Kullanım: ml/.venv/bin/python ml/build_v4_batch4.py
"""
import csv, datetime as dt, glob, hashlib, json, os, re, shutil, sys, tempfile
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_v4_candidate as C          # noqa: E402
import build_v4_features as B           # noqa: E402
import build_v4_batch2 as B2            # noqa: E402  (yalnız denetim yardımcıları)
from utils import dataset_labels as L   # noqa: E402

D, RAW, V4 = B.D, os.path.join(B.D, "manual_runs", "_raw"), os.path.join(B.D, "stage10_v4_manual")
B2.BDIR = V4                            # işaret dosyaları doğrudan stage10_v4_manual altında
LAB = os.path.join(V4, "labeled")
OLD_ADAY = os.path.join(D, "stage10_ag_duzeyi_v4_batch3_aday.csv")
OLD_FEAT = os.path.join(D, "stage10_ag_duzeyi_v4_batch3_ozellikli_aday.csv")
OLD_GRP = os.path.join(D, "stage10_v4_batch3_grup_haritasi.csv")
OUT = {k: os.path.join(D, v) for k, v in {
    "aday": "stage10_ag_duzeyi_v4_batch4_aday.csv", "feat": "stage10_ag_duzeyi_v4_batch4_ozellikli_aday.csv",
    "unk": "stage10_v4_batch4_unknown_pencereler.csv", "json": "stage10_v4_batch4_dogrulama.json",
    "grp": "stage10_v4_batch4_grup_haritasi.csv", "kayit": "stage10_v4_batch4_deney_kayit.json"}.items()}
OUT["ann"] = os.path.join(V4, "annotations_v4_batch4_yeni.csv")
OUT["all"] = os.path.join(LAB, "v4_batch4_new_windows_all_with_unknown.csv")
LD, CG = "v4_cmp_tcp_load_20261207T165602Z", "v4_cmp_tcp_congestion_20261207T165943Z"
NEW, PAIR = [LD, CG], "v4_cmp_tcp_20261207T1656"
MARGIN, GUARD = C.MARGIN, 15
FMT, mark, sha = B2.FMT, B2.mark, B2.sha
sec = lambda n: dt.timedelta(seconds=n)


def tc_parse(e):
    t = open(os.path.join(V4, e + "_tc.txt")).read()
    m = re.search(r"qdisc tbf \S+ parent \S+ rate (\d+)(K|M)bit", t)
    d = re.search(r"qdisc tbf.*?\n Sent (\d+) bytes (\d+) pkt \(dropped (\d+), overlimits (\d+)", t, re.S)
    kbit = int(m.group(1)) * (1000 if m.group(2) == "M" else 1)
    rest = open(os.path.join(V4, e + "_tc_restored.txt")).read()
    return {"tbf_kbit": kbit, "gecen_bayt": int(d.group(1)), "gecen_paket": int(d.group(2)), "dropped": int(d.group(3)),
            "overlimits": int(d.group(4)), "tc_geri_alindi": "tbf" not in rest, "geri_yuklenen": rest.split()[1] if rest.split() else None}


def verify(e):
    kind = "LOAD" if e == LD else "CONGESTION"
    g, r = [], {"tur": kind}
    ps, ls, le = mark(e, "ping_start"), mark(e, "load_start"), mark(e, "load_end")
    a0, b0 = (mark(e, "limit_start"), mark(e, "limit_end")) if kind == "CONGESTION" else (ls, le)
    la, lb = a0 + sec(MARGIN), b0 - sec(MARGIN)
    r["isaretler"] = {"ping_start": FMT(ps), "load_start": FMT(ls), "load_end": FMT(le), "limit_start": FMT(a0), "limit_end": FMT(b0)}
    r["eksik_isaret_dosyalari"] = [n for n in ("ping_end", "tcp_bytes", "receiver_error", "tc_apply_before", "tc_apply_after")
                                   if not os.path.exists(os.path.join(V4, "%s_%s.txt" % (e, n)))]
    if not (ps < ls <= a0 <= b0 <= le):
        g.append("isaret_sirasi")
    tcp = int(open(os.path.join(V4, e + "_received_bytes.txt")).read().strip())
    dur = (le - ls).total_seconds()
    r.update({"etiket_araligi": [FMT(la), FMT(lb)], "tcp_alici_bayt": tcp, "yuk_suresi_s": dur,
              "tcp_alici_mbps": round(tcp * 8 / dur / 1e6, 3), "trafik_cikti": open(os.path.join(V4, e + "_traffic.txt")).read().strip()})
    wu = re.search(r"(\d+) packets transmitted, (\d+) packets received", open(os.path.join(V4, e + "_warmup.txt")).read())
    r["isinma_ping"] = wu.groups()
    r["ping"] = B2.ping_info(e, ps, a0, b0)
    r["ping_ek_not"] = "ping_end kaydi yok; ping suresi 75 deneme x 1 sn varsayimiyla ping_start'tan hesaplandi"
    r["port"] = B2.port_facts(e, la, lb, ls, le)
    wire = max((v["rx_bayt_farki"] for k, v in r["port"].items() if isinstance(v, dict) and "rx_bayt_farki" in v), default=None)
    r["tel_bayt_tcp_bayt_orani"] = round(wire / tcp, 3) if wire else None
    if tcp <= 0 or not r["port"]["aktif_portlar"] or r["ping"]["kayip"]:
        g.append("alici_bayt_aktif_port_veya_ping_kaybi")
    ev, cnt = B2.events_info(e)
    r["olaylar"] = cnt
    ay = [x for x in ev if x["event"].startswith(("LINK_FAILURE", "LINK_DOWN", "TOPO_LINK_REMOVED", "NO_ALTERNATIVE", "PORT_FAILED"))]
    r["ariza_benzeri_olaylar"] = [[x["t_utc"], x["event"]] for x in ay]
    # özelliklerin 15 sn geri bakışı da dâhil: etiket başlangıcından 15 sn önce - bitiş arası olay var mı?
    bad = [x for x in ay if la.timestamp() - GUARD <= x["t_epoch"] <= lb.timestamp() + 5]
    if bad:
        g.append("etiket_araliginda_ariza_olayi")
    r["telemetri"] = B2.telemetry_info(e, la - sec(GUARD), lb)
    if r["telemetri"]["etiket_araligi_down_durumu"]:
        g.append("telemetri_down")
    polls, gaps = B2.poll_gaps(os.path.join(RAW, e + "_port.csv"))
    r["toplayici_bosluklari"] = gaps
    if gaps:
        g.append("toplayici_boslugu")
    d = pd.read_csv(os.path.join(RAW, e + "_port.csv"), usecols=["timestamp_utc", "experiment_id"])
    r["port_csv"] = {"satir": int(len(d)), "ilk": d.timestamp_utc.iloc[0], "son": d.timestamp_utc.iloc[-1], "deney_idleri": sorted(set(d.experiment_id)),
                     "etiket_oncesi_gecmis_sn": round(la.timestamp() - C.to_epoch(d.timestamp_utc.iloc[0]), 1)}
    rt = r["ping"]["evre"]
    r["rtt_sirasinda_medyan_ms"], r["rtt_once_medyan_ms"] = rt["sirasinda"]["medyan"], rt["once"]["medyan"]
    if kind == "CONGESTION":
        tc = tc_parse(e); cap = tc["tbf_kbit"] / 1000
        r["tc"], r["tc_sinir_mbps"] = tc, cap
        r["alici_mbps_tc_sinirina_orani"] = round(r["tcp_alici_mbps"] / cap, 3)
        r["rtt_artis_carpani"] = round(rt["sirasinda"]["medyan"] / rt["once"]["medyan"], 1)
        if not (tc["dropped"] > 0 and tc["tc_geri_alindi"] and r["alici_mbps_tc_sinirina_orani"] <= 1.02 and r["rtt_artis_carpani"] >= 3):
            g.append("tc_kaniti")
        note = ("tc TBF %d Kbit (limit %s-%s UTC); tc dropped=%d, overlimits=%d; aliciada %d bayt = %.3f Mbps (sinirin %%%.1f'i); "
                "RTT once medyan %.1f -> sirasinda %.1f ms; %d/%d ping; fq_codel geri yuklendi"
                % (tc["tbf_kbit"], FMT(a0), FMT(b0), tc["dropped"], tc["overlimits"], tcp, r["tcp_alici_mbps"],
                   100 * r["alici_mbps_tc_sinirina_orani"], rt["once"]["medyan"], rt["sirasinda"]["medyan"], r["ping"]["alinan"], r["ping"]["gonderilen"]))
        lab, src = L.CONGESTION, "drop_counters"
    else:
        if not r["tcp_alici_mbps"] > 0.5:
            g.append("yuk_hizi")
        note = ("TCP yuk %s-%s UTC (operator load_start/load_end); aliciada %d bayt = %.3f Mbps; ping %d/%d, tc/limit yok"
                % (FMT(ls), FMT(le), tcp, r["tcp_alici_mbps"], r["ping"]["alinan"], r["ping"]["gonderilen"]))
        lab, src = L.LOAD, "traffic_generator"
    r["kapi_hatalari"] = g
    return r, ((e, la, lb, lab, src, note) if not g else None)


def main():
    for p in OUT.values():
        assert not os.path.exists(p), "var olan dosya ezilmez: " + p
    old, oldf = pd.read_csv(OLD_ADAY), pd.read_csv(OLD_FEAT)
    assert len(old) == 565 and oldf.shape == (565, 54) and not set(NEW) & set(old.experiment_id)
    before = {"aday": sha(OLD_ADAY), "ozellikli": sha(OLD_FEAT), "grup": sha(OLD_GRP)}
    prior = {sha(p): p for p in glob.glob(os.path.join(D, "**", "*_port*.csv"), recursive=True) + [os.path.join(D, "port_metrics.csv")]
             if os.path.exists(p) and not any(e in p for e in NEW) and "/labeled/" not in p}
    dup = {e: prior.get(sha(os.path.join(RAW, e + "_port.csv"))) for e in NEW}
    assert not any(dup.values()), dup
    ver, plans = {}, []
    for e in NEW:
        ver[e], p = verify(e)
        if p:
            plans.append(p)
    meta = {e: json.load(open(os.path.join(D, "manual_runs", e, "meta.json"))) for e in NEW}
    ver["ayni_uretec_kaniti"] = {
        "trafik_komutu_kayitli": False, "traffic_txt": {e: ver[e]["trafik_cikti"] for e in NEW},
        "meta_git_commit": sorted({m["git_commit"] for m in meta.values()}), "meta_host": sorted({m["host"] for m in meta.values()}),
        "meta_params_hepsi_bos": all(m["params"] == {} for m in meta.values()),
        "aktif_port_kumeleri": {e: ver[e]["port"]["aktif_portlar"] for e in NEW},
        "aktif_port_kumesi_ayni": ver[LD]["port"]["aktif_portlar"] == ver[CG]["port"]["aktif_portlar"],
        "tel_bayt_tcp_bayt_orani": {e: ver[e]["tel_bayt_tcp_bayt_orani"] for e in NEW},
        "uyarı": "Komut/parametre dosyaya kaydedilmedi; ayni uretecin kullanildigi yalniz DOLAYLI kanitla (ayni aktif portlar, ayni commit/host, bos params) desteklenir, KANITLANAMADI."}
    ver["uygulanan_vs_gerceklesen"] = {
        "uygulanan_trafik_hizi": "kayitli degil (komut/hiz parametresi yok)",
        "LOAD_gerceklesen_tcp_mbps": ver[LD]["tcp_alici_mbps"], "CONGESTION_gerceklesen_tcp_mbps": ver[CG]["tcp_alici_mbps"],
        "CONGESTION_tc_siniri_mbps": ver[CG].get("tc_sinir_mbps"),
        "oran_CONG_LOAD": round(ver[CG]["tcp_alici_mbps"] / ver[LD]["tcp_alici_mbps"], 3)}
    assert len(plans) == 2, {e: ver[e]["kapi_hatalari"] for e in NEW}

    tmp = tempfile.mkdtemp(prefix="v4b4_")
    ann_tmp = os.path.join(tmp, "annotations.csv")
    with open(ann_tmp, "x", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n"); w.writerow(L.ANNOTATION_COLUMNS)
        for r in plans:
            w.writerow([r[0], FMT(r[1]), FMT(r[2])] + list(r[3:]))
    ann = L.load_annotations(ann_tmp)
    parts, stats = [], {}
    for e in NEW:
        raw, lab = os.path.join(RAW, e + "_port.csv"), os.path.join(tmp, e + "_port_labeled.csv")
        stats[e] = L.apply_annotations(raw, ann_tmp, lab)
        wdf = C.aggregate_windows(raw, lab, ann); wdf["experiment_id"] = e
        parts.append(wdf)
    allw = pd.concat(parts, ignore_index=True)
    ok = allw[(allw.label != L.UNKNOWN) & (allw.port_count >= C.MIN_PORTS)]
    assert not len(allw[(allw.label != L.UNKNOWN) & (allw.port_count < C.MIN_PORTS)])
    unk = allw[allw.label == L.UNKNOWN].copy()
    span = {r[0]: (r[1].timestamp(), r[2].timestamp()) for r in plans}
    def phase(r):
        s, en = span[r["experiment_id"]]; b = L.parse_utc(r["window_start_utc"]).timestamp()
        if r["port_count"] < C.MIN_PORTS: return "yetersiz_port(<50)"
        return "etiket_oncesi" if b + 5 <= s else "etiket_sonrasi" if b >= en else "gecis/pay"
    unk["evre"] = unk.apply(phase, axis=1)

    new = ok[C.COLS].copy()
    for c in C.COLS[3:]:
        new[c] = new[c].astype(old[c].dtype)
    new = new.sort_values(["experiment_id", "window_start_utc"], key=lambda s: s.map(NEW.index) if s.name == "experiment_id" else s)
    ob = open(OLD_ADAY, "rb").read()
    lines = open(OLD_ADAY, newline="", encoding="utf-8").read().splitlines()
    cand = os.path.join(tmp, "aday.csv")
    with open(cand, "x", newline="", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
        new.to_csv(f, index=False, header=False, lineterminator="\n", float_format="%.6f")
    merged = pd.read_csv(cand)
    n0 = len(old)
    assert len(merged) == n0 + len(new) and open(cand, "rb").read()[:len(ob)] == ob
    assert not merged.duplicated(["experiment_id", "window_start_utc"]).any()
    nw = merged.iloc[n0:]
    num = C.COLS[3:] + ["label"]
    spn = lambda df: (lambda t: (t.min(), t.max() + 5))(df["window_start_utc"].map(lambda s: L.parse_utc(s).timestamp()))
    ovl = {e: [x for x in old.experiment_id.unique() if (lambda s, a: s[0] < a[1] and a[0] < s[1])(spn(old[old.experiment_id == x]), spn(merged[merged.experiment_id == e]))] for e in NEW}
    a, b = spn(merged[merged.experiment_id == LD]), spn(merged[merged.experiment_id == CG])
    chk = {"yeni_pencere_zamani_eski_veride_var": int(nw.window_start_utc.isin(set(old.window_start_utc)).sum()),
           "yeni_iki_deney_arasi_zaman_kesisimi": bool(a[0] < b[1] and b[0] < a[1]), "yeni_aralik_eski_deneylerle_kesisen": ovl,
           "yeni_icinde_tam_ayni_sayisal_satir": int(nw.duplicated(num).sum()),
           "yeni_vs_eski_tam_ayni_sayisal_satir": int(merged.duplicated(num).sum() - old.duplicated(num).sum() - nw.duplicated(num).sum()),
           "tum_veride_tekrar_deney_pencere": int(merged.duplicated(["experiment_id", "window_start_utc"]).sum())}

    for e in set(merged.experiment_id):
        p = os.path.join(RAW, e + "_port.csv")
        if e not in B.SRC and os.path.exists(p):
            B.SRC[e] = p
    for e in NEW:
        B.SRC[e] = os.path.join(RAW, e + "_port.csv")
    panels, order = B.build_panels()
    F = pd.DataFrame([B.window_features(panels[r.experiment_id], int(pd.Timestamp(r.window_start_utc).timestamp()), order) for r in merged.itertuples()])
    fcols = list(oldf.columns[13:]); assert list(F.columns) == fcols and len(fcols) == 41
    A, Bv = F.iloc[:n0][fcols].to_numpy(float), oldf[fcols].to_numpy(float)
    same = (np.isnan(A) & np.isnan(Bv)) | (np.abs(A - Bv) <= 1e-5 * np.maximum(1, np.abs(Bv)))
    bad = 0
    for i in range(n0, len(merged)):
        r = merged.iloc[i]; b_ = int(pd.Timestamp(r["window_start_utc"]).timestamp())
        f2 = B.window_features({k: x for k, x in panels[r["experiment_id"]].items() if k <= b_}, b_, order)
        for k, val in f2.items():
            x = F.iloc[i][k]; bad += not ((pd.isna(x) and pd.isna(val)) or abs(x - val) <= 1e-5 * max(1, abs(val)))
    out = pd.concat([merged.reset_index(drop=True), pd.concat([oldf[fcols], F.iloc[n0:]], ignore_index=True)], axis=1)
    featcand = os.path.join(tmp, "feat.csv"); out.to_csv(featcand, index=False, float_format="%.8g")
    assert pd.read_csv(featcand).shape == (len(merged), 54)
    newF = F.iloc[n0:].reset_index(drop=True)
    nan_exp = {e: {c: int(g[c].isna().sum()) for c in fcols if g[c].isna().any()} for e, g in newF.groupby(nw.experiment_id.reset_index(drop=True))}
    # özellik zaman geri bakışı: etiketli pencerelerin tüm bakış penceresi kesintisiz mi (port CSV'de boşluk yok)
    # ---- sınıf sayıları / grup haritası ----
    cls = ["NORMAL", "LOAD", "CONGESTION", "FAILURE"]
    gm = pd.read_csv(OLD_GRP); gm["yeni_batch4"] = False
    rows = []
    for e in NEW:
        r = {"experiment_id": e, "grup_deney_kimligi": e, "grup_cift_duyarli": PAIR, "ortam_gunu": "2026-12-07"}
        for c in cls: r[c] = int(((merged.experiment_id == e) & (merged.label == c)).sum())
        r.update({"yeni_batch2": False, "not": "karsilastirmali CIFT (LOAD+CONGESTION; ayni TCP uretec/ayni yol varsayimi, komut kayitli degil): egitim/test ayriminda IKISI AYNI TARAFA konmali",
                  "yeni_batch3": False, "yeni_batch4": True})
        rows.append(r)
    gm = pd.concat([gm, pd.DataFrame(rows)], ignore_index=True)
    for c in ("yeni_batch2", "yeni_batch3", "yeni_batch4"): gm[c] = gm[c].astype(bool)
    co, ca, cn = old.label.value_counts(), merged.label.value_counts(), nw.label.value_counts()
    summ = {"onceki": {c: int(co.get(c, 0)) for c in cls}, "yeni": {c: int(cn.get(c, 0)) for c in cls}, "guncel": {c: int(ca.get(c, 0)) for c in cls},
            "yuzde": {c: round(100 * ca.get(c, 0) / len(merged), 1) for c in cls}, "toplam": int(len(merged)),
            "grup_deney_kimligi": {c: int((gm[c] > 0).sum()) for c in cls},
            "grup_cift_duyarli": {c: int(gm[gm[c] > 0].grup_cift_duyarli.nunique()) for c in cls},
            "grup_toplam_deney_kimligi": int(gm.grup_deney_kimligi.nunique()), "grup_toplam_cift_duyarli": int(gm.grup_cift_duyarli.nunique()),
            "dengesizlik_onceki": round(co.max() / co.min(), 2), "dengesizlik_guncel": round(ca.max() / ca.min(), 2),
            "yeni_pencere_deney": {e: int((nw.experiment_id == e).sum()) for e in NEW},
            "tum_pencere": {e: int((allw.experiment_id == e).sum()) for e in NEW},
            "unknown_yeni": {"toplam": int(len(unk)), **{k: int(v) for k, v in unk.groupby("evre").size().items()}},
            "unknown_deney_evre": {"%s|%s" % k: int(v) for k, v in unk.groupby(["experiment_id", "evre"]).size().items()}}
    fm = out
    nl, nc_ = fm[(fm.experiment_id == LD)], fm[(fm.experiment_id == CG)]
    desc = {c: {"LOAD_medyan": round(float(nl[c].median()), 4), "CONG_medyan": round(float(nc_[c].median()), 4)}
            for c in ("max_port_throughput_mbps", "sum_rx_mbps", "mean_rx_pkt_bytes", "rx_mbps_cv6", "sum_rx_pps") if c in fm}
    desc["max_port_throughput_aralik"] = {"LOAD": [round(float(nl.max_port_throughput_mbps.min()), 3), round(float(nl.max_port_throughput_mbps.max()), 3)],
                                         "CONG": [round(float(nc_.max_port_throughput_mbps.min()), 3), round(float(nc_.max_port_throughput_mbps.max()), 3)]}
    allLo, allCo = fm[(fm.label == "LOAD") & ~fm.experiment_id.isin(NEW)].max_port_throughput_mbps, fm[(fm.label == "CONGESTION") & ~fm.experiment_id.isin(NEW)].max_port_throughput_mbps
    desc["yeni_LOAD_eski_CONG_araliginda_yuzde"] = round(100 * float(((nl.max_port_throughput_mbps >= allCo.min()) & (nl.max_port_throughput_mbps <= allCo.max())).mean()), 1)
    desc["yeni_CONG_eski_LOAD_araliginda_yuzde"] = round(100 * float(((nc_.max_port_throughput_mbps >= allLo.min()) & (nc_.max_port_throughput_mbps <= allLo.max())).mean()), 1)
    kayit = {"batch": "v4_cmp_tcp_batch4", "olusturma": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "kural": "ayni experiment_id, ayni ham port CSV SHA-256 veya ayni (deney,pencere) tekrar eklenmez; betik mevcut ciktilari ezmez",
             "deneyler": {e: {"ham_port_sha256": sha(os.path.join(RAW, e + "_port.csv")), "events_sha256": sha(os.path.join(RAW, e + ".events.jsonl")),
                              "eklenen_gozlem": int((nw.experiment_id == e).sum())} for e in NEW}}
    v = {"sha256_onceki": before, "ayni_ham_dosya_onceden_var": dup, "deney_denetimi": ver, "port_satiri_etiketleme": stats, "ozet": summ,
         "yineleme_ve_cakisma": chk, "eski_ozellik_yeniden_uretim_uyusmazlik": int((~same).sum()), "nedensellik_uyusmazlik_yeni_satirlar": int(bad),
         "ozellik_nan_deney": nan_exp, "ozellikli_boyut": list(out.shape), "load_cong_betimleme": desc,
         "etiket_plani": [[r[0], FMT(r[1]), FMT(r[2]), r[3]] for r in plans]}
    os.makedirs(LAB, exist_ok=True)
    shutil.copyfile(ann_tmp, OUT["ann"])
    for e in NEW:
        dst = os.path.join(LAB, e + "_port_labeled.csv"); assert not os.path.exists(dst), dst
        shutil.copyfile(os.path.join(tmp, e + "_port_labeled.csv"), dst)
    allw.to_csv(OUT["all"], index=False, mode="x")
    unk[["experiment_id", "window_start_utc", "port_count", "evre", "_labels_in_window", "_raw_rows_in_window"]].to_csv(OUT["unk"], index=False, mode="x")
    for k, src in (("aday", cand), ("feat", featcand)):
        with open(OUT[k], "xb") as f: f.write(open(src, "rb").read())
    gm.to_csv(OUT["grp"], index=False, mode="x")
    for k, obj in (("kayit", kayit), ("json", v)):
        with open(OUT[k], "x", encoding="utf-8") as f: json.dump(obj, f, indent=1, ensure_ascii=False, default=str)
    assert (sha(OLD_ADAY), sha(OLD_FEAT), sha(OLD_GRP)) == tuple(before.values())
    shutil.rmtree(tmp)
    print(json.dumps({"ozet": summ, "yineleme": chk, "eski_uyusmazlik": v["eski_ozellik_yeniden_uretim_uyusmazlik"], "nedensellik": v["nedensellik_uyusmazlik_yeni_satirlar"],
                      "boyut": v["ozellikli_boyut"], "nan": nan_exp, "betimleme": desc,
                      "kapilar": {e: ver[e]["kapi_hatalari"] for e in NEW}, "ayni_uretec": ver["ayni_uretec_kaniti"], "uyg": ver["uygulanan_vs_gerceklesen"]}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
