# CLAUDE.md

## 项目简介

ReviewAgent：多模态复习资料 → 可溯源思维导图 → 图谱问答 → 协同复习的一体化 Web 应用（课程 Demo 阶段）。学生上传讲义 PDF/PPT/图片笔记/往年题，系统解析为人类可读、可溯源的内容块，自动组织成思维导图，支持基于图谱的 AI 问答与多人共享知识库。

技术栈：后端 Python 3.12 + FastAPI + SQLAlchemy 2 + PostgreSQL 16 (pgvector)；前端 React 18 + TypeScript + Vite + Ant Design 5 + React Flow；AI 能力走云 API（LiteLLM 统一网关）。

当前状态：文档设计阶段，代码尚未搭建。搭建按 `docs/develop/scaffold-plan.md` 执行。

## 核心设计原则

- **可溯源是一等公民**：一切 AI 产物（Chunk、导图节点、问答回答）必须携带 `SourceAnchor{doc_id, page_no, bbox?, quote?}`，支持回跳源文件定位高亮
- **成本门控**：所有 VLM/LLM 调用经优化层（图片门控、上下文压缩），Demo 用启发式占位，接口按论文方案预留升级
- **契约先行**：`docs/develop/interface-spec.md` 是四个开发模块的唯一耦合点；跨模块交互只能走契约端点或 `core/protocols.py` 的 Protocol，`modules/*` 与 `features/*` 之间禁止直接 import
- **占位面向接口**：Redis/对象存储/任务队列等基础设施 Demo 用降级实现，但必须面向 CachePort/TaskPort/StoragePort 等接口编程

## 模块划分（四人并行）

| 代号 | 模块 | 形态 |
|---|---|---|
| EXT | 资料提取 + 优化压缩 | 后端摄取管线 + 检索/压缩/图片门控服务 |
| MAP | 思维导图构建 | 图谱服务 + MindMapCanvas 画布组件 + 事件基座 |
| QA | AI 问答 + 交互设计 | Graph-RAG 问答 + QaPanel 组件 + Compose/CI 基座 |
| UI | 整体 UI + 用户界面 | 应用壳、设计系统、SourceViewer、auth/RBAC 基座 |

## docs 目录索引

| 文档 | 内容 |
|---|---|
| `docs/project-design.md` | 总体设计：架构、M1–M5 模块设计、技术栈、数据模型、API 概要、RBAC、里程碑计划 |
| `docs/develop/interface-spec.md` | **接口规范（契约唯一来源）**：仓库结构、REST 约定、核心数据契约（SourceAnchor/Chunk/ImageAsset/MapNode/QaMessage/SyncEvent）、端点归属、Protocol 定义、前端组件契约、Mock 策略、占位清单、契约变更流程 |
| `docs/develop/scaffold-plan.md` | M0 脚手架搭建执行方案（Claude Code 按此执行） |
| `docs/develop/workflow.md` | EXT 工作流程与接手指南：进度速览、本地开发/测试、Git 协作、服务器部署、进行中任务（凭据在 gitignore 的 server-access.local.md） |
| `docs/develop/module-extraction.md` | EXT 模块开发文档：摄取管线、优化层实现 |
| `docs/develop/ext-chunk-tree.md` | EXT 文档逻辑树设计：RAPTOR 式层级摘要、coarse-to-fine 检索、与 MAP 图的独立边界 |
| `docs/develop/ext-image-gate.md` | EXT 图片门控设计与调参指南：两道关卡、度量口径、参数与论文差距、局限与升级路径 |
| `docs/develop/ext-image-gate-eval.md` | EXT 图片门控无人工标注评测：L1/L2/L3 方案、弱标签口径、L2 结果与调参建议、复现 |
| `docs/develop/qa-ingest.md` | QA×EXT×MAP 问题摄取契约与 EXT 实现：`/internal/chunks/ingest`、kind=qa、doc_id 放开、检索默认排除 qa |
| `docs/develop/module-mindmap.md` | MAP 模块开发文档：AI 建图、图谱 CRUD、画布 |
| `docs/develop/module-qa.md` | QA 模块开发文档：问答编排、SSE、adopt 流程 |
| `docs/develop/module-ui.md` | UI 模块开发文档：路由信息架构、三栏主工作区、设计系统 |
| `docs/develop/ui-development-log.md` | UI 开发与变更记录：功能介绍、修改文件、接口、权限、测试与后续模板 |
| `docs/format/git-format.md` | Git 提交与分支规范（Conventional Commits 中文变体） |
| `docs/format/md-format.md` | Markdown 写作规范（标题禁止手写序号、Typora/GFM 扩展语法） |
| `docs/format/memory-format.md` | 记忆文件格式规范 |
| `docs/compress-opt-docs/essay-reference.md` | 压缩与图片选择技术文献参考（LLMLingua 系、VLM 门控、MEG-RAG 等选型依据） |
| `docs/periodical-summary/<主题>/` | 阶段性工作总结归档（每完成一阶段/里程碑写一份，主题名 kebab-case，如 `scaffold`） |

## 工程规范（必须遵守）

- Git：工作平台为 GitLab（提交身份 `Lumine <56428861@gitlab.com>`，已在本仓库 local config 配置）；提交信息与分支命名严格按 `docs/format/git-format.md`（`<type>[(scope)]: <subject>`，分支 `<type>/<描述>`）
- Markdown：按 `docs/format/md-format.md`，标题不加任何序号前缀
- 契约变更：修改 `interface-spec.md` 必须走 `[contract]` PR + 受影响模块 Owner 评审，禁止私下约定；`packages/contracts/` 由 CI 生成，禁止手改
- REST：前缀 `/api/v1`，UUIDv4 字符串 ID，ISO8601 UTC，统一错误体 `{error: {code, message, detail}}`，业务端点必须挂 `require_role`
- 测试：云 AI 调用一律 Mock（respx 拦截 LiteLLM）；跨模块 import 有 CI 守门测试
- 阶段性总结：每完成一个阶段/里程碑，在 `docs/periodical-summary/<主题>/` 下写一份工作总结（主题名 kebab-case，如 `scaffold`），内容含产物清单、关键决策、验证结果、后续入口；遵循 `docs/format/md-format.md`

## 常用命令（脚手架完成后生效）

```bash
docker compose up            # 起全栈（api/web/pg）
pnpm dev                     # 前端开发（VITE_USE_MSW=1 可脱后端）
pytest apps/api              # 后端测试
pnpm contracts:gen           # 重新生成 OpenAPI + TS 类型
python scripts/seed_demo.py  # 加载 fixtures/demo-kb 种子数据
```
