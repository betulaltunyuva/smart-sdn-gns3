#!/usr/bin/env bash
# Deney sonrası: kayıt tamamlama (ping-ingest/attach/slice/topology/finalize) + otomatik doğrulama + güvenilir FAILURE pencereleri.
# Güvenli: tekrar çalıştırılabilir; mevcut 579 gözlemli veri setine DOKUNMAZ (aday dosyalar datasets/stage10_v5_candidate/<ID>/).
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"
echo "Deney: $ID"
echo "--- kayıt tamamlama (deney bitmemişse REDDEDİLİR; hiçbir dosya yazılmaz) ---"
$PY finalize-record "$@" || { echo; echo "05_sonuc.sh DURDU: finalize yapılmadı. Terminal-1'in 'Ham toplama durduruldu' mesajını görmeden çalıştırmayın."; exit 3; }
echo "--- otomatik doğrulama ---"; $PY analyze
RC=$?
echo; echo "Ayrıntı: datasets/stage10_v5_candidate/$ID/analysis.json , windows.csv"
exit $RC
