"""FAILURE vs NORMAL ayrılabilirlik analizi (Aşama 10.3). Çıktı: ml/reports/failure_analysis.md"""
import sys; from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np, pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_auc_score
import common as c
from features import build_features

df = c.load(); L = ["# FAILURE vs NORMAL analizi", ""]
fn = df[df.label.isin(["FAILURE", "NORMAL"])].reset_index(drop=True)
y = (fn.label == "FAILURE").astype(int)
L += ["## 1. Deney bazında temel istatistikler (FAILURE ve NORMAL)", "",
      "| Deney | Sınıf | n | sum_rx ort | sum_rx min–maks | max_port_thr ort | link_down>0 satır |", "|:--|:--|--:|--:|:--|--:|--:|"]
for g, d in fn.groupby(c.GROUP):
    L.append(f"| {g} | {d.label.iloc[0]} | {len(d)} | {d.sum_rx_mbps.mean():.4f} | {d.sum_rx_mbps.min():.4f}–{d.sum_rx_mbps.max():.4f} | {d.max_port_throughput_mbps.mean():.4f} | {(d.link_down_port_count>0).sum()} |")
L += ["", "## 2. Tek özellik AUC (FAILURE=1, birleştirilmiş; 0.5 = ayrım yok)", "", "| Özellik | AUC |", "|:--|--:|"]
for f in c.BASE_FEATURES:
    L.append(f"| {f} | {roc_auc_score(y, fn[f]):.3f} |")
# deney düzeyi: her FAILURE deneyinin ortalaması NORMAL deney ortalamalarının aralığında mı?
nm = fn[fn.label == "NORMAL"].groupby(c.GROUP).sum_rx_mbps.mean(); fm = fn[fn.label == "FAILURE"].groupby(c.GROUP).sum_rx_mbps.mean()
L += ["", f"NORMAL deney ortalamaları (sum_rx): {nm.round(4).to_dict()}", f"FAILURE deney ortalamaları (sum_rx): {fm.round(4).to_dict()}", ""]
# leave-one-group-out ikili FAILURE/NORMAL, özellik kümeleri
def logo_bin(cols, X):
    rec = {}; prec_tp = prec_fp = 0
    for g in fn[c.GROUP].unique():
        te = (fn[c.GROUP] == g).values
        m = RandomForestClassifier(300, class_weight="balanced", min_samples_leaf=2, random_state=c.SEED).fit(X[cols][~te], y[~te])
        p = m.predict(X[cols][te]); 
        if fn.loc[te, "label"].iloc[0] == "FAILURE": rec[g] = float(p.mean()); prec_tp += p.sum()
        else: prec_fp += p.sum()
    return rec, prec_tp, prec_fp
Xb, fb = build_features(fn, "base"); Xt, ft = build_features(fn, "temporal")
sets = {"tüm temel özellikler": (fb, Xb),
        "yalnızca link_down/admin_down": (["link_down_port_count", "admin_down_port_count"], Xb),
        "temel - port durumu özellikleri": ([f for f in fb if "down" not in f], Xb),
        "zamansal (nedensel) özellikler dahil": (ft, Xt)}
L += ["## 3. İkili FAILURE/NORMAL, Leave-One-Group-Out (RF, balanced)", "",
      "| Özellik kümesi | FAILURE deney recall (deney başına) | Ort. recall | NORMAL'den gelen yanlış FAILURE | Doğru FAILURE |", "|:--|:--|--:|--:|--:|"]
for name, (cols, X) in sets.items():
    rec, tp, fp = logo_bin(cols, X)
    L.append(f"| {name} | {({k.replace('v3_fail_manual_20261201_','v3_f_'):round(v,2) for k,v in rec.items()})} | {np.mean(list(rec.values())):.2f} | {fp} | {tp} |")
L += ["", "## 4. Yorum için doğrulanabilir olgular", "",
      f"- `link_down_port_count>0` olan FAILURE satırı: {(fn[fn.label=='FAILURE'].link_down_port_count>0).sum()} / {(fn.label=='FAILURE').sum()}; hepsi tek deneyde (`stage9_failure_t1`).",
      f"- FAILURE satırlarında active_port_count>0: {(fn[fn.label=='FAILURE'].active_port_count>0).sum()}; NORMAL: {(fn[fn.label=='NORMAL'].active_port_count>0).sum()}.",
      "- Dosya yalnızca ağ düzeyi toplamları içerir; controller olayları (LINK_DOWN, topoloji kenar sayısı) CSV'de yoktur."]
Path(c.OUT / "reports").mkdir(exist_ok=True); (c.OUT / "reports" / "failure_analysis.md").write_text("\n".join(L) + "\n")
print("\n".join(L))
