# Aşama 10 — Canlı UNKNOWN / eksik 5 sn'lik pencere: kök neden ve düzeltme

Tarih: 7 Aralık 2026. Yalnızca çevrimdışı analiz ve kod: yeni deney, GNS3/Docker müdahalesi, Controller yeniden başlatma, model eğitimi/değişikliği, veri seti değişikliği, SMOTE, Aşama 11 **yok**. UNKNOWN eşiği 0,9 **değiştirilmedi**.
Araçlar: `ml/analyze_live_gaps.py` → `ml/results/live_v4/eksik_pencere_analizi.json`; testler `ml/tests/test_live_continuity_v4.py`.

## 1. Sonuç (kısa)
- **Kesin neden bulundu:** Eksik pencereler kod hatası değil, **ana makine/VM düzeyinde ≈9 sn'lik donmalardır** (VirtualBox altında çalışan `ubuntu-sdn`; `systemd-detect-virt` = `oracle`). Donma sırasında hiçbir süreç (AI Agent dahil) çalışmadı; 5 sn'lik kovalarda ölçüm alınmadı.
- Her donma = **1 kayıp kova + 6 pencere "geçmiş eksik" (≈35 sn tahminsiz)**. 12 UNKNOWN etiketli pencerenin **11'i** bundan, **1'i** düşük güvenden (0,792<0,9).
- 6 pencerelik ardıl **yapısaldır** (eğitimdeki geriye bakış `HIST=6`); bunu azaltmak yeniden eğitim gerektirir (yasak). Eksik ölçüm uydurulmadı.
- Kod değişikliği (minimum, SHADOW güvenli): eksik kovalar artık **sessizce kaybolmuyor**, neden etiketi doğru (ısınma ≠ veri boşluğu), geç kapanan pencere işaretleniyor. Tahmin/özellik/eşik **değişmedi**.

## 2. Kanıt zinciri
**(a) Tahmin günlüğü** (`logs/ai_predictions_v4_v4live_20261207T200520Z.jsonl`, 385 pencere): `predicted_at − window_start` 379 pencerede 5, 3'ünde 6 sn; **tam 3 pencerede 14 sn**:
| Pencere | Kapandığı an | Eksik kova |
|---|---|---|
| 20:07:40 | 20:07:54 | 20:07:45 |
| 20:08:40 | 20:08:54 | 20:08:45 |
| 20:15:00 | 20:15:14 | 20:15:05 |

Yani ≈9 sn boyunca AI sürecinde **ne PORT_METRICS ne de kendi 1 sn'lik zamanlayıcısı** çalıştı (aksi halde pencere 5 sn'de kapanırdı). Bu, yalnızca veri yolunun değil **tüm sürecin** durduğunu gösterir.
**(b) Çekirdek (journald, yerel saat = UTC+3):** `23:07:54 kernel: clocksource: Long readout interval, skipping watchdog check: cs_nsec: 9279592343` (**9,28 sn**'lik okuma aralığı = konuk makinenin 9,28 sn çalışmaması) ve `rtkit-daemon: The canary thread is apparently starving` — **23:07:54, 23:08:54, 23:15:14** = 20:07:54, 20:08:54, 20:15:14 UTC; yani üç pencere gecikmesinin bittiği saniyeyle birebir. Sorgulanan aralıkta (23:06–23:41) başka kayıt yok. Komut: `journalctl --no-pager --since "2026-12-07 23:06" --until "23:41" | grep -iE "canary|Long readout"`.
**(c) Controller olay günlüğü:** `LINK_DOWN` 20:08:54,236 (28 ms sonra `LINK_UP`) ve 20:15:14,271 (4 bağlantı, 0,87 sn) — donmanın bittiği saniye. Donma sırasında LLDP işlenemediği için bağlantılar zaman aşımına uğrayıp hemen yeniden öğrenildi. (20:07:54'te bağlantı olayı yok: aynı donma sürdü ama LLDP süresini aşmamış olabilir; bu ayrıntı kanıtlanmadı.) Önceki oturumda "nedeni bilinmiyor" denen 17:00:13 UTC'deki ≈0,93 sn'lik `LINK_DOWN` da journald'de 20:00:13 (+03) `canary starving` + `Long readout interval 8,66 sn` ile **aynı olay sınıfı**. Önceki önyüklemelerde de benzer kayıtlar var (20:58, 21:03, 21:26 +03).
**(d) Controller'ın kendisi donmadı gibi görünüyor:** periyodik topoloji anlık görüntüleri `TIMER_TICK`'e bağlıdır (`utils/event_journal.py`); 20:08:39 → 20:09:59 aralığı (80,047 s = 16×5,003) tick ızgarasının donma anından (20:08:45–54) sonra kaymadığını gösteriyor. Ancak donma konuk makinenin tamamını durdurduysa bu bir çelişki olur; bu nedenle donmanın Controller'daki tam etkisi (tick/yanıt gecikmesi) **kesin değildir**. Kesin olan: AI sürecinde 3 pencerelik 9 sn'lik duraksama ve çekirdek/rtkit kayıtlarının aynı anlar.
**(e) Kod yolları elendi:** (i) Monitoring Agent her poll'da (`STATS_INTERVAL=5`) tüm portları yayınlıyor; `controller.log` poll sayıları anahtarlar arası tutarlı (75/75/75/75 ve 104×4; beklenen 75,97 ve 103,99) — poll kaybı yok. (ii) EventBus/AI köprüsü: AI donukken datagramlar soket tamponunda bekler ve süreç dönünce işlenir; köprünün `dropped` sayacı kaydedilmediği için tampon taşması **ölçülemedi** (olası değil: 9 sn ≈ 2 poll ≈ 60 KB). (iii) Geçmiş tamponu: sıfırlanma yok — `StreamingV4Features._panel` yalnızca 12 kovadan eskiyi budar; boşluk sonrası geçmiş özellikleri doğal olarak NaN (eğitimle aynı kural). (iv) Port<50 kuralı yalnızca eksik porta bağlı pencereyi düşürür; `controller.log`'da poll başına 59 port vardı (233 tam döngü).
**(f) Geçmiş veride de var:** kayıtlı port akışlarında 5,9–14,9 sn'lik poll boşlukları (örn. `v4_fail_new_t2`, `v4b_load_2`); toplam 447 kovada 4 eksik (≈%1); canlı oturumda 3/≈385 (≈%0,8).

## 3. 12 UNKNOWN pencere (NORMAL, etiketli)
| Pencere (UTC) | Durum | Neden |
|---|---|---|
| 20:07:50 … 20:08:15 (6) | unavailable | 20:07:45 kovası eksik → 6 pencere geçmiş eksik |
| 20:08:25 (1) | ok, UNKNOWN | **düşük güven**: ham etiket NORMAL 0,792 < 0,9 (veri eksik değil; model tahmini var, karar UNKNOWN) |
| 20:08:50 … 20:09:10 (5) | unavailable | 20:08:45 kovası eksik → geçmiş eksik (6. pencere 20:09:15 etiketsiz) |

Kayma: planlı pencerelerde tahmin 5–6 sn'de çıktı; donmadan etkilenen 3 pencere 14 sn'de. Geçmiş tamponu "gereksiz" sıfırlanmıyor; bekleme zorunlu (HIST=6). Eşik düşürülmedi; 0,792'lik pencere UNKNOWN kalır.

## 4. Değiştirilen dosyalar
| Dosya | Değişiklik |
|---|---|
| `ml/live_v4_features.py` | (1) iki pencere arasındaki **eksik kovalar** için `status=unavailable`, `reason="olcum_yok(5sn_icinde_yeterli_PORT_METRICS_alinmadi)"` satırı (özellik/tahmin yok); (2) geçmiş eksikse neden `ısınma` yerine akış ortasındaysa `veri_boslugu:eksik=HH:MM:SS,...`; (3) `missing_buckets` sayacı. Özellik değerleri/hesabı değişmedi. |
| `agents/anomaly_agent_v4.py` | Her satıra `emission_delay_s` (pencere kapanışı → tahmin anı); >3 sn ise `GECIKMELI_PENCERE` uyarısı (yalnız log). Karar/eşik/SHADOW kodu değişmedi. |
| `ml/live_shadow_report.py` | Olay listesine `PATH_ACTIVE`, `FAILBACK_*`, `FLOW_INSTALL_START`, `NO_ALTERNATIVE_PATH` eklendi (rapor eksikti). |
| `ml/tests/test_live_continuity_v4.py` (yeni) | 6 test. |
| `ml/analyze_live_gaps.py` (yeni) | Bu analiz. |
Dokunulmadı: Controller, Routing/Recovery, EventBus, AI köprüsü, modeller, veri setleri, eşik. Önceden değişmiş ilgisiz dosyalar (`controller/sdn_controller.py`, `utils/dataset_collector.py`, `utils/observability.py` vb.) korundu, commit edilmedi.

## 5. Testler (çevrimdışı)
- `ml/tests`: **86 geçti** (80 eski + 6 yeni; eski testler 579/579 eğitim-canlı özellik eşdeğerliği, SHADOW gözlem-yalnızlığı, model hatasında tahmin uydurmama, şema uyuşmazlığında devre dışı kalma dahil). Kök `tests`: **228 geçti**.
- Yeni testler: kesintisiz akışta boşluk satırı yok ve yalnız 6 pencerelik ısınma; 1 kova eksik → tam 1 `olcum_yok` satırı, ardından **tam 6** `veri_boslugu` pencere, 7.'de tahmin (canlıdaki 6+1 ile aynı); port<50 pencere artık sessiz değil; eksik/geçmişsiz pencerede model **hiç çağrılmıyor** (çağrı sayısı = `ok` sayısı); 9 sn'lik gecikmede `emission_delay_s≥9` + uyarı, normalde <1,5 sn; boşluklu akışta Routing/Recovery olayı yok.
- **Geriye dönük yeniden geçirme** (yalnızca özellik üretici; model çağrılmadı; kayıtsız tahmin gösterilmedi): 16 kayıtlı gerçek port akışından 14'ü kesintisiz (6 ısınma + ok); `v4_fail_new_t2` 1 kayıp kova (17:33:15) + 2 `veri_boslugu`; `v4b_load_2` 3 kayıp kova (20:03:35, 20:03:40, 20:04:40) + 10 `veri_boslugu`. Eski yöntem bunları sessizce atlıyordu.
- Canlı oturumun tahminleri **yeniden hesaplanmadı**: ham PORT_METRICS kaydı yok; yalnızca günlükteki kayıtlı satırlar kullanıldı.

## 6. Yanıtlar
1. **Kesin neden bulundu mu?** Evet (yüksek güvenle; aynı saniyelerde üç bağımsız kaynak): VM/ana makine donmaları (çekirdek `Long readout interval` 9,28 sn + rtkit `canary starving` + AI günlüğündeki 14 sn'lik pencereler, aynı saniyelerde). Donmanın hipervizör tarafındaki sebebi (ana makine CPU/IO/güç yönetimi) bu makineden **doğrulanamaz**.
2. **Eksik 5 sn'lik pencereler:** donma sırasında süreç çalışmadığı için o kovada ölçüm alınmadı.
3. **Değişen dosyalar:** §4.
4. **Düzeltildi mi?** Kısmen. Görünürlük, neden etiketi ve tanılama düzeldi; **donmanın kendisi ve ardındaki 6 pencerelik UNKNOWN düzeltilemez** (ortam; ve yeniden eğitimsiz yapısal).
5. **Başarılı testler:** §5.
6. **Gerçek GNS3'te yeniden doğrulama?** Evet, **bir kez**: yeni satırların (`olcum_yok`, `veri_boslugu`, `emission_delay_s`) canlı süreçte (AI Agent yeniden başlatılarak) görülmesi. Donmayı isteyerek üretemeyiz; sentetik testler yeterli kanıt, canlı doğrulama doğal bir donmada gelir. Bu çalışmada canlı sistem başlatılmadı.
7. **Yeni deneylere hazır mıyız?** Kod açısından evet; **ortam açısından koşullu**: bu VM'de donma ≈8 dk'da 3 kez (bu önyüklemede) görüldü; her deney şunu içermeli: (i) deney öncesi/sonrası `journalctl ... | grep -iE "canary|Long readout"`; (ii) donma çakışan pencereleri etiketli analizden **çıkarma** (özellikle FAILURE/CONGESTION); (iii) `LINK_DOWN` olaylarının donma anına denk gelip gelmediğini kontrol etme. Önerilen ana makine tarafı kontrolleri (doğrulanmadı): VirtualBox'a ayrılan CPU/RAM, ana makine güç/CPU kısıtlaması, çalışırken ağır başka iş yükü.
