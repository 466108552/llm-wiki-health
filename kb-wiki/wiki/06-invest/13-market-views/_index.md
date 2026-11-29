---
title: "市场/行业/板块窗口索引"
aliases: [市场窗口, 板块窗口, market-views]
tags: [kind:index, invest:foundation, meta:navigation]
created: 2026-11-29
updated: 2026-11-29
status: published
type: index
layer: L5
domain: general
member: family
confidence: high
generated_by: scripts/build_market_views.py
---

# 市场/行业/板块窗口索引

> [!NOTE] **只读聚合视图**：自上而下看整体，用于判断个股投资空间。
> 刷新：`python3 scripts/build_market_views.py`。改数据请改权威页，勿手改本目录。
> 聚焦两个空间维度：市场水位+行业景气、板块位次+比价（R5 参考，不参与价值判断）。

## 1. 市场水位
- [[wiki/06-invest/13-market-views/market\|市场水位窗口]]（大盘环境 + 宏观指标 + 周期位置）
- [[wiki/06-invest/13-market-views/index-qiankun\|大盘指数 × 乾坤九法]]（上证 / 深证 × 价·向·量 + 势，脚本日更）

## 2. 行业 / 板块窗口
| 赛道 | 行业窗口 | 景气锚点 | 板块标的 | 赛道权威页 |
|------|---------|---------|---------|-----------|
| 6G 与低轨卫星 | [[wiki/06-invest/13-market-views/sector-6g-leo\|窗口]] | 3 | 19 | [[wiki/06-invest/06-themes/6g-leo\|赛道页]] |
| 人工智能 | [[wiki/06-invest/13-market-views/sector-ai\|窗口]] | 3 | 7 | [[wiki/06-invest/06-themes/ai\|赛道页]] |
| 大飞机 | [[wiki/06-invest/13-market-views/sector-aircraft\|窗口]] | 3 | 8 | [[wiki/06-invest/06-themes/aircraft\|赛道页]] |
| 自动驾驶 | [[wiki/06-invest/13-market-views/sector-autonomous-driving\|窗口]] | 6 | 17 | [[wiki/06-invest/06-themes/autonomous-driving\|赛道页]] |
| 芯片国产化 | [[wiki/06-invest/13-market-views/sector-chip-localization\|窗口]] | 3 | 7 | [[wiki/06-invest/06-themes/chip-localization\|赛道页]] |
| 新能源车 | [[wiki/06-invest/13-market-views/sector-ev\|窗口]] | 3 | 5 | [[wiki/06-invest/06-themes/ev\|赛道页]] |
| 可控核聚变 | [[wiki/06-invest/13-market-views/sector-fusion\|窗口]] | 3 | 8 | [[wiki/06-invest/06-themes/fusion\|赛道页]] |
| 电力 | [[wiki/06-invest/13-market-views/sector-power\|窗口]] | 3 | 8 | [[wiki/06-invest/06-themes/power\|赛道页]] |
| 远程医疗 | [[wiki/06-invest/13-market-views/sector-remote-medical\|窗口]] | 3 | 2 | [[wiki/06-invest/06-themes/remote-medical\|赛道页]] |
| 智慧养老 | [[wiki/06-invest/13-market-views/sector-smart-elderly\|窗口]] | 3 | 6 | [[wiki/06-invest/06-themes/smart-elderly\|赛道页]] |

> 数据流：原件 `05-resources` → 抽取 `07-events` → 行业编译 `06-themes` → 窗口聚合 `13-market-views`。
> 窗口不新增判断层，比价维度按 R5 只作参考，不构成买卖结论。

## 关联
- [[wiki/06-invest/00-dashboard\|总览仪表盘]] · [[wiki/06-invest/12-stock-views/_index\|单股档案窗口]] · [[wiki/06-invest/06-themes/_index\|赛道域]]
