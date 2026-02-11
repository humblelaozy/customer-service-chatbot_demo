"""
SQLite 向量库：存储知识库切片的 embedding，支持按向量相似度检索（余弦相似度）。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field


class ChunkResult(BaseModel):
    """召回的单条切片。"""
    id: str
    content: str
    source_file: Optional[str] = None
    chunk_index: int = 0
    score: float = 0.0


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    import math
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1e-10
    nb = math.sqrt(sum(x * x for x in b)) or 1e-10
    return dot / (na * nb)


class SQLiteVectorStore:
    """
    基于 SQLite 的向量存储与检索。
    embedding 以 JSON 数组形式存于 TEXT 列，检索时在内存中算余弦相似度。
    """

    def __init__(
        self,
        database_path: str,
        table_name: str = "knowledge_embeddings",
        embedding_dim: Optional[int] = None,
        top_k: int = 5,
    ):
        self.database_path = database_path
        self.table_name = table_name
        self.embedding_dim = embedding_dim
        self.top_k = top_k
        self._ensure_db_dir()
        self._init_table()

    def _ensure_db_dir(self) -> None:
        p = Path(self.database_path)
        if p.suffix:
            p.parent.mkdir(parents=True, exist_ok=True)
        else:
            p.mkdir(parents=True, exist_ok=True)

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.database_path)

    def _init_table(self) -> None:
        with self._conn() as conn:
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {self.table_name} (
                    id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    embedding TEXT NOT NULL,
                    source_file TEXT,
                    chunk_index INTEGER DEFAULT 0,
                    created_at TEXT DEFAULT (datetime('now'))
                )
                """
            )

    def add(
        self,
        id: str,
        content: str,
        embedding: list[float],
        source_file: Optional[str] = None,
        chunk_index: int = 0,
    ) -> None:
        """写入一条切片。"""
        emb_json = json.dumps(embedding)
        with self._conn() as conn:
            conn.execute(
                f"""
                INSERT OR REPLACE INTO {self.table_name}
                (id, content, embedding, source_file, chunk_index)
                VALUES (?, ?, ?, ?, ?)
                """,
                (id, content, emb_json, source_file or "", chunk_index),
            )

    def add_batch(
        self,
        chunks: list[tuple[str, str, list[float], Optional[str], int]],
    ) -> None:
        """批量写入切片。"""
        with self._conn() as conn:
            for id, content, embedding, source_file, chunk_index in chunks:
                emb_json = json.dumps(embedding)
                conn.execute(
                    f"""
                    INSERT OR REPLACE INTO {self.table_name}
                    (id, content, embedding, source_file, chunk_index)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (id, content, emb_json, source_file or "", chunk_index),
                )

    def search(
        self,
        query_embedding: list[float],
        top_k: Optional[int] = None,
    ) -> list[ChunkResult]:
        """按向量相似度召回 top_k 条切片。"""
        k = top_k or self.top_k
        with self._conn() as conn:
            rows = conn.execute(
                f"SELECT id, content, embedding, source_file, chunk_index FROM {self.table_name}"
            ).fetchall()
        results: list[tuple[float, ChunkResult]] = []
        for row in rows:
            row_id, content, emb_json, source_file, chunk_index = row
            emb = json.loads(emb_json)
            score = _cosine_similarity(query_embedding, emb)
            results.append((score, ChunkResult(
                id=row_id,
                content=content,
                source_file=source_file or None,
                chunk_index=chunk_index or 0,
                score=score,
            )))
        results.sort(key=lambda x: -x[0])
        return [r[1] for r in results[:k]]

    def count(self) -> int:
        """当前切片数量。"""
        with self._conn() as conn:
            return conn.execute(f"SELECT COUNT(*) FROM {self.table_name}").fetchone()[0]

    # ========== 管理方法（知识库管理平台用） ==========

    def delete_by_source(self, source_file: str) -> int:
        """删除某个来源文件的所有切片，返回删除数量。"""
        with self._conn() as conn:
            cursor = conn.execute(
                f"DELETE FROM {self.table_name} WHERE source_file = ?",
                (source_file,),
            )
            return cursor.rowcount

    def list_chunks(
        self,
        source_file: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[dict], int]:
        """分页列出切片（不含 embedding），返回 (items, total)。"""
        with self._conn() as conn:
            where = ""
            params: list = []
            if source_file:
                where = " WHERE source_file = ?"
                params = [source_file]

            total = conn.execute(
                f"SELECT COUNT(*) FROM {self.table_name}{where}", params
            ).fetchone()[0]

            offset = (page - 1) * page_size
            rows = conn.execute(
                f"SELECT id, content, source_file, chunk_index, created_at "
                f"FROM {self.table_name}{where} ORDER BY created_at ASC "
                f"LIMIT ? OFFSET ?",
                params + [page_size, offset],
            ).fetchall()

            items = [
                {
                    "id": r[0],
                    "content": r[1],
                    "source_file": r[2],
                    "chunk_index": r[3],
                    "created_at": r[4],
                }
                for r in rows
            ]
            return items, total

    def get_chunk(self, chunk_id: str) -> dict | None:
        """获取单个切片详情（不含 embedding）。"""
        with self._conn() as conn:
            row = conn.execute(
                f"SELECT id, content, source_file, chunk_index, created_at "
                f"FROM {self.table_name} WHERE id = ?",
                (chunk_id,),
            ).fetchone()
            if not row:
                return None
            return {
                "id": row[0],
                "content": row[1],
                "source_file": row[2],
                "chunk_index": row[3],
                "created_at": row[4],
            }

    def update_chunk(self, chunk_id: str, content: str, embedding: list[float]) -> bool:
        """更新切片内容和 embedding，返回是否成功。"""
        emb_json = json.dumps(embedding)
        with self._conn() as conn:
            cursor = conn.execute(
                f"UPDATE {self.table_name} SET content = ?, embedding = ? WHERE id = ?",
                (content, emb_json, chunk_id),
            )
            return cursor.rowcount > 0

    def delete_chunk(self, chunk_id: str) -> bool:
        """删除单个切片，返回是否成功。"""
        with self._conn() as conn:
            cursor = conn.execute(
                f"DELETE FROM {self.table_name} WHERE id = ?",
                (chunk_id,),
            )
            return cursor.rowcount > 0

    def list_source_files(self) -> list[str]:
        """列出所有不同的 source_file。"""
        with self._conn() as conn:
            rows = conn.execute(
                f"SELECT DISTINCT source_file FROM {self.table_name} "
                f"WHERE source_file IS NOT NULL AND source_file != '' "
                f"ORDER BY source_file"
            ).fetchall()
            return [r[0] for r in rows]
