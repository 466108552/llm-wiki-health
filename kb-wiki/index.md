---
title: "家庭健康知识库总导航"
aliases: [首页, Home]
tags: [kind:index, meta:navigation]
created: 2026-10-26
updated: 2026-10-26
status: published
type: index
domain: general
member: family
confidence: high
---

# 🩺 家庭健康知识库（五分架构）

> **维护模式**：人类投喂报告 → AI 结构化 → 自主生长 | 收件箱 → [[wiki/05-resources/imports/inbox/|📬 inbox]]
> **红线**：本库只做记录、整理、溯源，**不做诊断、不替代就医**。详见 [[AGENTS]] §1.1。

---

## 👤 成员域 — 01-family/
> 回答"这是谁的记录、什么时候、结果如何"

| 成员 | 档案 | 慢病 | 用药 | 体检 | 化验 | 就诊 |
|------|------|------|------|------|------|------|
| **self**（本人） | [[wiki/01-family/self/profile/self-profile\|📋 档案]] | [[wiki/01-family/self/conditions/\|慢病]] | [[wiki/01-family/self/medications/\|用药]] | [[wiki/01-family/self/exams/\|体检]] | [[wiki/01-family/self/labs/\|化验]] | [[wiki/01-family/self/visits/\|就诊]] |

> 新增成员：复制 `01-family/self/` 结构，目录名用英文小写 ID（`spouse` `child-1` `father` `mother`），禁止真实姓名。

---

## 🧬 临床域 — 02-clinical/
> 回答"这个指标/疾病/药是什么、怎么读"

| 领域 | 索引 | 覆盖 |
|------|------|------|
| **screening** | [[wiki/02-clinical/screening/topics/\|筛查与检验指标]] | 血常规、肝肾功能、血脂、尿常规 |
| **cardiometabolic** | [[wiki/02-clinical/cardiometabolic/topics/\|心血管与代谢]] | 血压、血管、肥胖 |
| **endocrine** | [[wiki/02-clinical/endocrine/topics/\|内分泌]] | 血糖/HbA1c、甲状腺、尿酸 |
| **digestive** | [[wiki/02-clinical/digestive/topics/\|消化]] | 胃肠镜、HP、脂肪肝 |
| **respiratory** | [[wiki/02-clinical/respiratory/topics/\|呼吸与感染]] | 肺功能、结节、呼吸道感染 |
| **musculoskeletal** | [[wiki/02-clinical/musculoskeletal/topics/\|骨骼肌肉]] | 骨密度、脊柱、关节、维生素 D |
| **neuro-mental** | [[wiki/02-clinical/neuro-mental/topics/\|神经与心理]] | 头痛、睡眠、情绪量表 |
| **medication** | [[wiki/02-clinical/medication/topics/\|用药与相互作用]] | 长期用药、相互作用 |
| **ent-ophthalmic-dental** | [[wiki/02-clinical/ent-ophthalmic-dental/topics/\|眼耳鼻喉口腔]] | 视力、听力、牙周 |
| **women-child** | [[wiki/02-clinical/women-child/topics/\|妇幼与儿童]] | 孕产、生长发育、疫苗 |

---

## 🏛️ 底座 — 03-foundation/
> 跨成员、跨域复用的术语与规则

- **[[wiki/03-foundation/glossary/general/\|glossary 术语词典]]** · [[wiki/03-foundation/glossary/labs/\|化验术语]]
- **[[wiki/03-foundation/rules/general/\|rules 复合规则]]** · [[wiki/03-foundation/rules/medication/\|用药规则]]
- [[wiki/03-foundation/concepts/\|concepts 深概念]] · [[wiki/03-foundation/comparisons/\|comparisons 对比]]
- [[wiki/03-foundation/topics/\|topics 跨域主题]] — 年度体检闭环、家庭药箱管理
- [[wiki/03-foundation/standards/\|standards 标准与阈值出处]]

---

## 🗺️ 元信息 — 04-meta/

- [[wiki/04-meta/wiki-index|知识地图]]
- [[wiki/04-meta/relationships|关联关系总览]]
- [[wiki/04-meta/kb-tags-guide|标签注册表]]
- [[wiki/04-meta/queries/|查询模板与归档]]

---

## 📦 资源 — 05-resources/

- [[wiki/05-resources/imports/|原始素材]]（人类只写不删，AI 只读）
  - `inbox/` · `checkup-reports/` · `lab-reports/` · `prescriptions/` · `articles/` · `notes/`
- [[wiki/05-resources/templates/|页面模板]]（11 个）

---

> 维护契约 → [[AGENTS]] | 目录规划 → [[schema]] | 操作日志 → `shturl`
> 健康检查：`python3 scripts/kb_lint.py` | 重建索引：`python3 scripts/build_index.py`
