# Smart SDN: Multi-Agent Self-Healing Campus Network

**GNS3 üzerinde kurumsal/kampüs ağı, OpenFlow 1.3 tabanlı SDN omurgası ve dört ajanlı kural tabanlı arıza tespiti / otomatik kurtarma sistemi**

![OpenFlow](https://img.shields.io/badge/OpenFlow-1.3-2563EB)
![Controller](https://img.shields.io/badge/Controller-OS--Ken-0D9488)
![Python](https://img.shields.io/badge/Python-3.x-3776AB)
![Durum](https://img.shields.io/badge/Durum-A%C5%9Fama%209%20veri%20toplama%20tamamland%C4%B1-16A34A)

Smart SDN, bir omurga bağlantısı arızalandığında bunu Controller'ın otomatik tespit etmesini, kalan topolojide alternatif bir yol hesaplamasını, bu yolu OpenFlow kurallarıyla etkinleştirmesini ve bağlantı düzeldiğinde normal yönlendirmeye kontrollü biçimde dönmesini hedefleyen bir bitirme projesidir. Sistem GNS3 laboratuvarında çalışır; sonuçlar gerçek ağ ortamı için garanti değildir.

> **Dürüst özet.** Mekanizma (arıza onayı, alternatif yol, akış kurulumu, failback) çalışmaktadır ve canlı olarak gösterilmiştir. Aşama 8'de yapılan 12 ölçümlü deneyde ise sonuçlar karışıktır: 6 deney analiz programının ölçütlerine göre `BASARILI`, 6 deney `BASARISIZ` bulunmuştur; bir normal ağ denemesinde %64, bir bağlantı kopması denemesinde %70 paket kaybı yaşanmıştır. Ayrıntılar [Aşama 8 bölümünde](#16-aşama-8-performans-deneyleri) ve [sonuç raporunda](deneyler/ASAMA_8_SONUC_RAPORU.md) yer alır.
>
> **Güncel durum (1 Aralık 2026).** **Aşama 9 veri toplama çalışmaları tamamlandı.** Güncel veri seti [`datasets/stage9_ag_duzeyi_v3.csv`](datasets/stage9_ag_duzeyi_v3.csv): **441 gözlem, 23 deney** (NORMAL 280, LOAD 53, CONGESTION 72, FAILURE 36). Sınıflar hâlâ dengesizdir (NORMAL %63,5; FAILURE %8,2) ve gözlemler bağımsız değildir ([bölüm 19.7](#197-aşama-9-v3--genişletilmiş-ağ-durumu-veri-seti-1-aralık-2026)). **Aşama 10 (10.1–10.8) tamamlandı: AI ajanı SHADOW modunda gerçek GNS3 ağında dört durumda denendi (1 Aralık 2026, tek deneme/durum; model doğruluğu değil, uçtan uca işleyiş kanıtı)** — [rapor](deneyler/ASAMA_10_CANLI_AI_TEST_RAPORU.md), [§19.12](#1912-aşama-1078-canlı-gns3-shadow-testi-ve-rapor-1-aralık-2026). İlk çevrimdışı çalışma: ([bölüm 19.8](#198-aşama-101103-ilk-model-eğitimi-ve-değerlendirmesi-1-aralık-2026)).
>
> **Önceki nihai sürüm (30 Kasım 2026, tarihsel).** Aşama 9 ağ düzeyi veri seti hazırlandı: 258 gözlem, 11 deney (NORMAL 189, LOAD 27, CONGESTION 32, FAILURE 10); sınıflar dengeli değildir ve model eğitilmemiştir ([bölüm 19.6](#196-aşama-9-nihai-ağ-düzeyi-veri-seti-30-kasım-2026-haftası)).
>
> **Önceki durum (24 Kasım 2026).** Aşama 9 kapsamında dört ağ durumu (NORMAL, LOAD, CONGESTION, FAILURE) için 6373 kayıtlık etiketli bir port-metrik veri seti toplanmıştır ([bölüm 19](#19-bu-hafta-aşama-8-özeti-ve-aşama-9-veri-toplama)). Bu veri seti henüz bir model eğitmek için yeterli değildir; **yapay zekâ modeli eğitilmemiş, Aşama 10'a geçilmemiştir.**

---

## İçindekiler

1. [Projenin amacı ve çözdüğü problem](#1-projenin-amacı-ve-çözdüğü-problem)
2. [Temel özellikler](#2-temel-özellikler)
3. [Sistem mimarisi](#3-sistem-mimarisi)
4. [Multi-Agent yapısı](#4-multi-agent-yapısı-ve-ajanların-görevleri)
5. [Ağ topolojisi](#5-ağ-topolojisi)
6. [Kullanılan teknolojiler](#6-kullanılan-teknolojiler)
7. [Projenin çalışma mantığı](#7-projenin-çalışma-mantığı)
8. [Arıza algılama ve otomatik kurtarma](#8-arıza-algılama-ve-otomatik-kurtarma-süreci)
9. [Failover ve failback](#9-failover-ve-failback-mekanizmaları)
10. [Dashboard](#10-dashboard-özellikleri)
11. [Kurulum gereksinimleri](#11-kurulum-gereksinimleri)
12. [Kurulum ve çalıştırma](#12-kurulum-ve-çalıştırma-adımları)
13. [Proje klasör yapısı](#13-proje-klasör-yapısı)
14. [Test ve doğrulama](#14-test-ve-doğrulama)
15. [Geliştirme aşamaları](#15-geliştirme-aşamaları)
16. [Aşama 8 performans deneyleri](#16-aşama-8-performans-deneyleri)
17. [Gerçek performans sonuçlarının özeti](#17-gerçek-performans-sonuçlarının-özet-tablosu)
18. [Performans grafikleri](#18-performans-grafiklerine-bağlantılar)
19. [Aşama 8 özeti ve Aşama 9–10 çalışmaları](#19-bu-hafta-aşama-8-özeti-ve-aşama-9-veri-toplama)
20. [Bilinen sorunlar ve sınırlamalar](#20-bilinen-sorunlar-ve-sınırlamalar)
21. [Gelecek geliştirmeler](#21-gelecek-geliştirmeler)
22. [Lisans ve proje bilgileri](#22-lisans-ve-proje-bilgileri)

---

## 1. Projenin amacı ve çözdüğü problem

Geleneksel ağlarda bir bağlantı kopması, protokol yakınsama süresine bağlı kesintilere ya da elle müdahaleye yol açabilir. Smart SDN, ağın kontrol mantığını merkezi bir SDN Controller'da toplayarak arıza yönetimini gözlemlenebilir, olay tabanlı ve otomatik bir iş akışına dönüştürmeyi amaçlar:

`arıza tespiti` → `arızanın doğrulanması` → `alternatif yol hesabı` → `OpenFlow ile yolun etkinleştirilmesi` → `bağlantı dönünce failback`

Proje, basit bir SDN laboratuvarından VLAN'larla bölünmüş bir kampüs ağı modeline genişletilmiştir. Kurumsal tarafta access/distribution katmanları, router, NAT, güvenlik kuralları ve sunucular; SDN omurgasında ise dört Open vSwitch bulunur. İki taraf 27 Aralık 2026'da birleştirilmiştir: kampüsün iki dağıtım anahtarı artık SDN omurgası üzerinden haberleşir.

> **Önemli ayrım.** Ağı yöneten dört ajan **kural ve algoritma tabanlıdır.** CatBoost tabanlı AI Agent ayrı bir süreçtir ve yalnızca **SHADOW** (gözlemci) modunda çalışır: ağ durumunu sınıflandırır, ağa müdahale etmez.
>
> Rapor için doğrulanmış sonuçlar ve sınırlılıklar: [`AKADEMIK_RAPOR_SONUCLARI.md`](AKADEMIK_RAPOR_SONUCLARI.md).

## 2. Temel özellikler

| Özellik | Açıklama |
|:--|:--|
| Dinamik topoloji keşfi | Switch'ler OpenFlow bağlantısı ve DPID ile, linkler LLDP ile keşfedilir; ağ NetworkX grafı olarak tutulur |
| Dört ajan | Monitoring, Failure Detection, Routing, Recovery; `EventBus` ile gevşek bağlı haberleşme |
| Arıza tespiti | `LINK_DOWN` olayı ve port sağlık sınıflandırması (`HEALTHY`, `DEGRADED`, `FAILED`); arıza `LINK_FAILURE` ile doğrulanır |
| Alternatif yol | Arızalı bağlantı grafikten çıkarılarak kalan topolojide en kısa uygun yol hesaplanır; sabit `path1/path2` yoktur |
| OpenFlow kurtarma | Bilinen host çiftleri için yol boyunca MAC'e özgü akışlar (`cookie=0x6E`, `priority=100`) |
| Failback | Bağlantı kararlı hâle geldikten sonra (`FAILBACK_STABLE_SECONDS = 10`) kurtarma akışları temizlenir |
| Canlı dashboard | Streamlit tabanlı Detaylı Panel ve Sunum Modu; Controller'a müdahale etmeyen salt okunur arayüz |
| Kampüs ağı modeli | 5 VLAN, router-on-a-stick, nftables ile NAT/güvenlik duvarı, WEB/DNS/DB sunucuları |
| Başlangıç otomasyonu | `start_sdn.sh` ile GNS3 OVS düğümlerinin bulunması ve Controller'a bağlanması |
| Offline testler | 327 sistem + 89 ML testi, GNS3 gerektirmez (bkz. [§14](#14-test-ve-doğrulama)) |
| Performans ölçüm altyapısı | Ping kaydı analizi, CSV üretimi ve SVG grafikler (`deneyler/`) |

## 3. Sistem mimarisi

Aşağıdaki şema mantıksal mimariyi özetler. Gerçek GNS3 bağlantıları ve port numaraları çalışma sırasında keşfedilir.

```mermaid
flowchart TB
    subgraph CAMPUS["Kampüs / Kurumsal Ağ"]
        USERS["ADMIN · STAFF · STUDENT · GUEST"]
        ACCESS["Access + Distribution Switch'ler"]
        ROUTER["ROUTER-1 · VLAN Routing · NAT · Firewall"]
        SERVICES["SERVER VLAN · WEB · DNS · DB"]
        USERS --> ACCESS
        SERVICES --> ACCESS
        ROUTER --> ACCESS
    end

    subgraph BACKBONE["SDN Omurgası (GNS3)"]
        OVS["4 x Open vSwitch · OpenFlow 1.3"]
    end

    subgraph CONTROL["Kontrol ve Karar Katmanı"]
        CTRL["OS-Ken SDN Controller"]
        TOPO["LLDP + NetworkX Topology Manager"]
        BUS["EventBus"]
        AGENTS["Monitoring · Failure · Routing · Recovery"]
        CTRL --> TOPO
        CTRL <--> BUS
        BUS <--> AGENTS
    end

    ACCESS <--> |"802.1Q trunk (DIST-SW1, DIST-SW2)"| OVS
    OVS <--> |"OpenFlow 1.3"| CTRL
    CTRL --> STATE["runtime/state.json"]
    STATE --> UI["Streamlit · Detaylı Panel + Sunum Modu"]
```

### Dinamik keşif ve topoloji

- **Switch keşfi:** OpenFlow bağlantısı ve DPID.
- **Link keşfi:** LLDP (`osken-manager --observe-links`). Bu bayrak verilmezse link olayları üretilmez.
- **Topoloji saklama:** [`topology/topology_manager.py`](topology/topology_manager.py) içindeki NetworkX grafı.
- **Yönlendirme:** Güncel graf üzerinde alternatif/en kısa uygun yol hesabı.
- **Durum çıktısı:** Controller, [`utils/runtime_state.py`](utils/runtime_state.py) ile durumu atomik olarak `runtime/state.json` dosyasına yazar.

## 4. Multi-Agent yapısı ve ajanların görevleri

Sistem tek bir büyük karar fonksiyonu yerine, her biri ayrı bir işten sorumlu dört ajan kullanır. Ajanlar birbirini doğrudan çağırmaz; [`utils/event_bus.py`](utils/event_bus.py) üzerinden olay yayınlar ve abone olur.

| Ajan | Dosya | Sorumluluk |
|:--|:--|:--|
| 01 · Monitoring | [`agents/monitoring_agent.py`](agents/monitoring_agent.py) | Link/port durumlarını ve OpenFlow PortStats verilerini izler; RX/TX, throughput, paket hızı, drop/error sayaçlarını işler; `LINK_DOWN` olayını üretir. İstatistik aralığı 5 saniyedir |
| 02 · Failure Detection | [`agents/failure_agent.py`](agents/failure_agent.py) | Portları `HEALTHY` / `DEGRADED` / `FAILED` olarak sınıflandırır (eşikler dosyada tanımlıdır) ve gerçek link arızasını `LINK_FAILURE` ile doğrular |
| 03 · Routing | [`agents/routing_agent.py`](agents/routing_agent.py) | Güncel NetworkX grafında arızalı bağlantıyı dışlayarak alternatif yolu hesaplar; yol yoksa `NO_ALTERNATIVE_PATH` üretir |
| 04 · Recovery | [`agents/recovery_agent.py`](agents/recovery_agent.py) | Bilinen host trafiği için OpenFlow akışlarını yükler; kurtarma oturumunu, `PATH_ACTIVE` bildirimini ve failback'i yönetir |

```mermaid
sequenceDiagram
    participant M as Monitoring
    participant F as Failure Detection
    participant R as Routing
    participant H as Recovery
    participant O as Open vSwitch
    M->>F: LINK_DOWN / PORT_METRICS
    F->>R: LINK_FAILURE
    R->>H: RECOVERY_REQUEST + alternatif yol
    H->>O: FLOW_INSTALL_START / OpenFlow kuralları
    O-->>H: Akış kurulumu (FLOW_INSTALLED)
    Note over H,O: PATH_ACTIVE Controller günlüğüne kaydedilir
```

Bu ayrımın amacı, izleme, karar, rota seçimi ve uygulama bileşenlerinin bağımsız test edilebilmesi ve ileride öğrenme tabanlı bir ajanla genişletilebilmesidir.

## 5. Ağ topolojisi

### SDN omurgası

Dört Open vSwitch halka biçiminde bağlanır. GNS3 proje dosyası: [`gns3/Smart_SDN_MultiAgent_v2_Work.gns3`](gns3/Smart_SDN_MultiAgent_v2_Work.gns3) (31 düğüm, 33 bağlantı).

```mermaid
flowchart LR
    S1(("OVS-1")) --- S2(("OVS-2"))
    S1 --- S3(("OVS-3"))
    S3 --- S4(("OVS-4"))
    S4 --- S2
```

Sağlıklı durumda Controller günlüğünde `TOPOLOGY_GRAPH node_count=4 edge_count=4` görülür. Aşama 8 deneylerinde arıza enjeksiyonu OVS-1 ↔ OVS-2 bağlantısına GNS3'te Suspend/Resume uygulanarak yapılmıştır; bu durumda örnek alternatif yol `OVS-1 → OVS-3 → OVS-4 → OVS-2`'dir (3 sıçrama). Kod bu yolu sabit olarak tanımlamaz.

> Depoda topoloji veya dashboard için ekran görüntüsü/görsel dosyası **bulunmamaktadır**; yukarıdaki şemalar Mermaid ile üretilmiştir.

### VLAN planı

| VLAN | Grup | Alt ağ | Gateway |
|:--:|:--|:--|:--|
| 10 | ADMIN | `10.10.10.0/24` | `10.10.10.1` |
| 20 | STAFF | `10.10.20.0/24` | `10.10.20.1` |
| 30 | GUEST | `10.10.30.0/24` | `10.10.30.1` |
| 40 | STUDENT | `10.10.40.0/24` | `10.10.40.1` |
| 50 | SERVER | `10.10.50.0/24` | `10.10.50.1` |

**ROUTER-1**, router-on-a-stick alt arayüzleriyle VLAN'lar arası yönlendirmeyi yapar; nftables ile NAT ve stateful güvenlik duvarı kuralları uygulanır ([`configs/router/`](configs/router/)).

### Sunucular

| Sunucu | IP | Teknoloji |
|:--|:--|:--|
| WEB-SERVER | `10.10.50.10` | lighttpd ([`configs/web/`](configs/web/)) |
| DNS-SERVER | `10.10.50.53` | dnsmasq ([`configs/dns/`](configs/dns/)) |
| DB-SERVER | `10.10.50.20` | MariaDB ([`configs/db/`](configs/db/)) |

`PC1` (`10.0.0.1`) ve `PC2` (`10.0.0.2`), SDN omurgasındaki failover denemeleri ve Aşama 8 ölçümleri için kullanılan ayrı test uçlarıdır; kurumsal VLAN kullanıcılarından bağımsızdır. Aralık deneylerinde AlpineLinux-1 (`10.0.0.101`) ve AlpineLinux-2 (`10.0.0.102`) kullanılmıştır.

### Kampüs – SDN bağlantısı

```mermaid
flowchart LR
    A["ADMIN · STUDENT · SERVER"] --- D1["DIST-SW1"]
    D1 ---|"e7 – eth7"| S1(("OVS-1"))
    S1 ---|"ana yol"| S2(("OVS-2"))
    S1 --- S3(("OVS-3")) --- S4(("OVS-4")) --- S2
    S2 ---|"eth7 – e7"| D2["DIST-SW2"]
    D2 --- B["STAFF · GUEST · ROUTER-1"]
```

- İki dağıtım anahtarı arasında doğrudan kablo yoktur. ADMIN ve STUDENT'ın router'a, STAFF ve GUEST'in sunuculara giden trafiği omurgadan geçer.
- **STAFF ve GUEST'in internet trafiği omurgadan geçmez**; ROUTER-1 aynı taraftadır.
- Kampüsü omurgaya bağlayan iki kablonun yedeği yoktur.
- **Açılış sırası:** önce OVS'ler ve Controller; dört omurga bağlantısı keşfedildikten sonra kampüs cihazları.
- Canlı doğrulama: [`deneyler/kampus_entegrasyon/README.md`](deneyler/kampus_entegrasyon/README.md).

**Ağ içi iletişim.** Aynı VLAN'daki cihazlar switch'ler üzerinden, farklı VLAN'lardaki cihazlar ROUTER-1 üzerinden haberleşir. SDN bölümünde Controller ile Open vSwitch cihazları OpenFlow 1.3 ile, Controller içindeki dört ajan ise EventBus üzerinden olay paylaşarak haberleşir.

### MariaDB veritabanı sunucusu

Kampüste gerçek bir veritabanı hizmeti sunmak ve uygulama seviyesinde erişimi doğrulamak için DB-SERVER üzerinde MariaDB kullanılmıştır. MariaDB alternatif rota hesabında veya otomatik kurtarmada görev almaz; SDN Controller ile doğrudan ilişkisi yoktur.

| Özellik | Değer |
|:--|:--|
| Sunucu / IP | DB-SERVER, `10.10.50.20` |
| Port | `3306` |
| Veritabanı | `smart_sdn` |
| Kullanıcı | `webapp` |
| Tablo | `network_status` |

Bağlantı ve doğrulama (GNS3'te DB-SERVER konsolundan; parola girilir):

```bash
mariadb -h 10.10.50.20 -P 3306 -u webapp -p
```

```sql
SHOW DATABASES;
USE smart_sdn;
SHOW TABLES;
SELECT * FROM network_status LIMIT 5;
```

MariaDB erişim bilgileri (parola vb.) GitHub'da paylaşılmamalıdır.

## 6. Kullanılan teknolojiler

| Katman | Teknoloji |
|:--|:--|
| Simülasyon | GNS3, Docker, VPCS, Alpine Linux, VirtualBox (Ubuntu 22.04) |
| SDN anahtarı | Open vSwitch, OpenFlow 1.3 |
| Controller | OS-Ken (Python) |
| Keşif | DPID, LLDP, OS-Ken Topology API |
| Topoloji / yönlendirme | NetworkX |
| Ajan haberleşmesi | Python `EventBus` |
| İzleme | OpenFlow PortStats / PortDesc |
| Dashboard | Streamlit, Plotly, pandas; `runtime/state.json` |
| Kampüs servisleri | nftables, lighttpd, dnsmasq, MariaDB |
| Otomasyon | Bash (`start_sdn.sh`, `start_dashboard.sh`), Docker CLI |
| Test ve analiz | Python `unittest`, Python standart kütüphanesi (`deneyler/`) |
| Sürüm kontrolü | Git, GitHub |

### Neden Open vSwitch?

Kampüs erişim ve dağıtım katmanında normal Ethernet switch'ler kullanılmıştır. SDN omurgasında ise Open vSwitch seçilmiştir, çünkü OVS **OpenFlow'u destekler**: Controller, Routing Agent'ın hesapladığı alternatif yolu OpenFlow akış kurallarıyla switch'lere uygulayabilir. STP/RSTP gibi protokoller alternatif bağlantı kullanabilir, ancak GNS3'teki basit Ethernet switch modeli OpenFlow Controller tarafından özel akış kurallarıyla yönetilemez. OVS açık kaynaktır ve bu projede fiziksel cihaz satın alınmadan GNS3'te Docker container'ı olarak çalıştırılmıştır; gerçek bir kurulumda donanım ve bakım maliyetleri ayrıca değerlendirilmelidir. OVS zorunlu tek seçenek değildir, OpenFlow destekleyen başka switch'lerle de benzer bir sistem kurulabilir.

## 7. Projenin çalışma mantığı

1. Controller başlar; OVS düğümleri OpenFlow 1.3 ile bağlanır, DPID'ler keşfedilir.
2. LLDP ile linkler bulunur ve NetworkX grafı oluşur.
3. Normalde trafik, Controller'ın learning-switch mantığıyla iletilir.
4. Monitoring Agent periyodik port istatistikleri toplar ve link/port olaylarını EventBus'a yayınlar.
5. Failure Detection Agent olayları değerlendirir, arızayı doğrular.
6. Routing Agent alternatif yol hesaplar ve `RECOVERY_REQUEST` yayınlar.
7. Recovery Agent akışları kurar, yol etkinleşince `PATH_ACTIVE` kaydeder.
8. Controller durumu `runtime/state.json` dosyasına yazar; dashboard bu dosyayı salt okunur okur.

## 8. Arıza algılama ve otomatik kurtarma süreci

Bir omurga linki GNS3'te Suspend edildiğinde olay günlüğünde şu akış görülür:

```text
[MONITORING] LINK_DOWN
[FAILURE]    LINK_FAILURE
[ROUTING]    ALTERNATIVE_PATH
[RECOVERY]   REQUEST
[RECOVERY]   FLOW_INSTALL_START
[RECOVERY]   FLOW_INSTALLED
[RECOVERY]   PATH_ACTIVE
```

Recovery Agent akışları şu kurallara göre oluşturur:

- `in_port + eth_src + eth_dst` eşleşmesi kullanılır; sınırsız wildcard yönlendirme yapılmaz.
- Kurtarma akışları `cookie=0x6E` ve `priority=100` ile işaretlenir; normal MAC öğrenme ve LLDP/table-miss akışlarından ayrı yönetilir.
- Kurulum başarısız olursa kısmi kurallar geri alınabilir.
- Kurtarma yolunda ayrı bir arıza olursa oturum `SESSION_INVALIDATED` ile geçersiz kılınır ve akışlar temizlenir (`RECOVERY_FLOWS_REMOVED`).

Her arıza kurtarılabilir değildir: alternatif yol yoksa `NO_ALTERNATIVE_PATH`, etkilenen bilinen host trafiği yoksa `RECOVERY_SKIPPED` kaydedilir. Sistem sahte başarı üretmek yerine kararını açıkça kaydeder.

**Controller tepki süresi, uçtan uca kesinti değildir.** `state.json` incident kayıtlarında arıza algılamadan `PATH_ACTIVE`'e kadar geçen süre, Aşama 8 deney dönemindeki dört olayda 7,5–18,5 ms olarak kaydedilmiştir. Bu, Controller'ın iç işlem süresidir; fiziksel kopmanın Controller'a ulaşma süresini ve istemcinin yaşadığı paket kaybını içermez. Aynı dönemdeki ping kayıplarında başarılı denemelerde en uzun kesinti 2 ve 5 pakettir (nominal ≈ 2–5 s, tahmini).

## 9. Failover ve failback mekanizmaları

**Failover:** Arıza doğrulanınca Routing Agent alternatif yolu hesaplar, Recovery Agent akışları kurar ve `PATH_ACTIVE` olayını yazar. Kurtarma oturumu durum makinesiyle izlenir (`RECOVERED`, `INVALIDATED`, `NO_PATH`, vb.).

**Failback:** Bağlantı geri geldiğinde (`LINK_UP`, `PORT_RECOVERED`) Recovery Agent `FAILBACK_PENDING` durumuna geçer; bağlantı `FAILBACK_STABLE_SECONDS = 10` saniye kararlı kalırsa `FAILBACK_START` ile kurtarma akışlarını siler (`RECOVERY_FLOWS_REMOVED`) ve `FAILBACK_COMPLETE` ile normal öğrenme yönlendirmesine döner. Kararlılık süresi kodda tanımlıdır; zamanlayıcı 5 saniyede bir tetiklendiği için fiili bekleme koddaki açıklamaya göre 10-15 saniyedir.

Bu mekanizmaların canlı gözlemi, Aşama 8 ön denemesindeki `removed=32/32` kayıtlarında ve 22 Kasım 2026 15:17–15:33 arasındaki ek denemelerin state kaydında bulunur. Aşama 8'in 12 ölçümlü deneyinin state kopyalarında `FAILBACK_COMPLETE` **kayıtlı değildir** (bkz. [bölüm 16](#16-aşama-8-performans-deneyleri)).

## 10. Dashboard özellikleri

Streamlit panelinin iki modu vardır; her ikisi de `runtime/state.json` dosyasını salt okunur izler, Controller'ı başlatmaz ve switch yapılandırmasını değiştirmez.

**Sunum Modu** (`?mode=sunum`, [`dashboard/presentation.py`](dashboard/presentation.py)):

- KPI kartları: Controller, aktif switch, aktif bağlantı, aktif arıza, Recovery durumu.
- Canlı ağ haritası: sağlıklı linkler, kopmuş linkler ve etkin kurtarma yolu ayrı renklerle.
- Ajan zinciri ve self-healing zaman çizelgesi (algılama, doğrulama, yol hesabı, akış kurulumu, `PATH_ACTIVE`, link dönüşü, failback).
- Güncel ve geçmiş olay ayrımı.

**Detaylı Panel** ([`dashboard/app.py`](dashboard/app.py)): link/port durumları, RX/TX, throughput, paket hızı, drop/error metrikleri, trafik grafikleri, OVS envanteri, ajan istatistikleri, incident geçmişi ve filtrelenebilir olay günlüğü.

```bash
# Controller ve GNS3 zaten çalışıyorken, ayrı bir terminalde:
./start_dashboard.sh
```

- Detaylı Panel: `http://127.0.0.1:8501/`
- Sunum Modu: `http://127.0.0.1:8501/?mode=sunum`
- `start_dashboard.sh`, en son yazılan CatBoost tahmin kaydını (`logs/ai_predictions_v4*.jsonl`) kendisi seçer. AI Agent, dashboard'dan **önce** başlatılmalıdır.

Arayüzdeki süreler Controller olay zamanlarını temsil eder. OVS'de kurtarma akışının varlığı ve PC1–PC2 ping testi ayrıca doğrulanmalıdır.

## 11. Kurulum gereksinimleri

- Ubuntu 22.04 tabanlı Linux (projede VirtualBox VM kullanıldı).
- GNS3 2.2.x; Docker, Open vSwitch destekli GNS3 image'ları, VPCS.
- Python 3, OS-Ken, NetworkX.
- Dashboard için Streamlit, Plotly, pandas ([`dashboard/requirements.txt`](dashboard/requirements.txt)).
- AI Agent (isteğe bağlı, ayrı sanal ortam): [`ml/requirements.txt`](ml/requirements.txt).

Geliştirme makinesinde kullanılan sürümler: Python 3.10.12; Controller için Ubuntu paketleri `python3-os-ken` 2.3.1, `python3-eventlet` 0.30.2, `python3-networkx` 2.4; dashboard için Streamlit 1.65.0, Plotly 7.1.0, pandas 2.3.3.

GNS3 image/container kurulumları, sistem servisleri ve kalıcı runtime verileri repo içeriğinden bağımsızdır. Başka bir bilgisayarda çalıştırmak için aynı ortamın hazırlanması gerekir; bu belgede tüm bu bağımlılıkların kesin sürümleri doğrulanmamıştır.

## 12. Kurulum ve çalıştırma adımları

### 1. Depoyu klonla

```bash
git clone https://github.com/betulaltunyuva/smart-sdn-gns3.git
cd smart-sdn-gns3
```

### 2. GNS3 topolojisini başlat

GNS3'te [`gns3/Smart_SDN_MultiAgent_v2_Work.gns3`](gns3/Smart_SDN_MultiAgent_v2_Work.gns3) projesini aç; Docker, router, sunucu ve test PC düğümlerini başlat.

### 3. SDN Controller'ı başlat

```bash
./start_sdn.sh
```

Betik çalışan GNS3 OVS container'larını bulur, yönetim IP'lerini kontrol eder, OpenFlow 1.3 ile Controller hedefini yapılandırır ve zaten çalışan bir Controller varsa ikincisini başlatmamaya çalışır. Controller doğrudan şöyle de başlatılabilir:

```bash
osken-manager --observe-links controller/sdn_controller.py
```

```bash
./start_sdn.sh --no-controller   # yalnızca OVS yapılandırması
tail -f logs/controller.log      # Controller günlüğü
```

Bu test ortamındaki Controller hedefi `192.168.122.1:6653`'tür; farklı kurulumlarda değişebilir.

### 4. Dashboard'u aç

```bash
python3 -m venv .venv
.venv/bin/pip install -r dashboard/requirements.txt
./start_dashboard.sh
```

### 5. (İsteğe bağlı) CatBoost AI Agent'ı SHADOW modunda başlat

```bash
python3 -m venv ml/.venv && ml/.venv/bin/pip install -r ml/requirements.txt
SDN_AI_AGENT=shadow ./start_sdn.sh                 # Controller köprüsü açık
./start_ai_agent.sh --model-kind catboost_v4       # ayrı terminal
```

`--model-kind` verilmezse eski RF modeli (`rf`) seçilir; bu model depoda yoktur. Dashboard'daki AI paneli en son yazılan CatBoost kaydını okur.

### 6. Test trafiği oluştur

PC1 VPCS konsolundan:

```text
PC1> ping 10.0.0.2
```

Ardından GNS3'te tek bir omurga bağlantısını Suspend/Resume ederek topoloji, ajan olayları ve ping davranışını izle.

### Kaydedilmiş VM durumundan dönüş notu

VirtualBox "Makinenin durumunu kaydet" ile açılan oturumlarda GNS3 container'ları çalışır görünse bile OVS yönetim IPv4 adresleri yeniden alınmak zorunda kalabilir. Teşhis için `virbr0`/DHCP ağını, OVS yönetim arayüzünün IPv4 adresini ve `ovs-vsctl ... is_connected` değerini kontrol et; ikinci bir Controller başlatma; `start_sdn.sh` kilidini rastgele silme. Bu not belirli bir laboratuvar oturumunda gözlemlenen davranışa dayanır.

## 13. Proje klasör yapısı

```text
smart-sdn-gns3/
├── agents/
│   ├── monitoring_agent.py        # Ağ/port izleme
│   ├── failure_agent.py           # Arıza ve sağlık kararı
│   ├── routing_agent.py           # Alternatif yol hesabı
│   ├── recovery_agent.py          # OpenFlow recovery ve failback
│   └── anomaly_agent*.py          # AI Agent (SHADOW)
├── ai_service/                    # AI Agent'ın ayrı süreci
├── ml/                            # Modeller, eğitim, değerlendirme, testler
├── controller/
│   └── sdn_controller.py          # OS-Ken, OpenFlow olayları
├── topology/
│   └── topology_manager.py        # NetworkX topolojisi
├── utils/
│   ├── event_bus.py               # Ajan haberleşmesi
│   ├── runtime_state.py           # Atomik canlı durum çıktısı
│   ├── dataset_collector.py       # Aşama 9: PORT_METRICS -> CSV (varsayılan kapalı)
│   └── dataset_labels.py          # Aşama 9: çevrimdışı etiketleme
├── dashboard/
│   ├── app.py                     # Detaylı Panel / mod seçimi
│   ├── presentation.py            # Sunum Modu
│   ├── state_reader.py            # Salt okunur durum okuyucu
│   └── requirements.txt
├── configs/                       # router (VLAN/NAT/firewall), dns, web, db
├── gns3/
│   └── Smart_SDN_MultiAgent_v2_Work.gns3
├── tests/                         # Offline testler (Controller, ajanlar, kampüs entegrasyonu)
├── datasets/                      # Aşama 9: birleşik etiketli veri seti, anotasyonlar, kalite raporu
├── deneyler/                      # Araçlar, ham veri, sonuçlar, raporlar
│   ├── son_canli_dogrulama_20261227/ # 27 Aralık failover/failback sonuçları
│   ├── kampus_entegrasyon/        # Kampüs–SDN entegrasyonu ve canlı doğrulama
│   ├── ping_analyzer.py           # Ping/pcap analizi
│   ├── experiment_runner.py       # Plan, şablon, state kopyası, CSV/SVG
│   ├── tests/                     # 27 analiz aracı testi
│   ├── ham_veri/                  # 12 ping kaydı + 9 state.json kopyası
│   ├── kaynak_kopyalar/           # PC1 konsol kopyaları
│   ├── sonuclar/                  # CSV ve 5 SVG grafik
│   ├── README.md                  # Deney aracı kılavuzu
│   ├── ASAMA_8_DENEY_SONUCLARI.md # Aşama 8.1-8.4 ön denemeleri
│   ├── ASAMA_8_SONUC_RAPORU.md    # 12 deneyin akademik sonuç raporu
│   ├── ASAMA_9_VERI_SETI_RAPORU.md # Aşama 9 teknik raporu
│   └── ASAMA_8_9_HAFTALIK_SUNUM_OZETI.md # Sunum konuşma metni
├── LICENSE                        # MIT lisansı
├── start_sdn.sh                   # SDN başlangıç otomasyonu
├── start_dashboard.sh             # Dashboard başlatıcı
├── start_ai_agent.sh              # AI Agent başlatıcı (SHADOW)
├── AKADEMIK_RAPOR_SONUCLARI.md    # Rapor için doğrulanmış sonuçlar ve sınırlılıklar
├── FINAL_PROJECT_AUDIT.md         # Teslim öncesi denetim
├── HAFTALIK_GELISME.md            # Haftalık gelişme kayıtları
└── README.md
```

`logs/`, `runtime/`, `datasets/*.csv` (yalnızca birleşik veri seti ve anotasyonlar istisnadır), sanal ortamlar, `*.pcap` ve GNS3 geçici verileri `.gitignore` kapsamındadır. Token, parola ve özel anahtarlar depoya eklenmemelidir. Ham ve ara veri dosyaları (`datasets/` altında ≈73 MB) yerelde kalır, depoya eklenmez.

## 14. Test ve doğrulama

Offline testler GNS3'e dokunmaz. Aşağıdaki sonuçlar 27 Aralık 2026'da çalıştırılmıştır.

```bash
python3 -m pytest -q tests deneyler/tests        # Controller, ajanlar, kayıt altyapısı, dashboard okuyucu
ml/.venv/bin/python -m pytest -q ml/tests        # model, özellik üretimi, AI Agent (SHADOW)
```

| Test grubu | Sonuç (geliştirme makinesi) | Sonuç (temiz klon) |
|:--|:--|:--|
| `tests` + `deneyler/tests` | 327 geçti | 327 geçti |
| `ml/tests` | 89 geçti | 64 geçti, 25 atlandı |

Temiz klonda atlanan testler, depoda tutulmayan dosyalara (RF `.joblib` modeli, ham port kayıtları, eski aday CSV) ihtiyaç duyar; atlama nedeni `-rs` ile görülür.

Offline test başarısı, gerçek ağdaki performansı veya tüm GNS3 senaryolarını doğrulamaz; canlı sonuçlar için [Aşama 8](#16-aşama-8-performans-deneyleri), [27 Aralık deneyleri](deneyler/son_canli_dogrulama_20261227/README.md) ve [kampüs entegrasyonu](deneyler/kampus_entegrasyon/README.md) bölümlerine bakınız.

## 15. Geliştirme aşamaları

| Aşama | Kapsam | Durum |
|:--:|:--|:--|
| 0 | Çalışan sürümü koruma | Tamamlandı |
| 1-4 | Kampüs ağı, VLAN, routing, NAT, firewall, sunucular | Tamamlandı |
| 5 | SDN switch mimarisi ve OpenFlow 1.3 | Tamamlandı |
| 6 | Dinamik topoloji, LLDP ve ajan iskeleti (6.1-6.5) | Tamamlandı |
| 7 | Multi-Agent entegrasyonu, arıza-recovery-failback doğrulaması; 7.7 Sunum Modu | Tamamlandı |
| 8 | Ölçümlü self-healing deneyleri (8.1-8.4 ön denemeler, 8.5 tekrarlı 12 deney, 8.6 raporlama) | **Deneyler tamamlandı, sonuçlar karışık** |
| 9 | İzleme metriklerinden etiketli veri seti (toplayıcı, etiketleme, 4 senaryo, 6373 kayıt, kalite kontrolü) | **Veri toplama ve etiketleme tamamlandı; latency/e2e kayıp alanları boş, bağımsız tekrar yok** |
| 10 | AI / anomali tespit ajanı (10.1–10.3 ML, 10.4 özellikler, 10.5 ajan, 10.6 SHADOW köprüsü, 10.7 canlı GNS3 testi, 10.8 rapor) | **Tamamlandı (SHADOW/gözlemci); canlı kanıt sınırlı** ([rapor](deneyler/ASAMA_10_CANLI_AI_TEST_RAPORU.md)) |
| – | Kampüs–SDN entegrasyonu ve son canlı doğrulama (27 Aralık 2026) | **Tamamlandı**; kampüs failover'ı tek deney ([sonuçlar](deneyler/kampus_entegrasyon/README.md)) |
| 11 | Gelişmiş güvenlik ve politika senaryoları | Yapılmadı; kapsam dışı, gelecek çalışma |
| 12 | Deneysel karşılaştırma ve akademik değerlendirme | Sonuçlar [`AKADEMIK_RAPOR_SONUCLARI.md`](AKADEMIK_RAPOR_SONUCLARI.md) dosyasında; Recovery'siz karşılaştırma yapılmadı |

## 16. Aşama 8 performans deneyleri

Aşama 8, self-healing davranışını kullanıcı açısından, yani PC1 → PC2 ping'iyle ölçer.

- **Toplam 12 gerçek deney:** 4 senaryo x 3 tekrar, her deneyde `ping 10.0.0.2 -c 100` (nominal aralık 1 s), 21-22 Kasım 2026.
- **Senaryolar:** (1) normal ağ, (2) bağlantı kopması (ping sırasında OVS-1 ↔ OVS-2 Suspend), (3) otomatik kurtarma (bağlantı kopukken ping), (4) failback (ping sırasında Resume).
- **Yöntem:** Ping çıktısı GNS3 konsolundan elle kaydedildi; her deneyden sonra `runtime/state.json` kopyalandı. Pcap kullanılmadı; ping kayıtlarında zaman damgası yoktur.
- **Araçlar:** [`deneyler/README.md`](deneyler/README.md); ham veri [`deneyler/ham_veri/`](deneyler/ham_veri/); sonuçlar [`deneyler/sonuclar/`](deneyler/sonuclar/).
- **Tam akademik rapor:** [`deneyler/ASAMA_8_SONUC_RAPORU.md`](deneyler/ASAMA_8_SONUC_RAPORU.md).

**Başarılı ve başarısız deneyler.** Analiz programı 6 deneyi `BASARILI`, 6 deneyi `BASARISIZ` olarak etiketlemiştir. Ölçütler senaryoya göre farklıdır (normal ve otomatik kurtarmada kayıp = 0; bağlantı kopması ve failback'te son paketin yanıtlanması). Bu nedenle etiketler tek başına yorumlanmamalıdır:

- `normal_t3`: arıza enjeksiyonu olmadan %64 kayıp; iletişim ölçüm sonuna kadar geri gelmedi (`BASARISIZ`).
- `baglanti_kopmasi_t2`: %70 kayıp; iletişim yeniden kurulmadı (`BASARISIZ`). State kopyasında `edge_count=0` ve `NO_ALTERNATIVE_PATH` görülür.
- `normal_t1/t2` (%2) ve `otomatik_kurtarma_t1/t2` (%1) tek tek paket kayıpları nedeniyle `BASARISIZ` etiketlidir.
- `failback_t2` 7 paket kaybetmesine rağmen `BASARILI`'dır, çünkü ölçüt yalnızca son paketin yanıtlanmasıdır.

**Kanıt durumu.**

- `PATH_ACTIVE` ve `FLOW_INSTALLED`, 9 state kopyasının 7'sinde kayıtlıdır; deney dönemindeki dört ayrı `PATH_ACTIVE` olayı 7,5-18,5 ms'lik Controller iç sürelerine sahiptir. Yalnızca `baglanti_kopmasi_t1` için bu süre (11,3 ms) otomatik olarak CSV'ye eşlenebilmiştir.
- `otomatik_kurtarma` deneylerinin state kopyalarında kurtarma oturumu `IDLE`'dır; bu senaryolardaki düşük kaybın Recovery Agent akışlarından kaynaklandığı **kanıtlanamamıştır**.
- `FAILBACK_COMPLETE`, 12 deneyin hiçbirinin state kopyasında kayıtlı değildir; bu olay yalnızca deneylerden sonraki (22 Kasım 15:17-15:33) ek denemelerde görülür.
- Normal ağ deneylerinde state kopyası alınmamıştır.

## 17. Gerçek performans sonuçlarının özet tablosu

Kaynak: [`deneyler/sonuclar/senaryo_ozeti.csv`](deneyler/sonuclar/senaryo_ozeti.csv) ve [`deney_sonuclari.csv`](deneyler/sonuclar/deney_sonuclari.csv). Her senaryo n = 3; ± örnek standart sapmadır.

| Senaryo | Analiz sonucu | Kayıp % (t1 / t2 / t3) | Kayıp % ort ± sd | Ort RTT (ms) | P95 RTT (ms) | Jitter (ms) | En uzun kayıp (paket) |
|:--|:--:|:--|--:|--:|--:|--:|--:|
| Normal ağ | 0 BASARILI / 3 BASARISIZ | 2 / 2 / **64** | 22,67 ± 35,80 | 10,36 | 39,49 | 8,78 | 2 / 2 / 64 |
| Bağlantı kopması | 2 / 1 | 3 / **70** / 5 | 26,00 ± 38,12 | 12,74 | 34,23 | 7,85 | 2 / 70 / 5 |
| Otomatik kurtarma | 1 / 2 | 1 / 1 / 0 | 0,67 ± 0,58 | 18,45 | 52,54 | 16,00 | 1 / 1 / 0 |
| Failback | 3 / 0 | 0 / 7 / 0 | 2,33 ± 4,04 | 12,82 | 33,43 | 10,62 | 0 / 7 / 0 |

Okuma notları:

- n = 3 olduğundan ve iki uç değer ortalamaları belirlediğinden, ortalamalar yerine tek tek tekrar değerleri ve medyanlar (kayıp medyanı: 2 / 5 / 1 / 0 paket) dikkate alınmalıdır.
- Normal ağ taban çizgisi kayıpsız değildir; bu nedenle arıza senaryolarındaki kayıp, arızadan bağımsız kararsızlıktan ayrıştırılamaz.
- Otomatik kurtarmadaki yüksek ortalama RTT, t2'deki 558,7 ms ve t3'teki 231,6 ms gibi tekil uç değerlerden etkilenir (medyan 8,16 ms).
- Controller `DETECTED → PATH_ACTIVE` süreleri (7,5-18,5 ms) ile kullanıcının yaşadığı kesinti (2-5 paket, tahmini 2-5 s) farklı büyüklüklerdir ve birbirine eşitlenmemelidir.

## 18. Performans grafiklerine bağlantılar

Çubuk tekrar ortalamasını, noktalar tek tek tekrarları gösterir.

| Metrik | Grafik |
|:--|:--|
| Paket kaybı (%) | [`grafik_kayip_yuzde.svg`](deneyler/sonuclar/grafik_kayip_yuzde.svg) |
| Ortalama RTT | [`grafik_rtt_ort_ms.svg`](deneyler/sonuclar/grafik_rtt_ort_ms.svg) |
| P95 RTT | [`grafik_rtt_p95_ms.svg`](deneyler/sonuclar/grafik_rtt_p95_ms.svg) |
| Jitter | [`grafik_jitter_ms.svg`](deneyler/sonuclar/grafik_jitter_ms.svg) |
| En uzun paket kaybı | [`grafik_en_uzun_kayip_patlamasi.svg`](deneyler/sonuclar/grafik_en_uzun_kayip_patlamasi.svg) |

![Paket kaybı (%)](deneyler/sonuclar/grafik_kayip_yuzde.svg)

![En uzun paket kaybı](deneyler/sonuclar/grafik_en_uzun_kayip_patlamasi.svg)

![Ortalama RTT (ms)](deneyler/sonuclar/grafik_rtt_ort_ms.svg)

![P95 RTT (ms)](deneyler/sonuclar/grafik_rtt_p95_ms.svg)

![Jitter (ms)](deneyler/sonuclar/grafik_jitter_ms.svg)

## 19. Bu hafta: Aşama 8 özeti ve Aşama 9 veri toplama

*Dönem: 23–24 Kasım 2026.*

### 19.1 Aşama 8'in doğrulanmış özeti

Aşama 8 ve Aşama 9 bu haftanın (23–24 Kasım 2026) sunum kapsamındadır. Aşama 8 deneyleri **21–22 Kasım 2026'da** yapılmış ve 22 Kasım'da commit edilmiştir (`d42c1b6`); bu hafta bu sonuçlar kod, ham veri ve raporlarla yeniden karşılaştırılmış, yeni deney yapılmamıştır. Doğrulanan durum:

| Konu | Doğrulanan sonuç |
|:--|:--|
| Deney sayısı | 12 (4 senaryo x 3 tekrar, 100 ICMP echo); 6 `BASARILI`, 6 `BASARISIZ` |
| Mekanizma | Arıza → alternatif yol → akış kurulumu zinciri (`LINK_FAILURE → ALTERNATIVE_PATH → FLOW_INSTALLED → PATH_ACTIVE`) günlükte ve state kopyalarında görülür; Controller iç süresi 7,5–18,5 ms |
| Kullanıcı etkisi | Başarılı bağlantı kopması denemelerinde 2 ve 5 paketlik kesinti; failback denemelerinde 0, 0 ve 7 paket kaybı |
| Sorunlu sonuçlar | `normal_t3` %64 kayıp (arıza yokken), `baglanti_kopmasi_t2` %70 kayıp (iletişim geri gelmedi, `edge_count=0`) |
| Açık sorun | LLDP topoloji kararsızlığı; kök neden çözülmedi |
| Kanıtlanamayanlar | Recovery Agent'ın kullanıcıdaki kaybı azalttığı; 12 deneyin hiçbirinde `FAILBACK_COMPLETE` state kaydı yok |

Ayrıntılar: [bölüm 16–18](#16-aşama-8-performans-deneyleri) ve [`deneyler/ASAMA_8_SONUC_RAPORU.md`](deneyler/ASAMA_8_SONUC_RAPORU.md).

### 19.2 Aşama 9: veri toplama ve etiketleme altyapısı

Aşama 9, Aşama 10'daki olası AI/anomali ajanı için **veri toplama ve etiketleme** aşamasıdır. **Bu aşamada hiçbir yapay zekâ / makine öğrenmesi modeli eğitilmemiştir.** Aşama 10'a geçilmemiştir.

| Bileşen | Görev |
|:--|:--|
| [`utils/dataset_collector.py`](utils/dataset_collector.py) | Monitoring Agent'ın EventBus'a yayınladığı `PORT_METRICS` olaylarını (ve `LINK_UP/DOWN`) 31 sütunlu CSV'ye yazan, yalnızca gözlemci toplayıcı. `SDN_DATASET=1` ile açılır, **varsayılan kapalıdır**; yazma hatası Controller'ı etkilemez |
| [`utils/dataset_labels.py`](utils/dataset_labels.py) | Ham CSV'yi doğrulanmış anotasyon aralıklarıyla çevrimdışı etiketler; `zero_traffic`, `lldp_loss`, `link_removed_event` kanıt olarak reddedilir |
| [`controller/sdn_controller.py`](controller/sdn_controller.py) | Yalnızca guard'lı import ve toplayıcıyı kuran birkaç satır eklendi; ajanlara dokunulmadı |
| [`tests/test_dataset_collector_offline.py`](tests/test_dataset_collector_offline.py) | 22 çevrimdışı test |
| [`datasets/README.md`](datasets/README.md) | Alan sözlüğü, etiketleme yöntemi, kullanım |

Örnek toplama komutu:

```bash
SDN_DATASET=1 SDN_DATASET_EXPERIMENT=normal_t1 SDN_DATASET_LABEL=UNKNOWN ./start_sdn.sh
```

### 19.3 Dört sınıflı veri seti

> **Not (1 Aralık 2026):** Bu bölüm ilk, port düzeyi veri setini (6373 satır, 24 Kasım) anlatır ve tarihsel kayıt olarak korunur. **Güncel veri seti** `datasets/stage9_ag_duzeyi_v3.csv`'dir (441 gözlem, 23 deney); bkz. [§19.7](#197-aşama-9-v3--genişletilmiş-ağ-durumu-veri-seti-1-aralık-2026). Önceki nihai sürüm (258 gözlem) için bkz. §19.6.

Birleştirilmiş dosya: [`datasets/stage9_birlesik_etiketli.csv`](datasets/stage9_birlesik_etiketli.csv) (≈1,4 MB; 6373 satır, 31 sütun, 4 Open vSwitch). Sayılar dosyadan yeniden hesaplanarak doğrulanmıştır.

| Senaryo | Kayıt | Deney kimliği | Uygulanan koşul ve gözlem |
|:--|--:|:--|:--|
| NORMAL | 4189 | `stage9_normal_t1` | Arıza/yük yok; 300 pingden 298'i yanıtlandı (%0,67 kayıp; kayıp seq 131 ve 177); ort. RTT 37,065 ms, medyan 7,353 ms, P95 110,756 ms, maks. 3286,714 ms (yüksek gecikme nedeni bilinmiyor) |
| LOAD | 590 | `stage9_load_t2` | VPCS ile 600 paket, 50 ms aralık, 1200 bayt; ölçülen en yüksek `throughput_mbps` ≈ 0,338 (hafif yük) |
| CONGESTION | 1299 | `stage9_congestion_t1` | OVS bağlantısında 2 Mbps TBF sınırı; 300 pingden 3'ü kayıp (%1); `tc` üzerinde 199 düşen paket; en yüksek `throughput_mbps` ≈ 2,08; sınır deney sonunda kaldırıldı |
| FAILURE | 295 | `stage9_failure_t1` | OVS-1 `eth1` yaklaşık 25 sn kontrollü kapatıldı; port ölçümlerinde `link_up=0`, `admin_up=0` kaydedildi |
| **Toplam** | **6373** | | |

**Veri kalitesi** ([`datasets/stage9_kalite_raporu.txt`](datasets/stage9_kalite_raporu.txt)):

- Tekrarlanan (zaman, switch, port) anahtarı: 0.
- `throughput_mbps` tüm satırlarda dolu.
- `latency_ms`, `e2e_loss_percent` ve `declared_load_mbps` **tüm satırlarda boştur**; ping özetleri port satırlarına eşlenmemiştir.
- Sınıflar dengesizdir (NORMAL %65,7; FAILURE %4,6) ve her sınıf **tek** deney oturumuyla temsil edilir.
- Etiketler deney aralığı düzeyindedir, port bazlı arıza kanıtı değildir: FAILURE satırlarının yalnızca 5'inde (kapatılan tek port) `link_up=0` görülür, 290'ında `link_up=1`.
- `experiment_id` ve `label_source` model özelliği olarak kullanılmamalıdır.

### 19.4 Aşama 9 doğrulamaları ve belirsizlikler

- **Testler:** `python3 -m pytest -q tests/ deneyler/tests/` → **90 başarılı, 0 başarısız, 2 uyarı** (NetworkX/NumPy `np.int` kullanımından kaynaklı bağımlılık uyarıları). Bunların 22'si veri toplayıcı testleridir. Python dosyalarının sözdizimi (`py_compile`) hatasızdır.
- **FAILURE deneyi:** `controller.log` zaman damgası içermediğinden, aynı Controller oturumunda görülen `ALTERNATIVE_PATH`, `PATH_ACTIVE` ve `FAILBACK_COMPLETE` olayları `stage9_failure_t1` penceresine kesin olarak atfedilememiştir; günlüğün sonunda ise `RECOVERY SKIPPED reason=no_affected_host_traffic` ve çok sayıda `NO_ALTERNATIVE_PATH` kaydı bulunur. FAILURE sırasında paket kaybı yaşanmıştır (ping çıktısı depoya kaydedilmemiştir, kayıp sayısı bilinmiyor); **kesintisiz iletişim iddia edilmemektedir.** Bağlantı açıldıktan sonra iletişimin geri geldiği bu depodaki bir kayıtla doğrulanamamıştır.
- **LOAD** sınıfı çok hafif bir yüktür (≈0,34 Mbps); yüksek yük davranışını temsil etmez.
- Veri seti **eğitim için yeterli değildir**: bağımsız tekrar deneyi yoktur.
- Depoya yalnızca birleştirilmiş veri seti, anotasyonlar ve küçük metin kanıtları eklenmiştir; ≈73 MB'lık ham/ara CSV dosyaları `.gitignore` ile dışarıda tutulur ve yerelde kalır.

### 19.5 Projenin mevcut durumu (24 Kasım 2026)

- **Tamamlanan:** Aşama 0–8 (kural tabanlı self-healing, ölçümlü deneyler, sonuçlar karışık) ve Aşama 9 veri toplama/etiketleme altyapısı ile ilk etiketli veri seti.
- **Sistem hâlâ kural tabanlıdır;** model eğitilmemiştir.
- **Aşama 9 eksikleri:** satır bazında gecikme ve uçtan uca kayıp, `declared_load_mbps`, bağımsız tekrar deneyleri, dengeli sınıflar.
- **Başlanmayan:** Aşama 10–12 (bkz. [bölüm 21](#21-gelecek-geliştirmeler)).

Teknik rapor: [`deneyler/ASAMA_9_VERI_SETI_RAPORU.md`](deneyler/ASAMA_9_VERI_SETI_RAPORU.md). Haftalık özet: [`HAFTALIK_GELISME.md`](HAFTALIK_GELISME.md). Sunum metni: [`deneyler/ASAMA_8_9_HAFTALIK_SUNUM_OZETI.md`](deneyler/ASAMA_8_9_HAFTALIK_SUNUM_OZETI.md).

### 19.6 Aşama 9 nihai ağ düzeyi veri seti (30 Kasım 2026 haftası)

> **Not (1 Aralık 2026):** Bu bölümdeki 258 gözlemli veri seti *önceki* nihai sürümdür ve v3'ün ilk 258 satırı olarak aynen korunmuştur. Güncel sürüm 441 gözlemli v3'tür: bkz. [§19.7](#197-aşama-9-v3--genişletilmiş-ağ-durumu-veri-seti-1-aralık-2026).

24 Kasım'daki ilk veri seti (§19.3, 6373 port satırı) tek oturumlu sınıflar içeriyordu. 25–30 Kasım arasında GNS3 üzerindeki gerçek SDN ağında NORMAL, LOAD, CONGESTION ve FAILURE deneyleri tekrarlandı ve ağ düzeyinde nihai bir veri seti üretildi. `datasets/stage9_birlesik_etiketli.csv` tarihsel çıktı olarak korunmuştur; aşağıdaki veri seti onun yerine geçen yeni, ağ düzeyinde bir çıktıdır.

**Eklenen deneyler**

- **LOAD:** `nc` ile kontrollü TCP yükü, bildirilen 1 Mbps (`s98_load_t3_retry2`) ve 2 Mbps (`s98_load_t4`, `s98_load_t5`). `s98_load_t5` için sayaçlarla ölçülen A1 TX / A2 RX = 1,966 Mbps. Yük kanıtı `annotations_s98_load_*.csv` dosyalarındadır.
- **CONGESTION:** OVS bağlantısında 2 Mbps `tc` TBF sınırı; `congestion_t3` deneyinde `tc` istatistiğinde 108 düşen paket kaydedildi, ping kaybı 0/65 oldu. Sıkışıklık koşulu `tc` kayıtlarıyla doğrulandı.
- **FAILURE (`failure_t3_retry1`):** switch bağlantısı kesildi, alternatif yol etkinleştirildi, bağlantı açılınca failback tamamlandı. 150 ping gönderildi, 142 yanıt alındı, **8 paket kayboldu (%5,33)**. Bağlantı kapalıyken state kopyasında aktif bağlantı sayısı 3, aktif recovery oturumu 1, `ALTERNATIVE_PATH` olayı 1; bağlantı açıldıktan sonra aktif bağlantı 4, aktif recovery oturumu 0, tamamlanan failback 1.

**Veri hazırlama:** port düzeyi ölçümler birleştirildi (15.282 satır) → 5 saniyelik UTC pencereleriyle ağ düzeyi aday veri seti (260 gözlem) → port kapsamı en az 50 olmayan 2 gözlem çıkarıldı (`stage9_congestion_t1`, port=30) → **258 gözlem, 11 deney oturumu**. Bozuk `s98_load_t3_port.csv` ve başarısız/doğrulanmamış deneme kayıtları veri setine alınmadı.

| Sınıf | Gözlem | Oran |
|:--|--:|--:|
| NORMAL | 189 | %73,3 |
| LOAD | 27 | %10,5 |
| CONGESTION | 32 | %12,4 |
| FAILURE | 10 | %3,9 |
| **Toplam** | **258** | |

Nihai dosyalar: [`datasets/stage9_ag_duzeyi_final.csv`](datasets/stage9_ag_duzeyi_final.csv) (13 sütun) ve [`datasets/stage9_final_kalite_raporu.txt`](datasets/stage9_final_kalite_raporu.txt). Ara çıktılar ve etiket kanıtları `datasets/` içindedir.

**Sınırlamalar (önemli)**

- Veri seti **dengeli değildir**: NORMAL sınıfı yaklaşık %73,3 ile baskındır; FAILURE yalnızca 10 gözlem ve 2 deney oturumundan (`stage9_failure_t1`, `failure_t3_retry1`) oluşur.
- Gözlemler bağımsız değildir; aynı deneyden gelen ardışık 5 sn'lik pencerelerdir. Model değerlendirmesinde pencere bazlı rastgele bölme yerine **deney bazlı ayrım** gerekir.
- `latency_ms` ve `e2e_loss_percent` port düzeyi veri setinde boştur; bu nedenle nihai özelliklere alınmamıştır.
- Etiketler deney düzeyindedir. CONGESTION etiketi, her portun ayrı ayrı tıkandığını kanıtlamaz; yalnızca ilgili deney aralığında sıkışıklık koşulunun uygulandığını gösterir.
- `experiment_id` ve etiket kaynağı model özelliği olarak kullanılmamalıdır.
- **Henüz hiçbir makine öğrenmesi modeli eğitilmemiştir;** doğruluk, F1 vb. bir başarı ölçütü yoktur. Aşama 10'a geçilmemiştir; veri seti Aşama 10 için hazırlanmıştır.

### 19.7 Aşama 9 v3 — Genişletilmiş Ağ Durumu Veri Seti (1 Aralık 2026)

> **Güncel veri seti bu bölümdeki `datasets/stage9_ag_duzeyi_v3.csv` dosyasıdır (441 gözlem, 23 deney).** Üç sürüm birbirine karıştırılmamalıdır: **6373** satır = ilk port düzeyi veri seti (24 Kasım, §19.3); **258** gözlem = önceki nihai ağ düzeyi sürüm (§19.6, `stage9_ag_duzeyi_final.csv`); **441** gözlem = güncel v3. Eski dosyalar tarihsel kayıt olarak korunmuştur; v3'ün ilk 258 satırı `stage9_ag_duzeyi_final.csv` ile birebir aynıdır (doğrulandı).

**Neden genişletildi?** 258 gözlemli sürümde FAILURE yalnızca 10 gözlem ve 2 deneyden, CONGESTION 2 deneyden oluşuyordu. 1 Aralık 2026'da yeni deneylerle her sınıfa ek bağımsız deney oturumları eklendi. **Aşama 9'un veri toplama çalışmaları tamamlanmıştır; Aşama 10 henüz başlamamıştır, model eğitilmemiştir.**

**1 Aralık 2026 deneyleri** (GNS3 üzerindeki gerçek ağ; kayıtlar [`datasets/stage9_v3_experiments/`](datasets/stage9_v3_experiments/) altındadır)

| Sınıf | Deney | Koşul ve doğrulanan kanıt | Gözlem |
|:--|:--|:--|--:|
| NORMAL | `v3_normal_t1`, `v3_normal_t2` | Arıza/yük/`tc` yok; uçtan uca ping kayıtlarında 174/175 ve 290/291 yanıt (her birinde 1 `error` satırı) | 33 + 58 |
| LOAD | `v3_load_t1` | `nc` TCP, bildirilen 3,0 Mbps; sayaçla ölçülen A1 TX **2,881 Mbps**, A2 RX 2,881 Mbps; yük sırasında ping kaybı %0 | 16 |
| LOAD | `v3_load_t3` | bildirilen 3,5 Mbps; ölçülen A1 TX **3,385 Mbps**, A2 RX 3,385 Mbps; ping kaybı %0 | 10 |
| CONGESTION | `v3_cong_manual_20261201_t1` / `t2` / `t3` / `t4` | OVS ISL arayüzünde `tc` TBF sınırı **1 / 1,5 / 3 / 0,5 Mbps**; `tc` düşen paket **119 / 117 / 93 / 124**; ping 100/100 yanıt (%0 kayıp) ancak ortalama RTT yaklaşık 86 / 65 / 47 / 146 ms (asgari ≈2 ms) | 4 x 10 |
| FAILURE | `v3_fail_manual_20261201_t1` / `t2` / `t3` / `t4` | GNS3'te farklı switch bağlantılarına elle Suspend/Resume; her birinde Controller `LINK_FAILURE confirmed` ve `LINK_UP` kaydı | 4 / 5 / 6 / 11 |

- **CONGESTION doğrulaması (kaynak dosyalardan):** `*_tc_sonra.txt` dosyalarında TBF `dropped` sayaçları ve `*_tc_temizlik.txt` dosyalarında deney sonunda yalnızca varsayılan `fq_codel` kuyruğunun kaldığı (TBF/prio kuralı kalmadı, ağ ayarı geri yüklendi) görülür. Ping çıktılarında paket kaybı yoktur; sıkışıklık kuyruk gecikmesi ve `tc` düşmeleriyle kanıtlanır. Deneylerde iki yönlü trafik uygulandığı bildirilmiştir; ancak `*_trafik.txt` dosyaları yalnızca `Terminated` içerdiğinden **trafik yönleri kayıt dosyalarından bağımsız olarak doğrulanamamıştır.**
- **LOAD:** 4 Mbps denemesi (`v3_load_t2`, iki deneme) ve 3 Mbps'lik ilk deneme sistem kaynaklı nedenlerle durdu (`host_stall` ve `controller: edge_count=0`); `load_verified=False`, anotasyon yazılmadı, **veri setine alınmadı**. Özetleri `stage9_v3_experiments/failed_attempts/` altındadır.
- **FAILURE — aktif yoldaki ve aktif yolda olmayan arızalar ayrıdır:**

| Deney | Kesilen bağlantı (kısaltılmış DPID:port) | Aktif trafik yolunda mı? | Sonuç |
|:--|:--|:--|:--|
| `t1` | `a6e4…:17 ↔ ee18…:4` | **Evet** | `ALTERNATIVE_PATH` + `PATH_ACTIVE` (3 sıçramalı yol); ping 150 gönderildi, 140 yanıt, **%6 kayıp**; bağlantı açılınca `FAILBACK_PENDING → START → COMPLETE` |
| `t2` | `2ee9…:6 ↔ a6e4…:4` | Hayır | `RECOVERY SKIPPED reason=no_affected_host_traffic`; ping 150/150 (%0 kayıp); `LINK_UP` ile bağlantı geri geldi; recovery/failback **uygulanmadı** |
| `t3` | `c2e2…:7 ↔ ee18…:6` | Hayır | `RECOVERY SKIPPED` (aynı neden); ping 150/150 (%0); `LINK_UP`; recovery/failback uygulanmadı |
| `t4` | `a6e4…:17 ↔ ee18…:4` | **Evet** | `PATH_ACTIVE`; ping 180 gönderildi, 171 yanıt, **%5 kayıp**; `FAILBACK_COMPLETE` |

  Recovery ve failback yalnızca `t1` ve `t4`'te gerçekleşmiştir; `t2` ve `t3` için başarılı recovery iddia edilmemektedir (kurtarılacak aktif trafik yoktu). Kayıp azalmasının Recovery Agent'a atfı bu verilerle kanıtlanamaz.

**Veri seti:** [`datasets/stage9_ag_duzeyi_v3.csv`](datasets/stage9_ag_duzeyi_v3.csv) · kalite raporu [`datasets/stage9_v3_kalite_raporu.txt`](datasets/stage9_v3_kalite_raporu.txt) · teknik ayrıntı [`datasets/README.md` §8](datasets/README.md)

- **Amaç:** Aşama 10'daki olası anomali/AI ajanı için ağ durumu sınıflandırma verisi.
- **Dört sınıf:** NORMAL, LOAD, CONGESTION, FAILURE.
- **Boyut:** 441 gözlem, 23 deney oturumu (11 eski + 12 yeni), 13 sütun.
- **Sütunlar:** `experiment_id, window_start_utc, label, port_count, switch_count, active_port_count, sum_rx_mbps, sum_tx_mbps, max_rx_mbps, max_tx_mbps, max_port_throughput_mbps, link_down_port_count, admin_down_port_count` (`experiment_id` ve `label` model özelliği değildir).
- **Zaman penceresi:** port ölçümleri 5 saniyelik UTC pencerelerinde ağ düzeyine toplanır (4 switch, 59 port).
- **Etiketleme:** deney zaman aralığına göre (`annotations_*.csv`, `*_annotations.csv`); etiket yalnızca kayıtlı kanıtla verilir (LOAD: sayaç, CONGESTION: `tc` düşmeleri + gecikme, FAILURE: Controller `LINK_FAILURE`/`LINK_UP`, NORMAL: arıza/yük yok).

| Sınıf | Gözlem | Oran | Deney |
|:--|--:|--:|--:|
| NORMAL | 280 | %63,5 | 5 |
| LOAD | 53 | %12,0 | 6 |
| CONGESTION | 72 | %16,3 | 6 |
| FAILURE | 36 | %8,2 | 6 |
| **Toplam** | **441** | | **23** |

**Doğrulama (1 Aralık 2026, CSV'den yeniden hesaplanarak):** 441 satır / 23 deney / 13 sütun; boş, NaN, sonsuz veya negatif değer yok; tekrarlanan satır ve tekrarlanan (deney, pencere) çifti yok; tüm pencereler 5 sn'ye hizalı; her deneyde tek etiket; her satırda 4 switch, 59 port; ilk 258 satır eski dosyayla birebir aynı. 183 yeni satırın port toplamları, `max_*` ve `link_down`/`admin_down` sayıları **ham port CSV kayıtlarından bağımsız olarak yeniden hesaplanmış, 0 uyuşmazlık bulunmuştur**.

**Sınırlamalar (önemli)**

- **Sınıflar dengesizdir:** NORMAL %63,5 çoğunluktadır, FAILURE yalnızca %8,2'dir. Veri yapay olarak çoğaltılmamış, silinerek dengelenmemiş, SMOTE uygulanmamıştır; dengesizlikle başa çıkma Aşama 10 kapsamındadır.
- **Gözlemler bağımsız değildir:** aynı deneyin ardışık 5 sn'lik pencereleridir. Model değerlendirmesinde pencere bazlı rastgele bölme yerine **deney bazlı** (ör. deney kimliğine göre) eğitim/test ayrımı gerekir; bağımsız birim 23 deneydir.
- **FAILURE etiketi port durumunda görünmez:** GNS3 Suspend sırasında OVS portları `link_up=1`/`admin_up=1` kalmış, arıza yalnızca Controller topoloji olaylarında (`LINK_DOWN detected`, `LINK_FAILURE confirmed`) görülmüştür. Bu nedenle 36 FAILURE satırının yalnızca 5'inde (`stage9_failure_t1`) `link_down_port_count > 0` ve `admin_down_port_count > 0` vardır; yeni dört FAILURE deneyinde bu değerler ham kayıtlarla tutarlı biçimde 0'dır. FAILURE satırlarındaki trafik düzeyi (ortalama `sum_rx_mbps` ≈ 0,004–0,03) NORMAL'e (≈ 0,003) benzer; mevcut 13 sütunla FAILURE'ın NORMAL'den ayrılabilirliği **kanıtlanmış değildir** ve olay tabanlı özellik gerekebilir (Aşama 10 kararı).
- **Etiketler deney düzeyindedir:** farklı bağlantılar kesilmiştir, ancak bunların hepsi aktif trafik yolunda değildi (yalnızca `t1`, `t4`); CONGESTION etiketi her portun tıkandığını kanıtlamaz.
- FAILURE ve CONGESTION pencereleri elle yürütülen işlemlerin zamanına dayanır; `down`/`up` saatleri ile anotasyon aralıkları arasında birkaç saniyelik belirsizlik vardır (anotasyon aralıkları işlem saatlerinden birkaç saniye daha dardır). Kenar pencerelerden 4'ü CSV'ye alınmamıştır (biri `port_count=16 < 50`; diğer üçünün gerekçesi depoda kayıtlı değildir).
- `latency_ms`/`e2e_loss_percent` port düzeyinde boştur ve ağ düzeyi özelliklere alınmamıştır. v3 birleştirme betiği depoda yoktur; yukarıdaki doğrulama bağımsız olarak yazılıp çalıştırılmıştır.
- Ham port CSV'leri (≈14 MB) ve ara `*_labeled.csv` dosyaları depoya alınmamış, yerelde kalmıştır; depoda anotasyonlar, özet/sayaç, ping, `tc`, state ve FAILURE Controller olay kayıtları vardır.

Yardımcı kodlar: [`utils/congestion_experiment.py`](utils/congestion_experiment.py), [`utils/failure_experiment.py`](utils/failure_experiment.py).

### 19.8 Aşama 10.1–10.3: ilk model eğitimi ve değerlendirmesi (1 Aralık 2026)

Kod, raporlar ve testler [`ml/`](ml/) altındadır (ayrıntı: [`ml/README.md`](ml/README.md)). **Bu çalışma Controller'a veya mevcut ajanlara entegre edilmemiştir; yalnızca çevrimdışı değerlendirmedir.** Veri: `datasets/stage9_ag_duzeyi_v3.csv` (441 gözlem, 23 deney).

- **Modeller:** Dummy (referans), Logistic Regression, Random Forest, Extra Trees (`class_weight="balanced"`; yeniden örnekleme/SMOTE yok).
- **Özellik setleri:** `base` (8 ham ağ özelliği) ve `temporal` (+10 özellik; yalnızca önceki pencerelere bakan fark, hareketli ortalama/std, trafik düşüş oranı). `experiment_id`, `window_start_utc`, `label` ve sabit `port_count`/`switch_count` girdi değildir.
- **Doğrulama:** deney bazlı (grup = `experiment_id`) 3 katlı StratifiedGroupKFold; seed 42'de bir katmanın test kümesinde CONGESTION olmadığı için geçerli ilk tohum (6) kullanıldı; ek olarak Leave-One-Group-Out (LOGO). Ön işleme yalnızca eğitimde öğrenilir. Sızıntı ve nedensellik testleri `ml/tests/` (8 test).

| Özellikler / Model | Balanced Acc (3 katlı ort ± std) | Macro F1 | FAILURE recall | LOGO Bal. Acc |
|:--|--:|--:|--:|--:|
| base / Dummy | 0,250 | 0,195 | 0,000 | 0,250 |
| base / LogisticRegression | 0,628 ± 0,093 | 0,608 | 0,111 | 0,558 |
| base / RandomForest | 0,602 ± 0,024 | 0,557 | 0,825 | 0,537 |
| base / ExtraTrees | 0,675 ± 0,034 | 0,628 | 0,778 | 0,557 |
| temporal / LogisticRegression | 0,558 ± 0,072 | 0,486 | 0,399 | 0,531 |
| temporal / **RandomForest** | **0,730 ± 0,016** | **0,697** | 0,759 | **0,634** |
| temporal / ExtraTrees | 0,722 ± 0,116 | 0,687 | 0,900 | 0,584 |

**Bulgular ve sınırlılıklar**
- **LOAD ↔ CONGESTION en sık karışan sınıflardır** (temporal RF: 53 LOAD'ın 30'u CONGESTION, 72 CONGESTION'ın 21'i LOAD tahmin edildi); yalnızca Mbps tabanlı özellikler ikisini ayırmaz.
- **FAILURE recall'una güvenilmemelidir:** port durumu özellikleri 36 FAILURE satırının yalnızca 5'inde (tek deney) sıfırdan farklıdır; port durumu çıkarıldığında recall düşmemektedir, yani model arıza yerine çok küçük arka plan trafik düzeyi farkını kullanıyor olabilir. Aktif yolda olmayan arızalarda (`t2`, `t3`) doğru oran 0,40 ve 0,17'dir (`ml/reports/failure_analysis.md`).
- NORMAL çoğunluk sınıfıdır; Dummy'nin Accuracy'si 0,635 iken Balanced Accuracy'si 0,25'tir.
- Sekiz model/özellik kombinasyonu aynı katmanlarda karşılaştırıldığından "en iyi" seçimi iyimserdir; sınıf başına 5–6 deney vardır. **Sonuçlar üretim kullanımı için yeterli değildir.**

### 19.9 Aşama 10.4: özellik envanteri ve genişletilmiş özelliklerle yeniden değerlendirme (1 Aralık 2026)

Ayrıntılar: [`ml/reports/feature_availability.md`](ml/reports/feature_availability.md), [`ml/reports/ext/rapor.md`](ml/reports/ext/rapor.md). Yeni özellikler ayrı dosyadadır (`ml/data/stage9_v3_ext_features.csv`); `datasets/stage9_ag_duzeyi_v3.csv` değiştirilmemiştir. Yeni deney yapılmamış, Controller/ajanlar değiştirilmemiştir.

**Özellik kullanılabilirliği (23 deney)**
- **Kullanılabilir (23/23):** port paket hızları (`sum/max_pps`, `rx/tx_pps`) ve türevi ortalama paket boyutu; geçmişe bakan trafik/paket hızı değişimi.
- **Bilgi taşımıyor:** trafik taşıyan portlarda `rx/tx_dropped` ve `rx/tx_errors` farkları 23 deneyin hepsinde 0 (CONGESTION kayıpları host tarafındaki `tc` kuyruğunda oluşur, OVS sayaçlarına yansımaz). Sayaç sıfırlanması görülmedi.
- **Güvenilmez:** boşta (paketsiz) portlardaki `tx_dropped` artışı 12/23 deneyde var ama NORMAL'de ve `v3_load_t1`'de yok, 1 Aralık'ta yük sonrası başlıyor: oturum/zaman artefaktı. Modele alınmadı; yalnızca "karıştırıcı" tanı setinde gösterildi.
- **Eksik:** zaman damgalı e2e RTT/kayıp 7/23 deneyde (CONGESTION ve FAILURE yok); Controller olay günlükleri 9/23 deneyde ve zaman damgasız; `latency_ms`/`e2e_loss_percent` sütunları 0/23. Bunlar pencere özelliği yapılmadı, eksik deneyler için olay üretilmedi; `LINK_FAILURE` gibi etiketi doğrudan veren olaylar kontrolsüz eklenmedi.

**Sonuçlar** (aynı grup fold'ları; 5 model tohumu ortalaması ± std; LOGO = 23 deney)

| Özellik seti / Model | Bal. Acc (3 katlı) | Macro F1 | FAILURE recall | LOGO Bal. Acc | LOGO Macro F1 | LOAD→CONG / CONG→LOAD |
|:--|--:|--:|--:|--:|--:|--:|
| temporal (eski) / RF | 0,717 ± 0,010 | 0,673 | 0,759 | 0,628 | 0,623 | 31 / 20 |
| temporal (eski) / ET | 0,713 ± 0,006 | 0,677 | 0,900 | 0,597 | 0,601 | 31 / 34 |
| ext / RF | 0,865 ± 0,010 | 0,827 | 0,867 | 0,867 | 0,870 | 0 / 18 |
| ext / ET | 0,837 ± 0,003 | 0,795 | 0,929 | 0,796 | 0,796 | 11 / 18 |
| **ext_temporal / RF** | **0,885 ± 0,004** | **0,860** | 0,767 | 0,817 | 0,821 | 1 / 9 |
| ext_temporal / ET | 0,795 ± 0,011 | 0,766 | 0,922 | 0,764 | 0,767 | 14 / 27 |

(Önceki bölümde tek tohumla 0,730 bildirilen temporal RF, 5 tohumda 0,717'dir.)

- **Yeni özellikli model eskisinden belirgin biçimde iyidir** (Balanced Accuracy +0,17, LOGO +0,19) ve LOAD/CONGESTION karışması büyük ölçüde azaldı. Kazanç ağırlıklı olarak **ortalama paket boyutundan** gelir (CONGESTION ≈ 700–970 B, `nc` LOAD ≈ 1140–1310 B). Bu gerçek bir ağ etkisi olabilir (tc düşmeleri, yeniden iletim, ACK oranı), ancak LOAD ve CONGESTION deneylerinin **farklı trafik üreticileriyle** yapılmış olması da aynı farkı doğurabilir; mevcut veriyle ayrıştırılamaz, ayrı bir doğrulama deneyi gerektirir. `stage9_load_t2` (VPCS, 964 B) bu örüntüye uymaz.
- **İki aday var:** `ext_temporal/RF` (en iyi 3 katlı sonuç, NORMAL'i LOAD sanma hatası az) ve `ext/RF` (en iyi LOGO ve FAILURE recall'u, ancak 62 NORMAL gözlemini LOAD sanıyor). Kesin üstünlük iddia edilmez.
- **FAILURE hâlâ çözülmedi:** recall 0,77 (ext_temporal/RF), ancak aktif yolda olmayan arızalarda (`v3_fail_t2`, `t3`) doğru oran 0,40 ve 0,23; bu arızalarda trafik değişmediği için beklenen bir sınırdır. Karıştırıcı sayaçlı tanı seti FAILURE recall'unu ≈1,0'a çıkarıyor; bu başarı değil, oturum artefaktının belirtisidir.
- `v3_cong_manual_20261201_t3` (3 Mbps sınır) hâlâ doğru sınıflanmıyor (0,10).

### 19.10 Aşama 10.5: AI Anomaly Detection Agent — ilk sürüm (1 Aralık 2026)

- **Kapsam:** `agents/anomaly_agent.py` + `ml/realtime_features.py`. Yalnızca gözlem/tahmin; Routing/Recovery'ye olay göndermez, akış değiştirmez. Controller'a **bağlı değildir** (bkz. Aşama 10.6).
- **Model:** `ext_temporal` + RandomForest (441 gözlem, tohum 42), UNKNOWN eşiği 0,7 (LOGO OOF olasılıklarıyla seçildi: [`ml/reports/anomaly_agent/threshold_study.md`](ml/reports/anomaly_agent/threshold_study.md)). Model dosyası depoda yoktur; `ml/train_final.py` ile birebir yeniden üretilir ([`ml/models/MANIFEST.md`](ml/models/MANIFEST.md)).
- **FAILURE:** model tek başına arıza ilan etmez; Failure Agent onayı varsa `FAILURE_CONFIRMED`, yoksa `FAILURE_SUSPECTED_UNCONFIRMED`.
- **Dikkat:** 0,7 eşiğinde (LOGO OOF) FAILURE recall'u 0,53'tür ve FAILURE gözlemlerinin %31'i UNKNOWN olur; model arıza tespiti için kural tabanlı Failure Agent'ın yerine geçemez.
- **Sınırlar:** aktif yol dışındaki arızalar ve farklı trafik üreticileri için genelleme kanıtlanmamıştır; paket boyutu özelliği LOAD/CONGESTION üreticilerinden etkilenmiş olabilir (§19.9).

### 19.11 Aşama 10.6: AI Agent'ın SHADOW entegrasyonu — ayrı süreç mimarisi (1 Aralık 2026, çevrimdışı test; canlı test için §19.12)

**Sorun:** Controller sistem `python3`'ünde çalışır (numpy 1.21.5, sklearn/pandas yok; sistem networkx'i numpy 2'yle çalışmaz). Model ise `ml/.venv`'dedir (numpy 2.2.6, sklearn 1.7.2). İkisi aynı süreçte birleştirilemez.

**Çözüm:** AI Agent ayrı süreçte çalışır; Controller ortamına hiçbir paket eklenmedi.

```
Controller (sistem python3) --UNIX datagram, tek yön--> ai_service/run_ai_agent.py (ml/.venv) -> AnomalyDetectionAgent
  EventBus -> AIEventForwarder (utils/ai_bridge.py)             -> logs/ai_predictions.jsonl
```

- **İletilen (yalnızca gözlem):** `PORT_METRICS`, `LINK_FAILURE`, `LINK_UP`, `PORT_HEALTH_CHANGED`, `TIMER_TICK`, `TOPO_SWITCH_REMOVED`. Komut olayları (`RECOVERY_REQUEST` vb.) iletilmez; alıcı beyaz liste dışını reddeder. Geri kanal yoktur: Controller soketi okumaz.
- **Dayanıklılık:** gönderim engellemez; AI süreci kapalı/çökmüş/doluysa olaylar sayaçla atılır, Controller etkilenmez. Soket dosyası 0600; bayat dosya yeniden başlatmada devralınır, canlı olan reddedilir.
- **Kaynak:** AI süreci boşta ~148 MB RSS, boşta CPU ihmal edilebilir (testte 4 sn'de <0,2 sn); `nice -n 10` ile başlar. Ajan aynı kodu kullandığından köprülü ve doğrudan tahminler birebir aynıdır (testle doğrulandı).
- **Başlatma:** Controller: `SDN_AI_AGENT=shadow osken-manager --observe-links controller/sdn_controller.py` (ayarsız = köprü yok). AI: `./start_ai_agent.sh` (ayrı terminal). `SDN_AI_SOCKET`, `SDN_AI_MODEL`, `SDN_AI_LOG` ortam değişkenleri/argümanları ile değiştirilebilir. Önce hangisinin başladığı önemli değildir.
- **Controller değişikliği:** yalnızca `controller/sdn_controller.py` (korumalı import + `AIEventForwarder.from_env`). Gerçek ağda §19.12'de denenmiştir.

### 19.12 Aşama 10.7–10.8: canlı GNS3 SHADOW testi ve rapor (1 Aralık 2026)

AI ajanı ayrı süreçte SHADOW modunda gerçek ağa bağlandı (19:34–19:50 UTC); NORMAL, LOAD, FAILURE (OVS arası Suspend/Resume), CONGESTION (`tc` TBF 1 Mbit) denendi. Tüm sayılar `logs/` kayıtlarından yeniden hesaplanmıştır; ayrıntı ve kanıt eşleştirmesi: [`deneyler/ASAMA_10_CANLI_AI_TEST_RAPORU.md`](deneyler/ASAMA_10_CANLI_AI_TEST_RAPORU.md), kanıt özetleri `deneyler/sonuclar/asama10_canli_test/`.

| Durum | Ağ tarafı (doğrulanan) | Ajan (analiz aralığındaki pencereler) |
|:--|:--|:--|
| NORMAL | 30/30 ping, 10,418 ms **rapor edildi, kayıt dosyası yok → doğrulanamadı** | 26 NORMAL, 3 UNKNOWN (29) |
| LOAD | Mbps ölçülmedi, kayıt yok | 13 LOAD (güven ort. 0,94, maks 0,997) |
| FAILURE | 100/88 ping (%12 kayıp), Controller `LINK_FAILURE` + `PATH_ACTIVE` + `FAILBACK_COMPLETE` | 18 NORMAL, 2 FAILURE_CONFIRMED, 4 SUSPECTED, 2 UNKNOWN (26); ham model FAILURE 5 |
| CONGESTION | 90/88 ping (%2,2), RTT ort 81,842 / maks 168,882 ms, `tc` 109 düşme | 10 CONGESTION, 1 NORMAL, 1 UNKNOWN (12); yük içinde 11 CONGESTION |

**Dürüstlük notları:** (1) Pencere sayıları model doğruluğu değildir. (2) Kurtarmanın kaybı azalttığı gösterilemez (12 paket kaybolmuştur). (3) fq_codel geri yüklemesinin komut çıktısı kayıtlı değildir. (4) CONGESTION kurulumu sırasında Controller günlüğünde 4 bağlantının tamamı için eşzamanlı LINK_FAILURE/NO_ALTERNATIVE_PATH görüldü (kök neden bilinmiyor, günlük zaman damgasız) ve 19:46:05–19:46:15Z için AI kaydı yoktur. (5) Ajan hiçbir kararı etkilemedi (`advisory_only`).

**Aşama 10 durumu:** 10.1–10.3 ✔, 10.4 ✔, 10.5 ✔, 10.6 ✔ (GitHub), 10.7 ✔ (yapıldı, kanıt eksikleriyle), 10.8 ✔ (rapor/README). Offline testler: kök+deneyler 195, ML 45 geçti.

### 19.13 Aşama 10 v4 BATCH3 aday veri seti (7 Aralık 2026, yalnızca çevrimdışı)

> Önceki bölümler değiştirilmemiştir. Bu çalışmada yeni deney yapılmadı, model eğitilmedi, SMOTE/yeniden örnekleme uygulanmadı, GNS3/Controller/Docker'a dokunulmadı. **Veri seti FINAL değildir; mevcut sürüm bir ADAY veri setidir.**

- **Boyut:** `datasets/stage10_ag_duzeyi_v4_batch3_aday.csv` **565 gözlem** (batch2'deki 550 + 15 yeni FAILURE; ilk 550 satır bayt bayt aynı). 54 sütunlu özellikli sürüm: `datasets/stage10_ag_duzeyi_v4_batch3_ozellikli_aday.csv` (13 temel + 41 özellik). 40 deney kimliği.
- **Sınıf dağılımı (hâlâ dengesiz):** NORMAL 280 (%49,6), LOAD 88 (%15,6), CONGESTION 110 (%19,5), FAILURE 87 (%15,4). En büyük/en küçük sınıf oranı 3,22 (batch2'de 3,89). Dengeleme uygulanmamıştır.
- **Yeni gözlemler:** `v4_div_fail_ovs2_ovs4_t1` 9, `v4_div_fail_ovs3_ovs4_t1` 6 FAILURE penceresi; her biri ayrı bağımsız grup (FAILURE grubu 12 → 14). İkinci deneyde 11:34:15–11:34:20 penceresi (LLDP keşfi ~11:34:18'de bozuldu) karantina/UNKNOWN, sonraki şüpheli pencereler dışarıda; UNKNOWN pencereler NORMAL yapılmadı ve aday dosyaya alınmadı.
- **Doğrulama:** tekrar eden (deney, pencere) 0; eski veriyle zaman kesişimi yok; eski 550 satırın özellikleri yeniden üretildi (0 uyuşmazlık); gelecek-sızıntı testi 0 uyuşmazlık; yeni satırlarda NaN yok (doldurma yapılmadı).
- **Bilinen sınırlılık — iki FAILURE deneyinde farklı etiketleme başlangıç kuralı:**
  - `v4_div_fail_ovs2_ovs4_t1`: başlangıç Controller `LINK_FAILURE` zamanı (11:29:27.668). Fiziksel kopuş (~11:29:18) yaklaşık 9 sn daha erkendi; aynı kural uygulansaydı 2 pencere daha çıkardı, kullanıcı kararıyla 9 pencerede kalındı.
  - `v4_div_fail_ovs3_ovs4_t1`: Controller `LINK_FAILURE` LLDP zaman aşımıyla 11 sn geç (11:33:53) yazıldığından başlangıç operatör down (11:33:42) + 3 sn pay = 11:33:45 alındı; arızalı bağlantının iki ucunda `rx_packets` sayaçlarının donması ham port CSV'sinden doğrulandı (6 pencere; Controller zamanıyla 4 olurdu).
  - Bu, FAILURE etiketinin başlangıç tanımında deneyler arası tutarsızlıktır; eğitimde göz önüne alınmalıdır.
- **Hâlâ eksik:** 6 Aralık ve sonrası için baseline işaretli NORMAL yok (NORMAL yalnız 5 grup); FAILURE gözlemleri çoğunlukla aynı bağlantı/kısa oturum, yüksüz, ping kaybı yok; temel 13 sütunda FAILURE NORMAL'den ayrılamıyor; LOAD/CONGESTION hız profilleri çakışıyor (LOAD tek üreteç); AI Agent 41 özellikten yalnız 4'ünü üretiyor; topoloji tek. Eğitimde deney bazlı bölme şarttır.
- **Dosyalar:** üretici `ml/build_v4_batch3.py` (batch2 ve önceki yerel aday dosyalarını girdi olarak kullanır; bunlar `.gitignore` nedeniyle depoda yoktur), rapor `datasets/stage10_v4_batch3_durum_raporu.md`, doğrulama `datasets/stage10_v4_batch3_dogrulama.json`, grup haritası, UNKNOWN denetimi, kayıt ve anotasyon dosyaları. Büyük ham port CSV/log dosyaları depoya konmamıştır.

### 19.14 Aşama 10 v4 BATCH4 aday veri seti (7 Aralık 2026, yalnızca çevrimdışı)

> Önceki bölümler değiştirilmemiştir. Yeni deney yapılmadı, model eğitilmedi, SMOTE uygulanmadı, GNS3/Controller/Docker/AI Agent'a dokunulmadı. **Veri seti FINAL değildir; mevcut sürüm bir ADAY veri setidir ve hâlâ dengesizdir.**

- **Boyut:** `datasets/stage10_ag_duzeyi_v4_batch4_aday.csv` **579 gözlem** (batch3'teki 565 + 14; ilk 565 satır bayt bayt aynı). Özellikli sürüm (13 temel + 41 özellik = 54 sütun): `datasets/stage10_ag_duzeyi_v4_batch4_ozellikli_aday.csv`. 42 deney kimliği.
- **Sınıf dağılımı (dengesiz):** NORMAL 280 (%48,4), LOAD 95 (%16,4), CONGESTION 117 (%20,2), FAILURE 87 (%15,0). En büyük/en küçük sınıf oranı 3,22. Dengeleme uygulanmamıştır.
- **Yeni karşılaştırmalı çift:** `v4_cmp_tcp_load_20261207T165602Z` (LOAD, 7 gözlem; 75/75 ping, 1,513 Mbps) ve `v4_cmp_tcp_congestion_20261207T165943Z` (CONGESTION, 7 gözlem; 75/75 ping, TBF 1 Mbit, 100 paket düşmesi, 0,985 Mbps, RTT 29× artış). Grup haritasında aynı çift-duyarlı grupta (`v4_cmp_tcp_20261207T1656`); eğitim/test ayrımında aynı tarafta olmalı. 31 UNKNOWN pencere aday dosyaya alınmadı.
- **Controller incelemesi:** CONGESTION deneyinde 17:00:13.164'te tek bağlantıda (`8f46:17 ↔ 3841:4`) ≈ 0,93 sn süren `LINK_DOWN`/`LINK_FAILURE` olayı görüldü (kurtarma `insufficient_forwarding_context` ile atlandı). Gerçek kesinti mi LLDP keşif hatası mı **bilinmiyor**: LLDP yaşı sınıra yakındı (≈10,6 sn, olasılıkla uyumlu), portlar kesintisiz `link_up=1`, ancak port kaydı 17:00:18'de başladığından olay anı sayaçlarla doğrulanamıyor. Olay ilk etiketli pencereden 51 sn önce; özellikler yalnız 17:00:35 sonrası veriyle yeniden hesaplandığında 7 gözlemin 41 özelliğinde 0 fark → **özellikler etkilenmedi**.
- **Bilinen sınırlılıklar:** (1) iki deneyin aynı trafik komutunu kullandığı **kanıtlanamadı**: komut, hedef hız ve `params` kayıtlı değil (`traffic.txt` yalnız `Terminated`); yalnız dolaylı destek (aynı commit/host, aynı aktif portlar). (2) Uygulanan hız bilinmiyor; gerçekleşen TCP hızı LOAD 1,513, CONGESTION 0,985 Mbps. (3) `ping_end`, `tcp_bytes`, `receiver_error`, `tc_apply_*` işaretleri yok. (4) Batch3'ten gelen FAILURE başlangıç kuralı farkı geçerli. Gelecek deneyler için metadata önerisi `datasets/stage10_v4_batch4_durum_raporu.md` §5'tedir.
- **Hâlâ eksik:** baseline işaretli yeni NORMAL yok (5 grup); FAILURE çeşitliliği düşük; LOAD/CONGESTION hız çakışması (LOAD tek üreteç); Agent 41 özellikten yalnız 4'ünü üretiyor; topoloji tek. Eğitimde deney bazlı ve çift-duyarlı bölme şarttır.
- **Dosyalar:** `ml/build_v4_batch4.py` (ve içe aldığı `build_v4_candidate.py`, `build_v4_features.py`, `build_v4_batch2.py`), rapor `datasets/stage10_v4_batch4_durum_raporu.md`, doğrulama/grup/UNKNOWN/kayıt dosyaları. Üreticinin girdileri (batch3 dahil ham port CSV'ler) depoda yoktur. Büyük ham dosyalar ve loglar yüklenmemiştir.

### 19.15 Aşama 10 — kayıt altyapısı şeması 2 ve ileri model karşılaştırması (7 Aralık 2026)
- **Kayıt altyapısı** (`utils/experiment_record.py`, şema 2): trafik komutu/hedef hız/gerçek hız/bayt, tc sınırı ve zamanları, topoloji, birleşik `record.json`, kimlik karışması koruması ve LOAD–CONG `compare`. Kılavuz: `deneyler/KAYIT_ALTYAPISI_KILAVUZU.md`. OVS↔DPID eşleşmesi **çözülmedi**, gerçek ağda doğrulanmadı: `deneyler/OVS_DPID_ESLESTIRME_NOTU.md`. v5 deney planı (yalnız plan): `datasets/stage10_v5_deney_plani.md`.
- **Modeller** (v4 batch4 aday veri seti, 579 gözlem, 37 bağımsız grup; grup bazlı CV, iç içe HPO): CatBoost BA 0,957 / LOGO 0,959; XGBoost 0,952 / 0,950; Random Forest (aynı protokolde yeniden) 0,955 / 0,955. **Üçü istatistiksel olarak ayırt edilemez** (kat std ≈0,07). Yalnız 8 temel özellikle BA ≈0,71. Dosyalar: `ml/models/catboost_v4.cbm`, `xgboost_v4.json` (+ `.meta.json`), rapor `ml/ASAMA10_GELISMIS_MODEL_KARSILASTIRMASI.md`, grafikler `ml/results/v4_presentation/`.
- **Dürüst sınırlılıklar:** LOAD–CONG ayrımı büyük ölçüde paket boyutundan geliyor (tek üretici; genellenebilirlik kanıtsız); yük altında FAILURE tek deney (kaçırıldı); NORMAL 5 grup; **TCN eğitilmedi** (dizi çok kısa/az), **GAT+TCN iddiası yok** (tek sabit topoloji, per-link zaman serisi yok). Modeller canlı AI Agent'a **bağlı değil** (agent 41 özelliği üretmiyor; SHADOW korunur). Veri seti FINAL değil.

### 19.16 Aşama 11 hazırlığı: paket boyutu bağımlılığı, FAILURE analizi, CatBoost SHADOW hazırlığı (7 Aralık 2026)
- **Paket boyutu:** çıkarılınca CatBoost BA 0,957→0,872, XGBoost 0,952→0,864 (aynı gruplar, iç içe HPO); LOAD/CONG recall ≈0,80, LOAD↔CONG karışması %0→%17–19. Yalnız paket boyutuyla LOAD 0,98 / CONG 0,95 / FAILURE 0,60. **CatBoost'un gerçek tıkanıklığı ayırt ettiği kanıtlanmadı** (tek üretici; paket boyutu üretici/oturum farkı olabilir).
- **FAILURE:** kaçırılan 7 pencere tek "yük altında FAILURE" deneyi; bağlantı telemetrisi özellikleri bu pencerelerde LOAD aralığı dışında, ama 4 sınıflı model trafik özellikleriyle LOAD sanıyor. İkili FAILURE dedektörü (post-hoc, LOGO, eşik 0,5) 7/7 yakalıyor; tek deneye dayanır, yeni yük altı arıza deneyleriyle doğrulanmalı.
- **Canlı hazırlık:** `ml/live_v4_features.py` (579/579 pencere, 49 özellik, 0 uyuşmazlık), `agents/anomaly_agent_v4.py` (isteğe bağlı SHADOW, `ai_service/run_ai_agent.py --model-kind catboost_v4`; varsayılan `rf` değişmedi). Şema uyuşmazlığı → devre dışı; eksik geçmiş → UNKNOWN/unavailable. UNKNOWN eşiği 0,9 (`catboost_v4.shadow.json`). Gerçek ağda ve gerçek köprüde doğrulanmadı.
- Rapor: `ml/ASAMA10_GELISMIS_MODEL_KARSILASTIRMASI.md` §13; grafikler 08–10: `ml/results/v4_presentation/`.

### 19.17 Aşama 10: CatBoost v4 SHADOW gerçek GNS3 canlı testi (7 Aralık 2026, gece)
- Oturum `v4live_20261207T200520Z`, sınıf başına 1 deney (NORMAL/LOAD/CONGESTION/FAILURE); yalnız çevrimdışı analiz, yeni deney/eğitim/veri değişikliği yok.
- **Etiketli 47 pencerede 35 doğru, 0 yanlış sınıf, 12 UNKNOWN** (11 unavailable + 1 düşük güven): katı doğruluk %74,5, cevap verildiğinde 35/35. LOAD 10/10, CONGESTION 10/10, FAILURE 4/4, NORMAL 11/23.
- FAILURE: ilk kayıp pingten ≈7 sn sonra FAILURE (Controller `LINK_DOWN`'dan ≈4,5 sn önce), arıza öncesi FAILURE yok; `PATH_ACTIVE` ve `FAILBACK_COMPLETE` gerçekleşti; 150 pingin 12'si (ardışık) kayıp, PATH_ACTIVE sonrası kayıp 0; kararlı NORMAL ≈20 sn sonra. Recovery'nin kaybı azalttığı karşı deneyle **ölçülmedi**.
- UNKNOWN nedeni: oturumda 3 yerde 5 sn'lik pencere hiç üretilmedi (neden §19.18'de bulundu: VM/ana makine duraksaması) → 30 sn geçmiş boşluğu. NORMAL/LOAD deneylerinde planlanmamış `LINK_DOWN` (28 ms; 4 bağlantı 0,87 sn).
- Sınırlar: tek deney/sınıf, yük altında FAILURE sınanmadı, paket boyutu bağımlılığı çözülmedi, LOAD işaretleri sonradan girildi.
- Rapor: `ml/ASAMA10_CATBOOST_CANLI_TEST_SONUCLARI.md`; analiz `ml/live_v4_analysis.py`; grafikler `ml/results/v4_presentation/live_tests/`.

### 19.18 Aşama 10: canlı UNKNOWN / eksik pencere analizi ve düzeltme (7 Aralık 2026, gece)
- **Neden:** 3 eksik 5 sn'lik kova (20:07:45, 20:08:45, 20:15:05) = VM/ana makine ≈9 sn donması (journald `Long readout interval 9,28 sn` + rtkit `canary starving` aynı saniyelerde; AI günlüğünde 3 pencere 14 sn geç kapandı). Her donma = 1 kayıp kova + 6 pencere geçmiş eksik (eğitimdeki `HIST=6`, yapısal). 12 UNKNOWN'un 11'i bundan, 1'i düşük güvenden (0,792). Aynı donmalar spurious `LINK_DOWN`'ları da açıklıyor.
- **Kod (SHADOW güvenli; eşik/model/özellik değeri değişmedi):** `ml/live_v4_features.py` (eksik kova `olcum_yok` satırı, `veri_boslugu` nedeni), `agents/anomaly_agent_v4.py` (`emission_delay_s`, `GECIKMELI_PENCERE` uyarısı), `ml/live_shadow_report.py` (PATH_ACTIVE/FAILBACK olayları). Test: ml 86, kök 228 geçti.
- **Değişmeyen:** donmanın kendisi ve ardındaki ≈30 sn UNKNOWN düzeltilemez. Canlı doğrulama (yeni alanlar) henüz yapılmadı.
- Ayrıntı: `ml/ASAMA10_UNKNOWN_EKSIK_PENCERE_ANALIZI.md`.

## 20. Bilinen sorunlar ve sınırlamalar

- **LLDP topoloji kararsızlığı.** Controller günlüğünde ve üç state kopyasında (`baglanti_kopmasi_t2`, `failback_t1`, `otomatik_kurtarma_t1`) topolojinin `edge_count=4`'ten 0'a düştüğü görülmüştür. `edge_count=0` iken Routing Agent yol bulamaz (`NO_ALTERNATIVE_PATH`). Controller yeniden başlatıldığında topoloji yeniden keşfedilebilmiştir. İncelenen sonraki olayların bir bölümünde neden, süreç/VM duraksaması ile OS-Ken'in 10 sn LLDP zaman aşımıdır; buna karşı `utils/link_stall_guard.py` eklendi. LLDP akışının Controller çalışırken tümüyle kesildiği olayların (ör. `v5_fail_load_t1`) tetikleyicisi bilinmiyor ve koruma bunları kapsamaz.
- **Normal ağda paket kaybı.** Arıza olmadan %2, %2 ve %64 kayıp ölçülmüştür; nedeni state kopyası olmadığından doğrulanamamıştır.
- **GNS3 `Operation timeout` hatası** geliştirici tarafından zaman zaman gözlemlenmiştir; depodaki kayıtlarda bulunmadığından doğrulanamamıştır.
- **Yüksek gecikme sıçramaları.** Ping RTT'lerinde 100 ms üzeri değerler (12 deneyin 10'unda) görülür; kaynağı belirlenmemiştir.
- **Kurtarma oturumu erken geçersiz kılınabilir.** Kurtarma yolunda başka bir link düşerse oturum `SESSION_INVALIDATED` olur ve akışlar silinir.
- **Kurtarma faydası kanıtlanmadı.** Recovery Agent'ın kullanıcıya sağladığı kayıp azalması, OVS akış tablosu ve zaman damgalı paket verisi olmadığından bu veriyle gösterilemez.
- **Tepki süresi ≠ uçtan uca kesinti.** Dashboard ve state kayıtlarındaki milisaniye değerleri Controller iç sürelerini gösterir.
- **Koşullu kurtarma.** Alternatif yol veya bilinen host trafiği yoksa recovery uygulanmaz.
- **Deney sınırları.** n = 3, tek arıza noktası, tek ICMP akışı, elle uygulanan Suspend/Resume, zaman damgasız ping kaydı, pcap yok.
- **Laboratuvar ortamı.** GNS3/Docker/VirtualBox sonuçları üretim ortamı için garanti değildir.
- **Veri seti dengesizliği ve FAILURE ayrılabilirliği (Aşama 9 v3).** Güncel veri setinde NORMAL %63,5, FAILURE %8,2'dir; FAILURE satırlarının çoğunda port durumu özellikleri 0'dır (bkz. §19.7). Sonraki v4 aday veri setinin (579 gözlem, 37 grup) grup bazlı sonuçları `ml/ASAMA10_GELISMIS_MODEL_KARSILASTIRMASI.md` dosyasındadır.
- **Yapay zekâ bileşeni yalnızca SHADOW (gözlemci) modundadır** ve kontrol kararı vermez; canlı doğrulama dört senaryoda tek denemedir (RF §19.12, CatBoost §19.17). Bu sayılar model doğruluğu değildir; çevrimdışı skorlar için §19.8–19.9'daki sızıntı/genelleme uyarıları geçerlidir.
- **Canlı testte kök nedeni bilinmeyen 4-bağlantılı sahte LINK_FAILURE** (CONGESTION kurulumu sırasında, tahmini) ve AI tahmin akışında ~15 sn boşluk gözlendi (§19.12).

- **Kampüs entegrasyonunun sınırları.** Failover tek deneyle doğrulandı. Kampüsü omurgaya bağlayan iki kablonun yedeği yoktur. AI modeli kampüs trafiğiyle eğitilmedi; arıza yokken kampüs ping'inde 7 pencerenin 7'sinde `UNKNOWN` verdi.

## 21. Gelecek geliştirmeler

- Pcap ile zaman damgalı ölçüm ve uçtan uca kesinti süresinin doğrudan ölçülmesi.
- Deney sırasında OVS akış tablosu ve state kaydı alınması; Suspend/Resume anının kaydedilmesi.
- LLDP akışının duraksama olmadan kesildiği olayların kök neden analizi.
- Daha fazla tekrar (en az 10), kontrollü başlangıç durumu ve istatistiksel karşılaştırma; Recovery Agent'sız taban çizgisiyle kıyas.
- Anahtar arızası, farklı bağlantılar ve TCP/UDP yükü senaryoları.
- Aşama 9'u tamamlama: `latency_ms` / `e2e_loss_percent` alanlarının zaman damgalı ping/iperf kaydından doldurulması, sınıf başına bağımsız tekrar deneyleri, daha yüksek yük içeren LOAD deneyi.

- Yük altında arıza ve Controller yeniden başlatmanın canlı testi; kampüs trafiğiyle model eğitimi; yedekli kampüs bağlantıları.
- Gelişmiş güvenlik ve politika senaryoları (Aşama 11).

Teknik geliştirme 27 Aralık 2026'da kapatılmıştır; bu maddeler proje kapsamı dışındadır.

## 22. Lisans ve proje bilgileri

- **Lisans:** MIT, bkz. [`LICENSE`](LICENSE).
- **Depo:** <https://github.com/betulaltunyuva/smart-sdn-gns3>
- **Proje türü:** Bitirme projesi, GNS3 laboratuvar uygulaması.
- **Haftalık gelişme kayıtları:** [`HAFTALIK_GELISME.md`](HAFTALIK_GELISME.md)
- **Güncel doküman tarihi:** 27 Aralık 2026 (teslim öncesi denetim: [`FINAL_PROJECT_AUDIT.md`](FINAL_PROJECT_AUDIT.md))
