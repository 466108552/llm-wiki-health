---
title: 页面模板索引
tags: ["kind:index", "meta:schema"]
created: 2026-10-26
updated: 2026-10-26
status: published
type: index
domain: general
member: family
confidence: high
---

# 页面模板索引

> 新建页面**必须**套对应模板。模板中的 `{{占位符}}` 全部替换后才可提交。

## 通用类（5）

| 模板 | 用途 | 落点 |
|------|------|------|
| [[wiki/05-resources/templates/topic\|topic.md]] | 临床主题（判读口径/检查流程） | `02-clinical/{domain}/topics/` |
| [[wiki/05-resources/templates/concept\|concept.md]] | 深概念（机制原理+案例） | `03-foundation/concepts/` |
| [[wiki/05-resources/templates/entity\|entity.md]] | 检查项目/药品实体 | `02-clinical/{domain}/entities/` |
| [[wiki/05-resources/templates/overview\|overview.md]] | 综述/年度复盘 | `04-meta/queries/` 或成员根 |
| [[wiki/05-resources/templates/comparison\|comparison.md]] | 二选一对比 | `03-foundation/comparisons/` |

## 健康专用类（7）

| 模板 | 用途 | 落点 | 强制字段 |
|------|------|------|---------|
| [[wiki/05-resources/templates/member-profile\|member-profile.md]] | 成员档案 | `01-family/{member}/profile/` | 家族史、过敏史 |
| [[wiki/05-resources/templates/lab-record\|lab-record.md]] | 化验记录 | `01-family/{member}/labs/` | 数值+单位+参考区间 |
| [[wiki/05-resources/templates/exam-record\|exam-record.md]] | 年度体检 | `01-family/{member}/exams/` | 总检结论原文 |
| [[wiki/05-resources/templates/medication\|medication.md]] | 单药记录 | `01-family/{member}/medications/` | 处方原文 |
| [[wiki/05-resources/templates/visit-record\|visit-record.md]] | 就诊记录 | `01-family/{member}/visits/` | 医嘱原文 |
| [[wiki/05-resources/templates/glossary\|glossary.md]] | 薄词典术语 | `03-foundation/glossary/{domain}/` | < 300 字 |
| [[wiki/05-resources/templates/rule\|rule.md]] | 复合规则 | `03-foundation/rules/{domain}/` | 分级+禁区 |

## 使用要点

1. **frontmatter 必填**：`title / tags / created / updated / status / type / domain / member / confidence`
2. **记录页必带**：`source`（指向 imports 原件）+ 「元信息」表 + 「关联页面」
3. **数值三件套**：数值 + 单位 + 参考区间，缺一律 `kb_lint.py` 报错
4. **禁止占位符残留**：`{{...}}` 未替换视为未完成，`status` 只能 `draft`

## 关联

- 契约 → [[AGENTS]]
- 标签 → [[wiki/04-meta/kb-tags-guide|标签注册表]]
- 目录规划 → [[schema]]
