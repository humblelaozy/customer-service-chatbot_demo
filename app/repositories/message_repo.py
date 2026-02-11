"""消息数据访问。"""

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Message


async def list_by_session(db: AsyncSession, session_id: int) -> list[Message]:
    """某会话的消息列表，按时间正序。"""
    r = await db.execute(
        select(Message)
        .where(Message.session_id == session_id)
        .order_by(Message.created_at.asc())
    )
    return list(r.scalars().all())


async def add(
    db: AsyncSession,
    *,
    session_id: int,
    role: str,
    content: str,
    source: Optional[str] = None,
) -> Message:
    """添加一条会话消息（员工端聊天）。"""
    msg = Message(session_id=session_id, role=role, content=content, source=source)
    db.add(msg)
    await db.flush()
    await db.refresh(msg)
    return msg


async def add_ticket_message(
    db: AsyncSession,
    *,
    ticket_id: int,
    role: str,
    content: str,
) -> Message:
    """添加一条工单消息（坐席回复等）。"""
    msg = Message(ticket_id=ticket_id, role=role, content=content)
    db.add(msg)
    await db.flush()
    await db.refresh(msg)
    return msg


async def list_for_ticket(db: AsyncSession, ticket_id: int) -> list[Message]:
    """工单完整对话：会话历史（session_id） + 工单消息（ticket_id），按时间正序。"""
    from app.repositories.ticket_repo import get_by_id as get_ticket

    ticket = await get_ticket(db, ticket_id)
    if not ticket:
        return []
    session_id = ticket.session_id
    r = await db.execute(
        select(Message)
        .where((Message.session_id == session_id) | (Message.ticket_id == ticket_id))
        .order_by(Message.created_at.asc())
    )
    return list(r.scalars().all())
