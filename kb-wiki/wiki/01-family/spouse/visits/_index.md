---
title: "spouse 就诊索引"
aliases: [spouse visits, 就诊记录]
tags: ["kind:index", "member:spouse"]
created: 2026-10-26
updated: 2026-10-26
status: published
type: index
domain: general
member: spouse
confidence: high
---

# 🏥 spouse 就诊索引

> 门诊、住院、复诊、症状日志。体检与化验本身不进本层，只登记**主动就医**行为。

## 一、就诊清单

| 日期 | 类型 | 科室 | 机构 | 主诉/目的 | 记录页 |
|------|------|------|------|----------|--------|
| 2026-01-13 | 门诊 | 内分泌科 | 仁济医院（南院） | 甲功复查（TSH+FT3+FT4） | 仅有化验单，无门诊病历 → ❓ 待补 |
| 2026-09-29 | 门诊 | 乳腺科 | 国妇婴（奉贤） | 右乳房肿块（钼靶 + 超声 + 输血前化验） | [[wiki/01-family/spouse/visits/2026-09-29-breast-clinic\|✅ 详情]] |
| 2026-10-09 → 10-13 | 住院手术 | 奉贤乳腺科 | 国妇婴（奉贤） | 右乳房象限切除术（术中冰冻） | [[wiki/01-family/spouse/visits/2026-10-09-breast-surgery-admission\|✅ 详情]] |
| 2026-10-19 → 10-21 | 住院手术 | 奉贤乳腺科 | 国妇婴（奉贤） | 右腋下前哨淋巴结活检（0/6） | [[wiki/01-family/spouse/visits/2026-10-19-slnb-admission\|✅ 详情]] |
| **2026-10 下旬**（日期待核，约 10-26） | 门诊 | 奉贤乳腺科 | 国妇婴（奉贤） | **看切口 + 定方案 + 开药**：切口对合可；方案＝放疗+内分泌 5 年；处方托瑞米芬 | [[wiki/01-family/spouse/visits/2026-10-26-postop-visit\|✅ 详情]] |

> 就诊密度说明：2026-09-29 至 2026-10 下旬约一个月内完成 **2 次门诊 + 2 次住院手术**，是本成员就诊最密集的时段，也是本库目前证据最完整的时段。
> 🔑 **2026-10 下旬那次门诊是全程转折点**：出院医嘱要求的"看切口"与"拿病理定方案"在同一诊次完成，并当场开药——此前所有"待方案确定"的悬置由此落地。

## 二、下一次就诊（随访驱动）

| 事项 | 科室 | 时间窗 | 优先级 | 状态 |
|------|------|--------|--------|------|
| **放疗科门诊**（定部位/次数/开始日） | 放疗科 | **尽快** | 🔴 最高 | ⬜ |
| **续方托瑞米芬**（1 盒 30 片 ≈ 30 天） | 乳腺科 | **2026-11 下旬** | 🔴 最高 | ⬜ |
| **妇科超声基线**（SERM 监测） | 妇科 | 尽快（复诊时开单） | 🟡 | ⬜ |
| 乙肝两对半 / HBV-DNA 澄清 | 乳腺科或消化内科 | 尽快 | 🟡 | ⬜ |
| 术后第 1 次规范复查（体检 + 乳腺超声 + 腹部超声 + 血检 + **妇科超声**） | 乳腺科 | 2027-01 | 🔴 最高 | ⬜ |
| 甲功 + 抗体复查 | 内分泌科 | 2027-01～04 | 🟡 | ⬜ |
| 甲状腺结节超声 | 内分泌科 | 2027-03～09 | 🟡 | ⬜ |
| 输卵管积液 / 盆腔积液评估 | 妇科 | 择期 | 🟢 | ⬜ |
| 血脂与体重随诊 | 心内科 / 营养科 | 择期 | 🟢 | ⬜ |

> ✅ 原「石蜡病理结果解读」一项已随 2026-10 门诊**闭环**，移至本表上方历史区。
> 术后复查的完整日历（含前 2 年每 3 月的 8 个节点）→ [[wiki/02-clinical/women-child/topics/breast-cancer-followup|乳腺癌术后随访]]
> 每完成一次就诊 → 按 `templates/visit-record.md` 建页 → 回填状态。
> 原体检随访清单状态见 [[wiki/01-family/spouse/exams/2026-09-26-annual-checkup|2026 年度体检 §六]]。

## 三、症状日志规则

- 单次症状随手记 → `imports/notes/`，**不在本层建页**
- 同类症状 ≥ 3 次或持续 > 2 周 → 建 visit-record 页并标注时间分布
- 术后切口、患侧上肢肿胀/活动受限属于**随访期高关注项**，出现即记入 `imports/notes/` 并在下次就诊时带出

## 关联页面

- 成员首页：[[wiki/01-family/spouse/_index|spouse]]
- 慢病跟踪：[[wiki/01-family/spouse/conditions/breast-cancer|右乳腺癌]] · [[wiki/01-family/spouse/conditions/hashimoto-thyroiditis|桥本甲状腺炎]]
- 化验趋势：[[wiki/01-family/spouse/labs/_index|spouse 化验索引]]
- 随访日历：[[wiki/02-clinical/women-child/topics/breast-cancer-followup|乳腺癌术后随访]]
- 升级规则：[[wiki/03-foundation/rules/general/abnormal-result-escalation|异常结果升级规则]]
