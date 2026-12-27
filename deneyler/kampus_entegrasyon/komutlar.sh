# Kampüs - SDN entegrasyonu doğrulama komutları. Operatör elle çalıştırır:
#   cd ~/smart-sdn-gns3 && source deneyler/kampus_entegrasyon/komutlar.sh
# Topolojiyi değiştirmez; yalnızca `controller_yeniden` Controller sürecini kapatıp açar.
_ctl(){ pgrep -f 'osken-manager.*sdn_controller' | paste -sd' '; }
_kap(){ docker ps --format '{{.Names}}' | grep "^GNS3\.$1\." | head -n 1; }
oturum(){
  SESSION=$(cat runtime/son_oturum.txt); AILOG=logs/ai_predictions_v4_$SESSION.jsonl
  export SDN_AI_AGENT=shadow SDN_EVENT_LOG=1 SDN_EVENT_EXPERIMENT=$SESSION
  export SDN_EVENT_LOG_PATH=datasets/manual_runs/_raw/$SESSION.events.jsonl
}
durum(){ python3 -c "import json;s=json.load(open('runtime/state.json'));print('switch',len(s['switches']),'baglanti',s['topology']['edge_count'],'arizali',len(s['failed_links']),'host',len(s['recovery']['hosts']))"; }
bayrak(){ tail -n "${1:-3}" "$AILOG" | python3 -c "import sys,json;[print(r['window_start_utc'],r['predicted_label'],r['status'],'bayrak=',r['rule_confirmed_failure']) for r in map(json.loads,sys.stdin)]"; }
controller_yeniden(){
  local eski yeni i; eski=$(_ctl); echo "Eski PID: ${eski:-yok}"
  [ -n "$eski" ] && kill $eski
  for i in $(seq 40); do [ -z "$(_ctl)" ] && break; sleep 0.5; done
  [ -n "$(_ctl)" ] && { echo "HATA: Controller kapanmadi (PID $(_ctl)); DEVAM ETMEYIN"; return 1; }
  echo "ent_$(date -u +%Y%m%dT%H%M%SZ)" > runtime/son_oturum.txt; oturum
  ./start_sdn.sh; yeni=$(_ctl)
  if [ -n "$yeni" ] && [ "$yeni" != "$eski" ]; then echo "YENIDEN BASLADI: eski=${eski:-yok} yeni=$yeni oturum=$SESSION"
  else echo "HATA: yeni Controller yok; DEVAM ETMEYIN"; return 1; fi
}
_mark(){ python3 -m utils.experiment_record mark "$ID" "$1"; }
_adim(){ read -r -p "$1 [ENTER]" _; }
_sayac(){ # OVS port sayaçları (salt okunur): kampüs ucu eth7, ana yol ve alternatif yol
  local o p c; for o in "1 eth7" "2 eth7" "1 eth1" "1 eth5" "2 eth5"; do set -- $o; c=$(_kap "OpenvSwitch-$1")
    printf '%s %s OVS-%s %s ' "$ASAMA" "$(date -u +%FT%TZ)" "$1" "$2"; docker exec "$c" ovs-vsctl get Interface "$2" statistics; done >> "$SAY"; }
kampus_failover(){ # WEB-SERVER (VLAN 50) -> ROUTER-1 -> ADMIN-PC1 (VLAN 10); her yön OVS-1/OVS-2'den geçer
  local w P pid; oturum; w=$(_kap WEB-SERVER); [ -n "$w" ] || { echo "WEB-SERVER calismiyor"; return 1; }
  docker exec "$w" ping -c 2 10.10.10.11 >/dev/null || { echo "ADMIN-PC1 yanit vermiyor; deney baslatilmadi"; return 1; }
  export ID=${SESSION}_kampus_failover_t1; P=datasets/manual_runs/$ID.ping_ham.txt; SAY=datasets/manual_runs/$ID.port_sayaclari.txt
  python3 -m utils.experiment_record init "$ID" --type FAILURE || return 1
  _mark exp_start; ASAMA=basla _sayac; _mark ping_start
  docker exec "$w" ping -i 1 -c 150 10.10.10.11 > "$P" 2>&1 & pid=$!
  echo "30 sn normal olcum..."; sleep 30; ASAMA=normal_son _sayac
  _adim "1) OVS-1 <-> OVS-2 baglantisini bulun, hazir olunca"; _mark suspend_before
  _adim "2) SIMDI SUSPEND edin, bitince"; _mark suspend_after
  echo "40 sn ariza olcumu..."; sleep 20; ASAMA=ariza_bas _sayac; sleep 20; ASAMA=ariza_son _sayac; durum; bayrak 2
  _adim "3) Resume icin hazir olunca"; _mark resume_before
  _adim "4) SIMDI RESUME edin, bitince"; _mark resume_after
  echo "Ping'in bitmesi bekleniyor..."; wait $pid; ASAMA=bitis _sayac; _mark ping_end; _mark exp_end
  python3 -m utils.experiment_record ping-ingest "$ID" "$P"
  python3 -m utils.experiment_record attach "$ID" --kind state_snapshot runtime/state.json
  echo "=== SONUC kampus ==="; durum; bayrak 3; tail -n 3 "$P"
}
[ -f runtime/son_oturum.txt ] && oturum
