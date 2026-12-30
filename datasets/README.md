# Aşama 9 – İzleme Verisi ve Veri Seti Oluşturma

Aşama 10'daki AI/Anomaly Agent için port bazlı bir CSV veri seti toplanır. Bu aşamada **yapay zekâ modeli yoktur**; yalnızca veri toplama ve etiketleme altyapısı vardır.

| Dosya | Görev |
|:--|:--|
| `utils/dataset_collector.py` | `PORT_METRICS` (+ `LINK_UP/LINK_DOWN`) olaylarını CSV'ye yazar (EventBus gözlemcisi) |
| `utils/dataset_labels.py` | Etiket kuralları + doğrulanmış anotasyonlarla çevrimdışı etiketleme |
| `tests/test_dataset_collector_offline.py` | GNS3 gerektirmeyen testler |

Monitoring, Failure, Routing ve Recovery Agent'lara dokunulmamıştır. `controller/sdn_controller.py`'de yalnızca guard'lı bir import ve toplayıcıyı kuran birkaç satır vardır.

## 1. Veri toplama

**Varsayılan olarak KAPALIDIR.** Controller'ı ortam değişkenleriyle başlatın:

```bash
SDN_DATASET=1 \
SDN_DATASET_EXPERIMENT=normal_t1 \
SDN_DATASET_LABEL=UNKNOWN \
./start_sdn.sh        # veya: osken-manager --observe-links controller/sdn_controller.py
```

| Değişken | Anlamı | Varsayılan |
|:--|:--|:--|
| `SDN_DATASET` | `1/true/yes/on` ise açık | kapalı |
| `SDN_DATASET_PATH` | CSV yolu (klasör otomatik oluşur) | `datasets/port_metrics.csv` |
| `SDN_DATASET_EXPERIMENT` | Deney/senaryo kimliği | `run-<UTC başlangıç>` |
| `SDN_DATASET_LABEL` | `NORMAL/LOAD/CONGESTION/FAILURE/UNKNOWN` | `UNKNOWN` |
| `SDN_DATASET_LOAD_MBPS` | Operatörün **bildirdiği** uygulanan yük | boş |
| `SDN_DATASET_MAX_MB` | Bu boyutta dosya döndürülür | 50 |

Çalışma biçimi:
- Her `PORT_METRICS` (5 sn'de bir, port başına) bir satırdır. Controller'ın ilk poll'ü *baseline* olduğundan o örnek için satır yoktur (MonitoringAgent hız üretemez).
- Kopya koruması: aynı port için içerik aynı ve <1 sn aralıklı tekrar teslim yazılmaz. Boşta bir portun 5 sn sonraki gerçek örneği **yazılır**.
- Başlık tutarlıdır; dosya varsa satırlar eklenir. Başlığı farklı eski bir dosya **değiştirilmez**, zaman damgalı yeni dosyaya yazılır.
- Hata güvenliği: disk/yazma hatası controller'ı etkilemez; art arda 5 hatada toplayıcı kendini kapatır.
- Uzun süre: dosya `SDN_DATASET_MAX_MB`'a ulaşınca `port_metrics.<UTC>.csv` adıyla döndürülür. Her satır flush edilir (5 sn'de bir yazma, ihmal edilebilir yük).
- `datasets/*.csv` zaten `.gitignore`'dadır.

## 2. CSV alanları

Zaman: `timestamp_utc` = satırın toplayıcıya ulaştığı **controller saatinin** UTC değeri (`YYYY-MM-DDTHH:MM:SS.mmmZ`). Switch tarafı örnek zamanı değildir; `interval_sec` switch port süresinden hesaplanır.

| Alan | Birim / değer | Kaynak |
|:--|:--|:--|
| `timestamp_utc` | UTC ISO-8601 | toplayıcı |
| `experiment_id` | metin | operatör (env) |
| `label`, `label_source` | `NORMAL/LOAD/CONGESTION/FAILURE/UNKNOWN`; `none`, `operator_env`, `annotation:<kanıt>`, `conflict` | bkz. §3 |
| `dpid`, `dpid_hex` | ondalık / 16 hane hex | OpenFlow |
| `port_no`, `port_name` | OpenFlow port no / ad (ör. `eth1`) | PortDesc |
| `link_up` | 1/0, boş=bilinmiyor | PortDesc `OFPPS_LINK_DOWN` (**fiziksel port durumu**) |
| `admin_up` | 1/0 | PortDesc `OFPPC_PORT_DOWN` |
| `isl_port` | 1=LLDP ile switchler arası link görüldü, 0=LLDP link kaybı görüldü, boş=bilinmiyor | `LINK_UP/DOWN` olayları |
| `interval_sec` | saniye | MonitoringAgent |
| `rx_bytes tx_bytes rx_packets tx_packets` | kümülatif sayaç | PortStats |
| `rx_errors tx_errors rx_dropped tx_dropped` | kümülatif sayaç | PortStats |
| `rx_bytes_per_sec tx_bytes_per_sec` | bayt/sn | iki örnek farkı |
| `rx_mbps tx_mbps` | Mbps | iki örnek farkı |
| `throughput_mbps` | Mbps = rx+tx (iki yön toplamı) | MonitoringAgent |
| `rx_pps tx_pps` | paket/sn | iki örnek farkı |
| `packet_rate_pps` | paket/sn = rx+tx | MonitoringAgent |
| `latency_ms` | ms | **ÖLÇÜLMÜYOR – her zaman boş** |
| `e2e_loss_percent` | % | **ÖLÇÜLMÜYOR – her zaman boş** |
| `declared_load_mbps` | Mbps | operatörün bildirdiği değer, **ölçüm değil** |

Boş hücre = "ölçülemedi / bilinmiyor"; `0` = gerçekten sıfır. Desteklenmeyen sayaç (`0xffff…`), negatif, NaN/∞ veya yanlış tipli değerler boş yazılır. Sayaç sıfırlanması (switch yeniden bağlanması) MonitoringAgent'ta yeni baseline olur, bu örnek için satır yazılmaz.

### Doğrudan alınabilenler / ek ölçüm gerekenler

| Durum | Alanlar |
|:--|:--|
| Sistemden doğrudan | tüm sayaçlar, hızlar, `interval_sec`, `link_up`, `admin_up`, `port_name`, `dpid`, `isl_port`, zaman |
| Operatör bildirimi | `experiment_id`, `label`, `declared_load_mbps` |
| **Ek ölçüm gerekli (şu an boş)** | `latency_ms`, `e2e_loss_percent` (uçtan uca ping/iperf kaydından türetilip zamana göre eşlenmeli), gerçek kuyruk doluluğu, link kapasitesi (kullanım yüzdesi için) |

Port hızı/kapasitesi PortDesc'te var ama şu an PORT_METRICS'e taşınmıyor; kullanım yüzdesi için Aşama 9.4'te değerlendirilebilir (agent değiştirmeden).

## 3. Etiketleme yöntemi

Etiketler **ölçümden türetilmez**. Kural: etiket yalnızca operatörün doğruladığı deney senaryosuna aittir.

1. Ham toplama sırasında etiket `UNKNOWN` bırakılır (veya tek etiketli çalışmalar için `SDN_DATASET_LABEL` ile operatör verir → `label_source=operator_env`).
2. Deney sonrası, doğrulanmış aralıkları içeren **anotasyon CSV'si** hazırlanır:

```csv
experiment_id,start_utc,end_utc,label,evidence_type,evidence_note
baglanti_kopmasi_t1,2026-11-23T10:00:00Z,2026-11-23T10:05:00Z,NORMAL,baseline_no_fault,Yük/arıza yok
baglanti_kopmasi_t1,2026-11-23T10:05:00Z,2026-11-23T10:07:00Z,FAILURE,physical_link_down,GNS3'te SW1-SW2 linki Suspend edildi 10:05:02
```

3. Etiketleme (ham dosyaya dokunmaz, var olan çıktının üzerine yazmaz):

```bash
python3 -m utils.dataset_labels datasets/port_metrics.csv anotasyon.csv -o datasets/port_metrics_labeled.csv
```

Aralık: `[start, end)`. Aralık dışı, başka deney veya çelişen aralıklar → `UNKNOWN`.

| Etiket | Kabul edilen `evidence_type` | Not |
|:--|:--|:--|
| `NORMAL` | `baseline_no_fault` | Hata ve yük yok |
| `LOAD` | `traffic_generator` | Bilinen yük üretildi, tıkanıklık kanıtı yok |
| `CONGESTION` | `e2e_loss`, `latency_increase`, `drop_counters` | Yüksek Mbps tek başına yetmez; uçtan uca kayıp/gecikme artışı veya drop artışı ayrıca ölçülmeli |
| `FAILURE` | `physical_link_down`, `port_admin_down`, `node_stopped` | Arıza bilerek ve doğrulanarak uygulanmış olmalı |

**Reddedilen kanıtlar:** `zero_traffic`, `lldp_loss`, `link_removed_event`. Trafiğin sıfır olması FAILURE değildir (ağ boşta olabilir); LLDP link kaybı fiziksel arıza kanıtı değildir (LLDP paket kaybı, timeout vb. nedenlerle de olabilir). Geçersiz anotasyon varsa araç hiçbir çıktı yazmadan hata verir.

## 4. Testler

```bash
python3 -m unittest -v tests.test_dataset_collector_offline
# tüm offline testler:
python3 -m unittest tests.test_failure_agent_offline tests.test_recovery_agent_offline \
  tests.test_routing_agent_offline tests.test_runtime_state_offline tests.test_dataset_collector_offline
```

## 5. Durum (24 Kasım 2026) ve sonraki adımlar

**Yapılanlar:** NORMAL (4189), LOAD (590), CONGESTION (1299) ve FAILURE (295) senaryoları toplanıp etiketlenmiş, birleştirilmiştir: `stage9_birlesik_etiketli.csv` (6373 satır, 31 sütun). Anotasyonlar `annotations_*.csv`, kalite raporu `stage9_kalite_raporu.txt`, ping/`tc` özetleri `*.txt` dosyalarındadır. Ayrıntı: `deneyler/ASAMA_9_VERI_SETI_RAPORU.md`.

**Depoda yalnızca** birleşik veri seti, anotasyonlar, kalite raporu ve küçük metin kanıtları bulunur; ham/ara CSV'ler (`*_ham_kopya`, `*_ayrilmis`, `*_test_araligi`, `port_metrics.csv`, yedekler; toplam ≈73 MB) `.gitignore` nedeniyle yerelde kalır.

**Bilinen eksikler:** `latency_ms`, `e2e_loss_percent`, `declared_load_mbps` boş; sınıflar dengesiz; her sınıf tek deneyle temsil edilir; etiketler deney aralığı düzeyindedir; `experiment_id` / `label_source` model özelliği olarak kullanılmamalıdır.

**Sonraki adımlar (başlanmadı):**

1. Zaman damgalı ping/iperf kaydından `latency_ms` ve `e2e_loss_percent` türetip `timestamp_utc` ile eşleme.
2. Her sınıf için bağımsız tekrar deneyleri; daha yüksek yüklü LOAD deneyi.
3. Aşama 10'a (AI/anomali ajanı) geçmeden önce doğrulama planı.

## 6. Aşama 9.8 – Uçtan uca ping ölçümü ve eşleştirme (kod hazır, gerçek ağda HENÜZ çalıştırılmadı)

| Dosya | Görev |
|:--|:--|
| `utils/e2e_ping_collector.py` | AlpineLinux-1 → AlpineLinux-2 tek paketlik ping'leri (`docker exec <konteyner> ping -c 1 -W 1 <IP>`) sabit aralıkla çalıştırıp ayrı bir CSV'ye yazar |
| `utils/e2e_matcher.py` | Ping CSV'sini port veri setiyle zaman penceresine göre eşleştirip YENİ bir CSV üretir |
| `tests/test_e2e_ping_offline.py` | Çevrimdışı testler (sentetik veri; ağ/docker gerekmez) |

**Ping CSV sütunları:** `run_id, experiment_id, probe_seq, t_sent_utc, t_end_utc, src_node, dst_ip, status, rtt_ms, detail, host`. `status`: `reply` (RTT dolu), `loss` (yanıt yok/ulaşılamaz), `error` (ölçüm yapılamadı: docker/konteyner hatası vb.; **kayıp sayılmaz**).

**Eşleştirme:** port satırı zamanı T, `interval_sec`=I ise pencere `[T-I, T)`. Pencereye düşen ping'lerin ortalama RTT'si `latency_ms`, kayıp oranı `e2e_loss_percent` olur. Şu durumlarda alanlar **boş kalır** (tahmin/interpolasyon yok): ping deneyi aynı `experiment_id`'ye sahip değil; <3 geçerli deneme; pencere kenarları dahil >2,5 sn boşluk; pencerede `error` satırı; birden çok ping çalışması karışıyor; hücre zaten dolu. Nedeni `e2e_match`, kullanılan deneme sayısı `e2e_probes` sütunundadır (Aşama 10'da kalite süzgeci için). Uçtan uca değer yola aittir: aynı turdaki tüm portlar aynı değeri alır.

`declared_load_mbps` bu modüllerce üretilmez/değiştirilmez; operatörün bildirdiği yüktür, ölçüm değildir. Girdi CSV'leri değiştirilmez; çıktı dosyası varsa işlem reddedilir.

```bash
# 1) Salt okunur ön kontrol (ping GÖNDERMEZ)
python3 -m utils.e2e_ping_collector check --gns3-file gns3/Smart_SDN_MultiAgent_v2_Work.gns3 --src-node AlpineLinux-1 --dst-ip <ALPINE2_IP>
# 2) Port toplama ile AYNI deney kimliği ve AYNI makinede (aynı saat):
python3 -m utils.e2e_ping_collector run --experiment-id <ID> --gns3-file gns3/Smart_SDN_MultiAgent_v2_Work.gns3 --src-node AlpineLinux-1 --dst-ip <ALPINE2_IP> --duration 300 -o datasets/e2e_ping_<ID>.csv
# 3) Eşleştirme (yeni dosya yazar)
python3 -m utils.e2e_matcher datasets/<PORT>.csv datasets/e2e_ping_<ID>.csv -o datasets/<PORT>_e2e.csv
```

Testler: `python3 -m unittest -v tests.test_e2e_ping_offline`

### 6.1 LOAD deney sürücüsü (`utils/load_experiment.py`, hazır; gerçek ağda HENÜZ çalıştırılmadı)

A1 → A2 arasında hız sınırlı (`nc`, varsayılan 2 Mbps bildirilen) 60 sn'lik TCP yükü; 15 sn önce / 15 sn sonra uçtan uca ping; A1 `eth0` TX ve A2 `eth0` RX sayaçlarıyla yükün gerçekten oluştuğunun doğrulanması; UTC zaman kaydı; anormallikte (duraksama, Controller bayatlaması/edge_count düşmesi, ping hataları, yüksek yük) güvenli durdurma. Controller `SDN_DATASET_EXPERIMENT`, `SDN_DATASET_PATH`, `SDN_DATASET_LOAD_MBPS` ile BU deney için başlatılmamışsa ön kontrol deneyi başlatmaz.

```bash
python3 -m utils.load_experiment plan        # komutları yazdırır, hiçbir şey çalıştırmaz
python3 -m utils.load_experiment preflight   # salt okunur kontroller
python3 -m utils.load_experiment run --confirm
```
Çıktılar: `e2e_ping_<id>.csv`, `<id>_sayac.csv`, `<id>_ozet.json`, (yalnız doğrulama geçerse) `annotations_<id>.csv`. Testler: `python3 -m unittest -v tests.test_load_experiment_offline`

## 7. Nihai ağ düzeyi veri seti (30 Kasım 2026)

Önceki bölümlerdeki 24 Kasım birleşik port veri seti (6373 satır) tarihsel çıktıdır. Ek deneylerle (§6'daki araçlar dahil; bu araçlarla `s98_load_*` LOAD deneyleri gerçek ağda çalıştırılmıştır) nihai **ağ düzeyi** veri seti üretilmiştir:

`port ölçümleri (birleştirilmiş, 15.282 satır)` → `5 sn UTC pencereleri, ağ düzeyi aday (260 gözlem)` → `en az 50 port koşulu, 2 gözlem elendi` → **`stage9_ag_duzeyi_final.csv` (258 gözlem, 11 deney)**

| Sınıf | Gözlem | Oran | Deney oturumları |
|:--|--:|--:|:--|
| NORMAL | 189 | %73,3 | `stage9_normal_t1` (71), `normal_t2` (48), `normal_t3` (70) |
| LOAD | 27 | %10,5 | `stage9_load_t2` (10, hafif VPCS yükü), `s98_load_t3_retry2` (3, 1 Mbps), `s98_load_t4` (3, 2 Mbps), `s98_load_t5` (11, 2 Mbps) |
| CONGESTION | 32 | %12,4 | `stage9_congestion_t1` (21), `congestion_t3` (11) |
| FAILURE | 10 | %3,9 | `stage9_failure_t1` (5), `failure_t3_retry1` (5) |
| **Toplam** | **258** | | **11 deney** |

Sütunlar (13): `experiment_id, window_start_utc, label, port_count, switch_count, active_port_count, sum_rx_mbps, sum_tx_mbps, max_rx_mbps, max_tx_mbps, max_port_throughput_mbps, link_down_port_count, admin_down_port_count`.

| Dosya | Rol |
|:--|:--|
| `stage9_ag_duzeyi_final.csv`, `stage9_final_kalite_raporu.txt` | Nihai çıktılar |
| `stage9_ag_duzeyi_aday.csv`, `stage9_birlesik_aday_v2.csv`, `stage9_load_etiketli_aday.csv`, `congestion_t3_confirmed_labeled.csv`, `failure_t3_retry1_failure_labeled_2.csv` | Ara çıktılar (süreç belgesi) |
| `annotations_s98_load_t3_retry2.csv`, `annotations_s98_load_t4.csv`, `annotations_s98_load_t5.csv` | LOAD etiket kanıtları |

**Deney kanıtları:** FAILURE (`failure_t3_retry1`): 150 ping, 142 yanıt, 8 kayıp (%5,33); bağlantı kapalıyken aktif bağlantı 3 / aktif recovery oturumu 1 / alternatif yol 1; açıldıktan sonra aktif bağlantı 4 / oturum 0 / tamamlanan failback 1. CONGESTION: 2 Mbps `tc` TBF sınırı ve `tc` düşen paket kayıtları (`congestion_t3`: 108 düşen paket).

**Sınırlamalar:**
- Sınıflar dengeli değildir (NORMAL baskın); FAILURE yalnızca 10 gözlem ve 2 deneyden oluşur.
- Gözlemler aynı deneyden gelen zaman pencereleridir, bağımsız değildir; değerlendirmede deney bazlı ayrım gerekir.
- `latency_ms` ve `e2e_loss_percent` port düzeyinde boş olduğundan özelliklere alınmamıştır.
- Etiket deney düzeyindedir; CONGESTION etiketi her portun ayrı ayrı tıkandığını kanıtlamaz.
- Bozuk `s98_load_t3_port.csv` ve ham deney kayıtları veri setine alınmamıştır.
- Model eğitilmemiştir; başarı ölçütü yoktur. Aşama 10 başlamamıştır.

## 8. Aşama 9 v3 — güncel ağ düzeyi veri seti (1 Aralık 2026)

> **Makine öğrenmesi için kullanılacak güncel veri seti: `stage9_ag_duzeyi_v3.csv`** (441 gözlem, 23 deney, 13 sütun). Diğer CSV'ler tarihsel/ara çıktıdır ve silinmemiştir.

### 8.1 Hangi dosya hangi sürüm?

| Dosya | Satır | Deney | Durum |
|:--|--:|--:|:--|
| `stage9_birlesik_etiketli.csv` | 6373 (31 sütun, port düzeyi) | 4 | İlk veri seti (24 Kasım); tarihsel |
| `stage9_ag_duzeyi_final.csv` | 258 (13 sütun) | 11 | Önceki nihai sürüm (30 Kasım); v3'ün ilk 258 satırı olarak aynen korunmuştur |
| **`stage9_ag_duzeyi_v3.csv`** | **441** (13 sütun) | **23** | **Güncel sürüm**; kalite raporu `stage9_v3_kalite_raporu.txt` |

v3 = 258 eski gözlem (11 deney) + 183 yeni gözlem (12 deney, 1 Aralık 2026). Eski sayılar (6373, 258) geçmiş sürümlere aittir ve v3 için geçerli değildir.

### 8.2 Sütunlar (13)

`experiment_id`, `window_start_utc` (5 sn'lik UTC pencere başlangıcı), `label`, `port_count` (pencerede gözlenen port; 59), `switch_count` (4), `active_port_count`, `sum_rx_mbps`, `sum_tx_mbps`, `max_rx_mbps`, `max_tx_mbps`, `max_port_throughput_mbps`, `link_down_port_count`, `admin_down_port_count`. `experiment_id` ve `label` model özelliği olarak kullanılmamalıdır. `sum_*` değerleri pencere içindeki tüm portların toplamıdır.

### 8.3 Sınıf dağılımı

| Sınıf | Gözlem | Oran | Deney | Deney kimlikleri (gözlem) |
|:--|--:|--:|--:|:--|
| NORMAL | 280 | %63,5 | 5 | `stage9_normal_t1` (71), `normal_t2` (48), `normal_t3` (70), `v3_normal_t1` (33), `v3_normal_t2` (58) |
| LOAD | 53 | %12,0 | 6 | `stage9_load_t2` (10), `s98_load_t3_retry2` (3), `s98_load_t4` (3), `s98_load_t5` (11), `v3_load_t1` (16), `v3_load_t3` (10) |
| CONGESTION | 72 | %16,3 | 6 | `stage9_congestion_t1` (21), `congestion_t3` (11), `v3_cong_manual_20261201_t1..t4` (4 x 10) |
| FAILURE | 36 | %8,2 | 6 | `stage9_failure_t1` (5), `failure_t3_retry1` (5), `v3_fail_manual_20261201_t1` (4), `t2` (5), `t3` (6), `t4` (11) |
| **Toplam** | **441** | | **23** | |

**Veri seti dengesizdir.** NORMAL çoğunluktadır (%63,5), FAILURE yalnızca %8,2'dir. Dengeleme (yeniden örnekleme, SMOTE, silme, ağırlıklandırma) **uygulanmamıştır**; Aşama 10 kapsamındadır.

### 8.4 Etiketleme kanıtları

| Sınıf | Kanıt |
|:--|:--|
| NORMAL | Arıza/yük/`tc` yok; `annotations_v3_normal_t*.csv`, `stage9_v3_experiments/v3_normal_t*_e2e_ping.csv` |
| LOAD | `nc` TCP; sayaçla ölçülen A1 TX / A2 RX: `v3_load_t1` 2,881 Mbps (bildirilen 3,0), `v3_load_t3` 3,385 Mbps (bildirilen 3,5); `v3_load_t*_ozet.json`, `*_sayac.csv`, `annotations_v3_load_t*.csv` |
| CONGESTION | `tc` TBF 1 / 1,5 / 3 / 0,5 Mbps; `tc` düşen paket 119 / 117 / 93 / 124 (`*_tc_sonra.txt`); ping 100/100, ort. RTT 86 / 65 / 47 / 146 ms (`*_ping.txt`); kural deney sonunda kaldırıldı (`*_tc_temizlik.txt`: yalnızca `fq_codel`); `*_annotations.csv` |
| FAILURE | Controller `LINK_FAILURE confirmed` ve `LINK_UP` (`*_controller_events.txt`), `down_utc`/`up_utc` (`*_down.txt`, `*_up.txt`), state kopyaları (`*_state_down.json`, `*_state_after.json`), ping (`*_ping.txt`); `*_annotations.csv` |

FAILURE deneyleri: `t1` ve `t4` aktif trafik yolundaki bağlantıyı keser (alternatif yol + failback tamamlandı; ping kaybı %6 ve %5); `t2` ve `t3` aktif yolda olmayan bağlantıları keser (`RECOVERY SKIPPED reason=no_affected_host_traffic`, ping kaybı %0; recovery/failback uygulanmadı). Kanıtlar `docs/GELISTIRME_GECMISI.md` §19.7'de ayrıntılıdır. Kayıt dosyaları: **`datasets/stage9_v3_experiments/`**.

### 8.5 Başarısız deneylerin ayrılması

Doğrulanmayan denemeler veri setine alınmamıştır: `stage9_v3_experiments/failed_attempts/` (3 deneme: 3 Mbps `host_stall`; 4 Mbps `controller: edge_count=0` ve `host_stall`; hepsi `load_verified=False`, anotasyonsuz). `v3_load_t2_port.csv` (4 Mbps) yerelde kalır, veri setinde yoktur. Eski dönemden bozuk `s98_load_t3_port.csv` ve `congestion_t2_*`, `failure_t2_*`, `failure_t3_*` (retry olmayan) kayıtları da dışarıdadır.

### 8.6 Veri hazırlama

port kayıtları (deney başına `*_port.csv`) → deney anotasyon aralığına sığan 5 sn'lik UTC pencereleri → ağ düzeyi toplama (13 sütun) → en az 50 port koşulu → eski 258 gözlemle birleştirme → v3. Kenar pencerelerden 4'ü CSV'ye alınmamıştır (`v3_load_t3` 10:22:10, `port_count=16`; `v3_load_t1` 10:06:10 ve 10:07:35; `v3_normal_t1` 09:52:05; son üçünün gerekçesi kayıtlı değildir). v3 birleştirme betiği depoda yoktur. Ham `*_port.csv` ve `*_labeled.csv` dosyaları (≈14 MB+) depoya alınmamış, yerelde kalmıştır.

### 8.7 Kalite kontrol sonuçları (1 Aralık 2026, CSV ve ham kayıtlardan yeniden hesaplanarak)

- 441 satır, 23 deney, 13 sütun; sınıf sayıları 280 / 53 / 72 / 36.
- Boş, NaN, sonsuz veya negatif değer: 0. Tekrarlanan satır: 0. Tekrarlanan (deney, pencere): 0.
- Tüm pencereler 5 sn'ye hizalı; bazı deneylerde ardışık pencereler arasında 10 sn (`stage9_congestion_t1`'de bir yerde 30 sn) boşluk vardır; boşluk nedenleri bu doğrulamada incelenmemiştir. Her deneyde tek etiket. `switch_count=4`, `port_count=59` her satırda.
- Eski 258 satır `stage9_ag_duzeyi_final.csv` ile birebir aynı.
- 183 yeni satır: `sum_rx/tx`, `max_rx/tx`, `max_port_throughput`, `port_count`, `switch_count`, `link_down_port_count` ve `admin_down_port_count` ham port CSV'lerinden yeniden hesaplandı; **0 uyuşmazlık**.
- 4 yeni FAILURE deneyinde `link_down_port_count = admin_down_port_count = 0`'dır ve bu ham kayıtlarla tutarlıdır (tüm port satırlarında `link_up=1`, `admin_up=1`): GNS3 Suspend/Resume OVS port durumunu değiştirmemiş, arıza yalnızca Controller topoloji olaylarında görünmüştür.

### 8.8 Sınırlamalar ve değerlendirme kuralları

- **Gözlemler bağımsız değildir.** Aynı deneyin ardışık 5 sn pencereleri güçlü biçimde ilişkilidir. Eğitim/test ayrımı **deney bazlı** olmalıdır (aynı `experiment_id` hem eğitimde hem testte bulunmamalı); satır bazlı rastgele bölme sızıntı yaratır. Bağımsız birim 23 deneydir; FAILURE ve CONGESTION için 6'şar deney vardır.
- **Dengesizlik:** NORMAL %63,5, FAILURE %8,2; dengeleme kararı Aşama 10'dadır.
- **FAILURE ayrılabilirliği kanıtlanmış değildir:** 36 FAILURE satırının yalnızca 5'inde (`stage9_failure_t1`) `link_down`/`admin_down` > 0; ortalama `sum_rx_mbps` FAILURE ≈ 0,009, NORMAL ≈ 0,003, LOAD ≈ 4,3, CONGESTION ≈ 3,1. Arızalar yalnızca `t1`/`t4`'te aktif yoldaydı. FAILURE için olay tabanlı özellik gerekebilir.
- Etiketler deney düzeyindedir; CONGESTION etiketi her portun tıkandığını kanıtlamaz. CONGESTION'daki iki yönlü trafik bildirimi kayıt dosyalarından doğrulanamamıştır.
- İşlemler elle yürütüldüğünden zaman sınırlarında birkaç saniyelik belirsizlik vardır.
- `latency_ms`/`e2e_loss_percent` ağ düzeyi özelliklerde yoktur.
- Model eğitilmemiştir; hiçbir başarı ölçütü yoktur. Aşama 10 başlamamıştır.

### 8.9 v4 BATCH3 aday veri seti (7 Aralık 2026)

> Önceki bölümler değiştirilmemiştir. **Bu sürüm FINAL değil, ADAY veri setidir.** Model eğitilmemiştir; SMOTE/yeniden örnekleme yoktur.

- **Dosyalar:** `stage10_ag_duzeyi_v4_batch3_aday.csv` (565 gözlem × 13 sütun), `stage10_ag_duzeyi_v4_batch3_ozellikli_aday.csv` (565 × 54: 13 temel + 41 özellik), `stage10_v4_batch3_dogrulama.json`, `stage10_v4_batch3_grup_haritasi.csv`, `stage10_v4_batch3_unknown_pencereler.csv` (62 pencere, aday dosyada yok), `stage10_v4_batch3_deney_kayit.json`, `stage10_v4_batch3_durum_raporu.md`, `stage10_v4_manual/annotations_v4_batch3_yeni.csv`. Üretici: `ml/build_v4_batch3.py`.
- **Sınıflar (dengesiz):** NORMAL 280 (%49,6), LOAD 88 (%15,6), CONGESTION 110 (%19,5), FAILURE 87 (%15,4); 40 deney kimliği, FAILURE 14 grup.
- **Yeni:** 15 FAILURE (`v4_div_fail_ovs2_ovs4_t1` 9, `v4_div_fail_ovs3_ovs4_t1` 6). Önceki 550 satır değiştirilmedi.
- **Bilinen sınırlılık:** bu iki deneyde etiket başlangıç kuralı farklıdır — ovs2_ovs4: Controller `LINK_FAILURE`; ovs3_ovs4: operatör down + 3 sn pay (Controller 11 sn gecikmeli; `rx_packets` donması ham kayıtla doğrulandı). Karantina: ovs3_ovs4 11:34:15–11:34:20 (LLDP bozulması), sonrası dışarıda.
- **Eksikler:** yeni dönemde baseline işaretli NORMAL yok; FAILURE çeşitliliği düşük; temel 13 sütunda FAILURE NORMAL'den ayrılamıyor; LOAD/CONGESTION hız çakışması; eğitimde deney bazlı bölme şart.
- **Not:** `datasets/*.csv` `.gitignore` ile dışlanır; batch3 CSV'leri depoya açık dosya adıyla zorla eklenmiştir. Ham port CSV ve loglar depoda yoktur.

### 8.10 v4 BATCH4 aday veri seti (7 Aralık 2026)

> Önceki bölümler değiştirilmemiştir. **Bu sürüm FINAL değil, ADAY veri setidir ve dengesizdir.** Model eğitilmemiştir; SMOTE/yeniden örnekleme yoktur.

- **Dosyalar:** `stage10_ag_duzeyi_v4_batch4_aday.csv` (579 × 13), `stage10_ag_duzeyi_v4_batch4_ozellikli_aday.csv` (579 × 54), `stage10_v4_batch4_dogrulama.json`, `stage10_v4_batch4_grup_haritasi.csv`, `stage10_v4_batch4_unknown_pencereler.csv` (31 pencere, aday dosyada yok), `stage10_v4_batch4_deney_kayit.json`, `stage10_v4_batch4_durum_raporu.md`, `stage10_v4_manual/annotations_v4_batch4_yeni.csv`. Üretici: `ml/build_v4_batch4.py`.
- **Sınıflar:** NORMAL 280 (%48,4), LOAD 95 (%16,4), CONGESTION 117 (%20,2), FAILURE 87 (%15,0); 42 deney kimliği; oran 3,22.
- **Yeni:** LOAD +7 (`v4_cmp_tcp_load_20261207T165602Z`), CONGESTION +7 (`v4_cmp_tcp_congestion_20261207T165943Z`); aynı çift-duyarlı grup `v4_cmp_tcp_20261207T1656` (eğitim/test ayrımında birlikte). Önceki 565 satır değiştirilmedi.
- **Bilinen sınırlılıklar:** trafik komutu/hedef hız kayıtlı değil (aynı komut kanıtlanamadı); `ping_end`, `tcp_bytes`, `receiver_error`, `tc_apply_*` işaretleri yok; CONGESTION'da 17:00:13 tek bağlantı `LINK_DOWN`/`LINK_FAILURE` olayı (neden bilinmiyor, etiket aralığı ve özellikleri etkilemedi); batch3'ten gelen FAILURE başlangıç kuralı farkı.
- **Eksikler:** yeni dönemde baseline işaretli NORMAL yok; FAILURE çeşitliliği düşük; LOAD/CONGESTION hız çakışması; eğitimde deney bazlı ve çift-duyarlı bölme şart.
- **Not:** `datasets/*.csv` `.gitignore` ile dışlanır; batch4 CSV'leri açık dosya adıyla zorla eklenmiştir. Ham port CSV ve loglar depoda yoktur.
