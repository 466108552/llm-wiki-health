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
| spouse | [[wiki/01-family/spouse/profile/spouse-profile\|✅]] | [[wiki/01-family/spouse/conditions/breast-cancer\|✅ 乳腺癌（治疗中）]] · [[wiki/01-family/spouse/conditions/hashimoto-thyroiditis\|✅ 桥本]] | [[wiki/01-family/spouse/medications/_index\|🟢 优甲乐（剂量缺）+ 托瑞米芬（全）]] | [[wiki/01-family/spouse/exams/2026-09-26-annual-checkup\|✅ 2026]] | [[wiki/01-family/spouse/labs/_index\|✅ 6 份（含 2 份病理）]] | [[wiki/01-family/spouse/visits/_index\|✅ 4 次]] |

### spouse 内部事实链（真实生效的链路）

```
spouse-profile ──┬─→ conditions/breast-cancer ──┬─→ conditions/breast-cancer-care-plan（执行计划·方案已定）
                 │                             ├─→ visits/2026-09-29-breast-clinic
                 │                             ├─→ visits/2026-10-09-breast-surgery-admission ──→ labs/2026-10-09-admission-panel
                 │                             ├─→ labs/2026-10-16-breast-pathology（N26-15992 石蜡+免疫组化）
                 │                             ├─→ visits/2026-10-19-slnb-admission ──────────→ labs/2026-10-19-preop-panel
                 │                             ├─→ labs/2026-10-23-slnb-pathology（N26-16480 前哨 0/6）
                 │                             ├─→ visits/2026-10-26-postop-visit（定方案 + 开药）
                 │                             └─→ labs/2026-09-29-preop-serology（HBsAg 矛盾项）
                 ├─→ conditions/hashimoto-thyroiditis ──→ labs/2026-01-13-thyroid-panel
                 ├─→ exams/2026-09-26-annual-checkup ──→ labs/_index（趋势中枢）
                 └─→ medications/_index（优甲乐剂量缺；托瑞米芬 60mg qd 完整）
```

> **乳腺链是本库目前唯一一条「发现 → 门诊 → 手术 → 病理（冰冻+石蜡+淋巴结）→ 分期 → 治疗方案 → 处方 → 随访日历」全通的链路**，可作为其它病种的模板。
> 2026-10-27 补齐的三环：**labs/2026-10-23-slnb-pathology**（pN0 最终确认）、**visits/2026-10-26-postop-visit**（方案落地）、**conditions/breast-cancer-care-plan**（执行化）。至此这条链不再有"等某份报告"的空洞。
> 2026-10-26 补齐的关键一环是 **labs/2026-10-16-breast-pathology**——在此之前，「分期」有结论但「分型」空白，整条链只能停在"已手术"。

## 2. 记录 ↔ 临床主题（01 ↔ 02）

| 个人记录 | 对应临床主题 | 状态 |
|---------|-------------|------|
| self `labs/` 血脂相关 | [[wiki/02-clinical/screening/topics/lipid-panel\|血脂四项判读]] | 🟡 主题页已建，记录待投喂 |
| self `labs/` 血压相关 | [[wiki/02-clinical/cardiometabolic/topics/home-blood-pressure\|家庭血压测量]] | 🟡 同上 |
| spouse `labs/` 甲功 | [[wiki/02-clinical/endocrine/topics/thyroid-function\|甲状腺功能判读]] | ✅ 双向已通 |
| spouse `exams/` 血脂 | [[wiki/02-clinical/screening/topics/lipid-panel\|血脂四项判读]] | ✅ 双向已通 |
| spouse `exams/` 乳腺超声 | [[wiki/03-foundation/glossary/general/birads\|BI-RADS 分级]] | ✅ 双向已通（术语页承载，未建独立主题页——单源） |
| **spouse `conditions/breast-cancer`** | [[wiki/02-clinical/women-child/topics/breast-cancer-staging\|乳腺癌分期与病理判读]] | ✅ **双向已通**（2026-10-26 新建） |
| **spouse `conditions/breast-cancer`** | [[wiki/02-clinical/women-child/topics/breast-cancer-followup\|乳腺癌术后随访]] | ✅ **双向已通**（随访日历源出住院 #2 P4） |
| **spouse `labs/2026-09-29-preop-serology`** | [[wiki/02-clinical/digestive/topics/hepatitis-b-serology\|乙肝两对半判读]] | ✅ **双向已通**（竞争法阴性方向陷阱） |
| **spouse `labs/2026-10-16-breast-pathology`** | [[wiki/02-clinical/women-child/topics/breast-cancer-staging\|乳腺癌分期与病理判读]] | ✅ **双向已通**（补全 §八 本地实例的空缺） |
| **spouse `labs/2026-10-16-breast-pathology`** | [[wiki/02-clinical/women-child/topics/breast-cancer-adjuvant-treatment\|辅助治疗决策要素]] | ✅ **双向已通**（本页存在的直接原因就是缺分型） |
| **spouse `conditions/breast-cancer-care-plan`** | [[wiki/02-clinical/women-child/topics/breast-cancer-followup\|乳腺癌术后随访]] | ✅ **双向已通**（计划页给节点，日历页给频次） |
| **spouse `labs/2026-10-23-slnb-pathology`** | [[wiki/02-clinical/women-child/topics/breast-cancer-staging\|乳腺癌分期与病理判读]] | ✅ **双向已通**（pN0 的最终石蜡依据） |
| **spouse `visits/2026-10-26-postop-visit`** | [[wiki/02-clinical/women-child/topics/breast-cancer-adjuvant-treatment\|辅助治疗决策要素]] | ✅ **双向已通**（方案落点 ↔ 决策结构；知识页的"分叉表"在此得到实证） |

## 3. 主题 ↔ 底座（02 ↔ 03）

| 临床主题 | 关联术语 | 关联规则 |
|---------|---------|---------|
| [[wiki/02-clinical/screening/topics/lipid-panel\|血脂四项]] | [[wiki/03-foundation/glossary/labs/_index\|化验术语]] | [[wiki/03-foundation/rules/general/abnormal-result-escalation\|异常升级规则]] |
| [[wiki/02-clinical/cardiometabolic/topics/home-blood-pressure\|家庭血压测量]] | [[wiki/03-foundation/glossary/general/bmi\|BMI]] | [[wiki/03-foundation/rules/general/medical-record-provenance\|溯源规则]] |
| [[wiki/02-clinical/endocrine/topics/thyroid-function\|甲状腺功能判读]] | [[wiki/03-foundation/glossary/general/birads\|BI-RADS]]（同类分级体系对照） | [[wiki/03-foundation/standards/_index\|标准出处]]（C-TIRADS 登记） |
| [[wiki/02-clinical/women-child/topics/breast-cancer-staging\|乳腺癌分期与病理]] | [[wiki/03-foundation/glossary/general/tnm-staging\|TNM 分期]] · [[wiki/03-foundation/glossary/general/sentinel-lymph-node-biopsy\|前哨淋巴结活检]] · [[wiki/03-foundation/glossary/general/atypical-ductal-hyperplasia\|不典型导管增生]] | [[wiki/03-foundation/standards/_index\|标准出处]]（AJCC 第 8 版 + 抗癌协会指南待补版次） |
| [[wiki/02-clinical/women-child/topics/breast-cancer-followup\|乳腺癌术后随访]] | — | [[wiki/03-foundation/rules/general/abnormal-result-escalation\|异常升级规则]]（急诊级症状不走随访） |
| [[wiki/02-clinical/digestive/topics/hepatitis-b-serology\|乙肝两对半判读]] | — | [[wiki/03-foundation/standards/_index\|标准出处]]（乙肝指南版次待补） |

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
