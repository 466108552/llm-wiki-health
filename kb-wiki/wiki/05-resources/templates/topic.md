---
title: {{主题名称}}
aliases:
  - {{英文术语}}
  - {{同义词}}
tags:
  - "kind:topic"
  - "health:{{domain}}"
  - "member:family"
created: {{YYYY-MM-DD}}
updated: {{YYYY-MM-DD}}
source: {{imports/xxx 或 指南名+版本}}
status: draft
type: topic
domain: "{{screening|cardiometabolic|endocrine|digestive|respiratory|musculoskeletal|neuro-mental|medication|ent-ophthalmic-dental|women-child}}"
member: family
confidence: medium
contested: false
reviewed_by: ""
next_review: ""
---
# {{主题名称}}

> [!NOTE] 主题概述
> {{2-3 句话概括：这个主题讲什么指标/疾病，判读关键点是什么，家庭场景下关注什么}}
> ^[{{imports/xxx}} P{{页}}]

> [!WARNING] 就医声明
> 本页为知识整理，不构成诊断依据；异常结果以主诊医生意见为准。

## 知识地图

```mermaid
graph LR
    A[{{核心指标}}] --> B[{{判读维度1}}]
    A --> C[{{判读维度2}}]
    B --> D[{{关联疾病}}]
    C --> E[{{干预方向}}]
```

## 是什么

{{定义 + 生理意义，通俗表述}}

## 参考区间与分级

| 项目 | 单位 | 参考区间 | 偏低含义 | 偏高含义 | 来源 |
|------|------|---------|---------|---------|------|
| {{指标}} | {{单位}} | {{区间}} | {{…}} | {{…}} | {{指南/报告}} |
^[{{imports/xxx}} P{{页}}]

> ⚠️ 不同实验室参考区间可能不同，**一律以报告单印刷区间为准**。

## 什么时候查

- {{适用人群/筛查频率}}

## 结果怎么读（只描述关联，不下诊断）

- **{{指标升高}}** → 常见关联因素：{{…}}；需结合 {{其它指标}} 一起看
- **{{指标降低}}** → 常见关联因素：{{…}}

🔄 推测: {{AI 推断内容，需标注 confidence: low}}

## 常见误区

| 误区 | 实际情况 |
|------|---------|
| {{误区1}} | {{澄清}} |

## 关联页面

- 成员记录：[[wiki/01-family/{{member}}/labs/_index|{{member}} 化验记录]]
- 术语：[[wiki/03-foundation/glossary/{{domain}}/{{term}}]]
- 规则：[[wiki/03-foundation/rules/{{domain}}/{{rule}}]]

## 参考资料

- {{指南全名 + 版本 + 年份，登记到 03-foundation/standards/}}
