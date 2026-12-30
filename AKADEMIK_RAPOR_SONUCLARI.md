# Akademik rapor için doğrulanmış sonuçlar ve sınırlılıklar

Son güncelleme: 27 Aralık 2026. Buradaki her sayı depodaki bir kayda dayanır. **"Rapora yazılmamalı"** başlığındaki ifadeler kanıtlanmamıştır.

## 1. Sistem

- GNS3 üzerinde 4 Open vSwitch (halka), OS-Ken Controller, OpenFlow 1.3, LLDP ile bağlantı keşfi.
- Dört kural tabanlı ajan (Monitoring, Failure Detection, Routing, Recovery), EventBus üzerinden haberleşir.
- CatBoost tabanlı AI Agent ayrı süreçte, **SHADOW** modundadır: ağa müdahale etmez.
- Kampüs ağı: 5 VLAN, router-on-a-stick, nftables NAT/güvenlik duvarı, WEB/DNS/DB sunucuları.

| OVS | DPID |
|---|---|
| OpenvSwitch-1 | `0000a6e4b3448f46` |
| OpenvSwitch-2 | `0000ee18eefc3841` |
| OpenvSwitch-3 | `00002ee93494ae4b` |
| OpenvSwitch-4 | `0000c2e223c3c544` |

## 2. Failover / failback (27 Aralık 2026, canlı)

3 planlı tekrar; OVS-1 ↔ OVS-2 elle Suspend/Resume, 150 ping. Ek döngü (360 ping) ortalamaya katılmadı.

| Ölçüm | Ortalama (n=3) | En düşük – en yüksek | Ek döngü |
|---|--:|--:|--:|
| Arıza algılama (sn, ±1) | 12,2 | 11,1 – 13,3 | 11,1 |
| `LINK_DOWN` → `PATH_ACTIVE` (ms, Controller içi) | 5,5 | 4,8 – 6,7 | 5,7 |
| `LINK_UP` → `FAILBACK_COMPLETE` (sn) | 12,3 | 10,3 – 13,7 | 14,6 |
| Kayıp ping (ardışık) | 12 | 12 – 12 | 11 |
| RTT medyanı (ms) | 7,2 | 6,9 – 7,5 | 9,0 |

Trafik dört döngüde de OVS-1 → OVS-3 → OVS-4 → OVS-2 yoluna geçti. Kesintinin neredeyse tamamı LLDP zaman aşımından gelen algılama süresidir.
Kaynak, tablolar ve 4 grafik: [`deneyler/son_canli_dogrulama_20261227/`](deneyler/son_canli_dogrulama_20261227/README.md)

## 3. Önceki performans deneyleri (Aşama 8, 21–22 Kasım 2026)

12 deneyin **6'sı başarılı, 6'sı başarısız**; bu sonuçlar raporda gizlenmemelidir.

| Senaryo | Kayıp % (t1 / t2 / t3) | Başarılı |
|---|---|:--:|
| Normal ağ | 2 / 2 / 64 | 0/3 |
| Bağlantı kopması | 3 / 70 / 5 | 2/3 |
| Otomatik kurtarma | 1 / 1 / 0 | 1/3 |
| Failback | 0 / 7 / 0 | 3/3 |

Kaynak: [`deneyler/ASAMA_8_SONUC_RAPORU.md`](deneyler/ASAMA_8_SONUC_RAPORU.md)

## 4. Yapay zekâ

**Veri seti:** 579 gözlem (5 sn pencere), 49 özellik, **37 bağımsız grup**. NORMAL 280, CONGESTION 117, LOAD 95, FAILURE 87.

| Model | Leave-One-Group-Out BA / F1 | Leave-One-Day-Out BA / F1 |
|---|---|---|
| CatBoost | 0,959 / 0,965 | 0,965 / 0,971 |
| XGBoost | 0,950 / 0,953 | 0,960 / 0,962 |
| Random Forest | 0,955 / 0,962 | hesaplanmadı |

CatBoost için %95 güven aralığı 0,907–0,997 (grup bootstrap). Modeller arasındaki fark anlamlı değildir.

**Canlı SHADOW sonuçları**

| Oturum | Pencere | Doğru | Yanlış | `UNKNOWN` |
|---|--:|--:|--:|--:|
| 7 Aralık, dört sınıf (sınıf başına 1 deney) | 47 | 35 | 0 | 12 |
| 27 Aralık, 4 arıza döngüsü (yalnızca kesinti aralığı) | 53 | 40 | 0 | 13 |
| 27 Aralık, kampüs arızası (yalnızca kesinti aralığı) | 10 | 9 | 0 | 1 |

**Arıza yokken kampüs trafiğinde sonuç zayıftır:** deney başlangıcındaki 7 pencerenin 7'si `UNKNOWN`. Oturum başından arızaya kadar 162 pencerede 124 `NORMAL`, 36 `UNKNOWN` ve 2 yanlış `CONGESTION` var.

Kaynaklar: [`ml/ASAMA10_GELISMIS_MODEL_KARSILASTIRMASI.md`](ml/ASAMA10_GELISMIS_MODEL_KARSILASTIRMASI.md), [`ml/ASAMA10_CATBOOST_CANLI_TEST_SONUCLARI.md`](ml/ASAMA10_CATBOOST_CANLI_TEST_SONUCLARI.md)

## 5. Kampüs – SDN entegrasyonu

Kampüsün iki dağıtım anahtarı artık SDN omurgası üzerinden haberleşir (DIST-SW1 ↔ OVS-1, DIST-SW2 ↔ OVS-2). Aralarında başka bağlantı yoktur.

**Erişim:** Web, DB ve DNS çalıştı; GUEST'in DNS izni ve iç ağ engeli güvenlik duvarı sayaçlarıyla görüldü. STAFF ve STUDENT'ın diğer kullanıcı VLAN'larına engeli yalnızca çevrimdışı test edildi.

**Failover / failback (tek deney, WEB-SERVER → ADMIN-PC1, 150 ping)**

| Ölçüm | Kampüs (n=1) | SDN test uçları (n=3 ort., §2) |
|---|--:|--:|
| Arıza algılama (sn, ±1) | 14,5 | 12,2 |
| `LINK_DOWN` → ilk `PATH_ACTIVE` (ms) | 50,6 | 5,5 |
| Taşınan cihaz çifti | 28 | 1 |
| `LINK_UP` → `FAILBACK_COMPLETE` (sn) | 14,2 | 12,3 |
| Kayıp ping (ardışık) | 14 / 150 (%9,33) | 12 / 150 (%8,0) |
| RTT ortalama / medyan (ms) | 14,6 / 12,2 | 13,9 / 7,2 |

Kampüs trafiği arızada OVS-1 → OVS-3 → OVS-4 → OVS-2 yolundan aktı (alternatif yol 0,8 → 4,8 paket/sn) ve failback sonrası ana yola döndü. İki sütunun uçları ve trafiği farklıdır; aradaki fark istatistiksel bir karşılaştırma değildir.

Kaynak, tablo ve grafik: [`deneyler/kampus_entegrasyon/`](deneyler/kampus_entegrasyon/README.md)

## 6. Yazılım testleri

327 sistem testi ve 89 ML testi geçti. Temiz klonda 25 ML testi, depoda tutulmayan dosyalar nedeniyle atlanır ([ayrıntı](FINAL_PROJECT_AUDIT.md)).

## 7. Sınırlılıklar

1. Tek topoloji, sanal laboratuvar, elle uygulanan arıza, düşük trafik; kontrollü arıza yalnızca OVS-1 ↔ OVS-2 bağlantısında uygulandı. Kampüs failover'ı **tek deneydir**.
2. Recovery'siz karşı deney yoktur; kurtarmanın kaybı **ne kadar azalttığı** ölçülmedi.
3. Algılama LLDP zaman aşımına bağlıdır (ölçülen 11–14,5 sn).
4. Sanal makine duraksamaları AI Agent'ta yaklaşık 30 sn'lik `UNKNOWN` dönemlerine yol açtı.
5. LOAD–CONGESTION ayrımı büyük ölçüde paket boyutuna dayanır: dört sınıf BA 0,957'den, paket boyutu çıkarılınca 0,872'ye düşer.
6. NORMAL sınıfı yalnızca 5 bağımsız gruptan gelir.
7. AI modeli kampüs trafiğiyle eğitilmedi; arızayı tanıdı, ancak arızasız kampüs trafiğini güvenle sınıflandıramadı (§4).
8. Entegrasyonda STAFF ve GUEST'in internet trafiği omurgadan geçmez; kampüsü omurgaya bağlayan iki kablonun yedeği yoktur.
9. AI Agent'taki arıza bayrağı düzeltmesi yalnızca çevrimdışı testlerle doğrulandı; arıza sürerken Controller'ı yeniden başlatma denemesi gerçekleşmedi.
10. Entegrasyon sonrası Web/DB erişimi operatör bildirimidir; konsol çıktıları saklanmadı.
11. Aşama 8'deki `normal_t3` deneyinin %64 kaybının ve 24 Aralık'ta dört bağlantının birden düşmesinin nedeni bilinmiyor.

## 8. Rapora yazılmamalı

- "Yapay zekâ ağı yönetiyor / arızayı gideriyor" (SHADOW modunda).
- "%100 doğruluk" (kapsama oranı birlikte verilmelidir).
- "CatBoost diğerlerinden üstündür."
- "Kesinti 5 ms sürüyor" (bu, Controller iç süresidir; kullanıcı 11–14 ping kaybeder).
- "Kampüs ağının tamamı arızaya dayanıklı" (iki bağlantı kablosu yedeksizdir; tek deney yapıldı).
- "Recovery paket kaybını azalttı" (karşı deney yok).
- "Kayıp %8'den %3'e indi" (yalnızca ping sayısı farklıydı).

## 9. Gelecek çalışmalar

Yük altında arıza; Controller yeniden başlatmanın canlı testi; Recovery açık/kapalı karşılaştırması; kampüs trafiğiyle model eğitimi; yedekli kampüs bağlantıları; daha hızlı arıza algılama (ör. BFD); farklı topolojiler.

## 10. Raporda kullanılacak tablo ve grafikler

| Konu | Dosya |
|---|---|
| Failover süreleri, trafik yolu, ping, AI pencereleri (4 grafik) | [`deneyler/son_canli_dogrulama_20261227/grafikler/`](deneyler/son_canli_dogrulama_20261227/grafikler/) |
| Failover sonuç tablosu | [`sonuclar.csv`](deneyler/son_canli_dogrulama_20261227/tablolar/sonuclar.csv) |
| Kampüs failover grafiği ve tablosu | [`sekil1_kampus_failover.png`](deneyler/kampus_entegrasyon/grafikler/sekil1_kampus_failover.png), [`sonuc.csv`](deneyler/kampus_entegrasyon/tablolar/sonuc.csv) |
| Aşama 8 grafikleri ve tablosu | [`deneyler/sonuclar/`](deneyler/sonuclar/) |
| Model grafikleri (10 adet) ve canlı AI testi (6 adet) | [`ml/results/v4_presentation/`](ml/results/v4_presentation/) |
| Mimari ve topoloji şemaları | [`README.md`](README.md), "Architecture" ve "Network Topology" bölümleri |
| GNS3 projesi | [`gns3/`](gns3/) |
