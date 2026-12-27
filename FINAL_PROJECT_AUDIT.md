# Smart SDN – Teslim Öncesi Proje Denetimi

**Tarih:** 27 Aralık 2026 (kampüs entegrasyonu sonrası güncellendi) · **Denetim başlangıcı:** yerel `main` `51fa4ea` + commit edilmemiş çalışmalar
**Yöntem:** Kod, yapılandırma, kayıt ve raporların okunması; offline testler; metriklerin bağımsız olarak yeniden hesaplanması; temiz klonda deneme. Ağ üzerindeki işlemleri ve canlı deneyleri operatör elle yaptı; denetim tarafı yalnızca kayıtları okudu. Çalışma `final-project-review` dalında toplandı.

## 1. Sonuç

**Teknik geliştirme kapatıldı; rapor yazımına geçilebilir.** Teslimi engelleyen (P0) bir yazılım hatası bulunmadı. Teslim sürümü, `final-project-review` dalından pull request ile güncellenen GitHub `main` dalıdır.

Raporun iddiaları üç noktada sınırlı tutulmalıdır:

1. Kampüs ağı SDN omurgasına bağlandı, ancak kampüs failover'ı **tek deneyle** doğrulandı ve iki bağlantı kablosu yedeksizdir.
2. Recovery'nin paket kaybını azalttığı **ölçülmemiştir**.
3. Yapay zekâ bileşeni yalnızca gözlemcidir (SHADOW) ve canlı kanıtı küçüktür.

## 2. Bileşenlerin durumu

| # | Bileşen | Durum | Dayanak / not |
|--:|---|---|---|
| 1 | SDN Controller, OpenFlow 1.3 | Tamam | Offline testler; canlı oturum günlükleri |
| 2 | Monitoring, Failure, Routing, Recovery ajanları | Tamam | Offline testler; canlı `LINK_FAILURE → PATH_ACTIVE → FAILBACK_COMPLETE` kayıtları |
| 3 | EventBus | Tamam | Senkron, sıralı; abone hatası diğerlerini durdurmaz |
| 4 | NetworkX topolojisi | Tamam | Sınır: iki anahtar arasında tek bağlantı temsil edilir |
| 5 | LLDP ve sahte kopma koruması | Tamam, kapsamı sınırlı | Duraksama kaynaklı silmeleri kapsar; LLDP akışının kesilmesini kapsamaz (§6) |
| 6 | Failover / failback | Tamam | 27 Aralık canlı oturumu: 4/4 tam döngü (3 planlı + 1 ek), `LINK_DOWN → PATH_ACTIVE` 4,8–6,7 ms |
| 7 | Kampüs ağı – SDN entegrasyonu | Tamam, kanıt sınırlı | Kablolar, trafik ve tek failover/failback canlı doğrulandı ([sonuçlar](deneyler/kampus_entegrasyon/README.md)) |
| 8 | Streamlit dashboard | Tamam | İki görünüm de başsız çalıştırıldı, istisna yok; Controller kapalıyken "OFFLINE / son bilinen durum" gösteriyor |
| 9 | Veri toplama ve etiketleme | Tamam | Operatör işareti olmayan arıza pencereleri reddediliyor |
| 10 | Veri seti (579 gözlem, 49 özellik) | Tamam, **aday** | Kopya yok; 37 bağımsız grup |
| 11 | RF / XGBoost / CatBoost | Tamam | Metrikler yeniden üretildi (§5) |
| 12 | CatBoost SHADOW ajanı | Tamam | Ayrı süreç, geri kanal yok; bir hata düzeltildi (§4) |
| 13 | Canlı özellik – model uyumu | Tamam | 579/579 pencere, 28.371 değerde 0 uyuşmazlık |
| 14 | Deney sonuçları | Kısmi | Karışık sonuçlar ve küçük örneklem (§7) |
| 15 | Betikler, bağımlılıklar | Tamam | Tüm `.sh` dosyaları sözdizimi denetiminden geçti; sürümler README §11'e eklendi |
| 16 | GitHub | Teslim sürümü `main` | Yerel `main` geçmişi farklıdır; ondan push yapılmamalı (§3) |

## 3. Eksiklikler

### P0 – Teslimi engelleyen
Yok.

### P1 – Teslimden önce düzeltilmeli

| Konu | Durum |
|---|---|
| **GitHub'da eksik çalışma.** `dashboard/app.py`, git'te olmayan `ai_panel.py` ve `ai_reader.py` dosyalarını kullanıyordu. Dosyalar `app.py` ile birlikte `final-project-review` dalına eklendi. | Düzeltildi; `main`'e pull request ile aktarılır |
| **Geçmiş ayrışması.** GitHub `main` = `593204a`, yerel `main` = `51fa4ea`. Ayrışan 35 commit'in içeriği, yazarı, tarihi ve konusu aynıdır; GitHub kopyasında yalnızca 21 `Co-Authored-By` satırı ve 9 commit imzası yoktur. GitHub geçmişi 8 Aralık'tan sonra yeniden yazılmıştır. Yerel `main`'den `git push` reddedilir. | Yeni dal `origin/main` üzerinden açıldığı için etkilenmez |
| AI ajanında takılı kalan arıza bayrağı | Düzeltildi |
| Temiz klonda 20 ML testinin başarısız olması | Düzeltildi |
| Kökteki 321 MB'lık döküm dosyasının commit'e girme riski | Düzeltildi (`.gitignore`) |
| README ve `SUNUM_SON_DURUM.md` içindeki eskimiş ifadeler | Düzeltildi |
| Kampüs–SDN entegrasyonu | Tamamlandı (27 Aralık) |
| Resume sonrası, LLDP bağlantıyı yeniden görene kadar oluşan kısa L2 döngüsü | Düzeltildi (§4) |
| Dashboard'un AI panelinde eski kaydı göstermesi | Düzeltildi (§4) |

### P2 – Akademik değerlendirmeyi güçlendirir
- Recovery açık/kapalı karşılaştırması. Controller'da Recovery'yi kapatan bir ayar olmadığından kod değişikliği gerektirir.
- Yük altında, operatör işaretleri tam FAILURE tekrarları (gelecek çalışmaya bırakıldı).
- ~~OVS adı ↔ DPID eşlemesi~~: 27 Aralık'ta ağdan okunarak doğrulandı (`deneyler/OVS_DPID_ESLESTIRME_NOTU.md`).
- `catboost_v4.shadow.json` okunamazsa eşik uyarı vermeden 0,9 yerine 0,6 oluyor. Dosya depoda olduğu için şu an etkisi yok.
- `start_ai_agent.sh` varsayılanı depoda bulunmayan RF modelidir; CatBoost için `--model-kind catboost_v4` gerekir (README §12'ye yazıldı, davranış değiştirilmedi).

### P3 – Gelecek çalışma (kapsam dışı)
Yedekli kampüs bağlantıları, kampüs trafiğiyle model eğitimi, Aşama 11 güvenlik senaryoları, yeni model/ajan (TCN, GAT), AI ajanının aktif moda alınması, başka topolojiler, paralel bağlantı desteği, NORMAL veri genişletmesi.

## 4. Yapılan düzeltmeler

| Dosya | Değişiklik |
|---|---|
| `agents/anomaly_agent.py` | `LINK_UP` gelince bağlantının iki ucundaki portların arıza kaydı da temizleniyor |
| `ml/tests/test_anomaly_agent.py` | Bu hata için 2 yeni test; ham kayıt yoksa atlama |
| `ml/tests/test_ai_bridge.py`, `test_anomaly_integration.py`, `test_streaming_v4_features.py` | Git dışı dosya yoksa nedeni yazılı atlama; `ml/.venv` yoksa geçerli yorumlayıcı |
| `.gitignore` | Kökteki üç döküm dosyası (dosyalar silinmedi) |
| `controller/sdn_controller.py` | Daha önce omurga bağlantısı olarak görülmüş port, LLDP yeniden görene kadar yayın trafiğine kapalı (Resume sonrası döngü önlemi) |
| `tests/test_campus_integration_offline.py` | Kampüs topolojisi için 4 yeni test: erişim, VLAN izolasyonu, failover/failback, döngü |
| `start_dashboard.sh` | En son yazılan CatBoost tahmin kaydını seçer |
| `gns3/` | Entegre topoloji (31 düğüm, 33 bağlantı) |
| `README.md`, `SUNUM_SON_DURUM.md` | Test sayıları, sürümler, CatBoost başlatma, LLDP kök nedeni, veri dosyasının konumu |

**Arıza bayrağı hatası.** AI ajanı ayrı süreçtir. Controller arıza sürerken yeniden başlarsa yeni süreç eski arızayı bilmez ve "port sağlıklı" olayı yayınlamaz; ajandaki `rule_confirmed_failure` sürekli `True` kalıyordu. Hata yalıtılmış olarak yeniden üretildi, düzeltme sonrası kayboldu.

- 24 Aralık kaydında bayrak 10:52:15 UTC'den kayıt sonuna kadar `True`. O günün 507 model/kural uyuşmazlığı bununla uyumludur ve **model hatası olarak raporlanmamalıdır**.
- Model girdileri, tahminler, olasılıklar ve ağ kontrolü etkilenmedi. Raporlanan 7 Aralık sonuçları model tahminlerine dayanır.
- **Düzeltme canlı ağda doğrulanmadı.** 27 Aralık'ta denendi, ancak Controller süreci gerçekte yeniden başlamadı (aynı PID, tek başlangıç kaydı). Dayanak yalnızca offline testlerdir.

Denetimden önceki, commit edilmemiş diğer kod değişiklikleriniz korunmuş ve aynı dala aktarılmıştır.

## 5. Test ve doğrulama sonuçları

| Kontrol | Sonuç |
|---|---|
| `tests` + `deneyler/tests` | 327 geçti |
| `ml/tests` | 89 geçti (düzeltme öncesi 87) |
| Yalnızca depodaki dosyalarla (temiz ağaç) | 327 geçti; ML 64 geçti, 25 atlandı, 0 başarısız (önce 20 başarısız) |
| Veri sızıntısı | Hiçbir grup aynı anda eğitim ve testte değil; tekrar eden özellik satırı yok |
| Özellik ve sınıf sırası | Veri seti, model ve meta dosyasında aynı |
| CatBoost yeniden eğitim | LOGO tahminleri ve dağıtılan modelle fark 0,0 |
| Canlı özellik üreticisi | 579/579 pencere eşleşti, 0 uyuşmazlık |

**Yalnızca depodaki dosyalarla atlanan 25 ML testi.** Bunlar başarısız test değildir. Gerekli dosyalar bilinçli olarak git dışında tutulduğu için çalıştırılmazlar; dosyaların bulunduğu geliştirme makinesinde 25'inin tamamı çalışır ve geçer.

| Test dosyası | Atlanan | Eksik dosya | Test edilen |
|---|--:|---|---|
| `test_ai_bridge.py` | 5 | RF modeli | Köprü ve ayrı AI süreci (RF ile) |
| `test_anomaly_integration.py` | 8 | RF modeli | RF ajanının SHADOW entegrasyonu |
| `test_anomaly_agent.py` | 1 | RF modeli | Monitoring zinciriyle gerçek RF tahmini |
| `test_anomaly_agent.py` | 4 | Aşama 9 v3 ham port kayıtları | RF özelliklerinde eğitim/canlı eşitliği |
| `test_anomaly_agent_v4.py` | 4 | `datasets/manual_runs/_raw/*_port.csv` | CatBoost özelliklerinde eğitim/canlı eşitliği |
| `test_streaming_v4_features.py` | 3 | `stage10_ag_duzeyi_v4_ozellikli_aday.csv` | Akış özelliklerinin kayıtlı değerlerle eşitliği |
| **Toplam** | **25** | | |

- **RF modeli (14 test):** `ml/models/anomaly_rf_ext_temporal.joblib`. Joblib dosyası yüklenirken kod çalıştırabildiği için depoya konmaz; `ml/train_final.py` ile üretilir.
- **Ham kayıtlar ve eski aday CSV (11 test):** Boyut nedeniyle yalnızca yereldedir ve yeniden üretilemez.
- **Sonuç:** Canlıda kullanılan CatBoost modeli depodadır ve onu yükleyen testler atlanmaz. Ancak eğitim/canlı özellik eşitliğinin gerçek kayıtlarla doğrulanması yalnızca geliştirme makinesinde tekrarlanabilir.

**Yeniden hesaplanan metrikler (Balanced Accuracy / Macro F1):**

| Model | Leave-One-Group-Out | Leave-One-Day-Out |
|---|---|---|
| CatBoost | 0,959 / 0,965 | 0,965 / 0,971 |
| XGBoost | 0,950 / 0,953 | 0,960 / 0,962 |
| Random Forest | 0,955 / 0,962 | hesaplanmadı |

- CatBoost LOGO için grup bootstrap %95 güven aralığı: **0,907–0,997**. Raporda nokta değerle birlikte verilmelidir.
- Modeller arasındaki fark anlamlı değildir; "CatBoost üstündür" yazılmamalıdır.
- LODO değeri eğitim satırlarının sırasına az da olsa duyarlıdır (CatBoost 0,963–0,965).
- 0,9 eşiği, test grubu dışarıda bırakılarak seçildiğinde de benzer sonuç verdi: kapsama 0,90, cevaplanan pencerelerde BA 0,992.

## 6. LLDP korumasının gerçek kapsamı

8 Aralık 13:06'dan (yerel saat) sonraki günlüklerde 64 Controller duraksaması ve 149 bastırılmış bağlantı silme kaydı var. Bu, belgelerdeki "1 yapay + 1 doğal duraksama" ifadesinden daha geniş bir kullanım gösterir. Ancak bunlar kontrollü deney değildir; her birinde fiziksel arıza olmadığı ayrıca doğrulanmadı.

**Açık konu:** 24 Aralık'ta iki oturumda dört bağlantı birden düştü ve anahtarlar bağlı kaldığı hâlde port trafiği, Controller yeniden başlatılana veya kayıt bitene kadar sıfır göründü. Benzer durum 7 Aralık'taki `v5_fail_load_t1` deneyinde de vardı. Nedeni (GNS3 bağlantılarının durması, elle kapatma veya LLDP gönderiminin kesilmesi) kayıtlardan belirlenemiyor. Koruma bu durumu gerçek arıza sayar; bu beklenen davranıştır.

## 7. Akademik sınırlılıklar

1. **Aşama 8:** 12 deneyin 6'sı başarılı, 6'sı başarısız. Arızasız `normal_t3` deneyinde %64 kayıp var ve nedeni bilinmiyor. Bu sonuçlar raporda gizlenmemelidir.
2. **Kurtarma faydası:** Recovery'siz karşı deney ve paket yakalama yok; nedensel iddia kurulamaz.
3. **Kesinti süresi:** Milisaniyelik değerler Controller iç süresidir. Kullanıcının gördüğü kesinti, LLDP zaman aşımı nedeniyle yaklaşık 10–15 sn'dir (11–14 ping).
4. **Örneklem:** Etkin örnek 579 değil 37 gruptur. NORMAL yalnız 5 gruptan gelir ve 6–7 Aralık'ta hiç NORMAL yoktur.
5. **LOAD–CONGESTION ayrımı** paket boyutuna dayanıyor: tüm özelliklerle dört sınıf BA 0,957, paket boyutu çıkarılınca 0,872. Başka trafik üreticileriyle sınanmadı.
6. **Yük altında FAILURE:** Veri setinde tek deney var; 7 pencere LOAD sanıldı. Sonraki v5 deneyleri karantinadadır ve sonuç olarak kullanılamaz. Yeni deney yapılmadı; gelecek çalışmadır.
7. **Canlı AI testi:** Sınıf başına 1 deney; 47 pencerede 35 doğru, 0 yanlış, 12 UNKNOWN. "%100 doğruluk" yazılmamalı; kapsama (%74,5) birlikte verilmelidir.
8. **Kampüs trafiğinde AI:** Arızada 10 pencerenin 9'u `FAILURE`; ancak arızasız kampüs ping'inde 7 pencerenin 7'si `UNKNOWN`. Model bu trafikle eğitilmedi.
9. **Genellenebilirlik:** Tek topoloji, sanal laboratuvar, elle uygulanan arızalar.

## 8. Son canlı oturum (27 Aralık 2026)

Ayrıntı, tablolar, grafikler ve ham kanıt: [`deneyler/son_canli_dogrulama_20261227/`](deneyler/son_canli_dogrulama_20261227/README.md).

| Deney | Sonuç |
|---|---|
| OVS adı ↔ DPID | Doğrulandı; dört bağlantı port numarasına kadar eşleşti |
| Failover / failback, 3 planlı tekrar | 3/3 başarılı; algılama ort. 12,2 sn, `PATH_ACTIVE` 5,5 ms, 12/150 ping kaybı |
| Arıza sürerken Controller'ı yeniden başlatma | **Gerçekleşmedi**; Controller yeniden başlamadı. Kayıt ek failover tekrarı olarak kullanılır |
| Kampüs failover / failback, 1 deney | Başarılı; algılama 14,5 sn, `PATH_ACTIVE` 50,6 ms, 14/150 ping kaybı ([ayrıntı](deneyler/kampus_entegrasyon/README.md)) |
| Yük altında FAILURE | Yapılmadı; gelecek çalışma |

Canlı deneyler kapatıldı.

## 9. Teslim edilebilirlik

| Alan | Değerlendirme |
|---|---|
| Yazılım | Teslim edilebilir |
| Offline doğrulama ve ML sonuçları | Teslim edilebilir, yeniden üretilebilir |
| Canlı kanıt | Raporlanabilir; tek bağlantı, 4 + 1 (kampüs) döngü, düşük trafik |
| GitHub deposu | Teslim sürümü `main` |
| Akademik rapor | Yazıma başlanabilir |

## 10. Kalan işler

1. **Bitirme raporu:** Sayılar ve sınırlılıklar [`AKADEMIK_RAPOR_SONUCLARI.md`](AKADEMIK_RAPOR_SONUCLARI.md) dosyasından alınmalı.
2. **Yerel klasör:** Yerel `main` GitHub'dakinden farklı bir geçmişe sahiptir; ondan push yapmayın, force-push kullanmayın. `git add .` kullanmayın; ham deney klasörleri git'te izlenmiyor.
3. **Yedek:** Ham kayıtlar yalnızca yereldedir; yedekleri teslim sonrasına kadar saklayın.

Yeni özellik, model, ajan veya deney eklenmeyecektir.
