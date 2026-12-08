#!/usr/bin/env bash
# Çevrimdışı test paketi (GNS3/Docker/Controller GEREKTİRMEZ; hiçbir süreç/trafik başlatmaz). Her deneyden önce çalıştırın.
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../.." || exit 2
python3 -m unittest tests.test_v5t2_offline 2>&1 | grep -v ResourceWarning | grep -v "^  " | tail -8
exit "${PIPESTATUS[0]}"
