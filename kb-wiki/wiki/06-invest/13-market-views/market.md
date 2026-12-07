---
title: "市场水位窗口"
aliases: [市场窗口, 大盘水位, market-view]
tags: [kind:view, invest:foundation, meta:navigation]
created: 2026-11-29
updated: 2026-11-29
status: published
type: overview
layer: L5
domain: general
member: family
confidence: high
generated_by: scripts/build_market_views.py
---

# 市场水位窗口

> [!NOTE] **只读聚合视图**：从权威域抽取已有结论生成，不存副本、不编造。改数据请改权威页后重跑脚本。
> 聚焦「市场水位 + 行业景气」「板块位次 + 比价」两个空间维度；比价按 R5 只作参考，不参与价值判断。

## 1. 市场水位（大盘环境）

> 权威页：[[wiki/06-invest/11-qiankun/01-concepts/market-regime\|大盘格局与仓位对照]] · [[wiki/06-invest/03-foundation/stock-analysis-framework\|股票分析框架 §宏观指标]]

> 九法大盘判读（脚本日更）→ [[wiki/06-invest/13-market-views/index-qiankun\|上证 / 深证 × 价·向·量 + 势]]　含「52 周新低次日反转」「首根量 vs 全天量」「阈值标定」三节


### 1.1 大盘趋势 → 仓位对照（原表照录，⚠️数据存疑不执行）
| 趋势 | 判断 | 大盘强弱 | 仓位(原表) | 操作策略(原表) |
|------|------|---------|-----------|---------------|
| 上涨 | 向上 | 强 | 25 | 清仓 |
| 盘整 | 中性向上 | 偏强 | 50 | 满仓 |
| 下跌 | 中性 | 偏弱 | 75 | 高抛低吸 |

> [!WARNING] 原表仓位与趋势方向相悖（越弱越重仓），标 `待核`，**不据此调仓**。详见 [[wiki/06-invest/11-qiankun/01-concepts/market-regime\|存疑点]]。

### 1.2 宏观指标口径（框架清单，当前值待投喂）
- 利率：降息 → 市场不好、股市要跌；升息 → 市场活跃、股市要涨
- PMI：采购经理人指数
- PPI：生产者价格指数
- CPI：消费者物价指数
- 其他：动力进口价格指数、社会零售总额、原材料、景气指数、城镇固定投资
- 货币：储蓄余额、货币供应量、存款准备金、隔夜利率、货币逆回购

> [!WARNING] "降息→股市跌"为原作者个人口径，与主流框架相反，照录不采信。

### 1.3 周期位置
> 🟢 **已接自动化（2026-12-04）**：周度脚本判定 → [[wiki/06-invest/13-market-views/cycle-position|四阶段定位（周度视图）]]，框架与边界见 [[wiki/06-invest/03-foundation/cycle-positioning-framework|经济周期四阶段定位框架]]。
> 当前判定 **滞涨**（低增长 + 高通胀，增长分 −3 / PPI 同比 5.7%），首期待连续确认。四阶段 = 复苏 / 繁荣 / 滞涨 / 衰退；本层只定风格池方向，**不进仓位表、不改 gate**，执行层仍以趋势线主档为准（R1/R5/R6）。


## 2. 行业景气（各赛道窗口）

> 全部赛道 → [[wiki/06-invest/13-market-views/_index\|市场窗口索引]] · 赛道权威页 → [[wiki/06-invest/06-themes/_index\|赛道域]]
> 每个赛道窗口含：赛道逻辑 / 验证锚点 / 板块位次与比价 / 代表标的。景气状态由赛道锚点确认。

## 3. 板块位次与比价（R5 参考，不参与判断）

> 比价关系衡量同类标的的相对位次与资金流向。本库按 R5 只登记参考位次，**不构成买卖结论**。
> 方法论：[[wiki/06-invest/10-chan/00-three-systems\|三面框架 §比价关系]]。各板块具体位次见对应赛道窗口 §3。
> 周线方向全量排名 → [[wiki/06-invest/13-market-views/sector-weekly-direction\|申万414板块周线方向排名]]（低点周→当前周，方向参考，不荐股）
> 全球大盘周线方向 → [[wiki/06-invest/13-market-views/global-index-weekly-direction\|全球主要大盘指数周线方向排名]]（12 码可算 + 8 码缺口登记，不荐股）
> 个股与指数周线方向 → [[wiki/06-invest/13-market-views/stock-weekly-direction\|个股与指数周线方向排名]]（169 只本地日K派生，方向参考，不荐股）

## 关联
- 窗口索引 → [[wiki/06-invest/13-market-views/_index\|市场窗口索引]] · 单股窗口 → [[wiki/06-invest/12-stock-views/_index\|单股档案]]
- 总览 → [[wiki/06-invest/00-dashboard\|仪表盘]] · 契约 → [[wiki/06-invest/AGENTS\|投资域 R1–R6]]
