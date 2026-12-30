# Smart SDN – Haftalık Gelişme Kayıtları

Bu belge, Smart SDN Multi-Agent Self-Healing projesinin ilerlemesini kronolojik olarak izler. Önceden yazılmış haftalık demo notları korunmuş, Git geçmişi ve proje dosyalarıyla doğrulanabilen gelişmeler eklenmiştir.

## Kaynaklar ve tarih kuralı

| Kaynak | Ne için kullanıldı |
|:--|:--|
| `git log` (commit tarihleri) | Kod ve belge değişikliklerinin tarihi. Commit tarihi, çalışmanın yapıldığı günden sonra olabilir |
| `logs/controller.log` oturum başlıkları (`----- tarih saat start_sdn.sh -----`) | Controller'ın hangi gün/saatte başlatıldığı. Günlük satırlarının kendisi zaman damgası taşımaz |
| `deneyler/` dosya zamanları, ping kaydı başlıkları, `state.json` olay zamanları | Aşama 8 deneylerinin zamanı |

Tarihi bu kaynaklarla doğrulanamayan çalışmalar kronolojiye yerleştirilmemiş, [ayrı bir bölümde](#tarihi-doğrulanamayan-çalışmalar) listelenmiştir.

## Kronolojik özet

| Tarih (2026) | Gelişme | Kanıt |
|:--|:--|:--|
| 11 Ekim | Dinamik topoloji ve en kısa yol; Multi-Agent iskeleti (6.1); Monitoring (6.2), Failure (6.3), Routing (6.4), Recovery (6.5) checkpoint'leri | 8 commit (17:51-23:29) |
| 12 Ekim | `start_sdn.sh` otomasyonu, Streamlit dashboard, ilk README | 3 commit (21:43-22:47); ilk kayıtlı Controller oturumu 22:09 |
| 13-15 Ekim | İlk haftalık demo notları (Multi-Agent yapısı); teknoloji bölümü | 4 commit; Controller oturumları 13, 14, 15 Ekim |
| 25 Ekim | Aşama 0-4 kurumsal ağ altyapısı depoya eklendi (`configs/`, GNS3 projesi) | Commit `7cf56c3` |
| 27 Ekim | Aşama 5-6 belgelendi | Commit `a75c0d7`; Controller oturumu 15:50 |
| 30 Ekim | Aşama 7 tamamlandı; Aşama 7.7 Sunum Modu | Commit `6d63994` (`dashboard/presentation.py`); Controller oturumları 15:46 ve 18:28 |
| 2-13 Kasım | Controller oturumları; içerikleri doğrulanamadı | Yalnızca günlük başlıkları (bkz. doğrulanamayan çalışmalar) |
| 21 Kasım | Aşama 8: ön denemeler (8.1-8.4), ölçüm araçları (8.5), tekrarlı deneyler başladı | `deneyler/` dosya zamanları, ping kayıtları |
| 22 Kasım | Aşama 8: son deneyler (t3 tekrarları), sonuç raporu, README ve bu belgenin güncellenmesi | Ham veri dosya zamanları; `deneyler/ASAMA_8_SONUC_RAPORU.md` |
| 23-24 Kasım | Aşama 9: veri toplayıcı, etiketleme, 4 senaryo, 6373 kayıt, kalite raporu; Aşama 8 sonuçlarının yeniden doğrulanması | `datasets/` dosya zamanları, `utils/dataset_*.py`, 90 test |

---

## Hafta 1 (11-12 Ekim 2026): Dinamik topoloji, ajan iskeleti ve ajanların geliştirilmesi

**11 Ekim (Git checkpoint'leri):**

- 17:51 Dinamik topoloji ve en kısa yol: LLDP ile link keşfi, NetworkX tabanlı `topology/topology_manager.py`, Controller'da DPID tabanlı switch takibi.
- 18:04 Aşama 6.1: Multi-Agent iskeleti. `utils/event_bus.py` ve dört ajan dosyası (`agents/`) oluşturuldu.
- 18:26 ve 18:43 Aşama 6.2: Monitoring Agent; periyodik OpenFlow PortDesc/PortStats isteği, port metrikleri ve yönlendirme düzeltmesi.
- 22:11 Aşama 6.3: Failure Detection Agent (`HEALTHY` / `DEGRADED` / `FAILED` sağlık durumları) ve ilk offline testler.
- 22:22 Aşama 6.4: Routing Agent karar motoru; arızalı bağlantıyı dışlayan alternatif yol hesabı ve testleri.
- 23:17 Aşama 6.5: Recovery Agent; host MAC'ine özgü OpenFlow akışları, failback ve oturum yönetimi; `tests/test_recovery_agent_offline.py`.
- 23:29 Depo güvenlik `.gitignore` kuralları.

**12 Ekim:**

- 21:43 `start_sdn.sh`: GNS3 içindeki OVS düğümlerini bulan, yönetim bağlantılarını kontrol eden ve Controller'a bağlayan başlangıç otomasyonu.
- 22:27 Streamlit dashboard (`dashboard/app.py`, `state_reader.py`) ve `utils/runtime_state.py` ile `runtime/state.json` çıktısı (Aşama 7 altyapısı); `tests/test_runtime_state_offline.py`.
- 22:47 İlk `README.md`.

## Hafta 2 (13-15 Ekim 2026): İlk haftalık demo notları

13 Ekim'de (22:54) Multi-Agent yapısı ilk kez haftalık belgeye işlenmiş; 15 Ekim'de (14:39-14:45) teknoloji bölümü ve kategoriler eklenmiştir. Bu haftanın özgün notları aşağıdadır ve değiştirilmeden korunmuştur (yalnızca başlık seviyeleri belge hiyerarşisine uyması için iki seviye indirilmiştir).

---

### Smart SDN – Haftalık Demo

#### Bu Hafta Ne Yaptım?

Bu hafta GNS3 üzerinde geliştirdiğim SDN sistemini **multi-agent yapıya** dönüştürdüm ve self-healing mekanizmasını geliştirdim.

“Hocam bu hafta GNS3 üzerindeki SDN sistemini multi-agent yapıya dönüştürdüm ve link arızalarında otomatik alternatif yol hesaplayıp recovery uygulayan self-healing yapıyı çalıştırdım. Kısaca topolojiyi ve canlı dashboard’u göstereyim.”

#### Multi-Agent Yapısı

Sistemde dört temel agent bulunuyor:

##### 1. Monitoring Agent
Ağı sürekli izler.

Takip ettiği başlıca bilgiler:
- Link up/down durumu
- Port durumu
- RX/TX trafik değerleri
- Packet rate
- Drop ve error sayaçları

Bir link koptuğunda `LINK_DOWN` olayını üretir.

**Kısa anlatım:**  
Monitoring Agent ağın gözlem katmanıdır.

---

##### 2. Failure Detection Agent
Monitoring Agent’tan gelen verileri değerlendirir.

Portları:
- `HEALTHY`
- `DEGRADED`
- `FAILED`

olarak sınıflandırır.

Link tamamen koptuğunda arızayı `LINK_FAILURE` olarak doğrular.

**Kısa anlatım:**  
Failure Detection Agent gerçekten bir arıza olup olmadığına karar verir.

---

##### 3. Routing Agent
Arıza doğrulandıktan sonra alternatif yol hesaplar.

- Güncel NetworkX graph’ını kullanır.
- Arızalı linki yol hesabından çıkarır.
- Kalan topoloji üzerinde en kısa uygun yolu bulur.
- Sabit `path1` / `path2` kullanmaz.

Alternatif yol bulunursa `ALTERNATIVE_PATH` / `RECOVERY_REQUEST` üretir.

**Kısa anlatım:**  
Routing Agent arızalı bağlantıyı kullanmadan yeni yolu hesaplar.

---

##### 4. Recovery Agent
Routing Agent’ın seçtiği yolu gerçek ağa uygular.

- OpenFlow flow kuralları oluşturur.
- Gerekli switchlere gönderir.
- Trafiği alternatif yola yönlendirir.
- Link geri geldiğinde failback sürecini yönetir.

Başarılı durumda `PATH_ACTIVE` görülür.

**Kısa anlatım:**  
Recovery Agent hesaplanan alternatif yolu OpenFlow üzerinden aktif hale getirir.

---

#### Agentlar Nasıl Haberleşiyor?

Agentlar birbirini doğrudan çağırmaz.

Aralarında `EventBus` bulunur.

Akış:

`Monitoring → Failure Detection → Routing → Recovery`

Örnek:

`LINK_DOWN`
→ `LINK_FAILURE`
→ `RECOVERY_REQUEST`
→ `PATH_ACTIVE`

EventBus kullanmamın amacı agentları birbirinden bağımsız ve modüler tutmaktır.

---

#### Neden Multi-Agent?

İzleme, arıza tespiti, rota hesaplama ve recovery işlemlerini ayrı sorumluluklara bölmek için multi-agent yapı kullandım.

Bu sayede sistem:
- Daha modüler
- Daha kolay geliştirilebilir
- Daha kolay test edilebilir
- İleride AI agent eklemeye daha uygun

hale geliyor.

---

#### Önemli Not

Mevcut agentlar yapay zekâ tabanlı değildir.

Şu anda sistem:
- Monitoring için ölçüm,
- Failure için kural tabanlı karar,
- Routing için algoritmik yol hesabı,
- Recovery için OpenFlow uygulaması

kullanmaktadır.

AI / Machine Learning sonraki aşamada eklenecektir.
Akış:

`Monitoring → Failure Detection → Routing → Recovery`

---

#### Kullanılan Teknolojiler

##### 1. Ağ Topolojisi ve Simülasyon
- GNS3
- Open vSwitch (OVS)
- Docker
- VPCS
- Alpine Linux

##### 2. SDN Controller
- OS-Ken
- Python
- OpenFlow 1.3

##### 3. Dinamik Switch ve Link Keşfi
- DPID
- LLDP
- OS-Ken Topology API

##### 4. Topoloji Yönetimi ve Routing
- NetworkX
- Python

##### 5. Multi-Agent Mimari
- Python
- EventBus
- OpenFlow Port Statistics
- LLDP
- NetworkX
- OpenFlow 1.3

##### 6. Agentlar Arası Haberleşme
- EventBus

##### 7. Self-Healing ve Recovery
- OpenFlow 1.3
- OS-Ken
- NetworkX
- Recovery Agent

##### 8. Monitoring ve Ağ Metrikleri
- OpenFlow PortStats
- Python

##### 9. Dashboard
- Streamlit
- runtime/state.json

##### 10. Başlangıç Otomasyonu
- Bash / Shell Script
- Docker CLI

##### 11. Testler
- Python Offline Tests

##### 12. Sürüm Kontrolü
- Git
- GitHub

---

#### Dinamik Topoloji

Controller, switchleri ve switchler arasındaki bağlantıları çalışma sırasında otomatik keşfediyor.

- Switch keşfi: **OpenFlow / DPID**
- Link keşfi: **LLDP**
- Topoloji gösterimi ve yol hesabı: **NetworkX**

Kod içerisinde sabit `path1` veya `path2` tanımı bulunmuyor.  
Sistem mevcut topolojiye göre yolu dinamik olarak hesaplıyor.

---

#### Self-Healing Testi

Normal durumda:

`4 Switch → 4 Aktif Link → 0 Failure`

GNS3 üzerinden bir OVS bağlantısını manuel olarak devre dışı bıraktığımda:

`Link Down`
→ `Failure Detection`
→ `Alternative Path`
→ `Recovery`

şeklinde otomatik bir süreç gerçekleşiyor.

Test sırasında:

`Aktif Link: 4 → 3`

oldu ve Routing Agent alternatif yolu hesapladı. Recovery Agent gerekli OpenFlow kurallarını uygulayarak alternatif yolu aktif hale getirdi.

---

#### Dashboard

Sistemin durumunu canlı takip etmek için **Streamlit tabanlı bir dashboard** ekledim.

Dashboard üzerinden:

- Controller durumu
- Switch ve aktif link sayısı
- Canlı ağ topolojisi
- Agent durumları
- Failure bilgileri
- Alternatif yol
- Recovery durumu
- Port ve trafik metrikleri

izlenebiliyor.

Dashboard yalnızca izleme amacıyla kullanılıyor; controller veya switchlere müdahale etmiyor.

---

#### Başlangıç Otomasyonu

`start_sdn.sh` scripti ile sistem başlangıcını otomatikleştirdim.

Script GNS3 içerisindeki Open vSwitch düğümlerini buluyor, management bağlantılarını kontrol ediyor, OpenFlow 1.3 yapılandırmasını yapıyor ve switchleri OS-Ken controller'a bağlıyor.

---

#### Mevcut Durum

Multi-agent self-healing altyapısı çalışıyor.

Sistem şu anda **kural tabanlı** çalışmaktadır. Henüz yapay zekâ / makine öğrenmesi modeli eklenmemiştir.

Sonraki aşamada kontrollü self-healing testleri ve performans ölçümleri yapılacaktır.

---

> **Güncelleme notu (22 Kasım 2026).** Yukarıdaki "Mevcut Durum" bölümündeki "sonraki aşamada kontrollü self-healing testleri ve performans ölçümleri yapılacaktır" cümlesi, belgenin yazıldığı 13-15 Ekim dönemine aittir. Bu çalışmalar Aşama 8 olarak sonradan yapılmıştır (aşağıda).

## Hafta 3-4 (16-30 Ekim 2026): Kurumsal ağ altyapısı ve Aşama 7

- **25 Ekim (commit):** Aşama 0-4 kurumsal ağ altyapısı depoya işlendi: VLAN'lı kampüs ağı için `configs/` (router, DNS, web, DB; nftables NAT ve filtre kuralları) ve `gns3/Smart_SDN_MultiAgent_v2_Work.gns3` proje dosyası. Bu commit'in kapsadığı çalışmanın gerçekte yapıldığı tarihler doğrulanamamıştır.
- **27 Ekim (commit):** Aşama 5 ve 6 README'de belgelendi. Aynı gün 15:50'de Controller oturumu kaydı vardır.
- **30 Ekim (commit):** Aşama 7 (Multi-Agent entegrasyonu, arıza-recovery-failback doğrulaması) ve **Aşama 7.7 Sunum Modu** (`dashboard/presentation.py`) tamamlandı; README yeniden yazıldı. Aynı gün 15:46 ve 18:28'de Controller oturumları kayıtlıdır. Offline test sayısı bu aşamada 41'e ulaşmıştır (7 Failure + 11 Routing + 17 Recovery + 6 Runtime).
- **Aşama 7 canlı doğrulama (README'ye göre):** GNS3'te bir omurga linki Suspend edildiğinde `LINK_DOWN → LINK_FAILURE → ALTERNATIVE_PATH → FLOW_INSTALLED → PATH_ACTIVE` zinciri izlenmiş, aktif link sayısı 4 → 3 olmuş, link Resume edildiğinde failback gözlemlenmiştir. Sunum Modu'nda tek bir olay için 3,0 ms Controller iç tepki süresi gösterilmiştir; bu değer uçtan uca kesinti değildir.

## Hafta 5-8 (31 Ekim - 20 Kasım 2026): Doğrulanabilen kayıt sınırlı

Bu dönemde depoya commit yapılmamıştır. `logs/controller.log` içinde Controller oturum başlıkları vardır (2, 5 [iki oturum], 11, 12 ve 13 Kasım); bu oturumlarda yapılan çalışmanın içeriği kayıtlardan doğrulanamamıştır.

## Hafta 9 (21-22 Kasım 2026): Aşama 8 performans ölçümü

### Aşama 8.1-8.4: Ön denemeler (21 Kasım)

Kaynak: [`deneyler/ASAMA_8_DENEY_SONUCLARI.md`](deneyler/ASAMA_8_DENEY_SONUCLARI.md). Ham ping çıktıları saklanmadığından bunlar istatistiğe dahil edilmemiştir.

| Aşama | Deney | Gözlem |
|:--|:--|:--|
| 8.1 | Normal ağ, `ping -c 20` | 20/20 yanıt, %0 kayıp, 3,089-72,380 ms. Ek 100'lük başlangıç testinde 303,7 ve 719,4 ms sıçramaları |
| 8.2 | Ping sırasında OVS-1 ↔ OVS-2 Suspend | 30 yanıttan sonra 5 ardışık timeout (31-35), ardından iletişim geri geldi; `FLOW_INSTALLED` ve `PATH_ACTIVE` günlükte görüldü. 100 paketin toplam kaybı kesinleştirilmedi |
| 8.3 | Resume ve failback | `FAILBACK_PENDING`, `FAILBACK_START`, `RECOVERY_FLOWS_REMOVED` (`removed=32/32`), `FAILBACK_COMPLETE` günlükte görüldü; sonraki 20 ping'te 0 kayıp |
| 8.4 | OpenvSwitch-3 durdurma ve yeniden başlatma, 300 ping | Controller bağlantı kayıplarını algıladı; bazı bağlantılar için `NO_ALTERNATIVE_PATH`; yeniden başlatma sonrası yönetim IP'si yeniden alındı (`192.168.122.254`), `is_connected: true`, topoloji 4 switch / 4 bağlantı. Son 20 ping'te 0 kayıp, en yüksek 407,2 ms |

### Aşama 8.5: Ölçüm altyapısı

Dosya zamanlarına göre 21 Kasım 13:43-14:21 arasında hazırlandı:

- [`deneyler/ping_analyzer.py`](deneyler/ping_analyzer.py): VPCS ping kaydı (ve isteğe bağlı pcap) analizi; kayıp, RTT (ort/medyan/P95), jitter, en uzun kayıp patlaması, Controller olay süreleri, `BASARILI` / `BASARISIZ` / `BELIRSIZ` kararı.
- [`deneyler/experiment_runner.py`](deneyler/experiment_runner.py): deney planı, şablon üretimi, state kopyalama, CSV ve SVG çıktısı.
- [`deneyler/tests/test_ping_analyzer.py`](deneyler/tests/test_ping_analyzer.py): 27 offline test (22 Kasım'da çalıştırıldı, hepsi geçti).
- Tasarım kararı: VPCS konsoluna otomatik bağlanılmadı (konsol tek istemci kabul ediyor ve bu istemci GNS3 Server); ping elle çalıştırılıp çıktı kaydedildi. Pcap yöntemi hazırlandı ancak gerçek ağda doğrulanmadı ve kullanılmadı.

### Aşama 8.5: 12 tekrarlı deney

4 senaryo x 3 tekrar, her biri `ping 10.0.0.2 -c 100`. Şablon tarihleri ve dosya zamanlarına göre:

| Deney | Şablon zamanı | Sonuç (analiz programı) |
|:--|:--|:--|
| normal_t1, t2, t3 | 21 Kasım 14:26, 14:47, 15:01 | 3 x BASARISIZ (%2, %2, **%64** kayıp) |
| otomatik_kurtarma_t1 | 21 Kasım 21:38 | BASARISIZ (%1) |
| baglanti_kopmasi_t1 | 21 Kasım 21:24 | BASARILI (%3) |
| failback_t1 | 21 Kasım 21:49 | BASARILI (%0) |
| baglanti_kopmasi_t2 | 21 Kasım 21:58 | **BASARISIZ (%70, iletişim geri gelmedi)** |
| otomatik_kurtarma_t2 | 21 Kasım 22:41 | BASARISIZ (%1) |
| failback_t2 | 21 Kasım 23:00 | BASARILI (%7) |
| baglanti_kopmasi_t3 | şablon 21 Kasım 23:09, ham veri 22 Kasım | BASARILI (%5) |
| otomatik_kurtarma_t3 | 22 Kasım 14:53 | BASARILI (%0) |
| failback_t3 | 22 Kasım 15:00 | BASARILI (%0) |

Sonuçlar [`deneyler/sonuclar/`](deneyler/sonuclar/) altında `deney_sonuclari.csv`, `senaryo_ozeti.csv` ve beş SVG grafik olarak üretilmiştir. Toplam: 6 BASARILI, 6 BASARISIZ. Ayrıntılı değerlendirme: [`deneyler/ASAMA_8_SONUC_RAPORU.md`](deneyler/ASAMA_8_SONUC_RAPORU.md).

### Aşama 8.6: Raporlama (22 Kasım)

- Aşama 8 sonuç raporu hazırlandı.
- `README.md` yeniden düzenlendi (deney sonuçları, sınırlamalar, test sonuçları).
- Bu belge kronolojik biçimde güncellendi.
- Offline testler çalıştırıldı: 41 ajan/runtime testi ve 27 analiz aracı testi geçti.

## 23–24 Kasım 2026 | Aşama 8 ve Aşama 9

> **Sunum kapsamı ve tarih notu.** Aşama 8 ve Aşama 9, bu haftanın (23–24 Kasım 2026) sunum kapsamındadır. Ancak gerçek tarihleri farklıdır: **Aşama 8 deneyleri 21–22 Kasım 2026'da gerçekleştirilmiş** ve 22 Kasım'da commit edilmiştir (`d42c1b6`, yukarıdaki "Hafta 9"); bu hafta değerlendirmeye dahil edilmiş, sonuçları kod ve kayıtlarla yeniden doğrulanmış, yeni Aşama 8 deneyi yapılmamıştır. **Aşama 9 çalışmaları 23–24 Kasım 2026'da yapılmıştır.**

### Aşama 8: ileri SDN senaryoları, failover/failback ve Recovery Agent (deneyler 21–22 Kasım)

Kod, ham veri ve raporlardan doğrulananlar:

- **Senaryolar:** normal ağ, bağlantı kopması (OVS-1 ↔ OVS-2 Suspend), otomatik kurtarma ve failback; her biri 3 tekrar, `ping -c 100`, toplam 12 deney.
- **Recovery Agent:** arıza anında alternatif yol için yol boyunca MAC'e özgü OpenFlow akışları kurar; bağlantı 10 sn kararlı kalınca akışları siler ve normal yönlendirmeye döner (failback). Otomatik kurtarma deneylerinin state kopyalarında oturum `IDLE` olduğundan, bu senaryolardaki düşük kayıp Recovery Agent'a atfedilememiştir.
- **Çalışan mekanizma (failover):** `LINK_DOWN → LINK_FAILURE → ALTERNATIVE_PATH → FLOW_INSTALLED → PATH_ACTIVE` zinciri; Controller iç süresi 7,5–18,5 ms (uçtan uca kesinti değildir). Başarılı bağlantı kopması denemelerinde kullanıcı 2 ve 5 paketlik kesinti yaşamıştır. Failback günlüğü (`FAILBACK_PENDING → START → COMPLETE`, `removed=32/32`) ön denemelerde ve sonraki ek denemelerde görülmüştür.
- **Sonuç:** analiz programına göre 6 `BASARILI`, 6 `BASARISIZ`. Sorunlu denemeler: `normal_t3` (arıza yokken %64 kayıp) ve `baglanti_kopmasi_t2` (%70 kayıp, iletişim geri gelmedi; topoloji `edge_count=0`, `NO_ALTERNATIVE_PATH`).
- **Kanıtlanamayanlar:** Recovery Agent'ın kullanıcıdaki kaybı azalttığı; 12 deneyin state kopyalarında `FAILBACK_COMPLETE` yoktur.
- **Testler:** 27 analiz aracı testi ve 41 ajan/runtime testi geçmektedir (bu hafta toplam 90 testin parçası).

### Aşama 9: veri toplama ve etiketleme

- **Altyapı:** [`utils/dataset_collector.py`](utils/dataset_collector.py) Monitoring Agent'ın ürettiği `PORT_METRICS` olaylarını 31 sütunlu CSV'ye yazar (varsayılan kapalı, `SDN_DATASET=1` ile açılır, hata durumunda Controller'ı etkilemez); [`utils/dataset_labels.py`](utils/dataset_labels.py) deneyleri doğrulanmış anotasyon aralıklarıyla etiketler. Controller'da yalnızca guard'lı import ve toplayıcıyı kuran birkaç satır eklenmiştir; ajan kodlarına dokunulmamıştır.
- **Kimliklendirme ve etiketleme:** her deneye `experiment_id` verilmiş, etiketler anotasyon dosyalarıyla (`datasets/annotations_*.csv`) ve kanıt türüyle atanmıştır. Trafiğin sıfır olması veya LLDP kaybı arıza kanıtı sayılmaz.
- **Dört senaryo (NORMAL/LOAD/CONGESTION/FAILURE), 6373 etiketli kayıt:**

| Senaryo | Kayıt | Gözlem |
|:--|--:|:--|
| NORMAL | 4189 | 300 pingden 298 yanıt (%0,67 kayıp), ort. RTT 37,065 ms |
| LOAD | 590 | Hafif yük; en yüksek throughput ≈ 0,338 Mbps |
| CONGESTION | 1299 | 2 Mbps TBF sınırı; %1 ping kaybı; `tc` üzerinde 199 düşen paket |
| FAILURE | 295 | Bağlantı yaklaşık 25 sn kontrollü kapatıldı; `link_up=0`, `admin_up=0` kaydedildi |
| **Toplam** | **6373** | 4 Open vSwitch, 31 sütun |

- **Veri kalitesi analizi:** tekrarlanan zaman-switch-port anahtarı 0; `throughput_mbps` %100 dolu; `latency_ms`, `e2e_loss_percent`, `declared_load_mbps` %100 boş; sınıflar dengesiz, her sınıf tek deneyle temsil ediliyor.
- **Testler:** `pytest -q tests/ deneyler/tests/` → **90 başarılı**, 0 başarısız, 2 bağımlılık uyarısı (22 test veri toplayıcıya aittir). Python sözdizimi kontrolü temiz.
- **Çıktılar:** [`datasets/stage9_birlesik_etiketli.csv`](datasets/stage9_birlesik_etiketli.csv) (≈1,4 MB), [`datasets/stage9_kalite_raporu.txt`](datasets/stage9_kalite_raporu.txt), [`deneyler/ASAMA_9_VERI_SETI_RAPORU.md`](deneyler/ASAMA_9_VERI_SETI_RAPORU.md).
- **Kapsam sınırı:** yapay zekâ modeli eğitilmemiştir; Aşama 10'a geçilmemiştir.

### Bu haftaki sorunlar ve çözümler

| Sorun | Çözüm / durum |
|:--|:--|
| Ham veri çok büyük (`datasets/` ≈ 73 MB; ham kopya, ayrılmış ve yedek dosyalar) | Depoya yalnızca birleşik veri seti, anotasyonlar ve küçük metin kanıtları eklendi; ham/ara CSV'ler `.gitignore` ile dışarıda |
| `latency_ms` ve `e2e_loss_percent` satır bazında ölçülemiyor (VPCS ping çıktısında zaman damgası yok) | Alanlar boş bırakıldı, uydurulmadı; ping özetleri ayrı dosyalarda; zaman damgalı ölçüm ileriye bırakıldı |
| Sınıf dengesizliği ve tek oturum | Raporda sınırlılık olarak belirtildi; `experiment_id` özellik olarak kullanılmamalı |
| Etiketlerin port bazlı olmaması (FAILURE satırlarının yalnızca 5'inde `link_up=0`) | Etiketlerin deney aralığı düzeyinde olduğu belgelendi |
| `controller.log` zaman damgası taşımıyor; FAILURE penceresindeki Recovery olayları kesin eşlenemedi | Kesintisiz iletişim iddia edilmedi; olay-zaman eşlemesi ileriki çalışma |
| LLDP topoloji kararsızlığı (Aşama 8'den devam) | Açık sorun; günlükte yeniden `NO_ALTERNATIVE_PATH` kayıtları görüldü |

## 30 Kasım 2026 haftası | Aşama 9: nihai veri seti

> Bu bölüm, 23–24 Kasım bölümünde anlatılan ilk veri setinin devamıdır; önceki haftalar değiştirilmemiştir. Model eğitimi yapılmamıştır, Aşama 10'a geçilmemiştir.

1. **Deneylerin sürdürülmesi:** GNS3 üzerindeki gerçek SDN ağında NORMAL (`normal_t2`, `normal_t3`), LOAD (`s98_load_t3_retry2`, `s98_load_t4`, `s98_load_t5`), CONGESTION (`congestion_t3`) ve FAILURE (`failure_t3_retry1`) deneyleri yürütüldü.
2. **Kayıtlar:** her deneyde ping çıktıları, trafik sayaçları (`*_ozet.json`) ve Controller port ölçümleri kaydedildi.
3. **Kurtarma ve failback doğrulaması:** `failure_t3_retry1`: 150 ping, 142 yanıt, 8 kayıp (%5,33). Bağlantı kapalıyken aktif bağlantı 3, aktif recovery oturumu 1, etkinleştirilen alternatif yol 1; bağlantı açılınca aktif bağlantı 4, oturum 0, tamamlanan failback 1. CONGESTION'da 2 Mbps `tc` sınırı ve `tc` düşen paket kayıtları (108) ile koşul doğrulandı.
4. **Etiketleme:** etiketler deney zamanlarına göre verildi; LOAD için sayaçla doğrulanmış yük kanıtı (`annotations_s98_load_*.csv`) kullanıldı.
5. **Dışlananlar:** bozuk `s98_load_t3_port.csv` ve doğrulanmamış/başarısız deneme kayıtları veri setine alınmadı.
6. **Port birleştirme:** port düzeyi ölçümler birleştirildi (15.282 satır).
7. **Zaman pencereleri:** 5 saniyelik UTC pencereleriyle ağ düzeyi aday veri seti oluşturuldu (260 gözlem).
8. **Nihai veri seti:** port kapsamı yetersiz 2 gözlem çıkarıldı → **258 gözlem, 11 deney** (`datasets/stage9_ag_duzeyi_final.csv`).
9. **Kalite ve dengesizlik kontrolü:** boş/geçersiz değer ve tekrarlanan gözlem yok; ancak NORMAL %73,3 (189), LOAD 27, CONGESTION 32, FAILURE 10. Veri seti dengeli değildir; gözlemler aynı deneylerin zaman pencereleridir (bağımsız değil); gecikme ve uçtan uca kayıp sütunları boş olduğundan özellik yapılmadı; CONGESTION etiketi deney düzeyindedir ve her portun tıkandığını kanıtlamaz.
10. **Aşama 10 hazırlığı:** veri seti Aşama 10 için hazır hâle getirildi; **model eğitimi henüz başlamadı** ve herhangi bir doğruluk/F1 sonucu yoktur.

| Sınıf | Gözlem |
|:--|--:|
| NORMAL | 189 |
| LOAD | 27 |
| CONGESTION | 32 |
| FAILURE | 10 |
| **Toplam** | **258** |

## Karşılaşılan sorunlar ve uygulanan çözüm adımları (Aşama 8)

| Sorun | Kanıt | Uygulanan adım / durum |
|:--|:--|:--|
| **LLDP link keşfi kararsızlığı:** topolojinin `edge_count=4`'ten 0'a düşmesi | Controller günlüğünde `edge_count=0` ve `edge_count=4` satırları; 9 state kopyasından üçünde `edge_count=0` ve 4 başarısız link | Controller yeniden başlatıldığında topoloji yeniden keşfedildi (22:39 ve 14:43 oturumları `edge_count=4`'e ulaştı). **Kök neden çözülmedi**; açık sorun |
| `edge_count=0` iken alternatif yol bulunamaması (`NO_ALTERNATIVE_PATH`) | `baglanti_kopmasi_t2` kopyası; iletişim geri gelmedi | Sistem sahte başarı yerine `NO_ALTERNATIVE_PATH` kaydeder; çözüm LLDP kararlılığına bağlı, açık |
| Kurtarma oturumunun yoldaki başka link düşüşüyle geçersiz kalması | `SESSION_INVALIDATED reason=recovery_path_link_down` (üç olay) | Tasarım gereği akışlar temizlenir (`removed=32/32`); davranış belgelendi |
| OVS yönetim IP'sinin kaybolması (VM durumu kaydetme / switch yeniden başlatma sonrası) | README notu; Aşama 8.4'te OpenvSwitch-3 yeniden başlatma sonrası IP yeniden alındı | Elle teşhis adımları README'ye yazıldı (`virbr0`/DHCP, `is_connected`, tek Controller, kilit dosyası) |
| VPCS konsoluna otomatik erişimin mümkün olmaması | `deneyler/README.md` bulguları (konsol GNS3 Server'a ait) | Ping elle çalıştırılıp çıktı kaydedildi; konsola müdahale edilmedi |
| Zaman damgasız ping ve geç/erken alınan state kopyaları | CSV `notlar` sütunu; `baglanti_kopmasi_t3` kopyası Suspend'den 5 sn önce alınmış | Analiz programı eşleşmeyen olayı işaretler; raporda sınırlama olarak belirtildi. Sonraki deneyler için pcap ve ping sırasında state kopyası önerildi |
| GNS3 `Operation timeout` hatası | Geliştirici gözlemi; depodaki kayıtlarda bulunmuyor | Doğrulanamadı; açık |
| Ping RTT'lerinde yüksek sıçramalar (100 ms üzeri) | 12 deneyin 10'unda | Nedeni belirlenmedi; açık |

## Tarihi doğrulanamayan çalışmalar

Aşağıdaki çalışmaların varlığı depodaki dosyalar veya belgelerle desteklenmekte, ancak ne zaman yapıldıklarına dair bağımsız bir kayıt bulunmamaktadır:

- **Aşama 0-4 (kampüs ağı):** VLAN planı, router-on-a-stick, nftables NAT/firewall, WEB/DNS/DB sunucuları ve GNS3 projesinin kurulumu. Yalnızca 25 Ekim commit'i vardır; asıl çalışma tarihleri doğrulanamamıştır.
- **Aşama 5 (OpenFlow 1.3 switch mimarisi):** 27 Ekim README commit'inden önce tamamlandığı anlaşılmaktadır; tarih doğrulanamamıştır.
- **WEB → DNS → DB servis zinciri ve MariaDB sorgu doğrulaması:** önceki README sürümünde belirtilmişti; bu oturumda yeniden doğrulanmadı.
- **2-13 Kasım Controller oturumları:** yalnızca günlük başlıkları vardır.
- **22 Kasım 15:04-15:33 ek denemeler:** `runtime/state.json` içinde `PATH_ACTIVE`, `FAILBACK_START` ve `FAILBACK_COMPLETE` adımları olan incident'lar bulunur; bunların hangi amaçla yapıldığı kayıtlı değildir ve 12 deneyin parçası değildir.
- **`datasets/` klasörü:** 22 Kasım itibarıyla boştu; 23-24 Kasım'da Aşama 9 verileriyle dolduruldu (bkz. "23–24 Kasım 2026" bölümü).

## Projenin mevcut durumu (22 Kasım 2026; Aşama 9 için bkz. "23–24 Kasım 2026" bölümü ve `docs/GELISTIRME_GECMISI.md` bölüm 19)

**Tamamlananlar:** Aşama 0-7.7 (kampüs ağı, SDN omurgası, dinamik topoloji, dört ajan, EventBus, self-healing, failback, dashboard ve Sunum Modu); Aşama 8 ölçüm altyapısı ve 12 deneyin tamamı; Aşama 8 sonuç raporu; 68 offline test (41 + 27) geçiyor.

**Aşama 8'in dürüst özeti:**

- Mekanizma çalışıyor: dört ayrı olayda `DETECTED → PATH_ACTIVE` süresi 7,5-18,5 ms (Controller iç süresi; uçtan uca kesinti değildir).
- Kullanıcı tarafında başarılı bağlantı kopması denemelerinde 2 ve 5 paketlik kesinti gözlendi.
- 12 deneyin 6'sı `BASARISIZ`; normal ağda %64 ve bağlantı kopmasında %70 kayıp yaşandı; topoloji kararsızlığı (LLDP) açık sorundur.
- Otomatik kurtarma ve failback senaryolarında düşük kaybın Recovery Agent'a atfı bu veriyle kanıtlanamadı; 12 deneyin state kopyalarında `FAILBACK_COMPLETE` kayıtlı değildir.

**Kalan geliştirmeler:**

1. LLDP topoloji kararsızlığının kök neden analizi.
2. Pcap ile zaman damgalı ölçüm; ping sırasında OVS akış tablosu ve state kaydı; Suspend/Resume anının kaydı.
3. En az 10 tekrar, kontrollü başlangıç durumu, Recovery Agent'sız taban çizgisi ve istatistiksel karşılaştırma.
4. Anahtar arızası, farklı bağlantılar ve TCP/UDP yükü senaryoları.
5. Aşama 9-12: veri seti üretimi, AI/anomali tespit ajanı, gelişmiş güvenlik ve politika senaryoları, deneysel karşılaştırma.

## 1 Aralık 2026 — Aşama 9 Veri Setinin Genişletilmesi ve Son Doğrulama

> Bu bölüm, "30 Kasım 2026 haftası" bölümündeki 258 gözlemli veri setinin devamıdır; önceki haftalar değiştirilmemiştir. **Aşama 9'un veri toplama çalışmaları tamamlanmıştır. Model eğitilmemiştir, Aşama 10'a geçilmemiştir, yapay veri üretimi veya dengeleme yapılmamıştır.** Tüm deney kayıtları `datasets/stage9_v3_experiments/` klasöründedir.

**Kronolojik akış (saatler UTC)**

1. **Dengesizliğin belirlenmesi.** 258 gözlemli `stage9_ag_duzeyi_final.csv` NORMAL 189 (%73,3), LOAD 27, CONGESTION 32, FAILURE 10 (%3,9) idi; FAILURE ve CONGESTION yalnızca iki deneyle temsil ediliyordu. Veri seti bu hâliyle bağımsız deney sayısı bakımından zayıf bulundu.
2. **Ek deneylerin planlanması.** Her sınıfa yeni bağımsız oturumlar eklenmesine karar verildi; eski veri silinmeyecek, yeni gözlemler eskiye eklenecekti. CONGESTION ve FAILURE için `utils/congestion_experiment.py` ve `utils/failure_experiment.py` yardımcı kodları hazırlandı (bu iki dosya için ayrı test yoktur; derlenebilirlikleri ve mevcut `tests/` altındaki 155 testin geçtiği doğrulandı).
3. **NORMAL (≈09:52–10:02).** İki deney: `v3_normal_t1` (33 gözlem) ve `v3_normal_t2` (58 gözlem). Arıza, yük ve `tc` yoktu; uçtan uca ping kayıtlarında sırasıyla 174 ve 290 yanıt, her birinde 1 `error` satırı bulunur (`v3_normal_t*_e2e_ping.csv`).
4. **LOAD (≈10:06–10:22).** `v3_load_t1`: bildirilen 3 Mbps, sayaçla ölçülen **2,881 Mbps** (16 gözlem). `v3_load_t3`: bildirilen 3,5 Mbps, ölçülen **3,385 Mbps** (10 gözlem). Her ikisinde `load_verified=True`, yük sırasında ping kaybı %0 (`v3_load_t*_ozet.json`, `*_sayac.csv`).
5. **4 Mbps denemelerinde sistem sorunları.** `v3_load_t2` (4 Mbps) bir denemede Controller topolojisinin `edge_count=0`'a düşmesiyle, diğerinde ana makinenin takılmasıyla (`host_stall`, döngü 12,1 sn gecikti) iptal oldu; 3 Mbps'lik ilk `v3_load_t1` denemesi de `host_stall` ile durdu. Bu üç deneme `load_verified=False` olup anotasyon yazılmadı.
6. **Başarısız denemelerin dışlanması.** Bu denemelerin özetleri yalnızca belge amacıyla `stage9_v3_experiments/failed_attempts/` altında tutuldu; hiçbiri veri setine alınmadı. Sonuç olarak 4 Mbps'lik bir LOAD gözlemi yoktur; en yüksek doğrulanmış yük 3,385 Mbps'tir.
7. **FAILURE (≈10:35–11:00).** Dört kontrollü bağlantı kesintisi, GNS3'te elle Suspend/Resume ile, her seferinde farklı bir bağlantıda: `v3_fail_manual_20261201_t1` (4 gözlem), `t2` (5), `t3` (6), `t4` (11). Her birinde Controller günlüğünde `LINK_DOWN detected` ve `LINK_FAILURE confirmed`, bağlantı açılınca `LINK_UP` ve `PORT_RECOVERED` kaydı vardır (`*_controller_events.txt`, `*_down.txt`, `*_up.txt`, `*_state_*.json`).
8. **Aktif ve aktif olmayan yolların karşılaştırılması.** Kesilen bağlantı `t1` ve `t4`'te host trafiğinin kullandığı yoldaydı; `t2` ve `t3`'te değildi.
9. **Recovery ve failback sonuçları.** `t1`: alternatif yol (3 sıçrama) etkinleştirildi, 150 pingte 140 yanıt (**%6 kayıp**), bağlantı açılınca `FAILBACK_COMPLETE`. `t4`: aynı bağlantı; 180 pingte 171 yanıt (**%5 kayıp**), `FAILBACK_COMPLETE`. `t2` ve `t3`: Controller arızayı tespit etti ve alternatif yolu hesapladı, ancak `RECOVERY SKIPPED reason=no_affected_host_traffic` yazdı; ping 150/150 (%0 kayıp); bu iki deneyde recovery ve failback **gerçekleşmemiştir** ve başarılı recovery iddiası yoktur. Recovery Agent'ın kaybı azalttığı bu verilerle kanıtlanamaz.
10. **CONGESTION (≈11:05–11:19).** Dört deney, OVS ISL arayüzünde `tc` TBF sınırıyla: `t1` 1 Mbps, `t2` 1,5 Mbps, `t3` 3 Mbps, `t4` 0,5 Mbps (her biri 10 gözlem). İki yönlü trafik uygulandığı bildirilmiştir; ancak trafik çıktı dosyaları yalnızca `Terminated` içerdiğinden yönler kayıtlardan doğrulanamamıştır.
11. **Ölçümler.** `tc` düşen paket sayıları sırasıyla **119, 117, 93, 124**; ping 100/100 yanıt (%0 kayıp) ancak ortalama RTT ≈ 86, 65, 47 ve 146 ms (asgari ≈ 2 ms), yani sıkışıklık paket kaybıyla değil kuyruk gecikmesi ve `tc` düşmeleriyle kanıtlanmıştır. Her deney sonunda `*_tc_temizlik.txt` yalnızca varsayılan `fq_codel` kuyruğunu gösterir; ağ ayarları geri yüklenmiştir.
12. **Zamana göre etiketleme.** Her deneyin başlangıç/bitişi, kayıtlı kanıtla (`annotations_v3_*.csv`, `v3_*_annotations.csv`) anotasyon olarak yazıldı; anotasyon aralıkları Suspend/Resume ve `tc` zamanlarından birkaç saniye daha dardır.
13. **Port kayıtlarından ağ gözlemlerine.** Port düzeyi kayıtlar 5 saniyelik UTC pencerelerinde ağ düzeyi gözlemlere dönüştürüldü (13 sütun); en az 50 port koşulu uygulandı.
14. **Eski ve yeni verinin birleştirilmesi.** 183 yeni gözlem, 258 eski gözleme eklendi.
15. **v3 veri setinin oluşturulması.** `datasets/stage9_ag_duzeyi_v3.csv`: **441 gözlem, 23 deney**. `datasets/stage9_ag_duzeyi_final.csv` (258) ve diğer eski dosyalar silinmedi; v3'ün ilk 258 satırı eski dosyayla birebir aynıdır.
16. **Kalite değerlendirmesi (yeniden hesaplanarak).** 13 sütun; boş/NaN/sonsuz/negatif değer yok; tekrarlanan satır yok; tekrarlanan (deney, pencere) yok; pencereler 5 sn'ye hizalı; her deneyde tek etiket; 4 switch, 59 port. 183 yeni satırın değerleri ham port CSV'lerinden bağımsız yeniden hesaplandı: **0 uyuşmazlık**, `link_down_port_count` ve `admin_down_port_count` dahil. Dört yeni FAILURE deneyinde bu iki değerin 0 olması hata değildir: ham kayıtlarda tüm port satırlarında `link_up=1` ve `admin_up=1`'dir (GNS3 Suspend, OVS port durumunu değiştirmemiştir).
17. **Sınıf dengesizliği ve diğer sınırlamalar.**

| Sınıf | Gözlem | Oran | Deney |
|:--|--:|--:|--:|
| NORMAL | 280 | %63,5 | 5 |
| LOAD | 53 | %12,0 | 6 |
| CONGESTION | 72 | %16,3 | 6 |
| FAILURE | 36 | %8,2 | 6 |
| **Toplam** | **441** | | **23** |

   Veri seti hâlâ dengesizdir. Gözlemler aynı deneyin ardışık 5 sn pencereleridir ve bağımsız değildir; model değerlendirmesinde deney bazlı ayrım gerekir. FAILURE satırlarının yalnızca 5'inde (`stage9_failure_t1`) port durumu özellikleri 0'dan büyüktür; diğer 31 FAILURE satırında trafik ve port durumu özellikleri NORMAL'e çok benzer, yani FAILURE'ın bu 13 sütunla ayrılabilirliği kanıtlanmamıştır. v3 birleştirme betiği depoda bulunmamaktadır.
18. **Aşama 10 hazırlığı.** Veri toplama bitirildi; yeni deney yapılmayacak. Dengeleme (yeniden örnekleme, ağırlıklandırma vb.), özellik mühendisliği (olay tabanlı FAILURE özellikleri dâhil), deney bazlı eğitim/test ayrımı ve model eğitimi **Aşama 10'a bırakılmıştır; hiçbiri uygulanmamıştır.**

**Başarılı yönler:** her sınıfa bağımsız deney eklendi (FAILURE 2→6, CONGESTION 2→6, LOAD 4→6, NORMAL 3→5); etiketler kayıtlı kanıta dayanıyor; özellikler ham veriden doğrulandı; başarısız denemeler dışlandı.
**Başarısız / zayıf yönler:** 4 Mbps LOAD gerçekleştirilemedi; iki FAILURE deneyinde recovery uygulanmadı (aktif yolda değildi); FAILURE port durumu özelliklerinde görünmüyor; sınıf dengesizliği sürüyor; CONGESTION'daki iki yönlü trafik kayıtlardan doğrulanamadı.

**Güncel veri seti:** `datasets/stage9_ag_duzeyi_v3.csv` · rapor: `datasets/stage9_v3_kalite_raporu.txt` · ayrıntı: `datasets/README.md` §8 ve `docs/GELISTIRME_GECMISI.md` §19.7.

## 1 Aralık 2026 (devam) — Aşama 10.1–10.3: ilk makine öğrenmesi modelleri

> Veri toplama sonrası Aşama 10'un ilk bölümü yapıldı. Yeni deney yapılmadı, GNS3 çalıştırılmadı, Controller/ajanlar değiştirilmedi, ajan sisteme entegre edilmedi. Kod ve raporlar: `ml/`.

1. **Altyapı:** izole `ml/.venv` (scikit-learn 1.7.2, numpy 2.2.6, pandas 2.3.3); sürümler `ml/requirements.txt` içinde.
2. **Veri hazırlama:** hedef `label`; `experiment_id`, `window_start_utc` ve sabit `port_count`/`switch_count` girdi dışı. İki özellik seti: `base` (8) ve `temporal` (+10, yalnızca geçmiş pencerelere bakan).
3. **Doğrulama:** deney bazlı 3 katlı StratifiedGroupKFold. Seed 42 geçersizdi (bir katmanın testinde CONGESTION yok); ilk geçerli tohum 6 kullanıldı. Yardımcı olarak Leave-One-Group-Out. Ön işleme yalnızca eğitimde öğrenildi.
4. **Modeller:** Dummy, Logistic Regression, Random Forest, Extra Trees (`class_weight="balanced"`).
5. **Sonuç:** en iyisi temporal Random Forest: Balanced Accuracy 0,730 ± 0,016, Macro F1 0,697, FAILURE recall 0,759 (LOGO Balanced Accuracy 0,634). Temporal Extra Trees: 0,722 ± 0,116, 0,687, FAILURE recall 0,900 (LOGO 0,584). Dummy Balanced Accuracy 0,25.
6. **Sorunlar:** LOAD ve CONGESTION sık karışıyor (30/53 LOAD → CONGESTION; 21/72 CONGESTION → LOAD). FAILURE sinyali güvenilir değil: port durumu özellikleri yalnızca bir deneyde var, port durumu çıkarılınca recall düşmüyor (model küçük arka plan trafik farkına dayanıyor olabilir), aktif yolda olmayan arızalar zayıf.
7. **Testler:** 8 ML testi (grup ayrımı, özellik nedenselliği, sızıntı yok, etiket karıştırınca şans düzeyi, rapor tutarlılığı); sonuçlar yeniden çalıştırmada birebir aynı çıktı.
8. **Sonraki adım:** olay/topoloji tabanlı özelliklerin kullanılabilirliğinin araştırılması (deney kayıtlarında hangi özelliklerin gerçekten bulunduğu).

Ayrıntı: `docs/GELISTIRME_GECMISI.md` §19.8, `ml/README.md`.

## 1 Aralık 2026 (devam) — Aşama 10.4: özellik envanteri ve yeniden değerlendirme

> Yeni deney yapılmadı, GNS3 çalıştırılmadı, Controller/ajanlar ve v3 veri seti değiştirilmedi. Ayrıntı: `docs/GELISTIRME_GECMISI.md` §19.9, `ml/reports/`.

1. **Önceki ML çalışması GitHub'a yüklendi** (commit `6f784e0`).
2. **Özellik envanteri:** ham port kayıtlarından 23 deneyin tamamı için paket hızları ve sayaç farkları çıkarıldı (`ml/extract_port_features.py`; 1 bozuk NUL satırı atlandı). Trafik taşıyan portlarda dropped/error farkları her yerde 0; boşta-port `tx_dropped` artışı oturuma bağlı artefakt (12/23 deney); RTT yalnızca 7/23, Controller olayları 9/23 deneyde ve zaman damgasız → modele alınmadı.
3. **Yeniden değerlendirme:** aynı grup fold'ları, 5 model tohumu, LOGO. Paket hızı özellikleri (`ext`, `ext_temporal`) Balanced Accuracy'yi 0,717'den 0,885'e, LOGO'yu 0,628'den 0,817–0,867'ye çıkardı; LOAD→CONGESTION karışması 31'den 0–1'e düştü.
4. **Dikkat:** kazanç ağırlıklı olarak ortalama paket boyutundan geliyor ve LOAD/CONGESTION'ın farklı trafik üreticileriyle üretilmesinden etkilenmiş olabilir (doğrulanmadı). FAILURE'da aktif yolda olmayan arızalar hâlâ ayrılamıyor; karıştırıcı sayaçla FAILURE recall'unun ≈1,0 çıkması başarı sayılmadı.
5. **Karar:** model ajan olarak entegre edilmedi; iki aday (`ext_temporal/RF`, `ext/RF`) çevrimdışı kaldı.

## 1 Aralık 2026 (devam) — Aşama 10.5: AI Anomaly Detection Agent (ilk sürüm, yalnızca gözlem)

> GNS3/Docker çalıştırılmadı; Controller değiştirilmedi. Ajan Controller'a **bağlı değildir**. Ayrıntı: `docs/GELISTIRME_GECMISI.md` §19.10, `ml/README.md`.

1. **Aşama 10.4 GitHub'da** (commit `980f457`).
2. **Ajan** (`agents/anomaly_agent.py`) `PORT_METRICS`'i 5 sn'lik ağ düzeyi pencerelere toplar (`ml/realtime_features.py`), eğitimdeki `features_ext.build_ext` ile özellikleri üretir, `ext_temporal` RandomForest ile tahmin eder ve `ANOMALY_PREDICTION` yayınlar. Güven < 0,7 ise `UNKNOWN`.
3. **FAILURE ayrı değerlendirilir:** Failure Agent onayı (`LINK_FAILURE`, `PORT_HEALTH_CHANGED=FAILED`) varsa `FAILURE_CONFIRMED`; yalnızca model diyorsa `FAILURE_SUSPECTED_UNCONFIRMED`.
4. **Uyum testi:** `active_port_count` tanımı (`throughput_mbps > 0,2`) v3 CSV'nin 441 satırında yeniden üretildi; eğitim/gerçek zaman özellik eşliği testlerle doğrulandı.
5. **Model dosyası depoya konmadı** (pickle; yeniden üretilebilir, SHA-256 `ml/models/MANIFEST.md`'de).
6. **Testler:** `ml/tests` 30 geçti.

## 1 Aralık 2026 (devam) — Aşama 10.6: SHADOW entegrasyonu, ayrı AI süreci (yerel, henüz GitHub'da değil)

> GNS3/Docker çalıştırılmadı. Ayrıntı: `docs/GELISTIRME_GECMISI.md` §19.11.

1. 10.5 GitHub'a yüklendi (commit `1e29d42`); model dosyası pickle olduğu için depoya konmadı (`ml/models/MANIFEST.md`).
2. **Python ortamı uyuşmazlığı** (Controller sistem python'u numpy 1.21 / sklearn yok; model numpy 2.2.6) **ayrı süreç mimarisiyle** çözüldü: Controller yalnızca gözlem olaylarını tek yönlü UNIX soketiyle iletir (`utils/ai_bridge.py`), AI süreci `ml/.venv`'de çalışır (`ai_service/run_ai_agent.py`, `start_ai_agent.sh`). Controller bağımlılıkları değişmedi.
3. Etkinleştirme: Controller `SDN_AI_AGENT=shadow`, AI `./start_ai_agent.sh`; varsayılan kapalı.
4. Testler: kök 168, ML 45 geçti (köprü parite testi, süreç çökmesi, bozuk model, boşta CPU dahil).

## 1 Aralık 2026 (devam) — Aşama 10.7–10.8: AI Agent canlı SHADOW testi ve rapor

> Bu bölüm önceki bölümleri değiştirmez. 10.8'de yeni deney yapılmadı; GNS3, Controller, ajanlar, model ve veri setleri değiştirilmedi. Rapor: `deneyler/ASAMA_10_CANLI_AI_TEST_RAPORU.md`. Saatler UTC (yerel = UTC+3).

1. **19:34 – SHADOW başlatma:** Controller `SDN_AI_AGENT=shadow` ile, AI ajanı ayrı süreçte (`ml/.venv`) başlatıldı; 59 port izlendi.
2. **19:35–19:37 – NORMAL:** ajan 29 pencerede 26 NORMAL, 3 UNKNOWN (ham model 29/29 NORMAL). Rapor edilen 30/30 ping ve 10,418 ms için kayıt dosyası bulunamadı; doğrulanamadı.
3. **19:37:40–19:38:40 – LOAD:** ajan NORMAL/UNKNOWN'dan 13 ardışık LOAD'a geçti (güven maks 0,997). Başlangıç/bitiş işareti ve throughput ölçümü yok; Mbps sonucu yazılmadı.
4. **19:40:22 – FAILURE:** OVS arası Suspend/Resume; 100 ping, 88 alındı (%12; ardışık 12 kayıp). Controller günlüğü: `LINK_FAILURE confirmed` → 8 akışlı alternatif yol → `PORT_RECOVERED` → `FAILBACK_COMPLETE`. Ajan 26 pencerede: 18 NORMAL, 2 FAILURE_CONFIRMED, 4 FAILURE_SUSPECTED_UNCONFIRMED, 2 UNKNOWN; ham model FAILURE 5. Kurtarmanın kaybı azalttığı gösterilemedi. Son durum: 4 anahtar, 4 bağlantı, 2 host.
5. **19:45:55–19:47:43 – CONGESTION:** `tc` TBF 1 Mbit; 90 ping/88 alındı (%2,2), RTT ort 81,842 / maks 168,882 ms, 109 düşme. Ajan 12 pencerede 10 CONGESTION, 1 NORMAL, 1 UNKNOWN. fq_codel geri yüklemesinin komut çıktısı kayıtlı değil.
6. **Sorunlar:** CONGESTION kurulumu sırasında (tahmini) Controller'da 4 bağlantılı eşzamanlı LINK_FAILURE/NO_ALTERNATIVE_PATH (kök neden bilinmiyor); 19:46:05–19:46:15 için AI kaydı yok.
7. **Aşama 10 durumu:** 10.1–10.8 tamamlandı (SHADOW/gözlemci). Küçük kanıt özetleri `deneyler/sonuclar/asama10_canli_test/`. Testler: kök+deneyler 195, ML 45 geçti.

## 7 Aralık 2026 — Aşama 10 v4 BATCH3 aday veri seti

> Önceki bölümler değiştirilmemiştir. Yalnızca çevrimdışı veri işleme yapıldı: yeni deney, model eğitimi, SMOTE, GNS3/Controller/Docker erişimi yok. Aşama 11'e geçilmedi. **Veri seti FINAL değil, aday veri setidir.** Ayrıntı: `datasets/stage10_v4_batch3_durum_raporu.md`, `docs/GELISTIRME_GECMISI.md` §19.13.

1. **İki yeni FAILURE deneyi eklendi:** `v4_div_fail_ovs2_ovs4_t1` (9 gözlem) ve `v4_div_fail_ovs3_ovs4_t1` (6 gözlem; yalnız ilk 6 güvenilir pencere). 11:34:15–11:34:20 penceresi LLDP bozulması nedeniyle karantina; sonraki şüpheli pencereler dışarıda.
2. **Veri seti 565 gözleme ulaştı** (550 + 15): NORMAL 280 (%49,6), LOAD 88 (%15,6), CONGESTION 110 (%19,5), FAILURE 87 (%15,4); **hâlâ dengesiz** (oran 3,89 → 3,22). Yapay çoğaltma yok.
3. **Doğrulama:** önceki 550 satır bayt bayt aynı; tekrar/örtüşme yok; 41 özellik hesaplandı (eski satırlarda 0 uyuşmazlık, sızıntı testi 0); yeni satırlarda NaN yok.
4. **Bilinen sınırlılık:** iki yeni FAILURE deneyinde etiket başlangıç kuralı farklı (ovs2_ovs4: Controller `LINK_FAILURE`; ovs3_ovs4: operatör down + 3 sn pay, çünkü Controller 11 sn geç yazdı; `rx_packets` sayaç donmasıyla doğrulandı).
5. **Eksikler:** baseline işaretli yeni NORMAL yok, FAILURE çeşitliliği düşük (aynı kısa oturum, yüksüz), LOAD/CONGESTION çakışması, temel sütunlarda FAILURE ≈ NORMAL, Agent yalnız 4 özelliği üretiyor.

## 7 Aralık 2026 (devam) — Aşama 10 v4 BATCH4 aday veri seti

> Önceki bölümler değiştirilmemiştir. Yalnızca çevrimdışı veri işleme ve log incelemesi: yeni deney, model eğitimi, SMOTE, GNS3/Controller/Docker/AI Agent değişikliği yok. Aşama 11'e geçilmedi. **Veri seti FINAL değil, aday ve hâlâ dengesizdir.** Ayrıntı: `datasets/stage10_v4_batch4_durum_raporu.md`, `docs/GELISTIRME_GECMISI.md` §19.14.

1. **Yeni LOAD–CONGESTION çifti eklendi:** LOAD +7 (88→95), CONGESTION +7 (110→117). Toplam **579 gözlem**, 42 deney kimliği: NORMAL 280 (%48,4), LOAD 95 (%16,4), CONGESTION 117 (%20,2), FAILURE 87 (%15,0); dengesizlik oranı 3,22. 31 UNKNOWN pencere dışarıda.
2. **Deney sonuçları:** LOAD 75/75 ping, 1,513 Mbps; CONGESTION 75/75 ping, 0,985 Mbps (tc 1 Mbit, 100 düşme, RTT 29×). İki deney grup haritasında tek çift olarak işaretlendi.
3. **Controller incelemesi:** CONGESTION'da 17:00:13'te tek bağlantıda ≈0,93 sn'lik `LINK_DOWN`/`LINK_FAILURE`. Neden **bilinmiyor** (LLDP süre aşımıyla uyumlu ama kanıtlanamadı; olay anı için port sayacı yok). Özellikler etkilenmedi (olay etiketten 51 sn önce, yeniden hesaplamada 0 fark).
4. **Doğrulama:** önceki 565 satır bayt bayt aynı; 41 özellik hesaplandı (eski satırlarda 0 uyuşmazlık, sızıntı testi 0, NaN yok); tekrar/örtüşme yok.
5. **Bilinen sınırlılık:** iki deneyin aynı trafik komutunu kullandığı kanıtlanamıyor (komut/hedef hız kayıtlı değil). Gelecek deneyler için metadata önerisi raporda.
6. **Eksikler:** yeni dönemde baseline işaretli NORMAL yok, FAILURE çeşitliliği düşük (batch3'teki kural farkı geçerli), LOAD/CONGESTION çakışması, Agent yalnız 4 özelliği üretiyor.

## 7 Aralık 2026 (akşam) — Aşama 10: kayıt altyapısı şema 2 + ileri model karşılaştırması
1. **Kayıt altyapısı:** trafik/tc/topoloji metadata, `record.json`, `compare`, kimlik karışması koruması (22 yeni test; kök 228, ML 62 test geçti). Commit 58a4fd2. OVS↔DPID eşleşmesi çözülmedi (not).
2. **Modeller:** CatBoost, XGBoost, Random Forest (aynı grup-bazlı protokol; iç içe HPO; LOGO; gün-dışlamalı). BA 0,95–0,96, fark gürültü içinde. FAILURE recall 0,885–0,908 (precision 1,0); kaçırılanların 7/8'i yük altındaki tek FAILURE deneyi.
3. **LOAD–CONG:** karışma 73→0 (8 temel→49 özellik), ama yalnız paket boyutu BA 0,969 veriyor → üretici/oturum karışması olasılığı; iddia edilmiyor.
4. **TCN/GAT+TCN:** eğitilmedi; koşullar (ardışık pencere, bağımsız dizi, topoloji çeşitliliği) sağlanmadı; eksikler raporda.
5. **Canlı kullanım:** hayır; agent 41 özelliği üretmiyor. Grafikler ve açıklamalar: `ml/results/v4_presentation/`.

## 7 Aralık 2026 (gece) — Aşama 10→11 hazırlığı: paket boyutu, FAILURE, CatBoost SHADOW
1. Paket boyutu çıkarılınca BA ≈0,96→0,87 (CatBoost) / 0,95→0,86 (XGBoost); LOAD–CONG karışması %0→%17–19. Gerçek tıkanıklık tanıma iddiası yok.
2. FAILURE kaçıranlar yük altındaki tek deney; telemetri özellikleri ayırıyor, 4 sınıflı karar kuralı kaçırıyor; ikili dedektör post-hoc 7/7 (kanıt değil, hipotez).
3. Canlı özellik üreticisi eğitimle birebir (579/579 pencere, 0 fark); `AnomalyDetectionAgentV4` isteğe bağlı SHADOW, varsayılan değişmedi; kök 228 + ML 80 test geçti. Gerçek GNS3 testi yapılmadı.

## 7 Aralık 2026 (gece, devam) — Aşama 10: CatBoost SHADOW dört gerçek canlı test

> Yalnızca mevcut kayıtların çevrimdışı analizi: yeni deney, GNS3/Docker/Controller müdahalesi, yeniden eğitim, SMOTE, veri seti değişikliği ve Aşama 11 yok.

1. **Sonuç:** etiketli 47 pencerede 35 doğru, 0 yanlış sınıf, 12 UNKNOWN (katı %74,5; cevap verdiğinde 35/35). LOAD 10/10, CONGESTION 10/10, FAILURE 4/4, NORMAL 11/23 (kayıp unavailable).
2. **FAILURE:** model ≈7 sn sonra tespit etti (Controller'dan ≈4,5 sn önce), arıza öncesi FAILURE yok; `PATH_ACTIVE`/`FAILBACK_COMPLETE` gerçekleşti; 12/150 ardışık ping kaybı PATH_ACTIVE ile bitti; 2 model/kural uyuşmazlığı zaman hizalama farkı (kural 4,5 sn geç; LINK_UP sonrası kural temiz). Recovery faydası karşı deney olmadığından ölçülemedi.
3. **UNKNOWN:** 3 yerde pencere üretilmedi (neden bilinmiyor) → 30 sn geçmiş boşluğu; NORMAL/LOAD'da planlanmamış LINK_DOWN.
4. **Eksikler:** tek deney/sınıf, yük altında FAILURE, canlı özellik günlüğü, paket boyutu bağımlılığı, alternatif yol sayaçları.
5. Ayrıntı: `ml/ASAMA10_CATBOOST_CANLI_TEST_SONUCLARI.md`; grafikler: `ml/results/v4_presentation/live_tests/`.

## 7 Aralık 2026 (gece, devam 2) — Aşama 10: canlı UNKNOWN / eksik pencere kök nedeni

> Yalnızca çevrimdışı analiz ve küçük kod değişikliği: yeni deney, GNS3/Docker/Controller müdahalesi, model eğitimi, veri seti değişikliği, SMOTE ve Aşama 11 yok. Eşik 0,9 değişmedi.

1. **Kök neden:** 3 eksik kova ve 14 sn geç kapanan 3 pencere = VM/ana makine ≈9 sn donması (journald `Long readout interval` 9,28 sn, rtkit `canary starving`; saniye saniye eşleşme). Kod/EventBus/köprü/tampon hatası bulunmadı. Spurious `LINK_DOWN`'lar (20:08:54, 20:15:14) ve batch4'teki açıklanamayan 17:00:13 olayı aynı sınıf.
2. **UNKNOWN:** 12'nin 11'i veri boşluğu sonrası geçmiş eksik (6 pencere/boşluk, yapısal), 1'i düşük güven (0,792).
3. **Düzeltme:** eksik kova `olcum_yok`, neden `veri_boslugu`, `emission_delay_s` + uyarı; tahmin/özellik uydurulmuyor. ml 86 + kök 228 test geçti.
4. **Kalan:** canlı doğrulama (yeni alanlar); VM donmalarının ana makine tarafı; deneylerde donma pencerelerini dışlama.

## 27 Aralık 2026 — Son canlı doğrulama, kampüs–SDN entegrasyonu ve teknik kapanış
1. **Failover/failback:** 3 planlı + 1 ek döngünün dördü tamamlandı; algılama ort. 12,2 sn, `PATH_ACTIVE` 5,5 ms, 12/150 ping kaybı. Controller'ı arıza sırasında yeniden başlatma testi gerçekleşmedi.
2. **Entegrasyon:** Kampüsün iki dağıtım anahtarı SDN omurgasına bağlandı, aralarındaki eski trunk kaldırıldı. Resume sonrası kısa L2 döngüsünü önleyen düzeltme ve 4 offline test eklendi.
3. **Kampüs failover'ı (tek deney):** trafik alternatif yola geçti ve geri döndü; algılama 14,5 sn, 14/150 ping kaybı.
4. **Sınırlılık:** AI Agent arızayı tanıdı (9/10 pencere), arızasız kampüs ping'inde `UNKNOWN` verdi (7/7).
5. Teknik geliştirme kapatıldı. Sonuçlar: `AKADEMIK_RAPOR_SONUCLARI.md`.
