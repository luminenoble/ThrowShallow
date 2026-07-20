# 文档树端点与检索粒度参数工作总结

阶段：ChunkTree 的两个 `[contract]` 收尾项（对应 `docs/develop/ext-chunk-tree.md`）。分支 `feat/ext-chunk-tree` 延续。
目标：补上 `GET /documents/{id}/tree`（MAP 建图种子/前端结构导航）与 `Retriever` 粒度参数（宽泛问题返回 section 摘要）。

## 产物清单

| 部分 | 位置 | 内容 |
|---|---|---|
| 粒度参数 | `core/protocols.py`、`service.py` | `search(..., granularity)` 三档：chunk（默认碎块）/ section（节摘要作载体 Chunk）/ auto（宽泛度判定升到 section，边际 0.05，无 section 回退 chunk） |
| 树端点 | `router.py`、`schemas.py` | `GET /documents/{id}/tree`：doc→section 骨架，leaf 折叠进父节 `chunk_ids`，`question_chunk_ids` 聚合挂到该节的 qa 块，`tree_version` 为结构内容指纹 |
| HTTP | `router.py` | search 加 `granularity` 查询参数（校验 chunk/section/auto） |
| 测试 | `tests/test_ext_chunk_tree.py` | section 粒度返回节摘要、auto 宽泛↔具体切换（确定性向量）、树端点骨架+版本稳定、问题块出现在挂载 section 的 question_chunk_ids |
| 文档 | `ext-chunk-tree.md`、interface-spec、qa-ingest.md | 粒度/树端点设计、契约端点表与 Retriever 签名、qa-ingest 延后项标记已实施 |

## 关键决策

- **section 载体 Chunk 不污染契约**：粒度 section 返回的载体 `id`=树节点 id、`kind=concept` 承载 `summary_md`、anchor 落节首页；因 id 是树节点 id，按 chunk id 反查存储会自然落空（明确"非存储块"），不误当真实 chunk，避免新增 ChunkKind。
- **auto 判宽泛**：最佳 section 相似度较最佳 chunk 高出边际 → 宽泛问题升 section，否则碎块；纯关键词模式按标题+摘要计分。
- **tree_version = 结构指纹**：节点集合/层级/区间的 SHA1 截断为 int，结构变即变——比单调计数器更适合 MAP 判"树是否变了"，当前树摄取期一次建成、不做双向同步。
- **leaf 折叠**：树端点只暴露 section 骨架，leaf 的 chunk_refs 聚合进父节 `chunk_ids`，给 MAP 干净的建图种子。

## 验证结果

`uv run pytest apps/api` 58 passed（新增 4）；ruff 干净；`contracts:gen` 生成 `/documents/{id}/tree` 端点、`DocumentTreeOut` schema 与 `granularity` 参数、web tsc 通过；无新迁移（复用 0003/0004 结构）。

## 后续入口

- MAP：消费 `GET /documents/{id}/tree` 作一次性建图快照（按 `tree_version` 固定）；QA：宽泛问题可传 `granularity=auto`。
- 剩余 EXT：M4 压缩器按子树分配 token 预算 + 祖先路径重排；量大后定位/精排切 pgvector SQL 排序。
