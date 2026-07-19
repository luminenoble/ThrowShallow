# M1 EXT 提取基线工作总结

阶段：M1 摄取 + M3 优化层基线（对应 `docs/develop/module-extraction.md`）。分支 `feat/ext-ingest-baseline`（自 `build/m0-scaffold` 切出）。
目标：把 M0 的 EXT fixtures stub 替换为真实实现——摄取管线全链路、优化层门控/压缩、DB 化端点与检索服务，云 AI 全 Mock 下 pytest 全绿。

## 产物清单

| 部分 | 位置 | 内容 |
|---|---|---|
| 摄取管线 | `apps/api/app/modules/extraction/pipeline/` | stage 链：normalize（PDF 直通/图片/文本组版/Office 走 soffice）→ ocr（文本层优先，扫描页才走 OCR 通道）→ images（内嵌图切取 + 规则初筛）→ chunking（LLM 语义切块 + 可读化改写 + anchors 组装）→ exam（文件名/首页特征命中才抽题）→ embed（批量向量化入 pgvector） |
| 管线运行器 | `pipeline/base.py` | `IngestStageRecord(doc_id, stage)` 幂等标记、失败断点重跑、按 stage 权重上报任务进度、完成后 emit `doc.ingested` |
| 优化层 | `modules/extraction/optimize/` | `RuleImageGate`（skipped/pending/cached 三态 + force 手动绕过 + `GateDecision` 决策日志）、`LlmContextCompressor`（预算内直通、超预算 LLM 压缩、失败降级截断，anchor_map 全程透传） |
| 检索服务 | `modules/extraction/service.py` | `DbRetriever`：库内有向量 → embed 查询 + 余弦排序；无向量/embed 失败 → 关键词计分降级（fixtures 演示 0 云调用） |
| 端点 DB 化 | `modules/extraction/router.py` | 上传落盘+入库+起管线任务、文档/页/chunk 查询、检索、页面渲染图、图片（含新增 `/images/{id}/thumb`）、analyze、compress 全部改走 DB；资源→kb 解析器改为 DB 查询 |
| 数据模型 | `models/document.py` + alembic `0002_ext_ingest` | 新增 `IngestStageRecord`、`GateDecision` 两表（checkfirst 建表，兼容 0001 的 create_all 全新库） |
| 种子数据 | `demo_data.seed_database` | fixtures 讲义链（Document/Page/Chunk/ImageAsset）随种子入库，契约冒烟与演示继续可用 |
| 测试 | `tests/test_ext_pipeline.py`、`tests/test_ext_optimize.py`、`tests/_ai_mocks.py` | 端到端上传→摄取→溯源校验、幂等重跑、试卷抽题、级联删除、门控三态与日志、压缩三路径、向量排序；respx 按 prompt 特征词路由 canned 响应 |

## 关键决策

- **fixtures 从「stub 数据源」降为「种子数据」**：EXT 端点全部改 DB 查询，`seed_database` 幂等灌入讲义链，契约冒烟测试语义不变；MAP/QA 仍走各自 stub。
- **成本门控贯穿**：有文本层的页 0 次 OCR 调用；图片规则初筛（面积 < 3% → decorative、图内文字占比 > 0.7 → text_only）直接 skipped；其余 pending 延迟到消费期经 `ImageGate` 按需 VLM。每个决策落 `GateDecision(features, decision, cost_saved)`。
- **降级不断链**：chunking LLM 输出不可解析 → 逐页成块（anchor 整页）；压缩 LLM 失败 → 预算内截断；检索 embed 失败 → 关键词。管线任一 stage 失败则文档标 failed、stage 记录可断点重跑。
- **respx Mock 约定**：litellm 新版默认 aiohttp 传输，respx 只拦 httpx——测试必须设 `DISABLE_AIOHTTP_TRANSPORT=True`（已进 conftest）。Mock 按 prompt 通道特征词（语义切块/试题抽取/识别图中文字/描述这张图片/上下文压缩）路由。
- **测试内生成 PDF 用 `fontname="china-s"`**：pymupdf 默认 helv 字体无法编码中文，文本层会变点号。

## 验证结果

- `uv run pytest apps/api`：41 passed（原 26 + 新增 15）；`uv run ruff check .` 干净
- `pnpm contracts:gen` 重新生成（新增 thumb 端点与响应模型）；web `tsc`/`eslint`/`vitest` 通过
- alembic `0001 → 0002` 在 scratch sqlite 上升级链验证通过
- 验收项覆盖：chunk 全部携带 anchors 且可回跳页码；重复触发管线数据零重复；纯文本讲义 0 次 VLM 调用、analyze 手动绕过门控；检索在 fixtures 规模毫秒级返回

## 后续入口

- W2–W3 剩余：PPT/图片摄取实测（soffice 环境）、`features/extraction/` 上传前端页
- M4：`LongLLMLinguaCompressor`、`LearnedRouterGate`（GateDecision 已在积累训练数据）、门控日志看板
- 与 QA/MAP 联调：`Retriever/ContextCompressor/ImageGate` 已可经 `service.get_*` 单例消费
