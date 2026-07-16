# M0 脚手架工作总结

阶段：M0 基建（对应 `docs/develop/scaffold-plan.md`）。分支 `build/m0-scaffold`，按阶段独立提交，8 个提交。
目标：完成 monorepo 骨架、公共基座、全部 stub 契约端点、fixtures、契约生成、Docker Compose 与 CI，
使 EXT/MAP/QA/UI 四模块可并行开发、互不阻塞。

## 分阶段产物

| 阶段 | 提交信息 | 关键产物 |
|---|---|---|
| 仓库与工具链 | `build: 初始化 monorepo 工具链` | 根 `pyproject.toml`（uv + hatchling，打包 `apps/api/app`）、pnpm workspace、ruff/prettier、`.env.example` |
| 目录骨架 | `build: 创建 monorepo 目录骨架与模块隔离守门` | interface-spec 全量目录、`test_import_rules.py`（AST 断言 `modules/*` 无跨模块 import） |
| core 基座 | `feat(core): 公共基座（auth/RBAC/网关/任务/事件/缓存/存储）` | config/db/security/rbac/errors/schemas/protocols/cache/storage/tasks/events/ai_gateway + core 单测 |
| 数据模型 | `feat(models): 全量数据模型与初始迁移` | 16 张表（按 owner 注释归属）、alembic 异步 env + 初始迁移（pgvector 扩展 + metadata 建表） |
| Stub 端点 | `feat(contracts): 四模块 stub 端点与契约冒烟测试` | workspace 真实现（auth/kbs/members/invites）+ EXT/MAP/QA stub + fixtures/demo-kb + 26 项契约冒烟 |
| 前端骨架 | `feat(web): 应用壳、shared 层与 MSW 联调环境` | Vite+React+AntD+Query+Zustand+Router、shared 设计系统/hooks、三栏工作区、MSW 脱后端 |
| 契约生成 | `build(contracts): OpenAPI 导出与 TS 类型生成` | `export_openapi.py`、`openapi.json`(31 端点)、`types.gen.ts`、`pnpm contracts:gen` |
| Compose 与 CI | `build(ci): Docker Compose 与 GitLab CI 流水线` | 根 `docker-compose.yml`（web/api/pg + redis 占位）、`.gitlab-ci.yml` 三阶段、`seed_demo.py`、README |

## 关键技术决策

- **测试跑 sqlite**：`conftest.py` 在导入 app 前覆盖 `DATABASE_URL` 为临时文件 sqlite，`uv run pytest apps/api` 无需起数据库；
  `db.py` 对 sqlite 用 NullPool 规避 async 跨事件循环复用连接；`Chunk.embedding`(pgvector Vector) 与 `SyncEvent.cursor`(BigInteger)
  用 `.with_variant(..., "sqlite")` 降级。
- **RBAC 资源解析**：`require_role(min_role)` 依赖 + 各模块注册 `doc_id/node_id/thread_id → kb` 解析器；
  body 携带 `kb_id` 的端点（如 `POST /map/nodes`）内联 `assert_member` 校验。
- **占位面向接口**：CachePort/StoragePort/TaskPort、EventBus、Retriever/ContextCompressor/ImageGate/GraphReader 均按 interface-spec
  Protocol 编程，Demo 用降级实现（进程内 dict/本地 FS/BackgroundTasks/轮询）。
- **契约唯一真源**：FastAPI 导出 `openapi.json`（sort_keys 稳定）→ openapi-typescript 生成 TS 类型，CI 用 `git diff --exit-code` 守门。
- **bcrypt 锁 `>=4.0,<4.1`**：passlib 1.7.4 与 bcrypt>=4.1 后端探测不兼容。

## 验证结果

- `uv run ruff check .` 干净；`uv run pytest apps/api` 26 passed；import 守门在制造越界 import 时确实失败。
- 前端 `tsc --noEmit` / `eslint` / `vitest` / `vite build` 全过；dev 服务器 MSW 模式正常启动。
- `alembic upgrade head` 成功建 16 表；`pnpm contracts:gen` 幂等（产物零 diff）。
- 契约冒烟覆盖：鉴权 401 / 越权 403 / 正常 200·202 / 乐观锁 409 / M0 邀请加入验收。

## 如何运行

```bash
docker compose up --build          # 一键全栈，http://localhost，演示账号 owner@demo.dev / demo12345
uv run pytest apps/api             # 后端测试（sqlite，云 AI 全 Mock）
pnpm --filter @reviewagent/web dev:mock   # 前端脱后端（MSW + fixtures）
pnpm contracts:gen                 # 重新生成 OpenAPI + TS 类型
```

## 偏离与说明

- 新增 `POST /auth/register`（M0 验收需"注册"，UI 归属，契约表未显式列出）。
- `docker-compose.yml` 置于仓库根目录（满足 `docker compose up`），nginx 反代作为统一 :80 入口。
- 前端 eslint/prettier 细化随 `apps/web`（阶段六）落地，因其依赖 web 源码。
- `docker compose up --build` 需拉取镜像，未在开发环境实跑；其余全部本地验证通过。

## 后续入口

按 `docs/project-design.md` 推进：M1 摄取（EXT，`module-extraction.md`）→ M2 导图（MAP）→ M3 问答（QA）→ M4 优化 → M5 协同。
契约变更走 interface-spec 的 `[contract]` PR 流程。
