# ReviewAgent 项目设计文档

版本：v0.1（课程 Demo 阶段）
定位：**多模态复习资料 → 可溯源思维导图 → 图谱问答 → 协同复习** 的一体化 Web 应用。
已确认约束：网页 Demo 优先；AI 能力以云 API 为主；后端 Python FastAPI、前端 React；RBAC 到知识库级；Redis 等基础设施留占位。

---

## 项目概述

学生备考时面对讲义 PDF、课件 PPT、图片笔记、往年试题等多模态资料，缺少一个能"消化"这些资料并支持验证式复习的工具。ReviewAgent 的核心链路：

1. **提取**：多模态资料统一解析为人类可读、可溯源的内容块（RAG 式切块，但产物面向人读而非仅面向检索）
2. **组织**：内容块自动组织成思维导图，每个节点可回跳到源文件的具体页/区域确认原文
3. **优化**：按 `docs/essay-reference.md` 的技术路线，解决图片按需读取（VLM 门控）、结构性图片保留、上下文压缩三个成本/质量问题
4. **问答**：AI 基于图谱回答问题，回答可选择性地沉淀回图谱
5. **协同**：多人共享知识库，同步彼此的问题与资料

非目标（Demo 阶段）：公网多租户、计费、移动端、实时多人光标协作。

---

## 总体架构

```mermaid
graph TB
    subgraph 前端 React SPA
        UI1[资料上传/管理]
        UI2[思维导图画布 React Flow]
        UI3[源文件查看器 回跳定位]
        UI4[AI 问答面板]
        UI5[协同/分享管理]
    end

    subgraph 后端 FastAPI
        GW[REST API + Auth/RBAC]
        ING[M1 摄取管线 后台任务]
        OPT[M3 优化层 压缩+图片门控]
        MAP[M2 图谱服务]
        QA[M4 问答服务 Graph-RAG]
        SYNC[M5 协同服务]
    end

    subgraph 存储
        PG[(PostgreSQL + pgvector)]
        OBJ[(对象存储 本地FS/MinIO)]
        RD[(Redis 占位: 缓存/队列/会话)]
    end

    subgraph 云 AI API
        OCR[OCR API]
        VLM[VLM 图片理解]
        LLM[LLM 生成/问答]
        EMB[Embedding]
    end

    UI1 --> GW --> ING
    UI2 --> MAP
    UI3 --> OBJ
    UI4 --> QA
    UI5 --> SYNC
    ING --> OPT
    OPT --> OCR & VLM & LLM & EMB
    QA --> LLM & EMB
    MAP & QA & SYNC --> PG
    ING --> OBJ
```

设计原则：

- **可溯源是一等公民**：任何 AI 产物（内容块、导图节点、问答回答）都必须携带 `SourceAnchor`（文件 + 页码 + 边界框），这是回跳确认与"人类可读"的基础，也排除了 essay-reference 1.2 节的软压缩路线
- **成本门控**：所有 VLM/LLM 调用经过 M3 优化层，Demo 阶段用启发式规则占位，接口按论文方案预留升级空间
- **摄取期离线、问答期在线**：重活（OCR、压缩、门控、建图）在上传后异步完成；问答期只做检索 + 生成，保证交互延迟

---

## 模块设计

### M1 多模态提取与人类可读化

输入：PDF（讲义/往年题）、PPTX、图片（拍照笔记）、Markdown/文本。

处理管线（Celery/ARQ 后台任务，逐文档执行）：

1. **格式归一**：PPTX/DOCX 经 LibreOffice headless 转 PDF；所有文档统一为"页"序列，图片文件视为单页文档
2. **全量 OCR 缓存**：每页调用 OCR 得到文本 + 版面结构 + 内嵌图片区域（bbox），结果落库作为"等效正文"，只跑一次（对应 essay-reference 工程小结的 ①）
3. **图片资产提取**：切出每页内嵌图片/图表，存对象存储，登记 `ImageAsset(page_id, bbox, ocr_text, caption)`——此时**不调 VLM**，是否深度识别由 M3 门控决定（Index Light, Reason Deep 的"索引期零 VLM"思路）
4. **语义切块 + 可读化改写**：LLM 按章节/知识点切块，把 OCR 原文改写为结构化的人类可读卡片（术语解释、公式、例题），每块记录 `SourceAnchor[]`；往年试题额外抽取为 `Question(题干, 答案, 关联知识点)` 结构
5. **向量化**：内容块 + 图片 caption 入 pgvector，供 M2 建图与 M4 检索

核心产物模型：

| 实体 | 关键字段 | 说明 |
|---|---|---|
| Document | kb_id, type, storage_key, status | 原始文件 |
| Page | doc_id, page_no, ocr_text, layout_json, render_key | 页级 OCR 缓存 + 页面渲染图 |
| Chunk | doc_id, readable_md, anchors[], embedding | 人类可读卡片，溯源锚点数组 |
| ImageAsset | page_id, bbox, thumb_key, vlm_status, vlm_desc | vlm_status: skipped/pending/done |
| ExamQuestion | doc_id, stem, answer, chunk_refs[] | 往年题结构化 |

`SourceAnchor = {doc_id, page_no, bbox?, quote?}`——前端回跳靠它渲染"第 N 页 + 高亮框"。

### M2 思维导图与溯源回跳

图谱模型：`MapNode(kb_id, title, summary_md, chunk_refs[], image_refs[], node_type, parent_hint)` + `MapEdge(src, dst, relation)`。node_type 区分：章节/知识点/例题/往年题/AI回答沉淀。

建图流程：M1 完成后，LLM 基于全部 Chunk 的标题与摘要生成层级骨架（章节→知识点），再把 Chunk、ExamQuestion、保留的 ImageAsset 挂到对应节点。支持手动增删改（拖拽、合并、重命名），AI 建图结果只是初稿。

回跳确认交互：

1. 点击节点 → 侧栏展示节点聚合的可读卡片（Chunk.readable_md）
2. 卡片上每段内容带溯源标记 → 点击打开源文件查看器，跳到 `anchor.page_no` 并按 bbox 高亮
3. PDF 用 pdf.js 原生渲染；PPT/图片用摄取期生成的页面渲染图（Page.render_key）展示

前端选型 React Flow（自定义节点 + dagre/elk 自动布局），数据量大时按子树懒加载。

### M3 优化层（essay-reference 落地）

三个问题各对应一条子管线，全部实现为 `Optimizer` 接口 + 可替换策略，Demo 用便宜策略，论文方案作为升级实现：

**上下文压缩**（对应第一部分 1.1/1.3）

- 场景 a：摄取期给"每节点正文"瘦身 → 无 query，用 **LLMLingua-2** 风格的任务无关压缩（Demo 占位：直接让 LLM 限预算改写，因为可读化本身就是一次压缩）
- 场景 b：问答期把检索到的多块上下文压进预算 → 有 query，用 **LongLLMLingua**（问题感知压缩 + 文档重排）；往年题驱动的重点提炼同理
- 硬压缩产物保持可读文本，溯源锚点在压缩时透传，不采用软压缩（1.2 节结论）

**图片按需读取（是否调 VLM）**（对应第二部分 2.1）

- 决策点后移：先用 OCR 文本 + 便宜 LLM 出草稿，仅当判定"信息缺口在图上"才升级调 VLM（Li & Gai 期望增益门控 + SAFE-Cascade learned router 的模板）
- Demo 占位：规则初筛——图内 OCR 文字占比高（近纯文本图）→ 跳过 VLM（DeepSeek-OCR 佐证）；图占页面面积小/装饰性 → 跳过；图表/示意图特征 → 进入 pending 队列按需识别
- 升级路径：积累 (query, 草稿, 是否升级, 双结果) 日志后训 learned router（RF 即可，SAFE-Cascade 显示启发式 37.3% vs learned 69.1%）

**结构性图片保留（选图进人读产物）**（对应 2.2/2.5）

- 问答期选证据图：按边际效用而非相似度——预留 **MEG-RAG** 式 reranker 接口（加图前后答案置信度变化），Demo 占位用"caption 相似度 + 图内冗余启发式"
- 导图节点保留图：**MSMO/MULSUM** 式选图——总结图/结构图（架构图、流程图、对比表）保留价值最高，Demo 用 VLM 单次分类（结构图/数据图/装饰图）+ 每节点图片数预算（MAGE-RAG 的显式预算思想）

```mermaid
graph LR
    A[图片资产] --> B{规则初筛<br/>高召回}
    B -->|纯文本图/装饰图| C[跳过 VLM<br/>用 OCR 文本]
    B -->|疑似结构图| D{效用门控<br/>Demo: 启发式<br/>升级: learned router}
    D -->|值得| E[VLM 深度识别<br/>结果缓存]
    D -->|不值| C
    E --> F{保留决策}
    F -->|结构性/总结性| G[挂到导图节点]
    F -->|冗余| H[仅存档可检索]
```

### M4 AI 问答（Graph-RAG）

流程：

1. 问题 embedding → 召回相关 MapNode + Chunk（向量 + 图邻域扩展：命中节点的父/子/兄弟节点纳入候选）
2. M3 压缩候选上下文至预算内；若判定需要图证据，按需取已识别的 vlm_desc 或触发按需 VLM
3. LLM 生成回答，强制引用节点：回答中的每个论断标注 `[node:id]`，前端渲染为可点击、可回跳源文件的引用
4. **回答接入图谱**：用户点"沉淀到图谱" → 回答存为 `node_type=qa` 的新节点，挂到引用最多的节点下，边 relation=derived_from；来源标记为 AI 生成 + 生成时间 + 原问题

回答不足以从图谱得出时明确说"资料中未覆盖"，不编造——这是复习工具的底线。

### M5 多人协同

Demo 阶段采用**共享知识库 + 事件流同步**，不做实时 CRDT：

- 邀请机制：Owner 生成邀请链接（带角色），成员加入后按 RBAC 访问
- 问题同步：成员在共享库提问的 QA 记录默认库内可见，可一键"采纳"别人的 QA 节点到导图
- 资料同步：成员上传资料到共享库，走同一条 M1 管线；个人库资料可"发布"副本到共享库
- 变更通知：`SyncEvent(kb_id, actor, event_type, payload)` 事件表 + 前端轮询（占位：升级为 Redis pub/sub + WebSocket 推送）
- 冲突策略：导图编辑用乐观锁（version 字段），冲突时后写者收到提示；Demo 不做操作合并

---

## 推荐技术栈

| 层 | 选型 | 版本基线 | 理由 |
|---|---|---|---|
| 前端框架 | React + TypeScript + Vite | React 18 LTS | 生态成熟；确认项 |
| 导图画布 | React Flow (@xyflow/react) + elkjs 布局 | 12.x | 自定义节点最灵活，MIT 协议 |
| PDF 渲染 | pdf.js | 4.x | 页跳转 + 自绘高亮层做 bbox 定位 |
| UI/状态 | Ant Design 5 + TanStack Query + Zustand | — | Demo 提速 |
| 后端 | Python 3.12 + FastAPI + SQLAlchemy 2 + Pydantic v2 | FastAPI 0.11x | 确认项；异步生态完整 |
| 后台任务 | ARQ（Redis 就绪前先用 FastAPI BackgroundTasks 占位） | — | 摄取管线异步化 |
| 数据库 | PostgreSQL 16 + pgvector | pgvector 0.7+ | 关系 + 向量一库搞定，Demo 免维护独立向量库 |
| 缓存/队列 | Redis 7 **（占位）** | — | 预留：任务队列、pub/sub、会话、API 结果缓存 |
| 对象存储 | 本地文件系统，接口按 S3 语义封装 | — | 后续无缝换 MinIO/OSS |
| 文档解析 | PyMuPDF（PDF）、python-pptx + LibreOffice headless（PPT） | — | 页渲染图 + 内嵌图提取 |
| OCR | 云 OCR API（如 Qwen-VL-OCR / 阿里读光），本地 fallback PaddleOCR | — | 云优先，确认项 |
| VLM/LLM | 云 API，通过 LiteLLM 统一网关（模型可配置） | — | 换模型不改代码；便于按模块配便宜/贵模型 |
| Embedding | 云 embedding API（text-embedding-v3 类） | — | 与 LLM 同厂商减少集成 |
| 压缩器 | llmlingua 库（LLMLingua-2/LongLLMLingua） | 0.2.x | M3 升级实现；Demo 用 LLM 改写占位 |
| 认证 | JWT（fastapi 生态 pyjwt）+ passlib | — | Demo 自建轻量认证即可 |
| 部署 | Docker Compose（web / api / worker / pg / redis 占位） | — | 单机 Demo，统一 80/443 入口 Nginx 反代 |

成本控制：LiteLLM 网关层记录每次调用的模块来源与 token 数，落 `ApiUsage` 表；M3 门控的效果（省了多少 VLM 调用）直接可观测——这本身可作为课程 Demo 的展示点。

---

## 数据模型概要

```mermaid
erDiagram
    User ||--o{ KbMember : joins
    KnowledgeBase ||--o{ KbMember : has
    KnowledgeBase ||--o{ Document : contains
    Document ||--o{ Page : splits
    Page ||--o{ ImageAsset : embeds
    Document ||--o{ Chunk : yields
    Document ||--o{ ExamQuestion : yields
    KnowledgeBase ||--o{ MapNode : owns
    MapNode ||--o{ MapEdge : links
    MapNode }o--o{ Chunk : references
    MapNode }o--o{ ImageAsset : keeps
    KnowledgeBase ||--o{ QaThread : hosts
    QaThread ||--o{ QaMessage : contains
    KnowledgeBase ||--o{ SyncEvent : logs
```

所有业务实体挂 `kb_id`，RBAC 检查统一在知识库维度完成。

---

## API 设计概要

REST，前缀 `/api/v1`，JWT Bearer 认证。核心端点：

| 端点 | 方法 | 说明 |
|---|---|---|
| `/kbs` `/kbs/{id}` | CRUD | 知识库管理 |
| `/kbs/{id}/members` | GET/POST/DELETE | 成员与角色管理（Owner） |
| `/kbs/{id}/invites` | POST | 生成邀请链接（带角色、有效期） |
| `/kbs/{id}/documents` | POST/GET | 上传（返回任务 id）、列表 |
| `/documents/{id}/status` | GET | 摄取管线进度（轮询） |
| `/pages/{id}/render` | GET | 页面渲染图（回跳查看器用） |
| `/kbs/{id}/map` | GET | 整图/子树拉取 |
| `/map/nodes` `/map/edges` | CRUD | 节点/边编辑（乐观锁 version） |
| `/nodes/{id}/sources` | GET | 节点溯源锚点列表 |
| `/kbs/{id}/qa` | POST | 提问（SSE 流式回答，带 [node:id] 引用） |
| `/qa/{id}/adopt` | POST | 回答沉淀为图谱节点 |
| `/kbs/{id}/events?since=` | GET | 协同事件流（轮询占位，预留 WebSocket） |
| `/images/{id}/analyze` | POST | 手动触发单图 VLM 识别（绕过门控的用户兜底） |

---

## 权限设计（RBAC）

角色绑定在 `KbMember(user_id, kb_id, role)`，知识库级粒度（已确认）。个人库即 `member 只有 Owner 本人` 的库，同一套模型不特判。

| 能力 | Owner | Editor | Viewer |
|---|---|---|---|
| 查看导图/资料/QA、回跳源文件 | ✔ | ✔ | ✔ |
| 提问（消耗 API 额度） | ✔ | ✔ | ✔ |
| 上传/删除**自己**上传的资料 | ✔ | ✔ | ✘ |
| 编辑导图、采纳 QA 入图 | ✔ | ✔ | ✘ |
| 删除他人资料、删除节点子树 | ✔ | ✘ | ✘ |
| 成员管理、邀请链接、改角色 | ✔ | ✘ | ✘ |
| 删除/转让知识库 | ✔ | ✘ | ✘ |

实现要点：

- FastAPI 依赖注入 `require_role(kb_id, min_role)` 统一做检查，角色序 Owner > Editor > Viewer；资源→kb_id 的归属解析在依赖层完成，业务代码不散落权限判断
- 邀请链接 = 签名 token（kb_id + role + 过期时间），接受即写 KbMember
- Demo 简化：预置演示账号、密码登录；预留字段 `User.auth_provider` 供后续接 OAuth
- API 用量按 `(user_id, kb_id)` 记账，为后续配额/计费留数据基础
- 升级路径：若将来要节点级私有笔记，加 `MapNode.visibility(kb/private)` 一列即可，不动权限框架

---

## 开发流程

里程碑制，每期产物可独立演示：

| 里程碑 | 内容 | 验收标准 |
|---|---|---|
| M0 基建（1 周） | 仓库脚手架、Docker Compose、CI（ruff/pytest/前端 lint）、认证与 RBAC 骨架、LiteLLM 网关 | 登录后建库、邀请成员生效 |
| M1 摄取（2 周） | PDF/PPT/图片上传 → OCR 缓存 → 切块可读化 → 溯源锚点；进度可视 | 上传一份讲义，看到可读卡片并回跳到源页高亮 |
| M2 导图（2 周） | AI 建图初稿 + React Flow 画布 + 手动编辑 + 节点侧栏溯源 | 一门课资料生成可编辑、可回跳的导图 |
| M3 问答（1.5 周） | Graph-RAG 问答 + 引用回跳 + 回答沉淀入图 | 问答带 [node] 引用，采纳后图上出现 QA 节点 |
| M4 优化（2 周） | 图片门控管线（规则版）、问答期 LongLLMLingua 压缩、ApiUsage 看板对比开关门控的成本 | Demo 展示"省了 X% VLM 调用、Y% token" |
| M5 协同（1 周） | 事件流同步、QA/资料采纳、乐观锁冲突提示 | 两账号共享一库，互相看到对方问题并采纳 |

顺序说明：优化模块（M4）排在问答之后，因为门控/压缩的收益要有基础链路才能度量；但 M1 摄取期就按 `Optimizer` 接口写，避免返工。

工程规范：Git 按 `docs/format/git-format.md`；文档按 `docs/format/md-format.md`；每里程碑结束跑一次演示走查 + 关键路径 pytest（摄取管线用小样本 fixture，云 API 全部 Mock）。

---

## 占位与升级清单

| 占位项 | Demo 实现 | 升级目标 |
|---|---|---|
| Redis | 不部署，BackgroundTasks + 事件表轮询 | ARQ 任务队列、pub/sub 实时推送、API 缓存 |
| 图片门控 | 规则启发式（OCR 占比/面积/类型） | SAFE-Cascade learned router（用积累日志训练） |
| 证据选图 | caption 相似度 + 预算 | MEG-RAG 边际效用 reranker |
| 文本压缩 | LLM 限预算改写 | LLMLingua-2 / LongLLMLingua |
| 协同 | 轮询 + 乐观锁 | WebSocket 推送；若需实时共编再评估 CRDT (Yjs) |
| 认证 | 自建密码 + JWT | OAuth2 / 校园统一认证 |
| 对象存储 | 本地 FS（S3 语义封装） | MinIO / 云 OSS |
| 评测 | 人工走查 | SlideVQA / MMLongBench-Doc 派生弱标签做门控评测 |
