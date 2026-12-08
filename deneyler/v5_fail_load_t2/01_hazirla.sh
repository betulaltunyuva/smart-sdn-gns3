#!/usr/bin/env bash
# Deney kimliğini üretir, kayıt klasörünü açar, Controller ortam dosyasını yazar. Controller'ı BAŞLATMAZ/DURDURMAZ.
# Kullanım: deneyler/v5_fail_load_t2/01_hazirla.sh [--yeni]
set -eu
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cd "$D/../.."
ID="$(python3 "$D/v5t2.py" new "$@")"
[ -n "$ID" ] || { echo "HATA: kimlik üretilemedi"; exit 2; }
cat <<MSG

Deney kimliği : $ID      (runtime/v5_fail_load_t2.session dosyasında; tüm betikler buradan okur)
Controller env: runtime/v5_fail_load_t2.controller_env.sh

SIRADAKİ ADIMLAR (siz yapacaksınız):
  0) deneyler/v5_fail_load_t2/00_cevrimdisi_test.sh  (OK olmalı)
 A) AI Agent terminali (CatBoost SHADOW):
      cd ~/smart-sdn-gns3 && source runtime/v5_fail_load_t2.controller_env.sh && ./start_ai_agent.sh --model-kind catboost_v4 --model ml/models/catboost_v4.cbm
 B) Controller (çalışan eski Controller varsa önce bilinçli olarak kapatın):
      cd ~/smart-sdn-gns3 && pgrep -af osken-manager
      source runtime/v5_fail_load_t2.controller_env.sh && ./start_sdn.sh
 C) ≥ 100 sn bekleyin, sonra:   deneyler/v5_fail_load_t2/02_onkontrol.sh
MSG
