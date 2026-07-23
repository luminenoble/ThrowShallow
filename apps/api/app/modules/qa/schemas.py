"""QA 模块内部数据结构，不扩张跨模块公共契约。"""

from __future__ import annotations

from uuid import uuid4

from pydantic import BaseModel, Field

from app.core.schemas import Chunk, Citation, MapNode


class ThreadCreateIn(BaseModel):
    title: str = "新对话"


class AskIn(BaseModel):
    question: str
    thread_id: str | None = None
    request_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)


class AdoptIn(BaseModel):
    parent_node_id: str | None = None
    title: str | None = None
    summary_md: str | None = None


class QaEvidence(BaseModel):
    """一个可被回答引用的图谱节点及其原始内容块。"""

    node: MapNode
    chunks: list[Chunk] = Field(default_factory=list)


class QaAnswer(BaseModel):
    content_md: str
    citations: list[Citation] = Field(default_factory=list)
    evidence_chunk_ids: list[str] = Field(default_factory=list)
    metrics: dict[str, float | int] = Field(default_factory=dict)
