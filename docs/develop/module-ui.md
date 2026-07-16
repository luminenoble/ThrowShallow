# 模块开发文档：整体 UI + 用户界面设计（UI）

应用壳与体验统一层。契约以 `interface-spec.md` 为准。

## 职责边界

**In**：视觉设计系统（token、组件规范、暗色模式预留）；应用壳（路由、导航、布局、响应式）；登录/注册页与认证态管理；知识库管理（创建/列表/成员/邀请/设置）；`SourceViewer` 源文件回跳查看器；节点详情侧栏（消费 MAP 数据）；shared 层（api client、hooks、错误处理、全局通知）；auth/RBAC 后端基座（core + `modules/workspace/`）。

**Out（不做）**：导图画布内部（MAP 组件，UI 只装配）；问答面板内部（QA 组件，UI 只装配）；上传/摄取页内部逻辑（EXT feature，UI 提供布局容器与设计规范）；任何 AI 管线。

## 对外提供（被依赖）

| 交付 | 消费方 |
|---|---|
| 设计系统：`shared/theme`（AntD token 定制 + CSS 变量）、通用组件、图标 | 全部前端 |
| `useApiClient / useAuth / useKbRole / useKbEvents` hooks | 全部前端 |
| `<SourceViewer docId page bbox? onClose />` | MAP、QA、EXT |
| 应用路由与页面装配（含 URL 联动规则 `?node=` `?viewer=`） | 全部 |
| 后端基座：`/auth/*`、`/kbs*` 成员/邀请、`require_role` 依赖 | 全部后端 |

## 对外依赖

MAP `MindMapCanvas`、QA `QaPanel`、EXT 文档/页面/chunk 端点。M0–W3 期间全部用 MSW + fixtures 假实现装配，**不等任何人**。

## 内部设计

### 信息架构与路由

```
/login /join/:inviteToken
/kbs                          # 库列表（我的/共享）
/kb/:id/documents             # 资料管理（EXT feature 挂载点）
/kb/:id/map                   # 主工作区（见下）
/kb/:id/qa                    # 问答独立页（QaPanel 全宽容器）
/kb/:id/settings              # 成员/邀请/角色/用量看板
```

主工作区 `/kb/:id/map` 三栏布局——本产品核心界面：

```
┌────────┬──────────────────────────┬─────────┐
│ 左栏   │ MindMapCanvas (MAP)      │ 右抽屉  │
│ 章节树 │                          │ 节点详情│
│ /搜索  │                          │ 或      │
│        │                          │ QaPanel │
└────────┴──────────────────────────┴─────────┘
        SourceViewer 以模态层覆盖打开
```

URL 状态联动（刷新/分享可还原）：`?node=<id>` 选中节点并 focus；`?viewer=<docId>:<page>` 打开查看器；`?panel=qa|detail` 右抽屉内容。组件间联动一律经路由状态，杜绝跨组件直调（interface-spec 联动规则）。

### SourceViewer（核心自研组件）

- PDF：pdf.js 渲染，跳转 `page_no` 后在 canvas 上叠加高亮层，按归一化 bbox 换算像素绘制半透明高亮框；无 bbox 时整页描边
- PPT/图片：请求 EXT `/pages/{id}/render` 渲染图 + CSS 定位高亮框
- 工具条：页码导航、缩放、"在资料管理中查看"、相邻 anchor 快速切换（一个卡片多锚点时）
- 性能：pdf.js worker 惰性加载；渲染图经 CachePort 占位缓存

### 节点详情侧栏

消费 `/map/nodes/{id}` + `/map/nodes/{id}/sources` + EXT chunk 内容：渲染 readable_md 卡片流，每卡片来源标记点击 → SourceViewer；展示保留图（缩略图，点击看大图 + "查看 VLM 解读"）；`node_type=qa` 节点显示回链按钮跳原线程。

### 设计系统

- AntD 5 token 定制为唯一色彩来源，导出 CSS 变量供 MAP 画布节点/QA 胶囊使用；五种 node_type 颜色、角色徽章（Owner/Editor/Viewer）、任务状态色在 `shared/theme/semantic.ts` 统一定义
- 组件规范文档随代码（Storybook 可选，Demo 阶段以 `shared/README.md` + 示例页代替）
- 响应式：桌面优先；≥ 1280px 三栏，< 1280px 抽屉化；不做移动端适配（占位）
- 空态/加载/错误三态规范：每个页面必须有；摄取中的文档展示 stage 进度条（消费 `/tasks/{id}`）

### 认证与 RBAC 基座（后端职责）

- `core/auth.py`：JWT 签发/校验、密码 hash、`require_role(kb_id, min_role)` 依赖（含资源→kb 归属解析注册表，各模块 router 声明自己的资源解析器）
- `modules/workspace/`：kbs/members/invites 端点、邀请签名 token、User/KnowledgeBase/KbMember 模型
- 前端：`useAuth` 管 token 存取与 401 全局跳转；`useKbRole` 驱动按钮级权限显隐（Viewer 隐藏编辑入口——纵深防御第一层，后端 RBAC 为准）

## 目录与交付物

```
apps/api/app/core/auth.py + app/modules/workspace/
apps/web/src/shared/
├── theme/               # 设计 token + semantic 色
├── api/                 # client、错误拦截、SSE 工具
├── hooks/               # useAuth/useKbRole/useKbEvents
├── components/          # SourceViewer、空态、布局原语
└── mocks/               # MSW handlers（读 fixtures）
apps/web/src/features/workspace/    # 登录、库管理、成员、设置、用量看板
docs/develop/ui-guideline.md        # 设计规范速查（随 W2 交付）
```

## 开发排期

| 周 | 内容 |
|---|---|
| W1 (M0) | 认证 + RBAC 基座；应用壳 + 路由；MSW 环境；设计 token 初版 |
| W2 | 库管理/成员/邀请全流程；三栏工作区布局（画布/面板用占位框） |
| W3 | SourceViewer（pdf.js + 高亮）；节点详情侧栏（fixtures 驱动） |
| W4–W5 | 装配真实 MindMapCanvas / 上传页；URL 联动打通 |
| W6 | 装配 QaPanel；全链路"问答→引用→画布→原文"体验走查 |
| W8 | 用量看板（ApiUsage，配合 M4 成本演示）；视觉打磨 |
| W9 | 协同入口（邀请/事件通知 UI）、Demo 演示脚本页 |

## 验收标准

- 未登录访问任意页正确跳转登录并回跳；Viewer 账号看不到任何编辑入口且后端 403 兜底
- SourceViewer：PDF 10MB 内打开 < 2s，bbox 高亮位置与原文偏差肉眼不可辨；PPT/图片路径同样可用
- 断网/后端 500/摄取失败三种异常均有明确 UI 反馈，无白屏
- 全程 URL 可分享还原（选中节点/打开的查看器）
- MSW 模式下 `npm run dev:mock` 一条命令可脱后端演示全部页面
