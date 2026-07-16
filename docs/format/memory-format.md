# Memory Format 规范

本项目（ReviewAgent）中，人与多个 agent 共享的「记忆」统一遵循本规范。核心思路：
**一份规则跨工具共用 + 决策独立留档 + 知识增量沉淀**。全部为 markdown、贴着代码、git 可追溯。

---

## 1. 目录结构

```
/AGENTS.md              ← 跨工具规则（唯一真源）
/CLAUDE.md              ← 仅一行 @AGENTS.md（+ Claude 专属补充）
/.memory/
  index.md              ← 知识入口，链接到各主题页
  log.md                ← append-only 流水，每次实质改动追加一条
  decisions/            ← ADR，一决策一文件，如 0001-xxx.md
  knowledge/            ← 主题页（架构 / 坑 / 约定），由流水 consolidate 而来
/docs/format/           ← 本规范所在处
```

三层记忆各管一段，互不重复：

| 层 | 文件 | 回答的问题 | 约束 |
|---|---|---|---|
| 指令层（约束型） | `AGENTS.md` / `CLAUDE.md` | 必须怎么做 / 永远别做 | 精简，80–120 行 |
| 决策层（为什么型） | `.memory/decisions/` | 当初为什么这么定 | 一决策一文件，只追加不改历史 |
| 知识层（可增长型） | `.memory/knowledge/` + `index.md` + `log.md` | 跨 session 积累的项目知识 | 流水先行，定期 consolidate |

---

## 2. 运作规则

所有 agent 必须遵守（这些规则同时写进 `AGENTS.md`）：

1. **开工前**先读 `AGENTS.md` 和 `.memory/index.md`。
2. **每次**实质改动 / 踩坑 / 被人工纠正后，往 `.memory/log.md` 追加一条：`YYYY-MM-DD` + 一句话。
3. **定架构性选择时**写一个 ADR 到 `decisions/`，不改历史、只追加。
4. **定期**（每周或每 20 条 log）做一次 consolidation：把 `log.md` 的散点整理进 `knowledge/` 主题页，更新 `index.md`，归档已消化的流水。
5. **归位**：通用规则沉淀回 `AGENTS.md`（保持精简）；决策进 `decisions/`；细节知识进 `knowledge/`。三者不重复。

---

## 3. 文件条目格式

### 3.1 `log.md`（append-only 流水）

每行一条，最新在底部：

```
- 2026-07-13 [scope] 一句话描述改动 / 踩的坑 / 被纠正的点 (作者)
```

### 3.2 ADR（`decisions/NNNN-title.md`）

编号四位补零、递增；文件名用 kebab-case。模板：

```markdown
# NNNN. <决策标题>

- 状态: 提议 / 采纳 / 废弃 / 被 NNNN 取代
- 日期: YYYY-MM-DD
- 作者: <name>

## Context
背景与要解决的问题。

## Decision
最终选择。

## Consequences
取舍、代价、后续影响。
```

### 3.3 知识主题页（`knowledge/<topic>.md`）

页首一句话摘要，正文按主题写，用 `[[other-topic]]` 交叉链接，页尾留「相关链接」。
`index.md` 为所有主题页维护一个入口列表。

---

## 4. 命名规范

### 4.1 三种分隔符的地盘

| 写法 | 场景 | 例 |
|---|---|---|
| **kebab-case** `-` | URL / 文件系统 / 人读：文档、配置、目录名、skill、agent 资源名 | `memory-format.md` |
| **snake_case** `_` | 会被代码 import 的标识符：Python 模块、数据库表列 | `data_loader.py` |
| **PascalCase** | 组件 / 类文件（跟语言类型走） | `ReviewCard.jsx` |

铁律：文件名尽量**全小写**，避免跨平台大小写冲突；日期一律 ISO `YYYY-MM-DD`；版本用 `v01` 补零。

### 4.2 层次逻辑：从稳定到易变，左 → 右

```
范围/域  →  工作类型  →  模块  →  限定词（作者 / 日期 / 版本）
```

越通用越不变的放左边，越具体越常变的放右边，使文件名天然按范围聚类、按时间排序。

### 4.3 两级分隔符（字段多时）

当一个文件名要塞下多个语义块，用两级区分层次：

- `_` 分隔**逻辑字段**（一个语义块）
- `-` 分隔**字段内部的多个词或并列项**

通用模板：

```
<范围>_<工作类型>_<模块1-模块2-模块3>_<作者>[_日期或版本].<ext>
```

示例（payments 范围、数据清洗、涉及 ingest 与 validate 两模块、作者 lumine）：

```
payments_data-cleaning_ingest-validate_lumine.md
payments_data-cleaning_ingest-validate_lumine_2026-07-13.md
payments_data-cleaning_ingest-validate_lumine_v02.md
```

若为需被 import 的 Python 文件，整体退回全 `_`（`-` 在 Python 中非法）：

```
payments_cleaning_ingest_validate_lumine.py
```

作者放最后（归属限定词，不干扰聚类）。**团队协作、多人改同一模块时**建议把作者从文件名移除、交给 git blame，文件名只留内容维度；作者进文件名仅适合草稿 / 个人产出 / 需并存多版本的场景。

---

## 5. 一句话总结

目录和资源名用 `-`，代码标识符用 `_`，组件/类用 PascalCase；字段间 `_`、字段内 `-` 做两级层次；范围在左、限定词在右、日期用 ISO。记忆分指令 / 决策 / 知识三层，流水先行、定期归并。
