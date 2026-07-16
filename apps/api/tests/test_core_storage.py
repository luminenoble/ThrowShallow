"""core/storage：LocalStorage put/get/exists/delete 往返与越界防护。"""

from __future__ import annotations

import pytest

from app.core.storage import LocalStorage


async def test_put_get_exists_delete(tmp_path):
    storage = LocalStorage(str(tmp_path))
    key = await storage.put("docs/a/1.bin", b"hello")
    assert key == "docs/a/1.bin"
    assert await storage.exists(key)
    assert await storage.get(key) == b"hello"
    assert (await storage.presign(key)).endswith(key)
    await storage.delete(key)
    assert not await storage.exists(key)


async def test_rejects_path_traversal(tmp_path):
    storage = LocalStorage(str(tmp_path))
    with pytest.raises(ValueError):
        await storage.put("../escape.bin", b"x")
