# Sunum grafikleri — açıklamalar (7 Aralık 2026)

Tüm grafikler `ml/results/v4_models/` içindeki gerçek çapraz doğrulama sonuçlarından üretildi (`ml/make_v4_presentation_plots.py`); sayısal veriler `grafik_verileri/*.csv`. Veri seti: `stage10_ag_duzeyi_v4_batch4_ozellikli_aday.csv` (579 gözlem, 37 bağımsız grup, **aday — FINAL değil**). Her test grubu eğitimde hiç görülmemiştir. TCN eğitilmedi, bu yüzden hiçbir grafikte yoktur.

## 01 — Sınıf dağılımı (`01_sinif_dagilimi`)
1. **Ne gösteriyor:** Sınıf başına gözlem sayısı/yüzdesi ve bağımsız deney grubu sayısı.
2. **Dayanak:** veri seti dosyası ve `stage10_v4_batch4_grup_haritasi.csv`.
3. **Bulgu:** NORMAL gözlemlerin %48,4'ü ama yalnız 5 gruptan; LOAD/CONGESTION/FAILURE %15–20 ve 12–14 grup. Gözlem sayısı ≠ bağımsız bilgi.
4. **Anlatım:** "Veri dengesiz; asıl sınır gözlem sayısı değil, bağımsız deney sayısı: toplam 37 grup, NORMAL için 5."
5. **Sınırlılık:** Sağ paneldeki toplam 43'tür çünkü 5 LOAD–CONGESTION çifti iki sınıfta sayılır; benzersiz grup 37.

## 02 — Model karşılaştırması (`02_model_karsilastirmasi`)
1. **Ne gösteriyor:** CatBoost, XGBoost, Random Forest için Balanced Accuracy ve Macro F1 (5 tohum × 5 kat), tek katlar (nokta), Leave-One-Group-Out (elmas).
2. **Dayanak:** `results_summary.json` (P2, P3). Random Forest **aynı protokolle v4 verisinde yeniden eğitildi**; eski v3 RF değil.
3. **Bulgu:** Üç model 0,95–0,96 aralığında; kat-kat değişim (≈0,07) modeller arası farktan çok büyük.
4. **Anlatım:** "Üç algoritma aynı grup-bazlı protokolde birbirine çok yakın; CatBoost hafif önde ama fark istatistiksel olarak anlamlı değil."
5. **Sınırlılık:** HPO küçük; tek bir üstünlük iddiası yok; bazı katlarda 0,79'a düşüyor; aday veri.

## 03 — Karışıklık matrisi (`03_confusion_matrix`)
1. **Ne gösteriyor:** CatBoost'un Leave-One-Group-Out tahminleri; sayı ve satır yüzdesi.
2. **Dayanak:** `oof_catboost_all49_P3.npy` (579 gözlem, her biri hiç görmediği grupla test).
3. **Bulgu:** NORMAL %100, LOAD %98, CONG %95, FAILURE %91; LOAD↔CONG karışması 0. Hatalar 4 grupta.
4. **Anlatım:** "Her gözlem, modelin hiç görmediği bir deneyden tahmin edildi; hatalar birkaç belirli deneyde toplanıyor."
5. **Sınırlılık:** LOAD–CONG ayrımı büyük ölçüde paket boyutuna dayanıyor (Rapor §8); genellenebilirlik kanıtlanmadı.

## 04 — Sınıf bazlı başarı (`04_sinif_bazli_basari`)
1. **Ne gösteriyor:** Sınıf başına Precision/Recall/F1 (LOAD ve FAILURE vurgulu).
2. **Dayanak:** CatBoost LOGO havuzlanmış metrikleri.
3. **Bulgu:** FAILURE precision 1,00 ama recall 0,91; kaçırılan 8 gözlemin 7'si tek deney (yük altında FAILURE). LOAD recall 0,98, precision 0,93.
4. **Anlatım:** "Yanlış arıza alarmı yok; kaçırılan arızalar yük altında olan tek deneyden."
5. **Sınırlılık:** Yük altında FAILURE tek deney; bu sonucu genelleyemeyiz.

## 05 — Özellik önemleri (`05_ozellik_onemleri`)
1. **Ne gösteriyor:** CatBoost için en önemli 15 özellik ve kategori toplamları (5 dış katın **eğitim** verisinde eğitilen modellerden ortalama ± std).
2. **Dayanak:** `feature_importance_catboost_train_folds.csv`.
3. **Bulgu:** Paket boyutu %38,9, iki-uç tutarsızlığı %20,5; trafik hızı %9,9; geçmiş özellikler çıkarılınca sonuç değişmiyor.
4. **Anlatım:** "Geliştirdiğimiz iki-uç tutarsızlığı özellikleri model kararında ikinci en büyük pay; ancak paket boyutu en baskın."
5. **Sınırlılık:** XGBoost'un sıralaması farklı (trafik hızı önde); önem nedensellik değildir.

## 06 — Çapraz doğrulama (`06_capraz_dogrulama`)
1. **Ne gösteriyor:** İç içe 5 katta kat başına skor; 25 katlık dağılım (kutu grafiği).
2. **Dayanak:** `P1_nested5` katları ve `P2_rep5x5` (`fold_*_all`). Eksen 0,6'dan başlar.
3. **Bulgu:** Çoğu kat ≈1,0; bazı katlar 0,72–0,80.
4. **Anlatım:** "Ortalama yüksek ama kat bazında 0,79'a düşebiliyor; bu veri boyutunda doğal bir belirsizlik."
5. **Sınırlılık:** Katta ~7 grup, NORMAL 5 grup; bazı katlarda NORMAL test yok.

## 07 — Hata analizi (`07_model_hata_analizi`)
1. **Ne gösteriyor:** Hata türleri (LOAD↔CONG, NORMAL↔FAILURE, FAILURE→LOAD) 8 temel / 45 / 49 özellikle ve en başarısız 14 grup.
2. **Dayanak:** CatBoost LOGO tahminleri (`oof_catboost_*_P3.npy`, `per_group_logo_catboost.csv`).
3. **Bulgu:** LOAD↔CONG karışması 73 → 36 (paket boyutsuz) → 0; NORMAL↔FAILURE 39 → 0. Kalan hatalar `v4_fail_new_t2` ve eski stage9 deneylerinde.
4. **Anlatım:** "Yeni özellikler LOAD–CONGESTION ve NORMAL–FAILURE karışmasını sıfıra indirdi; kalan hata yük altındaki arıza."
5. **Sınırlılık:** LOAD–CONG iyileşmesi paket boyutuna bağlı (üretici/oturum farkı olabilir); aynı veri üzerinde seçilen özellik seti karşılaştırmasıdır.

## 08 — Paket boyutu etkisi (`08_paket_boyutu_etkisi`)
1. **Ne gösteriyor:** CatBoost (49 / paket boyutu yok 45 / yalnız paket boyutu 4) ve XGBoost (49 / 45) için BA, Macro F1 (5×5 grup CV) ve LOGO; sağda sınıf bazlı recall.
2. **Dayanak:** `pktsize_failure_analysis.json` — her yapılandırma kendi iç içe HPO'suyla, aynı 37 grup.
3. **Bulgu:** Paket boyutu çıkınca CatBoost BA 0,957→0,872, XGBoost 0,952→0,864; LOAD/CONG recall ≈0,80. Yalnız paket boyutuyla LOAD 0,98/CONG 0,95 ama FAILURE 0,60.
4. **Anlatım:** "Model başarısının önemli kısmı paket boyutundan geliyor; bunu gizlemeden raporluyoruz. Paket boyutu çıkınca FAILURE tanıma ise tersine iyileşiyor (0,97)."
5. **Sınırlılık:** Paket boyutunun fiziksel mi (tıkanıklık) yoksa tek üretici/oturum kaynaklı mı olduğu bu veriyle ayırt edilemez.

## 09 — FAILURE hata analizi (`09_failure_hata_analizi`)
1. **Ne gösteriyor:** Yük altındaki FAILURE'ın (7 pencere) bağlantı telemetrisi özellikleri LOAD ve boşta FAILURE ile karşılaştırması; ikili FAILURE dedektörünün grup bazlı yakalaması.
2. **Dayanak:** veri seti özellik değerleri; `failure_analysis` (LOGO, eşik 0,5 sabit).
3. **Bulgu:** Yük altındaki arıza telemetri özelliklerinde LOAD'dan belirgin ayrılıyor; 4 sınıflı model trafik özellikleri yüzünden LOAD sanıyor; ikili dedektör 7/7 yakalıyor.
4. **Anlatım:** "Kaçırılan arıza aslında bağlantı telemetrisinde görünüyor; 4 sınıflı karar kuralı trafik özelliklerine fazla güveniyor."
5. **Sınırlılık:** Yük altında FAILURE tek deney; ikili tasarım hata görüldükten sonra denendi (post-hoc); yeni deneylerle doğrulanmalı.

## 10 — LOAD–CONGESTION özellik grupları (`10_load_cong_ozellik_gruplari`)
1. **Ne gösteriyor:** Yalnız LOAD vs CONG ikili BA'sı özellik grubuna göre; 4 sınıflı modellerde karışma oranı.
2. **Dayanak:** `analysis.json` (18 grup, 5×5 grup CV) ve `pktsize_failure_analysis.json`.
3. **Bulgu:** Tüm özellikler 0,97 ≈ yalnız paket boyutu 0,97; paket boyutsuz 0,79; yalnız hız 0,67; yalnız iki-uç tutarsızlığı 0,84.
4. **Anlatım:** "LOAD–CONG ayrımı şu an paket boyutuna yaslanıyor; iki-uç tutarsızlığı bağımsız ama daha zayıf bir sinyal veriyor."
5. **Sınırlılık:** Tek trafik üreticisi; aynı komutlu çiftler ve UDP/farklı profil deneyleri gerekli.
