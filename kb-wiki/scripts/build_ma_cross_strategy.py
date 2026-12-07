#!/usr/bin/env python3
"""MA5×MA72 金叉收盘入场 / 死叉收盘出场策略回测（2024 起，600309）。

口径：
  - 交叉 = 日K收盘价简单均线 MA(fast)×MA(slow)，交叉当日收盘确认
  - 成交：主口径=交叉当日收盘价（理想化，信号与成交同价）；敏感性=次日开盘价
  - 成本：单边 0.1%（佣金+印花税+过户费，保守取值），可关闭
  - 只做多不做空；2024 初空仓（上次信号 2023-09-21 死叉），期末 2026-09-17 死叉后空仓
  - 基准 = 2024-01-02 收盘买入持有至 2026-12-02 收盘
  - 无前视：交叉只用当日及之前收盘价；不含分红再投资（不复权价）
数据源：新浪财经 getKLineData scale=240 日K不复权 OHLCV（600309-daily-full.json，截至 2026-12-02）
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "wiki/06-invest/04-meta/price-model/600309-daily-full.json"
OUT_DATA = BASE / "wiki/06-invest/04-meta/price-model/ma-cross-strategy.json"
OUT_HTML = BASE / "wiki/06-invest/13-market-views/600309-ma-cross-strategy.html"
START = "2024-01-01"
COST = 0.001  # 单边交易成本


def ma_series(closes, win):
    out = [None] * len(closes)
    for i in range(win - 1, len(closes)):
        out[i] = sum(closes[i - win + 1:i + 1]) / win
    return out


def find_crosses(bars, fast, slow):
    closes = [b["close"] for b in bars]
    f, s = ma_series(closes, fast), ma_series(closes, slow)
    out = []
    for i in range(1, len(bars)):
        if None in (f[i], s[i], f[i - 1], s[i - 1]):
            continue
        if f[i - 1] <= s[i - 1] and f[i] > s[i]:
            out.append({"i": i, "date": bars[i]["date"], "type": "金叉"})
        if f[i - 1] >= s[i - 1] and f[i] < s[i]:
            out.append({"i": i, "date": bars[i]["date"], "type": "死叉"})
    return out


def max_drawdown(navs):
    peak, mdd = navs[0], 0.0
    for v in navs:
        peak = max(peak, v)
        mdd = max(mdd, (peak - v) / peak)
    return round(mdd * 100, 2)


def backtest(bars, fast, slow, cost=COST, exec_mode="close", start=START):
    """返回交易回合 / 每日净值 / 指标 / 基准。exec_mode: close=当日收盘, nextopen=次日开盘。"""
    i0 = next((i for i, b in enumerate(bars) if b["date"] >= start), None)
    if i0 is None:
        raise ValueError("起点无数据")
    crosses = [c for c in find_crosses(bars, fast, slow) if c["i"] >= i0]

    def px(c, side):
        if exec_mode == "close":
            return bars[c["i"]]["close"], c["i"]
        j = c["i"] + 1
        if j >= len(bars):
            return None, None
        return bars[j]["open"], j

    equity, trades, curve = 1.0, [], []
    pos = None  # {"date","i","price"}
    held_days = 0
    for i in range(i0, len(bars)):
        b = bars[i]
        # 信号执行（先处理出场，再处理入场，避免同日双信号）
        sigs = [c for c in crosses if c["i"] == i]
        for c in sigs:
            if c["type"] == "死叉" and pos:
                p, j = px(c, "exit")
                if p is None:
                    continue
                nav = equity * (p / pos["price"])
                # 净收益 = 价差 × 买卖两端成本；买入成本已在每日 nav 中扣除
                ret = (p / pos["price"]) * (1 - cost) ** 2 - 1
                trades.append({
                    "entry_date": pos["date"], "entry_price": round(pos["price"], 3),
                    "exit_date": b["date"] if exec_mode == "close" else bars[j]["date"],
                    "exit_price": round(p, 3),
                    "hold_days": i - pos["i"], "ret_pct": round(ret * 100, 2),
                    "year": (b["date"] if exec_mode == "close" else bars[j]["date"])[:4],
                    "forced": False,
                })
                equity = nav * (1 - cost)
                pos = None
            elif c["type"] == "金叉" and not pos:
                p, j = px(c, "entry")
                if p is None:
                    continue
                pos = {"date": b["date"] if exec_mode == "close" else bars[j]["date"],
                       "i": i, "price": p}
        nav = equity * (b["close"] / pos["price"]) * (1 - cost) if pos else equity
        if pos:
            held_days += 1
        curve.append({"date": b["date"], "strategy": round(nav, 5),
                      "benchmark": round(b["close"] / bars[i0]["close"], 5),
                      "position": bool(pos)})

    if pos:  # 期末强制平仓（本样本实际不发生）
        last = bars[-1]
        ret = (last["close"] / pos["price"]) * (1 - cost) ** 2 - 1
        trades.append({
            "entry_date": pos["date"], "entry_price": round(pos["price"], 3),
            "exit_date": last["date"], "exit_price": last["close"],
            "hold_days": len(bars) - 1 - pos["i"], "ret_pct": round(ret * 100, 2),
            "year": last["date"][:4], "forced": True,
        })
        equity *= (last["close"] / pos["price"]) * (1 - cost) ** 2

    navs = [x["strategy"] for x in curve]
    bnavs = [x["benchmark"] for x in curve]
    days = (len(bars) - 1 - i0)
    wins = [t for t in trades if t["ret_pct"] > 0]
    rets = [t["ret_pct"] for t in trades]
    metrics = {
        "fast": fast, "slow": slow, "exec_mode": exec_mode, "cost": cost,
        "n_trades": len(trades), "n_wins": len(wins),
        "win_rate": round(100 * len(wins) / len(trades), 1) if trades else None,
        "total_return": round((equity - 1) * 100, 2),
        "cagr": round(((equity) ** (252 / max(days, 1)) - 1) * 100, 2),
        "max_drawdown": max_drawdown(navs),
        "avg_trade": round(sum(rets) / len(rets), 2) if rets else None,
        "median_trade": round(sorted(rets)[len(rets) // 2], 2) if rets else None,
        "avg_win": round(sum(t for t in rets if t > 0) / len(wins), 2) if wins else None,
        "avg_loss": round(sum(t for t in rets if t < 0) / sum(1 for t in rets if t < 0), 2) if any(t < 0 for t in rets) else None,
        "payoff_ratio": round(abs(sum(t for t in rets if t > 0) / len(wins) /
                                  (sum(t for t in rets if t < 0) / sum(1 for t in rets if t < 0))), 2)
                        if wins and any(t < 0 for t in rets) else None,
        "expectancy": round(sum(rets) / len(rets), 3) if rets else None,
        "best_trade": max(rets) if rets else None,
        "worst_trade": min(rets) if rets else None,
        "avg_hold_days": round(sum(t["hold_days"] for t in trades) / len(trades), 1) if trades else None,
        "exposure": round(100 * held_days / max(days, 1), 1),
        "benchmark_return": round((bnavs[-1] - 1) * 100, 2),
        "benchmark_mdd": max_drawdown(bnavs),
        "excess": round((equity - bnavs[-1]) * 100, 2),
        "first_date": curve[0]["date"], "last_date": curve[-1]["date"],
        "trading_days": days + 1,
    }
    return {"trades": trades, "curve": curve, "metrics": metrics}


def yearly(res):
    out = {}
    for y in ("2024", "2025", "2026"):
        ts = [t for t in res["trades"] if t["year"] == y]
        curve = [x["strategy"] for x in res["curve"] if x["date"].startswith(y)]
        bcurve = [x["benchmark"] for x in res["curve"] if x["date"].startswith(y)]
        out[y] = {
            "n": len(ts), "wins": sum(1 for t in ts if t["ret_pct"] > 0),
            "win_rate": round(100 * sum(1 for t in ts if t["ret_pct"] > 0) / len(ts), 1) if ts else None,
            "trade_sum": round(sum(t["ret_pct"] for t in ts), 2),
            "strategy_year": round((curve[-1] / curve[0] - 1) * 100, 2) if len(curve) > 1 else None,
            "benchmark_year": round((bcurve[-1] / bcurve[0] - 1) * 100, 2) if len(bcurve) > 1 else None,
        }
    return out


def signal_forward(bars, fast=5, slow=72, start=START):
    """不做任何出场，单看金叉/死叉后 N 根的方向命中率——解释「胜率错觉」。
    与回测同区间（2024 起），不把 2023 预置期的交叉计入。"""
    crosses = [c for c in find_crosses(bars, fast, slow) if bars[c["i"]]["date"] >= start]
    out = []
    for n in (10, 20, 40, 60):
        row = {"n": n}
        for typ, want in (("金叉", "up"), ("死叉", "down")):
            rets = []
            for c in [x for x in crosses if x["type"] == typ]:
                j = min(c["i"] + n, len(bars) - 1)
                rets.append((bars[j]["close"] / bars[c["i"]]["close"] - 1) * 100)
            hit = sum(1 for r in rets if (r > 0 if want == "up" else r < 0))
            row[typ] = {"n": len(rets), "hit": hit,
                        "rate": round(100 * hit / len(rets), 1) if rets else None,
                        "avg": round(sum(rets) / len(rets), 2)}
        out.append(row)
    return out


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>600309 MA5×MA72 金叉入场死叉出场回测</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>
<style>
body{margin:0;padding:28px 34px;background:#f7f8fa;color:#1f2430;font:14px/1.65 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1180px;margin:0 auto}h1{font-size:24px;margin:0 0 6px}h2{font-size:17px;margin:30px 0 12px;border-left:4px solid #2b5cff;padding-left:10px}
.sub{color:#6b7280;font-size:12px;margin-bottom:18px}.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:10px;margin:18px 0}
.kpi{background:#fff;border:1px solid #e5e7eb;border-radius:8px;padding:12px;min-height:78px}.kpi .v{font-size:20px;font-weight:700;color:#1f2430}
.kpi .v.red{color:#c0392b}.kpi .v.green{color:#1e8449}.kpi .v.blue{color:#2b5cff}.kpi .l{font-size:11px;color:#6b7280;margin-top:5px}
.card{background:#fff;border:1px solid #e5e7eb;border-radius:8px;padding:16px;margin:12px 0}.boundary{background:#fffbeb;border:1px solid #fde68a;border-radius:8px;padding:12px 14px;font-size:12px;color:#7c5b12}
.note{font-size:12px;color:#6b7280;margin:8px 0}table{width:100%;border-collapse:collapse;font-size:12px}th,td{border-bottom:1px solid #eef0f3;padding:7px 8px;text-align:right}
th{background:#f3f5f9;color:#374151;font-weight:600}td:first-child,th:first-child{text-align:left}
.pos{color:#c0392b;font-weight:600}.neg{color:#1e8449;font-weight:600}.tag{display:inline-block;padding:1px 7px;border-radius:10px;background:#eef2ff;color:#2b5cff;font-size:11px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}.chart{width:100%;height:340px}button{cursor:pointer;border:1px solid #d1d5db;background:#fff;padding:4px 12px;border-radius:5px;margin-right:6px}button.on{background:#2b5cff;color:#fff;border-color:#2b5cff}
</style></head><body><div class="wrap">
<h1>万华化学 600309 · MA5×MA72 金叉入场 / 死叉出场回测</h1>
<div class="sub">数据：新浪财经 getKLineData scale=240 日K不复权 OHLCV（sh600309，900 根，2023-03-17 ~ 2026-12-02）；回测区间 2024-01-02 ~ 2026-12-02；单边成本 0.1%。非买卖建议。</div>
<div class="boundary"><b>口径</b>：金叉当日收盘买入、死叉当日收盘卖出（信号与成交同价，理想化）；只做多不做空。2024 年初空仓（上次信号 2023-09-21 死叉），期末 2026-09-17 死叉后亦空仓，8 个回合全部自然平仓。基准＝2024-01-02 收盘买入持有至期末。不复权价，不含分红。</div>
<div id="kpis" class="kpis"></div>
<div class="card"><h2 style="margin-top:0">策略 vs 买入持有 · 净值曲线</h2><div id="nav" class="chart" style="height:380px"></div><div class="note">起点净值=1；红=策略、蓝=基准。悬停看当日净值与是否在场。</div></div>
<div class="grid2">
 <div class="card"><h2 style="margin-top:0">分年收益（%）</h2><div id="year" class="chart"></div></div>
 <div class="card"><h2 style="margin-top:0">逐笔收益（%）</h2><div id="trade" class="chart"></div></div>
</div>
<h2>交易明细（金叉买 → 死叉卖）</h2><div class="card" style="overflow-x:auto"><table id="tt"></table></div>
<h2>基准与资金效率</h2><div class="card" style="overflow-x:auto"><table id="bt"></table></div>
<h2>为什么直觉上「胜率高」：信号后 N 日方向命中率（无出场规则）</h2><div class="card" style="overflow-x:auto"><table id="fw"></table><div class="note">金叉/死叉各自独立统计，不带出场规则。命中率定义：金叉后收益&gt;0、死叉后收益&lt;0。均值是 N 日后相对交叉日收盘的平均涨跌。</div></div>
<h2>参数敏感性（同一策略换均线组合）</h2><div class="card" style="overflow-x:auto"><table id="st"></table><div class="note">每个口径都独立重算交叉与回合；期末若仍持仓按末日收盘价强制平仓并标注。胜率/收益随参数跳动即为口径敏感。</div></div>
<h2>结论</h2><div id="concl" class="card"></div>
</div>
<script>
const R = __DATA__;
const M = R.metrics, Y = R.yearly, T = R.trades;
function sgn(x,c){return '<span class="'+(x>0?'pos':(x<0?'neg':''))+'">'+x+(c||'')+'</span>'}
document.getElementById('kpis').innerHTML=[
 ['交易回合',M.n_trades+' 笔','8 金叉 × 8 死叉'],
 ['胜率',M.win_rate+'%',M.n_wins+' 胜 / '+(M.n_trades-M.n_wins)+' 负'],
 ['总收益',M.total_return+'%','买入持有 '+M.benchmark_return+'%'],
 ['超额',M.excess+'pp','相对买入持有'],
 ['最大回撤',M.max_drawdown+'%','基准 '+M.benchmark_mdd+'%'],
 ['在场时间',M.exposure+'%','平均持有 '+M.avg_hold_days+' 天']
].map((x,i)=>'<div class="kpi"><div class="v '+(i===2||i===3?(x[1][0]==='-'?'green':'red'):'')+'">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('');
const cur=R.curve;
echarts.init(document.getElementById('nav')).setOption({
 tooltip:{trigger:'axis',formatter:function(ps){let s=ps[0].axisValue;ps.forEach(p=>{s+='<br>'+p.marker+p.seriesName+' '+p.value[1].toFixed(4)});return s}},
 legend:{data:['策略净值','买入持有'],top:0},grid:{left:52,right:20,top:34,bottom:46},
 xAxis:{type:'category',data:cur.map(x=>x.date),axisLabel:{interval:55,fontSize:10}},
 yAxis:{type:'value',scale:true,axisLabel:{formatter:function(v){return v.toFixed(2)}}},
 series:[
  {name:'策略净值',type:'line',data:cur.map(x=>x.strategy),showSymbol:false,lineStyle:{width:2,color:'#c0392b'},itemStyle:{color:'#c0392b'},areaStyle:{opacity:0.06,color:'#c0392b'}},
  {name:'买入持有',type:'line',data:cur.map(x=>x.benchmark),showSymbol:false,lineStyle:{width:1.6,color:'#2b5cff'},itemStyle:{color:'#2b5cff'}}
 ]});
const ys=['2024','2025','2026'];
echarts.init(document.getElementById('year')).setOption({
 tooltip:{trigger:'axis'},legend:{data:['策略','基准'],top:0},grid:{left:46,right:14,top:34,bottom:30},
 xAxis:{type:'category',data:ys},yAxis:{type:'value',axisLabel:{formatter:'{value}%'}},
 series:[
  {name:'策略',type:'bar',data:ys.map(y=>Y[y].strategy_year),itemStyle:{color:'#c0392b'},label:{show:true,position:'top',formatter:p=>p.value+'%'}},
  {name:'基准',type:'bar',data:ys.map(y=>Y[y].benchmark_year),itemStyle:{color:'#2b5cff'},label:{show:true,position:'top',formatter:p=>p.value+'%'}}
 ]});
echarts.init(document.getElementById('trade')).setOption({
 tooltip:{trigger:'axis'},grid:{left:46,right:14,top:20,bottom:52},
 xAxis:{type:'category',data:T.map((t,i)=>'#'+(i+1)+' '+t.entry_date.slice(5)),axisLabel:{interval:0,rotate:40,fontSize:10}},
 yAxis:{type:'value',axisLabel:{formatter:'{value}%'}},
 series:[{type:'bar',data:T.map(t=>({value:t.ret_pct,itemStyle:{color:t.ret_pct>0?'#c0392b':'#1e8449'}})),label:{show:true,position:'top',fontSize:10,formatter:p=>p.value+'%'}}]});
let s='<tr><th>#</th><th>买入日(金叉)</th><th>买价</th><th>卖出日(死叉)</th><th>卖价</th><th>持有交易日</th><th>净收益</th></tr>';
T.forEach((t,i)=>{s+='<tr><td>'+(i+1)+'</td><td>'+t.entry_date+'</td><td>'+t.entry_price+'</td><td>'+t.exit_date+(t.forced?' <span class="tag">强平</span>':'')+'</td><td>'+t.exit_price+'</td><td>'+t.hold_days+'</td><td>'+sgn(t.ret_pct,'%')+'</td></tr>'});
document.getElementById('tt').innerHTML=s;
document.getElementById('bt').innerHTML='<tr><th>指标</th><th>策略</th><th>买入持有</th><th>差异</th></tr>'+
 '<tr><td>区间总收益</td><td>'+sgn(M.total_return,'%')+'</td><td>'+sgn(M.benchmark_return,'%')+'</td><td>'+sgn(M.excess,'pp')+'</td></tr>'+
 '<tr><td>最大回撤</td><td>'+M.max_drawdown+'%</td><td>'+M.benchmark_mdd+'%</td><td>'+(M.benchmark_mdd-M.max_drawdown>0?'低 '+(M.benchmark_mdd-M.max_drawdown).toFixed(2):'高 '+(M.max_drawdown-M.benchmark_mdd).toFixed(2))+'pp</td></tr>'+
 '<tr><td>在场时间占比</td><td>'+M.exposure+'%</td><td>100%</td><td>'+(100-M.exposure).toFixed(1)+'pp 空仓</td></tr>'+
 '<tr><td>年化（252日）</td><td>'+sgn(M.cagr,'%')+'</td><td>—</td><td>—</td></tr>'+
 '<tr><td>单笔均值 / 中位数</td><td>'+sgn(M.avg_trade,'%')+' / '+sgn(M.median_trade,'%')+'</td><td>—</td><td>最好 '+M.best_trade+'% / 最差 '+M.worst_trade+'%</td></tr>';
let q='<tr><th>均线组合</th><th>成交</th><th>回合</th><th>胜率</th><th>总收益</th><th>超额</th><th>回撤</th><th>在场</th></tr>';
R.sensitivity.forEach(x=>{q+='<tr'+(x.fast===5&&x.slow===72&&x.exec_mode==='close'?' style="background:#f0f4ff"':'')+'><td>MA'+x.fast+'×MA'+x.slow+'</td><td>'+(x.exec_mode==='close'?'当日收':'次开')+'</td><td>'+x.n_trades+'</td><td>'+x.win_rate+'%</td><td>'+sgn(x.total_return,'%')+'</td><td>'+sgn(x.excess,'pp')+'</td><td>'+x.max_drawdown+'%</td><td>'+x.exposure+'%</td></tr>'});
document.getElementById('st').innerHTML=q;
const FW=R.signal_forward;
let f='<tr><th>信号后 N 日</th><th>金叉上涨命中</th><th>金叉平均涨跌</th><th>死叉下跌命中</th><th>死叉平均涨跌</th></tr>';
FW.forEach(x=>{f+='<tr><td>'+x.n+' 日</td><td>'+x['金叉'].hit+'/'+x['金叉'].n+' = '+x['金叉'].rate+'%</td><td>'+sgn(x['金叉'].avg,'%')+'</td><td>'+x['死叉'].hit+'/'+x['死叉'].n+' = '+x['死叉'].rate+'%</td><td>'+sgn(x['死叉'].avg,'%')+'</td></tr>'});
document.getElementById('fw').innerHTML=f;
function pp(x){return (x>0?'+':'')+x.toFixed(1)}
const f10=FW.find(x=>x.n===10)['金叉'].rate, f20=FW.find(x=>x.n===20)['金叉'].rate,
      f60=FW.find(x=>x.n===60)['金叉'].rate, d60=FW.find(x=>x.n===60)['死叉'].rate;
const nx=R.sensitivity.find(x=>x.fast===5&&x.slow===72&&x.exec_mode==='nextopen').total_return;
document.getElementById('concl').innerHTML=
 '<p><b>数据与预判相反：这不是「高胜率」策略。</b>'+M.n_trades+' 个完整回合只有 '+M.n_wins+' 笔盈利，胜率 '+M.win_rate+'%，低于抛硬币；单笔期望 '+M.expectancy+'%，三年总收益 '+M.total_return+'%。相对买入持有 '+M.benchmark_return+'% 只赢 '+M.excess+'pp，靠 '+M.exposure+'% 的空仓时间把最大回撤从 '+M.benchmark_mdd+'% 压到 '+M.max_drawdown+'%，而非择时创造正收益。</p>'+
 '<p><b>「胜率高」的直觉来自短线窗口：</b>金叉后 10 日上涨命中率 '+f10+'%，20 日降到 '+f20+'%、60 日 '+f60+'%；策略平均持有 '+M.avg_hold_days+' 个交易日，恰好落在信号优势消失的区间。死叉后 60 日下跌命中率 '+d60+'%，方向识别不算差，但死叉确认太晚、出场时已回吐一段。</p>'+
 '<p><b>盈亏结构：</b>均盈 +'+M.avg_win+'%、均亏 '+M.avg_loss+'%，盈亏比 '+M.payoff_ratio+' 看着不错，但 '+M.win_rate+'% 胜率撑不起来——期望为负。分年相对基准：2024 '+pp(Y['2024'].strategy_year-Y['2024'].benchmark_year)+'pp、2025 '+pp(Y['2025'].strategy_year-Y['2025'].benchmark_year)+'pp、2026 '+pp(Y['2026'].strategy_year-Y['2026'].benchmark_year)+'pp，优势不稳定。</p>'+
 '<p><b>口径风险：</b>参数一换结论就跳（见上表）；当日收盘成交已理想化，次日开盘成交从 '+M.total_return+'% 恶化到 '+nx+'%。三年仅 '+M.n_trades+' 笔样本，无统计显著性，不足以断言该策略长期有效或无效。</p>';
</script></body></html>"""


def main():
    bars = json.loads(SRC.read_text(encoding="utf-8"))["rows"]
    main_res = backtest(bars, 5, 72)
    sens = []
    for fast, slow in ((5, 72), (5, 12), (12, 72), (5, 60), (10, 72), (5, 30)):
        r = backtest(bars, fast, slow)
        sens.append({k: r["metrics"][k] for k in (
            "fast", "slow", "exec_mode", "n_trades", "win_rate", "total_return",
            "excess", "max_drawdown", "exposure")})
        r2 = backtest(bars, fast, slow, exec_mode="nextopen")
        sens.append({k: r2["metrics"][k] for k in (
            "fast", "slow", "exec_mode", "n_trades", "win_rate", "total_return",
            "excess", "max_drawdown", "exposure")})

    data = {
        "meta": {"source": "新浪财经 getKLineData scale=240 日K（不复权 OHLCV）",
                 "symbol": "sh600309", "n_bars": len(bars),
                 "first": bars[0]["date"], "last": bars[-1]["date"],
                 "start": START, "cost_single": COST,
                 "note": "金叉收盘入场/死叉收盘出场；只做多；不复权不含分红；非买卖建议 R1/R5/R6"},
        "metrics": main_res["metrics"], "trades": main_res["trades"],
        "yearly": yearly(main_res), "signal_forward": signal_forward(bars),
        "sensitivity": sens, "curve": main_res["curve"],
    }
    OUT_DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    html = HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    OUT_HTML.write_text(html, encoding="utf-8")
    m = main_res["metrics"]
    print(f"written: {OUT_DATA} / {OUT_HTML}")
    print(f"回合={m['n_trades']} 胜率={m['win_rate']}% 总收益={m['total_return']}% "
          f"基准={m['benchmark_return']}% 超额={m['excess']}pp 回撤={m['max_drawdown']}% 在场={m['exposure']}%")
    for t in main_res["trades"]:
        print(f"  {t['entry_date']} {t['entry_price']} -> {t['exit_date']} {t['exit_price']} "
              f"{t['hold_days']}日 {t['ret_pct']:+.2f}%")
    for x in sens:
        print(f"  MA{x['fast']}x{x['slow']} {x['exec_mode']:8s} n={x['n_trades']:2d} "
              f"win={x['win_rate']}% ret={x['total_return']}% excess={x['excess']}pp")


if __name__ == "__main__":
    main()
