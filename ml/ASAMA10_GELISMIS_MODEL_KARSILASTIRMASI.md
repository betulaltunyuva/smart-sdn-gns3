# Aşama 10 — İleri model karşılaştırması (CatBoost / XGBoost / Random Forest) — 7 Aralık 2026

**Durum: ARAŞTIRMA ADAYI.** Veri seti `stage10_ag_duzeyi_v4_batch4_ozellikli_aday.csv` (SHA-256 `23dd715f…`) bir **aday**dır, FINAL değildir; değiştirilmedi, çoğaltılmadı, dengelenmedi. Hiçbir model Controller'a/AI Agent'a bağlanmadı. Yeni deney yapılmadı. Kod: `ml/train_v4_models.py`, `ml/analyze_v4_models.py`, `ml/make_v4_presentation_plots.py`; ham sonuçlar `ml/results/v4_models/`.

## 1. Veri seti özellikleri
579 gözlem · 54 sütun · 42 deney kimliği (dosyadan doğrulandı: NORMAL 280 / CONGESTION 117 / LOAD 95 / FAILURE 87). Çift-duyarlı **37 bağımsız grup** (LOAD–CONGESTION çiftleri birleşik). Sınıf başına grup (çiftler her iki sınıfta sayılır): NORMAL **5**, LOAD 12, CONGESTION 12, FAILURE 14. Bir deney kimliği (`v4_pair01`) iki sınıf içerir. Model girdisi 49 sayısal özellik (8 temel + 41 yeni; `port_count`, `switch_count` sabit olduğundan dışarıda). 6 ayrı gün; NORMAL yalnız 3 günde (23 Kas, 30 Kas, 1 Ara), 6–7 Aralık'ta NORMAL yok. Dengesizlik oranı 3,22.
**Bağımsızlık sınırı:** aynı deneyin 5 sn pencereleri ilişkilidir; etkin örnek sayısı 579 değil, 37 gruptur. NORMAL için yalnız 5 grup var.

## 2. Veri sızıntısı kontrolleri
| Kontrol | Sonuç |
|---|---|
| Satır bazlı rastgele bölme | **Kullanılmadı.** Tüm protokoller grup bazlı (testle doğrulandı: hiçbir grup/deney kimliği hem eğitim hem testte yok) |
| LOAD–CONG çiftleri | Aynı grupta (test: `v4_cmp_tcp_load…` ve `…congestion…` aynı grup) |
| Aynı gün/Controller oturumu | Ek kontrol **Leave-One-Day-Out** (6 gün): CatBoost BA 0,965 / XGBoost 0,960 — grup CV'den kötü değil |
| Deney kimliği/dosya adı/zaman/etiket zamanı özellik mi | **Hayır** (`experiment_id, window_start_utc, label, group` dışlanır; testli) |
| Ölçekleme/eksik veri/özellik seçimi | Ölçekleme yok (ağaç modelleri); NaN yerel; özellik seçimi yok; **HPO yalnız dış katın eğitim grupları içinde** (iç içe CV) |
| Sınıf ağırlığı | Yalnız eğitimde; test dağılımı gerçek |
| NaN örüntüsü | Geçmiş özellikler ilk pencerelerde NaN (NORMAL %23,9, LOAD %10,5, CONG %8,5, **FAILURE %0**). **Yalnız NaN göstergeleriyle** eğitilen model Balanced Accuracy **0,25 = şans** → NaN varlığı tek başına sınıfı vermiyor. NaN'li özellikler çıkarılınca (`no_history`) başarı değişmedi (CatBoost 0,960). Sahte öğrenme kanıtı yok; ancak 65 NaN satırı deneyin ilk 4 penceresinden sonra da var (ilk-pencere açıklaması tek başına yetmez) |
| Etiket kuralıyla döngüsellik | FAILURE etiketi bazı deneylerde `rx_packets` donmasıyla doğrulanmıştı. Donma türevi 5 özellik çıkarılınca (`no_freeze_rx_features`) CatBoost FAILURE recall 0,90→0,90, BA 0,959→0,961: **fark yok** |
| Controller kararı girdi mi | Hayır; yalnız port sayaçlarından türeyen özellikler. `link_down/admin_down_port_count` (OVS port durumu) çıkarılınca sonuç aynı |
| **Kalan ciddi risk** | Paket boyutu (aşağıda §8) trafik üretici/oturum farkını temsil ediyor olabilir |

## 3. Kullanılan modeller
CatBoostClassifier, XGBClassifier (multi:softprob), RandomForestClassifier (aynı protokol, referans). **TCN eğitilmedi** (§10). Mevcut `ml/models/*.joblib` Random Forest modellerine dokunulmadı; onlar v3 verisinde farklı özelliklerle eğitilmişti ve bu protokolle yeniden değerlendirilmedi — tablodaki "Random Forest" v4 verisinde **yeniden eğitilmiş** referanstır.

## 4. Hiperparametreler
İç içe CV: dış 5-kat StratifiedGroupKFold (seed 42); her dış katın eğitim grupları içinde 3-kat grup CV ile 8 rastgele yapılandırma (macro F1). En sık seçilen (modal) yapılandırma, P2/P3/ablasyonlarda **sabit** kullanıldı (hafif iyimser: modal seçim tüm veriyle bakıldı).
- CatBoost: iterations 200, depth 4, lr 0,05, l2 10, **class_weights=balanced** (eğitim katı frekansından)
- XGBoost: 150 ağaç, max_depth 5, lr 0,1, min_child_weight 3, subsample/colsample 0,8, **ağırlık yok**
- RF: 300 ağaç, min_samples_leaf 2, balanced_subsample (aranmadı)
Sınıf ağırlığı CatBoost'ta seçildi, XGBoost'ta seçilmedi; fark gürültü düzeyinde olabilir.

## 5. Sonuç tablosu (tüm özellikler, 49)
| Model | P1 iç içe 5-kat BA / F1 | P2 5×5 BA (±tohum std) / F1 | LOGO (37 grup) BA / F1 | Kat std (BA) | En kötü kat |
|---|---|---|---|---|---|
| CatBoost | 0,957 / 0,963 | 0,957 (±0,008) / 0,962 | 0,959 / 0,965 | 0,070 | 0,786 |
| XGBoost | 0,951 / 0,952 | 0,952 (±0,005) / 0,953 | 0,950 / 0,953 | 0,066 | 0,794 |
| Random Forest (v4) | 0,956 / 0,963 | 0,955 (±0,002) / 0,962 | 0,955 / 0,962 | 0,069 | 0,786 |
| Yalnız 8 temel özellik (CatBoost) | — | 0,707 / — | LOGO ≈ 0,73 (RF/XGB) | 0,134 | — |

Sınıf bazlı recall (LOGO, havuzlanmış): 
| Model | NORMAL | LOAD | CONGESTION | FAILURE |
|---|---|---|---|---|
| CatBoost | 1,000 | 0,979 | 0,949 | 0,908 |
| XGBoost | 0,996 | 0,968 | 0,949 | 0,885 |
| Random Forest | 1,000 | 0,979 | 0,957 | 0,885 |
CatBoost sınıf bazlı (precision/recall/F1): NORMAL 0,972/1,000/0,986 · LOAD 0,930/0,979/0,954 · CONG 0,991/0,949/0,969 · FAILURE 1,000/0,908/0,952.
Süre: CatBoost eğitim 0,5 sn, XGBoost 0,1 sn, RF 1,4 sn (tüm veri); tek satır tahmin gecikmesi (paketlenmiş yükleme dahil) CatBoost ≈2,6 ms, XGBoost ≈2,9 ms.
**Yorum:** üç model arasındaki fark (BA 0,950–0,959) kat std'sinin (≈0,07) ve tohum std'sinin çok altında → **istatistiksel olarak ayırt edilemez**. CatBoost sıralamada ilk (BA+F1 ortalaması 0,961) ama "üstün" denemez.

## 6. Karışıklık matrisi (CatBoost, LOGO)
| Gerçek \ Tahmin | NORMAL | LOAD | CONG | FAILURE |
|---|---|---|---|---|
| NORMAL | 280 | 0 | 0 | 0 |
| LOAD | 2 | 93 | 0 | 0 |
| CONGESTION | 6 | 0 | 111 | 0 |
| FAILURE | 0 | 7 | 1 | 79 |
Tüm hatalar 4 grupta: `v4_fail_new_t2` (FAILURE→LOAD 7), `stage9_congestion_t1` (CONG→NORMAL 6), `stage9_load_t2` (LOAD→NORMAL 2), `stage9_failure_t1` (FAILURE→CONG 1). Diğer 33 grup %100.

## 7. FAILURE sınıfındaki başarı
Recall 0,885–0,908 (LOGO), precision 1,0 (hiç yanlış FAILURE alarmı: NORMAL→FAILURE = 0). Kaçırılan 8 gözlemin 7'si **tek bir deney**: `v4_fail_new_t2` — yük altında gerçekleşen ve veri setindeki **tek** "yük altında FAILURE". Model bunu LOAD sandı (trafik var, mismatch az). Yani FAILURE'ın başarısı büyük ölçüde boşta/hafif yük arızalarını kapsıyor; **yük altında arıza genellenebilirliği kanıtlanmadı** (1 deney). Paket boyutu çıkarılınca FAILURE recall 0,95–0,98'e çıkıyor (paket boyutu LOAD/CONG ayrımı için eklenen bilgi FAILURE'a gürültü katıyor), ama LOAD/CONG bozuluyor. Temel 8 özellikte FAILURE recall CatBoost 0,72 → yeni özellikler FAILURE'ı belirgin iyileştirdi.

## 8. LOAD–CONGESTION karışmaları — dikkat: büyük sınırlılık
| Özellik seti (CatBoost, LOGO) | LOAD→CONG | CONG→LOAD | karışma oranı |
|---|---|---|---|
| 8 temel | 38 | 35 | %34,4 |
| 45 (paket boyutu yok; iç içe HPO'lu yeniden değerlendirme) | 15 | 21 | %17,0 |
| 49 (tümü) | **0** | **0** | **%0** |
Karışma 73 → 0 gözlem. **Ancak** ikili LOAD-vs-CONG analizinde (18 grup, 5×5 grup CV): tüm özellikler BA 0,970; **yalnız 4 paket-boyutu özelliği BA 0,969**; paket boyutsuz 0,792; yalnız hız 0,670; yalnız iki-uç tutarsızlığı 0,844. Yani ayrımın neredeyse tamamı **ortalama paket boyutundan** geliyor. Bu fiziksel olarak savunulabilir olabilir (tc sınırı altında TCP yeniden iletim/ACK oranı değişir) ama kanıtlanamıyor: LOAD ve CONG deneylerinin **aynı trafik komutunu** kullandığı Batch4'te kayıtlı değil, çeşitli trafik üreticisi/profili yok. Bu yüzden paket boyutu, "kuyruklanma" yerine "farklı üretici/oturum" göstergesi olabilir. **Sonuç: LOAD–CONG ayrımının gerçek bir congestion tanıma yeteneği olduğu iddia edilmemeli**; v5 planındaki (farklı profiller, aynı komutlu çiftler, UDP) deneylerle sınanmalı. En savunulabilir cümle: "Mevcut tek-üreticili veri üzerinde ayrım var; genellenebilirliği test edilmedi."

## 9. En önemli özellikler (yalnız eğitim katlarında hesaplandı)
CatBoost kategori toplamı: paket boyutu **%38,9**, iki-uç tutarsızlığı %20,5, geçmiş pencere %14,9, topoloji/bağlantı dağılımı %14,1, trafik hızı %9,9, port durumu %1,6. En üst: `mean_rx_pkt_bytes`, `mean_tx_pkt_bytes`, `isl_mean_pkt_bytes`, `nonisl_mean_pkt_bytes`, `link_unreceived_pkts_15s_max`, `link_mismatch_ratio_max`. XGBoost: trafik hızı %34,3, iki-uç tutarsızlığı %27,6, paket boyutu %15,3; en üst `sum_tx_mbps`, `sum_rx_mbps`, `link_mismatch_ratio_max`, `rx_tx_bytes_asym`. İki modelin ilk 10'unda ortak: `link_mismatch_ratio_max`, `link_unreceived_pkts_15s_{max,sum}`, `mean_{rx,tx}_pkt_bytes`. **İki modelin önem sıralaması farklı** → önem tek modele bağlı, nedensellik değil. Etki analizi: 8 temelden 49'a BA 0,71→0,96; paket boyutu çıkarınca 0,88; geçmiş pencere özelliklerini çıkarmak sonucu değiştirmedi (0,960) — **geçmiş özellikler bu veride katkı sağlamadı**; iki-uç tutarsızlığı tek başına LOAD/CONG'ta 0,84.

## 10. TCN ve GAT+TCN uygulanabilirliği
**TCN eğitilmedi; PyTorch kurulmadı.** Denetim (sahte/kopya zaman serisi üretilmedi):
- Ardışık pencere: deney başına etiketli pencere medyanı — NORMAL 58, LOAD 8, CONG 10, **FAILURE 5,5** (14 FAILURE deneyinden 7'si ≥6, yalnız 4'ü ≥8 ardışık pencere; en kısa FAILURE deneyi 2 pencere).
- Yalnız etiketli pencereler veri setinde; deneylerin NORMAL→FAILURE geçişi, öncesi/sonrası pencereler yok → etiket geçişini içeren dizi kurulamıyor (ham port CSV'lerden kurulabilir ama bu yeni etiketleme/ham yeniden işleme gerektirir).
- Dizi uzunluğu sınıfla karışıyor (NORMAL ≈60, FAILURE ≈5): uzunluk kısayolu riski.
- Bağımsız seri sayısı: FAILURE 14, LOAD 12, CONG 12, NORMAL 5 → TCN parametre sayısına göre yetersiz; 41 özellik zaten 30 sn geçmişi içeriyor ve geçmiş özellikler katkı vermedi.
- Grup bağımsızlığı korunabilir ve yalnız geçmiş pencereler kullanılabilir (nedensel evrişim), ama diziler çok kısa.
**Eksik:** deney başına ≥12 ardışık (60 sn) pencere ve etiket öncesi/sonrası bağlam; FAILURE için ≥20–25 bağımsız dizi; NORMAL için ≥15 bağımsız grup/günler; ham pencere dizisi dışa aktarımı (bkz. `datasets/stage10_v5_deney_plani.md`).
**GAT+TCN / grafik-zamansal:** topoloji **tek ve sabit** (4 düğüm, 4 ISL, 59 port); kayıt altyapısı v2 bağlantı/topoloji bilgisini artık tutuyor (`topology.json`) ama mevcut 579 gözlemin hiçbirinde per-link/per-node zaman serisi veya zamansal bağlantı değişimi yok; yalnız bağlantı-toplulaştırılmış 41 özellik var. Değişen yapı olmadığından GAT'ın adjacency öğrenmesi için bilgi yok. **Hibrit model eğitilmedi ve iddia edilmiyor.** Tasarım: düğüm = anahtar (port toplamları), kenar = ISL (rx/tx pps, mismatch, lldp_age, durum), 6–12 pencerelik nedensel TCN ile kenar/düğüm gömmeleri + GAT katmanı; gereksinim: ≥3 farklı topoloji/arıza konumu ve per-link zaman serisi, ≥20 bağımsız FAILURE dizisi.

## 11. En iyi model adayı
**CatBoost (tüm 49 özellik)** — yalnızca sıralamada ilk (BA 0,957/LOGO 0,959; F1 0,962/0,965); XGBoost ve RF ile fark gürültü içinde. Seçim ölçütü Accuracy değil, P2+LOGO BA ve Macro F1 ortalaması. Dosyalar: `ml/models/catboost_v4.cbm` (154 KB), `xgboost_v4.json` (343 KB), `*.meta.json` (özellik listesi, parametreler, veri/grup SHA-256, değerlendirme, paketler, yeniden eğitme komutu). Yeniden yükleme doğrulandı (tahminler birebir). **Canlı kullanıma hazır değil** (aşağıda). Eski v3 RF modelinden "daha iyi" kıyası **doğrudan eşdeğer değil** (farklı veri/özellik/protokol); aynı protokolde yeniden değerlendirilen RF ile CatBoost ayırt edilemez.
**Canlı AI Agent'a bağlanabilir mi? Hayır, henüz.** Mevcut agent 41 özelliği üretmiyor. `ml/streaming_v4_features.py` PORT_METRICS'ten geleceğe bakmadan üretimi çevrimdışı kanıtlıyor ama **agent'a bağlı değil**. Eksikler: (1) agent'a akış özellik üretici entegrasyonu; (2) per-port `rx_packets` sayaç geçmişi ve ISL eşleme (topology_v4.json) çalışma zamanında; (3) çevrimiçi ≡ çevrimdışı özellik eşitliği testi canlı veride; (4) model `.cbm` yükleme/güvenlik politikası (pickle değil, iyi); (5) SHADOW modunda canlı ölçüm (yük altında FAILURE, UDP). SHADOW mimarisi korunur.

## 12. Eksik deneyler ve sınırlılıklar
- Yük altında FAILURE: yalnız 1 deney; A/B/D bağlantılarında yük altında arıza yok. (v5 planı F2–F4, F8)
- LOAD/CONG: tek üretici/profil, komut kayıtsız; paket boyutu şüphesi. (P1–P6 çiftleri, `compare` ile)
- NORMAL: 5 grup, 6 Aralık sonrası NORMAL yok (dönem karışıklığı); NORMAL için yeni deney bu çalışmanın kapsamında istenmedi.
- Tek topoloji; TCN/GAT için dizi ve bağlantı verisi yok.
- HPO küçük (8 aday), modal yapılandırma tüm veriyle seçildi; fark gürültü düzeyinde.
- Tüm sonuçlar aday veri seti üzerindedir; FINAL değil; 37 grup ile güven aralıkları geniştir (kat std ≈0,07).
- Eski v3 RF dosyaları bu protokolde yeniden değerlendirilmedi.

## Sunum grafikleri
`ml/results/v4_presentation/` (7 PNG ≥300 DPI + PDF + `grafik_verileri/*.csv`; açıklamalar `SUNUM_GRAFIK_ACIKLAMALARI.md`).


## 13. Aşama 11 hazırlığı: paket boyutu bağımlılığı, FAILURE analizi, canlı SHADOW hazırlığı (7 Aralık 2026, akşam)
Kod: `ml/analyze_v4_pktsize_failure.py` (sonuç: `ml/results/v4_models/pktsize_failure_analysis.json`). Her yapılandırma **kendi iç içe HPO'suyla**, aynı gruplarla (çift-duyarlı 37 grup), P2 = 5×5 tekrarlı grup CV, P3 = Leave-One-Group-Out.

### 13.1 Paket boyutu karşılaştırması
| Yapılandırma | P2 BA (±tohum) | P2 F1 | LOGO BA | LOGO recall N / L / C / F | LOAD↔CONG (LOGO) |
|---|---|---|---|---|---|
| CatBoost tüm özellikler (49) | 0,957 (±0,008) | 0,962 | 0,959 | 1,00 / 0,98 / 0,95 / 0,91 | 0 + 0 |
| CatBoost paket boyutu yok (45) | 0,872 (±0,014) | 0,877 | 0,894 | 1,00 / 0,82 / 0,80 / **0,97** | 15 + 21 (%17,0) |
| CatBoost yalnız paket boyutu (4) | 0,882 (±0,008) | 0,887 | 0,872 | 0,96 / 0,98 / 0,95 / **0,60** | 0 + 0 |
| XGBoost tüm özellikler (49) | 0,952 (±0,005) | 0,953 | 0,950 | 1,00 / 0,97 / 0,95 / 0,89 | 1 + 4 |
| XGBoost paket boyutu yok (45) | 0,864 (±0,023) | 0,868 | 0,890 | 1,00 / 0,80 / 0,79 / 0,98 | 17 + 24 (%19,3) |
**Paket boyutu çıkarılınca BA 0,957 → 0,872 (CatBoost) ve 0,952 → 0,864 (XGBoost) düştü; kat std'si 0,07 → 0,09–0,10.** LOAD/CONG recall ≈0,80'e düştü, karışma 0 → %17–19. Yalnız 4 paket boyutu özelliğiyle LOAD (0,98) ve CONG (0,95) tamamen korunuyor ama FAILURE recall 0,60'a iniyor. Yani LOAD–CONG ayrımının neredeyse tamamı paket boyutundan geliyor; **bu veriyle CatBoost'un gerçek ağ tıkanıklığını (kuyruk/tc/RTT) ayırt ettiği söylenemez**: LOAD ve CONG deneyleri tek üreticiyle (nc/TCP) yapıldı, aynı komut kayıtlı değil. İki-uç tutarsızlığı özellikleri tek başına LOAD/CONG'ta BA 0,84 veriyor (paket boyutu olmadan alınabilen gerçek, ama daha zayıf sinyal). XGBoost sonuçları CatBoost ile aynı yönde: sonuç tek modele özgü değil.

### 13.2 FAILURE: neden kaçırıldı, ne yapılabilir
- Tüm 87 FAILURE penceresinin yalnız **7'si trafik altında** (>1 Mbps) ve hepsi tek deneyde: `v4_fail_new_t2` (diğer 13 deney boşta/çok düşük trafik, paket boyutu ≈85 B).
- Bu 7 pencerede **bağlantı telemetrisi özellikleri açıktır**: `isl_rx_silent_ports_15s` = 2 (LOAD'da hep 0; 7/7 pencere LOAD aralığı dışında), `link_mismatch_ratio_max` 0,33–0,75 (LOAD en çok 0,12; 7/7 dışında), `isl_rx_pps_min` 0 (LOAD ≥0 ile aynı aralık: ayırt etmez), `link_unreceived_pkts_15s_max` 9–25 (LOAD ≤14; 2/7 dışında), `n_links_dropped` 2/7. Ancak 4 sınıflı CatBoost bu pencerelere LOAD 0,42 / FAILURE 0,23 verdi: **trafik/paket boyutu özellikleri (≈1300 B, 10 Mbps) "FAILURE = trafiksiz hat" kısayolunu baskın kıldı** (eğitimde yük altında FAILURE tek bir deneyin dışında yok, dolayısıyla bu "kısayol" eğitim verisinde doğru).
- Yeni deney olmadan denenebilen bir modelleme düzeltmesi (post-hoc, aday): FAILURE-vs-diğer **ikili** dedektör (eşik 0,5 sabit, ayarlanmadı; LOGO). Tüm 49 özellikle FAILURE recall **0,989**, yanlış alarm 0; `v4_fail_new_t2` 7/7 (p≈0,95). Yalnız 15 bağlantı-sağlığı özelliğiyle recall 0,977, `v4_fail_new_t2` 7/7, yanlış alarm 2 (LOAD 1, CONG 1). Bağlantı-sağlığı özellikleri çıkarılırsa recall 0,989 ama NORMAL'de 9 yanlış alarm. Kaçıran tek grup `stage9_failure_t1` (eski, 23–24 Kas; recall 0,6–0,8).
- **Dürüst yorum:** bu sonuç, 4 sınıflı argmax kuralının FAILURE'ı LOAD ile yarıştırdığını ve ikili/hiyerarşik kararın bunu telafi edebildiğini gösteriyor; ancak kanıt **tek bir yük altında FAILURE deneyine** dayanıyor ve ikili model tasarımı hatayı gördükten sonra denendi (post-hoc). Genelleme iddiası yok; v5 planındaki yük altında FAILURE deneyleri (A/B/D bağlantıları, aktif yol) olmadan doğrulanamaz. Bu, 4 sınıflı modele entegre edilmedi.
- Gerçekten gereken ek deneyler: A, B, D bağlantılarında yük altında FAILURE (F2–F4), aktif yolu kesen arıza (F8), farklı yük profillerinde (UDP/0,5–2 Mbps) FAILURE; `datasets/stage10_v5_deney_plani.md`.

### 13.3 Canlı AI Agent (SHADOW) hazırlığı
- `ml/live_v4_features.py`: 49 özelliği PORT_METRICS'ten üretir (8 temel = `WindowAggregator`, 41 yeni = `StreamingV4Features` → eğitimle aynı `window_features`). **Eğitim = canlı kanıtı:** 42 deneyin ham port kayıtları canlı üreticiden geçirildi; veri setindeki **579/579 pencerenin 49 özelliği 0 uyuşmazlıkla yeniden üretildi** (tolerans 1e-6). Nedensellik testi: gelecek pencereleri değiştirmek geçmiş çıktıları değiştirmiyor.
- `agents/anomaly_agent_v4.py` (CatBoost v4 SHADOW ajanı, RF ajanının kardeşi): model dosyası + `.meta.json` doğrulanır (özellik sırası/sayısı, sınıf sırası); **uyuşmazlıkta ajan devre dışı kalır ve tahmin üretmez** (3 mutasyon testi). Eksik geçmiş/özellik → `predicted_label=UNKNOWN, status=unavailable, reason=...` (ısınma ≈ ilk 6 pencere/30 sn; tahmin uydurulmaz). Model hatasında tahmin yazılmaz, hata sayılır. Yalnız log + `logs/ai_predictions_v4.jsonl` + `ANOMALY_PREDICTION`; Routing/Recovery/Controller'a hiçbir şey gönderilmez (testli). Çalıştırma (ayrı SHADOW süreç): `ml/.venv/bin/python ai_service/run_ai_agent.py --model-kind catboost_v4 --model ml/models/catboost_v4.cbm`. **Varsayılan davranış değişmedi**: `--model-kind` varsayılanı `rf`; Controller/agents kaynakları v4 modüllerini içermiyor (testli); RF modeli ve dosyaları dokunulmadı.
- UNKNOWN eşiği: `ml/threshold_v4_catboost.py`, LOGO OOF, kural kapsama ≥0,70 → eşik **0,9** (kapsama 0,896; kabul edilen BA 0,994; FAILURE recall 0,862, UNKNOWN=kaçırma). `ml/models/catboost_v4.shadow.json` (model dosyaları değişmedi). Not: eşik yüksek; bazı gerçek arızalar UNKNOWN'a düşer.
- **Hazır olmayanlar:** (1) Gerçek ağda SHADOW çalıştırması yapılmadı (GNS3 yasak); canlı gecikme/yük ölçülmedi (çevrimdışı tek satır ≈2,6 ms). (2) Canlı port sayısı 59'dan azsa/≥50 kuralı: pencere unavailable. (3) Agent, Controller köprüsüne (`utils/ai_bridge`) mevcut olay setiyle çalışır; bu yol yeni bir katkı olmadığı için v4 ile gerçek köprü üzerinden uçtan uca test **yapılmadı**. (4) Model kararlılığı: LOAD–CONG sonucu paket boyutuna bağımlı; FAILURE yük altında kanıtsız. **Karar: CatBoost SHADOW çalıştırmaya teknik olarak hazır (gözlem amaçlı), gerçek ağda güvenilir tanı aracı olarak değil.**
