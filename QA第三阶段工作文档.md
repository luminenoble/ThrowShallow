# QA 第三阶段工作文档

项目：ReviewAgent
模块：QA（Question Answering，AI 问答）
分支：`feat/qa-panel`
基线提交：`f803ad5`
完成日期：2026-07-21
阶段状态：已完成，未提交、未推送

## 阶段目标

本阶段完成 QA、EXT 与 MAP 的问题摄取和回答沉淀闭环，同时修复消息展示顺序，使一次问答从即时前端反馈到数据库持久化、问题 Chunk 摄取、QA 节点入图和协同事件通知均具备稳定、可重试、可溯源的行为。

交付范围包括：

- 用户问题始终显示在对应 AI 回答上方，并在发出请求后立即出现；
- 后端以线程内显式序号稳定查询消息；
- Assistant 消息保存最终实际使用的 `evidence_chunk_ids`；
- EXT 支持幂等摄取 `kind=qa`、`doc_id=null` 的问题 Chunk；
- 问题 Chunk 根据 cited Chunk 继承并去重 SourceAnchor；
- 默认检索排除 `kind=qa`，仅显式指定时包含；
- adopt 同步串联 EXT 摄取、MAP 节点与边写入、QA 回写和 `qa.adopted` 事件；
- 重复 adopt 不重复创建 Chunk、节点、边或事件；
- EXT 或 MAP 失败时保留已有问题与回答，允许安全重试；
- AdoptDialog 支持编辑标题、摘要和挂载位置；
- 空 anchors 显示“AI 生成，无原文出处”；
- 沉淀成功后刷新图谱并定位新节点。

## 实现流程

```mermaid
sequenceDiagram
    participant UI as QaPanel
    participant QA
    participant EXT
    participant MAP
    participant EVT as EventBus

    UI->>QA: 提交问题
    UI->>UI: 立即显示用户问题
    QA->>QA: 按 sequence_no 写入问题与回答占位
    QA-->>UI: meta → delta → citations → done
    QA->>QA: 保存回答、引用与 evidence_chunk_ids
    UI->>QA: adopt(title, summary, parent)
    QA->>EXT: ingest_question(question, cited_chunk_ids)
    EXT-->>QA: qa_chunk_id（幂等）
    QA->>MAP: create_qa_node（幂等）
    MAP->>MAP: 创建 QA 节点与 derived_from 边
    MAP-->>QA: adopted_node_id
    QA->>QA: 条件回写 adopted_node_id
    QA->>EVT: emit qa.adopted
    QA-->>UI: adopted_node_id
    UI->>UI: 刷新图谱并定位节点
```

## 消息顺序

`QaMessage` 新增线程内唯一的 `sequence_no`。创建一轮问答时，用户消息和 Assistant 占位消息在同一事务中分别取得连续序号，查询只按 `sequence_no` 升序返回，不再依赖数据库时间戳精度或随机 UUID。

迁移会为旧消息按线程、创建时间、角色和 ID 回填序号；同一时间戳下用户消息优先于 Assistant 消息。`(thread_id, sequence_no)` 唯一约束防止顺序重复。

前端提交前先记录本地 pending question，并把它渲染在流式 Assistant 消息上方。持久化消息刷新且数量增加后，本地问题自动隐藏，避免重复显示。

## 证据记录

`QaAnswer` 和 `QaMessage` 私有存储新增 `evidence_chunk_ids`：

- 只收集最终通过引用白名单校验的节点所对应 Chunk；
- 去重并保留稳定顺序；
- 不扩张公共 `QaMessage` 返回结构；
- adopt 直接读取该字段构造 EXT 摄取命令，EXT 不反查 QA 表。

## EXT 问题摄取

新增 `POST /api/v1/internal/chunks/ingest` 和 `QuestionIngestor` Protocol。请求只摄取用户问题，不拼接回答。

主要规则：

- `ChunkKind` 增加 `qa`；只有 QA Chunk 允许 `doc_id=null`；
- 幂等键使用 `qa-message:{question_message_id}`，并在知识库内唯一；
- 相同键与相同载荷返回原 Chunk，`created=false`；
- 相同键但载荷不同返回 `409 IDEMPOTENCY_CONFLICT`；
- cited Chunk 不存在或跨知识库返回 `422 INGEST_INVALID_CITATION`；
- anchors 由 EXT 从 cited Chunk 重新读取、去重并保存；
- `cited_chunk_ids=[]` 时保存空 anchors，不伪造来源；
- `kinds=None` 默认只检索 `concept`、`example`、`exam_question`；显式 `kinds=qa` 才检索问题 Chunk。

## MAP 与 adopt 闭环

新增 `MapWriter` Protocol 和数据库实现。MAP 在同一数据库事务中：

- 幂等创建 `node_type=qa` 的 MapNode；
- 写入问题 Chunk ID 到 `chunk_refs`；
- 写入 `meta.qa_thread_id`、`meta.qa_message_id` 和创建人；
- 创建 `src=qa_node`、`dst=parent_node`、`relation=derived_from` 的 MapEdge；
- 未显式选择父节点时优先使用首个引用节点，再回退到章节节点；没有可挂载节点时拒绝写入。

QA 仅在 EXT 和 MAP 均成功后条件回写 `adopted_node_id`。重复请求会复用既有 Chunk 和节点；只有首次成功回写会发送 `qa.adopted`。MAP 查询端点会合并既有 fixture 图和数据库持久化节点，使前端刷新后能够获取新节点。

## 失败与重试

- EXT 失败：不调用 MAP，不修改原问题、回答和 `adopted_node_id`；
- MAP 失败：问题 Chunk 可以已创建，但回答保持未沉淀；重试复用同一个 Chunk；
- QA 回写前中断：MAP 通过幂等键返回同一个节点，重试不会产生重复节点；
- 重复 adopt：直接返回既有 `adopted_node_id`，不重复发送事件。

## 前端交互

AdoptDialog 从图谱加载可选挂载节点，并支持：

- 编辑最长 200 字符的节点标题；
- 编辑沉淀摘要；
- 搜索并选择挂载位置；
- 查看固定的 `derived_from` 关系说明；
- 保留后端错误并直接重试。

引用没有 SourceAnchor 时，CitationChip 隐藏“查看原文”并显示“AI 生成，无原文出处”。沉淀成功后 QaPanel 同时刷新消息、整图和新节点查询缓存，再调用 `onAdopted(nodeId)` 定位画布。

MSW 同步实现消息序号、真实新节点/边创建和幂等 adopt，前端可继续脱离后端演示完整流程。

## 数据库迁移

新增迁移 `0005_qa_adopt_pipeline`（合并后承接 `0004_qa_chunk`）：

- `qa_messages.sequence_no` 与线程内唯一约束；
- `qa_messages.evidence_chunk_ids`；
- `chunks.doc_id` 改为可空；
- `chunks.idempotency_key`、问题来源/消息关联字段与知识库内唯一约束；
- `map_nodes.idempotency_key` 与知识库内唯一约束。

由于初始迁移 `0001_initial` 使用运行时 `Base.metadata.create_all`，0002 会先检查列和约束是否存在：新库避免重复添加，旧库执行增量升级和消息序号回填。已使用 SQLite 分别验证新库 upgrade/downgrade，以及含同时间戳旧消息的 0001 → 0002 升级；旧消息结果稳定为 `user(1) → assistant(2)`。

`apps/api/alembic.ini` 的中文注释改为 ASCII，修复 Windows 中文 locale 下 Alembic 读取配置失败的问题。

## 文件清单

### 新增文件

- `apps/api/alembic/versions/0005_qa_adopt_pipeline.py`
- `apps/api/tests/test_question_ingest.py`
- `apps/api/tests/test_qa_adopt.py`
- `apps/web/src/features/qa/messageOrder.ts`
- `apps/web/src/features/qa/messageOrder.test.ts`
- `docs/periodical-summary/qa/qa-stage-3.md`
- `QA第三阶段工作文档.md`

### 主要修改文件

- `apps/api/app/core/protocols.py`
- `apps/api/app/core/schemas.py`
- `apps/api/app/models/document.py`
- `apps/api/app/models/mindmap.py`
- `apps/api/app/models/qa.py`
- `apps/api/app/modules/extraction/router.py`
- `apps/api/app/modules/extraction/service.py`
- `apps/api/app/modules/mindmap/router.py`
- `apps/api/app/modules/mindmap/service.py`
- `apps/api/app/modules/qa/orchestrator.py`
- `apps/api/app/modules/qa/router.py`
- `apps/api/app/modules/qa/schemas.py`
- `apps/api/app/modules/qa/service.py`
- `apps/api/app/demo_data.py`
- `apps/api/app/main.py`
- `apps/web/src/features/qa/AdoptDialog.tsx`
- `apps/web/src/features/qa/CitationChip.tsx`
- `apps/web/src/features/qa/QaPanel.tsx`
- `apps/web/src/features/qa/QaPanel.css`
- `apps/web/src/shared/mocks/handlers.ts`

## 自动化验证

最终验证命令：

```powershell
.\.venv\Scripts\python.exe -m pytest -q apps\api
.\.venv\Scripts\ruff.exe check .
corepack pnpm --filter @reviewagent/web lint
corepack pnpm --filter @reviewagent/web typecheck
corepack pnpm --filter @reviewagent/web test
corepack pnpm --filter @reviewagent/web build
```

验证结果：

| 检查        | 结果                                      |
| ----------- | ----------------------------------------- |
| 后端 pytest | 通过，`38 passed`                         |
| Ruff        | 通过，`All checks passed!`                |
| ESLint      | 通过，零警告                              |
| TypeScript  | 通过，`tsc --noEmit`                      |
| Vitest      | 通过，`9 files, 31 tests passed`          |
| Vite build  | 通过；现有大包体积提示不影响构建          |
| Alembic     | 新库 upgrade/downgrade 与旧库回填烟测通过 |

## 契约说明

实现遵循 `docs/develop/qa-ext-map-question-ingest-contract.md` 的对齐结论。`docs/develop/interface-spec.md` 仍是公共契约唯一来源；根据项目流程，本次没有直接把待评审草案改写为已确认公共契约，也没有手工修改 `packages/contracts/`。后续仍需由 QA、EXT、MAP Owner 通过标题带 `[contract]` 的独立 PR 完成公共规范评审与 contracts 生成。

## 已知边界

- 默认 Graph-RAG 检索、图扩展和上下文压缩仍使用 fixture 降级实现；本阶段只落地问题摄取与 adopt 写链路。
- SSE 后端仍在完整回答生成后分段输出，不是云模型 token 级直出。
- 问答重试仍会重新发起一次 ask，按 message ID 续答接口尚未实现。
- 协同线程 fork 和 `qa.asked` 前端事件提示属于后续协同阶段。

## Git 状态

本阶段未执行 `git commit` 或 `git push`。未跟踪的 `AGENTS.md` 为用户已有文件，未修改、未纳入阶段产物。
