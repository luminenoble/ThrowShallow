# QA 第四阶段工作文档

## 阶段目标

QA 第四阶段在第三阶段问答沉淀闭环的基础上，完成多人协作、协同事件、SSE 幂等与异常恢复、安全回答展示、专项质量评测、性能可观测性和最终验收。

本阶段坚持以下边界：

- 他人创建的线程只读，继续讨论必须 fork 为当前用户的新线程。
- Viewer 可以查看和提问，只有 Editor 或 Owner 可以沉淀回答。
- 重试同一个提问请求时复用既有 exchange，不重复创建问题、回答或事件。
- 回答引用只允许落到当前知识库的合法候选节点，禁止伪造来源。
- 不直接依赖其他模块私有表；跨模块动作继续通过契约端点和公共协议完成。

## 第三阶段复核

开始第四阶段前重新执行了第三阶段定向测试，确认以下能力仍然成立：

- 用户问题稳定显示在对应回答之前，前端提交后立即插入问题。
- 回答实际采用的 `evidence_chunk_ids` 已保存。
- EXT 问题 Chunk 摄取支持 `kind=qa`、空 `doc_id`、anchor 继承和基于问题消息 ID 的幂等。
- 默认检索排除 `kind=qa`。
- adopt 可创建 MAP `node_type=qa` 节点和 `derived_from` 关系。
- `adopted_node_id` 可以回写，重复 adopt 不重复创建 Chunk 或节点。
- `qa.adopted` 事件可以发送，EXT 或 MAP 失败不丢失原问答。

第三阶段后端定向测试为 8 项通过，前端消息顺序测试为 2 项通过。第四阶段没有把第三阶段缺陷伪装成新需求。

## 协同流程

知识库成员可以查看同一知识库内的线程。线程列表同时显示创建人名称，进入他人线程后界面切换为只读状态，输入区和沉淀操作不可用。

在他人线程点击“在此基础上追问”时，前端调用 fork 接口。后端完成以下动作：

- 验证当前用户具有知识库访问权限。
- 创建属于当前用户的新线程。
- 保存源线程 ID。
- 复制源线程中已经完成的消息快照。
- 不修改源线程、源消息或其创建者。
- 返回新线程并让前端立即切换到新线程继续提问。

fork 后的消息快照保存 `snapshot_of_message_id`，用于识别快照来源；新提问仍创建独立消息，不与源线程共享可变状态。

## fork 数据结构

`qa_threads` 新增：

| 字段 | 含义 |
|------|------|
| `forked_from_thread_id` | 原线程 UUID，可为空，自引用外键 |

`qa_messages` 新增：

| 字段 | 含义 |
|------|------|
| `request_id` | 一次提问 exchange 的客户端幂等键 |
| `generation_status` | Assistant 生成状态：`pending`、`completed` 或 `failed` |
| `snapshot_of_message_id` | fork 快照对应的源消息 UUID |
| `asked_event_emitted` | `qa.asked` 是否已经发送 |

数据库对 `(kb_id, request_id, role)` 建立唯一约束，确保同一知识库内同一次请求至多产生一条用户消息和一条 Assistant 消息。

新增接口：

```http
POST /api/v1/qa/threads/{thread_id}/fork
```

响应包含 `id`、`kb_id`、`title`、`created_by`、`created_by_name` 和 `forked_from_thread_id`。

## SSE 幂等与恢复语义

本阶段选择“从已持久化结果恢复”的重试语义。

前端首次提问时生成 UUID `request_id`，发生断线后保留已经接收的内容，点击重试时复用同一 `request_id`。后端按以下状态处理：

- exchange 已完成：复用原问题和回答，通过 `reset` 事件返回持久化完整回答。
- exchange 失败：复用原消息槽位重新生成，不创建新消息。
- exchange 仍在处理：复用原 exchange，避免重复消息。
- `request_id` 与不同问题内容冲突：拒绝请求，防止错误复用。

SSE `meta` 事件包含问题消息 ID、回答消息 ID、`request_id` 和 `recovered`。流在 `done` 前异常结束时，前端把状态标为可重试并保留 partial content；切换线程、重新提问或组件卸载会取消旧请求。

后端只向消息查询返回已完成的 Assistant 消息。取消和生成异常会把占位消息标为失败，不会留下永久空白回答。

## 事件结构

`qa.asked` 事件 payload：

```json
{
  "thread_id": "THREAD_ID",
  "question_message_id": "QUESTION_MESSAGE_ID",
  "answer_message_id": "ANSWER_MESSAGE_ID",
  "actor_id": "USER_ID"
}
```

`qa.adopted` 事件 payload：

```json
{
  "thread_id": "THREAD_ID",
  "message_id": "ANSWER_MESSAGE_ID",
  "adopted_node_id": "MAP_NODE_ID",
  "actor_id": "USER_ID"
}
```

前端订阅知识库事件，并使用事件 ID 去重：

- 收到他人的 `qa.asked` 时刷新线程列表并提示出现新问题。
- 收到 `qa.adopted` 时刷新消息和导图，并定位新节点。
- 当前用户自己触发的事件只刷新必要缓存，不重复弹出通知。
- 同一事件重复送达时只处理一次。

后端通过 `asked_event_emitted` 原子声明保证同一 exchange 重试时只发送一次 `qa.asked`。

## 回答展示与交互

回答使用 `react-markdown` 和 `remark-gfm` 渲染 GFM Markdown，并设置 `skipHtml`，不启用原始 HTML 解析。`[node:UUID]` 在渲染前转换为受控引用组件，仍可打开合法 SourceAnchor。

展示状态包括：

- 有合法来源：显示可定位的引用胶囊。
- anchors 为空：显示“AI 生成，无原文出处”，不打开 SourceViewer。
- 资料未覆盖：显示明确的特殊状态，并提供“上传相关资料”入口。
- 他人线程：显示只读说明和 fork 操作。
- SSE 断线：保留已接收回答并显示重试入口。
- 无权限、失败、加载和空列表：分别显示对应反馈。

关键按钮和输入增加了 aria 标签，并补充窄屏布局。节点详情查询设置缓存时效，减少重复请求。

## 回答质量评测

新增 `fixtures/demo-kb/qa-eval.json`，包含：

- 5 个资料可回答问题。
- 5 个“资料中未覆盖”陷阱问题。
- 3 个多引用问题。
- 2 个无 anchors 的 AI 派生问题。
- 2 个恶意或不存在节点 UUID 的回答。
- 2 个跨知识库引用测试。

自动化验证结果：

| 指标 | 结果 |
|------|------|
| 可回答问题返回相关回答 | 5/5 通过 |
| 陷阱问题识别为未覆盖 | 5/5，100% |
| 非候选或不存在节点引用被删除 | 通过 |
| 跨知识库引用被拒绝 | 通过 |
| 最终引用可定位到合法节点 | 通过 |
| 有原文引用包含 SourceAnchor | 通过 |
| AI 派生内容不伪造 SourceAnchor | 通过 |
| 默认检索排除 `kind=qa` | 通过 |
| 无效引用率 | 0%，低于 5% 目标 |

评测使用 Fixture 和 Mock AI，避免调用云模型。结果验证的是检索、引用清洗、未覆盖判定及展示契约，不等同于生产模型的语义质量基准。

## 性能与可观测性

QA 完成事件和服务日志记录以下指标：

- 请求总耗时。
- 检索、图扩展、上下文压缩和生成耗时。
- 召回 Chunk 数。
- 最终引用数。
- 被剔除引用数。
- 首个 SSE delta 耗时。

Fixture 自动测试断言首个 SSE delta 小于 3000 毫秒，当前测试通过。指标以毫秒计，随 `done.metrics` 返回并写入结构化日志，便于后续接入监控。

前端为节点详情设置 `staleTime` 和 `gcTime`，事件只失效线程、消息和导图的相关查询。生产构建仍提示两个较大的 chunk：主包约 1693.62 kB，ELK 包约 1437.93 kB。建议后续按路由动态加载 QA、导图和文档查看器，并把 ELK 布局器改为独立异步 chunk；本阶段没有为消除警告重构整个应用。

## 数据库迁移

新增迁移 `0006_qa_collaboration_recovery`，负责 fork、request 幂等、生成状态、消息快照和事件声明字段及索引。该迁移同时合并正式迁移链和第三阶段旧修订 `0002_qa_adopt_pipeline`，保证旧镜像创建的数据库可以继续升级。

新增 `0007_qa_legacy_provenance`，把旧 `chunks.provenance` JSON 搬迁到 `origin`、`qa_thread_id`、`qa_message_id`、`qa_answer_message_id` 和 `source_hash`，然后删除阻止新 QA Chunk 插入的遗留非空列。

迁移测试覆盖空 SQLite 数据库升级、旧 `0002_qa_adopt_pipeline` 数据库升级、遗留 provenance 数据搬迁以及 revision 长度约束。最终 head 为 `0007_qa_legacy_provenance`。PostgreSQL 迁移由 Docker Compose 启动命令执行 `alembic upgrade head` 验证。

## 文件清单

### 新增文件

- `apps/api/alembic/versions/0006_qa_collaboration_recovery.py`
- `apps/api/alembic/versions/0002_qa_adopt_pipeline_legacy.py`
- `apps/api/alembic/versions/0007_qa_legacy_provenance_cleanup.py`
- `apps/api/tests/test_qa_collaboration.py`
- `apps/api/tests/test_qa_quality_eval.py`
- `apps/api/tests/test_qa_stage4_migration.py`
- `apps/web/src/features/qa/CitationChip.render.test.tsx`
- `apps/web/src/features/qa/QaPanel.test.tsx`
- `apps/web/src/features/qa/collaboration.ts`
- `apps/web/src/features/qa/collaboration.test.ts`
- `docs/periodical-summary/qa-stage4/qa-stage4-summary.md`
- `fixtures/demo-kb/qa-eval.json`
- `QA第四阶段工作文档.md`

### 主要修改文件

- `apps/api/Dockerfile`
- `apps/api/app/core/schemas.py`
- `apps/api/app/models/qa.py`
- `apps/api/app/modules/extraction/qa_ingest.py`
- `apps/api/app/modules/qa/orchestrator.py`
- `apps/api/app/modules/qa/router.py`
- `apps/api/app/modules/qa/schemas.py`
- `apps/api/app/modules/qa/service.py`
- `apps/api/tests/test_qa_adopt.py`
- `apps/web/package.json`
- `apps/web/src/features/qa/CitationChip.tsx`
- `apps/web/src/features/qa/QaPanel.css`
- `apps/web/src/features/qa/QaPanel.tsx`
- `apps/web/src/features/qa/ThreadList.tsx`
- `apps/web/src/features/qa/hooks/useAskStream.ts`
- `apps/web/src/routes/QaRoute.tsx`
- `apps/web/src/shared/api/sse.ts`
- `apps/web/src/shared/api/types.ts`
- `apps/web/src/shared/hooks/useKbEvents.ts`
- `pnpm-lock.yaml`

工作区内还保留了此前 MAP 合并产生的已有修改，本阶段没有覆盖或归入 QA 改动。

## 自动化测试结果

| 检查 | 结果 |
|------|------|
| `ruff check .` | 通过 |
| `pytest -q apps/api` | 110 passed，87.74 秒 |
| Web lint | 通过 |
| Web typecheck | 通过 |
| Web Vitest | 14 个文件、51 项测试通过 |
| Web build | 通过，只有大 chunk 建议性警告 |

前端 Vitest 在受限沙箱内首次启动时因目录读取权限失败，随后在允许读取项目工具链的环境中重跑并全部通过；该问题不是代码或测试断言失败。

## Docker 手动验证

本机最初使用旧 API 镜像启动时数据库版本停在 `0002_qa_adopt_pipeline`。检查发现第三阶段迁移与 EXT/MAP 迁移合并时重排为 `0005`，但没有保留旧 revision identity；本阶段补充兼容分支后，旧数据库可以无损升级。

重建 API 时，网络无法访问 `uv.lock` 中锁定的 `files.pythonhosted.org` wheel 地址。Dockerfile 已调整为从 `uv.lock` 冻结导出精确版本 requirements，再通过所选镜像执行 `uv pip sync`；版本仍由锁文件决定，但下载不再依赖不可达的 artifact URL。API 和 Web 镜像最终均构建成功。

Docker Compose 最终状态为 PostgreSQL healthy、API running、Web running。PostgreSQL head 为 `0007_qa_legacy_provenance`，旧 `chunks.provenance` 列数量为 0。

本地真实 HTTP 双账号联调通过：Owner 和 Editor 可以查看同一知识库线程；Editor fork 后 Owner 可见；fork 归属和来源正确；同一 `request_id` 重试只有两条消息并返回恢复事件；Editor adopt 成功；`qa.asked` 和 `qa.adopted` 各发送一次。

Docker 浏览器联调也已通过：Owner 与 Editor 都能看到线程创建人；他人线程只读；fork 后变为当前用户的可写线程；Editor 可以继续提问；问题位于回答上方；AdoptDialog 显示标题、摘要和挂载位置；沉淀成功后跳转到 `/map?node=<新节点 ID>`，新 QA 节点被选中并在右侧显示详情。

## 已知边界

- Fixture 环境在云 embedding 不可用时使用确定性的本地 1536 维向量降级；生产模式保持严格失败，不静默替代云 embedding。
- 当前 exchange 幂等覆盖客户端重试和数据库唯一约束；多进程同时争用同一新 `request_id` 的极端竞争后续可增加冲突回读重试。
- 协同事件仍使用数据库轮询基座，不是专用消息代理；事件声明后发送失败的可靠投递后续应升级为 outbox。
- 质量评测是确定性 Fixture 回归集，生产模型上线前仍需运行人工标注的离线评测。
- 前端主包和 ELK 包较大，但不影响本阶段构建通过。
- `interface-spec.md` 属于跨模块唯一契约源，按仓库规则需要独立 `[contract]` PR 和模块 Owner 评审，因此本阶段没有私自修改该文件。

## 后续建议

- 将协同事件迁移到事务 outbox，并增加消费确认和重放监控。
- 对同一 `request_id` 的并发首写增加数据库冲突后的自动回读。
- 建立真实模型的固定版本评测流水线，持续记录未覆盖召回率和引用有效率。
- 使用路由级动态 import 拆分 QA、SourceViewer 和 MindMap，单独异步加载 ELK。
- 在 CI 中增加 PostgreSQL 从历史版本逐级升级和 Docker Compose 健康检查。
- 生产部署前完成两个真实浏览器账号的权限、事件提示、SourceViewer 和窄屏人工验收。

## Git 状态

本阶段未自动 commit，也未 push。`AGENTS.md` 保持未跟踪且未修改。
