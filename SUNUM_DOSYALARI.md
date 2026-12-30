# Sunum dosyaları (27 Aralık 2026)

Tüm yollar depo köküne göredir.

## A. Grafikler — model sonuçları (`ml/results/v4_presentation/`, PNG + PDF; açıklamalar `SUNUM_GRAFIK_ACIKLAMALARI.md`)
| Dosya | Konu |
|---|---|
| `01_sinif_dagilimi.png` | Sınıf dağılımı ve grup sayıları |
| `02_model_karsilastirmasi.png` | CatBoost / XGBoost / RF karşılaştırması |
| `03_confusion_matrix.png` | CatBoost karışıklık matrisi (LOGO) |
| `04_sinif_bazli_basari.png` | Sınıf bazlı precision/recall/F1 |
| `05_ozellik_onemleri.png` | Özellik önemleri |
| `06_capraz_dogrulama.png` | Çapraz doğrulama |
| `07_model_hata_analizi.png` | Hata analizi |
| `08_paket_boyutu_etkisi.png` | Paket boyutu etkisi (LOAD–CONG sınırlılığı) |
| `09_failure_hata_analizi.png` | FAILURE hata analizi |
| `10_load_cong_ozellik_gruplari.png` | LOAD–CONG özellik grupları |

## B. Grafikler — canlı AI testi (`ml/results/v4_presentation/live_tests/`)
`01_dort_sinif_canli_sonuc.png`, `02_dogru_yanlis_unknown.png`, `03_failure_zaman_ekseni.png`, `04_load_congestion_zaman.png`, `05_tahmin_gecikmesi_dagilimi.png`, `06_ping_gecikme_kayip.png`; açıklamalar `live_tests/SUNUM_GRAFIK_ACIKLAMALARI.md`; veriler `live_tests/grafik_verileri/`.

## B2. Grafikler — 27 Aralık canlı failover/failback
- `deneyler/son_canli_dogrulama_20261227/grafikler/`: `sekil1_sureler.png`, `sekil2_trafik_yolu.png`, `sekil3_ping.png`, `sekil4_ai_pencereleri.png`
- `deneyler/kampus_entegrasyon/grafikler/sekil1_kampus_failover.png`: kampüs trafiğinin alternatif yola geçişi

## B3. Ekran görüntüleri (27 Aralık 2026)
- [`assets/screenshots/`](assets/screenshots/): `gns3_topology.jpg` (GNS3 topolojisi), `dashboard.jpg` (ayrıntılı panel), `ai_panel.jpg` (yapay zekâ paneli)

## C. Raporlar
- `AKADEMIK_RAPOR_SONUCLARI.md` — bütün doğrulanmış sonuçlar ve sınırlılıklar (önce buna bakın)
- `ml/ASAMA10_GELISMIS_MODEL_KARSILASTIRMASI.md` — model karşılaştırması, sızıntı kontrolleri, sınırlılıklar
- `ml/ASAMA10_CATBOOST_CANLI_TEST_SONUCLARI.md`, `ml/CANLI_CATBOOST_SHADOW_TESTI.md` (komutlar)
- `ml/results/live_v4/ozet_canli_test_metrikleri.json` — canlı sayılar
- `ml/results/v4_models/analysis.json`, `dataset_info.json` — ham sayılar
- `ml/models/catboost_v4.cbm`, `xgboost_v4.json` (+ `.meta.json`) — modeller
- `deneyler/ASAMA_8_SONUC_RAPORU.md`, `deneyler/ASAMA_10_CANLI_AI_TEST_RAPORU.md` — Recovery/Failback ve canlı AI raporları

## D. Canlı gösterilecek ekranlar (yeni deney gerekmez)
- Dashboard: `./start_dashboard.sh` (Streamlit; `dashboard/app.py`, `dashboard/presentation.py`) — topoloji, ajanlar, olaylar
- GNS3 topoloji penceresi (kampüs + 4 OVS)
- Controller günlüğü: `logs/controller.log` içinde `LINK_FAILURE`, `PATH_ACTIVE`, `FAILBACK_COMPLETE`
- Zaman çizelgesi için `SUNUM_SON_DURUM.md` §6 tablosu

## E. Eksik olanlar
- Gerçek FAILURE canlı testinin ham günlüğü yerelde (`datasets/lldp_stall_dogrulama/events.jsonl`) ve depoya yüklenmedi; sunumda §6 tablosu kullanılır.
- Dosya kontrolü: `ml/models/` altındaki CatBoost ve XGBoost modelleri, değerlendirme raporları ve 10+6 grafik mevcut; eksik model dosyası yok.
