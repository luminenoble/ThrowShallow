"""MAP 数据库服务：导图 CRUD、乐观锁、节点合并与溯源聚合。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import async_session_maker
from app.core.errors import ConflictError, NotFoundError, ValidationFailed
from app.core.protocols import QaNodeCreateCommand, QaNodeCreateResult
from app.core.schemas import MapEdge as MapEdgeSchema
from app.core.schemas import MapNode as MapNodeSchema
from app.models import Chunk
from app.models import MapEdge as MapEdgeRow
from app.models import MapNode as MapNodeRow
from app.models import QaMessage as QaMessageRow


def _node_schema(row: MapNodeRow) -> MapNodeSchema:
    return MapNodeSchema(
        id=row.id,
        kb_id=row.kb_id,
        version=row.version,
        title=row.title,
        summary_md=row.summary_md,
        node_type=row.node_type,
        chunk_refs=row.chunk_refs or [],
        image_refs=row.image_refs or [],
        meta=row.meta or {},
    )


def _edge_schema(row: MapEdgeRow) -> MapEdgeSchema:
    return MapEdgeSchema(id=row.id, src=row.src, dst=row.dst, relation=row.relation)


def _unique_refs(*groups: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(ref for group in groups for ref in group))


class MindMapService:
    """以短事务读写 MAP 表，供 REST 路由和后续 GraphReader 复用。"""

    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession] = async_session_maker
    ) -> None:
        self._sf = session_factory

    async def graph_for(self, kb_id: str) -> tuple[list[MapNodeSchema], list[MapEdgeSchema]]:
        async with self._sf() as session:
            node_stmt = (
                select(MapNodeRow)
                .where(MapNodeRow.kb_id == kb_id)
                .order_by(MapNodeRow.created_at, MapNodeRow.id)
            )
            edge_stmt = (
                select(MapEdgeRow)
                .where(MapEdgeRow.kb_id == kb_id)
                .order_by(MapEdgeRow.created_at, MapEdgeRow.id)
            )
            nodes = list((await session.execute(node_stmt)).scalars())
            edges = list((await session.execute(edge_stmt)).scalars())
            return [_node_schema(row) for row in nodes], [_edge_schema(row) for row in edges]

    async def node_for(self, node_id: str) -> MapNodeSchema | None:
        async with self._sf() as session:
            row = await session.get(MapNodeRow, node_id)
            return _node_schema(row) if row else None

    async def sources_for(self, node_id: str) -> list[dict[str, Any]]:
        async with self._sf() as session:
            node = await session.get(MapNodeRow, node_id)
            if node is None:
                raise NotFoundError("节点不存在", code="NODE_NOT_FOUND")
            refs = list(node.chunk_refs or [])
            if not refs:
                return []
            stmt = select(Chunk).where(Chunk.kb_id == node.kb_id, Chunk.id.in_(refs))
            rows = list((await session.execute(stmt)).scalars())
            by_id = {row.id: row for row in rows}
            anchors: list[dict[str, Any]] = []
            for chunk_id in refs:
                chunk = by_id.get(chunk_id)
                if chunk:
                    anchors.extend(chunk.anchors or [])
            return anchors

    async def create_node(self, kb_id: str, data: dict[str, Any]) -> MapNodeSchema:
        meta = {"created_by": "user", "qa_thread_id": None, **(data.get("meta") or {})}
        async with self._sf() as session:
            row = MapNodeRow(
                kb_id=kb_id,
                title=data["title"],
                summary_md=data.get("summary_md", ""),
                node_type=data.get("node_type", "concept"),
                chunk_refs=data.get("chunk_refs") or [],
                image_refs=data.get("image_refs") or [],
                meta=meta,
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return _node_schema(row)

    async def update_node(
        self, node_id: str, expected_version: int, patch: dict[str, Any]
    ) -> MapNodeSchema:
        allowed = {"title", "summary_md", "node_type", "chunk_refs", "image_refs", "meta"}
        values = {
            key: value
            for key, value in patch.items()
            if key in allowed and value is not None
        }
        values["version"] = expected_version + 1

        async with self._sf() as session:
            stmt = (
                update(MapNodeRow)
                .where(MapNodeRow.id == node_id, MapNodeRow.version == expected_version)
                .values(**values)
            )
            result = await session.execute(stmt)
            if result.rowcount != 1:
                await session.rollback()
                current = await session.get(MapNodeRow, node_id)
                if current is None:
                    raise NotFoundError("节点不存在", code="NODE_NOT_FOUND")
                current_schema = _node_schema(current)
                raise ConflictError(
                    "他人已修改该节点",
                    code="VERSION_CONFLICT",
                    detail={
                        "current_version": current.version,
                        "node": current_schema.model_dump(mode="json"),
                    },
                )
            await session.commit()
            row = await session.get(MapNodeRow, node_id)
            if row is None:  # pragma: no cover - 同一事务更新成功后不可能消失
                raise NotFoundError("节点不存在", code="NODE_NOT_FOUND")
            return _node_schema(row)

    async def delete_node(self, node_id: str, *, cascade: bool = False) -> str:
        """删除节点；默认将 contains 子节点提升，cascade 时删除整棵子树。"""

        async with self._sf() as session:
            node = await session.get(MapNodeRow, node_id)
            if node is None:
                raise NotFoundError("节点不存在", code="NODE_NOT_FOUND")
            kb_id = node.kb_id
            edge_stmt = select(MapEdgeRow).where(MapEdgeRow.kb_id == kb_id)
            edges = list((await session.execute(edge_stmt)).scalars())

            if cascade:
                delete_ids = _descendant_ids(node_id, edges)
                await session.execute(
                    update(QaMessageRow)
                    .where(QaMessageRow.adopted_node_id.in_(delete_ids))
                    .values(adopted_node_id=None)
                )
                await session.execute(
                    delete(MapEdgeRow).where(
                        MapEdgeRow.kb_id == kb_id,
                        (MapEdgeRow.src.in_(delete_ids) | MapEdgeRow.dst.in_(delete_ids)),
                    )
                )
                await session.execute(delete(MapNodeRow).where(MapNodeRow.id.in_(delete_ids)))
            else:
                parents = [
                    edge.src
                    for edge in edges
                    if edge.dst == node_id and edge.relation == "contains"
                ]
                children = [
                    edge.dst
                    for edge in edges
                    if edge.src == node_id and edge.relation == "contains"
                ]
                incident_ids = [
                    edge.id for edge in edges if edge.src == node_id or edge.dst == node_id
                ]
                if incident_ids:
                    await session.execute(delete(MapEdgeRow).where(MapEdgeRow.id.in_(incident_ids)))
                await session.execute(
                    update(QaMessageRow)
                    .where(QaMessageRow.adopted_node_id == node_id)
                    .values(adopted_node_id=None)
                )

                existing = {
                    (edge.src, edge.dst, edge.relation)
                    for edge in edges
                    if edge.id not in incident_ids
                }
                for parent_id in parents:
                    for child_id in children:
                        key = (parent_id, child_id, "contains")
                        if parent_id != child_id and key not in existing:
                            session.add(
                                MapEdgeRow(
                                    kb_id=kb_id,
                                    src=parent_id,
                                    dst=child_id,
                                    relation="contains",
                                )
                            )
                            existing.add(key)
                await session.delete(node)

            await session.commit()
            return kb_id

    async def create_edge(self, kb_id: str, data: dict[str, Any]) -> MapEdgeSchema:
        src_id = data["src"]
        dst_id = data["dst"]
        relation = data.get("relation", "contains")
        if src_id == dst_id:
            raise ValidationFailed("节点不能连接到自身", code="EDGE_INVALID")

        async with self._sf() as session:
            nodes_stmt = select(MapNodeRow).where(MapNodeRow.id.in_([src_id, dst_id]))
            nodes = list((await session.execute(nodes_stmt)).scalars())
            if len(nodes) != 2 or any(node.kb_id != kb_id for node in nodes):
                raise ValidationFailed("边的节点必须属于同一知识库", code="EDGE_INVALID")
            duplicate_stmt = select(MapEdgeRow.id).where(
                MapEdgeRow.kb_id == kb_id,
                MapEdgeRow.src == src_id,
                MapEdgeRow.dst == dst_id,
                MapEdgeRow.relation == relation,
            )
            if await session.scalar(duplicate_stmt):
                raise ConflictError("关系已存在", code="EDGE_ALREADY_EXISTS")

            row = MapEdgeRow(kb_id=kb_id, src=src_id, dst=dst_id, relation=relation)
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return _edge_schema(row)

    async def delete_edge(self, edge_id: str) -> MapEdgeSchema:
        async with self._sf() as session:
            row = await session.get(MapEdgeRow, edge_id)
            if row is None:
                raise NotFoundError("关系不存在", code="EDGE_NOT_FOUND")
            schema = _edge_schema(row)
            await session.delete(row)
            await session.commit()
            return schema

    async def merge_nodes(
        self,
        target_id: str,
        source_id: str,
        target_version: int,
        source_version: int,
    ) -> tuple[MapNodeSchema, list[MapEdgeSchema]]:
        """将 source 合入 target，并在同一事务中重定向和去重相关边。"""

        if target_id == source_id:
            raise ValidationFailed("不能合并同一个节点", code="NODE_MERGE_INVALID")

        async with self._sf() as session:
            node_stmt = (
                select(MapNodeRow)
                .where(MapNodeRow.id.in_([target_id, source_id]))
                .with_for_update()
            )
            rows = list((await session.execute(node_stmt)).scalars())
            by_id = {row.id: row for row in rows}
            target = by_id.get(target_id)
            source = by_id.get(source_id)
            if target is None or source is None:
                raise NotFoundError("待合并节点不存在", code="NODE_NOT_FOUND")
            if target.kb_id != source.kb_id:
                raise ValidationFailed("只能合并同一知识库中的节点", code="NODE_MERGE_INVALID")
            if target.version != target_version or source.version != source_version:
                raise ConflictError(
                    "节点已被其他成员修改，请刷新后重试",
                    code="VERSION_CONFLICT",
                    detail={
                        "target": _node_schema(target).model_dump(mode="json"),
                        "source": _node_schema(source).model_dump(mode="json"),
                    },
                )

            target.chunk_refs = _unique_refs(target.chunk_refs or [], source.chunk_refs or [])
            target.image_refs = _unique_refs(target.image_refs or [], source.image_refs or [])
            target.meta = {
                **(target.meta or {}),
                "merged_node_ids": _unique_refs(
                    (target.meta or {}).get("merged_node_ids", []), [source_id]
                ),
            }
            target.version += 1

            edge_stmt = (
                select(MapEdgeRow)
                .where(MapEdgeRow.kb_id == target.kb_id)
                .order_by(MapEdgeRow.id)
                .with_for_update()
            )
            edges = list((await session.execute(edge_stmt)).scalars())
            # 未受影响的边优先保留；重定向后形成的自环和重复边删除。
            edges.sort(key=lambda edge: (edge.src == source_id or edge.dst == source_id, edge.id))
            seen: set[tuple[str, str, str]] = set()
            for edge in edges:
                src = target_id if edge.src == source_id else edge.src
                dst = target_id if edge.dst == source_id else edge.dst
                key = (src, dst, edge.relation)
                if src == dst or key in seen:
                    await session.delete(edge)
                    continue
                edge.src = src
                edge.dst = dst
                seen.add(key)

            await session.execute(
                update(QaMessageRow)
                .where(QaMessageRow.adopted_node_id == source_id)
                .values(adopted_node_id=target_id)
            )
            await session.flush()
            await session.delete(source)
            await session.commit()
            await session.refresh(target)
            remaining_stmt = (
                select(MapEdgeRow)
                .where(MapEdgeRow.kb_id == target.kb_id)
                .order_by(MapEdgeRow.created_at, MapEdgeRow.id)
            )
            remaining = list((await session.execute(remaining_stmt)).scalars())
            return _node_schema(target), [_edge_schema(edge) for edge in remaining]

    async def count_nodes(self, kb_id: str) -> int:
        nodes, _ = await self.graph_for(kb_id)
        return len(nodes)

    async def create_qa_node(self, command: QaNodeCreateCommand) -> QaNodeCreateResult:
        """Idempotently persist a QA node and its derived_from relationship."""

        async with self._sf() as session:
            existing = await _node_by_idempotency(
                session, command.kb_id, command.idempotency_key
            )
            if existing is not None:
                return QaNodeCreateResult(
                    node=_node_schema(existing),
                    created=False,
                    parent_node_id=await _derived_parent_id(session, existing.id),
                )

            parent = await _resolve_qa_parent(
                session, command.kb_id, command.parent_node_id
            )
            row = MapNodeRow(
                kb_id=command.kb_id,
                version=1,
                title=command.title,
                summary_md=command.summary_md,
                node_type="qa",
                chunk_refs=[command.qa_chunk_id],
                image_refs=[],
                meta={
                    "created_by": command.created_by,
                    "qa_thread_id": command.thread_id,
                    "qa_message_id": command.answer_message_id,
                },
                idempotency_key=command.idempotency_key,
            )
            session.add(row)
            try:
                await session.flush()
                session.add(
                    MapEdgeRow(
                        kb_id=command.kb_id,
                        src=row.id,
                        dst=parent.id,
                        relation="derived_from",
                    )
                )
                await session.commit()
            except IntegrityError:
                await session.rollback()
                existing = await _node_by_idempotency(
                    session, command.kb_id, command.idempotency_key
                )
                if existing is None:
                    raise
                return QaNodeCreateResult(
                    node=_node_schema(existing),
                    created=False,
                    parent_node_id=await _derived_parent_id(session, existing.id),
                )

            await session.refresh(row)
            return QaNodeCreateResult(
                node=_node_schema(row),
                created=True,
                parent_node_id=parent.id,
            )


def _descendant_ids(root_id: str, edges: list[MapEdgeRow]) -> set[str]:
    children: dict[str, list[str]] = {}
    for edge in edges:
        if edge.relation == "contains":
            children.setdefault(edge.src, []).append(edge.dst)
    result = {root_id}
    stack = [root_id]
    while stack:
        current = stack.pop()
        for child in children.get(current, []):
            if child not in result:
                result.add(child)
                stack.append(child)
    return result


async def _node_by_idempotency(
    session: AsyncSession, kb_id: str, idempotency_key: str
) -> MapNodeRow | None:
    return (
        await session.execute(
            select(MapNodeRow).where(
                MapNodeRow.kb_id == kb_id,
                MapNodeRow.idempotency_key == idempotency_key,
            )
        )
    ).scalar_one_or_none()


async def _resolve_qa_parent(
    session: AsyncSession, kb_id: str, parent_node_id: str | None
) -> MapNodeRow:
    if parent_node_id:
        parent = await session.get(MapNodeRow, parent_node_id)
        if parent is None or parent.kb_id != kb_id:
            raise NotFoundError("挂载节点不存在", code="NODE_NOT_FOUND")
        return parent

    parent = (
        await session.execute(
            select(MapNodeRow)
            .where(MapNodeRow.kb_id == kb_id, MapNodeRow.node_type == "chapter")
            .order_by(MapNodeRow.created_at, MapNodeRow.id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if parent is None:
        raise NotFoundError("图谱中没有可挂载节点", code="NODE_PARENT_NOT_FOUND")
    return parent


async def _derived_parent_id(session: AsyncSession, node_id: str) -> str | None:
    return await session.scalar(
        select(MapEdgeRow.dst).where(
            MapEdgeRow.src == node_id,
            MapEdgeRow.relation == "derived_from",
        )
    )


async def resolve_node_kb(session: AsyncSession, node_id: str) -> str | None:
    return await session.scalar(select(MapNodeRow.kb_id).where(MapNodeRow.id == node_id))


async def resolve_edge_kb(session: AsyncSession, edge_id: str) -> str | None:
    return await session.scalar(select(MapEdgeRow.kb_id).where(MapEdgeRow.id == edge_id))


_service = MindMapService()


def get_mindmap_service() -> MindMapService:
    return _service


def get_map_writer() -> MindMapService:
    """Return the MAP service through the QA-facing MapWriter Protocol."""

    return _service
