#!/usr/bin/env bash
# Deney öncesi doğrulama (yalnız okur; ping + docker exec ile araç denetimi). Kullanım: 02_onkontrol.sh [--no-ai]
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"
echo "Deney: $ID"
$PY preflight "$@"
