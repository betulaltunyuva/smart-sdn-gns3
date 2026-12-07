# Yeni manuel deneyler için kayıt altyapısı — kılavuz (Aşama 10)

Bu altyapı **hiçbir deneyi yürütmez**. GNS3 Suspend/Resume, LOAD, `tc` ve ping adımlarını **siz elle** (ChatGPT'nin verdiği komutlarla) yaparsınız; araçlar yalnızca zamanı UTC olarak kaydeder, ham dosyaları kopyalar/doğrular ve etiket aralığını önerir. Kayıt araçları standart kütüphane ile çalışır (`python3`, proje kökünden), saniyeden kısa sürer.

## Neler kaydedilir
| Mekanizma | Dosya | Açma |
|:--|:--|:--|
| Port CSV (mevcut) + **durdurma denetimi** | `<RAW>/<ID>_port.csv`, `*.session.json` | `SDN_DATASET=1`, **`SDN_DATASET_STOP_FILE`** veya `SDN_DATASET_MAX_SECONDS` |
| **Zaman damgalı olay günlüğü** (JSONL) | `<RAW>/<ID>.events.jsonl` | `SDN_EVENT_LOG=1` |
| **Bağlantı iki-uç telemetrisi** (JSONL) | `<RAW>/<ID>.link_telemetry.jsonl` | `SDN_LINK_TELEMETRY=1` |
| Deney kaydı: kimlik, tür, eylem zamanları, ping, tc, bütünlük | `datasets/manual_runs/<ID>/` | `python3 -m utils.experiment_record …` |

Hepsi **varsayılan KAPALI**; açılmazsa Controller davranışı bire bir aynıdır. Gözlemciler yalnızca okur: EventBus'a olay yayınlamaz, payload'ı değiştirmez, hata olursa kendini kapatır.

Olay günlüğü olayları: `LINK_DOWN, LINK_UP, LINK_FAILURE, PORT_FAILED, PORT_RECOVERED, ALTERNATIVE_PATH, PATH_ACTIVE, FAILBACK_COMPLETE` (+ `PORT_DEGRADED, FAILBACK_PENDING/START, FLOW_INSTALL_START, NO_ALTERNATIVE_PATH, TOPO_LINK_ADDED/REMOVED, SWITCH_REMOVED, PORT_STATE_CHANGE, TOPOLOGY_SNAPSHOT, JOURNAL_START/STOP`). Her satırda `t_utc, t_epoch, t_mono, seq, experiment_id, session_id, event, source (bus|log|journal), src/dst dpid+port veya dpid+port`.

## Ölçümler: gerçek zamanlı mı, sonradan mı?
| Ölçüm | Nerede | AI Agent'ta canlı üretilebilir mi |
|:--|:--|:--|
| RX/TX paket sayaçları, pps, bayt hızı, hata/düşme sayaçları | port CSV + `link_telemetry` | **Evet** (PORT_METRICS yükü) |
| Port link/admin durumu | port CSV, `PORT_STATE_CHANGE` | Durum **evet**; değişim olayı sonradan (Agent kendi türetebilir) |
| Bağlantının iki ucundaki paket farkı (`mismatch`, `unreceived_15s`) | `link_telemetry` | **Evet** (PORT_METRICS + statik topoloji) |
| Switch/bağlantı sayısı, uç portlar | `TOPOLOGY_SNAPSHOT` | Statik `ml/topology_v4.json` ile evet; **dinamik değişim sonradan** (köprü LINK_DOWN iletmez) |
| LLDP son görülme yaşı | `link_telemetry.lldp_age_s` (os_ken `switches`) | **Hayır, yalnızca sonradan** (köprü iletmiyor); okunamazsa `null` + `lldp_unavailable` |
| Controller olayları (LINK_FAILURE, PORT_FAILED, …) | olay günlüğü | **Sonradan / denetim**; etiketin doğrudan karşılığı → **model girdisi YASAK** |
Ölçülemeyen değer her zaman `null` + `quality` nedeni (`stale_*`, `missing_*`, `no_history_15s`, `counter_reset`, `lldp_unavailable`); asla 0 yazılmaz.

## Her deney için adımlar (kopyala-yapıştır)
Proje kökünde. `ID` **boş bırakılamaz** (araç reddeder; eski `_up.txt` hatası tekrarlanmasın).
```bash
ID=v5_fail_t1                                   # türe göre: v5_normal_t1 / v5_load_t1 / v5_cong_t1 / v5_fail_t1
R="python3 -m utils.experiment_record"
$R init $ID --type FAILURE --param link=a6e4:17-ee18:4 --param probe=1pps     # NORMAL|LOAD|CONGESTION|FAILURE
$R controller-env $ID                           # basılan export satırlarını controller'ı başlatan terminalde çalıştırın,
                                                # sonra controller'ı (start_sdn.sh) o terminalde başlatın
$R check-controller --expect-id $ID             # kimlik/gözlemciler/durdurma denetimi doğru mu?
```
Eylemleri yaparken **hemen öncesinde/sonrasında** işaretleyin (komut dönmeden önce `_before`, döndükten sonra `_after`):
```bash
$R mark $ID exp_start
#  ping'i başlatın:  ping ... | tee /tmp/$ID.ping.txt   (mümkünse -D ile zaman damgalı)
$R mark $ID ping_start
#  ≥30 sn bekleyin (taban çizgisi)
# --- FAILURE ---
$R mark $ID suspend_before ; <GNS3 Suspend> ; $R mark $ID suspend_after
$R mark $ID resume_before  ; <GNS3 Resume>  ; $R mark $ID resume_after       # Resume ZORUNLU
# --- LOAD ---   load_start ... load_end
# --- CONGESTION ---  tc_apply_before/after, load_start, ... tc_clear_before/after, load_end
#  ≥30 sn bekleyin (toparlanma/kuyruk)
$R mark $ID ping_end ; $R mark $ID exp_end
touch /tmp/$ID.STOP                             # port CSV toplamasını durdurur (controller açık kalabilir)
```
Bitirme:
```bash
$R ping-ingest $ID /tmp/$ID.ping.txt
$R attach $ID --kind tc_after /tmp/<tc_sonra.txt>            # CONGESTION: dropped>0 kanıtı zorunlu (tc_before/tc_restored da eklenebilir)
$R slice $ID --port-csv datasets/manual_runs/_raw/${ID}_port.csv \
             --events datasets/manual_runs/_raw/${ID}.events.jsonl \
             --link-telemetry datasets/manual_runs/_raw/${ID}.link_telemetry.jsonl
$R finalize $ID                                 # SHA-256 manifest
$R verify $ID --strict                          # hata varsa deney etiketlenmez
$R plan-annotations $ID                         # dataset_labels.py uyumlu annotations.csv önerisi
```
`verify` ek olarak kontrol eder: zorunlu işaretler ve sıra, ≥30 sn taban/kuyruk, ping kaybı, tc düşen paket kanıtı, ≥50 port içeren 5 sn pencerelerin ≥%95'i, ham veride boşluk, Controller'ın suspend sonrası gerçekten `LINK_DOWN` ve resume sonrası `LINK_UP` kaydetmesi (yanlış node suspend edilen deney `v4_fail_t2` gibi yakalanır), manifest bütünlüğü, proje kökünde başıboş dosyalar.

## İlk kullanımdan önce (zorunlu kuru çalıştırma)
Gözlemciler yalnızca çevrimdışı test edildi. Gerçek bir deneyden önce **NORMAL, 2 dakikalık** bir deneme kaydı yapın; `events.jsonl`'da `JOURNAL_START` ve `TOPOLOGY_SNAPSHOT` (4 switch, 4 bağlantı), `link_telemetry.jsonl`'da bağlantı başına satırlar ve `lldp_age_s` değerlerinin dolu olduğunu doğrulayın. `lldp_unavailable` görünüyorsa LLDP alanları kullanılamaz (diğer ölçümler etkilenmez).

## Kayıt şeması 2 (8 Aralık 2026) — trafik, tc, topoloji, birleşik kayıt, çift denetimi
> Önceki bölümler geçerlidir. Yeni alt komutlar yalnızca **dosya yazar**; ağa/Controller'a/GNS3'e/Docker'a dokunmaz, komut çalıştırmaz. Controller hiçbir çalışma zamanı modülünde `experiment_record`'u içe aktarmaz (testle doğrulanır). Ölçülemeyen alan **uydurulmaz**: `null` + `missing` listesi.

```bash
ID=v5_load_tcp1m_t1 ; R="python3 -m utils.experiment_record"
# LOAD/CONG çifti için ortak profil/çift kimliği (init'te; traffic.json'a devralınır). Kimlik adı tür ipucuyla çelişemez (load/cong/fail/normal).
$R init $ID --type LOAD --profile tcp_1m --pair v5_pair_tcp1m_20261209 --role load
# Trafik: komutun TAM metni, hedef hız (veya --unbounded), süre. Sonradan yalnız BOŞ alanlar doldurulur (üzerine yazılmaz).
$R traffic-record $ID --generator iperf3 --protocol TCP --command-client "iperf3 -c 10.0.0.102 -t 90 -b 1M" \
     --command-server "iperf3 -s" --src-host h1 --dst-host h2 --dst-ip 10.0.0.102 --dst-port 5201 \
     --target-mbps 1.0 --target-duration-s 90
$R traffic-record $ID --bytes-sent <N> --bytes-received <N>      # deney sonunda (ölçülemiyorsa vermeyin: eksik kalır)
# CONGESTION: beyan edilen tc sınırı (tc_after çıktısındaki gerçek kuralla otomatik karşılaştırılır)
$R tc-record $ID_CONG --rate-kbit 500 --qdisc tbf --burst 15Kb --latency-ms 50 --interface <if> --command "<tc komutu tam metni>"
$R attach $ID_CONG --kind tc_after /tmp/tc_sonra.txt ; $R attach $ID_CONG --kind tc_restored /tmp/tc_restored.txt
$R attach $ID --kind receiver_bytes /tmp/received_bytes.txt
# slice'tan sonra: GNN/TCN için bağlantı yapısı (OVS adı yalnız verirseniz yazılır; aksi MISSING)
$R topology $ID [--ovs-map 8f46=OpenvSwitch-1 ...]
$R finalize $ID            # record.json (birleşik kayıt) + SHA-256 manifest
$R missing $ID             # eksik metadata listesi (varsa çıkış kodu 1)
$R verify $ID --strict
$R compare v5_load_tcp1m_t1 v5_cong_tcp1m_t1     # COMPARABLE | NOT_COMPARABLE | UNVERIFIABLE (+ <root>/_pairs/…json)
```
**Yeni dosyalar (deney klasöründe):** `traffic.json`, `tc.json`, `topology.json`, `record.json`. `record.json`: kimlik/tür, UTC başlangıç-bitiş, trafik (üreteç, komut, hedef/gerçek hız, bayt), tc (beyan/gözlenen sınır, uygulama/kaldırma zamanları, düşen paket, geri yüklenen qdisc), ping (özet + faz bazlı RTT), olay/telemetri/port dilimi konumları + SHA-256, zaman serisi bilgisi (satır, port, örnekleme aralığı, en büyük boşluk, **tam sütun listesi**), telemetri `link_id` listesi, topoloji özeti, `missing`.
**Kimlik karışmasına karşı:** init'te kimlik↔tür çelişkisi ve büyük/küçük harf çakışması reddedilir; `slice` başka `experiment_id` taşıyan satırları dilime **almaz** ve sayar; `verify` port dilimi/olay/telemetri/traffic.json içindeki yabancı kimliği **ERROR** yapar.
**Çift denetimi (`compare`):** aynı üreteç/komut/protokol/host/IP/port/hedef hız/profil/çift kimliği, ölçülen yük süresi, aynı commit, statik topoloji, aynı ping aralığı; LOAD hedefe ulaştı mı; tc sınırı LOAD gerçek hızından küçük mü (sınır gerçekten kısıtlıyor mu); CONG hızı sınırda mı, paket düşmesi var mı, tc geri alındı mı. Eksik alan **PASS sayılmaz** (UNKNOWN → `UNVERIFIABLE`).
