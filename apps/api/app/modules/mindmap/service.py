"""MAP stub 存储：进程内可变导图（seed 自 fixtures），支持 CRUD 与乐观锁 409 演示。

正式实现（M2）改为 DB + GraphReader；此处仅供 M0 契约联调。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import demo_data
from app.core.db import async_session_maker
from app.core.errors import NotFoundError
from app.core.protocols import QaNodeCreateCommand, QaNodeCreateResult
from app.core.schemas import MapNode as MapNodeSchema
from app.models import MapEdge, MapNode


class MapStore:
    def __init__(self) -> None:
        self.nodes: dict[str, dict] = {}
        self.edges: dict[str, dict] = {}
        self.reset()

    def reset(self) -> None:
        data = demo_data.clone_map()
        self.nodes = {n["id"]: n for n in data["nodes"]}
        self.edges = {e["id"]: {**e, "kb_id": demo_data.DEMO_KB} for e in data["edges"]}
        for nid in self.nodes:
            demo_data.register_kb(nid, demo_data.DEMO_KB)
        for eid in self.edges:
            demo_data.register_kb(eid, demo_data.DEMO_KB)

    # ---- 读 ----
    def nodes_for(self, kb_id: str) -> list[dict]:
        return [n for n in self.nodes.values() if n["kb_id"] == kb_id]

    def edges_for(self, kb_id: str) -> list[dict]:
        return [e for e in self.edges.values() if e["kb_id"] == kb_id]

    def get_node(self, node_id: str) -> dict | None:
        return self.nodes.get(node_id)

    def sources_for(self, node_id: str) -> list[dict]:
        node = self.nodes.get(node_id)
        if node is None:
            return []
        chunk_by_id = {c["id"]: c for c in demo_data.chunks_fixture}
        anchors: list[dict] = []
        for chunk_id in node.get("chunk_refs", []):
            chunk = chunk_by_id.get(chunk_id)
            if chunk:
                anchors.extend(chunk.get("anchors", []))
        return anchors

    # ---- 写 ----
    def create_node(self, kb_id: str, data: dict) -> dict:
        from app.core.db import new_uuid

        node = {
            "id": new_uuid(),
            "kb_id": kb_id,
            "version": 1,
            "title": data["title"],
            "summary_md": data.get("summary_md", ""),
            "node_type": data.get("node_type", "concept"),
            "chunk_refs": data.get("chunk_refs", []),
            "image_refs": data.get("image_refs", []),
            "meta": data.get("meta", {"created_by": "user", "qa_thread_id": None}),
        }
        self.nodes[node["id"]] = node
        demo_data.register_kb(node["id"], kb_id)
        return node

    def update_node(self, node_id: str, version: int, patch: dict) -> dict:
        node = self.nodes[node_id]
        for key in ("title", "summary_md", "node_type", "chunk_refs", "image_refs", "meta"):
            if patch.get(key) is not None:
                node[key] = patch[key]
        node["version"] = version + 1
        return node

    def delete_node(self, node_id: str, cascade: bool = False) -> None:
        self.nodes.pop(node_id, None)
        # 脱挂或级联删除相关边
        for eid, edge in list(self.edges.items()):
            if edge["src"] == node_id or edge["dst"] == node_id:
                self.edges.pop(eid, None)

    def create_edge(self, kb_id: str, data: dict) -> dict:
        from app.core.db import new_uuid

        edge = {
            "id": new_uuid(),
            "kb_id": kb_id,
            "src": data["src"],
            "dst": data["dst"],
            "relation": data.get("relation", "contains"),
        }
        self.edges[edge["id"]] = edge
        demo_data.register_kb(edge["id"], kb_id)
        return edge

    def delete_edge(self, edge_id: str) -> None:
        self.edges.pop(edge_id, None)

    def merge_nodes(self, target_id: str, source_id: str) -> tuple[dict, list[dict]]:
        """将 source 合入 target，并将关联边重定向到保留节点。"""
        target = self.nodes[target_id]
        source = self.nodes[source_id]

        def unique_refs(*ref_lists: list[str]) -> list[str]:
            return list(dict.fromkeys(ref for refs in ref_lists for ref in refs))

        target["chunk_refs"] = unique_refs(target["chunk_refs"], source["chunk_refs"])
        target["image_refs"] = unique_refs(target["image_refs"], source["image_refs"])
        target["meta"] = {
            **target.get("meta", {}),
            "merged_node_ids": unique_refs(
                target.get("meta", {}).get("merged_node_ids", []), [source_id]
            ),
        }
        target["version"] += 1

        rewritten: dict[tuple[str, str, str], dict] = {}
        for edge in self.edges.values():
            src = target_id if edge["src"] == source_id else edge["src"]
            dst = target_id if edge["dst"] == source_id else edge["dst"]
            # 合并后指向自身的边没有知识表达意义；相同关系只保留一条。
            if src == dst:
                continue
            rewritten.setdefault((src, dst, edge["relation"]), {**edge, "src": src, "dst": dst})

        self.nodes.pop(source_id)
        self.edges = {edge["id"]: edge for edge in rewritten.values()}
        return target, self.edges_for(target["kb_id"])


map_store = MapStore()


class DatabaseMapWriter:
    """持久化 QA 节点与 derived_from 边；同一回答幂等创建。"""

    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession] = async_session_maker
    ) -> None:
        self._sf = session_factory

    async def create_qa_node(self, command: QaNodeCreateCommand) -> QaNodeCreateResult:
        async with self._sf() as session:
            existing = await _node_by_idempotency(session, command.kb_id, command.idempotency_key)
            if existing is not None:
                parent_id = await _parent_for(session, existing.id)
                return QaNodeCreateResult(_node_schema(existing), False, parent_id)

            parent = await _resolve_parent(session, command.kb_id, command.parent_node_id)
            node = MapNode(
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
            session.add(node)
            try:
                await session.flush()
                session.add(
                    MapEdge(
                        kb_id=command.kb_id,
                        src=node.id,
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
                parent_id = await _parent_for(session, existing.id)
                return QaNodeCreateResult(_node_schema(existing), False, parent_id)

            await session.refresh(node)
            demo_data.register_kb(node.id, command.kb_id)
            return QaNodeCreateResult(_node_schema(node), True, parent.id)

    async def persisted_nodes_for(self, kb_id: str) -> list[MapNode]:
        async with self._sf() as session:
            return list(
                (
                    await session.execute(
                        select(MapNode).where(MapNode.kb_id == kb_id).order_by(MapNode.created_at)
                    )
                )
                .scalars()
                .all()
            )

    async def persisted_edges_for(self, kb_id: str) -> list[MapEdge]:
        async with self._sf() as session:
            return list(
                (
                    await session.execute(
                        select(MapEdge).where(MapEdge.kb_id == kb_id).order_by(MapEdge.created_at)
                    )
                )
                .scalars()
                .all()
            )

    async def get_persisted_node(self, node_id: str) -> MapNode | None:
        async with self._sf() as session:
            return await session.get(MapNode, node_id)


async def _node_by_idempotency(
    session: AsyncSession, kb_id: str, idempotency_key: str
) -> MapNode | None:
    return (
        await session.execute(
            select(MapNode).where(
                MapNode.kb_id == kb_id,
                MapNode.idempotency_key == idempotency_key,
            )
        )
    ).scalar_one_or_none()


async def _resolve_parent(session: AsyncSession, kb_id: str, parent_node_id: str | None) -> MapNode:
    if parent_node_id:
        parent = await session.get(MapNode, parent_node_id)
        if parent is None or parent.kb_id != kb_id:
            raise NotFoundError("挂载节点不存在", code="NODE_NOT_FOUND")
        return parent
    parent = (
        await session.execute(
            select(MapNode)
            .where(MapNode.kb_id == kb_id, MapNode.node_type == "chapter")
            .order_by(MapNode.created_at, MapNode.id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if parent is None:
        raise NotFoundError("图谱中没有可挂载节点", code="NODE_PARENT_NOT_FOUND")
    return parent


async def _parent_for(session: AsyncSession, node_id: str) -> str | None:
    return await session.scalar(
        select(MapEdge.dst).where(
            MapEdge.src == node_id,
            MapEdge.relation == "derived_from",
        )
    )


def _node_schema(node: MapNode) -> MapNodeSchema:
    return MapNodeSchema(
        id=node.id,
        kb_id=node.kb_id,
        version=node.version,
        title=node.title,
        summary_md=node.summary_md,
        node_type=node.node_type,
        chunk_refs=node.chunk_refs or [],
        image_refs=node.image_refs or [],
        meta=node.meta or {},
    )


_map_writer = DatabaseMapWriter()


def get_map_writer() -> DatabaseMapWriter:
    return _map_writer
