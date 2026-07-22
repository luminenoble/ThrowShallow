# 模块开发文档：思维导图构建（MAP）

对应总体设计的 M2。契约以 `interface-spec.md` 为准。

## 职责边界

**In**：AI 建图（Chunk → 层级导图初稿）；MapNode/MapEdge 的 CRUD 与乐观锁；节点溯源聚合；`MindMapCanvas` 前端画布组件（渲染、布局、编辑交互）；`GraphReader` 内部接口；SyncEvent 事件基座。

**Out（不做）**：Chunk/图片的生产（EXT）；问答与 QA 节点内容生成（QA，MAP 只提供 `node_type=qa` 的写入能力）；节点详情侧栏与源文件查看器（UI，画布只 emit 事件）；应用路由与页面装配（UI）。

## 对外提供（被依赖）

| 交付 | 消费方 |
|---|---|
| `/kbs/{id}/map`、`/map/nodes`、`/map/edges` CRUD、`/map/nodes/{id}/sources` | UI、QA |
| `/kbs/{id}/map/rebuild` 异步建图 | UI |
| `GraphReader.neighborhood` Protocol | QA（图邻域扩展检索） |
| `<MindMapCanvas kbId onNodeSelect onSourceJump focusNodeId? />` | UI |
| SyncEvent 基座：`EventBus` + `/kbs/{id}/events` | 全部 |

## 对外依赖

- EXT：`/documents/{id}/chunks`（建图输入）、`chunks/search`（挂载相似节点）、ImageAsset 契约（节点保留图）。**联调前用 fixtures 的 Chunk JSON 即可开发，不阻塞**
- UI：设计系统 token（画布节点样式）、`useApiClient`
- 基座 auth/RBAC

## 内部设计

### AI 建图（后端）

```mermaid
graph LR
    A[拉取 kb 全部 Chunk 的 title+summary] --> B[LLM 生成章节骨架<br/>两层: chapter → concept]
    B --> C[Chunk 挂载: embedding 最近邻<br/>+ LLM 复核歧义项]
    C --> D[ExamQuestion 挂到关联 concept]
    D --> E[保留图挂载: category=structural<br/>且通过预算约束 每节点≤2张]
    E --> F[落库 + emit map.node_changed]
```

- rebuild 是异步任务（走基座 TaskPort）；**增量策略**：已有人工编辑的节点（`meta.created_by != "ai"` 或被编辑过）不动，只补挂新 Chunk——避免重建摧毁手工成果
- 骨架生成 Prompt 输出严格 JSON（树），失败重试 2 次后降级为按文档章节标题直接建树
- 保留图预算逻辑调用 EXT 的 ImageAsset.category，MAP 只做"每节点配额 + 结构图优先"的选择（MAGE-RAG 显式预算思想），不自己调 VLM

### 图谱 CRUD 与并发

- 节点更新必须带 `version`，不匹配返回 409 + 服务端最新对象，前端提示"他人已修改，是否覆盖/刷新"
- 删除节点默认脱挂子树（子节点提升），`?cascade=true` 才删子树（owner 权限）
- 所有变更 emit `map.node_changed`，payload 带 `{node_ids, op}`，供他人画布刷新

### MindMapCanvas（前端）

- React Flow (@xyflow/react 12) + elkjs `layered` 自动布局；手动拖拽后写 `meta.position` 固定，不再参与自动布局
- 自定义节点：按 `node_type` 五种样式（样式 token 用 UI 设计系统变量，禁止硬编码色值）；节点角标显示来源数/图片数/QA 数
- 大图性能：> 300 节点时按 chapter 折叠子树、懒加载展开；视口外节点不渲染（React Flow `onlyRenderVisibleElements`）
- 交互契约（见 interface-spec 组件契约）：单击 → `onNodeSelect`；节点上的溯源角标 → `onSourceJump(anchor)`；`focusNodeId` 变化时画布平移定位并高亮——QA 引用点击的联动入口
- 编辑能力：增删改节点/边、拖拽换父、合并节点（chunk_refs 并集）；每次编辑乐观更新 + 失败回滚
- 订阅 `useKbEvents`，收到他人 `map.node_changed` 后拉增量刷新

## 目录与交付物

```
apps/api/app/modules/mindmap/
├── router.py            # map/nodes/edges/sources/rebuild
├── builder.py           # AI 建图管线
├── service.py           # 数据库 CRUD、乐观锁逻辑；后续承载 GraphReader 实现
└── schemas.py
apps/api/app/core/events.py     # 基座职责: EventBus + events 端点
apps/web/src/features/mindmap/
├── MindMapCanvas.tsx    # 对外组件（唯一导出）
├── nodes/               # 五类自定义节点
├── layout.ts            # elkjs 封装
└── hooks/useMapData.ts  # 增量拉取 + 事件刷新
```

## 开发排期

| 周 | 内容 |
|---|---|
| W1 (M0) | stub router + 事件基座；画布空壳（fixtures 30 节点静态渲染） |
| W2–W3 | 画布编辑交互 + 乐观锁 CRUD（纯 fixtures 驱动，不等 EXT） |
| W4–W5 | AI 建图管线接真实 Chunk；溯源角标 + onSourceJump 联调 UI |
| W6 | focusNodeId 联动 QA；增量 rebuild；折叠/性能 |
| W9 (M5) | 协同事件刷新打磨、冲突提示 |

## 验收标准

- fixtures 一门课（30+ 节点）AI 建图初稿结构合理，rebuild 不覆盖人工编辑
- 节点点击 → 侧栏（UI）→ 回跳源页高亮，链路 3 步内完成
- 双开两账号：一方改节点，另一方 ≤ 5s 看到刷新；同节点并发编辑触发 409 提示
- 300 节点图拖拽、缩放无明显卡顿（掉帧 < 10%）
- `GraphReader.neighborhood` 供 QA 集成测试通过
