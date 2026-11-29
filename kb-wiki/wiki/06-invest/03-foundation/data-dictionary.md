---
title: "数据字典"
aliases: []
tags: [kind:rule, invest:foundation, meta:schema]
created: 2026-11-29
updated: 2026-11-29
status: published
type: overview
layer: L2/L4
domain: general
member: family
confidence: high
---

# 数据字典

> [!NOTE] 字段级口径：名称、类型、来源、约束，供 LLM 编译时遵循。

| 字段 | 类型 | 来源 | 约束 |
|------|------|------|------|
| 数值 | decimal | 原始资料 | 必带单位/币种 |
| 数据时点 | date | 原始资料 | 必填，≠ 入库日期 |
| 来源 | wikilink | 04-meta/source-registry | 必填，可溯源 |
| 置信度 | enum | 判断者 | ✅确定 / 🔄推测 / ❓待确认 |

## 关联
- [[wiki/06-invest/03-foundation/taxonomy|分类法]] · [[wiki/06-invest/04-meta/source-registry|来源登记]]
