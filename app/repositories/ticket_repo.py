"""工单数据访问。"""

from datetime import datetime
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Ticket
from app.db.models import TicketStatus


async def create(db: AsyncSession, session_id: int, user_id: int) -> Ticket:
    """创建工单（转人工时），状态未解决。"""
    t = Ticket(
        session_id=session_id,
        user_id=user_id,
        status=TicketStatus.UNRESOLVED.value,
    )
    db.add(t)
    await db.flush()
    await db.refresh(t)
    return t


async def list_by_status(
    db: AsyncSession,
    status: Optional[str] = None,
) -> list[Ticket]:
    """工单列表，按状态筛选；不传 status 则返回全部。按 updated_at 倒序。"""
    q = select(Ticket).order_by(Ticket.updated_at.desc())
    if status:
        q = q.where(Ticket.status == status)
    r = await db.execute(q)
    return list(r.scalars().all())


async def get_by_id(db: AsyncSession, ticket_id: int) -> Optional[Ticket]:
    """按 id 取工单。"""
    r = await db.execute(select(Ticket).where(Ticket.id == ticket_id))
    return r.scalar_one_or_none()


async def update_status(
    db: AsyncSession,
    ticket_id: int,
    status: str,
    closed_at: Optional[datetime] = None,
) -> None:
    """更新工单状态（如完结填单）。"""
    values = {"status": status, "updated_at": datetime.utcnow()}
    if closed_at is not None:
        values["closed_at"] = closed_at
    await db.execute(update(Ticket).where(Ticket.id == ticket_id).values(**values))
    await db.flush()
