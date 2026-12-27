# Son canlı doğrulama planı

**Durum: uygulandı ve kapatıldı (27 Aralık 2026).** A ve B tamamlandı. C'de Controller gerçekte yeniden başlamadığı için hedef doğrulanmadı. D yapılmadı (gelecek çalışma). Sonuçlar: [`son_canli_dogrulama_20261227/`](son_canli_dogrulama_20261227/README.md). Aşağıdaki metin planın özgün hâlidir.
Bu kayıtlar rapor kanıtıdır; 579 gözlemli veri setine eklenmez, model yeniden eğitilmez.

| Sıra | Deney | Tekrar | Gereklilik | Yanıtladığı soru |
|:-:|---|:-:|---|---|
| A | OVS adı ↔ DPID okuma | 1 | Önerilir | Şekil ve tablolardaki OVS adları doğru mu? |
| B | Failover / failback | 3 | Önerilir | Son kod sürümü arızayı algılayıp eski yola dönüyor mu? |
| C | Arıza sürerken Controller'ı yeniden başlatma | 1 | Önerilir | Düzeltilen arıza bayrağı temizleniyor mu? |
| D | Yük altında FAILURE | 1–3 | İsteğe bağlı | Modelin en zayıf olduğu durum |

**Recovery açık/kapalı karşılaştırması plana alınmadı.** Controller'da Recovery'yi kapatan bir ayar yok; kod değişikliği gerekir. Raporda "kurtarma faydası ölçülmedi" sınırlılığı kalır.

## 0. Başlamadan önce
1. VM'i ve GNS3 projesini açın; 4 OVS, 2 Alpine çalışsın. Dört omurga bağlantısının da Suspend durumunda **olmadığını** kontrol edin.
2. Ağır programları kapatın. Oturum boyunca VM'i duraklatmayın, durumunu kaydetmeyin.
3. Eski Controller veya AI süreci kalmış mı bakın; varsa kendiniz kapatın:
   ```bash
   pgrep -af "osken-manager|run_ai_agent"
   ```

## 1. Oturumu başlatma
**Terminal 1 – oturum adı ve AI Agent (SHADOW):**
```bash
cd ~/smart-sdn-gns3
date -u +son_%Y%m%dT%H%M%SZ > runtime/son_oturum.txt
export SESSION=$(cat runtime/son_oturum.txt); echo $SESSION
SDN_AI_LOG=logs/ai_predictions_v4_$SESSION.jsonl ./start_ai_agent.sh --model-kind catboost_v4
```
**Terminal 2 – Controller** (C deneyinde aynı terminal kullanılacak, kapatmayın):
```bash
cd ~/smart-sdn-gns3; export SESSION=$(cat runtime/son_oturum.txt)
export SDN_AI_AGENT=shadow SDN_EVENT_LOG=1 SDN_EVENT_EXPERIMENT=$SESSION
export SDN_EVENT_LOG_PATH=datasets/manual_runs/_raw/$SESSION.events.jsonl
./start_sdn.sh
```
**Terminal 3 – deney komutları:**
```bash
cd ~/smart-sdn-gns3; export SESSION=$(cat runtime/son_oturum.txt)
export A1=$(docker ps --format '{{.Names}}' | grep '^GNS3.AlpineLinux-1\.')
export AILOG=logs/ai_predictions_v4_$SESSION.jsonl EV=datasets/manual_runs/_raw/$SESSION.events.jsonl
mark(){ python3 -m utils.experiment_record mark "$ID" "$1"; }
adim(){ read -r -p "$1 [ENTER]" _; }
durum(){ python3 -c "import json;s=json.load(open('runtime/state.json'));print('switch',len(s['switches']),'baglanti',s['topology']['edge_count'],'arizali',len(s['failed_links']))"; }
bayrak(){ tail -n ${1:-3} $AILOG | python3 -c "import sys,json;[print(r['window_start_utc'],r['predicted_label'],r['status'],'bayrak=',r['rule_confirmed_failure']) for r in map(json.loads,sys.stdin)]"; }
```
En az **100 sn** bekleyin. **Devam koşulu:** `durum` → `switch 4 baglanti 4 arizali 0`; `docker exec $A1 ping -c 3 10.0.0.102` kayıpsız; `bayrak` → `bayrak= False`.

## 2. Deney A – OVS adı ↔ DPID (salt okunur)
```bash
for c in $(docker ps --format '{{.Names}}' | grep '^GNS3.OpenvSwitch-' | sort); do
  echo "$c $(docker exec $c ovs-vsctl get bridge br0 datapath_id)"; done | tee datasets/manual_runs/${SESSION}_ovs_dpid.txt
```
Beklenen (doğrulanacak): OVS-1 `…8f46`, OVS-2 `…3841`, OVS-3 `…ae4b`, OVS-4 `…c544`.

## 3. Deney B – Failover / failback (3 kez)
Bağlantı: GNS3'te **OpenvSwitch-1 ↔ OpenvSwitch-2**. Her tekrarda yalnızca `N` değişir (1, 2, 3).
```bash
N=1; export ID=${SESSION}_failover_t$N
python3 -m utils.experiment_record init $ID --type FAILURE && mark exp_start
docker exec $A1 ping -i 1 -c 150 10.0.0.102 > /tmp/${ID}_ping.txt 2>&1 & PINGPID=$!
mark ping_start; sleep 30
adim "Suspend icin hazir olun"; mark suspend_before
adim "Simdi SUSPEND edin, bitince"; mark suspend_after; sleep 40; durum
adim "Resume icin hazir olun"; mark resume_before
adim "Simdi RESUME edin, bitince"; mark resume_after
wait $PINGPID; mark ping_end; mark exp_end; durum; bayrak
python3 -m utils.experiment_record ping-ingest $ID /tmp/${ID}_ping.txt
python3 -m utils.experiment_record attach $ID --kind state_snapshot runtime/state.json
ml/.venv/bin/python ml/live_shadow_report.py $ID --jsonl $AILOG --events $EV
```
**Başarı ölçütü:** olay sırası `LINK_DOWN → LINK_FAILURE → PATH_ACTIVE → LINK_UP → FAILBACK_COMPLETE`; ping kesintiden sonra yeniden yanıt alıyor; sonunda `baglanti 4 arizali 0` ve `bayrak= False`.
**Yazılacak değerler:** `suspend_after → LINK_DOWN` süresi, `LINK_DOWN → PATH_ACTIVE` süresi, kayıp ping sayısı, `LINK_UP → FAILBACK_COMPLETE` süresi. Üç tekrarın hepsi raporlanır; başarısız olan silinmez.
Tekrarlar arasında `durum` 4 bağlantı gösterdikten sonra en az 60 sn bekleyin.

## 4. Deney C – Arıza sürerken Controller'ı yeniden başlatma
AI Agent (Terminal 1) **açık kalmalı**.
1. Terminal 3:
   ```bash
   export ID=${SESSION}_restart_t1; python3 -m utils.experiment_record init $ID --type FAILURE && mark exp_start
   adim "Hazir olun"; mark suspend_before; adim "OVS-1 <-> OVS-2 SUSPEND edin, bitince"; mark suspend_after
   sleep 30; durum; bayrak
   ```
   Beklenen: `baglanti 3`, `bayrak= True`.
2. Terminal 2: `pgrep -af osken-manager` ile PID'yi bulun, `kill <PID>` ile kapatın, süreç bitince `./start_sdn.sh` çalıştırın.
3. 60 sn sonra Terminal 3: `durum; bayrak`. Beklenen: `baglanti 3`; bayrak hâlâ `True`, çünkü bağlantı gerçekten kesik.
4. Terminal 3:
   ```bash
   adim "Hazir olun"; mark resume_before; adim "RESUME edin, bitince"; mark resume_after
   sleep 40; durum; bayrak 10; mark exp_end
   ```

**Başarı ölçütü:** `baglanti 4` ve bayrak `True → False` geçiyor. Eski kodda `True` kalıyordu.
Yeni Controller önceki kurtarma oturumunu bilmediği için burada `FAILBACK_COMPLETE` beklenmez.

## 5. Deney D – Yük altında FAILURE (isteğe bağlı)
Hazır betikler kullanılır: `deneyler/v5_fail_load_t2/KOMUTLAR.md`. Kendi Controller ortamını gerektirdiği için **ayrı bir oturumda** ve `01_hazirla.sh --yeni` ile üretilen yeni kimlikle yapılır. Betiğin hükmü `QUARANTINE` ise sonuç raporda başarı olarak kullanılmaz.

## 6. Deneyi durdurma koşulları
- Suspend dışında bir bağlantı düşerse veya `durum` beklenmedik biçimde `baglanti 0` gösterirse,
- `switch` sayısı 4'ün altına inerse,
- Ping, Resume'dan 60 sn sonra hâlâ yanıt almıyorsa.

Bu durumda bağlantıyı Resume edin, yeni Suspend yapmayın. Controller'ı yeniden başlatmadan **önce** kanıtı saklayın:
```bash
cp runtime/state.json datasets/manual_runs/${SESSION}_sorun_state.json; tail -n 3000 logs/controller.log > datasets/manual_runs/${SESSION}_sorun_controller.txt
```

## 7. Kapatma sırası
1. Tüm bağlantılar Resume, `durum` → `baglanti 4 arizali 0`.
2. AI Agent (Ctrl-C), ardından Controller (`kill <PID>`).
3. **En son** GNS3. GNS3 önce kapatılırsa kayda dört sahte bağlantı kopması girebilir.

Sonra oturum adını (`cat runtime/son_oturum.txt`) iletin; kayıtlar çevrimdışı analiz edilip rapor tabloları hazırlanır.
