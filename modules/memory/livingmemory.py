"""Adapted from LivingMemory 2.18.1 (lxfight), AGPL-3.0.
Changes: embed scoped retrieval and graph storage in the identity transaction.
See THIRD_PARTY_NOTICES.md for upstream sources.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import chain
from typing import Any

_CJK_RUN = re.compile(r"[一-鿿]+")


def is_single_han(query: str) -> bool:
    """Identify a literal single-character Chinese lookup."""
    term = query.strip()
    return len(term) == 1 and _CJK_RUN.fullmatch(term) is not None


def with_cjk_bigrams(tokens: list[str], text: str) -> list[str]:
    """在分词结果后追加中文连续段的字符二元组。

    短查询与专有名词（店名/人名/型号）经常被 jieba 切得与索引侧不一致，
    字符二元组能补上这种细粒度匹配；英文与数字段不加，避免引入噪声。

    Args:
        tokens: jieba 分词结果
        text: 原始文本

    Returns:
        追加二元组后的词元列表（去重保序）
    """
    merged = dict.fromkeys(tokens)
    for match in _CJK_RUN.finditer(str(text or "")):
        run = match.group(0)
        for i in range(len(run) - 1):
            merged[run[i : i + 2]] = None
    return list(merged)


@dataclass
class Hit:
    doc_id: int
    score: float
    content: str
    metadata: dict[str, Any]


@dataclass(slots=True)
class FusedResult:
    """融合后的检索结果"""

    doc_id: int
    rrf_score: float  # RRF融合分数
    bm25_score: float | None  # 原始BM25分数
    vector_score: float | None  # 原始向量分数
    content: str
    metadata: dict[str, Any]
    rerank_score: float | None = (
        None  # Rerank重排序分数(已归一化到[0,1],未重排序时为None)
    )


class RRFFusion:
    """
    RRF结果融合器

    使用Reciprocal Rank Fusion算法融合多路检索结果
    RRF公式: score(d) = Σ 1/(k + rank_i(d))

    参考文献:
    Cormack, G. V., Clarke, C. L., & Buettcher, S. (2009).
    Reciprocal rank fusion outperforms condorcet and individual rank learning methods.
    """

    def __init__(self, k: int = 60):
        """
        初始化RRF融合器

        Args:
            k: RRF参数,控制排名衰减速度(默认60,论文推荐值)
        """
        self.k = k

    def fuse(
        self,
        bm25_results: list[Hit],
        vector_results: list[Hit],
        top_k: int,
    ) -> list[FusedResult]:
        """
        融合两路检索结果

        Args:
            bm25_results: BM25检索结果列表(按分数降序排列)
            vector_results: 向量检索结果列表(按分数降序排列)
            top_k: 返回的结果数量

        Returns:
            List[FusedResult]: 融合后的结果,按RRF分数降序排列
        """
        if not bm25_results:
            return self._convert_vector_only(vector_results, top_k)
        if not vector_results:
            return self._convert_bm25_only(bm25_results, top_k)

        # Preserve the existing set traversal for ties and keyword-first content.
        doc_ids = {r.doc_id for r in chain(bm25_results, vector_results)}
        bm25_rank = {r.doc_id: i for i, r in enumerate(bm25_results)}
        vector_rank = {r.doc_id: i for i, r in enumerate(vector_results)}
        sources: dict[int, Any] = {r.doc_id: r for r in bm25_results}
        for result in vector_results:
            sources.setdefault(result.doc_id, result)

        scores = {}
        for doc_id in doc_ids:
            score = 0.0
            if doc_id in bm25_rank:
                score += 1.0 / (self.k + bm25_rank[doc_id] + 1)
            if doc_id in vector_rank:
                score += 1.0 / (self.k + vector_rank[doc_id] + 1)
            scores[doc_id] = score

        ordered = sorted(doc_ids, key=scores.__getitem__, reverse=True)
        return [
            FusedResult(
                doc_id=doc_id,
                rrf_score=scores[doc_id],
                bm25_score=bm25_results[bm25_rank[doc_id]].score
                if doc_id in bm25_rank
                else None,
                vector_score=vector_results[vector_rank[doc_id]].score
                if doc_id in vector_rank
                else None,
                content=sources[doc_id].content,
                metadata=sources[doc_id].metadata,
            )
            for doc_id in ordered[:top_k]
        ]

    def _convert_bm25_only(
        self, bm25_results: list[Hit], top_k: int
    ) -> list[FusedResult]:
        """仅有BM25结果时的转换"""
        return [
            FusedResult(
                doc_id=result.doc_id,
                rrf_score=1.0 / (self.k + rank + 1),
                bm25_score=result.score,
                vector_score=None,
                content=result.content,
                metadata=result.metadata,
            )
            for rank, result in enumerate(bm25_results[:top_k])
        ]

    def _convert_vector_only(
        self, vector_results: list[Hit], top_k: int
    ) -> list[FusedResult]:
        """仅有向量结果时的转换"""
        return [
            FusedResult(
                doc_id=result.doc_id,
                rrf_score=1.0 / (self.k + rank + 1),
                bm25_score=None,
                vector_score=result.score,
                content=result.content,
                metadata=result.metadata,
            )
            for rank, result in enumerate(vector_results[:top_k])
        ]


GRAPH_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS graph_nodes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        node_key TEXT NOT NULL UNIQUE,
        node_type TEXT NOT NULL,
        node_value TEXT NOT NULL,
        canonical_value TEXT NOT NULL,
        metadata TEXT DEFAULT '{}',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS graph_edges (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        edge_key TEXT NOT NULL UNIQUE,
        source_node_id INTEGER NOT NULL,
        target_node_id INTEGER NOT NULL,
        relation_type TEXT NOT NULL,
        source_memory_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
        weight REAL NOT NULL DEFAULT 1.0,
        confidence REAL NOT NULL DEFAULT 0.8,
        status TEXT NOT NULL DEFAULT 'active',
        metadata TEXT DEFAULT '{}',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY(source_node_id) REFERENCES graph_nodes(id) ON DELETE CASCADE,
        FOREIGN KEY(target_node_id) REFERENCES graph_nodes(id) ON DELETE CASCADE
    )
    """,
)
