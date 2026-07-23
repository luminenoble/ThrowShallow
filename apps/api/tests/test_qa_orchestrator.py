from __future__ import annotations

from app.demo_data import DEMO_KB
from app.modules.qa.orchestrator import (
    FixtureContextCompressor,
    FixtureEvidenceResolver,
    FixtureGraphReader,
    FixtureRetriever,
    QaOrchestrator,
)
from app.modules.qa.prompts import UNCOVERED_ANSWER


class StaticGenerator:
    def __init__(self, answer: str) -> None:
        self.answer = answer

    async def generate(self, question: str, context: str, *, usage) -> str:
        del question, context, usage
        return self.answer


def _orchestrator(answer: str) -> QaOrchestrator:
    return QaOrchestrator(
        retriever=FixtureRetriever(),
        compressor=FixtureContextCompressor(),
        graph_reader=FixtureGraphReader(),
        evidence_resolver=FixtureEvidenceResolver(),
        generator=StaticGenerator(answer),
    )


async def test_valid_citation_is_preserved():
    answer = "上下文切换需要保存和恢复运行现场 [node:0de00000-0000-4000-8000-000000000010]。"
    result = await _orchestrator(answer).answer(DEMO_KB, "什么是上下文切换？")

    assert result.content_md == answer
    assert [citation.node_id for citation in result.citations] == [
        "0de00000-0000-4000-8000-000000000010"
    ]
    assert result.citations[0].anchors
    assert result.evidence_chunk_ids


async def test_invalid_citation_falls_back_to_uncovered():
    answer = "这是编造的回答 [node:ffffffff-ffff-4fff-8fff-ffffffffffff]。"
    result = await _orchestrator(answer).answer(DEMO_KB, "什么是上下文切换？")

    assert result.content_md == UNCOVERED_ANSWER
    assert result.citations == []
    assert result.evidence_chunk_ids == []


async def test_no_retrieval_hit_does_not_call_generator():
    result = await _orchestrator("不应出现").answer(DEMO_KB, "法国首都的旅游天气如何？")

    assert result.content_md == UNCOVERED_ANSWER
    assert result.citations == []
