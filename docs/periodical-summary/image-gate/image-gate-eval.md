# 图片门控无人工标注评测工作总结

阶段：用公开数据集全自动验证摄取期图片门控（`pipeline/image_gate.py` 的 `classify`）初筛效果，
无我方标注。分支 `feat/ext-chunk-tree` 延续，承接 `image-gate-refine`。零契约/迁移变更，
线上摄取行为不变（仅从 `images.py` 抽出纯逻辑，对外导入面不变）。

## 产物清单

| 部分 | 位置 | 内容 |
|---|---|---|
| 纯门控抽离 | `pipeline/image_gate.py`（新） | 从 `images.py` 抽出常量/`ImageFeatures`/`classify`/几何/`_text_overlap`/`_prepare_pixmap`/`_visual_complexity`，新增 `iter_page_images` 逐图迭代器；零 `app.*` 依赖，只用 pymupdf |
| stage 瘦身 | `pipeline/images.py` | 改为复用 `iter_page_images` + 落库；对外仍导出 `stage_images`/`ImageFeatures`/`classify`（测试/管线依赖不变） |
| 评测脚本 | `scripts/eval_image_gate.py`（新） | 直载 `image_gate.py`（绕开 app 包，无需 DB/config）；`l2`/`l3`/`l1`/`l1-pln` 四子命令均已跑；页级弱标签、硬/良性误跳分层、成本节省、阈值扫描、图遮蔽反事实（VLM 金标）、DocLayNet+PubLayNet 逐区域分类、md+json 报告 |
| 回归测试 | `tests/test_eval_image_gate.py`（新，7 例） | 锁死落地坑：字符串化列表解析、evidence 基准拟合判定、误跳分层；新增 PubLayNet 类别映射 + 合成整页 JPEG 逐区域分类（小面积误跳/纹理送 VLM） |
| 评测文档 | `docs/develop/ext-image-gate-eval.md`（新） | L1/L2/L3 方案、弱标签口径、L2 结果与调参建议、复现、局限 |
| 索引/忽略 | `CLAUDE.md`、`workflow.md`、`.gitignore` | 加评测文档索引；`workflow.md` 进行中任务更新为 L2 已跑；`out/` 派生物入 gitignore |

## 关键决策

- **复用即真实**：评测直接 import 线上门控纯函数（`iter_page_images`/`classify`），测的就是摄取期门控，
  不重实现、不漂移。为此把纯逻辑抽成零 `app` 依赖的 `image_gate.py`，脚本按文件路径直载。
- **L2 为主锚点、L3 升级金标、L1/L1b 独立佐证**：L2（MMLongBench-Doc）零云调用给页级弱标签，直击首要指标；
  L3 用 MiniMax-M3（服务器凭据，vision）做**图遮蔽反事实**升级为图效用金标；L1 用 DocLayNet、L1b 用 PubLayNet
  逐区域类别给分类 P/R/F1。四者独立数据、结论一致。
- **L1b 跨域佐证（PubLayNet）**：把 L1 同法搬到科技论文域（PubMed），检验结论是否随域迁移。图片召回从
  DocLayNet 0.478 跃到 0.982（科技论文 figure 大而信息密，不像商务文档满是白底 logo），揭示误跳的**域依赖性**；
  但残余漏判是白底稀疏大表（`dominant≥0.92` 命中近纯色规则）——与 DocLayNet/L2/L3 **同一根因**。取数用
  `hf_hub_download` 单分片 + pyarrow 本地读（流式在抖动网络上会 SSL EOF/客户端关闭，改下载分片更稳）。
- **SlideVQA 换 DocLayNet**：原计划的 SlideVQA 经核验只有整页幻灯图 + QA，**无元素类别标注**、且不匹配
  内嵌图门控；改用 DocLayNet（真实 PDF 页 + 逐区域类别框），才真正落地 L1 的分类指标。
- **硬/良性误跳分层**：visual 页图表常为矢量渲染（无内嵌栅格图），页上仅装饰图被正确跳掉却会被
  页级召回计为「误跳」。故区分「只跳小图=良性/存疑」与「跳掉实心非小图=硬误跳」，硬误跳率才是可信的
  误跳指标（真实召回介于悲观下界与 1−硬误跳率之间）。
- **两个落地坑（已加测试锁定）**：(1) parquet 里 evidence 字段是**字符串化列表**（`'[5]'`），
  `list(str)` 会切成字符；(2) evidence 基准要按**拟合度**判 0/1-based，少数错误的 0 号页会误判——
  本集实测 1-based（早期误判 0-based 导致每页平移一格，已修）。

## 验证结果

- L2 全量（134/135 PDF、1091 题、9391 内嵌图，默认阈值）：**成本节省 0.586**、**硬误跳率 0.087**、
  页级召回下界 0.724；跳过原因 area 84% / solid 16% / text 0%。
- 阈值扫描结论：近纯色规则偏激进——`SOLID_DOMINANT_MIN` 0.92→0.98 使硬误跳 0.087→0.035（−60%）、
  节省仅 −4.4pp；`TEXT_OVERLAP_MIN` 在 born-digital PDF 从不触发；visual/text 页保留率几乎相等
  （0.724≈0.725）→ 规则页级判别力弱，印证「只配高召回初筛」。
- **L3 VLM 金标**（MiniMax-M3，60 页抽样，0 限流丢弃）：门控整页跳空的视觉页中，**5/30（16.7%）
  确认真误跳**、25/30 良性（矢量图表/装饰，遮图不改答案）；保留侧仅 ~37% 当场证明有用（其余「宁留勿跳」）。
  金标印证 L2：多数误跳是矢量混淆，但廉价规则确会漏杀答案关键图（Gestalt 图/数据集地图/坐标轴/扫描签名/地图配色）。
- **L1 DocLayNet 分类**（train 691 页 / 8835 区域）：substantive 图/表（≥5% 页）召回 **0.741**、误跳约 1/4；
  Picture 原始召回仅 0.478 被白底小图标（dominant≈0.96 命中近纯色规则）拉低。precision 0.219 偏低是「把文本区域
  也喂门控」的悲观口径（生产只对内嵌图决策），故以召回为准。独立数据佐证 L2/L3：近纯色/小面积规则是误跳主因。
- **L1b PubLayNet 跨域**（train 700 页 / 5730 区域 / 478 图+表）：needs_vlm 召回 **0.906**、Picture 召回 0.982、
  Table 召回 0.839、precision 1.0（TP=433 FN=45 FP=0）。45 漏判里 41 张是白底稀疏 Table（37 张面积≥5%）、
  全部命中近纯色规则——跨域**独立复现** L1/L2/L3 同一根因。precision 高与 Table 漏判是「白底即跳」一体两面。
- 测试：`uv run pytest apps/api/tests/test_eval_image_gate.py`（7 passed）；
  `test_ext_pipeline.py`+`test_ext_optimize.py`（16 passed，抽离后行为不变）；ruff 干净；无新迁移。
- 服务器：MiniMax-M3 走 `https://api.minimaxi.com/v1`（OpenAI 兼容，vision 已验证；`/anthropic` 端点丢 image）；
  凭据 `MINIMAX_CN_API_KEY` 只经环境变量传入、绝不入库。

## 后续入口

- **落地调参**：把 `SOLID_DOMINANT_MIN`≈0.95–0.98、`SOLID_STD_MAX`≈0.02–0.04 放松，近乎腰斩硬误跳
  （需与团队确认成本预算后改 `image_gate.py` 常量 + 更新单测边界）。
- **L3 扩样**：当前 60 页抽样置信区间较宽，可加大 `--n-miss/--n-kept/--votes`（注意成本/限流 workers≤3）；
  L3 效用标签兼作 `LearnedRouterGate`（SAFE-Cascade 式）训练标签。
- **L1 扩样**：当前用 DocLayNet-small train，可换 `-base`/`-v1.1` 更大样本；precision 口径已说明只作参考。
- **L1b 扩样/换域**：PubLayNet 已跑单分片 700 页，可多跑几个分片或换 `creative-graphic-design/PubLayNet`；
  下一步可再加一个非论文非商务域（如财报 TAT-DQA）看误跳是否仍由近纯色规则主导。
