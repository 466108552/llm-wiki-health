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
| "某人去年体检的 X 指标是多少" | [[wiki/01-family/_index\|成员索引]] → 年度体检页 → 指标表 → 原件 |
| "X 指标偏高是什么意思" | [[wiki/02-clinical/screening/topics/lipid-panel\|临床主题页]] → [[wiki/03-foundation/glossary/labs/_index\|术语]] → [[wiki/03-foundation/rules/general/abnormal-result-escalation\|升级规则]] |
| "这个指标这几年的走势" | [[wiki/01-family/spouse/labs/_index\|化验趋势页]] → 逐指标时间序列 → 差异出处 |
| **"乳腺这个分级/分期是什么意思"** | [[wiki/03-foundation/glossary/general/birads\|BI-RADS]] → [[wiki/02-clinical/women-child/topics/breast-cancer-staging\|分期与病理]] → [[wiki/01-family/spouse/conditions/breast-cancer\|个人病程]] |
| **"下次复查什么时候、查什么"** | [[wiki/02-clinical/women-child/topics/breast-cancer-followup\|术后随访日历]] → [[wiki/01-family/spouse/visits/_index\|就诊索引]] |
| **"接下来该做什么治疗 / 本周要办什么"** | [[wiki/01-family/spouse/conditions/breast-cancer-care-plan\|治疗与随访计划]] → 待落实 4 项 → 问医生清单 → [[wiki/02-clinical/women-child/topics/breast-cancer-adjuvant-treatment\|辅助治疗决策要素]] |
| **"现在在吃什么药 / 方案到底是什么"** | [[wiki/01-family/spouse/medications/_index\|用药清单]] → [[wiki/01-family/spouse/conditions/breast-cancer-care-plan\|计划页 §一 医生原文]] → [[wiki/01-family/spouse/visits/2026-10-26-postop-visit\|方案出处门诊]] |
| **"病理报告怎么看 / 免疫组化什么意思"** | [[wiki/01-family/spouse/labs/2026-10-16-breast-pathology\|病理记录页]] → [[wiki/02-clinical/women-child/topics/breast-cancer-staging\|分期判读]] → [[wiki/03-foundation/standards/_index\|判定阈值出处]] |
| **"这个化验结果和病史对不上"** | [[wiki/01-family/spouse/conditions/breast-cancer\|慢病页 §四 口径陷阱]] → [[wiki/01-family/spouse/labs/2026-09-29-preop-serology\|对应化验页]] |
| "这个药能不能和那个一起吃" | [[wiki/01-family/spouse/medications/_index\|用药清单]] → [[wiki/03-foundation/rules/medication/medication-reconciliation\|用药核对规则]] → 药师/医生 |
| "该不该去复查、挂哪个科" | [[wiki/03-foundation/rules/general/abnormal-result-escalation\|异常升级规则]] → 就诊记录 |
| "这个分级 / 这个数值可信不可信" | [[wiki/03-foundation/standards/_index\|标准出处]] → 报告单印刷区间 |
| "今年体检怎么安排" | [[wiki/03-foundation/topics/family-health-checkup-loop\|年度体检闭环]] |
| "家里药箱怎么管" | [[wiki/03-foundation/topics/family-medicine-cabinet\|家庭药箱管理]] |

## 分层页面分布

> 机器生成的完整页面清单见 [[wiki/04-meta/_auto-inventory|全库页面清单（自动生成）]]（`python3 scripts/build_index.py` 刷新）。

| 层 | 目录 | md 页面数 | 说明 |
|----|------|:--------:|------|
| 成员域 | `wiki/01-family/` | 31 | 索引 15 + **实体记录页 16**（2 档案 / 3 慢病含计划 / 1 体检 / 6 化验含 2 份病理 / 4 就诊） |
| 临床域 | `wiki/02-clinical/` | 30 | 索引 23 + **主题页 7**（血脂四项、家庭血压、甲状腺功能、乙肝两对半、乳腺癌分期、乳腺癌随访、辅助治疗决策） |
| 底座 | `wiki/03-foundation/` | 22 | 索引 11 + **实体 11**（6 术语 + 3 规则 + 2 跨域主题） |
| 元信息 | `wiki/04-meta/` | 6 | 本页 + 关系 + 标签 + 查询目录 + 自动清单 + 域索引 |
| 资源 | `wiki/05-resources/` | 15 | 12 模板 + 模板索引 + imports README + 域索引 |

**统计口径**（104 个 md）：
- `_index.md` 骨架 55 个 · 模板 12 个 · imports 说明 1 个 · 自动清单 1 个 · 实体页 35 个
- 按 type（`build_index.py` 原样输出，合计 90 = lint 口径）：index 55 · topic 9 · glossary 6 · **lab-record 6** · overview 4 · **visit-record 4** · rule 3 · member-profile 2 · exam-record 1
- `kb_lint` 口径 **90 页 / error 0 / warn 0**；`build_index` md5 双跑幂等

## 数据密度（覆盖度自检）

| 成员 | 档案 | 慢病 | 用药 | 体检 | 化验 | 就诊 | 原始素材 |
|------|:----:|:----:|:----:|:----:|:----:|:----:|:--------:|
| self | ✅ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | 0 |
| spouse | ✅ | ✅ **3**（含治疗计划） | 🟢 **2**（优甲乐 + 托瑞米芬） | ✅ 1 | ✅ **6**（含 2 份病理） | ✅ **4** | **20 份**（2 PDF + 18 图片） |

> spouse 的 20 份原件分布：体检 PDF 1 + 甲功 PDF 1 + 输血前图片 1 + 钼靶/超声图片 2 + 出院小结图片 8 + **病理图片 3**（含 1 张早期屏幕拍照）+ **门诊病历图片 4**（p47–p50）。

## 核心中枢页（枢纽节点）

1. 🔴 [[wiki/01-family/spouse/conditions/breast-cancer-care-plan|后续治疗与随访计划]] — **当前第一入口**：本周待办 / 待医生定 8 项 / 问医生 14 问 / 就诊一页纸
2. [[wiki/01-family/spouse/conditions/breast-cancer|右乳腺癌（spouse）]] — 病程链 + 分期 + 口径陷阱 + 缺口清单
3. [[wiki/01-family/spouse/labs/2026-10-16-breast-pathology|石蜡病理 N26-15992]] — **分型落地页**：DCIS + <1mm 微小浸润 + 免疫组化三限定词
   - 姊妹报告 → [[wiki/01-family/spouse/labs/2026-10-23-slnb-pathology|前哨淋巴结 N26-16480（0/6）]]
   - 方案落地 → [[wiki/01-family/spouse/visits/2026-10-26-postop-visit|2026-10 术后门诊（定方案 + 开药）]]
4. [[wiki/02-clinical/women-child/topics/breast-cancer-adjuvant-treatment|辅助治疗决策要素]] — 三条治疗轴 + 分型分叉表 + 本例落点
5. [[wiki/02-clinical/women-child/topics/breast-cancer-followup|乳腺癌术后随访]] — **可执行日历**：8 个季度节点 + 启动条件筛选
6. [[wiki/01-family/spouse/labs/_index|spouse 化验趋势]] — 趋势中枢，跨报告指标时间序列（含「不同采血日不能当趋势」的告警）
7. [[wiki/01-family/spouse/profile/spouse-profile|spouse 健康档案]] — 成员记录总入口
8. [[wiki/03-foundation/rules/general/abnormal-result-escalation|异常结果升级规则]] — 决定"要不要去医院"
9. [[wiki/03-foundation/rules/general/medical-record-provenance|医疗资料溯源规则]] — 决定"数值可信不可信"
10. [[wiki/03-foundation/standards/_index|标准与阈值出处]] — 决定"参考区间以谁为准"
11. [[wiki/04-meta/kb-tags-guide|标签注册表]] — 决定"能不能搜到"
