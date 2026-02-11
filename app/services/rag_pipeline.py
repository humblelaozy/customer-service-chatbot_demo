"""
员工端 RAG 全流程：意图识别与改写 → 检索知识库 → 召回切片 → 模型问答。
"""

import asyncio
import json
import re
from typing import Any, Callable, Optional

from pydantic import BaseModel, Field

from app.integrations.vector_store import ChunkResult, SQLiteVectorStore


# ---------------------------------------------------------------------------
# 意图识别 + 改写：LLM 输出结构
# ---------------------------------------------------------------------------

INTENT_SYSTEM = """你是一个客服意图分析助手。根据用户当前输入，完成两件事：
1. 判断用户问题是否「模糊」：问题过短、缺少关键信息、无法确定在问什么，则视为模糊。
2. 若不模糊，将用户问题改写成一句更利于在知识库中检索的查询（可补充同义词、关键词），保持中文；若已清晰可原样返回。

请严格按以下 JSON 格式回复，不要其他内容：
{"need_clarify": true或false, "clarify_question": "若模糊则生成一句引导用户补充信息的反问，否则为空字符串", "rewritten_query": "若不模糊则改写后的检索用查询，否则为空字符串"}
"""

RAG_SYSTEM_TEMPLATE = """你是一名内部IT/政策客服助手。请仅根据下面提供的「知识库片段」回答用户问题。若片段中无相关内容，请如实说「暂未在知识库中找到相关内容，建议转人工进一步处理」。

知识库片段：
---
{chunks}
---

回答要求：简洁、准确、分点或分步时用序号。不要编造片段中没有的信息。"""


class RAGResult(BaseModel):
    """RAG 单次调用结果。"""
    success: bool = True
    # 若 need_clarify 则返回澄清问题，不生成正式回答
    need_clarify: bool = False
    clarify_question: str = ""
    # 正式回答（未澄清时）
    answer: str = ""
    # 召回的切片（便于调试或展示来源）
    chunks: list[ChunkResult] = Field(default_factory=list)
    # 改写后的查询（便于调试）
    rewritten_query: str = ""
    error: Optional[str] = None


class EmployeeRAGPipeline:
    """
    员工端 RAG 流水线：意图识别+改写 → 检索 → 召回 → 模型问答。
    依赖由外部注入：llm_chat、embed_fn、vector_store。
    """

    def __init__(
        self,
        *,
        llm_chat: Callable[..., Any],  # async (messages) -> content str
        embed_fn: Callable[[str], list[float]],  # sync (text) -> embedding
        vector_store: SQLiteVectorStore,
        top_k: int = 5,
        intent_system: str = INTENT_SYSTEM,
        rag_system_template: str = RAG_SYSTEM_TEMPLATE,
    ):
        self.llm_chat = llm_chat
        self.embed_fn = embed_fn
        self.vector_store = vector_store
        self.top_k = top_k
        self.intent_system = intent_system
        self.rag_system_template = rag_system_template

    async def run(
        self,
        query: str,
        history: Optional[list[dict[str, str]]] = None,
    ) -> RAGResult:
        """
        执行完整 RAG：意图识别+改写 → 检索 → 召回 → 模型问答。

        history: 可选，格式 [{"role":"user","content":"..."},{"role":"assistant","content":"..."}]
        """
        history = history or []
        query = (query or "").strip()
        if not query:
            return RAGResult(success=False, need_clarify=False, answer="", error="问题不能为空")

        try:
            # 1. 意图识别 + 改写
            intent_out = await self._intent_and_rewrite(query)
            if intent_out.get("need_clarify"):
                return RAGResult(
                    success=True,
                    need_clarify=True,
                    clarify_question=intent_out.get("clarify_question") or "能否再具体描述一下您的问题？",
                    rewritten_query="",
                )

            rewritten = (intent_out.get("rewritten_query") or query).strip() or query

            # 2. 向量化查询并检索，召回切片
            loop = asyncio.get_event_loop()
            query_embedding = await loop.run_in_executor(
                None, self.embed_fn, rewritten
            )
            chunks = self.vector_store.search(query_embedding, top_k=self.top_k)

            # 3. 若无召回，可仍调用模型做兜底回复或直接提示
            chunks_text = "\n\n".join([c.content for c in chunks]) if chunks else "（暂无相关片段）"

            # 4. 模型问答：系统提示中带入召回片段 + 历史 + 当前问题
            system_content = self.rag_system_template.format(chunks=chunks_text)
            messages = [{"role": "system", "content": system_content}]
            for h in history[-10:]:  # 最近 10 轮
                messages.append({"role": h["role"], "content": h.get("content") or ""})
            messages.append({"role": "user", "content": query})

            answer = await self.llm_chat(messages)
            answer = (answer or "").strip() or "抱歉，未能生成有效回复。"

            return RAGResult(
                success=True,
                need_clarify=False,
                answer=answer,
                chunks=chunks,
                rewritten_query=rewritten,
            )
        except Exception as e:
            return RAGResult(
                success=False,
                need_clarify=False,
                answer="",
                error=str(e),
            )

    async def _intent_and_rewrite(self, query: str) -> dict[str, Any]:
        """调用 LLM 做意图识别与改写，返回 need_clarify / clarify_question / rewritten_query。"""
        messages = [
            {"role": "system", "content": self.intent_system},
            {"role": "user", "content": query},
        ]
        raw = await self.llm_chat(messages)
        text = (raw or "").strip()
        # 尝试从回复中提取 JSON
        try:
            # 兼容 markdown 代码块
            if "```" in text:
                m = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text)
                if m:
                    text = m.group(1)
            obj = json.loads(text)
            need = obj.get("need_clarify", False)
            clarify = (obj.get("clarify_question") or "").strip()
            rewritten = (obj.get("rewritten_query") or "").strip()
            return {
                "need_clarify": need,
                "clarify_question": clarify if need else "",
                "rewritten_query": rewritten if not need else "",
            }
        except (json.JSONDecodeError, TypeError):
            # 解析失败时视为不模糊，用原 query 检索
            return {
                "need_clarify": False,
                "clarify_question": "",
                "rewritten_query": query,
            }
