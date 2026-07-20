# QA 第一阶段工作文档

项目：ReviewAgent  
模块：QA（Question Answering，AI 问答）  
分支：`feat/qa`  
完成日期：2026-07-20  
阶段状态：已完成，尚未提交或推送

## 阶段目标

本阶段完成 QA 后端的最小可用闭环，使问答模块在 EXT 和 MAP 模块尚未完成时，仍可通过共享 fixtures 独立运行和测试。

目标范围包括：

- Graph-RAG 基础编排：检索、图邻域扩展、上下文压缩、回答生成和引用校验
- 问答 Prompt 约束
- SSE 标准事件输出
- “资料中未覆盖”安全降级
- QA 线程和消息数据库持久化
- QA 专项自动化测试

本阶段不包括前端交互升级、真实 MAP 节点沉淀、协同 fork 和真实 EXT/MAP 服务联调。

## 实现流程

```mermaid
flowchart LR
    Q[用户问题] --> R[Retriever 检索 Chunk]
    R --> N[映射图谱节点]
    N --> G[GraphReader 一跳邻域扩展]
    G --> C[ContextCompressor 压缩上下文]
    C --> A[AnswerGenerator 生成回答]
    A --> V[引用白名单校验]
    V --> S[SSE 输出]
    S --> D[消息与引用写入数据库]
```

问答依赖均通过接口注入，当前默认使用 fixture 实现。后续 EXT/MAP 服务完成后，可以替换检索器、压缩器、图读取器和证据解析器，不需要重写问答主流程。

## 核心实现

### 问答编排

新增 `apps/api/app/modules/qa/orchestrator.py`，负责：

- 调用 `Retriever.search` 获取相关内容块
- 将内容块映射为可引用的图谱节点
- 调用 `GraphReader.neighborhood` 扩展一跳邻域
- 调用 `ContextCompressor.compress` 控制上下文长度
- 调用可替换的 `AnswerGenerator` 生成回答
- 对回答中的 `[node:UUID]` 引用进行白名单校验
- 在无检索结果、无可溯源证据或无合法引用时返回“资料中未覆盖。”

当前提供以下降级实现：

| 实现 | 用途 |
|------|------|
| `FixtureRetriever` | 使用关键词从共享 chunks fixture 中召回内容 |
| `FixtureGraphReader` | 从共享 map fixture 中进行一跳邻域扩展 |
| `FixtureContextCompressor` | 按字符预算截断上下文并保留 anchor 映射 |
| `FixtureEvidenceResolver` | 将 Chunk 映射到 MapNode 和 SourceAnchor |
| `FixtureAnswerGenerator` | 在无云模型密钥时生成可重复的本地回答 |
| `LiteLlmAnswerGenerator` | 通过项目统一 `AiGateway` 调用云模型 |

### Prompt 约束

新增 `apps/api/app/modules/qa/prompts.py`，主要规则包括：

- 只能依据给定知识库上下文回答
- 每个事实性论断必须附带 `[node:UUID]`
- UUID 只能从候选上下文中选择
- 不允许创建或修改节点 UUID
- 上下文无法支持回答时，只回答“资料中未覆盖。”

### 引用校验

回答生成后执行引用校验：

- 只保留本次候选证据集合中的节点 ID
- 自动删除不存在或不在候选集合中的引用标记
- 对引用关联的 `SourceAnchor` 去重
- 按回答中的首次出现顺序生成 `citations`
- 回答没有任何合法引用时，降级为“资料中未覆盖。”
- 被剔除的无效引用会写入日志，便于后续统计幻觉率

### SSE 输出

`POST /api/v1/kbs/{kb_id}/qa/ask` 使用以下事件顺序：

```text
meta → delta... → citations → done
```

事件含义：

| 事件 | 内容 |
|------|------|
| `meta` | 当前 thread ID 和 assistant message ID |
| `delta` | 分段回答文本 |
| `citations` | 通过白名单校验的引用数组 |
| `done` | 回答完成及最终 message ID |
| `error` | 生成或持久化失败时的统一错误信息 |

响应同时设置 `Cache-Control: no-cache` 和 `X-Accel-Buffering: no`，避免代理缓存和缓冲 SSE。

### 数据库持久化

原有 `QaStore` 使用进程内字典，服务重启后数据会丢失。本阶段将其替换为基于 SQLAlchemy 的 `QaService`。

已持久化的数据包括：

- QA 线程标题、创建人和所属知识库
- 用户问题消息
- Assistant 回答消息
- 回答中的引用与 SourceAnchor
- `adopted_node_id` 状态

数据库查询按创建时间排序。已有线程继续提问时会校验线程是否属于当前知识库，并阻止直接写入其他用户的只读线程。

生成回答前会先写入用户消息和 Assistant 占位消息。回答成功后更新 Assistant 内容及引用；生成失败时删除未完成的 Assistant 占位消息，并通过 SSE 返回 `error`。

### 演示数据

`seed_database` 已扩展为幂等写入以下数据：

- 演示用户
- 演示知识库和成员
- QA 演示线程
- QA 演示消息
- 已沉淀问答所引用的演示图谱节点

因此使用 Docker Compose 启动后，演示账号可以直接查看和继续已有问答线程。

## 配置项

`.env.example` 新增：

```env
QA_USE_FIXTURE=true
QA_TOP_K=5
QA_TOKEN_BUDGET=2048
```

| 配置 | 说明 |
|------|------|
| `QA_USE_FIXTURE` | `true` 使用本地 fixture 生成器；`false` 使用 LiteLLM |
| `QA_TOP_K` | 初始检索返回的最大 Chunk 数量 |
| `QA_TOKEN_BUDGET` | 传入问答生成器的上下文 token 预算 |

默认 `QA_USE_FIXTURE=true`，因此第一阶段验证不需要云模型密钥。

## 文件清单

### 新增文件

| 文件 | 内容 |
|------|------|
| `apps/api/app/modules/qa/orchestrator.py` | 问答编排、fixture 依赖、LiteLLM 生成器和引用校验 |
| `apps/api/app/modules/qa/prompts.py` | 问答系统 Prompt 和用户 Prompt 构造 |
| `apps/api/app/modules/qa/schemas.py` | QA 模块内部请求和编排数据结构 |
| `apps/api/tests/test_qa_orchestrator.py` | 检索、合法引用、非法引用和未覆盖路径测试 |
| `apps/api/tests/test_qa_persistence.py` | SSE 顺序及数据库持久化测试 |

### 修改文件

| 文件 | 修改内容 |
|------|----------|
| `apps/api/app/modules/qa/router.py` | 接入编排服务、数据库服务和标准 SSE |
| `apps/api/app/modules/qa/service.py` | 将内存存储替换为 SQLAlchemy 持久化 |
| `apps/api/app/core/config.py` | 增加 QA 运行配置 |
| `apps/api/app/demo_data.py` | 增加 QA 演示数据的数据库种子 |
| `apps/api/app/main.py` | 移除 QA 内存状态重置 |
| `.env.example` | 增加 QA 配置示例 |

公共 OpenAPI 契约没有改变，重新导出 `packages/contracts/openapi.json` 后无 Git 差异。

## 自动化测试

### QA 专项测试

在项目根目录运行：

```powershell
.\.venv\Scripts\pytest.exe -q `
  apps\api\tests\test_qa_orchestrator.py `
  apps\api\tests\test_qa_persistence.py
```

预期结果：

```text
5 passed
```

专项测试覆盖：

- 合法节点引用被保留并携带 SourceAnchor
- 非候选节点引用被剔除
- 无合法引用的回答降级为“资料中未覆盖。”
- 检索零命中时不调用回答生成器
- SSE 顺序为 `meta → delta → citations → done`
- 最终回答和引用成功写入数据库
- 未覆盖回答以空引用数组持久化

### 完整后端回归

```powershell
.\.venv\Scripts\pytest.exe -q apps\api
```

本阶段验证结果：

```text
31 passed
```

### 代码规范检查

```powershell
.\.venv\Scripts\ruff.exe check .
```

本阶段验证结果：

```text
All checks passed!
```

### OpenAPI 契约检查

```powershell
.\.venv\Scripts\python.exe scripts\export_openapi.py
git diff -- packages/contracts/openapi.json
```

第二条命令应没有输出，表示本阶段没有修改公共接口契约。

## 手动验证

已安装 Docker Desktop 时，在项目根目录运行：

```powershell
docker compose up --build
```

访问 <http://localhost>，使用演示账号登录：

```text
账号：owner@demo.dev
密码：demo12345
```

有资料覆盖的问题：

```text
什么是上下文切换？
```

预期行为：返回基于 fixture 内容的回答，并包含合法节点引用。

无资料覆盖的问题：

```text
法国首都的旅游天气如何？
```

预期回答：

```text
资料中未覆盖。
```

## 已知边界

- 当前 Retriever、GraphReader、ContextCompressor 默认仍为 fixture 降级实现
- 默认回答生成器不是云模型；设置 `QA_USE_FIXTURE=false` 后才调用 LiteLLM
- 当前 SSE 在回答完成引用校验后分段发送，后续可升级为云模型 token 级实时流
- 前端仍是 M0 基础面板，尚未拆分引用胶囊、线程列表和重试 hook
- 非演示知识库的“沉淀到图谱”尚未接入 MAP 服务
- 协同问答、他人线程 fork 和重复 adopt 拦截属于后续阶段

## 后续工作

- 拆分 `QaPanel`、`CitationChip`、`ThreadList`、`AdoptDialog` 和 `useAskStream`
- 实现前端流式状态、引用预览、错误显示和重试
- 接入 EXT 的真实 Retriever、ContextCompressor 和 ImageGate
- 接入 MAP 的 GraphReader 和节点创建接口
- 实现回答沉淀、`derived_from` 边和 `qa.adopted` 事件
- 增加五个“资料未覆盖”陷阱问题作为回归用例
- 完成两账号问答可见和 fork 追问流程

## 建议提交信息

第一阶段代码和本文档可使用以下提交信息：

```text
feat(qa): 实现问答编排与数据库持久化
```

