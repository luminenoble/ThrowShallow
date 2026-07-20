# 图片门控度量补齐工作总结

阶段：摄取期图片门控的度量修正（对应 `docs/develop/ext-image-gate.md`）。分支 `feat/ext-chunk-tree` 延续。
目标：把"是否调 VLM"的初筛从粗糙启发式补齐为更贴合语义的廉价度量，并建立指导后续调参/训练
learned router 的文档。全程纯 EXT 内部、零云调用增量、零契约/迁移变更。

## 产物清单

| 部分 | 位置 | 内容 |
|---|---|---|
| 度量修正 | `pipeline/images.py` | `ImageFeatures` 四信号；文字冗余从"按页字符比"改为"图区被文字层面积覆盖比"；新增近纯色/接近空白（灰度标准差 + 主色占比）判 decorative |
| 测试 | `tests/test_ext_optimize.py`、`tests/test_ext_pipeline.py` | `classify` 规则边界（面积/纯色/主色/文字覆盖/复杂）；端到端纹理图→pending、大面积纯色图→decorative（颜色规则而非面积触发） |
| 文档 | `docs/develop/ext-image-gate.md` | 两道关卡、特征与阈值表、度量口径、局限与失败模式、参数 vs 论文、GateDecision 训练集、升级路径、调参入口 |

## 关键决策

- **两处补齐**：(1) 图内文字度量改为面积覆盖比（正确度量"图有多少落在文字上"，仍用现成文字层 0 云调用）；(2) 补"纯色/logo"规则（大面积纯色块不再白占按需 VLM），计算在已有缩略图 pixmap 上做，成本可忽略。
- **诚实标注局限**：纯栅格文字截图无文字层 → 检测不到，属高召回失败模式（不误跳、落按需 VLM）；logo 非纯色时不保证命中，真识别归 learned router。
- **参数仍是占位**：阈值均为 Demo 启发式（非论文数值）；文档明确规则只作高召回初筛 + 攒 GateDecision 训练集，最终去留由消费期 learned router / 期望增益决定（SAFE-Cascade 37.3% vs 69.1% 论据）。
- **零契约/迁移**：新特征进 `GateDecision.features`（JSON 列），无需迁移；对外行为不变。

## 验证结果

`uv run pytest apps/api` 47 passed（新增 1，改写 1）；ruff 干净；无新迁移。端到端用例锁定：纹理大图→pending、纯色大图→decorative/skipped 且 `area_ratio > 0.03`（证明由颜色规则而非面积规则触发）。

## 后续入口

- 待 QA 链路打通：消费期 `GateDecision.features` 补 query 向量 / 草稿置信度 → 训 `LearnedRouterGate`
- 反事实双结果标签（带图/不带图各答一次）低成本采样
- 对疑似文字截图按需 OCR 算真实文字覆盖率，补纯栅格截图识别
