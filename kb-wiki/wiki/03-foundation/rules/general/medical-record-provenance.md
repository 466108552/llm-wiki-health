---
title: 医疗资料溯源规则
aliases: [medical-record-provenance, 溯源规则]
tags: ["kind:rule", "health:general", "member:family"]
created: 2026-10-26
updated: 2026-10-26
source: "参照 llm-wiki-dcs/kb-wiki AGENTS.md §4.10 段落级溯源规范移植"
status: published
type: rule
domain: general
member: family
confidence: high
contested: false
reviewed_by: ""
---

# 医疗资料溯源规则

> [!WARNING] 红线
> 没有来源的数值等于没有数值。健康库里的每个数字都必须能在 30 秒内翻到原件那一页。

## 业务定义

规定「哪些内容必须溯源、溯源到什么粒度、溯源缺失如何标记」，保证三年后回看仍能判断「这个结论当时依据的是什么」。

## 触发条件

| 页面类型 | 是否强制溯源 |
|---------|-------------|
| `01-family/**` 记录页（体检/化验/用药/就诊） | ✅ 强制：`source` + 原件链接 + 段落 `^[来源: P页]` |
| `02-clinical/**` 主题页 | ✅ 强制：指南名+版本 或 报告页 |
| `03-foundation/glossary` | 🟡 建议：术语定义来源 |
| `03-foundation/concepts` | ✅ 强制 |
| `04-meta/**` | ⬜ 不需要 |

## 判定与动作

| 级别 | 溯源状态 | 动作 |
|------|---------|------|
| ✅ 合规 | `source` 有值 + 原件可点开 + 数值带页码 | 通过 |
| 🟡 降级 | 有 `source` 但指向口述/记忆 | frontmatter `confidence: low`，正文标 `❓ 待确认` |
| 🔴 阻断 | 无 `source` | `status: draft`，不得升为 published；`kb_lint.py` 报 `MISSING_SOURCE` |

## 三段内容必须分开标注

| 类别 | 标记方式 | 允许改写？ |
|------|---------|-----------|
| 原始报告数值 | 表格 + `^[来源: P页]` | ❌ 数值与单位不得改写，参考区间必须照抄 |
| 医生结论原文 | `> 原文：……` 引用块 | ❌ 不得改写、不得节选扭曲 |
| AI 推断 | `🔄 推测：……` + `confidence: low` | ✅ 允许，但不得含诊断与用药建议 |

## 禁区

- ❌ 把"医生说大概没事"写成"医生确认正常"
- ❌ 把两次不同实验室的数值放进同一趋势表而不标注机构变化
- ❌ 用记忆补全缺失数值

## 关联记录

- [[wiki/03-foundation/rules/general/abnormal-result-escalation|异常结果升级规则]]
- [[wiki/04-meta/kb-tags-guide|标签注册表]]
- [[AGENTS|顶层契约 §4.9]]
