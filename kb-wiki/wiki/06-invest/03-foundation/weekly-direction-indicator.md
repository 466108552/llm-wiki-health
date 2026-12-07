---
title: "周线方向指标（低点周→当前周 红K/绿K + 量能结构）"
aliases: [周线方向指标, 红K绿K方向, weekly direction]
tags: [kind:rule, invest:foundation, meta:schema]
created: 2026-12-02
updated: 2026-12-02
status: published
type: rule
layer: L4
domain: general
member: family
confidence: high
evidence_src: SRC-20261202-WD-001
---

# 周线方向指标（低点周→当前周 红K/绿K + 量能结构）

> [!NOTE] 用户口径（2026-12-02）：「上一次低点周到当前周，红K多绿K少、红K量大绿K量小，作为一个方向参考指标，可用于大盘、板块、个股」。
> 本页把这句口语固化为**机械、可复现、可证伪**的算法，落在 `scripts/build_weekly_direction.py`，
> 产出 `04-meta/weekly-direction/{code}.json`。**只看方向，不判买卖点**（守 R1 不荐股 / R6 不代判）。

## 一、为什么单列这一维（回答什么问题）

日线九法判「时机」、缠论判「结构」，但两者都是**短窗口**——容易被单日诱多/诱空带偏。
本指标退到周线、从一个**确认低点**起算，用「反弹以来红绿K的数量结构 + 量能配对」回答一个更稳的问题：

- **这段从底部起来的路，是红K主导还是绿K主导？**（数量结构 = 多方是否在推进）
- **红K那天放量、绿K那天缩量吗？**（量能配对 = 推进是否有真金白银、回撤是否无量）

它不预测下周涨跌，只给一个**方向倾向分**，作为九法/缠论之外的第三只眼。

## 二、机械定义（算法契约）

### 2.1 红K / 绿K —— 按「周实体」，不是「周涨跌」

| 判定 | 公式 | 说明 |
|------|------|------|
| 红K | 周 `close > open` | 一周**内部**多方占优 |
| 绿K | 周 `close < open` | 一周**内部**空方占优 |
| 十字 | `close == open` | 不计入红绿统计 |

⚠️ **与周涨跌幅不同**：周涨跌是 `本周close vs 上周close`（含跳空），实体是 `本周close vs 本周open`（不含跳空）。
用户口径「红K/绿K」按**实体**理解——跳空高开后本周收跌，周线仍可是一根红K（低开高走反向同理）。
参数的 `current_week.body_pct` 与 `weekly_rows[].body_pct` 均为实体口径。

### 2.2 低点周（起点锚）—— 摆动低点，不是全局最低

`第 i 周 low < 前2周 low 且 < 后2周 low` → i 为**摆动低点（swing low）**；
取当前周之前**最近**一个摆动低点为起点。

**为什么不用"全局最低"**：单边下跌中全局最低永远在最新一根，回溯区间退化成 0 根，指标失效；
摆动低点能在趋势中途给出稳定锚点，且**不需要未来数据**（确认时后2周已经发生）。

- 不足 5 周、或找不到摆动低点 → 降级用「窗口内最低 low 周」，JSON 标 `anchor.kind = degraded_min_low`。
- 低点周**自身计入**区间统计（它是反弹的起点那根K，通常是绿K或长下影）。

### 2.3 量能配对

- `红K均量 = 区间内所有红K周成交量均值`；`绿K均量` 同理。
- `量能比 = 红K均量 / 绿K均量`。用户口径「红量大绿量小」→ 比值 >1 为多方放量。

### 2.4 方向分（-2 ~ +2）

| 子项 | 判据 | 分 |
|------|------|:--:|
| 数量项 | 红K占比 − 绿K占比 **> +10pct** | +1 |
| | **< −10pct** | −1 |
| | 中间（含相等） | 0 |
| 量能项 | 量能比 **> 1.20** | +1 |
| | **< 0.83** | −1 |
| | 中间 | 0 |

| 总分 | 标签 | 含义 |
|:----:|------|------|
| +2 | 多方强势 | 红多绿少 **且** 红放量绿缩量 |
| +1 | 偏多 | 数量或量能单项占优 |
| 0 | 中性 | 两项抵消或均落在中间带 |
| −1 | 偏空 | 单项偏空 |
| −2 | 空方强势 | 绿多红少 **且** 绿放量红缩量 |

**10pct / 1.20 / 0.83 三个阈值是防噪参数**：避免「红1:绿0」或「量能比1.05」这种微小差异被读成信号。
它们是**可调的经验阈值**，不是从数据拟合出来的最优值——调参须在页面记录版本。

## 三、数据源与口径边界（R3：数值+单位+时点）

| 类型 | 数据通道 | 量单位 | 注意 |
|------|---------|--------|------|
| 个股（6位） | 本地 `04-meta/quotes/{code}-daily.csv` 日K聚合 | volume_lots（手） | 周量 = 周内每日手数求和 |
| 指数（6位） | 本地 `04-meta/indexes/{code}-ohlcv.csv` 日K聚合 | volume_lots（手） | ⚠️ MCP 指数周K的 volume 字段单位在不同周不一致（本周4.9亿 vs 上周2567万，差约19×），**不可直接用于量能比**；故指数走本地日K聚合 |
| 板块（pt码） | MCP `data_kline period=week` → `--weekly-txt` 喂入 | 接口原单位 | 同标的内部可比即可，不跨标的比绝对量 |
| 任意 | `--weekly-json`（MCP nodes）/ `--weekly-txt`（正序紧凑文本） | 同上 | txt 约定：每行 `date open close high low volume`，**最旧在前** |

- 当周未收盘时，`current_week.note = 进行中（未收盘）`，且**不计入**红绿数量与均量统计（只显示实体）。
- 跨标的只比**比值/占比**，不比红K均量的绝对值（股本与单位不同）。

## 四、用法

```bash
cd kb-wiki
python3 scripts/build_weekly_direction.py 600309                          # 个股：本地日K聚合
python3 scripts/build_weekly_direction.py 000001 --kind index             # 指数：本地日K聚合
python3 scripts/build_weekly_direction.py pt01801085 --name 消费电子 \
    --kind board --weekly-txt /tmp/weekly_pt01801085.txt                  # 板块：MCP周K喂入
python3 scripts/build_weekly_direction.py <code> --no-write               # 只读，不落 JSON
```

产出：`04-meta/weekly-direction/{code}.json`（含 `weekly_rows` 逐周明细，可复核）。脚本幂等，复跑覆盖同一文件。

## 五、2026-12-02 首轮实测（三类标的）

| 标的 | 低点周 | 区间 | 红:绿 | 占比差 | 量能比 | 方向分 | 标签 |
|------|--------|------|:-----:|:------:|:------:|:------:|------|
| 万华化学 600309 | W42 (10-16, low 64.20) | W42→W49 (7周) | **5:2** | +42.9pct | 1.009× | **+1** | 偏多（红K占优，量能中性） |
| 上证指数 000001 | W43 (10-23, low 3574.27) | W43→W49 (6周) | 2:4 | −33.3pct | 1.195× | **−1** | 偏空（绿K占优但红K放量） |
| 消费电子 pt01801085 | W35 (08-28, low 9520.81) | W35→W49 (14周) | 5:9 | −28.6pct | 1.232× | **0** | 中性（绿多但红放量，抵消） |

> 实测说明：三类标的当日数据均为 12-02 收盘（指数本地日K到 12-01，标为进行中）；
> 上证指数本周的 `volume_lots` 只有 3 个交易日，当前周不计入统计，故无失真。
> 三个 JSON 已落 `04-meta/weekly-direction/`。

## 六、申万 414 板块全量跟踪（2026-12-02 起）

> 清单：`04-meta/sectors/sw-sectors-universe.csv`（一级 31 / 二级 124 / 三级 259 = 414）；
> 数据：MCP `data_kline(period=week)` **分段拉取合并至每板块 600 根周K**（约 2015-04 → 2026-12-02），累积到 `04-meta/quotes/sector-week/all-week.json`。
> 分段（服务端单次上限约 256 根）：`end=2026-12-02 limit=260`（近 5 年，有量）+ `end=2021-12-01 limit=260` + `end=2016-12-01 limit=90`（更早，无量）。
> 知识库视图 → [[wiki/06-invest/13-market-views/sector-weekly-direction|申万414板块周线方向排名]]。
> 逐板块明细 → `04-meta/weekly-direction/sectors/{code}.json`；总表 → `ranking.csv / ranking.json`。
> 批量脚本 → `scripts/build_sector_weekly_direction_batch.py`（按「方向分 → 量能比 → 数量占比差」排序）。
>
> **无量K口径（重要）**：westock 板块指数在 **2021-12-03 之前 `volume=0`**（接口历史量能缺失，非真实零成交）。600 根中约 357 根为无量K。
> 因此量能比计算传 `ignore_zero_volume=True`：**只用 `volume>0` 的周算红/绿均量**；红绿K**数量**仍按全部已收盘周统计（价格有效）。
> 每板块 JSON `data_quality` 记录 `bars / volume_zero_bars / volume_valid_from / low_imputed`，可逐板块复核。
> `low<=0` 异常周按 `min(open,close,high)` 回填（防假摆动低点）。首轮（60根口径）分布：多方强势 19 / 偏多 84 / 中性 192 / 偏空 116 / 空方强势 3。
>
> **数据源历史上限豁免**：414 板块中 3 个不足 600 根，属客观限制、非拉取缺口，已用带 `start` 的单码查询验证更早区间返回空，不臆造、不做无谓补拉：
> - 铁路公路 `pt01801179`：354 根（2021-12-17 才有连续数据；2012–2014 有 100 根孤立无量历史节点，中间断层 2808 天）。
> - 农商行Ⅱ `pt01801785` / 农商行Ⅲ `pt01857851`：各 526 根（2016-09-09 起，该三级板块 2016 年设立）。
> `update_sector_weekly.py` 用 `DATA_LIMIT` 字典按各板块实际上限验收（`plan`/`check` 均豁免），rank 视图顶部自动标注。

## 七、日更管线（414 板块）

```bash
cd kb-wiki
python3 scripts/update_sector_weekly.py plan          # 列缺失板块（不足600根的），30码/批
# agent 用 MCP data_kline(period=week, limit=260, end=今日) 拉新增周；脚本不代拉行情
python3 scripts/harvest_sector_week_600.py            # 从 tool-results + /tmp/sw_harvest 收割，合并去重，每板块留600根
python3 scripts/build_sector_weekly_direction_batch.py # 重算逐板块 JSON + ranking + 视图
python3 scripts/update_sector_weekly.py all           # collect → build → lint → check
```

- 存量 600 根为一次性分段补拉（三段拼接）；**日更只需拉最新一周**（`limit=260` 覆盖近 5 年，与原库按 date 去重合并）。
- `plan` 输出的代码可直接填入 MCP `codes`；限频时按批重试（30 码/批较稳，批间留 40-90 秒）。
- `harvest_sector_week_600.py` 幂等收割：按 `date` 去重合并所有工具结果，每板块取最近 600 根，落 `all-week.json`。
- `build` 复用本页算法（`ignore_zero_volume=True`）重算逐板块 JSON + `ranking.csv/json` + 知识库视图。
- `check` 验收：414 清单 / 414 周K（≥目标根数，3 个数据源上限板块按各自上限豁免）/ 414 逐板块 JSON / 414 排名行 + 视图存在。

## 八、全球大盘指数跟踪（2026-12-02 起）

> 清单：`04-meta/sectors/global-index-universe.csv`（**60 个指数 / 50 个国家或地区**：ready 21 / watch 39）；周K：`04-meta/quotes/global-index-week/all-week.json`。
> 知识库视图 → [[wiki/06-invest/13-market-views/global-index-weekly-direction|全球主要大盘指数周线方向排名]]。
> 逐指数明细 → `04-meta/weekly-direction/global/{code}.json`；总表 → `ranking.csv/json`。
> 脚本 → `scripts/collect_global_index_1000.py`（westock 组1000根收割）+ `scripts/collect_global_index_500.py`（东财组 >500 根周K收割，按 date 去重合并两段）+ `scripts/build_global_index_direction.py`（同一 compute）+ `scripts/update_global_index_weekly.py`（日更管线）。
>
> **周K深度分两组**（`effective_target(code, fetch_mode)` 统一判定，`plan`/`check` 按各自目标验收）：
>
> - **westock 组（ready 12，目标 1000 根）**：6 个已满 1000（上证/深证/沪深300 + 恒生/国企/红筹，约 2007 → 2026-12-02）；另 6 个受**数据源客观上限**（不臆造更早历史）：科创50 357（2020 发布）、创业板指 849（2010 发布）、道琼斯 916（最早 2009-05）、纳斯达克综指 939（最早 2008-06）、纳斯达克100 987 / 标普500 989（最早 2008-01）。上限集中在 `collect_global_index_1000.DATA_LIMIT`。
> - **东财组（ready 9，目标 >500 根）**：德/英/法/日/韩/印/澳/新/加，实得 **560 根**（2016-03 → 2026-12，两段各 280 根按 date 去重合并）。来源东方财富 `push2his kline`（`klt=102`，secid `100.GDAXI/FTSE/FCHI/N225/KS11/SENSEX/AS51/STI/TSX`；加拿大正确 secid 为 `100.TSX`，非 GSPTSE）。直连被代理拦截，只能经网页抓取落盘后脚本收割；不臆造更早历史。
>
> 每指数 JSON `data_quality.target / bars / at_source_limit / source_limit_note` 标注所属目标。
>
> **无量K口径**：美股 2009 前 / 中国香港 2022-03 前接口 `volume=0`（历史量能缺失，非真实零成交）。东财组中德国/法国/日本/印度 `volume` 全 0，澳洲/新加坡部分有量，英国/加拿大/韩国完整。方向计算统一传 `ignore_zero_volume=True`：
> 量能比只用 `volume>0` 的周，红绿K**数量**按全部已收盘周统计；`data_quality.volume_zero_bars / volume_valid_from` 可复核。
>
> **国家覆盖**：21 个 ready 覆盖中国内地/中国香港/美国 + 欧洲/亚太/北美 9 国；39 个 watch 覆盖其余 41 个国家/地区（巴西/墨西哥/南非/沙特/以色列/土耳其/波兰/瑞典/挪威/丹麦/芬兰/希腊/匈牙利/葡萄牙/比利时/印尼/菲律宾/马来西亚等），只登记权威来源与指数存在性，**不臆造周K、不进排名**。
>
> 口径边界：中国内地/中国香港/欧洲/亚太 2026-12-02 收盘，美股/加拿大 2026-12-01 收盘；跨市场不同日收盘，只比方向不同比绝对点位。
> 日更：`python3 scripts/update_global_index_weekly.py plan`（深度目标 + 上限豁免清单）→ westock 组用 MCP 拉取、东财组用网页抓取 → `... all`（收割/重算/lint/验收）。

### 八.1 九法 + 缠论 周线方向判读（2026-12-02 起）

> 视图 → [[wiki/06-invest/13-market-views/global-index-chan-jiufa|全球大盘指数 九法+缠论 周线方向判读]]。
> 逐指数 JSON → `04-meta/global-chan-jiufa/{code}.json`；总表 → `ranking.csv/json`。脚本 → `scripts/build_global_chan_jiufa.py`。

在上述方向指标基础上，对 21 个 ready 指数叠加**九法 + 缠论**判读：方向票仍只由三维投出，
但视图逐项展开**四组明细**（红绿K与量能比、MA 数值与排序、五阶段候选、缠论 A/B/C 段）：

| 维度 | 数据 | 判据 | 方向票 |
|:--|:--|:--|:--|
| 九法周线方向 | 低点周→当前周红绿K + 量能比 | 复用本页 compute（数量项 ±1 + 量能项 ±1，-2~+2） | 总分符号 |
| 九法势 | 周线 MA5/12/72 数值 + 实际高→低排序 + 5周斜率；MA20/60 辅助 | 5>12>72 多头 / 5<12<72 空头 / 其余交织 | 多头 +1 / 空头 -1 / 交织 0 |
| 九法阶段 | 五阶段判据（`build_market_stage` 日→周迁移） | 优先级 1→5 逐条走，矛盾→阶段未定 | **只作定位，不改票** |
| 缠论结构 | 周K包含处理→分型→严格老笔→特征序列线段；最近 3 条交替线段编 A/B/C | 末段方向；C 段是否越过 A 段终点定「延伸/未过前段」 | 末段方向入投票；ABC 只定位 |

- **明细可见**：视图 §3 列出低点周→当前周、已收盘周、红:绿、占比差、红/绿K均量、量能比、数量项与量能项；
  §4 列出 MA5/12/72 数值、实际高→低排序、5周斜率、MA20/60、阶段候选与未过判据；
  §5 列出 A/B/C 各段起止日期、涨跌幅与当前段性质。逐指数 JSON `jiufa.direction`、`jiufa.ma`、
  `jiufa.stage`、`chan.abc` 可复核；窗口不足 5 个已收盘周标 ⚠️（样本偏小）。
- **五阶段口径（SELF-DEFINED）**：沿用 `build_market_stage` 的上涨格局/下跌格局/震荡反弹/震荡洗盘/
  震荡整理/阶段未定，3%/0.9/0.8/1.2 等阈值由日改周；标的是指数本身、无外部基准 →
  「指数同步」判据标未确认不否决；九法组（5/12/72）与辅助组（20/60）矛盾时一律「阶段未定」。
  **阶段候选由人确认（R6.2），不改综合票、不生成入场窗口。**
- **缠论 ABC（SELF-DEFINED）**：缠论原文**没有 ABC 术语**，这里只是把最近 3 条交替线段编成 A/B/C
  （线段不足则为 A 或 A-B）。当前段与 A 同向，按终点是否越过 A 段终点分为「创新高/新低延伸」与
  「未过前段高/低点」。少数段在窗口左边界回锚退化，出现「方向与端点涨跌幅符号相反」，
  标 ⚠️ 且性质记「端点异常·不判性质」，`chan.endpoint_conflicts` 可复核。
- **缠论复用**：`build_chan_structure.py` 的纯函数（`merge_inclusive / find_fractals / build_strokes /
  build_segments / build_segment_centers / compute_macd / detect_divergence`），周K喂入，
  输出笔/线段/线段中枢/背驰候选。缠论页 R5：只登记已发生结构，
  **不判买卖点、不做级别递归/区间套，背驰候选须人工看图**。
- **无量能边界**：窗口内红绿K `volume` 全 0 时（德/法/日/印等），量能项记 0 不臆造
  （`volume_raw=1` 是 `vr=inf` 的假信号，已用 `unavailable` 标记归零），方向票只由数量项贡献。
- **SELF-DEFINED 声明**：九法原文是日内 5min 首根K线工具；周线方向是其「红K+量看方向」的迁移口径，
  周 MA5/12/72 与五阶段判据是日线口径的级别上移适配，**均非原文直用**。

## 九、边界（必须遵守）

1. **只看方向，不荐股**：不输出买卖点、不进九法闸门、不进价值闸门（R1/R6）。
2. **不与九法"量"混用**：九法的「量」是首根5min ÷ 近5日首根均（短窗口），本指标是周量比（长窗口），两者回答不同问题，并列输出、互不替代。
3. **当前周未收盘不计数**：避免把进行中的绿K当成已确认的抛压。
4. **低点周识别有滞后**：摆动低点需后2周确认，故起点总是"事后可见"——这是刻意设计（不用未来函数），代价是最低点后1-2周才会更新锚点。
5. **板块量单位不跨标的比**：仅同标的内部比较红/绿K均量。
6. **阈值是经验值**：0.10 / 1.20 / 0.83 可随样本调整，调整须在本页记版本与理由。

## 关联
- [[wiki/06-invest/03-foundation/stock-analysis-framework|股票分析框架（技术面检查项）]]
- [[wiki/06-invest/11-qiankun/00-principles|价值定标的 + 九法定时机（双闸门）]]
- [[wiki/06-invest/03-foundation/data-dictionary|数据字典]]
- 产出脚本 → `scripts/build_weekly_direction.py`；数据 → `04-meta/weekly-direction/`

- 🚨 **规则权威入口**：[[wiki/06-invest/11-qiankun/01-concepts/jiufa-rulebook|乾坤九法规则手册（PL-RULEBOOK-003）]]——本页方向分算法已固化于 QK-JF-14（周线方向指标），冲突以手册为准。
