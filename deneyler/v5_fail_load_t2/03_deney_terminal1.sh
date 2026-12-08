#!/usr/bin/env bash
# TERMİNAL-1: ping + TCP yükü + işaretler (exp_start/ping_start/load_start/load_end/ping_end/exp_end) + izleyici.
# Suspend/Resume işaretlerini Terminal-2 (04_isaretle_terminal2.sh) yazar. GNS3/Controller'a DOKUNMAZ.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"
echo "Deney: $ID"
A1="$(discover 1)" || exit 2; A2="$(discover 2)" || exit 2
CLIENT="$($PY cmd client)"; SERVER="$($PY cmd server)"; PINGC="$($PY cmd ping)"
$PY preflight ${NO_AI:+--no-ai} || { echo "ÖNKONTROL BAŞARISIZ — deney BAŞLATILMADI."; exit 1; }
[ -e "$STOP_FILE" ] && { echo "HATA: $STOP_FILE var"; exit 2; }
$PY baseline || { echo "HATA: baseline kaydedilemedi — deney BAŞLATILMADI."; exit 1; }   # olay dosyası konumu + UTC başlangıç (eski olaylar sonuçlara girmez)
rm -f "$PING_FILE" "$TRAFFIC_FILE" "$RX_FILE"
cp runtime/state.json "$TMPD/${ID}_state_before.json"
PIDS=""
abort() {
    echo; echo "!!! İPTAL: işlemler durduruluyor (yalnız bu deneyin ping/nc süreçleri)"
    docker exec "$A1" pkill -x ping 2>/dev/null; docker exec "$A1" pkill -x nc 2>/dev/null; docker exec "$A2" pkill -x nc 2>/dev/null
    [ -n "$PIDS" ] && kill $PIDS 2>/dev/null
    $PY run-state aborted >/dev/null 2>&1
    $R mark "$ID" note --note "ABORTED_BY_OPERATOR" >/dev/null 2>&1
    echo '{"reason":"operator_abort"}' > "datasets/manual_runs/$ID/QUARANTINE.json"
    touch "$STOP_FILE"; exit 130
}
trap abort INT TERM
echo; echo "=== BAŞLIYOR — Terminal-2'de 04_isaretle_terminal2.sh çalışıyor olmalı ==="
$PY run-state running || { echo "HATA: run_state running yapılamadı — deney BAŞLATILMADI."; exit 1; }
$R mark "$ID" exp_start | tail -1
$PY watch & WATCH=$!; PIDS="$WATCH"
# alıcı (A2) — gerçek alınan bayt: nc | wc -c
docker exec "$A2" sh -c "rm -f /tmp/v5t2_received_bytes.txt; $SERVER" & RXPID=$!; PIDS="$PIDS $RXPID"
sleep 2
docker exec "$A2" sh -c "netstat -ltn 2>/dev/null | grep -q ':5001 '" || { echo "HATA: A2 5001 portunu dinlemiyor"; abort; }
$R mark "$ID" ping_start | tail -1
docker exec "$A1" sh -c "$PINGC" > "$PING_FILE" 2>&1 & PINGPID=$!; PIDS="$PIDS $PINGPID"
echo "ping başladı ($PINGC). Yük ${LOAD_AFTER:-10} sn sonra başlayacak…"
sleep 10
$R mark "$ID" load_start | tail -1
docker exec "$A1" sh -c "$CLIENT" > "$TRAFFIC_FILE" 2>&1 & TXPID=$!; PIDS="$PIDS $TXPID"
echo "TCP yükü başladı (≈220 sn). Terminal-2 ping≈30'da sizi uyaracak."
wait $TXPID; TXRC=$?; $R mark "$ID" load_end | tail -1
echo "TCP yükü bitti; ping sürüyor (kuyruk gözlemi)…"
wait $PINGPID; PINGRC=$?; $R mark "$ID" ping_end | tail -1
wait $RXPID; RXRC=$?
$R mark "$ID" exp_end | tail -1
sleep 6; touch "$STOP_FILE"        # port CSV toplamasını durdurur (Controller açık kalır)
docker exec "$A2" cat /tmp/v5t2_received_bytes.txt > "$RX_FILE" 2>/dev/null; CATRC=$?
RXVAL="$(tr -dc '0-9' < "$RX_FILE" 2>/dev/null)"
[ "$CATRC" = 0 ] && [ -n "$RXVAL" ] || echo "!!! UYARI: alıcı bayt sayısı OKUNAMADI (cat rc=$CATRC) — sonuç finalize edilemez/karantina olur."
cp runtime/state.json "$TMPD/${ID}_state_after.json"
kill $WATCH 2>/dev/null
echo "çıkış kodları: ping=$PINGRC tcp_gönderici=$TXRC tcp_alıcı=$RXRC"
$PY run-state completed --ping-rc "${PINGRC:-255}" --client-rc "${TXRC:-255}" --server-rc "${RXRC:-255}" --rx-read-rc "${CATRC:-255}" \
    || echo "!!! UYARI: run_state 'completed' yazılamadı — 05_sonuc.sh finalize etmeyecek."
echo; echo "Alıcı bayt (A2 wc -c): $(cat "$RX_FILE" 2>/dev/null)"
echo "Ham toplama durduruldu ($STOP_FILE). Şimdi:  deneyler/v5_fail_load_t2/05_sonuc.sh"
