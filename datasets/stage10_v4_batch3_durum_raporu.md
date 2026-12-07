# Aşama 10 — v4 BATCH3 aday veri seti: durum raporu (7 Aralık 2026)

Yalnızca çevrimdışı veri işleme yapıldı. **Model eğitilmedi, SMOTE yok, yeni deney yapılmadı, NORMAL eklenmedi, Controller/GNS3/Docker'a dokunulmadı, push yapılmadı.** Önceki dosyalar değişmedi (batch2 aday ve özellikli aday SHA-256 aynı; yeni aday dosyanın ilk 550 satırı önceki adayla bayt bayt aynı). **Veri seti FINAL ilan edilmemiştir.**

Üretici betik: `ml/build_v4_batch3.py` (`build_v4_candidate` pencereleme ve `build_v4_features` 41 özellik çekirdeğini aynen kullanır; çıktıları `x` kipiyle yazar, var olan dosyayı ezmez).

## 1. Sınıf dağılımı

| Sınıf | Önceki (550) | Yeni eklenen | **Güncel (565)** | Güncel % | Bağımsız grup (deney kimliği) |
|---|---:|---:|---:|---:|---:|
| NORMAL | 280 | 0 | **280** | %49,6 | 5 |
| LOAD | 88 | 0 | **88** | %15,6 | 11 |
| CONGESTION | 110 | 0 | **110** | %19,5 | 11 |
| FAILURE | 72 | 15 | **87** | %15,4 | 14 (önceden 12) |
| **TOPLAM** | 550 | **15** | **565** | %100 | 40 deney kimliği / 36 çift-duyarlı |

- Dengesizlik oranı (en büyük / en küçük sınıf): **3,89 → 3,22** (NORMAL 280 / LOAD 88). En küçük sınıf LOAD'dır; FAILURE (87) LOAD'a çok yakındır.
- Yeni 15 gözlemin tamamı FAILURE.

| Deney (kendi bağımsız grubu) | Pencere (tümü) | Etiketli FAILURE | UNKNOWN |
|---|---:|---:|---:|
| `v4_div_fail_ovs2_ovs4_t1` | 39 | **9** | 30 |
| `v4_div_fail_ovs3_ovs4_t1` | 38 | **6** | 32 |

## 2. Etiket aralıkları (ham kayıtlarla yeniden doğrulandı)

| Deney | Aralık (UTC) | Kaynak | Pencereler |
|---|---|---|---|
| `v4_div_fail_ovs2_ovs4_t1` | 11:29:27.668 → 11:30:15.183 | Controller `LINK_FAILURE` → aynı bağlantının `LINK_UP` (`3841:6 ↔ c544:7`; `ALTERNATIVE_PATH` var) | 11:29:30 … 11:30:10 (9) |
| `v4_div_fail_ovs3_ovs4_t1` | 11:33:45 → 11:34:15 | Operatör down 11:33:42 + 3 sn pay; ham `rx_packets` donması ile doğrulandı | 11:33:45 … 11:34:10 (6) |

**ovs2_ovs4:** arızalı bağlantının iki ucunda (`3841:6`, `c544:7`) etiket aralığında `rx_packets` farkı 0 (10 örnek). Ping 150/150.

**ovs3_ovs4:** ilk arızalı bağlantı `c544:6 ↔ ae4b:7`. İki ucun `rx_packets` sayacı 11:33:38'den sonra hiç artmıyor (aralıkta fark 0, 7 örnek). Controller `LINK_FAILURE`'ı LLDP zaman aşımıyla **11 sn geç** (11:33:53.160) yazdı. Controller zamanı kullanılsaydı yalnız 4 pencere çıkardı; 6 pencere yalnızca operatör down + 3 sn payla (11:33:45) elde edilir. Ping 150/150 (kayıp yok).

**Kural tutarsızlığı (bilerek):** ovs2_ovs4'te Controller zamanı kullanıldı; fiziksel kopuş (~11:29:18) Controller'dan yaklaşık 9 sn erkendi. Aynı kural (operatör down + 3 sn) uygulansaydı ovs2_ovs4'ten 2 pencere daha çıkardı. Kullanıcı kararı (9 gözlem) korundu; bu iki pencere dışarıda.

## 3. UNKNOWN / karantina (dosyaya alınmadı, NORMAL yapılmadı)

Denetim dosyası: `datasets/stage10_v4_batch3_unknown_pencereler.csv` (62 pencere).

| Evre | Pencere | Not |
|---|---:|---|
| Etiket öncesi | 27 | Doğrulanmış baseline işareti yok → NORMAL yapılmadı |
| Etiket sonrası | 14 | |
| Geçiş / pay | 2 | |
| **Karantina** (ovs3_ovs4 11:34:15–11:34:20) | 1 | LLDP keşfi ~11:34:18'de bozuldu |
| **Sonraki şüpheli** (ovs3_ovs4, 11:34:20 sonrası) | 18 | Kullanıcı kararıyla tamamen dışarıda (11:34:33–:38'de ek `LINK_FAILURE` zinciri, bu deneyde `LINK_UP` kaydı yok) |

## 4. Tekrar / örtüşme denetimi

- Tekrar eden (deney, pencere): **0**. Yeni pencere zamanının eski veride bulunması: **0**.
- Yeni aralıkların eski deneylerle zaman kesişimi: yok. İki yeni deney birbiriyle de kesişmiyor.
- Yeni satırlar arasında ve yeni–eski arasında 13 sütunda sayısal olarak aynı satır: **0**; eski FAILURE ile aynı değerli yeni satır: 0.
- Yeni ham port CSV'lerin SHA-256'sı eski hiçbir ham dosyayla aynı değil.

## 5. 41 özellik

`stage10_ag_duzeyi_v4_batch3_ozellikli_aday.csv`: **565 satır × (13 + 41)**.
- Eski 550 satırın özellikleri yeniden hesaplandı: **0 uyuşmazlık**.
- Nedensellik testi (gelecek pencereler silinince özellik değişiyor mu): yeni 15 satırda **0 uyuşmazlık**.
- Eksik değer: yeni 15 satırın hiçbirinde NaN yok; uydurma/doldurma yapılmadı.
- Controller olayları, `isl_port`, ping ve LLDP telemetrisi model girdisi değildir; yalnız etiket doğrulamasında kullanıldı.

## 6. Üretilen dosyalar

`datasets/stage10_ag_duzeyi_v4_batch3_aday.csv`, `..._batch3_ozellikli_aday.csv`, `stage10_v4_batch3_dogrulama.json`, `stage10_v4_batch3_grup_haritasi.csv`, `stage10_v4_batch3_unknown_pencereler.csv`, `stage10_v4_batch3_deney_kayit.json`, `stage10_v4_manual/annotations_v4_batch3_yeni.csv`, `stage10_v4_manual/labeled/` altında 2 etiketli port kopyası ve tüm pencerelerin dökümü.

## 7. Veri setinin hâlâ eksik olduğu yönler

1. **NORMAL:** 280 gözlem yalnız 5 grupta, hepsi 6 Aralık öncesi; 6 Aralık ve sonrasında baseline işaretli NORMAL yok (dönem karışıklığı riski). `v4_smoke_20261206T171130Z` adayı hâlâ eklenmedi (karar bekliyor).
2. **FAILURE çeşitliliği:** yeni 15 gözlem aynı kısa ortam bloğundan (iki deney, yüksüz, ping kaybı yok). Çok sayıda FAILURE grubu aynı bağlantıyı kullanıyor. Temel 13 sütunda FAILURE hâlâ NORMAL'den ayırt edilemiyor (yeni FAILURE ve NORMAL medyanları neredeyse aynı); ayrım yalnız iki-uç tutarsızlığı özelliklerinden gelebilir. Admin-down, yüklü arıza ve uzun arıza yok.
3. **LOAD / CONGESTION:** hız profilleri çakışıyor (LOAD_1 ≈ CONG_2); LOAD tek üreteç (nc TCP); LOAD en küçük sınıf.
4. **Etiket kaynağı tutarsızlığı:** FAILURE başlangıcı bir deneyde Controller, diğerinde operatör+pay (bkz. §2).
5. **Canlı Agent:** Agent bugün 41 özellikten yalnız 4'ünü üretiyor.
6. **Topoloji tek**; eğitimde deney bazlı bölme şart.
