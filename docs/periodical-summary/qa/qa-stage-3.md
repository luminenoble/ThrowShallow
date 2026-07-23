# QA 问题摄取与沉淀阶段总结

阶段：QA 第三阶段（问题摄取与真实入图）。
分支：`feat/qa-panel`。
基线：`f803ad5`。
目标：修复问答显示顺序，落地 evidence 记录、EXT 问题 Chunk 摄取、MAP QA 节点写入和前端完整沉淀交互。

## 交付内容

| 交付          | 说明                                                          |
| ------------- | ------------------------------------------------------------- |
| 稳定消息顺序  | `sequence_no` 保证用户问题位于对应 AI 回答上方                |
| 即时问题显示  | 请求发出后立即显示本地问题，持久化刷新后自动去重              |
| Evidence 记录 | Assistant 私有存储保存最终 `evidence_chunk_ids`               |
| EXT 摄取      | 幂等创建 `kind=qa`、`doc_id=null` 的问题 Chunk 并继承 anchors |
| MAP 写入      | 事务性创建 QA 节点与 `derived_from` 边，支持幂等重试          |
| Adopt 闭环    | EXT → MAP → QA 回写 → `qa.adopted` 事件                       |
| AdoptDialog   | 支持编辑标题、摘要和挂载位置                                  |
| AI 来源提示   | 空 anchors 显示“AI 生成，无原文出处”                          |
| 数据库迁移    | 新增 0002 迁移并兼容新库与旧库回填                            |

## 关键决策

- 问题和回答继续分离：EXT 只摄取用户问题，回答由 QaMessage 与 QA MapNode 承载。
- 普通问答幂等键固定为 `qa-message:{question_message_id}`，EXT 与 MAP 共用同一稳定键。
- `evidence_chunk_ids` 保留在 QA 私有存储，不扩张公共 QaMessage 返回结构。
- 默认检索排除 `qa`，避免历史问题参与普通回答形成自引用。
- MAP 节点与边在同一事务中写入；QA 仅在上下游成功后回写 adopted 状态。
- 公共 `interface-spec.md` 和生成 contracts 留待独立 `[contract]` PR 完成 Owner 评审。

## 验证结果

| 检查        | 结果                       |
| ----------- | -------------------------- |
| 后端 pytest | `38 passed`                |
| Ruff        | 通过                       |
| ESLint      | 通过，零警告               |
| TypeScript  | 通过                       |
| Vitest      | `9 files, 31 tests passed` |
| Vite build  | 通过                       |
| Alembic     | 新库与旧库迁移烟测通过     |

## 后续入口

- 通过独立 `[contract]` PR 更新 `interface-spec.md` 并重新生成 contracts。
- 将 QA 默认 FixtureRetriever、FixtureGraphReader 和 FixtureContextCompressor 替换为 EXT/MAP 正式实现。
- 实现按 message ID 续答、协同线程 fork 和前端事件提示。
