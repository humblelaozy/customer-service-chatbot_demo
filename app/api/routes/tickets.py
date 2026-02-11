"""
坐席端工单路由：列表、详情、消息、回复、智能回答、完结填单。
"""

from datetime import datetime
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import TicketStatus, User
from app.db.session import get_db
from app.repositories import message_repo, ticket_repo
from app.services.smart_reply_service import suggest_reply
from pycore.api.responses import success_response

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


# ---------- 请求/响应模型 ----------

class ReplyRequest(BaseModel):
    content: str = Field(..., min_length=1)


# ---------- 1. 工单列表 ----------

@router.get("")
async def list_tickets(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    ticket_status: Optional[str] = Query(None, alias="status"),
):
    """
    工单列表，可按 status 筛选（unresolved / in_progress / resolved）。
    不传则返回全部。
    """
    # 校验 status 值
    valid = {s.value for s in TicketStatus}
    if ticket_status and ticket_status not in valid:
        raise HTTPException(
            status_code=400,
            detail=f"无效的 status，可选值：{', '.join(valid)}",
        )
    tickets = await ticket_repo.list_by_status(db, status=ticket_status)
    return success_response(
        data=[
            {
                "ticket_id": t.id,
                "session_id": t.session_id,
                "user_id": t.user_id,
                "status": t.status,
                "created_at": t.created_at.isoformat() if t.created_at else None,
                "updated_at": t.updated_at.isoformat() if t.updated_at else None,
                "closed_at": t.closed_at.isoformat() if t.closed_at else None,
            }
            for t in tickets
        ]
    )


# ---------- 2. 工单详情 ----------

@router.get("/{ticket_id}")
async def get_ticket(
    ticket_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """工单详情。"""
    ticket = await ticket_repo.get_by_id(db, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")
    return success_response(
        data={
            "ticket_id": ticket.id,
            "session_id": ticket.session_id,
            "user_id": ticket.user_id,
            "status": ticket.status,
            "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
            "updated_at": ticket.updated_at.isoformat() if ticket.updated_at else None,
            "closed_at": ticket.closed_at.isoformat() if ticket.closed_at else None,
        }
    )


# ---------- 3. 工单消息列表 ----------

@router.get("/{ticket_id}/messages")
async def get_ticket_messages(
    ticket_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """工单消息列表（含会话历史 + 工单消息），按时间正序。"""
    ticket = await ticket_repo.get_by_id(db, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")
    messages = await message_repo.list_for_ticket(db, ticket_id)
    return success_response(
        data=[
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "source": m.source,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in messages
        ]
    )


# ---------- 4. 坐席回复 ----------

@router.post("/{ticket_id}/reply")
async def reply_ticket(
    ticket_id: int,
    body: ReplyRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """坐席回复：写入 message（role=agent），工单状态自动变为解决中。"""
    ticket = await ticket_repo.get_by_id(db, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")
    if ticket.status == TicketStatus.RESOLVED.value:
        raise HTTPException(status_code=400, detail="工单已完结，无法回复")

    # 写入坐席消息
    msg = await message_repo.add_ticket_message(
        db, ticket_id=ticket_id, role="agent", content=body.content.strip()
    )

    # 若工单仍为 unresolved，自动转为 in_progress
    if ticket.status == TicketStatus.UNRESOLVED.value:
        await ticket_repo.update_status(db, ticket_id, TicketStatus.IN_PROGRESS.value)

    return success_response(
        data={
            "message_id": msg.id,
            "role": msg.role,
            "content": msg.content,
            "created_at": msg.created_at.isoformat() if msg.created_at else None,
        },
        message="回复成功",
    )


# ---------- 5. 智能回答 ----------

@router.post("/{ticket_id}/smart-reply")
async def smart_reply(
    ticket_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """
    智能回答：根据工单对话上下文，用 RAG + LLM 生成建议回复。
    返回建议文案，不自动写入消息。坐席可编辑后手动发送。
    """
    ticket = await ticket_repo.get_by_id(db, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")

    suggested = await suggest_reply(db, ticket_id)
    return success_response(
        data={"suggested_reply": suggested},
    )


# ---------- 6. 完结填单 ----------

@router.post("/{ticket_id}/close")
async def close_ticket(
    ticket_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """完结工单：status → resolved，记录 closed_at。"""
    ticket = await ticket_repo.get_by_id(db, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")
    if ticket.status == TicketStatus.RESOLVED.value:
        return success_response(data={"ticket_id": ticket_id}, message="工单已完结")

    await ticket_repo.update_status(
        db, ticket_id, TicketStatus.RESOLVED.value, closed_at=datetime.utcnow()
    )
    return success_response(
        data={"ticket_id": ticket_id},
        message="工单已完结",
    )
