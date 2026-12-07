# scripts/ — 维护脚本

> 依赖：取数脚本用 `requests`；`fetch_inventory_note.py` 另需 `pypdf`（解析公告 PDF 附注）；
> 其余派生/校验脚本只用标准库。**禁止硬编码用户绝对路径**（用脚本相对路径）。

## 脚本清单

| 脚本 | 用途 | 常用命令 |
|------|------|---------|
| `kb_lint.py` | 健康检查唯一入口（11 类检查） | `python3 scripts/kb_lint.py` / `--json` / `--check=broken-link,orphan` / `--exit-code` |
| `build_index.py` | 生成全库页面清单 + 统计 | `python3 scripts/build_index.py` / `--stats` |
| `kb_search.py` | 术语展开检索（标题/别名/标签/正文加权） | `python3 scripts/kb_search.py "血脂四项" --member self --top 5` |
| **多标的底座** | | |
| `lib_sec.py` | **市场判定唯一实现**（`market/em_secid/secucode/board/name_of`）。此前散落 4 处且规则互不一致 → 920xxx 被误判沪市、688xxx 兜成深市取空数据 | `from lib_sec import em_secid, secucode` |
| `build_universe.py` | 赛道标的池：**名称→代码一律走东财 suggest 解析，不手写**；分层 T1/T2、标非 A、标跨赛道 | `python3 scripts/build_universe.py` |
| `run_asset_pipeline.py` | 标的管线编排（固定依赖顺序；**财务批跑必须先行**，否则 peer-ops 报 peers.csv 找不到代码） | `--tier T1 --level full` / `--level light` / `--codes ...` |
| `build_asset_pages.py` | T1「数据骨架页」生成：数据区脚本填，判断/锚点区留白标「未建」（不编） | `python3 scripts/build_asset_pages.py --tier T1` |
| `build_sector_map.py` | 赛道页「关联标的」表 + `02-assets/_index` 按赛道分组 | `python3 scripts/build_sector_map.py --index` |
| **取数** | | |
| `fetch_quotes.py` | 行情取数（日K 250/30min/快照/资金流/指数/板块）→ `04-meta/quotes/`、`04-meta/indexes/` | `python3 scripts/fetch_quotes.py 002241 --days 250` |
| `fetch_financials.py` | 财务快照 + 同业 + 三表（**不含单季差分**，见下条）→ `04-meta/financials/` | `python3 scripts/fetch_financials.py 002241` |
| `fetch_quarters.py` | **单季唯一实现**：累计→单季差分 + 现金流三项 + 有息负债（含租赁）+ 汇兑残差 + 利润桥 + 订单vs存货；已与官方 `DJD_*_YOY` 交叉校验 | `python3 scripts/fetch_quarters.py 002241 --page <md>` |
| `fetch_segments.py` | 分部收入/分部毛利率 + 境内外占比 → `04-meta/segments/` | `python3 scripts/fetch_segments.py` |
| `fetch_inventory_note.py` | **存货结构（一手 PDF 附注）**：原材料/在产品/库存商品/周转材料/发出商品；单位经资产负债表校准 | `python3 scripts/fetch_inventory_note.py --all --periods 2` |
| `fetch_consensus.py` | 一致预期 EPS/净利 + 预期修正方向 + 业绩预告 → `04-meta/consensus/` | `python3 scripts/fetch_consensus.py` |
| `fetch_institution.py` | 机构汇总/基金明细/十大流通进出/北向 → `04-meta/institution/` | `python3 scripts/fetch_institution.py` |
| `fetch_events.py` | 公告事件日历（9 类）+ 股权激励计划要素 → `04-meta/events/` | `python3 scripts/fetch_events.py --pages 4` |
| `fetch_workforce.py` / `fetch_insider.py` | 用工 / 股东与分红取数 | `python3 scripts/fetch_workforce.py 002241` |
| `fetch_index_quotes.py` | **指数行情日更**：上证/深证（日K 500 + 5min 1488）+ 沪深300/创业板（日K，广度参照）→ `04-meta/indexes/{code}-{ohlcv,m5}.csv`；不碰 `-daily.csv`（market_stage 的三列文件） | `python3 scripts/fetch_index_quotes.py` / `--codes 000001` / `--no-m5` |
| **派生视图** | | |
| `build_ma_lines.py` | 均线（九法 5/12/72 + 阶段 20/60）含斜率/排列/金叉死叉/结构 → `04-meta/ma/`（`--date` 历史快照另存 `-asof-D`，不覆盖最新） | `python3 scripts/build_ma_lines.py 002241 --page <md>` |
| `build_qiankun_signals.py` | 九法三要素 + 速查表匹配（含 ma_structure） | `python3 scripts/build_qiankun_signals.py 002241` |
| `build_a_pool_ranking.py` | **质地 A 池专属排序页**：零口径重算，直接消费 `stock-worth-now/ranking.json` 筛 `q_grade=A` 的全部票（V4 治理闸后 25 只，禁写死），沿用原生排序键加全局名次 1–N + 十维序位移（≥10 全列）；位移根因写档位差非独立加分；§3 逐标附**机器定档(near/离场/入场) + 页面收益 + 回测(笔数/胜率/回撤/Δ前视/birth/verify)**，AST 读 `MAIN_CFG`（零副作用）+ `*-lookahead.json`/`*-page-verify.json`，0 笔占位档标「无可用档」；**全页回测口径统一为样本内最高档**（用户「所有数据都用样本内最高档比较才公平」）：§2 名次表定档/收益/笔数、§3 主表（入场/near/离场/收益/笔数/胜率/回撤/Calmar/笔数分层）全取 `*-main-best-grid.json` `rankRet[0]` 的 72 组收益冠军；§4 机器定档降级为 walk-forward 对照。🚨 口径统一≠真公平（笔数 2~113 差 56×、事后择优含前视），用笔数分层强披露；技术面只显示不排序 | `python3 scripts/build_a_pool_ranking.py` |
| `rank_stocks_now.py` | **个股「当下值得投资」排序唯一口径**：V1 退市 / V2 财务高风险 / V3 十维未覆盖 / **V4 监管立案**（`events/{code}-events.csv` 标题含「立案告知书」；公司主体立案→回避、实控人/董事/高管立案≤12 月→可投档降一级、超窗只标注；事件日 ≤ as_of 防回灌；触发案例 920593 鼎智科技 2026-11-25 + 600363 联创光电 2026-08-05）/ **V5 法律风险**（L1 回避/L2 降一级/L3 标注，与 V4 同源去重）/ **V6 ST 风险警示**（`universe.api_name` 精确前缀 ST/\*ST→回避、name 统一用 api_name 消除旧名掩盖；🚨 禁裸 grep ST，`EAST/ITER` 会误命中），叠加 P1 亏损/P2 增速≤−30% 降级闸；样本 171→可排 84/回避 45/数据不足 42。🚨 **资金占用 D7 不设硬闸**：events 732 条命中全是常规专项报告/制度，标题无金额不可机械判定，仅登记 `universe.role` 人工标注线索待核实。同跑产出 `13-market-views/stock-risk-overview.md` 风险总览（V1–V6 命中 + 数据源缺口）。**用工收缩 W-**（v6）：薪酬现金支出下降视作**走下坡路线索**，S1/S2 标走下坡路、S3 温和下降，进排序页「用工收缩」备注列 + A 池页时点标记，**只标注不进排序不硬否决**（代理变量非员工人数；前缀 W- 避开法律风险 L1/L2/L3）。🚨 治理信号原已落盘却未接线，v3 修订补 V4，禁再写死 A 池 26 只 | `python3 scripts/rank_stocks_now.py` |
| `build_legal_risk.py` | **法律风险指标（GOVLEGAL-001）**：零新增取数，从 132 只票的 `events/{code}-events.csv` 标题机械分级 **L1 回避 / L2 降级 / L3 标注**（公司立案/公司行政处罚/重大诉讼/失信为 L1；个人处罚/警示函/监管函/累计诉讼/司法冻结为 L2；原告诉讼/整改为 L3）。🚨 过滤问询函/尽调承诺函/最近五年汇总/解除冻结/反倾销；撤诉和解降 L3 且**票级化解**整组诉讼（欣旺达误判修正）；时效公司立案无窗、L1 其余 24 月、L2 12 月。产物 `04-meta/legal-risk/legal-ranking.{json,csv}` + `13-market-views/stock-legal-rank.md`；只登记公告事实、不判责任、不预判调查结论 R1/R3/R6 | `python3 scripts/build_legal_risk.py` |
| `build_layoff_signals.py` | **用工收缩线索（裁员代理变量，用户「裁员」选 B 抓历史员工数做信号）**：🚨 历史员工数无可靠自动源（新浪/同花顺返回空、东财 F10 `EMP_NUM` 只有当前值），**不臆造员工同比**，改用东财 `RPT_DMSK_FN_CASHFLOW.PAY_STAFF_CASH`（年报「支付给职工的现金」）+ `RPT_F10_FINANCE_GINCOME.TOTAL_OPERATE_INCOME` 算职工现金同比与用工剪刀差；S1 增收减人 / S2 收缩含双降 / S3 观察。**薪酬现金≠员工人数，不等于裁员认定**，不进排序不硬否决 R1/R3/R6。131 只 → S1 3 / S2 3 / S3 23 / 无信号 102；产物 `04-meta/workforce/layoff-signals.{json,csv}` + 总览页 §5 | `python3 scripts/build_layoff_signals.py` / `--only 002241` / `--limit 5` / `--force` |
| `build_a_pool_trendline.py` | **A 池历史 26 只滚动趋势线批量驱动**（2026-12-06，V4 后 25 只在池）：8 步链路 fetch→grid→pick→trendline→dingdang→lookahead(step5)→oos→register→report→verify，断点续跑（产物存在即跳过）、单只 `--only`、跳过 4 只历史已定档（600406/600309/002273/300760）；register 支持定档变化更新 MAIN_CFG。🚨 取数走腾讯复权四级降级（fqkline 两 host→newfqkline→proxy），禁改新浪 qfq.js 因子（基准漂移污染口径） | `python3 scripts/build_a_pool_trendline.py` / `--only 300124` / `--status` |
| `build_daily_analysis.py` | **PL-DAILY-001 单日分析页生成器**：六板块固定模板 + ①板块开盘行为标注 6 行（gap/c5/共振背离/分级/同类样本 n，派生不改 gate）+ ④b 双层口径行（执行=趋势线单系统 / 日操作参考=T入场+C确认W3，从 config.decision + combo JSON 自动读，物理隔离）+ `vs_baseline_block()` 相对600309基准对比块（仅「比基准更好」候选渲染，数据从 ranking.json / `04-meta/screen/all-a-baseline-600309.json` 动态读、零标数字硬编码，非候选标的历史页零影响）；模板与 `render()` 必须同步改；无 combo/config 标的自动降级标未检 | `python3 scripts/build_daily_analysis.py 600309 --date 2026-12-04 --name 600309` |
| `analyze_afternoon_open.py` | **13:05 下午首根分解**：午休段 vs 上午信息 vs 下午剩余（去重叠），133 只横截面；结论=午休非集中定价、上午不传导下午、下午首根有独立预测力 | `python3 scripts/analyze_afternoon_open.py` / `--symbol 600309` |
| `analyze_open_breadth.py` | **大盘首根横截面广度**：29 日 × 135 只，六项检验（同号率基线/首根→日内/个股超额 Rank IC/量能/竞价修正/广度择时）；结论=集体性成立、预测力全证伪，描述器非预测器 → `04-meta/opening-behavior/open-breadth-analysis.json` | `python3 scripts/analyze_open_breadth.py` / `--json` |
| `analyze_endpoint_openbar.py` | **端点前首根 5min**：164 只 × 329 端点横截面，描述（端点前同向冲杀 k=1 68.7%）+ precision（红→顶 4.71% vs 基准 3.43%）+ 前视纪律；结论=行为画像非端点预测器 → `04-meta/opening-behavior/endpoint-openbar-analysis.json` | `python3 scripts/analyze_endpoint_openbar.py` / `--json` |
| `build_relative_ratio.py` | **PL-RELRATIO-001 相对强弱比率偏离**：个股/大盘（日线250窗）+ 个股/板块（sw2/sw3 周线52窗）的 spread 去趋势偏离，事件去重+随机对照；结论=极端偏离后主流是「趋势放缓」53~72%，反转率低于随机对照（≠"差异过大必被修正"）→ `04-meta/opening-behavior/relative-ratio-analysis.json` | `python3 scripts/build_relative_ratio.py` / `--symbol 600309 --bench 000001` |
| `build_lead_lag_rotation.py` | **PL-LEADLAG-001 抢跑与接力轮动**：152 只沪深A股横截面，超额动量 top20/bot20 未来收益 + 大盘250日位置分层 + 启动段；结论=「最后拉落后」仅在大盘低位成立（落后+4.19% vs 抢跑−2.33%、抢跑胜率21.5%），高位消失 → `04-meta/opening-behavior/lead-lag-rotation.json` | `python3 scripts/build_lead_lag_rotation.py` / `--json` |
| `build_sector_rotation.py` | **PL-SECTORROT-001 板块轮动两层**：A 板块间（申万一级31行业周线，相对上证超额 top5/bot5 + 大盘250周位置分层）+ B 板块内（15主题赛道成分股相对本赛道等权超额 top¼/bot¼）；三层结论方向相反不可跨层搬（板块间动量延续 / 个股低位落后补涨 / 板块内短期高低切换），z_conservative 全<1.96 → `04-meta/opening-behavior/sector-rotation.json` + `sector-inner-rotation.json` | `python3 scripts/build_sector_rotation.py` / `--mode between\|inner\|all` / `--json` |
| `build_market_stage.py` | 市场阶段候选（5 阶段逐条判据 + 指数同步按个股交易日对齐自算）→ `04-meta/market-stage/` | `python3 scripts/build_market_stage.py --all` / `--page <md>` / `--no-fetch` / `--date D` |
| `build_valuation_band.py` | PE_TTM / PB_MRQ 的 1/3/5 年历史分位 → `04-meta/valuation/` | `python3 scripts/build_valuation_band.py 002241 --page <md>` |
| `build_peer_ops.py` | 同业经营横比（毛利率/净利率/ROE/周转/负债率 + 板块位次）→ `04-meta/peer-ops/` | `python3 scripts/build_peer_ops.py 002241 --page <md>` |
| **滚动趋势线（PL-TRENDROLL-001，可复刻任意个股）** | | |
| `fetch_daily_long.py` | S0 通用取数：任意代码自动推断 sh/sz/bj 前缀，2010 起 raw+qfq+hfq 三份，非正价告警（ETF 拦截）。🚨 2026-12-06：腾讯 `web.ifzq.gtimg.cn` 501 失效改 `ifzq.gtimg.cn`；晚上市标的早期空段跳过不抛异常 | `python3 scripts/fetch_daily_long.py --symbol 600406` |
| `run_trendline_pipeline.py` | S0~S8 主管线：日K端点→合成K线→ABC→候选池(skip≤4)→逐日选线→回测→**S6.5 离场对照**→near 36 档→组合 10 组→8 项验收；`--stage check/exit/full/all`，读 `{sym}-trendline-config.json`（含 `exit` 字段）；`--no-exit` 可跳过离场扫描 | `python3 scripts/run_trendline_pipeline.py --symbol 600406 --stage all` / `--stage exit` |
| `scan_exit_modes.py` | 离场口径对照**薄壳**（逻辑全在 `run_trendline_pipeline.scan_exit_modes()`，避免两份实现漂移）：固定画法/选线/入场只扫 7 档离场 + 阈值敏感性 5+6 档 + M72 配对诊断 + `d_sup` 死代码校验；`--main-mode` 指定主档（决定 ★ 与敏感性基线） | `python3 scripts/scan_exit_modes.py --symbol 600309 --main-mode 009a`（等价 `run_trendline_pipeline.py --stage exit`） |
| `build_rolling_trendline_backtest.py` | 600309 手写深度页构建（含 `EXIT_PRESETS` 五档离场，`--exit 009a\|009\|008\|007\|006` 一键切换主档；离场对照卡由脚本生成，重跑不丢） | `python3 scripts/build_rolling_trendline_backtest.py --exit 009a` |
| `build_chan_backtest.py` | **PL-CHAN-BACK-001 缠论端点反转对照**：同一份 600309 hfq 数据、同成本/起点，跑「严格老笔端点底买顶卖」收益 vs 趋势线 +503.99%；逐 bar 重算无前视（端点会被回溯替换，禁用全量端点按日期过滤）；`price_mode=close/open/highlow`、`gap=4/3/2` | `python3 scripts/build_chan_backtest.py` |
| `build_chan_full_backtest.py` | **PL-CHAN-FULL-001 完整缠论+周线日线联立**：分型→笔→线段→中枢→背驰→三类买卖点（逐bar重算），周线走势类型做方向闸门（走势必完美：趋势禁逆/盘整高抛低吸）；三档对照含无闸门/中间档/全档；🚨 禁用 `classify_structural_points` 回测（前视错配）、禁用「终点日期==当日」（恒0信号） | `python3 scripts/build_chan_full_backtest.py` |
| `build_trendline_page.py` | S9 标准页面生成器：**9 板块**（L1 三要素 / L2 池卡 / L3 主图 / 净值 / 漏斗+验收 / near 全档 / M1~M5 组合 / **⑨ 离场口径对照** / 分年+逐笔），版式与标的无关；数据源 `p["exit_modes"]`（`--no-exit` 可跳） | `python3 scripts/build_trendline_page.py --symbol 600406 --pair 1,4 --near 12` |
| `probe_daily_kline_rules.py` | **QK-TR-19/20 日K判读探针**：hfq 缺口/回补 + AVWAP（月/年锚），6 类断言（raw/hfq 日期、VWAP 双空间、回补顺序、锚点相等、截断无前视、累计区间）→ `04-meta/price-model/daily-kline-rules-verify.json`；🚨 qfq OHLC 不可与 raw 金额直接混算 | `python3 scripts/probe_daily_kline_rules.py` / `--codes 600406,600309` |
| `probe_top_bottom_patterns.py` | **QK-TR-21/22/23 顶底形态判读探针**：hfq 岛型反转（双缺口夹孤岛）+ 端点链 W/M/头肩/三重（比价换 hfq、按 syn_idx 排序）+ V型底（drop14%/vol1.3 分位阈值+4×5 邻域扫描）；8 类断言含事件去重（同日端点/同反弹日/同下缺口）→ `04-meta/price-model/top-bottom-patterns-verify.json` | `python3 scripts/probe_top_bottom_patterns.py` / `--codes 600406,600309` |
| `probe_space_measurement.py` | **QK-TR-24~28 空间测算判读探针**：Measured Move（颈线±H）+ ATR14 容错带 + 日内枢轴点（含朴素基准对照）+ 威科夫 Spring/Upthrust（分位阈值+邻域扫描）+ 极值后十字星（含全样本基线对照）；7 类断言 M1~M7 → `04-meta/price-model/space-measurement-verify.json`；🚨 hfq volume 与 quotes volume_lots 逐值一致，量比直接用 hfq；枢轴/极值是描述器非预测器 | `python3 scripts/probe_space_measurement.py` / `--codes 600406,600309` |
| `probe_relay_accumulation.py` | **QK-TR-29 中继蓄能重心线（证伪型）判读探针**：中继区间机械定义（up20≥p75 + box15 振幅≤p25 + 事件去重）→ 中轴两口径（几何中点/量能 VWAP）→ 三指标（above/vwap/space）；**5000 次置换检验直接证伪「重心上移→再涨一倍」**；7 类断言 R1~R7 → `04-meta/price-model/relay-accumulation-verify.json`；🚨 space 方向为负且 3×3 邻域 18 格符号一致，禁作预测器 | `python3 scripts/probe_relay_accumulation.py` / `--codes 600406,600309` |
| `probe_momentum_checklist.py` | **QK-TR-30 动能检查表（证伪型）判读探针**：七条动能表拆六条可复算项（结构HH/HL·回撤浅缩量·涨日量>跌日量·站稳成本线·强于指数·无派发）逐日打分 → `score≥5` vs `≤2` 两组 FWD20；**5000 次置换检验直接证伪「满足五条→涨更多/跌破成本线→衰竭」**（两标的 p 全>0.05、还在组收益更低）；7 类断言 K1~K7 → `04-meta/price-model/momentum-checklist-verify.json`；🚨 C4 成本线是 close×volume 月锚 VWAP 代理、非 QK-TR-20 amount 口径 AVWAP，禁冒名挂执行线 | `python3 scripts/probe_momentum_checklist.py` / `--codes 600406,600309` |
| `probe_vcp_contraction.py` | **QK-TR-31 VCP 波动率收缩（证伪型）判读探针**：k5 摆动腿序列 dd 与均量 vv 逐级递减 + 枢轴放量突破 → 对比全样本普通放量突破基线；**5000 次置换检验直接证伪「VCP 供给枯竭→收缩后涨更多」**（两标的 p=0.93/0.71 不显著、600406 反而更差）；7 类断言 K1~K7 → `04-meta/price-model/vcp-contraction-verify.json`；🚨 与 QK-TR-29 单次箱体分工不同、枢轴非 QK-TR-26 日内枢轴、N=3/4 样本薄只登记 | `python3 scripts/probe_vcp_contraction.py` / `--codes 600406,600309` |
| `build_turtle_reference.py` | **QK-TR-32 海龟趋势基线（参考层独立策略，非买卖指令）**：唐奇安通道 shift(1)+ATR20 Wilder+System1 20/10 上次盈利过滤/System2 55/20+2N止损+0.5N加仓≤4单位+抬止损+T+1+成本0.1%+全hfq；参数平原 15/8·20/10·55-20·60/20 + walk-forward 2018 切分；11 类断言 K1~K11 → `04-meta/price-model/turtle-reference-verify.json`；🚨 **实证两标的远跑输买入持有、S1/S2 方向相反**，只产统计不改 gate、2N/0.5N 禁搬定档层、TR-25 ATR14 与本卡 ATR20 口径不同 | `python3 scripts/build_turtle_reference.py` |
| `build_chan_trendline_combo.py` | **PL-COMBO-001 趋势线×完整缠论组合回测**：两系统还原为逐日潜在信号（非成交笔），七档组合（T_base/C_base/T入场C离场/T入场C确认/C入场T离场/AND/OR），窗口敏感性 W=0/1/3/5/10/20/40；双基准先复现 +503.99%/+59.47% 才可信；🚨 W=0 零信号（两系统从未同日）、W=20 收益超越=2笔日期运气（W40 回落）；W=3 Calmar 16.66>12.56 是唯一正价值区 | `python3 scripts/build_chan_trendline_combo.py` |
| **探针守门（DEADSWITCH，SRC-20261205-DEADSWITCH-001）** | | |
| `_probe_guard.py` | **「零变化 / 一批结果全等 ⇒ 先怀疑死代码」的唯一实现**：R1 某开关全部候选等于基线 ⇒ 死接线/无作用域；R2 同组 ≥3 个共用同一签名 ⇒ 无梯度；R3 引擎有参数、注册表无候选 ⇒ UNTESTED。只看 `(e,x,r)` 逐笔签名、不看语义；`SCOPE`/`KNOWN-DEAD` 声明**不豁免**（条件修好自动转 ALIVE） | `python3 scripts/_probe_guard.py --selftest`（8 条最小构造，改守门必跑） |
| `probe_deadswitch.py` | 引擎签名 ↔ 候选值注册表逐对账（对 `B.simulate` 每参数做单参数 A/B，基线=页面档本身，两标 KPI 逐项复现否则退出）→ `04-meta/price-model/deadswitch-audit.json` | `python3 scripts/probe_deadswitch.py` / `--json` / `--symbols 600309` |
| **前视审计 / 参数样本外（LOOKAHEAD，SRC-20261205-LOOKAHEAD-001）** | | |
| `probe_lookahead.py` | **「T 日有没有用到 T+N」的唯一验真手段**：逐日 walk-forward 重建（每个 T 只用 `raw[:T+1]` 重走端点→合成K线→ABC→线池→选线，与全样本视图逐日比）+ birth 收敛扫描 + 次日开盘成交 + 复权口径 + 除权日污染 → `{code}-lookahead.json`。判据：一致率<100% 就要报「虚增/不虚增」（看 `delta_ret` 符号）；birth 未冻结 = 还在吃未来 | `python3 scripts/probe_lookahead.py --symbol 600309`（全量 `--step 1` 约 3 分钟） |
| `pick_main_config.py` | **机器定档**（2026-12-06）：从 `{sym}-main-best-grid.json` 72 组按三判据选稳健主档（邻域极差≤50pp / 最大年占比≤55% / 正收益硬前提 / near 边界降权），输出 `{sym}-picked-config.json` 含可直接写 MAIN_CFG 的档位+披露理由。🚨 禁机械选收益最高档（273 +574% 虚增 583pp 反面教材）；四次修正：only1 全档无正收益→回退三条OR 可用档，positive 空时绝不返回 pool[0]（0 笔空档致 build_report 除零），全档无正收益返回「无可用档」（301606） | `python3 scripts/pick_main_config.py --all` |
| `register_new_symbols.py` | 把机器定档结果幂等注入 `build_600406_report.py` 的 NAMES+MAIN_CFG 两处（只追加不改历史档），label 自带「机器定档·非用户指定」 | `python3 scripts/register_new_symbols.py` |
| `probe_param_oos.py` | 规则参数样本外：按 `--split` 切两段，逐参数判 `ROBUST`（两段同向）/`IN-SAMPLE`（🚨 反向）/`SCOPE`（无对象）→ `{code}-param-oos.json`。两组：**单维**（vs 裸档）与**边际**（叠在当前页面档之上，才是落档口径）。当前结论：`gate` 整族 IN-SAMPLE（单维与边际**双组全反向**，S1 回撤改善恒 +0.00pp）⇒ 已撤销；`exit1` ROBUST。🚨 记住 `＋gate=50` 全样本 +956.59% 最香却 S1 −39.18pp | `python3 scripts/probe_param_oos.py --symbol 600309 [--split 2020-01-01]` |
| `build_chan_structure.py` | 缠论 包含处理→分型→笔→线段→中枢（日线/30F 双级别） | `python3 scripts/build_chan_structure.py 002241 --page <md>` |
| `build_comparison.py` | 比价关系（大盘/板块/行业位次/历年四比） | `python3 scripts/build_comparison.py 002241` |
| `build_index_qiankun.py` | **大盘九法**（上证/深证 × 价·向·量 + 势，含量能口径敏感性、阈值波动率标定、广度参照）→ `13-market-views/index-qiankun.md` + `04-meta/index-qiankun/*.json`；取数归 `fetch_index_quotes.py`，本脚本不再自带 `--fetch` | `python3 scripts/build_index_qiankun.py` / `--code 000001` / `--dry-run` |
| `build_quarterly_view.py` | 财务节奏区块（单季表/现金流三项/存货结构/分部/预期/分位）→ 回填 `FUNDAMENTAL_PACE` 区 | `python3 scripts/build_quarterly_view.py --all --dir <标的页目录>` |
| `build_stock_views.py` / `build_market_views.py` | 标的页/市场页装配（估值位置、筹码结构、九法区块） | `python3 scripts/build_stock_views.py` |

## kb_lint.py 检查项

| 规则 | 级别 | 含义 |
|------|------|------|
| `MISSING_FRONTMATTER` | error | 无 frontmatter |
| `MISSING_FIELD` | error | 缺 title/tags/created/updated/status/type |
| `BROKEN_LINK` | error | wikilink 指向不存在页面 |
| `MISSING_SOURCE` | error | 记录页缺 source（指向 imports 原件） |
| `MISSING_UNIT_OR_RANGE` | error | 化验/体检页缺「单位」或「参考区间」列 |
| `FORBIDDEN_PHRASE` | error | 出现处方性措辞（建议停药/建议加量…） |
| `SENSITIVE_ID` | error | 疑似身份证/完整手机号/银行卡 |
| `UNREGISTERED_TAG` | warn | 标签未在 `04-meta/kb-tags-guide.md` 注册 |
| `ORPHAN` | warn | 无入链孤立页 |
| `MISSING_INDEX` | warn | 目录缺 `_index.md` |
| `STALE` | info | 超 180 天未更新 |

自动跳过：`05-resources/templates/`（含占位符）、`05-resources/imports/`（人类原始素材区）。

## 约定

- 脚本一律从 `Path(__file__).resolve().parents[1]` 推库根，不写死 `/Users/...`
- 新增检查项必须同步更新本文件 + `AGENTS.md` §九 命令表
- 输出必须支持 `--json`，便于自动化流水线消费
