---
title: "查询模板与归档"
aliases: [queries]
tags: [kind:index, meta:query]
created: 2026-10-26
updated: 2026-10-29
status: published
type: index
domain: general
member: family
confidence: high
---

# 🔍 查询模板与归档

> 高频问题标准化问法，保证检索路径稳定；高价值回答归档到本目录。

## 一、检索模板

| 场景 | 推荐问法（触发最全的检索路径） | 应命中 |
|------|------------------------------|--------|
| 单指标历史 | "self 的空腹血糖历史记录" | `01-family/self/labs/*` + [[wiki/02-clinical/endocrine/topics/_index\|内分泌索引]] |
| 指标判读 | "血脂四项怎么读，参考区间是多少" | [[wiki/02-clinical/screening/topics/lipid-panel]] |
| 异常决策 | "这项偏高要不要去医院" | [[wiki/03-foundation/rules/general/abnormal-result-escalation]] |
| 用药安全 | "这两种药能一起吃吗" | [[wiki/03-foundation/rules/medication/medication-reconciliation]] |
| 年度复盘 | "self 近三年体检对比" | `01-family/self/exams/*` |
| 术语查义 | "HbA1c 是什么" | [[wiki/03-foundation/glossary/labs/hba1c]] |

## 二、归档规范

触发条件（满足任一即归档）：

1. 跨 ≥ 3 个页面综合得出的结论
2. 跨年度趋势分析（≥ 2 次记录）
3. 异常指标的完整处置链路梳理

归档结构：

```markdown
---
title: "{{问题}}"
tags: [kind:meta, meta:query, member:{{member}}]
type: overview
status: published
---
## 答案摘要
## 关键来源          ← 必带报告日期 + 页码
## 可复用信息        ← 下次同类问题直接引用
## 后续更新记录
```

## 三、已有归档

| 日期 | 问题 | 页面 |
|------|------|------|
| 2026-10-29 | 「为什么医生没有开靶向药：HER2 3+」 | [[wiki/04-meta/queries/why-no-anti-her2-dcis\|为什么 HER2 3+ 却没有开靶向药]] |
