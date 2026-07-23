# MAP 导图数据库持久化工作总结

阶段：思维导图数据层正式化（对应 `docs/develop/module-mindmap.md` 的图谱 CRUD 与并发）。
分支 `feat/mindmap-persistence`。目标是在不改变 REST 契约和前端调用方式的前提下，
将 MAP 从进程内 fixtures 存储切换为 SQLAlchemy 数据库存储。

## 产物清单

| 部分 | 位置 | 内容 |
|---|---|---|
| 数据库服务 | `apps/api/app/modules/mindmap/service.py` | 节点、边、整图和溯源查询；节点创建、更新、删除、合并及边写操作 |
| 乐观锁 | `MindMapService.update_node`、`merge_nodes` | 使用数据库条件更新和行锁校验版本，冲突保持 `409 VERSION_CONFLICT` |
| 删除语义 | `MindMapService.delete_node` | 默认删除时提升 `contains` 子节点；Owner 可级联删除整棵子树 |
| QA 引用完整性 | `MindMapService.delete_node`、`merge_nodes` | 删除时解除采纳引用，合并时把源节点引用迁移到目标节点 |
| 权限解析 | `resolve_node_kb`、`resolve_edge_kb` | 从数据库解析资源归属，替代进程内资源注册表 |
| Demo 数据 | `apps/api/app/demo_data.py` | 幂等写入 fixtures 中全部 30 个导图节点及对应关系 |
| 应用装配 | `apps/api/app/main.py` | 创建应用时不再重置导图，重启后保留用户修改 |
| 测试 | `apps/api/tests/test_mindmap_persistence.py` | 覆盖跨应用实例保存、位置与边持久化、删除提升、非法边拒绝 |

## 关键决策

- **复用已有表结构**：`MapNode`、`MapEdge` 已包含在初始迁移中，本阶段没有数据库结构变化，
  因而不新增 Alembic 迁移。
- **契约零变更**：节点和边的请求、响应结构及端点路径保持不变，前端无需配套修改。
- **位置仍写入 `meta.position`**：与当前 React Flow 适配层约定保持一致，避免同时维护两套位置字段。
- **短事务服务**：每项写操作在独立事务中提交；节点合并在同一事务内完成引用合并、边重定向、
  自环及重复边清理。
- **数据库级乐观锁**：更新语句同时匹配 `id` 和 `version`，避免并发请求先读后写造成覆盖。

## 验证结果

- MAP 定向测试：10 passed。
- 后端完整回归：74 passed。
- Ruff：本次 Python 改动检查通过。
- Pytest 仅报告 Windows 环境下 `.pytest_cache` 无法写入的警告，不影响测试执行和业务结果。

## 后续入口

- 实现 `GraphReader.neighborhood`，向 QA 提供数据库图邻域查询。
- 实现 `builder.py`，将 EXT 的真实 Chunk 增量构建并写入导图。
- 为 PostgreSQL 环境补充双会话并发更新测试，验证真实行锁和版本冲突行为。
- 对 300 节点以上导图进行查询、布局和渲染性能验收。
