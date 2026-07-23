"""公共 Pydantic 契约模型。

字段与 interface-spec「核心数据契约」逐字一致；跨模块传递的对象一律以此为准，
字段增删必须走 [contract] 评审。
"""

from __future__ import annotations

from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, Field, model_validator

# ---- 溯源锚点（全系统一等公民）----

Bbox = list[float]  # 页面归一化坐标 [x0, y0, x1, y1]；null 表示整页


class SourceAnchor(BaseModel):
    doc_id: str
    page_no: int
    bbox: Bbox | None = None
    quote: str | None = None


# ---- EXT 产出 ----

# qa：用户提问 / AI 自主提问派生的可检索问题块（见 docs/develop/qa-ingest.md）
ChunkKind = Literal["concept", "example", "exam_question", "qa"]


class Chunk(BaseModel):
    id: str
    kb_id: str
    # doc_id 仅 kind=qa 可为 null（问题不唯一属于某文档，来源经 anchors[].doc_id 表达）；
    # concept/example/exam_question 由生产方（摄取管线/ingest 端点）保证非空。
    doc_id: str | None = None
    readable_md: str
    summary: str
    anchors: list[SourceAnchor] = Field(default_factory=list)
    image_refs: list[str] = Field(default_factory=list)
    kind: ChunkKind
    token_len: int

    @model_validator(mode="after")
    def validate_document_source(self) -> Chunk:
        if self.kind != "qa" and self.doc_id is None:
            raise ValueError("非 QA Chunk 必须关联来源文档")
        return self


ImageCategory = Literal["structural", "data", "decorative", "text_only", "unknown"]
VlmStatus = Literal["skipped", "pending", "done"]


class ImageAsset(BaseModel):
    id: str
    page_id: str
    bbox: Bbox
    thumb_url: str
    category: ImageCategory
    vlm_status: VlmStatus
    vlm_desc: str | None = None


# ---- MAP 产出 ----

NodeType = Literal["chapter", "concept", "example", "exam", "qa"]
EdgeRelation = Literal["contains", "related", "derived_from"]


class MapNode(BaseModel):
    id: str
    kb_id: str
    version: int
    title: str
    summary_md: str
    node_type: NodeType
    chunk_refs: list[str] = Field(default_factory=list)
    image_refs: list[str] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)


class MapEdge(BaseModel):
    id: str
    src: str
    dst: str
    relation: EdgeRelation


class Subgraph(BaseModel):
    """GraphReader.neighborhood 返回结构。"""

    nodes: list[MapNode] = Field(default_factory=list)
    edges: list[MapEdge] = Field(default_factory=list)


# ---- QA 产出 ----

QaRole = Literal["user", "assistant"]


class Citation(BaseModel):
    node_id: str
    anchors: list[SourceAnchor] = Field(default_factory=list)


class QaMessage(BaseModel):
    id: str
    thread_id: str
    role: QaRole
    content_md: str
    citations: list[Citation] = Field(default_factory=list)
    adopted_node_id: str | None = None
    request_id: str | None = None
    generation_status: str = "completed"
    snapshot_of_message_id: str | None = None


# ---- 协同事件 ----

EventType = Literal[
    "doc.ingested",
    "map.node_changed",
    "qa.asked",
    "qa.adopted",
    "member.joined",
]


class SyncEvent(BaseModel):
    cursor: int
    kb_id: str
    actor_id: str | None = None
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: str


# ---- 优化层（ContextCompressor 返回）----


class CompressedContext(BaseModel):
    text: str
    # 压缩后文本片段 → 原始 anchors 的映射，保证溯源可透传
    anchor_map: dict[str, list[SourceAnchor]] = Field(default_factory=dict)
    token_len: int = 0


# ---- 异步任务状态 ----

TaskStatusLiteral = Literal["queued", "running", "done", "failed"]


class TaskStatus(BaseModel):
    status: TaskStatusLiteral
    progress: float = 0.0
    stage: str | None = None
    result_ref: dict[str, Any] | None = None
    error: str | None = None


# ---- 分页封装 ----

ItemT = TypeVar("ItemT")


class Page(BaseModel, Generic[ItemT]):  # noqa: UP046 —— 保持经典写法以兼容 pydantic v2 泛型
    items: list[ItemT]
    total: int
    page: int = 1
    size: int = 20
