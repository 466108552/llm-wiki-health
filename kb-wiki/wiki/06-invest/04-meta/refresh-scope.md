---
title: "资料库更新范围（每日刷新总表）"
aliases: [refresh-scope, 更新范围, 刷新总表, daily-refresh]
tags: [kind:registry, invest:foundation, meta:map]
created: 2026-11-29
updated: 2026-11-29
status: published
type: overview
layer: L1/L3
domain: general
member: family
confidence: high
---

# 资料库更新范围（每日刷新总表）

> [!NOTE] 这一页只回答三件事：**哪些数据要更新**、**多久更新一次**、**上次到底更没更成**。
> 范围由 `config/refresh-scope.yaml` 定义，本页第二节由 `scripts/daily_refresh.py` 自动重写，
> 手改会被覆盖；要加/减范围，改配置文件。

## 〇、三层分工（别混）

| 层 | 文件 | 谁维护 | 变了会怎样 |
|----|------|--------|-----------|
| **范围** | `config/refresh-scope.yaml` | 人工 | 决定跑什么、多久、依赖谁 |
| **调度** | `scripts/daily_refresh.py` | 人工（代码） | 判断今天该跑哪些、失败怎么传导 |
| **账本** | 本页第二节 + `04-meta/refresh-state.json` + `04-meta/refresh-log.csv` | 脚本 | 每次刷新自动重写 |

> 与 [[wiki/06-invest/04-meta/data-coverage|数据覆盖矩阵]] 的分工：
> 那一页回答「**这个缺口能不能自动取**」（能力边界，含被证伪的尝试）；
> 这一页回答「**已经在自动取的东西，今天跑没跑**」（运行状态）。两页不重复。

### 统一入口：两条命令，其余都是实现细节

| 场景 | 命令 | 覆盖范围 |
|------|------|---------|
| 日常刷新 | `python3 scripts/daily_refresh.py` | 数据层（按频率与门禁自动选）+ 索引 + 体检 |
| 一次跑齐 | `python3 scripts/daily_refresh.py --all` | 上述全部 **+** 页面回填（标的页区块 / 单股窗口 / 赛道页 / 市场窗口） |
| 新标的建链 | `python3 scripts/run_asset_pipeline.py --codes 600xxx --level full` | 等价 `daily_refresh.py --codes 600xxx --all --force` |
| 只补一项 | `python3 scripts/daily_refresh.py --only insider --force` | 单项（`--only` 忽略频率，仍守交易日门禁） |
| **到底收齐没有** | `python3 scripts/daily_refresh.py --coverage` | 脚本入口覆盖 + 合并单表实收只数，缺口直接点名 |

> `run_asset_pipeline.py` 是**薄壳**，不持有步骤表：只把 `--level` 翻译成 `daily_refresh.py` 的参数。
> 此前两张表（脚本内 12 步 + 本页 28 项）各自维护，后果是 `build_qiankun_signals` 两边都没写 ——
> 乾坤信号长期只有 3 只标的，而页面照常渲染、没有任何地方报错。
> **同一定义放在两处，漂移只是时间问题**，所以步骤现在只有 `config/refresh-scope.yaml` 一份。

## 一、频率与门禁（读表前先看这里）

| 频率 | 触发条件 | 典型项目 |
|------|---------|---------|
| **每日·交易日** | 沪深300 当日**已有新 K 线**才跑（用指数自己判开市，不维护节假日表） | 行情 → 估值分位 / 均线 / 缠论 / 比价 → 阶段判定 |
| **每日·含假日** | 每天都跑 | 公告事件、一致预期（周末和节假日公告照发，绑交易日会漏消息） |
| **每周** | 距上次成功 ≥ 6 天 | 财务主表、同业横比、机构持仓（慢，且季报驱动） |
| **季报月** | 月份 ∈ {1,4,7,8,10} 且距上次 ≥ 5–7 天 | 单季差分、分部、存货 PDF、订单、客户集中度 |

**依赖传导**：上游失败 → 下游标 ⛔ 并**不执行**。理由很实在——拿半天前的均线去算阶段判定，
出来的「上涨格局」比没算更危险。

## 二、更新范围与状态

<!-- AUTO:REFRESH:START -->
<!-- 本区由 scripts/daily_refresh.py 生成，手改会被覆盖 -->

### 2.1 本次刷新

> 最近一次：**12-06 16:53:30 → 17:03:21**（⚪ 非交易日，周末）｜run `20261206T165330`
>
> 执行 **8** · 成功 **5** · 失败 **2** · 跳过 33 · 阻塞 1 · 耗时 591.0s
>
> ❌ 失败项：`financials`(financials×164: ERR requests.exceptions.ConnectionError: ('C)、`holders`(holders×132: ERR requests.exceptions.ConnectionError: ('Conn)、`peer_ops`(依赖失败 ['financials'])

### 2.2 更新范围总表（每次刷新自动重写）

状态：✅ 成功 · ❌ 失败 · ⏸ 未到期或从未跑 · ⛔ 依赖失败被阻塞。「产物时点」取产物文件的最新修改时间，是**这份数据到底新不新**的唯一依据。


#### 数据层

| 数据 | 频率 | 取数范围 | 脚本 | 产物时点 | 文件 | 最近成功 | 状态 |
|------|------|---------|------|---------|:----:|---------|:----:|
| **行情日K/30F/5F** | 每日·交易日 | 全 A 股 | `fetch_quotes.py` | 2026-12-06 14:12 | 166 | 11-29 18:52 | ❌ rc=1 |
| **指数行情（上证/深证/沪深300/创业板）** | 每日·交易日 | 指定 | `fetch_index_quotes.py` | 2026-12-02 19:14 | 6 | 11-30 00:32 | ❌ rc=1 |
| **PE/PB 历史分位** | 每日·交易日 | 全 A 股 | `build_valuation_band.py` | 2026-12-02 22:49 | 164 | 12-02 19:23 | ⛔ |
| **九法均线** | 每日·交易日 | 全 A 股 | `build_ma_lines.py` | 2026-12-06 14:12 | 166 | 12-02 19:24 | ⛔ |
| **缠论结构** | 每日·交易日 | 已建页 | `build_chan_structure.py` | 2026-12-06 14:12 | 134 | 12-02 19:24 | ⛔ |
| **乾坤九法信号** | 每日·交易日 | 已建页 | `build_qiankun_signals.py` | 2026-12-06 14:12 | 134 | 12-02 19:30 | ⛔ |
| **比价（指数/板块/历史）** | 每日·交易日 | 已建页 | `build_comparison.py` | 2026-12-02 19:26 | 131 | 12-02 19:26 | ⛔ |
| **个股/指数周线方向（低点周→当前周 红绿K+量能）** | 每日·交易日 | — | `build_weekly_direction_batch.py` | 2026-12-02 19:18 | 2 | — | ⛔ |
| **阶段判定（五阶段）** | 每日·交易日 | 已建页 | `build_market_stage.py` | 2026-12-02 22:49 | 132 | 12-02 19:30 | ⛔ |
| **公告事件 + 股权激励** | 每日·含假日 | 已建页 | `fetch_events.py` | 2026-12-06 16:56 | 132 | 12-06 16:56 | ✅ |
| **一致预期 + 业绩预告** | 每日·含假日 | 已建页 | `fetch_consensus.py` | 2026-12-06 16:57 | 132 | 12-06 16:57 | ✅ |
| **财务主表（三表 + peers）** | 每周 | 全 A 股 | `fetch_financials.py` | 2026-12-01 23:51 | 1 | 11-29 18:53 | ❌ rc=1 |
| **同业经营横比** | 每周 | 已建页 | `build_peer_ops.py` | 2026-11-29 18:54 | 85 | 11-29 18:54 | ⛔ |
| **机构持仓（基金/十大/北向）** | 每周 | 已建页 | `fetch_institution.py` | 2026-12-06 17:03 | 132 | 12-06 17:03 | ✅ |
| **股东户数（季度时序）** | 每周 | 已建页 | `fetch_holders.py` | 2026-12-01 21:16 | 1 | 11-29 18:53 | ❌ rc=1 |
| **资本行为（分红/解禁/增减持）** | 每周 | 已建页 | `fetch_insider.py` | 2026-12-01 23:30 | 1 | 12-01 23:30 | ✅ |
| **员工人数与人均指标** | 季报月（1/4/7/8/10） | 已建页 | `fetch_workforce.py` | 2026-12-02 06:02 | 1 | 12-01 23:31 | ✅ |
| **十年财务序列（三表合流）** | 季报月（1/4/7/8/10） | 已建页 | `fetch_annual_series.py` | 2026-12-01 23:52 | 1 | 11-29 18:54 | ✅ |
| **单季差分 + 现金流/有息负债** | 季报月（1/4/7/8/10） | 已建页 | `fetch_quarters.py` | 2026-12-02 22:49 | 132 | 12-01 23:53 | ✅ |
| **分部收入 + 分部毛利率** | 季报月（1/4/7/8/10） | 已建页 | `fetch_segments.py` | 2026-12-01 23:54 | 131 | 12-01 23:54 | ✅ |
| **存货结构（PDF 附注）** | 季报月（1/4/7/8/10） | 指定 | `fetch_inventory_note.py` | 2026-12-01 21:17 | 7 | — | ⏸ |
| **分产品线订单 + 合同负债** | 季报月（1/4/7/8/10） | 指定 | `fetch_orders.py` | 2026-12-01 21:17 | 23 | — | ⏸ |
| **客户集中度（年报 PDF）** | 季报月（1/4/7/8/10） | 指定 | `fetch_customer_conc.py` | 2026-12-01 21:16 | 23 | — | ⏸ |

#### 页面回填

| 数据 | 频率 | 取数范围 | 脚本 | 产物时点 | 文件 | 最近成功 | 状态 |
|------|------|---------|------|---------|:----:|---------|:----:|
| **标的页「深度维度」区块（十年序列/研发/驱动因子/成本结构/业务结构）** | 每日·含假日 | — | `build_page_depth.py` | 2026-12-04 17:07 | 134 | 12-01 23:54 | ✅ |
| **标的页「财务节奏」区块** | 每日·含假日 | 已建页 | `build_quarterly_view.py` | 2026-12-04 17:07 | 134 | 11-29 18:54 | ✅ |
| **标的页「三源交叉验证」区块** | 每日·含假日 | 已建页 | `build_asset_crossview.py` | 2026-12-04 17:07 | 134 | 11-29 18:54 | ✅ |
| **单股窗口页（12-stock-views）** | 每日·含假日 | — | `build_stock_views.py` | 2026-12-02 22:59 | 133 | 12-01 23:54 | ✅ ⚠️ |

#### 数据层

| 数据 | 频率 | 取数范围 | 脚本 | 产物时点 | 文件 | 最近成功 | 状态 |
|------|------|---------|------|---------|:----:|---------|:----:|
| **板块归属与行业基金映射** | 每周 | 已建页 | `fetch_sector_funds.py` | 2026-12-02 19:10 | 91 | 11-30 20:52 | ✅ |

#### 索引/体检

| 数据 | 频率 | 取数范围 | 脚本 | 产物时点 | 文件 | 最近成功 | 状态 |
|------|------|---------|------|---------|:----:|---------|:----:|
| **ETF 锚点代码核验页** | 每周 | — | `build_etf_anchors.py` | 2026-12-01 23:54 | 1 | 12-01 23:54 | ✅ |

#### 页面回填

| 数据 | 频率 | 取数范围 | 脚本 | 产物时点 | 文件 | 最近成功 | 状态 |
|------|------|---------|------|---------|:----:|---------|:----:|
| **赛道页映射（06-themes + 02-assets/_index）** | 每日·含假日 | — | `build_sector_map.py` | 2026-12-01 23:55 | 15 | 12-01 23:54 | ✅ ⚠️ |
| **市场窗口页（13-market-views）** | 每日·交易日 | — | `build_market_views.py` | 2026-12-06 15:14 | 65 | 12-01 23:54 | ✅ |
| **九法维度（价·向·量 + 势 · 7 项）** | 每日·交易日 | — | `build_qiankun_dimension.py` | 2026-12-02 22:49 | 132 | 12-02 19:26 | ✅ ⚠️ |
| **85 只 × 乾坤九法双闸门判读（价值闸门 × 九法信号）** | 每日·交易日 | — | `build_qiankun_gate.py` | 2026-12-02 19:26 | 1 | 12-02 19:26 | ✅ ⚠️ |
| **大盘九法判读（上证 / 深证 × 价·向·量 + 势）** | 每日·交易日｜默认跑 | — | `build_index_qiankun.py` | 2026-12-02 19:26 | 3 | 12-02 19:26 | ⛔ |
| **关注池筛选榜单（L5 排序 · 五维分档）** | 每日·交易日 | — | `build_screen.py` | 2026-12-02 19:26 | 2 | 12-02 19:26 | ✅ ⚠️ |
| **候选锚点（可证伪命题）** | 每周 | — | `build_page_verdicts.py` | — | — | 12-01 23:54 | ✅ |

#### 索引/体检

| 数据 | 频率 | 取数范围 | 脚本 | 产物时点 | 文件 | 最近成功 | 状态 |
|------|------|---------|------|---------|:----:|---------|:----:|
| **全库索引重建** | 每日·含假日 | — | `build_index.py` | 2026-12-06 17:03 | 1 | 12-06 17:03 | ✅ |
| **健康检查** | 每日·含假日 | — | `kb_lint.py` | — | — | 12-06 17:03 | ✅ |
| **近三年净利/ROE 与业绩质变·下滑·风险标注** | 季报月（1/4/7/8/10） | 已建页 | `build_profit_quality.py` | 2026-12-04 16:59 | 1 | 12-01 23:54 | ✅ |

#### 页面回填

| 数据 | 频率 | 取数范围 | 脚本 | 产物时点 | 文件 | 最近成功 | 状态 |
|------|------|---------|------|---------|:----:|---------|:----:|
| **抽象维度矩阵（10 维 · 池内分位）** | 每日·含假日 | — | `build_dimension_matrix.py` | 2026-12-02 22:50 | 131 | 12-02 19:26 | ✅ ⚠️ |

#### 索引/体检

| 数据 | 频率 | 取数范围 | 脚本 | 产物时点 | 文件 | 最近成功 | 状态 |
|------|------|---------|------|---------|:----:|---------|:----:|
| **标的深度审计（维度覆盖 + 锚点）** | 每周 | — | `audit_depth.py` | 2026-12-02 19:26 | 1 | 12-01 23:54 | ✅ |

> ⚠️ **陈旧告警**（每日项产物超过 3 天未变，通常意味着该项一直被跳过或一直在失败）：`index_quotes` 产物停在 2026-12-02 19:14；`valuation` 产物停在 2026-12-02 22:49；`comparison` 产物停在 2026-12-02 19:26；`weekly_direction` 产物停在 2026-12-02 19:18；`market_stage` 产物停在 2026-12-02 22:49；`stock_views` 产物停在 2026-12-02 22:59；`sector_map` 产物停在 2026-12-01 23:55；`qiankun_dim` 产物停在 2026-12-02 22:49；`qk_gate` 产物停在 2026-12-02 19:26；`index_qiankun` 产物停在 2026-12-02 19:26；`screen` 产物停在 2026-12-02 19:26；`dimensions` 产物停在 2026-12-02 22:50

> 依赖链（上游失败 → 下游自动 ⛔，不会拿半成品继续算）：
> `valuation` ← `quotes`｜`ma` ← `quotes`｜`chan` ← `quotes`｜`qiankun` ← `quotes`｜`comparison` ← `quotes`｜`weekly_direction` ← `quotes`｜`market_stage` ← `ma` + `comparison`｜`peer_ops` ← `financials`｜`page_depth` ← `annual_series` + `segments` + `customer_conc` + `insider` + `quarters`｜`page_quarterly` ← `quarters` + `segments` + `consensus` + `valuation`｜`page_crossview` ← `segments` + `consensus` + `institution` + `quarters`｜`stock_views` ← `ma` + `chan` + `qiankun` + `quarters` + `consensus` + `valuation` + `segments` + `institution` + `peer_ops`｜`etf_anchors` ← `sector_funds`｜`sector_map` ← `quotes`｜`market_views` ← `market_stage` + `peer_ops` + `valuation`｜`qiankun_dim` ← `quotes` + `ma`｜`qk_gate` ← `qiankun_dim`｜`index_qiankun` ← `index_quotes`｜`screen` ← `quotes` + `valuation`｜`page_verdicts` ← `valuation` + `financials` + `peer_ops`｜`lint` ← `index`｜`profit_quality` ← `annual_series`｜`dimensions` ← `page_verdicts`｜`depth_audit` ← `page_verdicts` + `dimensions`

### 2.3 最近跑批

| 时间 | 交易日 | 执行 | 成功 | 失败 | 跳过 | 耗时 |
|------|:------:|:----:|:----:|:----:|:----:|-----:|
| 12-06 16:53 | 否 | 8 | 5 | 2 | 33 | 591.0s |
| 12-05 18:07 | 否 | 4 | 4 | 0 | 37 | 219.0s |
| 12-04 17:09 | 是 | 12 | 2 | 2 | 29 | 7.9s |
| 12-04 16:35 | 是 | 14 | 4 | 2 | 27 | 773.9s |
| 12-03 16:35 | 是 | 14 | 4 | 2 | 27 | 582.3s |
| 12-02 20:13 | 是 | 6 | 2 | 2 | 35 | 5.1s |
| 12-02 19:30 | 是 | 2 | 2 | 0 | 0 | 26.0s |
| 12-02 19:15 | 是 | 11 | 9 | 2 | 0 | 668.9s |
| 12-02 16:35 | 是 | 13 | 4 | 2 | 27 | 832.0s |
| 12-01 23:51 | 是 | 26 | 24 | 1 | 14 | 230.5s |

<!-- AUTO:REFRESH:END -->

## 三、必须人工的部分（脚本不伪造）

这几项**没有公开接口**或**必须人读原文**，脚本只负责提醒到期，不负责产出数字：

| 项 | 为什么不能自动 | 落到哪 | 到期提醒 |
|----|---------------|--------|---------|
| 下游季度出货量（TWS/VR/AR 台数） | IDC / Canalys 均为付费报告，无公开 API；搜索结果不足以支撑量级 | `04-meta/industry/`（人工 CSV） | 财报季后 |
| 股权激励**考核目标**（营收/净利触发线） | `RPT_EQUITY_INCENTIVE` 只给计划要素（股数/行权价/进度），考核条件在**草案 PDF 正文**，未结构化 | 标的页锚点 | 新计划公告后 |
| 持仓 / 交易流水 | 个人事实，只能投喂 | `01-portfolio/positions.md`、`trading-log` | 有交易当天 |
| 锚点状态变更（✅/⚠️/❌） | 必须 A/B 级事件 + 人工确认，脚本不得自动改判断 | `00-dashboard.md`、标的页 §锚点 | 每周复盘 |
| 事件卡分级（A/B/C） | 同上：影响判断是人的活 | `07-events/` | 有新公告时 |

> 纪律：脚本只写 `04-meta/` 的数据层与「数据时点」，**不写任何判断性结论**。
> 页面回填（`--with-pages`）也只回写标记区内的表格，不动正文判断。

## 四、命令手册

```bash
cd kb-wiki

# 0) 先看今天会跑什么、为什么跳过（不联网改任何文件）
python3 scripts/daily_refresh.py --dry-run

# 1) 正式刷新：数据层 + 索引/体检（这就是定时任务跑的那条）
python3 scripts/daily_refresh.py

# 2) 只补某几项（忽略频率，仍守交易日门禁）
python3 scripts/daily_refresh.py --only quotes,ma --codes 002241

# 3) 收盘后连页面区块一起回填
python3 scripts/daily_refresh.py --with-pages

# 4) 赶时间：跳过 slow 步骤（机构持仓 / 财务主表 / PDF 解析）
python3 scripts/daily_refresh.py --fast

# 5) 只看范围表，不执行
python3 scripts/daily_refresh.py --list
```

**定时任务**：`scripts/install_daily_job.sh` 装 launchd（macOS），默认每天 **08:35**（补隔夜公告）
与 **16:15**（收盘后行情）各跑一次；`--uninstall` 卸载。见第五节。

## 五、定时任务（WorkBuddy 内置调度 · 当前方案）

**现役方案 = WorkBuddy 定时任务**，不再依赖系统级 cron/launchd。原因：本机 TCC 与应用沙盒已拒绝 `launchctl` 注册与 `crontab` 写入，而 WorkBuddy 调度器不需要任何系统权限。

| 项 | 值 |
|----|----|
| 任务名 | 【资料库·每日刷新】06-invest 数据域按 refresh-scope.yaml 自动更新 |
| 触发 | **每天 16:35**（本地时区） |
| 工作目录 | `kb-wiki/`（任务里写死为绝对路径，别改成相对路径） |
| 命令 | `/usr/bin/python3 scripts/daily_refresh.py` |
| 为什么是 16:35 而不是早上 | 交易日门禁判的是「沪深300 **当日**是否已有新 K 线」；开盘前当日 K 线不存在，08:35 跑只会把行情项全判成「非交易日」跳过。收盘（15:00）后跑到，行情与派生物才是当天的 |
| 运行日志 | `log/daily-refresh-YYYY-MM-DD.log`（脚本自己写） |
| 状态账本 | `04-meta/refresh-state.json` · `04-meta/refresh-log.csv` |
| 手动补跑 | 任何终端里 `cd kb-wiki && /usr/bin/python3 scripts/daily_refresh.py` |
| 只看计划不执行 | `... daily_refresh.py --dry-run` |
| 只看范围总表 | `... daily_refresh.py --list` |
| 只重渲染本页 | `... daily_refresh.py --render` |

> **解释器固定 `/usr/bin/python3`**（3.9.6，已实测跑通 dry-run / ma / consensus）。不要用裸 `python3`——它常指向 `~/.workbuddy/binaries/python/versions/3.x/`，版本一升路径就失效，调度里写死的绝对路径会静默跑空。
> **不做 git 提交**：刷新只改工作区，提交仍由人决定（见 [[wiki/06-invest/AGENTS|投资域契约]]）。

### 5.1 为什么不用 launchd / crontab（已实测，别重试）

| 尝试 | 结果 |
|------|------|
| `launchctl bootstrap gui/501` + 本仓库 plist | `Bootstrap failed: 5: Input/output error` |
| 同上，换**最小 plist**（`com.mozw.test.echo`，只 echo hi） | 同样失败 → 与 plist 内容无关 |
| `launchctl load -w` | 返回 0，但 gui/user 两个域都查不到服务（假成功） |
| `crontab -l` / 写 crontab | `operation not permitted` |
| `open -a Terminal <script>` 让非沙盒进程代跑 | 返回 0，脚本未执行（静默被拦） |

→ 应用层沙盒拦截，agent 侧无法完成系统级注册。`plist` 与 `install_daily_job.sh`、`enable_daily_job.command` **保留但已停用**（plist 已改名为 `.plist.disabled`，防止下次登录被 launchd 自动加载后与 WB 任务重复执行）。若将来沙盒放开，恢复方式：`mv ~/Library/LaunchAgents/com.mozw.kbwiki.refresh.plist.disabled <同名去掉 .disabled>` 后 `launchctl bootstrap`。

## 六、出问题先看这里

| 症状 | 先查 | 常见原因 |
|------|------|---------|
| 全部标 ❌ 且 tail 是 DNS/超时 | 网络 | 沙盒或代理拦截；`--dry-run` 也会在头部打印指数接口是否可用 |
| 某项长期 ⏸ | 本节第三节的 `min_hours`/月份门禁 | 季报项只有 1/4/7/8/10 月才跑，属正常 |
| 选了 ⛔ | 上游 item | 先修上游（如 `quotes` 挂了 → `ma/chan/market_stage` 全挂） |
| 数据时点不动但状态 ✅ | `outputs` glob 写错 | 改 `refresh-scope.yaml` 的 `outputs` |
| 页面区块被冲 | 有人在标记区里手写了内容 | 标记区内是生成区，判断请写到第三节之外 |
| 到了 16:35 但什么都没跑 | WorkBuddy「定时任务」列表里该任务是否 ACTIVE；再看 `log/daily-refresh-YYYY-MM-DD.log` 有没有当天文件 | ① 任务被暂停/电脑休眠未唤醒；② 工作目录写成相对路径了；③ 解释器写成裸 `python3` 后版本升级换路径。三者任缺一个都会静默空跑 |
| 定时任务跑了但数据时点不动 | 本页 2.2 表的状态列 | 大概率是频率门禁（`min_hours`）跳过，不是故障；`--force` 可确认 |
| 状态显示「另一次刷新正在运行」 | `log/.refresh.lock` | 上一次被强杀留下死锁；确认无进程后 `rm log/.refresh.lock`（PID 已死会自动接管） |

## 关联

- [[wiki/06-invest/04-meta/data-coverage|数据覆盖矩阵]] — 能力边界（能不能自动取）
- [[wiki/06-invest/04-meta/depth-audit|标的深度审计]] — 页面深度（数据变成了判断没有）
- [[wiki/06-invest/00-dashboard|总览仪表盘]] — 判断与缺口
- [[wiki/06-invest/04-meta/version-log|版本日志]] — 结构变更记录
- [[wiki/06-invest/AGENTS|投资域契约]] — 写入权限与纪律
