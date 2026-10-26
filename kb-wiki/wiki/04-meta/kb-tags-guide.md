---
title: "标签注册表"
aliases: [kb-tags-guide, 标签规范]
tags: [kind:meta, meta:tag]
created: 2026-10-26
updated: 2026-10-26
status: published
type: overview
domain: general
member: family
confidence: high
---

# 🏷️ 标签注册表

> **先注册后使用**：页面里的每个标签必须在本表登记，否则 `kb_lint.py` 报 `UNREGISTERED_TAG`。
> 标签结构：`{维度}:{具体名}`。每页至少 1 个 `kind:` + 1 个 `health:`/`member:`。

## 1. 类型维度 `kind:`

| 标签 | 适用页面 | 模板 |
|------|---------|------|
| `kind:index` | 各级 `_index.md` | — |
| `kind:topic` | 02-clinical 主题页 | `templates/topic.md` |
| `kind:concept` | 03-foundation 深概念 | `templates/concept.md` |
| `kind:glossary` | 03-foundation 薄词典 | `templates/glossary.md` |
| `kind:rule` | 03-foundation 规则 | `templates/rule.md` |
| `kind:comparison` | 对比页 | `templates/comparison.md` |
| `kind:profile` | 成员档案 | `templates/member-profile.md` |
| `kind:lab` | 化验记录 | `templates/lab-record.md` |
| `kind:exam` | 体检记录 | `templates/exam-record.md` |
| `kind:medication` | 用药记录 | `templates/medication.md` |
| `kind:visit` | 就诊记录 | `templates/visit-record.md` |
| `kind:meta` | 元信息说明页 | — |

## 2. 领域维度 `health:`

| 标签 | 对应目录 |
|------|---------|
| `health:general` | 03-foundation 通用 |
| `health:screening` | 02-clinical/screening |
| `health:cardiometabolic` | 02-clinical/cardiometabolic |
| `health:endocrine` | 02-clinical/endocrine |
| `health:digestive` | 02-clinical/digestive |
| `health:respiratory` | 02-clinical/respiratory |
| `health:musculoskeletal` | 02-clinical/musculoskeletal |
| `health:neuro-mental` | 02-clinical/neuro-mental |
| `health:medication` | 02-clinical/medication |
| `health:ent-ophthalmic-dental` | 02-clinical/ent-ophthalmic-dental |
| `health:women-child` | 02-clinical/women-child |

## 3. 成员维度 `member:`

| 标签 | 说明 |
|------|------|
| `member:self` | 本人 |
| `member:spouse` | 配偶 |
| `member:child-1` | 子女（序号区分） |
| `member:father` | 父 |
| `member:mother` | 母 |
| `member:family` | 跨成员/通用页（默认值） |

## 4. 时间维度 `year:`

`year:YYYY` — 仅用于体检/化验/就诊等**带日期的一次性记录页**，避免用于知识页。

## 5. 元信息维度 `meta:`

| 标签 | 用途 |
|------|------|
| `meta:navigation` | 导航页 |
| `meta:schema` | 结构说明 |
| `meta:map` | 知识地图 |
| `meta:relationship` | 关系总览 |
| `meta:tag` | 标签规范 |
| `meta:query` | 查询模板/归档 |

## 6. 通用标签（兼容 Obsidian）

`entity` `overview` `comparison` `guide` — 保留但优先使用上述带前缀标签。

## 7. 新增标签流程

1. 先在本表追加一行（维度 + 用途 + 模板）
2. 再在页面中使用
3. `kb_lint.py` 会校验：页面标签 ∈ 本表标签集合
