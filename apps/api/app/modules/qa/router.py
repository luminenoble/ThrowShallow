"""QA 问答端点：数据库线程/消息、Graph-RAG 编排与 SSE 输出。"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from time import perf_counter

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.core.errors import ValidationFailed
from app.core.events import get_event_bus
from app.core.rbac import RoleContext, register_kb_resolver, require_role
from app.modules.qa.orchestrator import QaOrchestrator, get_qa_orchestrator
from app.modules.qa.schemas import AdoptIn, AskIn, ThreadCreateIn
from app.modules.qa.service import (
    QaService,
    get_qa_service,
    resolve_message_kb,
    resolve_thread_kb,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["qa"])

register_kb_resolver("thread_id", resolve_thread_kb)
register_kb_resolver("message_id", resolve_message_kb)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _delta_chunks(content: str, size: int = 24):
    for offset in range(0, len(content), size):
        yield content[offset : offset + size]


@router.get("/kbs/{kb_id}/qa/threads")
async def list_threads(
    kb_id: str,
    _ctx: RoleContext = Depends(require_role("viewer")),
    service: QaService = Depends(get_qa_service),
) -> dict:
    items = await service.threads_for(kb_id)
    return {"items": items, "total": len(items), "page": 1, "size": len(items)}


@router.post("/kbs/{kb_id}/qa/threads", status_code=201)
async def create_thread(
    kb_id: str,
    body: ThreadCreateIn,
    ctx: RoleContext = Depends(require_role("viewer")),
    service: QaService = Depends(get_qa_service),
) -> dict:
    title = body.title.strip() or "新对话"
    if len(title) > 200:
        raise ValidationFailed("线程标题不能超过 200 个字符")
    return await service.create_thread(kb_id, title, ctx.user.id)


@router.post("/qa/threads/{thread_id}/fork", status_code=201)
async def fork_thread(
    thread_id: str,
    ctx: RoleContext = Depends(require_role("viewer")),
    service: QaService = Depends(get_qa_service),
) -> dict:
    return await service.fork_thread(thread_id, ctx.user.id)


@router.get("/threads/{thread_id}/messages")
async def list_messages(
    thread_id: str,
    _ctx: RoleContext = Depends(require_role("viewer")),
    service: QaService = Depends(get_qa_service),
) -> dict:
    items = await service.messages_for(thread_id)
    return {"items": items, "total": len(items), "page": 1, "size": len(items)}


@router.post("/kbs/{kb_id}/qa/ask")
async def ask(
    kb_id: str,
    body: AskIn,
    ctx: RoleContext = Depends(require_role("viewer")),
    service: QaService = Depends(get_qa_service),
    orchestrator: QaOrchestrator = Depends(get_qa_orchestrator),
):
    question = body.question.strip()
    if not question:
        raise ValidationFailed("问题不能为空")
    if len(question) > 4000:
        raise ValidationFailed("问题不能超过 4000 个字符")
    exchange = await service.start_exchange(
        kb_id, question, ctx.user.id, body.thread_id, body.request_id
    )
    request_started = perf_counter()

    async def event_stream() -> AsyncIterator[str]:
        yield _sse(
            "meta",
            {
                "thread_id": exchange.thread_id,
                "message_id": exchange.assistant_message_id,
                "question_message_id": exchange.question_message_id,
                "answer_message_id": exchange.assistant_message_id,
                "request_id": exchange.request_id,
                "recovered": exchange.recovered,
            },
        )
        try:
            if exchange.completed:
                answer = await service.answer_for(exchange.assistant_message_id)
            else:
                answer = await orchestrator.answer(kb_id, question, user_id=ctx.user.id)
                await service.finish_assistant(
                    exchange.assistant_message_id,
                    answer.content_md,
                    answer.citations,
                    answer.evidence_chunk_ids,
                )
            if exchange.recovered:
                yield _sse("reset", {"reason": "persisted_replay"})
            first_delta_ms = round((perf_counter() - request_started) * 1000, 2)
            for delta in _delta_chunks(answer.content_md):
                yield _sse("delta", {"text": delta})
            yield _sse(
                "citations",
                {"citations": [item.model_dump(mode="json") for item in answer.citations]},
            )
            if await service.claim_asked_event(exchange.assistant_message_id):
                await get_event_bus().emit(
                    kb_id,
                    "qa.asked",
                    {
                        "thread_id": exchange.thread_id,
                        "question_message_id": exchange.question_message_id,
                        "answer_message_id": exchange.assistant_message_id,
                        "actor_id": ctx.user.id,
                    },
                    actor_id=ctx.user.id,
                )
            metrics = {**answer.metrics, "first_delta_ms": first_delta_ms}
            logger.info(
                "qa.request completed request_id=%s thread_id=%s metrics=%s recovered=%s",
                exchange.request_id,
                exchange.thread_id,
                metrics,
                exchange.recovered,
            )
            yield _sse(
                "done",
                {
                    "message_id": exchange.assistant_message_id,
                    "request_id": exchange.request_id,
                    "recovered": exchange.recovered,
                    "metrics": metrics,
                },
            )
        except asyncio.CancelledError:
            logger.info("QA 请求已取消 request_id=%s", exchange.request_id)
            await service.fail_assistant(exchange.assistant_message_id)
            raise
        except Exception:
            logger.exception("QA 回答生成失败 message_id=%s", exchange.assistant_message_id)
            await service.fail_assistant(exchange.assistant_message_id)
            yield _sse(
                "error",
                {
                    "code": "QA_GENERATION_FAILED",
                    "message": "回答生成失败，请稍后重试",
                    "detail": {},
                },
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/qa/messages/{message_id}/adopt")
async def adopt(
    message_id: str,
    body: AdoptIn,
    ctx: RoleContext = Depends(require_role("editor")),
    service: QaService = Depends(get_qa_service),
) -> dict:
    result = await service.adopt(message_id, body, ctx.user.id)
    if result.created:
        await get_event_bus().emit(
            result.kb_id,
            "qa.adopted",
            {
                "thread_id": result.thread_id,
                "message_id": message_id,
                "adopted_node_id": result.adopted_node_id,
                "actor_id": ctx.user.id,
            },
            actor_id=ctx.user.id,
        )
    return {
        "adopted_node_id": result.adopted_node_id,
        "message": result.message,
    }
