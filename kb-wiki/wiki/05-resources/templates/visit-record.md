---
title: {{YYYY-MM-DD}} {{成员}} 就诊记录
aliases: [{{科室}}就诊]
tags:
  - "kind:visit"
  - "health:{{domain}}"
  - "member:{{member}}"
  - "year:{{YYYY}}"
created: {{YYYY-MM-DD}}
updated: {{YYYY-MM-DD}}
source: "{{病历/挂号记录/口述}}"
status: draft
type: visit-record
domain: "{{domain}}"
member: "{{member}}"
confidence: medium
---
# {{YYYY-MM-DD}} {{成员}} 就诊记录

## 元信息

| 项目 | 值 |
|------|-----|
| 成员 | {{member}} |
| 日期 | {{YYYY-MM-DD}} |
| 机构 | {{医院}} |
| 科室 | {{…}} |
| 医生 | {{姓+职称（可脱敏）}} |
| 就诊类型 | 门诊 / 急诊 / 复诊 / 线上 |
| 主诉 | {{…}} |
| 病历原件 | {{[[wiki/05-resources/imports/notes/xxx\|原件]]}} |

## 症状时间线（就诊前）

| 日期 | 症状 | 程度 | 诱因 | 处理 |
|------|------|------|------|------|
| {{…}} | {{…}} | {{轻/中/重}} | {{…}} | {{…}} |

## 医生诊断与处置（原文摘录）

> 诊断原文：{{…}}
> 处置原文：{{…}}
> 医嘱原文：{{…}}

## 开具检查 / 处方

| 类型 | 内容 | 状态 | 关联页 |
|------|------|------|--------|
| 检查 | {{…}} | ⬜ 待做 | {{…}} |
| 处方 | {{药名}} | 🟡 服用中 | [[wiki/01-family/{{member}}/medications/{{slug}}]] |

## 复诊安排

| 事项 | 期限 | 状态 |
|------|------|------|
| {{复诊}} | {{YYYY-MM-DD}} | ⬜ |

## 我的记录（仅陈述，不诊断）

- {{…}}

## 关联页面

- 成员档案：[[wiki/01-family/{{member}}/profile/{{member}}-profile]]
- 相关化验：[[wiki/01-family/{{member}}/labs/_index]]
- 相关主题：[[wiki/02-clinical/{{domain}}/topics/{{topic}}]]
- 就诊索引：[[wiki/01-family/{{member}}/visits/_index]]
