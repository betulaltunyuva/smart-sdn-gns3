"""Aşama 10 - v4 BATCH3 aday veri seti (YALNIZCA çevrimdışı veri işleme; model eğitimi / SMOTE / yeni deney YOK).

Girdi : datasets/stage10_ag_duzeyi_v4_batch2_aday.csv (550) + batch2_ozellikli_aday.csv (550 x 54)  -- DEĞİŞTİRİLMEZ
        datasets/stage10_v4_manual/v4_div_fail_*  (operatör down/up, ping)  ve  datasets/manual_runs/_raw/v4_div_fail_*
        (port CSV, events.jsonl, link_telemetry.jsonl)
Kullanıcı kararı (7 Aralık 2026):
  v4_div_fail_ovs2_ovs4_t1 : 9 FAILURE penceresi (Controller LINK_FAILURE 11:29:27.668 -> LINK_UP 11:30:15.183)
  v4_div_fail_ovs3_ovs4_t1 : yalnız ilk 6 FAILURE penceresi (11:33:45 .. 11:34:15). 11:34:15-11:34:20 penceresi
      (LLDP keşfi ~11:34:18'de bozuldu) UNKNOWN/karantina; sonraki tüm pencereler dışarıda.
  Beklenen: 550 + 15 = 565. NORMAL eklenmez. Hiçbir mevcut dosya ezilmez (x kipi).
Kullanım: ml/.venv/bin/python ml/build_v4_batch3.py
"""
import csv
import datetime as dt
import glob
import hashlib
import json
import os
import shutil
import sys
import tempfile

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_v4_candidate as C          # noqa: E402
import build_v4_features as B           # noqa: E402
from utils import dataset_labels as L   # noqa: E402

D = B.D
RAW = os.path.join(D, "manual_runs", "_raw")
V4 = os.path.join(D, "stage10_v4_manual")
LAB = os.path.join(V4, "labeled")
OLD_ADAY = os.path.join(D, "stage10_ag_duzeyi_v4_batch2_aday.csv")
OLD_FEAT = os.path.join(D, "stage10_ag_duzeyi_v4_batch2_ozellikli_aday.csv")
OLD_GRP = os.path.join(D, "stage10_v4_batch2_grup_haritasi.csv")
OUT = {k: os.path.join(D, v) for k, v in {
    "aday": "stage10_ag_duzeyi_v4_batch3_aday.csv",
    "feat": "stage10_ag_duzeyi_v4_batch3_ozellikli_aday.csv",
    "unk": "stage10_v4_batch3_unknown_pencereler.csv",
    "json": "stage10_v4_batch3_dogrulama.json",
    "grp": "stage10_v4_batch3_grup_haritasi.csv",
    "kayit": "stage10_v4_batch3_deney_kayit.json"}.items()}
OUT["ann"] = os.path.join(V4, "annotations_v4_batch3_yeni.csv")
OUT["all"] = os.path.join(LAB, "v4_batch3_new_windows_all_with_unknown.csv")

E1, E2 = "v4_div_fail_ovs2_ovs4_t1", "v4_div_fail_ovs3_ovs4_t1"
NEW = [E1, E2]
EXPECT = {E1: 9, E2: 6}
QUAR_START = "2026-12-07T11:34:15Z"      # karantina: LLDP keşfi ~11:34:18 bozuldu (pencere 11:34:15-11:34:20)
FMT = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S") + (".%03dZ" % (t.microsecond // 1000) if t.microsecond else "Z")


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def mark(e, name):
    return L.parse_utc(open(os.path.join(V4, "%s_%s.txt" % (e, name))).read().strip().split("=")[-1])


def events(e):
    return [json.loads(l) for l in open(os.path.join(RAW, e + ".events.jsonl"))]


def rx_freeze(e, ends, t0, t1):
    """Arızalı bağlantının iki ucunda, etiket aralığı [t0, t1] içinde rx_packets farkı (ham port CSV).
    Fark 0 ise uca hiç paket gelmemiştir (fiziksel kopuş kanıtı). Ayrıca aralıktan önceki son artış zamanı."""
    d = pd.read_csv(os.path.join(RAW, e + "_port.csv"))
    d["_t"] = d["timestamp_utc"].map(lambda s: L.parse_utc(s).timestamp())
    out = {}
    for dpid_hex, port in ends:
        g = d[(d.dpid_hex == dpid_hex) & (d.port_no == port)].sort_values("_t")
        inside = g[(g._t >= t0.timestamp()) & (g._t <= t1.timestamp())]
        before = g[g._t < t0.timestamp()]
        inc = before[before.rx_packets.diff() > 0]
        out["%s:%d" % (dpid_hex[-4:], port)] = {
            "aralik_icinde_rx_packets_farki": int(inside.rx_packets.iloc[-1] - inside.rx_packets.iloc[0]) if len(inside) > 1 else None,
            "aralik_icinde_ornek": int(len(inside)),
            "aralik_oncesi_son_rx_artisi_ornek": inc.timestamp_utc.iloc[-1] if len(inc) else None}
    return out


def verify_and_plan():
    """Ham kayıtlardan etiket aralıklarını yeniden türetir. [(plan satırı)], doğrulama sözlüğü."""
    sec = lambda n: dt.timedelta(seconds=n)
    v, plan = {}, []
    # ---- E1: Controller LINK_FAILURE -> LINK_UP (önceki FAILURE kuralı, pay yok) ----
    ev = events(E1)
    f = next(x for x in ev if x["event"] == "LINK_FAILURE")
    pair = {(f["src_dpid"], f["src_port"]), (f["dst_dpid"], f["dst_port"])}
    up = next(x for x in ev if x["event"] == "LINK_UP" and x["t_epoch"] > f["t_epoch"]
              and {(x["src_dpid"], x["src_port"]), (x["dst_dpid"], x["dst_port"])} == pair)
    d1, u1 = L.parse_utc(f["t_utc"]), L.parse_utc(up["t_utc"])
    od, ou = mark(E1, "down"), mark(E1, "up")
    v[E1] = {"controller_down": FMT(d1), "controller_up": FMT(u1), "operator_down": FMT(od), "operator_up": FMT(ou),
             "link": "%s:%d<->%s:%d" % (f["src_dpid"][-4:], f["src_port"], f["dst_dpid"][-4:], f["dst_port"]),
             "olaylar": {k: sum(x["event"] == k for x in ev) for k in ("LINK_FAILURE", "ALTERNATIVE_PATH", "NO_ALTERNATIVE_PATH", "LINK_UP")},
             "rx_donma": rx_freeze(E1, sorted(pair), d1, u1)}
    plan.append((E1, d1, u1, L.FAILURE, "physical_link_down",
                 "GNS3 Suspend/Resume; Controller LINK_FAILURE %s -> LINK_UP %s UTC (events.jsonl; link %s); operator down=%s up=%s (capraz kontrol); "
                 "arizali baglanti uclarinda rx_packets donuyor" % (FMT(d1), FMT(u1), v[E1]["link"], FMT(od), FMT(ou))))
    # ---- E2: ilk arıza c544:6<->ae4b:7. Fiziksel kopuş = operatör down (+3 sn pay), ham rx sayaç donmasıyla doğrulanır ----
    ev = events(E2)
    f = next(x for x in ev if x["event"] == "LINK_FAILURE")
    ends = sorted({(f["src_dpid"], f["src_port"]), (f["dst_dpid"], f["dst_port"])})
    od, ou = mark(E2, "down"), mark(E2, "up")
    start, end = od + sec(C.MARGIN), L.parse_utc(QUAR_START)
    firsts = [x for x in ev if x["event"] == "LINK_FAILURE"]
    v[E2] = {"controller_ilk_link_failure": f["t_utc"], "ilk_ariza_linki": "%s:%d<->%s:%d" % (f["src_dpid"][-4:], f["src_port"], f["dst_dpid"][-4:], f["dst_port"]),
             "operator_down": FMT(od), "operator_up": FMT(ou), "etiket_araligi": [FMT(start), FMT(end)],
             "controller_link_failure_olaylari": [[x["t_utc"], "%s:%d<->%s:%d" % (x["src_dpid"][-4:], x["src_port"], x["dst_dpid"][-4:], x["dst_port"])] for x in firsts],
             "controller_link_up_olaylari_E2_kayit_icinde": [x["t_utc"] for x in ev if x["event"] == "LINK_UP" and x["t_utc"] > f["t_utc"]],
             "rx_donma": rx_freeze(E2, ends, od, end)}
    plan.append((E2, start, end, L.FAILURE, "physical_link_down",
                 "GNS3 Suspend; operator down=%s (+%d sn pay -> %s); arizali baglanti (c544:6<->ae4b:7) uclarinda rx_packets operator down'dan sonra "
                 "donuk; Controller LINK_FAILURE %s (LLDP zaman asimi, gecikmeli). Bitis %s: LLDP kesfi ~11:34:18 bozuldu (kullanici karari), sonrasi UNKNOWN"
                 % (FMT(od), C.MARGIN, FMT(start), f["t_utc"], FMT(end))))
    for e in NEW:
        ps, pe = mark(e, "ping_start"), mark(e, "ping_end")
        txt = open(os.path.join(V4, e + "_ping.txt")).read()
        v[e]["ping_ozeti"] = [l for l in txt.splitlines() if "packets transmitted" in l or "round-trip" in l]
        v[e]["ping_start"], v[e]["ping_end"] = FMT(ps), FMT(pe)
    return plan, v


def main():
    for k, p in OUT.items():
        assert not os.path.exists(p), "var olan dosya ezilmez: " + p
    old, oldf = pd.read_csv(OLD_ADAY), pd.read_csv(OLD_FEAT)
    assert len(old) == 550 and oldf.shape == (550, 54) and not set(NEW) & set(old["experiment_id"]), "kimlik cakismasi"
    sha_before = {"aday": sha(OLD_ADAY), "ozellikli": sha(OLD_FEAT), "grup": sha(OLD_GRP)}

    # ---- 0) yinelenen ham dosya ----
    prior = {}
    for p in glob.glob(os.path.join(D, "**", "*_port*.csv"), recursive=True) + [os.path.join(D, "port_metrics.csv")]:
        if os.path.exists(p) and not any(e in p for e in NEW) and "/labeled/" not in p:
            prior[sha(p)] = p
    dup = {e: prior.get(sha(os.path.join(RAW, e + "_port.csv"))) for e in NEW}
    assert not any(dup.values()), dup

    plan, ver = verify_and_plan()
    tmp = tempfile.mkdtemp(prefix="v4b3_")
    ann_tmp = os.path.join(tmp, "annotations.csv")
    with open(ann_tmp, "x", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(L.ANNOTATION_COLUMNS)
        for r in plan:
            w.writerow([r[0], FMT(r[1]), FMT(r[2])] + list(r[3:]))
    ann = L.load_annotations(ann_tmp)
    parts, stats = [], {}
    for e in NEW:
        raw, lab = os.path.join(RAW, e + "_port.csv"), os.path.join(tmp, e + "_port_labeled.csv")
        stats[e] = L.apply_annotations(raw, ann_tmp, lab)
        wdf = C.aggregate_windows(raw, lab, ann)
        wdf["experiment_id"] = e
        parts.append(wdf)
    allw = pd.concat(parts, ignore_index=True)
    ok = allw[(allw["label"] != L.UNKNOWN) & (allw["port_count"] >= C.MIN_PORTS)]
    assert not len(allw[(allw["label"] != L.UNKNOWN) & (allw["port_count"] < C.MIN_PORTS)])
    got = ok.groupby("experiment_id").size().to_dict()
    assert got == EXPECT, "beklenen pencere sayisi tutmuyor: %s" % got
    assert ok["label"].eq("FAILURE").all()
    # etiketli pencerelerde ISL-down evresi ve ölçüm aralığı kontrolü
    ver["etiketli_pencereler"] = {e: ok[ok.experiment_id == e][["window_start_utc", "port_count", "_isl_down_ports",
                                                                 "_min_sample_interval_start_utc"]].to_dict("records") for e in NEW}

    # ---- UNKNOWN (dosyaya alınmaz; denetim için ayrı) ----
    unk = allw[allw["label"] == L.UNKNOWN].copy()
    span = {r[0]: (r[1].timestamp(), r[2].timestamp()) for r in plan}
    q0 = L.parse_utc(QUAR_START).timestamp()

    def phase(r):
        e, b = r["experiment_id"], L.parse_utc(r["window_start_utc"]).timestamp()
        s, en = span[e]
        if r["port_count"] < C.MIN_PORTS:
            return "yetersiz_port(<50)"
        if e == E2 and q0 <= b < q0 + 5:
            return "karantina(LLDP_kesfi_bozuldu_11:34:18)"
        if e == E2 and b >= q0 + 5:
            return "sonraki_supheli(kullanici_karari)"
        return "etiket_oncesi" if b + 5 <= s else "etiket_sonrasi" if b >= en else "gecis/pay"
    unk["evre"] = unk.apply(phase, axis=1)

    # ---- birleştirme: 550 satır bayt bayt aynı ----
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
    assert len(merged) == 565, len(merged)
    assert open(cand, "rb").read()[:len(old_bytes)] == old_bytes, "ilk 550 satir bayt bayt ayni degil"
    assert not merged.duplicated(["experiment_id", "window_start_utc"]).any()
    nw = merged.iloc[550:]
    num = C.COLS[3:] + ["label"]
    # zaman örtüşmesi: yeni pencere aralıkları eski deneylerin aralıklarıyla kesişiyor mu (aynı takvim saati)?
    def span_of(df):
        t = df["window_start_utc"].map(lambda s: L.parse_utc(s).timestamp())
        return t.min(), t.max() + 5
    ov = {}
    for e in NEW:
        a0, a1 = span_of(merged[merged.experiment_id == e])
        ov[e] = [x for x in old.experiment_id.unique()
                 if (lambda s: s[0] < a1 and a0 < s[1])(span_of(old[old.experiment_id == x]))]
    a, b = span_of(merged[merged.experiment_id == E1]), span_of(merged[merged.experiment_id == E2])
    chk = {"yeni_pencere_zamani_eski_veride_var": int(nw["window_start_utc"].isin(set(old["window_start_utc"])).sum()),
           "yeni_iki_deney_arasi_zaman_kesisimi": bool(a[0] < b[1] and b[0] < a[1]),
           "yeni_aralik_eski_deneylerle_kesisen": ov,
           "yeni_icinde_tam_ayni_sayisal_satir": int(nw.duplicated(num).sum()),
           "yeni_vs_eski_tam_ayni_sayisal_satir": int(merged.duplicated(num).sum() - old.duplicated(num).sum() - nw.duplicated(num).sum()),
           "tum_veride_tekrar_deney_pencere": int(merged.duplicated(["experiment_id", "window_start_utc"]).sum())}
    # yeni satırların eski FAILURE ile tam aynı sayısal olanları (bilgi): kopya değil, boşta pencere
    key = lambda df: set(map(tuple, df[num].round(6).values.tolist()))
    chk["yeni_satir_eski_FAILURE_ile_ayni_deger"] = int(sum(tuple(r) in key(old[old.label == "FAILURE"]) for r in nw[num].round(6).values.tolist()))

    # ---- 41 özellik ----
    from_files = {}
    for p in glob.glob(os.path.join(RAW, "*_port.csv")):
        pass
    for e in ("v4_load_20261206T171713Z", "v4_congestion_20261206T171935Z", "v4_fail_new_t1", "v4_fail_new_t2", "v4_fail_new_t3"):
        B.SRC[e] = os.path.join(RAW, e + "_port.csv")
    for e in sorted(set(old.experiment_id)):
        if e.startswith("v4b_"):
            B.SRC[e] = os.path.join(RAW, e + "_port.csv")
    for e in NEW:
        B.SRC[e] = os.path.join(RAW, e + "_port.csv")
    panels, order = B.build_panels()
    F = pd.DataFrame([B.window_features(panels[r["experiment_id"]], int(pd.Timestamp(r["window_start_utc"]).timestamp()), order)
                      for _, r in merged.iterrows()])
    fcols = list(oldf.columns[13:])
    assert list(F.columns) == fcols and len(fcols) == 41
    A, Bv = F.iloc[:550][fcols].to_numpy(float), oldf[fcols].to_numpy(float)
    same = (np.isnan(A) & np.isnan(Bv)) | (np.abs(A - Bv) <= 1e-5 * np.maximum(1, np.abs(Bv)))
    bad = 0
    for i in range(550, len(merged)):
        r = merged.iloc[i]
        b_ = int(pd.Timestamp(r["window_start_utc"]).timestamp())
        f2 = B.window_features({k: x for k, x in panels[r["experiment_id"]].items() if k <= b_}, b_, order)
        for k, val in f2.items():
            x = F.iloc[i][k]
            bad += not ((pd.isna(x) and pd.isna(val)) or abs(x - val) <= 1e-5 * max(1, abs(val)))
    out = pd.concat([merged.reset_index(drop=True), pd.concat([oldf[fcols], F.iloc[550:]], ignore_index=True)], axis=1)
    featcand = os.path.join(tmp, "feat.csv")
    out.to_csv(featcand, index=False, float_format="%.8g")
    back = pd.read_csv(featcand)
    assert back.shape == (565, 54)
    newF = F.iloc[550:].reset_index(drop=True)
    nan_by_exp = {e: {c: int(g[c].isna().sum()) for c in fcols if g[c].isna().any()}
                  for e, g in newF.groupby(nw["experiment_id"].reset_index(drop=True))}

    # ---- sınıf sayıları / gruplar ----
    cls = ["NORMAL", "LOAD", "CONGESTION", "FAILURE"]
    gm = pd.read_csv(OLD_GRP)
    rows = []
    for e in NEW:
        r = {"experiment_id": e, "grup_deney_kimligi": e, "grup_cift_duyarli": e, "ortam_gunu": "2026-12-07"}
        for c in cls:
            r[c] = int(((merged.experiment_id == e) & (merged.label == c)).sum())
        r.update({"yeni_batch2": False, "not": "yeni (batch3): FAILURE; ayni ortam blogu 07 Aralik 11:27-11:36 (iki ayri Controller kaydi); "
                  "ovs3_ovs4'te yalniz ilk 6 pencere (11:33:45-11:34:15)" if e == E2 else
                  "yeni (batch3): FAILURE; ayni ortam blogu 07 Aralik 11:27-11:36 (iki ayri Controller kaydi)"})
        rows.append(r)
    gm["yeni_batch3"] = False
    gm = pd.concat([gm, pd.DataFrame(rows).assign(yeni_batch3=True)], ignore_index=True)
    gm["yeni_batch3"] = gm["yeni_batch3"].astype(bool)
    cnt_old, cnt_all, cnt_new = old.label.value_counts(), merged.label.value_counts(), nw.label.value_counts()
    summ = {"onceki": {c: int(cnt_old.get(c, 0)) for c in cls}, "yeni": {c: int(cnt_new.get(c, 0)) for c in cls},
            "guncel": {c: int(cnt_all.get(c, 0)) for c in cls},
            "yuzde": {c: round(100 * cnt_all.get(c, 0) / len(merged), 1) for c in cls},
            "grup_deney_kimligi": {c: int((gm[c] > 0).sum()) for c in cls},
            "grup_cift_duyarli": {c: int(gm[gm[c] > 0]["grup_cift_duyarli"].nunique()) for c in cls},
            "grup_toplam_deney_kimligi": int(gm["grup_deney_kimligi"].nunique()),
            "grup_toplam_cift_duyarli": int(gm["grup_cift_duyarli"].nunique()),
            "dengesizlik_onceki": round(cnt_old.max() / cnt_old.min(), 2), "dengesizlik_guncel": round(cnt_all.max() / cnt_all.min(), 2),
            "yeni_pencere_deney": {e: int((nw.experiment_id == e).sum()) for e in NEW},
            "unknown_yeni": {"toplam": int(len(unk)), **{k: int(v) for k, v in unk.groupby("evre").size().items()}},
            "tum_pencere": {e: int((allw.experiment_id == e).sum()) for e in NEW},
            "failure_deney_basina": {k: int(v) for k, v in merged[merged.label == "FAILURE"].groupby("experiment_id").size().items()}}
    # betimleme: yeni FAILURE satırları NORMAL ile ayrışıyor mu (13 temel sütunda)
    base = ["sum_rx_mbps", "sum_tx_mbps", "max_port_throughput_mbps", "active_port_count"]
    desc = {c: {"yeni_FAILURE_medyan": round(float(nw[c].median()), 4),
                "NORMAL_medyan": round(float(merged[merged.label == "NORMAL"][c].median()), 4)} for c in base}
    kayit = {"batch": "v4_div_fail_batch3", "olusturma": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "kural": "ayni experiment_id, ayni ham port CSV SHA-256 veya ayni (deney,pencere) tekrar eklenmez; betik mevcut ciktilari ezmez",
             "deneyler": {e: {"ham_port_sha256": sha(os.path.join(RAW, e + "_port.csv")),
                              "events_sha256": sha(os.path.join(RAW, e + ".events.jsonl")),
                              "eklenen_gozlem": int((nw.experiment_id == e).sum())} for e in NEW}}
    v = {"sha256_onceki": sha_before, "ayni_ham_dosya_onceden_var": dup, "deney_denetimi": ver, "port_satiri_etiketleme": stats,
         "ozet": summ, "yineleme_ve_cakisma": chk, "eski_ozellik_yeniden_uretim_uyusmazlik": int((~same).sum()),
         "nedensellik_uyusmazlik_yeni_satirlar": int(bad), "ozellik_nan_deney": nan_by_exp, "ozellikli_boyut": list(out.shape),
         "temel_sutun_betimleme": desc, "etiket_plani": [[r[0], FMT(r[1]), FMT(r[2]), r[3]] for r in plan]}

    # ---- yaz (x kipi) ----
    os.makedirs(LAB, exist_ok=True)
    shutil.copyfile(ann_tmp, OUT["ann"])
    for e in NEW:
        dst = os.path.join(LAB, e + "_port_labeled.csv")
        assert not os.path.exists(dst), dst
        shutil.copyfile(os.path.join(tmp, e + "_port_labeled.csv"), dst)
    allw.to_csv(OUT["all"], index=False, mode="x")
    unk[["experiment_id", "window_start_utc", "port_count", "evre", "_labels_in_window", "_raw_rows_in_window"]].to_csv(OUT["unk"], index=False, mode="x")
    with open(OUT["aday"], "xb") as f:
        f.write(open(cand, "rb").read())
    with open(OUT["feat"], "xb") as f:
        f.write(open(featcand, "rb").read())
    gm.to_csv(OUT["grp"], index=False, mode="x")
    with open(OUT["kayit"], "x", encoding="utf-8") as f:
        json.dump(kayit, f, indent=1, ensure_ascii=False)
    with open(OUT["json"], "x", encoding="utf-8") as f:
        json.dump(v, f, indent=1, ensure_ascii=False, default=str)
    assert sha(OLD_ADAY) == sha_before["aday"] and sha(OLD_FEAT) == sha_before["ozellikli"] and sha(OLD_GRP) == sha_before["grup"]
    shutil.rmtree(tmp)
    print(json.dumps({"ozet": summ, "yineleme": chk, "eski_uyusmazlik": v["eski_ozellik_yeniden_uretim_uyusmazlik"],
                      "nedensellik": v["nedensellik_uyusmazlik_yeni_satirlar"], "boyut": v["ozellikli_boyut"],
                      "nan": nan_by_exp, "rx_donma": {e: ver[e]["rx_donma"] for e in NEW},
                      "etiketli": {e: [r["window_start_utc"] for r in ver["etiketli_pencereler"][e]] for e in NEW}},
                     indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
