"""
坐席端智能回答：当前对话关键词 + 向量检索 + LLM 生成建议回复。
"""

from pathlib import Path
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.message_repo import list_for_ticket


async def suggest_reply(
    db: AsyncSession,
    ticket_id: int,
    base_dir: Optional[Path] = None,
) -> str:
    """
    根据工单对话内容做向量检索 + LLM，返回建议回复文案（不写入 DB）。
    """
    messages = await list_for_ticket(db, ticket_id)
    if not messages:
        return "暂无对话内容，无法生成建议回复。"

    # 取最近若干条拼接为上下文（仅 user/assistant/agent 的 content）
    recent = messages[-10:]
    context_parts = [f"{m.role}: {m.content}" for m in recent]
    context = "\n".join(context_parts)

    try:
        from config.model_api import rag_reply

        base_dir = base_dir or Path(__file__).resolve().parent.parent.parent
        # 用最后一条用户/助手内容作为检索 query，若没有则用整段摘要
        last_user_content = ""
        for m in reversed(recent):
            if m.role in ("user", "assistant"):
                last_user_content = m.content[:200]
                break
        query = last_user_content or context[:300]

        # 走 RAG 得到参考回答（不区分 need_clarify，直接要一句坐席回复建议）
        history = [{"role": m.role, "content": m.content} for m in recent]
        result = await rag_reply(query, history=history, base_dir=base_dir)
        if result.success and result.answer:
            return result.answer.strip()
        # 若 RAG 失败或无结果，用 LLM 仅根据 context 生成一句建议
        from config.model_api import chat_api

        sys_prompt = """你是坐席助手。根据下面的客户对话摘要，写一句简洁专业的回复建议（1-3 句），直接给出回复内容，不要解释。"""
        reply = await chat_api(
            [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": context[:1500]},
            ]
        )
        return (reply or "暂无建议").strip()
    except Exception as e:
        return f"智能回答暂时不可用（{e!s}）。请手动回复。"
