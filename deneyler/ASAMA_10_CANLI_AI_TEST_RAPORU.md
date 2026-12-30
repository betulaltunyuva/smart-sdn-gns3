# Aşama 10 — Canlı AI Agent Testi (SHADOW modu) Raporu

Tarih: 1 Aralık 2026 (19:34–19:50 UTC; yerel saat UTC+3: 22:34–22:50)
Durum: **Aşama 10.7 canlı testi yapıldı; 10.8 (bu rapor) tamamlandı.** Bu rapordaki sayılar yalnızca mevcut kayıtlardan yeniden hesaplanmıştır; **yeni deney yapılmamıştır.**

> **Okuma uyarısı.** Dört deney tek bir kısa oturumda (≈15 dk), tek ağda, her durum için **bir** tekrarla yapılmıştır. Aşağıdaki pencere sayıları (12, 13, 26 …) modelin genel doğruluğu **değildir**; yalnızca "ajan bu deneme sırasında ne gösterdi" kaydıdır. Modelin genelleme başarımı için tek geçerli kaynak grup-doğrulamalı çevrimdışı değerlendirmedir (`ml/README.md`).

## 1. Deneylerin amacı
Çevrimdışı eğitilen anomali modelinin (Aşama 10.5) ve SHADOW entegrasyonunun (10.6) **gerçek GNS3 ağında**, Controller'ı etkilemeden çalışıp çalışmadığını göstermek; NORMAL, LOAD, FAILURE ve CONGESTION durumlarında ajanın çıktısını ağda ölçülen etkilerle yan yana koymak. Amaç performans kanıtı değil, **uçtan uca işleyişin (olay → köprü → özellik → tahmin → günlük) doğrulanması**dır.

## 2. GNS3 topolojisi
4 OpenFlow 1.3 OVS anahtarı (`dpid` sonları `2e93…`, `a6e4…`, `c2e2…`, `ee18…`), 4 omurga bağlantısı, 59 izlenen port; 2 bilinen host (`02:42:8b:a9:fa:00` → `ee18…:18`, `02:42:ac:52:ee:00` → `a6e4…:18`). Ping hedefi 10.0.0.102. Deney sonunda `runtime/state.json` (22:50 yerel): 4 anahtar bağlı, 4 bağlantı `UP`, `failed_links=0`, 2 host. Ayrıntı için ana `README.md` §5.

## 3. Mimari ve SHADOW modu
```
OS-Ken Controller (sistem python3; SDN_AI_AGENT=shadow)
  EventBus → AIEventForwarder → UNIX datagram soketi (tek yön) →
      ai_service/run_ai_agent.py (ml/.venv) → AnomalyDetectionAgent → logs/ai_predictions.jsonl
```
- Yalnızca gözlem olayları iletilir (`PORT_METRICS`, `LINK_FAILURE`, `LINK_UP`, `PORT_HEALTH_CHANGED`, `TIMER_TICK`, `TOPO_SWITCH_REMOVED`); komut olayları iletilmez, geri kanal yoktur. Her kayıtta `mode: shadow`, `advisory_only: true`.
- Ajan Routing/Recovery'ye olay göndermez, akış değiştirmez; tahminler yalnızca günlüktür. AI süreci çökse de Controller etkilenmez (10.6'da çevrimdışı testle doğrulandı).
- Her 5 sn'lik pencerede ağ düzeyi özellikler hesaplanır; güven < 0,7 ise `UNKNOWN`. Model tek başına arıza ilan etmez: Failure Agent onayı varsa `FAILURE_CONFIRMED`, yoksa `FAILURE_SUSPECTED_UNCONFIRMED`.

## 4. Kullanılan ML modeli
`ext_temporal` özellik seti + RandomForest (441 gözlem, 23 deney, tohum 42; sınıflar NORMAL/LOAD/CONGESTION/FAILURE). Çevrimdışı grup-doğrulamalı sonuç (Aşama 10.4): Balanced Accuracy ≈ 0,89 (3 katlı), LOGO ≈ 0,82–0,87. **Model, aynı 23 deneyin tamamıyla yeniden eğitilmiştir; bu canlı deney eğitim kümesi dışındadır, ancak aynı ağ ve benzer trafik üreticileriyle üretilmiştir.** Önceki uyarılar geçerlidir: kazanç ağırlıklı olarak ortalama paket boyutu özelliğinden gelir ve LOAD/CONGESTION'ın farklı trafik üreticileriyle üretilmesinden etkilenmiş olabilir; aktif yol dışındaki arızalar ayrılamamaktadır. Model dosyası pickle olduğu için depoda yoktur (`ml/models/MANIFEST.md`).

## 5. Kanıt ve zaman eşleştirme yöntemi
| Kaynak | İçerik | Not |
|:--|:--|:--|
| `ai_predictions.jsonl` | 5 sn pencereli tahminler, UTC | İlk 180 satır (19:34:50–19:50:00Z) kullanıldı |
| `failure_ping.txt`, `congestion_ping.txt` | ping çıktıları (satır başına zaman damgası **yok**) | `seq` boşlukları kayıp paketleri verir |
| `*_start/_end.txt` | deney işaret zamanları (UTC) | failure: yalnız başlangıç; congestion: başlangıç, yük başı/sonu, bitiş |
| `congestion_tc.txt` | `tc -s qdisc` çıktısı | |
| `logs/controller.log` | Controller olayları | **Zaman damgası yoktur.** Oturum 22:34:34 başlığından sonrası alındı; zaman, bağlantı portunun METRIC satırı (≈5 sn/döngü) sayılarak **tahmin edildi** (±~10 sn) |

Önceki oturumlardaki (14:12, 14:16 vb.) Controller olayları kullanılmamıştır. Özet ve ham küçük kanıtlar `deneyler/sonuclar/asama10_canli_test/` içindedir (`ozet.json`, `controller_olaylari.txt`).

## 6. NORMAL deneyi
- **Rapor edilen (kullanıcı):** 30 ping, 30 alındı, %0 kayıp, ortalama RTT 10,418 ms; port sayısı 59.
- **Doğrulama:** ping çıktısı depoda/`logs/`'ta **bulunmadığından 30/30 ve 10,418 ms doğrulanamadı** (10,418 değeri kayıtlarda yalnızca eski veri setlerinde geçer; bu deneyle ilişkisi gösterilemez). Port sayısı 59 doğrulandı (180 kaydın tamamı).
- **Ajan (19:35:15–19:37:35Z, 29 pencere; LOAD yükü başlamadan önce):** NORMAL 26, UNKNOWN 3; ham model etiketi 29/29 NORMAL; ortalama güven 0,83 (min 0,60, max 0,997). `UNKNOWN`'lar güven <0,7 nedeniyledir (ham tahmin yine NORMAL). Hiç yanlış alarm yok (kural onaylı FAILURE 0, ham FAILURE 0).

## 7. LOAD deneyi
- **Kayıt durumu:** LOAD yükü için başlangıç/bitiş işaret dosyası, ping veya iperf çıktısı **yoktur**; yük zamanı yalnızca tahminlerden çıkarılabilir. **Gerçek throughput (Mbps) ölçülmediği için Mbps sonucu verilmez.**
- **Ajan:** 19:37:40Z'den itibaren ardışık **13 pencere LOAD** (19:37:40–19:38:40Z; tüm ham model etiketleri LOAD; güven ort. 0,94, min 0,725, max 0,997; ilk 12 pencere ≥ 0,77, 10'u > 0,95). Önceki pencereler NORMAL/UNKNOWN idi; 19:38:45Z'de UNKNOWN (ham: CONGESTION, güven 0,51) ve 19:38:50Z UNKNOWN, ardından NORMAL.
- **Sonuç:** ajan, yük başlangıcını izleyen pencerelerde NORMAL→LOAD geçişi göstermiştir; hata/yanlış sınıf bu 13 pencerede yoktur. Yükün gerçek şiddeti belgelenmediğinden niceliksel yorum yapılmaz.

## 8. FAILURE deneyi
- **İşlem (rapor edilen):** OVS-1 ↔ OVS-2 bağlantısına Suspend/Resume. Controller günlüğünde askıya alınan bağlantı `a6e4…:17 ↔ ee18…:4` olarak görünür (OVS-1/OVS-2 adlarıyla eşleşmesi günlükten doğrulanamaz). Başlangıç işareti 19:40:22Z; bitiş işareti kaydedilmemiştir.
- **Ping (doğrulandı):** 100 gönderildi, 88 alındı, **%12 kayıp**; kayıp `seq` 23–34 (ardışık 12 paket ≈ 12 sn, tek kesinti); RTT min/ort/maks 3,075 / 7,718 / 35,235 ms (kayıtlı özet = yeniden hesap).
- **Controller (doğrulandı, oturum 22:34:34'ten sonra; tahmini ≈19:40:45–19:41:10Z):**
  - `LINK_FAILURE confirmed` (`a6e4…↔ee18…`, `reason=link_down`) → `ALTERNATIVE_PATH` (3 sekme) → `RECOVERY REQUEST` → 8 akış kuruldu (`FLOW_INSTALLED`) → `PATH_ACTIVE`; `PORT_FAILED` ×2.
  - ~2 döngü (~10 sn) sonra `PORT_RECOVERED` ×2 → `FAILBACK_PENDING (stable_seconds=10)` → `FAILBACK_START` → `RECOVERY_FLOWS_REMOVED removed=8/8` → `FAILBACK_COMPLETE`.
  - **Yorum sınırı:** Alternatif yol kurulmasına karşın 12 paket kaybolmuştur; bu deney kurtarmanın kaybı azalttığını **göstermez** (taban çizgisi yok, ping zaman damgasız). Controller'ın failback'i tamamladığı günlükle doğrulanmıştır; ağ düzeyinde "kesintisiz" iyileşme iddia edilmez.
- **Ajan (19:40:30–19:42:35Z, 26 pencere; pencere sınırı bu rapor için seçilmiştir, ±1 pencere duyarlıdır):** NORMAL 18, `FAILURE_CONFIRMED` 2 (19:40:55, 19:41:00Z), `FAILURE_SUSPECTED_UNCONFIRMED` 4 (19:41:05–19:41:20Z), UNKNOWN 2; **ham model FAILURE: 5** (19:41:00–19:41:20Z; güven 0,63 / 0,92 / 0,90 / 0,97 / 0,999). Kural onaylı FAILURE 2.
  - Önemli: Failure Agent onayı olan ilk pencere (19:40:55Z) ham model etiketi **NORMAL**'dir; model arızayı ilk anda görmemiş, ancak 5–10 sn sonra FAILURE demiştir. Model bakımından tespit gecikmesi ≈ 5 sn (tahmini), ve model FAILURE'ı sürdürdükten sonra kural onayı sönmüştür (rapor edilen arıza süresi 12 sn iken FAILURE işaretli toplam 6 pencere).
- **Son durum (doğrulandı, `runtime/state.json`):** 4 anahtar, 4 bağlantı `UP`, 2 host, `failed_links=0`; "4 topoloji bağlantısı" `topology.edge_count` ile de uyumludur.
- **Recovery/failback başarısı:** Controller günlüğüyle (yukarıdaki `FAILBACK_COMPLETE`) ve `PORT_RECOVERED` ile doğrulanmıştır; bu doğrulama Aşama 8'deki mevcut mekanizmaya aittir, AI ajanının katkısı yoktur (SHADOW).

## 9. CONGESTION deneyi
- **İşlem:** `tc` ile hedef bantta (prio kök → `tbf 30:` alt sınıf) **1 Mbit, burst 15Kb, lat 50ms** sınırı; başlangıç 19:45:55Z, yük 19:46:05–19:47:17Z, bitiş 19:47:43Z (işaret dosyaları).
- **Ping (doğrulandı):** 90 gönderildi, 88 alındı, **%2,2 kayıp** (kayıp seq 12, 13); RTT min/ort/maks 3,317 / **81,842** / **168,882** ms; medyan 113,1 ms. `seq` 0: 30 ms, 1–10: 4–8 ms, 11: 85 ms, 18–27'de 99–169 ms (tek tek `seq` satırlarından).
- **tc sayaçları (doğrulandı):** TBF sınıfında `Sent 4170 pkt, dropped 109, overlimits 8384`; kök `prio`'da `dropped 109`; bekleyen `backlog 8p`. → **109 paket düşmesi**. (Ayrıca ping kaybının 2 paketi ile 109 düşme farklı akışlara aittir; ikisi birbirine eşitlenmemelidir.) Tek yönlü trafik oluşturucu çıktısı yalnızca `Terminated`'dır; **ölçülen Mbps yoktur.**
- **Geri yükleme:** "fq_codel'e dönüş" için komut çıktısı `logs/`'ta yoktur; yalnızca `congestion_end.txt` (19:47:43Z) vardır. Dönüşün gerçekten gerçekleştiği bu kayıtlardan **doğrulanamadı**; ancak 19:47:30Z'den itibaren ajanın tüm pencereleri NORMAL'dir (güven 0,77–1,0), bu da yükün kalktığıyla tutarlıdır (dolaylı).
- **Ajan:**
  - 19:46:00–19:47:10Z (12 pencere): CONGESTION 10, NORMAL 1 (19:46:00Z, yük başlamadan hemen önce), UNKNOWN 1 (19:46:20Z, ham: FAILURE, güven 0,49). Güven ort. 0,92; CONGESTION pencerelerinde 0,83–0,999.
  - Yük penceresi 19:46:05–19:47:17Z için **11 CONGESTION** + 1 UNKNOWN; yük bittikten hemen sonra 19:47:20 ve 19:47:25Z UNKNOWN (ham: CONGESTION, güven 0,54 / 0,46), 19:47:30Z'den NORMAL.
  - **Boşluk:** 19:46:05–19:46:15Z için **tahmin kaydı yoktur** (3 pencere eksik).
- **Anormallik (önemli, kök neden bilinmiyor):** Controller günlüğünde oturumun 135. döngüsünde (≈19:45:50Z ±10 sn; tc kurulumu ve tahmin boşluğuyla çakışıyor) **4 bağlantının tamamı için eşzamanlı `LINK_FAILURE confirmed` + `NO_ALTERNATIVE_PATH reason=disconnected`** kaydedilmiş, bir sonraki döngüde tüm portlar `PORT_RECOVERED` olmuştur. Fiziksel bağlantılar askıya alınmadı. Aynı olay `docs/GELISTIRME_GECMISI.md` §20'deki "LLDP topoloji kararsızlığı" ile uyumludur; tc'nin LLDP'yi geciktirmesi yalnızca **bir hipotezdir, doğrulanmadı**. Ajan bu olay sırasında FAILURE demedi (ham model FAILURE yalnızca 19:46:20Z'de, UNKNOWN olarak). Ping kayıpları (seq 12–13) bu olayla zamansal olarak çakışabilir ama zaman eşlemesi tahminidir; nedensellik gösterilemez.

## 10. Ölçülen sonuçların karşılaştırma tablosu
| | NORMAL | LOAD | FAILURE | CONGESTION |
|:--|:--|:--|:--|:--|
| Ping gönderilen/alınan | 30/30 (rapor edilen, **dosya yok**) | yok | 100/88 ✔ | 90/88 ✔ |
| Paket kaybı | %0 (doğrulanamadı) | — | %12 ✔ | %2,2 ✔ |
| RTT ort / maks (ms) | 10,418 (doğrulanamadı) | — | 7,72 / 35,2 ✔ | 81,84 / 168,88 ✔ |
| Ağ tarafı kanıt | — | yok (Mbps ölçülmedi) | Controller: LINK_FAILURE, failback ✔ | tc: 109 düşme ✔ |
| Pencere sayısı (analiz aralığı) | 29 | 13 | 26 | 12 (10 CONG.) / 11 yük içi |
| Ajan sınıfı | 26 NORMAL, 3 UNKNOWN | 13 LOAD | 18 NORMAL, 2 CONFIRMED, 4 SUSPECTED, 2 UNKNOWN | 10 CONGESTION, 1 NORMAL, 1 UNKNOWN |
| Ham model etiketi | 29 NORMAL | 13 LOAD | 21 NORMAL, 5 FAILURE | 10 CONG., 1 NORMAL, 1 FAILURE |
| Güven (ort / min–maks) | 0,83 / 0,60–0,997 | 0,94 / 0,73–0,997 | 0,88 / 0,63–1,0 | 0,92 / 0,49–0,999 |

Tüm 180 pencerede (19:34:50–19:50:00Z): NORMAL 129, LOAD 13, CONGESTION 11, FAILURE_CONFIRMED 2, FAILURE_SUSPECTED_UNCONFIRMED 4, UNKNOWN 21. Bu dağılım deney zamanlaması dışındaki "boşta" pencereleri de içerir ve doğruluk değildir.

## 11. Güvenlik kontrolleri
- Her tahminde `mode=shadow`, `advisory_only=true` (180/180 kayıtta doğrulandı).
- Köprü yalnızca gözlem olaylarını iletir; geri kanal yoktur; AI çıktısı hiçbir akış/yönlendirme kararını etkilemez. Deney sırasında Controller recovery'si yalnızca kendi kural tabanlı Failure/Routing/Recovery ajanlarıyla çalışmıştır.
- Model tek başına arıza ilan edemez: `FAILURE_SUSPECTED_UNCONFIRMED` vs `FAILURE_CONFIRMED` ayrımı canlı olarak izlenmiştir. Güven <0,7 → `UNKNOWN` canlıda da çalışmıştır (21 pencere).
- Deneyde Controller veya ajan kodu değiştirilmedi; bu 10.8 adımında kod, model, veri seti ve GNS3 değiştirilmedi.

## 12. Bilinen sınırlılıklar
1. Her durum için **tek** deneme; kısa süre (12–29 pencere); ardışık pencereler bağımsız değil. Doğruluk/F1 hesaplanmamıştır ve hesaplanamaz.
2. Pencere aralıkları (özellikle FAILURE 26 ve CONGESTION 12) rapor edilen sayılarla uyuşacak şekilde seçilen sınırlara dayanır; ±1 pencere oynayabilir. FAILURE'da bitiş, CONGESTION'da ise NORMAL/LOAD'da başlangıç/bitiş işareti eksiktir.
3. **NORMAL ve LOAD için ping/iperf kayıt dosyası yoktur**; LOAD için throughput ölçülmedi. NORMAL'ın "30/30, 10,418 ms" değeri doğrulanamadı.
4. Controller günlüğü zaman damgasızdır; olay zamanları döngü sayımıyla tahmin edilmiştir.
5. Kurtarmanın kayıp üzerindeki faydası gösterilemez (taban çizgisi, zaman damgalı ping, pcap yok). Ping zaman damgasızdır.
6. CONGESTION sırasında Controller'da 4 bağlantılı sahte LINK_FAILURE olayı gözlenmiştir; kök neden bilinmiyor (LLDP kararsızlığı, `docs/GELISTIRME_GECMISI.md` §20). AI tahmin akışında ~15 sn boşluk vardır (neden doğrulanmadı; olayla aynı zamana denk geliyor).
7. FAILURE'da model ilk onaylı pencerede NORMAL demiştir; çevrimdışı çalışmadaki "aktif yol dışı arızalar ayrılamıyor" ve FAILURE'ın küçük trafik farkına dayanabilmesi uyarıları geçerlidir. Canlı FAILURE, yalnızca aktif yoldaki bir arıza örneğidir.
8. LOAD/CONGESTION'ı ayıran paket boyutu özelliği trafik üreticisine bağımlı olabilir; canlı testte üretici (ping + tek akış) eğitim üreticilerinden farklı olabilir; bu bile model için olumlu bir ipucu olsa da genelleme kanıtı değildir.
9. SHADOW: ajan hiçbir şeyi kontrol etmediği için "AI'nın ağı iyileştirdiği" iddia edilemez.
10. Eğitim/test veri sızıntısı uyarısı korunur: model 23 deneyin tamamıyla eğitilmiştir; canlı pencereler eğitim dışıdır, fakat çevrimdışı skorlar (0,89 / 0,82–0,87) kesin değildir ve model başarısının kanıtı olarak canlı pencere sayıları kullanılmamalıdır.

## 13. Akademik değerlendirme
Çalışma, bir ML anomali ajanının Controller'dan **süreç ve tek yön köprü** ile ayrılarak gerçek bir SDN emülasyonuna güvenli biçimde bağlanabileceğini ve dört senaryoda ağ tarafı kanıtlarıyla (kayıp, RTT, tc düşmeleri, Controller olayları) örtüşen çıktılar ürettiğini gösteren bir **fizibilite çalışmasıdır**. Güçlü yanlar: SHADOW/advisory tasarım, FAILURE'ın kural onayından ayrılması, UNKNOWN eşiği, ağ tarafı bağımsız ölçümlerle (ping, tc, Controller günlüğü) karşılaştırma. Zayıf yanlar: n=1/senaryo, bağımsız olmayan pencereler, ölçüm eksikleri (NORMAL/LOAD kaydı, throughput, zaman damgası), eğitim ağıyla aynı ortam, kök nedeni bilinmeyen LLDP anormalliği. Bu nedenle sonuçlar "model iyi çalışıyor" yerine "boru hattı çalışıyor ve gözlenen tahminler tutarlı" olarak yorumlanmalıdır. Aşama 12'de tekrarlı deneyler, kayıtlı zaman damgaları, ayrı trafik üreticileri ve istatistiksel karşılaştırma gerekir.

## 14. Aşama 10'un genel sonucu
| Alt aşama | Kapsam | Durum |
|:--|:--|:--|
| 10.1–10.3 | Temel ML, grup doğrulama | Tamamlandı (çevrimdışı) |
| 10.4 | Özellik envanteri, genişletilmiş özellikler | Tamamlandı (çevrimdışı) |
| 10.5 | AI Anomaly Detection Agent (gözlemci) | Tamamlandı |
| 10.6 | SHADOW entegrasyonu, ayrı süreç | Tamamlandı; GitHub'da |
| 10.7 | Gerçek GNS3 canlı testi (NORMAL/LOAD/FAILURE/CONGESTION) | Yapıldı; kanıt eksikleri §12'de |
| 10.8 | Sonuç doğrulama, rapor, README | **Tamamlandı (bu rapor)** |

**Sonuç:** SHADOW modundaki AI Agent gerçek ağda çalıştı: çökme yok, Controller etkilenmedi, tahminler dört durumda ağ tarafı kanıtlarıyla tutarlıydı. Ancak ajan **üretim ya da otonom kullanım için yeterli kanıta sahip değildir**; yalnızca gözlemci olarak kalmalıdır. Aşama 11'e geçmeden önce önerilen: (a) CONGESTION sırasındaki sahte 4-bağlantı olayının kök nedeni, (b) NORMAL/LOAD için kayıtlı ping/iperf ve zaman damgalı Controller günlüğü, (c) her durum için tekrarlı canlı deneme.
