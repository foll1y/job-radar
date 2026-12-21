#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Ошибка: не найден python3. Установите Python 3.10+ (например: sudo apt install python3 python3-venv python3-pip)."
  exit 1
fi

if ! command -v npm >/dev/null 2>&1; then
  echo "Ошибка: не найден npm. Установите Node.js 18+ (https://nodejs.org/)."
  exit 1
fi

# 1. Backend bootstrap
if [ ! -x "$ROOT_DIR/backend/.venv/bin/uvicorn" ]; then
  echo "Первый запуск: настройка backend (.venv и Python-зависимости)..."
  (
    cd "$ROOT_DIR/backend"
    if command -v uv >/dev/null 2>&1; then
      uv venv .venv
      uv pip install --python .venv/bin/python -r requirements.txt
    else
      if ! python3 -m venv .venv; then
        echo "Ошибка: не удалось создать .venv. Попробуйте: sudo apt install python3-venv python3-pip"
        exit 1
      fi
      .venv/bin/pip install --upgrade pip
      .venv/bin/pip install -r requirements.txt
    fi
  )
fi

# 2. Frontend bootstrap
if [ ! -x "$ROOT_DIR/frontend/node_modules/.bin/vite" ]; then
  echo "Первый запуск: установка frontend-зависимостей (npm install)..."
  (
    cd "$ROOT_DIR/frontend"
    npm install
  )
fi

cleanup() {
  echo ""
  echo "Остановка Job Radar..."
  kill "${BACK_PID:-}" "${FRONT_PID:-}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Запуск backend (FastAPI) на http://127.0.0.1:8000 ..."
(
  cd "$ROOT_DIR/backend"
  exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
) &
BACK_PID=$!

echo "Запуск frontend (Vite React) на http://127.0.0.1:5173 ..."
(
  cd "$ROOT_DIR/frontend"
  exec npm run dev -- --host 127.0.0.1 --port 5173
) &
FRONT_PID=$!

wait
