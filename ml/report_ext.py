"""results.json'dan ml/reports/ext/rapor.md üretir (elle sayı yok)."""
import json, numpy as np
from pathlib import Path
import common as c
r = json.load(open(c.OUT / "reports" / "ext" / "results.json"))
f = lambda t: f"{t[0]:.3f} ± {t[1]:.3f}"
L = ["# Aşama 10.4 - yeni özelliklerle yeniden değerlendirme", "",
     f"Aynı fold'lar (StratifiedGroupKFold, fold tohumu {r['fold_seed']}), aynı yöntem; her hücre {len(r['model_seeds'])} model tohumunun ortalaması ± std. LOGO = Leave-One-Group-Out (23 deney). "
     "`ext_confounded` yalnızca tanı amaçlıdır (oturum artefaktı sayaç içerir) ve model adayı değildir.", "",
     "| Özellik seti | Model | Bal.Acc (3-fold) | Macro F1 | FAILURE recall | FAILURE precision | LOGO Bal.Acc | LOGO Macro F1 | LOGO FAILURE recall | LOAD→CONG | CONG→LOAD |",
     "|:--|:--|--:|--:|--:|--:|--:|--:|--:|--:|--:|"]
for fs, v in r["sets"].items():
    for mn, m in v["models"].items():
        L.append(f"| {fs} | {mn} | {f(m['bal_acc'])} | {f(m['macro_f1'])} | {f(m['failure_recall'])} | {f(m['failure_precision'])} | {f(m['logo_bal_acc'])} | {f(m['logo_macro_f1'])} | {f(m['logo_failure_recall'])} | {m['load_to_cong'][0]:.0f} | {m['cong_to_load'][0]:.0f} |")
L += ["", "## Özellik listeleri", ""] + [f"- **{fs}**: `{', '.join(v['features'])}`" for fs, v in r["sets"].items()]
L += ["", "## Deney bazında doğru oran (3 katlı, model tohumları ortalaması)", ""]
for fs in ("temporal", "ext", "ext_temporal"):
    d = {}
    for run in r["sets"][fs]["models"]["RandomForest"]["runs"]:
        for e in run["per_experiment"]: d.setdefault((e["true_label"], e["experiment_id"]), []).append(e["correct_rate"])
    L += [f"### RandomForest / {fs}", "", "| Sınıf | Deney | Doğru oran |", "|:--|:--|--:|"]
    L += [f"| {k[0]} | {k[1]} | {np.mean(v):.2f} |" for k, v in sorted(d.items())] + [""]
(c.OUT / "reports" / "ext" / "rapor.md").write_text("\n".join(L) + "\n")
