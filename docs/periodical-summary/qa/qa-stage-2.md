# QA 前端交互阶段总结

阶段：QA 第二阶段（问答面板与流式交互）。  
分支：`feat/qa-panel`。  
目标：在第一阶段问答后端闭环基础上，完成可复用的 QA 前端组件、可靠 SSE 状态管理、引用交互、采纳预览和响应式布局。

## 交付内容

| 交付           | 说明                                                  |
| -------------- | ----------------------------------------------------- |
| `QaPanel`      | 重构为线程区、消息区和输入区组成的完整问答工作区      |
| `useAskStream` | 封装 ask 请求、SSE 状态、取消、错误和重试             |
| `ThreadList`   | 支持历史线程切换、新对话和窄屏横向布局                |
| `CitationChip` | 支持节点标题、悬停摘要、画布定位和原文回跳            |
| `AdoptDialog`  | 回答沉淀前预览，并支持可选父节点 ID                   |
| SSE 客户端     | 增加 HTTP 错误、断网、Abort、SSE error 和残帧处理     |
| MSW QA 状态    | Mock 提问后新增线程与消息，并支持未覆盖回答和采纳状态 |
| 自动化测试     | 覆盖 SSE 帧解析、流状态归并和引用标记解析             |

## 交互流程

```mermaid
flowchart LR
    Q[输入问题] --> S[useAskStream 发起请求]
    S --> M[meta 建立线程与消息 ID]
    M --> D[delta 增量渲染]
    D --> C[citations 更新引用锚点]
    C --> F[done 刷新持久化消息]
    D --> E{异常}
    E -->|重试| S
    F --> A[采纳预览]
```

## 关键行为

- 新对话第一次提问时不预建空线程，使用后端 `meta.thread_id` 切换到新线程。
- 切换线程会取消当前回答流，避免旧请求覆盖新页面状态。
- 流式内容中的 `[node:UUID]` 会立即显示为引用胶囊；`citations` 到达后补充 SourceAnchor。
- 引用胶囊点击触发画布节点定位，悬停显示节点摘要，“查看原文”传递精确 anchor。
- SSE 中断后保留已收到的内容，并提供重试和关闭入口。
- 他人创建的线程显示为只读，提示用户新建自己的对话。
- 已沉淀消息显示状态标签，不再重复展示沉淀按钮。
- 组件使用 CSS Container Query，小于 520px 时将线程栏变为顶部横向列表。

## 代码清单

### 新增文件

- `apps/web/src/features/qa/AdoptDialog.tsx`
- `apps/web/src/features/qa/CitationChip.tsx`
- `apps/web/src/features/qa/ThreadList.tsx`
- `apps/web/src/features/qa/citationSegments.ts`
- `apps/web/src/features/qa/hooks/useAskStream.ts`
- `apps/web/src/features/qa/QaPanel.css`
- `apps/web/src/features/qa/CitationChip.test.ts`
- `apps/web/src/features/qa/hooks/useAskStream.test.ts`
- `apps/web/src/shared/api/sse.test.ts`

### 修改文件

- `apps/web/src/features/qa/QaPanel.tsx`
- `apps/web/src/shared/api/sse.ts`
- `apps/web/src/shared/mocks/handlers.ts`

## 验证结果

| 检查       | 结果                                             |
| ---------- | ------------------------------------------------ |
| Prettier   | 通过                                             |
| ESLint     | 通过，零警告                                     |
| TypeScript | `tsc --noEmit` 通过                              |
| Vitest     | 通过，`8 files, 29 tests passed`                 |
| Vite build | 通过；存在现有的大包体积优化提示，不影响构建产物 |

本机最终验证命令：

```powershell
corepack pnpm --filter @reviewagent/web lint
corepack pnpm --filter @reviewagent/web typecheck
corepack pnpm --filter @reviewagent/web test
corepack pnpm --filter @reviewagent/web build
```

## 已知边界

- 当前回答正文以安全纯文本和引用胶囊呈现，完整 GFM Markdown 渲染可继续增强。
- 重试会重新发起 ask；后端尚未提供按 message ID 续答接口。
- AdoptDialog 当前只向既有接口提交 `parent_node_id`，标题、摘要和关系编辑属于第三阶段。
- 真正的线程 fork、协同事件提示和他人问答衍生关系属于协同阶段。
- 引用预览依赖 MAP 的节点查询接口；MAP 服务不可用时会回退显示引用序号。

## 后续入口

下一阶段接入 MAP 沉淀流程：创建 `node_type=qa` 节点、建立 `derived_from` 关系、回写 `adopted_node_id`、阻止重复采纳并发送 `qa.adopted` 事件。
