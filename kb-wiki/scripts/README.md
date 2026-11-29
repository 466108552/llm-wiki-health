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
| `build_market_stage.py` | 市场阶段候选（5 阶段逐条判据 + 指数同步按个股交易日对齐自算）→ `04-meta/market-stage/` | `python3 scripts/build_market_stage.py --all` / `--page <md>` / `--no-fetch` / `--date D` |
| `build_valuation_band.py` | PE_TTM / PB_MRQ 的 1/3/5 年历史分位 → `04-meta/valuation/` | `python3 scripts/build_valuation_band.py 002241 --page <md>` |
| `build_peer_ops.py` | 同业经营横比（毛利率/净利率/ROE/周转/负债率 + 板块位次）→ `04-meta/peer-ops/` | `python3 scripts/build_peer_ops.py 002241 --page <md>` |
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
