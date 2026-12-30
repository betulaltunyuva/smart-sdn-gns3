#!/usr/bin/env bash
# AI Agent'ı (SHADOW) ayrı süreçte, düşük öncelikle başlatır. Controller'dan bağımsızdır.
#   ./start_ai_agent.sh                   # CatBoost v4 (depodaki model); ön planda çalışır, Ctrl-C ile durur
#   ./start_ai_agent.sh --model-kind rf   # eski RF modeli; önce ml/train_final.py ile üretilmelidir
# Controller tarafı: SDN_AI_AGENT=shadow ile başlatılmalıdır.
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")"
PY=ml/.venv/bin/python
[ -x "$PY" ] || { echo "ml/.venv yok" >&2; exit 1; }
mkdir -p logs runtime
export SDN_AI_MODEL_KIND="${SDN_AI_MODEL_KIND:-catboost_v4}"
exec nice -n 10 "$PY" ai_service/run_ai_agent.py "$@"
