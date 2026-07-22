# QA 问题摄取（QA × EXT × MAP）：契约与 EXT 实现

对应「问题摄取与入图」对齐稿。QA 把用户问题 / AI 自主提问交给 EXT，EXT 改写为可检索的
`kind=qa` Chunk 并挂到 ChunkTree section；回答仍由 QaMessage + MAP 节点承载。本文记录已实施的
EXT 侧契约与实现，及仍待 QA/MAP 落地的部分。契约变更走 interface-spec 的 `[contract]` PR。

## 数据形态：只摄取问题

`text` 只含用户问题，不拼接回答——回答已由 `QaMessage(role=assistant)` 保存，adopt 后作为
`node_type=qa` 节点内容呈现。问题与回答通过 provenance 的消息 ID 关联，不通过拼接文本关联。

### 请求 `POST /internal/chunks/ingest`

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

| 字段 | 约束 |
|---|---|
| `idempotency_key` | 必填；同一知识库内唯一 |
| `kb_id` | 必填；EXT 校验所有引用 Chunk 属于该库 |
| `text` | 必填；原始用户问题，不含回答 |
| `kind` | 本场景固定 `qa` |
| `provenance.origin` | 普通 QA 为 `qa`，自主提问为 `ext_auto` |
| `provenance.message_id` | 普通 QA 指用户问题消息 ID |
| `provenance.answer_message_id` | 回链配对用，不作幂等键 |
| `provenance.cited_chunk_ids` | 必须传数组；无证据传 `[]`，不传 `null` |

### 响应

```json
{ "chunk_id": "QA_CHUNK_ID", "created": true, "anchors": [], "attachment": {"section_id": "SECTION_ID", "score": 0.87} }
```

| 场景 | 状态码 |
|---|---|
| 首次创建 | `201` `created=true` |
| 同键同载荷重放 | `200` `created=false`，同一 `chunk_id` |
| 同键异载荷 | `409 IDEMPOTENCY_CONFLICT` |
| 引用 Chunk 不存在/跨库 | `422 INGEST_INVALID_CITATION` |
| 改写/向量化失败 | `422 PIPELINE_INGEST_FAILED` |

## EXT 迷你管线（已实现）

`modules/extraction/qa_ingest.py`，跳过 normalize/ocr/images：

1. **幂等**：按 `(kb_id, idempotency_key)` 查既有；`source_hash`（text+kind+去序 cited 的 SHA256）相同→回既有，不同→409。
2. **校验引用**：`cited_chunk_ids` 全部存在且属于 `kb_id`，否则 422（EXT 以自身存储为准，不反查 QA 消息表）。
3. **继承 anchors**：读被引用 chunk 的 anchors，按 `(doc_id, page_no, bbox, quote)` 去重；无引用→`[]`。EXT 不信任调用方提交的锚点。
4. **改写**：`rewrite` 通道把问题规整为问题卡片；失败降级为原文（改写是增强项）。
5. **向量化**：`embed` 通道；失败→422（向量是问题块存在的意义，硬门槛）。
6. **挂载**：用问题向量在 KB 的 section 摘要向量上取最相似 section，记 `section_id + score`；无树→`null`。

写入 `Chunk`：`kind=qa`、`doc_id=null`、`origin/idempotency_key/source_hash/qa_thread_id/qa_message_id/qa_answer_message_id/section_id`（后者 EXT 私有，不进核心 Chunk 契约）。

鉴权：写数据需 `editor`（与 adopt 同级）；`kb_id` 在 body，端点内联 `assert_member`。

## 检索默认排除 qa（已实现）

`DbRetriever.search(kinds=None)` 用默认集合 `concept/example/exam_question`，排除 `qa`，避免「用过去的问题回答当前问题」；显式传入（含 `["qa"]`）严格按传入过滤。HTTP `GET /kbs/{id}/chunks/search` 新增可重复 `kinds`（也容忍逗号分隔），省略即默认排除 qa。

问题块 `doc_id=null` → 落入检索的「无树文档」候选桶，故显式 `kinds=["qa"]` 能正常检索到（不受两段式定位裁剪）。

## 核心契约变更（已实施）

| 变更 | 影响方 |
|---|---|
| `ChunkKind` 增加 `qa` | 全部 |
| `Chunk.doc_id` 对 `qa` 允许为 null | EXT、MAP、QA、UI |
| `POST /internal/chunks/ingest` | EXT、QA |
| `Retriever.search(kinds=None)` 默认排除 qa | EXT、QA、MAP |
| HTTP chunks search 增加 `kinds`（可重复） | EXT、QA、MAP |

迁移 `0004_qa_chunk`：`chunks.doc_id` 放开为 null + QA 溯源/挂载列 + `(kb_id, idempotency_key)` 唯一约束（幂等迁移，兼容 0001 的 create_all 全新链与存量库增量升级）。

## adopt 顺序（QA 串联，EXT 只负责问题块）

```
UI → QA: adopt(answer_id)
QA: 校验回答/权限/是否已采纳
QA → EXT: POST /internal/chunks/ingest（问题文本 + cited_chunk_ids）
EXT → QA: qa_chunk_id + attachment.section_id
QA → MAP: 建 node_type=qa 节点（chunk_refs=[qa_chunk_id], meta.qa_message_id/qa_thread_id）+ derived_from 边
MAP → QA: adopted_node_id
QA: 回写 adopted_node_id；三方全部成功后 emit qa.adopted
```

EXT 同步返回，目标 1–3 秒；QA 侧超时建议 5 秒，失败不回写 `adopted_node_id`、保留重试入口。

## 仍待各 Owner 落地（非 EXT）

- **QA**：生成阶段保存最终 `evidence_chunk_ids`（从通过校验的 `QaEvidence.chunks` 提取，QA 私有存储）；adopt 时据此构造 ingest 请求；空 anchors 的引用胶囊显示「AI 生成，无原文出处」、隐藏「查看原文」；默认检索不含 qa。
- **MAP**：接受 `qa_chunk_id` 写入 `chunk_refs`；以 `meta.qa_message_id` 或同一 `idempotency_key` 建幂等键/唯一约束，覆盖「EXT 成功、MAP 成功、QA 回写前中断」的重试；确认 section attachment → 父节点/边的映射。
- **UI**：`CitationChip` 补「AI 生成，无原文出处」文案（现已在无 anchor 时隐藏「查看原文」）。

## 本轮延后

- ~~`GET /documents/{id}/tree`（MAP 建图种子）~~ **已实施**：返回 doc→section 骨架，每节含 `chunk_ids` 与挂到该节的 `question_chunk_ids`（问题摄取的 qa 块）。见 `ext-chunk-tree.md`「文档树端点」。
- 「AI 派生证据能否成为最终答案引用」：默认检索排除 qa，标准问答不受影响；将来显式允许 qa 参与检索时再单独定义，不得把它冒充原文证据。

## 最小联调验收

见对齐稿第 10 节。EXT 侧已由 `tests/test_ext_qa_ingest.py` 覆盖：anchors 继承去重、section 挂载、幂等重放/冲突、无引用空 anchors、跨库/不存在引用拒绝、editor 门槛、默认排除 qa/显式命中。
