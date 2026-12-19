#!/usr/bin/env bash
# 一键启动：后端 8000 + 前端开发服务 5173（首次运行请先 npm install）
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"

cd "$ROOT/backend"
pip install -q -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --reload --port 8000 &
BACK_PID=$!

cd "$ROOT/frontend"
[ -d node_modules ] || npm install
npm run dev &
FRONT_PID=$!

trap 'kill $BACK_PID $FRONT_PID 2>/dev/null' EXIT
echo "前端：http://localhost:5173   后端：http://localhost:8000   （前端已构建时也可直接访问 http://localhost:8000）"
wait
