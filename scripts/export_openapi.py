"""导出 FastAPI OpenAPI 到 packages/contracts/openapi.json（契约唯一真源）。

CI 在 contracts 阶段重跑本脚本并 `git diff --exit-code`，保证 stub 与产物一致。
"""

from __future__ import annotations

import json
import pathlib

from app.main import create_app

OUT = pathlib.Path(__file__).resolve().parents[1] / "packages" / "contracts" / "openapi.json"


def main() -> None:
    app = create_app()
    schema = app.openapi()
    OUT.write_text(
        json.dumps(schema, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {OUT.relative_to(pathlib.Path.cwd())}")


if __name__ == "__main__":
    main()
