#!/usr/bin/env bash
# Smart SDN (GNS3) - Aşama 7 dashboard başlatıcı
#
# Kullanım:
#   ./start_dashboard.sh                 # http://localhost:8501
#   PORT=8600 ./start_dashboard.sh
#   ADDRESS=0.0.0.0 ./start_dashboard.sh # ağdaki başka cihazlardan erişim
#
# Dashboard yalnızca runtime/state.json'ı okur; controller'ı başlatmaz.
# Controller için: ./start_sdn.sh
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")"

if [ -x .venv/bin/streamlit ]; then
    STREAMLIT=.venv/bin/streamlit
elif command -v streamlit >/dev/null 2>&1; then
    STREAMLIT=streamlit
else
    echo "[HATA] streamlit bulunamadı. Kurulum:" >&2
    echo "  python3 -m venv .venv && .venv/bin/pip install -r dashboard/requirements.txt" >&2
    exit 1
fi

# AI paneli: dosya verilmediyse en son yazılan tahmin günlüğünü oku. AI Agent
# oturuma özel dosyaya yazdığında panel eski varsayılan dosyada kalmasın diye.
# (AI Agent'ı Dashboard'dan önce başlatın.)
if [ -z "${SDN_AI_PRED_PATH:-}" ]; then
    latest=$(ls -t logs/ai_predictions_v4*.jsonl 2>/dev/null | head -n 1 || true)
    [ -n "$latest" ] && export SDN_AI_PRED_PATH="$PWD/$latest"
fi
echo "AI tahmin günlüğü: ${SDN_AI_PRED_PATH:-yok}"

exec "$STREAMLIT" run dashboard/app.py \
    --server.address "${ADDRESS:-127.0.0.1}" --server.port "${PORT:-8501}"
