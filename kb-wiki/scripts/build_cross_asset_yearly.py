#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨资产宏观按年整理：2005-2026 年末序列（单一数据源 -> JSON + 说明页 + 可视化）。

四条资产线（与 macro-yearly 国内货币/信贷面板物理隔离）：
  - 国债收益率：中国10Y / 美国10Y（%）
  - 黄金：中国黄金储备(万盎司) + 国际金价(美元/盎司)
  - 持有外国国债：中国持有美国国债(亿美元，TIC 市值口径)
  - 国际资产：外汇储备(亿美元) + 对外直接投资存量(亿美元)

🚨 口径红线：
  - 2026 为最新可得非年末值（国债12-03/金价12-04/美债9月末/黄金储备8月/外储6月末，ODI 未发布）
  - 中国10Y 2005/06 为约值（±0.05~0.5pct，当年口径未统一），标 †
  - 美债 TIC 为市值口径（含估值效应），2008/2010 上修是统计方法调整非真实增持；香港/台湾单列
  - 黄金国际金价早年定盘时点差异致 ±几美元~十几美元差异；2025 +67% 为 1979 来最强单年
  - ODI 2017 台阶式跳升(金融类并入)，2025 仅"3.4万亿"约值

用法：python3 scripts/build_cross_asset_yearly.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT.parent
OUT_DIR = ROOT / "wiki" / "06-invest" / "04-meta" / "cross-asset-yearly"
HTML_PATH = WS / "cross-asset-yearly-2005-2026.html"
ECHARTS_JS = (ROOT / "scripts" / "vendor" / "echarts.min.js").read_text(encoding="utf-8")
COLLECTED = "2026-12-04"

YEARS = list(range(2005, 2027))

# 中国10年期国债收益率(%)年末；2005/06 约值，2026 为 12-03 收盘非年末
CN10Y = {
    2005: 3.05, 2006: 3.05, 2007: 4.43, 2008: 2.75, 2009: 3.64,
    2010: 3.88, 2011: 3.47, 2012: 3.58, 2013: 4.55, 2014: 3.62,
    2015: 2.82, 2016: 3.01, 2017: 3.88, 2018: 3.23, 2019: 3.14,
    2020: 3.14, 2021: 2.78, 2022: 2.84, 2023: 2.56, 2024: 1.68,
    2025: 1.85, 2026: 1.545,
}
# 美国10年期国债收益率(%)年末(FRED DGS10)；2026 为 12-03 收盘
US10Y = {
    2005: 4.39, 2006: 4.71, 2007: 4.02, 2008: 2.05, 2009: 3.85,
    2010: 3.30, 2011: 1.89, 2012: 1.78, 2013: 3.04, 2014: 2.17,
    2015: 2.27, 2016: 2.45, 2017: 2.40, 2018: 2.69, 2019: 1.92,
    2020: 0.93, 2021: 1.52, 2022: 3.88, 2023: 3.88, 2024: 4.58,
    2025: 4.18, 2026: 5.08,
}
# 中国黄金储备(万盎司)年末；2026 为 8 月 7673 万盎司(非年末)
GOLD_RES = {
    2005: 1929, 2006: 1929, 2007: 1929, 2008: 1929, 2009: 3389,
    2010: 3389, 2011: 3389, 2012: 3389, 2013: 3389, 2014: 3389,
    2015: 5666, 2016: 5924, 2017: 5924, 2018: 5956, 2019: 6264,
    2020: 6264, 2021: 6264, 2022: 6464, 2023: 7187, 2024: 7329,
    2025: 7415, 2026: 7673,
}
# 国际金价 LBMA 年末(美元/盎司)；2026 为 12-04 现价 3727.4
GOLD_PX = {
    2005: 513.0, 2006: 632.0, 2007: 833.8, 2008: 869.8, 2009: 1087.5,
    2010: 1405.5, 2011: 1531.0, 2012: 1657.5, 2013: 1204.5, 2014: 1206.0,
    2015: 1068.3, 2016: 1145.9, 2017: 1291.0, 2018: 1279.0, 2019: 1514.8,
    2020: 1887.6, 2021: 1805.9, 2022: 1813.8, 2023: 2078.4, 2024: 2609.1,
    2025: 4367.8, 2026: 3727.4,
}
# 中国持有美国国债(亿美元)年末，TIC 市值口径；2026 为 9 月末 5639
UST_CN = {
    2005: 3109, 2006: 3969, 2007: 4776, 2008: 7274, 2009: 7554,
    2010: 11601, 2011: 11519, 2012: 12200, 2013: 12700, 2014: 12400,
    2015: 12400, 2016: 10600, 2017: 11840, 2018: 11240, 2019: 10690,
    2020: 10723, 2021: 10687, 2022: 8671, 2023: 8163, 2024: 7590,
    2025: 6835, 2026: 5639,
}
# 中国外汇储备(亿美元)年末；2026 为 6 月末 34163
FX_RES = {
    2005: 8188.72, 2006: 10663.44, 2007: 15282.49, 2008: 19460.30, 2009: 23991.52,
    2010: 28473.38, 2011: 31811.48, 2012: 33115.89, 2013: 38213.15, 2014: 38430.18,
    2015: 33303.62, 2016: 30105.17, 2017: 31399, 2018: 30727, 2019: 31079,
    2020: 32165, 2021: 32502, 2022: 31277, 2023: 32380, 2024: 32024,
    2025: 33579, 2026: 34163,
}
# 对外直接投资存量(亿美元)年末，商务部口径；2025 为"3.4万亿"约值，2026 未发布
ODI = {
    2005: 572.1, 2006: 906.3, 2007: 1179.1, 2008: 1839.7, 2009: 2457.6,
    2010: 3172.1, 2011: 4247.8, 2012: 5319.4, 2013: 6604.8, 2014: 8826.4,
    2015: 10978.6, 2016: 13573.9, 2017: 18090.4, 2018: 19822.7, 2019: 21988.8,
    2020: 25806.6, 2021: 27851.5, 2022: 27548.1, 2023: 29554.0, 2024: 31399.3,
    2025: 34000, 2026: None,
}


def status(y):
    if y <= 2006:
        return "年末(部分估)"
    if y <= 2025:
        return "年末"
    return "最新(非年末)"


rows = []
for y in YEARS:
    rows.append({
        "year": y,
        "status": status(y),
        "cn10y": CN10Y[y],
        "us10y": US10Y[y],
        "spread": round(CN10Y[y] - US10Y[y], 2),
        "gold_res": GOLD_RES[y],
        "gold_px": GOLD_PX[y],
        "ust_cn": UST_CN[y],
        "fx_res": round(FX_RES[y], 2),
        "odi": ODI[y],
        "ust_fx": round(UST_CN[y] / FX_RES[y] * 100, 1),  # 美债占外储%
        "odi_fx": round(ODI[y] / FX_RES[y], 2) if ODI[y] else None,  # ODI/外储倍
    })

SOURCES = [
    ("中国10Y国债收益率", "央行《金融市场运行情况》/中债登/FRED交叉", "年末最后交易日收盘；2005/06 约值(口径未统一,±0.05~0.5pct)；2026 为12-03收盘1.545"),
    ("美国10Y国债收益率", "FRED DGS10 / 美国财政部 / MCP data_macro", "年末收盘；2026 为12-03收盘5.08；bizstats 年度均值口径不同不混用"),
    ("中国黄金储备", "中国人民银行官方储备资产 / 国家统计局", "年末万盎司(1吨=32150.7盎司)；四轮集中增持(2009/2015-16/2018-19/2022-25)；2026 为8月7673万盎司"),
    ("国际金价", "LBMA 下午定盘价 / 市场记录", "年末美元/盎司；早年定盘时点差异±几~十几美元；2025 全年+67.4%(1979来最强)；2026 为12-04现价"),
    ("中国持有美债", "美国财政部 TIC Table 5 / FRED FORTREASPOS41408", "市值口径(含估值效应)，香港/台湾单列；2008/2010 上修是统计方法调整；2026 为9月末5639亿"),
    ("外汇储备", "国家外汇管理局 / 国家统计局", "年末余额亿美元；2014-06 峰值39932亿；2026 为6月末34163亿"),
    ("对外直接投资存量", "商务部《中国对外直接投资统计公报》", "累计净额(金融+非金融)；2017 金融类并入台阶式跳升；2025 仅'3.4万亿'约值；2026 未发布"),
]

data = {
    "meta": {
        "title": "跨资产宏观按年整理 2005-2026（国债/黄金/美债/国际资产）",
        "collected_at": COLLECTED,
        "unit": "国债收益率% / 黄金储备万盎司 / 金价美元每盎司 / 余额亿美元",
        "caveat": "与 macro-yearly（国内货币信贷面板）物理隔离，本页只登记跨资产客观数据，不荐股不生成买卖信号。2026 为最新可得非年末值（国债12-03/金价12-04/美债9月末/黄金储备8月/外储6月末，ODI 未发布），不可与历年全年直接比。中国10Y 2005/06 为约值标†。美债 TIC 为市值口径含估值效应，与上修年份的统计调整不可当真实增减。金价早年存在定盘时点小差异。ODI 2017 口径跳升、2025 为约值。",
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
    ["年份", "状态", "中10Y%", "美10Y%", "利差pct", "黄金储备万oz", "金价$/oz", "持美债亿$", "外储亿$", "ODI亿$", "美债/外储%"],
    [(r["year"], r["status"], r["cn10y"], r["us10y"], r["spread"], r["gold_res"], r["gold_px"], r["ust_cn"], r["fx_res"], r["odi"], r["ust_fx"]) for r in rows],
)

readme = f"""---
title: "跨资产宏观按年整理（2005–2026）"
aliases: [跨资产按年, cross-asset-yearly, 国债黄金美债按年]
tags: [kind:rule, invest:foundation]
created: 2026-12-04
updated: 2026-12-04
status: published
type: dataset
domain: general
member: family
confidence: high
---

# 跨资产宏观按年整理（2005–2026）

> [!NOTE] 把 [[wiki/06-invest/04-meta/macro-yearly/macro-yearly.md|国内货币信贷年度面板]]之外的四条跨资产线——国债收益率 / 黄金 / 持有外国国债 / 国际资产——补成**近二十年逐年面板**（2005–2025 官方口径 + 2026 最新值）；配套图表见工作区根目录 `cross-asset-yearly-2005-2026.html`。

## 一、口径与红线

- **与国内面板物理隔离**：本页只登记跨资产客观数据（国债/黄金/美债/外储/ODI），R1 不荐股 / R4 不追噪音，不进双闸门 / PL-DAILY-001，不生成买卖信号。
- **2026 为最新可得非年末值**：国债 12-03、金价 12-04 现价、黄金储备 8 月、持美债 9 月末、外储 6 月末，ODI 未发布。🚨 **不可与历年全年直接比**。
- **中国 10Y 2005/06 为约值**（当年银行间中债曲线与交易所口径未统一，±0.05~0.5pct），标 † 仅看趋势。
- **中美利差 = 中国 10Y − 美国 10Y**（百分点）；2020 末 +2.21pct 峰值 → 2022 首次反转 → 2026-12 约 −3.54pct。🚨 年末单日口径，勿与年度均值口径混用。
- **黄金储备单位万盎司**（1 吨 = 32150.7 盎司）；四轮集中增持（2009 / 2015-16 / 2018-19 / 2022-25），非匀速累积。
- **美债 TIC 为市值口径**（含价格变动估值效应）：增减不完全等于主动买卖；2008/2010 上修是统计方法调整非真实增持；香港/台湾单列，通过比利时/卢森堡托管部分未计入→账面可能低估真实敞口。
- **金价早年定盘时点差异**致 ±几~十几美元差异；2025 全年 +67.4%（1979 来最强单年）。
- **ODI 2017 台阶式跳升**（金融类并入）；2025 仅"3.4 万亿"约值（精确值待公报附表）；2026 未发布。

## 二、年度面板（{len(rows)} 年）

{main_tbl}

> 机器可读见 [[wiki/06-invest/04-meta/cross-asset-yearly/series.json|series.json]]；美债/外储 = 持有美债 ÷ 外汇储备。

## 三、二十年结构变化（2005→2025）

| 资产线 | 2005 | 2025 | 变化 |
|---|---|---|---|
| 中国 10Y | 3.05%（†） | 1.85% | −120bp；2021-01→2025-01 单边下行 160bp，2026-12 约 1.545% |
| 美国 10Y | 4.39% | 4.18% | 高位震荡；2020 低点 0.93%，2026-12 约 5.08% |
| 中美利差 | −1.34pct | −2.33pct | 2020 +2.21 峰值 → 2022 反转 → 2026-12 约 −3.54pct |
| 黄金储备 | 1929 万oz（600t） | 7415 万oz（2306t） | ×3.8；2026-08 达 7673 万oz，占外储约 8.5~9% |
| 国际金价 | 513 $/oz | 4367.8 $/oz | ×8.5；2025 单年 +67.4%，2026 高位回落至约 3727 |
| 持有美债 | 3109 亿$ | 6835 亿$ | 2013-11 峰值 13167 亿 → 2026-09 5639 亿（不足峰值 43%），排名第一→第三 |
| 外汇储备 | 8188 亿$ | 33579 亿$ | ×4.1；2014-06 峰值 39932 亿，2015-16 两月蒸发约 8300 亿 |
| ODI 存量 | 572 亿$ | 约 34000 亿$ | ×59；ODI/外储 0.07→约 1.01 倍，从"储备积累型"转"对外投资运用型" |

## 四、来源登记

{md_table(['数据项', '来源', '口径备注'], [(s['name'], s['source'], s['note']) for s in data['sources']])}

## 关联

- [[wiki/06-invest/04-meta/macro-yearly/macro-yearly.md|国内宏观按年面板（社融/存贷款/M2/GDP）]] · [[wiki/06-invest/03-foundation/macro-liquidity-frameworks|P0 六条框架]] · [[wiki/06-invest/04-meta/money-multiplier/money-multiplier.md|货币乘数序列]]
"""
(OUT_DIR / "cross-asset-yearly.md").write_text(readme, encoding="utf-8")

# ---------- HTML ----------
years = [r["year"] for r in rows]
yr_json = json.dumps([str(y) + ("*" if y == 2026 else "†" if y <= 2006 else "") for y in years], ensure_ascii=False)
cn_json = json.dumps([r["cn10y"] for r in rows])
us_json = json.dumps([r["us10y"] for r in rows])
sp_json = json.dumps([r["spread"] for r in rows])
gres_json = json.dumps([r["gold_res"] for r in rows])
gpx_json = json.dumps([r["gold_px"] for r in rows])
ust_json = json.dumps([r["ust_cn"] for r in rows])
fx_json = json.dumps([r["fx_res"] for r in rows])
odi_json = json.dumps([r["odi"] for r in rows])

tbl_rows = "\n".join(
    "<tr>" + "".join(f"<td>{r[k]}</td>" for k in ["year", "status", "cn10y", "us10y", "spread", "gold_res", "gold_px", "ust_cn", "fx_res", "odi", "ust_fx"]) + "</tr>"
    for r in rows
)

html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>跨资产宏观按年整理 2005–2026（国债/黄金/美债/国际资产）</title>
<script>{ECHARTS_JS}</script>
<script>if(!window.echarts)window.echarts={{init:function(){{return {{setOption:function(){{}},resize:function(){{}}}};}}}};</script>
<style>
:root{{--bg:#f7f8fa;--card:#fff;--ink:#1a1d24;--sub:#5b6472;--line:#e5e9f0;--red:#b02a2a;--blue:#2f6fb0;--gold:#b8860b;--band:#fdf3f3}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65}}
.wrap{{max-width:1180px;margin:0 auto;padding:32px 20px 64px}}
h1{{font-size:26px;margin:0 0 6px}}
h2{{font-size:19px;margin:34px 0 14px;padding-left:10px;border-left:4px solid var(--red)}}
.sub{{color:var(--sub);font-size:13px;margin-bottom:24px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:18px;box-shadow:0 1px 3px rgba(0,0,0,.03)}}
.tldr{{background:linear-gradient(135deg,#fff,#fdf6f6);border-left:4px solid var(--red)}}
.tldr p{{margin:8px 0;font-size:14px}}
.tag{{display:inline-block;background:#eef2f7;color:var(--sub);border-radius:4px;padding:2px 8px;font-size:12px;margin-right:6px}}
.chart{{width:100%;height:400px}}
.chart-sm{{width:100%;height:330px}}
table{{width:100%;border-collapse:collapse;font-size:12px;margin-top:10px}}
th,td{{padding:6px 8px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}}
th{{background:#f3f5f8;color:var(--sub);font-weight:600;position:sticky;top:0}}
th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){{text-align:left}}
.tscroll{{max-height:540px;overflow:auto}}
.note{{background:var(--band);border:1px solid #f0d9d9;border-radius:8px;padding:12px 16px;font-size:13px;color:#7a3030}}
ul{{margin:8px 0;padding-left:20px;font-size:14px}}
li{{margin:5px 0}}
@media(max-width:720px){{.chart{{height:320px}}}}
</style>
</head>
<body>
<div class="wrap">
<h1>跨资产宏观按年整理 2005–2026</h1>
<div class="sub">国债 · 黄金 · 持有外国国债 · 国际资产　·　年末序列（2026 为最新可得值）　·　采集 {COLLECTED}　·　<span class="tag">客观统计</span><span class="tag">非投资建议</span></div>

<div class="card tldr">
<b>结论先行</b>
<p>① <b>利差大反转</b>：中美 10Y 利差从 2020 末 +2.21pct 峰值 → 2022 首次倒挂 → 2026-12 约 <b>−3.54pct</b>（中 1.545% / 美 5.08%）。</p>
<p>② <b>弃债买金</b>：中国持美债 2013-11 峰值 13167 亿 → 2026-09 <b>5639 亿</b>（不足峰值 43%，排名第一→第三）；同期黄金储备 600t（2005）→ <b>7673 万oz≈2386t</b>（2026-08），金价 2025 单年 +67.4%。</p>
<p>③ <b>从储备积累转对外投资</b>：外储 8188（2005）→33579 亿$（2025，2014-06 峰值 39932）；ODI 存量 572→约 34000 亿$（×59），ODI/外储 0.07→约 1.01 倍。</p>
</div>

<h2>一、中美 10Y 国债收益率与利差</h2>
<div class="card"><div id="c1" class="chart"></div>
<div class="sub" style="font-size:12px">† 2005/06 中国 10Y 为约值（口径未统一）；* 2026 为 12-03 收盘非年末。利差 = 中 − 美（百分点）。</div></div>

<h2>二、黄金：储备量与国际金价</h2>
<div class="card"><div id="c2" class="chart-sm"></div>
<div class="sub" style="font-size:12px">储备为年末万盎司（左轴），金价为年末美元/盎司（右轴）；* 2026 储备为 8 月值、金价为 12-04 现价。四轮集中增持：2009/2015-16/2018-19/2022-25。</div></div>

<h2>三、持有美债与外汇储备</h2>
<div class="card"><div id="c3" class="chart-sm"></div>
<div class="sub" style="font-size:12px">TIC 市值口径（含估值效应）；* 2026 美债为 9 月末、外储为 6 月末。2013-11 峰值 13167 亿，2026-09 5639 亿。</div></div>

<h2>四、国际资产：外储与对外投资存量</h2>
<div class="card"><div id="c4" class="chart-sm"></div>
<div class="sub" style="font-size:12px">ODI 2017 金融类并入台阶式跳升；2025 为"3.4万亿"约值；2026 未发布（图中断开）。</div></div>

<h2>五、年度面板全表</h2>
<div class="card"><div class="tscroll"><table><thead><tr><th>年份</th><th>状态</th><th>中10Y%</th><th>美10Y%</th><th>利差pct</th><th>黄金储备万oz</th><th>金价$/oz</th><th>持美债亿$</th><th>外储亿$</th><th>ODI亿$</th><th>美债/外储%</th></tr></thead><tbody>
{tbl_rows}
</tbody></table></div></div>

<h2>六、口径红线</h2>
<div class="card">
<div class="note">🚨 <b>2026 非年末</b>：国债 12-03 / 金价 12-04 现价 / 黄金储备 8 月 / 持美债 9 月末 / 外储 6 月末，ODI 未发布（表中 —、图中断开），不可与历年全年直接比。</div>
<div class="note">🚨 <b>美债 TIC 市值口径</b>：增减含价格变动估值效应，不完全等于主动买卖；2008/2010 上修是托管统计方法调整非真实增持；香港/台湾单列，经比利时/卢森堡托管部分未计入→账面或低估真实敞口。</div>
<ul>
<li><b>中美利差为年末单日口径</b>，勿与 bizstats 年度均值口径混用，否则 2026 利差被系统性低估约 10bp。</li>
<li><b>黄金储备单位万盎司</b>：1 吨 = 32150.7 盎司；占外储比重约 8.5~9%（2024-12 官方口径 5.5%，后随金价与增持上升）。</li>
<li><b>国际金价早年定盘时点差异</b> ±几~十几美元；2025 +67.4% 为 1979 年来最强单年，2026 高位回落属"高位回落年"。</li>
<li><b>ODI 商务部口径</b>为累计净额（金融+非金融），与 IMF IPIS"直接投资资产"（2025 末 35787 亿）有统计差异；2025 仅"3.4万亿"约值。</li>
<li><b>物理隔离</b>：与 macro-yearly 国内货币信贷面板分开，不荐股不生成买卖信号（R1/R4）。</li>
</ul>
</div>

<div class="sub" style="margin-top:28px">配套数据：<code>wiki/06-invest/04-meta/cross-asset-yearly/series.json</code>　·　生成脚本：<code>scripts/build_cross_asset_yearly.py</code></div>
</div>

<script>
try{{
  var yr={yr_json};
  var c1=echarts.init(document.getElementById('c1'));
  c1.setOption({{
    tooltip:{{trigger:'axis'}},
    legend:{{data:['中国10Y(%)','美国10Y(%)','利差(pct)'],top:0}},
    grid:{{left:50,right:56,top:40,bottom:36}},
    xAxis:{{type:'category',data:yr}},
    yAxis:[{{type:'value',name:'%',min:0,max:6}},{{type:'value',name:'pct',min:-4,max:3}}],
    series:[
      {{name:'中国10Y(%)',type:'line',data:{cn_json},yAxisIndex:0,itemStyle:{{color:'#b02a2a'}},smooth:true,symbolSize:6}},
      {{name:'美国10Y(%)',type:'line',data:{us_json},yAxisIndex:0,itemStyle:{{color:'#2f6fb0'}},smooth:true,symbolSize:6}},
      {{name:'利差(pct)',type:'line',data:{sp_json},yAxisIndex:1,itemStyle:{{color:'#8a8f98'}},smooth:true,lineStyle:{{type:'dashed'}}}}
    ]
  }});

  var c2=echarts.init(document.getElementById('c2'));
  c2.setOption({{
    tooltip:{{trigger:'axis'}},
    legend:{{data:['黄金储备(万oz)','国际金价($/oz)'],top:0}},
    grid:{{left:60,right:66,top:40,bottom:36}},
    xAxis:{{type:'category',data:yr}},
    yAxis:[{{type:'value',name:'万oz'}},{{type:'value',name:'$/oz'}}],
    series:[
      {{name:'黄金储备(万oz)',type:'bar',data:{gres_json},itemStyle:{{color:'#b8860b'}}}},
      {{name:'国际金价($/oz)',type:'line',yAxisIndex:1,data:{gpx_json},itemStyle:{{color:'#b02a2a'}},smooth:true}}
    ]
  }});

  var c3=echarts.init(document.getElementById('c3'));
  c3.setOption({{
    tooltip:{{trigger:'axis'}},
    legend:{{data:['持美债(亿$)','外汇储备(亿$)'],top:0}},
    grid:{{left:60,right:24,top:40,bottom:36}},
    xAxis:{{type:'category',data:yr}},
    yAxis:{{type:'value',name:'亿美元'}},
    series:[
      {{name:'持美债(亿$)',type:'line',data:{ust_json},itemStyle:{{color:'#b02a2a'}},smooth:true,symbolSize:6}},
      {{name:'外汇储备(亿$)',type:'line',data:{fx_json},itemStyle:{{color:'#2f6fb0'}},smooth:true,symbolSize:6}}
    ]
  }});

  var c4=echarts.init(document.getElementById('c4'));
  c4.setOption({{
    tooltip:{{trigger:'axis'}},
    legend:{{data:['外汇储备(亿$)','ODI存量(亿$)'],top:0}},
    grid:{{left:60,right:24,top:40,bottom:36}},
    xAxis:{{type:'category',data:yr}},
    yAxis:{{type:'value',name:'亿美元'}},
    series:[
      {{name:'外汇储备(亿$)',type:'line',data:{fx_json},itemStyle:{{color:'#2f6fb0'}},smooth:true,symbolSize:6}},
      {{name:'ODI存量(亿$)',type:'line',data:{odi_json},itemStyle:{{color:'#b8860b'}},smooth:true,symbolSize:6,connectNulls:false}}
    ]
  }});
  window.addEventListener('resize',function(){{c1.resize();c2.resize();c3.resize();c4.resize();}});
}}catch(e){{console.warn('ECharts 不可用，正文与表格仍可查阅：',e);}}
</script>
</body>
</html>
"""
HTML_PATH.write_text(html, encoding="utf-8")

print(f"[OK] JSON: {OUT_DIR / 'series.json'}")
print(f"[OK] MD:   {OUT_DIR / 'cross-asset-yearly.md'}")
print(f"[OK] HTML: {HTML_PATH}")
_by = {r["year"]: r for r in rows}
print(f"[STAT] years={len(rows)} ({years[0]}-{years[-1]}) | CN10Y 2005={_by[2005]['cn10y']} 2025={_by[2025]['cn10y']} 2026={_by[2026]['cn10y']}")
print(f"[STAT] gold_res 2005={_by[2005]['gold_res']} 2025={_by[2025]['gold_res']} | ust_cn peak 2013={_by[2013]['ust_cn']} 2026={_by[2026]['ust_cn']}")
print(f"[STAT] odi 2025={_by[2025]['odi']} 2026={_by[2026]['odi']} | ust_fx 2026={_by[2026]['ust_fx']}")
