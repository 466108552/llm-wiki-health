---
title: "找高低点方法（通用规范）"
aliases: [highlow-method, HIGHLOW-METHOD, 高低点锚定法]
tags: [kind:concept, qk:concept, invest:method, meta:standard]
created: 2026-12-03
updated: 2026-12-03
status: published
type: reference
layer: L2/L4
domain: qiankun
member: family
confidence: medium
---

# 找高低点方法（通用规范）

> [!IMPORTANT] **适用范围：后续所有需要找高低点、画趋势线、判断突破/跌破、合成K线的场景，一律按本办法执行。**
> 参数变更必须显式声明并写入分析记录；不得随手挑局部高低点、不得换口径后沿用旧结论。
> 本办法只描述**已发生的结构**，不预测方向、不判背驰、不是买卖点（R1/R5/R6）。
> 端点价口径来自用户明确指定；MA 5/12/72 来自乾坤九法原文（SRC-20261129-QK-002）；「MA 交叉锚定 + 前后端点配对 + 合成K线」为本项目自建 **SELF-DEFINED**。

## 一、一句话定义

**缠论笔端点定「点」，MA5×MA72 交叉定「锚」；每个交叉取前后两个同类型端点，配对合成一根K线，高点连高点、低点连低点。**

## 二、数据口径（锁定）

| 项 | 锁定值 | 说明 |
|---|---|---|
| 数据源 | 新浪日K `getKLineData scale=240`，不复权 OHLCV | 或 `--from-json` 指定同结构数据 |
| 预置期 | ≥ `slow + 120` 根 | 算均线/包含处理需要交叉前数据 |
| 端点价 | **开盘价或收盘价**（默认 close） | 🚨 用户口径：**不用 K 线 high/low**；real high/low 仅并列对照 |
| 分型位置 | 用 high/low 标准识别 | 只有分型**中心那根**的取价换成 open/close |
| 笔 | 严格老笔，顶底交替，分型中心索引差 ≥ 4 | 不用新笔（索引差 3、顶底共用 K 线） |
| 锚点均线 | 日K收盘价简单均线 MA5 × MA72 | 九法 5/12/72 口径；交叉当日收盘确认，**无前视** |
| 检验起点 | 默认 2024-01-01 | 按需改，但必须写进参数指纹 |

## 三、六步流程

| 步骤 | 操作 | 关键规则 |
|---|---|---|
| 1 | 抓日K OHLCV | 按日期排序、去重；保留 2023 预置期 |
| 2 | 缠论端点 | 包含处理 → 三根分型 → 严格老笔(`min_gap=4`) → 端点；端点价 = 分型中心原始K线的 open/close |
| 3 | MA 交叉锚点 | 上一根 fast≤slow 且当日 fast>slow = **金叉**；反向 = **死叉**；当日收盘确认 |
| 4 | 前后配对 | **金叉取前低 + 后高，死叉取前高 + 后低**；类型必须严格匹配，错配则跳过 |
| 5 | 合成K线 | `open=前点价`、`close=后点价`、`high=max(O,C)`、`low=min(O,C)`；实体按实际 O/C 红涨绿跌 |
| 6 | 高低点连线 | `high_points` 按序号连高点线，`low_points` 连低点线；供后续突破/跌破分析 |

### 两种后点口径（不可混用）

| 口径 | 定义 | 用途 | 600309 结果 |
|---|---|---|---|
| **limited** | 后点必须在**下一交叉之前** | 端点清单视图，防跨段串点 | 29 条关系（有 3 根缺后点） |
| **relaxed** | 后点取**交叉后最近同类型端点**，不限下一交叉 | 合成K线，保证每段闭合 | 32 条关系 / 16 根全闭合 |

🚨 放宽口径会让合成K线**跨段、区间重叠**：600309 第 8 根（2025-11-24 死叉）跨 64 根，O=68.71 → C=84.96，实体实际为红，与「死叉=绿」标签不一致。**按实际 O/C 着色，不强行改色**；跨段事实如实保留。

## 四、参数锁定表（每次分析必须记录）

| 参数 | 默认 | 改动影响 |
|---|---|---|
| `field` | `close` | 改 `open` 会改变端点价与穿越判定 |
| `min_gap` | 4 | 改 3（新笔）端点数显著增加 |
| `fast` / `slow` | 5 / 72 | 交叉次数随之变化，连带配对数 |
| `start` | 2024-01-01 | 影响样本量与分年统计 |
| `post mode` | limited / relaxed | 决定能否合成闭合K线 |
| `confirm` | 0 | 无前视压力测试时 >0 |

输出 `params` 与 `audit.param_fingerprint`（参数 JSON 的 SHA256 前 12 位）用于复算比对。

## 五、输出契约

`highlow_method.py` 输出 JSON 字段：

```
meta       数据来源、根数、首尾日期、口径声明
params     锁定的全部参数
audit      自检结果（见下）
endpoints  缠论端点（日期/kind/端点价/real high-low）
crosses    MA 交叉（日期/类型/交叉当日 MA 值）
pairs_limited  端点-交叉关系数组（limited，side=前/后）
pairs_relaxed  端点-交叉关系数组（relaxed，side=前/后）
candles    合成K线（OHLC、前后端点日期、span_bars、区间真实高低）
lines      high_points / low_points 两个连线序列
```

## 六、验证清单（每次复用必跑）

`audit` 必须全部为 true，否则结果不得采用：

1. `kind_alternating` —— 端点顶底严格交替
2. `pre_type_ok` —— 金叉前必为低点、死叉前必为高点
3. `post_type_ok` —— 金叉后必为高点、死叉后必为低点
4. `no_lookahead` —— 前端点 < 交叉日 < 后端点
5. `candles_closed` —— 每根合成K线 high≥low 且 O/C 落在极值上
6. **参数敏感性** —— 至少跑 3 组参数（如 min_gap 3/4/5 或 field open/close）；结论不一致必须标「口径敏感」，**不得下定论**

> 教训：600309 缠论 A/C 端点主口径转多放量 3 次 3/3 判对，但换 min_gap=3/5 立刻掉到 50%；36 种口径转多 win20 在 50%~100% 跳。小样本 + 参数敏感是这套方法的主要风险。

## 七、已知边界

- 合成K线区间**彼此重叠**（600309 跨 7~64 根，平均 28 根），不是严格时间序列。
- 高点线/低点线是**机械连点**，不是缠论笔，不判背驰、不推级别。
- 信号稀疏：600309 三年仅 16 次交叉（金叉 8 / 死叉 8），统计效力有限。
- 端点价用开/收与「K线真实最高/最低」不同：用户明确选前者，两者在表里并列，**不混用**。
- MA 交叉只做锚点，不单独构成买卖信号；方向判断另见 MA 排列（§⑦i）。
- 九法四参数（价/向/量/势）可作为穿越后的**过滤器**（一致性≥2 且 10 日冷却），属另一个模型，见 JTL-001。

## 八、复用命令

```bash
# 从已有日K JSON 复算
python3 scripts/highlow_method.py \
  --from-json wiki/06-invest/04-meta/price-model/600309-daily-full.json \
  --out wiki/06-invest/04-meta/price-model/600309-highlow-method.json

# 直接抓新标的
python3 scripts/highlow_method.py --symbol 000001 --start 2024-01-01

# 改参数（必须记录指纹）
python3 scripts/highlow_method.py --symbol 600309 --field open --min-gap 5 --fast 5 --slow 12
```

Python API：`from scripts.highlow_method import analyze, fetch_daily`，`analyze(bars, params)` 返回上述完整结构。

## 九、关联条目

- 🚨 **规则权威入口**：[[wiki/06-invest/11-qiankun/01-concepts/trendline-rulebook|乾坤趋势线规则手册（PL-RULEBOOK-001）]]——本页的合成K线/端点口径已固化为 QK-TR-01/02 规则卡，冲突以手册为准。
- 下游规则：[[wiki/06-invest/11-qiankun/01-concepts/trendline-resistance-support|压制线与支撑线画法]]（A顶-C顶 / A底-C底 连线、滚动更新与距离口径）
- 一手口径：[[wiki/06-invest/11-qiankun/01-concepts/nine-patterns|九种格局]]（价/向/量）、SRC-20261129-QK-002（5/12/72 均线）
- 实现与实证：CAT-001（A/C 端点转择）、TB-001（局部 pivot 转择）、JTL-001（九法参数化过滤）、DHL-001（端点清单）、SYN-001（合成K线）
- 数据表：`04-meta/price-model/synthetic-candles.json`、`04-meta/price-model/chan-abc-trendline.json`
- 视图：`13-market-views/600309-daily-highlow-signals.html`、`13-market-views/600309-synthetic-candles.html`

> **免责声明**：以上方法基于公开数据与机械规则，仅供研究参考，不构成投资建议。市场有风险，投资需谨慎。
