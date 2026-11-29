---
title: "缠论域契约"
aliases: [chan-agents, 缠论域契约]
tags: [kind:index, chan:rule, meta:schema]
created: 2026-11-29
updated: 2026-11-29
status: published
type: index
domain: chan
member: family
confidence: high
---

# AGENTS.md — 缠论域契约（10-chan）

> **本文件是 LLM 维护 06-invest/10-chan 缠论域的执行手册。**
> 与投资域主契约的关系：本文件是 `06-invest/AGENTS.md` 的**子契约**；缠论域内以本文件为准，且**不得与 R4 冲突**——
> 通过「只做复盘记录、不参与判断」的定位实现共存。定位声明见 [[wiki/06-invest/10-chan/00-principles|00-principles]]。

---

## 一、定位与 R5 红线

| 项目 | 内容 |
|------|------|
| **域主题** | 缠论价格结构（分型/笔/线段/中枢/背驰/类买卖点）的**复盘记录** |
| **所在位置** | `wiki/06-invest/10-chan/`，投资域下的技术面子域 |
| **总原则** | **只记录已发生的价格结构，供事后复盘；不预测、不决策、不改价值锚点** |

| # | 红线 | 说明 |
|---|------|------|
| **R5.1** | **只记录已发生** | 只登记"某时出现某结构"，禁止推断未来方向、禁止预测价格 |
| **R5.2** | **不参与判断** | 缠论结论禁止回写 `02-assets` 锚点、`00-dashboard` 判断、`08-reviews` 决策复盘 |
| **R5.3** | **不输出操作** | 禁止买卖建议、目标价、仓位指令；"买点/卖点"仅作**结构名称**使用 |
| **R5.4** | **技术面与基本面隔离** | 两域互链但不混写；同公司内容基本面归 02、结构记录归 10 |
| **R5.5** | **数值三件套** | 价格/区间数值必须带单位 + 数据时点（继承投资域 R3） |

> **与 R4 的关系**：投资域 R4「不追股价波动」约束的是**价值判断**。本域不产生价值判断，只做结构记录，
> 因而不违反 R4；一旦缠论内容开始影响判断或给出操作 → 同时违反 R4 + R5，必须拦截。

---

## 二、目录结构与角色

```
10-chan/
├── AGENTS.md           本契约（R5 红线）
├── 00-principles.md    定位声明：为何只做复盘、与基本面域的关系
├── 00-three-systems.md 缠论三面框架 + 乘法原则（认知文档，非决策引擎）
│                       └─ 人事/财报归基本面判断链；技术面/比价守 R5
├── 01-concepts/        核心概念页【L2/L4 知识，只定义识别口径】
│   ├── _index.md
│   ├── fractal.md        分型
│   ├── stroke.md         笔
│   ├── segment.md        线段
│   ├── pivot.md          中枢
│   ├── divergence.md     背驰
│   └── buy-sell-points.md 三类买卖点（结构名称，非操作信号）
├── 02-tracking/        个股缠论追踪【L5 结构记录，每股一页】
│   ├── _index.md
│   └── {代码}-{中文名}.md
├── 03-reviews/         技术面复盘【L5，只回看识别准确性】
│   ├── _index.md
│   └── YYYY-MM.md
└── 04-templates/       模板【LLM 编译时遵循】
    ├── _index.md
    ├── concept.md  tracking.md  review.md
```

### 2.1 域职责

| 目录 | 回答什么 | 铁律 |
|------|---------|------|
| 01-concepts | 这个概念怎么识别 | 只写定义与口径，**不写操作含义** |
| 02-tracking | 这只股出现过什么结构 | 只登记已发生，不推断未来 |
| 03-reviews | 本月记录是否准确 | 不记盈亏、不评价决策 |

---

## 三、读写规则

| 规则 | 说明 |
|------|------|
| **模板先行** | 新建页套 `04-templates/` 对应模板 |
| **数值三件套** | 价格/区间带单位 + 数据时点（R3/R5.5） |
| **级别必填** | 分型/笔/中枢必须写明 K 线级别（日线/30m/5m） |
| **事后回填** | 结构是否被否定，在复盘时回填，禁止事前预判 |
| **禁止回写** | 本域任何内容不得写入基本面域（R5.2） |
| **日志必录** | 操作后向库根 `shturl` 追加 |

---

## 四、Frontmatter 规范

```yaml
---
title: "页面标题"
tags: [kind:xxx, chan:xxx]
created: YYYY-MM-DD
updated: YYYY-MM-DD
status: draft | published
type: rule | topic | overview | index
layer: L2/L4 | L5
domain: chan
member: family
confidence: high | medium | low
---
```

> `chan:` 维度标签须在 [[wiki/06-invest/04-meta/tag-registry|标签注册表]] 先注册。
> `state:skeleton` 标记骨架页，豁免断链与孤立检查。

---

## 五、与基本面域的隔离清单

| 允许 | 禁止 |
|------|------|
| 缠论追踪页链接到基本面标的页 | 在基本面标的页写缠论结论 |
| 复盘时对照"当时基本面判断" | 用结构记录推翻/修改价值锚点 |
| 引用 timestamp 与价格数据 | 输出买卖建议 / 目标价 / 仓位 |

> 冲突判定：既像结构判断又像操作建议 → 按 R5 拦截，不入库。

---

## 六、关联
- 三面框架 → [[wiki/06-invest/10-chan/00-three-systems|00-three-systems]]
- 定位声明 → [[wiki/06-invest/10-chan/00-principles|00-principles]]
- 域入口 → [[wiki/06-invest/10-chan/_index|缠论域索引]]
- 投资域主契约 → [[wiki/06-invest/AGENTS|AGENTS]]
- 基本面标的 → [[wiki/06-invest/02-assets/_index|标的域]]
