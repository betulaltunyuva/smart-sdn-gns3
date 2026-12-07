"""Aşama 10 - sunum grafikleri. YALNIZCA gerçek sonuç dosyalarından (ml/results/v4_models) üretir; sahte/örnek değer yok.

Çalıştırma: ml/.venv/bin/python ml/make_v4_presentation_plots.py
Çıktı: ml/results/v4_presentation/0X_*.png (300 DPI) + .pdf + grafik_verileri/*.csv
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "ml" / "results" / "v4_models"
OUT = ROOT / "ml" / "results" / "v4_presentation"
DATAOUT = OUT / "grafik_verileri"
CLASSES = ["NORMAL", "LOAD", "CONGESTION", "FAILURE"]
CCOL = {"NORMAL": "#257de0", "LOAD": "#f47230", "CONGESTION": "#00b894", "FAILURE": "#6a4ce2"}
MCOL = {"catboost": "#257de0", "xgboost": "#f47230", "rf": "#00b894"}
MNAME = {"catboost": "CatBoost", "xgboost": "XGBoost", "rf": "Random Forest"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 13, "axes.titlesize": 16, "axes.labelsize": 14, "xtick.labelsize": 12, "ytick.labelsize": 12,
                     "legend.fontsize": 12, "axes.edgecolor": "#bbbbbb", "axes.labelcolor": INK, "text.color": INK,
                     "xtick.color": INK, "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False,
                     "figure.dpi": 100, "savefig.dpi": 300, "font.family": "DejaVu Sans"})


def save(fig, name):
    fig.savefig(OUT / f"{name}.png", dpi=300, bbox_inches="tight", facecolor="white")
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def grid(ax, axis="y"):
    ax.grid(axis=axis, color=GRID, lw=0.8); ax.set_axisbelow(True)


def main():
    OUT.mkdir(parents=True, exist_ok=True); DATAOUT.mkdir(exist_ok=True)
    info = json.load(open(RES / "dataset_info.json"))
    doc = json.load(open(RES / "results_summary.json")); S = doc["summary"]
    A = json.load(open(RES / "analysis.json")); best = A["best_model"]
    foot = f"Veri: {info['dataset'].split('/')[-1]} (SHA-256 {info['dataset_sha256'][:12]}…) · {info['n_obs']} gözlem · {info['n_groups_pair_aware']} bağımsız grup · aday veri seti, FINAL değil"

    # ---- 01 sınıf dağılımı ----
    n = info["class_counts"]; gp = info["groups_per_class"]; tot = sum(n.values())
    pd.DataFrame({"sinif": CLASSES, "gozlem": [n[c] for c in CLASSES], "yuzde": [100 * n[c] / tot for c in CLASSES],
                  "bagimsiz_grup": [gp[c] for c in CLASSES]}).to_csv(DATAOUT / "01_sinif_dagilimi.csv", index=False)
    fig, axs = plt.subplots(1, 2, figsize=(13, 5.6))
    for ax, vals, ttl, unit in ((axs[0], n, "Gözlem sayısı (5 sn pencere)", "gözlem"), (axs[1], gp, "Bağımsız deney grubu", "grup")):
        v = [vals[c] for c in CLASSES]
        b = ax.bar(CLASSES, v, color=[CCOL[c] for c in CLASSES], width=0.62)
        for r, x in zip(b, v):
            lab = f"{x}\n(%{100*x/tot:.1f})" if unit == "gözlem" else f"{x}"
            ax.text(r.get_x() + r.get_width() / 2, x + max(v) * 0.015, lab, ha="center", va="bottom", fontsize=13)
        ax.set_title(ttl); ax.set_ylabel(unit.capitalize() + " sayısı"); ax.set_ylim(0, max(v) * 1.2); grid(ax)
    fig.suptitle("Veri setinin sınıf dağılımı: gözlem sayısı ile bağımsız grup sayısı aynı şey değil", fontsize=17, y=1.02)
    fig.text(0.5, -0.04, foot + "\nSağ panel: 5+12+12+14=43, çünkü 5 LOAD–CONGESTION çifti hem LOAD hem CONGESTION sütununda sayılır; benzersiz bağımsız grup (çiftler birleşik) = 37. v4_pair01 tek kimlikte iki sınıf içerir.",
             ha="center", fontsize=10, color=INK2)
    fig.tight_layout(); save(fig, "01_sinif_dagilimi")

    # ---- 02 model karşılaştırması ----
    kinds = ["catboost", "xgboost", "rf"]
    rows = []
    fig, ax = plt.subplots(figsize=(12, 6.2))
    w = 0.36; x = np.arange(3)
    for j, (metric, key, sd, foldkey, mlab, hatch) in enumerate((("Balanced Accuracy", "ba_mean", "ba_std_seeds", "fold_ba_all", "BA", None),
                                                               ("Macro F1", "f1_mean", "f1_std_seeds", "fold_f1_all", "F1", "//"))):
        for i, k in enumerate(kinds):
            p2 = S[f"{k}|all49|P2_rep5x5"]; xc = x[i] + (j - 0.5) * w
            ax.bar(xc, p2[key], w * 0.92, color=MCOL[k], alpha=1 if j == 0 else 0.55, hatch=hatch, edgecolor="white", label=None)
            fl = np.array(p2[foldkey]); jit = np.random.default_rng(0).uniform(-w * 0.28, w * 0.28, len(fl))
            ax.scatter(xc + jit, fl, s=14, color=INK, alpha=0.45, zorder=3, linewidths=0)
            ax.text(xc, 0.02, f"{p2[key]:.3f}", ha="center", va="bottom", color="white", fontsize=12, fontweight="bold")
            lo = S[f"{k}|all49|P3_logo"]["pooled"]["balanced_accuracy" if j == 0 else "macro_f1"]
            ax.scatter([xc], [lo], marker="D", s=70, color="white", edgecolor=INK, zorder=4)
            rows.append({"model": MNAME[k], "metrik": mlab, "P2_5x5_ortalama": p2[key], "P2_tohum_std": p2[sd], "P2_kat_std": float(np.std(fl)),
                         "P2_kat_min": float(fl.min()), "P2_kat_max": float(fl.max()), "LOGO_havuzlanmis": lo})
    ax.set_xticks(x); ax.set_xticklabels([MNAME[k] for k in kinds]); ax.set_ylim(0, 1.05); ax.set_ylabel("Skor (0–1)"); grid(ax)
    ax.axhline(0.25, color=INK2, lw=1, ls="--"); ax.text(2.55, 0.26, "şans düzeyi (BA=0,25)", ha="right", fontsize=10, color=INK2)
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D
    ax.legend(handles=[Patch(fc="#888888", label="Balanced Accuracy (dolu)"), Patch(fc="#888888", alpha=0.55, hatch="//", label="Macro F1 (taralı)"),
                       Line2D([], [], marker="o", ls="", color=INK, alpha=0.5, ms=5, label="tek CV katı (25 kat)"),
                       Line2D([], [], marker="D", ls="", mfc="white", mec=INK, ms=8, label="Leave-One-Group-Out (37 grup)")],
              loc="upper center", bbox_to_anchor=(0.5, -0.09), frameon=False, ncol=4, fontsize=11)
    ax.set_title("Model karşılaştırması: aynı veri, aynı gruplar, aynı protokol (5×5 tekrarlı grup-bazlı CV)")
    fig.text(0.5, -0.17, "Çubuk = 5 tohum × 5 kat ortalaması (havuzlanmış tahminler). TCN eğitilmedi (koşullar sağlanmadı). Random Forest aynı protokolle yeniden değerlendirildi.\n" + foot,
             ha="center", fontsize=10, color=INK2)
    fig.tight_layout(); save(fig, "02_model_karsilastirmasi")
    pd.DataFrame(rows).to_csv(DATAOUT / "02_model_karsilastirmasi.csv", index=False)

    # ---- 03 karışıklık matrisi (en iyi model, LOGO OOF) ----
    cm = np.array(A["confusion_matrices"][f"{best}|P3"]); pc = cm / cm.sum(1, keepdims=True)
    pd.DataFrame(cm, index=CLASSES, columns=CLASSES).to_csv(DATAOUT / "03_confusion_logo_" + best + ".csv" if False else DATAOUT / f"03_confusion_logo_{best}.csv")
    fig, axs = plt.subplots(1, 2, figsize=(14, 6.2))
    for ax, M, ttl, fmt in ((axs[0], cm, "Gerçek sayılar (gözlem)", "{:.0f}"), (axs[1], pc, "Satır bazlı yüzde (recall)", "{:.0%}")):
        im = ax.imshow(pc, cmap="Blues", vmin=0, vmax=1)
        for i in range(4):
            for j in range(4):
                ax.text(j, i, fmt.format(M[i, j]), ha="center", va="center", fontsize=15, fontweight="bold" if i == j else "normal",
                        color="white" if pc[i, j] > 0.55 else INK)
        ax.set_xticks(range(4)); ax.set_yticks(range(4)); ax.set_xticklabels(CLASSES, rotation=20); ax.set_yticklabels(CLASSES)
        ax.set_xlabel("Tahmin edilen sınıf"); ax.set_ylabel("Gerçek sınıf"); ax.set_title(ttl)
        for s in ax.spines.values(): s.set_visible(False)
    fig.suptitle(f"Karışıklık matrisi — {MNAME[best]} (Leave-One-Group-Out, her gözlem hiç görmediği grupla test edildi)", fontsize=16, y=1.02)
    fig.text(0.5, -0.03, foot, ha="center", fontsize=10, color=INK2); fig.tight_layout(); save(fig, "03_confusion_matrix")

    # ---- 04 sınıf bazlı başarı ----
    pcm = S[f"{best}|all49|P3_logo"]["pooled"]["per_class"]
    pd.DataFrame(pcm).T.to_csv(DATAOUT / f"04_sinif_bazli_{best}_logo.csv")
    fig, ax = plt.subplots(figsize=(12, 6))
    w = 0.26; x = np.arange(4)
    for j, (m, col, lab) in enumerate((("precision", "#257de0", "Precision"), ("recall", "#f47230", "Recall"), ("f1", "#00b894", "F1"))):
        v = [pcm[c][m] for c in CLASSES]
        b = ax.bar(x + (j - 1) * w, v, w * 0.92, color=col, label=lab)
        for r, val in zip(b, v):
            ax.text(r.get_x() + r.get_width() / 2, val + 0.012, f"{val:.2f}", ha="center", fontsize=11)
    for c in ("LOAD", "FAILURE"):
        ax.axvspan(CLASSES.index(c) - 0.45, CLASSES.index(c) + 0.45, color="#f4f4f4", zorder=0)
    ax.set_xticks(x); ax.set_xticklabels([f"{c}\n(n={pcm[c]['support']})" for c in CLASSES]); ax.set_ylim(0, 1.12); ax.set_ylabel("Skor (0–1)")
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.0)); grid(ax)
    ax.set_title(f"Sınıf bazlı başarı — {MNAME[best]} (Leave-One-Group-Out); gri alan: LOAD ve FAILURE", pad=16)
    fig.text(0.5, -0.04, foot, ha="center", fontsize=10, color=INK2); fig.tight_layout(); save(fig, "04_sinif_bazli_basari")

    # ---- 05 özellik önemleri (eğitim katları) ----
    imp = pd.read_csv(RES / f"feature_importance_{best}_train_folds.csv")
    cat_of = {f: c for c, fl in __import__("train_v4_models").CATEGORY.items() for f in fl} if False else None
    sys.path.insert(0, str(Path(__file__).parent)); import train_v4_models as T
    cat_of = {f: c for c, fl in T.CATEGORY.items() for f in fl}
    imp["kategori"] = imp.feature.map(lambda f: cat_of.get(f, "Diğer"))
    imp.to_csv(DATAOUT / f"05_ozellik_onemleri_{best}.csv", index=False)
    cats = list(dict.fromkeys(imp.kategori)); pal = ["#257de0", "#f47230", "#00b894", "#6a4ce2", "#f2a600", "#ee7fac", "#888888"]
    cc = {c: pal[i % len(pal)] for i, c in enumerate(sorted(set(imp.kategori)))}
    top = imp.head(15).iloc[::-1]
    fig, axs = plt.subplots(1, 2, figsize=(15, 7), gridspec_kw={"width_ratios": [1.5, 1]})
    axs[0].barh(top.feature, top.importance_mean * 100, xerr=top.importance_std_over_folds * 100, color=[cc[c] for c in top.kategori], error_kw={"ecolor": INK2, "lw": 1})
    axs[0].set_xlabel("Önem (%, 5 eğitim katı ortalaması ± std)"); axs[0].set_title("En önemli 15 özellik"); grid(axs[0], "x")
    cs = imp.groupby("kategori").importance_mean.sum().sort_values() * 100
    axs[1].barh(cs.index, cs.values, color=[cc[c] for c in cs.index]); axs[1].set_xlabel("Toplam önem (%)"); axs[1].set_title("Özellik kategorisine göre"); grid(axs[1], "x")
    for i, v in enumerate(cs.values): axs[1].text(v + 0.5, i, f"{v:.1f}", va="center", fontsize=12)
    fig.suptitle(f"{MNAME[best]} özellik önemleri — yalnızca eğitim verisinde eğitilen modellerden (test katı görülmedi)", fontsize=16, y=1.0)
    fig.text(0.5, -0.02, "Önem ≠ nedensellik; ilişkili özelliklerde önem paylaşılır. Önem tek bir model/yapılandırmadan gelir.\n" + foot, ha="center", fontsize=10, color=INK2)
    fig.tight_layout(); save(fig, "05_ozellik_onemleri")

    # ---- 06 çapraz doğrulama kararlılığı ----
    fig, axs = plt.subplots(1, 2, figsize=(15, 6.2), gridspec_kw={"width_ratios": [1.1, 1.4]})
    rows6 = []
    for i, k in enumerate(kinds):
        fl = S[f"{k}|all49|P1_nested5"]["folds"]
        for m, mk, off in (("balanced_accuracy", "o", -0.12), ("macro_f1", "s", 0.12)):
            v = [f[m] for f in fl]
            axs[0].scatter(np.full(len(v), i + off), v, marker=mk, s=70, color=MCOL[k], edgecolor="white", zorder=3)
            axs[0].plot([i + off - 0.08, i + off + 0.08], [np.mean(v)] * 2, color=INK, lw=2.5, zorder=4)
            for f in fl: rows6.append({"model": MNAME[k], "kat": f["fold"], "metrik": m, "deger": f[m], "test_gruplari": ";".join(f["test_groups"])})
    axs[0].set_xticks(range(3)); axs[0].set_xticklabels([MNAME[k] for k in kinds]); axs[0].set_ylim(0.6, 1.03); axs[0].set_ylabel("Skor (eksen 0,6’dan başlar)"); grid(axs[0])
    axs[0].set_title("İç içe 5-kat CV: kat başına skor"); axs[0].legend(handles=[Line2D([], [], marker="o", ls="", color=INK2, label="Balanced Acc."), Line2D([], [], marker="s", ls="", color=INK2, label="Macro F1"), Line2D([], [], color=INK, lw=2.5, label="ortalama")], frameon=False, loc="lower right")
    data, labs, cols = [], [], []
    for k in kinds:
        for m, ml in (("fold_ba_all", "BA"), ("fold_f1_all", "F1")):
            data.append(S[f"{k}|all49|P2_rep5x5"][m]); labs.append(f"{MNAME[k].replace('Random Forest','RF')}\n{ml}"); cols.append(MCOL[k])
    bp = axs[1].boxplot(data, patch_artist=True, widths=0.6, medianprops={"color": INK, "lw": 2})
    for p, c in zip(bp["boxes"], cols): p.set_facecolor(c); p.set_alpha(0.7)
    axs[1].set_xticklabels(labs); axs[1].set_ylim(0.6, 1.03); grid(axs[1]); axs[1].set_title("5 tohum × 5 kat = 25 kat: dağılım")
    fig.suptitle("Deney bazlı çapraz doğrulamada kat-kat değişim (her katta test grupları eğitimde hiç yok)", fontsize=16, y=1.02)
    fig.text(0.5, -0.04, "Bir katta yalnızca ~7–8 bağımsız grup test edilir ve NORMAL için toplam yalnızca 5 grup vardır; bu nedenle kat skorları gürültülüdür.\n" + foot, ha="center", fontsize=10, color=INK2)
    fig.tight_layout(); save(fig, "06_capraz_dogrulama"); pd.DataFrame(rows6).to_csv(DATAOUT / "06_capraz_dogrulama_P1_katlar.csv", index=False)

    # ---- 07 hata analizi ----
    from sklearn.metrics import confusion_matrix
    yv = pd.read_csv(RES / "rows_index.csv").y_true.map({c: i for i, c in enumerate(CLASSES)}).values
    fig, axs = plt.subplots(1, 2, figsize=(15, 6.2), gridspec_kw={"width_ratios": [1, 1.2]})
    sets = [("base8", "Yalnız 8 temel özellik"), ("no_pktsize", "Paket boyutu çıkarılmış (45)"), ("all49", "Tüm özellikler (49)")]
    kinds7 = [("LOAD↔CONGESTION", lambda c: c[1, 2] + c[2, 1]), ("NORMAL↔FAILURE", lambda c: c[0, 3] + c[3, 0]),
              ("FAILURE→LOAD", lambda c: c[3, 1]), ("Diğer hatalar", None)]
    w = 0.26; x = np.arange(4); rows7 = []; cols7 = ["#888888", "#f47230", "#257de0"]
    for j, (sn, sl) in enumerate(sets):
        c = confusion_matrix(yv, np.load(RES / f"oof_{best}_{sn}_P3.npy").argmax(1), labels=range(4)); tot_err = c.sum() - np.trace(c)
        v = []
        for nm, f in kinds7[:3]: v.append(int(f(c)))
        v.append(int(tot_err - sum(v)))
        b = axs[0].bar(x + (j - 1) * w, v, w * 0.92, color=cols7[j], label=sl)
        for r, val in zip(b, v): axs[0].text(r.get_x() + r.get_width() / 2, val + 0.8, str(val), ha="center", fontsize=11)
        for (nm, _), val in zip(kinds7, v): rows7.append({"model": MNAME[best], "ozellik_seti": sl, "hata_tipi": nm, "gozlem": val})
    axs[0].set_xticks(x); axs[0].set_xticklabels([k[0] for k in kinds7], rotation=12); axs[0].set_ylabel("Yanlış sınıflanan gözlem sayısı"); grid(axs[0])
    axs[0].legend(frameon=False); axs[0].set_title(f"{MNAME[best]}: hata türleri (Leave-One-Group-Out)")
    pg = pd.read_csv(RES / f"per_group_logo_{best}.csv").sort_values("acc").head(14).iloc[::-1]
    axs[1].barh([f"{g[:30]}  [{t}, n={n}]" for g, t, n in zip(pg.group, pg.true, pg.n)], pg.acc * 100, color=[CCOL.get(t.split("+")[0], "#888") for t in pg.true])
    axs[1].set_xlabel("Grubun doğru sınıflanan gözlem oranı (%)"); axs[1].set_xlim(0, 100); grid(axs[1], "x")
    axs[1].set_title(f"{MNAME[best]}: en başarısız 14 grup"); axs[1].tick_params(axis="y", labelsize=10)
    fig.suptitle("Hata analizi: hatalar hangi sınıflarda ve hangi deneylerde yoğunlaşıyor?", fontsize=16, y=1.02)
    fig.text(0.5, -0.04, "Renk = grubun gerçek sınıfı. Hatalar yalnız 4 grupta toplanıyor; v4_fail_new_t2 (yük altında FAILURE, 7 pencere) tamamen LOAD sanıldı.\n" + foot, ha="center", fontsize=10, color=INK2)
    fig.tight_layout(); save(fig, "07_model_hata_analizi"); pd.DataFrame(rows7).to_csv(DATAOUT / "07_hata_yonleri.csv", index=False)
    print("tamam:", sorted(p.name for p in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
