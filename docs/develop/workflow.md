# EXT 工作流程与接手指南

面向新会话冷启动接手 EXT（资料提取 + 优化压缩）模块。含：项目/进度速览、本地开发与测试、
Git 协作、服务器部署、当前进行中任务。**凭据不在本文**——服务器地址/账号/密码见
`docs/develop/server-access.local.md`（已 gitignore，本地可读、永不入库）。

## 我是谁 / 项目是什么

ReviewAgent：多模态复习资料 → 可溯源思维导图 → 图谱问答 → 协同复习（课程 Demo）。
四人并行：**EXT（本模块，我负责）** / MAP 思维导图 / QA 问答 / UI 应用壳。总纲见 `CLAUDE.md`。
契约唯一来源 `docs/develop/interface-spec.md`；跨模块只走契约端点或 `core/protocols.py` 的 Protocol，
`modules/*` 之间禁止直接 import（有 CI 守门测试 `test_import_rules.py`）。

## 当前进度（截至本文）

- **main 已含四模块进展**：EXT（摄取管线 + ChunkTree + 图片门控 + QA 问题摄取 + tree/粒度）、
  QA（编排 + adopt + QaPanel + SourceViewer）、MAP（画布 + 编辑）、UI（壳 + 原文查看器）。
- **EXT 已完成**（在 `feat/ext-chunk-tree`，已合入 main）：
  - 摄取管线 8 段：normalize→ocr→images→outline→chunking→exam→embed→summarize（stage 级幂等断点）
  - 优化层：`RuleImageGate` / `LlmContextCompressor` / `GateDecision` 日志
  - ChunkTree（`chunk_tree_nodes`）+ coarse-to-fine 检索 + 粒度参数（chunk/section/auto）
  - 图片门控度量补齐（text_overlap 面积覆盖 + 纯色/logo 的 std/主色）
  - QA 问题摄取 `POST /internal/chunks/ingest`（ChunkKind 加 qa、doc_id 放开、检索默认排除 qa）
  - `GET /documents/{id}/tree`（MAP 建图种子）
- 迁移到 `0004_qa_chunk`；`pytest apps/api` 63 passed（云 AI 全 Mock）。

关键设计文档：`module-extraction.md`、`ext-chunk-tree.md`、`ext-image-gate.md`、`qa-ingest.md`。
阶段总结在 `docs/periodical-summary/`。

## 本地开发与测试

```bash
uv run pytest apps/api            # 后端测试（跑临时 sqlite，无需起库）
uv run ruff check .               # lint
uv run alembic -c apps/api/alembic.ini upgrade head   # 迁移
pnpm --filter @reviewagent/web typecheck              # 前端类型
pnpm contracts:gen                # 重新生成 OpenAPI + TS 类型（改了端点/schema 后必跑）
```

**非显然坑（详见 memory `dev-gotchas`）**：
- 测试跑临时文件 sqlite（conftest 在导入 app 前覆盖 `DATABASE_URL`）；pgvector/BigInteger 列 `.with_variant(sqlite)` 降级。
- respx 拦 LiteLLM 必须设 `DISABLE_AIOHTTP_TRANSPORT=True`（已在 conftest）。
- pymupdf 生成中文 PDF 用 `fontname="china-s"`（默认 helv 编码不了 CJK）。
- bcrypt 锁 `>=4.0,<4.1`（passlib 兼容），勿升级。
- 迁移幂等：0001 用最新 metadata `create_all`，全新链上列已存在 → 新迁移须用 inspector 探测后增量（见 0004）。
- 走 AI 网关的单测需 `db_setup`（网关每次调用落 `ApiUsage` 表）。

## Git 协作

- 分支 `<type>/<描述>`，提交 `<type>[(scope)]: <subject>`（中文变体，见 `docs/format/git-format.md`）。
- 提交身份 `Lumine <56428861@gitlab.com>`；远端 GitLab `origin`（另有 GitHub 镜像，见 memory `git-remotes`）。
- 合并 main：`git fetch origin main:main && git merge main`；解冲突后跑测试再推。
- **契约变更**（改 `interface-spec.md` / 核心 schema / 端点）走 `[contract]` PR + 受影响 Owner 评审；
  `packages/contracts/` 由 CI 生成，改端点后本地 `pnpm contracts:gen` 同步。
- 只在用户要求时提交/推送；推 main 前先合并最新 origin/main 再 fast-forward。

## 服务器部署（组号 10 → 后端 8010 / 前端 3010）

凭据、地址、环境见 `server-access.local.md`。要点：

1. **数据库自包含**：`docker-compose.yml` 自带 `pgvector/pgvector:pg16`，**不用**服务器的 MySQL；
   Redis 占位默认不启。能跑 Docker 即 `docker compose up` 起全栈（api 内部 8000、web nginx）。
2. **端口**：改 compose——`web` 映射 `3010:80`；`api` 若需直连加 `ports: ["8010:8000"]`，
   否则经 web 的 nginx 反代 `/api`。
3. **AI 网关接 MiniMax-M3**：服务器 `.env`（gitignore）配 `LITELLM_API_BASE` 指向 hermes 的
   OpenAI 兼容端点、五通道 model 名（ocr/rewrite/vlm/embed/qa，见 `core/config.py`）、`LITELLM_API_KEY`。
   **凭据只进服务器 `.env`，绝不进 commit。**
4. **embedding 是前置阻塞点**：MiniMax-M3 多半无 embedding 端点，而 EXT 检索/ChunkTree/QA 摄取全依赖
   embed 通道（`EMBED_DIM=1536`）。部署前先确认 embed 通道接哪个 embedding 服务并对齐维度，否则向量检索起不来。
5. **SSE**：QA 的 `/qa/ask` 走 SSE，nginx 反代需关缓冲（compose 里已处理，服务器验证）。
6. 起栈后：`alembic upgrade head` + `python scripts/seed_demo.py`，上传真实讲义 PDF 走端到端。

## 当前进行中任务：图片门控无人工验证

用公开数据集**全自动**验证图片门控（`pipeline/image_gate.py` 的 `classify`，skip/pending）效果，
无我方标注。方案/口径/结果/复现全在 `docs/develop/ext-image-gate-eval.md`；脚本
`scripts/eval_image_gate.py` 直载纯门控模块（`iter_page_images`/`classify`/`ImageFeatures`），测的就是线上门控。
指标优先级：**门控召回（误跳率）> 成本节省 > 分类 P/R/F1**。

- **L2 证据模态弱标签（零调用，锚点）——已跑通**：MMLongBench-Doc（`yubo2333/MMLongBench-Doc`，
  非 gated）每题 evidence_sources∈{Chart/Table/Figure}+证据页 → 页级「需看图」弱标签。
  本机 134/135 PDF 结果：**成本节省 ~59%、硬误跳率 8.7%**；近纯色规则偏激进（放松
  `SOLID_DOMINANT_MIN`/`SOLID_STD_MAX` 可腰斩硬误跳）；`TEXT_OVERLAP_MIN` 在 born-digital PDF 从不触发；
  页级判别力弱（印证「规则只配初筛」）。阈值扫描全表见 `out/l2-report.md`（out/ 已 gitignore）。
- **L3 反事实图遮蔽（跑 VLM，金标）——已跑**：MiniMax-M3（服务器 `~/.hermes/.env` 的
  `MINIMAX_CN_API_KEY`，`https://api.minimaxi.com/v1` OpenAI 兼容、vision 已验证）。整页 vs 遮内嵌图
  反事实，60 页抽样：门控整页跳空的视觉页 **5/30(16.7%) 确认真误跳**、25/30 良性；保留侧 ~37% 当场有用。
  凭据只经环境变量、不入库。
- **L1 逐区域类别（零调用）——已跑**：原 SlideVQA 经核验无元素类别标注、不匹配内嵌图门控，改用
  **DocLayNet**(`pierreguillou/DocLayNet-small`，非 gated)。train 691 页/8835 区域：substantive 图/表
  召回 0.741、Picture 原始召回 0.478 被白底小图标拉低；precision 0.219 是「把文本喂门控」的悲观口径
  （生产只对内嵌图决策），以召回为准。独立佐证 L2/L3：近纯色/小面积规则是误跳主因。
- **L1b 跨域逐区域类别（零调用）——已跑**：**PubLayNet**(`ArvinZhuang/publaynet_bbox`，非 gated，科技论文)
  同法跨域。train 700 页/5730 区域：needs_vlm 召回 0.906、Picture 召回 0.982（论文图大而密，不像商务文档满是
  白底 logo → 图片召回从 DocLayNet 0.478 跃升）、precision 1.0；45 漏判里 41 张是白底稀疏 Table、全部命中近纯色
  规则——跨域独立复现同一根因。取数用 `hf_hub_download` 单分片 + pyarrow（流式在抖动网络会 SSL EOF）。

> 注：MMLongBench-Doc 正确 ID 为 `yubo2333/MMLongBench-Doc`（非 `mayubo2333/…`）。SlideVQA
> （`NTT-hil-insight/SlideVQA`，gated）经核验无元素类别标注、不适配，L1 已改用 DocLayNet、L1b 再加 PubLayNet 跨域。
> 门控纯逻辑已从 `images.py` 抽到 `image_gate.py`。四路线（L1/L1b/L2/L3）复现与口径全在 `ext-image-gate-eval.md`。

## 文档索引（EXT 相关）

| 文档 | 内容 |
|---|---|
| `interface-spec.md` | 契约唯一来源（数据契约/端点/Protocol） |
| `module-extraction.md` | EXT 总设计：管线 + 优化层 |
| `ext-chunk-tree.md` | 文档逻辑树、coarse-to-fine 检索、粒度参数、tree 端点 |
| `ext-image-gate.md` | 图片门控设计与调参、度量口径、参数 vs 论文、升级路径 |
| `qa-ingest.md` | QA×EXT×MAP 问题摄取契约与 EXT 实现 |
| `server-access.local.md` | **服务器凭据（gitignore，勿提交）** |
