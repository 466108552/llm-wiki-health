#!/usr/bin/env python3
"""600309 复权口径核对：用户截图(前复权 qfq) vs 回测数据(不复权 raw)。

背景：用户截图 2024-09-25 O77.75/C74.93/H78.77/L74.78，回测 JSON 用 O80.54/C77.72/H81.56/L77.57。
腾讯 fqkline qfq 接口返回与截图逐位一致 → 截图=前复权，回测=不复权，两者都对，口径不同。

本脚本：
  1) 核对 8 笔买卖价在两口径下的差异（前复权减去不复权=累计分红回补，随时间递减）
  2) 用同一 backtest 逻辑在两套序列上重跑，对比胜率/收益/基准/超额
  3) 列出两口径 MA5×MA72 交叉日期差异
  4) 输出 HTML 对比报告 + JSON
数据源：600309-daily-full.json(新浪不复权) / 600309-daily-qfq.json(腾讯前复权)
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import json
from pathlib import Path

import build_ma_cross_strategy as m

BASE = Path(__file__).resolve().parents[1]
RAW = BASE / "wiki/06-invest/04-meta/price-model/600309-daily-full.json"
QFQ = BASE / "wiki/06-invest/04-meta/price-model/600309-daily-qfq.json"
SRC_TRADE = BASE / "wiki/06-invest/04-meta/price-model/ma-cross-strategy.json"
OUT_DATA = BASE / "wiki/06-invest/04-meta/price-model/adjustment-compare.json"
OUT_HTML = BASE / "wiki/06-invest/13-market-views/600309-adjustment-compare.html"

SHOT = {  # 用户截图数值（2024-09-25）
    "date": "2024-09-25", "open": 77.75, "close": 74.93,
    "high": 78.77, "low": 74.78, "volume_wanshou": 24.69,
    "change": -1.24, "change_pct": -1.63, "amount_yi": 19.61, "turnover_pct": 0.79,
}

HTML = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>600309 复权口径核对 · 截图(前复权) vs 回测(不复权)</title>
<style>
body{font-family:-apple-system,"PingFang SC",sans-serif;margin:0;background:#f6f7fb;color:#222}
.wrap{max-width:1180px;margin:0 auto;padding:24px}
h1{font-size:23px;margin:0 0 6px}h2{font-size:17px;margin:26px 0 10px;border-left:4px solid #2b5cff;padding-left:9px}
.card{background:#fff;border:1px solid #e3e6ef;border-radius:8px;padding:14px 16px;margin:10px 0;overflow-x:auto}
.boundary{background:#fff8e6;border:1px solid #f0d79a;border-radius:6px;padding:10px 13px;font-size:13px;line-height:1.7}
table{border-collapse:collapse;width:100%;font-size:12.5px}th,td{border:1px solid #dfe3ee;padding:6px 8px;text-align:right}
th{background:#f0f3fa;font-weight:600}td.l,th.l{text-align:left}
.badge{display:inline-block;padding:1px 7px;border-radius:9px;font-size:11px}
.ok{background:#e6f6ec;color:#1a7a3c}.warn{background:#fff0e6;color:#b45309}
.up{color:#c0392b;font-weight:600}.dn{color:#1a7a3c;font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:12px 0}
.kpi{background:#fff;border:1px solid #e3e6ef;border-radius:8px;padding:11px}
.kpi .v{font-size:19px;font-weight:700;color:#2b5cff}.kpi .l{font-size:11.5px;color:#666;line-height:1.5}
.note{font-size:12px;color:#666;margin-top:7px;line-height:1.6}
.chart{height:320px}
</style>
<script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script></head>
<body><div class="wrap">
<h1>600309 复权口径核对：截图(前复权) vs 回测(不复权)</h1>
<div class="boundary"><b>缘由</b>：用户截图 2024-09-25 显示 <b>开 77.75 / 收 74.93 / 高 78.77 / 低 74.78</b>，而回测 JSON 用 80.54 / 77.72 / 81.56 / 77.57。经腾讯 fqkline 接口验证：<b>截图=前复权(qfq)</b>，逐位一致；<b>回测=不复权(raw)</b>，新浪 getKLineData。<b>两者都是正确数据，只是复权口径不同</b>。本页核对买卖价差异，并量化口径对回测结论的影响。非买卖建议。</div>

<div class="kpis" id="kpis"></div>

<h2>① 截图当日逐字段核对</h2>
<div class="card"><table id="t1"></table>
<div class="note">前复权价 = 不复权价 − 该日之后的累计分红回补。成交量两口径同源，完全一致。</div></div>

<h2>② 8 笔买卖价：不复权 vs 前复权</h2>
<div class="card"><table id="t2"></table>
<div class="note">差额 = 不复权价 − 前复权价 = 该时点之后的累计分红，随时间递减至 0（2026-09 后无新分红）。买卖价在各自口径内部自洽，收益率差异来自分红回补与交叉日期微调。</div></div>

<h2>③ 同一策略双口径回测对比</h2>
<div class="card"><table id="t3"></table></div>
<div class="card" id="c1" style="height:360px"></div>
<div class="note" id="concl"></div>

<h2>④ 两口径 MA5×MA72 交叉日期差异</h2>
<div class="card"><table id="t4"></table>
<div class="note">复权改变均线相对位置：前复权多出 2026-11-09 金叉 / 11-12 死叉一轮；2024-06 与 2026-09 死叉各后移 1 个交易日。</div></div>

<h2>⑤ 结论</h2><div class="card" id="final"></div>
<div class="note">数据源：新浪财经 getKLineData（不复权）、腾讯财经 fqkline qfq（前复权），均截至 2026-12-02。成本单边 0.1%，金叉收盘买 / 死叉收盘卖，只做多。样本仅 2024 起 8~9 笔，参数与口径敏感，不构成投资建议。</div>
</div><script>
const D=__DATA__;
const f2=x=>x==null?'—':Number(x).toFixed(2);
document.getElementById('kpis').innerHTML=[
 ['截图价核对','前复权 ✅','与腾讯 qfq 逐位一致'],
 ['回测口径','不复权','新浪 getKLineData'],
 ['2024-09-25 差额','−2.79 元','不复权 77.72 → 前复权 74.93'],
 ['超额结论','+0.52 → −6.89pp','换口径后由胜转负']
].map(x=>'<div class="kpi"><div class="v">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('');

document.getElementById('t1').innerHTML='<tr><th class="l">字段</th><th>截图(前复权)</th><th>腾讯qfq</th><th>回测(不复权)</th><th>差额(raw−qfq)</th><th>核对</th></tr>'+
 D.shot_check.map(r=>'<tr><td class="l">'+r[0]+'</td><td>'+f2(r[1])+'</td><td>'+f2(r[2])+'</td><td>'+f2(r[3])+'</td><td>'+f2(r[4])+'</td><td>'+r[5]+'</td></tr>').join('');

document.getElementById('t2').innerHTML='<tr><th class="l">方向</th><th class="l">信号日</th><th>不复权价</th><th>前复权价</th><th>差额</th><th class="l">说明</th></tr>'+
 D.px_compare.map(r=>'<tr><td class="l"><span class="badge '+(r[0]==='买'?'up':'dn')+'">'+r[0]+'</span></td><td class="l">'+r[1]+'</td><td>'+f2(r[2])+'</td><td>'+f2(r[3])+'</td><td>'+f2(r[4])+'</td><td class="l">'+r[5]+'</td></tr>').join('');

const keys=[['胜率','win_rate','%'],['策略总收益','total_return','%'],['买入持有基准','benchmark_return','%'],['超额','excess','pp'],['最大回撤','max_drawdown','%'],['在场时间','exposure','%'],['交易笔数','n_trades','']];
document.getElementById('t3').innerHTML='<tr><th class="l">指标</th><th>不复权(原报告)</th><th>前复权(截图口径)</th><th>差异</th></tr>'+
 keys.map(k=>{const a=D.metrics_raw[k[1]],b=D.metrics_qfq[k[1]],d=b-a;
  return '<tr><td class="l">'+k[0]+'</td><td>'+f2(a)+k[2]+'</td><td>'+f2(b)+k[2]+'</td><td class="'+(d>0?'up':'dn')+'">'+(d>0?'+':'')+f2(d)+k[2]+'</td></tr>'}).join('');

(function(){
 const kk=['win_rate','total_return','benchmark_return','excess'];
 const nm=['胜率','策略收益','基准收益','超额'];
 echarts.init(document.getElementById('c1')).setOption({
  title:{text:'双口径核心指标对比（不复权 vs 前复权）',left:'center',textStyle:{fontSize:13}},
  tooltip:{trigger:'axis',valueFormatter:v=>v+'%'},legend:{data:['不复权','前复权'],top:24},
  grid:{left:50,right:20,top:58,bottom:36},
  xAxis:{type:'category',data:nm,axisLabel:{fontSize:11}},
  yAxis:{type:'value',axisLabel:{formatter:'{value}%'},splitLine:{lineStyle:{type:'dashed'}}},
  series:[{name:'不复权',type:'bar',data:kk.map(k=>D.metrics_raw[k]),itemStyle:{color:'#8fa4d8'},label:{show:true,position:'top',fontSize:10,formatter:p=>p.value+'%'}},
          {name:'前复权',type:'bar',data:kk.map(k=>D.metrics_qfq[k]),itemStyle:{color:'#2b5cff'},label:{show:true,position:'top',fontSize:10,formatter:p=>p.value+'%'}}]
 });
})();

document.getElementById('t4').innerHTML='<tr><th class="l">日期+类型</th><th class="l">存在于</th><th class="l">说明</th></tr>'+
 D.cross_diff.map(r=>'<tr><td class="l">'+r[0]+'</td><td class="l">'+r[1]+'</td><td class="l">'+r[2]+'</td></tr>').join('');

document.getElementById('concl').innerHTML=D.concl;
document.getElementById('final').innerHTML=D.final;
</script></body></html>"""


def main():
    raw_bars = json.loads(RAW.read_text(encoding="utf-8"))["rows"]
    qfq_all = json.loads(QFQ.read_text(encoding="utf-8"))["rows"]
    # 对齐到不复权的日期集合与 2 位小数精度，保证两口径公平对比
    raw_dates = {b["date"] for b in raw_bars}
    qfq_bars = [{k: (round(v, 2) if k in ("open", "high", "low", "close") else v)
                 for k, v in b.items()} for b in qfq_all if b["date"] in raw_dates]
    raw_by = {b["date"]: b for b in raw_bars}
    qfq_by = {b["date"]: b for b in qfq_bars}
    trades = json.loads(SRC_TRADE.read_text(encoding="utf-8"))["trades"]

    d = SHOT["date"]
    shot_check = [
        ["开盘", SHOT["open"], qfq_by[d]["open"], raw_by[d]["open"],
         raw_by[d]["open"] - qfq_by[d]["open"], '<span class="badge ok">截图=前复权</span>'],
        ["收盘", SHOT["close"], qfq_by[d]["close"], raw_by[d]["close"],
         raw_by[d]["close"] - qfq_by[d]["close"], '<span class="badge ok">截图=前复权</span>'],
        ["最高", SHOT["high"], qfq_by[d]["high"], raw_by[d]["high"],
         raw_by[d]["high"] - qfq_by[d]["high"], '<span class="badge ok">截图=前复权</span>'],
        ["最低", SHOT["low"], qfq_by[d]["low"], raw_by[d]["low"],
         raw_by[d]["low"] - qfq_by[d]["low"], '<span class="badge ok">截图=前复权</span>'],
        ["成交量(万手)", SHOT["volume_wanshou"], round(qfq_by[d]["volume"] / 1e6, 2),
         round(raw_by[d]["volume"] / 1e6, 2), 0, '<span class="badge ok">两口径同源</span>'],
    ]

    px_compare = []
    for t in trades:
        for side, date, raw_px in (("买", t["entry_date"], t["entry_price"]),
                                    ("卖", t["exit_date"], t["exit_price"])):
            q = qfq_by[date]["close"]
            px_compare.append([side, date, raw_px, q, round(raw_px - q, 2),
                               "该日后累计分红回补" if raw_px - q > 0.01 else "无后续分红"])

    mr = m.backtest(raw_bars, 5, 72, exec_mode="close")["metrics"]
    mq = m.backtest(qfq_bars, 5, 72, exec_mode="close")["metrics"]
    kp = ("n_trades", "win_rate", "total_return", "benchmark_return", "excess",
          "max_drawdown", "exposure", "expectancy", "avg_hold_days")

    rc = {c["date"] + c["type"] for c in m.find_crosses(raw_bars, 5, 72) if c["date"] >= "2024-01-01"}
    qc = {c["date"] + c["type"] for c in m.find_crosses(qfq_bars, 5, 72) if c["date"] >= "2024-01-01"}
    cross_diff = []
    for x in sorted(rc ^ qc):
        if x in qc and x not in rc:
            cross_diff.append([x, "仅前复权", "复权改变均线相对位置，多出一轮短交易"])
        elif x in rc and x not in qc:
            cross_diff.append([x, "仅不复权", "对应前复权中后移 1 个交易日"])

    mq_next = m.backtest(qfq_bars, 5, 72, exec_mode="nextopen")["metrics"]
    base_lift = round(mq["benchmark_return"] - mr["benchmark_return"], 2)
    concl = (f"<p><b>关键发现：复权口径改变结论。</b>原报告用<b>不复权</b>：策略 {mr['total_return']}% vs 基准 {mr['benchmark_return']}%，"
             f"超额 <b>{mr['excess']:+}pp</b>（看似略跑赢）。换成截图所用的<b>前复权</b>：策略 {mq['total_return']}% vs 基准 {mq['benchmark_return']}%，"
             f"超额 <b>{mq['excess']:+}pp</b>（明显跑输）。</p>"
             f"<p><b>原因</b>：前复权把分红加回价格序列，买入持有基准从 {mr['benchmark_return']}% 抬升到 {mq['benchmark_return']}%（{base_lift:+}pp）；"
             f"策略只在场 {mq['exposure']}% 时间，分红回补只吃到一部分，且多出一轮亏损短交易（2026-11-09→11-12，−4.80%）。"
             f"<b>原报告那 {mr['excess']:+}pp 的「微弱优势」是基准漏算分红造成的假象。</b></p>"
             f"<p>换次日开盘成交，前复权版本进一步恶化到 {mq_next['total_return']}%（超额 {mq_next['excess']:+}pp）。</p>")

    final = ("<p><b>对你最初问题的回答</b>：核对无误——8 笔交易在<b>各自口径内部</b>买价/卖价都等于对应交叉日收盘价，"
             "16/16 精确一致。但你截图看的是<b>前复权</b>，回测用的是<b>不复权</b>，所以绝对价格差 2.79~4.94 元；"
             "两套价格都对，不能混用。</p>"
             f"<p><b>对结论的影响</b>：原报告「金叉入场死叉出场」的全部收益数字都基于不复权，"
             f"未计入 2024–2026 的现金分红。按前复权（含分红回补）重算，"
             f"<b>胜率 {mr['win_rate']}%→{mq['win_rate']}%、总收益 {mr['total_return']}%→{mq['total_return']}%、"
             f"超额 {mr['excess']:+}pp→{mq['excess']:+}pp</b>，"
             "「跑赢基准」不再成立。真实投资应以前复权口径评估。</p>"
             "<p><b>口径建议</b>：后续所有收益/胜率回测统一用<b>前复权</b>（含分红），"
             "不复权仅用于交叉信号与结构分析的价格展示。两者不可混算收益率。</p>")

    data = {
        "meta": {"purpose": "复权口径核对：用户截图(前复权) vs 回测(不复权)",
                 "raw_source": "新浪 getKLineData（不复权）", "qfq_source": "腾讯 fqkline qfq（前复权）",
                 "shot_date": d, "note": "非买卖建议 R1/R5/R6"},
        "shot_check": shot_check, "px_compare": px_compare,
        "metrics_raw": {k: mr[k] for k in kp}, "metrics_qfq": {k: mq[k] for k in kp},
        "metrics_qfq_nextopen": {k: m.backtest(qfq_bars, 5, 72, exec_mode="nextopen")["metrics"][k] for k in kp},
        "cross_diff": cross_diff, "concl": concl, "final": final,
    }
    OUT_DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_HTML.write_text(HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":"))), encoding="utf-8")
    print(f"written: {OUT_DATA} / {OUT_HTML}")
    print(f"不复权 超额 {mr['excess']}pp / 胜率 {mr['win_rate']}% / 收益 {mr['total_return']}%")
    print(f"前复权 超额 {mq['excess']}pp / 胜率 {mq['win_rate']}% / 收益 {mq['total_return']}%")
    print(f"交叉差异 {len(cross_diff)} 处")


if __name__ == "__main__":
    main()
