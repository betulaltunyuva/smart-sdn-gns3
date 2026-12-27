# Son canlı doğrulama oturumu – 27 Aralık 2026

Oturum: `son_20261227T170511Z` · Saatler UTC · Arıza: OVS-1 ↔ OVS-2 bağlantısına GNS3'te elle Suspend/Resume · Trafik: 1 sn aralıklı ping (10.0.0.101 → 10.0.0.102) · AI Agent: CatBoost v4, SHADOW

Tablolar ve grafikler `uret.py` ile yalnızca `kanit/` klasöründen üretilir. Bu kayıtlar eğitim veri setine eklenmedi.

## 1. Sonuç

- Dört arıza döngüsünün dördünde de `LINK_DOWN → PATH_ACTIVE → LINK_UP → FAILBACK_COMPLETE` sırası tamamlandı.
- Trafik her seferinde OVS-1 → OVS-3 → OVS-4 → OVS-2 yoluna geçti ve sonra ana yola döndü.
- **Controller yeniden başlatma testi gerçekleşmedi**; arıza bayrağı düzeltmesi canlı ağda doğrulanmadı (§5).

## 2. Failover / failback

"Ek" tekrar, yeniden başlatma testi olarak planlanan kayıttır. Farklı uzunlukta olduğu için ortalamaya katılmadı.

| Ölçüm | 1 | 2 | 3 | Ortalama (1–3) | Ek |
|---|--:|--:|--:|--:|--:|
| Kesinti (Suspend → Resume, sn) | 53 | 58 | 52 | 54,3 | 125 |
| Algılama (Suspend → `LINK_DOWN`, sn) | 12,3 | 13,3 | 11,1 | 12,2 | 11,1 |
| `LINK_DOWN` → `PATH_ACTIVE` (ms) | 4,8 | 6,7 | 5,1 | 5,5 | 5,7 |
| `LINK_UP` → `FAILBACK_COMPLETE` (sn) | 10,26 | 13,69 | 12,91 | 12,29 | 14,62 |
| Gönderilen / alınan ping | 150 / 138 | 150 / 138 | 150 / 138 | – | 360 / 349 |
| Kayıp ping (hepsi ardışık) | 12 (%8,0) | 12 (%8,0) | 12 (%8,0) | 12 | 11 (%3,06) |
| RTT ortalama / medyan (ms) | 9,9 / 6,9 | 19,4 / 7,5 | 12,3 / 7,1 | 13,9 / 7,2 | 10,8 / 9,0 |
| RTT en yüksek (ms) | 83 | 1032 | 176 | – | 154 |
| Ana yol, önce → arızada (paket/sn) | 2,6 → 0,4 | 2,8 → 0,4 | 2,8 → 0,4 | – | kayıt yok → 0,4 |
| Alternatif yol, önce → arızada (paket/sn) | 0,6 → 2,8 | 0,6 → 2,6 | 0,6 → 2,9 | – | kayıt yok → 2,8 |

![Süreler](grafikler/sekil1_sureler.png)

*Şekil 1. Algılama, yol kurulumu ve geri dönüş süreleri.*

![Trafik yolu](grafikler/sekil2_trafik_yolu.png)

*Şekil 2. OVS-1'in ana ve alternatif yol portlarındaki trafik. Ek tekrarın ilk 36 saniyesi durum kaydında bulunmuyor.*

![Ping](grafikler/sekil3_ping.png)

*Şekil 3. Ping yanıt süreleri ve yanıtsız ping aralığı.*

**Yorum**
- Kesintinin neredeyse tamamı algılama süresidir: OS-Ken, LLDP yanıtını 10 sn bekler. Yol kurulumu milisaniye düzeyindedir.
- Failback, 10 sn kararlılık şartını yaklaşık 5 sn aralıkla denetlediği için 10–15 sn sürer.
- Kayıp yüzdesi ping sayısına bağlıdır (12/150 ile 11/360). Karşılaştırmada **kayıp sayısı** kullanılmalıdır.

## 3. AI Agent (SHADOW)

Yalnızca tamamı kesinti aralığına düşen 5 sn'lik pencereler sayıldı.

| Tekrar | Pencere | `FAILURE` | `UNKNOWN` (düşük güven) | `UNKNOWN` (veri yok) | Yanlış sınıf |
|---|--:|--:|--:|--:|--:|
| 1 | 9 | 9 | 0 | 0 | 0 |
| 2 | 11 | 3 | 1 | 7 | 0 |
| 3 | 9 | 5 | 0 | 4 | 0 |
| Ek | 24 | 23 | 1 | 0 | 0 |
| **Toplam** | **53** | **40** | **2** | **11** | **0** |

![AI pencereleri](grafikler/sekil4_ai_pencereleri.png)

*Şekil 4. AI Agent tahminleri ve VM duraksamaları.*

Yanıt oranı 40/53 = %75,5'tir. "%100 doğruluk" yazılmamalıdır: pencereler birbirinden bağımsız değildir, yalnızca 4 arıza olayı vardır.

## 4. VM duraksamaları

Planlı tekrarlarda 4,4–8,6 sn süren 6 duraksama kaydedildi (1, 2 ve 3); ek tekrarda yoktu. Hepsi `PATH_ACTIVE` olayından sonradır. İlk iki tekrarda LLDP koruması toplam 6 yanlış bağlantı silmeyi önledi; oturumda sahte `LINK_DOWN` yoktur. Kaçan her ölçüm penceresi, model 6 pencerelik geçmiş istediği için yaklaşık 30 sn `UNKNOWN` üretti. Kaynağın sanal makinenin çalıştığı ana bilgisayar olması olasıdır, kanıtlanmadı.

## 5. Gerçekleşmeyen test: Controller'ı yeniden başlatma

Amaç, arıza sürerken Controller yeniden başlatıldığında AI Agent'taki arıza bayrağının Resume sonrası temizlendiğini göstermekti. Kayıtlar Controller'ın **yeniden başlamadığını** gösteriyor:

| Kanıt | Beklenen | Kayıtta |
|---|---|---|
| Controller süreci | Yeni PID | Aynı PID (26669), 20:06:46'dan (yerel) beri açık |
| `JOURNAL_START` | 2 | 1 |
| `logs/controller.log` başlangıç satırı | 2 | 1 |
| `FAILBACK_COMPLETE` | Oluşmaz | Oluştu |
| AI ölçümlerinde boşluk | Olur | Yok |

- AI Agent kesintisiz çalıştı (411 ardışık pencere) ve bayrak `True → False` geçti. Ancak temizlik normal `HEALTHY` olayıyla da yapılabildiği için bu sonuç **düzeltmenin kanıtı değildir**.
- Düzeltmenin dayanağı, hatayı yeniden üreten iki offline testtir.

## 6. OVS – DPID

OpenvSwitch-1 `0000a6e4b3448f46` · OpenvSwitch-2 `0000ee18eefc3841` · OpenvSwitch-3 `00002ee93494ae4b` · OpenvSwitch-4 `0000c2e223c3c544`

GNS3'teki dört bağlantı, Controller'ın LLDP topolojisiyle port numarasına kadar aynıdır.

## 7. Sınırlılıklar ve gelecek çalışma

- Tek bağlantı, tek ping akışı, elle uygulanan arıza ve küçük örneklem (3 + 1). Suspend saati 1 sn çözünürlüklüdür.
- Recovery'siz karşı deney yoktur; kaybın **azaltıldığı** iddia edilemez.
- **Gelecek çalışma:** yük altında FAILURE; Controller yeniden başlatmanın canlı testi; Recovery açık/kapalı karşılaştırması; farklı bağlantılar ve topolojiler.
