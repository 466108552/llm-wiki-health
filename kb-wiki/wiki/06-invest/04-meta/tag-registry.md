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

## invest: 领域维度
| 标签 | 用途 |
|------|------|
| `invest:general` | 通用 |
| `invest:portfolio` | 持仓/账户 |
| `invest:equity` | 个股 |
| `invest:theme` | 赛道 |
| `invest:event` | 事件 |
| `invest:foundation` | 底座 |
| `invest:screening` | 筛选/排序（L5 榜单与其快照，绝对阈值口径，非客观知识） |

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
| `meta:auto` | 脚本全量生成、禁止手改的页面（榜单/矩阵/清单）；改口径要改脚本或 config |

## year: 时间维度
`year:YYYY` 生成型，无需登记。

## 关联
- [[wiki/06-invest/03-foundation/taxonomy|分类法]] · [[wiki/06-invest/04-meta/index.jsonl|索引]]
