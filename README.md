# ReviewAgent

多模态复习资料 → 可溯源思维导图 → 图谱问答 → 协同复习的一体化 Web 应用（课程 Demo）。

学生上传讲义 PDF/PPT/图片笔记/往年题，系统解析为人类可读、可溯源的内容块，自动组织成思维导图，
支持基于图谱的 AI 问答与多人共享知识库。设计文档见 `docs/`，接口契约以 `docs/develop/interface-spec.md` 为唯一真源。

## 技术栈

- 后端：Python 3.12 + FastAPI + SQLAlchemy 2 + PostgreSQL 16（pgvector）；AI 走 LiteLLM 统一网关
- 前端：React 18 + TypeScript + Vite + Ant Design 5 + TanStack Query + Zustand + React Router
- 契约：FastAPI 导出 OpenAPI → `packages/contracts` 生成 TS 类型（CI 校验零 diff）

## 一条命令起全栈

```bash
docker compose up --build
```

- 统一入口：<http://localhost>（nginx 反代 `/api` 到后端）
- 启动时自动执行数据库迁移与演示种子；演示账号 `owner@demo.dev` / `demo12345`（另有 `editor@demo.dev`）
- `redis` 为占位服务，默认不启（如需：`docker compose --profile with-redis up`）

## 本地开发

后端：

```bash
uv sync                                   # 安装依赖（含 dev）
cp .env.example .env                       # 按需填 DATABASE_URL / LITELLM_* 等
uv run alembic -c apps/api/alembic.ini upgrade head
uv run python scripts/seed_demo.py         # 加载演示种子
uv run uvicorn app.main:app --reload --app-dir apps/api
uv run pytest apps/api                      # 测试（云 AI 全 Mock，跑 sqlite）
```

前端：

```bash
pnpm install
pnpm --filter @reviewagent/web dev:mock     # VITE_USE_MSW=1 脱后端，读 fixtures 演示
pnpm --filter @reviewagent/web dev          # 连本地后端（vite 代理 /api → :8000）
pnpm contracts:gen                          # 重新生成 OpenAPI + TS 类型
```

## 目录结构

```
apps/api/     FastAPI 后端（core 基座 / models / modules：extraction·mindmap·qa·workspace）
apps/web/     React 前端（shared 设计系统与 hooks / features 各模块 / routes 页面装配）
packages/contracts/  OpenAPI + 生成的 TS 类型（CI 自动生成，禁止手改）
fixtures/demo-kb/    前后端共用的演示种子数据
docs/         设计与开发文档、契约规范
```

## 模块与开发

四人并行：EXT（提取+优化）、MAP（思维导图）、QA（问答）、UI（应用壳+设计系统）。
跨模块只能经 `core/protocols.py` 的 Protocol 或 HTTP 契约交互（CI 有 import 守门测试）。
里程碑与分工见 `docs/project-design.md` 与 `docs/develop/*`。
