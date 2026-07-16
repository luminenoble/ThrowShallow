"""缓存占位：CachePort 接口 + 进程内 dict + TTL 实现。

正式化时替换为 Redis 7（页面渲染图、检索结果、VLM 结果缓存），调用方不变。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Protocol


class CachePort(Protocol):
    async def get(self, ns: str, key: str) -> Any | None: ...
    async def set(self, ns: str, key: str, value: Any, ttl: float | None = None) -> None: ...
    async def delete(self, ns: str, key: str) -> None: ...


class InMemoryCache:
    """进程内缓存；``clock`` 可注入以便测试 TTL 过期。"""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._store: dict[tuple[str, str], tuple[Any, float | None]] = {}
        self._clock = clock

    async def get(self, ns: str, key: str) -> Any | None:
        item = self._store.get((ns, key))
        if item is None:
            return None
        value, expire_at = item
        if expire_at is not None and expire_at <= self._clock():
            self._store.pop((ns, key), None)
            return None
        return value

    async def set(self, ns: str, key: str, value: Any, ttl: float | None = None) -> None:
        expire_at = self._clock() + ttl if ttl is not None else None
        self._store[(ns, key)] = (value, expire_at)

    async def delete(self, ns: str, key: str) -> None:
        self._store.pop((ns, key), None)


_cache = InMemoryCache()


def get_cache() -> CachePort:
    return _cache
