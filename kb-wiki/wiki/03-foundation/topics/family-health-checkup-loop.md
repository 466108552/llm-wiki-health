---
title: 年度体检闭环
aliases: [family-health-checkup-loop, 体检闭环]
tags: ["kind:topic", "health:general", "member:family"]
created: 2026-10-26
updated: 2026-10-26
source: "家庭健康管理实践流程（流程性知识，不涉医学阈值）"
status: published
type: topic
domain: general
member: family
confidence: high
contested: false
---

# 年度体检闭环

> [!NOTE] 主题概述
> 体检的价值不在"做了"，而在**闭环**：基线 → 报告 → 异常分级 → 复查 → 归档 → 次年对比。缺任何一环，今年的报告明年就查不到了。

## 知识地图

```mermaid
graph LR
    A[体检前准备] --> B[完成体检]
    B --> C[报告入库 imports]
    C --> D[结构化为记录页]
    D --> E[异常分级 绿黄红]
    E --> F[复查/就诊]
    F --> G[归档 + 次年对比]
    G --> A
```

## 六步闭环

| # | 环节 | 具体动作 | 落到哪里 |
|---|------|---------|---------|
| 1 | 体检前 | 列出上一年 🟡🔴 项作为今年重点；确认空腹要求、是否停药（听医嘱） | [[wiki/01-family/self/exams/_index\|体检索引]] |
| 2 | 体检后 | 报告原件（PDF/照片）丢 `imports/inbox/` | `05-resources/imports/` |
| 3 | 结构化 | 按 `templates/exam-record.md` 建页，指标抄全（数值+单位+参考区间） | `01-family/{member}/exams/` |
| 4 | 分级 | 按 [[wiki/03-foundation/rules/general/abnormal-result-escalation\|异常升级规则]] 标绿/黄/红 | 记录页「随访清单」 |
| 5 | 复查 | 黄级预约门诊 → 建 `visits/` 记录 → 检查结果回链 | `01-family/{member}/visits/` |
| 6 | 归档对比 | 本年 vs 上年同指标对比表；跨实验室的变化必须标注机构 | 记录页「与上次对比」 |

## 时间线建议

| 时间 | 动作 |
|------|------|
| 每年 1 月 | 回顾上年报告，列出本年重点复查项 |
| 体检当月 | 报告入库 + 结构化 |
| 报告后 2 周内 | 黄级项完成门诊预约 |
| 每季度 | 用药清单与慢病指标复核 |
| 每年 12 月 | 生成年度健康复盘（`04-meta/queries/`） |

## 常见断点（为什么闭环会失败）

| 断点 | 后果 | 对策 |
|------|------|------|
| 报告只存在手机相册 | 三年后找不到、无法对比 | 立即入库 `imports/checkup-reports/` |
| 只抄异常项不抄正常项 | 无法判断趋势方向 | 全量抄录，正常项也是基线 |
| 抄了数值没抄参考区间 | 换医院后判读错位 | 参考区间必抄 |
| 黄级项没预约 | 拖成红级 | 建"随访清单"待办 |
| 跨实验室数值直接比 | 误判恶化 | 标注机构 + 方法学 |

## 关联页面

- [[wiki/01-family/self/profile/self-profile|self 健康档案]]
- [[wiki/01-family/self/exams/_index|self 体检记录]]
- [[wiki/03-foundation/rules/general/abnormal-result-escalation|异常结果升级规则]]
- [[wiki/03-foundation/rules/general/medical-record-provenance|医疗资料溯源规则]]
- [[wiki/03-foundation/topics/family-medicine-cabinet|家庭药箱管理]]
