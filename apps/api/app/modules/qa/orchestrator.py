"""QA Graph-RAG 最小闭环：检索、图扩展、压缩、生成与引用校验。"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from time import perf_counter
from typing import Any, Protocol

from app.core.ai_gateway import AiGateway, UsageContext, get_ai_gateway
from app.core.config import get_settings
from app.core.protocols import ContextCompressor, GraphReader, Retriever
from app.core.schemas import Chunk, Citation, CompressedContext, MapEdge, MapNode, SourceAnchor
from app.demo_data import chunks_fixture, map_fixture
from app.modules.qa.prompts import SYSTEM_PROMPT, UNCOVERED_ANSWER, build_user_prompt
from app.modules.qa.schemas import QaAnswer, QaEvidence

logger = logging.getLogger(__name__)

_CITATION_RE = re.compile(r"\[node:([^\]\s]+)\]")
_MARKDOWN_RE = re.compile(r"[#*_`>|]+")


class AnswerGenerator(Protocol):
    async def generate(
        self, question: str, context: str, *, usage: UsageContext
    ) -> str: ...


class EvidenceResolver(Protocol):
    async def seed_node_ids(self, kb_id: str, chunks: Sequence[Chunk]) -> list[str]: ...

    async def resolve(
        self, kb_id: str, subgraph_nodes: Sequence[MapNode], retrieved: Sequence[Chunk]
    ) -> list[QaEvidence]: ...


class FixtureRetriever:
    """EXT 未就绪时使用的关键词召回；零命中时返回空而不是硬凑答案。"""

    async def search(
        self, kb_id: str, query: str, k: int, kinds: list[str] | None = None
    ) -> list[Chunk]:
        terms = _query_terms(query)
        selected_kinds = set(kinds) if kinds is not None else {
            "concept",
            "example",
            "exam_question",
        }
        scored: list[tuple[int, dict]] = []
        for raw in chunks_fixture:
            if raw["kb_id"] != kb_id or raw["kind"] not in selected_kinds:
                continue
            haystack = f"{raw['summary']}\n{raw['readable_md']}".lower()
            score = sum(1 for term in terms if term in haystack)
            if score:
                scored.append((score, raw))
        scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
        return [Chunk(**raw) for _, raw in scored[:k]]


class FixtureContextCompressor:
    """EXT 压缩器未就绪时的预算截断实现，保留 chunk→anchor 映射。"""

    async def compress(
        self, query: str, chunks: list[Chunk], token_budget: int
    ) -> CompressedContext:
        del query
        text = "\n\n".join(chunk.readable_md for chunk in chunks)
        text = text[: token_budget * 4]
        return CompressedContext(
            text=text,
            anchor_map={chunk.id: chunk.anchors for chunk in chunks},
            token_len=min(len(text) // 4, token_budget),
        )


class FixtureGraphReader:
    """MAP 未就绪时从共享 fixture 执行一跳邻域扩展。"""

    async def neighborhood(self, node_ids: list[str], hops: int = 1):
        node_by_id = {raw["id"]: MapNode(**raw) for raw in map_fixture["nodes"]}
        selected = set(node_ids)
        frontier = set(node_ids)
        selected_edges: list[MapEdge] = []
        for _ in range(max(hops, 0)):
            next_frontier: set[str] = set()
            for raw in map_fixture["edges"]:
                if raw["src"] in frontier or raw["dst"] in frontier:
                    edge = MapEdge(**raw)
                    selected_edges.append(edge)
                    next_frontier.update((edge.src, edge.dst))
            next_frontier -= selected
            selected |= next_frontier
            frontier = next_frontier
            if not frontier:
                break
        from app.core.schemas import Subgraph

        return Subgraph(
            nodes=[node_by_id[node_id] for node_id in selected if node_id in node_by_id],
            edges=list({edge.id: edge for edge in selected_edges}.values()),
        )


class FixtureEvidenceResolver:
    """把 EXT 的 chunk 命中映射到 MAP 节点；正式联调时替换为 HTTP 适配器。"""

    async def seed_node_ids(self, kb_id: str, chunks: Sequence[Chunk]) -> list[str]:
        chunk_ids = {chunk.id for chunk in chunks}
        return [
            raw["id"]
            for raw in map_fixture["nodes"]
            if raw["kb_id"] == kb_id and chunk_ids.intersection(raw.get("chunk_refs", []))
        ]

    async def resolve(
        self, kb_id: str, subgraph_nodes: Sequence[MapNode], retrieved: Sequence[Chunk]
    ) -> list[QaEvidence]:
        chunk_by_id = {raw["id"]: Chunk(**raw) for raw in chunks_fixture if raw["kb_id"] == kb_id}
        retrieved_ids = {chunk.id for chunk in retrieved}
        evidence: list[QaEvidence] = []
        for node in subgraph_nodes:
            if node.kb_id != kb_id:
                continue
            chunks = [chunk_by_id[cid] for cid in node.chunk_refs if cid in chunk_by_id]
            # 章节骨架等没有原文锚点的节点不能作为最终引用。
            if not chunks or not any(chunk.anchors for chunk in chunks):
                continue
            # 优先保留直接命中；邻域节点随后加入，顺序稳定便于测试与演示。
            evidence.append(QaEvidence(node=node, chunks=chunks))
        evidence.sort(
            key=lambda item: (
                not bool(retrieved_ids.intersection(item.node.chunk_refs)),
                item.node.id,
            )
        )
        return evidence


class FixtureAnswerGenerator:
    """云模型未配置时的可重复回答，保证模块能够独立开发。"""

    async def generate(self, question: str, context: str, *, usage: UsageContext) -> str:
        del question, usage
        marker = _CITATION_RE.search(context)
        if marker is None:
            return UNCOVERED_ANSWER
        node_id = marker.group(1)
        readable = _MARKDOWN_RE.sub("", context)
        readable = re.sub(r"\s+", " ", readable).strip()
        readable = _CITATION_RE.sub("", readable).strip()
        if len(readable) > 220:
            readable = readable[:220].rstrip() + "…"
        return f"根据资料，{readable} [node:{node_id}]"


class LiteLlmAnswerGenerator:
    def __init__(self, gateway: AiGateway | None = None) -> None:
        self.gateway = gateway or get_ai_gateway()

    async def generate(self, question: str, context: str, *, usage: UsageContext) -> str:
        response = await self.gateway.complete(
            "qa",
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(question, context)},
            ],
            usage=usage,
            temperature=0.2,
        )
        return _response_content(response)


class QaOrchestrator:
    def __init__(
        self,
        *,
        retriever: Retriever,
        compressor: ContextCompressor,
        graph_reader: GraphReader,
        evidence_resolver: EvidenceResolver,
        generator: AnswerGenerator,
        top_k: int = 5,
        token_budget: int = 2048,
    ) -> None:
        self.retriever = retriever
        self.compressor = compressor
        self.graph_reader = graph_reader
        self.evidence_resolver = evidence_resolver
        self.generator = generator
        self.top_k = top_k
        self.token_budget = token_budget

    async def answer(
        self, kb_id: str, question: str, *, user_id: str | None = None
    ) -> QaAnswer:
        started = perf_counter()
        metrics: dict[str, float | int] = {
            "retrieve_ms": 0.0,
            "graph_ms": 0.0,
            "compress_ms": 0.0,
            "generate_ms": 0.0,
            "retrieved_chunk_count": 0,
            "citation_count": 0,
            "invalid_citation_count": 0,
        }
        stage = perf_counter()
        chunks = await self.retriever.search(kb_id, question, self.top_k)
        metrics["retrieve_ms"] = _elapsed_ms(stage)
        metrics["retrieved_chunk_count"] = len(chunks)
        if not chunks:
            return _uncovered(started, metrics)

        stage = perf_counter()
        seed_ids = await self.evidence_resolver.seed_node_ids(kb_id, chunks)
        if not seed_ids:
            metrics["graph_ms"] = _elapsed_ms(stage)
            return _uncovered(started, metrics)

        subgraph = await self.graph_reader.neighborhood(seed_ids, hops=1)
        evidence = await self.evidence_resolver.resolve(kb_id, subgraph.nodes, chunks)
        metrics["graph_ms"] = _elapsed_ms(stage)
        if not evidence:
            return _uncovered(started, metrics)

        annotated = _annotated_chunks(evidence)
        stage = perf_counter()
        compressed = await self.compressor.compress(question, annotated, self.token_budget)
        metrics["compress_ms"] = _elapsed_ms(stage)
        if not compressed.text.strip():
            return _uncovered(started, metrics)

        stage = perf_counter()
        generated = await self.generator.generate(
            question,
            compressed.text,
            usage=UsageContext(user_id=user_id, kb_id=kb_id, module="qa"),
        )
        metrics["generate_ms"] = _elapsed_ms(stage)
        answer = validate_citations(generated, evidence, kb_id=kb_id, metrics=metrics)
        answer.metrics["total_ms"] = _elapsed_ms(started)
        return answer


def validate_citations(
    content: str,
    evidence: Sequence[QaEvidence],
    *,
    kb_id: str | None = None,
    metrics: dict[str, float | int] | None = None,
) -> QaAnswer:
    """剔除候选集外引用；有内容却没有合法引用时降级为“资料中未覆盖”。"""

    allowed: dict[str, list[SourceAnchor]] = {}
    evidence_chunks: dict[str, list[str]] = {}
    for item in evidence:
        if kb_id is not None and item.node.kb_id != kb_id:
            continue
        valid_chunks = [
            chunk
            for chunk in item.chunks
            if chunk.kb_id == item.node.kb_id and (kb_id is None or chunk.kb_id == kb_id)
        ]
        anchors = _dedupe_anchors(
            anchor for chunk in valid_chunks for anchor in chunk.anchors
        )
        if anchors:
            allowed[item.node.id] = anchors
            evidence_chunks[item.node.id] = [chunk.id for chunk in valid_chunks]

    citation_ids: list[str] = []
    invalid_citation_count = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal invalid_citation_count
        node_id = match.group(1)
        if node_id not in allowed:
            logger.warning("剔除无效 QA 引用 node_id=%s", node_id)
            invalid_citation_count += 1
            return ""
        if node_id not in citation_ids:
            citation_ids.append(node_id)
        return match.group(0)

    sanitized = _CITATION_RE.sub(replace, content).strip()
    sanitized = re.sub(r"[ \t]+([，。；：,.!?])", r"\1", sanitized)
    result_metrics = dict(metrics or {})
    result_metrics["citation_count"] = len(citation_ids)
    result_metrics["invalid_citation_count"] = invalid_citation_count
    if UNCOVERED_ANSWER.rstrip("。") in sanitized:
        return QaAnswer(content_md=UNCOVERED_ANSWER, metrics=result_metrics)
    if not sanitized or not citation_ids:
        logger.warning("QA 回答没有合法引用，降级为未覆盖")
        return QaAnswer(content_md=UNCOVERED_ANSWER, metrics=result_metrics)
    used_chunk_ids = list(
        dict.fromkeys(
            chunk_id for node_id in citation_ids for chunk_id in evidence_chunks[node_id]
        )
    )
    return QaAnswer(
        content_md=sanitized,
        citations=[Citation(node_id=node_id, anchors=allowed[node_id]) for node_id in citation_ids],
        evidence_chunk_ids=used_chunk_ids,
        metrics=result_metrics,
    )


def _uncovered(started: float, metrics: dict[str, float | int]) -> QaAnswer:
    result = dict(metrics)
    result["total_ms"] = _elapsed_ms(started)
    return QaAnswer(content_md=UNCOVERED_ANSWER, metrics=result)


def _elapsed_ms(started: float) -> float:
    return round((perf_counter() - started) * 1000, 2)


def _annotated_chunks(evidence: Sequence[QaEvidence]) -> list[Chunk]:
    annotated: list[Chunk] = []
    for item in evidence:
        base = item.chunks[0]
        body = "\n\n".join(chunk.readable_md for chunk in item.chunks)
        annotated.append(
            base.model_copy(
                update={
                    "readable_md": (
                        f"[node:{item.node.id}] {item.node.title}\n"
                        f"{item.node.summary_md}\n{body}"
                    ),
                    "anchors": _dedupe_anchors(
                        anchor for chunk in item.chunks for anchor in chunk.anchors
                    ),
                    "token_len": sum(chunk.token_len for chunk in item.chunks),
                }
            )
        )
    return annotated


def _dedupe_anchors(anchors) -> list[SourceAnchor]:
    unique: dict[tuple[Any, ...], SourceAnchor] = {}
    for anchor in anchors:
        key = (anchor.doc_id, anchor.page_no, tuple(anchor.bbox or []), anchor.quote)
        unique[key] = anchor
    return list(unique.values())


def _query_terms(query: str) -> set[str]:
    terms: set[str] = set()
    for token in re.findall(r"[a-zA-Z0-9_]{2,}|[\u4e00-\u9fff]+", query.lower()):
        if re.fullmatch(r"[\u4e00-\u9fff]+", token):
            terms.update(token[index : index + 2] for index in range(len(token) - 1))
        else:
            terms.add(token)
    return terms


def _response_content(response: Any) -> str:
    if isinstance(response, dict):
        choices = response.get("choices") or []
        if choices:
            return str((choices[0].get("message") or {}).get("content") or "")
    choices = getattr(response, "choices", None) or []
    if choices:
        message = getattr(choices[0], "message", None)
        return str(getattr(message, "content", "") or "")
    return ""


def _build_default_orchestrator() -> QaOrchestrator:
    settings = get_settings()
    generator: AnswerGenerator
    if settings.qa_use_fixture:
        generator = FixtureAnswerGenerator()
    else:
        generator = LiteLlmAnswerGenerator()
    return QaOrchestrator(
        retriever=FixtureRetriever(),
        compressor=FixtureContextCompressor(),
        graph_reader=FixtureGraphReader(),
        evidence_resolver=FixtureEvidenceResolver(),
        generator=generator,
        top_k=settings.qa_top_k,
        token_budget=settings.qa_token_budget,
    )


_orchestrator = _build_default_orchestrator()


def get_qa_orchestrator() -> QaOrchestrator:
    return _orchestrator
