---
title: "首根 K 线原理：9:30–9:35 定当天"
aliases: [首根K线, 开盘定势]
tags: [qk:concept, kind:glossary, invest:foundation]
created: 2026-11-29
updated: 2026-11-29
status: published
type: glossary
layer: L2/L4
domain: qiankun
member: family
confidence: high
evidence_src: SRC-20261129-QK-001
---

# 首根 K 线原理：9:30–9:35 定当天

> [!NOTE] 乾坤九法的定义：**早上开盘 9:30–9:35 这一根 5 分钟 K 线**，就是当天主力意图的浓缩。
> 原文实证：近五个交易日验证，正确率 100%；实务运用正确率约 70%（样本小，仅作经验参考）。

## 一、为什么首根 K 线有效

原文给出的机理（Word《乾坤九法（一）理论与实战》）：

1. **主力有仓位节奏**：主力按周期做仓位配置，每天先把 **30%–40% 仓位**在开盘第一时间布单进去。
2. **散户不会抢开盘**：正常人开盘信息不足，多选择先观察，不会一开盘就冲进去。
3. **剩下的 60%–70%** 在盘中跟随操作。

> 结论（原文）：**第一根 K 线就是主力的心思跟策略，并主导着整天的行情。**

图谱 005 的三条补充：
- ① 市场气氛的第一个反应；
- ② 市场多空无绝对定方向；
- ③ 主力影响大层面走势。

## 二、首根 K 线的三种读法

| 首根线 | 主力动作（原文） | 时机提示（非建议） |
|--------|----------------|------------------|
| **红** | 主力买入 | 当天上涨机率高，可做多单的时机窗口 |
| **黑** | 主力卖出 | 当天可减仓或退场的时机窗口 |
| **十字** | 多空主力纠结 | 等待方向，或高抛低吸 |

> [!WARNING] 以上是**时机信号**，不是买卖指令（R6.3）。是否执行由人结合价值闸门决定。

## 三、同花顺客观标注实现

公式包 `指数大势判断（同花顺）(1).hxf`（`SRC-20261129-QK-005`）解出的核心逻辑：

```
openTime := 093500;                                  // 开盘窗口 9:35
bUp   := (TIME == openTime) AND (C > O*1.0001);      // 首根收红 → 箭头1
bDown := (TIME == openTime) AND (C < O*0.9999);      // 首根收黑 → 箭头2
TodayBars := BARSLAST(DAY != REF(DAY,1));            // 今日已走 K 线数
FirstC := REF(C, TodayBars);                         // 首根收盘
FirstO := REF(O, TodayBars);                         // 首根开盘
PARTLINE(FirstO, FirstC>FirstO*1.0001, colorred,
               FirstC<FirstO*0.9999, colorgreen,
               (FirstC<FirstO*1.0001) AND (FirstC>FirstO*0.9999), coloryellow);
```

- 涨跌阈值 ±0.01%，红/绿/黄三色对应收红/收黑/收十字。
- 公式只做**客观标注**（画箭头、着色），不含任何交易指令——符合 R6.3。
- 原始文件为 HXPKG1.0 打包格式，需在同花顺中导入使用；本库只留存原件并转录逻辑。

## 四、时效性边界

- 首根 K 线判读**只对当日有效**，隔日必须重新读，不得沿用。
- 原文明确："验证周期为近五个交易日"——这是**极短样本**，不能外推为长期规律。
- 大盘与个股应用方式不同：PDF 案例先判大盘格局（指数突破、选股不选市），再对个股用同一读法。

## 五、关联
- [[wiki/06-invest/11-qiankun/01-concepts/three-factors|三要素]] · [[wiki/06-invest/11-qiankun/01-concepts/nine-patterns|九种格局]] · [[wiki/06-invest/11-qiankun/02-signals/signal-dictionary|判读信号辞典]]

- 🚨 **规则权威入口**：[[wiki/06-invest/11-qiankun/01-concepts/jiufa-rulebook|乾坤九法规则手册（PL-RULEBOOK-003）]]——本页口径已固化为对应 QK-JF 规则卡，冲突以手册为准。
