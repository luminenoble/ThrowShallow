# EXT 图片门控无人工标注评测

用公开数据集**全自动**验证摄取期图片门控（`pipeline/image_gate.py` 的 `classify`）的初筛效果，
无我方标注。配套设计与调参见 `ext-image-gate.md`，本文只讲评测方案、口径、结果与复现。

指标优先级（`workflow.md`）：**门控召回（误跳率）> 成本节省 > 分类 P/R/F1**。

## 三条路线与状态

| 路线 | 数据集 | 标签来源 | 云调用 | 状态 |
|---|---|---|---|---|
| L2 证据模态弱标签 | MMLongBench-Doc（`yubo2333/MMLongBench-Doc`，非 gated） | 每题 `evidence_sources`+`evidence_pages` → 页级「需看图」弱标签 | 零 | **已跑**（本机，134/135 PDF） |
| L3 反事实图遮蔽 | MMLongBench-Doc（同上） | 整页 vs 遮内嵌图，VLM 答案是否翻转 → 图的**效用**金标 | 跑 VLM | **已跑**（MiniMax-M3，60 页抽样） |
| L1 逐区域类别 | DocLayNet（`pierreguillou/DocLayNet-small`，非 gated） | 逐区域类别框 Picture/Table=needs_vlm、文本类=text_only | 零 | **已跑**（train 691 页 / 8835 区域） |
| L1b 跨域逐区域类别 | PubLayNet（`ArvinZhuang/publaynet_bbox`，非 gated） | 同 L1，科技论文域 figure/table=needs_vlm、text/title/list=text_only | 零 | **已跑**（train 700 页 / 5730 区域） |

> 复用即真实：评测直接 import `pipeline/image_gate.py` 的 `iter_page_images`/`classify`/`ImageFeatures`，
> 测的就是线上摄取期门控，不重实现。脚本 `scripts/eval_image_gate.py` 按文件路径直载该模块，
> 无需起 DB/config。

## L2：证据模态弱标签（已实现并跑通）

### 弱标签构造

MMLongBench-Doc 每题带 `evidence_pages`（证据页）与 `evidence_sources`（证据模态，实际取值
`{Chart, Table, Figure, Pure-text (Plain-text), Generalized-text (Layout)}`）。据此给**页**打弱标签：

- **visual 页**：被至少一道「含视觉证据来源」（`Chart/Table/Figure/Image`）的题引用 →
  该页存在需看图才能答的视觉元素 → 门控**不应**把该页的图全跳掉。
- **text_only 页**：只被纯文本/版式题引用、从未被视觉题引用 → 弱负样本。

标签是**页级、模型无关**的弱信号：它只说「这页有视觉证据」，不说「哪张内嵌图是证据」——因为
MMLongBench 不提供证据 bbox。故所有指标据此设计为页级，并对噪声做分层（见下）。

`evidence_pages` 基准（0/1-based）按**拟合度**自动判定（落在各 doc 有效页范围内的比例最高者胜）。
本集实测为 **1-based**：28 个 doc 的 `max_ep` 超出 0-based 上界，且仅 3/1580 条为 0 号页（噪声）。
早期用「出现 0 即判 0-based」会被这 3 条误导、把每页平移一格——已改为拟合度判定并加回归测试锁定。

### 指标口径

| 指标 | 口径 | 方向 |
|---|---|---|
| **硬误跳率（首要）** | visual 页中「整页无 pending，且至少跳掉一张**非小图**（area≥门槛）」的占比 | 越低越好 |
| 页级召回（悲观下界） | visual 页中「保留 ≥1 张 pending」的占比 | 越高越好 |
| 页级误跳率（悲观上界） | 1 − 页级召回 | 越低越好 |
| 总跳过率 / 成本节省 | 跳过图数 / 总图数（相对无脑全量 VLM 省下的即时调用） | 越高越省 |
| 判别力 | visual 页保留率 vs text_only 页保留率 | 前者应显著高于后者 |

**为何要「硬/良性」分层**：visual 页的图表常以**矢量/原生**方式渲染（PDF 无对应内嵌栅格图），
此时页上仅有 logo/角标等装饰栅格图，门控按面积规则跳掉它们是**正确**的，但页级召回会把这种页
计为「误跳」。因此：

- **良性/存疑误跳**：整页只跳了小图（area<门槛）→ 图表多半是矢量，非门控之过。
- **硬误跳**：跳掉了 area≥门槛 的实心图（被近纯色/文字层规则误杀）→ 真正可疑，即首要指标。

真实召回介于「悲观下界」与「1 − 硬误跳率」之间。

### 结果（134 PDF / 1091 题 / 9391 张内嵌图，默认阈值）

| 指标 | 值 |
|---|---|
| 硬误跳率（visual 页） | **0.087** |
| 页级召回（悲观下界） | 0.724 |
| 页级误跳率（悲观上界） | 0.276 |
| 总跳过率 / 成本节省 | **0.586** |
| visual 页保留率 | 0.724 |
| text_only 页保留率 | 0.725 |

visual 页（≥1 内嵌图）633；整页跳空 175（硬误跳 **55**、仅跳小图/存疑 120）。
跳过原因：`area=4610, solid=890, text=0`（面积规则占 84%，文字层规则在本集从不触发）。

### 结论与调参建议

- **成本节省 ~59%**：老默认阈值（`0.06/0.92`）下逾半 VLM 调用被摄取期规则省掉，代价是 8.7% 的 visual 页硬误跳。
- **近纯色规则偏激进（主要硬误跳来源），且两阈值必须联合调**：1-D 单参数扫描各自只能：
  - `SOLID_DOMINANT_MIN` 0.92→0.98（`std` 不动）：硬误跳 0.087→**0.035**、节省 0.586→0.542；
  - `SOLID_STD_MAX` 0.06→0.02（`dom` 不动）：硬误跳 0.087→0.073、节省几乎不变。
  - **根因**：两条规则在 `classify` 里是 **OR**（`std≤SOLID_STD_MAX 或 dominant≥SOLID_DOMINANT_MIN`），
    只放松一条，另一条照样把白底稀疏表/低对比图跳掉——1-D 扫描系统性低估可改进空间。
  - **联合扫描**（`eval_image_gate.py joint`，area 固定=0.03）证实：`std.02 + dom.96` 同收才能到
    硬误跳 **0.014**、且召回不降反升 0.724→**0.796**（被误杀的实心图变回 pending），节省 0.586→0.530。
  - **已落地**：`SOLID_STD_MAX=0.02`、`SOLID_DOMINANT_MIN=0.96` 已写入 `pipeline/image_gate.py`
    （单测 `test_gate_rules` 同步更新）。若更看重节省，可叠加 `DECOR_AREA_RATIO=0.05` 到
    `召回0.774 / 硬误跳0.013 / 节省0.656`（帕累托前沿，但抬 area 会部分「钻」硬误跳口径，见下）。
- **`DECOR_AREA_RATIO` 是节省主杠杆**：area 固定时单调 recall↓/节省↑；抬到 0.05 能把节省找补回 ~0.65，
  但会把 `[0.03,0.05)` 的图重定义成「小图」，硬误跳降幅有一半是定义性的（召回增益是真的）。
- **`TEXT_OVERLAP_MIN` 在本集失效**：born-digital PDF 的文字层与内嵌图基本不重叠，该规则 0 次触发。
  对「文字烧进像素的截图」需图内 OCR 才能识别（见 `ext-image-gate.md` 局限）。
- **页级判别力弱**：visual/text_only 页保留率几乎相等（0.724≈0.725）——规则在页级**不区分**是否
  真需看图，印证文档论点：摄取期规则只配做**高召回初筛 + 攒数据**，最终去留应交 learned router。

1-D 单参数扫描全表见 `out/l2-report.md`；二维联合扫描 + 帕累托前沿见 `out/joint-report.md`
（复现：`uv run --with pyarrow python scripts/eval_image_gate.py joint`，复用 L2 缓存、零下载零云调用）。

### 复现

```bash
# 首次：自动下载 MMLongBench-Doc（~662MB）到 HF 缓存并解析全部 PDF
uv run --with pyarrow python scripts/eval_image_gate.py l2

# 指定已下载快照（避开个别 LFS 一致性校验失败的文件，如 mi_phone.pdf）
uv run --with pyarrow python scripts/eval_image_gate.py l2 \
  --snapshot <hf_cache>/datasets--yubo2333--MMLongBench-Doc/snapshots/<rev> --refresh \
  --cache out/l2-cache.jsonl --report out/l2-report.md --json out/l2-metrics.json
```

首跑解析后写逐图特征缓存 `out/l2-cache.jsonl`（含页标签），复跑指标/扫描直接吃缓存（秒级）；
改了标签逻辑或阈值扫描以外的口径才需 `--refresh` 重解析。

### 已知局限

- **矢量图表**：门控只对内嵌栅格图决策；矢量渲染的图/表不产生 ImageAsset，页级召回对这类页偏保守
  （已用硬/良性分层缓解，但无 bbox 无法完全剥离）。
- **弱标签是页级**：无法逐图判「这张就是证据图」，故图级召回（0.368）只作宽松上界参考。
- **12/1580 条证据页越界**被丢弃（跨版本页码/坏引用），量小不影响结论。
- **缺 1 个 PDF**：`mi_phone.pdf` 仓库 LFS 指针尺寸不一致下载失败，用 134/135 doc，聚合指标影响可忽略。

## L1：DocLayNet 逐区域类别（已跑）

### 为何不用 SlideVQA

原计划用 SlideVQA，但拿到 HF token 接入后核验其真实 schema：只有 `deck_name`、`page_1..20`
（整页幻灯 JPEG 字节）、`question/answer/evidence_pages`——**没有任何元素类别标注**
（早期设想的 `Diagram/Figure/Table/Obj-text/Image` 并不存在），且幻灯是整页栅格图、不匹配
「PDF 内嵌图」这一门控决策面（喂进去几乎全判 pending，无区分度）。故改用 **DocLayNet**：
真实 PDF 页 + 逐区域类别框，正是 L1「逐元素分类」所需。

### 方法

`pierreguillou/DocLayNet-small`（非 gated，单 zip 380MB，每页含 PDF+标注 JSON）。逐区域取类别框：
`Picture/Table` 记 needs_vlm 金标、8 类文本记 text_only、`Formula` 歧义排除。对每个区域用**线上门控
纯函数**算特征——`area_ratio`（框/页）、`text_overlap`（复用真 PDF `get_text("words")` 文字层）、
`std/dominant`（pymupdf 渲染该区域像素）——喂 `classify`，得预测 skip/pending，与金标交叉出混淆矩阵。

标注去重：DocLayNet 的 `form` 每条是一「行」、共享其所属块的 `box`，须按 `id_box` 去重到块级
（否则多行段落/表被重复计数）——已加处理。

### 结果（DocLayNet-small train，691 页 / 8835 区域 / 478 图+表，默认阈值）

| 指标 | 值 | 含义 |
|---|---|---|
| needs_vlm 召回 | 0.586 | 图/表被正确路由到 pending 的比例 |
| **大区域召回（≥5% 页）** | **0.741** | 滤掉小图标/logo 后的图/表召回（较公允的首要指标） |
| Picture 召回 | 0.478 | 含大量小图标/logo（多为装饰，门控跳掉多属正确） |
| Table 召回 | 0.667 | |
| precision | 0.219 | 偏低，见下「口径提醒」 |

各类别 pending 率（越高越倾向送 VLM）：Table 0.67、Picture 0.48、Text 0.19、List-item 0.09、
Caption 0.13、Title/Section-header/Page-header/footer/Footnote 近 0（文本/版式正确跳过）。

### 结论与口径提醒

- **substantive 图/表召回 ~0.74**，误跳约 1/4，与 L2（硬误跳 8.7%）/L3（金标误跳 5/30）方向一致：
  门控保得住大图，漏的主要是小面积与**近纯色/白底为主**的区域（Picture 原始召回仅 0.48 正是被
  白底小图标拉低，`dominant_ratio≈0.96` 命中近纯色规则）——再次指向放松 `SOLID_*`。
- **precision 0.219 偏低是口径使然，非门控失败**：L1 把文本区域也喂给门控，而线上门控**只对
  PDF 内嵌栅格图决策、永不面对文本块**；文本块里约 19% text_overlap 落在 0.66–0.69（略低于 0.7
  阈值）→ 漏判 pending 成 FP。这是「若把文本当图喂」的悲观视角，生产不发生。故 L1 以**召回**为准，
  precision 仅作参考；真效用判据以 L3 为准。
- L1 是三者里最弱的证据（分类指标本就最低优先级），价值在于用真实版面类别**独立佐证**了 L2/L3 的
  同一结论：近纯色/小面积规则是误跳主因。

### 复现

```bash
uv run python scripts/eval_image_gate.py l1 --split train   # 自动下载 DocLayNet-small
# --split test/val 更小更快；--limit N 只跑前 N 页
```

## L1b：PubLayNet 跨域逐区域类别（已跑）

### 动机

L1（DocLayNet）与 L2/L3 的语料以商务/政府/法律/手册/长文档为主。用**科技论文**版面
（PubLayNet，PubMed 医学论文）做一份**跨域**逐区域分类，检验「近纯色/小面积规则是误跳主因」
的结论是否随域迁移——同一门控纯函数、同一映射，只换语料。

### 方法

`ArvinZhuang/publaynet_bbox`（非 gated，parquet 分片；每行含整页 JPEG + xyxy 框 + 类别）。
PubLayNet 只有 5 类：`figure/table` 记 needs_vlm、`text/title/list` 记 text_only（无 Formula）。
与 DocLayNet 差异两点，均已在脚本处理并作口径说明：

- **无 PDF 文字层**：PubLayNet 只发整页图，`text_overlap` 改用**标注文本框**作代理（门控
  `TEXT_OVERLAP` 规则在 born-digital 上本就几乎不触发，对首要召回指标影响甚微）。
- **像素来源**：把整页 JPEG 当单页图文档，`pymupdf` `get_pixmap(clip=框)` 渲染区域像素——
  与 DocLayNet 同管线（渲染分辨率较低，见口径提醒）。
- **取数**：`hf_hub_download` 取单个 parquet 分片（可断点续传，比流式抗网络抖动）→ pyarrow 逐批本地读。

### 结果（PubLayNet train，700 页 / 5730 区域 / 478 图+表，默认阈值）

| 指标 | 值 | 含义 |
|---|---|---|
| **needs_vlm 召回** | **0.906** | 图/表被正确路由到 pending（首要，远高于 DocLayNet 0.586） |
| 大区域召回（≥5% 页） | 0.921 | 滤小图后的图/表召回 |
| Picture 召回 | 0.982 | 科技论文图多为大而信息密的绘图/影像 → 几乎不误跳 |
| Table 召回 | 0.839 | 漏的主要是白底稀疏表（见下） |
| precision | 1.000 | FP=0，文本区无一送 VLM（口径提醒见下） |
| F1 | 0.951 | |

混淆：TP=433 FN=45 FP=0 TN=5252。**误跳分层**：45 个漏判里 **41 张是 Table、4 张是 Picture**；
按成因 **41 张近纯色（`std≤0.06` 或 `dominant≥0.92`）、4 张小面积（<3%）**；其中 **37 张是面积≥5% 的
大表且全部命中近纯色规则**。

### 结论：跨域独立复现同一根因

- **图片召回跨域大幅提升、且更安全**：Picture 召回 0.982（DocLayNet 仅 0.478）。差异揭示误跳的
  **域依赖性**——DocLayNet 的低召回是被大量白底小 logo/图标拉低（那类「图」跳掉多属正确），而科技论文的
  figure 是大而密的绘图/显微/图表，门控几乎不误伤。
- **残余误跳仍是同一根因**：45 漏判的 41 张是**白底稀疏的大表**（灰度以白为主 → `dominant≥0.92`
  命中近纯色规则被跳）。与 DocLayNet（白底小 logo）、L2（硬误跳 8.7%）、L3（金标误跳 5/30）**同一机制**：
  近纯色规则偏激进。放松 `SOLID_DOMINANT_MIN`（0.92→0.95–0.98）几乎必然救回这些大表。
- **precision=1.0 是双刃剑、非「分类更强」**：PubLayNet 整页 JPEG 分辨率较低，文本块渲染后灰度更白
  → 一律近纯色被跳 → FP=0；但同一「白底即跳」也正是漏掉稀疏表的原因。故 precision 高与 Table 漏判
  是一枚硬币两面，仍以**召回**为首要判据（DocLayNet precision 0.219 则因 PDF 矢量文本渲染更清晰、
  std 更高被误送——两处 precision 都受渲染分辨率影响，不作横向可比）。

### 复现

```bash
uv run --with pyarrow --with huggingface_hub --with pymupdf \
  python scripts/eval_image_gate.py l1-pln --limit 700   # 自动下载单个 parquet 分片
# --local <parquet 路径> 用已下载分片；--shard 换分片；--repo 换镜像
```

## L3：反事实图遮蔽（VLM 金标，已跑）

把 L2 的页级弱标签升级为**图效用金标**，直接验证门控决策。核心是**图遮蔽反事实**
（Li & Gai / MEG 式：relevance≠utility），比「带图/不带图两次问答」更贴合门控——因为门控只对
**内嵌栅格图**做决策：

- **A（full）**：渲染证据页原图，VLM 答题。
- **B（masked）**：同页但把所有内嵌栅格图区**白遮**（文字层保留），VLM 答题。
- **utility**：A 答对 且 B 答错 → 内嵌图带答案关键信息（该图**必须**看）。self-consistency 多数投票降噪。

这套设计天然化解 L2 的矢量图表混淆：若图表是矢量渲染（无内嵌栅格图），遮图不改变 B → utility=False
→ 门控跳掉页上装饰图是**对的**。据此交叉门控决策：

- 门控 `skip_all`（整页图全跳）却 utility=True → **确认误跳**（图有用却被跳）。
- 门控 `keep`（保留≥1 图）且 utility=True → **值得保留**。

### 结果（MiniMax-M3，单证据页×视觉来源，抽样 30 全跳 + 30 保留页，3 票投票，0 限流丢弃）

| 指标 | 值 | 含义 |
|---|---|---|
| **金标误跳率** | **5/30 = 0.167** | 门控整页跳空的视觉页中，遮图证明图有用（真误跳）的占比 |
| 有效保留率 | 11/30 = 0.367 | 门控保留的页中，图确有效用的占比 |
| 无效保留数 | 12 | 图无效用却被保留（成本浪费，非错误） |

混淆（门控 × VLM 效用金标）：

| | utility=有 | utility=无 |
|---|---|---|
| 门控 skip_all | **5（误跳）** | 25（正确跳） |
| 门控 keep | 11（值得留） | 19（多留/未测出） |

确认的 5 例误跳都是真图表被廉价规则误杀：Gestalt 形状图、PathMNIST 数据集地图、"Figure 3 坐标轴"、
扫描签名、地图配色题——多由面积/近纯色规则触发，正是 L2 指出该放松 `SOLID_*` 的那类。

### 结论

- **门控『整页跳空』里约 5/6（83%）是良性**（矢量图表/装饰），VLM 金标证实 L2 对矢量混淆的判断成立；
  但**约 1/6（17%）是真误跳**——廉价物理规则确会漏杀答案关键图，与 L2『放松近纯色规则』建议一致。
- **门控保留侧偏安全**：保留的图仅 ~37% 当场证明有用，其余是「宁留勿跳」延迟到消费期路由——
  符合「摄取期高召回、消费期精筛」的设计，非错误。
- 局限：VLM 非完美解题者（部分页 A 也答错→效用测不出，低估两侧）；样本 60、每指标 30，
  比例有较宽置信区间，宜作方向性证据而非精确点估计。self-consistency 3 票降噪但未消除。

### 复现（凭据不入库）

L3 需 VLM 凭据，只经环境变量传入、**绝不入库**（值见 `server-access.local.md` 指向的服务器
`~/.hermes/.env` 的 `MINIMAX_CN_API_KEY`）：

```bash
export MINIMAX_API_KEY=<从服务器 ~/.hermes/.env 取 MINIMAX_CN_API_KEY>
# 可选：MINIMAX_BASE_URL（默认 https://api.minimaxi.com/v1，OpenAI 兼容；
#       注意 /anthropic 端点会静默丢弃 image 块）、MINIMAX_MODEL（默认 MiniMax-M3，多模态）
uv run --with pyarrow python scripts/eval_image_gate.py l3 \
  --snapshot <快照> --cache out/l2-cache.jsonl \
  --n-miss 30 --n-kept 30 --votes 3 --workers 3   # workers>3 易触发 429
```

MiniMax-M3 是 reasoning 模型，脚本已剥 `<think>` 段并给足 `max_tokens`；限流(429)指数退避重试，
硬失败样本**丢弃**而非计为答错（避免污染金标）。产物同时可作 `GateDecision` learned router 的训练标签。

## 与 learned router 的衔接

L2/L3 产出的带标签样本，连同摄取期已落库的 `GateDecision.features`，构成 `LearnedRouterGate`
（SAFE-Cascade 式）的训练集来源。当前评测证明纯规则**召回够用但判别力弱**，正是需要在消费期
用富特征（query 向量、草稿置信度、图类别、OCR 覆盖率）训练路由的动机。
