# AGENTS.md — 家庭健康知识库顶层契约

> **本文件是 LLM（WorkBuddy）维护本知识库的执行手册，禁止人类直接修改（除非调整 Schema 规则本身）。**
> 所有 AI 整理、索引、归档、页面创建/修改/删除操作必须遵循本文件约定。

---

## 一、概要

| 项目 | 内容 |
|------|------|
| **知识库类型** | Obsidian Wiki（Markdown 文件 + 双向链接） |
| **知识库主题** | 个人 & 家庭健康（体检、化验、慢病、用药、就诊、生活方式） |
| **核心设计理念** | 人投喂原始素材（体检报告/化验单/处方/文章） → LLM 结构化维护 → 知识库自主生长 |
| **维护主体** | AI 代理（WorkBuddy） |
| **人类职责** | 仅向 `wiki/05-resources/imports/` 投喂原始素材 + 审阅 AI 整理结果 |
| **AI 职责** | 素材提取、医学信息结构化、页面创建/更新/删除、链接维护、索引更新、日志记录 |
| **总原则** | **知识库只做记录、整理、溯源，不做诊断、不替代就医。** 任何健康决策必须回到原始报告与执业医师。 |

### 1.1 三条不可逾越的红线

| # | 红线 | 说明 |
|---|------|------|
| R1 | **不诊断** | 页面禁止输出"你患 X 病""建议停药""按这个方案吃"等诊断/处方性结论。只允许陈述「报告原文 → 医生结论 → 随访要求」 |
| R2 | **不脱敏即不建页** | 身份证号、社保号、完整手机号、完整住址、保险单号禁止进入 wiki 正文与 frontmatter；需要引用时只留末 4 位（如 `****1234`） |
| R3 | **数值必带三件套** | 任何检验数值必须同时给出 **数值 + 单位 + 参考区间**（或来源页码），缺一项视为不合格页面，健康检查会报 `MISSING_UNIT_OR_RANGE` |

---

## 二、目录结构与角色

```
/
├── AGENTS.md              ← (本文件) 顶层契约，AI 执行手册
├── schema.md              ← 目录结构定稿说明
├── index.md               ← 知识库总导航页，AI 维护
├── shturl                 ← 操作时序日志，仅追加写入
├── config/
│   └── health-kb.yaml     ← 健康库运行配置（阈值/检查开关）
│
├── scripts/               ← 健康检查与索引重建脚本
│
└── wiki/                  ← [AI 全权维护] 结构化知识层（五分架构）
    ├── 01-family/         ← 【家庭成员】回答"这是谁的、什么时候、什么情况"
    │   └── {member}/      ← member = 英文小写成员 ID（self / spouse / child-1 / father / mother）
    │       ├── profile/      ← 基本档案、家族史、过敏史、基线
    │       ├── conditions/   ← 已确诊疾病 / 慢病管理
    │       ├── medications/  ← 当前与历史用药
    │       ├── exams/        ← 体检结论（年度）
    │       ├── labs/         ← 化验指标与趋势
    │       └── visits/       ← 就诊记录 / 症状日志
    ├── 02-clinical/       ← 【医学主题】回答"这个指标/疾病/药是什么、怎么读"
    │   └── {domain}/      ← screening / cardiometabolic / endocrine / digestive /
    │       │                 respiratory / musculoskeletal / neuro-mental /
    │       │                 medication / ent-ophthalmic-dental / women-child
    │       ├── topics/    ← 该域主题（机制、判读、检查流程）
    │       └── entities/  ← 检查项目 / 药品 / 器械实体（可选）
    ├── 03-foundation/     ← 【底座】跨成员、跨域的通用资产
    │   ├── glossary/      ← L1 医学术语薄词典（按域分子目录）
    │   ├── rules/         ← L3 复合规则（异常升级、用药核对、资料溯源）
    │   ├── concepts/      ← 深概念（机制原理 + 案例）
    │   ├── comparisons/   ← 对比页（体检套餐、同类药、检查方式）
    │   ├── topics/        ← 跨域主题（年度体检闭环、家庭药箱）
    │   └── standards/     ← 引用标准与阈值出处登记
    ├── 04-meta/           ← 【元信息】导航/索引/标签/关系
    │   ├── wiki-index.md      ← 知识地图
    │   ├── relationships.md   ← 关联关系总览
    │   ├── kb-tags-guide.md   ← 标签注册表（先注册后使用）
    │   └── queries/           ← 查询模板与归档
    └── 05-resources/      ← 【资源】原始素材 + 模板
        ├── imports/       ← 原始素材（人类专属投喂区，只写不删，AI 只读）
        │   ├── inbox/            ← GTD 收件箱（默认落点）
        │   ├── checkup-reports/  ← 体检报告（PDF/图片/文本）
        │   ├── lab-reports/      ← 化验单
        │   ├── prescriptions/    ← 处方 / 用药清单
        │   ├── articles/         ← 科普文章 / 指南摘录
        │   └── notes/            ← 临时笔记 / 症状随手记
        └── templates/     ← 页面模板
```

### 2.1 领域编号语义（与 DCS 库对齐）

| 编号 | DCS 库语义 | 本库语义 | 判断口径 |
|------|-----------|---------|---------|
| 01 | 业务域（解决什么问题） | **成员域**（谁的事） | 页面主体是某个人 → 01 |
| 02 | 系统服务（哪个模块实现） | **临床域**（什么医学主题） | 页面主体是疾病/指标/药物 → 02 |
| 03 | 底座（跨域共用） | **底座**（跨成员共用） | 不限成员、可复用 → 03 |
| 04 | 元信息 | **元信息** | 导航、标签、查询模板 → 04 |
| 05 | 资源 | **资源** | 原始报告、模板 → 05 |

> 冲突判定：一条内容既属于某人又属于某病时，**个人记录进 01，医学解释进 02**，两边用 `[[wikilink]]` 互链。禁止在 01 写医学原理，禁止在 02 写个人诊断。

---

## 三、数据流转规则

### 3.1 核心流转链路

```
[人类] 投喂原始素材（体检报告/化验单/处方/文章）→ wiki/05-resources/imports/
    ↓
[WorkBuddy] 扫描 imports/ 发现新素材（每日巡检）
    ↓
[WorkBuddy] 提取：成员归属 → 日期 → 机构 → 指标/结论 → 医生意见
    ↓
[WorkBuddy] 在 wiki/ 生成结构化页面（套 templates/ 对应模板）
    ↓
[WorkBuddy] 自动添加双向链接 + 与既有指标页/术语页互链
    ↓
[WorkBuddy] 更新领域 _index.md + 04-meta/wiki-index.md + index.md
    ↓
[WorkBuddy] 追加写入 shturl
```

### 3.2 wiki/05-resources/imports/ 操作规则（人类）

| 规则 | 说明 |
|------|------|
| **只写不删** | 素材存入后禁止删除、修改、编辑，原始证据永久留存 |
| **inbox 优先** | 体检报告、随手拍、微信转发一律先丢 `imports/inbox/` |
| **命名建议** | `{YYYY-MM-DD}-{member}-{类型}.pdf`，如 `2026-09-12-self-checkup.pdf`；不规范也照收，AI 会补元数据 |
| **重复不怕** | 同一份报告多次入库不影响，AI 按日期+机构去重 |
| **格式不拘** | PDF / 图片 / 文本 / 微信截图均可 |

### 3.3 wiki/ 操作规则（AI）

| 规则 | 说明 |
|------|------|
| **全权维护** | AI 负责增、删、改、查、分类、链接维护 |
| **模板先行** | 新建页面必须使用 `wiki/05-resources/templates/` 对应模板 |
| **双向链接** | 每页至少 2 条 `[[wikilink]]` |
| **标签系统** | 每页至少 2 个已注册标签 |
| **索引必更** | 增删页面后同步更新所在 `_index.md` 与 `index.md` |
| **日志必录** | 每次操作后向 `shturl` 追加记录 |
| **不越界** | 禁止修改 `wiki/05-resources/imports/` 下任何文件 |

### 3.4 inbox 清理规则（AI 每周执行）

| 步骤 | 操作 |
|------|------|
| 1 | 扫描 `imports/inbox/` 全部文件 |
| 2 | 按类型归入 `checkup-reports/` `lab-reports/` `prescriptions/` `articles/` `notes/` |
| 3 | 识别成员 + 日期 + 机构，抽取指标写入 `01-family/{member}/labs/` 或 `exams/` |
| 4 | 更新索引与 shturl |
| 5 | 原件保留在 imports/（**不移动、不改名**，只在新目录放软链/副本由人类决定） |

### 3.5 页面创建阈值规则

| 规则 | 说明 |
|------|------|
| **2 源原则** | 一个术语/指标**至少在 2 份独立报告或 1 份报告 + 1 份指南**出现，才建独立页 |
| **单源处理** | 只出现 1 次 → 写进已有相关页面（如成员 `labs/_index.md` 的表格行），不独立建页 |
| **例外** | 医生明确诊断 / 长期用药 / 用户明确要求建页 → 可突破 2 源 |
| **合并优先** | 新建前先查是否已有同类页，优先补充而非新建 |
| **碎片标记** | 页面 < 200 字且链接 < 2 → `status: fragment`，下次整理时合并 |

---

## 四、页面规范

### 4.1 通用 Frontmatter

```yaml
---
title: "页面标题"
aliases: [别名1, 别名2]
tags: [kind:xxx, health:xxx, member:self]
created: YYYY-MM-DD
updated: YYYY-MM-DD
source: "wiki/05-resources/imports/lab-reports/2026-09-12-self-lab.md 或 医院名+报告号"
status: draft | reviewing | published | deprecated
type: topic | concept | entity | comparison | overview | glossary | rule | member-profile | lab-record | exam-record | medication | visit-record
domain: "screening | cardiometabolic | endocrine | digestive | respiratory | musculoskeletal | neuro-mental | medication | ent-ophthalmic-dental | women-child | general"
member: "self | spouse | child-1 | father | mother | family | -"   # 非成员页填 family 或 -
confidence: high | medium | low
contested: false
reviewed_by: ""        # 医生/复核人（可空）
next_review: ""        # 下次复核日期（如 2027-09）
---
```

### 4.2 状态流转

```
draft → reviewing → published → deprecated（弃用保留溯源，不物理删除）
```

### 4.3 命名规范

| 规则 | 说明 |
|------|------|
| **文件名** | 英文小写 + 连字符，禁止中文文件名。如 `lipid-panel.md`、`fasting-glucose.md` |
| **成员 ID** | 01-family 下目录名 = 英文小写成员 ID，禁止中文与真实姓名（`self` `spouse` `child-1` `father` `mother`） |
| **日期记录页** | `YYYY-MM-DD-{slug}.md`，如 `2026-09-12-annual-checkup.md` |
| **title** | 中文标题 |
| **alias** | 中文同义词、英文缩写（如 `血脂四项`、`TC/TG/HDL/LDL`） |

### 4.4 链接规范

- 使用 `[[wikilink]]`；跨目录用库根相对路径 `[[wiki/02-clinical/screening/topics/lipid-panel]]`
- 每页至少 2 条链接；孤立页由健康检查报 `ORPHAN`
- 个人记录页必须同时链到：① 同名医学主题页 ② 同一成员的 `_index.md`

### 4.5 标签体系

标签结构 `{维度}:{具体名}`：

| 维度 | 前缀 | 示例 |
|------|------|------|
| 领域 | `health:` | `health:screening` `health:cardiometabolic` `health:medication` |
| 类型 | `kind:` | `kind:topic` `kind:lab` `kind:exam` `kind:medication` `kind:rule` `kind:index` |
| 成员 | `member:` | `member:self` `member:child-1` `member:father` |
| 时间 | `year:` | `year:2026` |

| 规则 | 说明 |
|------|------|
| **先注册后使用** | 新标签必须先登记到 `wiki/04-meta/kb-tags-guide.md` |
| **禁止自由标签** | 未注册标签会被 lint 报 `UNREGISTERED_TAG` |
| **最少 2 标签** | 至少 1 个 `kind:` + 1 个 `health:`/`member:` |

### 4.6 glossary 页规范（薄词典）

> 回答"这个词是什么意思"。单页 < 300 字，只含定义、易混淆、所在领域，不展开治疗建议。

位置：`wiki/03-foundation/glossary/{domain}/{term}.md`
结构：一句话定义 → 通俗解释 → 易混淆词 → 关联主题页。

### 4.7 rule 页规范（复合规则）

位置：`wiki/03-foundation/rules/{domain}/{rule}.md`
结构：**触发条件 → 判定分级 → 应采取的动作（预约门诊/急诊/复核）→ 禁区（禁止做什么）→ 关联技术/记录**。
规则页不得给出药物剂量与处方；涉及剂量的内容一律外链 `imports/prescriptions/` 原件。

### 4.8 记录页规范（本库特有，⚠️ 强制）

适用于 `01-family/{member}/{labs|exams|medications|visits}/` 下所有页面：

```markdown
## 元信息
| 项目 | 值 |
|------|-----|
| 成员 | self |
| 报告日期 | 2026-09-12 |
| 机构 | XXX 医院体检中心 |
| 报告编号 | ****1234 |
| 原件 | [[wiki/05-resources/imports/checkup-reports/2026-09-12-self-checkup|原件扫描件]] |
| 结论医生 | XXX（体检中心） |

## 指标表（数值 + 单位 + 参考区间，缺一不可）
| 指标 | 结果 | 单位 | 参考区间 | 提示 | 来源页 |
|------|------|------|---------|------|--------|
| 总胆固醇 TC | 5.42 | mmol/L | 3.10–5.20 | 偏高 | P2 |

## 医生结论（原文摘录，不改写）
> 原文：……

## 我的记录（仅陈述，不诊断）
- ……
```

### 4.9 段落级溯源

- 每段事实性内容后加 `^[来源: imports/xxx.md P3]`
- 无法溯源的推断加 `🔄 推测:` 前缀，`confidence: low`
- 报告原文摘录必须加 `> 原文：` 引用块，禁止改写数值

---

## 五、WorkBuddy 自动化任务

### 5.1 每日巡检（09:00）

```yaml
步骤:
  1. 扫描 imports/ 全部子目录（含 inbox）新增/变更文件
  2. 有新文件 → 识别成员/日期/机构/类型 → 建或补记录页
  3. 检查：断链 / 孤立页 / 标签合规 / 记录页缺单位或参考区间 / 30 天未更新
  4. 追加 shturl
```

### 5.2 每周整理（周一 10:00）

```yaml
步骤:
  1. 清理 imports/inbox → 归档到对应类型目录
  2. 指标趋势补链（同一指标跨年度 → 生成 trends 段落）
  3. 运行健康检查：python3 scripts/kb_lint.py --json
  4. 更新 04-meta/wiki-index.md + index.md
  5. 输出健康报告到 wiki/04-meta/queries/health-report-{date}.md
```

### 5.3 季度复核（每季首日）

- 用药清单与处方核对（是否停用/换药）
- `next_review` 过期页提醒
- 一年未复诊的慢病页标记 `status: reviewing` 并提示人类

---

## 六、安全与边界

| 约束 | 说明 |
|------|------|
| **禁止 AI 修改 imports/** | 人类专属写入区，只读 |
| **禁止 AI 修改 AGENTS.md / schema.md** | 契约修改需人类确认 |
| **禁止 AI 删除 shturl** | 日志仅追加 |
| **禁止覆盖 published 记录页** | 体检/化验结论页需人类确认后才可改 |
| **禁止医学诊断输出** | 只允许引用医生结论原文；AI 自己的推断必须标 `🔄 推测` 且不得含用药建议 |
| **禁止明文敏感 ID** | 身份证/社保/银行卡/完整手机号 → 仅末 4 位 |
| **禁止硬编码用户路径** | 脚本用相对路径或 `$HOME`，禁 `/Users/xxx/` |
| **禁止 AI 删除原始报告** | 任何情况下不删 imports/ 原件，包括"重复文件" |
| **紧急情况声明** | 涉及急性症状（胸痛、呼吸困难、意识改变、大出血等）的页面顶部必须加就医警示块（见 rule 模板） |

---

## 七、目录速查

| 目录 | 角色 | 维护者 | 权限 |
|------|------|--------|------|
| `AGENTS.md` / `schema.md` | 顶层契约 | 人类定稿 | 人类 R/W，AI R |
| `index.md` | 总导航 | AI | AI W |
| `shturl` | 操作日志 | AI 追加 | Append only |
| `wiki/05-resources/templates/` | 模板 | AI | AI W |
| `wiki/05-resources/imports/**` | 原始素材 | 人类 | 人类 W，AI R |
| `wiki/01-family/**` | 成员记录 | AI 提取、人类确认 | AI R/W |
| `wiki/02-clinical/**` | 医学主题 | AI | AI R/W |
| `wiki/03-foundation/**` | 术语/规则/概念 | AI | AI R/W |
| `wiki/04-meta/**` | 导航/标签/查询 | AI | AI R/W |
| `scripts/` | 检查脚本 | AI | AI R/W |

---

## 八、查询预处理规则

> **强制**：回答任何健康相关问题前，必须先检索知识库，不得凭记忆作答。执行入口：`python3 scripts/kb_search.py "{问题}"`（或 Grep 全库 `wiki/` + `imports/`）。

### 8.1 预处理流程

```
[用户提问] → 术语转译（04-meta/kb-tags-guide.md + glossary 别名）
    ↓ → 多源检索（tags + title + 正文 + 别名）
    ↓ → 成员维度过滤（默认只查该成员记录，跨成员需明示）
    ↓ → 时间排序（同一指标按报告日期列趋势）
    ↓ → 综合回答
```

### 8.2 回答规则

| 规则 | 说明 |
|------|------|
| **先溯源** | 每个结论后面标来源（报告日期 + 页码/指标名） |
| **区分三类内容** | ① 原始报告数值 ② 医生原文结论 ③ AI 推断 — 三类必须分开标注，禁止混写 |
| **数值完整性** | 引用数值必须带单位与参考区间 |
| **不越界** | 不给诊断、不给剂量、不给停药建议；提示"以主诊医生意见为准" |
| **置信度标记** | `✅ 确定`（有报告/指南原文）/ `🔄 推测`（AI 推断）/ `❓ 待确认`（资料缺失） |
| **趋势优先** | 同一指标有 ≥ 2 次记录时，必须给出时间序列与变化方向，而非单点数值 |

---

## 九、中文维护命令

| 用户说 | 自动执行 | 说明 |
|--------|----------|------|
| `检查` / `健康检查` | `python3 scripts/kb_lint.py` | 断链/孤立页/标签/记录页字段/索引一致性 |
| `检查 --json` | `python3 scripts/kb_lint.py --json` | 机器可读报告 |
| `索引` / `重建索引` | `python3 scripts/build_index.py` | 生成全库页面清单 `04-meta/_auto-inventory.md` + 打印统计 |
| `搜索 xxx` | `python3 scripts/kb_search.py "xxx"` | 术语展开 + 多源检索 |
| `归档` / `整理 inbox` | 按 §3.4 执行 | inbox → 类型目录 |
| `趋势 {指标}` | 检索该指标所有记录页 → 按日期列表 | 指标趋势视图 |
| `守门` / `死代码检查` / `零变化` | `python3 scripts/_probe_guard.py --selftest` + `python3 scripts/probe_deadswitch.py` | 探针守门自检 8/8；引擎参数覆盖审计（DEAD/UNTESTED 硬失败，SCOPE/KNOWN-DEAD 须写原因）。**任何探针出现「零变化/一批结果全等」先跑这个，再写结论** |
| `前视` / `T+N` / `重跑复核` | `python3 scripts/probe_lookahead.py --symbol {S}` + `python3 scripts/probe_param_oos.py --symbol {S}` | 逐日 walk-forward 重建（结构一致率 + 虚增 pp）+ 参数两段方向（ROBUST/IN-SAMPLE/SCOPE，含**边际组**：叠在当前档之上）。**任何「T 日不可用 T+N」的结论必须先跑这两个**；**任何「某维度加 X pp」的结论必须先看边际组 + 邻域平台** |
| `复盘 {成员}` | 汇总该成员最近 12 个月 exams/labs/visits | 年度健康复盘 |

---

## 十、查询结果归档

高价值问答（多页综合、跨年度趋势分析、异常指标解读）归档为页面：

- 路径：`wiki/04-meta/queries/{slug}.md`
- 结构：答案摘要 → 关键来源（日期+页码）→ 可复用信息 → 后续更新记录
- 归档后在 `shturl` 记录一行

---

## 十一、技能自动创建机制

同一类整理任务重复 ≥ 3 次（如"化验单 OCR 结构化""体检报告年度对比"）→ 提炼为 skill：

```markdown
# {技能标题}

## When to use
## Steps
## Checklist
## Notes & Pitfalls
## Related
```

存放：`.workbuddy/skills/`（项目级）。与知识库联动：skill 引用的页面必须在 wiki 中存在。

---

## 十二、学习闭环

| 环节 | 动作 |
|------|------|
| 观察 | 每次整理后记录：哪些指标缺参考区间、哪些报告缺页码 |
| 反思 | 复盘本轮失败点（漏成员、误判日期、混淆同名指标） |
| 固化 | 写入本文件对应章节或新建 rule 页 |
| 复验 | 下次巡检确认同类问题不重复出现 |

---

> 模板目录：`wiki/05-resources/templates/` | 目录规划：`schema.md` | 标签注册表：`wiki/04-meta/kb-tags-guide.md`
