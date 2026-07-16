"""对象存储占位：StoragePort（S3 语义）+ 本地 FS 实现。

正式化时替换为 MinIO / 云 OSS，put/get/presign 语义不变。
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from app.core.config import get_settings


class StoragePort(Protocol):
    async def put(self, key: str, data: bytes, content_type: str | None = None) -> str: ...
    async def get(self, key: str) -> bytes: ...
    async def exists(self, key: str) -> bool: ...
    async def presign(self, key: str, expires: int = 3600) -> str: ...
    async def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str) -> None:
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        # 归一化，禁止越界写入 root 之外
        target = (self.root / key).resolve()
        root = self.root.resolve()
        if root not in target.parents and target != root:
            raise ValueError(f"非法存储 key：{key}")
        return target

    async def put(self, key: str, data: bytes, content_type: str | None = None) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    async def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    async def exists(self, key: str) -> bool:
        return self._path(key).exists()

    async def presign(self, key: str, expires: int = 3600) -> str:
        # 本地占位：返回应用内文件访问路径
        return f"/api/v1/files/{key}"

    async def delete(self, key: str) -> None:
        path = self._path(key)
        if path.exists():
            path.unlink()


_storage = LocalStorage(get_settings().storage_root)


def get_storage() -> StoragePort:
    return _storage
