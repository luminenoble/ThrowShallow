"""QA 问答 stub 端点：线程/消息、SSE 流式 ask（回放 fixtures）、adopt。"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.errors import NotFoundError
from app.core.rbac import RoleContext, register_kb_resolver, require_role
from app.core.schemas import QaMessage
from app.demo_data import ask_stream_fixture, ids, kb_of
from app.modules.qa.service import qa_store

router = APIRouter(tags=["qa"])

register_kb_resolver("thread_id", lambda _s, v: _resolve(v))
register_kb_resolver("message_id", lambda _s, v: _resolve(v))


async def _resolve(value: str) -> str | None:
    return kb_of(value)


class ThreadCreateIn(BaseModel):
    title: str = "新对话"


class AskIn(BaseModel):
    question: str
    thread_id: str | None = None


class AdoptIn(BaseModel):
    parent_node_id: str | None = None


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/kbs/{kb_id}/qa/threads")
async def list_threads(kb_id: str, ctx: RoleContext = Depends(require_role("viewer"))) -> dict:
    items = qa_store.threads_for(kb_id)
    return {"items": items, "total": len(items), "page": 1, "size": len(items)}


@router.post("/kbs/{kb_id}/qa/threads", status_code=201)
async def create_thread(
    kb_id: str, body: ThreadCreateIn, ctx: RoleContext = Depends(require_role("viewer"))
) -> dict:
    return qa_store.create_thread(kb_id, body.title, ctx.user.id)


@router.get("/threads/{thread_id}/messages")
async def list_messages(
    thread_id: str, ctx: RoleContext = Depends(require_role("viewer"))
) -> dict:
    items = [QaMessage(**m).model_dump() for m in qa_store.messages_for(thread_id)]
    return {"items": items, "total": len(items), "page": 1, "size": len(items)}


@router.post("/kbs/{kb_id}/qa/ask")
async def ask(kb_id: str, body: AskIn, ctx: RoleContext = Depends(require_role("viewer"))):
    # 线程：沿用传入或新建
    if body.thread_id and body.thread_id in qa_store.threads:
        thread_id = body.thread_id
    else:
        thread_id = qa_store.create_thread(kb_id, body.question[:20] or "新对话", ctx.user.id)["id"]

    qa_store.add_message(kb_id, thread_id, "user", body.question)
    assistant = qa_store.add_message(
        kb_id,
        thread_id,
        "assistant",
        ask_stream_fixture["answer_md"],
        ask_stream_fixture["citations"],
    )

    async def event_stream() -> AsyncIterator[str]:
        yield _sse("meta", {"thread_id": thread_id, "message_id": assistant["id"]})
        for delta in ask_stream_fixture["deltas"]:
            yield _sse("delta", {"text": delta})
        yield _sse("citations", {"citations": ask_stream_fixture["citations"]})
        yield _sse("done", {"message_id": assistant["id"]})

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/qa/messages/{message_id}/adopt")
async def adopt(
    message_id: str, body: AdoptIn, ctx: RoleContext = Depends(require_role("editor"))
) -> dict:
    message = qa_store.get_message(message_id)
    if message is None:
        raise NotFoundError("消息不存在", code="MESSAGE_NOT_FOUND")
    if message["role"] != "assistant":
        raise NotFoundError("只能采纳助手回答", code="MESSAGE_NOT_ADOPTABLE")
    # stub：正式实现经 HTTP 调 MAP 建 node_type=qa 节点；此处回填演示 qa 节点 id
    adopted_node_id = ids["QA_NODE"]
    message["adopted_node_id"] = adopted_node_id
    return {"adopted_node_id": adopted_node_id, "message": QaMessage(**message).model_dump()}
