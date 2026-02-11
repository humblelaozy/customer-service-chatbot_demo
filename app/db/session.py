"""
异步数据库会话：创建引擎、会话工厂与 get_db 依赖。
"""

from collections.abc import AsyncGenerator
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.models import Base


def get_engine(database_url: str, echo: bool = False):
    """创建异步引擎。database_url 需为 async 驱动，如 sqlite+aiosqlite:///./data/app.db"""
    return create_async_engine(
        database_url,
        echo=echo,
    )


def get_session_factory(engine):
    """创建异步会话工厂。"""
    return async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )


# 全局引擎与会话工厂，由 main 初始化
_engine = None
_async_session_factory: Optional[async_sessionmaker[AsyncSession]] = None


def init_db(database_url: str, echo: bool = False) -> None:
    """初始化全局引擎与会话工厂。"""
    global _engine, _async_session_factory
    _engine = get_engine(database_url, echo=echo)
    _async_session_factory = get_session_factory(_engine)


def get_async_session_factory() -> async_sessionmaker[AsyncSession]:
    if _async_session_factory is None:
        raise RuntimeError("DB not initialized. Call init_db() first.")
    return _async_session_factory


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI 依赖：每个请求一个异步会话，请求结束提交/回滚。"""
    factory = get_async_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def create_tables(engine=None):
    """建表（create_all）。若未传 engine 则使用全局 _engine。"""
    eng = engine or _engine
    if eng is None:
        raise RuntimeError("No engine. Call init_db() first.")
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def dispose_db() -> None:
    """关闭引擎（应用关闭时调用）。"""
    global _engine
    if _engine is not None:
        await _engine.dispose()
        _engine = None
