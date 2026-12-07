# Aşama 10 — kayıt altyapısı ve v4 özellik uyumluluğu raporu (6 Aralık 2026)

Yalnızca kod + çevrimdışı testler. GNS3/Docker/Controller başlatılmadı, süreç sonlandırılmadı, model eğitilmedi, push yapılmadı, eski veri setleri değişmedi.

## 1. Geliştirilen kayıt mekanizmaları
| Bileşen | Dosya | Not |
|:--|:--|:--|
| Zaman damgalı olay günlüğü (JSONL) | `utils/event_journal.py` | 8 istenen olay + ek olaylar; EventBus + log-handler; yalnızca gözlem |
| Bağlantı iki-uç telemetrisi (JSONL) | `utils/link_telemetry.py` | uç sayaçları, uyuşmazlık, 15 sn kayıp, LLDP yaşı; ölçülemeyen = `null` |
| Kurulum (tek çağrı, varsayılan KAPALI) | `utils/observability.py` + `controller/sdn_controller.py` (+15 satır) | agentlardan **önce**, try/except içinde |
| Collector durdurma denetimi + oturum sidecar | `utils/dataset_collector.py` | `SDN_DATASET_STOP_FILE`, `SDN_DATASET_MAX_SECONDS`; varsayılan = eski davranış |
| Deney kayıt/doğrulama CLI | `utils/experiment_record.py` | init/mark/attach/ping-ingest/slice/finalize/verify/plan-annotations/controller-env/check-controller |
| Canlı (akış) özellik çekirdeği — Agent'a **bağlı değil** | `ml/streaming_v4_features.py`, `ml/topology_v4.json` | eğitimle aynı çekirdek, gelecek veriye bakmaz |
| Yanlılık/sızıntı analizi | `ml/analyze_v4_bias.py` | `datasets/stage10_v4_canli_uyumluluk.csv`, `stage10_v4_yanlilik_ozeti.json` |
| Kılavuz | `deneyler/KAYIT_ALTYAPISI_KILAVUZU.md` | kopyala-yapıştır komutlar |

## 2. `v4_fail_t3_port.csv` neden büyüyordu (yalnızca inceleme)
Collector Controller sürecinin **içindedir**; deney kimliği ve dosya yolu süreç başlarken ortamdan sabitlenir ve süreç yaşadıkça (her 5 sn × 59 port) yazar; durdurma/kapatma mekanizması yoktu. `v4_fail_t3` Controller'ı 16:26'da başlatılmıştı; dosya 16:39:28'de (8.997 veri satırı) büyümeyi bıraktı — bu an `logs/controller.log`'un son yazımıyla aynı; şu an `osken-manager` süreci yok ve 6653 dinlenmiyor. Hiçbir süreç sonlandırılmadı. Etkisi: deney sonrası ~12 dk UNKNOWN satır eklendi (etiketli aralık etkilenmedi). Çözüm: `SDN_DATASET_STOP_FILE`/`MAX_SECONDS` + `slice` (yalnızca deney aralığını kopyalar, kaynak SHA-256'sı kaydedilir).

## 3. v4 özelliklerinin canlı üretilebilirliği
**41/41 özellik canlı üretilebilir**: yalnızca `PORT_METRICS` yükü alanlarından (`rx/tx_packets`, `rx/tx_pps`, `rx/tx_bytes_per_sec`, `rx/tx_mbps`, `link_up`, `admin_up`) + statik topoloji (`ml/topology_v4.json`) + ≤6 önceki pencereden hesaplanır. Dağılım: 17 yalnız yük; 24 yük + statik topoloji; geçmiş gereksinimi: 29 özellik 0, 4 özellik 3 pencere (15 sn), 8 özellik 6 pencere (30 sn). **Bugünkü AI Agent bunlardan yalnızca 4 pps özelliğini üretiyor** (`sum_pps, max_pps, sum_rx_pps, sum_tx_pps`); kalan 37 için Agent'ta pencere kapanışında **port ayrıntısını saklama**, geçmiş tamponunu ≥7 pencereye çıkarma ve topoloji dosyasını yükleme gerekir (**şimdilik değiştirilmedi**, AI Agent SHADOW çalışmasına dokunulmadı).

Doğrulama (`ml/tests/test_streaming_v4_features.py`): akış çekirdeği ile eğitim çekirdeği 3 **gerçek** deneyde (`v4_fail_t3`, `v3_normal_t1`, `v4_pair01`) ve sentetik halka akışında **0 uyuşmazlık**; gelecekte veriyi değiştirmek geçmiş pencere özelliklerini değiştirmiyor (nedensellik); çekirdek fonksiyonun girdisi yalnızca `(panel, kova, port_sırası)` — etiket/deney kimliği/olay yok; telemetri kaydı ile özellik çekirdeği iki hedef özellikte aynı değerleri üretiyor.

### İki hedef özellik
| | `link_mismatch_ratio_max` | `link_unreceived_pkts_15s_max` |
|:--|:--|:--|
| Nedensel mi | **Evet** (yalnız mevcut pencere) | **Evet** (mevcut + 3 pencere önce) |
| Canlı | Evet | Evet (ilk 3 pencere NaN) |
| FAILURE vs eşleşmiş NORMAL / vs diğer 3 sınıf (AUC) | 0,999 / 0,999 | 1,000 / 0,999 |
| NaN oranı (NORMAL/LOAD/CONG/FAILURE) | 0 / 0 / 0 / 0 | **%5,4 / %1,6 / %5,0 / 0** |
| Sızıntı/yanlılık | Temiz (NORMAL maks. 0,133 ≪ FAILURE tipik ≥0,33) | **NaN örüntüsü sınıfla ilintili** (aşağıda) |

## 4. Yanlılık ve sızıntı riski (ayrıntı: `stage10_v4_canli_uyumluluk.csv`)
1. **Eksik-değer sızıntısı:** 12 geçmiş/sayaç özelliğinin boşluğu yalnızca non-FAILURE satırlarında var (ham kayıt deneyin ilk 15–30 sn'sinde başladığı için). NaN'a duyarlı bir model "boş = FAILURE değil" öğrenir. Önlem: eğitim/değerlendirmede **her sınıf için aynı ısınma kuralı** (yeterli geçmişi olmayan pencereleri hepsinden at) ve yeni deneylerde **≥30 sn ön kayıt**.
2. **Probe/oturum karıştırıcısı:** pps/paket-boyutu özellikleri (`sum_*_pps, max_pps, *_pkt_bytes, link_pps_*, switch_*`): `normal_t2/t3` ping probe'suz (≈1,5 pps) → NORMAL içinde dönem medyan farkı sınıf farkından büyük; LOAD/CONG'da değişimin >%80'i deneyler arasında (**oturum parmak izi**). Bunlar için grup-bazlı bölme zorunlu, NORMAL/FAILURE ayrımı için tek başına güvenilmez.
3. **Eski–yeni dönem farkı (FAILURE):** iki hedef özelliğin eski (Kas 24/30, 10 pencere) ve yeni (Ara 1/6, 48 pencere) FAILURE'daki dağılımı farklı (AUC 0,75 / 0,72): eski arızaların değerleri daha düşük (medyan 0,33–0,46 vs 0,57). Eski deneyler admin-down/farklı kayıt koşulları olabilir; model **yeni dönemde ezberleyebilir** → dönem bazlı (leave-era-out) doğrulama önerilir. NORMAL içinde iki hedef özelliğin dönem etkisi pratikte yok.
4. **LOAD/CONG'da dönem sapması** hedef özellikte küçük (≤0,15 |AUC−0,5|).
5. **Yasak girdiler (açıkça işaretli):** `isl_port`, Controller olay günlüğü ve `ctrl_phase` (denetim dosyası), `LINK_FAILURE/PORT_FAILED/…` — etiket-eşdeğeri, AI köprüsünde de iletilmiyor veya sızıntı yaratır. Tüm gözlemler aynı deneyin ardışık pencereleridir (geçmiş özellikler 30 sn örtüşür) → **deney-bazlı bölme zorunlu**.
6. **Anlık özelliklerin yanlış alarmı:** `isl_rx_pps_min==0` / `isl_tx_only_ports≥1` tek 5 sn'de LLDP zamanlamasına duyarlı (8–10/421); 15 sn sayaç ve oran tabanlı olanlar 0/421.

## 5. Testler
| Takım | Önce | Şimdi |
|:--|--:|--:|
| `tests/` (unittest) | 168 | **206** (+38: olay günlüğü 9, telemetri 5, kayıt aracı 16, collector durdurma 4, gözlemci/Controller koruma 4) |
| `ml/tests` (pytest) | 45 | **54** (+9: akış/eğitim eşleşmesi, nedensellik, iki özellik, gerçek 3 deney) |
Eski testlerin hepsi değişmeden geçiyor.

## 6. Controller davranışı korundu mu
- `controller/sdn_controller.py` farkı yalnızca **+15 satır**: isteğe bağlı import ve `observability.install(self)` (try/except); routing/recovery/failure/monitoring satırlarına dokunulmadı (test kaynak düzeyinde doğruluyor).
- Env ayarlı değilken gözlemci **hiçbir abone/handler eklemiyor** (test).
- Env açıkken aynı senaryoda (gerçek Monitoring+Failure+Routing zinciri) **yayınlanan olaylar ve yükleri bire bir aynı**, yükler değişmedi (test).
- Gözlemci hata verirse (disk) kendini kapatır; Controller'a istisna yayılmaz (test).
- `dataset_collector.py` değişikliği geriye uyumlu: yeni parametreler varsayılan kapalı; 22 eski collector testi aynen geçiyor. (Not: oturum sidecar dosyası bir eski testin dosya-desenine takıldığı için varsayılan KAPALI yapıldı.)
- **Sınır:** gözlemciler gerçek `os_ken` uygulamasına bağlı olarak **henüz çalıştırılmadı** (bu aşamada Controller başlatılması yasaktı). Controller modülü içe aktarılıyor; canlı davranış için kılavuzdaki 2 dakikalık kuru çalıştırma gerekir. LLDP okuyucu (`lookup_service_brick('switches')`) canlıda doğrulanmadı; başarısızsa `null` + `lldp_unavailable` yazılır.

## 7. Yeni manuel deneylere hazır mıyız?
**Koşullu evet.** Kayıt/doğrulama araçları ve çevrimdışı testler hazır; **bir NORMAL kuru çalıştırma** (canlı gözlemci + LLDP doğrulaması) tamamlanmadan FAILURE/CONGESTION/LOAD deneylerine başlamayın. Deneylerde: eylem öncesi **≥30 sn** taban, sonrası **≥30 sn** kuyruk; her deneyde 1 pps ping probe (NORMAL dahil); `suspend/resume/tc/load` eylemleri `_before/_after` ile; Resume ZORUNLU; `verify --strict` geçmeyen deney kullanılmaz. Sınıf ihtiyaçları için bkz. `datasets/stage10_v4_ozellik_raporu.md`.

## 8. Kullanılacak komutlar
`deneyler/KAYIT_ALTYAPISI_KILAVUZU.md` — kısaca: `init → controller-env → check-controller → mark … → ping-ingest → attach → slice → finalize → verify --strict → plan-annotations`.
