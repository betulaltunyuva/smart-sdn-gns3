#!/usr/bin/env bash
# AI Agent'ı (SHADOW) ayrı süreçte, düşük öncelikle başlatır. Controller'dan bağımsızdır.
#   ./start_ai_agent.sh        # ön planda çalışır (Ctrl-C ile durur)
# Controller tarafı: SDN_AI_AGENT=shadow ile başlatılmalıdır.
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")"
PY=ml/.venv/bin/python
[ -x "$PY" ] || { echo "ml/.venv yok" >&2; exit 1; }
mkdir -p logs runtime
exec nice -n 10 "$PY" ai_service/run_ai_agent.py "$@"
