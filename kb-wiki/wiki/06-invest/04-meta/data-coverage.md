---
title: "数据覆盖矩阵"
aliases: [data-coverage, automation-matrix]
tags: [kind:registry, invest:foundation, meta:map]
created: 2026-11-29
updated: 2026-11-29
status: published
type: overview
layer: L3
domain: general
member: family
confidence: high
---

# 数据覆盖矩阵

> [!NOTE] 这张表只回答一件事：**某个数据缺口现在到底能不能自动取**。
> 每一行都必须写清「原始判断 → 现在的状态 → 产物路径 → 复算命令 → 核验证据」，
> 标 ❌ 的必须给出**被证伪的尝试**，不能只写"需要一手 PDF"了事。

## 一、总表（12 项）

| 优先级 | 缺什么 | 原始判断 | 现状 | 产物 | 复算命令 |
|--------|--------|:--------:|:----:|------|----------|
| P0 | 季度序列 8–12 个单季 | ✅ 可脚本 | ✅ **单一实现** | `04-meta/quarters/{code}-single-quarter.csv` | `fetch_quarters.py <code>` |
| P0 | 存货结构（原材料/在产品/库存商品/周转材料/发出商品） | ❌ 需一手 PDF | ✅ **已自动化（解析 PDF 附注）** | `04-meta/inventory/{code}-inventory-structure.csv` | `fetch_inventory_note.py <code>` |
| P0 | 分部收入 + 分部毛利率 | ❌ 需一手 PDF | ✅ 接口可取（东财 F10 转述） | `04-meta/segments/` | `fetch_segments.py` |
| P0 | 现金流三项 + 有息负债 + 财务费用 | ✅ 可脚本 | ✅ 三项 + 有息负债 7 分项（含租赁） + 利息费用/收入 + 汇兑残差 | `04-meta/quarters/{code}-cumulative.csv` | `fetch_quarters.py <code>` |
| P1 | PE/PB 五年历史分位带 | ✅ 可脚本 | ✅ 1/3/5 年三档分位 | `04-meta/valuation/{code}-band.json` | `build_valuation_band.py <code>` |
| P1 | 机构一致预期 EPS + 业绩预告 | ✅ 部分 | ✅ 预期 + 修正方向 + 当年完成度 + 预告区间 | `04-meta/consensus/` | `fetch_consensus.py` |
| P2 | 事件日历 | ✅ 部分 | ✅ 9 类 × 400 条/只 | `04-meta/events/{code}-events.csv` | `fetch_events.py --pages 4` |
| P2 | 股权激励考核目标 | 手工 | 🔶 **计划要素已自动，考核目标仍手工** | `04-meta/events/{code}-incentive-plans.csv` | `fetch_events.py` |
| P2 | 机构持仓变化（基金/北向/QFII） | ✅ 可脚本 | ✅ 机构/基金/十大流通进出/北向 | `04-meta/institution/` | `fetch_institution.py` |
| P2 | 下游季度出货量（TWS/VR/AR） | ❌ 手工 | ❌ **仍手工**（IDC/Canalys 无公开接口） | — | — |
| P2 | 汇率敞口（海外收入占比 / 汇兑损益） | 半 | 🔶 境外占比自动；**纯汇兑损益仅残差** | 占比在 `segments`，残差在 `quarters` | `fetch_segments.py` / `fetch_quarters.py` |

## 二、两项「原判不可自动化」的反转记录

### 2.1 存货结构：从"需一手 PDF"到可解析

原判断是"只能读年报附注 PDF，人工抄"。实际做出来的是**程序化读 PDF**，而不是放弃：

| 环节 | 做法 |
|------|------|
| 找报告 | 巨潮 `topSearch/query` 取 orgId → `hisAnnouncement/query` 按标题正则 `^\d{4}年(半年度\|年度)报告$` 匹配，剔除摘要/英文/更正 |
| 解析 | pypdf 提取文本 → 定位含「原材料+库存商品+期末余额」的页 → 按行名切段取数 |
| 单位 | **不信任表头**：用资产负债表存货反推换算系数（元/千元/万元/百万元），偏差 >10% 直接报"校准失败" |
| 交叉校验 | 三只标的实测单位校准偏差 **0.00%**（宁德/比亚迪为「千元」，歌尔为「元」） |

**四道校验**（都写进脚本，缺一个就会静默出错）：

- 单位校准：`合计账面价值` vs 资产负债表存货，偏差 >10% 直接报"校准失败"，不硬套；
- **分项加总**：各分类加总须等于合计 ±0.1%，否则报"疑有行串列"；
- 行内一致性：`账面余额 − 跌价准备 = 账面价值`；
- 报表页定位：必须是同时含「原材料 + 库存商品 + 期末余额」的页。

四个坑（都已写进脚本注释，避免后人重踩）：

1. **数字跨行断开** — `13,432,081,014.8\n9`，须先把「数字间换行」删掉再取数；
2. **行名折行** — `原材 料`，用 `原\s*材\s*料` 匹配；直接用 `find("原材料")` 会跳到后面「跌价准备变动表」的同名行；
3. **各行顺序因公司而异** — 宁德把「合同履约成本」排在「周转材料」之后，用固定顺序游标推进会把后几行数字吃掉（曾把库存商品解析成 16 个数字）。改为"每个行名取首次出现位置再按位置排序"；
4. **空列导致数字个数不定** — 无跌价准备的类别只出 4 个数字，当年新增科目（合同履约成本）只出 2 个；
   一律要按"余额=价值"反推列义，否则整行错位。歌尔 2025 年报曾因此少算 0.30 亿（分项加总校验抓出来的）。

### 2.2 分部毛利率：从"需一手 PDF"到接口可取

东财 `PC_HSF10/BusinessAnalysis/PageAjax`（`zygcfx` 段）直接给按产品/按地区的收入、占比、毛利率，
另有 `overseas_revenue_ratio_pct`（歌尔 84.34%）——原判断中的"汇率敞口海外占比"一并解决。
**但仍是转述稿**，跨年比较分部划径须回年报原文。

## 三、仍是人工的三项（附被证伪的尝试）

| 项 | 试过什么 | 结论 |
|----|----------|------|
| 纯汇兑损益 | 东财利润表 `EXCHANGE_INCOME` 字段 | **字段存在但恒为 None**（三只 0/12 期有值），废弃字段。只能用「财务费用 − 利息费用 + 利息收入」算残差，含手续费，不是纯汇兑 |
| 存货分类（季报口径） | 三季报 PDF | 季报**不披露**存货附注，故最新结构数据必然滞后总额一期（歌尔：结构止于 2026-06-30，总额已到 2026-09-30） |
| 下游出货量 | 搜索 IDC/Canalys 接口 | 均为付费报告，无公开 API。可在 `04-meta/industry/` 人工落 CSV，脚本不伪造 |
| 股权激励考核目标 | `RPT_EQUITY_INCENTIVE` | 只给计划要素（股数/行权价/进度/授权日），**考核条件在草案 PDF 正文**，未结构化 |

## 四、全链复算顺序

```bash
# 行情与财务（日K 250 根 / 季报 / 分部 / 预期 / 机构 / 事件）
python3 scripts/fetch_quotes.py --all
python3 scripts/fetch_financials.py --no-latest
python3 scripts/fetch_quarters.py --all        # 单季唯一实现 → 04-meta/quarters/
python3 scripts/fetch_segments.py
python3 scripts/fetch_consensus.py
python3 scripts/fetch_institution.py
python3 scripts/fetch_events.py --pages 4
python3 scripts/fetch_inventory_note.py --all   # 一手 PDF 附注 → 04-meta/inventory/

# 派生视图
python3 scripts/build_valuation_band.py --all
python3 scripts/build_ma_lines.py --all
python3 scripts/build_chan_structure.py --all
python3 scripts/build_market_stage.py --all --no-fetch
python3 scripts/build_qiankun_signals.py --all
python3 scripts/build_quarterly_view.py --all --dir wiki/06-invest/02-assets
python3 scripts/build_stock_views.py
python3 scripts/build_market_views.py
python3 scripts/build_index.py
python3 scripts/kb_lint.py
```

## 五、口径纪律（三条必守）

1. **单季只有一份**：`04-meta/quarters/` 是唯一实现。差分结果与东财官方单季口径（`DJD_*_YOY`）交叉校验
   **171 项 0 差异**（3 只 × 57 项）。历史上曾有两套差分并存（另一套在 `financials/quarterly.csv`），已删除。
2. **机构家数不可跨披露类型比**：中报/年报披露全部基金，一/三季报只披前十大。歌尔基金 958→31 家、
   占流通 10.06%→2.24% 是**披露范围变化**，不是赎回。
3. **存货总额与存货结构不同源**：总额来自资产负债表（季度更新），结构来自定期报告附注（半年/年度更新）。
   两者不可相减，也不可跨期套用。

## 关联
- 数据域与来源 → [[wiki/06-invest/04-meta/source-registry|来源登记表]]
- 变更历史 → [[wiki/06-invest/04-meta/version-log|版本日志]]
- 标的页 → [[wiki/06-invest/02-assets/002241-歌尔股份|歌尔股份]] · [[wiki/06-invest/02-assets/300750-宁德时代|宁德时代]] · [[wiki/06-invest/02-assets/002594-比亚迪|比亚迪]]
- 总览 → [[wiki/06-invest/00-dashboard|总览仪表盘]]
