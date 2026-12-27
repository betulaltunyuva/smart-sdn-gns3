# Smart SDN (GNS3) — Sunum Son Durumu (27 Aralık 2026)

Bu belge yalnızca depodaki dosyalarla ve canlı testlerde doğrulanmış sonuçlarla yazıldı. Teknik geliştirme kapatıldı; bundan sonrası sunum hazırlığıdır.

## 1. Projenin amacı
GNS3 üzerinde (4 Open vSwitch + 2 Alpine host, OpenFlow 1.3) çalışan, OS-Ken tabanlı bir SDN denetleyicisi: bağlantı arızasını algılar, alternatif yol kurar (Recovery), bağlantı geri gelince eski yola döner (Failback). Üzerine, port sayaçlarından ağ durumunu (NORMAL / LOAD / CONGESTION / FAILURE) sınıflandıran bir ML ajanı eklendi. ML ajanı **SHADOW** modundadır: yalnızca gözlemler ve tahmin yazar, ağa hiçbir komut göndermez.

## 2. Dört ajanın görevleri (aynı süreçte, EventBus üzerinden)
| Ajan | Görev |
|---|---|
| MonitoringAgent | OpenFlow port istatistiklerini toplar, port başına hız/paket/hata ölçümlerini üretir; topoloji kaybını `LINK_DOWN`/`LINK_UP` olarak yayınlar |
| FailureDetectionAgent | `LINK_DOWN` → `LINK_FAILURE`; port sağlığını (HEALTHY/DEGRADED/FAILED) izler |
| RoutingAgent | Canlı topoloji grafı (networkx) üzerinde alternatif yol hesaplar |
| RecoveryAgent | Alternatif yola flow kurar (`PATH_ACTIVE`); bağlantı 10 sn kararlı kalırsa yalnızca kendi flowlarını silip normal yola döner (`FAILBACK_COMPLETE`) |

Ek: CatBoost AI Agent ayrı bir süreçtir (SHADOW). LLDP duraksama koruması (`utils/link_stall_guard.py`) Controller içinde çalışır.

## 3. Veri seti (ADAY, FINAL değil)
`datasets/stage10_ag_duzeyi_v4_batch4_ozellikli_aday.csv` — 579 gözlem (5 sn pencere), 42 deney kimliği, 37 bağımsız grup, 6 gün. Dosya, grup haritası ve raporlarıyla birlikte depodadır (özet: `ml/results/v4_models/dataset_info.json`).

| Sınıf | Gözlem | Bağımsız grup |
|---|---|---|
| NORMAL | 280 | 5 |
| CONGESTION | 117 | 12 |
| LOAD | 95 | 12 |
| FAILURE | 87 | 14 |

Veri dengelenmedi, çoğaltılmadı, eksikler uydurulmadı. Etkin örnek sayısı 579 değil, 37 gruptur; NORMAL yalnız 3 günden gelir (6–7 Aralık'ta NORMAL yok).

## 4. Kullanılan ML modelleri
CatBoost (200 iterasyon, derinlik 4), XGBoost (150 ağaç), Random Forest (v4 verisinde aynı protokolle yeniden eğitilmiş referans). 49 özellik (8 temel + 41 iki-uç tutarsızlığı, paket boyutu, geçmiş pencere vb.). TCN eğitilmedi. Canlı ajanda kullanılan: `ml/models/catboost_v4.cbm` (eşik 0,9; altında `UNKNOWN`).

## 5. Doğrulanmış başarı sonuçları (grup bazlı doğrulama; satır bazlı rastgele bölme kullanılmadı)
Kaynak: `ml/ASAMA10_GELISMIS_MODEL_KARSILASTIRMASI.md`, `ml/results/v4_models/analysis.json`.

| Model | 5×5 grup CV BA / F1 | Leave-One-Group-Out BA / F1 | Leave-One-Day-Out BA / F1 |
|---|---|---|---|
| CatBoost | 0,957 / 0,962 | 0,959 / 0,965 | 0,965 / 0,971 |
| XGBoost | 0,952 / 0,953 | 0,950 / 0,953 | 0,960 / 0,962 |
| Random Forest (v4) | 0,955 / 0,962 | 0,955 / 0,962 | — |

CatBoost sınıf bazlı recall (LOGO): NORMAL 1,00 · LOAD 0,98 · CONGESTION 0,95 · FAILURE 0,91; FAILURE precision 1,00 (yanlış FAILURE alarmı yok). Tek satır tahmin gecikmesi ≈2,6 ms (CatBoost), ≈2,9 ms (XGBoost).
**Önemli:** üç model arasındaki fark kat std'sinin (≈0,07) çok altında; modeller istatistiksel olarak ayırt edilemez, "CatBoost üstündür" denmemeli.

## 6. Gerçek FAILURE → Recovery → Failback zaman çizelgesi
**En güncel canlı sonuç (27 Aralık 2026):** 3 planlı ve 1 ek döngünün dördü de tamamlandı. Planlı tekrarlarda ortalama algılama 12,2 sn, `LINK_DOWN → PATH_ACTIVE` 5,5 ms, kayıp 12/150 ping. Tablolar ve grafikler: `deneyler/son_canli_dogrulama_20261227/`.

**Kampüs entegrasyonu (27 Aralık 2026):** Kampüsün iki dağıtım anahtarı artık SDN omurgası üzerinden haberleşir. Tek kampüs deneyinde (WEB-SERVER → ADMIN-PC1) trafik alternatif yola geçti ve geri döndü: algılama 14,5 sn, `PATH_ACTIVE` 50,6 ms (28 cihaz çifti), kayıp 14/150 ping. Ayrıntı: `deneyler/kampus_entegrasyon/README.md`.

Ayrıntılı örnek (8 Aralık 2026, UTC; OVS-1 ↔ OVS-2 bağlantısına GNS3'te elle Suspend/Resume; ham günlük yerelde `datasets/lldp_stall_dogrulama/events.jsonl`, depoya yüklenmedi):

| Saat | Olay |
|---|---|
| 10:17:11,8 | Suspend işareti (operatör) |
| 10:17:30,108 | `LINK_DOWN` → `LINK_FAILURE` → `ALTERNATIVE_PATH` → `PATH_ACTIVE` (1–2 ms içinde) |
| 10:17:44,4 | Resume işareti |
| 10:17:49,648 | `LINK_UP`, `FAILBACK_PENDING` (10 sn kararlılık) |
| 10:18:00,117 | `FAILBACK_START` → `FAILBACK_COMPLETE` |
| 10:18:43,685 | `CONTROLLER_STALL` (8,2 sn): 4 bağlantı ertelendi, 4'ü de LLDP ile doğrulanıp bastırıldı (`LINK_STALL_SUPPRESSED`); sahte `LINK_DOWN` yok |

Ping 130 gönderildi, 118 alındı; 12 ardışık kayıp, yol değişiminde sona erdi. Topoloji test sonunda 4 switch / 4 bağlantı / 2 host. Duraksama, arıza döngüsü bittikten 43 sn sonra olduğu için algılamayı etkilemedi. Gecikme: gerçek kesintiden `LINK_DOWN`'a ≈10 sn (OS-Ken `LINK_TIMEOUT`) + operatör gecikmesi.

**LLDP koruması:** 8 Aralık 09:53 UTC'deki bir deneyde ≈14 sn'lik sistem duraksaması 4 sağlam bağlantıyı 12 ms içinde silmiş, topoloji 0'a düşmüştü (sahte arıza). Kök neden: OS-Ken'in 10 sn LLDP zaman aşımı + duraksama (kanıt: toplama boşluğu, LLDP yaşları, `rtkit` günlüğü). Koruma zaman aşımını uzatmaz; yalnızca duraksama sonrası silmeyi 4 sn LLDP ile doğrular, doğrulanmazsa normal arıza olarak işler. Canlı doğrulama: 11 sn'lik Controller duraksamasında `CONTROLLER_STALL=1`, `LINK_STALL_SUPPRESSED=4`, sahte `LINK_DOWN=0`.

## 7. Canlı AI Agent sonuçları (CatBoost SHADOW, 7 Aralık, 4 test)
Kaynak: `ml/results/live_v4/ozet_canli_test_metrikleri.json`, `ml/ASAMA10_CATBOOST_CANLI_TEST_SONUCLARI.md`.
- Etiketli 47 pencere: 35 doğru, **0 yanlış**, 12 `UNKNOWN` (11'i ısınma/geçmiş pencere yetersiz, 1'i düşük güven). Cevap verdiği pencerelerde kesinlik 1,00; kapsama %74,5 (Wilson %95: 0,61–0,85).
- LOAD 10/10, CONGESTION 10/10, FAILURE 4/4 etiketli pencere doğru; NORMAL 11/23 doğru, kalan 12'si `UNKNOWN`.
- Model çıkarım süresi: medyan 0,64 ms, p95 2,0 ms.
- Doğru sayılar küçük örneklemlerdir (FAILURE için yalnız 4 pencere).
- 8 Aralık'ta yük altındaki FAILURE deneylerinde CatBoost'un 4 FAILURE penceresinin 3'ünde FAILURE tahmin ettiği bildirildi; o deney sahte arıza nedeniyle karantinada olduğundan **doğrulanmış sonuç olarak sayılmaz** ve veri setine eklenmedi.

## 8. Sunumda gösterilecek dosyalar
Bkz. `SUNUM_DOSYALARI.md`.

## 9. Çözülmemiş sınırlılıklar (dürüst liste)
1. Veri seti aday: 579 gözlem ama yalnız 37 bağımsız grup; NORMAL 5 grup, belirli günlerde.
2. LOAD–CONGESTION ayrımı büyük ölçüde paket boyutuna dayanıyor (yalnız 4 paket boyutu özelliği BA 0,969; paket boyutsuz 0,79). Gerçek congestion tanıma yeteneği kanıtlanmadı; farklı trafik üreticileriyle test edilmedi.
3. Yük altında FAILURE veri setinde yalnız 1 deney; modelin onu kaçırması (7 gözlem) FAILURE recall'ünü 0,91'e çekiyor. Genellenebilirlik kanıtlanmadı. Yeni yük altı FAILURE deneyleri karantinada, veri setine girmedi.
4. Modeller arası fark istatistiksel olarak anlamlı değil.
5. Canlı AI testleri küçük (47 etiketli pencere); ısınma döneminde `UNKNOWN`.
6. Arıza algılama gecikmesi ≈10–15 sn (OS-Ken LLDP zaman aşımı); ≈12 ping kaybı. Koruma yalnızca duraksama sonrası ≤4 sn ek gecikme getirir.
7. Duraksamanın nedeni (VM donması mı, CPU açlığı mı) kanıtlanmadı; koruma 1 yapay (SIGSTOP) ve 1 doğal duraksamada doğrulandı. Koruma sonrası uzun FAILURE deneyi tekrarlanmadı.
8. AI Agent yalnızca SHADOW; otomatik müdahale yok.
9. AI Agent'taki arıza bayrağı düzeltmesi yalnızca offline testlerle doğrulandı; canlı denemede Controller yeniden başlamadı.
10. Kampüs failover'ı tek deneydir; kampüsü omurgaya bağlayan iki kablonun yedeği yoktur. AI modeli kampüs trafiğiyle eğitilmedi ve arızasız kampüs ping'inde `UNKNOWN` verdi.
11. Depoya yüklenmeyenler (yerelde): ham deney günlükleri, karantina verileri, önceki aday CSV'ler ve `ml/` altındaki bazı analiz betikleri.
