---
title: "投资域标签注册表"
aliases: []
tags: [kind:registry, invest:foundation, meta:tag]
created: 2026-11-29
updated: 2026-11-29
status: published
type: overview
layer: L1/L3
domain: general
member: family
confidence: high
---

# 投资域标签注册表

> [!NOTE] 先注册后使用。脚本 `kb_lint.py` 会合并健康域 `kb-tags-guide.md` 与本表。

## kind: 类型维度
| 标签 | 用途 |
|------|------|
| `kind:index` | 各级索引页 |
| `kind:dashboard` | 总览仪表盘 |
| `kind:account` | 账户清单 |
| `kind:position` | 持仓快照 |
| `kind:watchlist` | 观察清单（已判断未参与，L5 决策事实） |
| `kind:transaction` | 交易流水 |
| `kind:judgment` | 判断日志 |
| `kind:asset` | 标的页 |
| `kind:theme` | 赛道页 |
| `kind:event` | 事件页 |
| `kind:review` | 复盘页 |
| `kind:rule` | 规则/策略页 |
| `kind:glossary` | 术语页 |
| `kind:registry` | 登记表 |
| `kind:meta` | 元信息页 |
| `kind:tracking` | 缠论个股结构记录页 |
| `kind:signal` | 乾坤九法判读信号页 |
| `kind:entry` | 乾坤九法入场记录页 |
| `kind:view` | 单股档案窗口（只读聚合视图，脚本生成） |
| `kind:method` | 可复现分析方法规范页（含口径/参数/自检，如轮动、比率偏离） |
| `kind:template` | 可复制填空模板页（派生自规范页，非规范本身） |
| `kind:backtest` | 回测结果/统计对照页 |

## invest: 领域维度
| 标签 | 用途 |
|------|------|
| `invest:general` | 通用 |
| `invest:portfolio` | 持仓/账户 |
| `invest:equity` | 个股 |
| `invest:theme` | 赛道 |
| `invest:robot` | 机器人主题（两层竞赛：规模层本体装机 / 身体层人形供应链） |
| `invest:event` | 事件 |
| `invest:foundation` | 底座 |
| `invest:method` | 通用分析方法规范（跨标的复用，须写明口径、参数锁定与自检清单） |
| `invest:screening` | 筛选/排序（L5 榜单与其快照，绝对阈值口径，非客观知识） |
| `invest:daily-analysis` | 个股/指数单日分析输出（PL-DAILY-001 统一模板页；只登记结构事实，非买卖建议） |
| `invest:structure` | 横截面结构统计（轮动/比率偏离/离散度，描述器非预测器，R1/R5/R6） |
| `chem:supply-chain` | 化工产业链视图（上中下游关系、原料自给/依赖、议价力；只登记事实与依赖类型，不臆造卡脖子结论 R1/R3/R6） |
| `tech:chokepoint` | 技术自主可控/卡脖子核查（区分技术卡、资源卡、成本卡；披露一手与转述分层，不预判替代进度 R1/R3/R6） |

## freq: K线周期维度（技术面视图元数据）
| 标签 | 用途 |
|------|------|
| `freq:week` | 周线级别视图/判读（如全球指数九法+缠论周线方向） |
| `freq:day` | 日线级别视图/判读（如 PL-DAILY-001 个股单日分析、关键价位排序地图） |

## style: 估值-增长风格维度（02-assets 标的页分类元数据）

> [!NOTE] 风格标签是**客观数据的分类元数据**，不是评级、不是买卖建议（R1）。
> 判定口径见 `scripts/analyze_stock_style.py`（只读）与 `scripts/tag_stock_style.py`（写入）：
> 价值型＝低估值分位＋正的低速增长；成长型＝高增速＋PEG 有效；平衡型＝二者之间；
> 无法判定＝缺 PE 分位/增速，或大幅负增长（亏损/周期底，PE 失真）。
> 门槛为经验值且随数据刷新漂移，标签须随季度复查重跑，不当作永久身份。

| 标签 | 判定条件 | 说明 |
|------|---------|------|
| `style:value` | PE3y 分位 ≤30% 且增速 0–15% | 低估值 + 正低速增长；负增长的低 PE 是周期顶陷阱，不归此类 |
| `style:balanced` | 估值与增速居中 | 两端都不极端 |
| `style:growth` | 增速 ≥25% 且 PEG ≤1.5 | 高增长；PEG 缺失仅按增速判，标低置信 |
| `style:unrated` | 缺 PE 分位/增速，或增速 <−30% | 数据不足或亏损/周期底，PE 无意义，不臆测归类 |

## fin: 财务健康度维度（02-assets 标的页体检元数据）

> [!NOTE] 财务健康度标签是**财报事实的分类元数据**，不是评级、不是买卖建议（R1/R6）。
> 方法见 [[wiki/06-invest/03-foundation/financial-health-4d|财务健康度四维诊断]]；判定口径集中在
> `scripts/analyze_financial_health.py` 的 `RULES`，写入脚本 `scripts/tag_financial_health.py`。
> 数据时点：ROE 取 2025 年报（缺失时用 2026Q3 累计年化兜底并标注），其余取 2026Q3 累计报表；
> 阈值均为**经验参考值，须按行业校准**。多标签可共存（同一标的可同时命中多个 alert），
> 标签是时点快照，随季报刷新重跑，不当作永久身份。

| 标签 | 判定条件（经验阈值） | 说明 |
|------|---------|------|
| `fin:roe-alert` | ROE <8%，或 ROE >15% 且负债率 >70% | 盈利质量：偏低或靠杠杆撑起（杜邦拆解红旗） |
| `fin:lev-alert` | 存贷双高（货币与有息负债各 >20% 总资产），或高负债+高融资成本 | 杠杆结构：需查利息资本化/无息占款/存贷双高 |
| `fin:cash-alert` | 累计 OCF <0，或净现比 <0.5 | 利润落袋：现金流失血或利润未变现，Q3 累计口径 |
| `fin:inv-alert` | 存货增速超营收 >10pct 且自身 >20%，且合同负债未覆盖备货 | 库存风险：无订单支撑的积压；合同负债增速≥存货增速一半视为扩张备货，豁免 |
| `fin:clean` | 四维均未触发 | 仅表示经验阈值下无红旗，不等于好公司（R1） |
| `fin:unrated` | 关键字段缺失 | 数据不足不臆测 |

## chan: 缠论技术面维度（10-chan，仅复盘记录）
| 标签 | 用途 |
|------|------|
| `chan:rule` | 缠论域契约/规则页 |
| `chan:concept` | 核心概念页（分型/笔/线段/中枢/背驰/买卖点） |
| `chan:tracking` | 个股缠论结构记录页 |
| `chan:comparison` | 个股比价关系记录页（四比位次，仅复盘） |
| `chan:review` | 技术面月度复盘页 |

> [!WARNING] `chan:` 标签只用于 `10-chan/` 子域，禁止与基本面域标签混用（R5.4）。
> 缠论标签页必须遵守「只记录已发生、不输出操作」的定位。

## qk: 乾坤九法维度（11-qiankun，只定时机不改锚点）
| 标签 | 用途 |
|------|------|
| `qk:rule` | 乾坤九法域契约/规则页 |
| `qk:concept` | 核心概念页（三要素/九格局/量能/开盘定势） |
| `qk:signal` | 判读信号辞典页 |
| `qk:entry` | 入场点判定/个股时机记录页 |
| `qk:review` | 做T/时机复盘页 |
| `qk:dimension` | 九法**维度层**产物（`04-meta/qiankun-matrix.md` 与各标的页九法区；只描述分布，不判时机） |
| `qk:applied` | 九法**在指数上的应用**（`13-market-views/index-qiankun.md`；判大盘形态与势，不针对个股、不产入场窗口） |
| `qk:daily` | 九法**单日开盘判读**（PL-DAILY-001 ①板块，价向量势+T-1门控；只定时机，阶段/价值由人确认） |

> [!WARNING] `qk:` 标签默认只用于 `11-qiankun/` 子域。九法输出只能是「入场时机/做T节奏」，
> 禁止回写 `02-assets` 价值锚点、`00-dashboard` 判断、`08-reviews` 决策复盘（R6.2）。
>
> **例外一 `qk:dimension`**：九法维度矩阵（`04-meta/qiankun-matrix.md`）与标的页九法区
> 由 `scripts/build_qiankun_dimension.py` 生成，落点不在 `11-qiankun/`。它量的是「这只票习惯什么格」
> 的**分布**，不产生入场判断，也不进 M1–M10 综合分 —— 所以允许在 `04-meta/` 出现。
>
> **例外二 `qk:applied`**：大盘九法（`13-market-views/index-qiankun.md`）由
> `scripts/build_index_qiankun.py` 生成，落点也不在 `11-qiankun/`。它判的是**指数**的
> 三要素格局与三线势，属「大盘环境」而非个股入场；不给买卖、不给仓位、不写任何标的锚点。
> 与 `qk:dimension` 的区别：一个量**个股分布**，一个判**指数形态**。

## acct: 账户维度
`acct:a-share` · `acct:fund` · `acct:hk` · `acct:us` · `acct:cash` · `acct:all`

## state: 状态维度
`state:skeleton` — 骨架/待投喂页，豁免 ORPHAN 与 MISSING_INDEX 检查。

## meta: 元信息维度
复用健康域已注册：`meta:navigation` · `meta:schema` · `meta:map` · `meta:tag` · `meta:glossary` · `meta:query`

投资域新增：
| 标签 | 用途 |
|------|------|
| `meta:decision` | 决策类页面（观察清单、决策日志）：记录「当时怎么判」而非客观知识 |
| `meta:tracking` | 人工维护的追踪清单页：记录可证伪观察指标与当前值，数据以标的页/派生层为准 |
| `meta:auto` | 脚本全量生成、禁止手改的页面（榜单/矩阵/清单）；改口径要改脚本或 config |
| `meta:standard` | 跨场景统一口径的规范页（含参数锁定表、验证清单、已知边界） |

## year: 时间维度
`year:YYYY` 生成型，无需登记。

## 关联
- [[wiki/06-invest/03-foundation/taxonomy|分类法]] · [[wiki/06-invest/04-meta/index.jsonl|索引]]
