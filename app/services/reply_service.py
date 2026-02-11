"""
员工端回复链：先查 QA 库 → 未命中则意图识别 → 模糊则引导反问，否则向量检索+模型回复。
"""

from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import QA


async def reply(
    db: AsyncSession,
    query: str,
    history: list[dict[str, str]],
    base_dir: Optional[Path] = None,
) -> tuple[str, str]:
    """
    执行一轮回复。返回 (assistant_content, source)。
    source 为 "qa" | "clarify" | "rag" | "error"。
    """
    query = (query or "").strip()
    if not query:
        return "请输入您的问题。", "error"

    # 1. 先查 QA 库（简单关键词匹配：question 包含 query 或 query 包含 question 关键词）
    qa_answer = await _qa_lookup(db, query)
    if qa_answer:
        return qa_answer, "qa"

    # 2. 未命中则走 RAG：意图识别 → 向量检索 → LLM
    try:
        from config.model_api import rag_reply

        base_dir = base_dir or Path(__file__).resolve().parent.parent.parent
        result = await rag_reply(query, history=history, base_dir=base_dir)
    except Exception as e:
        return f"当前无法使用智能回复（{e!s}），建议转人工处理。", "error"

    if not result.success:
        return result.error or "回复失败，建议转人工。", "error"
    if result.need_clarify:
        return result.clarify_question or "能否再具体描述一下您的问题？", "clarify"
    return result.answer or "暂未找到相关内容，建议转人工进一步处理。", "rag"


async def _qa_lookup(db: AsyncSession, query: str, limit: int = 1) -> Optional[str]:
    """QA 库简单关键词匹配：question 包含 query 的任意连续子串或反之。取第一条的 answer。"""
    # 使用 LIKE %query% 做简单包含匹配
    r = await db.execute(
        select(QA).where(QA.question.contains(query)).limit(limit)
    )
    row = r.scalar_one_or_none()
    if row:
        return row.answer
    # 若 query 较长，可再尝试用 query 中的词匹配；此处简化为单次 LIKE
    return None
