"""会话数据访问。"""

from datetime import datetime
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Session


async def list_by_user(db: AsyncSession, user_id: int) -> list[Session]:
    """当前用户的会话列表，按 updated_at 倒序。"""
    r = await db.execute(
        select(Session)
        .where(Session.user_id == user_id)
        .order_by(Session.updated_at.desc())
    )
    return list(r.scalars().all())


async def get_by_id(db: AsyncSession, session_id: int, user_id: int) -> Optional[Session]:
    """按 id 取会话，且归属当前用户。"""
    r = await db.execute(
        select(Session).where(Session.id == session_id, Session.user_id == user_id)
    )
    return r.scalar_one_or_none()


async def create(db: AsyncSession, user_id: int, title: str = "新对话") -> Session:
    """创建新会话。"""
    s = Session(user_id=user_id, title=title)
    db.add(s)
    await db.flush()
    await db.refresh(s)
    return s


async def touch_updated(db: AsyncSession, session_id: int) -> None:
    """刷新会话的 updated_at（如发消息后）。"""
    await db.execute(
        update(Session).where(Session.id == session_id).values(updated_at=datetime.utcnow())
    )
    await db.flush()


async def mark_transferred(db: AsyncSession, session_id: int, ticket_id: int) -> None:
    """将会话标记为已转人工并关联工单。"""
    await db.execute(
        update(Session)
        .where(Session.id == session_id)
        .values(transferred=True, ticket_id=ticket_id, updated_at=datetime.utcnow())
    )
    await db.flush()
