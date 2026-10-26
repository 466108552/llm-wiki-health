---
title: "关联关系总览"
aliases: [relationships, 关系图]
tags: [kind:index, meta:relationship]
created: 2026-10-26
updated: 2026-10-26
status: published
type: index
domain: general
member: family
confidence: high
---

# 🔗 关联关系总览

> 跨层关系登记表。新增页面时在此追加一行，保证"任何个人记录都能走到对应的医学解释，任何医学解释都能走回个人记录"。

## 1. 成员 ↔ 记录（01-family 内部）

```mermaid
graph LR
  P[self-profile 档案] --> C[conditions 慢病]
  P --> M[medications 用药]
  P --> E[exams 体检]
  P --> L[labs 化验]
  P --> V[visits 就诊]
  E --> L
  V --> L
  V --> M
  C --> M
```

| 成员 | 档案 | 慢病 | 用药 | 体检 | 化验 | 就诊 |
|------|------|------|------|------|------|------|
| self | [[wiki/01-family/self/profile/self-profile\|✅]] | [[wiki/01-family/self/conditions/_index\|⬜]] | [[wiki/01-family/self/medications/_index\|⬜]] | [[wiki/01-family/self/exams/_index\|⬜]] | [[wiki/01-family/self/labs/_index\|⬜]] | [[wiki/01-family/self/visits/_index\|⬜]] |

## 2. 记录 ↔ 临床主题（01 ↔ 02）

| 个人记录 | 对应临床主题 | 状态 |
|---------|-------------|------|
| self `labs/` 血脂相关 | [[wiki/02-clinical/screening/topics/lipid-panel\|血脂四项判读]] | 🟡 主题页已建，记录待投喂 |
| self `labs/` 血压相关 | [[wiki/02-clinical/cardiometabolic/topics/home-blood-pressure\|家庭血压测量]] | 🟡 同上 |

## 3. 主题 ↔ 底座（02 ↔ 03）

| 临床主题 | 关联术语 | 关联规则 |
|---------|---------|---------|
| [[wiki/02-clinical/screening/topics/lipid-panel\|血脂四项]] | [[wiki/03-foundation/glossary/labs/_index\|化验术语]] | [[wiki/03-foundation/rules/general/abnormal-result-escalation\|异常升级规则]] |
| [[wiki/02-clinical/cardiometabolic/topics/home-blood-pressure\|家庭血压测量]] | [[wiki/03-foundation/glossary/general/bmi\|BMI]] | [[wiki/03-foundation/rules/general/medical-record-provenance\|溯源规则]] |

## 4. 规则 ↔ 全库

| 规则 | 作用点 |
|------|--------|
| [[wiki/03-foundation/rules/general/abnormal-result-escalation\|异常结果升级规则]] | 所有 `labs/` `exams/` 记录页必须引用 |
| [[wiki/03-foundation/rules/general/medical-record-provenance\|医疗资料溯源规则]] | 所有记录页 `source` 字段 + 段落 `^[]` 标记 |
| [[wiki/03-foundation/rules/medication/medication-reconciliation\|用药核对规则]] | 所有 `medications/` 记录页必须引用 |

## 5. 孤立页登记

> 由 `scripts/kb_lint.py` 输出的 `ORPHAN` 清单同步到此，修复后删除行。

| 页面 | 发现日期 | 处理 |
|------|---------|------|
| — | — | — |
