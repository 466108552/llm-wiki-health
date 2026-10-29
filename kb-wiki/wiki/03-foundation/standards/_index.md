---
title: "标准与阈值出处索引 — standards"
aliases: [标准出处, 指南登记, 阈值出处]
tags:
  - "kind:index"
  - "health:general"
created: 2026-10-26
updated: 2026-10-29
status: published
type: index
domain: "general"
member: family
confidence: high
---

# 标准与阈值出处索引 — standards

> **为什么需要这一层**：R3 要求"数值 + 单位 + 参考区间"三件套，但参考区间从哪来、指南出新版了怎么知道，必须集中登记——否则同一个指标在不同页面会引用不同版本的阈值，且过期无人发现。

## 一、已登记标准

| # | 标准/指南 | 版本 | 用途 | 状态 | 使用页面 |
|---|----------|------|------|------|---------|
| 1 | 中国成人血脂异常防治指南 | 2016 年修订版 | 血脂四项分层（合适/边缘升高/升高） | 🟡 **待核验是否已被新版取代** | [[wiki/02-clinical/screening/topics/lipid-panel\|血脂四项判读]] |
| 2 | 中国血脂管理指南 | 2023 年 | 血脂管理（若确认已生效，应替换 #1） | 🟡 待核验 | 同上（待替换） |
| 3 | ACR BI-RADS 乳腺影像报告与数据系统 | 第 5 版 | 乳腺影像分级 0–6 类 | 🟢 通用稳定 | [[wiki/03-foundation/glossary/general/birads\|BI-RADS 分级]] |
| 4 | C-TIRADS 中国超声甲状腺结节危险分层 | 2020 | 甲状腺结节超声分级 1–6 类 | 🟡 待核验具体版本名 | [[wiki/02-clinical/endocrine/topics/thyroid-function\|甲状腺功能判读]] |
| 5 | 各实验室印刷参考区间 | 随报告 | 一切数值的唯一直接依据 | 🟢 强制优先 | 所有记录页 |
| 6 | AJCC 癌症分期手册（TNM） | 第 8 版 | 乳腺癌 T/N/M 定义与期别组合 | 🟡 待核验具体版次与中文版出处 | [[wiki/02-clinical/women-child/topics/breast-cancer-staging\|乳腺癌分期与病理判读]] |
| 7 | 中国抗癌协会乳腺癌诊治指南与规范 | 版本待登记 | 乳腺癌诊疗与随访的国内口径 | 🟡 **待补版本号**（本库尚未核对最新版） | 同上 + [[wiki/02-clinical/women-child/topics/breast-cancer-followup\|术后随访]] |
| 8 | 国妇婴（奉贤）乳腺癌术后随访计划 | 2026-10-21 出院小结 P4 | 随访频次（前 2 年每 3 月 / 3-5 年每 6 月 / 5 年后每年） | 🟢 **本地一手依据，优先于通用指南** | [[wiki/02-clinical/women-child/topics/breast-cancer-followup\|术后随访]] |
| 9 | 慢性乙型肝炎防治指南 | 版本待登记 | 乙肝两对半模式与 HBsAg 阳性处理路径 | 🟡 **待补版本号** | [[wiki/02-clinical/digestive/topics/hepatitis-b-serology\|乙肝两对半判读]] |
| 10 | CSCO / 中国抗癌协会乳腺癌诊治指南（辅助治疗部分） | **版本待登记** | 保乳术后放疗、辅助内分泌/化疗/抗 HER2 的**决策框架** | 🟡 **待补版本号**（本库尚未核对最新版，故该页 `confidence: medium`） | [[wiki/02-clinical/women-child/topics/breast-cancer-adjuvant-treatment\|辅助治疗决策要素]] |
| 11 | ASCO/CAP 乳腺癌 ER/PR 检测指南 | 版本待登记 | ER ≥1% 判为阳性；1–10% 低表达的处理口径 | 🟡 待补 | 同上 + [[wiki/01-family/spouse/labs/2026-10-16-breast-pathology\|病理 N26-15992]] |
| 12 | 国妇婴（奉贤）病理科报告 N26-15992 | 2026-10-16 | 本例组织学类型、切缘、免疫组化的**一手依据** | 🟢 **本地一手，最高优先** | 同上 |
| 13 | 国妇婴（奉贤）病理科报告 N26-16480 | 2026-10-23 | 前哨淋巴结 **pN0 的一手依据**（6 枚，0/6） | 🟢 本地一手 | [[wiki/01-family/spouse/labs/2026-10-23-slnb-pathology\|前哨病理页]] |
| 14 | 枸橼酸托瑞米芬（法乐通）药品说明书 | **版本待登记** | 用法用量、不良反应与监测项 | 🟡 **待补**（本库**未逐条核对说明书原文**，仅按通用 SERM 知识标注监测方向） | [[wiki/01-family/spouse/conditions/breast-cancer-care-plan\|计划页 §三]] |
| 15 | **NRG/NSABP B-43 Ⅲ期试验**（放疗 ± 曲妥珠单抗治疗 HER2 阳性 DCIS） | **J Clin Oncol 2021**（DOI 10.1200/JCO.20.02824，PMID 33739848；ASCO 2020 口头报告） | 回答「HER2 阳性 DCIS 加靶向有没有证据」→ **阴性**（IBTR HR 0.81，P=0.26；浸润性复发 HR 1.11） | 🟢 **已核原文摘要**；注意其为「2 剂短程曲妥珠」方案，不外推 1 年疗程 | [[wiki/02-clinical/women-child/topics/breast-cancer-adjuvant-treatment\|辅助治疗 §3.3.1]] · [[wiki/04-meta/queries/why-no-anti-her2-dcis\|靶向问答归档]] |
| 16 | DCIS 中 HER2 评估的临床意义（综述） | Breast Cancer Res 2024（DOI 10.1186/s13058-024-01875-w，PMID 39192322） | DCIS 的 HER2 过表达流行率、与分级的关系、**是否应常规检测** | 🟡 综述类；用于"常见但不可治疗"的表述，**不作个体预测** | 同上 |

## 二、优先级规则（强制）

| 优先级 | 来源 | 说明 |
|:------:|------|------|
| 1（最高） | **报告单印刷参考区间** | 记录页必须照抄，任何指南口径不得覆盖 |
| 2 | 指南/专家共识 | 仅用于解释"为什么分层""怎么理解趋势" |
| 3 | 科普文章 | 仅可作背景，不得作为阈值来源 |

> 冲突判定：指南与报告单区间不一致时，**以报告单为准**，并在页面上显式注明差异（例：仁济 TSH 0.56–5.91 vs 常见 0.27–4.20）。

## 三、时效扫描规则

| 规则 | 说明 |
|------|------|
| 复核周期 | 每 12 个月复核一次本表 |
| 触发条件 | 出现下列任一：① 记录页新增 ② `next_review` 到期 ③ 已知指南改版 |
| 动作 | 确认新版 → 更新本表与引用页上限/分层 → 旧版保留在表内并标 `deprecated`（不物理删除） |
| 归档 | 旧版出处不删，页面标注"曾引用 2016 版，已按 2023 版更新" |

## 四、待补登记

| 待登记 | 涉及页面 | 备注 |
|--------|---------|------|
| 甲状腺功能参考区间口径（成人/孕期/老年） | [[wiki/02-clinical/endocrine/topics/thyroid-function\|甲状腺功能判读]] | 目前只登记了仁济实测值 |
| 体重/BMI 中国成人标准 | [[wiki/03-foundation/glossary/general/bmi\|BMI]] | 现有页引用了区间但未登记出处 |
| 肺结节随访（Fleischner / 中国共识） | 待建主题页 | 本次体检涉及肺结节 4mm，2 源后可建页 |

## 关联页面

- 溯源规则：[[wiki/03-foundation/rules/general/medical-record-provenance|医疗资料溯源规则]]
- 升级规则：[[wiki/03-foundation/rules/general/abnormal-result-escalation|异常结果升级规则]]
- 标签规范：[[wiki/04-meta/kb-tags-guide|标签注册表]]
- 底座索引：[[wiki/03-foundation/_index|03-foundation]]
