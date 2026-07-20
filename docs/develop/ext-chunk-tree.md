# EXT 文档逻辑树（ChunkTree）设计

对应 `module-extraction.md` 摄取管线与检索服务的结构化升级。RAPTOR 式层级摘要 + coarse-to-fine 检索，
落地于分支 `feat/ext-chunk-tree`。核心数据契约（Chunk/SourceAnchor）与既有端点**零变更**。

## 动机

M1 基线的切块与检索是扁平的，有四个结构性问题：

- 固定 4 页一批切块，批边界任意割裂章节语义，各批互不可见
- 检索在全库 chunk 上直接算相似度，无法"先定位到章节区间再细读"；宽泛问题（"这门课讲什么"）在 chunk 粒度无解
- anchors 只有页级，缺少"区间"承载结构
- 压缩层（M4）需要按子树分配 token 预算，扁平结构给不了载体

## 结构定义

新表 `chunk_tree_nodes`（EXT 私有，alembic `0003_chunk_tree`）：

```
ChunkTreeNode
├── id / kb_id / doc_id / parent_id / seq     # 树形 + 兄弟排序
├── level: doc | section | leaf               # 文档根 / 章节（可嵌套）/ 叶
├── title, summary_md                         # 本层标题与摘要（LLM 生成）
├── page_start, page_end                      # 页区间（定位用）
├── chunk_refs: [chunk_id]                    # 仅 leaf 非空，挂接既有 Chunk
└── embedding                                 # 摘要向量（pgvector，sqlite 降级 JSON）
```

不变量：

- 每文档恰好一个 `doc` 根；`section` 可嵌套；chunk 只挂在 `leaf` 上
- 页区间连续覆盖全文（outline 清洗时钳位排序，区间外的页归入前一节）
- `Chunk` 表与核心契约不动，chunk 仍是溯源与消费的最小单元；树只是检索索引层

### 与 MAP 思维导图的关系（部分独立）

| | ChunkTree（EXT） | 思维导图（MAP） |
|---|---|---|
| 性质 | 客观文档结构，摄取期自动构建 | 主观知识组织，AI 建图 + 用户编辑 + QA adopt |
| 生命周期 | 随文档摄取/删除 | 独立演化，有版本与乐观锁 |
| 用途 | 检索定位、预算分配、（后续）问题挂载 | 展示、导航、协同 |
| 关联 | MAP 建图可把树当初始骨架输入（一次性种子） | 建成后互不同步 |

## 构建流程（管线新增两个 stage）

```
normalize → ocr → images → outline → chunking(改) → exam → embed → summarize
```

- **outline**（新）：全文页节选（每页 ≤ 400 字符）一次便宜 LLM 调用 → 章节树骨架
  （doc 根 + section 节点，含页区间）。输出不可解析时降级为单节"全文"，**树总是存在**。
- **chunking**（改造）：批次从固定 4 页改为**最深层 section 一批**（超长节内部再分批，
  标题加 `（i/n）`），从根上避免切断章节；每批 chunk 挂到该节下新建的 leaf（`chunk_refs`）。
  无大纲的异常兜底退化为原固定页窗行为。
- **summarize**（新）：自底向上——leaf 摘要 = chunk summary 拼接（0 次 LLM）；
  section/doc 每节点一次便宜 LLM 汇总子节点摘要（失败降级拼接截断）；
  全部节点摘要批量 embed。

幂等沿用 stage 记录机制（`IngestStageRecord`，现共 8 个 stage）；outline 以"树已存在"、
summarize 以"根已有摘要与向量"各自短路。

成本增量：outline 1 次调用/文档 + summarize ≈ section 数次调用（讲义通常 3–10 节）+ 1 次批量 embed，
相对 chunking 本身的调用量可忽略。

## 检索流程（coarse-to-fine）

`DbRetriever.search` 内部升级，**Protocol 签名不变**，QA/MAP 无感：

```
query → embed 一次
  ① 定位：section 摘要向量上取 top-3 子树（无 section 时退到 doc 根）
  ② 读取：候选 = 命中子树叶节点的 chunk ∪ 无树文档的全部 chunk（历史数据兜底）
         候选内精排：有向量走余弦，无向量关键词兜底 → top-k
```

降级矩阵：

| 场景 | 行为 |
|---|---|
| 库内无任何树 | 与 M1 基线完全一致（扁平检索） |
| 树存在但 query embed 失败 | 关键词计分，全量候选 |
| 定位命中子树内无候选 | 回退全量候选 |
| 混合库（部分文档有树） | 有树文档走定位，无树文档整体并入候选 |

关键收益（有测试锁定）：与查询向量完全一致、但位于语义无关章节的"毒饵" chunk，
扁平余弦会排第一，两段式检索因其子树未命中而将其排除——这就是"先定位区间再读取"。

### 粒度参数

`search(..., granularity)` 三档：

- `chunk`（默认）：上面的两段式碎块检索，行为不变。
- `section`：直接在 section 摘要向量上排序，返回节摘要作为**载体 Chunk**（`id`=树节点 id、
  非存储 chunk，`kind=concept` 承载 `summary_md`，anchor 落在该节首页），供宽泛问题一步拿到概览。
- `auto`：比较"最佳 section 相似度"与"最佳 chunk 相似度"，前者显著更高（边际 0.05）→ 判为宽泛问题
  升到 `section`，否则 `chunk`。无 section（无树/未摘要）时回退 `chunk`。

HTTP `GET /kbs/{id}/chunks/search?granularity=chunk|section|auto`。QA 拿到 section 载体 Chunk 可直接进
上下文并按其 anchor 回跳到该节首页；因 `id` 是树节点 id，任何按 chunk id 反查存储的消费方会自然落空
（明确"这不是存储块"），不误当真实 chunk。

## 文档树端点

`GET /documents/{id}/tree`（viewer 只读）返回 doc→section 骨架，供 MAP 一次性建图种子与前端结构导航：

```json
{
  "document_id": "DOC_ID",
  "tree_version": 2748193,
  "roots": [
    {"id": "SECTION_ID", "title": "进程管理", "level": "section",
     "page_start": 1, "page_end": 4, "summary_md": "...",
     "chunk_ids": ["CHUNK_ID"], "question_chunk_ids": ["QA_CHUNK_ID"], "children": []}
  ]
}
```

- `roots` 为顶层 section（doc 根不出现），递归嵌套子 section；leaf 折叠进其父 section 的 `chunk_ids`。
- `question_chunk_ids`：经问题摄取挂到该节（`Chunk.section_id`）的 `kind=qa` 块。
- `tree_version` 为结构内容指纹（节点集合/层级/区间的 SHA1 截断为 int），结构变化即变——MAP 用它固定
  "一次性快照"并判定树是否变了；当前树摄取期一次建成、不做双向实时同步。

## 测试与验证

`tests/test_ext_chunk_tree.py`（云 AI 全 Mock）：

- 上传 → 树结构（根/章/叶、页区间覆盖、chunk 全部挂接不重复、摘要与向量就位）
- 重复触发管线树节点零重复（幂等）
- 手工构树场景：毒饵排除（定位生效）、无树文档并入候选（兜底生效）

`pytest apps/api` 46 passed；alembic 0001→0003 升级链验证通过；`contracts:gen` 零 diff。

## 后续入口（需 [contract] PR 的部分）

本设计刻意不动契约；以下升级项累积到 `[contract]` PR：

- **（已实施）** `ChunkKind` 扩展 `"qa"` + `POST /internal/chunks/ingest`（问题摄取：
  QA 把原始问题/AI 自主提问交给 EXT，改写为 chunk 后按检索定位挂到树上 `section_id`，
  anchors 从 citations 继承保溯源）——见 `qa-ingest.md`
- **（已实施）** `Retriever.search` 粒度参数（宽泛问题返回 section 摘要而非碎 chunk）——见上「粒度参数」
- **（已实施）** `GET /documents/{id}/tree` 只读端点（MAP 建图种子、前端结构导航）——见上「文档树端点」
- 压缩器按子树分配 token 预算、按祖先路径做 LongLLMLingua 式文档重排（M4）
- 量大后定位/精排切 pgvector SQL 排序（当前 Python 侧计算，fixtures 规模毫秒级）
