---
title: "知识地图"
aliases: [wiki-index, 知识地图]
tags: [kind:index, meta:map]
created: 2026-10-26
updated: 2026-10-26
status: published
type: index
domain: general
member: family
confidence: high
---

# 🗺️ 知识地图

> 全库主干路径 + 页面计数。每次整理后由 `scripts/build_index.py` 刷新计数。

## 主干检索路径（按问题类型）

| 你问的是 | 走这条链 |
|---------|---------|
| "我去年体检的 X 指标是多少" | [[wiki/01-family/self/exams/_index\|体检索引]] → 年度体检页 → 指标表 → 原件 |
| "X 指标偏高是什么意思" | [[wiki/02-clinical/screening/topics/lipid-panel\|临床主题页]] → [[wiki/03-foundation/glossary/labs/_index\|术语]] → [[wiki/03-foundation/rules/general/abnormal-result-escalation\|升级规则]] |
| "这个药能不能和那个一起吃" | [[wiki/01-family/self/medications/_index\|用药清单]] → [[wiki/03-foundation/rules/medication/medication-reconciliation\|用药核对规则]] → 药师/医生 |
| "该不该去复查、挂哪个科" | [[wiki/03-foundation/rules/general/abnormal-result-escalation\|异常升级规则]] → 就诊记录 |
| "今年体检怎么安排" | [[wiki/03-foundation/topics/family-health-checkup-loop\|年度体检闭环]] |
| "家里药箱怎么管" | [[wiki/03-foundation/topics/family-medicine-cabinet\|家庭药箱管理]] |

## 分层页面分布

> 机器生成的完整页面清单见 [[wiki/04-meta/_auto-inventory|全库页面清单（自动生成）]]（`python3 scripts/build_index.py` 刷新）。
| 层 | 目录 | 页面数 | 说明 |
|----|------|--------|------|
| 成员域 | `wiki/01-family/` | 9（全为骨架） | self 六层结构 + 档案，记录页待投喂 |
| 临床域 | `wiki/02-clinical/` | 25 | 10 域索引 + 2 主题页（血脂四项、家庭血压） |
| 底座 | `wiki/03-foundation/` | 18 | 3 规则 + 2 术语 + 2 跨域主题 + 各层索引 |
| 元信息 | `wiki/04-meta/` | 6 | 本页 + 关系 + 标签 + 查询 + 自动清单 |
| 资源 | `wiki/05-resources/` | 1 + 13 模板 | imports 待投喂 |

**实内容页（非索引）10 个**：topic 4 · rule 3 · glossary 2 · member-profile 1

## 核心中枢页（枢纽节点）

1. [[wiki/01-family/self/profile/self-profile|self 健康档案]] — 所有个人记录的入口
2. [[wiki/03-foundation/rules/general/abnormal-result-escalation|异常结果升级规则]] — 决定"要不要去医院"
3. [[wiki/03-foundation/rules/general/medical-record-provenance|医疗资料溯源规则]] — 决定"数值可信不可信"
4. [[wiki/04-meta/kb-tags-guide|标签注册表]] — 决定"能不能搜到"
