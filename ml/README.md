# Aşama 10.1–10.3 — Anomali/AI Ajanı için ilk ML çalışması

Durum: **ilk değerlendirme tamamlandı; sistem/Controller entegrasyonu yapılmadı, GitHub'a yüklenmedi.** Tüm sayılar `ml/reports/*/results.json` dosyalarındaki gerçek çalıştırmalardan gelir.

## Yeniden üretme
```bash
python3 -m venv ml/.venv && ml/.venv/bin/pip install -r ml/requirements.txt   # sklearn 1.7.2, numpy 2.2.6, pandas 2.3.3
ml/.venv/bin/python ml/train_eval.py --feature-set base
ml/.venv/bin/python ml/train_eval.py --feature-set temporal
ml/.venv/bin/python ml/failure_analysis.py
ml/.venv/bin/python -m pytest -q ml/tests      # 8 test
```
| Dosya | Görev |
|:--|:--|
| `common.py` | veri yükleme/doğrulama, hedef/dışlanan sütunlar, grup bazlı fold |
| `features.py` | `base` (8 ham ağ özelliği) ve `temporal` (+ yalnızca geçmişe bakan 10 özellik) |
| `train_eval.py` | Dummy, LogisticRegression, RandomForest, ExtraTrees; CV + LOGO; rapor + model |
| `failure_analysis.py` | FAILURE/NORMAL ayrılabilirlik analizi → `reports/failure_analysis.md` |
| `reports/{base,temporal}/` | `rapor.md` (metrikler, confusion matrix, deney bazlı sonuç), `results.json`, özellik önemi |
| `models/*.joblib` | Tüm 441 gözlemle yeniden eğitilmiş **araştırma** RF modelleri (başarım tahmini için kullanılmaz) |

## Yöntem
- **Hedef:** `label`. **Girdi dışı:** `experiment_id`, `window_start_utc`, `label`; sabit `port_count` (59) ve `switch_count` (4) de atıldı (bilgi taşımıyor). Senaryo adları/kanıt metinleri hiç kullanılmadı.
- **Özellikler (base, 8):** `active_port_count, sum_rx/tx_mbps, max_rx/tx_mbps, max_port_throughput_mbps, link_down_port_count, admin_down_port_count`.
- **Temporal (+10):** aynı deney içinde yalnızca önceki pencerelere bakan fark, 3 pencerelik hareketli ortalama/std ve trafik düşüş oranı (gerçek zamanda son birkaç 5 sn gözlem tutularak hesaplanabilir; `test_temporal_features_are_causal` ile doğrulandı).
- **Ayrım:** 3 katlı `StratifiedGroupKFold` (grup = `experiment_id`). **Seed 42 geçersizdi** (fold 0 test kümesinde CONGESTION yok, çünkü 23 bağımsız deney var), bu yüzden aynı yöntem ilk geçerli tohumla (**6**) kullanıldı: her katmanda 4 sınıf hem eğitimde hem testte var, grup kesişimi 0. Ek olarak yardımcı **Leave-One-Group-Out** (23 katman, birleştirilmiş tahmin) raporlandı; 3 katlı sonuç yalnızca ~5–10 test deneyine dayandığı için gürültülüdür.
- **Dengesizlik:** yalnızca `class_weight="balanced"` (eğitimde). Yeniden örnekleme/SMOTE yok; test dağılımı değiştirilmedi. Ön işleme (işaretli log + StandardScaler) pipeline içinde, her katmanda yalnızca eğitimde öğrenildi.
- Tohumlar: fold 6, model 42.

## Sonuçlar (3 katlı grup CV, ortalama ± katmanlar arası std)
| Özellikler | Model | Balanced Acc | Macro F1 | FAILURE recall | LOGO Bal. Acc | LOGO FAILURE recall |
|:--|:--|--:|--:|--:|--:|--:|
| base | Dummy | 0.250 ± 0.000 | 0.195 | 0.000 | 0.250 | 0.000 |
| base | LogisticRegression | 0.628 ± 0.093 | 0.608 ± 0.090 | 0.111 ± 0.157 | 0.558 | 0.139 |
| base | RandomForest | 0.602 ± 0.024 | 0.557 ± 0.047 | 0.825 ± 0.090 | 0.537 | 0.639 |
| base | ExtraTrees | 0.675 ± 0.034 | 0.628 ± 0.040 | 0.778 ± 0.166 | 0.557 | 0.556 |
| temporal | LogisticRegression | 0.558 ± 0.072 | 0.486 ± 0.068 | 0.399 ± 0.260 | 0.531 | 0.361 |
| temporal | **RandomForest** | **0.730 ± 0.016** | **0.697 ± 0.025** | 0.759 ± 0.107 | **0.634** | 0.611 |
| temporal | ExtraTrees | 0.722 ± 0.116 | 0.687 ± 0.147 | 0.900 ± 0.082 | 0.584 | 0.694 |

(Dummy'nin Accuracy'si 0,635 iken Balanced Acc 0,250: NORMAL'i sürekli tahmin etmek yanıltıcı başarı verir.) Tüm sınıf başı Precision/Recall/F1 ve confusion matrix: `reports/*/rapor.md`.

**Önemli:** 8 model/özellik kombinasyonu aynı katmanlarda karşılaştırıldı; "en iyi" seçimi iyimserdir ve 23 deney ile istatistiksel olarak kesin değildir. Hiçbir sonuç üretim kullanımı için yeterli değildir.

## Bulgular
1. **En iyi (3 katlı BalAcc/Macro F1 ve LOGO ile tutarlı): temporal + RandomForest** (0,730 / 0,697; LOGO 0,634). ExtraTrees FAILURE recall'unda daha yüksek ama katmanlar arası dalgalanması büyük (±0,116).
2. **En çok karışan sınıflar: LOAD ↔ CONGESTION** (temporal RF: 30/53 LOAD gözlemi CONGESTION, 21/72 CONGESTION gözlemi LOAD tahmin edildi). Yalnızca trafik hacmi (Mbps) özellikleriyle iki durum ayrışmıyor; ayırt edici bilgiler (`tc`/kuyruk düşmeleri, RTT, paket kaybı) bu 13 sütunda yok. Deneyler arası fark büyük: örn. `v3_cong_..._t3` (3 Mbps TBF) LOAD sanıldı, `stage9_load_t2` ve `s98_load_t3_retry2` CONGESTION sanıldı.
3. **Dengesizlik etkisi:** NORMAL %63,5 olduğundan Dummy Accuracy 0,635 ama Balanced Acc 0,25. `class_weight=balanced` olmadan sonuçlar bu çalışmada denenmedi. Logistic Regression temel özelliklerde FAILURE'ın 31/36'sını NORMAL'e atıyor (recall 0,111).
4. **FAILURE:** tahmin verilen recall (0,76–0,90) **güvenilir bir arıza sinyaline dayanmıyor olabilir.** Kanıtlar (`reports/failure_analysis.md`):
   - Port durumu özellikleri 36 FAILURE satırının yalnızca 5'inde (tek deney) sıfırdan farklı; tek başına `link_down/admin_down` ile LOGO FAILURE recall'u 0,17 (yalnızca o deney).
   - Port durumu çıkarılınca (kalan trafik özellikleri) recall düşmüyor (0,83): model, boşta çalışan ağın çok küçük trafik düzeyi farkını (sum_rx ≈ 0,004–0,007 Mbps; NORMAL 0,002–0,0045) kullanıyor. Bu fark oturumlar arası arka plan farkından (ping/LLDP/izleme trafiği) kaynaklanıyor olabilir; arıza nedenselliği kanıtlanmadı.
   - Aktif yolda olmayan arızalar (`t2`, `t3`) en zayıf: temporal RF'de doğru oran 0,40 ve 0,17; NORMAL satırlarının bir kısmı da FAILURE sanılıyor (`v3_normal_t2`: 4/58).
5. **FAILURE özelliklerinin yetersizliği doğrulandı** (kısmen): mevcut 13 sütun FAILURE'ı güvenle ayırt etmiyor; zamansal özellikler FAILURE'da kazanç sağlamadı (ikili LOGO ortalama recall 0,78 vs 0,80, yanlış FAILURE 12 vs 6), LOAD/CONGESTION/NORMAL tarafında genel Balanced Acc'yi artırdı.
6. **Yeni özellik ihtiyacı: evet.** Tahmini gerçek zamanlı alınabilir, nedensel adaylar (henüz üretilmedi; Controller/EventBus değiştirilmedi): topoloji kenar sayısı (`edge_count`) ve değişimi, son N sn'deki `LINK_DOWN/LINK_FAILURE/PORT_FAILED` olay sayısı, `NO_ALTERNATIVE_PATH`/`RECOVERY SKIPPED` sayaçları, OVS `tx_dropped`/kuyruk düşme türevi, uçtan uca RTT/kayıp (`e2e_matcher`). Bunların v3 deneylerinin kontrolcü olay kayıtlarında (yalnızca 4 yeni FAILURE + `failure_t3_retry1`) geriye dönük çıkarılabilir olduğu görülüyor; eski `stage9_failure_t1` ve NORMAL/LOAD deneyleri için olay kaydı yok, dolayısıyla tam veri seti için ek kayıt gerekir (yeni deney yapılmadı).
7. **Sınırlamalar:** 23 deney; sınıf başına 5–6 deney; 3 katlı test kümeleri 5–10 deney; ardışık pencereler bağımsız değil; eğitim ve test aynı ağ ve aynı günlerden; sonuç genelleme iddiası taşımaz.

## Sonraki adım önerisi
(a) v3 deney olay kayıtlarından olay/topoloji tabanlı özellikleri geriye dönük çıkaran bir betik yazmak ve bunları yalnızca FAILURE deneylerinin olay kaydı bulunan alt kümesinde ayrıca değerlendirmek; (b) LOAD ile CONGESTION'ı ayıran düşme/RTT özelliklerinin kaydının tüm deneylerde olup olmadığını denetlemek; (c) özellik seti sabitlendikten sonra tekrarlı grup CV ve kalibrasyon; (d) ancak ardından Controller dışı, yalnızca-gözlemci bir ajan prototipi.

## Aşama 10.4 — genişletilmiş özellikler
Envanter: `reports/feature_availability.md`; çıkarım: `extract_port_features.py` → `data/stage9_v3_ext_features.csv` (v3 CSV'ye dokunmaz; yerel ham port CSV'leri gerekir); değerlendirme: `train_eval_ext.py` + `report_ext.py` → `reports/ext/`. Özet ve yorum: `docs/GELISTIRME_GECMISI.md` §19.9. Testler: `ml/tests` (14 test).

## Aşama 10.5 — AI Anomaly Detection Agent (ilk sürüm, yalnızca gözlem)
- Ajan: `agents/anomaly_agent.py`; gerçek zamanlı özellik toplayıcı: `ml/realtime_features.py` (eğitimdeki `features_ext.build_ext` fonksiyonunu yeniden kullanır); model: `train_final.py` → `ml/models/anomaly_rf_ext_temporal.joblib` (ext_temporal RandomForest, 441 gözlem, tohum 42); eşik çalışması: `reports/anomaly_agent/threshold_study.md` (UNKNOWN eşiği 0,7).
- Dinlediği olaylar: `PORT_METRICS`, `TIMER_TICK`, `LINK_FAILURE`, `LINK_UP`, `PORT_HEALTH_CHANGED`, `TOPO_SWITCH_REMOVED`. Yayınladığı tek olay: `ANOMALY_PREDICTION` (abonesi yok). Controller'a **bağlı değildir**.
- Testler: `ml/tests/test_anomaly_agent.py` (16 test) — eğitim/gerçek zaman özellik uyumu, UNKNOWN, FAILURE'ın kural onayından ayrı değerlendirilmesi, gözlemci-yalnız davranış, hata yalıtımı.
- Entegrasyon engeli: Controller'ın `.venv`'inde scikit-learn yok (ajan bu durumda kendini devre dışı bırakır).

## Aşama 10.6 — ayrı süreç
Ajan `ai_service/run_ai_agent.py` ile `ml/.venv`'de çalışır; Controller'dan `utils/ai_bridge.py` üzerinden yalnızca gözlem olayları alır. Ayrıntı: `docs/GELISTIRME_GECMISI.md` §19.11. Testler: `ml/tests/test_ai_bridge.py`, `test_anomaly_integration.py`.

## Aşama 10.7–10.8 — canlı SHADOW testi (1 Aralık 2026)
Ajan gerçek GNS3 ağında SHADOW modunda NORMAL, LOAD, FAILURE ve CONGESTION durumlarında çalıştırıldı (tek deneme/durum). Pencere sayıları (ör. LOAD 13/13, CONGESTION yük içinde 11 CONGESTION, FAILURE'da ham model FAILURE 5 pencere) **model doğruluğu değildir**; çevrimdışı grup-doğrulamalı skorlar (yukarıda) ve sızıntı/genelleme uyarıları geçerlidir. Model eğitimi tekrarlanmadı. FAILURE'da kural onayı olan ilk pencerede model NORMAL demiştir; CONGESTION sırasında Controller günlüğünde kök nedeni bilinmeyen 4-bağlantılı sahte arıza olayı ve ~15 sn tahmin boşluğu görülmüştür. Ayrıntı: `deneyler/ASAMA_10_CANLI_AI_TEST_RAPORU.md`, kanıt özeti `deneyler/sonuclar/asama10_canli_test/ozet.json`.
