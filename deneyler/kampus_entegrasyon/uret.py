"""Kampüs failover/failback deneyinin tablo ve grafiğini yalnızca kanit/ klasöründen üretir (ağa dokunmaz).
Çalıştırma: ml/.venv/bin/python deneyler/kampus_entegrasyon/uret.py"""
import csv, json, os, re, statistics as st
from datetime import datetime
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch, Rectangle

H = os.path.dirname(os.path.abspath(__file__))
K = lambda p: os.path.join(H, "kanit", p)
E = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
J = lambda p: [json.loads(l) for l in open(K(p), encoding="utf-8")]
MAVI, TURUNCU, TURKUAZ, GRI, METIN, IKINCIL = "#257de0", "#f47230", "#00b894", "#d9d9d9", "#191919", "#666666"
plt.rcParams.update({"font.size": 10, "text.color": METIN, "axes.labelcolor": IKINCIL, "xtick.color": IKINCIL,
                     "ytick.color": IKINCIL, "axes.edgecolor": "#cccccc", "axes.spines.top": False,
                     "axes.spines.right": False, "axes.grid": True, "grid.color": "#ececec", "axes.axisbelow": True})
ANA, ALT = "0000a6e4b3448f46:17", "0000a6e4b3448f46:4"
mk = {m["event"]: E(m["t_utc"]) for m in J("isaretler.jsonl")}
bas, son = mk["exp_start"], mk["exp_end"]
sus, res = [E(r["utc_yaklasik_1sn"]) for r in csv.DictReader(open(K("gns3_suspend_resume.csv")))]
ev = [e for e in J("olaylar.jsonl") if bas <= e["t_epoch"] <= son]
T = lambda n: [e["t_epoch"] for e in ev if e["event"] == n]
down, up, fb = [T(n) for n in ("LINK_DOWN", "LINK_UP", "FAILBACK_COMPLETE")]
assert len(down) == len(up) == len(fb) == 1
down, up, fb, pa = down[0], up[0], fb[0], T("PATH_ACTIVE")
raw = open(K("ping.txt")).read()
N = int(re.search(r"(\d+) packets transmitted", raw).group(1))
got = {int(i): float(v) for i, v in re.findall(r"seq=(\d+) ttl=\d+ time=([\d.]+)", raw)}
lost = [i for i in range(N) if i not in got]
hist = json.load(open(K("state.json")))["metrics"]["history"]
pps = {p: [(x[0], x[2]) for x in hist[p] if bas <= x[0] <= son and x[2] is not None] for p in (ANA, ALT)}
med = lambda p, a, b: round(st.median(y for t, y in pps[p] if a <= t <= b), 2)
w = [x for x in J("ai_tahminleri.jsonl") if bas <= E(x["window_start_utc"]) <= son]
f = [x for x in w if sus <= E(x["window_start_utc"]) and E(x["window_start_utc"]) + 5 <= res]
o = [x for x in w if E(x["window_start_utc"]) + 5 <= sus]
s = lambda g, c: sum(map(c, g))
unk = lambda x: x["predicted_label"] == "UNKNOWN"
row = {"kesinti_sn": round(res - sus), "algilama_sn": round(down - sus, 1),
       "path_active_ilk_ms": round((min(pa) - down) * 1000, 1), "path_active_son_ms": round((max(pa) - down) * 1000, 1),
       "mac_cifti": len(pa), "failback_sn": round(fb - up, 2), "gonderilen": N, "alinan": len(got), "kayip": len(lost),
       "kayip_yuzde": round(100 * len(lost) / N, 2), "kayip_ardisik": lost == list(range(lost[0], lost[-1] + 1)),
       "rtt_ort_ms": round(st.mean(got.values()), 2), "rtt_medyan_ms": round(st.median(got.values()), 2), "rtt_maks_ms": max(got.values()),
       "ana_once_pps": med(ANA, bas, sus), "ana_ariza_pps": med(ANA, max(pa) + 6, res), "ana_failback_pps": med(ANA, fb + 6, son),
       "alt_once_pps": med(ALT, bas, sus), "alt_ariza_pps": med(ALT, max(pa) + 6, res), "alt_failback_pps": med(ALT, fb + 6, son),
       "ai_pencere": len(f), "ai_FAILURE": s(f, lambda x: x["predicted_label"] == "FAILURE"),
       "ai_dusuk_guven": s(f, lambda x: x["status"] == "ok" and unk(x)), "ai_veri_yok": s(f, lambda x: x["status"] != "ok"),
       "ai_yanlis": s(f, lambda x: x["predicted_label"] not in ("FAILURE", "UNKNOWN")),
       "ariza_oncesi_pencere": len(o), "ariza_oncesi_UNKNOWN": s(o, unk), "duraksama_sayisi": len(T("CONTROLLER_STALL"))}
with open(os.path.join(H, "tablolar", "sonuc.csv"), "w", newline="", encoding="utf-8") as q:
    c = csv.DictWriter(q, row); c.writeheader(); c.writerow(row)

fig, (a, b, d) = plt.subplots(3, 1, figsize=(9, 7), sharex=True, gridspec_kw={"height_ratios": [3, 3, 1]})
for x in (a, b): x.axvspan(0, res - sus, color="#eaeaea", lw=0)
for p, r in ((ANA, MAVI), (ALT, TURUNCU)): a.plot([t - sus for t, _ in pps[p]], [y for _, y in pps[p]], color=r, lw=2)
a.axvline(pa[0] - sus, color=METIN, lw=1, ls="--"); a.axvline(fb - sus, color=METIN, lw=1, ls=":")
a.set_ylabel("paket/sn"); a.set_ylim(0, None); a.set_title("Omurga portlarındaki trafik (OVS-1)", loc="left", fontsize=10)
t0 = mk["ping_start"] - sus
b.axvspan(t0 + lost[0] - .5, t0 + lost[-1] + .5, color=TURUNCU, alpha=.3, lw=0)
b.plot([t0 + i for i in range(N)], [got.get(i, float("nan")) for i in range(N)], color=MAVI, lw=1.4)
b.set_ylabel("RTT (ms)"); b.set_ylim(0, None)
b.set_title("WEB-SERVER → ADMIN-PC1 ping: %d/%d kayıp (%%%s)" % (len(lost), N, ("%.1f" % row["kayip_yuzde"]).replace(".", ",")), loc="left", fontsize=10)
d.grid(False); d.set_yticks([]); d.set_ylim(0, 1); d.set_title("AI Agent tahmini (5 sn pencere)", loc="left", fontsize=10)
for x in w:
    k = "–" if x["status"] != "ok" else {"NORMAL": "N", "FAILURE": "F", "UNKNOWN": "?"}.get(x["predicted_label"], "!")
    t = E(x["window_start_utc"]) - sus
    d.add_patch(Rectangle((t, .1), 4.6, .8, color={"N": MAVI, "F": TURUNCU, "?": TURKUAZ, "–": GRI}[k], lw=0))
    d.text(t + 2.3, .5, k, ha="center", va="center", fontsize=8, color=METIN)
d.set_xlim(bas - sus, son - sus + 5); d.set_xlabel("Suspend anından itibaren süre (sn)")
fig.legend(handles=[plt.Line2D([], [], color=MAVI, lw=2, label="Ana yol (OVS-1 → OVS-2)"), plt.Line2D([], [], color=TURUNCU, lw=2, label="Alternatif yol (OVS-1 → OVS-3)"),
    Patch(color="#eaeaea", label="Bağlantı kesik"), plt.Line2D([], [], color=METIN, lw=1, ls="--", label="PATH_ACTIVE"), plt.Line2D([], [], color=METIN, lw=1, ls=":", label="FAILBACK_COMPLETE"),
    Patch(color=TURUNCU, alpha=.3, label="Yanıtsız ping'ler"), Patch(color=MAVI, label="N: NORMAL"), Patch(color=TURUNCU, label="F: FAILURE"), Patch(color=TURKUAZ, label="?: UNKNOWN (düşük güven)"), Patch(color=GRI, label="–: UNKNOWN (veri yok)")],
    loc="lower center", ncol=4, frameon=False, bbox_to_anchor=(.5, -.1), fontsize=9)
fig.tight_layout(); fig.savefig(os.path.join(H, "grafikler", "sekil1_kampus_failover.png"), dpi=200, bbox_inches="tight", facecolor="white")
print(json.dumps(row, indent=1))
