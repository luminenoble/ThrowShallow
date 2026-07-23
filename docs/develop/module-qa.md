# 模块开发文档：AI 问答 + 交互设计（QA）

对应总体设计的 M4。契约以 `interface-spec.md` 为准。

## 职责边界

**In**：Graph-RAG 问答编排（检索→压缩→生成→引用）；SSE 流式输出；QA 线程/消息管理；回答沉淀入图（adopt）；`QaPanel` 前端组件及其交互设计（提问、流式渲染、引用点击、采纳流程）；协同场景下 QA 的可见与采纳交互；Docker Compose / CI 基座。

**Out（不做）**：检索索引与压缩器实现（EXT 提供 `Retriever`/`ContextCompressor`/`ImageGate`，QA 只调用）；图谱存储与画布（MAP，adopt 时调 MAP 的节点写入接口）；源文件查看器（UI 的 `SourceViewer`）。

## 对外提供（被依赖）

| 交付 | 消费方 |
|---|---|
| `/kbs/{id}/qa/ask`（SSE）、threads/messages CRUD、`/qa/messages/{id}/adopt` | UI |
| `<QaPanel kbId onCitationClick onAdopted />` | UI |
| QaMessage 数据契约（citations 结构） | UI、MAP |
| Docker Compose、CI、contracts 自动生成（基座） | 全部 |

## 对外依赖

| 依赖 | 用途 | 未就绪时的替代 |
|---|---|---|
| EXT `Retriever.search` | 向量召回 | fixtures chunk + 关键词匹配假实现 |
| EXT `ContextCompressor` | 上下文进预算 | 直通（不压缩） |
| EXT `ImageGate.ensure_analyzed` | 按需图证据 | 恒返回 vlm_desc=null |
| MAP `GraphReader.neighborhood` | 图邻域扩展 | 空扩展 |
| MAP `/map/nodes` POST | adopt 写节点 | stub 端点 |
| UI `SourceViewer` / 设计系统 | 引用回跳 | console.log 占位 |

全部依赖走 Protocol/HTTP，**每个依赖都有降级假实现**，本模块可全程独立开发。

## 内部设计

### 问答编排（后端）

```mermaid
graph LR
    A[问题] --> B[embedding 召回 top-k Chunk<br/>Retriever]
    B --> C[图邻域扩展<br/>GraphReader 命中节点的父/子/兄弟]
    C --> D[候选去重排序]
    D --> E[压缩进 token 预算<br/>ContextCompressor]
    E --> F{草稿判定<br/>缺口在图上?}
    F -->|是| G[ImageGate 按需取图证据]
    F -->|否| H[LLM 生成 SSE 流式]
    G --> H
    H --> I[解析 node:id 引用 → citations]
```

实现约定：

- Prompt 强制两条纪律：论断必须内联 `[node:uuid]` 引用（uuid 来自上下文中标注的节点）；资料未覆盖时明确回答"资料中未覆盖"，禁止编造
- 生成结束后校验 citations：引用了不存在/不在候选内的 node 一律剔除并记日志（幻觉监控指标）
- "缺口在图上"判定 Demo 版：草稿回答 + 便宜 LLM 自评（answerable? missing_modality?），即 Li & Gai 决策点后移思路的最简占位；升级路径在 EXT 的 learned router
- token 预算与模型走 AI 网关 `qa` 通道；每问记 ApiUsage

### 回答沉淀（adopt）

1. `POST /qa/messages/{id}/adopt`，可选 `parent_node_id`（默认取 citations 中被引用最多的节点）
2. 调 MAP 节点写入：`node_type=qa`，`summary_md` 为回答精简版（LLM 二次压缩到 ~150 token），`meta.qa_thread_id` 回链原线程，边 `derived_from`
3. emit `qa.adopted`；回写 `adopted_node_id` 防重复采纳

### QaPanel 交互设计（前端）

- 布局：线程列表 + 对话区，作为侧栏面板被 UI 装配（画布页右侧抽屉 / 独立页两种容器都要兼容，组件内不假设宽度 > 360px）
- 流式渲染：SSE delta 增量渲染 markdown；`[node:id]` 实时替换为引用胶囊（节点标题 + 序号）
- 引用交互：胶囊单击 → `onCitationClick(nodeId)`（UI 联动画布 focus）；胶囊悬停 → 浮层预览节点摘要 + "查看原文"按钮 → `onCitationClick(nodeId, anchor)` 打开 SourceViewer
- 采纳流程：回答底部"沉淀到图谱"→ 弹层预览将生成的节点（标题/摘要/挂载位置可改）→ 确认 → `onAdopted(nodeId)` 触发画布定位新节点
- 协同：线程默认库内可见，标注提问人；他人线程只读 + "在此基础上追问"（fork 到自己线程）；订阅 `qa.asked` 事件提示新问题
- 异常态：SSE 中断可重试续答；"资料未覆盖"回答用特殊样式标注，附"上传相关资料"引导

### 第四阶段协作与恢复约定

- 知识库成员可以查看库内全部 QA 线程；只有创建者可以继续写入原线程。他人线程通过 `POST /qa/threads/{thread_id}/fork` 复制已完成消息快照，保存 `forked_from_thread_id` 后继续追问。
- Viewer 可以查看、创建线程和提问，Editor/Owner 额外可以执行 adopt。
- 每次提问由前端生成 UUID `request_id`。数据库对 `(kb_id, request_id, role)` 建立唯一约束，同一请求至多产生一条用户消息和一条 Assistant 消息。
- SSE 重试采用“从已持久化结果恢复”语义：已完成 exchange 通过 `reset` 返回持久化回答；失败 exchange 复用原消息重新生成；partial content 在前端保留到用户重试。
- `pending` 或 `failed` Assistant 消息不进入普通消息查询，避免异常留下永久空白回答。切换线程和页面卸载必须取消正在进行的请求。
- `qa.asked` payload 固定包含 `thread_id`、`question_message_id`、`answer_message_id`、`actor_id`；`qa.adopted` 固定包含 `thread_id`、`message_id`、`adopted_node_id`、`actor_id`。前端按事件 ID 去重并抑制当前用户的重复提示。
- `done.metrics` 记录总耗时、检索、图扩展、压缩、生成、首个 delta、召回 Chunk 数、引用数和剔除引用数。
- 当前数据库 head 为 `0007_qa_legacy_provenance`；旧 `0002_qa_adopt_pipeline` revision 通过兼容分支合并，旧 `chunks.provenance` 数据迁移到拆分字段后删除遗留列。

### 基座职责（Compose/CI）

`docker-compose.yml`（nginx:80 → web + api，pg，redis 服务定义但 profile 默认关闭=占位）；CI：ruff + pytest + 前端 lint/build + OpenAPI→contracts 生成。

## 目录与交付物

```
apps/api/app/modules/qa/
├── router.py            # ask(SSE)/threads/messages/adopt
├── orchestrator.py      # 检索→压缩→生成编排（依赖全部注入 Protocol）
├── prompts.py
└── schemas.py
apps/web/src/features/qa/
├── QaPanel.tsx          # 对外组件（唯一导出）
├── CitationChip.tsx / AdoptDialog.tsx / ThreadList.tsx
└── hooks/useAskStream.ts   # SSE 封装（含重试）
deploy/docker-compose.yml + .github/workflows/ci.yml   # 基座
fixtures/demo-kb/qa/     # SSE 录制回放（与 EXT Owner 共建 fixtures）
```

## 开发排期

| 周 | 内容 |
|---|---|
| W1 (M0) | Compose + CI 基座；stub router；QaPanel 静态壳（fixtures 回放驱动） |
| W2–W3 | SSE 链路 + 流式渲染 + 引用胶囊（假 Retriever） |
| W4–W5 | 接 EXT 真检索；邻域扩展接 MAP；adopt 全流程 |
| W6 (M3 里程碑) | 引用回跳联调 UI/MAP；幻觉校验与"未覆盖"路径 |
| W7–W8 | 接 ContextCompressor 与 ImageGate；成本对比数据供 Demo |
| W9 | 协同 QA 可见/采纳/fork |

## 验收标准

- 提问到首 token < 3s（fixtures 规模）；全程流式无整段闪现
- 回答内每个论断有引用胶囊，点击可联动画布定位 + 回跳源页；无效引用率 < 5%（校验日志）
- 图谱未覆盖的问题稳定回答"未覆盖"，不编造（准备 5 个陷阱问题作回归用例）
- adopt 后画布出现 QA 节点，回链可跳回原线程；重复 adopt 被拦截
- 两账号互看问题并 fork 追问成功；CI 全绿
