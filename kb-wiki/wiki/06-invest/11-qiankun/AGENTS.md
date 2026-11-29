---
title: "乾坤九法域契约"
aliases: [qk-agents]
tags: [qk:rule, kind:rule, invest:foundation]
created: 2026-11-29
updated: 2026-11-29
status: published
type: rule
layer: L2/L4
domain: qiankun
member: family
confidence: high
---

# AGENTS.md — 乾坤九法域契约（11-qiankun）

> [!NOTE] 本契约只管 `wiki/06-invest/11-qiankun/`。投资域总契约见 [[wiki/06-invest/AGENTS|06-invest/AGENTS]]；
> 基本面价值判断归 `02-assets`/`06-themes`/`08-reviews`，技术面复盘归 [[wiki/06-invest/10-chan/AGENTS|10-chan]]。

---

## 一、定位：价值定标的 + 九法定时机（双闸门）

```
第一道闸门                          第二道闸门
02-assets 价值锚点  ──通过──▶  11-qiankun 九法信号  ──通过──▶  入场 / 做T节奏
（买什么、值不值得买）              （何时进、何时加减）
     价值域                              本域
```

- **串联，不并联**：九法只在价值闸门通过的标的上运行。价值未过 → 九法信号**无效**，不得建入场页。
- **不反向**：九法信号（含"主力看空"）不得用来推翻价值锚点、不得写进 `00-dashboard` 判断栏、
  不得写进 `08-reviews` 决策复盘。它只能改变**时机与仓位节奏**。
- **与 R5 的关系**：R5 约束 `10-chan`（缠论只复盘、不参与判断）继续有效，本域不放宽它。
  本域是独立的第二套体系，有自己的 R6 红线。两域信号冲突时，**以价值锚点为准，九法仅作时机提示**。

## 二、R6 红线（违反即拦截）

| 编号 | 红线 | 说明 |
|:----:|------|------|
| **R6.1** | **只定时机，不改价值** | 九法输出仅限「入场时点 / 做T节奏 / 仓位调整」；禁止修改 02-assets 锚点、00-dashboard 判断、08-reviews 决策复盘 |
| **R6.2** | **双闸门顺序不可颠倒** | 入场页必须引用价值闸门结论（链到公司页锚点）；无价值结论不得建页 |
| **R6.3** | **不荐股、不预测、不承诺** | 禁写"必涨/目标价/建议买入"；只写"九法信号=开红看多 → 时机窗口，是否执行由人决定" |
| **R6.4** | **数值三件套** | 价位/指数点位/量能数值 + 币种或单位 + **数据时点**（≠ 入库日期），继承 R3/R5.5 |
| **R6.5** | **原文证据优先** | 每条判读必须附原始资料 ID（`SRC-…`）与证据句；图谱口诀不得脱离语境改写成荐股话术 |
| **R6.6** | **做T当日出清** | 做T加仓部分当日必须了结（做T原则 §4），不得隔夜转为底仓 |

> 违反 R6.1 + R6.3 等同踩 R4（不追噪音）+ R5（技术面不越界），一律拦截。

---

## 三、目录结构与角色

```
11-qiankun/
├── AGENTS.md           本契约（R6 红线）
├── 00-principles.md    定位声明：双闸门、与价值域/缠论域的边界
├── 01-concepts/        L2/L4 核心概念（三要素 / 首根K线 / 九格局 / 做T原则）
├── 02-signals/         L2 判读信号辞典（15 组组合 → 信号）
├── 03-entry/           L5 入场判定（双闸门通过后才建页）
├── 04-reviews/         L5 时机复盘（信号兑现率 / 纪律执行）
└── 05-templates/       L2/L4 页面模板
```

原始资料（只读）在 `../05-resources/qiankun/`：Word/PDF/Excel/TXT/同花顺公式/11 张图谱，
清单见 `../05-resources/_manifest.csv`，来源登记见 [[wiki/06-invest/04-meta/source-registry|来源登记表]]。

---

## 四、乾坤九法核心口径（L4 强约束）

### 4.1 定义
> 乾坤九法 = 早上开盘 **9:30–9:35 这一根 5 分钟 K 线**（原文实证：近五个交易日验证，正确率 100%；实务约 70%）。

- 主力每日先将 **30%–40% 仓位**在开盘第一时间布单，剩余 60%–70% 盘中跟随操作 → **首根 K 线是主力心思与策略**，主导当天行情。
- 开盘交易至关重要：① 市场气氛第一个反应；② 市场多空无绝对定方向；③ 主力影响大层面走势（图谱 005）。

### 4.2 三要素（图谱 003）
| 要素 | 判读维度 | 含义 |
|------|---------|------|
| **价** | 开高 / 开平 / 开低 | 代表市场气象 |
| **向** | 收红 / 收黑 / 收十字 | 代表主力观点 |
| **量** | 量能增 / 减 / 微增 / 微缩 / 萎缩 / 放大 | 至关重要，关系前面信息的成与败 |

### 4.3 九种格局（图谱 004）
开低十字 · 开低红 · 开低黑 ｜ 开平十字 · 开平红 · 开平黑 ｜ 开高十字 · 开高红 · 开高黑

### 4.4 基本判读（Word 总结）
- 开红 → 主力看多 → 当天可做多单（时机窗口）
- 开黑 → 主力看空 → 当天可减仓或退场（时机窗口）
- 开十字 → 主力意见不一致 → 等待方向，或高抛低吸

> 以上均为**时机信号**，不是买卖建议（R6.3）。是否执行由人结合价值闸门决定。

### 4.5 同花顺实现（公式包，SRC-20261129-QK-005）
```
openTime := 093500;
bUp   := (TIME == openTime) AND (C > O * 1.0001);   // 首根收红 → 画箭头1
bDown := (TIME == openTime) AND (C < O * 0.9999);   // 首根收黑 → 画箭头2
TodayBars := BARSLAST(DAY != REF(DAY,1));
FirstC := REF(C, TodayBars);
FirstO := REF(O, TodayBars);
PARTLINE(FirstO, FirstC>FirstO*1.0001, colorred,
               FirstC<FirstO*0.9999, colorgreen,
               (FirstC<FirstO*1.0001) AND (FirstC>FirstO*0.9999), coloryellow);
```
- 首根 K 线首收盘 vs 首开盘：涨 >0.01% 红、跌 >0.01% 绿、区间内黄（十字）。
- 该公式只做**客观标注**，不含任何交易指令。

---

## 五、页面规范

| 页面 | 必填字段 |
|------|---------|
| 概念页 | `tags: [qk:concept, ...]`、`layer: L2/L4`、原文来源 ID |
| 信号卡 | `signal_id`、`pattern`、`volume`、`close`、`market_mood`、`main_force`、`phase`、`evidence_src`、`evidence_quote` |
| 入场判定页 | `code`、`value_gate`（链到公司页锚点 + 结论）、`qk_signal`、`entry_window`、`state` |

- 所有页面双向链接 ≥ 2（骨架页 `state:skeleton` 豁免）。
- 图谱引用用 Obsidian 嵌入：`![[wiki/06-invest/05-resources/qiankun/images/乾坤九法004.jpg]]`。

## 六、自动化边界
- 本域**不设**自动建仓/下单任务；LLM 只做抽取、判读、登记、复盘提醒。
- 每次入场判定后向库根 `shturl` 追加操作记录。

## 七、关联
- 定位声明 → [[wiki/06-invest/11-qiankun/00-principles|00-principles]]
- 价值域契约 → [[wiki/06-invest/AGENTS|06-invest/AGENTS]]
- 缠论域（R5 不受影响） → [[wiki/06-invest/10-chan/AGENTS|10-chan/AGENTS]]
- 来源登记 → [[wiki/06-invest/04-meta/source-registry|source-registry]]
