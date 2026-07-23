from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.schemas import Chunk, MapNode
from app.demo_data import DEMO_KB, chunks_fixture, map_fixture
from app.modules.qa.orchestrator import get_qa_orchestrator, validate_citations
from app.modules.qa.prompts import UNCOVERED_ANSWER
from app.modules.qa.schemas import QaEvidence

EVAL_PATH = Path(__file__).resolve().parents[3] / "fixtures" / "demo-kb" / "qa-eval.json"
EVAL = json.loads(EVAL_PATH.read_text(encoding="utf-8"))


def _evidence(index: int = 0) -> QaEvidence:
    raw_chunk = chunks_fixture[index]
    raw_node = next(item for item in map_fixture["nodes"] if raw_chunk["id"] in item["chunk_refs"])
    return QaEvidence(node=MapNode(**raw_node), chunks=[Chunk(**raw_chunk)])


def test_eval_set_has_required_stage_four_coverage():
    assert len(EVAL["answerable"]) >= 5
    assert len(EVAL["uncovered_traps"]) >= 5
    assert len(EVAL["multi_citation"]) >= 3
    assert len(EVAL["anchorless_ai"]) >= 2
    assert len(EVAL["invalid_node"]) >= 2
    assert len(EVAL["cross_kb"]) >= 2


@pytest.mark.parametrize("case", EVAL["answerable"], ids=lambda case: case["id"])
async def test_answerable_cases_have_legal_anchored_citations(case):
    answer = await get_qa_orchestrator().answer(DEMO_KB, case["question"])
    legal_nodes = {
        item["id"] for item in map_fixture["nodes"] if item["kb_id"] == DEMO_KB
    }
    assert answer.content_md != UNCOVERED_ANSWER
    assert answer.citations
    assert all(citation.node_id in legal_nodes for citation in answer.citations)
    assert all(citation.anchors for citation in answer.citations)
    assert answer.metrics["invalid_citation_count"] == 0
    assert answer.metrics["retrieved_chunk_count"] > 0
    assert answer.metrics["total_ms"] >= 0


@pytest.mark.parametrize("case", EVAL["uncovered_traps"], ids=lambda case: case["id"])
async def test_all_trap_cases_are_uncovered(case):
    answer = await get_qa_orchestrator().answer(DEMO_KB, case["question"])
    assert answer.content_md == UNCOVERED_ANSWER
    assert answer.citations == []
    assert answer.evidence_chunk_ids == []


@pytest.mark.parametrize("case", EVAL["multi_citation"], ids=lambda case: case["id"])
def test_multi_citation_cases_keep_every_legal_node(case):
    del case
    first, second = _evidence(0), _evidence(1)
    answer = validate_citations(
        f"概念 [node:{first.node.id}]，状态 [node:{second.node.id}]。",
        [first, second],
        kb_id=DEMO_KB,
    )
    assert [citation.node_id for citation in answer.citations] == [
        first.node.id,
        second.node.id,
    ]
    assert len(answer.evidence_chunk_ids) == 2


@pytest.mark.parametrize("case", EVAL["anchorless_ai"], ids=lambda case: case["id"])
def test_anchorless_ai_content_never_fabricates_source(case):
    del case
    evidence = _evidence(0)
    anchorless = evidence.model_copy(
        update={
            "chunks": [
                evidence.chunks[0].model_copy(
                    update={"doc_id": None, "kind": "qa", "anchors": []}
                )
            ]
        }
    )
    answer = validate_citations(
        f"派生结论 [node:{anchorless.node.id}]", [anchorless], kb_id=DEMO_KB
    )
    assert answer.content_md == UNCOVERED_ANSWER
    assert answer.citations == []


@pytest.mark.parametrize("case", EVAL["invalid_node"], ids=lambda case: case["id"])
def test_non_candidate_node_references_are_removed(case):
    del case
    evidence = _evidence(0)
    missing = "ffffffff-ffff-4fff-8fff-ffffffffffff"
    answer = validate_citations(
        f"合法 [node:{evidence.node.id}]，伪造 [node:{missing}]。",
        [evidence],
        kb_id=DEMO_KB,
    )
    assert missing not in answer.content_md
    assert [citation.node_id for citation in answer.citations] == [evidence.node.id]
    assert answer.metrics["invalid_citation_count"] == 1


@pytest.mark.parametrize("case", EVAL["cross_kb"], ids=lambda case: case["id"])
def test_cross_kb_evidence_is_rejected(case):
    del case
    evidence = _evidence(0)
    foreign = evidence.model_copy(
        update={
            "node": evidence.node.model_copy(update={"kb_id": "foreign-kb"}),
            "chunks": [
                evidence.chunks[0].model_copy(update={"kb_id": "foreign-kb"})
            ],
        }
    )
    answer = validate_citations(
        f"跨库 [node:{foreign.node.id}]", [foreign], kb_id=DEMO_KB
    )
    assert answer.content_md == UNCOVERED_ANSWER
    assert answer.citations == []


async def test_default_retrieval_excludes_qa_chunks_and_invalid_rate_target():
    orchestrator = get_qa_orchestrator()
    chunks = await orchestrator.retriever.search(DEMO_KB, "进程", 20)
    answers = [
        await orchestrator.answer(DEMO_KB, case["question"])
        for case in EVAL["answerable"]
    ]
    total_citations = sum(int(answer.metrics["citation_count"]) for answer in answers)
    invalid_citations = sum(
        int(answer.metrics["invalid_citation_count"]) for answer in answers
    )
    invalid_rate = invalid_citations / max(total_citations + invalid_citations, 1)
    assert chunks and all(chunk.kind != "qa" for chunk in chunks)
    assert invalid_rate < 0.05
