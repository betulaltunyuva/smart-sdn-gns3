# Aşama 10 — CatBoost v4 SHADOW: gerçek GNS3 canlı test sonuçları

Tarih: 7 Aralık 2026. Oturum: `v4live_20261207T200520Z` (4 deney: NORMAL, LOAD, CONGESTION, FAILURE; sınıf başına **1**).
Bu belge yalnızca mevcut kayıtların **çevrimdışı** analizidir: yeni deney, GNS3/Docker/Controller müdahalesi, yeniden eğitim, SMOTE, veri seti değişikliği ve Aşama 11 yoktur. Üretim: `ml/live_v4_analysis.py` → `ml/results/live_v4/ozet_canli_test_metrikleri.json`, grafikler `ml/results/v4_presentation/live_tests/`.

## 1. Özet (dürüst sonuç)
- Model, **cevap verdiği her etiketli pencerede doğruydu: 35/35, yanlış sınıf 0**. Ancak 47 etiketli pencerenin 12'sinde UNKNOWN verdi (11'i `unavailable`, 1'i düşük güven); katı doğruluk **%74,5**, kapsama %74,5.
- Dört durum da canlı ayırt edildi: LOAD 10/10, CONGESTION 10/10, FAILURE 4/4 (NORMAL 11/23; kayıp tamamen UNKNOWN).
- Bu, **sınıf başına tek deneyle** elde edildi; genelleme kanıtı değildir. %95,7 çevrimdışı BA ile doğrudan karşılaştırılamaz (§7).
- Model **SHADOW** idi; Recovery'ye hiçbir etkisi yoktu. Recovery/Failback başarısı Controller'ın başarısıdır, modelin değil.

## 2. Deney koşulları
| | |
|---|---|
| Model | `catboost_v4.cbm`, 49 özellik, UNKNOWN eşiği 0,9, `advisory_only` |
| Pencere | 5 sn; geçmiş özellikleri için ≥6 pencere (ısınma) |
| Ağ | 4 OVS + 2 Alpine; ping Alpine-1→Alpine-2 (1 pps) |
| NORMAL | 120 sn, yalnız ping |
| LOAD | `nc` TCP, `head -c 25000; sleep 0.1`, 60 sn; alınan 14,375 MB (1,92 Mbit/s); tc yok |
| CONGESTION | **aynı komut** + OVS-1 eth1 tc tbf 1 Mbit; alınan 7,4 MB (0,987 Mbit/s), tc `dropped 111` |
| FAILURE | GNS3 manuel Suspend/Resume (ISL OVS-1↔OVS-2 `a6e4:17↔ee18:4`), yük yok |
| Etiket | yalnız `marks.jsonl → annotations.csv`; ±3 sn pay. LOAD işaretleri **sonradan girildi (backfilled)**; diğerleri canlı |
| NTP | senkron (`meta.json`) |

## 3. Dört testin sonuçları
Etiketli ve etiketsiz (geçiş/ön/son) pencereler ayrı sayılmıştır.

| Deney | Pencere (toplam/etiketli) | Doğru | Yanlış | UNKNOWN (unavail/düşük güven) | Güven (doğru olanlar) | Tahmin süresi medyan/p95/maks (ms) | Ping gönd./alınan | Kayıp | RTT ort./medyan (ms) |
|---|---|---|---|---|---|---|---|---|---|
| NORMAL | 26/23 | 11 | 0 | 11 / 1 | 0,955 (0,908–0,971) | 0,03/3,08/4,84 | 120/120 | %0 | 6,9/5,3 |
| LOAD | 21/10 | 10 | 0 | 0 / 0 | 0,977 | 0,50/0,86/1,08 | 95/95 | %0 | 7,3/5,9 |
| CONGESTION | 19/10 | 10 | 0 | 0 / 0 | 0,975 | 0,76/1,58/1,73 | 95/95 | %0 | 92,8/(yük içi 145,4) |
| FAILURE | 31/4 | 4 | 0 | 0 / 0 | 0,976 | 0,73/2,75/3,71 | 150/138 | **%8 (12)** | 7,4/5,6 |
| **Toplam** | 97/47 | **35** | **0** | **11 / 1** | | 0,64/2,03/4,84 | | | |

Toplam katı doğruluk 35/47 = %74,5 (Wilson %95: 0,61–0,85; pencereler bağımlı olduğundan gerçek belirsizlik daha geniş). Cevap verdiğinde kesinlik 35/35 (alt sınır ≈0,90).
Sınıf bazlı katı başarı: NORMAL %47,8 (11/23), LOAD %100 (10/10), CONGESTION %100 (10/10), FAILURE %100 (4/4). Etiketli LOAD/CONG/FAILURE pencereleri ±3 sn payla dar tutulmuştur (10/10/4 pencere).
Controller olayları: NORMAL ve LOAD deneylerinde **planlanmamış** `LINK_DOWN` görüldü (§5); CONGESTION'da olay yok; FAILURE'da §4.

### Etiketsiz pencerelerdeki tahminler (doğruluğa katılmaz)
| Deney | Etiketsiz | Dağılım |
|---|---|---|
| NORMAL | 3 | UNKNOWN 3 (unavailable) |
| LOAD | 11 | NORMAL 2, LOAD 2, CONGESTION 1, UNKNOWN 6 |
| CONGESTION | 9 | NORMAL 4, CONGESTION 3, UNKNOWN 2 |
| FAILURE | 27 | NORMAL 18, FAILURE 4, UNKNOWN 5 |

Hepsi fiziksel olarak açıklanabilir: LOAD yük başlangıcında (13:55 penceresi, yükün 1 sn'si) CONGESTION 0,948 verdi — yük başlangıç işareti sonradan girildiği için bu bir geçiş penceresidir ama **tek kayda değer yanlış-sınıf-benzeri çıktıdır**; CONGESTION'da yük/tc bittikten hemen sonraki pencere (21:00, 0,85 sn sonrası) CONGESTION idi (geçmiş penceresi etkisi). FAILURE'daki 4 etiketsiz FAILURE penceresi fiziksel kesinti içindedir (ping kaybı 43–54 sn, bağlantı 24:24,8'e kadar kapalı). **Duraylı NORMAL durumda yanlış alarm 0.**

## 4. FAILURE deneyi — ayrıntılı değerlendirme
Zaman çizelgesi (UTC, 20:23–20:24; ping zamanı `ping_start+seq×1 sn`, ±~1 sn):
| Olay | Zaman |
|---|---|
| GNS3 Suspend komutu başladı / bitti | 38,8 / 48,9 |
| Son alınan ping (seq 31) → ilk kaybolan (seq 32) | 42,0 → **43,0** (tahmini fiziksel kopma ≈42–43) |
| Model: pencere 40–45 | NORMAL 0,638 → UNKNOWN (P(FAILURE)=0,29: erken ipucu) |
| **Model ilk FAILURE** (pencere 45–50, 0,951) | tahmin 20:23:50 |
| Controller `LINK_DOWN`/`LINK_FAILURE`/`ALTERNATIVE_PATH` | 54,462 |
| `FLOW_INSTALL_START` → **`PATH_ACTIVE`** | 54,463 → 54,467 |
| Son kaybolan ping (seq 43) | 54,0 |
| `LINK_UP`/`PORT_RECOVERED` → `FAILBACK_PENDING` | 24:24,817 |
| `FAILBACK_START` → **`FAILBACK_COMPLETE`** | 24:39,466 → 24:39,469 |

**1. Arıza ne kadar sonra tespit edildi?** Model ≈**7 sn** (±1) sonra (ilk kayıp ping 43,0 → tahmin 50); bu, Controller'ın `LINK_DOWN`'undan ≈**4,5 sn önce**. Controller kopmayı ilk kayıp pingten ≈**11,5 sn** sonra gördü. Asıl gecikme modelde değil Controller'ın kopma algısındadır (bu deneyin nedenini kanıtlayamıyoruz; LLDP zaman aşımı olasıdır). Not: 5 sn pencere ve saniye çözünürlüklü `predicted_at` yüzünden ±1 sn belirsizlik var; fiziksel kopma zamanını yalnız ping aralığı verir (Suspend süresi 10 sn).
**2. Arıza öncesi FAILURE tahmini?** Hayır. Kopmadan önce 8 pencere NORMAL/UNKNOWN (düşük güven NORMAL 0,89 bir kez). Pencere 40–45 (kopma içinde) FAILURE olasılığı 0,29.
**3. NORMAL'e dönüş:** Son FAILURE penceresi 20–25 (tahmin 24:25). Ham etiket NORMAL'e `LINK_UP`'tan 5,2 sn sonra döndü (güven 0,557, UNKNOWN); eşiği (≥0,9) aşan ilk NORMAL pencere 40–45 (**LINK_UP'tan ≈20 sn, FAILBACK_COMPLETE'ten ≈5,5 sn sonra**). Arada 3 pencere UNKNOWN (0,557/0,877/0,892): 15 sn'lik geçmiş özellikleri hâlâ arıza dönemini içeriyor. Yani kararlı NORMAL kararı yaklaşık 20 sn gecikmeli.
**4. `PATH_ACTIVE` ve `FAILBACK_COMPLETE` gerçekleşti mi?** Evet; ikisi de olay günlüğünde var (`PATH_ACTIVE` 8 akış, yol `ee18→c2e2→2ee9→a6e4`; `FAILBACK_COMPLETE` 24:39,469; ayrıca `FAILBACK_PENDING` kararlılık beklemesi). Bunlar Controller'ın kendi log satırlarından türetilmiş olaylardır. **Bu olaylar `ml/live_shadow_report.py`'nin `keep` listesinde olmadığı için `report.txt`'te görünmüyordu**; kaynak `datasets/manual_runs/_raw/v4live_20261207T200520Z.events.jsonl`.
**5. Alternatif yol aktif mi kanıtlanıyor?** Güçlü dolaylı kanıt: doğrudan ISL kapalıyken (54,5 → 24:24,8) 30 ping'in **30'u alındı**, kayıp `PATH_ACTIVE` ile bitti (PATH_ACTIVE sonrası kayıp 0); RTT medyanı 4,9 → 8,2 ms (daha uzun, 3 sekmeli yolla uyumlu), failback sonrası 4,8 ms. **Eksik:** alternatif yol portlarında paket/bayt sayacı yok, pcap yok → trafiğin hangi portlardan geçtiği doğrudan gösterilemez.
**6. Recovery paket kaybını azalttı mı?** Bu deneyden **nicel olarak söylenemez**: Recovery'siz karşı deney yok. Gözlenen: 12 ardışık ping (≈12 sn) kayıp, ardından kesintisiz bağlantı, failback sırasında da 0 kayıp (1 pps; <1 sn kesinti görünmez). Doğrudan bağlantı ≈100 sn kapalıydı; yeniden yönlendirme olmasa bağlantının bu sürede kesik kalması beklenirdi — bu **çıkarımdır, ölçüm değil**. Kayıp, Recovery'nin yavaşlığından değil Controller'ın kopmayı geç algılamasından gelir. Ayrıca model bu sürece katılmadı.
**7. Kural onaylı 6 pencerede 2 uyuşmazlık:** `rule_confirmed_failure` = o an Controller'da arızalı port/bağlantı var mı (`agents/anomaly_agent.py:134`), pencere ise 5 sn'lik ve geçmişli. (a) Pencere 45–50 (tahmin 23:50): kural **henüz onaylı değil** (`LINK_DOWN` 54,46'da), model FAILURE (0,951) → model kuraldan ≈4,5 sn önde; fiziksel olarak model haklı (ping 43'ten beri kayıp). (b) Pencere 20–25 (tahmin 24:25): kural `LINK_UP` 24:24,8 ile **çoktan temizlenmiş**, model FAILURE (0,977); pencerenin 4,8 sn'si kopukluk. İkisi de **zaman hizalama farkıdır, model hatası değil**; "agree=false" bir hata ölçüsü olarak kullanılmamalı.

## 5. Planlanmamış topoloji olayları ve eksik pencereler (UNKNOWN'un nedeni)
- **UNKNOWN nedeni — `unavailable` (19 pencere: NORMAL 14, LOAD 5):** hepsi `gecmis_penceresi_yetersiz(ısınma)`. Biri ilk ısınma (20:06:40–20:07:05). Geri kalanlar, oturum günlüğünde **tam bir 5 sn'lik pencerenin hiç üretilmediği** üç yerden sonra 6 pencere süren geçmiş boşluğu: 20:07:45, 20:08:45 ve 20:15:05 pencereleri yok. Pencerenin neden üretilmediği **kanıtlanamadı** (`controller.log` satırları zaman damgasız; port metrik boşluğu varsayılan neden). Bu, NORMAL'in 11 etiketli penceresini kaybettirdi: eksik pencere sonrası 30 sn model devre dışı.
- **UNKNOWN nedeni — düşük güven (9 pencere):** ham etiket çoğunlukla doğru (NORMAL 0,557–0,892 geçiş), tek etiketli örnek NORMAL 0,792 (ham etiket doğru).
- **Planlanmamış `LINK_DOWN`:** NORMAL deneyinde 20:08:54,236 (tek bağlantı, **28 ms**, ardından `ALTERNATIVE_PATH`); LOAD deneyinde yük bittikten sonra 20:15:14,27 (**4 ISL bağlantısı aynı anda**, 0,87 sn, `NO_ALTERNATIVE_PATH`×3). İkisi de bir önceki "eksik pencere"den ≈9 sn sonra — ilişki var gibi ama **kanıtlanmadı** (olası denetleyici/ana makine takılması). Ping kaybı oluşmadı (1 pps). Bu 28 ms'lik olay etiketli NORMAL aralığının (20:07:08–20:09:19) içine düşer; etiket "arıza yok" varsayar, yani NORMAL etiketi küçük bir kusur taşır (ping kaybı 0). 20:08:50 sonrası pencereler zaten unavailable olduğundan modelin bu sahte kopmalara tepkisi **ölçülemedi**.
- Bu olay deseni, batch4'te bulunan ≈0,93 sn'lik açıklanamayan `LINK_DOWN` ile tutarlıdır: kural tabanlı FAILURE onayının da sahte tetiklenebileceğini gösterir.

## 6. LOAD/CONGESTION ayrımı gerçekten tıkanıklığa mı dayanıyor?
Bu testte **önceki veri setinin en önemli eksiği kısmen giderildi**: LOAD ve CONGESTION **aynı komutla** yapıldı; tek değişken tc 1 Mbit. CONGESTION'da fiziksel tıkanıklık kanıtı var: goodput 0,987 Mbit/s (sınıra yapışık; teklif ≈2 Mbit/s), tc `dropped 111`, ping RTT medyanı yük içinde 145 ms (LOAD'da 6,4 ms; yük dışı 5,5 ms). Model bu iki durumu 0,97+ güvenle ayırdı.
Ancak: tek çift, tek oran, tek üretici; eğitim verisi de aynı üretici/aynı laboratuvar/aynı gün (bağımsız genelleme değil); modelin paket boyutuna bağımlılığı (§8) canlıda **ayrıştırılamadı** (canlı özellikler günlüğe yazılmadı, yeniden eğitim yasak). Dolayısıyla "gerçek tıkanıklığı tanıdı" demek için fazla erken; "tc ile sınırlanan bu senaryoda LOAD'dan ayırdı" doğrudur.

## 7. Çevrimdışı değerlendirme ile tutarlılık ve %95,7 CV sınırlılıkları
Çevrimdışı (579 gözlem, LOGO): NORMAL recall 1,00, LOAD 0,98, CONG 0,95, FAILURE 0,91 (precision 1,0). Canlı: cevap verilen tüm pencereler doğru, LOAD/CONG/FAILURE 1,00 — **yön olarak tutarlı**, ama:
- %95,7 (P2) / %95,9 (LOGO), 37 bağımsız grup üzerinden **bakılmamış gruplarda** ölçülür; ancak gruplar aynı laboratuvar, aynı üretici ve çoğunlukla aynı iki gün; katlar arası std ≈0,07 (bazı katlarda 0,79–0,82).
- NORMAL yalnız 5 grup (%48 gözlem); canlı NORMAL'in kapsaması çevrimdışı hesapta yok (çevrimdışıda UNKNOWN yok, ısınma/geçmiş boşluğu sorunu görünmez).
- Canlı doğruluk **UNKNOWN'u** da içerir (%74,5); çevrimdışı hesapta UNKNOWN eşiği yoktur. Pencereler bağımlı; 4 bağımsız deney.
- FAILURE canlı testi **yüksüz** ve tek arıza noktasında; çevrimdışı zayıf nokta (yük altında FAILURE, tek deney) **hiç sınanmadı**.

## 8. Paket boyutu bağımlılığı
Çevrimdışı: paket boyutu çıkarılınca BA 0,957→0,872 (CatBoost), LOAD–CONG karışması %0→%17; kategori önemi %38,9. Canlıda bu bağımlılık **ne doğrulandı ne çürütüldü**: model yeniden eğitilmedi ve canlı özellik değerleri günlüğe yazılmadığından özellik bazlı inceleme yapılamadı. LOAD ve CONGESTION aynı komutla çalıştığı için "farklı üretici" açıklaması bu çiftte elendi; paket boyutunun tc'nin ürettiği yeniden iletim/ACK farkı olması makul ama kanıtsızdır.

## 9. Gecikme
`_predict()`: medyan 0,64 ms, p95 2,03 ms, maks 4,84 ms (97 pencere) — gerçek zamanlı için sorun değil. **Ölçülmeyen:** özellik hesaplama süresi. Gerçek tespit gecikmesi pencereye bağlı: ≈7 sn (FAILURE), kararlı NORMAL'e dönüş ≈20 sn.

## 10. Güçlü / zayıf yönler
**Güçlü:** cevap verdiğinde 35/35 doğru; sabit durumda yanlış alarm yok; FAILURE'ı Controller'dan ≈4,5 sn önce (ipucu 0,29 ile) gördü; LOAD/CONG ayrımı aynı komutla; gecikme <5 ms; güven değerleri ≥0,97.
**Zayıf:** (1) kapsama %74,5, unavailable geçmiş boşlukları; (2) toparlanmada ≈20 sn UNKNOWN kuyruğu; (3) tek deney/sınıf; (4) yük altında FAILURE sınanmadı; (5) sahte `LINK_DOWN`'larda davranış ölçülemedi; (6) paket boyutu bağımlılığı çözülmedi; (7) ground truth: LOAD işaretleri sonradan girildi, ping zamanı tahmini; (8) alternatif yol sayaç kanıtı yok.

## 11. Kanıtlanmayanlar (başarı sayılmadı)
- "Recovery paket kaybını X oranında azalttı": karşı deney yok.
- "Alternatif yol belirli portlardan geçti": sayaç/pcap yok.
- "Model sahte link kopmasında yanlış alarm vermiyor": o pencereler unavailable.
- "CatBoost gerçek tıkanıklığı genel olarak tanır": tek çift.
- "Gerçek zamanlı üretime hazır": hayır; SHADOW/gözlem aracıdır.

## 12. Gerçekten gerekli kalan işler
1. **Eksik pencere / unavailable kök nedeni**: zaman damgalı Controller günlüğü + pencere üretim sayacı; mümkünse geçmiş boşluğunda kısmi tahmin yerine tanılama.
2. **Canlı özellik günlüğü** (49 özellik/pencere) — paket boyutu bağımlılığını canlıda inceleyebilmek için.
3. **Tekrarlar**: sınıf başına ≥3–5 bağımsız canlı deney, özellikle yük altında FAILURE, farklı bağlantılar, LOAD/CONG için ikinci üretici (UDP) ve farklı tc oranları (v5 planı).
4. **Zaman damgalı ping/paket kaydı** ve alternatif yol port sayaçları (recovery faydası için karşı deneyli ölçüm).
5. **Sahte `LINK_DOWN` nedeni** ve modelin bu olaylara tepkisinin ölçümü.
6. Toparlanma gecikmesi (UNKNOWN kuyruğu) için eşik/geçmiş stratejisinin **yeni veride** değerlendirilmesi (bu çalışmada değiştirilmedi).
