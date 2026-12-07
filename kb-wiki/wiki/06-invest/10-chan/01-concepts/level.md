---
title: "缠论概念：级别"
aliases: [级别, level]
tags: [kind:rule, chan:concept]
created: 2026-12-02
updated: 2026-12-02
status: published
type: rule
layer: L2/L4
domain: chan
member: family
confidence: high
---

# 级别（Level）

> [!NOTE] 级别是串联缠论所有概念的**时空框架**。缠师原话："**没有级别，任何的买卖点都是白搭**"。本页只记录定义与本库口径，不构成操作建议（R5/C3）。

## 一、定义

- 级别 = 走势类型所处的**时间尺度与结构层级**：同一段走势在不同级别上，结构与意义完全不同。
- 一个日线级别的买点，在 5 分钟图上可能只是普通波动 → 脱离级别谈买卖点无意义。
- 级别由**递归**生成：次级别走势类型构成上一级别的中枢构件（笔/线段/中枢逐层上移）。

## 二、使用原则

| 原则 | 含义 |
|------|------|
| **大级别定方向，小级别找买卖点** | 大级别看走势类型（盘整/上涨/下跌），小级别在结构里定位具体点位 |
| 级别不可混用 | 日线级别的中枢不能用 5 分钟笔去替代；跨级别比较须显式声明 |
| 区间套 | 大级别→次级别逐级缩小定位范围，须人工确认，脚本不代判 |

## 三、本库口径（守界）

| 场景 | 级别处理 |
|------|----------|
| `10-chan/02-tracking` 个股结构 | 日线 / 30F 两级分开记（见 `build_chan_structure.py --freq`），不混算 |
| `13-market-views` 全球指数判读 | **周线单级别**，层次一走势类型 / 构件链 / 背驰均在同一级别；SELF-DEFINED 级别上移 |
| 级别递归 / 区间套 | **不做**（R5）：脚本只输出已发生结构，不跨级别套算买卖点 |

> [!WARNING] 本库所有级别迁移（日→周）均为 SELF-DEFINED 适配口径，非缠论原文直用；页面须显式标注级别，禁止跨级别沉默比较。

## 四、关联
- 构件递归 → [[wiki/06-invest/10-chan/01-concepts/movement-type|走势类型三层框架]] · [[wiki/06-invest/10-chan/01-concepts/pivot|中枢]]
- 应用 → [[wiki/06-invest/13-market-views/global-index-chan-jiufa|全球指数周线判读]] · [[wiki/06-invest/10-chan/00-principles|定位声明]]

- 🚨 **规则权威入口**：[[wiki/06-invest/10-chan/01-concepts/chan-rulebook|缠论规则手册（PL-RULEBOOK-002）]]——本页口径已固化为对应 QK-CH 规则卡，冲突以手册为准。
