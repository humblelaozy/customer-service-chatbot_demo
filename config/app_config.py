"""
应用配置加载：数据库 URL、JWT 密钥等。
从 config/app.toml 读取，支持环境变量 PYCORE_DATABASE_URL、PYCORE_SECRET_KEY 等覆盖。
"""

import os
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field


class AppSettings(BaseModel):
    """应用级配置（与 config/app.toml 对应）。"""
    database_url: str = Field(
        default="sqlite+aiosqlite:///./data/app.db",
        description="业务数据库 URL",
    )
    secret_key: str = Field(
        default="change-me-in-production-secret-key-at-least-32-chars",
        description="JWT 密钥",
    )
    jwt_algorithm: str = Field(default="HS256", description="JWT 算法")
    jwt_expire_seconds: int = Field(default=604800, description="Token 有效期（秒）")
    echo_sql: bool = Field(default=False, description="是否打印 SQL")


def _load_toml(path: Path) -> dict:
    try:
        import tomllib
        with path.open("rb") as f:
            return tomllib.load(f)
    except ImportError:
        import toml
        with path.open("r", encoding="utf-8") as f:
            return toml.load(f)


_app_settings: Optional[AppSettings] = None


def load_app_config(config_path: Optional[Path] = None) -> AppSettings:
    """加载应用配置。若存在 [app] 段则使用，否则用默认值。环境变量 PYCORE_* 覆盖。"""
    global _app_settings
    base_dir = Path(__file__).resolve().parent
    path = config_path or base_dir / "app.toml"
    if path.is_file():
        raw = _load_toml(path)
        app_dict = raw.get("app") or raw
        _app_settings = AppSettings(**app_dict)
    else:
        _app_settings = AppSettings()
    # 环境变量覆盖（与 pycore 约定一致）
    if os.getenv("PYCORE_DATABASE_URL"):
        _app_settings.database_url = os.environ["PYCORE_DATABASE_URL"]
    if os.getenv("PYCORE_SECRET_KEY"):
        _app_settings.secret_key = os.environ["PYCORE_SECRET_KEY"]
    return _app_settings


def get_app_settings() -> AppSettings:
    """获取应用配置（懒加载）。"""
    global _app_settings
    if _app_settings is None:
        load_app_config()
    return _app_settings  # type: ignore
