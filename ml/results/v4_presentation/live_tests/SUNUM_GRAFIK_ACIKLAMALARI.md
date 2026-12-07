# Canlı test grafikleri — sunum açıklamaları (7 Aralık 2026)

Kaynak: `v4live_20261207T200520Z` oturumu (gerçek GNS3, CatBoost v4 SHADOW, eşik 0,9). Tüm grafikler `ml/live_v4_analysis.py` ile gerçek kayıtlardan üretildi; sayılar `grafik_verileri/*.csv` ve `ml/results/live_v4/ozet_canli_test_metrikleri.json` içindedir. Sınıf başına **tek** deney var; etiketli pencereler birbirine bağımlıdır (5 sn pencere, 15 sn geçmiş özelliği).

## 01 — Dört sınıfın canlı sonucu (`01_dort_sinif_canli_sonuc`)
- **Gösterdiği:** Yalnız etiketli pencerelerde (n=47) sınıf bazlı doğru / yanlış / UNKNOWN.
- **Söyleyebileceğiniz:** "Etiketli 47 pencerede yanlış sınıf 0. LOAD 10/10, CONGESTION 10/10, FAILURE 4/4. NORMAL'de 23 pencerenin 11'i doğru; kalan 12'si UNKNOWN."
- **Sınırlılık:** NORMAL'deki kayıp model hatası değil, 11 pencerenin geçmiş verisi eksik (unavailable). Sınıf başına tek deney.

## 02 — Doğru / yanlış / UNKNOWN (`02_dogru_yanlis_unknown`)
- **Gösterdiği:** Sol: etiketli pencereler (35 doğru, 0 yanlış, 12 UNKNOWN). Sağ: etiketsiz geçiş/ön/son pencerelerin tahmin dağılımı (doğruluğa katılmaz).
- **Söyleyebileceğiniz:** "Model cevap verdiğinde hep doğruydu (35/35), ama pencerelerin %25,5'inde cevap vermedi; kapsama %74,5."
- **Sınırlılık:** 35/35, bağımsız 4 deneyden gelir; %100 kesinlik genel bir garanti değildir (35/35 için Wilson %95 alt sınırı ≈0,90; pencereler bağımlı olduğundan gerçek belirsizlik daha geniştir. UNKNOWN'u kayıp sayan katı doğruluk %74,5, GA 0,61–0,85).

## 03 — FAILURE zaman ekseni (`03_failure_zaman_ekseni`)
- **Gösterdiği:** t=0 ilk kaybolan ping. Üstte sınıf olasılıkları, ortada tahmin/etiket şeridi, altta ping RTT ve kayıp.
- **Söyleyebileceğiniz:** "Fiziksel kopmadan önce hiç FAILURE tahmini yok. Model, ilk kayıp pingten ≈7 sn sonra FAILURE dedi — Controller'ın LINK_DOWN olayından ≈4,5 sn önce. Alternatif yol 5 ms sonra etkinleşti ve kayıp bitti."
- **Sınırlılık:** Ping zamanı seq×1 sn ile tahmin (±1 sn). Model recovery'de görev almadı (SHADOW). Toparlanmada NORMAL, LINK_UP'tan 20 sn sonra kabul edildi (3 pencere UNKNOWN). Tek deney.

## 04 — LOAD ve CONGESTION zaman içinde (`04_load_congestion_zaman`)
- **Gösterdiği:** Yük aralığında sınıf olasılıkları; CONGESTION'da tc 1 Mbit sınırı.
- **Söyleyebileceğiniz:** "Aynı trafik komutu; tek fark tc sınırı. Model LOAD ve CONGESTION'ı güvenle (≥0,97) ayırdı. CONGESTION'da ping RTT 13 kat arttı (medyan 145 ms), tc 111 paket düşürdü."
- **Sınırlılık:** Tek çift, tek tc oranı, tek üretici. Eğitimdeki paket-boyutu bağımlılığı bu testle çözülmedi. LOAD işaretleri sonradan (backfilled) girildi; yük başında 1 pencere CONGESTION çıktı.

## 05 — Tahmin gecikmesi (`05_tahmin_gecikmesi_dagilimi`)
- **Gösterdiği:** 97 pencerede `_predict()` süresi.
- **Söyleyebileceğiniz:** "Medyan 0,64 ms, p95 2,0 ms, en yüksek 4,8 ms; 5 sn'lik pencereye göre ihmal edilebilir."
- **Sınırlılık:** Özellik hesaplama süresi ve pencere/geçmiş bekleme (≥5 sn, tam özellik için 15–30 sn) dahil değil; gerçek tespit gecikmesi bunlarla belirlenir.

## 06 — Ping gecikmesi ve kayıp (`06_ping_gecikme_kayip`)
- **Gösterdiği:** RTT dağılımı, paket kaybı, durum içi medyan RTT.
- **Söyleyebileceğiniz:** "NORMAL/LOAD/CONGESTION'da kayıp %0; yalnız FAILURE'da 12/150 (%8), ardışık ve PATH_ACTIVE ile bitti. Alternatif yolda medyan RTT 8,2 ms (önce 4,9 ms)."
- **Sınırlılık:** 1 pps ping <1 sn kesintiyi göstermez. Recovery'siz karşı deney yok.
