"""文档逻辑树：摄取期构建（outline/summarize）与 coarse-to-fine 检索（云 AI 全 Mock）。"""

from __future__ import annotations

import respx
from httpx import Response
from sqlalchemy import func, select

from app.core.db import async_session_maker, new_uuid
from app.models import Chunk, ChunkTreeNode, Document
from tests._helpers import auth_header
from tests.test_ext_pipeline import _upload_and_wait


async def test_tree_built_on_ingest(client, demo, ai_mock):
    """上传 2 页讲义 → doc 根 + 两章 section + leaf，chunk 全部挂接，摘要与向量就位。"""
    kb = demo["KB"]
    oh = auth_header(demo["OWNER"])
    _, doc_id = await _upload_and_wait(client, kb, oh)

    async with async_session_maker() as session:
        nodes = list(
            (await session.execute(select(ChunkTreeNode).where(ChunkTreeNode.doc_id == doc_id)))
            .scalars()
        )
        chunk_ids = {
            c.id
            for c in (await session.execute(select(Chunk).where(Chunk.doc_id == doc_id)))
            .scalars()
        }

    by_level: dict[str, list[ChunkTreeNode]] = {}
    for node in nodes:
        by_level.setdefault(node.level, []).append(node)

    root = by_level["doc"][0]
    sections = sorted(by_level["section"], key=lambda n: n.page_start)
    leaves = by_level["leaf"]
    assert len(by_level["doc"]) == 1 and root.parent_id is None
    assert [s.title for s in sections] == ["第一章（mock）", "第二章（mock）"]
    assert all(s.parent_id == root.id for s in sections)
    # 页区间连续覆盖全文
    assert (sections[0].page_start, sections[-1].page_end) == (1, 2)
    # 每个 leaf 挂在 section 下，chunk 全部被挂接且不重复
    section_ids = {s.id for s in sections}
    assert leaves and all(le.parent_id in section_ids for le in leaves)
    attached = [cid for le in leaves for cid in le.chunk_refs]
    assert sorted(attached) == sorted(chunk_ids)
    # 摘要 + 向量：section/doc 走 LLM 层级摘要，全部节点已向量化
    assert all(n.summary_md for n in nodes)
    assert all(s.summary_md == "层级摘要正文（mock）" for s in sections)
    assert root.summary_md == "层级摘要正文（mock）"
    assert all(n.embedding is not None for n in nodes)


async def test_tree_idempotent_rerun(client, demo, ai_mock):
    from app.modules.extraction.pipeline import run_ingest

    kb = demo["KB"]
    oh = auth_header(demo["OWNER"])
    _, doc_id = await _upload_and_wait(client, kb, oh)
    async with async_session_maker() as session:
        stmt = (
            select(func.count())
            .select_from(ChunkTreeNode)
            .where(ChunkTreeNode.doc_id == doc_id)
        )
        before = (await session.execute(stmt)).scalar()
    await run_ingest(doc_id, kb)
    async with async_session_maker() as session:
        assert (await session.execute(stmt)).scalar() == before


def _vec(*head: float) -> list[float]:
    """8 维向量：给定前几维，其余补零。"""
    out = list(head) + [0.0] * (8 - len(head))
    return out


async def _seed_tree_scenario(demo) -> dict:
    """手工构树：4 个 section，目标 chunk 在 A 下；毒饵 chunk 在 B 下且向量与查询完全一致。

    扁平余弦会把毒饵排第一；两段式定位（B 节摘要与查询最远）应把它排除在候选之外。
    """
    kb = demo["KB"]
    async with async_session_maker() as session:
        doc = Document(
            id=new_uuid(),
            kb_id=kb,
            uploader_id=demo["OWNER"],
            filename="树检索测试.pdf",
            type="pdf",
            status="done",
            page_count=8,
        )
        session.add(doc)
        root = ChunkTreeNode(
            id=new_uuid(), kb_id=kb, doc_id=doc.id, level="doc", title="根",
            page_start=1, page_end=8, embedding=_vec(0.5, 0.5),
        )
        session.add(root)
        # 与查询 [1,0,...] 的余弦：A=1.0 > C≈0.89 > D≈0.71 > B=0 → top-3 不含 B
        section_vecs = {
            "A": _vec(1.0),
            "B": _vec(0.0, 1.0),
            "C": _vec(1.0, 0.5),
            "D": _vec(1.0, 1.0),
        }
        ids: dict[str, str] = {"doc": doc.id}
        for seq, (name, vec) in enumerate(section_vecs.items()):
            section = ChunkTreeNode(
                id=new_uuid(), kb_id=kb, doc_id=doc.id, parent_id=root.id, seq=seq,
                level="section", title=f"第{name}章", page_start=seq * 2 + 1,
                page_end=seq * 2 + 2, embedding=vec,
            )
            session.add(section)
            ids[name] = section.id
        target = Chunk(
            id=new_uuid(), kb_id=kb, doc_id=doc.id, readable_md="目标卡片",
            summary="目标", kind="concept", token_len=10, embedding=_vec(1.0, 0.05),
        )
        poison = Chunk(
            id=new_uuid(), kb_id=kb, doc_id=doc.id, readable_md="毒饵卡片",
            summary="毒饵", kind="concept", token_len=10, embedding=_vec(1.0),
        )
        session.add_all([target, poison])
        for name, chunk in (("A", target), ("B", poison)):
            session.add(
                ChunkTreeNode(
                    id=new_uuid(), kb_id=kb, doc_id=doc.id, parent_id=ids[name], seq=0,
                    level="leaf", title=f"第{name}章内容", chunk_refs=[chunk.id],
                    embedding=_vec(0.1),
                )
            )
        await session.commit()
        ids["target"], ids["poison"] = target.id, poison.id
        return ids


async def test_search_locates_subtree_before_reading(demo):
    """先定位区间再读取：与查询向量完全一致的毒饵因所在子树未命中而被排除。"""
    from app.modules.extraction.service import DbRetriever

    ids = await _seed_tree_scenario(demo)
    with respx.mock(assert_all_called=False) as mock:
        mock.post(url__regex=r"http://litellm\.test/.*/embeddings").mock(
            return_value=Response(
                200,
                json={
                    "object": "list",
                    "data": [{"object": "embedding", "index": 0, "embedding": _vec(1.0)}],
                    "model": "mock-embed",
                    "usage": {"prompt_tokens": 1, "total_tokens": 1},
                },
            )
        )
        results = await DbRetriever().search(demo["KB"], "调度算法细节", k=5)

    result_ids = [c.id for c in results]
    assert result_ids[0] == ids["target"]
    assert ids["poison"] not in result_ids  # 扁平余弦会把它排第一（cos=1.0）


def _fixed_embed_mock(vector):
    """respx：把 embeddings 端点固定返回给定向量（控制 query 向量做确定性断言）。"""
    return {
        "object": "list",
        "data": [{"object": "embedding", "index": 0, "embedding": vector}],
        "model": "mock-embed",
        "usage": {"prompt_tokens": 1, "total_tokens": 1},
    }


async def _seed_granularity_scenario(demo) -> dict:
    """一节（摘要向量 [1,0]）+ 一叶挂一个细节 chunk（向量 [0,1]）。"""
    kb = demo["KB"]
    async with async_session_maker() as session:
        doc = Document(
            id=new_uuid(), kb_id=kb, uploader_id=demo["OWNER"], filename="g.pdf",
            type="pdf", status="done", page_count=2,
        )
        session.add(doc)
        root = ChunkTreeNode(
            id=new_uuid(), kb_id=kb, doc_id=doc.id, level="doc", title="根",
            page_start=1, page_end=2, embedding=_vec(0.5, 0.5),
        )
        section = ChunkTreeNode(
            id=new_uuid(), kb_id=kb, doc_id=doc.id, parent_id=root.id, seq=0, level="section",
            title="第一章", summary_md="第一章总览（mock）", page_start=1, page_end=2,
            embedding=_vec(1.0),
        )
        chunk = Chunk(
            id=new_uuid(), kb_id=kb, doc_id=doc.id, readable_md="细节卡片", summary="细节",
            kind="concept", token_len=5, embedding=_vec(0.0, 1.0),
        )
        leaf = ChunkTreeNode(
            id=new_uuid(), kb_id=kb, doc_id=doc.id, parent_id=section.id, seq=0, level="leaf",
            title="第一章内容", chunk_refs=[chunk.id], embedding=_vec(0.1),
        )
        session.add_all([root, section, chunk, leaf])
        await session.commit()
        return {"section": section.id, "chunk": chunk.id, "doc": doc.id}


async def test_retriever_section_granularity(demo):
    """granularity=section → 返回 section 摘要作载体（id=树节点 id，readable_md=摘要）。"""
    from app.modules.extraction.service import DbRetriever

    ids = await _seed_granularity_scenario(demo)
    with respx.mock(assert_all_called=False) as mock:
        mock.post(url__regex=r"http://litellm\.test/.*/embeddings").mock(
            return_value=Response(200, json=_fixed_embed_mock(_vec(1.0)))
        )
        res = await DbRetriever().search(demo["KB"], "整体概述", k=3, granularity="section")
    assert res and res[0].id == ids["section"]
    assert "总览" in res[0].readable_md


async def test_retriever_auto_granularity_broad_vs_specific(demo):
    """auto：与 section 摘要更近 → 升到 section；与某 chunk 更近 → 保持 chunk。"""
    from app.modules.extraction.service import DbRetriever

    ids = await _seed_granularity_scenario(demo)
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(url__regex=r"http://litellm\.test/.*/embeddings")
        route.mock(return_value=Response(200, json=_fixed_embed_mock(_vec(1.0))))  # 近 section
        broad = await DbRetriever().search(demo["KB"], "这门课讲什么", k=3, granularity="auto")
        route.mock(return_value=Response(200, json=_fixed_embed_mock(_vec(0.0, 1.0))))  # 近 chunk
        specific = await DbRetriever().search(demo["KB"], "某个细节", k=3, granularity="auto")
    assert broad[0].id == ids["section"]
    assert specific[0].id == ids["chunk"]


async def test_document_tree_endpoint(client, demo, ai_mock):
    """GET /documents/{id}/tree：doc→section 骨架、叶 chunk 聚合、版本稳定。"""
    kb, oh = demo["KB"], auth_header(demo["OWNER"])
    _, doc_id = await _upload_and_wait(client, kb, oh)

    r = await client.get(f"/documents/{doc_id}/tree", headers=oh)
    assert r.status_code == 200
    body = r.json()
    assert body["document_id"] == doc_id
    assert isinstance(body["tree_version"], int) and body["tree_version"] > 0
    roots = body["roots"]
    assert [n["title"] for n in roots] == ["第一章（mock）", "第二章（mock）"]
    assert all(n["level"] == "section" for n in roots)
    assert [cid for n in roots for cid in n["chunk_ids"]], "section 应聚合叶子 chunk"
    assert all(n["summary_md"] == "层级摘要正文（mock）" for n in roots)

    # 版本对同一棵树稳定
    r2 = await client.get(f"/documents/{doc_id}/tree", headers=oh)
    assert r2.json()["tree_version"] == body["tree_version"]


async def test_tree_shows_attached_questions(client, demo, ai_mock):
    """摄取的问题块出现在其挂载 section 的 question_chunk_ids 下。"""
    kb, oh = demo["KB"], auth_header(demo["OWNER"])
    _, doc_id = await _upload_and_wait(client, kb, oh)

    r = await client.post(
        "/internal/chunks/ingest",
        json={
            "idempotency_key": "qa-message:tree-q",
            "kb_id": kb,
            "text": "进程调度有哪些算法？",
            "kind": "qa",
            "provenance": {"origin": "qa", "message_id": "tree-q", "cited_chunk_ids": []},
        },
        headers=oh,
    )
    assert r.status_code == 201
    qa_id = r.json()["chunk_id"]
    section_id = r.json()["attachment"]["section_id"]
    assert section_id, "应挂到某 section"

    r = await client.get(f"/documents/{doc_id}/tree", headers=oh)

    def find(nodes):
        for n in nodes:
            if n["id"] == section_id:
                return n
            hit = find(n["children"])
            if hit:
                return hit
        return None

    node = find(r.json()["roots"])
    assert node is not None and qa_id in node["question_chunk_ids"]


async def test_search_merges_treeless_docs(demo):
    """有树文档与无树文档（fixtures 种子）共存时，无树文档的 chunk 仍可被检索。"""
    from app.modules.extraction.service import DbRetriever

    await _seed_tree_scenario(demo)
    with respx.mock(assert_all_called=False) as mock:
        mock.post(url__regex=r"http://litellm\.test/.*/embeddings").mock(
            return_value=Response(
                200,
                json={
                    "object": "list",
                    "data": [{"object": "embedding", "index": 0, "embedding": _vec(1.0)}],
                    "model": "mock-embed",
                    "usage": {"prompt_tokens": 1, "total_tokens": 1},
                },
            )
        )
        results = await DbRetriever().search(demo["KB"], "进程", k=20)

    fixture_doc = demo["DOC"]
    assert any(c.doc_id == fixture_doc for c in results), "无树文档的 chunk 应并入候选"
