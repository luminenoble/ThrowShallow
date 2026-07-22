# ReviewAgent 接口规范（公共基座）

版本 v0.1 · 形态：Web（已确认）· 本文档是四个开发模块的**唯一耦合点**，任何跨模块交互必须以此为准。修改契约需四人评审后更新本文档，禁止私下口头约定。

四模块与负责人占位：

| 代号 | 模块 | 文档 | 主要形态 |
|---|---|---|---|
| EXT | 资料提取 + 优化压缩 | `module-extraction.md` | 后端管线 |
| MAP | 思维导图构建 | `module-mindmap.md` | 后端图谱服务 + 画布组件 |
| QA | AI 问答 + 交互设计 | `module-qa.md` | 后端 Graph-RAG + 问答组件 |
| UI | 整体 UI + 用户界面 | `module-ui.md` | 应用壳、设计系统、源文件查看器 |

---

## 仓库结构与代码归属

Monorepo，按目录划界，**只允许通过契约层互相引用**：

```
reviewagent/
├── apps/api/                 # FastAPI 单应用
│   └── app/
│       ├── core/             # 公共基座：auth、RBAC、DB、事件、任务、AI网关、缓存接口
│       ├── models/           # SQLAlchemy 模型（按 owner 注释归属，迁移统一走 alembic）
│       └── modules/
│           ├── extraction/   # EXT 专属：router + service + pipeline
│           ├── mindmap/      # MAP 专属
│           ├── qa/           # QA 专属
│           └── workspace/    # UI 专属（kb/成员/邀请等壳层业务）
├── apps/web/                 # React SPA
│   └── src/
│       ├── shared/           # UI 提供：设计系统、api client、SourceViewer、路由壳
│       └── features/
│           ├── extraction/   # EXT 前端页面（上传/进度/卡片列表）
│           ├── mindmap/      # MAP 画布组件
│           ├── qa/           # QA 问答面板
│           └── workspace/    # UI：登录、库管理、成员、设置
├── packages/contracts/       # OpenAPI 导出 + TS 类型（CI 自动生成，禁止手改）
└── fixtures/                 # 联调种子数据（见 Mock 章节）
```

跨模块 import 规则：`modules/*` 之间**禁止直接 import**，需要对方能力时走 `core/` 中定义的 Protocol 接口或 HTTP；前端 `features/*` 之间禁止互相 import，共享物一律下沉 `shared/`。

公共基座（`core/` 与 `shared/`）在 M0 周共建，归属：

| 基座项 | Owner | 内容 |
|---|---|---|
| 认证 + RBAC + 用户/库/成员模型 | UI | JWT、`require_role` 依赖、邀请链接 |
| AI 网关（LiteLLM 封装）+ ApiUsage 记账 | EXT | 所有云调用唯一入口 |
| 异步任务框架 + 任务状态表 | EXT | BackgroundTasks 封装，接口兼容 ARQ |
| SyncEvent 事件表 + 轮询端点 | MAP | 导图编辑是最大事件源 |
| Docker Compose / CI / contracts 生成 | QA | 联调环境即问答链路依赖全家 |

---

## 通用 REST 约定

- 前缀 `/api/v1`，JSON，UTF-8；ID 一律 UUIDv4 字符串；时间 ISO8601 UTC
- 认证：`Authorization: Bearer <JWT>`；JWT payload 含 `sub`(user_id)
- 分页：`?page=1&size=20`，响应 `{items, total, page, size}`
- 错误响应统一：

```json
{ "error": { "code": "KB_FORBIDDEN", "message": "无权访问该知识库", "detail": {} } }
```

| HTTP | code 前缀示例 | 场景 |
|---|---|---|
| 400 | `VALIDATION_*` | 参数错误 |
| 401 | `AUTH_*` | 未登录/token 失效 |
| 403 | `KB_FORBIDDEN` / `ROLE_REQUIRED` | RBAC 拒绝 |
| 404 | `*_NOT_FOUND` | 资源不存在或不属于该 kb |
| 409 | `VERSION_CONFLICT` | 乐观锁冲突（携带服务端最新 version） |
| 422 | `PIPELINE_*` | 管线处理失败 |
| 429 | `BUDGET_EXCEEDED` | API 用量超额（占位） |

RBAC：所有业务端点必须声明 `require_role(kb_id, "viewer"|"editor"|"owner")`（core 提供）。角色矩阵见 `../project-design.md` 权限章节，此处不重复。

异步任务约定（EXT 管线、MAP 建图共用）：

```
POST 触发类端点 → 202 { "task_id": "..." }
GET /api/v1/tasks/{task_id} → { "status": "queued|running|done|failed",
                                "progress": 0.42, "stage": "ocr",
                                "result_ref": {...}, "error": null }
```

---

## 核心数据契约

以下 JSON Schema 是跨模块传递的公共对象，字段增删必须评审。

**SourceAnchor**（溯源锚点，全系统一等公民）：

```json
{
  "doc_id": "uuid",
  "page_no": 3,
  "bbox": [0.12, 0.30, 0.88, 0.55],
  "quote": "可选，原文摘录"
}
```

bbox 为页面归一化坐标 `[x0, y0, x1, y1]`，null 表示整页。

**Chunk**（EXT 产出，MAP/QA 消费）：

```json
{
  "id": "uuid", "kb_id": "uuid", "doc_id": "uuid|null",
  "readable_md": "## 进程调度\n...",
  "summary": "一句话摘要",
  "anchors": ["SourceAnchor"],
  "image_refs": ["image_asset_id"],
  "kind": "concept|example|exam_question|qa",
  "token_len": 512
}
```

`kind=qa` 为用户/AI 派生的问题块（见 `qa-ingest.md`）：`doc_id` 允许为 `null`（问题不唯一属于某文档，来源经 `anchors[].doc_id` 表达）；其余 kind 的 `doc_id` 仍非空。默认检索排除 `qa`。

**ImageAsset**（EXT 产出）：

```json
{
  "id": "uuid", "page_id": "uuid", "bbox": [0,0,1,1],
  "thumb_url": "/api/v1/images/{id}/thumb",
  "category": "structural|data|decorative|text_only|unknown",
  "vlm_status": "skipped|pending|done",
  "vlm_desc": "VLM 识别结果 markdown，可为 null"
}
```

**MapNode / MapEdge**（MAP 产出，QA/UI 消费）：

```json
{
  "id": "uuid", "kb_id": "uuid", "version": 3,
  "title": "进程调度", "summary_md": "...",
  "node_type": "chapter|concept|example|exam|qa",
  "chunk_refs": ["chunk_id"], "image_refs": ["image_asset_id"],
  "meta": { "created_by": "user_id|ai", "qa_thread_id": null }
}
{ "id": "uuid", "src": "node_id", "dst": "node_id",
  "relation": "contains|related|derived_from" }
```

**QaMessage**（QA 产出）：

```json
{
  "id": "uuid", "thread_id": "uuid", "role": "user|assistant",
  "content_md": "回答正文，引用写作 [node:uuid] 内联标记",
  "citations": [ { "node_id": "uuid", "anchors": ["SourceAnchor"] } ],
  "adopted_node_id": null
}
```

**SyncEvent**（MAP 基座提供，全模块写入）：

```json
{
  "cursor": 1024, "kb_id": "uuid", "actor_id": "uuid",
  "event_type": "doc.ingested|map.node_changed|qa.asked|qa.adopted|member.joined",
  "payload": {}, "created_at": "..."
}
```

---

## 模块间 HTTP 契约（端点归属）

| 端点 | 方法 | Owner | 消费方 |
|---|---|---|---|
| `/auth/login` `/auth/me` | POST/GET | UI | 全部 |
| `/kbs` `/kbs/{id}` `/kbs/{id}/members` `/kbs/{id}/invites` | CRUD | UI | 全部 |
| `/kbs/{id}/documents`（上传，multipart） | POST | EXT | UI |
| `/kbs/{id}/documents` `/documents/{id}` | GET/DELETE | EXT | UI, MAP |
| `/documents/{id}/chunks` | GET | EXT | MAP, QA, UI |
| `/kbs/{id}/chunks/search?q=&k=&kinds=&granularity=`（向量检索，`kinds` 可重复省略则排除 qa，`granularity`=chunk\|section\|auto） | GET | EXT | QA, MAP |
| `/documents/{id}/tree`（文档逻辑树，MAP 建图种子/前端结构导航） | GET | EXT | MAP, UI |
| `/pages/{id}/render`（页面渲染图 PNG） | GET | EXT | UI(SourceViewer) |
| `/images/{id}` `/images/{id}/analyze` | GET/POST | EXT | MAP, QA, UI |
| `/internal/compress`（问答期压缩，见下） | POST | EXT | QA |
| `/internal/chunks/ingest`（问题摄取，见 `qa-ingest.md`） | POST | EXT | QA |
| `/kbs/{id}/map`（整图/子树） | GET | MAP | UI, QA |
| `/map/nodes` `/map/nodes/{id}` `/map/nodes/{id}/merge` `/map/edges` | CRUD；合并节点 | MAP | UI, QA |
| `/map/nodes/{id}/sources` | GET | MAP | UI |
| `/kbs/{id}/map/rebuild`（AI 建图，异步任务） | POST | MAP | UI |
| `/kbs/{id}/qa/threads` `/threads/{id}/messages` | CRUD | QA | UI |
| `/kbs/{id}/qa/ask`（SSE 流式） | POST | QA | UI |
| `/qa/messages/{id}/adopt` | POST | QA | UI |
| `/kbs/{id}/events?since={cursor}` | GET | MAP(基座) | 全部前端 |
| `/tasks/{id}` | GET | EXT(基座) | 全部 |

**内部服务契约**（Python Protocol，`core/protocols.py`，避免模块直接 import 实现）：

```python
class Retriever(Protocol):        # EXT 实现，QA/MAP 消费
    async def search(self, kb_id: str, query: str, k: int,
                     kinds: list[str] | None = None,
                     granularity: str = "chunk") -> list[Chunk]: ...
    # kinds=None → 默认集合 concept/example/exam_question（排除 qa）；显式传入严格过滤
    # granularity=chunk（碎块）| section（返回节摘要作载体 Chunk，id=树节点 id）| auto（宽泛问题升到 section）

class ContextCompressor(Protocol): # EXT 实现，QA 消费
    async def compress(self, query: str, chunks: list[Chunk],
                       token_budget: int) -> CompressedContext:
        """返回压缩后文本；必须透传 anchors 映射"""

class ImageGate(Protocol):         # EXT 实现，QA/MAP 消费
    async def ensure_analyzed(self, image_id: str,
                              reason: str) -> ImageAsset:
        """按需触发 VLM；已识别直接返回缓存结果"""

class GraphReader(Protocol):       # MAP 实现，QA 消费
    async def neighborhood(self, node_ids: list[str],
                           hops: int = 1) -> Subgraph: ...

class EventBus(Protocol):          # 基座实现，全模块消费
    async def emit(self, kb_id: str, event_type: str, payload: dict): ...
```

SSE 流式约定（`/qa/ask`）：`text/event-stream`，事件序列 `meta`（thread/message id）→ 多个 `delta`（增量 token）→ `citations` → `done`；错误发 `error` 事件后关闭。

---

## 前端组件契约

UI 模块提供应用壳与共享组件；MAP、QA 各交付一个自包含 feature 组件，由 UI 装配进路由。props/事件即契约：

```tsx
// UI 提供，MAP/QA 消费
<SourceViewer docId page bbox? onClose />        // 源文件回跳查看器
useApiClient() / useAuth() / useKbRole(kbId)     // shared hooks
useKbEvents(kbId, handler)                       // 事件轮询订阅

// MAP 交付
<MindMapCanvas kbId
  onNodeSelect={(node) => void}      // UI 打开节点详情侧栏
  onSourceJump={(anchor) => void}    // UI 打开 SourceViewer
  focusNodeId?                        // QA 引用点击后定位
/>

// QA 交付
<QaPanel kbId
  onCitationClick={(nodeId, anchor?) => void}  // UI 联动画布/查看器
  onAdopted={(nodeId) => void}                 // 通知画布刷新
/>
```

联动规则：所有跨组件跳转都经 UI 壳层路由（`/kb/:id/map?node=`、`?viewer=doc:page`），组件间不直接互调。

---

## Mock 与并行联调

目标：任何一人缺席，其余三人照常开发。

- **契约先行**：M0 周内各 Owner 先提交只含 Pydantic 模型 + 假数据返回的 stub router，CI 从 FastAPI 导出 OpenAPI 到 `packages/contracts/openapi.json`，并生成 TS 类型。契约变更 = PR 改 stub + 评审
- **前端脱后端**：MSW（Mock Service Worker）读取 `fixtures/` 拦截请求；`fixtures/demo-kb/` 提供一套完整种子：1 个知识库、1 份 10 页讲义的 Document/Page/Chunk/ImageAsset、30 节点导图、2 条 QA 线程（含 SSE 录制回放）
- **后端脱前端**：pytest + httpx 按契约写集成测试；云 AI 调用在测试中一律 Mock（respx 拦截 LiteLLM）
- **周节奏**：周一契约评审（本文档 PR），周五 docker compose 联调冒烟

---

## 占位清单（预留待正式上线填补）

代码必须面向以下接口编程，Demo 用降级实现，正式化时只换实现不改调用方：

| 占位 | Demo 实现 | 接口约定 | 正式实现 |
|---|---|---|---|
| 缓存 | `core/cache.py` 进程内 dict + TTL | `CachePort.get/set/delete(ns, key)` | Redis 7（页面渲染图、检索结果、VLM 结果缓存） |
| 任务队列 | BackgroundTasks 封装 | `TaskPort.enqueue(fn, payload) -> task_id` | ARQ + Redis，接口不变 |
| 事件推送 | 前端 3s 轮询 `/events?since=` | `useKbEvents` hook 内封装 | WebSocket `/ws/kbs/{id}`，hook 内切换，业务代码零改动 |
| 会话/限流 | JWT 无状态、不限流 | 中间件插槽已留 | Redis 会话黑名单 + 用户级限流 |
| 图片门控 | 规则启发式 | `ImageGate` Protocol | SAFE-Cascade learned router |
| 证据选图 | caption 相似度 | `EvidenceSelector` Protocol | MEG-RAG 边际效用 reranker |
| 文本压缩 | LLM 限预算改写 | `ContextCompressor` Protocol | LLMLingua-2 / LongLLMLingua |
| 对象存储 | 本地 FS | `StoragePort`（S3 语义：put/get/presign） | MinIO / 云 OSS |
| 配额计费 | 只记账不拦截 | ApiUsage 表 + 429 错误码已定义 | 用户/库级配额拦截 |
| 桌面化 | 不做 | 前端不用浏览器专属 API 之外能力 | Tauri 包壳（登录改 deep-link） |

---

## 契约变更流程

1. 提 PR 修改本文档 + 对应 stub/Pydantic 模型，标题带 `[contract]`
2. 影响到的模块 Owner 必须 review 通过
3. 合并后 CI 重新生成 `packages/contracts`，各模块在下个迭代内适配
4. 破坏性变更需版本化（新增 `/api/v2` 端点），Demo 阶段尽量向后兼容
