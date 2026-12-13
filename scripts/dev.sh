#!/usr/bin/env bash
set -euo pipefail

root_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
if [[ -f "$root_dir/.env" ]]; then
  set -a
  source "$root_dir/.env"
  set +a
fi

export GENERATION_MODE=${GENERATION_MODE:-demo}
export DATA_DIR=${DATA_DIR:-"$root_dir/data"}
gateway_port=${GATEWAY_PORT:-8000}
documents_port=${DOCUMENTS_PORT:-8001}
generation_port=${GENERATION_PORT:-8002}
web_port=${WEB_PORT:-5173}
export DOCUMENTS_URL="http://127.0.0.1:$documents_port"
export GENERATION_URL="http://127.0.0.1:$generation_port"
export GATEWAY_URL="http://127.0.0.1:$gateway_port"
export PYTHONDONTWRITEBYTECODE=1

python_bin=${PYTHON_BIN:-python3.12}
if [[ ! -x "$root_dir/.venv/bin/python" ]]; then
  "$python_bin" -m venv "$root_dir/.venv"
fi
python="$root_dir/.venv/bin/python"
"$python" -m pip install --prefer-binary -r "$root_dir/services/gateway/requirements.txt" -r "$root_dir/services/documents/requirements.txt" -r "$root_dir/services/generation/requirements.txt"
npm --prefix "$root_dir/frontend" ci --no-audit --no-fund

pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  for pid in "${pids[@]}"; do wait "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

start_service() {
  "$python" -m uvicorn app:app --app-dir "$root_dir/services/$1" --host 127.0.0.1 --port "$2" &
  pids+=("$!")
}
wait_until_ready() {
  for (( attempt=0; attempt<120; attempt++ )); do
    kill -0 "$2" 2>/dev/null || break
    if curl --silent --fail --max-time 1 "$1/health" >/dev/null; then return; fi
    sleep .25
  done
  printf 'Сервис %s не запустился. Проверьте вывод выше.\n' "$1" >&2
  exit 1
}

start_service documents "$documents_port"
start_service generation "$generation_port"
wait_until_ready "$DOCUMENTS_URL" "${pids[0]}"
wait_until_ready "$GENERATION_URL" "${pids[1]}"
start_service gateway "$gateway_port"
wait_until_ready "$GATEWAY_URL" "${pids[2]}"
cd "$root_dir/frontend"
./node_modules/.bin/vite --host 127.0.0.1 --port "$web_port" --strictPort &
pids+=("$!")
wait "$!"
