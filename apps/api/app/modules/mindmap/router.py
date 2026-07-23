"""MAP 思维导图端点：数据库 CRUD（含乐观锁 409）、溯源与重建任务。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.errors import ForbiddenError
from app.core.events import get_event_bus
from app.core.rbac import (
    RoleContext,
    assert_member,
    get_current_user,
    register_kb_resolver,
    require_role,
)
from app.core.schemas import MapEdge, MapNode, SourceAnchor
from app.core.tasks import TaskContext, get_task_service
from app.models import User
from app.modules.mindmap.service import (
    get_mindmap_service,
    resolve_edge_kb,
    resolve_node_kb,
)

router = APIRouter(tags=["mindmap"])

# 资源→kb 解析器直接查询持久化表，不再依赖进程内注册表。
register_kb_resolver("node_id", resolve_node_kb)
register_kb_resolver("edge_id", resolve_edge_kb)

service = get_mindmap_service()


async def _emit_map_change(kb_id: str, actor_id: str, node_ids: list[str], op: str) -> None:
    await get_event_bus().emit(
        kb_id,
        "map.node_changed",
        {"node_ids": node_ids, "op": op},
        actor_id=actor_id,
    )


class NodeCreateIn(BaseModel):
    kb_id: str
    title: str
    node_type: str = "concept"
    summary_md: str = ""
    chunk_refs: list[str] = Field(default_factory=list)
    image_refs: list[str] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)


class NodeUpdateIn(BaseModel):
    version: int
    title: str | None = None
    summary_md: str | None = None
    node_type: str | None = None
    chunk_refs: list[str] | None = None
    image_refs: list[str] | None = None
    meta: dict[str, Any] | None = None


class EdgeCreateIn(BaseModel):
    kb_id: str
    src: str
    dst: str
    relation: str = "contains"


class NodeMergeIn(BaseModel):
    source_id: str
    target_version: int
    source_version: int


class NodeMergeOut(BaseModel):
    node: MapNode
    removed_node_id: str
    edges: list[MapEdge]


@router.get("/kbs/{kb_id}/map")
async def get_map(kb_id: str, _ctx: RoleContext = Depends(require_role("viewer"))) -> dict:
    nodes, edges = await service.graph_for(kb_id)
    return {
        "nodes": [node.model_dump(mode="json") for node in nodes],
        "edges": [edge.model_dump(mode="json") for edge in edges],
    }


@router.post("/map/nodes", response_model=MapNode, status_code=201)
async def create_node(
    body: NodeCreateIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MapNode:
    await assert_member(session, body.kb_id, user.id, "editor")
    node = await service.create_node(body.kb_id, body.model_dump())
    await _emit_map_change(body.kb_id, user.id, [node.id], "create")
    return node


@router.get("/map/nodes/{node_id}", response_model=MapNode)
async def get_node(node_id: str, ctx: RoleContext = Depends(require_role("viewer"))) -> MapNode:
    from app.core.errors import NotFoundError

    node = await service.node_for(node_id)
    if node is None:
        raise NotFoundError("节点不存在", code="NODE_NOT_FOUND")
    return node


@router.patch("/map/nodes/{node_id}", response_model=MapNode)
async def update_node(
    node_id: str, body: NodeUpdateIn, ctx: RoleContext = Depends(require_role("editor"))
) -> MapNode:
    updated = await service.update_node(
        node_id, body.version, body.model_dump(exclude={"version"}, exclude_none=True)
    )
    await _emit_map_change(ctx.kb_id, ctx.user.id, [node_id], "update")
    return updated


@router.delete("/map/nodes/{node_id}", status_code=204)
async def delete_node(
    node_id: str, cascade: bool = False, ctx: RoleContext = Depends(require_role("editor"))
) -> None:
    if cascade and ctx.role != "owner":
        raise ForbiddenError("级联删除需要知识库所有者权限", code="ROLE_REQUIRED")
    kb_id = await service.delete_node(node_id, cascade=cascade)
    await _emit_map_change(kb_id, ctx.user.id, [node_id], "delete")


@router.post("/map/nodes/{node_id}/merge", response_model=NodeMergeOut)
async def merge_nodes(
    node_id: str,
    body: NodeMergeIn,
    ctx: RoleContext = Depends(require_role("editor")),
) -> NodeMergeOut:
    """把一个相近知识点合并到当前节点，保留目标节点并迁移关联资料和边。"""
    node, edges = await service.merge_nodes(
        node_id,
        body.source_id,
        body.target_version,
        body.source_version,
    )
    await _emit_map_change(node.kb_id, ctx.user.id, [node_id, body.source_id], "merge")
    return NodeMergeOut(
        node=node,
        removed_node_id=body.source_id,
        edges=edges,
    )


@router.get("/map/nodes/{node_id}/sources")
async def node_sources(
    node_id: str, ctx: RoleContext = Depends(require_role("viewer"))
) -> dict:
    anchors = [
        SourceAnchor(**anchor).model_dump(mode="json")
        for anchor in await service.sources_for(node_id)
    ]
    return {"anchors": anchors}


@router.post("/map/edges", response_model=MapEdge, status_code=201)
async def create_edge(
    body: EdgeCreateIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MapEdge:
    await assert_member(session, body.kb_id, user.id, "editor")
    edge = await service.create_edge(body.kb_id, body.model_dump())
    await _emit_map_change(body.kb_id, user.id, [edge.src, edge.dst], "edge_create")
    return edge


@router.delete("/map/edges/{edge_id}", status_code=204)
async def delete_edge(edge_id: str, ctx: RoleContext = Depends(require_role("editor"))) -> None:
    edge = await service.delete_edge(edge_id)
    await _emit_map_change(ctx.kb_id, ctx.user.id, [edge.src, edge.dst], "edge_delete")


@router.post("/kbs/{kb_id}/map/rebuild", status_code=202)
async def rebuild_map(
    kb_id: str,
    background: BackgroundTasks,
    ctx: RoleContext = Depends(require_role("editor")),
) -> dict:
    async def _job(task_ctx: TaskContext, payload: dict) -> dict:
        await task_ctx.update(progress=0.5, stage="skeleton")
        return {"kb_id": payload["kb_id"], "nodes": await service.count_nodes(payload["kb_id"])}

    task_id = await get_task_service().enqueue(
        _job, {"kb_id": kb_id}, kb_id=kb_id, module="mindmap", background=background
    )
    return {"task_id": task_id}
