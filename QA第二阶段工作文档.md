# QA 第二阶段工作文档

项目：ReviewAgent  
模块：QA（Question Answering，AI 问答）  
分支：`feat/qa-panel`  
完成日期：2026-07-20  
阶段状态：已完成

## 阶段目标

本阶段在第一阶段 QA 后端问答闭环的基础上，完成可实际使用的 QA 前端面板，使用户能够在同一个工作区内查看历史线程、发起流式问答、检查引用来源并预览回答沉淀操作。

目标范围包括：

- QA 面板组件拆分与状态分层
- 问答线程列表、新建对话与线程切换
- SSE 流式请求、增量渲染、取消和失败重试
- 引用胶囊、节点定位、摘要预览与原文回跳
- 回答沉淀前预览
- 他人线程只读保护
- 窄侧栏和小屏幕响应式布局
- SSE、引用解析和流状态自动化测试
- MSW 模拟问答状态完善

本阶段不包括真实 EXT 摄取、真实 MAP 节点创建、回答沉淀事务、协同线程 fork 和云模型 token 级直接流式输出。

## 实现流程

```mermaid
flowchart LR
    Q[用户输入问题] --> H[useAskStream 发起请求]
    H --> M[meta 建立线程和消息 ID]
    M --> D[delta 增量渲染回答]
    D --> C[citations 渲染引用胶囊]
    C --> F[done 刷新持久化消息]
    C --> P[悬停查看节点摘要]
    P --> S[查看原文 SourceAnchor]
    F --> A[打开沉淀预览]
```

前端通过 `useAskStream` 管理一次提问的完整生命周期。页面组件只负责组织线程、消息和操作入口，SSE 网络细节、事件归并与取消逻辑集中在 Hook 和共享客户端中。

## 核心实现

### QA 面板重构

重构 `apps/web/src/features/qa/QaPanel.tsx`，将原有单体面板拆分为以下区域：

- 左侧线程列表
- 当前线程消息区
- 流式回答临时消息
- 错误提示和重试入口
- 底部问题输入区
- 回答沉淀预览弹窗

面板支持：

- 选择并加载历史线程
- 新建对话后在首次提问时使用后端返回的 `thread_id`
- 提问完成后刷新线程与消息缓存
- 切换线程时取消尚未完成的回答流
- 当前登录用户创建的线程可继续提问
- 他人创建的线程以只读状态展示
- `Enter` 发送、`Shift + Enter` 换行
- 中文输入法正在组合文字时，按回车不会误发送

### ThreadList

新增 `apps/web/src/features/qa/ThreadList.tsx`，负责：

- 显示问答历史线程
- 标识当前选中线程
- 提供“新对话”入口
- 展示加载状态
- 在窄屏下切换为顶部横向列表

线程组件不直接发送 API 请求，数据和选择行为由 `QaPanel` 传入，保持组件职责单一。

### useAskStream

新增 `apps/web/src/features/qa/hooks/useAskStream.ts`，统一管理：

| 状态        | 含义                   |
| ----------- | ---------------------- |
| `idle`      | 尚未提问或已重置       |
| `streaming` | 正在接收 SSE 事件      |
| `completed` | 已收到 `done`          |
| `error`     | 网络、HTTP 或 SSE 错误 |

Hook 对以下 SSE 事件进行归并：

| 事件        | 状态变化                     |
| ----------- | ---------------------------- |
| `meta`      | 保存 thread ID 和 message ID |
| `delta`     | 追加回答文本                 |
| `citations` | 更新引用列表                 |
| `done`      | 标记完成并触发消息刷新       |
| `error`     | 保留已收到内容并提供重试     |

Hook 会在重新提问、切换线程或组件卸载时中止旧请求，防止迟到的响应覆盖当前页面状态。

### SSE 客户端

增强 `apps/web/src/shared/api/sse.ts`：

- 支持 `AbortSignal`
- 识别 HTTP 非成功响应
- 区分网络错误和 SSE 业务错误
- 支持 CRLF 和多事件帧解析
- 保留未完成的半帧并等待后续数据
- 在数据流结束时刷新 `TextDecoder`
- 处理响应体为空等异常情况

SSE 帧解析被抽成可测试函数，避免网络行为和文本协议解析耦合。

### CitationChip

新增 `apps/web/src/features/qa/CitationChip.tsx` 和 `citationSegments.ts`，实现：

- 将回答中的 `[node:UUID]` 实时替换为引用胶囊
- 根据 citations 顺序显示引用编号
- 获取并显示节点标题
- 点击胶囊触发 `onCitationClick(nodeId)`，联动画布定位
- 悬停或键盘聚焦时显示节点摘要
- 有 SourceAnchor 时显示“查看原文”并传递精确锚点
- 引用尚未到达时使用空 anchors 占位，后续自动补全

引用正文解析与 React 组件分离，便于单元测试，也避免热更新规则警告。

### AdoptDialog

新增 `apps/web/src/features/qa/AdoptDialog.tsx`，用于回答沉淀前预览：

- 展示即将沉淀的回答正文
- 允许填写可选父节点 ID
- 确认后调用现有 `/qa/messages/{id}/adopt`
- 成功后显示已沉淀状态并触发 `onAdopted(nodeId)`

标题、摘要和关系编辑，以及真实 MAP 节点写入属于第三阶段，本阶段不扩张现有后端契约。

### 响应式与可访问性

新增 `apps/web/src/features/qa/QaPanel.css`：

- 使用项目统一设计变量，不硬编码独立主题
- 标准宽度下使用线程栏与消息区双列布局
- 容器宽度小于 520px 时，将线程列表改为顶部横向布局
- 支持用户的减少动画设置
- 消息区使用 `aria-live` 通知流式内容变化
- 引用胶囊使用原生按钮，支持键盘操作

### MSW 模拟状态

修改 `apps/web/src/shared/mocks/handlers.ts`：

- Mock 提问后创建或复用线程
- 保存用户消息与助手回答
- 根据当前请求动态返回 thread ID 和 message ID
- 支持提问完成后重新获取消息
- 模拟“资料中未覆盖”回答
- 模拟回答沉淀状态

因此前端在没有真实后端时也能完成多轮交互演示。

## 文件清单

### 新增文件

| 文件                                                  | 内容                            |
| ----------------------------------------------------- | ------------------------------- |
| `apps/web/src/features/qa/AdoptDialog.tsx`            | 回答沉淀预览弹窗                |
| `apps/web/src/features/qa/CitationChip.tsx`           | 引用胶囊、摘要预览和原文跳转    |
| `apps/web/src/features/qa/ThreadList.tsx`             | 历史线程和新对话入口            |
| `apps/web/src/features/qa/citationSegments.ts`        | 回答内引用标记解析              |
| `apps/web/src/features/qa/hooks/useAskStream.ts`      | SSE 生命周期和流状态 Hook       |
| `apps/web/src/features/qa/QaPanel.css`                | QA 面板及响应式样式             |
| `apps/web/src/features/qa/CitationChip.test.ts`       | 引用标记解析测试                |
| `apps/web/src/features/qa/hooks/useAskStream.test.ts` | 流状态归并测试                  |
| `apps/web/src/shared/api/sse.test.ts`                 | SSE 帧解析测试                  |
| `docs/periodical-summary/qa/qa-stage-2.md`            | 第二阶段简要总结                |
| `docs/develop/qa-ext-map-question-ingest-contract.md` | QA、EXT、MAP 后续摄取契约对齐稿 |

### 修改文件

| 文件                                    | 修改内容                           |
| --------------------------------------- | ---------------------------------- |
| `apps/web/src/features/qa/QaPanel.tsx`  | 重构线程、消息、流式问答和沉淀交互 |
| `apps/web/src/shared/api/sse.ts`        | 加强 SSE 解析、错误和取消处理      |
| `apps/web/src/shared/mocks/handlers.ts` | 增加可变 QA 线程、消息和沉淀 Mock  |

公共 OpenAPI 契约没有在第二阶段代码中修改。三方问题摄取内容目前只是评审文档，尚未实施到 Schema 或接口。

## 自动化测试

### QA 前端测试

在项目根目录运行：

```powershell
corepack pnpm --filter @reviewagent/web test
```

阶段实现过程中完整运行结果：

```text
8 files, 29 tests passed
```

新增测试覆盖：

- CRLF 格式 SSE 帧解析
- 同一数据块中的多个 SSE 事件
- 未完成 SSE 半帧的保留
- `meta → delta → citations → done` 状态归并
- 错误状态保留已接收的回答
- 合法 `[node:UUID]` 引用解析
- 重复引用编号稳定
- 未知引用使用空 anchors 占位

### 代码规范检查

```powershell
corepack pnpm --filter @reviewagent/web lint
```

本阶段验证结果：通过，零警告。

### TypeScript 检查

```powershell
corepack pnpm --filter @reviewagent/web typecheck
```

本阶段验证结果：通过。

### 前端构建

```powershell
corepack pnpm --filter @reviewagent/web build
```

本阶段验证结果：生产构建通过，成功生成 `dist` 产物。Vite 提示部分产物超过 500 kB，属于现有包体积优化建议，不影响本阶段构建成功。

## 手动验证

在项目根目录启动前端开发服务：

```powershell
corepack pnpm --filter @reviewagent/web dev
```

如需连接完整项目服务，可运行：

```powershell
docker compose up --build
```

进入知识库工作区后验证：

1. 打开 QA 面板，查看历史线程；
2. 点击“新对话”，输入“什么是上下文切换？”；
3. 观察回答逐段出现；
4. 点击回答中的引用胶囊，确认画布定位；
5. 悬停引用，确认显示摘要和“查看原文”；
6. 切换历史线程，确认消息随线程变化；
7. 点击“沉淀到图谱”，确认出现预览弹窗；
8. 将面板缩窄到 520px 以下，确认线程列表移动到顶部。

网络中断场景预期保留已接收文本，并显示错误与重试入口。切换线程后，旧回答不应继续写入新线程页面。

## 已知边界

- 后端默认仍使用 fixture Retriever、GraphReader 和 ContextCompressor
- SSE 后端目前在完整回答生成后分段发送，不是云模型 token 级直出
- AdoptDialog 目前只支持可选 `parent_node_id`
- 非演示知识库的 adopt 尚未真正创建 MAP 节点和 `derived_from` 边
- 他人线程目前只读，“在此基础上追问”的 fork 尚未实现
- 空 anchors 的显式“AI 生成，无原文出处”文案将在三方摄取契约落地时补充
- 完整 GFM Markdown 渲染仍可继续增强
- EXT 真检索、MAP 真邻域和问题 Chunk 摄取属于后续联调阶段

## 后续工作

- 接入 EXT 的真实 Retriever、ContextCompressor 和 ImageGate
- 接入 MAP 的 GraphReader、节点创建和边创建接口
- 完成 adopt 的问题摄取、QA 节点创建、回写和事件事务
- 为 QA 问题保存最终 `evidence_chunk_ids`
- 默认检索排除 `kind=qa`，显式开启时支持问题类检索
- 实现他人线程 fork 和 `qa.asked` 协同提示
- 增加空 anchors 的 AI 来源展示
- 完成真实网络中断与多账号联调测试

## 建议提交信息

第二阶段代码和文档可使用以下提交信息：

```text
feat(qa): 完成第二阶段问答面板
```
