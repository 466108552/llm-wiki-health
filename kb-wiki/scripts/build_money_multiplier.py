#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""货币乘数（M2 / 储备货币）序列：单一数据源 -> JSON + 数据说明页 + HTML 图表页。

口径：央行口径 货币乘数 = M2 / 基础货币（储备货币）。
数据：
  - 2005-12 ~ 2016-03：用户原图（wind 资讯整理）14 点，含年中点
  - 2016-12 ~ 2026-10：年末值（央行货政报告 / 金融统计数据发布会 / 聚源计算）
  - 2020-08 ~ 2026-10：月度值（聚源计算 M2÷储备货币，央行月度资产负债表口径）
  - 2024-07 唯一例外：每经测算 8.3232（媒体口径，非聚源），source 字段单列

用法：python3 scripts/build_money_multiplier.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT.parent
OUT_DIR = ROOT / "wiki" / "06-invest" / "04-meta" / "money-multiplier"
HTML_PATH = WS / "money-multiplier-2005-2026.html"
ECHARTS_JS = (ROOT / "scripts" / "vendor" / "echarts.min.js").read_text(encoding="utf-8")

# ---------- 单一数据源 ----------
# 原图 14 点（wind 资讯整理，含年中点）
ORIGINAL_CHART = [
    ("2005-12", 4.67), ("2006-06", 5.12), ("2006-12", 4.43),
    ("2007-12", 3.97), ("2008-12", 3.68), ("2009-12", 4.11),
    ("2010-12", 3.92), ("2011-06", 3.84), ("2011-12", 3.79),
    ("2012-12", 3.86), ("2013-12", 4.08), ("2014-12", 4.18),
    ("2015-12", 5.04), ("2016-03", 5.10),
]

# 年末值（date, value, source, note）
YEAR_END = [
    ("2005", 4.67, "wind原图", "原图年末点"),
    ("2006", 4.43, "wind原图", "原图年末点"),
    ("2007", 3.97, "wind原图", "原图年末点"),
    ("2008", 3.68, "wind原图", "原图年末点；阶段低点"),
    ("2009", 4.11, "wind原图", "原图年末点"),
    ("2010", 3.92, "wind原图", "原图年末点"),
    ("2011", 3.79, "wind原图", "原图年末点；存款准备金率峰值期"),
    ("2012", 3.86, "wind原图", "原图年末点"),
    ("2013", 4.08, "wind原图", "原图年末点"),
    ("2014", 4.18, "wind原图", "原图年末点"),
    ("2015", 5.04, "wind原图", "原图年末点；首次跳升"),
    ("2016", 5.02, "央行货政报告", "2016Q4 货政报告：年末 5.02，比上年末低 0.02"),
    ("2017", 5.25, "聚源计算", "央行报告口径 5.21，商业源 5.25；差 0.04"),
    ("2018", 5.52, "央行口径测算", "降准驱动，8 次降准"),
    ("2019", 6.13, "央行发布会", "阮健弘：2019 末 6.13；聚源 6.127829；破 6"),
    ("2020", 6.62, "央行货政报告", "8 月末 7.17 为当时历史最高；聚源 6.618068"),
    ("2021", 7.23, "聚源计算", "7.232143"),
    ("2022", 7.38, "聚源计算", "7.381289"),
    ("2023", 7.51, "聚源计算", "7.512689"),
    ("2024", 8.52, "聚源计算", "8.518968；5 月 8.44 阶段高点"),
    ("2025", 8.52, "聚源计算", "8.524316"),
    ("2026", 8.88, "聚源计算", "截至 2026-10 的 8.87787；11 月未发布"),
]

# 月度值（聚源计算 M2÷储备货币）；2024-07 为每经测算，单列来源
MONTHLY = [
    ("2020-08", 7.166505, "聚源计算"), ("2020-09", 6.856109, "聚源计算"),
    ("2020-10", 7.109325, "聚源计算"), ("2020-11", 6.905801, "聚源计算"),
    ("2020-12", 6.618068, "聚源计算"),
    ("2021-01", 6.985143, "聚源计算"), ("2021-02", 6.953776, "聚源计算"),
    ("2021-03", 6.962672, "聚源计算"), ("2021-04", 7.098410, "聚源计算"),
    ("2021-05", 7.095596, "聚源计算"), ("2021-06", 7.142774, "聚源计算"),
    ("2021-07", 7.411787, "聚源计算"), ("2021-08", 7.521084, "聚源计算"),
    ("2021-09", 7.223348, "聚源计算"), ("2021-10", 7.417265, "聚源计算"),
    ("2021-11", 7.413269, "聚源计算"), ("2021-12", 7.232143, "聚源计算"),
    ("2022-01", 7.340104, "聚源计算"), ("2022-02", 7.428872, "聚源计算"),
    ("2022-03", 7.445599, "聚源计算"), ("2022-04", 7.648506, "聚源计算"),
    ("2022-05", 7.773423, "聚源计算"), ("2022-06", 7.723071, "聚源计算"),
    ("2022-07", 7.952191, "聚源计算"), ("2022-08", 7.969522, "聚源计算"),
    ("2022-09", 7.683903, "聚源计算"), ("2022-10", 7.847686, "聚源计算"),
    ("2022-11", 7.906104, "聚源计算"), ("2022-12", 7.381289, "聚源计算"),
    ("2023-01", 7.628840, "聚源计算"), ("2023-02", 7.863520, "聚源计算"),
    ("2023-03", 7.730806, "聚源计算"), ("2023-04", 7.986118, "聚源计算"),
    ("2023-05", 8.194220, "聚源计算"), ("2023-06", 7.866226, "聚源计算"),
    ("2023-07", 8.204920, "聚源计算"), ("2023-08", 8.115687, "聚源计算"),
    ("2023-09", 7.959584, "聚源计算"), ("2023-10", 8.219596, "聚源计算"),
    ("2023-11", 8.018543, "聚源计算"), ("2023-12", 7.512689, "聚源计算"),
    ("2024-01", 7.887990, "聚源计算"), ("2024-02", 8.052224, "聚源计算"),
    ("2024-03", 8.216613, "聚源计算"), ("2024-04", 8.302483, "聚源计算"),
    ("2024-05", 8.440305, "聚源计算"), ("2024-06", 8.215135, "聚源计算"),
    ("2024-07", 8.323200, "每经测算(媒体口径)", "每经据央行金融数据测算 8.3232；非聚源值"),
    ("2024-08", 8.500159, "聚源计算"), ("2024-09", 8.162893, "聚源计算"),
    ("2024-10", 8.559351, "聚源计算"), ("2024-11", 8.491074, "聚源计算"),
    ("2024-12", 8.518968, "聚源计算"),
    ("2025-01", 8.194350, "聚源计算"), ("2025-02", 8.406314, "聚源计算"),
    ("2025-03", 8.652869, "聚源计算"), ("2025-04", 8.699594, "聚源计算"),
    ("2025-05", 8.882776, "聚源计算"), ("2025-06", 8.711028, "聚源计算"),
    ("2025-07", 8.859654, "聚源计算"), ("2025-08", 8.927734, "聚源计算"),
    ("2025-09", 8.684698, "聚源计算"), ("2025-10", 8.870366, "聚源计算"),
    ("2025-11", 8.863542, "聚源计算"), ("2025-12", 8.524316, "聚源计算"),
    ("2026-01", 8.783848, "聚源计算"), ("2026-02", 8.545750, "聚源计算"),
    ("2026-03", 8.657307, "聚源计算"), ("2026-04", 8.863285, "聚源计算"),
    ("2026-05", 9.040068, "聚源计算"), ("2026-06", 8.787172, "聚源计算"),
    ("2026-07", 8.780063, "聚源计算"), ("2026-08", 8.879933, "聚源计算"),
    ("2026-09", 8.707761, "聚源计算"), ("2026-10", 8.877870, "聚源计算"),
]

# ---------- 派生统计 ----------
latest = MONTHLY[-1]
m_high = max(MONTHLY, key=lambda x: x[1])
m_low = min(MONTHLY, key=lambda x: x[1])
y_2008 = next(x for x in YEAR_END if x[0] == "2008")
y_2025 = next(x for x in YEAR_END if x[0] == "2025")
rise_total = (latest[1] / y_2008[1] - 1) * 100
rise_10y = (latest[1] / next(x for x in YEAR_END if x[0] == "2016")[1] - 1) * 100
y2026 = [x for x in MONTHLY if x[0].startswith("2026")]
avg2026 = sum(x[1] for x in y2026) / len(y2026)

# ---------- JSON ----------
data = {
    "meta": {
        "indicator": "货币乘数",
        "formula": "M2 / 基础货币（储备货币）",
        "unit": "倍",
        "collected_at": "2026-12-04",
        "latest": {"date": latest[0], "value": latest[1], "source": latest[2]},
        "next_release": "2026-11 金融数据预计 2026-12 中旬发布；届时补齐",
        "caveat": "央行口径（M2÷储备货币）与 M2÷央行总资产口径数值系统性偏低，不可混用；季末月（3/6/9/12）口径最规范",
    },
    "stats": {
        "2008年末低点": y_2008[1],
        "2025年末": y_2025[1],
        "最新": latest[1],
        "较2008低点涨幅pct": round(rise_total, 2),
        "较2016年末涨幅pct": round(rise_10y, 2),
        "月度区间最高": {"date": m_high[0], "value": m_high[1]},
        "月度区间最低": {"date": m_low[0], "value": m_low[1]},
        "2026年月均": round(avg2026, 3),
        "月度样本数": len(MONTHLY),
    },
    "sources": [
        {"name": "wind 资讯整理（用户原图）", "span": "2005-12 ~ 2016-03", "type": "原图二次整理"},
        {"name": "中国人民银行《货币政策执行报告》", "span": "2016Q4 / 2026Q3 等", "type": "一手来源"},
        {"name": "中国人民银行金融统计数据发布会", "span": "2019 年度等", "type": "一手来源"},
        {"name": "聚源计算（货币乘数:当期值:月，M2÷储备货币）", "span": "2016-12 ~ 2026-10", "type": "衍生计算（央行口径）"},
        {"name": "每日经济新闻测算", "span": "2024-07 单月", "type": "媒体测算，需核实原文"},
    ],
    "original_chart_14pts": [{"date": d, "value": v} for d, v in ORIGINAL_CHART],
    "year_end": [{"date": d, "value": v, "source": s, "note": n} for d, v, s, n in YEAR_END],
    "monthly": [{"date": d, "value": v, "source": s, **({"note": n} if len(r) > 3 else {})}
                for r in MONTHLY for d, v, s, *n in [r]],
}
OUT_DIR.mkdir(parents=True, exist_ok=True)
(OUT_DIR / "series.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

# ---------- 数据说明页 ----------
def md_table(rows, headers):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(x) for x in r) + " |")
    return "\n".join(out)

ye_rows = [(d + ("（截至10月）" if d == "2026" else ""), f"{v:.2f}", s, n) for d, v, s, n in YEAR_END]
mo_recent = [(r[0], f"{r[1]:.3f}", r[2]) for r in MONTHLY if r[0] >= "2025-01"]

readme = f"""---
title: "货币乘数序列数据（2005–2026）"
aliases: [货币乘数数据, money-multiplier-series]
tags: [kind:rule, invest:foundation]
created: 2026-12-04
updated: 2026-12-04
status: published
type: dataset
domain: general
member: family
confidence: high
---

# 货币乘数序列数据（2005–2026）

> [!NOTE] 货币乘数 = M2 ÷ 基础货币（储备货币），央行口径；本页为机器可复现的单一数据源，最新值 **{latest[1]:.2f} 倍（{latest[0]}）**，配套图表见工作区根目录 `money-multiplier-2005-2026.html`。

## 一、口径与红线

- **主口径**：央行口径 `M2 ÷ 基础货币（储备货币）`。坊间 `M2 ÷ 央行总资产` / `外汇占款+黄金口径` 算出的数值系统性偏低（如 2016 年 4.51、2015 年 4.38），**不可混用**。
- **季末效应**：3/6/9/12 月为基础货币完整披露月，口径最规范；1/2/4/5 月非季末基础货币为倒推示意值，仅看趋势。
- **发布时滞**：央行不按月公布货币乘数，月度值为聚源按央行月度资产负债表计算；`{latest[0]}` 后一个月数据预计 12 月中旬发布。
- R1 不荐股 / R4 不追噪音：本页只登记宏观流动性的客观数据，不构成任何买卖判断。

## 二、年末序列（22 点）

{md_table(ye_rows, ['日期', '货币乘数(倍)', '来源', '备注'])}

## 三、月度序列（{len(MONTHLY)} 点，近端节选 2025-01 起）

{md_table(mo_recent, ['月份', '货币乘数(倍)', '来源'])}

> 完整 {len(MONTHLY)} 点见 [[wiki/06-invest/04-meta/money-multiplier/series.json|series.json]]。

## 四、关键统计

| 指标 | 值 |
|---|---|
| 2008 年末阶段低点 | {y_2008[1]:.2f} 倍 |
| 最新（{latest[0]}） | {latest[1]:.2f} 倍 |
| 较低点累计 | +{rise_total:.1f}% |
| 较 2016 年末（≈5.02） | +{rise_10y:.1f}% |
| 月度区间最高 | {m_high[1]:.3f} 倍（{m_high[0]}） |
| 月度区间最低 | {m_low[1]:.3f} 倍（{m_low[0]}） |
| 2026 年月均 | {avg2026:.2f} 倍 |

## 五、来源登记

{md_table([(s['name'], s['span'], s['type']) for s in data['sources']], ['来源', '覆盖区间', '类型'])}

## 关联

- [[wiki/06-invest/03-foundation/macro-liquidity-frameworks|宏观流动性与估值分析框架（P0 六条）]] · [[wiki/06-invest/04-meta/money-multiplier/series.json|机器可读数据]]
"""
(OUT_DIR / "money-multiplier.md").write_text(readme, encoding="utf-8")

# ---------- HTML ----------
ye_lbl = json.dumps([r[0] for r in YEAR_END], ensure_ascii=False)
ye_val = json.dumps([r[1] for r in YEAR_END])
mo_lbl = json.dumps([r[0] for r in MONTHLY], ensure_ascii=False)
mo_val = json.dumps([r[1] for r in MONTHLY])
mo_src = json.dumps([r[2] for r in MONTHLY], ensure_ascii=False)
media_idx = json.dumps([i for i, r in enumerate(MONTHLY) if "媒体" in r[2]])

html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>中国货币乘数 2005–2026</title>
<script>{ECHARTS_JS}</script>
<style>
:root{{--bg:#f7f8fa;--card:#fff;--ink:#1a1d24;--sub:#5b6472;--line:#e5e9f0;--accent:#b02a2a;--accent2:#2f6fb0;--band:#fdf3f3}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65}}
.wrap{{max-width:1080px;margin:0 auto;padding:32px 20px 64px}}
h1{{font-size:28px;margin:0 0 6px;letter-spacing:.5px}}
h2{{font-size:19px;margin:34px 0 14px;padding-left:10px;border-left:4px solid var(--accent)}}
.sub{{color:var(--sub);font-size:13px;margin-bottom:24px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:18px;box-shadow:0 1px 3px rgba(0,0,0,.03)}}
.kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}}
.kpi{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px}}
.kpi .v{{font-size:26px;font-weight:700;color:var(--accent)}}
.kpi .v.blue{{color:var(--accent2)}}
.kpi .l{{font-size:12px;color:var(--sub);margin-top:5px}}
.tldr{{background:linear-gradient(135deg,#fff,#fdf6f6);border-left:4px solid var(--accent)}}
.tldr p{{margin:8px 0;font-size:14px}}
.tag{{display:inline-block;background:#eef2f7;color:var(--sub);border-radius:4px;padding:2px 8px;font-size:12px;margin-right:6px}}
.chart{{width:100%;height:380px}}
table{{width:100%;border-collapse:collapse;font-size:13px;margin-top:10px}}
th,td{{padding:8px 10px;text-align:right;border-bottom:1px solid var(--line)}}
th{{background:#f3f5f8;color:var(--sub);font-weight:600;position:sticky;top:0}}
th:first-child,td:first-child{{text-align:left}}
.tscroll{{max-height:460px;overflow:auto}}
.note{{background:var(--band);border:1px solid #f0d9d9;border-radius:8px;padding:12px 16px;font-size:13px;color:#7a3030}}
.src{{font-size:12px;color:var(--sub);margin-top:8px}}
.src a{{color:var(--accent2);text-decoration:none}}
.toggle{{display:inline-flex;border:1px solid var(--line);border-radius:6px;overflow:hidden;margin-bottom:12px}}
.toggle button{{border:0;background:#fff;padding:6px 14px;font-size:13px;cursor:pointer;color:var(--sub)}}
.toggle button.on{{background:var(--accent);color:#fff}}
.hide{{display:none}}
ul{{margin:8px 0;padding-left:20px;font-size:14px}}
li{{margin:5px 0}}
@media(max-width:720px){{.kpis{{grid-template-columns:repeat(2,1fr)}}}}
</style>
</head>
<body>
<div class="wrap">
<h1>中国货币乘数 2005–2026</h1>
<div class="sub">口径：M2 ÷ 基础货币（储备货币）　·　数据截至 {latest[0]}　·　采集 {data['meta']['collected_at']}　·　<span class="tag">客观统计</span><span class="tag">非投资建议</span></div>

<div class="card tldr">
<b>结论先行</b>
<p>① 货币乘数从 2008 年末低点 <b>{y_2008[1]:.2f}</b> 升至 <b>{latest[1]:.2f}</b>（{latest[0]}），累计 <b>+{rise_total:.0f}%</b>；较 2016 年末约 5.02 十年间 <b>+{rise_10y:.0f}%</b>。</p>
<p>② 三段驱动完全不同：<b>2005–2011</b> 提准压制（3.7–5.1 震荡）→ <b>2016–2021</b> 降准驱动（5.02→7.23，基础货币五年仅 +6.6%）→ <b>2022–2026</b> 分母收缩+派生效率（7.38→8.88）。</p>
<p>③ 月度区间高点为 <b>{m_high[1]:.2f}（{m_high[0]}）</b>，2026 年月均 <b>{avg2026:.2f}</b>；季末月（3/6/9/12）常季节性回落，看趋势宜用移动平均。</p>
</div>

<div class="kpis">
<div class="kpi"><div class="v">{latest[1]:.2f}</div><div class="l">最新值 · {latest[0]}</div></div>
<div class="kpi"><div class="v blue">+{rise_total:.0f}%</div><div class="l">较 2008 低点 {y_2008[1]:.2f}</div></div>
<div class="kpi"><div class="v">{m_high[1]:.2f}</div><div class="l">区间高点 · {m_high[0]}</div></div>
<div class="kpi"><div class="v blue">{len(MONTHLY)}</div><div class="l">月度样本数</div></div>
</div>

<h2>一、年末序列（2005–2026）</h2>
<div class="card">
<div id="c1" class="chart"></div>
<div class="src">来源：2005–2015 wind 原图；2016 央行货政报告；2017–2018 央行口径测算/聚源；2019–2020 央行发布会/货政报告；2021–2026 聚源计算。2026 为截至 10 月值。</div>
</div>

<h2>二、月度序列（2020-08 – 2026-10）</h2>
<div class="card">
<div class="toggle"><button id="bChart" class="on" onclick="sw('chart')">图</button><button id="bTable" onclick="sw('table')">表</button></div>
<div id="mChart"><div id="c2" class="chart"></div></div>
<div id="mTable" class="tscroll hide">
<table><thead><tr><th>月份</th><th>货币乘数(倍)</th><th>来源</th></tr></thead><tbody id="mBody"></tbody></table>
</div>
<div class="src">来源：聚源计算「货币乘数:当期值:月」（M2÷储备货币，央行月度资产负债表口径）；2024-07 为每经测算 8.3232（媒体口径，非聚源，图中以空心点标注）。</div>
</div>

<h2>三、口径与避坑</h2>
<div class="card">
<div class="note">🚨 <b>两个口径不可混用</b>：央行口径（M2÷储备货币，本页主口径）与坊间「M2÷央行总资产 / 外汇占款+黄金口径」算出的数值系统性偏低（如 2016 年 4.51、2015 年 4.38）。跨年对比必须保持同一口径。</div>
<ul>
<li><b>季末效应</b>：3/6/9/12 月基础货币完整披露；1/2/4/5 月为基础货币倒推示意值，仅看趋势，季末回落次月反弹属常态。</li>
<li><b>发布时滞</b>：央行不按月公布货币乘数，月度值由聚源按央行月度资产负债表计算；2026-11 数据预计 12 月中旬发布。</li>
<li><b>乘数上升 ≠ 宽信用见效</b>：2026 年乘数创新高但 10 月人民币贷款减少 1000 亿元——M2 增长更多由基础货币和非银渠道支撑，派生需求侧偏弱。</li>
<li><b>驱动切换</b>：2016–2021 靠降准（法定准备金率 16.5%→9.4%），2024 后靠基础货币主动收缩（2023 末 38.90 万亿→2024-06 37.13 万亿）。</li>
</ul>
</div>

<h2>四、数据来源</h2>
<div class="card"><table><thead><tr><th>来源</th><th>覆盖区间</th><th>类型</th></tr></thead><tbody>
"""
for s in data['sources']:
    html += f"<tr><td>{s['name']}</td><td>{s['span']}</td><td>{s['type']}</td></tr>"
html += f"""</tbody></table></div>

<div class="sub" style="margin-top:28px">配套机器可读数据：<code>wiki/06-invest/04-meta/money-multiplier/series.json</code>　·　生成脚本：<code>scripts/build_money_multiplier.py</code></div>
</div>

<script>
// 表格生成不依赖 echarts，先执行以防 CDN 失败导致后续区块全空
(function(){{
  var lbl={mo_lbl}, val={mo_val}, src={mo_src};
  var body=document.getElementById('mBody');
  for(var i=lbl.length-1;i>=0;i--){{
    var tr=document.createElement('tr');
    var c1=document.createElement('td');c1.textContent=lbl[i];
    var c2=document.createElement('td');c2.textContent=val[i].toFixed(3);
    var c3=document.createElement('td');c3.textContent=src[i];
    tr.appendChild(c1);tr.appendChild(c2);tr.appendChild(c3);body.appendChild(tr);
  }}
}})();
function sw(mode){{
  var isChart=mode==='chart';
  document.getElementById('mChart').className=isChart?'':'hide';
  document.getElementById('mTable').className=isChart?'hide':'tscroll';
  document.getElementById('bChart').className=isChart?'on':'';
  document.getElementById('bTable').className=isChart?'':'on';
}}
// 图表单独 try/catch：即使 CDN 不可达也不影响表格与正文
try{{
  var yLbl={ye_lbl}, yVal={ye_val};
  var mLbl={mo_lbl}, mVal={mo_val};
  var mediaIdx={media_idx};
  var c1=echarts.init(document.getElementById('c1'));
  c1.setOption({{
    tooltip:{{trigger:'axis'}},
    grid:{{left:50,right:24,top:30,bottom:60}},
    xAxis:{{type:'category',data:yLbl,axisLabel:{{rotate:45,fontSize:11}}}},
    yAxis:{{type:'value',name:'倍',min:3,max:10}},
    series:[{{
      name:'货币乘数',type:'line',data:yVal,smooth:true,
      symbol:'circle',symbolSize:6,lineStyle:{{width:3,color:'#b02a2a'}},itemStyle:{{color:'#b02a2a'}},
      areaStyle:{{color:'rgba(176,42,42,0.07)'}},
      markLine:{{silent:true,symbol:'none',data:[
        {{yAxis:5.02,name:'2016',lineStyle:{{color:'#999',type:'dashed'}}}},
        {{yAxis:7.23,name:'2021',lineStyle:{{color:'#999',type:'dashed'}}}}
      ]}}
    }}]
  }});
  var dots=mLbl.map(function(l,i){{
    if(mediaIdx.indexOf(i)>=0){{return {{value:mVal[i],symbolSize:9,itemStyle:{{color:'#fff',borderColor:'#b02a2a',borderWidth:2}}}};}}
    return mVal[i];
  }});
  var c2=echarts.init(document.getElementById('c2'));
  c2.setOption({{
    tooltip:{{trigger:'axis',formatter:function(p){{return p[0].axisValue+'<br/>货币乘数：'+Number(p[0].value).toFixed(3)+' 倍';}}}},
    grid:{{left:50,right:24,top:30,bottom:70}},
    xAxis:{{type:'category',data:mLbl,axisLabel:{{rotate:60,fontSize:10,interval:5}}}},
    yAxis:{{type:'value',name:'倍',min:6.5,max:9.2,scale:true}},
    dataZoom:[{{type:'inside'}},{{type:'slider',height:18,bottom:10}}],
    series:[{{
      name:'货币乘数',type:'line',data:dots,smooth:true,
      symbol:'none',lineStyle:{{width:2,color:'#2f6fb0'}},itemStyle:{{color:'#2f6fb0'}},
      areaStyle:{{color:'rgba(47,111,176,0.07)'}}
    }}]
  }});
  window.addEventListener('resize',function(){{c1.resize();c2.resize();}});
}}catch(e){{console.warn('ECharts 不可用，表格仍可查阅：',e);}}
</script>
</body>
</html>
"""
HTML_PATH.write_text(html, encoding="utf-8")

print(f"[OK] JSON: {OUT_DIR / 'series.json'}")
print(f"[OK] MD:   {OUT_DIR / 'money-multiplier.md'}")
print(f"[OK] HTML: {HTML_PATH}")
print(f"[STAT] latest={latest[1]:.3f}@{latest[0]} | year_end={len(YEAR_END)} | monthly={len(MONTHLY)} | high={m_high[1]:.3f}@{m_high[0]}")
