# Kampüs – SDN entegrasyonu ve canlı doğrulama (27 Aralık 2026)

Oturum: `ent_20261227T180134Z` · Saatler UTC · Kabloları ve deneyi operatör GNS3'te elle uyguladı · AI Agent: CatBoost v4, SHADOW

Tablo ve grafik `uret.py` ile yalnızca `kanit/` klasöründen üretilir. Bu kayıtlar eğitim veri setine eklenmedi.

## 1. Topoloji değişikliği

| İşlem | Bağlantı |
|---|---|
| Kaldırıldı | DIST-SW1 `e7` ↔ DIST-SW2 `e7` |
| Eklendi | DIST-SW1 `e7` ↔ OpenvSwitch-1 `eth7` (OpenFlow portu 8) |
| Eklendi | DIST-SW2 `e7` ↔ OpenvSwitch-2 `eth7` (OpenFlow portu 8) |

- DIST-SW1 tarafı: ADMIN, STUDENT ve SERVER VLAN'ları. DIST-SW2 tarafı: STAFF, GUEST ve ROUTER-1.
- İki taraf arasında başka bağlantı yoktur; aralarındaki trafik SDN omurgasından geçmek zorundadır.
- **Geri dönüş:** iki yeni bağlantıyı silin, **sonra** eski trunk'ı takın. Üçü birlikte takılı kalırsa ağda döngü oluşur.
- **Açılış sırası:** önce OVS'ler ve Controller, `baglanti 4` görülünce kampüs cihazları.

## 2. Erişim kontrolleri

| Kontrol | Sonuç | Dayanak |
|---|---|---|
| Web ve DB erişimi | Başarılı | Operatör bildirimi; konsol çıktısı saklanmadı |
| DNS | Başarılı | DNS sunucusu 4 sorgu aldı, 4 yanıt verdi |
| GUEST → DNS izni | Çalışıyor | Güvenlik duvarı izin sayacı 0 → 1 |
| GUEST → diğer iç VLAN'lar engeli | Çalışıyor | Güvenlik duvarı 6 paketi düşürdü |
| 1472 baytlık ping (ADMIN → WEB) | Kayıtlarla uyumlu | Omurganın iki ucundaki artış 3 gidiş-dönüşe karşılık geliyor; konsol çıktısı saklanmadı |
| Alpine-1 ↔ Alpine-2 | Çalışıyor | AlpineLinux-2'ye gelen 771 isteğin 771'i yanıtlandı (iki oturumun toplamı) |
| STAFF ve STUDENT'ın diğer kullanıcı VLAN'larına engeli | **Canlı denenmedi** | Yalnızca çevrimdışı test |

## 3. Failover / failback (tek deney)

WEB-SERVER (VLAN 50) → ROUTER-1 → ADMIN-PC1 (VLAN 10), 1 sn aralıklı 150 ping. OVS-1 ↔ OVS-2 bağlantısına Suspend/Resume uygulandı.

| Ölçüm | Sonuç |
|---|--:|
| Kesinti (Suspend → Resume) | 50 sn |
| Algılama (Suspend → `LINK_DOWN`, ±1) | 14,5 sn |
| `LINK_DOWN` → ilk / son `PATH_ACTIVE` | 50,6 / 54,4 ms |
| Taşınan cihaz çifti / OpenFlow kuralı | 28 / 224 |
| `LINK_UP` → `FAILBACK_COMPLETE` | 14,21 sn |
| Silinen kurtarma kuralı | 224 / 224 |
| Gönderilen / alınan ping | 150 / 136 |
| Kayıp ping (hepsi ardışık) | 14 (%9,33) |
| RTT ortalama / medyan / en yüksek | 14,6 / 12,2 / 55,9 ms |

| Trafik (paket/sn, medyan) | Arızadan önce | Arızada | Failback sonrası |
|---|--:|--:|--:|
| Ana yol (OVS-1 → OVS-2) | 4,9 | 0,4 | 4,8 |
| Alternatif yol (OVS-1 → OVS-3) | 0,8 | 4,8 | 0,8 |

![Kampüs failover](grafikler/sekil1_kampus_failover.png)

*Şekil 1. Omurga trafiği, ping yanıt süreleri ve AI Agent tahminleri.*

- Kampüs trafiği arıza sırasında OVS-1 → OVS-3 → OVS-4 → OVS-2 yolundan aktı, sonra ana yola döndü.
- Kesinti süresini algılama belirliyor: kayıp, `PATH_ACTIVE` ile birlikte bitti.
- `PATH_ACTIVE` süresi, iki uçlu önceki deneylerden (ort. 5,5 ms) uzundur. Olası neden, 1 yerine 28 cihaz çifti için kural kurulmasıdır; ayrıca sınanmadı.

## 4. AI Agent (SHADOW)

| Aralık | Pencere | `FAILURE` | `NORMAL` | `CONGESTION` | `UNKNOWN` |
|---|--:|--:|--:|--:|--:|
| Kesinti (tamamı aralıkta) | 10 | 9 | 0 | 0 | 1 |
| Deney içinde, Suspend'den önce | 7 | 0 | 0 | 0 | 7 |
| Oturum başından Suspend'e kadar (üst satır dahil) | 162 | 0 | 124 | 2 | 36 |

- Arıza doğru tanındı; kural bayrağı `True` oldu ve Resume sonrası `False`'a döndü.
- **Arıza yokken model kampüs ping'ini güvenle sınıflandıramadı:** 7 pencerenin 7'si `UNKNOWN`. Oturumda 2 yanlış `CONGESTION` var. Model kampüs trafiğiyle eğitilmedi.
- Deney sonundaki `UNKNOWN`: failback'ten 20 sn sonra 6,6 sn'lik bir Controller duraksaması ölçüm boşluğu yarattı (7 pencere "veri yok"), ardından 2 pencere düşük güvenli kaldı. Bu bir arıza değildir; son pencere `NORMAL`'dir.

## 5. Sınırlılıklar

- Tek deney, tek bağlantı, düşük trafik; istatistiksel sonuç çıkarılamaz.
- Kampüsü omurgaya bağlayan iki kablonun yedeği yoktur; bunların kopması otomatik onarılmaz.
- STAFF ve GUEST'in internet trafiği omurgadan geçmez (ROUTER-1 aynı taraftadır).
- Kampüs cihazları açılırken kablosu olmayan 45 port bir kez `PORT_DEGRADED` oldu, 10 sn içinde düzeldi. Recovery tetiklenmedi.
