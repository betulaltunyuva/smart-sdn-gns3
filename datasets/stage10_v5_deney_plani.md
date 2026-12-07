# Aşama 10 — v5 deney planı (8 Aralık 2026) — YALNIZCA PLAN

**Bu belge bir plandır; hiçbir deney çalıştırılmadı.** Deneyleri siz (ChatGPT ile) elle yapacaksınız. NORMAL sınıfına yeni veri eklenmeyecek. Model eğitilmedi, veri seti dengelenmedi, mevcut 579 gözlem değişmedi, GNS3/Controller/Docker başlatılmadı.

Amaç: tekrar deney yapmak zorunda kalmadan **güvenilir, çeşitli ve daha dengeli** veri. Öncelik: (1) farklı koşullarda FAILURE, (2) LOAD için farklı trafik profilleri, (3) bunlarla **karşılaştırılabilir** CONGESTION.

## 1. Mevcut durumun dayanak noktaları (dosyalardan)

| Sınıf | Gözlem | Bağımsız deney (grup) | Gözlenen koşul çeşitliliği |
|---|---:|---:|---|
| NORMAL | 280 | 5 | (kapsam dışı) |
| LOAD | 95 | 12 | Hepsi tek üreteç (nc TCP, hız sınırsız; gerçekleşen 1,1–3,3 Mbps); UDP/çoklu akış/dalgalı yok; komut kayıtlı değil |
| CONGESTION | 117 | 12 | tc TBF 0,5–1,8 Mbit; aynı üreteç; LOAD ile aynı komut **kanıtlanamadı**; uygulanan hız kayıtlı değil |
| FAILURE | 87 | 14 | Olay günlüğü olan deneylerde bağlantılar: `3841:4↔8f46:17` (iki deney, biri yük altında), `8f46:4↔ae4b:6`, `3841:6↔c544:7`, `ae4b:7↔c544:6` (ikincisinde 11:34:15 sonrası LLDP bozulması, yalnız 6 pencere). Eski deneylerde (olay günlüğü yok) bağlantı çoğunlukla aynı (kayıt belleğinden, doğrulanmadı) |

Kanıtlanmış eksikler: FAILURE'ın yalnız **bir** deneyi yük altında; A/B/D bağlantılarında yük altında arıza yok; çok kısa (<15 sn) ve uzun (>60 sn) arıza yok; aktif yolu kesen arıza (ping kaybı + kurtarma) neredeyse yok (ping kaybı 12/150 yalnız `v4_fail_new_t1`'de); temel 13 sütunda FAILURE ≈ NORMAL; LOAD–CONGESTION hız aralıkları çakışıyor; topoloji tek.

## 2. Minimum bağımsız deney sayısı — gerekçe

**Birim:** bir *bağımsız deney* = ayrı `experiment_id` (ayrı Controller oturumu veya en az ayrı eylem). LOAD+CONG çifti eğitim/test ayrımında **tek grup** sayılır (çift-duyarlı). Aynı deneyin 5 sn pencereleri bağımsız değildir; pencere sayısı bağımsızlık sayısı değildir.

**Ölçüt 1 — grup-bazlı çapraz doğrulama için sınıf başına grup.** 5-katlı grup-bazlı CV'de her katın testinde en az 3–4 farklı grup bulunmalı ki sınıf başına metrik tek deneye bağımlı olmasın → sınıf başına **≥ 18–20 grup**. Mevcut: LOAD 12, CONG 12, FAILURE 14.

**Ölçüt 2 — koşul hücresi kapsama (genelleme).** Her koşul ekseni için en az iki ayrı değerin hem eğitimde hem testte bulunması gerekir (bir koşulu hiç görmeden test etmek koşul genellemesini ölçer, ama koşul tek örnekse hücre boştur).
- FAILURE: bağlantı (4) × yük durumu (boşta / yüklü) = 8 hücre; şu an dolu: C-boşta, C-yüklü, A-boşta, B-boşta(kısmi), D-boşta. **Boş: A-yüklü, B-yüklü, D-yüklü** ve temiz B-boşta.
- LOAD/CONG: profil ekseni (protokol, hız, dalgalılık, akış sayısı). Şu an tek profil ailesi.

**Sonuç (minimum / önerilen):**

| Sınıf | Mevcut grup | **Minimum ek** | Önerilen ek | Gerekçe |
|---|---:|---:|---:|---|
| FAILURE | 14 | **8** → 22 | 10 → 24 | 3 boş yüklü hücre + temiz B + kısa + uzun + aktif-yol arızası + A-uzun = 8; ek 2 tekrar (farklı gün) oturum etkisini ölçer |
| LOAD | 12 | **6** → 18 | 8 → 20 | 6 profil (protokol/hız/dalgalılık/çoklu akış); ≥ ölçüt 1; her profil bir kez dışarıda bırakılabilir |
| CONGESTION | 12 | **6** → 18 | 8 → 20 | Her LOAD profilinin **eşi** (aynı komut/hız, yalnız tc eklenir); çift bozulmadan bölünür |

6 profil, "leave-one-profile-out" testi için yeterli en küçük sayıdır (her profil bir kez test, kalan 5 eğitim). Önerilen +2 çift, en önemli iki profili (TCP 1 Mbps, UDP 1 Mbps) **farklı gün/oturumda** tekrar eder (oturum varyansı). Daha azı (ör. 4 profil) hücre kapsamasını ve ölçüt 1'i sağlamaz; daha fazlası şu an zorunlu değil.

**Tahmini gözlem etkisi (tahmin, garanti değil):** 5 sn pencere, ±3 sn pay. LOAD/CONG 90 sn yük ≈ 16 pencere/deney; FAILURE 70 sn kesinti ≈ 13 pencere/deney. Minimum plan: FAILURE +≈104 → ≈191; LOAD +≈96 → ≈191; CONGESTION +≈96 → ≈213; NORMAL 280. Dengesizlik (en büyük/en küçük) ≈ **1,5** (şu an 3,22). Aynı deneyin pencereleri ilişkili olduğundan bu, bağımsız bilgi artışı değildir.

## 3. Ortak kurallar (her deney için)

1. **Kayıt:** `deneyler/KAYIT_ALTYAPISI_KILAVUZU.md` "Kayıt şeması 2". `init` (`--profile`, `--pair`, `--role`), `controller-env`, `check-controller --expect-id`, işaretler, `traffic-record` (komutun **tam metni**, hedef hız), `tc-record`, `attach`, `slice`, `topology`, `finalize`, `verify --strict`, çiftler için `compare`.
2. **Kimlik:** `v5_fail_<bağlantı>_<koşul>_tN`, `v5_load_<profil>_tN`, `v5_cong_<profil>_tN`; kimlik adı türle çelişemez (araç reddeder). Boş kabuk değişkeni yasak.
3. **Kararlılık kapısı (17:00:13 dersi):** Controller başladıktan sonra `events.jsonl`'da 4 bağlantı `LINK_UP` ve **≥ 60 sn** hiç `LINK_DOWN/LINK_FAILURE` olmadan geçmeden `exp_start` verilmez. Port toplama Controller ile birlikte başlar.
4. **Taban/kuyruk:** eylemden önce ≥ 60 sn, sonra ≥ 60 sn (araç ≥ 30 sn ister; TCN/geçmiş özellikleri için 60 sn öneriyoruz). Ping 1 pps, tüm deneyde aynı hedef; `ping -D` ile zaman damgalı çıktı tercih edilir.
5. **Sıra karıştırma:** LOAD/CONG çiftlerinde sıra dönüşümlü (LOAD→CONG, sonra CONG→LOAD); tüm planı en az **2 ayrı oturum/güne** bölün. Aynı bağlantı üst üste tekrarlanmasın.
6. **Cascade koruması (ovs3_ovs4 dersi):** FAILURE sonrası `Resume`, `LINK_UP` ve 30 sn kararlılık gözlenmeden bir sonraki deney başlamaz. Bir deneyde ikinci/üçüncü `LINK_FAILURE` oluşursa deney `verify`'dan geçse bile şüpheli pencereler UNKNOWN kalır.
7. **Ön hazırlık (kayıt altına alınmaz, deney sayılmaz):** `which iperf3 pv nc` (hostlarda); ana makine yolunun (h1→h2) hangi ISL'lerden geçtiğini Controller günlüğündeki `SHORTEST_PATH`/akış tablosundan belirleyin; kullanılabilir azami hızı kısa bir denemeyle görün (ör. önceki nc ≈ 1,5–3,3 Mbps). Araç yoksa profil tablosundaki yedek (`nc`+`pv -L` veya sınırsız nc) kullanılır ve `generator` buna göre kaydedilir.
8. **Eksik bilgi:** ölçemediğiniz alanı boş bırakın (`missing` listesine düşer); uydurmayın.

## 4. Öncelik 1 — FAILURE deneyleri (minimum 8)

Bağlantı adları (statik topoloji): **A** = `8f46:4↔ae4b:6`, **B** = `ae4b:7↔c544:6`, **C** = `3841:4↔8f46:17`, **D** = `3841:6↔c544:7`. Arıza = GNS3'te ilgili **bağlantıyı** Suspend/Resume (önceki deneylerle aynı yöntem; `suspend_before/after`, `resume_before/after` işaretleri zorunlu).

| # | Kimlik | Bağlantı | Yük | Kesinti | Neden gerekli |
|---|---|---|---|---|---|
| F1 | `v5_fail_B_idle_t1` | B | boşta (yalnız 1 pps ping) | 70 sn | B'nin temiz deneyi yok (önceki deneyde LLDP bozuldu, 6 pencere) |
| F2 | `v5_fail_A_loaded_t1` | A | yüklü (profil P2: TCP 1 Mbps) | 70 sn | A-yüklü hücresi boş |
| F3 | `v5_fail_B_loaded_t1` | B | yüklü (P2) | 70 sn | B-yüklü hücresi boş |
| F4 | `v5_fail_D_loaded_t1` | D | yüklü (P2) | 70 sn | D-yüklü hücresi boş |
| F5 | `v5_fail_C_short_t1` | C | boşta | **12–15 sn** | Kısa kesinti; özelliklerin zamansal ölçeği (≥ 2 pencere) |
| F6 | `v5_fail_A_long_t1` | A | boşta | **≥ 90 sn** | Uzun kesinti; durağan arıza evresi |
| F7 | `v5_fail_D_short_t1` | D | boşta | 12–15 sn | Kısa kesintinin ikinci bağlantıda tekrarı |
| F8 | `v5_fail_active_t1` | h1→h2 **aktif yolundaki** ISL (ön hazırlık 7'de belirlenir) | boşta + ping | 70 sn | Ping kaybı + `ALTERNATIVE_PATH`/`PATH_ACTIVE` içeren, kullanıcıya etkili arıza (şu an neredeyse yok) |

Önerilen +2 (farklı gün): `v5_fail_C_loaded_t2` (farklı hız: P1, TCP 0,5 Mbps), `v5_fail_active_t2` (yüklü + aktif yol). İsteğe bağlı/en düşük öncelik (yönetimsel port kapatma, ağ değişikliği operatör kararıdır): admin-down ayrı bir deney türü olarak şimdilik **planlanmadı**.

**Her FAILURE için kabul:** `verify --strict` temiz; `LINK_FAILURE`→`LINK_UP` çifti `events.jsonl`'da var; arızalı bağlantının iki ucunda `rx_packets` donması port diliminde görülür; etiket başlangıcı için **tek kural**: operatör `suspend_after` (+3 sn pay) ve ham `rx_packets` donması ile doğrulanır, Controller zamanı yalnız çapraz kontrol (batch3'teki kural farkını tekrarlamayın). Etiket planı: `plan-annotations`.

## 5. Öncelik 2 ve 3 — LOAD profilleri ve CONGESTION eşleri (minimum 6 çift)

Her çift: önce **LOAD** (profil P, tc yok), ardından aynı oturumda **aynı komut/hız/süre/host/port** ile **CONGESTION** (tc sınırı LOAD gerçek hızının ≈ %50'si). Süre 90 sn yük. `compare` hükmü **COMPARABLE** olmayan çift veri setine alınmaz.

| Profil | Kimlik (çift) | Üreteç / hedef | tc sınırı (CONG) | Eksen |
|---|---|---|---|---|
| P1 `tcp_05m` | `v5_load_tcp05m_t1` / `v5_cong_tcp05m_t1` | TCP, hedef 0,5 Mbps | 250 kbit | düşük hız (mevcut LOAD'larda yok) |
| P2 `tcp_1m` | `v5_load_tcp1m_t1` / `v5_cong_tcp1m_t1` | TCP, hedef 1,0 Mbps | 500 kbit | orta hız, hız-sınırlı |
| P3 `tcp_2m` | `v5_load_tcp2m_t1` / `v5_cong_tcp2m_t1` | TCP, hedef 2,0 Mbps | 1000 kbit | yüksek hız (yolun ulaşabildiği ölçüde; ulaşılamazsa `target`/gerçek farkı kaydedilir) |
| P4 `udp_1m` | `v5_load_udp1m_t1` / `v5_cong_udp1m_t1` | UDP CBR 1,0 Mbps | 500 kbit | protokol (UDP; kayıp doğrudan görülür) |
| P5 `tcp_burst` | `v5_load_tcpburst_t1` / `v5_cong_tcpburst_t1` | TCP 5 sn açık / 5 sn kapalı (hedef tepe 2 Mbps) | 1000 kbit | dalgalılık |
| P6 `tcp_2flow` | `v5_load_tcp2flow_t1` / `v5_cong_tcp2flow_t1` | 2 paralel TCP akışı × 1 Mbps (ikinci akış için ikinci port) | 1000 kbit | çoklu akış |

Önerilen +2 çift (farklı gün): P2 ve P4 tekrarı (`…_t2`). Not: F2–F4 yüklü arıza deneylerinde kullanılan yük, P2 komutuyla **bayt bayt aynı** olmalı (`traffic-record` ile aynı komut metni).

**Çift kabul kriterleri (`compare` + sayısal):** aynı üreteç/komut/protokol/host/IP/port/profil/çift kimliği; ölçülen yük süresi ±5 sn; LOAD gerçek hız/hedef ∈ [0,85; 1,15] (ulaşılamıyorsa gerçek hız kaydedilir ve çift o profilin **gerçekleşen** hızına göre tc sınırlı kurulur); tc sınırı < LOAD gerçek hızı; CONG gerçek hız ≤ sınırın %102'si; `dropped > 0`; `tc_restored`'da TBF yok; ping RTT sıçraması ≥ 3× (CONG); LOAD'da ping kaybı yok; topoloji statik topolojiyle aynı. Uyarı: UDP'de alıcı bayt sayısı alıcıda ölçülmeli (gönderilen ≠ alınan; `bytes_sent` ve `bytes_received` ayrı kaydedilir).

## 6. Beklenen kazanım ve açık riskler

- **Kazanım (tahmin):** FAILURE 14→22, LOAD 12→18, CONG 12→18 grup; tahmini dengesizlik ≈ 1,5; her hücre (bağlantı×yük, protokol×hız×dalgalılık) en az bir bağımsız deneyle dolu; LOAD–CONG karşılaştırması aynı komutla **denetlenebilir**.
- **Kalan risk:** tek topoloji (4 anahtar halka); NORMAL değişmiyor (6 Aralık sonrası baseline yok, dönem karışıklığı sürer); tc ana makinede uygulanıyor (switch sayaçlarında düşme görünmez — ping/tc kanıtı model girdisi değil); FAILURE'da temel sütunlar yetersiz, ayrım iki-uç özelliklerinden gelir; UDP/dalgalı profiller için araç mevcudiyeti doğrulanmadı (ön hazırlık 7).
- **Zaman serisi/graf bilgisi (CatBoost, XGBoost, TCN, GAT için):** kayıt, ham port diliminin **tüm sütunlarını** (port başına rx/tx sayaçları, pps, hata/düşme, `isl_port`) 5 sn örnekleme ve 60 sn pay ile, bağlantı telemetrisini `link_id` ile, `topology.json`'da düğüm/bağlantı/port rollerini ve bağlantı değişim zaman çizelgesini tutar. **Model eğitilmedi, mevcut AI Agent değişmedi.**
