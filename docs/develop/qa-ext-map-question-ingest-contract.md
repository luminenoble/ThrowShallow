# QA × EXT × MAP：问题摄取与入图契约对齐稿

状态：待 QA、EXT、MAP Owner 评审  
建议 PR 标题：`[contract] define QA question ingest and provenance`  
本文只记录对齐结论与建议契约，不代表公共契约已经实施。

## 1. 结论摘要

| 议题          | 建议结论                                                                |
| ------------- | ----------------------------------------------------------------------- |
| 摄取内容      | 只摄取用户问题，不把问题与回答拼成同一个 Chunk                          |
| Chunk 类型    | `ChunkKind` 新增 `qa`，不复用 `exam_question`                           |
| 引用交接      | QA 直接传 `cited_chunk_ids`；EXT 不读取 QA 消息表                       |
| anchors       | EXT 根据 `cited_chunk_ids` 继承并去重；没有来源时为 `[]`                |
| 空 anchors UI | 显示“AI 生成，无原文出处”，隐藏“查看原文”，仍允许定位图节点             |
| 幂等键        | 普通问答使用用户问题消息 ID；AI 自主提问使用 EXT 生成的稳定键           |
| 调用方式      | adopt 链路采用同步摄取，目标耗时 1–3 秒                                 |
| adopt 顺序    | EXT 摄取问题 → MAP 创建 QA 节点/边 → QA 回写 `adopted_node_id` 并发事件 |
| 检索默认值    | 默认排除 `kind=qa`；只有显式指定时才检索问题类 Chunk                    |
| Tree 端点     | 单次 adopt 不依赖 Tree 端点；仅在 MAP 需要树作为建图种子时增加          |

## 2. 摄取的数据形态

### 2.1 只递交问题

`POST /internal/chunks/ingest` 的 `text` 只包含用户问题。

原因：

- 回答已经由 QA 以 `QaMessage(role=assistant)` 保存，并在 adopt 后作为 `node_type=qa` 节点的 `summary_md`/内容呈现；
- 把问题和回答再次拼进 Chunk 会造成回答重复入库、检索自引用和来源语义混乱；
- 问题 Chunk 的用途是“把曾经问过的问题变成可检索、可挂载的特殊叶子”，不是代替 QA 消息或 MAP 节点。

问题与回答通过 provenance 中的两个消息 ID 建立关联，不通过拼接文本建立关联。

### 2.2 建议请求

```json
{
  "idempotency_key": "qa-message:QUESTION_MESSAGE_ID",
  "kb_id": "KB_ID",
  "text": "什么是进程上下文切换？",
  "kind": "qa",
  "provenance": {
    "origin": "qa",
    "thread_id": "THREAD_ID",
    "message_id": "QUESTION_MESSAGE_ID",
    "answer_message_id": "ASSISTANT_MESSAGE_ID",
    "cited_chunk_ids": ["CHUNK_ID_1", "CHUNK_ID_2"]
  }
}
```

字段约定：

| 字段                           | 约束                                            |
| ------------------------------ | ----------------------------------------------- |
| `idempotency_key`              | 必填；同一知识库内唯一                          |
| `kb_id`                        | 必填；EXT 必须校验所有引用 Chunk 均属于该知识库 |
| `text`                         | 必填；原始用户问题，不包含回答                  |
| `kind`                         | 本场景固定为 `qa`                               |
| `provenance.origin`            | 普通 QA 为 `qa`，自主提问为 `ext_auto`          |
| `provenance.message_id`        | 普通 QA 必填，明确指用户问题消息 ID             |
| `provenance.answer_message_id` | 普通 QA 建议必填，用于回链配对，不作为幂等键    |
| `provenance.cited_chunk_ids`   | 必须传数组；没有证据时传 `[]`，不要传 `null`    |

这里保留字段名 `message_id`，但明确它表示“用户问题消息 ID”。若希望彻底消除歧义，可以在正式契约中改名为 `question_message_id`。

### 2.3 建议响应

```json
{
  "chunk_id": "QA_CHUNK_ID",
  "created": true,
  "anchors": [],
  "attachment": {
    "section_id": "SECTION_ID",
    "score": 0.87
  }
}
```

- 首次创建返回 `201`、`created=true`；
- 相同幂等键和相同有效载荷重试返回 `200`、`created=false`，并返回同一个 `chunk_id`；
- 相同幂等键但有效载荷不同返回 `409 IDEMPOTENCY_CONFLICT`；
- cited Chunk 不存在或跨知识库时返回 `422 INGEST_INVALID_CITATION`；
- 无法完成改写或 embedding 时返回 `422 PIPELINE_INGEST_FAILED`。

## 3. cited_chunk_ids 的责任边界

由 QA 传递 `cited_chunk_ids`，EXT 不通过 `message_id` 反查 QA 数据。

理由：

- 跨模块只走显式契约，EXT 不应依赖 `QaMessage` 表结构；
- QA 编排器在生成回答时已经持有 `QaEvidence.chunks`，它最清楚实际使用了哪些证据；
- 用消息 ID 让 EXT 反查会产生反向依赖，并使独立测试和替换实现变困难。

当前代码中的公开 `Citation` 只有 `node_id + anchors`，不能可靠反推出 Chunk ID。因此建议 QA 在生成回答时：

1. 从最终通过引用校验的 `QaEvidence.chunks` 中提取 Chunk ID；
2. 去重并保留稳定顺序；
3. 在 QA 私有存储中随助手消息保存 `evidence_chunk_ids`；
4. adopt 时从 QA 私有存储构造 ingest 请求。

`evidence_chunk_ids` 不必加入公共 `QaMessage` 契约，也不需要返回前端。若团队希望前端也能审计精确证据，再另行评审是否给 `Citation` 增加可选 `chunk_ids`。

## 4. anchors 与前端展示

### 4.1 溯源规则

- QA 不直接提交 anchors；
- EXT 按 `cited_chunk_ids` 读取来源 Chunk 的 anchors，去重后写入问题 Chunk；
- 多文档证据允许产生多个不同 `doc_id` 的 anchors；
- `cited_chunk_ids=[]` 时，问题 Chunk 的 `anchors=[]`；
- 自主提问没有原文证据时同样使用 `anchors=[]`，不得制造虚假页码或整页锚点。

EXT 必须以自身存储中的 Chunk 为准重新计算 anchors，不能信任调用方提交的任意锚点。

### 4.2 QA/UI 对空 anchors 的处理

统一呈现规则：

- 显示中性标记：`AI 生成，无原文出处`；
- 不显示或禁用“查看原文”；
- 若存在对应 MAP 节点，引用胶囊仍可点击并定位节点；
- 不把空 anchors 当成接口错误，也不调用 `SourceViewer`。

当前 `CitationChip` 已会在无 anchor 时隐藏“查看原文”按钮，但还缺少“AI 生成，无原文出处”的显式文案，需在该契约落地时补齐。

此外，当前 QA 引用校验会排除无 anchors 的证据。由于默认检索排除 `kind=qa`，标准问答链路不受影响；将来显式允许问题类 Chunk 参与检索时，需要单独定义“AI 派生证据”能否成为最终答案引用，不能把它冒充原文证据。

## 5. 调用时机、同步方式与幂等

### 5.1 调用时机

问题摄取属于“沉淀到图谱”流程，在用户确认 adopt 后调用，而不是每次普通提问后自动摄取。

建议顺序：

```mermaid
sequenceDiagram
    participant UI
    participant QA
    participant EXT
    participant MAP

    UI->>QA: POST /qa/messages/{answer_id}/adopt
    QA->>QA: 校验回答、权限、是否已采纳
    QA->>EXT: POST /internal/chunks/ingest（问题文本）
    EXT-->>QA: qa_chunk_id + section attachment
    QA->>MAP: 创建 node_type=qa 节点，chunk_refs=[qa_chunk_id]
    QA->>MAP: 创建 derived_from/contains 关系
    MAP-->>QA: adopted_node_id
    QA->>QA: 回写 adopted_node_id
    QA-->>UI: adopted_node_id
    QA->>QA: emit qa.adopted
```

MAP 节点建议承载：

- `title`：问题的短标题；
- `summary_md`：助手回答的精简版；
- `chunk_refs`：至少包含 EXT 返回的问题 `qa_chunk_id`；
- `meta.qa_thread_id`：原线程；
- `meta.qa_message_id`：被采纳的助手消息 ID；
- `node_type=qa`。

### 5.2 同步调用

QA 可以接受 1–3 秒的同步摄取：adopt 本来就是显式确认操作，前端显示“正在沉淀”即可。短链路使用 `task_id` 会额外引入轮询、状态合并和失败恢复复杂度，当前阶段不划算。

约束：

- QA 调 EXT 应设置明确超时，建议 5 秒；
- 失败时不回写 `adopted_node_id`，前端保留重试入口；
- `qa.adopted` 仅在 EXT、MAP 和 QA 回写全部成功后发送；
- 已生成的普通问答消息不因 adopt 失败而丢失。

### 5.3 幂等规则

普通 QA：

```text
idempotency_key = "qa-message:" + question_message_id
```

AI 自主提问：

```text
idempotency_key = "ext-auto:" + section_id + ":" + generation_run_id + ":" + question_hash
```

其中 `question_hash` 使用规范化问题文本计算，`generation_run_id` 标识一次明确的巡检/生成批次。调用方必须保存并复用同一个键，重试时不能重新随机生成。

仅 EXT 摄取幂等还不足以彻底避免重复 MAP 节点。MAP 侧也应以 `meta.qa_message_id` 或同一 `idempotency_key` 建立唯一约束/幂等创建能力，以覆盖“EXT 成功、MAP 成功，但 QA 回写前中断”的情况。

## 6. 与 MAP 的分工边界

### 6.1 在线 adopt

EXT 负责：

- 问题改写与 embedding；
- 生成 `kind=qa` 的 Chunk；
- 继承 anchors；
- 定位并记录其所属 ChunkTree section。

MAP 负责：

- `node_type=qa` 的视觉和交互；
- 创建/更新 MapNode 与 MapEdge；
- 决定问题在画布中的呈现位置；
- 提供图节点定位与来源聚合。

QA 负责串联 adopt。单次 adopt 已从 EXT 响应直接拿到 `qa_chunk_id` 和挂载 section，因此 MAP 不需要为了本次操作再调用 Tree 查询端点。

### 6.2 Tree 作为建图种子

建议 MAP 可以把 ChunkTree 作为首次建图或手动 rebuild 的骨架输入，但采用“一次性快照”，之后图谱编辑与 EXT Tree 不做双向实时同步。

只有 MAP 明确需要该能力时，才把下面端点加入本轮公共契约：

```http
GET /documents/{doc_id}/tree
```

建议最小返回结构：

```json
{
  "document_id": "DOC_ID",
  "tree_version": 3,
  "roots": [
    {
      "id": "SECTION_ID",
      "title": "进程管理",
      "chunk_ids": ["CHUNK_ID"],
      "question_chunk_ids": ["QA_CHUNK_ID"],
      "children": []
    }
  ]
}
```

待 MAP Owner 确认两件事：

1. 是否真的使用 ChunkTree 作为初始建图骨架；
2. 是否需要在重建时读取 section 下的 `question_chunk_ids`。

若答案都是否，本端点本轮延后，不影响 QA adopt。

## 7. 检索默认规则

`ChunkKind` 新增：

```text
concept | example | exam_question | qa
```

不复用 `exam_question`，因为考试题是原始资料内容，QA 问题是用户/AI 派生内容，二者的来源可信度、生命周期和展示方式不同。

默认检索必须排除 `qa`，避免“用过去的问题回答当前问题”的自引用。统一语义如下：

- `Retriever.search(..., kinds=None)`：使用默认集合 `concept, example, exam_question`；
- `kinds=[...]`：严格按调用方传入的类型过滤；
- 只有显式传入 `kinds=["qa"]` 或包含 `qa` 时，才搜索问题类 Chunk。

Python `Retriever.search` 已有 `kinds` 参数，但当前 HTTP `GET /kbs/{id}/chunks/search` 尚未暴露该过滤参数；正式契约需要增加可重复查询参数或逗号分隔参数，例如：

```http
GET /kbs/{kb_id}/chunks/search?q=...&k=5&kinds=concept&kinds=example
```

## 8. 必须补充的核心契约变更

除已提出的 `ChunkKind=qa` 外，还必须处理 `Chunk.doc_id`：当前核心 Schema 与数据库模型都要求 `doc_id` 非空，但 QA 问题可能没有唯一所属文档，甚至可能引用多个文档。

建议：

```text
Chunk.doc_id: uuid | null
```

约束：

- `concept/example/exam_question` 仍要求 `doc_id` 非空；
- `qa` 允许 `doc_id=null`；
- 来源文档通过 `anchors[].doc_id` 表达；
- 不创建“虚拟 QA 文档”来绕过外键，因为这会污染文档列表和权限语义。

最终 `[contract]` PR 建议包含：

| 变更                                         | 必需性              | 影响方           |
| -------------------------------------------- | ------------------- | ---------------- |
| `ChunkKind` 增加 `qa`                        | 必需                | 全部             |
| `Chunk.doc_id` 对 `qa` 允许为 null           | 必需                | EXT、MAP、QA、UI |
| `POST /internal/chunks/ingest`               | 必需                | EXT、QA          |
| `Retriever.search(kinds=None)` 默认排除 `qa` | 必需                | EXT、QA、MAP     |
| HTTP chunks search 增加 `kinds`              | 建议本轮加入        | EXT、QA、MAP     |
| MAP 幂等创建 QA 节点                         | 必需                | MAP、QA          |
| `GET /documents/{id}/tree`                   | 待 MAP 确认，可延后 | EXT、MAP、UI     |

## 9. Owner 评审清单

### QA Owner

- [ ] 确认只摄取问题，回答继续由 QaMessage + MapNode 承载；
- [ ] 在生成阶段保存最终 `evidence_chunk_ids`；
- [ ] adopt 同步调用 EXT，并传用户问题消息 ID 作为幂等来源；
- [ ] 空 anchors 时显示“AI 生成，无原文出处”；
- [ ] 默认检索不包含 `qa`。

### EXT Owner

- [ ] 确认 ingest 请求/响应字段和错误码；
- [ ] 按 cited Chunk 继承、校验和去重 anchors；
- [ ] 实现幂等冲突规则；
- [ ] 支持 `qa` Chunk 无 `doc_id`；
- [ ] 确认同步请求的 5 秒超时目标；
- [ ] 决定 Tree 端点是否随本 PR 提供 stub。

### MAP Owner

- [ ] 接受 `qa_chunk_id` 写入 MapNode `chunk_refs`；
- [ ] 为 QA 节点创建提供幂等键或唯一约束；
- [ ] 确认 section attachment 到 MapEdge/父节点的映射方式；
- [ ] 确认是否消费 ChunkTree 作为一次性建图种子；
- [ ] 确认是否需要 `GET /documents/{id}/tree`。

## 10. 最小联调验收

1. 同一用户问题连续 adopt 两次，只产生一个 QA Chunk 和一个 MAP QA 节点；
2. 有引用的问题 Chunk 继承并去重 anchors，点击可回跳原页；
3. 无引用/自主生成的问题 Chunk 的 anchors 为 `[]`，UI 显示“AI 生成，无原文出处”且不打开 SourceViewer；
4. 默认 QA 检索结果不包含 `kind=qa`；显式指定 `qa` 后可以检索到；
5. EXT 成功但 MAP 临时失败后重试，不重复创建 Chunk；
6. cited Chunk 跨知识库或不存在时，EXT 拒绝摄取；
7. Tree 端点若本轮实现，MAP 能用固定版本快照完成一次初始建图。
