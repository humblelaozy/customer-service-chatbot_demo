"""
知识库处理服务：解析 MD → 切片 → 向量化入库 + LLM 生成 QA → QA 表。
"""

import hashlib
import re
from pathlib import Path
from typing import Optional

from pycore.core import get_logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import QA, UploadRecord

logger = get_logger()

# ---------- 切片 ----------

def split_markdown(text: str, max_chunk_size: int = 800, overlap: int = 100) -> list[str]:
    """
    将 Markdown 文本按标题/段落切片。
    优先按 ## / ### 标题分，段落过长时再按句号/换行切。
    """
    # 按 ## 或 ### 标题分段
    sections = re.split(r'\n(?=#{1,3}\s)', text)
    chunks: list[str] = []
    for sec in sections:
        sec = sec.strip()
        if not sec:
            continue
        if len(sec) <= max_chunk_size:
            chunks.append(sec)
        else:
            # 段落过长，按双换行分
            paragraphs = re.split(r'\n{2,}', sec)
            buf = ""
            for p in paragraphs:
                p = p.strip()
                if not p:
                    continue
                if len(buf) + len(p) + 2 <= max_chunk_size:
                    buf = (buf + "\n\n" + p).strip()
                else:
                    if buf:
                        chunks.append(buf)
                    buf = p
            if buf:
                chunks.append(buf)
    return [c for c in chunks if len(c.strip()) > 20]


# ---------- QA 生成 ----------

QA_SYSTEM = """你是知识库管理助手。给定一段知识库内容，请生成 1-3 个高质量的 Q&A 对。
要求：
1. 问题应该是用户可能会问的自然语言问题
2. 答案直接来自给定内容，准确简洁
3. 每行一个 Q&A，格式为: Q: 问题\nA: 答案
4. 如果内容太短或无法生成有意义的 QA，返回空"""


async def generate_qa_pairs(chunk: str) -> list[tuple[str, str]]:
    """用 LLM 从一段文本生成 QA 对。"""
    try:
        from config.model_api import chat_api
        resp = await chat_api([
            {"role": "system", "content": QA_SYSTEM},
            {"role": "user", "content": f"请为以下内容生成 Q&A：\n\n{chunk[:1500]}"},
        ])
        pairs = []
        lines = resp.strip().split("\n")
        q, a = "", ""
        for line in lines:
            line = line.strip()
            if line.startswith("Q:") or line.startswith("Q："):
                if q and a:
                    pairs.append((q, a))
                q = line[2:].strip()
                a = ""
            elif line.startswith("A:") or line.startswith("A："):
                a = line[2:].strip()
        if q and a:
            pairs.append((q, a))
        return pairs
    except Exception as e:
        logger.warning("QA generation failed for chunk", error=str(e))
        return []


# ---------- 主流程 ----------

async def process_markdown(
    db: AsyncSession,
    file_name: str,
    content: str,
    base_dir: Optional[Path] = None,
) -> UploadRecord:
    """
    完整处理一个 MD 文件：
    1. 切片
    2. 向量化 → 写入 vector_store
    3. LLM 生成 QA → 写入 qa 表
    4. 记录 upload_record
    """
    record = UploadRecord(file_name=file_name, status="processing")
    db.add(record)
    await db.flush()
    await db.refresh(record)

    try:
        # 1. 切片
        chunks = split_markdown(content)
        if not chunks:
            record.status = "failed"
            record.error_msg = "文件内容为空或无法切片"
            await db.flush()
            return record

        record.chunks_count = len(chunks)

        # 2. 向量化 + 写入向量库
        from config.model_api import embed_texts, get_vector_store
        base_dir = base_dir or Path(__file__).resolve().parent.parent.parent

        embeddings = embed_texts(chunks)
        store = get_vector_store(base_dir)

        batch = []
        for i, (chunk_text, emb) in enumerate(zip(chunks, embeddings)):
            chunk_id = hashlib.md5(f"{file_name}_{i}_{chunk_text[:50]}".encode()).hexdigest()
            batch.append((chunk_id, chunk_text, emb, file_name, i))
        store.add_batch(batch)

        logger.info("Vectors written", file=file_name, chunks=len(chunks))

        # 3. LLM 生成 QA → 写入 qa 表
        total_qa = 0
        for chunk_text in chunks:
            pairs = await generate_qa_pairs(chunk_text)
            for q, a in pairs:
                qa = QA(question=q, answer=a, source=file_name)
                db.add(qa)
                total_qa += 1
        await db.flush()
        record.qa_count = total_qa

        record.status = "success"
        await db.flush()
        logger.info("Knowledge processed", file=file_name, chunks=len(chunks), qa=total_qa)
        return record

    except Exception as e:
        logger.error("Knowledge processing failed", file=file_name, error=str(e))
        record.status = "failed"
        record.error_msg = str(e)[:500]
        await db.flush()
        return record
