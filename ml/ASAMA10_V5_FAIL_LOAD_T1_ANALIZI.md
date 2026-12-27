# v5 "yük altında FAILURE" t1 — çevrimdışı inceleme (karantina)

Deney: `v5_fail_load_t1_20261207T210957Z` (2026-12-07 21:10–21:18 UTC = 00:10–00:18 +03). Yalnızca kayıtlı dosyalar okundu; yeni deney, yeniden başlatma, eğitim, veri seti değişikliği **yok**. Betik: `ml/analyze_v5_fail_load_t1.py` → `datasets/stage10_v5_quarantine/<id>_pencere_karantina.csv` (98 pencere, hepsi `NONE(quarantine)`), `ml/results/live_v4/<id>_ozet.json`.

## Sonuç
**Deney karantinada. Güvenilir FAILURE gözlemi: 0. Aday veri setine eklenen: 0** (önceki aday dosyalar değişmedi).
Nedeni: proje kuralı FAILURE için operatör kayıtlı `physical_link_down` ister (`zero_traffic`/`lldp_loss` reddedilir); `suspend_before/after` ve `resume_before/after` işaretleri yok. Controller olayları yalnızca 3,54 sn'lik (LINK_DOWN→LINK_UP) bir aralığı doğrular; bu süreye tam sığan 5 sn'lik pencere yok. Başlangıcı trafik çöküşünden çıkarmak, modelin kullandığı özelliklerle etiket üretmek (döngüsel) olurdu.

## Zaman çizelgesi (UTC, ölçülen = olay günlüğü)
| Zaman | Olay |
|---|---|
| 21:10:45.4 | `load_start`; 21:10:45.5 `ping_start` (kayıtlı) |
| 21:11:11.5–14.5 | **ÇIKARIM, kayıt değil:** fiziksel kesinti (LLDP yaşı 21:11:26.2'de 12,6/14,8 sn; ilk kayıp ping 21:11:14.5 — ping zamanı `start+seq` varsayımı) |
| 21:11:26.227 / .228 | LINK_DOWN / LINK_FAILURE: **OVS-1(a6e4…8f46):17 ↔ OVS-2(ee18…3841):4** (README ve önceki deneylerdeki OVS-1↔OVS-2 ISL ile aynı) |
| 21:11:26.239 | PATH_ACTIVE (+12 ms): OVS-1→OVS-3(ae4b)→OVS-4(c544)→OVS-2, 3 sıçrama, 8 flow |
| 21:11:29.767 | LINK_UP (ayrıca PORT_RECOVERED) |
| 21:11:41.233 / .239 | FAILBACK_START / FAILBACK_COMPLETE |
| 21:13:02.726–.736 | 4 bağlantının **tamamı** 10 ms içinde LINK_DOWN/LINK_FAILURE; link sayısı 0 (NO_ALTERNATIVE_PATH) |
| 21:16:52 | tüm portlar PORT_DEGRADED (drop_ratio=1) |

1–2. **Doğrulandı:** kesilen bağlantı OVS-1↔OVS-2 (ilk 21:11:26 olay grubu). 21:13:02'dekiler gerçek kesinti değil (aşağıda).
4. **Port telemetrisi:** OVS-1 eth1 (`8f46:17`) 2,0 Mbps → 1,23 (21:11:16) → ~0 (21:11:21); failback sonrası 21:11:46'da 1,97 Mbps'e döndü. ISL toplam paket hızı 21:11:30–21:12:00 aralığında ortalama ≈860 pkt/sn (8 port rx+tx; alternatif yol + yük). **`link_up/admin_up` hiçbir satırda 0 olmadı (0/5782)** — GNS3 Suspend OVS port taşıyıcısını düşürmüyor; kesinti yalnızca trafik çöküşü + LLDP yaşı + bağlantı telemetrisinde (`unreceived_pkts_15s`=46–57) görülüyor. Ping: 150 gönderildi, 12 kayıp (hepsi 21:11:14–25 civarı; 138 alındı, %8), kayıp süresi ≈ tespit gecikmesi. İlk ISL trafik düşüşü ile LINK_DOWN arası ≈12 sn (LLDP zaman aşımı).
5. **Eksik Suspend/Resume zamanı tahmin edilerek kayda yazılmadı;** yukarıdaki aralık yalnızca "çıkarım" olarak işaretli.

## 3. Topoloji neden sıfıra düştü?
**Mekanizma bulundu, kök tetikleyici bulunamadı.**
- 21:13:02'de düşen 4 bağlantının hiçbiri kesilmedi: ping sonuna kadar yanıt aldı (21:11:25'ten sonra kayıp yok), `link_up=1`, işaret yok.
- 4 bağlantının LLDP yaşı **aynı anda** artmaya başladı (21:12:47'de 4,3–7,3 sn → 21:13:02'de 12–15 sn) ve 8 ISL portunda rx+tx paketi ~0'a indi (21:12:57'de c544:7 tx de 0 → Controller'ın LLDP sondaları da gitmiyor). Controller–switch OpenFlow bağlantısı canlıydı (port istatistikleri akmaya devam etti), yani keşif (LLDP) akışı tek başına durdu ve ≥12 sn sonra tüm bağlantılar toplu zaman aşımına uğradı.
- Kendiliğinden düzelmedi (21:13→21:16:30, ISL ≈0 pps); Controller yeniden başlatılınca 4 switch/4 bağlantı döndü.
- Sonraki aşama (21:16:30→): flood tree boş iken IPv6 multicast (`33:33:00:00:00:02`, kaynak=anahtar MAC'leri) halkada döndü: ≈2400 PacketIn/poll (~480/sn), ISL ≈1000 pkt/sn, 21:16:52'de tüm portlar DEGRADED. Bu **sonuç**, topoloji kaybı nedeni değil (fırtına 3,5 dk sonra başladı).
- Yan bulgular (kanıt, neden değil): 21:12:41'de 3 switchte 6,5 sn'lik port-örnekleme boşluğu ve AI penceresinde 2,95 sn yayın gecikmesi (≈1,5–2 sn'lik kısa duraksama); `nc` yükü tam o sırada bitti (120 sn zaman aşımı, 21:12:45) — zamansal çakışma, nedensellik kanıtlanmadı. Günlükte Traceback/Exception yok; journald'de 00:12–00:13 +03'te canary/clocksource uyarısı yok (00:05:47 ve 00:18:51'de var).
- **Karıştırıcı faktör:** bu, `SDN_METRIC_LOG=sampled` ile (günlükte `METRIC_LOG mode=sampled`) çalışan ilk deney. Değişiklik yalnızca log satırlarını seyreltir, LLDP/keşif koduna dokunmaz; etkisi olması beklenmez ama **kanıtla dışlanamaz**.

## 6–7. Pencere sınıflaması (hepsi karantina)
A 21:10:20–45 (5, ısınma) · B 21:10:45–21:11:10 (5, yük, Suspend zamanı yok) · C 21:11:10–21:11:45 (8, ilk arıza, işaretsiz) · D 21:11:45–21:12:40 (10, failback sonrası yük) · E 21:12:40–21:13:02 (5, LLDP sessizliği öncesi) · F 21:13:02–21:16:25 (44, topoloji=0, sahte LINK_FAILURE) · G 21:16:25–21:18:28 (21, paket fırtınası). F/G kesin kirli; C yalnızca "operatör işareti olsaydı" aday olabilirdi; B/D yük gözlemi olarak kullanılabilir görünse de Suspend sınırı bilinmediğinden **eklenmedi**.

## 8. CatBoost (SHADOW) — ilk arıza (7 pencere 21:11:10–21:11:40; hepsi `ok`)
- argmax=FAILURE 4 pencerede: 21:11:20 (p=0,896, eşik 0,9'un hemen altı → UNKNOWN), **21:11:25 (0,953 → FAILURE)**, 21:11:30 (0,844), 21:11:35 (0,598). Yalnızca 1 pencere FAILURE *etiketi* aldı (eşik nedeniyle).
- İlk argmax=FAILURE yayını 21:11:25.27, Controller LINK_DOWN'dan ≈1 sn **önce** (yayın = pencere sonu + `emission_delay_s`; `predicted_at_utc` saniye çözünürlüklü). FAILURE etiketi 21:11:30.78, LINK_DOWN'dan ≈4,5 sn sonra. Fiziksel kesintiye (≈21:11:12–14) göre ≈11 sn sonra argmax, ≈17 sn sonra etiket (kesinti zamanı çıkarım).
- Kesinti öncesi 5 pencere LOAD 0,97–0,98; failback sonrası LOAD 0,96 — yük altında arıza ile yük ayırt edildi. `rule_confirmed_failure` bu pencerelerde `False` (kural bayrağı yayın anında LINK_UP sonrası değerlendiriliyor olabilir; incelenmedi).
- Topoloji=0 (21:13:00–21:16:25, 41 pencere): argmax FAILURE **0**; 36 pencere `unavailable` (NaN özellik), 5 pencere NORMAL 0,67–0,88. Model bunu "arıza" saymadı (veri düzleminde ISL zaten boştu); kural motoru ise `rule_confirmed_failure=True` verdi → model/kural çelişkisi, ama bu pencereler etiketlenemez.
- Sonuç: **tanıdı (argmax 4 pencere, 1 etiketli), ancak tek deneyle ve işaretsiz zaman referansıyla başarı oranı/gecikme kesin raporlanamaz.**

## Bir sonraki deney için değişecekler
1. İşaretleri çalıştırmadan önce her terminalde `export SDN_V5_ID=$(cat /tmp/sdn_v5_session.txt)` (veya işaret aracı kimliği dosyadan okusun); `suspend_before/after`, `resume_before/after` zorunlu; eksikse deney otomatik karantina.
2. Yük süresi arıza + failback + 60 sn'yi aşmalı (`timeout 120` yetmedi; yük topoloji olayından önce bitti). Öneri: yük ≥200 sn, ping yükten sonra bitsin.
3. Suspend'den önce `links=4` doğrula; Resume'dan sonra `FAILBACK_COMPLETE` + 30 sn bekle, ancak sonra bitir. Topoloji 4'ün altına (işaretsiz) düşerse deneyi hemen durdur (`SDN_DATASET_STOP_FILE`) ve karantinaya al; paket fırtınasında toplamaya devam etme.
4. Tekrarı bir kez `SDN_METRIC_LOG=full`, bir kez `sampled` ile yapıp LLDP yaşı ve `emission_delay_s` karşılaştır (karıştırıcıyı ele). Her deneyde `grep "METRIC_LOG mode" logs/controller.log` kaydı al.
5. Topoloji kaybı tekrarlarsa Controller'ın o anki durumunu (LLDP gönderim greenlet'i, `ovs-ofctl dump-flows` LLDP/table-miss) yeniden başlatmadan önce kaydet; `received_bytes` dosyası 25 075 000 bayt (≈1,67 Mbps/120 sn) gösteriyor — mesajdaki 2 507 500 değeriyle uyuşmuyor, dosya değeri kullanıldı.
