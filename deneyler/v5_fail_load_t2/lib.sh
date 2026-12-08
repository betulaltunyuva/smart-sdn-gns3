# v5_fail_load_t2 ortak kütüphane (source edilir). Deney kimliği HER ZAMAN oturum dosyasından okunur; boşsa betik DURUR.
set -u
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$D/../.." && pwd)"
cd "$ROOT" || { echo "HATA: proje kökü yok: $ROOT" >&2; exit 2; }
PY="python3 $D/v5t2.py"
ID="$($PY id)" || { echo "HATA: deney kimliği okunamadı (önce 01_hazirla.sh)." >&2; exit 2; }
[ -n "$ID" ] || { echo "HATA: deney kimliği BOŞ — durduruldu." >&2; exit 2; }
R="python3 -m utils.experiment_record"
TMPD=/tmp
PING_FILE="$TMPD/${ID}_ping.txt"
TRAFFIC_FILE="$TMPD/${ID}_traffic.txt"
RX_FILE="$TMPD/${ID}_received_bytes.txt"
STOP_FILE="$TMPD/${ID}.STOP"
discover() {   # discover <1|2> -> container adı (A1/A2 ortamı verilmişse onu kullanır)
    local var="A$1"
    if [ -n "${!var:-}" ]; then echo "${!var}"; return; fi
    local n; n=$(docker ps --format '{{.Names}}' | grep -E "AlpineLinux-$1(\.|$)" || true)
    [ "$(echo "$n" | grep -c .)" = 1 ] || { echo "HATA: AlpineLinux-$1 container'ı tek bulunamadı (docker ps)" >&2; return 1; }
    echo "$n"
}
