# ReviewAgent 搭建方案（M0 脚手架执行指令）

本文档是 `interface-spec.md` 的落地执行方案，供 Claude Code 按阶段执行。目标：完成 M0 基建——monorepo 骨架、公共基座、全部 stub 契约端点、fixtures、契约生成、Docker Compose 与 CI。完成后四个模块（EXT/MAP/QA/UI）可并行开发、互不阻塞。

执行总则：

- 契约以 `interface-spec.md` 为唯一依据，任何端点路径、JSON 字段、Protocol 签名不得偏离；发现矛盾先停下报告，不要自行裁决
- 提交遵循 `../format/git-format.md`，每个阶段完成后独立提交（type 用 `build`/`feat`，scope 用阶段名）
- 文档写作遵循 `../format/md-format.md`
- 所有占位实现必须面向 `interface-spec.md` 占位清单中的接口编程（CachePort/TaskPort/StoragePort 等），正式化时只换实现

---

## 阶段总览

| 顺序 | 阶段 | 产物 | 验收 |
|---|---|---|---|
| 1 | 仓库与工具链 | pyproject、pnpm workspace、lint 配置 | `ruff check` / `pnpm lint` 可跑 |
| 2 | 目录骨架 | interface-spec 仓库结构全量目录 | 目录树与规范一致 |
| 3 | 后端 core 基座 | auth/RBAC、AI 网关、任务、事件、缓存、存储、protocols | core 单测通过 |
| 4 | 数据模型与迁移 | SQLAlchemy 模型 + alembic | `alembic upgrade head` 成功 |
| 5 | Stub 契约端点 | 四模块全部端点假数据实现 | 契约冒烟测试通过 |
| 6 | 前端骨架 | 应用壳、shared 层、MSW + fixtures | `pnpm dev` 可登录走完主路由 |
| 7 | contracts 生成 | openapi.json + TS 类型自动生成 | CI 生成产物与 stub 一致 |
| 8 | Compose 与 CI | docker compose、GitLab CI 流水线 | compose 起全栈冒烟通过 |

---

## 阶段一：仓库与工具链

技术基线（来自 `../project-design.md`）：Python 3.12 + FastAPI + SQLAlchemy 2 + Pydantic v2；React 18 + TypeScript + Vite；PostgreSQL 16 + pgvector。

1. 根目录创建 `pyproject.toml`（uv 管理，`apps/api` 为包），依赖：`fastapi uvicorn[standard] sqlalchemy[asyncio] asyncpg alembic pydantic pydantic-settings pyjwt passlib[bcrypt] litellm httpx python-multipart pymupdf`；dev 依赖：`ruff pytest pytest-asyncio respx`
2. 根目录 `package.json` + `pnpm-workspace.yaml`，workspace 含 `apps/web`、`packages/contracts`
3. lint 配置：ruff（line-length 100，含 isort 规则）；前端 eslint + prettier
4. `.env.example`：`DATABASE_URL`、`JWT_SECRET`、`LITELLM_*`（各模型别名）、`STORAGE_ROOT`

提交：`build: 初始化 monorepo 工具链`

## 阶段二：目录骨架

严格按 `interface-spec.md` 仓库结构章节创建，空模块放 `__init__.py` / `.gitkeep`：

```
apps/api/app/{core,models,modules/{extraction,mindmap,qa,workspace}}
apps/web/src/{shared,features/{extraction,mindmap,qa,workspace}}
packages/contracts/
fixtures/demo-kb/
```

每个 `modules/*` 内建 `router.py`、`service.py`（extraction 额外 `pipeline/`）。同时放置守门：

- `apps/api/tests/test_import_rules.py`：AST 扫描断言 `modules/*` 之间无直接 import（只允许经 `core`）
- 前端 eslint `no-restricted-imports`：禁止 `features/*` 互相 import

提交：`build: 创建 monorepo 目录骨架与模块隔离守门`

## 阶段三：后端 core 基座

`apps/api/app/core/` 下逐文件实现（归属 owner 见 interface-spec 基座表，脚手架阶段先统一建好）：

| 文件 | 内容 |
|---|---|
| `config.py` | pydantic-settings 读 env |
| `db.py` | async engine、session 依赖 |
| `security.py` | JWT 签发/校验、密码哈希 |
| `rbac.py` | `require_role(kb_id, min_role)` FastAPI 依赖；角色序 owner > editor > viewer；资源→kb_id 归属解析在此层完成 |
| `errors.py` | 统一错误体 `{error: {code, message, detail}}`；异常类映射 400/401/403/404/409/422/429，code 前缀按契约表 |
| `schemas.py` | 公共 Pydantic 模型：SourceAnchor、Chunk、ImageAsset、MapNode、MapEdge、QaMessage、SyncEvent、分页封装——字段与 interface-spec 核心数据契约逐字一致 |
| `protocols.py` | 原样照抄 interface-spec 的 5 个 Protocol：Retriever、ContextCompressor、ImageGate、GraphReader、EventBus |
| `cache.py` | `CachePort`（get/set/delete，ns+key）+ 进程内 dict+TTL 实现 |
| `tasks.py` | `TaskPort.enqueue(fn, payload) -> task_id`，BackgroundTasks 封装；任务状态表读写；`GET /tasks/{id}` 响应结构按契约（status/progress/stage/result_ref/error） |
| `events.py` | EventBus 实现：写 SyncEvent 表（自增 cursor），`/kbs/{id}/events?since=` 查询 |
| `ai_gateway.py` | LiteLLM 封装，唯一云调用入口；每次调用落 ApiUsage（module、model、tokens）；模型别名走配置 |
| `storage.py` | `StoragePort`（put/get/presign，S3 语义）+ 本地 FS 实现 |

单测：JWT 往返、require_role 三角色矩阵、错误体格式、cache TTL、task 状态流转、事件 cursor 递增。

提交：`feat(core): 公共基座（auth/RBAC/网关/任务/事件/缓存/存储）`

## 阶段四：数据模型与迁移

`apps/api/app/models/`，每个模型文件头注释 owner。实体清单（字段以 `../project-design.md` 数据模型章节 + interface-spec 数据契约为准）：

- UI 归属：User、KnowledgeBase、KbMember、Invite
- EXT 归属：Document、Page、Chunk（embedding 用 pgvector `Vector`）、ImageAsset、ExamQuestion、ApiUsage、TaskRecord
- MAP 归属：MapNode（含 `version` 乐观锁列）、MapEdge、SyncEvent
- QA 归属：QaThread、QaMessage

约定：主键 UUIDv4 字符串；所有业务实体带 `kb_id` 外键 + 索引；时间列 UTC。alembic 初始迁移一次生成；迁移文件统一走 alembic，禁止手写建表。

提交：`feat(models): 全量数据模型与初始迁移`

## 阶段五：Stub 契约端点

按 interface-spec「模块间 HTTP 契约」表逐行实现 stub router——真实路由 + Pydantic 请求/响应模型 + 假数据返回（从 fixtures 读取），归属放进对应 `modules/*/router.py`：

- workspace（UI）：`/auth/login` `/auth/me`、`/kbs` 及 members/invites CRUD——**此两组做真实现**（登录、RBAC 是其他所有端点的依赖，且 M0 验收是“登录后建库、邀请成员生效”）
- extraction（EXT）：documents 上传（202+task_id）、chunks、chunks/search、pages/render、images、`/internal/compress`
- mindmap（MAP）：map 整图、nodes/edges CRUD（含 409 乐观锁演示路径）、sources、rebuild（202）
- qa（QA）：threads/messages CRUD、`/qa/ask`（SSE：meta→delta×N→citations→done，按 fixtures 录制回放）、adopt

所有端点必须挂 `require_role`；异步触发类端点统一 202+task_id 约定。

契约冒烟测试（pytest+httpx）：每端点至少 1 条——鉴权 401、越权 403、正常 200/202 且响应结构校验通过。

提交：`feat(contracts): 四模块 stub 端点与契约冒烟测试`

### fixtures/demo-kb

按 interface-spec Mock 章节准备：1 知识库、1 份 10 页讲义的 Document/Page/Chunk/ImageAsset（Chunk 15 个左右，anchors 覆盖 bbox 与整页两种）、30 节点导图（三种以上 node_type）、2 条 QA 线程（含一条 SSE 事件序列 JSON 用于回放）。所有 UUID 固定硬编码，前后端共用。

## 阶段六：前端骨架

`apps/web`：Vite + React 18 + TS + Ant Design 5 + TanStack Query + Zustand + React Router。

- `shared/`：`theme/`（AntD token 定制 + CSS 变量）、`api/`（client + 错误拦截统一 toast）、hooks（`useAuth` `useApiClient` `useKbRole` `useKbEvents`——轮询 3s 封装在 hook 内）、`SourceViewer` 占位组件（props 契约按 interface-spec 前端组件契约，先渲染"第 N 页"占位图）
- 路由（按 `module-ui.md` 信息架构）：`/login` `/join/:inviteToken` `/kbs` `/kb/:id/{documents,map,qa,settings}`；`/kb/:id/map` 三栏布局壳，URL 状态联动 `?node=` `?viewer=` `?panel=`
- `features/mindmap` `features/qa` `features/extraction`：先放符合组件契约签名的占位组件（`MindMapCanvas`、`QaPanel` 渲染 fixtures 数据的静态版）
- MSW：读取 `fixtures/demo-kb` 拦截全部 `/api/v1/*`，`VITE_USE_MSW=1` 开关

验收：MSW 模式下登录 → 库列表 → 三栏主工作区 → 切换 `?panel=` 全程无报错。

提交：`feat(web): 应用壳、shared 层与 MSW 联调环境`

## 阶段七：contracts 生成

- `scripts/export_openapi.py`：实例化 FastAPI app，导出 `packages/contracts/openapi.json`
- `packages/contracts`：`openapi-typescript` 生成 TS 类型，产物提交入库（CI 校验 diff 为零，禁止手改）
- pnpm script：`pnpm contracts:gen`；前端 api client 引用生成类型

提交：`build(contracts): OpenAPI 导出与 TS 类型生成`

## 阶段八：Compose 与 CI

- `docker-compose.yml`：`api`（uvicorn）、`web`（vite build + nginx）、`pg`（postgres:16 + pgvector 镜像）、`redis`（占位，profile 隔离默认不起）；Nginx 反代统一 80 入口
- `.gitlab-ci.yml` 三阶段：
  1. lint：ruff + eslint + tsc --noEmit
  2. test：pytest（含 import 规则守门与契约冒烟；云 AI 一律 respx Mock）+ 前端 vitest
  3. contracts：跑 export 脚本，`git diff --exit-code packages/contracts`
- README 顶层：一条命令起全栈 `docker compose up`，种子数据加载脚本 `scripts/seed_demo.py`

提交：`build(ci): Docker Compose 与 GitLab CI 流水线`

---

## 最终验收清单

- [ ] `docker compose up` 后：注册/登录 → 创建知识库 → 生成邀请链接 → 第二账号加入生效（M0 验收标准）
- [ ] 全部契约端点可访问且响应结构与 `packages/contracts/openapi.json` 一致
- [ ] `pytest` 全绿；import 规则守门测试在制造一次违规 import 时确实失败
- [ ] 前端 MSW 模式脱后端可完整走 demo 流程
- [ ] `git log` 提交信息全部符合 git-format 规范

## 后续里程碑入口

M0 完成后按 `../project-design.md` 开发流程推进：M1 摄取（EXT，见 `module-extraction.md`）→ M2 导图（MAP，`module-mindmap.md`）→ M3 问答（QA，`module-qa.md`）→ M4 优化 → M5 协同。契约变更一律走 interface-spec 的 `[contract]` PR 流程。
