"""Ek sunum grafikleri 08-10 (paket boyutu etkisi, FAILURE hata analizi, LOAD-CONGESTION özellik grupları).
Yalnızca ml/results/v4_models/pktsize_failure_analysis.json + analysis.json gerçek sonuçlarından. Çalıştırma:
ml/.venv/bin/python ml/make_v4_presentation_plots_ext.py"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import make_v4_presentation_plots as P
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.lines import Line2D

RES, OUT, DATAOUT, CLASSES, CCOL = P.RES, P.OUT, P.DATAOUT, P.CLASSES, P.CCOL
INK, INK2 = P.INK, P.INK2


def main():
    X = json.load(open(RES / "pktsize_failure_analysis.json")); A = json.load(open(RES / "analysis.json"))
    info = json.load(open(RES / "dataset_info.json"))
    foot = f"Veri: {info['dataset'].split('/')[-1]} (SHA-256 {info['dataset_sha256'][:12]}…) · 579 gözlem · 37 grup · aday veri seti, FINAL değil"
    pk = X["pktsize"]
    names = [("catboost_all49", "CatBoost\ntüm özellikler (49)", "#257de0"), ("catboost_no_pktsize", "CatBoost\npaket boyutu yok (45)", "#6aabf1"),
             ("catboost_only_pktsize", "CatBoost\nyalnız paket boyutu (4)", "#0e3d7e"), ("xgboost_all49", "XGBoost\ntüm özellikler (49)", "#f47230"),
             ("xgboost_no_pktsize", "XGBoost\npaket boyutu yok (45)", "#f9a97d")]
    # ---- 08 ----
    rows = []
    fig, axs = plt.subplots(1, 2, figsize=(16, 6.6), gridspec_kw={"width_ratios": [1.25, 1]})
    ax = axs[0]; w = 0.38; x = np.arange(len(names))
    for j, (key, lab, mk) in enumerate((("balanced_accuracy", "Balanced Accuracy", None), ("macro_f1", "Macro F1", "//"))):
        v = [pk[n][ "P2_rep5x5"][key] for n, _, _ in names]
        e = [pk[n]["P2_rep5x5"]["ba_std_seeds"] if key == "balanced_accuracy" else 0 for n, _, _ in names]
        b = ax.bar(x + (j - 0.5) * w, v, w * 0.92, color=[c for _, _, c in names], alpha=1 if j == 0 else 0.55, hatch=mk, edgecolor="white")
        for r, val in zip(b, v): ax.text(r.get_x() + r.get_width() / 2, 0.03, f"{val:.2f}", ha="center", fontsize=11, color="white", fontweight="bold")
        lo = [pk[n]["P3_logo"][key] for n, _, _ in names]
        ax.scatter(x + (j - 0.5) * w, lo, marker="D", s=55, color="white", edgecolor=INK, zorder=4)
        for (n, l, _), a, c in zip(names, v, lo): rows.append({"yapilandirma": n, "metrik": lab, "P2_ortalama": a, "LOGO": c})
    ax.set_xticks(x); ax.set_xticklabels([l.replace("tüm özellikler", "tüm").replace("paket boyutu yok", "paket yok").replace("yalnız paket boyutu", "yalnız paket") for _, l, _ in names], fontsize=10); ax.set_ylim(0, 1.12); ax.set_ylabel("Skor (0–1)"); P.grid(ax)
    ax.axhline(0.25, color=INK2, ls="--", lw=1); ax.text(len(names) - 0.5, 0.265, "şans (0,25)", ha="right", fontsize=10, color=INK2)
    ax.legend(handles=[Patch(fc="#888", label="Balanced Accuracy"), Patch(fc="#888", alpha=0.55, hatch="//", label="Macro F1"),
                       Line2D([], [], marker="D", ls="", mfc="white", mec=INK, label="Leave-One-Group-Out")], frameon=False, loc="upper right", ncol=3, fontsize=10)
    ax.set_title("Paket boyutu özellikleriyle ve onlar olmadan başarı")
    ax2 = axs[1]; w = 0.19; x2 = np.arange(4)
    for j, (n, lab, c) in enumerate(names[:3] + names[4:]):
        v = [pk[n]["P3_logo"]["recall"][k] for k in CLASSES]
        ax2.bar(x2 + (j - 1.5) * w, v, w * 0.92, color=c, label=lab.replace("\n", " "))
    ax2.set_xticks(x2); ax2.set_xticklabels(CLASSES); ax2.set_ylim(0, 1.05); ax2.set_ylabel("Recall (LOGO)"); P.grid(ax2)
    ax2.legend(frameon=False, fontsize=9, loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=2); ax2.set_title("Sınıf bazlı recall (Leave-One-Group-Out)")
    fig.suptitle("Paket boyutu bağımlılığı: çıkarıldığında ayrım ne kadar düşüyor?", fontsize=17, y=1.02)
    fig.text(0.5, -0.04, "Her yapılandırma kendi iç içe HPO'suyla; aynı gruplar. Çubuk = 5×5 tekrarlı grup CV ortalaması.\n" + foot, ha="center", fontsize=10, color=INK2)
    fig.tight_layout(); P.save(fig, "08_paket_boyutu_etkisi"); pd.DataFrame(rows).to_csv(DATAOUT / "08_paket_boyutu_etkisi.csv", index=False)

    # ---- 09 FAILURE hata analizi ----
    fa = X["failure_analysis"]; sep = fa["feature_separation_failure_under_load_vs_LOAD"]
    df = P.__dict__.get("pd").read_csv(P.ROOT / "datasets" / "stage10_ag_duzeyi_v4_batch4_ozellikli_aday.csv")
    fig, axs = plt.subplots(1, 3, figsize=(18, 6.4), gridspec_kw={"width_ratios": [1.1, 1.1, 1.3]})
    feats = [("link_mismatch_ratio_max", "İki-uç tutarsızlık oranı (maks.)"), ("link_unreceived_pkts_15s_max", "Alınmayan paket (15 sn, maks.)")]
    load = df[df.label == "LOAD"]; fl = df[(df.label == "FAILURE") & (df.sum_rx_mbps > 1)]; idle = df[(df.label == "FAILURE") & (df.sum_rx_mbps <= 1)]
    for ax, (f, t) in zip(axs[:2], feats):
        ax.boxplot([load[f].dropna(), idle[f].dropna()], positions=[0, 1], widths=0.5, showfliers=False)
        rng = np.random.default_rng(0)
        ax.scatter(2 + rng.uniform(-.1, .1, len(fl)), fl[f], color=CCOL["FAILURE"], s=60, zorder=3)
        ax.scatter(rng.uniform(-.15, .15, len(load)), load[f], color=CCOL["LOAD"], s=10, alpha=.4, zorder=2)
        ax.set_xticks([0, 1, 2]); ax.set_xticklabels([f"LOAD\n(n={len(load)})", f"FAILURE\nboşta (n={len(idle)})", f"FAILURE\nyük altında (n={len(fl)})"], fontsize=10)
        ax.set_ylabel(t); P.grid(ax); ax.set_title(t, fontsize=13)
    ax = axs[2]; per = {}
    for key, lab, col in (("all49_binary_logo", "Tüm özellikler (49)", "#257de0"), ("traffic_only_binary_logo", "Bağlantı sağlığı özellikleri çıkarılmış", "#888888"),
                          ("link_health_binary_logo", "Yalnız bağlantı sağlığı (15)", "#6a4ce2")):
        g = pd.DataFrame(fa[key]["per_failure_group"]); per[lab] = (g, col)
    base = list(per.values())[0][0].sort_values("recall")
    groups = base.group.tolist(); y = np.arange(len(groups)); w = 0.27
    for j, (lab, (g, col)) in enumerate(per.items()):
        g = g.set_index("group").loc[groups]
        ax.barh(y + (j - 1) * w, g.recall, w * 0.92, color=col, label=lab)
    ax.set_yticks(y); ax.set_yticklabels([f"{g}" + ("  ← yük altında" if g == "v4_fail_new_t2" else "") for g in groups], fontsize=9)
    ax.set_xlabel("FAILURE recall (LOGO, ikili FAILURE-vs-diğer)"); ax.set_xlim(0, 1.05); P.grid(ax, "x"); ax.legend(frameon=False, fontsize=9, loc="upper center", bbox_to_anchor=(0.4, -0.12), ncol=1)
    ax.set_title("FAILURE grubu bazında yakalama")
    fig.suptitle("FAILURE hata analizi: yük altındaki arıza bağlantı sağlığı özelliklerinde belirgin ama modelde trafik özellikleri baskın", fontsize=15, y=1.03)
    fig.text(0.5, -0.05, "Yük altında FAILURE yalnız 1 deney (7 pencere): sonuç kanıt değil, hipotezdir. Özellik grubu fiziksel olarak önceden tanımlandı (test sonucuna göre seçilmedi).\n" + foot, ha="center", fontsize=10, color=INK2)
    fig.tight_layout(); P.save(fig, "09_failure_hata_analizi")
    pd.DataFrame([{"yapilandirma": k, **{kk: vv for kk, vv in fa[k].items() if kk not in ("per_failure_group", "false_alarms_by_class")}, **{"fp_" + a: b for a, b in fa[k]["false_alarms_by_class"].items()}}
                  for k in ("all49_binary_logo", "traffic_only_binary_logo", "link_health_binary_logo")]).to_csv(DATAOUT / "09_failure_ikili_logo.csv", index=False)

    # ---- 10 LOAD-CONG özellik grupları ----
    lc = A["load_vs_congestion_binary"]
    lab = {"tum_ozellikler": "Tüm özellikler (49)", "paket_boyutu_yok": "Paket boyutu yok (45)", "yalniz_paket_boyutu": "Yalnız paket boyutu (4)",
           "yalniz_hiz": "Yalnız trafik hızı (9)", "paket_ve_hiz_yok": "Paket+hız yok (36)", "yalniz_iki_uc_tutarsizligi": "Yalnız iki-uç tutarsızlığı (8)",
           "yalniz_gecmis": "Yalnız geçmiş pencere (12)"}
    ks = sorted(lc, key=lambda k: lc[k]["balanced_accuracy"])
    fig, axs = plt.subplots(1, 2, figsize=(16, 6), gridspec_kw={"width_ratios": [1.3, 1]})
    ax = axs[0]
    ax.barh([lab[k] for k in ks], [lc[k]["balanced_accuracy"] for k in ks], xerr=[lc[k]["std"] for k in ks],
            color=["#0e3d7e" if "paket_boyutu" in k and "yok" not in k else "#6aabf1" for k in ks], error_kw={"ecolor": INK2})
    for i, k in enumerate(ks): ax.text(lc[k]["balanced_accuracy"] + 0.015, i, f'{lc[k]["balanced_accuracy"]:.2f}', va="center", fontsize=12)
    ax.axvline(0.5, color=INK2, ls="--", lw=1); ax.text(0.505, -0.55, "şans (0,5)", fontsize=10, color=INK2)
    ax.set_xlim(0, 1.1); ax.set_xlabel("Balanced Accuracy (yalnız LOAD vs CONGESTION, 18 grup, 5×5 grup CV)"); P.grid(ax, "x")
    ax.set_title("LOAD–CONGESTION ayrımında özellik gruplarının etkisi")
    ax = axs[1]; w = 0.4
    cfgs = [(n, l) for n, l, _ in names]
    v = [pk[n]["P3_logo"]["load_cong_confusion_rate"] * 100 for n, _ in cfgs]
    ax.bar(range(len(cfgs)), v, color=[c for _, _, c in names])
    for i, val in enumerate(v): ax.text(i, val + 0.8, f"%{val:.1f}", ha="center", fontsize=11)
    ax.set_xticks(range(len(cfgs))); ax.set_xticklabels([l.replace("\n", " ").replace("tüm özellikler", "tüm").replace("paket boyutu yok", "paket yok").replace("yalnız paket boyutu", "yalnız paket") for _, l in cfgs], fontsize=9, rotation=30, ha="right"); ax.set_ylim(0, 24)
    ax.set_ylabel("LOAD↔CONGESTION karışma oranı (%)"); P.grid(ax); ax.set_title("4 sınıflı model: karışma oranı (LOGO)")
    fig.suptitle("LOAD–CONGESTION ayrımı büyük ölçüde paket boyutuna dayanıyor", fontsize=17, y=1.02)
    fig.text(0.5, -0.04, "Paket boyutu tıkanıklık fiziğini mi, yoksa tek trafik üreticisi/oturum farkını mı yansıtıyor: mevcut veriyle ayırt edilemez.\n" + foot, ha="center", fontsize=10, color=INK2)
    fig.tight_layout(); P.save(fig, "10_load_cong_ozellik_gruplari")
    pd.DataFrame([{"ozellik_grubu": lab[k], **lc[k]} for k in ks]).to_csv(DATAOUT / "10_load_cong_ozellik_gruplari.csv", index=False)
    print("tamam")


if __name__ == "__main__":
    main()
