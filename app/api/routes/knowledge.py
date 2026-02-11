"""
知识库路由：文件管理、切片管理、QA 管理、手动录入、检索测试。
"""

import hashlib
from typing import Annotated, Optional

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import QA, UploadRecord, User
from app.db.session import get_db
from app.services.knowledge_service import process_markdown
from pycore.api.responses import success_response

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


# ============================================================
# 5a  文件管理
# ============================================================

@router.post("/upload")
async def upload_md(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    file: UploadFile = File(...),
):
    """上传 .md 文件：切片 → 向量库 + 模型生成 QA → QA 库。"""
    if not file.filename or not file.filename.endswith(".md"):
        raise HTTPException(status_code=400, detail="仅支持 .md 文件")

    raw = await file.read()
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            content = raw.decode("gbk")
        except UnicodeDecodeError:
            raise HTTPException(status_code=400, detail="文件编码无法识别，请使用 UTF-8")

    if not content.strip():
        raise HTTPException(status_code=400, detail="文件内容为空")

    record = await process_markdown(db, file.filename, content)

    return success_response(
        data={
            "file_name": record.file_name,
            "status": record.status,
            "chunks_count": record.chunks_count,
            "qa_count": record.qa_count,
            "error_msg": record.error_msg,
        },
        message="处理完成" if record.status == "success" else "处理失败",
    )


@router.get("/files")
async def list_files(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """已上传文件列表。"""
    r = await db.execute(
        select(UploadRecord).order_by(UploadRecord.created_at.desc()).limit(50)
    )
    records = list(r.scalars().all())
    return success_response(
        data=[
            {
                "id": rec.id,
                "file_name": rec.file_name,
                "status": rec.status,
                "chunks_count": rec.chunks_count,
                "qa_count": rec.qa_count,
                "error_msg": rec.error_msg,
                "created_at": rec.created_at.isoformat() if rec.created_at else None,
            }
            for rec in records
        ]
    )


@router.delete("/files/{file_name:path}")
async def delete_file(
    file_name: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """删除文件（级联清除切片 + QA）。"""
    from config.model_api import get_vector_store

    # 1. 删除向量库中的切片
    store = get_vector_store()
    deleted_chunks = store.delete_by_source(file_name)

    # 2. 删除 QA 表中该来源的 QA
    result = await db.execute(
        delete(QA).where(QA.source == file_name)
    )
    deleted_qa = result.rowcount  # type: ignore

    # 3. 删除上传记录
    await db.execute(
        delete(UploadRecord).where(UploadRecord.file_name == file_name)
    )
    await db.flush()

    return success_response(
        data={"deleted_chunks": deleted_chunks, "deleted_qa": deleted_qa},
        message=f"已删除文件 {file_name}",
    )


# 保留旧的 /recent 端点兼容
@router.get("/recent")
async def recent_records(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """最近 20 条知识库处理记录（兼容旧接口）。"""
    r = await db.execute(
        select(UploadRecord).order_by(UploadRecord.created_at.desc()).limit(20)
    )
    records = list(r.scalars().all())
    return success_response(
        data=[
            {
                "id": rec.id,
                "file_name": rec.file_name,
                "status": rec.status,
                "chunks_count": rec.chunks_count,
                "qa_count": rec.qa_count,
                "error_msg": rec.error_msg,
                "created_at": rec.created_at.isoformat() if rec.created_at else None,
            }
            for rec in records
        ]
    )


# ============================================================
# 5b  切片管理
# ============================================================

@router.get("/chunks")
async def list_chunks(
    current_user: Annotated[User, Depends(get_current_user)],
    source_file: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    """切片列表（支持 source_file 筛选 + 分页）。"""
    from config.model_api import get_vector_store

    store = get_vector_store()
    items, total = store.list_chunks(source_file=source_file, page=page, page_size=page_size)
    return success_response(
        data={
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    )


class ChunkUpdateRequest(BaseModel):
    content: str


@router.put("/chunks/{chunk_id}")
async def update_chunk(
    chunk_id: str,
    body: ChunkUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
):
    """编辑切片内容（重新向量化）。"""
    from config.model_api import embed_text, get_vector_store

    store = get_vector_store()
    existing = store.get_chunk(chunk_id)
    if not existing:
        raise HTTPException(status_code=404, detail="切片不存在")

    new_embedding = embed_text(body.content)
    store.update_chunk(chunk_id, body.content, new_embedding)

    return success_response(
        data={"id": chunk_id, "content": body.content, "source_file": existing["source_file"]},
        message="切片已更新并重新向量化",
    )


@router.delete("/chunks/{chunk_id}")
async def delete_chunk(
    chunk_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
):
    """删除单个切片。"""
    from config.model_api import get_vector_store

    store = get_vector_store()
    ok = store.delete_chunk(chunk_id)
    if not ok:
        raise HTTPException(status_code=404, detail="切片不存在")
    return success_response(message="切片已删除")


@router.get("/chunks/sources")
async def list_chunk_sources(
    current_user: Annotated[User, Depends(get_current_user)],
):
    """列出所有切片来源文件（用于筛选下拉）。"""
    from config.model_api import get_vector_store

    store = get_vector_store()
    sources = store.list_source_files()
    return success_response(data=sources)


# ============================================================
# 5c  QA 管理
# ============================================================

@router.get("/qa")
async def list_qa(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    source: Optional[str] = Query(None),
    is_manual: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    """QA 列表（支持 source/is_manual 筛选 + 分页）。"""
    stmt = select(QA)
    count_stmt = select(func.count(QA.id))

    if source is not None:
        stmt = stmt.where(QA.source == source)
        count_stmt = count_stmt.where(QA.source == source)
    if is_manual is not None:
        stmt = stmt.where(QA.is_manual == is_manual)
        count_stmt = count_stmt.where(QA.is_manual == is_manual)

    total_r = await db.execute(count_stmt)
    total = total_r.scalar() or 0

    offset = (page - 1) * page_size
    stmt = stmt.order_by(QA.created_at.desc()).offset(offset).limit(page_size)
    r = await db.execute(stmt)
    items = list(r.scalars().all())

    return success_response(
        data={
            "items": [
                {
                    "id": q.id,
                    "question": q.question,
                    "answer": q.answer,
                    "source": q.source,
                    "is_manual": q.is_manual,
                    "created_at": q.created_at.isoformat() if q.created_at else None,
                    "updated_at": q.updated_at.isoformat() if q.updated_at else None,
                }
                for q in items
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    )


class QAUpdateRequest(BaseModel):
    question: str
    answer: str


@router.put("/qa/{qa_id}")
async def update_qa(
    qa_id: int,
    body: QAUpdateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """编辑 QA 内容。"""
    from datetime import datetime

    r = await db.execute(select(QA).where(QA.id == qa_id))
    qa = r.scalar_one_or_none()
    if not qa:
        raise HTTPException(status_code=404, detail="QA 不存在")

    qa.question = body.question
    qa.answer = body.answer
    qa.updated_at = datetime.utcnow()
    await db.flush()
    await db.refresh(qa)

    return success_response(
        data={"id": qa.id, "question": qa.question, "answer": qa.answer, "source": qa.source},
        message="QA 已更新",
    )


@router.delete("/qa/{qa_id}")
async def delete_qa(
    qa_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """删除 QA。"""
    result = await db.execute(delete(QA).where(QA.id == qa_id))
    if result.rowcount == 0:  # type: ignore
        raise HTTPException(status_code=404, detail="QA 不存在")
    await db.flush()
    return success_response(message="QA 已删除")


@router.get("/qa/sources")
async def list_qa_sources(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """列出所有 QA 来源（用于筛选下拉）。"""
    r = await db.execute(
        select(QA.source).distinct().where(QA.source.isnot(None)).order_by(QA.source)
    )
    sources = [row[0] for row in r.all() if row[0]]
    return success_response(data=sources)


# ============================================================
# 5d  手动录入
# ============================================================

class ManualQARequest(BaseModel):
    question: str
    answer: str
    source: Optional[str] = None


@router.post("/manual/qa")
async def add_manual_qa(
    body: ManualQARequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """手动添加 QA 对。"""
    qa = QA(
        question=body.question,
        answer=body.answer,
        source=body.source or "手动录入",
        is_manual=True,
    )
    db.add(qa)
    await db.flush()
    await db.refresh(qa)

    return success_response(
        data={
            "id": qa.id,
            "question": qa.question,
            "answer": qa.answer,
            "source": qa.source,
            "is_manual": qa.is_manual,
        },
        message="QA 已添加",
    )


class ManualChunkRequest(BaseModel):
    content: str
    source: Optional[str] = None


@router.post("/manual/chunk")
async def add_manual_chunk(
    body: ManualChunkRequest,
    current_user: Annotated[User, Depends(get_current_user)],
):
    """手动添加文本片段（自动向量化）。"""
    from config.model_api import embed_text, get_vector_store

    source = body.source or "手动录入"
    chunk_id = hashlib.md5(f"manual_{source}_{body.content[:50]}".encode()).hexdigest()

    embedding = embed_text(body.content)
    store = get_vector_store()
    store.add(chunk_id, body.content, embedding, source_file=source, chunk_index=0)

    return success_response(
        data={"id": chunk_id, "content": body.content, "source_file": source},
        message="文本片段已添加并向量化",
    )


# ============================================================
# 5e  检索测试
# ============================================================

class SearchTestRequest(BaseModel):
    query: str
    top_k: int = 5


@router.post("/search-test")
async def search_test(
    body: SearchTestRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """检索测试：向量检索 + QA 关键词匹配。"""
    from config.model_api import embed_text, get_vector_store

    # 1. 向量检索
    query_embedding = embed_text(body.query)
    store = get_vector_store()
    chunk_results = store.search(query_embedding, top_k=body.top_k)

    # 2. QA 关键词匹配
    keyword = f"%{body.query}%"
    r = await db.execute(
        select(QA)
        .where(QA.question.like(keyword) | QA.answer.like(keyword))
        .limit(body.top_k)
    )
    qa_results = list(r.scalars().all())

    return success_response(
        data={
            "chunks": [
                {
                    "content": c.content,
                    "score": round(c.score, 4),
                    "source_file": c.source_file,
                }
                for c in chunk_results
            ],
            "qa": [
                {
                    "id": q.id,
                    "question": q.question,
                    "answer": q.answer,
                    "source": q.source,
                }
                for q in qa_results
            ],
        }
    )
