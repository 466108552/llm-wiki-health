#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P1 数据刷新：旧快照 -> 2026 最新值（单一数据源 -> JSON + 数据说明页 + HTML 对照页）。

P1 三类处置（承接 P0 规范页 §四）：
  - P1a 数据过期：框架留、数字重取到今年（社融/财政/居民存贷款/银行杠杆/券商保险杠杆/M1M2）
  - P1b 阈值待验证：证券化率/自由流通市值÷M2 只登记为参考带，不升级为 gate
  - P1c 弱信号：新股发行倍数/职业标准/MLF 只做背景旁证

用法：python3 scripts/build_p1_data_refresh.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT.parent
OUT_DIR = ROOT / "wiki" / "06-invest" / "04-meta" / "p1-refresh"
HTML_PATH = WS / "macro-p1-refresh-2026.html"
ECHARTS_JS = (ROOT / "scripts" / "vendor" / "echarts.min.js").read_text(encoding="utf-8")
COLLECTED = "2026-12-04"

# ---------- 单一数据源 ----------
# P1a 数据刷新：{指标, 旧快照, 旧时点, 最新值, 最新时点, 单位, 来源, 处置}
REFRESH = [
    ("社融存量", "约 130 万亿(2019 初)", "2019", "469.16", "2026-10", "万亿元", "央行社融统计/Wind", "同比 +7.2%；增量累计 28.61 万亿(-7.42%)"),
    ("住户存款余额", "62.6", "2017-05", "176.19", "2026-09", "万亿元", "NIFD 2026Q3；央行 10 月推算", "10 月净减 9200 亿，推算月末约 175.3 万亿"),
    ("住户贷款余额", "36.4", "2017", "80.25", "2026-09", "万亿元", "NIFD 2026Q3", "10 月净减 4300 亿，推算月末约 79.8 万亿"),
    ("居民净存款(存-贷)", "约 26", "2017-05", "95.94", "2026-09", "万亿元", "NIFD 余额相减", "10 月推算约 95.5 万亿；较 2017 约 +266%"),
    ("居民杠杆率", "—", "—", "56.4", "2026Q3", "%", "NIFD 宏观杠杆率报告", "较 2024Q1 高点 62.3% 降 5.9pct，唯一持续去杠杆部门"),
    ("M1 余额/同比", "—", "—", "116.90 / +4.4", "2026-10", "万亿元/%", "央行金融统计", "M0 15.00 万亿(+10.7%)、M2 359.06 万亿(+7.1%)"),
    ("M1-M2 剪刀差", "定性(M1>M2=量能上行)", "旧笔记", "-2.7", "2026-10", "pct", "央行/Wind 计算", "当前 M1<M2，按旧框架属'量能退潮'，仅背景描述"),
    ("一般公共预算收入(累计)", "2018 上半年口径", "2018", "19.57", "2026-10", "万亿元", "财政部", "累计同比 +4.9%；税收收入 16.26 万亿(+6.0%)"),
    ("一般公共预算支出(累计)", "2018 上半年口径", "2018", "22.80", "2026-10", "万亿元", "财政部", "累计同比 +1.0%；赤字 3.24 万亿(进度 40.8%)"),
    ("政府性基金收入(累计)", "—", "—", "2.91", "2026-10", "万亿元", "财政部", "累计同比 -15.5%；土地财政仍弱"),
    ("MLF 余额", "定性(中期借贷便利)", "旧笔记", "7.20", "2026-11", "万亿元", "央行公开市场操作", "11 月净投放 -2000 亿；10 月余额 7.4 万亿"),
    ("10Y 国债收益率", "—", "—", "1.5578", "2026-12-03", "%", "中债/Wind", "1Y 1.1641%、30Y 2.0375%，曲线牛陡"),
    ("银行监管杠杆率", "表内 14.99→18.79 倍(2016)", "2016", "5.42~7.69", "2026Q3", "%", "金融监管总局/银行季报", "≈13~18.5 倍；资本充足率 15.40%、核心一级 10.79%"),
    ("银行理财规模", "表外杠杆 2.01→4.92 倍(2016)", "2016", "35.37", "2026Q3", "万亿元", "银行业理财登记中心", "同比 +10.08%；资管新规后净值化、不并表"),
    ("券商经营杠杆", "8.63→10.72 倍(2016 末)", "2016", "3.5(行业)/4.68(头部)", "2026Q3", "倍", "上市券商季报/华福", "H1 曾升至 4.9x 历史高位，Q3 回落；口径已变不可直接比"),
    ("保险偿付能力充足率", "7.04→8.18 倍(2017Q1)", "2017", "177.8(综合)/131.5(核心)", "2026Q3", "%", "金融监管总局", "人身险综合 167.2%；资本约束是杠杆上限"),
]

# P1b 阈值待验证：只登记不升级为信号
THRESHOLD = [
    ("证券化率 0.34/0.4、'1:1 风险'", "经验阈值、缺统计检验", "中证全指 PE_TTM 19.3、10Y 分位 67.38%、5Y 74.6%(2026-12-02)", "用 PE 历史分位替代裸阈值，仍只作估值水位参考，不作 gate"),
    ("自由流通市值/M2=15% 见顶", "单一固定阈值不可靠", "未落具体数（缺权威自由流通市值口径）", "保留口径登记，不升级为信号；不得据此定顶"),
]

# P1c 弱信号：背景旁证
WSIGNAL = [
    ("新股发行倍数(同花顺 page)", "需实时取数", "只登记来源入口，不落快照；IPO 节奏是情绪旁证非择时信号"),
    ("7 个国家职业技术标准(2019)", "旧政、产业方向旁证", "集成电路/AI/物联网/云计算等，不进量化框架"),
    ("MLF(中期借贷便利)", "已在 P1a 刷新为数据项", "流动性数量口径，非独立信号；已并入 F3 背景"),
]

# 图 1：居民部门三组量级对照（万亿）—— 跨源量级对照，非严格同口径序列
RESIDENT = [
    ("住户存款", 62.6, 176.19),
    ("住户贷款", 36.4, 80.25),
    ("净存款(存-贷)", 26.2, 95.94),
]

# 图 2：流动性/估值水位当前值（%）
LIQUIDITY = [
    ("社融存量同比", 7.2),
    ("M2 同比", 7.1),
    ("M1 同比", 4.4),
    ("中证全指 PE 10Y分位", 67.38),
]

SOURCES = [
    ("MCP data_macro（cn_financing/cn_fiscal/cn_mlf/cn_core_p1/p2/cn_gdp）", "2026-10 ~ 2026-12", "结构化行情数据源"),
    ("MCP data_market_overview（中证全指估值）", "2026-12-02", "结构化行情数据源"),
    ("domain_search：NIFD 宏观杠杆率 + 金融监管总局 + 上市券商季报", "2026Q3", "多源检索汇总"),
    ("用户旧笔记（P1 旧快照）", "2015–2019", "对照基线，已过期"),
]

# ---------- JSON ----------
data = {
    "meta": {
        "indicator": "P1 数据刷新（旧快照 → 2026 最新）",
        "collected_at": COLLECTED,
        "scope": "承接 macro-liquidity-frameworks.md §四 P1 三类：数据过期/阈值待验证/弱信号",
        "caveat": "P1a 中杠杆类指标新旧口径已变（方正旧倍数 vs 监管杠杆率/偿付能力充足率），只并列展示、不可直接算变化率；居民净存款为 NIFD 余额相减 + 央行增量推算，非央行直接公布。",
    },
    "p1a_refresh": [
        {"metric": m, "old": o, "old_date": od, "new": n, "new_date": nd, "unit": u, "source": s, "note": note}
        for m, o, od, n, nd, u, s, note in REFRESH
    ],
    "p1b_threshold": [
        {"rule": r, "problem": p, "current": c, "handling": h} for r, p, c, h in THRESHOLD
    ],
    "p1c_weak": [
        {"item": i, "status": st, "handling": h} for i, st, h in WSIGNAL
    ],
    "resident_compare": [{"name": n, "y2017": a, "y2026": b} for n, a, b in RESIDENT],
    "liquidity_now": [{"name": n, "value": v} for n, v in LIQUIDITY],
    "sources": [{"name": n, "span": sp, "type": t} for n, sp, t in SOURCES],
}
OUT_DIR.mkdir(parents=True, exist_ok=True)
(OUT_DIR / "series.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def md_table(rows, headers):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(x) for x in r) + " |")
    return "\n".join(out)


# 表格在 f-string 外预计算：避免内层 f-string 花括号被外层转义成字面量
p1a_table_md = md_table(
    [(m, f"{o}（{od}）", f"{n}（{nd}）", u, s) for m, o, od, n, nd, u, s, note in REFRESH],
    ["指标", "旧快照", "最新值", "单位", "来源"],
)
resident_table_md = md_table(
    [(n, f"{a:.2f}", f"{b:.2f}") for n, a, b in RESIDENT],
    ["项目", "2017", "2026"],
)

readme = f"""---
title: "P1 数据刷新序列（旧快照 → 2026）"
aliases: [P1数据刷新, macro-p1-refresh]
tags: [kind:rule, invest:foundation]
created: 2026-12-04
updated: 2026-12-04
status: published
type: dataset
domain: general
member: family
confidence: high
---

# P1 数据刷新序列（旧快照 → 2026）

> [!NOTE] 承接 [[wiki/06-invest/03-foundation/macro-liquidity-frameworks|P0 六条框架]] §四的 P1 分流：**框架留、数字重取**。本页把 2015–2019 旧快照刷新到 2026 最新（截至 {COLLECTED}），阈值类只登记不升级为信号，配套图表见工作区根目录 `macro-p1-refresh-2026.html`。

## 一、口径与红线

- **P1a 数据过期**：框架留、数字重取；数值一律带「数值 + 单位 + 数据时点」（R3）。
- 🚨 **杠杆类新旧口径已变**：方正证券 2016 倍数（表内 14.99→18.79 倍等）与当前监管杠杆率（5.42%~7.69%，≈13~18.5 倍）、偿付能力充足率（177.8%）**不是同一口径**，只并列展示，不可直接算变化率。
- 🚨 **居民净存款** = 住户存款 − 住户贷款（NIFD 2026Q3 余额 176.19 − 80.25 = 95.94 万亿）；央行未直接公布 10 月末余额，10 月值为按增量推算。
- **P1b 阈值**只作估值水位参考带，不升级为 gate（R6）；**P1c 弱信号**只做背景旁证，不进量化框架。
- R1 不荐股 / R4 不追噪音：本页只登记宏观客观数据，不构成任何买卖判断。

## 二、P1a 数据刷新对照（{len(REFRESH)} 项）

{p1a_table_md}

> 每项备注与处置见 [[wiki/06-invest/04-meta/p1-refresh/series.json|series.json]] 的 `p1a_refresh[].note`。

## 三、居民部门量级对照（万亿）

{resident_table_md}

- 存款 +181%、贷款 +120%、净存款 +266%。跨源量级对照（2017 为央行居民人民币口径，2026 为 NIFD 住户口径），**非严格同口径时间序列**，只做数量级感知。

## 四、P1b 阈值登记（不升级为信号）

{md_table([(r, p, c, h) for r, p, c, h in THRESHOLD], ['素材阈值', '问题', '当前水位', '本库处置'])}

## 五、P1c 弱信号登记

{md_table([(i, st, h) for i, st, h in WSIGNAL], ['素材项', '状态', '本库处置'])}

## 六、来源登记

{md_table([(s['name'], s['span'], s['type']) for s in data['sources']], ['来源', '覆盖区间', '类型'])}

## 关联

- [[wiki/06-invest/04-meta/macro-yearly/macro-yearly.md|宏观数据按年整理（2015–2026，本页两点对照→逐年面板）]] · [[wiki/06-invest/03-foundation/macro-liquidity-frameworks|宏观流动性与估值分析框架（P0 六条）]] · [[wiki/06-invest/04-meta/money-multiplier/money-multiplier.md|货币乘数序列数据]] · [[wiki/06-invest/04-meta/p1-refresh/series.json|机器可读数据]]
"""
(OUT_DIR / "p1-refresh.md").write_text(readme, encoding="utf-8")

# ---------- HTML ----------
res_name = json.dumps([r[0] for r in RESIDENT], ensure_ascii=False)
res_2017 = json.dumps([r[1] for r in RESIDENT])
res_2026 = json.dumps([r[2] for r in RESIDENT])
liq_name = json.dumps([r[0] for r in LIQUIDITY], ensure_ascii=False)
liq_val = json.dumps([r[1] for r in LIQUIDITY])
rows_html = "\n".join(
    f"<tr><td>{m}</td><td>{o}（{od}）</td><td><b>{n}</b>（{nd}）</td><td>{u}</td><td>{note}</td></tr>"
    for m, o, od, n, nd, u, s, note in REFRESH
)
th_html = "\n".join(f"<tr><td>{r}</td><td>{p}</td><td>{c}</td><td>{h}</td></tr>" for r, p, c, h in THRESHOLD)
ws_html = "\n".join(f"<tr><td>{i}</td><td>{st}</td><td>{h}</td></tr>" for i, st, h in WSIGNAL)

html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>P1 数据刷新 2026：旧快照 → 最新</title>
<script>{ECHARTS_JS}</script>
<script>if(!window.echarts)window.echarts={{init:function(){{return {{setOption:function(){{}},resize:function(){{}}}};}}}};</script>
<style>
:root{{--bg:#f7f8fa;--card:#fff;--ink:#1a1d24;--sub:#5b6472;--line:#e5e9f0;--red:#b02a2a;--blue:#2f6fb0;--band:#fdf3f3}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65}}
.wrap{{max-width:1120px;margin:0 auto;padding:32px 20px 64px}}
h1{{font-size:28px;margin:0 0 6px;letter-spacing:.5px}}
h2{{font-size:19px;margin:34px 0 14px;padding-left:10px;border-left:4px solid var(--red)}}
.sub{{color:var(--sub);font-size:13px;margin-bottom:24px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:18px;box-shadow:0 1px 3px rgba(0,0,0,.03)}}
.kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}}
.kpi{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px}}
.kpi .v{{font-size:24px;font-weight:700;color:var(--red)}}
.kpi .v.blue{{color:var(--blue)}}
.kpi .l{{font-size:12px;color:var(--sub);margin-top:5px}}
.tldr{{background:linear-gradient(135deg,#fff,#fdf6f6);border-left:4px solid var(--red)}}
.tldr p{{margin:8px 0;font-size:14px}}
.tag{{display:inline-block;background:#eef2f7;color:var(--sub);border-radius:4px;padding:2px 8px;font-size:12px;margin-right:6px}}
.chart{{width:100%;height:360px}}
table{{width:100%;border-collapse:collapse;font-size:13px;margin-top:10px}}
th,td{{padding:8px 10px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}}
th{{background:#f3f5f8;color:var(--sub);font-weight:600;position:sticky;top:0}}
.tscroll{{max-height:520px;overflow:auto}}
.note{{background:var(--band);border:1px solid #f0d9d9;border-radius:8px;padding:12px 16px;font-size:13px;color:#7a3030}}
ul{{margin:8px 0;padding-left:20px;font-size:14px}}
li{{margin:5px 0}}
@media(max-width:720px){{.kpis{{grid-template-columns:repeat(2,1fr)}}}}
</style>
</head>
<body>
<div class="wrap">
<h1>P1 数据刷新：旧快照 → 2026</h1>
<div class="sub">采集 {COLLECTED}　·　承接 P0 六条框架 §四的 P1 分流　·　<span class="tag">客观统计</span><span class="tag">非投资建议</span></div>

<div class="card tldr">
<b>结论先行</b>
<p>① <b>居民去杠杆</b>是最大结构变化：净存款从 2017 约 26 万亿升至 <b>95.94 万亿（2026Q3）</b>（+266%），杠杆率 62.3%→<b>56.4%</b>，而 7–10 月住户贷款连续四月未净增。</p>
<p>② <b>政策/流动性口径全面刷新</b>：社融存量 <b>469.16 万亿(+7.2%)</b>、一般公共预算收入 <b>19.57 万亿(+4.9%)</b>、MLF 余额 <b>7.2 万亿</b>、10Y 国债 <b>1.5578%</b>。</p>
<p>③ <b>M1-M2 剪刀差 −2.7pct</b>（2026-10），按旧笔记框架属"量能退潮"；中证全指 PE_TTM 19.3、10Y 分位 <b>67.38%</b>——均为背景描述，不作 gate。</p>
</div>

<div class="kpis">
<div class="kpi"><div class="v">95.94</div><div class="l">居民净存款 · 万亿(2026Q3)</div></div>
<div class="kpi"><div class="v blue">469.16</div><div class="l">社融存量 · 万亿(2026-10)</div></div>
<div class="kpi"><div class="v">-2.7</div><div class="l">M1-M2 剪刀差 · pct</div></div>
<div class="kpi"><div class="v blue">67.38</div><div class="l">中证全指 PE 10Y分位 · %</div></div>
</div>

<h2>一、居民部门量级对照（2017 → 2026）</h2>
<div class="card">
<div id="c1" class="chart"></div>
<div class="sub" style="font-size:12px">跨源量级对照（2017 央行居民人民币口径 / 2026 NIFD 住户口径），非严格同口径序列，只做数量级感知。</div>
</div>

<h2>二、流动性与估值水位（当前）</h2>
<div class="card">
<div id="c2" class="chart"></div>
<div class="sub" style="font-size:12px">社融/M2/M1 同比为 2026-10 央行口径；PE 分位为中证全指 2026-12-02。单位均为 %，但 PE 分位是估值分位不是增速，不可直接横向比。</div>
</div>

<h2>三、P1a 数据刷新对照（{len(REFRESH)} 项）</h2>
<div class="card"><div class="tscroll"><table><thead><tr><th>指标</th><th>旧快照</th><th>最新值</th><th>单位</th><th>备注</th></tr></thead><tbody>
{rows_html}
</tbody></table></div></div>

<h2>四、P1b 阈值登记（不升级为信号）</h2>
<div class="card"><table><thead><tr><th>素材阈值</th><th>问题</th><th>当前水位</th><th>本库处置</th></tr></thead><tbody>
{th_html}
</tbody></table></div>

<h2>五、P1c 弱信号登记</h2>
<div class="card"><table><thead><tr><th>素材项</th><th>状态</th><th>本库处置</th></tr></thead><tbody>
{ws_html}
</tbody></table></div>

<h2>六、口径红线</h2>
<div class="card">
<div class="note">🚨 <b>杠杆类新旧口径已变</b>：方正证券 2016 倍数（表内 14.99→18.79 倍、券商 8.63→10.72 倍、保险 7.04→8.18 倍）与当前监管杠杆率（银行 5.42%~7.69%≈13~18.5 倍）、券商经营杠杆（3.5x 行业/4.68x 头部）、保险偿付能力充足率（177.8%）<b>不是同一口径</b>，只并列展示、不可直接算变化率。</div>
<ul>
<li><b>居民净存款为推算值</b>：NIFD 2026Q3 余额 176.19 − 80.25 = 95.94 万亿；央行未直接公布 10 月末住户存款/贷款余额，10 月值按增量推算约 95.5 万亿。</li>
<li><b>M1-M2 剪刀差是描述器</b>：−2.7pct 按旧笔记框架属"量能退潮"，但剪刀差转正历史上多次未伴随上涨（传导阻滞），不进 gate。</li>
<li><b>财政累计值口径</b>：收入/支出为 1–10 月累计，赤字进度 40.8%；与素材"2018 上半年"不可直接比增速。</li>
<li><b>阈值只登记不升级</b>：证券化率 0.34/0.4、自由流通市值/M2=15% 见顶均为经验阈值、缺统计检验，只作估值水位参考带。</li>
</ul>
</div>

<div class="sub" style="margin-top:28px">配套机器可读数据：<code>wiki/06-invest/04-meta/p1-refresh/series.json</code>　·　生成脚本：<code>scripts/build_p1_data_refresh.py</code></div>
</div>

<script>
try{{
  var rn={res_name}, r17={res_2017}, r26={res_2026};
  var c1=echarts.init(document.getElementById('c1'));
  c1.setOption({{
    tooltip:{{trigger:'axis',valueFormatter:function(v){{return Number(v).toFixed(2)+' 万亿';}}}},
    legend:{{data:['2017','2026'],top:0}},
    grid:{{left:60,right:24,top:40,bottom:30}},
    xAxis:{{type:'category',data:rn}},
    yAxis:{{type:'value',name:'万亿元'}},
    series:[
      {{name:'2017',type:'bar',data:r17,itemStyle:{{color:'#9aa6b5'}},label:{{show:true,position:'top',fontSize:11}}}},
      {{name:'2026',type:'bar',data:r26,itemStyle:{{color:'#b02a2a'}},label:{{show:true,position:'top',fontSize:11}}}}
    ]
  }});
  var ln={liq_name}, lv={liq_val};
  var c2=echarts.init(document.getElementById('c2'));
  c2.setOption({{
    tooltip:{{trigger:'axis',valueFormatter:function(v){{return Number(v).toFixed(2)+' %';}}}},
    grid:{{left:60,right:40,top:20,bottom:60}},
    xAxis:{{type:'category',data:ln,axisLabel:{{rotate:20,fontSize:11}}}},
    yAxis:{{type:'value',name:'%'}},
    series:[{{name:'当前值',type:'bar',data:lv,itemStyle:{{color:'#2f6fb0'}},label:{{show:true,position:'top',fontSize:11,formatter:'{{c}}%'}}}}]
  }});
  window.addEventListener('resize',function(){{c1.resize();c2.resize();}});
}}catch(e){{console.warn('ECharts 不可用，正文与表格仍可查阅：',e);}}
</script>
</body>
</html>
"""
HTML_PATH.write_text(html, encoding="utf-8")

print(f"[OK] JSON: {OUT_DIR / 'series.json'}")
print(f"[OK] MD:   {OUT_DIR / 'p1-refresh.md'}")
print(f"[OK] HTML: {HTML_PATH}")
print(f"[STAT] p1a={len(REFRESH)} | p1b={len(THRESHOLD)} | p1c={len(WSIGNAL)} | resident={len(RESIDENT)} | liquidity={len(LIQUIDITY)}")
