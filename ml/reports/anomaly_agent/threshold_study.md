# UNKNOWN eşiği çalışması (LOGO OOF olasılıkları, ext_temporal RF)

Seçim kuralı: kapsama ≥ 0,70 koşuluyla kabul edilen Balanced Accuracy en yüksek → **eşik 0.7**

| Eşik | Kapsama | Kabul edilen Acc | Kabul edilen Bal.Acc | Kabul edilen Macro F1 | FAILURE recall (UNKNOWN=kaçırma) | FAILURE UNKNOWN payı |
|--:|--:|--:|--:|--:|--:|--:|
| 0.0 | 1.000 | 0.889 | 0.792 | 0.795 | 0.611 | 0.000 |
| 0.4 | 0.998 | 0.889 | 0.791 | 0.794 | 0.611 | 0.000 |
| 0.5 | 0.977 | 0.898 | 0.802 | 0.807 | 0.611 | 0.028 |
| 0.6 | 0.907 | 0.927 | 0.853 | 0.851 | 0.611 | 0.083 |
| 0.7 | 0.834 | 0.970 | 0.913 | 0.925 | 0.528 | 0.306 |
| 0.8 | 0.739 | 0.975 | 0.874 | 0.907 | 0.361 | 0.472 |
| 0.9 | 0.551 | 0.996 | 0.875 | 0.916 | 0.222 | 0.778 |
