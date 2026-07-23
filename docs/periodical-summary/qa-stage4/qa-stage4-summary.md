# QA 第四阶段工作总结

## 阶段产物

QA 第四阶段完成了知识库内线程共享、他人线程只读、线程 fork、协同事件刷新、提问幂等恢复、安全 Markdown 展示、引用边界清洗、专项质量评测和性能指标记录。

主要产物包括 `0006_qa_collaboration_recovery` 协作迁移、`0007_qa_legacy_provenance` 兼容迁移、fork 接口、基于 `request_id` 的 exchange 复用、前端知识库事件订阅、QA 专项 Fixture，以及覆盖协作、恢复、权限、引用和迁移的后端与前端测试。

## 关键决策

- SSE 重试采用“从已持久化结果恢复”语义。
- fork 复制完成消息快照，不修改源线程。
- 他人线程只读；Viewer 可提问但不可沉淀。
- 事件通过 ID 去重，当前用户事件不重复提示。
- Markdown 禁止原始 HTML，节点引用由受控组件渲染。
- Fixture embedding 可以确定性降级，生产模式保持严格失败。
- 契约文档变更留给独立 `[contract]` PR。

## 验证结果

- Ruff 通过。
- 后端 Pytest 110 项通过。
- 前端 lint 和 typecheck 通过。
- 前端 Vitest 14 个文件、51 项测试通过。
- 前端 production build 通过。
- 5 个未覆盖陷阱问题全部识别，无效引用率为 0%。
- Fixture 首个 SSE delta 小于 3 秒的断言通过。
- 本地真实 HTTP 双账号协作、fork、幂等重试、adopt 和事件联调通过。
- Docker 浏览器双账号只读、fork、继续提问、沉淀和新节点定位联调通过。

## Docker 状态

API 与 Web 镜像均成功构建，PostgreSQL、API 和 Web 正常运行。数据库从旧 `0002_qa_adopt_pipeline` 无损升级到 `0007_qa_legacy_provenance`，并完成遗留 provenance 数据搬迁和列清理。Dockerfile 通过冻结导出 `uv.lock` 的精确版本并从指定镜像安装，解决 locked artifact URL 超时。

## 后续入口

- 为事件基座引入事务 outbox。
- 增强同一 `request_id` 并发首写冲突恢复。
- 增加真实模型离线评测和长期指标趋势。
- 按路由动态拆分前端主包和 ELK 布局器。
- 通过独立契约 PR 同步新增接口和事件字段。
