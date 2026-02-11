"""
数据库种子：创建测试账号 admin/123456（若不存在）。
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_async_session_factory


def _hash_password(password: str) -> str:
    from passlib.context import CryptContext
    return CryptContext(schemes=["bcrypt"], deprecated="auto").hash(password)


async def seed_admin() -> None:
    """若不存在用户 admin，则创建（密码 123456）。"""
    factory = get_async_session_factory()
    async with factory() as db:
        r = await db.execute(select(User).where(User.username == "admin"))
        if r.scalar_one_or_none() is not None:
            return
        user = User(username="admin", password_hash=_hash_password("123456"))
        db.add(user)
        await db.commit()
