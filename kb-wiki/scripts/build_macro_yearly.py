#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""宏观数据按年整理：2005-2026 年末序列（单一数据源 -> JSON + 说明页 + 可视化）。

把 P0/P1 的"旧快照->2026 最新"两点对照，补成近二十年逐年面板：
  - 五条核心年末序列：社融存量 / 住户存款 / 住户贷款 / M2 / GDP（2005-2025 官方口径 + 2026 最新）
  - 货币乘数年末序列（复用 money-multiplier/series.json，2005 起对齐）
  - 衍生比率：居民净存款、社融存量/GDP、M2/GDP、住户贷存比
  - 2026 行为最新可得值（时点非年末，单列标注）

🚨 早期口径：2005/2006 住户存款用人民币储蓄存款（央行未单独披露本外币住户口径）、住户贷款为倒推估算（央行 2007 起单独披露）；社融存量 2005/2006 用央行年末原值 22.43/26.45（另有"增量累加"重估值 24.13/28.40，不可混用）。

用法：python3 scripts/build_macro_yearly.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT.parent
OUT_DIR = ROOT / "wiki" / "06-invest" / "04-meta" / "macro-yearly"
HTML_PATH = WS / "macro-yearly-2005-2026.html"
MM_JSON = ROOT / "wiki" / "06-invest" / "04-meta" / "money-multiplier" / "series.json"
ECHARTS_JS = (ROOT / "scripts" / "vendor" / "echarts.min.js").read_text(encoding="utf-8")
COLLECTED = "2026-12-04"

# ---------- 单一数据源（年末值，万亿元；GDP 为亿元） ----------
# 来源：央行金融统计数据 / 统计公报 / 统计年鉴（见 sources）；2026 为最新可得非年末值
YEARS = list(range(2005, 2027))
SHELF = {  # 社融存量(万亿) - 央行年末原值
    2005: 22.43, 2006: 26.45, 2007: 32.13, 2008: 37.98, 2009: 51.18,
    2010: 64.99, 2011: 76.75, 2012: 91.42, 2013: 107.46, 2014: 122.86,
    2015: 138.14, 2016: 155.99, 2017: 174.64, 2018: 200.75, 2019: 251.31,
    2020: 284.83, 2021: 314.13, 2022: 344.21, 2023: 378.09, 2024: 408.34, 2025: 442.12,
    2026: 469.16,
}
HH_DEP = {  # 住户存款余额(万亿) - 2005/06 人民币储蓄存款，2007起本外币住户口径
    2005: 14.11, 2006: 16.16, 2007: 17.95, 2008: 22.56, 2009: 26.86,
    2010: 31.23, 2011: 35.19, 2012: 41.02, 2013: 46.54, 2014: 50.69,
    2015: 54.64, 2016: 59.78, 2017: 65.20, 2018: 72.44, 2019: 82.14,
    2020: 93.44, 2021: 103.31, 2022: 121.21, 2023: 137.88, 2024: 151.25, 2025: 165.89,
    2026: 175.30,
}
HH_LOAN = {  # 住户贷款余额(万亿) - 2005/06 倒推估算，2007起本外币住户口径
    2005: 3.00, 2006: 3.60, 2007: 5.07, 2008: 5.71, 2009: 8.18,
    2010: 11.26, 2011: 13.61, 2012: 16.14, 2013: 19.86, 2014: 23.15,
    2015: 26.87, 2016: 31.16, 2017: 37.47, 2018: 47.88, 2019: 55.33,
    2020: 63.19, 2021: 71.11, 2022: 74.94, 2023: 80.10, 2024: 82.83, 2025: 83.28,
    2026: 79.80,
}
M2 = {  # M2 余额(万亿)
    2005: 29.88, 2006: 34.56, 2007: 40.34, 2008: 47.52, 2009: 61.02,
    2010: 72.59, 2011: 85.16, 2012: 97.42, 2013: 110.65, 2014: 122.84,
    2015: 139.23, 2016: 155.01, 2017: 169.02, 2018: 182.67, 2019: 198.65,
    2020: 218.68, 2021: 238.29, 2022: 266.43, 2023: 292.27, 2024: 313.53, 2025: 340.29,
    2026: 359.06,
}
GDP = {  # GDP 现价(亿元)；2005-2014 为国家统计局 2021 修订版，2015+ 沿用原面板
    2005: 189907.5, 2006: 222578.4, 2007: 274179.7, 2008: 324317.8, 2009: 354521.6,
    2010: 419253.3, 2011: 495707.6, 2012: 547510.6, 2013: 603660.4, 2014: 655782.9,
    2015: 688858, 2016: 746395, 2017: 832036, 2018: 919281, 2019: 986515,
    2020: 1013567, 2021: 1149237, 2022: 1204724, 2023: 1260582, 2024: 1349084, 2025: 1401879,
    2026: 1071071,  # 2026 为前三季度累计(亿元)，非全年
}

# 货币乘数（复用已有序列的年末值）
mm = json.loads(MM_JSON.read_text(encoding="utf-8"))
MM = {int(r["date"]): r["value"] for r in mm["year_end"] if r["date"].isdigit()}

# 数据状态：2005/2006=年末(部分估算)；2007-2025=年末实测；2026=最新可得(标注非年末)
def status(y):
    if y <= 2006:
        return "年末(部分估)"
    if y <= 2025:
        return "年末"
    return "最新(非年末)"

rows = []
for y in YEARS:
    gdp_wan = GDP[y] / 10000  # 亿元 -> 万亿
    # 🚨 2026 分母为前三季累计 GDP（非全年），存量/流量比会虚高近 3 倍，置空避免误读
    ratio_ok = y <= 2025
    rows.append({
        "year": y,
        "status": status(y),
        "shefeng": SHELF[y],
        "hh_dep": HH_DEP[y],
        "hh_loan": HH_LOAN[y],
        "net_dep": round(HH_DEP[y] - HH_LOAN[y], 2),
        "m2": M2[y],
        "gdp_wan": round(gdp_wan, 2),
        "mm": MM.get(y),
        "sf_gdp": round(SHELF[y] / gdp_wan * 100, 1) if ratio_ok else None,
        "m2_gdp": round(M2[y] / gdp_wan * 100, 1) if ratio_ok else None,
        "loan_dep": round(HH_LOAN[y] / HH_DEP[y] * 100, 1),
    })

SOURCES = [
    ("社会融资规模存量(2005-2025)", "中国人民银行 / 和讯宏观数据库", "年末存量；2005/06 用央行年末原值(22.43/26.45，非增量累加重估值 24.13/28.40)；2018 起多次扩围，跨年比用可比口径同比"),
    ("住户存款(2005-2025)", "央行信贷收支表 / 国家统计年鉴", "2005/06 为人民币储蓄存款口径(14.11/16.16 万亿)，2007 起本外币住户口径；2025 末 165.89 万亿"),
    ("住户贷款(2007-2025)", "央行货币政策执行报告 / 统计年鉴", "央行 2007 起单独披露本外币住户贷款；2005/06 为倒推约数(3.0/3.6，仅供趋势)；2025 末 83.28 万亿"),
    ("M2(2005-2025)", "中国人民银行 / 聚源", "年末余额 M2；29.88(2005)→340.29(2025) 万亿"),
    ("GDP 现价(2005-2025)", "国家统计局(2021 修订版) / 统计公报", "现价未平减；2005 初值 18.99 万亿已按四经普修订；2023 前经五经普修订"),
    ("2026 各项", "MCP data_macro / data_market_overview / domain_search", "非年末最新值；GDP 为前三季累计 107.11 万亿，不可与全年直接比"),
    ("货币乘数", "money-multiplier/series.json（央行口径 M2÷储备货币）", "2005-2016 为 wind 原图年末值，2017+ 央行口径；2026 截至 10 月"),
]

data = {
    "meta": {
        "title": "宏观数据按年整理 2005-2026（近二十年）",
        "collected_at": COLLECTED,
        "unit": "万亿元（GDP 原始亿元，派生时转万亿）",
        "caveat": "2005/2006 住户存款为人民币储蓄存款口径、住户贷款为倒推估算（央行 2007 起单独披露）；社融存量 2005/06 用央行年末原值。2007-2025 为年末实测值；2026 为最新可得值（社融/M2/存贷款为 10 月或 9 月，GDP 为前三季累计），非完整年末，不可与历年全年直接对比。住户净存款=住户存款-住户贷款（本库派生口径）。",
    },
    "sources": [{"name": n, "source": s, "note": t} for n, s, t in SOURCES],
    "rows": rows,
}
OUT_DIR.mkdir(parents=True, exist_ok=True)
(OUT_DIR / "series.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def md_table(headers, rows_, fmts=None):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows_:
        cells = []
        for i, x in enumerate(r):
            if fmts and i < len(fmts) and fmts[i] and x is not None:
                cells.append(fmts[i].format(x))
            else:
                cells.append("—" if x is None else str(x))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


main_tbl = md_table(
    ["年份", "状态", "社融存量", "住户存款", "住户贷款", "净存款", "M2", "GDP(万亿)", "货币乘数", "社融/GDP%", "M2/GDP%", "贷存比%"],
    [(r["year"], r["status"], r["shefeng"], r["hh_dep"], r["hh_loan"], r["net_dep"], r["m2"], r["gdp_wan"], r["mm"], r["sf_gdp"], r["m2_gdp"], r["loan_dep"]) for r in rows],
)

readme = f"""---
title: "宏观数据按年整理（2005–2026）"
aliases: [宏观按年, macro-yearly, 宏观年度面板, 近二十年宏观面板]
tags: [kind:rule, invest:foundation]
created: 2026-12-04
updated: 2026-12-04
status: published
type: dataset
domain: general
member: family
confidence: high
---

# 宏观数据按年整理（2005–2026）

> [!NOTE] 把 [[wiki/06-invest/04-meta/p1-refresh/p1-refresh.md|P1 两点刷新]]补成**近二十年逐年面板**：社融存量 / 住户存款 / 住户贷款 / M2 / GDP 五条年末序列（2005–2025 官方口径）+ 2026 最新值，附货币乘数与派生比率；配套图表见工作区根目录 `macro-yearly-2005-2026.html`。

## 一、口径与红线

- **2005/2006 部分口径不完备**：住户存款为人民币储蓄存款口径（14.11/16.16 万亿）、住户贷款为倒推约数（3.0/3.6 万亿，央行 2007 起才单独披露本外币住户贷款）、社融存量用央行年末原值（22.43/26.45 万亿，非"增量累加"重估值 24.13/28.40）；这六年段以趋势参考为主，进表但🚨 **不宜精确测算**。
- **2007–2025 为年末实测**；**2026 为最新可得值**（社融/M2/存贷款多为 10 月，GDP 为前三季累计 107.11 万亿），非完整年末，🚨 **不可与历年全年直接比**。
- **住户净存款 = 住户存款 − 住户贷款**（本库派生口径）；2005 末 11.11 万亿 → 2015 末 27.77 万亿 → 2025 末 82.61 万亿 → 2026-09 约 95.5 万亿。
- **社融存量 2018 起多次扩围**（纳入 ABS/贷款核销/专项债等），跨年比应用可比口径同比，绝对值序列仅看趋势。
- **GDP 为现价（未平减）**，社融/GDP、M2/GDP 是**存量/流量比**（宏观杠杆率常用近似），不是当年新增占比；2005 GDP 已按四经普修订（初值 18.2 万亿→18.99 万亿）。
- R1 不荐股 / R4 不追噪音：本页只登记宏观客观数据，不构成买卖判断。

## 二、年度面板（{len(rows)} 年）

{main_tbl}

> 机器可读见 [[wiki/06-invest/04-meta/macro-yearly/series.json|series.json]]；单位除注明外均为万亿元。

## 三、二十年结构变化（2005→2025）

| 指标 | 2005 | 2025 | 变化 |
|---|---|---|---|
| 社融存量 | 22.43 万亿 | 442.12 万亿 | ×19.7；社融/GDP 118%→315.4%（+197pct） |
| 住户存款 | 14.11 万亿 | 165.89 万亿 | ×11.8；2022 单年 +17.84 万亿峰值 |
| 住户贷款 | 3.00 万亿（估） | 83.28 万亿 | ×27.8；2007 实测 5.07 起算 ×16.4，2023–25 三年仅增约 8.3 万亿 |
| 住户净存款 | 11.11 万亿 | 82.61 万亿 | ×7.4；居民由加杠杆转超额储蓄 |
| M2 | 29.88 万亿 | 340.29 万亿 | ×11.4；M2/GDP 157%→243% |
| 货币乘数 | 4.67 | 8.52 | +82%；期间 2008 低点 3.68，2026-10 达 8.88（详见 [[wiki/06-invest/04-meta/money-multiplier/money-multiplier.md|货币乘数序列]]） |

## 四、来源登记

{md_table(['数据项', '来源', '口径备注'], [(s['name'], s['source'], s['note']) for s in data['sources']])}

## 关联

- [[wiki/06-invest/03-foundation/macro-liquidity-frameworks|P0 六条框架]] · [[wiki/06-invest/04-meta/p1-refresh/p1-refresh.md|P1 数据刷新（两点→逐年）]] · [[wiki/06-invest/04-meta/money-multiplier/money-multiplier.md|货币乘数序列]] · [[wiki/06-invest/04-meta/cross-asset-yearly/cross-asset-yearly.md|跨资产按年面板（国债/黄金/美债/国际资产）]]
"""
(OUT_DIR / "macro-yearly.md").write_text(readme, encoding="utf-8")

# ---------- HTML ----------
years = [r["year"] for r in rows]
series = {
    "社融存量": [r["shefeng"] for r in rows],
    "住户存款": [r["hh_dep"] for r in rows],
    "住户贷款": [r["hh_loan"] for r in rows],
    "M2": [r["m2"] for r in rows],
    "GDP(万亿)": [r["gdp_wan"] for r in rows],
}
ser_name = json.dumps(list(series.keys()), ensure_ascii=False)
ser_data = json.dumps([{"name": k, "type": "line", "data": v, "smooth": True, "symbolSize": 6} for k, v in series.items()], ensure_ascii=False)
yr_json = json.dumps([str(y) + ("*" if y == 2026 else "†" if y <= 2006 else "") for y in years], ensure_ascii=False)
net_json = json.dumps([r["net_dep"] for r in rows])
mm_json = json.dumps([r["mm"] for r in rows])
ratio_sf = json.dumps([r["sf_gdp"] for r in rows])
ratio_m2 = json.dumps([r["m2_gdp"] for r in rows])
ratio_ld = json.dumps([r["loan_dep"] for r in rows])

tbl_rows = "\n".join(
    "<tr>" + "".join(f"<td>{r[k]}</td>" for k in ["year", "status", "shefeng", "hh_dep", "hh_loan", "net_dep", "m2", "gdp_wan", "mm", "sf_gdp", "m2_gdp", "loan_dep"]) + "</tr>"
    for r in rows
)

html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>宏观数据按年整理 2005–2026（近二十年）</title>
<script>{ECHARTS_JS}</script>
<script>if(!window.echarts)window.echarts={{init:function(){{return {{setOption:function(){{}},resize:function(){{}}}};}}}};</script>
<style>
:root{{--bg:#f7f8fa;--card:#fff;--ink:#1a1d24;--sub:#5b6472;--line:#e5e9f0;--red:#b02a2a;--blue:#2f6fb0;--band:#fdf3f3}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65}}
.wrap{{max-width:1180px;margin:0 auto;padding:32px 20px 64px}}
h1{{font-size:28px;margin:0 0 6px}}
h2{{font-size:19px;margin:34px 0 14px;padding-left:10px;border-left:4px solid var(--red)}}
.sub{{color:var(--sub);font-size:13px;margin-bottom:24px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:18px;box-shadow:0 1px 3px rgba(0,0,0,.03)}}
.tldr{{background:linear-gradient(135deg,#fff,#fdf6f6);border-left:4px solid var(--red)}}
.tldr p{{margin:8px 0;font-size:14px}}
.tag{{display:inline-block;background:#eef2f7;color:var(--sub);border-radius:4px;padding:2px 8px;font-size:12px;margin-right:6px}}
.chart{{width:100%;height:400px}}
.chart-sm{{width:100%;height:320px}}
table{{width:100%;border-collapse:collapse;font-size:12.5px;margin-top:10px}}
th,td{{padding:7px 9px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}}
th{{background:#f3f5f8;color:var(--sub);font-weight:600;position:sticky;top:0}}
th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){{text-align:left}}
.tscroll{{max-height:520px;overflow:auto}}
.note{{background:var(--band);border:1px solid #f0d9d9;border-radius:8px;padding:12px 16px;font-size:13px;color:#7a3030}}
ul{{margin:8px 0;padding-left:20px;font-size:14px}}
li{{margin:5px 0}}
@media(max-width:720px){{.chart{{height:320px}}}}
</style>
</head>
<body>
<div class="wrap">
<h1>宏观数据按年整理 2005–2026（近二十年）</h1>
<div class="sub">年末序列（万亿元，GDP 现价）　·　采集 {COLLECTED}　·　<span class="tag">客观统计</span><span class="tag">非投资建议</span></div>

<div class="card tldr">
<b>结论先行</b>
<p>① <b>二十年总资产扩张远快于名义增长</b>：社融存量 22.43→442.12 万亿（2005→2025，<b>×19.7</b>），社融/GDP 从 118% 升至 <b>315.4%</b>（+197pct）；M2 29.88→340.29 万亿（×11.4），M2/GDP 157%→243%。</p>
<p>② <b>居民资产负债表转折</b>是近十年最大结构变化：住户净存款 11.11（2005）→27.77（2015）→82.61 万亿（2025），住户贷款 2022 后明显减速（2023–25 三年仅增约 8.3 万亿，2025 仅 +0.44 万亿）。</p>
<p>③ <b>货币乘数先降后升</b>：4.67（2005）→3.68（2008 低点）→8.52（2025）→8.88（2026-10）；但乘数创新高 ≠ 宽信用见效，详见 [[货币乘数序列]]。</p>
</div>

<h2>一、五条核心序列（2005–2026）</h2>
<div class="card">
<div id="c1" class="chart"></div>
<div class="sub" style="font-size:12px">† 2005/06 为早期口径（住户存款用人民币储蓄、住户贷款为倒推估算、社融用年末原值），仅看趋势；* 2026 为最新可得值（非年末）：社融/M2/存款为 10 月、住户贷款为 9 月推算、GDP 为前三季累计，不可与历年全年直接比。</div>
</div>

<h2>二、居民净存款与住户贷存比</h2>
<div class="card"><div id="c2" class="chart-sm"></div></div>

<h2>三、货币乘数与宏观杠杆率</h2>
<div class="card"><div id="c3" class="chart-sm"></div></div>

<h2>四、年度面板全表</h2>
<div class="card"><div class="tscroll"><table><thead><tr><th>年份</th><th>状态</th><th>社融存量</th><th>住户存款</th><th>住户贷款</th><th>净存款</th><th>M2</th><th>GDP(万亿)</th><th>货币乘数</th><th>社融/GDP%</th><th>M2/GDP%</th><th>贷存比%</th></tr></thead><tbody>
{tbl_rows}
</tbody></table></div></div>

<h2>五、口径红线</h2>
<div class="card">
<div class="note">🚨 <b>2026 非年末</b>：GDP 为前三季累计 107.11 万亿（非全年 140 万亿量级），若误当年末会使社融/GDP 虚高到 438%（假象）、M2/GDP 虚高到 335%，故 <b>2026 行的这两列已置空</b>，图中 2026 点也随之断开。其余存量为 10 月/9 月时点，与历年末可比但非严格年末。</div>
<div class="note">🚨 <b>2005/2006 早期口径</b>：住户存款为人民币储蓄存款（14.11/16.16 万亿，2007 起改本外币住户口径）、住户贷款为倒推约数（3.0/3.6 万亿，央行 2007 起才单独披露）、社融存量用央行年末原值（22.43/26.45 万亿，非"增量累加"重估值 24.13/28.40）。表中标 †，仅看趋势、不宜精确测算。</div>
<ul>
<li><b>住户净存款为派生口径</b>：存款 − 贷款；央行未直接发布"净存款"指标。</li>
<li><b>社融存量口径扩围</b>：2018 起纳入 ABS/贷款核销/专项债等，跨年比用可比口径同比；绝对值序列仅看趋势。</li>
<li><b>存量/流量比</b>：社融/GDP、M2/GDP 是宏观杠杆率近似，不是当年新增占比；GDP 为现价未平减。</li>
<li><b>住户贷款 2025 口径</b>：本外币住户贷款余额 83.28 万亿(+0.5%)；与人民币口径略有差异。</li>
</ul>
</div>

<div class="sub" style="margin-top:28px">配套数据：<code>wiki/06-invest/04-meta/macro-yearly/series.json</code>　·　生成脚本：<code>scripts/build_macro_yearly.py</code></div>
</div>

<script>
try{{
  var yr={yr_json};
  var base={{
    tooltip:{{trigger:'axis'}},
    legend:{{data:{ser_name},top:0,type:'scroll'}},
    grid:{{left:56,right:24,top:44,bottom:40}},
    xAxis:{{type:'category',data:yr}},
    yAxis:{{type:'value',name:'万亿元'}}
  }};
  var c1=echarts.init(document.getElementById('c1'));
  var s1={ser_data};
  c1.setOption(Object.assign({{}},base,{{series:s1}}));

  var net={net_json};
  var c2=echarts.init(document.getElementById('c2'));
  c2.setOption({{
    tooltip:{{trigger:'axis'}},
    legend:{{data:['居民净存款(万亿)','住户贷存比(%)'],top:0}},
    grid:{{left:56,right:56,top:40,bottom:36}},
    xAxis:{{type:'category',data:yr}},
    yAxis:[{{type:'value',name:'万亿'}},{{type:'value',name:'%',min:40,max:75}}],
    series:[
      {{name:'居民净存款(万亿)',type:'bar',data:net,itemStyle:{{color:'#b02a2a'}}}},
      {{name:'住户贷存比(%)',type:'line',yAxisIndex:1,data:{ratio_ld},itemStyle:{{color:'#2f6fb0'}},smooth:true}}
    ]
  }});

  var c3=echarts.init(document.getElementById('c3'));
  c3.setOption({{
    tooltip:{{trigger:'axis'}},
    legend:{{data:['货币乘数','社融/GDP%','M2/GDP%'],top:0}},
    grid:{{left:50,right:56,top:40,bottom:36}},
    xAxis:{{type:'category',data:yr}},
    yAxis:[{{type:'value',name:'倍',min:3,max:10}},{{type:'value',name:'%',min:150,max:350}}],
    series:[
      {{name:'货币乘数',type:'line',data:{mm_json},yAxisIndex:0,itemStyle:{{color:'#b02a2a'}},smooth:true,symbolSize:6}},
      {{name:'社融/GDP%',type:'line',data:{ratio_sf},yAxisIndex:1,itemStyle:{{color:'#2f6fb0'}},smooth:true}},
      {{name:'M2/GDP%',type:'line',data:{ratio_m2},yAxisIndex:1,itemStyle:{{color:'#8a8f98'}},smooth:true,lineStyle:{{type:'dashed'}}}}
    ]
  }});
  window.addEventListener('resize',function(){{c1.resize();c2.resize();c3.resize();}});
}}catch(e){{console.warn('ECharts 不可用，正文与表格仍可查阅：',e);}}
</script>
</body>
</html>
"""
HTML_PATH.write_text(html, encoding="utf-8")

print(f"[OK] JSON: {OUT_DIR / 'series.json'}")
print(f"[OK] MD:   {OUT_DIR / 'macro-yearly.md'}")
print(f"[OK] HTML: {HTML_PATH}")
_by_year = {r["year"]: r for r in rows}
print(f"[STAT] years={len(rows)} ({years[0]}-{years[-1]}) | 2005 net={_by_year[2005]['net_dep']} | 2025 net={_by_year[2025]['net_dep']} | 2026 net={_by_year[2026]['net_dep']} | 2026 sf_gdp={_by_year[2026]['sf_gdp']}")
