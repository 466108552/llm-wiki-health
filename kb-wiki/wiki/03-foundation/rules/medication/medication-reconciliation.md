---
title: 用药核对规则
aliases: [medication-reconciliation, 用药核对]
tags: ["kind:rule", "health:medication", "member:family"]
created: 2026-10-26
updated: 2026-10-26
source: "用药安全通用实践（具体相互作用以药师/说明书为准）"
status: published
type: rule
domain: medication
member: family
confidence: medium
contested: false
reviewed_by: ""
---

# 用药核对规则

> [!WARNING] 红线
> **本库不判断"能不能一起吃"。** 只负责把「所有在用的药 + 保健品」列全，带去给药师或医生判断。

## 业务定义

每次就诊/体检/新增用药时，用同一份清单核对，避免重复用药、漏停药、相互作用未被发现。

## 触发条件

| 场景 | 触发 |
|------|------|
| 新开处方 | ✅ 立即核对 |
| 换科室就诊 | ✅ 主动出示清单 |
| 长期用药满 3 个月 | ✅ 复核 |
| 新增保健品/中成药 | ✅ 必须纳入清单 |
| 住院前 | ✅ 全量清单交护士 |

## 核对四问（只记录，不判断）

| # | 问题 | 记录到 |
|---|------|--------|
| 1 | 现在在吃哪些药（含保健品、中成药、外用药）？ | `01-family/{member}/medications/_index` |
| 2 | 每个药是治什么、谁开的、什么时候开始？ | 单药详情页 `templates/medication.md` |
| 3 | 有没有重复成分（同成分不同商品名）？ | 清单「成分」列比对 |
| 4 | 与新开的药有无已知冲突？ | `❓ 待药师/医生确认`，禁止自行判断结论 |

## 判定与动作

| 级别 | 情况 | 动作 |
|------|------|------|
| 🟢 | 清单完整、无新增 | 季度复核即可 |
| 🟡 | 有 `❓ 待确认` 项 | 下次就诊/购药时咨询药师 |
| 🔴 | 出现不良反应（皮疹、呼吸困难、黑便、意识改变） | 立即停药并就医（停药动作听从医生/急救指导） |

## 禁区

- ❌ 写"建议停药/建议减量/建议换药"
- ❌ 写具体剂量（剂量只允许照抄处方原文，且标注页码）
- ❌ 用网络信息判定相互作用结论

## 关联记录

- [[wiki/01-family/self/medications/_index|self 用药清单]]
- [[wiki/02-clinical/medication/topics/_index|用药主题索引]]
- [[wiki/03-foundation/rules/general/abnormal-result-escalation|异常结果升级规则]]
