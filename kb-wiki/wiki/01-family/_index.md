---
title: "成员域索引 — 01-family"
tags:
  - "kind:index"
  - "member:family"
created: 2026-10-26
updated: 2026-10-26
status: published
type: index
domain: "general"
member: family
confidence: high
---
# 成员域索引 — 01-family

> 回答"这是谁的记录、什么时候、结果如何"。每个成员一个独立目录，目录名用英文 ID。

## 成员清单

| 成员 | 说明 | 档案 | 体检 | 化验 | 慢病 | 入口 |
|------|------|------|------|------|------|------|
| `self` | 本人 | [[wiki/01-family/self/profile/self-profile\|📋]] | ⬜ | ⬜ | ⬜ | [[wiki/01-family/self/_index\|self]] |
| `spouse` | 配偶 | [[wiki/01-family/spouse/profile/spouse-profile\|📋]] | [[wiki/01-family/spouse/exams/2026-09-26-annual-checkup\|✅ 2026]] | [[wiki/01-family/spouse/labs/_index\|✅ 4 份]] | [[wiki/01-family/spouse/conditions/breast-cancer\|✅ 乳腺癌 IA 期]] · [[wiki/01-family/spouse/conditions/hashimoto-thyroiditis\|✅ 桥本]] | [[wiki/01-family/spouse/_index\|spouse]] |

> 🔴 **spouse 当前处于乳腺癌术后随访期**（2026-10-21 出院，pT1N0M0 IA 期）。随访日历见 [[wiki/02-clinical/women-child/topics/breast-cancer-followup|乳腺癌术后随访]]，下一节点 **2027-01**。

## 记录页统计

| 成员 | 档案 | 慢病 | 用药 | 体检 | 化验 | 就诊 | 合计 |
|------|:----:|:----:|:----:|:----:|:----:|:----:|:----:|
| self | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| spouse | 1 | **2** | 1（药名已现，剂量缺） | 1 | **4** | **3** | **12** |

## 新增成员流程

1. 复制六层结构：`profile/ conditions/ medications/ exams/ labs/ visits/`
2. 每层建 `_index.md`（套 `templates/` 对应模板）
3. 目录名用 `spouse` `child-1` `father` `mother`，**禁止真实姓名**
4. 回填本页"成员清单"与"记录页统计"
5. 在 [[wiki/04-meta/relationships.md|关联关系总览]] 追加一行
