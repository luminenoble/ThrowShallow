"""SQLAlchemy 模型汇总导入，确保 Base.metadata 完整（alembic / create_all 用）。"""

from app.models.document import (
    Chunk,
    ChunkTreeNode,
    Document,
    ExamQuestion,
    GateDecision,
    ImageAsset,
    IngestStageRecord,
    Page,
)
from app.models.infra import ApiUsage, TaskRecord
from app.models.mindmap import MapEdge, MapNode, SyncEvent
from app.models.qa import QaMessage, QaThread
from app.models.user import Invite, KbMember, KnowledgeBase, User

__all__ = [
    "User",
    "KnowledgeBase",
    "KbMember",
    "Invite",
    "Document",
    "Page",
    "Chunk",
    "ImageAsset",
    "ExamQuestion",
    "ChunkTreeNode",
    "IngestStageRecord",
    "GateDecision",
    "ApiUsage",
    "TaskRecord",
    "MapNode",
    "MapEdge",
    "SyncEvent",
    "QaThread",
    "QaMessage",
]
