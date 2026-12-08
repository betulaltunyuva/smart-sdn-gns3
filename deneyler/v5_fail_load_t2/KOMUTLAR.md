# v5_fail_load_t2 — yük altında FAILURE (OVS-1 ↔ OVS-2) — kopyala-yapıştır kılavuzu

Deney kimliği betikler tarafından **otomatik** üretilir ve `runtime/v5_fail_load_t2.session` dosyasında tutulur; iki terminal de aynı dosyadan okur,
değişken tanımlamanız gerekmez (boşsa betik durur). GNS3/Controller/Agent'ı **siz** başlatırsınız; betikler yalnızca kaydeder/doğrular.

## 0. Hazırlık (bir kez)
```bash
cd ~/smart-sdn-gns3
deneyler/v5_fail_load_t2/00_cevrimdisi_test.sh  # 44 çevrimdışı test → "OK" olmalı (hiçbir süreç/trafik başlatmaz)
deneyler/v5_fail_load_t2/01_hazirla.sh --yeni   # YENİ kimlik + kayıt klasörü + controller_env.sh (önceki deney karantina/finalized/aborted değilse REDDEDER)
```
**Kimlik tek kullanımlıktır.** `03` başlarken kimliği `run_state.json` ile talep eder (claimed→running→completed→finalized|aborted). Talep edilmiş/işaretli/finalize
edilmiş/karantinadaki kimlik `02/03` tarafından reddedilir; yarım kalan deneyin kayıtları yeni deneyle karışmaz.
**AI Agent terminali (CatBoost SHADOW):**
```bash
cd ~/smart-sdn-gns3 && source runtime/v5_fail_load_t2.controller_env.sh && ./start_ai_agent.sh --model-kind catboost_v4 --model ml/models/catboost_v4.cbm
```
**Controller (çalışan eski Controller'ı önce bilinçli kapatın; kimliksiz eski Controller deneyi geçersiz kılar):**
```bash
cd ~/smart-sdn-gns3
pgrep -af osken-manager            # varsa: kill <PID>   (siz karar verin)
source runtime/v5_fail_load_t2.controller_env.sh
./start_sdn.sh
```
En az **100 sn** bekleyin (kararlılık kapısı), sonra:
```bash
deneyler/v5_fail_load_t2/02_onkontrol.sh        # 4 switch, 4 bağlantı, 2 host, ping, Controller env, ham kayıtlar, AI günlüğü → "HAZIR" demeli
```

## 1. Deney (iki terminal)
**Terminal-2 (önce başlatın; bekler):**
```bash
cd ~/smart-sdn-gns3 && deneyler/v5_fail_load_t2/04_isaretle_terminal2.sh
```
**Terminal-1:**
```bash
cd ~/smart-sdn-gns3 && deneyler/v5_fail_load_t2/03_deney_terminal1.sh
```
Zaman çizelgesi (ping_start = 0 sn): yük 10. sn'de başlar (220 sn) → **30. sn: Suspend** → **suspend_after'dan 30 sn sonra: Resume** → yük ≈230. sn'de biter → ping 270. sn'de biter.

Terminal-2 sizi yönlendirir (ENTER'a bastığınız anda damgalanır; GNS3'te işlemi siz yaparsınız):
1. `Suspend için kalan` geri sayımı 0 olunca "ŞİMDİ" → **ENTER** (suspend_before) → GNS3'te OVS-1 ↔ OVS-2 bağlantısına **Suspend** → işlem bitince **ENTER** (suspend_after)
2. 30 sn geri sayım → "ŞİMDİ" → **ENTER** (resume_before) → GNS3'te **Resume** → bitince **ENTER** (resume_after)

Ctrl-C (Terminal-1): ping/nc süreçlerini durdurur, deneyi karantinaya alır.

## 2. Sonuç
Terminal-1 "Ham toplama durduruldu … Şimdi: 05_sonuc.sh" yazmadan ve `çıkış kodları: ping=0 …` satırını görmeden **çalıştırmayın**.
```bash
deneyler/v5_fail_load_t2/05_sonuc.sh            # deney bitmemişse finalize'ı REDDEDER (hiçbir dosya yazmaz); bittiyse bir kez finalize eder; tekrar çalıştırılabilir
```
Finalize kapısı: durum=completed, 10 işaret, STOP dosyası, tam ping özeti, alıcı bayt dosyası, state before/after, ham port/olay/telemetri dosyaları ve ping/alıcı/gönderici
çıkış kodları. Biri eksikse "REDDEDİLDİ" + neden yazar.
Çıktı: PASS/WARN/FAIL listesi + CatBoost özeti + **HÜKÜM (CANDIDATE | QUARANTINE)**. Dosyalar: `datasets/stage10_v5_candidate/<ID>/{analysis.json,windows.csv,annotations_v5_fail_load_t2.csv (yalnız CANDIDATE)}`.
Mevcut 579 gözlemli veri setine ve eski aday dosyalarına dokunulmaz.
