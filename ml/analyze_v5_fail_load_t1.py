#!/usr/bin/env python3
"""Aşama 10 / v5 'yük altında FAILURE' t1 deneyinin ÇEVRİMDIŞI incelemesi (yeni deney yok; controller/GNS3'e dokunmaz; modeli eğitmez).
Girdi: kayıtlı ham port CSV, olay günlüğü, bağlantı telemetrisi, ping kaydı, CatBoost SHADOW JSONL.
Çıktı: karantina pencere tablosu (CSV) + özet JSON. Aday veri setine HİÇBİR ŞEY EKLENMEZ.
Çalıştırma: python3 ml/analyze_v5_fail_load_t1.py [deney_kimligi]"""
import csv, datetime as dt, json, os, sys, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = sys.argv[1] if len(sys.argv) > 1 else open("/tmp/sdn_v5_session.txt").read().strip()
RAW = os.path.join(ROOT, "datasets/manual_runs/_raw")
RUN = os.path.join(ROOT, "datasets/manual_runs", S)
OUT_CSV = os.path.join(ROOT, "datasets/stage10_v5_quarantine", S + "_pencere_karantina.csv")
OUT_JSON = os.path.join(ROOT, "ml/results/live_v4", S + "_ozet.json")
P = lambda s: dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ" if "." in s else "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc).timestamp()
hhmmss = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%H:%M:%S.%f")[:-3]
DAY = "2026-12-07T"
T = lambda s: P(DAY + s + "Z")

ev = [json.loads(l) for l in open(os.path.join(RAW, S + ".events.jsonl"))]
first = lambda name, after=0: next(e for e in ev if e["event"] == name and P(e["t_utc"]) >= after)
t_down1 = P(first("LINK_DOWN", T("21:11:00"))["t_utc"])
t_fail1 = P(first("LINK_FAILURE", T("21:11:00"))["t_utc"])
t_path = P(first("PATH_ACTIVE")["t_utc"])
t_up1 = P(first("LINK_UP", T("21:11:27"))["t_utc"])
t_fbs = P(first("FAILBACK_START")["t_utc"])
t_fbc = P(first("FAILBACK_COMPLETE")["t_utc"])
t_collapse = P(first("LINK_DOWN", T("21:13:00"))["t_utc"])
t_zero = P(next(e for e in ev if e["event"] == "TOPOLOGY_SNAPSHOT" and (e.get("detail") or {}).get("link_count") == 0 and P(e["t_utc"]) > t_collapse)["t_utc"])
t_degr = P(first("PORT_DEGRADED")["t_utc"])
marks = [json.loads(l) for l in open(os.path.join(RUN, "marks.jsonl"))]
mk = {m["event"]: P(m["t_utc"]) for m in marks}
missing_marks = [m for m in json.load(open(os.path.join(RUN, "meta.json")))["required_marks"] if m not in mk]

# ping
ping = [json.loads(l) for l in open(os.path.join(RUN, "ping.jsonl"))]
lost = [P(p["t_utc"]) for p in ping if p["lost"]]
first_lost_ping = min(lost)
# ISL port telemetri (rx+tx pps toplamı, 8 ISL portu) ve link_up
ISL = {("ae4b", 6), ("ae4b", 7), ("8f46", 4), ("8f46", 17), ("c544", 6), ("c544", 7), ("3841", 4), ("3841", 6)}
rows = list(csv.DictReader(open(os.path.join(RAW, S + "_port.csv"))))
linkdown_rows = sum(1 for r in rows if r["link_up"] != "1" or r["admin_up"] != "1")
isl_pps = collections.defaultdict(float)
for r in rows:
    if (r["dpid_hex"][-4:], int(r["port_no"])) in ISL:
        isl_pps[int(P(r["timestamp_utc"]) // 5 * 5)] += float(r["rx_pps"]) + float(r["tx_pps"])
ovs12 = {}
for r in rows:
    if (r["dpid_hex"][-4:], int(r["port_no"])) == ("8f46", 17):
        ovs12[P(r["timestamp_utc"])] = float(r["tx_mbps"]) + float(r["rx_mbps"])
tr = sorted(ovs12.items())
t_traffic_drop = next(t for t, v in tr if t > T("21:11:10") and v < 0.5 * 2.0)   # ilk örnek (OVS-1 eth1) <%50 yük
zero_start = min(t for t in sorted(isl_pps) if t > T("21:12:50") and isl_pps[t] < 1.0)
zero_end = next(t for t in sorted(isl_pps) if t > zero_start and isl_pps[t] > 20)

# CatBoost
pred = [json.loads(l) for l in open(os.path.join(ROOT, "logs", "ai_predictions_v4_%s.jsonl" % S))]
pw = {P(p["window_start_utc"]): p for p in pred}
t0, t1 = P(rows[0]["timestamp_utc"]) // 5 * 5, P(rows[-1]["timestamp_utc"]) // 5 * 5
win = [t0 + 5 * i for i in range(int((t1 - t0) // 5) + 1)]


def phase(w):
    a, b = w, w + 5
    if b <= mk["load_start"]: return "A_yuk_oncesi_isinma", "ön/ısınma; etiket yok"
    if b <= T("21:11:10"): return "B_yuk_ariza_oncesi", "Suspend zamanı KAYITSIZ; üst sınır bilinmiyor"
    if a < t_fbc + 5: return "C_ilk_ariza_bolumu", "Suspend/Resume işaretleri YOK (yalnız Controller olayları + ping + trafik çöküşü)"
    if b <= T("21:12:40"): return "D_failback_sonrasi_yuk", "ilk arızanın toparlanma kuyruğu; yük sürüyor"
    if a < t_collapse: return "E_topoloji_cokus_oncesi", "tüm LLDP/ISL paket akışı kesildi (≈21:12:50); gerçek fiziksel arıza kaydı yok"
    if a < zero_end: return "F_topoloji_0", "4 bağlantının tamamı 10 ms içinde 'silindi'; port link_up=1; sahte LINK_FAILURE'lar"
    return "G_paket_firtinasi", "PacketIn fırtınası (≈500/sn), tüm portlar DEGRADED"


os.makedirs(os.path.dirname(OUT_CSV), exist_ok=True); os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
    wr = csv.writer(f)
    wr.writerow(["window_start_utc", "phase", "quarantine_reason", "label_assigned", "isl_pps_sum", "catboost_status", "catboost_argmax",
                 "catboost_conf", "catboost_label", "rule_confirmed_failure", "emission_delay_s"])
    for w in win:
        ph, why = phase(w); p = pw.get(w); pr = (p or {}).get("probabilities") or {}
        am = max(pr, key=pr.get) if pr else ""
        wr.writerow([dt.datetime.fromtimestamp(w, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), ph, why, "NONE(quarantine)",
                     round(isl_pps.get(int(w), float("nan")), 2), (p or {}).get("status", "no_prediction"), am,
                     "" if not pr else round(pr[am], 3), (p or {}).get("predicted_label", ""), (p or {}).get("rule_confirmed_failure", ""),
                     (p or {}).get("emission_delay_s", "")])


def cb(a, b):
    ws = [pw[w] for w in sorted(pw) if a <= w < b]
    am = [max(p["probabilities"], key=p["probabilities"].get) if p.get("probabilities") else None for p in ws]
    return {"windows": len(ws), "ok": sum(p["status"] == "ok" for p in ws), "argmax_FAILURE": sum(x == "FAILURE" for x in am),
            "label_FAILURE": sum(p["predicted_label"] == "FAILURE" for p in ws), "argmax": dict(collections.Counter(am))}


fw = [w for w in sorted(pw) if T("21:11:10") <= w < T("21:11:45")]
first_fail_arg = next((w for w in fw if pw[w].get("probabilities") and max(pw[w]["probabilities"], key=pw[w]["probabilities"].get) == "FAILURE"), None)
first_fail_lab = next((w for w in fw if pw[w]["predicted_label"] == "FAILURE"), None)
emit = lambda w: w + 5 + pw[w]["emission_delay_s"]      # predicted_at_utc saniye çözünürlüklü; pencere sonu + gecikme kullanılır
summary = {
    "experiment_id": S, "durum": "KARANTINA (aday veri setine EKLENMEDİ)",
    "eksik_isaretler": missing_marks, "kayitli_isaretler": {k: hhmmss(v) for k, v in mk.items()},
    "ping": {"gonderilen": len(ping), "kayip": len(lost), "kayip_ilk": hhmmss(min(lost)), "kayip_son": hhmmss(max(lost)),
             "not": "ping zamanı = ping_start + seq*1 sn (varsayım, ölçülmedi)"},
    "ilk_ariza": {"LINK_DOWN": hhmmss(t_down1), "LINK_FAILURE": hhmmss(t_fail1), "PATH_ACTIVE": hhmmss(t_path), "LINK_UP": hhmmss(t_up1),
                  "FAILBACK_START": hhmmss(t_fbs), "FAILBACK_COMPLETE": hhmmss(t_fbc), "kopan_baglanti": "OVS-1(8f46):17 <-> OVS-2(3841):4",
                  "LINK_DOWN->PATH_ACTIVE_ms": round((t_path - t_down1) * 1000), "ISL_trafik_cokusu_ilk_ornek(OVS-1 eth1 <%50)": hhmmss(t_traffic_drop),
                  "LINK_DOWN_ile_trafik_cokusu_arasi_sn": round(t_down1 - t_traffic_drop, 1), "kontrollü_dogrulanan_down_suresi_sn": round(t_up1 - t_down1, 2),
                  "CIKARIM_fiziksel_kesinti_araligi(KAYIT DEĞİL)": [hhmmss(t_down1 - 14.752), hhmmss(first_lost_ping)],
                  "cikarim_dayanagi": "LLDP yaşı 21:11:26.2'de 12.6/14.8 sn (en son LLDP ≈21:11:11.5-13.6) ve ilk kayıp ping 21:11:14.5 (zaman tabanı varsayım)"},
    "port_telemetri": {"link_up_0_veya_admin_0_satir_sayisi": linkdown_rows, "toplam_satir": len(rows),
                       "yorum": "GNS3 Suspend OVS port taşıyıcısını (link_up) düşürmedi; fiziksel kesinti yalnızca trafik çöküşü ve LLDP yaşı ile görünür"},
    "topoloji_sifir": {"ilk_LINK_DOWN": hhmmss(t_collapse), "link_count_0": hhmmss(t_zero), "ISL_paket_akisi_<1pps(8_port_toplami)": [hhmmss(zero_start), hhmmss(zero_end)],
                       "PORT_DEGRADED_ilk": hhmmss(t_degr), "gercek_kesinti_isareti": False},
    "catboost": {"ilk_ariza_penceresi_21:11:10-21:11:45": cb(T("21:11:10"), T("21:11:45")),
                 "topoloji_0_penceresi_21:13:00-21:16:25": cb(T("21:13:00"), T("21:16:25")),
                 "ilk_argmax_FAILURE_pencere": hhmmss(first_fail_arg) if first_fail_arg else None,
                 "ilk_argmax_FAILURE_yayin_zamani": hhmmss(emit(first_fail_arg)) if first_fail_arg else None,
                 "ilk_FAILURE_etiketi_pencere": hhmmss(first_fail_lab) if first_fail_lab else None,
                 "ilk_FAILURE_etiketi_yayin_zamani": hhmmss(emit(first_fail_lab)) if first_fail_lab else None,
                 "pencere_sayisi_deney": len(win), "tahmin_olan": sum(w in pw for w in win), "tahmin_eksik": [hhmmss(w)[:8] for w in win if w not in pw]},
    "guvenilir_FAILURE_gozlemi": 0, "adaya_eklenen": 0,
}
json.dump(summary, open(OUT_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(summary, ensure_ascii=False, indent=1))
