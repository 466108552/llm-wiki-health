---
title: {{药品名}} 用药记录
aliases: [{{商品名}}, {{通用名}}]
tags:
  - "kind:medication"
  - "health:medication"
  - "member:{{member}}"
created: {{YYYY-MM-DD}}
updated: {{YYYY-MM-DD}}
source: "{{imports/prescriptions/xxx 或 医嘱}}"
status: draft
type: medication
domain: medication
member: "{{member}}"
confidence: high
---
# {{药品名}} 用药记录

> [!WARNING] 红线
> **本页禁止出现剂量调整建议、停药建议与"可以改吃某药"类结论。** 剂量只允许照抄处方原文，任何变化必须由医生决定。

## 元信息

| 项目 | 值 |
|------|-----|
| 成员 | {{member}} |
| 通用名 | {{…}} |
| 商品名 | {{…}} |
| 剂型规格 | {{…}} |
| 处方医生/科室 | {{…}} |
| 开始日期 | {{YYYY-MM-DD}} |
| 处方原件 | {{[[wiki/05-resources/imports/prescriptions/xxx\|原件]]}} |

## 处方原文（照抄，不改写）

| 项目 | 原文 |
|------|------|
| 用法 | {{…}} |
| 频次 | {{…}} |
| 疗程 | {{…}} |
| 特殊要求 | {{饭前/饭后/避光…}} |

## 用药目的（医生原话）

> 原文：{{…}}

## 疗程与状态

| 阶段 | 时间 | 状态 | 说明 |
|------|------|------|------|
| 开始 | {{YYYY-MM-DD}} | 🟡 服用中 | {{…}} |
| 复诊评估 | {{YYYY-MM-DD}} | ⬜ 待定 | {{…}} |
| 停用 | — | — | 停用须由医生确认后记录 |

## 观察到的不良反应（仅陈述）

| 日期 | 表现 | 处理 | 是否已告知医生 |
|------|------|------|--------------|
| {{…}} | {{…}} | {{…}} | {{是/否}} |

## 相互作用待确认项

| 合并使用的药/保健品 | 已知风险 | 确认状态 |
|--------------------|---------|---------|
| {{…}} | {{…}} | ❓ 待药师/医生确认 |

> ❓ 未确认项禁止凭网络信息自行判断。

## 关联页面

- 成员用药清单：[[wiki/01-family/{{member}}/medications/_index]]
- 用药核对规则：[[wiki/03-foundation/rules/medication/medication-reconciliation]]
- 用药主题：[[wiki/02-clinical/medication/topics/drug-interaction-basics]]
