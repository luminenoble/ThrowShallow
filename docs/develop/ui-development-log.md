# UI 开发与变更记录

本文档记录 ReviewAgent UI 模块已经实现的功能、对应代码、接口与验证结果，方便开发者了解当前状态、追踪个人贡献并继续迭代。

UI 的设计目标和职责边界以 `module-ui.md` 为准，跨模块数据结构和接口以 `interface-spec.md` 为准。本文档只记录代码落地情况，不替代接口契约。

## 维护方式

- 每次 UI 实质改动完成后，在“变更记录”末尾追加一条记录。
- 每条记录包含提交信息、功能介绍、修改文件、接口、权限规则、验证结果和后续事项。
- 只记录已经落地的行为；尚未实现的内容放入“待开发功能”。
- 跨模块契约发生变化时，先更新 `interface-spec.md` 并完成评审，再在本文档记录实现结果。
- 已存在的提交记录短哈希；文档与功能同批提交时先记录提交信息，后续整理时补充最终短哈希。

## 模块介绍

UI 模块负责把 EXT、MAP、QA 三个业务模块装配成完整 Web 应用，同时提供全项目共用的界面基础能力。

| 范围 | 主要职责 |
|---|---|
| 应用外壳 | 路由、导航、知识库布局、三栏工作区、响应式布局 |
| 工作区 | 登录注册、知识库列表、知识库设置、成员与邀请管理 |
| 共享能力 | API Client、登录状态、角色权限、协同事件、统一状态组件 |
| 设计系统 | Ant Design Token、节点类型色、角色色、任务状态色 |
| 溯源体验 | `SourceViewer`、节点详情、URL 状态联动 |
| 后端基座 | `/auth/*`、`/kbs*`、成员与邀请接口、RBAC 防线 |

UI 负责页面装配，但不修改 `MindMapCanvas`、`QaPanel` 和 `DocumentsPanel` 的内部业务逻辑；这些组件分别归属 MAP、QA 和 EXT。

## 代码结构

```text
apps/web/src/
├── App.tsx                         # 路由入口与全局 Provider
├── routes/                         # 资料、导图、问答页面装配
├── features/workspace/             # UI 自有业务页面
├── shared/api/                     # API Client、SSE、类型
├── shared/components/              # 应用布局、鉴权、状态、SourceViewer
├── shared/hooks/                   # 登录、权限、事件等 Hook
├── shared/mocks/                   # MSW Mock 环境
└── shared/theme/                   # Ant Design Token 与语义色

apps/api/app/modules/workspace/
├── router.py                       # 认证、知识库、成员、邀请接口
└── service.py                      # workspace 领域服务
```

## 当前功能状态

| 功能 | 状态 | 说明 |
|---|---|---|
| 登录与注册 | 已实现 | 支持启动校验、登录注册、表单校验、失效退出和登录后回跳 |
| 全局异常处理 | 已实现 | 支持 401、403、404、网络异常和 500 服务异常反馈 |
| 知识库列表与创建 | 已实现 | 支持查看本人知识库、创建后进入工作区 |
| 知识库设置 | 已实现 | Owner 可修改名称、描述和删除知识库 |
| 成员管理 | 已实现 | Owner 可修改 Editor/Viewer 角色和移除成员 |
| 邀请加入 | 已实现 | 支持选择角色、生成链接、复制链接和接受邀请 |
| RBAC 界面控制 | 已实现 | 非 Owner 只读，管理入口按角色隐藏 |
| RBAC 后端保护 | 已实现 | 后端校验角色并保护知识库所有者 |
| 三栏导图工作区 | 基础版本 | 已支持章节、画布、详情/问答装配和 URL 联动 |
| SourceViewer | 占位版本 | 支持渲染图和 bbox 高亮，PDF 正式渲染待开发 |
| 节点详情 | 基础版本 | 已展示摘要与来源，内容卡片和图片待开发 |
| 响应式布局 | 待开发 | 当前以桌面固定布局为主 |

## 变更记录

### M0 UI 应用壳与 MSW 联调环境

| 项目 | 内容 |
|---|---|
| 日期 | 2026-07-15 |
| 提交 | `434a9a1 feat(web): 应用壳、shared 层与 MSW 联调环境` |
| 阶段 | M0 脚手架 |
| 目标 | 建立可供四个模块并行开发的前端基础和脱后端联调环境 |

#### 功能介绍

- 建立 React 18、TypeScript、Vite、Ant Design、TanStack Query 和 Zustand 工程。
- 建立 `/login`、`/join/:inviteToken`、`/kbs` 和 `/kb/:id/*` 路由。
- 建立知识库导航和导图三栏工作区。
- 实现登录、注册、知识库列表、创建知识库、成员列表和邀请基础页面。
- 提供 `useAuth`、`useApiClient`、`useKbRole`、`useKbEvents` 公共 Hook。
- 提供 `LoadingState`、`EmptyState`、`ErrorState` 和 `SourceViewer` 公共组件。
- 提供 MAP、QA、EXT 前端组件的占位装配。
- 使用 MSW 和 `fixtures/demo-kb` 提供脱后端演示数据。

#### 主要代码

| 文件或目录 | 作用 |
|---|---|
| `apps/web/src/App.tsx` | 注册全局 Provider、公开路由和鉴权路由 |
| `apps/web/src/shared/components/KbLayout.tsx` | 知识库顶部导航、角色显示和页面出口 |
| `apps/web/src/routes/MapWorkspace.tsx` | 装配章节栏、导图画布、节点详情、问答和原文查看器 |
| `apps/web/src/features/workspace/` | 登录、注册、库列表、邀请、设置页面 |
| `apps/web/src/shared/api/` | HTTP Client、SSE 解析和前端 API 类型 |
| `apps/web/src/shared/hooks/` | 登录态、API、角色和协同轮询 |
| `apps/web/src/shared/mocks/` | MSW Worker、fixtures 和接口处理器 |
| `apps/web/src/shared/theme/` | Ant Design 主题及节点、角色、任务状态语义色 |

#### 验证结果

- TypeScript 类型检查通过。
- ESLint、Vitest 和 Vite 构建通过。
- MSW 模式可以脱离后端启动前端演示。

### 知识库设置与成员管理

| 项目 | 内容 |
|---|---|
| 日期 | 2026-07-16 |
| 作者 | `03522307 <03522307@gitlab.com>` |
| 分支 | `feat/ui-shell` |
| 提交 | `ac1e7fc feat(ui): 完善知识库设置与成员管理` |
| 目标 | 将知识库设置页从只读成员列表扩展为可完整演示的管理页面 |

#### 功能介绍

知识库基本信息：

- Owner 可以修改知识库名称和描述。
- 名称必填，限制为 80 个字符；描述限制为 300 个字符。
- Owner 可以在二次确认后删除知识库。
- Editor 和 Viewer 只能查看知识库基本信息。

成员管理：

- 所有成员均可查看成员列表和角色。
- Owner 可以将普通成员设置为 `Editor` 或 `Viewer`。
- Owner 可以在二次确认后移除普通成员。
- 知识库所有者不能被降级或移除。
- 非 Owner 页面显示只读提示，不渲染角色选择和移除操作。

邀请管理：

- Owner 可以选择受邀成员的 `Editor` 或 `Viewer` 角色。
- 生成邀请后显示完整链接和失效时间。
- 支持一键复制邀请链接，复制失败时提示手动复制。

状态与反馈：

- 页面统一处理加载失败、保存失败、删除失败、角色修改失败和邀请失败。
- 成功操作提供明确消息反馈，并刷新对应 TanStack Query 缓存。
- 删除知识库后清理缓存并返回知识库列表。

#### 修改代码

| 文件 | 修改内容 |
|---|---|
| `apps/web/src/features/workspace/SettingsPage.tsx` | 重构设置页；新增基本信息表单、删除确认、成员角色选择、成员移除、邀请复制、过期时间和只读权限状态 |
| `apps/web/src/shared/mocks/handlers.ts` | 增加知识库修改/删除、成员角色修改/移除 Mock；补充 Owner 权限和错误响应 |
| `apps/api/app/modules/workspace/router.py` | 限制可分配角色；禁止修改或移除 Owner；知识库删除转交领域服务 |
| `apps/api/app/modules/workspace/service.py` | 新增 `delete_knowledge_base`，按外键依赖顺序清理知识库归属数据 |
| `apps/api/tests/test_contracts_workspace.py` | 增加设置、成员权限、Owner 保护和知识库删除契约测试 |
| `apps/web/package.json` | 将 `dev:mock` 改为跨平台的 `vite --mode mock` |
| `apps/web/vite.config.ts` | 在 mock 模式注入 `VITE_USE_MSW=1`，修复 Windows 无法启动 Mock 的问题 |

#### 权限规则

| 操作 | Owner | Editor | Viewer |
|---|---|---|---|
| 查看知识库信息 | 允许 | 允许 | 允许 |
| 修改名称和描述 | 允许 | 禁止 | 禁止 |
| 删除知识库 | 允许 | 禁止 | 禁止 |
| 查看成员 | 允许 | 允许 | 允许 |
| 修改普通成员角色 | 允许 | 禁止 | 禁止 |
| 移除普通成员 | 允许 | 禁止 | 禁止 |
| 生成邀请链接 | 允许 | 禁止 | 禁止 |
| 修改或移除 Owner | 禁止 | 禁止 | 禁止 |

前端权限用于隐藏或禁用操作，后端 `require_role("owner")` 和 `OWNER_IMMUTABLE` 规则是最终安全防线。

#### 使用接口

| 方法 | 接口 | 用途 |
|---|---|---|
| `GET` | `/api/v1/kbs/{kb_id}` | 获取知识库信息和当前角色 |
| `PATCH` | `/api/v1/kbs/{kb_id}` | 修改知识库名称和描述 |
| `DELETE` | `/api/v1/kbs/{kb_id}` | 删除知识库及归属数据 |
| `GET` | `/api/v1/kbs/{kb_id}/members` | 获取成员列表 |
| `PATCH` | `/api/v1/kbs/{kb_id}/members/{user_id}` | 修改普通成员角色 |
| `DELETE` | `/api/v1/kbs/{kb_id}/members/{user_id}` | 移除普通成员 |
| `POST` | `/api/v1/kbs/{kb_id}/invites` | 创建邀请链接 |

#### 删除流程

`delete_knowledge_base` 按依赖顺序清理 QA 消息与线程、导图边与节点、图片与文档内容、事件、任务、API 用量、邀请和成员关系，最后删除知识库，避免外键约束导致删除失败。

#### 验证结果

| 检查 | 结果 |
|---|---|
| Ruff | 通过 |
| 后端 pytest | `27 passed` |
| 前端 ESLint | 通过 |
| TypeScript 类型检查 | 通过 |
| 前端 Vitest | `2 passed` |
| Vite 生产构建 | 通过 |
| Windows Mock 服务 | `pnpm --filter @reviewagent/web dev:mock` 启动成功 |

生产构建仍有单个 JavaScript Chunk 超过 500 kB 的警告，不影响本次功能，后续可通过路由懒加载和手动分包优化。

#### 手动验收清单

- [ ] Owner 修改名称和描述后刷新页面，数据保持一致。
- [ ] Owner 将 Editor 改为 Viewer，再改回 Editor。
- [ ] Owner 移除一个普通成员，确认后成员列表刷新。
- [ ] Owner 生成邀请并复制，链接角色和有效期正确。
- [ ] Editor 或 Viewer 登录后看不到保存、删除、角色修改、移除和邀请按钮。
- [ ] 使用临时知识库验证删除确认与删除后的列表跳转。

### 认证状态与全局异常处理

| 项目 | 内容 |
|---|---|
| 日期 | 2026-07-17 |
| 作者 | `03522307 <03522307@gitlab.com>` |
| 分支 | `feat/ui-shell` |
| 提交 | `feat(ui): 完善认证状态与全局异常处理`（本批提交） |
| 目标 | 校验持久化 Token，统一处理登录失效、权限不足、页面不存在、断网和服务端异常 |

#### 功能介绍

认证启动流程：

- Zustand 完成持久化数据恢复前显示“正在恢复登录状态”，避免页面闪烁。
- 浏览器刷新后将持久化 Token 标记为未验证，并调用 `/auth/me` 获取最新用户信息。
- `/auth/me` 返回 401 时清理 Token 和用户信息，由路由守卫跳转登录页。
- 网络或服务端异常不会误删 Token，而是显示可重试的错误页面。
- 登录或注册刚签发的 Token 直接标记为已验证，不重复请求 `/auth/me`。
- 已登录用户访问 `/login` 时自动返回原目标地址或知识库列表。

全局异常处理：

- `apiFetch` 将网络连接失败包装为 `ApiNetworkError`。
- 无法解析的响应转换为 `INVALID_RESPONSE`，避免 JSON 解析异常直接暴露给页面。
- `useApiClient` 对网络失败、401 和 500 级错误显示统一通知。
- 401 自动退出后，`RequireAuth` 使用当前路径和查询参数保存回跳地址。
- 知识库访问 403 时显示独立“无权访问”页面，404 时显示独立“页面不存在”页面。
- 未匹配的前端路由显示 404 页面，不再静默跳转 `/kbs`。

登录注册表单：

- 登录与注册邮箱增加必填和邮箱格式校验，并自动移除首尾空格。
- 注册密码保持至少 6 个字符要求。
- 注册增加确认密码字段，两次密码不一致时禁止提交。
- 昵称限制为 50 个字符。
- `confirm_password` 只用于前端校验，不发送到后端接口。

#### 修改代码

| 文件 | 修改内容 |
|---|---|
| `apps/web/src/App.tsx` | 使用 `AuthBootstrap` 包裹路由；增加独立 404 路由 |
| `apps/web/src/shared/components/AuthBootstrap.tsx` | 新增持久化登录态恢复、`/auth/me` 校验、错误重试和加载状态 |
| `apps/web/src/shared/components/States.tsx` | 增加 `ForbiddenState`、`NotFoundState`，并将重试入口改为标准按钮 |
| `apps/web/src/shared/components/KbLayout.tsx` | 在布局层处理知识库加载、403、404 和普通错误 |
| `apps/web/src/shared/components/index.ts` | 导出新增认证与页面状态组件 |
| `apps/web/src/shared/api/client.ts` | 新增 `ApiNetworkError`、网络捕获、服务端错误回退和非法响应处理 |
| `apps/web/src/shared/api/client.test.ts` | 增加网络异常、500 错误体和非法响应测试 |
| `apps/web/src/shared/hooks/useAuth.ts` | 增加 `hydrated`、`verified`、用户刷新和持久化恢复状态 |
| `apps/web/src/shared/hooks/useAuth.test.ts` | 增加登录、`/auth/me` 用户刷新和退出行为测试 |
| `apps/web/src/shared/hooks/useApiClient.ts` | 统一显示断网、登录失效和服务端异常通知 |
| `apps/web/src/shared/hooks/useKbRole.ts` | 向布局暴露权限查询错误和重新加载能力 |
| `apps/web/src/features/workspace/LoginPage.tsx` | 增加已登录跳转、邮箱、密码、昵称和确认密码校验 |

#### 认证状态流转

```text
应用启动
  → 等待 Zustand 恢复本地数据
  → 无 Token：进入匿名状态
  → 有 Token 且未验证：请求 /auth/me
      → 200：刷新用户并进入已登录状态
      → 401：清理登录态并跳转登录页
      → 断网/500：保留 Token，显示错误与重试
```

#### 验证结果

| 检查 | 结果 |
|---|---|
| 前端 ESLint | 通过 |
| TypeScript 类型检查 | 通过 |
| 前端 Vitest | `2 files, 8 tests passed` |
| Vite 生产构建 | 通过 |

生产构建仍有单个 JavaScript Chunk 超过 500 kB 的既有警告，本次没有新增构建错误。

#### 手动验收清单

- [ ] 登录后刷新受保护页面，先显示恢复状态，再返回原页面。
- [ ] 使用失效 Token 刷新页面，自动清理状态并跳转登录。
- [ ] 已登录访问 `/login`，自动返回 `/kbs`。
- [ ] 非成员访问知识库，显示 403 页面并可返回列表。
- [ ] 访问不存在的前端路径，显示 404 页面。
- [ ] 断开后端后触发请求，显示统一网络错误通知。
- [ ] 注册时输入错误邮箱或不同的两次密码，表单禁止提交。

## 待开发功能

- 完成应用壳和三栏工作区的响应式布局。
- 使用 pdf.js 完成 `SourceViewer` PDF 渲染、翻页、缩放和精确高亮。
- 完善节点详情的可读内容卡片、图片、VLM 解读和 QA 回链。
- 将手写 API 类型逐步切换为 `packages/contracts` 生成类型。
- 补充 workspace 页面和权限交互的组件级测试。
- 通过路由懒加载降低首屏 JavaScript Chunk 体积。

## 变更记录模板

后续每次 UI 改动在“变更记录”末尾复制以下结构：

```markdown
### <功能或阶段名称>

| 项目 | 内容 |
|---|---|
| 日期 | YYYY-MM-DD |
| 作者 | `姓名 <邮箱>` |
| 分支 | `<branch>` |
| 提交 | `<hash> <commit message>` |
| 目标 | <解决的问题> |

#### 功能介绍

- <用户可感知的功能>
- <权限或异常行为>

#### 修改代码

| 文件 | 修改内容 |
|---|---|
| `<path>` | <新增或修改的关键逻辑> |

#### 使用接口

| 方法 | 接口 | 用途 |
|---|---|---|
| `GET` | `/api/v1/...` | <用途> |

#### 验证结果

| 检查 | 结果 |
|---|---|
| 类型检查 | 通过/失败 |
| 测试 | <数量与结果> |
| 构建 | 通过/失败 |

#### 后续事项

- <已知限制、风险或下一步>
```
