# Özellik kullanılabilirlik envanteri (23 deney)

Kaynak: yerel ham kayıtlar (`datasets/*_port.csv`, `port_metrics.csv`, `stage9_v3_experiments/`). `ml/extract_port_features.py` ile çıkarıldı; v3 CSV'ye dokunulmadı.

| Özellik grubu | Mevcut deney | Durum / karar |
|:--|:--:|:--|
| Port hız/trafik toplamları (v3 CSV'deki 8 özellik) | 23/23 | Kullanılıyor (base) |
| Port paket hızları (`packet_rate_pps`, `rx_pps`, `tx_pps`) toplam/maks | 23/23 | **Kullanılabilir** → `ext` |
| Geçmişe bakan trafik değişimi (fark, hareketli ort./std, düşüş oranı) | 23/23 | Kullanılıyor (temporal) |
| `rx_dropped`/`tx_dropped` farkı, **trafik taşıyan portlar** | 23/23 ölçülmüş | **Hep 0** (hiçbir sınıfta bilgi yok). CONGESTION kayıpları host `tc` kuyruğunda oluşur, OVS sayaçlarına yansımaz |
| `tx_dropped` farkı, **boşta (paketsiz) portlar** | 12/23'te >0 | **Güvenilmez / karıştırıcı:** NORMAL deneylerinde ve `v3_load_t1`'de 0; 1 Aralık'ta yük (`v3_load_t3`) sonrası başlayıp tüm FAILURE ve CONGESTION'larda var → oturum/zaman artefaktı (flood paketlerinin bağlı olmayan portlara düşmesi). Modele alınmaz; yalnızca `ext_confounded` tanı setinde gösterilir |
| `rx_errors`, `tx_errors` | 23/23 ölçülmüş | Hep 0 → bilgi yok |
| Sayaç sıfırlanması (negatif fark) | 0 | Hiç görülmedi; mantık yine de negatif farkı eksik sayar. İlk örnek/>7,5 sn boşluk eksik sayılır (NORMAL'de pencere başına 59 port yalnızca ilk pencerede) |
| Ham CSV'de bozuk satır | 1 satır (NUL baytı) | Atlandı, düzeltilmedi |
| `latency_ms`, `e2e_loss_percent` (port satırı sütunları) | 0/23 | Tamamen boş |
| Zaman damgalı e2e ping (`*_e2e_ping.csv`, `e2e_ping_*.csv`) | 7/23 (`v3_normal_t1/t2`, `v3_load_t1/t3`, `s98_load_t3_retry2/t4/t5`) | **Eksik:** CONGESTION ve FAILURE deneylerinde yok → sınıflar arası karşılaştırılamaz. Ham `*_ping.txt` dosyalarında satır zaman damgası yok (seq'ten zaman geri kurmak varsayım gerektirir; yapılmadı) |
| Controller olayları (`LINK_DOWN`, `LINK_FAILURE`, `PORT_FAILED`, `NO_ALTERNATIVE_PATH`, topoloji) | 9/23 (v3 FAILURE x4, v3 CONGESTION x4, `failure_t3_retry1`) | **Eksik ve zaman damgasız** (günlük satırlarında saat yok; yalnızca deney düzeyi). Pencereye atanamaz; eksik 14 deney için üretilmez. Ayrıca `LINK_FAILURE` etiketi doğrudan veren bir olaydır → pencere özelliği olarak kontrolsüz eklenmez |
