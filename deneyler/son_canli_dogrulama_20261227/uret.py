"""27 Aralık 2026 canlı oturumunun tablo ve grafiklerini yalnızca kanit/ klasöründen üretir (ağa dokunmaz).
Çalıştırma: ml/.venv/bin/python deneyler/son_canli_dogrulama_20261227/uret.py"""
import csv, json, os, re, statistics as st
from datetime import datetime
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
from matplotlib.patches import Patch, Rectangle

H = os.path.dirname(os.path.abspath(__file__))
K = lambda *p: os.path.join(H, "kanit", *p)
E = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
J = lambda p: [json.loads(l) for l in open(p, encoding="utf-8")]
MAVI, TURUNCU, TURKUAZ, GRI, METIN, IKINCIL = "#257de0", "#f47230", "#00b894", "#d9d9d9", "#191919", "#666666"
plt.rcParams.update({"font.size": 10, "text.color": METIN, "axes.labelcolor": IKINCIL, "xtick.color": IKINCIL,
                     "ytick.color": IKINCIL, "axes.edgecolor": "#cccccc", "axes.spines.top": False,
                     "axes.spines.right": False, "axes.grid": True, "grid.color": "#ececec", "axes.axisbelow": True})
RUNS = [("failover_t1", "1"), ("failover_t2", "2"), ("failover_t3", "3"), ("restart_t1", "Ek")]
ANA, ALT = "0000a6e4b3448f46:17", "0000a6e4b3448f46:4"
OLAY, AI = J(K("olaylar.jsonl")), J(K("ai_tahminleri.jsonl"))
SR = [E(r["utc_yaklasik_1sn"]) for r in csv.DictReader(open(K("gns3_suspend_resume.csv")))]

def oku(ad, no):
    mk = {m["event"]: E(m["t_utc"]) for m in J(K(ad + ".isaretler.jsonl")) if m["event"] != "note"}
    ev = [e for e in OLAY if mk["exp_start"] <= e["t_epoch"] <= mk["exp_end"]]
    T = {}
    for n in ("LINK_DOWN", "PATH_ACTIVE", "LINK_UP", "FAILBACK_COMPLETE"):
        x = [e["t_epoch"] for e in ev if e["event"] == n]
        assert len(x) == 1, (ad, n, x)
        T[n] = x[0]
    sus, res = [x for x in SR if mk["exp_start"] <= x <= mk["exp_end"]]
    raw = open(K(ad + ".ping.txt")).read()
    N = int(re.search(r"(\d+) packets transmitted", raw).group(1))
    got = {int(i): float(v) for i, v in re.findall(r"seq=(\d+) ttl=\d+ time=([\d.]+)", raw)}
    lost = [i for i in range(N) if i not in got]
    hist = json.load(open(K(ad + ".state.json")))["metrics"]["history"]
    pps = {p: [(x[0], x[2]) for x in hist[p] if mk["exp_start"] <= x[0] <= mk["exp_end"] and x[2] is not None] for p in (ANA, ALT)}
    med = lambda p, a, b: (lambda v: round(st.median(v), 2) if v else None)([y for t, y in pps[p] if a <= t <= b])
    w = [x for x in AI if mk["exp_start"] <= E(x["window_start_utc"]) <= mk["exp_end"]]
    f = [x for x in w if sus <= E(x["window_start_utc"]) and E(x["window_start_utc"]) + 5 <= res]
    stall = [(e["t_epoch"], e["detail"]["lag_s"]) for e in ev if e["event"] == "CONTROLLER_STALL"]
    s = lambda c: sum(map(c, f))
    row = {"tekrar": no, "kayit": ad, "kesinti_sn": round(res - sus), "algilama_sn": round(T["LINK_DOWN"] - sus, 1),
           "path_active_ms": round((T["PATH_ACTIVE"] - T["LINK_DOWN"]) * 1000, 1),
           "failback_sn": round(T["FAILBACK_COMPLETE"] - T["LINK_UP"], 2), "gonderilen": N, "alinan": len(got),
           "kayip": len(lost), "kayip_yuzde": round(100 * len(lost) / N, 2),
           "kayip_ardisik": lost == list(range(lost[0], lost[-1] + 1)),
           "rtt_ort_ms": round(st.mean(got.values()), 2), "rtt_medyan_ms": round(st.median(got.values()), 2), "rtt_maks_ms": max(got.values()),
           "ana_once_pps": med(ANA, mk["exp_start"], sus), "ana_ariza_pps": med(ANA, T["PATH_ACTIVE"] + 6, res),
           "alt_once_pps": med(ALT, mk["exp_start"], sus), "alt_ariza_pps": med(ALT, T["PATH_ACTIVE"] + 6, res),
           "ai_pencere": len(f), "ai_FAILURE": s(lambda x: x["predicted_label"] == "FAILURE"),
           "ai_dusuk_guven": s(lambda x: x["status"] == "ok" and x["predicted_label"] == "UNKNOWN"),
           "ai_veri_yok": s(lambda x: x["status"] != "ok"), "ai_yanlis": s(lambda x: x["predicted_label"] not in ("FAILURE", "UNKNOWN")),
           "duraksama_sayisi": len(stall), "duraksama_sn": " / ".join("%.1f" % x[1] for x in stall)}
    return dict(row=row, sus=sus, res=res, T=T, got=got, lost=lost, N=N, pps=pps, w=w, stall=stall)

D = [oku(*r) for r in RUNS]; R = [d["row"] for d in D]
AD = ["1. tekrar", "2. tekrar", "3. tekrar", "Ek tekrar"]
with open(os.path.join(H, "tablolar", "sonuclar.csv"), "w", newline="", encoding="utf-8") as f:
    c = csv.DictWriter(f, R[0]); c.writeheader(); c.writerows(R)
OZ = {}
for k in ("algilama_sn", "path_active_ms", "failback_sn", "kayip", "rtt_ort_ms", "rtt_medyan_ms"):
    p, h = [r[k] for r in R[:3]], [r[k] for r in R]
    OZ[k] = {"planli_n3": [round(st.mean(p), 2), min(p), max(p)], "tumu_n4": [round(st.mean(h), 2), min(h), max(h)]}
json.dump(OZ, open(os.path.join(H, "tablolar", "ozet.json"), "w"), indent=1)

def kaydet(fig, ad):
    fig.savefig(os.path.join(H, "grafikler", ad + ".png"), dpi=200, bbox_inches="tight", facecolor="white"); plt.close(fig)
v = lambda x, n: ("%.*f" % (n, x)).replace(".", ",")

fig, ax = plt.subplots(1, 3, figsize=(10, 3.4))
for a, (k, t, n) in zip(ax, (("algilama_sn", "Suspend → LINK_DOWN (sn, ±1)", 1), ("path_active_ms", "LINK_DOWN → PATH_ACTIVE (ms)", 1), ("failback_sn", "LINK_UP → FAILBACK_COMPLETE (sn)", 1))):
    y = [r[k] for r in R]; a.bar(range(4), y, .5, color=MAVI); a.set_title(t, fontsize=10, loc="left"); a.grid(axis="x", visible=False)
    a.set_xticks(range(4), ["1", "2", "3", "Ek"]); a.set_xlabel("Tekrar"); a.set_ylim(0, max(y) * 1.18); a.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True, nbins=6))
    for i, q in enumerate(y): a.text(i, q + max(y) * .02, v(q, n), ha="center", va="bottom")
fig.tight_layout(w_pad=2.5); kaydet(fig, "sekil1_sureler")

fig, ax = plt.subplots(4, 1, figsize=(9, 8.6), sharex=True, sharey=True)
for a, d, t in zip(ax, D, AD):
    a.axvspan(0, d["res"] - d["sus"], color="#eaeaea", lw=0)
    for p, c in ((ANA, MAVI), (ALT, TURUNCU)): a.plot([x - d["sus"] for x, _ in d["pps"][p]], [y for _, y in d["pps"][p]], color=c, lw=2)
    a.axvline(d["T"]["PATH_ACTIVE"] - d["sus"], color=METIN, lw=1, ls="--"); a.axvline(d["T"]["FAILBACK_COMPLETE"] - d["sus"], color=METIN, lw=1, ls=":")
    a.set_title(t, loc="left", fontsize=10); a.set_ylabel("paket/sn"); a.set_ylim(0, None)
ax[-1].set_xlim(-52, 207); ax[-1].set_xlabel("Suspend anından itibaren süre (sn; ilk 200 sn gösterilir)")
fig.legend(handles=[plt.Line2D([], [], color=MAVI, lw=2, label="Ana yol portu (OVS-1 → OVS-2)"), plt.Line2D([], [], color=TURUNCU, lw=2, label="Alternatif yol portu (OVS-1 → OVS-3)"),
    Patch(color="#eaeaea", label="Bağlantı kesik"), plt.Line2D([], [], color=METIN, lw=1, ls="--", label="PATH_ACTIVE"), plt.Line2D([], [], color=METIN, lw=1, ls=":", label="FAILBACK_COMPLETE")], loc="lower center", ncol=3, frameon=False, bbox_to_anchor=(.5, -.06))
fig.tight_layout(); kaydet(fig, "sekil2_trafik_yolu")

fig, ax = plt.subplots(4, 1, figsize=(9, 8.6), sharex=True, sharey=True)
for a, d, t in zip(ax, D, AD):
    a.axvspan(d["lost"][0] - .5, d["lost"][-1] + .5, color=TURUNCU, alpha=.25, lw=0)
    x = range(d["N"]); a.plot(x, [d["got"].get(i, float("nan")) for i in x], color=MAVI, lw=1.4)
    a.set_yscale("log"); a.set_ylabel("RTT (ms, log)")
    a.set_title("%s: %d/%d kayıp (%%%s)" % (t, len(d["lost"]), d["N"], v(100 * len(d["lost"]) / d["N"], 1)), loc="left", fontsize=10)
ax[-1].set_xlabel("Ping sıra numarası (1 sn aralık)")
fig.legend(handles=[plt.Line2D([], [], color=MAVI, lw=1.4, label="Yanıt süresi"), Patch(color=TURUNCU, alpha=.25, label="Yanıtsız ping'ler")], loc="lower center", ncol=2, frameon=False, bbox_to_anchor=(.5, -.03))
fig.tight_layout(); kaydet(fig, "sekil3_ping")

fig, a = plt.subplots(figsize=(10, 3.6)); a.grid(False)
for i, (d, t) in enumerate(zip(D, AD)):
    y = 3 - i
    for x in d["w"]:
        if E(x["window_start_utc"]) - d["sus"] > 200: continue
        s = "–" if x["status"] != "ok" else {"NORMAL": "N", "FAILURE": "F", "UNKNOWN": "?"}.get(x["predicted_label"], "!")
        a.add_patch(Rectangle((E(x["window_start_utc"]) - d["sus"], y - .28), 4.6, .56, color={"N": MAVI, "F": TURUNCU, "?": TURKUAZ, "–": GRI}[s], lw=0))
        a.text(E(x["window_start_utc"]) - d["sus"] + 2.3, y, s, ha="center", va="center", fontsize=6.5, color=METIN)
    a.plot([0, d["res"] - d["sus"]], [y + .38] * 2, color=METIN, lw=2)
    for q, _ in d["stall"]: a.plot(q - d["sus"], y - .4, marker="^", color=METIN, ms=5)
a.set_yticks([3, 2, 1, 0], AD); a.set_ylim(-.6, 3.6); a.set_xlim(-52, 207); a.set_xlabel("Suspend anından itibaren süre (sn; ilk 200 sn gösterilir)")
fig.legend(handles=[Patch(color=MAVI, label="N: NORMAL"), Patch(color=TURUNCU, label="F: FAILURE"), Patch(color=TURKUAZ, label="?: UNKNOWN (düşük güven)"), Patch(color=GRI, label="–: UNKNOWN (veri yok)"),
    plt.Line2D([], [], color=METIN, lw=2, label="Bağlantı kesik"), plt.Line2D([], [], color=METIN, marker="^", ls="", label="VM duraksaması")], loc="lower center", ncol=3, frameon=False, bbox_to_anchor=(.5, -.17))
fig.tight_layout(); kaydet(fig, "sekil4_ai_pencereleri")
for r in R: print(r)
print(json.dumps(OZ)); print("AI toplam", {k: sum(r[k] for r in R) for k in R[0] if k.startswith("ai_")})
