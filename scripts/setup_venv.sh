#!/usr/bin/env sh
# 后端虚拟环境：创建 .venv 并安装依赖（在项目根目录执行）
cd "$(dirname "$0")/.."
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
echo ""
echo "虚拟环境已创建。激活方式："
echo "  macOS/Linux:  source .venv/bin/activate"
echo "  Windows:      .venv\\Scripts\\activate"
echo "激活后启动后端:  uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"
