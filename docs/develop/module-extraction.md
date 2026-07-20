# 模块开发文档：资料提取 + 优化压缩（EXT）

对应总体设计的 M1（摄取）+ M3（优化层）。契约以 `interface-spec.md` 为准。

## 职责边界

**In**：文件上传接收与存储；格式归一（PPT/DOCX→PDF）；页级 OCR 缓存与页面渲染图；内嵌图片提取与门控；语义切块与人类可读化改写；往年题结构化；向量化与检索服务；问答期上下文压缩；AI 网关与 ApiUsage 记账（基座）；异步任务框架（基座）。

**Out（不做）**：导图结构生成（MAP）；问答编排与回答生成（QA）；任何页面/组件 UI（前端上传页由 EXT 写在 `features/extraction/`，但视觉遵循 UI 设计系统）；权限模型（用基座 `require_role`）。

## 对外提供（被依赖）

| 交付 | 消费方 |
|---|---|
| `/kbs/{id}/documents` 上传 + `/tasks/{id}` 进度 | UI |
| `/documents/{id}/chunks`、`/kbs/{id}/chunks/search` | MAP、QA |
| `/pages/{id}/render`、`/images/{id}`、`/images/{id}/analyze` | UI、MAP、QA |
| `Retriever` / `ContextCompressor` / `ImageGate` Protocol 实现 | QA、MAP |
| Chunk / ImageAsset / SourceAnchor 数据契约 | 全部 |

## 对外依赖

基座 auth/RBAC（UI）、SyncEvent（MAP 基座，摄取完成时 emit `doc.ingested`）。**不依赖 MAP/QA 的任何接口**——本模块是依赖图的最上游，可完全独立开发。

## 内部设计

### 摄取管线

```mermaid
graph LR
    A[上传落盘 StoragePort] --> B[格式归一<br/>LibreOffice headless]
    B --> C[逐页: OCR API + 渲染图]
    C --> D[图片资产切取 + 规则初筛]
    D --> E[LLM 语义切块 + 可读化改写]
    E --> F[往年题结构化抽取]
    F --> G[embedding 入 pgvector]
    G --> H[emit doc.ingested]
```

实现为 pipeline stage 链，每 stage 幂等（以 doc_id + stage 记录完成状态），失败可从断点重跑。任务进度按 stage 权重上报 `TaskPort`。

切块与检索的结构化升级（outline/summarize stage、文档逻辑树、coarse-to-fine 检索）见 `ext-chunk-tree.md`。

关键实现约定：

- OCR 结果、页面渲染图、图片缩略图全部写 StoragePort 并落库引用，**同一文档只处理一次**
- 可读化改写 Prompt 必须要求输出中保留段落级来源标记，程序据此组装 `anchors[]`；无法定位的段落 anchor 退化为整页
- 切块目标 300–800 token，`kind` 分类由改写 LLM 同步输出
- 往年题识别：文档名/首页特征 + LLM 判别，命中则额外跑 ExamQuestion 抽取

### 优化层（M3）

三个策略接口 + Demo 实现，目录 `modules/extraction/optimize/`：

| 接口 | Demo 实现 | 升级实现（预留类名） |
|---|---|---|
| `ImageGate.ensure_analyzed` | 规则：`decorative`（面积 < 页面 3%，或近纯色/接近空白）或 `text_only`（图区被页面文字层覆盖 > 0.7）→ skipped；其余 pending，被调用时才走 VLM，结果缓存 | `LearnedRouterGate`（SAFE-Cascade 式 RF，特征：query、草稿置信度、图类别、OCR 覆盖率） |
| `ContextCompressor.compress` | 便宜 LLM 按 token_budget 改写压缩，保 anchor 映射 | `LongLLMLinguaCompressor`（问题感知 + 文档重排） |
| 摄取期正文瘦身 | 可读化改写本身即压缩，不额外处理 | `LLMLingua2Rewriter`（任务无关压缩） |

门控决策与结果必须写日志表 `GateDecision(image_id, query, features, decision, cost_saved)`——既是 Demo 展示素材（省了多少 VLM 调用），也是将来训 learned router 的训练集。

门控两道关卡的度量口径、当前阈值与论文的差距、局限与升级路径见 `ext-image-gate.md`。

### AI 网关（基座职责）

`core/ai_gateway.py`：LiteLLM 封装，按用途路由模型（`ocr` / `rewrite` / `vlm` / `embed` / `qa` 五个逻辑通道，模型名走环境变量）；每次调用记 `ApiUsage(user_id, kb_id, channel, tokens, cost_est, module)`；所有模块**禁止**绕过网关直调云 API。

## 目录与交付物

```
apps/api/app/modules/extraction/
├── router.py            # 上传/文档/chunk/图片/检索/compress 端点
├── pipeline/            # stages: normalize, ocr, images, chunking, exam, embed
├── optimize/            # gate.py, compressor.py, 各 Protocol 实现
├── service.py           # Retriever 实现
└── schemas.py           # Pydantic（与 interface-spec 数据契约一一对应）
apps/web/src/features/extraction/   # 上传页、文档列表、摄取进度、卡片浏览
fixtures/demo-kb/        # 与 QA Owner 共建：种子讲义处理产物 JSON
```

## 开发排期（与总里程碑对齐）

| 周 | 内容 |
|---|---|
| W1 (M0) | stub router + 数据契约 Pydantic；AI 网关 + 任务框架基座；fixtures 初版 |
| W2–W3 | 管线 stage 全链路（PDF 先行，PPT/图片跟进）；上传前端页 |
| W4 | 检索端点 + Retriever；ExamQuestion；图片规则门控 |
| W7–W8 (M4) | ContextCompressor 正式版、门控日志看板数据、按需 VLM 打通 QA |

## 验收标准

- 上传 10 页 PDF 讲义 ≤ 3 分钟出全部 Chunk，任一卡片可经 anchors 回跳定位
- 同一文档重复触发管线不产生重复数据（幂等）
- 纯文本截图类图片 0 次 VLM 调用；`/images/{id}/analyze` 手动触发可绕过门控
- `chunks/search` P95 < 500ms（fixtures 规模）
- pytest 覆盖管线各 stage（云 API 全 Mock），CI 绿
