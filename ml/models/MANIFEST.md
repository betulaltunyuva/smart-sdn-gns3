# Model manifesti (Aşama 10.5)

`*.joblib` dosyaları **depoya konmaz** (pickle biçimi: güvenilmeyen dosya yüklemek rastgele kod çalıştırabilir; ikili dosya). Yeniden üretim:

```
ml/.venv/bin/python ml/train_final.py     # tohum 42, scikit-learn 1.7.2, numpy 2.2.6, pandas 2.3.3
```

Doğrulama (1 Aralık 2026): eğitim ikinci kez çalıştırıldı; `anomaly_rf_ext_temporal.joblib` SHA-256 değeri ve tüm tahmin olasılıkları birebir aynı çıktı.

| Dosya | SHA-256 | Eğitim CSV SHA-256 |
|:--|:--|:--|
| `anomaly_rf_ext_temporal.joblib` | `884bccd51db81064f380894fa394db0366501a34be4b8b106672269815ccf34c` | `89f13cb0579197170dd1ccbfc78ad7a691d0ee35b41939ccc2c35b4dd34f778c` |

Yalnızca kendi ürettiğiniz modeli yükleyin; `SDN_AI_MODEL` ile başka dosya vermeden önce kaynağını doğrulayın.
