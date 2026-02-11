#!/usr/bin/env sh
# 使用虚拟环境中的 Python 启动后端（无需先 source activate）
cd "$(dirname "$0")/.."
if [ ! -d ".venv" ]; then
  echo "未找到 .venv，请先执行: sh scripts/setup_venv.sh"
  exit 1
fi
exec .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
