# Aşama 10 — v4 BATCH4 aday veri seti: durum raporu (7 Aralık 2026)

Yalnızca çevrimdışı veri işleme ve log incelemesi yapıldı. **Model eğitilmedi, SMOTE yok, yeni deney yapılmadı, NORMAL eklenmedi, GNS3/Controller/Docker'a ve AI Agent'a dokunulmadı.** Önceki dosyalar değişmedi (batch3 aday, özellikli aday ve grup haritası SHA-256 aynı; yeni aday dosyanın ilk 565 satırı batch3 ile bayt bayt aynı). **Veri seti FINAL değildir; mevcut sürüm bir ADAY veri setidir ve hâlâ dengesizdir.**

Üretici betik: `ml/build_v4_batch4.py` (batch3'ün pencereleme ve 41 özellik çekirdeğini aynen kullanır; çıktıları `x` kipiyle yazar, var olan dosyayı ezmez).

## 1. Sınıf dağılımı (579 gözlem × 54 sütun, 42 deney kimliği)

| Sınıf | Önceki (565) | Yeni | **Güncel (579)** | Güncel % | Bağımsız grup (deney kimliği) |
|---|---:|---:|---:|---:|---:|
| NORMAL | 280 | 0 | **280** | %48,4 | 5 |
| LOAD | 88 | +7 | **95** | %16,4 | 12 |
| CONGESTION | 110 | +7 | **117** | %20,2 | 12 |
| FAILURE | 87 | 0 | **87** | %15,0 | 14 |
| **TOPLAM** | 565 | **14** | **579** | %100 | 42 (çift-duyarlı 37) |

- **Dengesizlik oranı** (en büyük / en küçük sınıf): **3,22** (NORMAL 280 / FAILURE 87); batch3'te de 3,22. Veri seti dengesizdir; dengeleme uygulanmamıştır.
- Yeni 14 gözlemin tamamı LOAD (7) ve CONGESTION (7).
- UNKNOWN (yeni iki deney): **31 pencere** (etiket öncesi 17, sonrası 9, geçiş/pay 4, <50 port 1); aday dosyaya alınmadı, NORMAL yapılmadı (`datasets/stage10_v4_batch4_unknown_pencereler.csv`).

## 2. Yeni deneyler: dosyalardan doğrulanan sonuçlar

Karşılaştırmalı LOAD–CONGESTION çifti. Grup haritasında iki deney **aynı çift-duyarlı grupta** (`v4_cmp_tcp_20261207T1656`); eğitim/test ayrımında ikisi aynı tarafa konmalıdır.

| | LOAD `v4_cmp_tcp_load_20261207T165602Z` | CONGESTION `v4_cmp_tcp_congestion_20261207T165943Z` |
|---|---|---|
| Operatör işaretleri (UTC) | ping_start 16:57:28, load 16:57:36–16:58:22 | ping_start 17:00:51, load/limit 17:00:59–17:01:44 |
| **Etiket aralığı** (+3 / −3 sn pay) | **16:57:39 – 16:58:19** | **17:01:02 – 17:01:41** |
| Etiketli pencereler | 16:57:40 … 16:58:10 (**7**) | 17:01:05 … 17:01:35 (**7**) |
| Ping | 75/75, %0 kayıp, ort. 5,341 ms | 75/75, %0 kayıp, ort. 88,180 ms (maks 166,6) |
| RTT medyanı önce → sırasında | 4,82 → 5,75 ms | 4,98 → 145,78 ms (**29,3×**) |
| Alınan TCP | 8.700.000 bayt / 46 sn = **1,513 Mbps** | 5.540.000 bayt / 45 sn = **0,985 Mbps** |
| Ana makine portu (medyan rx) | 1,612 Mbps | 1,006 Mbps |
| Tel/alıcı bayt oranı | 1,05 | 1,07 |
| tc | yok | TBF 1 Mbit, `dropped 100`, `overlimits 7701`; alıcı hızı sınırın %98,5'i; `tc_restored`'da fq_codel, TBF yok |
| Telemetri (etiket aralığı) | hep `up`, `mismatch_ratio` maks 0,016 | hep `up`, `mismatch_ratio` maks 0,002 |
| Toplayıcı boşluğu | yok | yok |
| Port CSV | 1342 satır, 59 port/pencere | 1298 satır, 59 port/pencere |

- CONGESTION kapıları geçti: `dropped > 0`, tc geri alındı, hız ≤ sınırın %102'si, RTT ≥ 3× artış. RTT sıçraması limit başlangıcından 1 sn sonra (17:01:00), normale dönüş limit bitişinden 1 sn sonra (17:01:45).
- 30 sn geçmiş yeterli: etiket başlangıcından önce LOAD'da 46,2, CONGESTION'da 43,9 sn port kaydı var.
- **Hız karşılaştırması:** her iki deneyin hız aralığı eski LOAD ve CONGESTION aralıklarının içinde (yeni LOAD `max_port_throughput` 1,62–1,66 Mbps, yeni CONG 1,03–1,05 Mbps). Çift içinde hız farkı belirgin, ama genel LOAD–CONGESTION çakışması çözülmedi.
- **Kullanılan özellikler:** batch3 ile aynı 13 temel sütun + 41 özellik (yalnızca port metriklerinden): `sum_rx_pps, sum_tx_pps, sum_pps, max_pps, rx_tx_pps_asym, rx_tx_bytes_asym, mean_rx_pkt_bytes, mean_tx_pkt_bytes, isl_mean_pkt_bytes, nonisl_mean_pkt_bytes, isl_pps_sum, nonisl_pps_sum, isl_to_nonisl_pps_ratio, link_pps_max/min/std, link_top_share, n_links_pps_gt1, link_mismatch_sum_pps, link_mismatch_max_pps, link_mismatch_ratio_max, isl_tx_only_ports, isl_rx_pps_min, isl_tx_pps_min, switch_pps_max/min/std, switch_traffic_entropy, switch_top_share, sum_pps_ratio_ref, rx_mbps_ratio_ref, rx_mbps_cv6, link_shift_l1, link_drop_max, link_rise_max, n_links_dropped, stalled_active_ports_15s, isl_rx_silent_ports_15s, link_unreceived_pkts_15s_sum/max, isl_rx_pkts_15s_min`. Controller olayları, link telemetrisi ve ping/tc **model girdisi değildir**; yalnız etiket doğrulamasında kullanıldı.
- **Özellik güvenilirliği:** eski 565 satırın özellikleri yeniden üretilince 0 uyuşmazlık; gelecek-sızıntı testi (pencereden sonraki veriyi silince özellik değişiyor mu) yeni 14 satırda 0; yeni satırlarda NaN yok; tekrar eden (deney, pencere) 0, eski veriyle zaman kesişimi 0, sayısal kopya 0.

## 3. CONGESTION sırasında 17:00:13 olayının incelenmesi (Controller)

**Kaynaklar:** `v4_cmp_tcp_congestion_…events.jsonl`, `…link_telemetry.jsonl`, ham port CSV, `logs/controller.log` (yalnızca okundu), `sdn_controller.py` (yalnızca okundu).

### Gözlenen olay zinciri (events.jsonl, UTC)

| Zaman | Olay |
|---|---|
| 16:59:54.916 | Controller günlüğü başladı (süreç 17696); topoloji boş |
| 17:00:00.368–.645 | Dört bağlantı keşfedildi (`LINK_UP` ×4) |
| **17:00:13.164** | `TOPO_LINK_REMOVED` → `LINK_DOWN` → **`LINK_FAILURE`** (`8f46:17 ↔ 3841:4`), `ALTERNATIVE_PATH` (3 sıçrama, `8f46→ae4b→c544→3841`) |
| **17:00:14.099** | Aynı bağlantı `TOPO_LINK_ADDED` / `LINK_UP` (kesinti ≈ 0,93 sn) |
| sonrası | 17:02:18'e kadar başka bağlantı olayı yok; periyodik topoloji özetleri 4 bağlantı |

`controller.log`: `LINK_REMOVED … toplam aktif link sayısı=3` → `LINK_DOWN detected` → `LINK_FAILURE confirmed` → `ALTERNATIVE_PATH … excluded_edges=0` → `[RECOVERY] REQUEST` → **`[RECOVERY] SKIPPED reason=insufficient_forwarding_context known_hosts=1`**. Yani kurtarma akışı kurulmadı; dört bağlantılı bir toplu çöküş değil, yalnız tek bağlantı.

### Gerçek bağlantı kesintisi mi, LLDP keşif hatası mı?

**Kesin kanıt yok; neden BİLİNMİYOR.** Toplanan bulgular:

| Bulgu | Yorum |
|---|---|
| Bağlantı eklendikten yaklaşık 12,8 sn sonra düştü; 0,93 sn sonra aynı port çiftiyle geri geldi | Fiziksel kopuş için çok kısa ve operatör Suspend/Resume kaydı (`down`/`up`) **yok**; bu deneyde arıza işareti de yok |
| `link_telemetry` 17:00:13.099: dört bağlantının hepsinin `lldp_age` değeri 8,9–10,7 sn (düşen bağlantı `8f46:17 ↔ 3841:4` için 10,65 / 10,45 sn, en yüksekler arasında); 17:00:18'de ≈1–3 sn | LLDP yaşı sınıra yakın; düşüş LLDP süre aşımıyla **uyumlu** ama bu bir **çıkarım**, doğrudan kanıt değil |
| Portlar kesintisiz `link_up=1`, `admin_up=1`, `isl_port=1` (port CSV 17:00:18'den sonra; tüm dosyada `isl_port=0` satırı 0); aynı portlarda `rx_packets`/`tx_packets` artmaya devam ediyor | Fiziksel kopuş lehine kanıt yok. Ancak port CSV **17:00:18'de başlıyor**; 17:00:13 anı için port sayacı **yok**, bu yüzden sayaçlarla çürütülemiyor/kanıtlanamıyor |
| Aynı oturumda ilk 18 sn'de keşif dalgalanması; önceki deneylerde ilk `LINK_DOWN` zamanları 49,8–125 sn (enjekte arıza veya `v4b_load_2` donması) | Bu zamanlama önceki deneylerden **farklı**; tekrarlanan bir örüntü değil, tek örnek |
| `controller.log` satırları zaman damgası taşımıyor, LLDP ayrıntısı/neden yok | Kök neden günlükten **belirlenemez** |
| Controller kaynak kodu (`link_delete_handler`) yalnız OS-Ken `EventLinkDelete`'e tepki verir; yorum: "port down / LLDP timeout" | Silme nedeni (port down mı, LLDP zaman aşımı mı) olay kaydına yazılmıyor |

**Sonuç:** "Sahte/geçici topoloji keşfi olayı olması muhtemel (LLDP yaşının sınıra yakın olmasıyla uyumlu), fakat fiziksel kesinti dışlanamıyor; **neden bilinmiyor**." Ping bu zamanı kapsamıyor (ana ping 17:00:51'de başladı); ısınma pingi (20 gönderilen, 11 alınan, ilk 9 kayıp) zamanı kayıtlı olmadığından olayla ilişkilendirilemedi. Bu bir **Controller/telemetri sorunu olarak kayıtlıdır**; kök neden analizi yapılmadı (Controller'a dokunulmadı).

### Yeni 7 CONGESTION gözleminin özellikleri etkilendi mi? — **Hayır** (kanıtlı)

- Olay (17:00:13–14) ilk etiketli pencereden (17:01:05) **51 sn önce**; özelliklerin en eski kullandığı bakış kovası 17:00:35 (30 sn geçmiş), yani olaydan **21 sn sonra**. Sayaç geri bakışı 15 sn, referans geçmişi 30 sn.
- **Duyarlılık testi:** özellikler panel yalnız 17:00:20 ve sonrasıyla, sonra yalnız 17:00:35 ve sonrasıyla yeniden hesaplandı → 7 gözlemin 41 özelliğinde **0 farklı değer, 0 yeni NaN**.
- Etiket aralığı (17:01:02–17:01:41) telemetride hep `up`; etiket aralığında ve 15 sn öncesinde ariza benzeri olay yok (kapı: geçti). Olay ayrıca port CSV'nin başlamasından önce olduğundan hiçbir port satırını etkilemiyor.

## 4. Aynı trafik üretim komutu kanıtı — EKSİK

- `*_traffic.txt` dosyalarında yalnız `Terminated` yazıyor; **komut, hedef hız, hedef süre kayıtlı değil**. `meta.json` `params` alanı iki deneyde de boş.
- Dolaylı destek (kanıt değil): aynı git commit (`7b66f14`) ve host; aynı aktif port kümesi (`3841:4`, `3841:18`, `8f46:17`, `8f46:18`); LOAD ve CONGESTION'da `received_bytes.txt` üretimi aynı.
- **Uygulanan trafik ile gerçekleşen hız ayrı değerlendirildi:** uygulanan (hedef) hız bilinmiyor; gerçekleşen TCP hızı LOAD 1,513, CONGESTION 0,985 Mbps (oran 0,65). CONGESTION'daki fazla tel baytı (1,07) düşen paketlerin yeniden gönderimiyle uyumlu. İki deneyin gerçekten aynı komutla çalıştığı **kanıtlanamadı**; çift "varsayım olarak" karşılaştırmalı kabul edildi.
- Eksik işaret dosyaları: `ping_end`, `tcp_bytes`, `receiver_error`, `tc_apply_before/after`. CONGESTION'da `limit_start`, `load_start` ile aynı saniyede (17:00:59); tc'nin tam uygulanma anı kayıtlı değil (RTT sıçraması 1 sn sonra başladığı için etiket aralığı etkilenmedi).

## 5. Gelecek deneyler için metadata önerisi

Amaç: komut, hedef hız ve gerçek hızın deney `meta.json`'una **otomatik** yazılması. (Öneri; kod değiştirilmedi.)

```json
{
  "traffic": {
    "command_client": "nc 10.0.0.102 5001 < /dev/zero",
    "command_server": "nc -l -p 5001 > /dev/null",
    "tool_versions": {"nc": "…"},
    "protocol": "TCP",
    "src_host": "…", "dst_host": "…",
    "target_rate_mbps": null,
    "target_duration_s": 45,
    "started_utc": "…", "ended_utc": "…",
    "bytes_received": 8700000,
    "achieved_mbps": 1.513,
    "receiver_error": ""
  },
  "congestion": {
    "tc_apply_utc": "…", "tc_clear_utc": "…",
    "tc_rate_kbit": 1000, "tc_burst": "15Kb", "tc_latency_ms": 50,
    "tc_stats_after": {"dropped": 100, "overlimits": 7701},
    "tc_restored_qdisc": "fq_codel"
  },
  "marks": {"ping_end_utc": "…", "baseline_start_utc": "…", "baseline_end_utc": "…"},
  "controller": {"session_start_utc": "…", "topology_stable_utc": "…", "link_events_before_label": []}
}
```

1. Başlatma betiği komutu ve hedef hızı `meta.json`'a deney **başında** yazmalı; çalışma sonunda gerçek hız, bayt ve hata çıktısı eklenmeli (aynı `experiment_id` ile).
2. Her iki deney türünde aynı komut şablonu kullanılmalı; `command_client` karşılaştırma çiftinde **bayt bayt aynı** olduğu otomatik denetlenmeli.
3. `Terminated` gibi çıktılar yerine yapılandırılmış sonuç dosyası (JSON) üretilmeli.
4. Tüm zorunlu işaretler (`ping_end`, `tc_apply_*`) eksikse deney etiketleme kapısında **uyarı/ret** olmalı.
5. Deney başlamadan önce topoloji kararlılığı beklenmeli (örn. ≥ 30 sn kesintisiz 4 bağlantı); başlangıç dalgalanması `controller.link_events_before_label` alanına yazılmalı. `LINK_REMOVED` olay kaydına neden (port down / LLDP timeout) eklenmesi, bu tür olayların kök nedenini ayırt etmek için gerekli.
6. Port toplama, Controller başlangıcıyla birlikte (ilk keşiften itibaren) başlamalı; böylece keşif dalgalanmaları sayaçlarla doğrulanabilir.
7. Baseline (NORMAL) için `baseline_start/end` işaretleri zorunlu olmalı.

## 6. Üretilen dosyalar

`datasets/stage10_ag_duzeyi_v4_batch4_aday.csv` (579×13), `datasets/stage10_ag_duzeyi_v4_batch4_ozellikli_aday.csv` (579×54), `datasets/stage10_v4_batch4_dogrulama.json`, `…_grup_haritasi.csv`, `…_unknown_pencereler.csv`, `…_deney_kayit.json`, `datasets/stage10_v4_manual/annotations_v4_batch4_yeni.csv`, bu rapor ve `ml/build_v4_batch4.py`. Ham port CSV, events/telemetri JSONL ve loglar depoya konmamıştır.

## 7. Veri setinin hâlâ eksik olduğu yönler

1. **Dengesizlik:** NORMAL %48,4, FAILURE %15,0; oran 3,22. Dengeleme yok.
2. **NORMAL:** 280 gözlem yalnız 5 grupta, hepsi 6 Aralık öncesi; 6 Aralık sonrası baseline işaretli NORMAL yok (dönem karışıklığı). `v4_smoke_20261206T171130Z` adayı eklenmedi.
3. **FAILURE:** çeşitlilik düşük (aynı bağlantılar, yüksüz ağırlıklı); iki yeni FAILURE deneyinde etiket başlangıç kuralı farklı (bkz. batch3 raporu); temel 13 sütunda FAILURE ≈ NORMAL.
4. **LOAD/CONGESTION:** hız profilleri çakışıyor; iki deneyin aynı komutla çalıştığı kanıtlanamıyor, uygulanan hız kayıtlı değil; tek üreteç (TCP).
5. **Controller:** 17:00:13 olayının nedeni bilinmiyor; `LINK_REMOVED` nedeni kaydedilmiyor.
6. **Canlı Agent:** Agent bugün 41 özellikten yalnız 4'ünü üretiyor.
7. **Topoloji tek**; eğitimde deney bazlı bölme ve çift-duyarlı gruplama şart.
