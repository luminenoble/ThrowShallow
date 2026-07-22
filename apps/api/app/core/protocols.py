"""跨模块内部服务契约（Python Protocol）。

避免模块间直接 import 实现——需要对方能力时依赖这些 Protocol 或走 HTTP 契约。
签名照抄 interface-spec「内部服务契约」。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from app.core.schemas import Chunk, CompressedContext, ImageAsset, MapNode, SourceAnchor, Subgraph


@dataclass(frozen=True)
class QuestionIngestCommand:
    idempotency_key: str
    kb_id: str
    text: str
    origin: str
    thread_id: str
    question_message_id: str
    answer_message_id: str
    cited_chunk_ids: list[str]


@dataclass(frozen=True)
class QuestionIngestResult:
    chunk_id: str
    created: bool
    anchors: list[SourceAnchor]
    section_id: str | None = None


@dataclass(frozen=True)
class QaNodeCreateCommand:
    idempotency_key: str
    kb_id: str
    title: str
    summary_md: str
    qa_chunk_id: str
    thread_id: str
    answer_message_id: str
    created_by: str
    parent_node_id: str | None = None


@dataclass(frozen=True)
class QaNodeCreateResult:
    node: MapNode
    created: bool
    parent_node_id: str | None


@runtime_checkable
class Retriever(Protocol):
    """EXT 实现，QA/MAP 消费。"""

    async def search(
        self,
        kb_id: str,
        query: str,
        k: int,
        kinds: list[str] | None = None,
        granularity: str = "chunk",
    ) -> list[Chunk]:
        """granularity：chunk（默认，碎块）| section（返回 section 摘要作载体 Chunk）|
        auto（宽泛问题自动升到 section）。section 结果的 id 为树节点 id，非存储 chunk。"""
        ...


@runtime_checkable
class ContextCompressor(Protocol):
    """EXT 实现，QA 消费。"""

    async def compress(
        self, query: str, chunks: list[Chunk], token_budget: int
    ) -> CompressedContext:
        """返回压缩后文本；必须透传 anchors 映射。"""
        ...


@runtime_checkable
class ImageGate(Protocol):
    """EXT 实现，QA/MAP 消费。"""

    async def ensure_analyzed(self, image_id: str, reason: str) -> ImageAsset:
        """按需触发 VLM；已识别直接返回缓存结果。"""
        ...


@runtime_checkable
class GraphReader(Protocol):
    """MAP 实现，QA 消费。"""

    async def neighborhood(self, node_ids: list[str], hops: int = 1) -> Subgraph: ...


@runtime_checkable
class QuestionIngestor(Protocol):
    """EXT 实现，QA 在 adopt 时同步调用。"""

    async def ingest_question(self, command: QuestionIngestCommand) -> QuestionIngestResult: ...


@runtime_checkable
class MapWriter(Protocol):
    """MAP 实现，QA 在 adopt 时幂等创建节点与关系。"""

    async def create_qa_node(self, command: QaNodeCreateCommand) -> QaNodeCreateResult: ...


@runtime_checkable
class EventBus(Protocol):
    """基座实现，全模块消费。"""

    async def emit(self, kb_id: str, event_type: str, payload: dict) -> int: ...
