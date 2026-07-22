"""联调种子数据加载：读取 fixtures/demo-kb 的 JSON，供 stub 端点与 seed 脚本共用。

所有 UUID 固定硬编码，前后端共用同一套。资源→kb 归属通过进程内 ``KB_OF`` 注册表解析
（stub 阶段够用，正式实现改为 DB 查询）。
"""

from __future__ import annotations

import copy
import json
import pathlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

_FIX_DIR = pathlib.Path(__file__).resolve().parents[3] / "fixtures" / "demo-kb"


def _load(name: str) -> Any:
    return json.loads((_FIX_DIR / name).read_text(encoding="utf-8"))


kb_fixture = _load("kb.json")
documents_fixture = _load("documents.json")
chunks_fixture = _load("chunks.json")["chunks"]
images_fixture = _load("images.json")["images"]
map_fixture = _load("map.json")
qa_fixture = _load("qa.json")
ask_stream_fixture = _load("ask-stream.json")
ids = _load("ids.json")

DEMO_KB: str = ids["KB"]

# 资源 id → 所属 kb_id 的进程内注册表
KB_OF: dict[str, str] = {}


def register_kb(resource_id: str, kb_id: str) -> None:
    KB_OF[resource_id] = kb_id


def kb_of(resource_id: str) -> str | None:
    return KB_OF.get(resource_id)


def reindex() -> None:
    """清空并按 fixtures 重建归属注册表（每次 create_app 调用，保证测试隔离）。"""
    KB_OF.clear()
    register_kb(documents_fixture["document"]["id"], DEMO_KB)
    for page in documents_fixture["pages"]:
        register_kb(page["id"], DEMO_KB)
    for chunk in chunks_fixture:
        register_kb(chunk["id"], DEMO_KB)
    for image in images_fixture:
        register_kb(image["id"], DEMO_KB)
    for node in map_fixture["nodes"]:
        register_kb(node["id"], DEMO_KB)
    for edge in map_fixture["edges"]:
        register_kb(edge["id"], DEMO_KB)
    for thread in qa_fixture["threads"]:
        register_kb(thread["id"], DEMO_KB)
    for message in qa_fixture["messages"]:
        register_kb(message["id"], DEMO_KB)


reindex()


def clone_map() -> dict:
    return copy.deepcopy(map_fixture)


def clone_qa() -> dict:
    return copy.deepcopy(qa_fixture)


async def seed_database(session: AsyncSession) -> None:
    """幂等写入演示用户/库/成员 + 文档链（EXT）+ QA 图谱节点/线程/消息，供 seed_demo.py 与测试复用。

    EXT 端点自 M1 起走 DB 查询，讲义 fixtures（文档/页/chunk/图片）需入库；QA 演示的图谱节点、
    线程与消息一并入库；导图整体仍由 MAP stub 从 fixtures 读。
    """
    from app.core.security import hash_password
    from app.models import (
        Chunk,
        Document,
        ImageAsset,
        KbMember,
        KnowledgeBase,
        MapEdge,
        MapNode,
        Page,
        QaMessage,
        QaThread,
        User,
    )

    for user in kb_fixture["users"]:
        if await session.get(User, user["id"]) is None:
            session.add(
                User(
                    id=user["id"],
                    email=user["email"],
                    password_hash=hash_password(user["password"]),
                    display_name=user["display_name"],
                )
            )

    kb = kb_fixture["kb"]
    if await session.get(KnowledgeBase, kb["id"]) is None:
        session.add(
            KnowledgeBase(
                id=kb["id"], name=kb["name"], description=kb["description"], owner_id=kb["owner_id"]
            )
        )

    for member in kb_fixture["members"]:
        stmt = select(KbMember).where(
            KbMember.kb_id == member["kb_id"], KbMember.user_id == member["user_id"]
        )
        if (await session.execute(stmt)).scalar_one_or_none() is None:
            session.add(
                KbMember(kb_id=member["kb_id"], user_id=member["user_id"], role=member["role"])
            )

    # EXT：讲义文档链入库
    document = documents_fixture["document"]
    if await session.get(Document, document["id"]) is None:
        session.add(Document(**document))
    for page in documents_fixture["pages"]:
        if await session.get(Page, page["id"]) is None:
            session.add(Page(**page))
    for chunk in chunks_fixture:
        if await session.get(Chunk, chunk["id"]) is None:
            session.add(Chunk(**chunk))
    for image in images_fixture:
        if await session.get(ImageAsset, image["id"]) is None:
            # thumb_url 是 API 出参形态；DB 存 thumb_key（fixtures 无实际文件，端点兜底占位图）
            session.add(ImageAsset(**{k: v for k, v in image.items() if k != "thumb_url"}))

    # MAP/QA：完整写入 fixture 图，保证 adopt 的父节点与 derived_from 外键均存在。
    for node in map_fixture["nodes"]:
        if await session.get(MapNode, node["id"]) is None:
            session.add(MapNode(**node))
    await session.flush()
    for edge in map_fixture["edges"]:
        if await session.get(MapEdge, edge["id"]) is None:
            session.add(MapEdge(kb_id=DEMO_KB, **edge))

    for thread in qa_fixture["threads"]:
        if await session.get(QaThread, thread["id"]) is None:
            session.add(QaThread(**thread))

    await session.flush()
    next_sequence: dict[str, int] = {}
    for message in qa_fixture["messages"]:
        if await session.get(QaMessage, message["id"]) is None:
            thread_id = message["thread_id"]
            sequence_no = next_sequence.get(thread_id, 0) + 1
            next_sequence[thread_id] = sequence_no
            session.add(QaMessage(**message, sequence_no=sequence_no))

    await session.commit()
