"""core/cache：InMemoryCache 的 get/set/delete 与 TTL 过期（注入时钟）。"""

from __future__ import annotations

from app.core.cache import InMemoryCache


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


async def test_set_get_delete():
    cache = InMemoryCache()
    await cache.set("render", "page-1", b"png-bytes")
    assert await cache.get("render", "page-1") == b"png-bytes"
    await cache.delete("render", "page-1")
    assert await cache.get("render", "page-1") is None


async def test_namespaces_isolated():
    cache = InMemoryCache()
    await cache.set("a", "k", 1)
    await cache.set("b", "k", 2)
    assert await cache.get("a", "k") == 1
    assert await cache.get("b", "k") == 2


async def test_ttl_expiry():
    clock = FakeClock()
    cache = InMemoryCache(clock=clock)
    await cache.set("ns", "k", "v", ttl=10)
    clock.now = 9
    assert await cache.get("ns", "k") == "v"
    clock.now = 11
    assert await cache.get("ns", "k") is None
