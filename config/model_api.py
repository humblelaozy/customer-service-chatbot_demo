"""
配置并提供模型 API：对话、向量化、向量库、员工端 RAG 服务。

- 对话（意图识别、改写、问答）：DeepSeek，通过 pycore OpenAIProvider。
- 向量化（检索与入库）：Qwen text-embedding-v4，阿里云百炼。
- 检索：SQLite 向量库。
- 员工端 RAG：意图识别+改写 → 检索知识库 → 召回切片 → 模型问答。

使用前设置环境变量：DEEPSEEK_API_KEY、DASHSCOPE_API_KEY。
"""

from pathlib import Path
from typing import Any, Optional

from config.model_config import (
    get_chat_llm_config,
    get_embedding_client,
    get_embedding_config,
    get_model_config,
    get_vector_store_config,
    load_model_config,
)


# ---------------------------------------------------------------------------
# 对话模型 API（DeepSeek）
# ---------------------------------------------------------------------------

_chat_provider: Optional[Any] = None


def get_chat_provider():
    """
    返回对话模型 Provider（OpenAI 兼容，DeepSeek）。
    用于：意图识别与改写、RAG 问答、坐席智能回答、知识库 QA 生成等。
    """
    global _chat_provider
    if _chat_provider is None:
        from pycore.integrations.llm import OpenAIProvider
        cfg = get_chat_llm_config()
        _chat_provider = OpenAIProvider(config=cfg)
    return _chat_provider


async def chat_api(messages: list[dict[str, str]], **kwargs) -> str:
    """
    对话 API：传入 [{"role":"system|user|assistant","content":"..."}]，返回助手回复文本。
    供 RAG 流水线或其它业务调用。
    """
    from pycore.integrations.llm.base import Message
    provider = get_chat_provider()
    msgs = [Message(role=m.get("role", "user"), content=m.get("content") or "") for m in messages]
    resp = await provider.chat(msgs, **kwargs)
    return (resp.content or "").strip()


# ---------------------------------------------------------------------------
# 向量化 API（Qwen）
# ---------------------------------------------------------------------------

def embed_text(text: str, config: Optional[Any] = None) -> list[float]:
    """
    单条文本向量化（同步）。用于检索时 query 向量化。
    知识库入库时请使用 get_embedding_client() 自行批量调用。
    """
    client = get_embedding_client(config)
    cfg = get_embedding_config(config)
    r = client.embeddings.create(model=cfg.model, input=text)
    return r.data[0].embedding


def embed_texts(texts: list[str], config: Optional[Any] = None) -> list[list[float]]:
    """批量文本向量化（同步）。用于知识库入库。"""
    if not texts:
        return []
    client = get_embedding_client(config)
    cfg = get_embedding_config(config)
    r = client.embeddings.create(model=cfg.model, input=texts)
    return [d.embedding for d in r.data]


# ---------------------------------------------------------------------------
# 向量库 API（SQLite）
# ---------------------------------------------------------------------------

_vector_store: Optional[Any] = None


def get_vector_store(base_dir: Optional[Path] = None):
    """
    返回 SQLite 向量库实例（单例）。用于检索与知识库写入。
    base_dir: 项目根目录，用于解析 config 中的相对 database_path。
    """
    global _vector_store
    if _vector_store is None:
        from app.integrations.vector_store import SQLiteVectorStore
        base_dir = base_dir or Path(__file__).resolve().parent.parent
        cfg = get_vector_store_config()
        path = cfg.resolve_path(base_dir)
        if path and not Path(path).is_absolute():
            path = str(base_dir / path)
        _vector_store = SQLiteVectorStore(
            database_path=path,
            table_name=cfg.table_name,
            embedding_dim=cfg.embedding_dim,
            top_k=cfg.top_k,
        )
    return _vector_store


# ---------------------------------------------------------------------------
# 员工端 RAG 服务 API（意图识别+改写 → 检索 → 召回 → 模型问答）
# ---------------------------------------------------------------------------

_rag_pipeline: Optional[Any] = None


def get_rag_service(base_dir: Optional[Path] = None):
    """
    返回员工端 RAG 流水线单例。
    流程：意图识别与改写 → 检索知识库 → 召回切片 → 模型问答。
    """
    global _rag_pipeline
    if _rag_pipeline is None:
        from app.services.rag_pipeline import EmployeeRAGPipeline
        store = get_vector_store(base_dir)
        cfg = get_model_config()
        top_k = cfg.vector_store.top_k

        async def llm_chat(messages: list[dict], **kwargs) -> str:
            return await chat_api(messages, **kwargs)

        _rag_pipeline = EmployeeRAGPipeline(
            llm_chat=llm_chat,
            embed_fn=embed_text,
            vector_store=store,
            top_k=top_k,
        )
    return _rag_pipeline


async def rag_reply(query: str, history: Optional[list[dict[str, str]]] = None, base_dir: Optional[Path] = None):
    """
    员工端 RAG 一站式接口：传入用户问题与可选历史，返回 RAGResult。
    - 若 need_clarify 为 True，请将 clarify_question 展示给用户。
    - 否则将 answer 作为助手回复，chunks 可做来源展示。
    """
    service = get_rag_service(base_dir)
    return await service.run(query=query, history=history)


# ---------------------------------------------------------------------------
# 便捷导出
# ---------------------------------------------------------------------------

__all__ = [
    "get_chat_provider",
    "chat_api",
    "embed_text",
    "embed_texts",
    "get_embedding_client",
    "get_vector_store",
    "get_rag_service",
    "rag_reply",
]
