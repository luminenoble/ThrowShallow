# EXT 图片门控（ImageGate）设计与调参指南

对应 `module-extraction.md` 优化层的图片门控（"whether-to-see"）。本文说明两道门控关卡、
摄取期规则的度量口径、当前参数与论文的差距、局限与升级路径，作为后续调参与训练
learned router 的工作指导。选型依据见 `docs/compress-opt-docs/essay-reference.md` 第二部分。

## 两道关卡

| 关卡 | 位置 | 时机 | 职责 |
|---|---|---|---|
| 摄取期初筛 | `pipeline/images.py` `stage_images` | 上传摄取时，每张图一次 | 廉价物理信号高召回初筛：明显装饰/冗余 → `skipped`；其余 → `pending` |
| 消费期按需 | `optimize/gate.py` `RuleImageGate.ensure_analyzed` | QA/建图真正需要某图时 | `pending`/首次 `force` 才真调 VLM，结果缓存；`done` 回缓存 |

设计原则（Li & Gai「决策点后移」+ DVI「索引期零 VLM」）：摄取期**绝不**调 VLM，只做
"要不要延迟到消费期看"的初筛；真正的 VLM 调用发生在消费期且按需。每次决策都写
`GateDecision`，既是 Demo 展示"省了多少 VLM 调用"的素材，也是将来训 learned router 的训练集。

## 摄取期规则：特征与阈值

四个物理信号（`ImageFeatures`，全部写入 `GateDecision.features`）：

| 信号 | 含义 | 度量方式（廉价、离线） | 阈值常量 |
|---|---|---|---|
| `area_ratio` | 图面积 / 页面积 | 图 bbox 与页面几何 | `DECOR_AREA_RATIO = 0.03` |
| `text_overlap` | 图区被页面文字层覆盖比 | 页面 `get_text("words")` 单词框与图 bbox 的交叠面积 / 图面积 | `TEXT_OVERLAP_MIN = 0.7` |
| `std_norm` | 缩略图归一化灰度标准差 | 缩略图灰度直方图（步进采样 ≤4096 像素） | `SOLID_STD_MAX = 0.02` |
| `dominant_ratio` | 单一灰度桶占比 | 同上，16 桶取最大桶占比 | `SOLID_DOMINANT_MIN = 0.96` |

判定顺序（命中即返回，`classify`）：

```
area_ratio < 0.03                          → decorative / skipped   （太小）
std_norm ≤ 0.02 或 dominant_ratio ≥ 0.96   → decorative / skipped   （纯色块/接近空白/logo 底）
text_overlap > 0.7                         → text_only / skipped    （图落在正文文字上，冗余）
否则                                        → unknown / pending      （交给消费期按需 VLM）
```

> **近纯色两阈值经 L2 联合扫描收紧**（原 `0.06 / 0.92`）：两条规则在 `classify` 里是 **OR**，
> 单调一条另一条照跳，故 1-D 单参数扫描救不动误跳；同收 `std≤0.02 且 dom≥0.96` 后
> 硬误跳 0.087→**0.014**、页级召回 0.724→**0.796**、成本节省 0.586→0.530。
> 复现见 `ext-image-gate-eval.md` 联合扫描一节（`eval_image_gate.py joint`）。

### 本次「补齐」相对早期基线的两处修正

- **图内文字度量从"按页字符比"改为"按图面积覆盖比"**：早期用 `图区字符数 / 整页字符数`，
  被整页文字量稀释、且未按图归一，语义错位。现改为页面文字层单词框与图 bbox 的
  **面积交叠比**，正确度量"图有多少落在文字上"，且仍只用现成文字层（0 云调用）。
- **补上"纯色/logo"规则**：早期只按面积判装饰，大面积纯色块/logo 底会漏判为 `pending`
  白占一次按需 VLM。现加入缩略图灰度标准差与主色占比两个信号，近纯色/接近空白直接
  判 `decorative`。计算在已有缩略图 pixmap 上做，成本可忽略。

## 局限与失败模式（诚实标注）

- **纯栅格文字截图检测不到**：`text_overlap` 只捕捉"图落在页面文字层上"的冗余。一张
  把文字**烧进像素**的截图（PDF 无对应文字层）此值为 0，不会判 `text_only`。这是
  **高召回失败模式**——不误跳，落到消费期按需 VLM，只是没省下这次调用。要真正识别需
  对图单独跑 OCR 算覆盖率（见升级路径）。
- **扫描页无文字层**：整页是扫描图时页面无 `words`，`text_overlap` 恒为 0；此类页的图
  只能靠面积/纯色规则初筛。
- **logo 非纯色时不保证命中**：白底+小彩色标的 logo，`dominant_ratio`（白）可能达不到 0.92。
  规则只稳妥覆盖"纯色/接近空白/低复杂度"，真正的 logo 语义识别属 learned router 范畴。
- **损坏图**：取图失败时特征降级为 `std_norm=1.0, dominant_ratio=0.0`（视为复杂），
  即宁可 `pending` 也不误跳。

## 当前参数 vs 论文

**结论：架构按论文，具体阈值是 Demo 启发式占位，非论文数值。**

| 参数 | 现值 | 来源 |
|---|---|---|
| decorative 面积门槛 | `< 0.03` | `module-extraction.md` 自定 |
| text_only 覆盖门槛 | `> 0.7` | 自定（论文口径为"图内 OCR 字符占比"，见局限） |
| 近纯色标准差/主色 | `≤ 0.02` / `≥ 0.96` | L2 联合扫描定标（原经验值 `0.06/0.92` 偏激进，是误跳主因） |
| 扫描页判定字符数 | `< 16`（`ocr.py`） | 经验值 |

论文的核心结论恰恰**反对**纯规则做最终决策：SAFE-Cascade 中启发式路由 37.3% vs
learned router 69.1%，规则被明显碾压。因此摄取期规则的定位只能是**高召回初筛 + 攒数据**，
不作最终去留判据；最终"是否值得看"应由 learned router / 期望增益在消费期决定。

## GateDecision 作训练集

| 字段 | 摄取期（images stage） | 消费期（RuleImageGate） |
|---|---|---|
| `query` | `"ingest"` | 触发场景/问题（`reason`） |
| `features` | `area_ratio/text_overlap/std_norm/dominant_ratio/page_no` | `category/vlm_status/force` |
| `decision` | `skipped` / `deferred` | `skipped` / `cached` / `analyzed` |
| `cost_saved` | 1.0（相对无脑全量 VLM 省下的即时调用） | 命中缓存/跳过=1.0，真调=0.0 |

待 QA 链路打通后，消费期应把 SAFE-Cascade 特征集补进 `features`：query 向量、草稿置信度、
图类别、OCR 覆盖率——前两者只在消费期存在，故 learned router 只能装在
`RuleImageGate.ensure_analyzed` 那一层（预留类名 `LearnedRouterGate`），摄取期规则永远是初筛。

## 升级路径

- **`LearnedRouterGate`（SAFE-Cascade 式 RF）**：以消费期富特征训随机森林逐 query 决策是否升级 VLM；
  当前 `GateDecision` 即其训练集来源。
- **反事实双结果标签（Li & Gai）**：同一 (query, 图) 带图/不带图各答一次比对，派生"这张图值不值"的标签，
  Demo 期可低成本采样构造。
- **图内 OCR 覆盖率的真实度量**：对 `pending` 且疑似文字截图的图按需跑一次 OCR 算真实文字占比，
  补上纯栅格截图的识别；仍受成本门控约束，只在高价值场景触发。
- **像素级 logo/装饰分类**：轻量视觉分类器替代纯色启发式。

## 调参与扩展入口

- 阈值常量集中在 `pipeline/image_gate.py` 顶部（`DECOR_AREA_RATIO` 等），改这里即调门控松紧。
- 联合调参用 `python scripts/eval_image_gate.py joint`（复用 L2 缓存、零下载零云调用），
  输出 `SOLID_STD_MAX × SOLID_DOMINANT_MIN` 二维网格 + `(area,std,dom)` 帕累托前沿。
- 加新信号：扩 `ImageFeatures` 字段 + `as_dict()`，在 `stage_images` 计算后传入 `classify`；
  新字段自动进 `GateDecision.features`（JSON 列，无需迁移）。
- 单测锁定规则边界（`tests/test_ext_optimize.py::test_gate_rules`）与端到端行为
  （`tests/test_ext_pipeline.py` 的纯色图/纹理图用例）。
