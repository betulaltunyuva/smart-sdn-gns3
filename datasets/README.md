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
