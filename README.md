<div align="center">

<img src="assets/banner.svg" alt="Smart SDN: kopan bağlantıyı algılar, trafiği başka yola taşır, bağlantı dönünce ana yola geri geçer" width="100%">

<br>
<br>

**GNS3 üzerinde çalışan, bağlantı arızasını kendisi algılayıp trafiği OpenFlow kurallarıyla alternatif yola taşıyan ve bağlantı düzelince ana yola dönen dört ajanlı SDN denetleyicisi.**

<br>

![Python](https://img.shields.io/badge/Python-3.10-3776AB?style=for-the-badge&logo=python&logoColor=white)
![OpenFlow](https://img.shields.io/badge/OpenFlow-1.3-2563EB?style=for-the-badge)
![Controller](https://img.shields.io/badge/Controller-OS--Ken-0D9488?style=for-the-badge)
![Open vSwitch](https://img.shields.io/badge/Open%20vSwitch-4%20anahtar-0891B2?style=for-the-badge)
![GNS3](https://img.shields.io/badge/GNS3-2.2-7C3AED?style=for-the-badge)
![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)
![CatBoost](https://img.shields.io/badge/CatBoost-SHADOW-FFCC00?style=for-the-badge)
[![Lisans](https://img.shields.io/badge/Lisans-MIT-22C55E?style=for-the-badge)](LICENSE)

**[📖 Hakkında](#-hakkında)** · **[📊 Sonuçlar](#-sonuçlar)** · **[✨ Özellikler](#-özellikler)** · **[🧠 Nasıl çalışır](#-nasıl-çalışır)** · **[🌐 Topoloji](#-ağ-topolojisi)** · **[🚀 Kurulum](#-kurulum-ve-çalıştırma)** · **[🚧 Sınırlılıklar](#-sınırlılıklar)** · **[📚 Belgeler](#-belgeler)**

</div>

<br>

<table align="center">
<tr>
<td align="center" valign="top" width="20%"><h2>4 / 4</h2>arıza döngüsü tamamlandı<br><sub>failover ve failback, 27 Aralık 2026</sub></td>
<td align="center" valign="top" width="20%"><h2>12,2 sn</h2>arıza algılama<br><sub>3 tekrar ortalaması, LLDP zaman aşımı</sub></td>
<td align="center" valign="top" width="20%"><h2>5,5 ms</h2>yeni yolun kurulması<br><sub>Controller içi süre, kesinti süresi değil</sub></td>
<td align="center" valign="top" width="20%"><h2>5 VLAN</h2>kampüs ağı<br><sub>omurgaya canlı bağlandı</sub></td>
<td align="center" valign="top" width="20%"><h2>0,959</h2>CatBoost doğruluğu<br><sub>dengeli, çevrimdışı; yalnızca gözlemci</sub></td>
</tr>
</table>

> [!NOTE]
> Bu bir bitirme projesidir ve sanal laboratuvarda (GNS3) çalışır. Ağı **kural tabanlı dört ajan** yönetir. Yapay zekâ ajanı yalnızca gözlemcidir (**SHADOW**): ağın durumunu tahmin eder, ağa müdahale etmez.

---

## 📖 Hakkında

Geleneksel ağlarda bir bağlantı koptuğunda, ağın toparlanması protokollerin yakınsama süresine veya elle müdahaleye bağlıdır. **Smart SDN** ağın kontrol mantığını merkezi bir denetleyicide toplar ve arıza yönetimini gözlemlenebilir, otomatik bir akışa dönüştürür:

`arıza tespiti` → `doğrulama` → `alternatif yol hesabı` → `OpenFlow ile yolu etkinleştirme` → `bağlantı dönünce failback`

Proje iki parçadan oluşur ve bu parçalar 27 Aralık 2026'da birleştirilmiştir:

- **SDN omurgası:** halka biçiminde bağlı dört Open vSwitch ve OS-Ken denetleyicisi.
- **Kampüs ağı:** beş VLAN, router, NAT, güvenlik duvarı ve WEB / DNS / DB sunucuları. İki dağıtım anahtarı artık SDN omurgası üzerinden haberleşir.

---

## 📊 Sonuçlar

### Failover ve failback (27 Aralık 2026, canlı)

OVS-1 ↔ OVS-2 bağlantısı GNS3'te elle kesildi ve geri açıldı. Trafik her döngüde OVS-1 → OVS-3 → OVS-4 → OVS-2 yoluna geçti, sonra ana yola döndü.

| Ölçüm | SDN test uçları (n=3 ort.) | Kampüs trafiği (n=1) |
|:--|--:|--:|
| Arıza algılama (sn, ±1) | 12,2 | 14,5 |
| `LINK_DOWN` → ilk `PATH_ACTIVE` (ms, Controller içi) | 5,5 | 50,6 |
| `LINK_UP` → `FAILBACK_COMPLETE` (sn) | 12,3 | 14,2 |
| Kayıp ping (ardışık) | 12 / 150 | 14 / 150 |
| Taşınan cihaz çifti | 1 | 28 |

<div align="center">
<img src="deneyler/kampus_entegrasyon/grafikler/sekil1_kampus_failover.png" width="760" alt="Kampüs failover deneyi: arıza sırasında ana yoldaki trafik düşerken alternatif yoldaki trafik artıyor, 14 ping yanıtsız kalıyor, AI Agent kesintide FAILURE tahmin ediyor">

<sub>Kampüs deneyi (WEB-SERVER → ADMIN-PC1): omurga trafiği, ping süreleri ve AI Agent tahminleri.</sub>
</div>

> [!IMPORTANT]
> **5,5 ms kesinti süresi değildir.** Kullanıcı 11–14 ping kaybeder, çünkü kesintinin neredeyse tamamı algılamada geçer. Recovery'nin paket kaybını ne kadar azalttığı ölçülmemiştir; Recovery'siz karşı deney yoktur.

### Aşama 8 deneyleri (21–22 Kasım 2026)

İlk ölçümlü deneylerin sonuçları karışıktır: **12 deneyin 6'sı başarılı, 6'sı başarısız.** Arıza olmayan bir denemede bile %64 kayıp görüldü ve nedeni bulunamadı.

| Senaryo | Kayıp % (t1 / t2 / t3) | Başarılı |
|:--|:--|:--:|
| Normal ağ | 2 / 2 / **64** | 0 / 3 |
| Bağlantı kopması | 3 / **70** / 5 | 2 / 3 |
| Otomatik kurtarma | 1 / 1 / 0 | 1 / 3 |
| Failback | 0 / 7 / 0 | 3 / 3 |

Ölçütler ve ayrıntılar: [Aşama 8 sonuç raporu](deneyler/ASAMA_8_SONUC_RAPORU.md).

### Yapay zekâ

Veri seti 579 gözlem, 49 özellik ve **37 bağımsız deney grubudur**. Modeller, test edilen grup eğitimde hiç kullanılmadan (Leave-One-Group-Out) değerlendirildi.

| Model | Balanced Accuracy | Macro F1 |
|:--|--:|--:|
| CatBoost | 0,959 | 0,965 |
| Random Forest | 0,955 | 0,962 |
| XGBoost | 0,950 | 0,953 |

- CatBoost için %95 güven aralığı 0,907–0,997'dir. **Modeller arasındaki fark anlamlı değildir.**
- Canlı testte (7 Aralık, sınıf başına 1 deney) 47 pencerenin 35'i doğru, 0'ı yanlış, 12'si `UNKNOWN` çıktı.
- Arızasız kampüs trafiğinde sonuç zayıftır: deneydeki 7 pencerenin 7'si `UNKNOWN`. Model bu trafikle eğitilmedi.

Bütün sayılar ve dayanakları: [AKADEMIK_RAPOR_SONUCLARI.md](AKADEMIK_RAPOR_SONUCLARI.md).

---

## ✨ Özellikler

<table>
  <tr>
    <td width="50%" valign="top">

### 🔁 Kendini onaran omurga
- Anahtarlar OpenFlow ve DPID ile, bağlantılar **LLDP** ile keşfedilir; sabit yol tanımı yoktur
- Alternatif yol, güncel **NetworkX** grafı üzerinde hesaplanır
- Kurtarma kuralları yalnızca bilinen cihaz çiftlerine özeldir
- Bağlantı **10 sn kararlı** kalınca failback yapılır
- Duraksama kaynaklı sahte kopmalara karşı LLDP koruması

</td>
    <td width="50%" valign="top">

### 🏫 Kampüs ağı
- ADMIN, STAFF, GUEST, STUDENT ve SERVER için **5 VLAN**
- ROUTER-1 üzerinde VLAN'lar arası yönlendirme
- **nftables** ile NAT ve güvenlik duvarı; GUEST, DNS dışında iç ağa erişemez
- lighttpd, dnsmasq ve MariaDB sunucuları

</td>
  </tr>
  <tr>
    <td width="50%" valign="top">

### 🤖 Gözlemci yapay zekâ
- NORMAL / LOAD / CONGESTION / FAILURE sınıflandırması
- Controller'dan **ayrı süreçte** çalışır; geri kanal yoktur
- Güven 0,9'un altındaysa tahmin uydurmaz, `UNKNOWN` der

</td>
    <td width="50%" valign="top">

### 📺 Canlı dashboard
- **Detaylı Panel:** portlar, trafik, olaylar, arıza geçmişi ve AI tahminleri
- **Sunum Modu:** ağ haritası, ajan zinciri ve zaman çizelgesi
- Salt okunurdur; Controller'a müdahale etmez

</td>
  </tr>
</table>

---

## 🧠 Nasıl çalışır

### Arızadan kurtarmaya

```mermaid
sequenceDiagram
    participant M as Monitoring
    participant F as Failure Detection
    participant R as Routing
    participant H as Recovery
    participant O as Open vSwitch
    M->>F: LINK_DOWN
    F->>R: LINK_FAILURE
    R->>H: RECOVERY_REQUEST + alternatif yol
    H->>O: OpenFlow kuralları
    Note over H,O: PATH_ACTIVE
    M->>H: LINK_UP
    Note over H: 10 sn kararlılık beklenir
    H->>O: kurtarma kurallarını sil
    Note over H,O: FAILBACK_COMPLETE
```

### Ajanlar

Ajanlar birbirini doğrudan çağırmaz; [`EventBus`](utils/event_bus.py) üzerinden olay yayınlar ve dinler.

| Ajan | Görevi |
|:--|:--|
| [**Monitoring**](agents/monitoring_agent.py) | 5 sn'de bir port istatistiklerini toplar, bağlantı olaylarını yayınlar |
| [**Failure Detection**](agents/failure_agent.py) | Portları `HEALTHY` / `DEGRADED` / `FAILED` olarak sınıflandırır, arızayı doğrular |
| [**Routing**](agents/routing_agent.py) | Arızalı bağlantıyı dışlayarak en kısa alternatif yolu hesaplar |
| [**Recovery**](agents/recovery_agent.py) | Kuralları kurar, oturumu izler, failback'i yönetir |
| [**AI Agent**](agents/anomaly_agent_v4.py) (SHADOW) | Ağ durumunu tahmin eder; diğer ajanlara olay göndermez |

### Kurtarma kuralları

- Eşleşme `in_port + eth_src + eth_dst` ile yapılır; sınırsız yönlendirme kuralı kurulmaz.
- Kurallar `cookie=0x6E` ve `priority=100` ile işaretlenir, böylece normal kurallardan ayrı silinir.
- Bir kural gönderilemezse o ana kadar kurulanlar geri alınır.
- Kurtarma yolunda da arıza olursa oturum kapatılır (`SESSION_INVALIDATED`).
- Alternatif yol yoksa `NO_ALTERNATIVE_PATH`, etkilenen trafik yoksa `SKIPPED` kaydedilir; sistem sahte başarı üretmez.

---

## 🧩 Mimari

```mermaid
flowchart TB
    subgraph CAMPUS["🏫 Kampüs ağı"]
        USERS["ADMIN · STAFF · STUDENT · GUEST"]
        ACCESS["Erişim ve dağıtım anahtarları"]
        ROUTER["ROUTER-1 · VLAN yönlendirme · NAT · güvenlik duvarı"]
        SERVICES["WEB · DNS · DB"]
        USERS --> ACCESS
        SERVICES --> ACCESS
        ROUTER --> ACCESS
    end

    OVS["🌐 SDN omurgası · 4 x Open vSwitch"]

    subgraph CONTROL["⚙️ Controller · OS-Ken"]
        TOPO["LLDP + NetworkX topolojisi"]
        BUS["EventBus"]
        AGENTS["Monitoring · Failure · Routing · Recovery"]
        TOPO --> BUS
        BUS <--> AGENTS
    end

    ACCESS <-->|"802.1Q trunk"| OVS
    OVS <-->|"OpenFlow 1.3"| CONTROL
    CONTROL -->|"runtime/state.json"| UI["📺 Streamlit dashboard"]
    CONTROL -->|"tek yönlü UNIX soketi"| AI["🤖 CatBoost AI Agent · SHADOW"]
    AI -->|"tahmin kaydı"| UI
```

---

## 🌐 Ağ topolojisi

```mermaid
flowchart LR
    A["ADMIN · STUDENT · SERVER"] --- D1["DIST-SW1"]
    D1 --- S1(("OVS-1"))
    S1 ---|"ana yol"| S2(("OVS-2"))
    S1 --- S3(("OVS-3")) --- S4(("OVS-4")) --- S2
    S2 --- D2["DIST-SW2"]
    D2 --- B["STAFF · GUEST · ROUTER-1"]
```

GNS3 projesi: [`gns3/Smart_SDN_MultiAgent_v2_Work.gns3`](gns3/Smart_SDN_MultiAgent_v2_Work.gns3) (31 düğüm, 33 bağlantı).

| VLAN | Grup | Alt ağ | Ağ geçidi |
|:--:|:--|:--|:--|
| 10 | ADMIN | `10.10.10.0/24` | `10.10.10.1` |
| 20 | STAFF | `10.10.20.0/24` | `10.10.20.1` |
| 30 | GUEST | `10.10.30.0/24` | `10.10.30.1` |
| 40 | STUDENT | `10.10.40.0/24` | `10.10.40.1` |
| 50 | SERVER | `10.10.50.0/24` | `10.10.50.1` |

| Sunucu | IP | Yazılım |
|:--|:--|:--|
| WEB-SERVER | `10.10.50.10` | [lighttpd](configs/web/) |
| DNS-SERVER | `10.10.50.53` | [dnsmasq](configs/dns/) |
| DB-SERVER | `10.10.50.20` | [MariaDB](configs/db/) |

`PC1`, `PC2` (`10.0.0.1`, `10.0.0.2`) ve `AlpineLinux-1`, `AlpineLinux-2` (`10.0.0.101`, `10.0.0.102`) yalnızca failover ölçümleri için kullanılan test uçlarıdır.

<details>
<summary><b>MariaDB bağlantısını doğrulama</b></summary>

<br>

MariaDB, kampüste gerçek bir veritabanı hizmeti sunmak için kullanılır; yönlendirme veya kurtarmada görevi yoktur. DB-SERVER konsolundan:

```bash
mariadb -h 10.10.50.20 -P 3306 -u webapp -p
```

```sql
USE smart_sdn;
SELECT * FROM network_status LIMIT 5;
```

Parola depoda tutulmaz.

</details>

<details>
<summary><b>Neden Open vSwitch?</b></summary>

<br>

Omurgada Open vSwitch kullanılır, çünkü OpenFlow'u destekler: Controller, hesaplanan alternatif yolu anahtarlara kural olarak yükleyebilir. GNS3'ün basit Ethernet anahtarı OpenFlow ile yönetilemez. OVS açık kaynaktır ve GNS3'te Docker container'ı olarak çalışır. OpenFlow destekleyen başka anahtarlarla da benzer bir sistem kurulabilir.

</details>

---

## 🧰 Teknolojiler

| Katman | Teknoloji |
|:--|:--|
| Simülasyon | GNS3, Docker, VPCS, Alpine Linux, VirtualBox (Ubuntu 22.04) |
| SDN | Open vSwitch, OpenFlow 1.3, OS-Ken, LLDP |
| Topoloji ve yönlendirme | NetworkX |
| Yapay zekâ | CatBoost, XGBoost, scikit-learn |
| Dashboard | Streamlit, Plotly, pandas |
| Kampüs servisleri | nftables, lighttpd, dnsmasq, MariaDB |
| Otomasyon ve test | Bash, Docker CLI, pytest |

---

## 📁 Proje yapısı

```text
smart-sdn-gns3/
├── controller/          # OS-Ken denetleyicisi, OpenFlow olayları
├── agents/              # Monitoring, Failure, Routing, Recovery ve AI Agent
├── topology/            # NetworkX topolojisi
├── utils/               # EventBus, durum çıktısı, AI köprüsü, LLDP koruması, veri toplama
├── ai_service/          # AI Agent'ın ayrı süreci
├── ml/                  # modeller, eğitim, değerlendirme ve grafikler
├── dashboard/           # Detaylı Panel ve Sunum Modu
├── configs/             # router, dns, web ve db yapılandırmaları
├── gns3/                # GNS3 projesi
├── datasets/            # etiketli veri setleri ve kalite raporları
├── deneyler/            # deney araçları, sonuçlar, kanıt kayıtları ve raporlar
├── tests/               # çevrimdışı sistem testleri
├── docs/                # geliştirme geçmişi
├── assets/              # README görselleri
└── start_*.sh           # Controller, dashboard ve AI Agent başlatıcıları
```

---

## 🚀 Kurulum ve çalıştırma

### Gereksinimler

- Ubuntu 22.04 tabanlı Linux (projede VirtualBox sanal makinesi kullanıldı)
- GNS3 2.2, Docker ve Open vSwitch imajı
- Python 3.10; Controller için `python3-os-ken` 2.3.1, `python3-eventlet` 0.30.2, `python3-networkx` 2.4

GNS3 imajları depoda yoktur; başka bir bilgisayarda aynı ortamın hazırlanması gerekir.

### 1. Depoyu klonla

```bash
git clone https://github.com/betulaltunyuva/smart-sdn-gns3.git
cd smart-sdn-gns3
```

### 2. Omurgayı ve Controller'ı başlat

GNS3 projesini aç, önce dört OVS'yi çalıştır, sonra:

```bash
SDN_AI_AGENT=shadow ./start_sdn.sh
```

Betik OVS container'larını bulur, OpenFlow 1.3'ü ayarlar ve Controller'ı başlatır. AI Agent kullanılmayacaksa `./start_sdn.sh` yeterlidir.

> [!IMPORTANT]
> Kampüs cihazlarını, Controller günlüğünde dört bağlantı görüldükten (`edge_count=4`) **sonra** aç. Günlük: `tail -f logs/controller.log`

### 3. AI Agent'ı başlat (isteğe bağlı)

```bash
python3 -m venv ml/.venv
ml/.venv/bin/pip install -r ml/requirements.txt
./start_ai_agent.sh
```

Depodaki CatBoost modeli kullanılır. Dashboard'dan **önce** başlatılmalıdır.

### 4. Dashboard'u aç

```bash
python3 -m venv .venv
.venv/bin/pip install -r dashboard/requirements.txt
./start_dashboard.sh
```

- Detaylı Panel: `http://127.0.0.1:8501/`
- Sunum Modu: `http://127.0.0.1:8501/?mode=sunum`

### 5. Arızayı dene

`PC1` konsolunda `ping 10.0.0.2` çalıştır. GNS3'te OVS-1 ↔ OVS-2 bağlantısına **Suspend**, bir süre sonra **Resume** uygula ve dashboard'u izle.

<details>
<summary><b>Kaydedilmiş sanal makineden dönünce OVS bağlanmıyorsa</b></summary>

<br>

OVS'lerin yönetim IP adresleri kaybolmuş olabilir. `virbr0` ağını, OVS yönetim arayüzünün IPv4 adresini ve `ovs-vsctl` çıktısındaki `is_connected` değerini kontrol et, sonra `./start_sdn.sh` betiğini yeniden çalıştır. İkinci bir Controller başlatma.

</details>

---

## 🧪 Testler

Testler çevrimdışıdır, GNS3 gerektirmez.

```bash
python3 -m pytest -q tests deneyler/tests
ml/.venv/bin/python -m pytest -q ml/tests
```

| Test grubu | Geliştirme makinesi (27 Aralık 2026) | Temiz klon |
|:--|:--|:--|
| Sistem (`tests`, `deneyler/tests`) | 327 geçti | 327 geçti |
| Yapay zekâ (`ml/tests`) | 89 geçti | 64 geçti, 25 atlandı |

Atlanan testler, depoda tutulmayan RF modeli ve ham kayıtlara ihtiyaç duyar ([ayrıntı](FINAL_PROJECT_AUDIT.md)).

---

## 🚧 Sınırlılıklar

- **Laboratuvar ortamı:** tek topoloji, sanal ağ, düşük trafik ve elle uygulanan arızalar. Sonuçlar gerçek ağ için garanti değildir.
- **Kampüs failover'ı tek deneydir.** Kampüsü omurgaya bağlayan iki kablonun yedeği yoktur; STAFF ve GUEST'in internet trafiği omurgadan geçmez.
- **Algılama yavaştır** (11–14,5 sn), çünkü LLDP zaman aşımına bağlıdır.
- **LLDP kararsızlığı:** bazı oturumlarda dört bağlantı birden düştü. Duraksama kaynaklı olanlar için koruma eklendi; LLDP'nin tümüyle kesildiği olayların nedeni bilinmiyor.
- **Veri seti küçüktür:** NORMAL sınıfı yalnızca 5 gruptan gelir, yük altında arıza tek deneydir.
- **LOAD–CONGESTION ayrımı paket boyutuna dayanır:** paket boyutu çıkarılınca başarı 0,957'den 0,872'ye düşer.

Tam liste: [AKADEMIK_RAPOR_SONUCLARI.md](AKADEMIK_RAPOR_SONUCLARI.md) ve [geliştirme geçmişi, bölüm 20](docs/GELISTIRME_GECMISI.md#20-bilinen-sorunlar-ve-sınırlamalar).

---

## 📚 Belgeler

| Belge | İçerik |
|:--|:--|
| [AKADEMIK_RAPOR_SONUCLARI.md](AKADEMIK_RAPOR_SONUCLARI.md) | Doğrulanmış bütün sonuçlar ve sınırlılıklar |
| [Failover deneyleri](deneyler/son_canli_dogrulama_20261227/README.md) | 27 Aralık canlı oturumu: tablolar, grafikler, ham kanıt |
| [Kampüs entegrasyonu](deneyler/kampus_entegrasyon/README.md) | Kampüsün omurgaya bağlanması ve canlı deney |
| [Model karşılaştırması](ml/ASAMA10_GELISMIS_MODEL_KARSILASTIRMASI.md) | CatBoost, XGBoost ve Random Forest |
| [Canlı AI testi](ml/ASAMA10_CATBOOST_CANLI_TEST_SONUCLARI.md) | CatBoost SHADOW sonuçları |
| [Veri setleri](datasets/README.md) | Alanlar, etiketleme ve sürümler |
| [Geliştirme geçmişi](docs/GELISTIRME_GECMISI.md) | Aşamaların ayrıntılı kayıtları |
| [Haftalık gelişme](HAFTALIK_GELISME.md) | Haftalık çalışma kayıtları |
| [Proje denetimi](FINAL_PROJECT_AUDIT.md) | Teslim öncesi kontroller |

---

## 🎯 Yol haritası

- [x] Kampüs ağı: VLAN, yönlendirme, NAT, güvenlik duvarı ve sunucular
- [x] OpenFlow 1.3 omurgası ve LLDP ile topoloji keşfi
- [x] Dört ajanla arıza algılama, kurtarma ve failback
- [x] Canlı dashboard ve Sunum Modu
- [x] Ölçümlü deneyler, etiketli veri seti ve model karşılaştırması
- [x] CatBoost AI Agent'ın SHADOW modunda canlı testi
- [x] Kampüs ağının SDN omurgasına bağlanması
- [ ] Recovery açık / kapalı karşılaştırması
- [ ] Yük altında arıza deneyleri ve kampüs trafiğiyle model eğitimi
- [ ] Yedekli kampüs bağlantıları ve daha hızlı algılama (ör. BFD)
- [ ] Gelişmiş güvenlik ve politika senaryoları

---

## 📄 Lisans

Bu proje [MIT Lisansı](LICENSE) ile paylaşılmaktadır.

---

## 👩‍💻 Geliştirici

<div align="center">

**Betül Altunyuva**

Yazılım Mühendisliği Öğrencisi

<a href="https://betulaltunyuva.github.io/"><img src="https://img.shields.io/badge/Portfolio-0891B2?style=for-the-badge&logo=googlechrome&logoColor=white" alt="Portfolio"></a>
<a href="https://www.linkedin.com/in/bet%C3%BCl-altunyuva-1a2230295"><img src="https://img.shields.io/badge/LinkedIn-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white" alt="LinkedIn"></a>
<a href="https://github.com/betulaltunyuva"><img src="https://img.shields.io/badge/GitHub-181717?style=for-the-badge&logo=github&logoColor=white" alt="GitHub"></a>

<br>
<br>

### 🔁 Algıla. Yönlendir. Geri dön.

</div>
