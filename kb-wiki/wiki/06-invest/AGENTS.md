---
title: "投资知识域契约"
aliases: [invest-agents, 投资域契约]
tags: [kind:index, invest:foundation, meta:schema]
created: 2026-11-29
updated: 2026-11-29
status: published
type: index
domain: foundation
member: family
confidence: high
---

# AGENTS.md — 投资知识域契约

> **本文件是 LLM（WorkBuddy）维护 06-invest 投资域的执行手册。**
> 与库根 `AGENTS.md` 的关系：库根是健康域主契约，本文件是投资域**分契约**；投资域内以本文件为准，跨域导航以库根为准。
> 一条判断从产生到验证的完整链路：**事件 → 赛道锚点 → 标的 → 判断日志 → 复盘**。

---

## 一、概要与三条红线

| 项目 | 内容 |
|------|------|
| **知识域主题** | 个人投资（持仓、标的、赛道、事件、复盘） |
| **所在位置** | `wiki/06-invest/`，与健康域 `01-05` 同级，共享同一 Obsidian vault |
| **总原则** | **只做记录、整理、溯源，不荐股、不预测、不代客决策。** |

| # | 红线 | 说明 |
|---|------|------|
| R1 | **不荐股** | 禁止"买入/卖出/目标价 X 元""满仓""稳赚"等建议性结论。只允许「客观数据 → 公开解读 → 我的判断（标 `🔄 推测`）」 |
| R2 | **不脱敏即不建页** | 券商账户号、银行卡、身份证、完整手机号仅留末 4 位（`****1234`） |
| R3 | **数值必带三件套** | 数值 + 币种/单位 + 数据时点（≠ 入库日期），缺一不合格 |
| R4 | **不追噪音** | 只追踪能改变现金流、竞争地位或风险判断的公开信息；**不追踪股价波动和重复转载**。价值 ≠ 利好，证伪信息同样高价值 |

> R1 建议性措辞靠本契约人工约束，未写入脚本全局词表（避免误伤健康域引用）。
> R4 的执行落地见 §三bis、[[wiki/06-invest/03-foundation/schema/event|事件卡 Schema]]、[[wiki/06-invest/02-assets/_watchlist|关注池]]。

---

## 一bis、L1–L5 分层架构（核心骨架）

> **每个目录都归属一个处理层级，层级决定它的读写权限、编译深度与在链路中的位置。**
> 数据流：**L1 采集 → L2 编译 → L5 决策**，L3/L4 为全程提供可追溯与行为约束。

| 层级 | 名称 | 目录 | 职责 | 产出形态 |
|:----:|------|------|------|---------|
| **L1** | 采集存储 | `05-resources` | 原始 PDF、公告、纪要、新闻；只读留存，记录来源与入库时间 | 原件 + `_manifest.csv` |
| **L1/L3** | 采集 + 可追溯 | `04-meta` | 来源登记、标签表、版本日志、检索索引，保证可追溯 | registry + `index.jsonl` |
| **L2/L4** | 编译 + 约束 | `03-foundation` | Schema、分类法、口径定义、检索与生成规则，约束 LLM 行为 | rule / policy / schema |
| **L2** | 知识编译 | `06-themes` | 每个赛道的政策锚点、验证锚点、关键节点、代表标的、反证条件 | 赛道页 |
| **L2** | 知识编译 | `02-assets` | 公司事实、收入驱动因子、订单/中标记录、赛道映射 | 标的页 |
| **L2/L5** | 编译 + 工作流 | `07-events` | 单条事件的结构化摘要与影响判断，**定期归并到赛道/标的页** | 事件页 |
| **L5** | 工作流 | `08-reviews` | 周度对照、月度缺口识别、判断偏差复盘、**月度筛选榜单（五维分档）** | 周/月复盘 + 榜单 |
| **L5** | 工作流 | `01-portfolio` | 个人持仓、交易、决策日志，**与客观知识隔离** | 记录页 + CSV |
| **L5** | 工作流 | `00-dashboard` | 总览入口：当前哪些验证锚点被确认/削弱/推翻，哪些资料缺口待补 | 仪表盘 |
| **L5** | 派生视图 | `12-stock-views` | 单股档案窗口：脚本从各权威域聚合**已有结论**，只读、不存副本、不参与判断 | 自动生成的视图页 |
| **L5** | 派生视图 | `13-market-views` | 市场/行业/板块窗口：自上而下看整体，聚焦市场水位+行业景气、板块位次+比价（R5 参考） | 自动生成的视图页 |

### 1bis.1 层级铁律

| # | 铁律 | 说明 |
|---|------|------|
| L1 | **只进不出** | L1 原件只读留存，AI 禁止改写；所有引用必须经 `04-meta/source-registry.md` 溯源 |
| L2 | **编译留痕** | L2 页每条事实必须能回到 L1；推断标 `🔄 推测`，禁止与事实混写 |
| L3 | **全程可追溯** | 元数据层贯穿 L1→L5：来源、标签、版本、索引四件套缺一不可 |
| L4 | **约束 LLM** | foundation 的 schema/policy 是强约束，LLM 编译 L2/L5 页面时必须遵循 |
| L5 | **事实与决策隔离** | 01-portfolio 是个人事实，02-assets/06-themes 是客观知识，互链不混写 |

### 1bis.2 关键编译口径

- **赛道页（06-themes）五要素**：政策锚点 · 验证锚点 · 关键节点 · 代表标的 · 反证条件
  - 反证条件必须可证伪：写清"出现什么信号即判定该赛道逻辑被削弱/推翻"。
- **标的页（02-assets）四要素**：公司事实 · 收入驱动因子 · 订单/中标记录 · 赛道映射
- **人员流动维度（2026-12-02 增，股票分析固定项）**：每只标的必答「招什么人 / 裁什么人」。
  数据落 `04-meta/workforce/workforce.csv`，经 `AUTO:WORKFORCE` 区块注入标的页。
  员工数走自动接口；员工同比、招聘结构、裁员信号须人工回溯一手来源并标时点（R3），不得臆造。
  判定框架见 [[wiki/06-invest/03-foundation/stock-analysis-framework|股票分析框架 §2.1]]。
  只作基本面事实标注，不进价值闸门、不进九法时机，R1 不荐股。
- **周线方向指标（2026-12-02 增，大盘/板块/个股通用）**：问「方向」时，除日线九法/缠论外并列看
  「低点周→当前周 红K多绿K少 + 红放量绿缩量」。算法契约见
  [[wiki/06-invest/03-foundation/weekly-direction-indicator|周线方向指标]]，产出 `04-meta/weekly-direction/`。
  ⚠️ 只看方向不荐股、不进双闸门；与九法首根量（短窗口）口径不同，不混用。
  全量跟踪：申万一级31/二级124/三级259 共414板块 → [[wiki/06-invest/13-market-views/sector-weekly-direction|排名总表]]；
  **每板块 600 根周K**（三段拼接，约 2015-04→2026-12-02；3 个板块数据源历史上限豁免：pt01801179=354、pt01801785/pt01857851=526，见方法页）；⚠️ 2021-12-03 前板块接口 `volume=0`，量能比只用 `volume>0` 周、红绿数量按全部已收盘周统计。
  日更管线 `scripts/harvest_sector_week_600.py`（按date去重留600根）+ `scripts/update_sector_weekly.py plan/all`（拉取仍走 MCP，脚本只收割+重算+验收；`DATA_LIMIT` 按实际上限验收）。
  全球大盘同口径 → [[wiki/06-invest/13-market-views/global-index-weekly-direction|全球主要大盘指数周线方向排名]]
  （清单 `04-meta/sectors/global-index-universe.csv`：**60 指数 / 50 国家地区**，ready 21 / watch 39），
  **westock 组 12 个目标 1000 根**：6 个已满（上证/深证/沪深300/恒生/国企/红筹），6 个数据源上限豁免（科创50=357、创业板指=849、道指=916、纳指综=939、纳指100=987、标普500=989，见 `DATA_LIMIT`）；
  **东财组 9 个（德/英/法/日/韩/印/澳/新/加）目标 >500 根，实得 560 根**（2016-03→2026-12；东财 push2his `klt=102`，secid `100.GDAXI/FTSE/FCHI/N225/KS11/SENSEX/AS51/STI/TSX`，加拿大正确 secid 为 `100.TSX`）；
  ⚠️ 美股 2009 前/中国香港 2022-03 前接口 `volume=0`；东财组德/法/日/印 `volume=0`，澳洲/新加坡部分有量，英/加/韩完整；量能比只用 `volume>0` 周（同板块口径）；watch 39 只登记权威来源、不臆造量能、不进排名。
  脚本 `collect_global_index_1000.py`（westock 组按date去重收1000根）+ `collect_global_index_500.py`（东财组两段按date去重收560根）+ `build_global_index_direction.py` + `update_global_index_weekly.py`（plan/check 按各自目标验收）。
  九法+缠论周线判读 → [[wiki/06-invest/13-market-views/global-index-chan-jiufa|全球大盘指数九法+缠论方向]]
  （21 ready，方向票三维：九法周线方向 + 周MA5/12/72势 + 缠论末段方向；背驰候选只作警示不改票）；
  视图另展开四组明细：§3 低点周→当前周的红绿K/占比差/红绿均量/量能比/两项得分，
  §4 MA5/12/72 数值 + 实际高→低排序 + 5周斜率 + MA20/60 + 五阶段候选，
  §5 缠论 A/B/C 段与当前段性质（延伸/未过前段）。
  逐指数 `04-meta/global-chan-jiufa/{code}.json` + `ranking.csv/json`（35列），脚本 `build_global_chan_jiufa.py`。
  ⚠️ 缠论复用 `build_chan_structure.py` 纯函数只登记结构、不判买卖点（R5）；缠论原文无 ABC 术语，本口径=最近3条交替线段编组，端点在窗口边界退化的段标 ⚠️（`chan.endpoint_conflicts`）；五阶段候选由人确认（R6.2）不改票；无量窗口量能项记0不臆造；只看方向不荐股、不进双闸门（R1/R6）；周MA、周线方向、五阶段均为 SELF-DEFINED 级别迁移口径。
- **事件页（07-events）**：结构化摘要 + 影响判断 → 定期归并到所属赛道页/标的页，归并后在事件页标注"已归并至（赛道页链接）"。
- **仪表盘（00-dashboard）**：只呈现状态——验证锚点 确认/削弱/推翻 + 资料缺口，不做分析正文。
- **三张矩阵分工（不可互相替代）**：M 层 `dimension-matrix` 量「生意好不好」（池内百分位，无绝对好坏）；
  Q 层 `qiankun-matrix` 量「日内怎么走」（行为分布，不入综合分）；
  L5 `08-reviews/monthly/screen-YYYY-MM` 量「现在该研究谁」（绝对阈值 + 一票否决 + 五维分档）。
  分位高 ≠ 够格买入，日内活跃 ≠ 生意好，三者永不加权成一个数。

---

## 二、目录结构与角色

```
06-invest/
├── 00-dashboard.md     总览：当前判断 / 验证锚点状态 / 缺口（唯一入口）
├── 01-portfolio/       持仓域【个人事实，不混入客观知识】
│   ├── accounts.md       账户清单（脱敏）
│   ├── positions.md      当前持仓（数值三件套）
│   ├── transactions.csv  交易流水（机器可读）
│   └── decision-log/     决策日志（当时的依据）
├── 02-assets/          标的域【公司/ETF/基金的事实与判断】
│   ├── _index.md
│   ├── _watchlist.md       关注池【20–30 家 × 3–5 锚点，无锚点不入池】
│   └── {代码}-{中文名}.md   例：300750-宁德时代.md（含 tracking_anchors）
├── 03-foundation/      底座【规则/Schema/口径/策略】
│   ├── schema/
│   │   └── event.md         事件卡 Schema + A/B/C/D 分级（L4 强约束）
│   ├── taxonomy.md       分类法
│   ├── glossary.md       术语表
│   ├── data-dictionary.md 数据字典
│   ├── retrieval-policy.md 检索策略
│   └── generation-policy.md 生成策略
├── 04-meta/            元信息【索引/标签/来源/版本】
│   ├── source-registry.md  来源登记（先登记后引用）
│   ├── tag-registry.md     标签注册表
│   ├── version-log.md      版本日志
│   └── index.jsonl         机器可读索引（增删页必更）
├── 05-resources/       资源【原始资料只读区，人类写、AI 只读】
│   ├── research-reports/  announcements/  meeting-notes/  news/
│   └── _manifest.csv      原始资料清单
├── 06-themes/          赛道域【12 赛道 + 验证锚点】
│   ├── _index.md
│   └── {slug}.md         例：ev.md / ai.md / chip-localization.md
├── 07-events/          事件流【政策/公告/纪要/订单】
│   ├── _index.md
│   └── {YYYY-MM}/        按月归档
├── 08-reviews/         复盘与判断日志
│   ├── weekly/  monthly/
│   └── judgment-log.md
├── 09-templates/       页面模板【LLM 编译时遵循】
    └── theme.md  asset.md  event.md  review.md
├── 10-chan/            缠论技术面复盘域【仅复盘记录，不参与判断】
    ├── AGENTS.md         子契约（R5 红线）
    ├── 00-principles.md  定位声明
    ├── 01-concepts/      核心概念（分型/笔/线段/中枢/背驰/买卖点）
    ├── 02-tracking/      个股结构记录
    ├── 03-reviews/       技术面月度复盘
    └── 04-templates/     模板
└── 11-qiankun/         乾坤九法入场时机域【价值定标的 + 九法定时机】
    ├── AGENTS.md         子契约（R6 双闸门红线）
    ├── 00-principles.md  定位声明
    ├── 01-concepts/      三要素 / 首根K线 / 九格局 / 做T原则 / 大盘格局
    ├── 02-signals/       判读信号辞典（Excel 权威 18 条 + 操作编号序列）
    ├── 03-entry/         个股入场判定（须先过价值闸门）
    ├── 04-reviews/       时机复盘
    └── 05-templates/     concept / signal / entry 模板
├── 12-stock-views/      单股档案窗口【只读聚合视图，脚本生成，勿手改】
    ├── _index.md
    └── {代码}-{中文名}.md  各域已有结论汇总 + 权威页链接
└── 13-market-views/     市场/行业/板块窗口【只读聚合视图，脚本生成，勿手改】
    ├── _index.md
    ├── market.md         市场水位（大盘环境 + 宏观 + 周期）
    └── sector-{slug}.md  行业/板块窗口（景气锚点 + 板块位次比价 + 标的）
```

> **10-chan 隔离条款**：缠论是价格结构分析，与本域 R4「不追股价波动」正面冲突。
> 共存方式 = **物理隔离 + 降级为复盘记录层**：缠论结论禁止回写 02-assets 锚点、00-dashboard 判断、
> 08-reviews 决策复盘；禁止输出买卖建议/目标价/仓位。详见 [[wiki/06-invest/10-chan/AGENTS|缠论域契约 R5]] 与
> [[wiki/06-invest/10-chan/00-principles|定位声明]]。

> **12-stock-views / 13-market-views 窗口条款**：两类窗口都是**只读派生视图**，不是填写模板。
> 由 `scripts/build_stock_views.py` / `scripts/build_market_views.py` 从各权威域抽取**已有结论**生成：
> 无实质内容显示「待投喂」，**绝不编造**；每页状态灯标注各维是否参与判断，不构成综合买卖结论。
> 改数据请改权威页后重跑脚本，勿手改本目录，否则下次刷新会被覆盖。窗口不新增判断层，不违反 R4/R5/R6。
> **市场窗口聚焦两个空间维度**：市场水位+行业景气、板块位次+比价；比价按 R5 只作参考位次，不参与价值判断。

> **11-qiankun 双闸门条款**：乾坤九法以开盘 9:30–9:35 首根 5 分钟 K 线读主力意图，输出**入场时机**。
> 共存方式 = **串联双闸门**：`02-assets` 价值锚点决定「买什么」（第一道），
> `11-qiankun` 九法信号决定「何时买」（第二道）；价值未过则九法无效，九法不得反向推翻价值判断。
> 原始资料（Word/PDF/Excel/TXT/公式/11 图谱）只读留存在 `05-resources/qiankun/`。
> 详见 [[wiki/06-invest/11-qiankun/AGENTS|乾坤九法域契约 R6]] 与 [[wiki/06-invest/11-qiankun/00-principles|定位声明]]。

### 2.1 域职责与归属规则

| 目录 | 回答什么 | 铁律 |
|------|---------|------|
| 01-portfolio | 谁的钱、什么仓位、当时怎么想 | **只写个人事实，禁止写标的分析** |
| 02-assets | 这家公司/基金是什么 | **只写客观事实与判断，禁止写个人仓位** |
| 06-themes | 属于什么产业趋势、锚点是什么 | 赛道页必带可证伪的验证锚点 |
| 07-events | 发生了什么、影响几何 | 事件必链赛道，原文必溯源 |
| 08-reviews | 当时怎么想、事后怎么验 | 判断必绑定锚点，禁止事后美化 |

> 冲突判定：既属于某人又属于某标的 → **个人记录进 01，客观知识进 02/06**，两边用双向链接互链（wiki link）。

---

## 三、数据流转规则

### 3.1 核心链路

```
[人类] 投喂原始资料 → 05-resources/{research-reports|announcements|meeting-notes|news}/
    ↓ 登记 _manifest.csv + 04-meta/source-registry.md
[WorkBuddy] 提取 → 事件页(07) / 标的页(02) / 持仓页(01)
    ↓ 事件链赛道(06)，赛道链标的(02)，判断进 judgment-log(08)
[WorkBuddy] 更新 00-dashboard.md 当前判断 + 验证锚点状态
    ↓ 更新 04-meta/index.jsonl + tag-registry.md
[WorkBuddy] 追加库根 shturl
```

### 3.2 05-resources/ 操作规则（人类）

| 规则 | 说明 |
|------|------|
| **只读区** | AI 禁止修改任何原始资料文件 |
| **只写不删** | 原件永久留存，重复文件也不删 |
| **manifest 必登** | 每份资料在 `_manifest.csv` 登记 ID/类型/日期/路径 |
| **脱敏** | 含账号/身份证的资料，入库前先脱敏（R2） |

### 3.3 wiki/ 操作规则（AI）

| 规则 | 说明 |
|------|------|
| **模板先行** | 新建页必须套 `09-templates/` 对应模板 |
| **双向链接** | 每页 ≥ 2 条 wiki link（骨架页 `state:skeleton` 豁免） |
| **索引必更** | 增删页后更新 `04-meta/index.jsonl` 与 `00-dashboard.md` |
| **来源必登** | 引用前先在 `source-registry.md` 登记 |
| **日志必录** | 每次操作后向库根 `shturl` 追加 |

---

## 三bis、关注池 + 事件卡闭环（价值驱动）

> **本域不是新闻聚合器。** 每条公开信息必须回答：它动了我哪个锚点？没动，就不该占用注意力。
> 完整规则见 L4 强约束 [[wiki/06-invest/03-foundation/schema/event|事件卡 Schema]]。

### 3bis.1 闭环链路

```
关注池（02-assets/_watchlist，20–30 家 × 3–5 锚点）
    → 公开信息登记（04-meta/source-registry，SRC-ID）
    → 事件卡抽取初筛（07-events/YYYY-MM，EVT-ID，A/B/C/D）
    → A/B 级人工确认 → 更新公司页(02-assets) / 赛道页(06-themes) 锚点
    → 仪表盘(00-dashboard) 状态刷新 + 本周无更新锚点标记
    → 周/月复盘(08-reviews) 命中率与判断偏差
```

### 3bis.2 价值判定五问

满足至少一条才生成事件卡：改变验证锚点 / 改变收入驱动因子 / 改变竞争格局 / 改变风险判断 / 改变时间表。
否则归为低价值/仅存档：重复新闻、无新增数据的转载、常规会议通知、与收入驱动无关的荣誉活动。

### 3bis.3 分级铁律

| 分级 | 允许动作 |
|:----:|---------|
| **A** | 必须人工确认 → 更新公司页 + 赛道页锚点 |
| **B** | 入公司页"待观察" + 设复查日期 |
| **C** | 仅存事件索引，不更新判断 |
| **D** | 不入库或只留来源登记 |

> **只有 A/B 级能改锚点状态。** 关注池规模 20–30 家；MVP 先 10 家 × 3 锚点。
> A/B 级长期低于 20% → 收紧锚点与信息源，**不要加公司**。

### 3bis.4 三层不混

原始资料 `05-resources`（人类写、AI 只读）→ 原始抽取 `07-events`（事件卡）→ 确认判断 `02-assets`/`06-themes`（人工确认）。
公司页只写经过确认的事实和判断；事件页保留原始抽取；原始资料只读。**三层不要混。**

### 3bis.5 日/周/月节奏

| 周期 | 时长 | 核心动作 |
|------|------|---------|
| 每日 | 15–20 min | 扫关注池公告/监管文件 → 生成事件卡 → A/B 级人工确认后写入 → C/D 仅索引 |
| 每周 | 30 min | 打开 00-dashboard 逐项对照锚点 → 标记"本周无更新的锚点"（缺口信号） |
| 每月 | 1 h | 复盘 A/B 命中率 → 检查长期无数据源的锚点（换源或降级）→ 写 08-reviews/monthly |

---

## 四、页面规范

### 4.1 通用 Frontmatter

```yaml
---
title: "页面标题"
aliases: [别名1, 别名2]
tags: [kind:xxx, invest:xxx, state:xxx]
created: YYYY-MM-DD
updated: YYYY-MM-DD
source: "wiki/06-invest/05-resources/xxx 或 来源登记 ID"
status: draft | reviewing | published | deprecated
type: overview | index | topic | entity | rule | judgment | ...
layer: L1 | L1/L3 | L2/L4 | L2 | L2/L5 | L5   # 见 §一bis 分层架构
domain: portfolio | equity | theme | event | foundation
member: family
acct: "a-share | fund | hk | us | cash | all | -"
confidence: high | medium | low
---
```

> `layer` 由所在目录决定，不手写错：05-resources→L1，04-meta→L1/L3，03-foundation→L2/L4，
> 06-themes 与 02-assets→L2，07-events→L2/L5，01-portfolio 与 08-reviews 与 00-dashboard→L5。

> ⚠️ **空值必须加引号**：`acct: "-"`，不能写 `acct: -`。裸 `-` 在 YAML 里是序列起始符，
> 会让整个 frontmatter 变成非法 YAML（Dataview / pandoc / pyyaml 全读不了），
> 而本库 `kb_lint` 的手写 parser 放得过 —— 故已加 `FRONTMATTER_YAML` 规则专查此项。

### 4.2 命名规范

| 对象 | 规则 | 示例 |
|------|------|------|
| 标的页 | `{代码}-{中文名}.md`（代码在前便于检索） | `300750-宁德时代.md` |
| 赛道页 | 英文小写 slug + 连字符 | `ev.md` `chip-localization.md` |
| 事件页 | `{YYYY-MM-DD}-{slug}.md` | `2026-11-28-policy.md` |
| 复盘页 | 周 `YYYY-Www.md` / 月 `YYYY-MM.md` | `2026-W48.md` |
| 记录页 | `YYYY-MM-DD-{slug}.md` | `2026-11-28-position.md` |

> 本域**允许中文文件名**（标的页），这是与 healthy 域"禁止中文文件名"的唯一例外。

### 4.3 标签体系

详见 `04-meta/tag-registry.md`。维度：`kind:` / `invest:` / `acct:` / `state:` / `year:`。
- `state:skeleton` 标记骨架/待投喂页，豁免断链与孤立检查，投喂内容后移除。
- 脚本 `kb_lint.py` 合并健康域 `kb-tags-guide.md` 与本域 `tag-registry.md`，两域标签全局可用。

### 4.4 数值三件套（R3）

持仓表 / 交易表 / 财务表必须同时含：**数值 + 币种/单位 + 数据时点**。
`type: position|transaction` 的页面缺「数据时点」列 → lint 报 `MISSING_TIME_POINT`。

### 4.4bis 公司页锚点字段（tracking_anchors）

`02-assets/{代码}-{中文名}.md` 的 frontmatter 必带 `tracking_anchors`，每家 3–5 个：

```yaml
tracking_anchors:
  - id: global_share          # 稳定英文标识，事件卡 anchor_links 引用它
    desc: 全球动力电池份额
    current: "39.1%"          # 数值三件套（R3）：值 + 单位 + 数据时点
    status: 确认              # 确认 / 削弱 / 推翻 / 待观察
    last_update: 2026-11      # 数据时点，≠ 入库日期
    source: SRC-20261128-001  # 来源登记 ID，先登记后引用
    falsify_if: 连续两个季度低于 35%
    verify_status: 已核       # 待核 / 已核（示例值未回溯一手来源前为"待核"）
```

> 锚点状态变更只能由 A/B 级事件 + 人工确认触发；`current` 未核实时标 `verify_status: 待核`，禁止当既成事实引用。

### 4.5 段落级溯源

- 事实性内容后加 `^[来源: source-registry ID / imports/xxx]`。
- 推断加 `🔄 推测:` 前缀且 `confidence: low`。
- 原文摘录用 `> 原文：` 引用块，禁止改写数值。

---

## 五、WorkBuddy 自动化任务（价值驱动节奏）

### 5.1 每日巡检（15–20 min）

1. 扫描 `05-resources/` 新增资料 → 登记 manifest + source-registry（`SRC-…`）
2. 对每条候选按「价值五问」初筛 → 生成事件卡（`EVT-…`）到 `07-events/YYYY-MM/`
3. 按 A/B/C/D 分级：**A/B 级标记 `needs_human_review` 等人确认，C/D 级只留索引**
4. 人工确认 A/B 后 → 更新公司页/赛道页锚点 + 刷新 `00-dashboard`
5. 检查断链/孤立/标签/三件套/索引一致性 → 追加 shturl

### 5.2 每周整理（周一，30 min）

1. 清理 inbox → 归档到 05-resources 类型目录
2. 打开 `00-dashboard` 逐项对照关注池锚点：确认/削弱/推翻/待观察
3. **标记"本周无更新的锚点"** → 无更新本身是缺口信号
4. 统计本月 A/B 级占比 → 低于 20% 提示收紧关注池
5. 跑 `python3 scripts/kb_lint.py --json` → 生成周复盘到 `08-reviews/weekly/`

### 5.3 每月复盘（1 h）

1. 复盘 A/B 级事件中多少真正改变了判断 → 命中率低则收紧入池标准
2. 检查哪个锚点长期无公开数据源 → 换信息源或降级该锚点
3. 更新 `08-reviews/monthly/`，**只记判断偏差，不记股价涨跌**

### 5.4 季度复核

- 验证锚点逐条核对（证伪信号是否出现）
- judgment-log 判断结果回填
- 赛道页 `next_review` 过期提醒

---

## 六、安全与边界

| 约束 | 说明 |
|------|------|
| 禁止 AI 修改 05-resources/ | 原始资料只读区 |
| 禁止明文敏感 ID | 账号/银行卡/身份证/完整手机号仅末 4 位 |
| 禁止荐股输出 | 不给目标价/买卖指令/收益承诺 |
| 禁止事后美化判断 | judgment-log 记录当时依据，不改写 |
| 禁止硬编码用户路径 | 脚本用相对路径或 `$HOME` |
| 禁止删除原始资料 | 任何情况下不删 05-resources/ 原件 |

---

## 七、查询预处理规则

> 回答投资问题前必须检索本域，不得凭记忆作答。入口：`python3 scripts/kb_search.py "{问题}"`。

1. 术语转译 → `03-foundation/glossary.md` + `taxonomy.md`
2. 定位对象 → `00-dashboard.md` + `04-meta/index.jsonl`
3. 多源检索 → tags + title + 正文 + 别名
4. 溯源核对 → `04-meta/source-registry.md`
5. 三类分离 → 客观数据 / 公开解读 / AI 推断分开标注
6. 置信度 → `✅ 确定` / `🔄 推测` / `❓ 待确认`

---

## 八、目录速查

| 目录 | 角色 | 维护者 | 权限 |
|------|------|--------|------|
| `AGENTS.md` | 投资域分契约 | 人类定稿 | 人类 R/W，AI R |
| `00-dashboard.md` | 总览入口 | AI | AI W |
| `05-resources/**` | 原始资料 | 人类 | 人类 W，AI R |
| `01-portfolio/**` | 个人持仓事实 | AI 提取、人类确认 | AI R/W |
| `02-assets/**` `06-themes/**` | 客观知识 | AI | AI R/W |
| `07-events/**` | 事件流 | AI | AI R/W |
| `08-reviews/**` | 复盘判断 | AI 提取、人类确认 | AI R/W |
| `09-templates/**` | 模板 | AI | AI W |
| `12-stock-views/**` | 单股档案窗口（只读聚合） | 脚本生成 | AI R/W（仅脚本，勿手改） |
| `13-market-views/**` | 市场/行业/板块窗口（只读聚合） | 脚本生成 | AI R/W（仅脚本，勿手改） |
| `10-chan/**` | 缠论技术面复盘记录 | AI | AI R/W（受 R5 约束） |
| `11-qiankun/**` | 乾坤九法入场时机判定 | AI | AI R/W（受 R6 双闸门约束） |
| `05-resources/qiankun/**` | 九法原始资料（只读） | 人类 | AI R |
| `04-meta/**` | 索引/标签/来源/版本 | AI | AI R/W |

---

> 模板：`09-templates/` | 标签：`04-meta/tag-registry.md` | 来源：`04-meta/source-registry.md` | 索引：`04-meta/index.jsonl` | 库根日志：`../../shturl`
