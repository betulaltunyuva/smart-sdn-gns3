# CatBoost v4 SHADOW — gerçek GNS3 canlı doğrulama kitapçığı

Model: `ml/models/catboost_v4.cbm` (+ `catboost_v4.meta.json`, `catboost_v4.shadow.json`; eşik 0,9 (`catboost_v4.shadow.json`) → güven altındaysa `UNKNOWN`; `model_label` ham tahmini yine kaydeder).
Ajan yalnızca gözlem alır; Controller/Routing/Recovery'ye hiçbir şey göndermez. Gerçek etiket **yalnız deney işaretlerinden**
(`marks.jsonl` → `plan-annotations`) gelir; model çıktısı etiket olarak kullanılmaz.

Önkoşul: GNS3 projesi açık, 4 OVS + 2 Alpine çalışıyor. Her terminalde proje kökü: `cd ~/smart-sdn-gns3`.

## 0. Oturum değişkenleri (her terminalde bir kez)
```bash
export SESSION=v4live_$(date -u +%Y%m%dT%H%M%SZ)
echo $SESSION          # not al; aşağıdaki her terminalde AYNI değer kullanılmalı (export SESSION=...)
export SUF=f281cd99-94ce-4bb7-aa2f-347e96ba6b32
export A1=GNS3.AlpineLinux-1.$SUF A2=GNS3.AlpineLinux-2.$SUF
export OVS1=GNS3.OpenvSwitch-1.$SUF
```

## 1. Terminal-1: CatBoost SHADOW AI Agent (önce bu)
```bash
cd ~/smart-sdn-gns3
SDN_AI_LOG=logs/ai_predictions_v4_$SESSION.jsonl ./start_ai_agent.sh --model-kind catboost_v4 --model ml/models/catboost_v4.cbm
```
Beklenen log: `[AI] SHADOW süreci hazır soket=.../runtime/ai_events.sock`. `AI Agent etkinleşmedi` / `başlatılamadı` görürseniz DURUN, bana log'u gösterin.
(RF ajanı ve `logs/ai_predictions.jsonl` dosyası bu süreçle karışmaz; RF'i aynı anda çalıştırmayın — aynı soketi paylaşırlar.)

## 2. Terminal-2: Controller (SHADOW köprüsü + olay günlüğü; DATASET AÇILMAZ)
```bash
cd ~/smart-sdn-gns3
pgrep -af "osken-manager.*sdn_controller" || echo "controller yok (iyi)"   # varsa önce bilinçli olarak kapatın
export SDN_AI_AGENT=shadow
export SDN_EVENT_LOG=1 SDN_EVENT_EXPERIMENT=$SESSION
export SDN_EVENT_LOG_PATH=datasets/manual_runs/_raw/$SESSION.events.jsonl
./start_sdn.sh
python3 -m utils.experiment_record check-controller      # SDN_AI_AGENT=shadow ve SDN_EVENT_* görünmeli
tail -f logs/controller.log | grep --line-buffered -E "\[AI\]|LINK_FAILURE|RECOVERY|FAILBACK|PATH_ACTIVE"
```
Controller `[AI] SHADOW köprüsü etkin` yazmalı. Ajan Terminal-1'de `[AI-v4] PREDICTION ...` satırları basmaya başlar.
**Isınma:** ilk ~40 sn (6 geçmiş pencere) `status=unavailable reason=gecmis_penceresi_yetersiz` → `UNKNOWN` beklenen davranıştır;
NORMAL testine başlamadan önce ≥60 sn bekleyin.

## 3. Tahmin izleme (Terminal-3)
```bash
cd ~/smart-sdn-gns3
tail -f logs/ai_predictions_v4_$SESSION.jsonl | python3 -c '
import sys,json
for l in sys.stdin:
    r=json.loads(l); p=r.get("probabilities") or {}
    print(r["window_start_utc"], r["predicted_label"], r["status"], r["assessment"], "ms=",r["inference_ms"],
          {k:round(v,2) for k,v in p.items()}, r["reason"])'
```
JSONL alanları: `window_start_utc, predicted_label, model_label, confidence, probabilities{4 sınıf}, status, reason, assessment,
rule_confirmed_failure, model_agrees_with_rule, inference_ms, history_complete, mode=SHADOW, advisory_only=true`.

## 4. Ortak deney iskeleti (her deney için; ID'yi değiştirin)
```bash
export ID=${SESSION}_normal_1                       # _load_1, _congestion_1, _failure_1
python3 -m utils.experiment_record init $ID --type NORMAL      # LOAD | CONGESTION | FAILURE
python3 -m utils.experiment_record mark $ID exp_start
(docker exec $A1 ping -i 1 -c 120 10.0.0.102 > /tmp/${ID}_ping.txt 2>&1 &) ; python3 -m utils.experiment_record mark $ID ping_start
#  ... türe özgü adımlar (aşağıda) ...
python3 -m utils.experiment_record mark $ID ping_end
python3 -m utils.experiment_record mark $ID exp_end
python3 -m utils.experiment_record ping-ingest $ID /tmp/${ID}_ping.txt
python3 -m utils.experiment_record plan-annotations $ID      # gerçek etiket aralığı (işaretlerden)
python3 ml/live_shadow_report.py $ID --jsonl logs/ai_predictions_v4_$SESSION.jsonl \
        --events datasets/manual_runs/_raw/$SESSION.events.jsonl
```
Rapor: `ml/results/live_v4/$ID/{predictions.jsonl,report.json,report.txt}` (her deney ayrı dosya). Ping süresi deneyden uzunsa
`ping_end` öncesi `docker exec $A1 pkill ping` ile kesin.

## 5. NORMAL
Hiçbir müdahale yok (yalnız 1 pps ping). İskeletteki adımlarda araya şunu koyun: `sleep 90`. Beklenti: etiketli pencereler NORMAL.
Tüm NORMAL pencerelerde `LOAD/CONGESTION/FAILURE` görürseniz yanlış alarm oranı raporda çıkar.

## 6. LOAD (TCP, 2 Mbps hedef, 60 sn; tc YOK)
```bash
python3 -m utils.experiment_record init $ID --type LOAD
# ... exp_start, ping_start (iskelet), sonra ~20 sn bekleyin
docker exec $A2 sh -c "timeout 90 nc -l -p 5001 > /dev/null" &
python3 -m utils.experiment_record mark $ID load_start
docker exec $A1 sh -c "timeout 60 sh -c 'while :; do head -c 25000 /dev/zero; sleep 0.1; done' | nc -w 5 10.0.0.102 5001"
python3 -m utils.experiment_record mark $ID load_end
python3 -m utils.experiment_record traffic-record $ID --generator nc --command-client "head -c 25000 /dev/zero; sleep 0.1 | nc 10.0.0.102 5001" --target-mbps 2
sleep 25      # son ölçüm; sonra iskeletin ping_end/exp_end adımları
docker exec $A2 pkill -x nc; true
```

## 7. CONGESTION (AYNI trafik + OVS-1 eth1 bant sınırı 1 Mbit; OVS-1↔OVS-2 ISL)
```bash
sudo -v                                               # sudo bileti
python3 -m utils.experiment_record init $ID --type CONGESTION
# ... exp_start, ping_start, ~20 sn bekleyin
export OPID=$(docker inspect -f '{{.State.Pid}}' $OVS1)
docker exec $A2 sh -c "timeout 90 nc -l -p 5001 > /dev/null" &
python3 -m utils.experiment_record mark $ID load_start
python3 -m utils.experiment_record mark $ID tc_apply_before
sudo nsenter -t $OPID -n tc qdisc add dev eth1 root handle 1: prio bands 3 priomap 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2 2
sudo nsenter -t $OPID -n tc filter add dev eth1 parent 1: protocol 0x88cc prio 1 u32 match u32 0 0 flowid 1:1
sudo nsenter -t $OPID -n tc qdisc add dev eth1 parent 1:3 handle 30: tbf rate 1000kbit burst 15kb latency 50ms
python3 -m utils.experiment_record mark $ID tc_apply_after
python3 -m utils.experiment_record tc-record $ID --rate-kbit 1000
docker exec $A1 sh -c "timeout 60 sh -c 'while :; do head -c 25000 /dev/zero; sleep 0.1; done' | nc -w 5 10.0.0.102 5001"
sudo nsenter -t $OPID -n tc -s qdisc show dev eth1 > /tmp/${ID}_tc.txt      # 'dropped N' > 0 olmalı (kanıt)
python3 -m utils.experiment_record attach $ID --kind tc_after /tmp/${ID}_tc.txt
python3 -m utils.experiment_record mark $ID tc_clear_before
sudo nsenter -t $OPID -n tc qdisc del dev eth1 root
python3 -m utils.experiment_record mark $ID tc_clear_after
python3 -m utils.experiment_record mark $ID load_end
sudo nsenter -t $OPID -n tc qdisc show dev eth1       # temiz olmalı (yalnız varsayılan qdisc)
sleep 25 ; docker exec $A2 pkill -x nc; true
```
**Güvenlik:** sorun olursa her zaman `sudo nsenter -t $OPID -n tc qdisc del dev eth1 root`. `plan-annotations` yalnız
load+tc örtüşen aralığı CONGESTION sayar.

## 8. FAILURE (OVS-1 ↔ OVS-2: GNS3'te OVS-1 eth1 ↔ OVS-2 eth0 bağlantısı = "L2")
Trafik gerekmez; yalnızca ping (A1→A2 yolu bu ISL üzerindeyse Recovery de gözlenir).
```bash
python3 -m utils.experiment_record init $ID --type FAILURE
# ... exp_start, ping_start, ~30 sn bekleyin
python3 -m utils.experiment_record mark $ID suspend_before
#  >>> GNS3: OVS-1 ↔ OVS-2 bağlantısına sağ tık → "Suspend" <<<
python3 -m utils.experiment_record mark $ID suspend_after
sleep 30          # arızalı pencere; Terminal-2'de LINK_FAILURE / PATH_ACTIVE izleyin
python3 -m utils.experiment_record mark $ID resume_before
#  >>> GNS3: aynı bağlantı → "Resume" <<<
python3 -m utils.experiment_record mark $ID resume_after
sleep 60          # Recovery/Failback (≈10 sn kararlılık + bekleme) tamamlansın; iskeletin ping_end/exp_end adımları
python3 -m utils.experiment_record attach $ID --kind state_snapshot runtime/state.json
```
Recovery/Failback doğrulaması: `report.txt` içindeki "Controller olayları" (LINK_DOWN/LINK_FAILURE → ALTERNATIVE_PATH → LINK_UP/
PORT_RECOVERED) + `logs/controller.log` içinde `PATH_ACTIVE` ve failback satırları + `failed_links` boşalması
(`python3 -c "import json;print(json.load(open('runtime/state.json')).get('failed_links'))"`). Rapor ayrıca
`rule_confirmed_failure` penceresi ve model/kural uyuşmazlığını sayar (model FAILURE derken kural onaylamıyorsa
`FAILURE_SUSPECTED_UNCONFIRMED`).

## 9. SHADOW güvenlik kontrolleri (test bitince)
```bash
grep -c "Traceback" logs/controller.log                    # yeni test boyunca artmamalı (öncesiyle karşılaştırın)
python3 -m utils.experiment_record check-controller        # SDN_AI_AGENT=shadow (karar-değiştirici ortam değişkeni yok)
ls -l logs/ai_predictions.jsonl ml/models/                 # RF dosyası ve model dosyaları yerinde, değişmemiş
sha256sum ml/models/catboost_v4.cbm                        # 8e402c11...efb4 (meta.json ile aynı olmalı)
```
Bitirmek: Terminal-1'de Ctrl-C (özet satırı: alınan/reddedilen/tahmin/hata); Controller'a dokunmayın/ihtiyaç halinde bilinçli kapatın.
