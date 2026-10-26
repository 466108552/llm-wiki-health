---
title: {{规则名称}}
aliases: [{{英文名}}]
tags:
  - "kind:rule"
  - "health:{{domain}}"
  - "member:family"
created: {{YYYY-MM-DD}}
updated: {{YYYY-MM-DD}}
source: {{指南/医院告知/报告}}
status: draft
type: rule
domain: "{{domain}}"
member: family
confidence: medium
contested: false
reviewed_by: ""
---
# {{规则名称}}

> [!WARNING] 红线
> 本规则只定义「什么情况下该找医生、找哪个科室」，**不定义用药与剂量**。药物相关内容一律外链原始处方。

## 业务定义

{{这条规则管什么场景，一句话}}

## 触发条件

| 条件 | 判定方式 | 举例 |
|------|---------|------|
| {{条件1}} | {{看哪个指标/症状}} | {{…}} |
| {{条件2}} | {{…}} | {{…}} |

## 分级与动作

| 级别 | 判定 | 应采取动作 | 时限 |
|------|------|-----------|------|
| 🟢 绿（正常） | {{…}} | 记录归档，按计划复查 | 下一周期 |
| 🟡 黄（关注） | {{…}} | 预约门诊复查 | {{7-14 天}} |
| 🔴 红（紧急） | {{…}} | 立即急诊 / 拨打 120 | 立刻 |

> 🔴 级判定标准以医院告知或急救指南原文为准，登记于 [[wiki/03-foundation/standards/_index|标准出处]]。

## 禁区

- ❌ 自行加减药量
- ❌ 用网络信息替代面诊
- ❌ 延迟红色级别症状的处理

## 关联记录

- [[wiki/01-family/{{member}}/labs/_index]]
- [[wiki/03-foundation/rules/general/abnormal-result-escalation|异常结果升级规则]]
