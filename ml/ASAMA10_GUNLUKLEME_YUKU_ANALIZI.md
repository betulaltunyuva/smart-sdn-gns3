# Aşama 10 — Controller günlükleme yükü: analiz ve isteğe bağlı azaltma (SDN_METRIC_LOG)

Tarih: 8 Aralık 2026. Yalnızca kod/çevrimdışı test: GNS3, Docker, Controller ve AI Agent'a dokunulmadı; model/veri seti değişmedi; GitHub'a gönderilmedi.

## 1. Kod incelemesi (kanıtlı)
| Soru | Bulgu |
|---|---|
| Her port için ayrı INFO satırı var mı? | **Evet.** `agents/monitoring_agent.py::on_port_stats` her port için `_log_metric()` → `logger.info("[MONITORING] METRIC …")`. |
| Sıklık | `STATS_INTERVAL=5` (`sdn_controller.py:179`); 4 switch, 59 port → **59 satır / 5 sn ≈ 11,8 satır/sn**, ≈210 bayt/satır ≈ **12,4 KB/poll ≈ 9 MB/saat**. Canlıda `controller.log` son 1000 satırı tamamen METRIC (≈84 sn). `controller.log` 00:00'da 361 MB (`ls`); sizin ölçtüğünüz 145 MB farklı bir an/ölçü olabilir. |
| Yazma nasıl? | `osken-manager … >> logs/controller.log 2>&1` (`start_sdn.sh:318`) → standart `logging.StreamHandler`, **eşzamanlı** `write+flush`, OpenFlow cevap işleyicisinin (os-ken/eventlet, işbirlikçi greenlet) içinde. |
| Kritik iş parçacığını engelleyebilir mi? | **Teorik olarak evet:** greenlet'ler işbirlikçi; bir `write()` sistem çağrısı bloklanırsa (disk geri yazma kısıtlaması, VM disk gecikmesi) tüm Controller süreci bloklanır. **Ölçümde etkisi küçük:** poll başına medyan 1,5 ms (59 satır dahil), p99 3,0 ms, bir kez 51 ms (§3). Sayfa-önbelleği yazması; gerçek disk duraklaması bu makinede **ölçülmedi**. |
| PORT_METRICS yayını günlükten bağımsız mı? | **Mantıksal olarak evet, zamansal olarak sıralı.** Aynı greenlet'te `_log_metric(m)` sonra `bus.publish(PORT_METRICS, m)`; yayın günlüğün sonucuna bağlı değil (logging hataları yutulur), ama günlük yazımı bloklanırsa yayın da gecikir. Yeni kodda yayın koşulsuzdur. |
| Başka alıcılar | Aynı logger'a iki ek işleyici bağlı: `runtime_state` (her kayıtta `getMessage()` → ek biçimlendirme, METRIC'leri yalnız sayar) ve `event_journal` (ön süzgeçle METRIC'i **biçimlendirmeden** atar). `metric_log_lines` yalnızca sayaçtır. |

**Donmaların nedeni günlükleme mi?** **Kanıtlanmadı.** Elde olan: (i) önceki analizdeki AI günlüğü + journald kayıtları, donmaların tüm konuk makineyi (çekirdek `Long readout interval` 9,28 sn, rtkit `canary starving`) etkilediğini gösteriyor; (ii) günlükleme saniyede ~2,5 KB yazar ve poll başına ≈1,5 ms CPU harcar — 9 sn'lik donmayı tek başına açıklamaz; (iii) ama bu VM'de G/Ç ve CPU baskısı sıfır değil: `/proc/pressure/io` `full total=10,2 sn` (açılıştan beri), `cpu some avg300≈13%`, steal sütunu VirtualBox'ta raporlanmıyor (0); disk "rotational=1" sanal disk. Bu nedenle günlük yükü **olası ek katkıdır, kanıtlı neden değildir**. Gözlenen canary: 23:07:54, 23:08:54, 23:15:14, **23:43:51**, **23:50:09**, **23:51:51** (+03). 23:43:51 (=20:43:51 UTC) AI günlüğünde de 15 sn'lik boşlukla (20:43:35–45 kovaları) görülüyor; 23:50:09 ve 23:51:51 için eşleşme **yok**: bu oturumun AI günlüğü 23:49:25'te (yerel) sona eriyor ve `runtime/ai_events.sock` 23:49:42'de yeniden oluşturulmuş; neden incelenmedi (süreçlere dokunulmadı).

## 2. Değişiklik (isteğe bağlı; varsayılan = eski davranış)
`SDN_METRIC_LOG` ve `SDN_METRIC_LOG_EVERY` ortam değişkenleri (`agents/monitoring_agent.py`):
| Mod | Davranış | Ölçülen hacim* |
|---|---|---|
| `full` (**varsayılan**, ayarsız) | Her port için METRIC satırı (eskisiyle aynı) | 9,15 MB/saat, 1531 µs/poll |
| `sampled` | Poll başına dpid için 1 `POLL_SUMMARY` + her N. poll'da (varsayılan 12 ≈ 60 sn) ayrıntılı METRIC; UP olmayan port her poll'da | 1,18 MB/saat, 492 µs |
| `summary` | Yalnız `POLL_SUMMARY` (+UP olmayan port satırı) | 0,43 MB/saat, 454 µs |
| `off` | Periyodik METRIC/POLL_SUMMARY yok | 0 MB/saat, 292 µs |
\*`python3 ml/bench_metric_logging.py` (2000 poll, satır arabellekli dosya akışı, bu makine). Mikro-ölçüm; gerçek Controller yükünü temsil etmez. Geçersiz değer `full`/12'ye düşer ve uyarı yazar.
**Her modda değişmeyenler:** `PORT_METRICS` üretimi/yayını (içerik birebir aynı — test), ölçüm sıklığı, özellik hesabı, `METRIC_BASELINE`, `LINK_UP/LINK_DOWN`, `[FAILURE]`, `[ROUTING]`, `[RECOVERY]`, `PATH_ACTIVE/FAILBACK*` günlükleri, olay günlüğü (EventJournal), link telemetrisi, DatasetCollector, topoloji/yönlendirme. `POLL_SUMMARY` satırı `runtime_state`'te gürültü sayılır (dashboard olay kuyruğunu doldurmaz). Not: `state.json`'daki `metric_log_lines` yalnızca yazılan satırları sayar (mod ≠ full'da azalır).

## 3. Değişen dosyalar (commit EDİLMEDİ)
`agents/monitoring_agent.py` (mod çözümü, seyreltme, özet satırı), `utils/runtime_state.py` (1 satır: `POLL_SUMMARY` gürültü öneki), yeni: `tests/test_monitoring_log_modes_offline.py` (12 test), `ml/tests/test_catboost_with_metric_log_off.py` (1 test), `ml/bench_metric_logging.py`, bu belge. **Dokunulmadı:** `controller/sdn_controller.py`, `utils/dataset_collector.py` (önceden değişmiş, korundu), AI Agent, köprü, modeller, veri setleri.

## 4. Testler (çevrimdışı)
- Kök `tests`: **240 geçti** (228 + 12). `ml/tests`: **87 geçti** (86 + 1).
- (1) Kapalı günlükte `PORT_METRICS` aynı sayıda ve **aynı içerikte** (full ile deep-eşit; 3 mod). (2) CatBoost SHADOW, 20 pencerelik sahte 59-port akışında `off/summary/sampled` ile ısınma sonrası `ok` tahmin üretir; tahmin etiketi ve olasılıklar `full` ile **birebir aynı**, yeni boşluk satırı yok. (3) `off`'ta `LINK_DOWN/LINK_UP/LINK_FAILURE` günlükleri ve olayları sürüyor. (4) DatasetCollector `off`'ta `full` ile aynı CSV satırlarını yazıyor. (5) UP olmayan port her zaman loglanıyor; varsayılan davranış değişmedi; geçersiz ayar güvenli düşüyor.
- **Yapılmayan:** gerçek OpenFlow/GNS3 doğrulaması, günlük yazımının canlı donma sıklığına etkisi (ölçülmedi).

## 5. Kullanım ve canlı doğrulama
Etkinleştirme (Controller'ı **sizin** yeniden başlatmanız gerekir; ortam değişkeni ve kod süreç başlarken okunur; `start_sdn.sh` çalışan Controller'a dokunmaz):
```bash
export SDN_METRIC_LOG=sampled SDN_METRIC_LOG_EVERY=12     # veya summary / off
# diğer mevcut ayarlar (SDN_AI_AGENT=shadow, SDN_EVENT_LOG=1 …) aynen kalır
./start_sdn.sh        # önce mevcut Controller'ı bilinçli olarak kapatın
```
AI Agent'ı (`start_ai_agent.sh`) yeniden başlatmak, yeni `olcum_yok/veri_boslugu/emission_delay_s` alanları için de gerekir (önceki çalışma).
Doğrulama: (a) `grep "METRIC_LOG mode" logs/controller.log | tail -1`; (b) bir dakika boyunca `wc -l logs/controller.log` artışı ≈ 700 → ≈ 50 satır (sampled) ve `grep POLL_SUMMARY` çıktısı 4 dpid×12 poll/dk; (c) AI JSONL'de ısınmadan (≈35 sn) sonra `status=ok`, `emission_delay_s<1,5`; (d) bir kontrollü `LINK_DOWN`/Suspend denemesinde `LINK_DOWN/LINK_FAILURE/PATH_ACTIVE/FAILBACK_COMPLETE` hâlâ günlükte ve `datasets/manual_runs/_raw/*.events.jsonl`'de; (e) dashboard/`runtime/state.json` normal. Donma sıklığı için: aynı süre `full` ve `sampled` ile `journalctl | grep -ciE "canary|Long readout"` ve AI günlüğünde `emission_delay_s>3` sayısını karşılaştırın (tek koşu kanıt değildir).

## 6. Hâlâ belirsiz
Donmanın VirtualBox/ana makine kaynaklı olup olmadığı **hâlâ kesin değil**: kanıtlar konuk makinenin tamamının durduğunu gösteriyor (süreç-dışı), ama durdurucunun ana makine mi, sanal disk/CPU kısıtlaması mı, yoksa konuk içi bir G/Ç duraklaması mı olduğu bu makineden ayırt edilemiyor. Günlük azaltma, disk yazımı katkısını ortadan kaldırarak ayrım için bir deney imkânı sağlar; sonucu önceden söylenemez.
