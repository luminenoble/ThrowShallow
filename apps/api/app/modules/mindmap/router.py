"""MAP 思维导图 stub 端点：整图 / 节点边 CRUD（含乐观锁 409）/ 溯源 / 重建。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.rbac import (
    RoleContext,
    assert_member,
    get_current_user,
    register_kb_resolver,
    require_role,
)
from app.core.schemas import MapEdge, MapNode, SourceAnchor
from app.core.tasks import TaskContext, get_task_service
from app.demo_data import kb_of
from app.models import User
from app.modules.mindmap.service import map_store

router = APIRouter(tags=["mindmap"])

# 资源→kb 解析器
register_kb_resolver("node_id", lambda _s, v: _resolve(v))
register_kb_resolver("edge_id", lambda _s, v: _resolve(v))


async def _resolve(value: str) -> str | None:
    return kb_of(value)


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


@router.get("/kbs/{kb_id}/map")
async def get_map(kb_id: str, ctx: RoleContext = Depends(require_role("viewer"))) -> dict:
    nodes = [MapNode(**n).model_dump() for n in map_store.nodes_for(kb_id)]
    edges = [MapEdge(**e).model_dump() for e in map_store.edges_for(kb_id)]
    return {"nodes": nodes, "edges": edges}


@router.post("/map/nodes", response_model=MapNode, status_code=201)
async def create_node(
    body: NodeCreateIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MapNode:
    await assert_member(session, body.kb_id, user.id, "editor")
    node = map_store.create_node(body.kb_id, body.model_dump())
    return MapNode(**node)


@router.get("/map/nodes/{node_id}", response_model=MapNode)
async def get_node(node_id: str, ctx: RoleContext = Depends(require_role("viewer"))) -> MapNode:
    from app.core.errors import NotFoundError

    node = map_store.get_node(node_id)
    if node is None:
        raise NotFoundError("节点不存在", code="NODE_NOT_FOUND")
    return MapNode(**node)


@router.patch("/map/nodes/{node_id}", response_model=MapNode)
async def update_node(
    node_id: str, body: NodeUpdateIn, ctx: RoleContext = Depends(require_role("editor"))
) -> MapNode:
    from app.core.errors import ConflictError, NotFoundError

    node = map_store.get_node(node_id)
    if node is None:
        raise NotFoundError("节点不存在", code="NODE_NOT_FOUND")
    if body.version != node["version"]:
        raise ConflictError(
            "他人已修改该节点",
            code="VERSION_CONFLICT",
            detail={"current_version": node["version"], "node": MapNode(**node).model_dump()},
        )
    updated = map_store.update_node(node_id, body.version, body.model_dump())
    return MapNode(**updated)


@router.delete("/map/nodes/{node_id}", status_code=204)
async def delete_node(
    node_id: str, cascade: bool = False, ctx: RoleContext = Depends(require_role("editor"))
) -> None:
    map_store.delete_node(node_id, cascade=cascade)


@router.get("/map/nodes/{node_id}/sources")
async def node_sources(
    node_id: str, ctx: RoleContext = Depends(require_role("viewer"))
) -> dict:
    anchors = [SourceAnchor(**a).model_dump() for a in map_store.sources_for(node_id)]
    return {"anchors": anchors}


@router.post("/map/edges", response_model=MapEdge, status_code=201)
async def create_edge(
    body: EdgeCreateIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MapEdge:
    await assert_member(session, body.kb_id, user.id, "editor")
    edge = map_store.create_edge(body.kb_id, body.model_dump())
    return MapEdge(**edge)


@router.delete("/map/edges/{edge_id}", status_code=204)
async def delete_edge(edge_id: str, ctx: RoleContext = Depends(require_role("editor"))) -> None:
    map_store.delete_edge(edge_id)


@router.post("/kbs/{kb_id}/map/rebuild", status_code=202)
async def rebuild_map(
    kb_id: str,
    background: BackgroundTasks,
    ctx: RoleContext = Depends(require_role("editor")),
) -> dict:
    async def _job(task_ctx: TaskContext, payload: dict) -> dict:
        await task_ctx.update(progress=0.5, stage="skeleton")
        return {"kb_id": payload["kb_id"], "nodes": len(map_store.nodes_for(payload["kb_id"]))}

    task_id = await get_task_service().enqueue(
        _job, {"kb_id": kb_id}, kb_id=kb_id, module="mindmap", background=background
    )
    return {"task_id": task_id}
