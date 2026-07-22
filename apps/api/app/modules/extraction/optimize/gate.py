"""图片门控 ImageGate 实现（Demo：规则版）。

摄取期已做规则初筛（images stage）；本类处理消费期按需分析：
- 已分析（done）→ 直接回缓存，0 次 VLM
- 规则跳过（skipped）→ 不调 VLM，除非 force 手动触发（``/images/{id}/analyze``）
- pending → 真正调 VLM，结果缓存落库

每次决策写 GateDecision 日志。升级路径：LearnedRouterGate（SAFE-Cascade 式 RF）。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.ai_gateway import AiGateway, UsageContext, get_ai_gateway
from app.core.db import async_session_maker
from app.core.errors import NotFoundError
from app.core.storage import StoragePort, get_storage
from app.models import GateDecision, ImageAsset

from ..pipeline.util import image_data_url, message_content, parse_json_block

VLM_PROMPT = (
    "描述这张图片：这是讲义中的一张插图，请说明它表达的知识内容（结构、流程、数据等），"
    "并判断类别 category（structural/data/decorative/text_only）。"
    '只输出 JSON：{"category": "...", "desc": "..."}'
)
VALID_CATEGORIES = {"structural", "data", "decorative", "text_only"}


class RuleImageGate:
    """实现 core.protocols.ImageGate。"""

    def __init__(
        self,
        session_factory: async_sessionmaker = async_session_maker,
        storage: StoragePort | None = None,
        gateway: AiGateway | None = None,
    ) -> None:
        self._sf = session_factory
        self._storage = storage or get_storage()
        self._gateway = gateway or get_ai_gateway()

    async def ensure_analyzed(
        self, image_id: str, reason: str, force: bool = False
    ) -> ImageAsset:
        async with self._sf() as session:
            asset = await session.get(ImageAsset, image_id)
            if asset is None:
                raise NotFoundError("图片不存在", code="IMAGE_NOT_FOUND")
        features = {
            "category": asset.category,
            "vlm_status": asset.vlm_status,
            "force": force,
        }

        if asset.vlm_status == "done":
            await self._log(image_id, reason, features, "cached", cost_saved=1.0)
            return asset
        if asset.vlm_status == "skipped" and not force:
            await self._log(image_id, reason, features, "skipped", cost_saved=1.0)
            return asset

        category, desc = await self._analyze(asset)
        async with self._sf() as session:
            row = await session.get(ImageAsset, image_id)
            row.vlm_status = "done"
            row.vlm_desc = desc
            if category:
                row.category = category
            await session.commit()
            asset = row
        await self._log(image_id, reason, features, "analyzed", cost_saved=0.0)
        return asset

    async def _analyze(self, asset: ImageAsset) -> tuple[str | None, str]:
        content: list[dict] = [{"type": "text", "text": VLM_PROMPT}]
        if asset.thumb_key and await self._storage.exists(asset.thumb_key):
            png = await self._storage.get(asset.thumb_key)
            content.append({"type": "image_url", "image_url": {"url": image_data_url(png)}})
        response = await self._gateway.complete(
            "vlm",
            [{"role": "user", "content": content}],
            usage=UsageContext(kb_id=asset.kb_id, module="extraction"),
        )
        raw = message_content(response)
        try:
            data = parse_json_block(raw)
            category = data.get("category")
            desc = str(data.get("desc") or raw)
        except (ValueError, AttributeError):
            category, desc = None, raw.strip() or "（VLM 无输出）"
        return (category if category in VALID_CATEGORIES else None), desc

    async def _log(
        self, image_id: str, query: str, features: dict, decision: str, cost_saved: float
    ) -> None:
        async with self._sf() as session:
            session.add(
                GateDecision(
                    image_id=image_id,
                    query=query,
                    features=features,
                    decision=decision,
                    cost_saved=cost_saved,
                )
            )
            await session.commit()
