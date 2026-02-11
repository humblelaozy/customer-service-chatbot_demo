"""
客服填单系统 — 应用入口。
启动：在项目根目录执行
  uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
"""

import sys
from pathlib import Path

# 保证项目根在 path 中，便于 import config / app
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pycore.api.server import APIConfig, APIServer
from pycore.core.logger import get_logger

from app.api.routes.auth import router as auth_router
from app.api.routes.sessions import router as sessions_router
from app.api.routes.tickets import router as tickets_router
from app.api.routes.quality import router as quality_router
from app.api.routes.knowledge import router as knowledge_router
from app.db.session import create_tables, dispose_db, init_db
from app.seed import seed_admin
from config.app_config import load_app_config

# 加载应用配置（数据库 URL、JWT 等）
load_app_config()
from config.app_config import get_app_settings


async def _migrate_add_columns() -> None:
    """安全地给已有表添加新列（SQLite ALTER TABLE）。"""
    import sqlite3 as _sqlite3
    settings = get_app_settings()
    db_file = settings.database_url.replace("sqlite+aiosqlite:///", "").split("?")[0]
    try:
        conn = _sqlite3.connect(db_file)
        # qa_pairs 表：is_manual, updated_at
        existing = {row[1] for row in conn.execute("PRAGMA table_info(qa_pairs)").fetchall()}
        if "is_manual" not in existing:
            conn.execute("ALTER TABLE qa_pairs ADD COLUMN is_manual BOOLEAN DEFAULT 0")
        if "updated_at" not in existing:
            conn.execute("ALTER TABLE qa_pairs ADD COLUMN updated_at TEXT")
        conn.commit()
        conn.close()
    except Exception as e:
        get_logger().warning("Column migration skipped", error=str(e))


async def startup() -> None:
    """应用启动：初始化 DB、建表、种子 admin。"""
    settings = get_app_settings()
    # 确保 data 目录存在（SQLite 文件路径）
    db_path = Path(settings.database_url.replace("sqlite+aiosqlite:///", "").split("?")[0])
    if db_path.suffix:
        db_path.parent.mkdir(parents=True, exist_ok=True)
    init_db(settings.database_url, echo=settings.echo_sql)
    await create_tables()
    await _migrate_add_columns()
    await seed_admin()
    get_logger().info("Database initialized, admin user ready.")


async def shutdown() -> None:
    """应用关闭：释放 DB 连接。"""
    await dispose_db()
    get_logger().info("Database connection closed.")


# 创建服务器
server = APIServer(
    APIConfig(
        title="客服填单系统",
        version="1.0.0",
        host="0.0.0.0",
        port=8000,
        debug=True,
        cors_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    )
)
server.on_startup(startup)
server.on_shutdown(shutdown)
server.include_router(auth_router)
server.include_router(sessions_router)
server.include_router(tickets_router)
server.include_router(quality_router)
server.include_router(knowledge_router)

app = server.app
