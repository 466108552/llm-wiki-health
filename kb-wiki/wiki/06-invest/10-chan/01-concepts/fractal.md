---
title: "缠论概念：分型"
aliases: [分型, fractal]
tags: [kind:rule, chan:concept]
created: 2026-11-29
updated: 2026-11-29
status: published
type: rule
layer: L2/L4
domain: chan
member: family
confidence: high
---

# 分型（Fractal）

> [!NOTE] 三根相邻 K 线构成的顶/底形态，缠论最小的结构单位。**本页只记录识别口径，不构成操作建议。**

## 一、定义

先对 K 线做**包含处理**（后一根高低点均被前一根包含时合并），再在相邻三根 K 线上判定：

| 类型 | 判定条件（i 为中间那根） |
|------|------------------------|
| **顶分型** | 第 i 根高点 > 第 i-1 根 且 > 第 i+1 根；且第 i 根低点 > 第 i-1 根 且 > 第 i+1 根 |
| **底分型** | 第 i 根低点 < 第 i-1 根 且 < 第 i+1 根；且第 i 根高点 < 第 i-1 根 且 < 第 i+1 根 |

## 二、记录口径（复盘用）

| 字段 | 说明 |
|------|------|
| 类型 | 顶分型 / 底分型 |
| 位置 | 日期 + 价格（数值三件套 R3：值 + 单位 + 数据时点） |
| K 线级别 | 日线 / 30 分钟 / 5 分钟（记录时必须写明级别） |
| 包含处理 | 是否已处理，处理方式 |
| 有效性 | 后续是否被否定（分型可被后续走势破坏） |

> [!WARNING] 分型只是形态记录，**不等于转折确认**。本域只登记"某日出现顶分型"，不推断"该卖"。

## 三、关联
- [[wiki/06-invest/10-chan/01-concepts/_index|概念索引]] · [[wiki/06-invest/10-chan/01-concepts/stroke|笔]]
- [[wiki/06-invest/10-chan/00-principles|定位声明]]

- 🚨 **规则权威入口**：[[wiki/06-invest/10-chan/01-concepts/chan-rulebook|缠论规则手册（PL-RULEBOOK-002）]]——本页口径已固化为对应 QK-CH 规则卡，冲突以手册为准。
