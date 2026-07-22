# QA 问题摄取 EXT 侧工作总结

阶段：方案二「问题摄取与入图」的 EXT 实现（对应 `docs/develop/qa-ingest.md`）。分支 `feat/ext-chunk-tree` 延续。
目标：按 QA×EXT×MAP 对齐稿落地 EXT 侧——`/internal/chunks/ingest` 迷你管线、`kind=qa`、`doc_id` 放开、
检索默认排除 qa。回答仍由 QA/MAP 承载，EXT 只把问题变成可检索、可挂树的特殊叶子。

## 产物清单

| 部分 | 位置 | 内容 |
|---|---|---|
| 核心契约 | `core/schemas.py` | `ChunkKind` 加 `qa`；`Chunk.doc_id` 放开为 `str | null` |
| 数据模型 | `models/document.py` + alembic `0004_qa_chunk` | `chunks.doc_id` 可空 + QA 溯源/挂载列（origin/idempotency_key/source_hash/qa_thread_id/qa_message_id/qa_answer_message_id/section_id）+ `(kb_id, idempotency_key)` 唯一约束 |
| 迷你管线 | `modules/extraction/qa_ingest.py` | 幂等 → 校验引用 → 继承去重 anchors → 改写 → embed → 定位挂载 section |
| 端点 | `modules/extraction/router.py` | `POST /internal/chunks/ingest`（editor 门槛、201/200/409/422）；HTTP search 加可重复 `kinds`；删除文档级联补树节点 + 摘除 QA 挂载 |
| 检索 | `service.py` | `search(kinds=None)` 默认集合排除 qa；显式含 qa 才检索问题块 |
| 出入参 | `modules/extraction/schemas.py` | `ChunkIngestIn/Out`、`IngestProvenance`、`IngestAttachment` |
| 测试 | `tests/test_ext_qa_ingest.py` | 7 项：anchors 继承去重 + section 挂载、幂等重放/冲突、空 anchors、跨库/不存在引用拒绝、editor 门槛、默认排除 qa/显式命中 |
| 文档 | `docs/develop/qa-ingest.md` + interface-spec 契约更新 | 契约、EXT 实现、adopt 顺序、QA/MAP/UI 待办、tree 端点延后 |

## 关键决策

- **只摄取问题**：回答由 QaMessage + MAP 节点承载，问题与回答经 provenance 消息 ID 关联，不拼接文本。
- **引用责任在 QA**：EXT 收 `cited_chunk_ids`，不反查 QA 消息表（跨模块只走契约）；anchors 由 EXT 以自身存储为准继承去重，不信任提交的锚点。
- **doc_id 放开只对 qa**：问题不唯一属某文档，来源经 `anchors[].doc_id` 表达；不造「虚拟 QA 文档」污染文档列表/权限。
- **幂等 = (kb_id, idempotency_key) + source_hash**：同键同载荷回既有（200），异载荷 409；三次调用只产一个 QA chunk。
- **检索默认排除 qa**：避免用过去的问题回答当前问题；qa 块 doc_id=null 落入无树候选桶，显式 `kinds=["qa"]` 仍可命中。
- **迁移幂等**：0001 的 create_all 以最新 metadata 建表，全新链上列已在 → 0004 用 inspector 探测后再增量，兼容全新链与存量库（已在 scratch sqlite 双路径验证）。
- **tree 端点延后**：单次 adopt 不依赖它（响应已返回 section 挂载）；EXT 已记 `section_id`，待 MAP 确认再加。

## 验证结果

`uv run pytest apps/api` 54 passed（新增 7）；ruff 干净；`contracts:gen` 生成新端点与 `ChunkKind` 枚举、web tsc 通过；alembic 0001→0004 全新链（0004 为幂等 no-op）与「0003 存量库→0004」增量升级均验证通过。

## 后续入口（非 EXT）

- QA：保存 `evidence_chunk_ids` + adopt 串联 + 空 anchors 文案 + 默认检索不含 qa
- MAP：`qa_chunk_id` 入 `chunk_refs` + 以 `meta.qa_message_id`/idempotency_key 幂等建 QA 节点
- EXT 可选：`GET /documents/{id}/tree`（MAP 建图种子）、Retriever 粒度参数
