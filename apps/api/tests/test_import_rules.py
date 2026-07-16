"""守门测试：modules/* 之间禁止直接 import，跨模块协作只能经 app.core / app.models。

契约先行原则（interface-spec 仓库结构章节）的自动化保障：任一 `modules/<mod>` 下的
文件若直接 import 另一 `modules/<other>`，本测试失败。
"""

from __future__ import annotations

import ast
from pathlib import Path

MODULES_DIR = Path(__file__).resolve().parents[1] / "app" / "modules"
MODULE_NAMES = {"extraction", "mindmap", "qa", "workspace"}


def _iter_module_files():
    for path in sorted(MODULES_DIR.rglob("*.py")):
        rel = path.relative_to(MODULES_DIR)
        yield rel.parts[0], path


def _cross_module_targets(tree: ast.AST, owner: str) -> set[str]:
    """返回该文件直接引用到的**其他**模块名集合。"""
    targets: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            # 绝对导入：from app.modules.<other> import ...
            if node.module:
                parts = node.module.split(".")
                if len(parts) >= 3 and parts[0] == "app" and parts[1] == "modules":
                    targets.add(parts[2])
            # 相对同级导入：from ..<other> import ...（level>=2 上溯到 modules/）
            if node.level and node.level >= 2 and node.module:
                first = node.module.split(".")[0]
                if first in MODULE_NAMES:
                    targets.add(first)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if len(parts) >= 3 and parts[0] == "app" and parts[1] == "modules":
                    targets.add(parts[2])
    targets.discard(owner)
    return {t for t in targets if t in MODULE_NAMES}


def test_no_cross_module_imports():
    violations: list[str] = []
    root = MODULES_DIR.parents[1]
    for owner, path in _iter_module_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for target in sorted(_cross_module_targets(tree, owner)):
            rel = path.relative_to(root)
            violations.append(f"{rel}: 直接 import app.modules.{target}")
    detail = "\n".join(violations)
    msg = f"跨模块直接 import 违规（应改走 core Protocol 或 HTTP 契约）：\n{detail}"
    assert not violations, msg
