# ChunkTree 文档逻辑树工作总结

阶段：切块结构化升级（对应 `docs/develop/ext-chunk-tree.md`）。分支 `feat/ext-chunk-tree`
（自 `feat/ext-ingest-baseline` 合并 main 后切出）。目标：把扁平切块/检索升级为
树形逻辑结构 + coarse-to-fine 检索，核心契约零变更。

## 产物清单

| 部分 | 位置 | 内容 |
|---|---|---|
| 数据模型 | `models/document.py` `ChunkTreeNode` + alembic `0003_chunk_tree` | doc→section*→leaf 树，页区间 + 摘要 + 摘要向量，chunk 仅挂 leaf |
| outline stage | `pipeline/outline.py` | 全文页节选一次 LLM 抽章节树骨架，失败降级单节"全文"（树总是存在），区间清洗钳位排序 |
| chunking 改造 | `pipeline/chunking.py` | 批次改为最深层 section 一批（超长节内部再分批），chunk 挂接新建 leaf；无大纲兜底退回固定页窗 |
| summarize stage | `pipeline/summarize.py` | RAPTOR 式自底向上：leaf 拼接（0 LLM）、section/doc 每节点一次便宜 LLM、批量 embed；失败降级拼接截断 |
| 检索升级 | `service.py` `DbRetriever` | 两段式：section 摘要向量定位 top-3 子树 → 子树内精排；无树文档并入候选；Protocol 签名不变 |
| 测试 | `tests/test_ext_chunk_tree.py` + mocks | 树结构/幂等/毒饵排除（定位生效）/混合库兜底；mock 新增"章节大纲""层级摘要"通道 |
| 文档 | `docs/develop/ext-chunk-tree.md` | 设计全文：动机、结构、与 MAP 图的独立边界、降级矩阵、[contract] 后续项 |

## 关键决策

- **树与图部分独立**：树是摄取期自动构建的客观文档结构（EXT 私有检索索引），MAP 思维导图是主观知识组织；MAP 可拿树当一次性建图种子，之后互不同步。
- **契约零变更**：本阶段不动 Chunk/SourceAnchor/Retriever 签名/端点；粒度参数、`/documents/{id}/tree`、ChunkKind `"qa"` + 问题摄取端点累积到一个 `[contract]` PR。
- **降级优先**：树不存在→扁平检索；embed 失败→关键词；定位落空→全量候选；混合库→无树文档整体并入。任何一层失败都不断链。
- **成本可控**：outline 1 次/文档，summarize ≈ section 数次 + 1 次批量 embed。

## 验证结果

`uv run pytest apps/api` 46 passed（新增 4）；ruff 干净；alembic 0001→0003 升级链在 scratch sqlite 验证；`pnpm contracts:gen` 零 diff（契约未动的机器证明）。关键行为测试：与查询向量完全一致的"毒饵" chunk 因子树未命中被排除——"先定位区间再读取"成立。

## 后续入口

- `[contract]` PR：Retriever 粒度参数、tree 只读端点、ChunkKind `"qa"` + `/internal/chunks/ingest`（问题摄取，见 ext-chunk-tree.md 后续入口）
- M4 压缩：按子树分配 token 预算、祖先路径参与 LongLLMLingua 式重排
- AI 自主提问：按树巡逻每个 section 生成自测问题挂树，MAP/QA 按区间取用
