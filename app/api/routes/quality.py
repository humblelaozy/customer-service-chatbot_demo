"""
质检路由：已解决工单列表、查看评分、提交评分。
"""

from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import QualityScore, Ticket, TicketStatus, User
from app.db.session import get_db
from app.repositories import ticket_repo
from pycore.api.responses import success_response

router = APIRouter(prefix="/api/quality", tags=["quality"])


# ---------- 请求模型 ----------

class ScoreRequest(BaseModel):
    accuracy_score: int = Field(..., ge=1, le=5, description="准确度 1-5")
    attitude_score: int = Field(..., ge=1, le=5, description="态度 1-5")
    timeliness_score: int = Field(..., ge=1, le=5, description="时效 1-5")
    comment: Optional[str] = Field(None, max_length=1000, description="评语")


# ---------- 1. 已解决工单列表（待质检） ----------

@router.get("/tickets")
async def list_resolved_tickets(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """已解决工单列表，用于质检。"""
    tickets = await ticket_repo.list_by_status(db, status=TicketStatus.RESOLVED.value)
    # 附带是否已评分信息
    result = []
    for t in tickets:
        # 查是否有评分
        r = await db.execute(
            select(QualityScore).where(QualityScore.ticket_id == t.id)
        )
        score = r.scalar_one_or_none()
        result.append({
            "ticket_id": t.id,
            "session_id": t.session_id,
            "user_id": t.user_id,
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "closed_at": t.closed_at.isoformat() if t.closed_at else None,
            "has_score": score is not None,
        })
    return success_response(data=result)


# ---------- 2. 查看评分 ----------

@router.get("/tickets/{ticket_id}/score")
async def get_score(
    ticket_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """查看某工单的质检评分。"""
    ticket = await ticket_repo.get_by_id(db, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")

    r = await db.execute(
        select(QualityScore).where(QualityScore.ticket_id == ticket_id)
    )
    score = r.scalar_one_or_none()
    if not score:
        return success_response(data=None, message="尚未评分")

    return success_response(
        data={
            "ticket_id": score.ticket_id,
            "accuracy_score": score.accuracy_score,
            "attitude_score": score.attitude_score,
            "timeliness_score": score.timeliness_score,
            "comment": score.comment,
            "created_at": score.created_at.isoformat() if score.created_at else None,
        }
    )


# ---------- 3. 提交评分 ----------

@router.post("/tickets/{ticket_id}/score")
async def submit_score(
    ticket_id: int,
    body: ScoreRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """提交质检评分（每个工单只能评一次）。"""
    ticket = await ticket_repo.get_by_id(db, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")
    if ticket.status != TicketStatus.RESOLVED.value:
        raise HTTPException(status_code=400, detail="工单未完结，无法评分")

    # 检查是否已评
    r = await db.execute(
        select(QualityScore).where(QualityScore.ticket_id == ticket_id)
    )
    if r.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="该工单已评分，不可重复提交")

    qs = QualityScore(
        ticket_id=ticket_id,
        accuracy_score=body.accuracy_score,
        attitude_score=body.attitude_score,
        timeliness_score=body.timeliness_score,
        comment=body.comment,
    )
    db.add(qs)
    await db.flush()
    await db.refresh(qs)

    return success_response(
        data={
            "ticket_id": qs.ticket_id,
            "accuracy_score": qs.accuracy_score,
            "attitude_score": qs.attitude_score,
            "timeliness_score": qs.timeliness_score,
            "comment": qs.comment,
        },
        message="评分提交成功",
    )
