---
title: "知识库目录 Schema"
aliases: [目录结构, schema]
tags: [kind:meta, meta:schema, 目录结构]
created: 2026-10-26
updated: 2026-10-26
status: published
type: overview
domain: general
member: family
confidence: high
---

# 知识库目录 Schema（健康域 + 投资域）

> 本文件描述双域知识库的终极目录结构与设计原则，参照 DCS 库（llm-wiki-dcs/kb-wiki）五分架构移植。
> 遵循「扁平化 + 原始/结构化严格分离 + 个人记录与客观知识分家」理念。
> 健康域：`01`–`05`；投资域：`06-invest/`（内部 L1–L5 分层，详见 [[wiki/06-invest/AGENTS|投资域契约]] §一bis）。

---

## 核心设计思想

| 原则 | 说明 |
|------|------|
| **证据优先** | 一切结论回溯到 imports/ 下的原始报告，页面只是索引与摘要 |
| **个人 vs 医学分家** | 01-family 只记「谁、何时、什么结果」；02-clinical 只讲「这个指标/病是什么」 |
| **数值三件套** | 数值 + 单位 + 参考区间，缺一不合格 |
| **趋势优先** | 单点数值无意义，同一指标必须能按时间串起来 |
| **不替代就医** | 库内零诊断、零处方、零剂量建议 |
| **索引驱动** | 每层自带 `_index.md`，从文件堆升级为知识网络 |

---

## 最终目录结构

```
kb-wiki/
├── AGENTS.md              ← 顶层契约（AI 执行手册）
├── schema.md              ← 本文件
├── index.md               ← 总导航
├── shturl                 ← 操作时序日志（仅追加）
├── config/health-kb.yaml  ← 运行配置
├── scripts/               ← kb_lint / build_index / kb_search
└── wiki/
    ├── 01-family/                     ← 成员域
    │   └── {member}/
    │       ├── profile/               ← 档案、家族史、过敏史、基线
    │       ├── conditions/            ← 确诊疾病、慢病管理
    │       ├── medications/           ← 当前/历史用药
    │       ├── exams/                 ← 体检结论（年度）
    │       ├── labs/                  ← 化验指标 + 趋势
    │       └── visits/                ← 就诊记录、症状日志
    ├── 02-clinical/                   ← 临床域
    │   └── {domain}/                  ← screening / cardiometabolic / endocrine /
    │       │                            digestive / respiratory / musculoskeletal /
    │       │                            neuro-mental / medication /
    │       │                            ent-ophthalmic-dental / women-child
    │       ├── topics/                ← 主题（机制、判读、检查流程）
    │       └── entities/              ← 检查项目/药品实体（可选）
    ├── 03-foundation/                 ← 底座
    │   ├── glossary/{domain}/         ← L1 薄词典
    │   ├── rules/{domain}/            ← L3 复合规则
    │   ├── concepts/                  ← 深概念
    │   ├── comparisons/               ← 对比页
    │   ├── topics/                    ← 跨域主题（年度体检闭环、家庭药箱）
    │   └── standards/                 ← 阈值与指南出处登记
    ├── 04-meta/                       ← 元信息
    │   ├── wiki-index.md
    │   ├── relationships.md
    │   ├── kb-tags-guide.md
    │   └── queries/                   ← 查询模板与归档
    └── 05-resources/
        ├── imports/                   ← 原始素材（人类只写不删，AI 只读）
        │   ├── inbox/  checkup-reports/  lab-reports/
        │   └── prescriptions/  articles/  notes/
        └── templates/                 ← 页面模板
    └── 06-invest/                     ← 投资域（L1-L5 分层编译）
        ├── 00-dashboard.md            ← L5 总览：锚点状态 + 缺口
        ├── 01-portfolio/              ← L5 持仓/交易/决策（个人事实）
        ├── 02-assets/                 ← L2 标的：公司事实/驱动因子/订单/赛道映射
        ├── 03-foundation/             ← L2/L4 Schema/分类法/口径/策略
        ├── 04-meta/                   ← L1/L3 来源/标签/版本/index.jsonl
        ├── 05-resources/              ← L1 原始资料只读区
        ├── 06-themes/                 ← L2 赛道：政策/验证锚点/节点/标的/反证
        ├── 07-events/                 ← L2/L5 事件流（归并到赛道/标的）
        ├── 08-reviews/                ← L5 周/月复盘 + 判断日志
        └── 09-templates/              ← theme/asset/event/review 模板
```

## 投资域 L1–L5 分层

```
L1 采集（05-resources） → L2 编译（06-themes / 02-assets / 07-events）
        ↑ 溯源                      ↓ 决策
L3 可追溯（04-meta） ←──── L5 工作流（00-dashboard / 01-portfolio / 08-reviews）
L4 约束（03-foundation schema/policy 贯穿 L2/L5）
```

| 层级 | 铁律 |
|:----:|------|
| L1 | 只进不出，原件只读，引用必溯源 |
| L2 | 编译留痕，事实与推断分离，推断标 `🔄 推测` |
| L3 | 来源/标签/版本/索引四件套贯穿全程 |
| L4 | foundation 规则是强约束，LLM 必须遵循 |
| L5 | 个人事实（01）与客观知识（02/06）隔离互链 |

---

## 02-clinical 领域划分（10 域）

| 领域 | 覆盖范围 | 典型主题 |
|------|---------|---------|
| `screening` | 筛查与检验指标 | 血常规、肝肾功能、血脂四项、尿常规、肿瘤标志物 |
| `cardiometabolic` | 心血管与代谢 | 血压、动脉硬化、冠心病风险、肥胖 |
| `endocrine` | 内分泌 | 血糖/糖化、甲状腺、尿酸、性激素 |
| `digestive` | 消化 | 胃肠镜、幽门螺杆菌、肝功能、脂肪肝 |
| `respiratory` | 呼吸与感染 | 肺功能、CT 结节、呼吸道感染 |
| `musculoskeletal` | 骨骼肌肉 | 骨密度、颈椎腰椎、关节、维生素 D |
| `neuro-mental` | 神经与心理 | 头痛、睡眠、焦虑抑郁量表、认知 |
| `medication` | 用药与相互作用 | 长期用药、药物相互作用、副作用识别 |
| `ent-ophthalmic-dental` | 眼耳鼻喉口腔 | 视力、听力、牙周、鼻咽 |
| `women-child` | 妇幼与儿童 | 孕产、儿童生长发育、疫苗 |

---

## imports/ 操作规则

| 规则 | 说明 |
|------|------|
| **只写不删** | 素材入库后禁止删除/修改/改名 |
| **inbox 优先** | 默认落 inbox，每周归档 |
| **原件永远保留** | 归档时在类型目录放副本，原件不移动 |
| **格式不拘** | PDF/图片/文本/截图均可 |

## wiki/ 操作规则

| 规则 | 说明 |
|------|------|
| **全权维护** | AI 负责增删改查、分类、链接 |
| **模板先行** | 新建页面必须用 templates/ 对应模板 |
| **双向链接** | 每页 ≥ 2 条 wikilink |
| **索引必更** | 增删页面后更新 `_index.md` + `index.md` |
| **日志必录** | 每次操作后追加 shturl |
