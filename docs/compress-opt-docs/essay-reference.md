# essay-reference：内容压缩 & 图片选择技术参考（工程落地版）

用途：作为 ReviewAgent **工程项目**的技术选型参考，汇总"内容压缩"与"图片选择"两条主线的可用方法、一句话原理、工程用途与文献链接。
说明：已发表工作给会议/期刊；2026 预印本链接按本项目历次调研记录，部分未走完评审（标 †），选型时以官方为准。三篇种子论文本地 PDF 在 `docs/essay_reference_revise-section/`。

---

# 第一部分：内容压缩

目标：在不显著丢信息的前提下，压小送进模型/索引的上下文，降 token 成本与延迟。四条子线：文本硬压缩、文本软压缩、检索式压缩、视觉 token 压缩（+光学压缩）。

## 1.1 文本硬压缩（token 级删减，产物仍是可读文本，可溯源）

| 方法 | 原理 | 工程用途 | 链接 |
|---|---|---|---|
| **LLMLingua** | 预算控制器 + 由粗到细迭代删 token | 给"每页讲义/每节点"分 token 预算的压缩器基座 | https://arxiv.org/abs/2310.05736 |
| **LongLLMLingua** | 问题感知两级压缩 + 文档重排 + 动态压缩率 | query 已知时的强压缩（往年题驱动） | https://arxiv.org/abs/2310.06839 |
| **LLMLingua-2** | GPT-4 蒸馏训小分类器，任务无关压缩 | 讲义正文瘦身默认组件（无需 query） | https://arxiv.org/abs/2403.12968 |
| **Selective Context** | 用小 LM 自信息删低信息量词元 | 最轻量的免训练文本瘦身 | https://arxiv.org/abs/2304.12102 |
| **Prompt Compression Survey**（NAACL 2025） | 硬/软压缩系统分类综述 | 选型时的全景图 | https://github.com/ZongqianLi/Prompt-Compression-Survey |

产物是扁平可读文本 → 适合做"节点内正文压缩"，天然可跳回原页（溯源友好）。

## 1.2 文本软压缩（潜向量/gist，压缩比高但不可读、需改基座）

| 方法 | 原理 | 工程用途 | 链接 |
|---|---|---|---|
| **Gisting** | 把 prompt 压进少量 gist 虚拟 token | 概念源头 | https://arxiv.org/abs/2304.08467 |
| **ICAE** | 上下文自编码器，512→32–128 记忆槽 | "压缩记忆+按需解码"参考 | https://arxiv.org/abs/2307.06945 |
| **500xCompressor**（ACL 2025） | 逐层 KV 值作压缩载体，~480× | 高压缩比上限；**不可溯源** | https://aclanthology.org/2025.acl-long.1219/ |
| **xRAG**（NeurIPS 2024） | 整篇检索文档压成 1 个融合 token | 极端压缩保真讨论 | https://arxiv.org/abs/2405.13792 |

⚠️ 软压缩不可读、不可跳转、需微调基座 → 与"人可读、可溯源"的产物冲突，本项目仅作对比路线，不建议采用。

## 1.3 检索式压缩（RAG 内，先压再进 LLM）

| 方法 | 原理 | 工程用途 | 链接 |
|---|---|---|---|
| **RECOMP**（ICLR 2024） | 抽取式+生成式两种压缩器 | 经典两段式框架 | https://arxiv.org/abs/2310.04408 |
| **CompAct**（EMNLP 2024） | 主动分段压缩，~80× 但多次 LLM 调用 | 反面教材：压缩本身太贵 → 论证"压缩/识别成本必须被门控" | https://arxiv.org/abs/2407.09014 |
| **AttnComp** † | query-文档注意力引导自适应压缩 | 注意力作廉价相关性信号 | https://arxiv.org/abs/2509.17486 |
| **BRIEF-Pro** † | 短到长合成训练通用压缩器 | 多跳压缩器训练法 | https://arxiv.org/abs/2510.13799 |

## 1.4 视觉 token 压缩 / 剪枝（图已进编码器后的图内削减）

| 方法 | 原理 | 工程用途 | 链接 |
|---|---|---|---|
| **FastV**（ECCV 2024） | 第2层后按视觉-文本注意力丢低分 token，免训练 | 图内剪枝开山、即插即用 | https://arxiv.org/abs/2403.06764 |
| **LLaVA-PruMerge** | 自适应 token 合并+保留关键 token | 同类基线 | https://arxiv.org/abs/2403.15388 |
| **VisionZip**（CVPR 2025） | 选主导 token + 合并冗余 token | 图内冗余度量可借为图级特征 | https://arxiv.org/abs/2412.04467 |
| **SparseVLM**（ICML 2025） | 文本 token 当评分员引导视觉稀疏化 | 文本引导视觉去留（token 级的图文冗余） | https://arxiv.org/abs/2410.04417 |
| **EntropyPrune** † | 矩阵熵引导视觉 token 剪枝 | **熵作剪枝信号**，可提到图级门控 | https://arxiv.org/abs/2602.17196 |
| **TrimTokenator-LC**（种子论文） † | 把冗余分解为**图内/图间**两成分，动态 token 预算 + Pareto 选择，长上下文剪 80% | **多图冗余分解 + 预算分配**模板；对应"页内/跨页冗余" | 本地 PDF；arXiv 2512.22748 |
| **Token 压缩综述**（TMLR 2026） † | 多模态 token 压缩系统综述 | 全景分类 + 配套仓库 | https://arxiv.org/abs/2507.20198 · https://github.com/cokeshao/Awesome-Multimodal-Token-Compression |

注：整条 F 线都在"图已进编码器之后"剪枝，**不解决"这张图要不要送 VLM"**——那是第二部分的事。

## 1.5 光学压缩（把文本渲染成图，用视觉 token 承载）

| 方法 | 原理 | 工程用途 | 链接 |
|---|---|---|---|
| **DeepSeek-OCR** † | 长文渲染成图、视觉 token 压缩表示（<10× 时 ~97% 还原） | 反向佐证"图里若只有文本冗余则无需 VLM" | https://arxiv.org/abs/2510.18234 |

---

# 第二部分：图片选择

目标：对每张图/表决定**要不要花 VLM 识别、要不要保留进产物、加哪些、加多少**。六条子线。

## 2.1 是否调用 VLM / 模态升级门控（核心，"whether-to-see"）

| 方法 | 原理 | 工程用途 | 链接 |
|---|---|---|---|
| **Modality Relevance is not Utility**（Li & Gai，种子论文） † | 先便宜答草稿→verifier 看 (query,草稿,证据) 归因缺口模态→只在缺口=图时升级；校准 value-of-escalation router，**阈值规则被证明预算下最优**；反事实双结果标签 | **决策点后移+期望增益门控**的标准模板；相关≠效用（F1 0.87 vs 0.32） | 本地 PDF；arXiv 2607.05438 |
| **SAFE-Cascade**（种子论文，CIKM'26 demo） † | ChartQA 的 post-text routing：OCR 先行缓存→文本 LLM 出临时答→**learned router**（RF）逐 query 决定是否升级 VLM | learned router 特征集直接可抄；启发式 37.3% vs learned 69.1%（规则被碾压） | 本地 PDF；arXiv 2606.19646 |
| **VOILA** † | VoI 框架：检索前按 query 预测所需最低视觉保真度（caption/缩略图/原图） | pre-retrieval 保真度选择基线（Li & Gai 的对手） | https://arxiv.org/abs/2602.03007 |
| **ViRGo** † | 轻量路由器三选一（全局感知/注意力裁剪/patch 检索）——"要不要 zoom" | 推理期视觉路由 | https://arxiv.org/abs/2606.21968 |
| **ICAR** † | 按图像复杂度让 ViT 早退 | 复杂度作视觉计算量门控（编码器内部） | https://arxiv.org/abs/2512.15372 |
| **Index Light, Reason Deep (DVI)** † | 索引期**零 VLM**、推理期才对候选页调 VLM | **摄取期延迟视觉**——最接近"离线一次性"设定 | https://arxiv.org/abs/2602.14162 |
| **Q-Zoom** † | 粗到细感知；标签用"分辨率轨迹上答案一致性"自动派生 | 免人工标注的路由标签构造法 | https://arxiv.org/abs/2604.06912 |
| **Adaptive-RAG**（NAACL 2024） | 按问题复杂度决定检不检索/检几次（纯文本） | "whether-to-X"文本先例 | https://arxiv.org/abs/2403.14403 |

## 2.2 选哪些图 / 证据效用选择（"which"，按效用而非相似度）

| 方法 | 原理 | 工程用途 | 链接 |
|---|---|---|---|
| **MEG-RAG**（SIGIR'26） † | **MEG(d\|x)=S(y\|x,d)−S(y\|x)**：加入证据后对正确答案置信度的变化（近零=冗余、负=干扰）；**训 reranker 预测 MEG**（分类+RankNet），选 top-k | **per-evidence 边际效用 reranker**，直接可用；分布：6.5% 有用/12.9% 有害/80.6% 中性 | https://arxiv.org/abs/2604.24564 |
| **Utility-Oriented Visual Evidence Selection** † | 证据效用=对输出分布的信息增益；training-free 代理估计 | 免训练的效用选择 | https://arxiv.org/abs/2605.13277 |
| **VisRAG 2.0 / EVisRAG** † | 证据引导的多图推理，跨图 grounding | 多图之间选证据的方法侧 | https://arxiv.org/abs/2510.09733 |
| **From Scenes to Elements** † | 多粒度证据检索 for 可验证多模态 RAG | 证据粒度分解到元素级 | https://arxiv.org/abs/2605.15019 |
| **Chain of Evidence** † | 像素级视觉归因的迭代 RAG | 定位到像素（关系/知觉型证据） | https://arxiv.org/abs/2605.01284 |

## 2.3 加多少 / 预算分配（"how many"，集合级）

| 方法 | 原理 | 工程用途 | 链接 |
|---|---|---|---|
| **MAGE-RAG** † | 长文档 agentic：在线证据控制器在**显式预算**下 activate/open/search/prune；针对固定 top-k 缺陷 | **动态预算+跨页增删**，"加多少"最接近 | https://arxiv.org/abs/2606.15906 |
| **AdaGATE** † | 多跳 RAG=token 预算下证据修复：gap 建模+冗余感知打分+fallback | "缺口+冗余感知+预算"的文本版模板 | https://arxiv.org/abs/2605.05245 |
| **TrimTokenator-LC**（种子） † | 全局预算下图间多样性+文本对齐的 Pareto 选择 | 预算分配+多目标选择 | 本地 PDF；arXiv 2512.22748 |

## 2.4 边际价值 / 数据价值理论（标签与打分的数学载体）

| 方法 | 原理 | 工程用途 | 链接 |
|---|---|---|---|
| **Data Shapley / TMC-Shapley**（ICML 2019） | 合作博弈边际贡献；**截断蒙特卡洛**降本 | 边际价值定义 + **关联性引导采样**（关联≈0 截断，保留探索尾巴） | https://proceedings.mlr.press/v97/ghorbani19c/ghorbani19c.pdf |
| **Sample-level Modality Valuation**（CVPR 2024） | 样本级模态价值：某模态对该样本预测的边际增益 | "这张图值不值"的模态粒度形式化 | https://arxiv.org/abs/2402.05930 |
| **MI-Pruner** † | 视觉-文本交互前直接算跨模态互信息作剪枝信号，非侵入 | "图相对正文的边际信息"可计算载体（提到整图级） | https://arxiv.org/abs/2604.03072 |

## 2.5 选图进人读产物（多模态摘要，"保留"决策的任务家族）

| 方法 | 原理 | 工程用途 | 链接 |
|---|---|---|---|
| **MSMO**（EMNLP 2018） | 生成文本摘要同时**选最相关图**进人读输出；MMAE 评测 | "选图进产物"任务源头 | https://aclanthology.org/D18-1448/ |
| **MULSUM**（EACL 2026） | Vis-Aligner + **多样性感知选图**；人评多样性选图 +13% | **保留决策的人评协议**可借 | https://aclanthology.org/2026.eacl-long.16/ |
| **Visual Summary Identification**（Frontiers 2021） | 自监督识别全文**总结图**（图注↔摘要相似度） | 组织型/总结图检测（"保留价值高但冗余"那类） | https://www.ncbi.nlm.nih.gov/pmc/articles/PMC8418328/ |

## 2.6 图文冗余/互补（廉价相关性信号，注意 ≠ 效用）

| 方法 | 原理 | 工程用途 | 链接 |
|---|---|---|---|
| **CIEA**（ACL 2025） | 检索中显式抽取并对齐图相对文本的**互补信息** | "图=冗余+互补"可操作化的顶会正例 | https://aclanthology.org/2025.acl-long.1073/ |
| **CoMM**（ICLR 2025） | PID 对比学习分离冗余/独有/协同 | 冗余/协同信息的落地实现 | https://openreview.net/pdf?id=Pe3AxLq6Wf |

---

# 第三部分：可用数据集（图/表/课件/思维导图）

| 数据集 | 内容 | 对本项目用途 | 链接 |
|---|---|---|---|
| **DiagramBank**（2026） † | 89k 示意图 + 多粒度上下文（标题/摘要/图注/正文引用） | **按内容跨资料检索示意图**直接可用 | https://arxiv.org/abs/2604.20857 |
| **MindBench**（2024） | 思维导图结构识别/解析（1万+真实+合成） | 产物输出格式 + 结构评测指标 | https://arxiv.org/abs/2407.02842 |
| **AI2D** | 4,903 中小学科学示意图 + 15k 选择题 | 示意图理解/QA 测试（教育域） | https://arxiv.org/abs/1603.07396 |
| **SlideVQA**（AAAI 2023） | 2.6k 套幻灯片、52k 页、9 类区域框、跨页 | **课件场景 testbed**，可派生识别效用标签 | https://arxiv.org/abs/2301.04883 |
| **MMLongBench-Doc**（NeurIPS 2024 D&B） | 130 份长 PDF、1062 题、**证据模态标注** | 派生"图片必要性"弱标签最佳底料 | https://proceedings.neurips.cc/paper_files/paper/2024/file/ae0e43289bffea0c1fa34633fc608e92-Paper-Datasets_and_Benchmarks_Track.pdf |
| **MSMO / MULSUM** | 多模态摘要选图 | 保留决策评测 + 人评协议 | 见 2.5 |

---

# 工程落地一句话小结

管线可分四段：**① 全量 OCR（缓存，等效正文）→ ② 文本压缩（LLMLingua-2 无 query / LongLLMLingua 有往年题）→ ③ 图片门控（是否调 VLM：Li & Gai 期望增益 + SAFE-Cascade learned router；先用物理信号/复杂度做高召回初筛）→ ④ 图片选择与保留（识别用 MEG-RAG 式边际效用；保留进人读产物用 MSMO/MULSUM 式选图 + 总结图检测；预算分配用 MAGE-RAG/Shapley）。** 关联性只用于初筛与采样调度降本，最终去留由效用/价值决定。
