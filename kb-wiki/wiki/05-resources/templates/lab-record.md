---
title: {{YYYY-MM-DD}} {{指标组合}} 化验记录
aliases: [{{报告简称}}]
tags:
  - "kind:lab"
  - "health:{{domain}}"
  - "member:{{member}}"
  - "year:{{YYYY}}"
created: {{YYYY-MM-DD}}
updated: {{YYYY-MM-DD}}
source: "{{imports/lab-reports/xxx 或 医院+报告号}}"
status: draft
type: lab-record
domain: "{{domain}}"
member: "{{member}}"
confidence: high
---
# {{YYYY-MM-DD}} {{指标组合}} 化验记录

> [!WARNING] 就医声明
> 本页仅为报告结构化摘录。**数值以纸质/电子原件为准**，判读以主诊医生意见为准。

## 元信息

| 项目 | 值 |
|------|-----|
| 成员 | {{member}} |
| 采样日期 | {{YYYY-MM-DD}} |
| 报告日期 | {{YYYY-MM-DD}} |
| 机构 | {{医院 + 科室}} |
| 报告编号 | {{****末4位}} |
| 是否空腹 | {{是/否/未注明}} |
| 原件 | {{[[wiki/05-resources/imports/lab-reports/xxx\|原件]]}} |

## 指标表（数值 + 单位 + 参考区间，缺一不可）

| 指标 | 结果 | 单位 | 参考区间 | 提示 | 来源页 |
|------|------|------|---------|------|--------|
| {{总胆固醇 TC}} | {{5.42}} | {{mmol/L}} | {{3.10–5.20}} | {{偏高 ↑}} | {{P2}} |
| {{…}} | {{…}} | {{…}} | {{…}} | {{正常}} | {{P2}} |

> 提示列只允许：`正常` / `偏高 ↑` / `偏低 ↓` / `报告标注异常` — 不写诊断。
> 参考区间一律**照抄报告单印刷值**，不同实验室不可混用。

## 与上次对比

| 指标 | 上次 ({{YYYY-MM-DD}}) | 本次 | 变化 | 变化幅度 |
|------|----------------------|------|------|---------|
| {{…}} | {{…}} | {{…}} | {{↑/↓/持平}} | {{+x%}} |

## 医生结论（原文摘录，不改写）

> 原文：{{…（保留原措辞，包括"建议…""复查…"）}}

## 我的记录（仅陈述，不诊断）

- {{…}}

## 随访要求

| 事项 | 期限 | 状态 |
|------|------|------|
| {{复查血脂}} | {{YYYY-MM}} | ⬜ |

## 关联页面

- 主题判读：[[wiki/02-clinical/{{domain}}/topics/{{topic}}]]
- 术语：[[wiki/03-foundation/glossary/labs/{{term}}]]
- 升级规则：[[wiki/03-foundation/rules/general/abnormal-result-escalation]]
- 成员化验索引：[[wiki/01-family/{{member}}/labs/_index]]
