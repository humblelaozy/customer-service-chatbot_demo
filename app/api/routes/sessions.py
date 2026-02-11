"""
会话与员工端聊天、转人工。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.repositories import message_repo, session_repo, ticket_repo
from app.repositories.session_repo import touch_updated
from app.services.reply_service import reply as reply_chain
from pycore.api.responses import success_response

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


# ---------- 请求/响应模型 ----------

class CreateSessionRequest(BaseModel):
    title: str = Field(default="新对话", max_length=256)


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1)


# ---------- 列表与创建 ----------

@router.get("")
async def list_sessions(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """当前用户的会话列表。"""
    sessions = await session_repo.list_by_user(db, current_user.id)
    return success_response(
        data=[
            {
                "session_id": s.id,
                "title": s.title,
                "updated_at": s.updated_at.isoformat() if s.updated_at else None,
                "is_finished": s.transferred,
                "ticket_id": s.ticket_id,
            }
            for s in sessions
        ]
    )


@router.post("")
async def create_session(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    body: CreateSessionRequest = Body(default=CreateSessionRequest()),
):
    """创建新会话。"""
    title = body.title or "新对话"
    s = await session_repo.create(db, current_user.id, title=title)
    return success_response(
        data={"session_id": s.id, "title": s.title},
        message="已创建",
    )


@router.get("/{session_id}/messages")
async def get_messages(
    session_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """某会话的消息列表。"""
    session = await session_repo.get_by_id(db, session_id, current_user.id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    messages = await message_repo.list_by_session(db, session_id)
    return success_response(
        data=[
            {"role": m.role, "content": m.content, "created_at": m.created_at.isoformat()}
            for m in messages
        ]
    )


@router.post("/{session_id}/chat")
async def chat(
    session_id: int,
    body: ChatRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """发送一条消息并得到回复（QA → 意图 → 向量 → LLM），并持久化。"""
    session = await session_repo.get_by_id(db, session_id, current_user.id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    if session.transferred:
        raise HTTPException(status_code=400, detail="已转人工，无法继续智能回复")

    query = body.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="问题不能为空")

    # 历史：从 DB 取最近若干条
    messages = await message_repo.list_by_session(db, session_id)
    history = [
        {"role": m.role, "content": m.content}
        for m in messages[-20:]
    ]

    # 存用户消息
    await message_repo.add(db, session_id=session_id, role="user", content=query)
    await touch_updated(db, session_id)

    # 回复链
    assistant_content, source = await reply_chain(db, query, history)

    # 存助手消息
    await message_repo.add(
        db,
        session_id=session_id,
        role="assistant",
        content=assistant_content,
        source=source,
    )
    await touch_updated(db, session_id)

    return success_response(
        data={
            "user_message": {"role": "user", "content": query},
            "assistant_message": {"role": "assistant", "content": assistant_content},
        }
    )


@router.post("/{session_id}/transfer")
async def transfer(
    session_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """转人工：创建工单，会话标记已转人工。"""
    session = await session_repo.get_by_id(db, session_id, current_user.id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    if session.transferred:
        return success_response(data={"ticket_id": session.ticket_id}, message="已转人工")

    ticket = await ticket_repo.create(db, session_id=session.id, user_id=current_user.id)
    await session_repo.mark_transferred(db, session_id, ticket.id)

    return success_response(
        data={"ticket_id": ticket.id},
        message="已转人工",
    )
