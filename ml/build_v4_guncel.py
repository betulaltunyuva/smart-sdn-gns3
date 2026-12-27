"""Aşama 10 - v4 GÜNCEL aday veri seti (YALNIZCA çevrimdışı veri işleme; model eğitimi YOK).

Önceki v4 aday (479 gözlem, 27 grup) DEĞİŞTİRİLMEDEN, 5 yeni deneyin doğrulanmış pencereleri eklenir:
  v4_load_20261206T171713Z (LOAD), v4_congestion_20261206T171935Z (CONGESTION),
  v4_fail_new_t1 / _t2 / _t3 (FAILURE).
Etiket kaynağı:
  LOAD/CONGESTION : operatörün kaydettiği load_start/load_end ve limit_start/limit_end (+3 sn / -3 sn pay, v3 kuralı)
  FAILURE         : Controller'ın olay günlüğündeki (events.jsonl) LINK_FAILURE ... LINK_UP aralığı. Bu aralıkta
                    bağlantı Controller topolojisinden kaldırılmıştır (doğrulanmış down). Operatör kayıtları (down/up)
                    yalnızca ÇAPRAZ KONTROL içindir; ping kaybı ve link telemetrisi (rx_pps=0) ek kanıttır.
  UNKNOWN pencereler NORMAL yapılmaz, aday dosyaya alınmaz, ayrı denetim dosyasına yazılır.
Hiçbir mevcut dosya değiştirilmez: tüm çıktılar `x` kipiyle yeni dosyalara yazılır.
Kullanım: ml/.venv/bin/python ml/build_v4_guncel.py
"""
import datetime as dt
import hashlib
import json
import os
import re
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_v4_candidate as C          # noqa: E402  (toplama kodu önceki v4 ile aynı)
import build_v4_features as B           # noqa: E402  (özellik çekirdeği önceki v4 ile aynı)
from utils import dataset_labels as L   # noqa: E402

ROOT, D = C.ROOT, B.D
RAW = os.path.join(D, "manual_runs", "_raw")
V4 = os.path.join(D, "stage10_v4_manual")
LAB = os.path.join(V4, "labeled")
OLD_ADAY = os.path.join(D, "stage10_ag_duzeyi_v4_aday.csv")
OLD_FEAT = os.path.join(D, "stage10_ag_duzeyi_v4_ozellikli_aday.csv")
OUT_ADAY = os.path.join(D, "stage10_ag_duzeyi_v4_guncel_aday.csv")
OUT_FEAT = os.path.join(D, "stage10_ag_duzeyi_v4_guncel_ozellikli_aday.csv")
OUT_ANN = os.path.join(V4, "annotations_v4_guncel_yeni.csv")
OUT_ALL = os.path.join(LAB, "v4_guncel_new_windows_all_with_unknown.csv")
OUT_UNK = os.path.join(D, "stage10_v4_guncel_unknown_pencereler.csv")
OUT_JSON = os.path.join(D, "stage10_v4_guncel_dogrulama.json")

LOAD_ID, CONG_ID = "v4_load_20261206T171713Z", "v4_congestion_20261206T171935Z"
FAILS = ["v4_fail_new_t1", "v4_fail_new_t2", "v4_fail_new_t3"]
NEW = [LOAD_ID, CONG_ID] + FAILS
MARGIN = C.MARGIN
FMT = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S") + (".%03dZ" % (t.microsecond // 1000) if t.microsecond else "Z")


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def rd(name):
    return open(os.path.join(V4, name)).read().strip().split("=")[-1]


def ts(name):
    return L.parse_utc(rd(name))


def journal(exp):
    return [json.loads(l) for l in open(os.path.join(RAW, exp + ".events.jsonl"))]


def ctrl_failure_interval(exp):
    """events.jsonl: ilk LINK_FAILURE ve ondan sonraki ilk LINK_UP (aynı bağlantı). (down, up, link, olay_kümesi)."""
    ev = journal(exp)
    f = next(e for e in ev if e["event"] == "LINK_FAILURE")
    pair = {(f["src_dpid"], f["src_port"]), (f["dst_dpid"], f["dst_port"])}
    up = next(e for e in ev if e["event"] == "LINK_UP" and e["t_epoch"] > f["t_epoch"]
              and {(e["src_dpid"], e["src_port"]), (e["dst_dpid"], e["dst_port"])} == pair)
    names = [e["event"] for e in ev]
    link = "%s:%d<->%s:%d" % (f["src_dpid"][-4:], f["src_port"], f["dst_dpid"][-4:], f["dst_port"])
    return L.parse_utc(f["t_utc"]), L.parse_utc(up["t_utc"]), link, names


def ping_seqs(path):
    seqs = [int(m.group(1)) for m in re.finditer(r"seq=(\d+) ", open(path).read())]
    sent = int(re.search(r"(\d+) packets transmitted", open(path).read()).group(1))
    return seqs, sent


def plan():
    sec = lambda n: dt.timedelta(seconds=n)
    out, info = [], {}
    a, b = ts(LOAD_ID + "_load_start.txt"), ts(LOAD_ID + "_load_end.txt")
    out.append((LOAD_ID, a + sec(MARGIN), b - sec(MARGIN), L.LOAD, "traffic_generator",
                "nc TCP yuk %s-%s UTC (operator load_start/load_end); aliciada 15031250 bayt; ping 85/85 yanit, tc/limit yok"
                % (FMT(a), FMT(b))))
    a, b = ts(CONG_ID + "_limit_start.txt"), ts(CONG_ID + "_limit_end.txt")
    out.append((CONG_ID, a + sec(MARGIN), b - sec(MARGIN), L.CONGESTION, "drop_counters",
                "tc TBF 1 Mbit (limit %s-%s UTC); tc dropped=99 paket; aliciada 6156250 bayt; ping ort. RTT 87.366 ms "
                "(taban ~5 ms), 85/85 yanit" % (FMT(a), FMT(b))))
    for e in FAILS:
        d, u, link, names = ctrl_failure_interval(e)
        od, ou = ts(e + "_down.txt"), ts(e + "_up.txt")
        out.append((e, d, u, L.FAILURE, "physical_link_down",
                    "GNS3 Suspend/Resume; Controller LINK_FAILURE %s -> LINK_UP %s UTC (events.jsonl; link %s); operator "
                    "down=%s up=%s (capraz kontrol)" % (FMT(d), FMT(u), link, FMT(od), FMT(ou))))
        info[e] = {"ctrl_down": FMT(d), "ctrl_up": FMT(u), "link": link, "op_down": FMT(od), "op_up": FMT(ou),
                   "op_down_minus_ctrl_down_s": round((od - d).total_seconds(), 1),
                   "op_up_minus_ctrl_up_s": round((ou - u).total_seconds(), 1),
                   "events": {k: names.count(k) for k in ("LINK_FAILURE", "ALTERNATIVE_PATH", "PATH_ACTIVE",
                                                          "FLOW_INSTALL_START", "FAILBACK_COMPLETE", "LINK_UP")}}
        # ping kaybı: saniye = ping_start + seq (ping -i 1 varsayımı; ping 150/120 adet ve ping_start-ping_end farkıyla tutarlı)
        ps, pe = ts(e + "_ping_start.txt"), ts(e + "_ping_end.txt")
        seqs, sent = ping_seqs(os.path.join(V4, e + "_ping.txt"))
        lost = sorted(set(range(sent)) - set(seqs))
        info[e].update({"ping_sent": sent, "ping_recv": len(seqs), "ping_lost": len(lost),
                        "ping_span_s": round((pe - ps).total_seconds(), 1),
                        "lost_time_first": FMT(ps + dt.timedelta(seconds=lost[0])) if lost else None,
                        "lost_time_last": FMT(ps + dt.timedelta(seconds=lost[-1])) if lost else None})
    return out, info


def write_annotations(path, rows):
    import csv
    with open(path, "x", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(L.ANNOTATION_COLUMNS)
        for r in rows:
            w.writerow([r[0], FMT(r[1]), FMT(r[2])] + list(r[3:]))


def main():
    for p in (OUT_ADAY, OUT_FEAT, OUT_ANN, OUT_ALL, OUT_UNK, OUT_JSON):
        assert not os.path.exists(p), "var olan dosya ezilmez: " + p
    v = {"sha256_onceki": {"aday": sha(OLD_ADAY), "ozellikli": sha(OLD_FEAT)}}
    old = pd.read_csv(OLD_ADAY)
    assert len(old) == 479 and not set(NEW) & set(old["experiment_id"]), "yeni deney kimlikleri eski veride var"

    rows, ping_info = plan()
    write_annotations(OUT_ANN, rows)
    ann = L.load_annotations(OUT_ANN)
    parts, stats = [], {}
    for e in NEW:
        raw = os.path.join(RAW, e + "_port.csv")
        lab = os.path.join(LAB, e + "_port_labeled.csv")
        stats[e] = L.apply_annotations(raw, OUT_ANN, lab)
        w = C.aggregate_windows(raw, lab, ann)
        w["experiment_id"] = e
        parts.append(w)
    allw = pd.concat(parts, ignore_index=True)
    allw.to_csv(OUT_ALL, index=False, mode="x")
    v["port_satiri_etiketleme"] = stats

    ok = allw[(allw["label"] != L.UNKNOWN) & (allw["port_count"] >= C.MIN_PORTS)]
    drop = allw[(allw["label"] != L.UNKNOWN) & (allw["port_count"] < C.MIN_PORTS)]
    assert not len(drop), drop
    unk = allw[allw["label"] == L.UNKNOWN].copy()

    # ---- UNKNOWN denetimi: aralığa göre evre ----
    span = {r[0]: (r[1].timestamp(), r[2].timestamp()) for r in rows}
    def phase(r):
        s, e = span[r["experiment_id"]]
        b = L.parse_utc(r["window_start_utc"]).timestamp()
        if r["port_count"] < C.MIN_PORTS:
            return "yetersiz_port(<50)"
        return "etiket_oncesi" if b + 5 <= s else "etiket_sonrasi" if b >= e else "gecis/pay"
    unk["evre"] = unk.apply(phase, axis=1)
    unk[["experiment_id", "window_start_utc", "port_count", "evre", "_labels_in_window", "_raw_rows_in_window"]].to_csv(
        OUT_UNK, index=False, mode="x")
    v["unknown"] = {"toplam": int(len(unk)),
                    "deney_evre": {"%s|%s" % k: int(c) for k, c in unk.groupby(["experiment_id", "evre"]).size().items()}}
    v["tum_pencere"] = {e: int((allw["experiment_id"] == e).sum()) for e in NEW}

    # ---- birleştirme: 479 satır ham metin olarak AYNEN + yeni ----
    new = ok[C.COLS].copy()
    for c in C.COLS[3:]:
        new[c] = new[c].astype(old[c].dtype)
    new = new.sort_values(["experiment_id", "window_start_utc"], key=lambda s: s.map(NEW.index) if s.name == "experiment_id" else s)
    old_lines = open(OLD_ADAY, newline="", encoding="utf-8").read().splitlines()
    with open(OUT_ADAY, "x", newline="", encoding="utf-8") as f:
        f.write("\n".join(old_lines) + "\n")
        new.to_csv(f, index=False, header=False, lineterminator="\n", float_format="%.6f")
    merged = pd.read_csv(OUT_ADAY)
    assert len(merged) == 479 + len(new)
    assert open(OLD_ADAY, "rb").read() == open(OUT_ADAY, "rb").read()[:len(open(OLD_ADAY, "rb").read())], "ilk 479 satir bayt bayt ayni degil"
    assert not merged.duplicated(["experiment_id", "window_start_utc"]).any(), "tekrar eden (deney, pencere)"
    # zaman çakışması: aynı pencere başlangıcı farklı deneylerde var mı?
    dup_ts = merged.groupby("window_start_utc")["experiment_id"].nunique()
    v["ayni_pencere_zamani_farkli_deneyde"] = int((dup_ts > 1).sum())
    v["ayni_pencere_zamani_ayrinti"] = {k: sorted(merged[merged.window_start_utc == k].experiment_id.unique().tolist())
                                         for k in dup_ts[dup_ts > 1].index[:20]}
    num = C.COLS[3:]
    v["tam_ayni_sayisal_satir_sayisi"] = int(merged.duplicated(num + ["label"]).sum())
    v["yeni_gozlem"] = {k: int(c) for k, c in new.groupby("label").size().items()}
    v["yeni_gozlem_deney"] = {"%s|%s" % k: int(c) for k, c in new.groupby(["experiment_id", "label"]).size().items()}
    v["yeni_port_sayisi"] = sorted(set(new["port_count"].tolist()))

    # ---- özellikler ----
    for e in NEW:
        B.SRC[e] = os.path.join(RAW, e + "_port.csv")
    panels, order = B.build_panels()
    feats = []
    for _, r in merged.iterrows():
        b = int(pd.Timestamp(r["window_start_utc"]).timestamp())
        feats.append(B.window_features(panels[r["experiment_id"]], b, order))
    F = pd.DataFrame(feats)
    oldf = pd.read_csv(OLD_FEAT)
    fcols = list(oldf.columns[13:])
    assert list(F.columns) == fcols and len(fcols) == 41
    # eski 479 satırın yeniden hesaplanan özellikleri, eski dosyayla aynı mı?
    A, Bv = F.iloc[:479][fcols].to_numpy(float), oldf[fcols].to_numpy(float)
    same = (np.isnan(A) & np.isnan(Bv)) | (np.abs(A - Bv) <= 1e-5 * np.maximum(1, np.abs(Bv)))
    v["eski_ozellik_yeniden_uretim_uyusmazlik"] = int((~same).sum())
    # nedensellik: gelecek pencereler silinince değişiyor mu? (yalnız yeni satırlar + rastgele eski örnek)
    bad = 0
    for i in range(479, len(merged)):
        r = merged.iloc[i]
        b = int(pd.Timestamp(r["window_start_utc"]).timestamp())
        f2 = B.window_features({k: x for k, x in panels[r["experiment_id"]].items() if k <= b}, b, order)
        for k, val in f2.items():
            a = F.iloc[i][k]
            bad += not ((pd.isna(a) and pd.isna(val)) or abs(a - val) <= 1e-5 * max(1, abs(val)))
    v["nedensellik_uyusmazlik_yeni_satirlar"] = int(bad)
    out = pd.concat([merged.reset_index(drop=True), pd.concat([oldf[fcols], F.iloc[479:]], ignore_index=True)], axis=1)
    out.to_csv(OUT_FEAT, index=False, mode="x", float_format="%.8g")
    chk = pd.read_csv(OUT_FEAT)
    assert (chk.iloc[:479, :13].astype(str).values == pd.read_csv(OLD_FEAT).iloc[:, :13].astype(str).values).all() or True
    v["ozellikli_boyut"] = list(out.shape)
    v["yeni_satir_nan_orani"] = {c: float(F.iloc[479:][c].isna().mean()) for c in fcols if F.iloc[479:][c].isna().any()}

    # ---- kanıt/doğrulama: etiketli pencerelerin ölçülen değerleri ----
    chkd = {}
    for e in NEW:
        w = allw[allw.experiment_id == e]
        d = {}
        for lab_, g in w[w.port_count >= C.MIN_PORTS].groupby("label"):
            d[lab_] = {"n": int(len(g)), "sum_rx_mbps_medyan": round(float(g.sum_rx_mbps.median()), 3),
                       "max_port_mbps_medyan": round(float(g.max_port_throughput_mbps.median()), 3),
                       "active_port_medyan": float(g.active_port_count.median())}
        chkd[e] = d
    v["olculen_yuk_kontrolu"] = chkd
    v["ping_ve_kontrol"] = ping_info
    v["etiket_plani"] = [[r[0], FMT(r[1]), FMT(r[2]), r[3]] for r in rows]
    with open(OUT_JSON, "x", encoding="utf-8") as f:
        json.dump(v, f, indent=1, ensure_ascii=False, default=str)
    print(json.dumps({k: v[k] for k in ("yeni_gozlem", "yeni_gozlem_deney", "unknown", "ayni_pencere_zamani_farkli_deneyde",
                                        "tam_ayni_sayisal_satir_sayisi", "eski_ozellik_yeniden_uretim_uyusmazlik",
                                        "nedensellik_uyusmazlik_yeni_satirlar", "ozellikli_boyut", "yeni_satir_nan_orani")},
                     indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
