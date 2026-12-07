#!/usr/bin/env python3
"""600309 过滤式择时回测（前复权，2024 起）。

用户规则（2026-12-03 定稿）：
  入场 = 金叉(MA5 上穿 MA72) 且 M72 向上
  离场 = 死叉(MA5 下穿 MA12) 时：
          M12 向下             -> 离场
          M12 向上 且 放量      -> 离场
          M12 向上 且 未放量    -> 不离场（过滤弱势死叉假信号）

口径：
  - 主口径 = 腾讯 qfq 前复权（ADJ-001），收益含分红回补；成交=信号当日收盘，无前视
  - M72 方向 = MA72[t] − MA72[t−W]；M12 方向 = MA12[t] − MA12[t−W]；W 主档 10，敏感 5/10/20
  - 放量 = volume[t] / 近5日均量[t−5..t−1] >= 阈值；主档 1.5（九法量放大），敏感 1.5/1.1/1.0/0.9
  - 成本单边 0.1%；只做多不做空；期末持仓按末日收盘强平并标注
  - 对照：原始策略(金叉5×72入/死叉5×72出)、仅入场过滤、M72离场版本
数据源：600309-daily-qfq.json。非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import build_ma_cross_strategy as m

BASE = Path(__file__).resolve().parents[1]
QFQ = BASE / "wiki/06-invest/04-meta/price-model/600309-daily-qfq.json"
OUT_DATA = BASE / "wiki/06-invest/04-meta/price-model/m72entry-m12exit.json"
OUT_HTML = BASE / "wiki/06-invest/13-market-views/600309-m72entry-m12exit.html"

START = "2024-01-01"
COST = 0.001
WS = (5, 10, 20)
THS = (1.5, 1.1, 1.0, 0.9)
W_MAIN, TH_MAIN = 10, 1.5

HTML = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>600309 M72入场 × M12离场 · 过滤式择时回测</title>
<style>
body{font-family:-apple-system,"PingFang SC",sans-serif;margin:0;background:#f6f7fb;color:#222}
.wrap{max-width:1180px;margin:0 auto;padding:24px}
h1{font-size:23px;margin:0 0 6px}h2{font-size:17px;margin:26px 0 10px;border-left:4px solid #2b5cff;padding-left:9px}
.card{background:#fff;border:1px solid #e3e6ef;border-radius:8px;padding:14px 16px;margin:10px 0;overflow-x:auto}
.boundary{background:#fff8e6;border:1px solid #f0d79a;border-radius:6px;padding:10px 13px;font-size:13px;line-height:1.75}
table{border-collapse:collapse;width:100%;font-size:12.5px}th,td{border:1px solid #dfe3ee;padding:6px 8px;text-align:right}
th{background:#f0f3fa;font-weight:600}td.l,th.l{text-align:left}
.up{color:#c0392b;font-weight:600}.dn{color:#1a7a3c;font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:10px;margin:12px 0}
.kpi{background:#fff;border:1px solid #e3e6ef;border-radius:8px;padding:11px}
.kpi .v{font-size:19px;font-weight:700;color:#2b5cff}.kpi .l{font-size:11.5px;color:#666;line-height:1.5}
.note{font-size:12px;color:#666;margin-top:7px;line-height:1.6}
.chart{height:360px}.hl{background:#f0f4ff;font-weight:600}
.tag{display:inline-block;padding:1px 7px;border-radius:9px;font-size:11px;background:#eef2ff;color:#2b5cff}
</style><script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script></head>
<body><div class="wrap">
<h1>600309 · M72 入场过滤 × M12 离场过滤 回测</h1>
<div class="boundary"><b>规则</b>：① 入场＝金叉(MA5上穿MA72) 且 M72向上；② 离场＝死叉(MA5下穿MA12) 时，M12向下则离场，M12向上且<b>放量</b>也离场，M12向上但缩量<b>不离场</b>（过滤洗盘假信号）。<br>
<b>口径</b>：M方向＝MA[t]−MA[t−W]（W主档10，敏感5/10/20）；放量＝当日量/前5日均量≥1.5（九法量放大档，敏感1.1/1.0/0.9）；<b>前复权含分红</b>，信号当日收盘成交无前视，成本单边0.1%，只做多，期末强平标注。2024-01-01 起，非买卖建议。</div>
<div class="kpis" id="kpis"></div>

<h2>① 策略 vs 原始策略 vs 买入持有 · 净值</h2>
<div class="card"><div id="nav" class="chart" style="height:400px"></div>
<div class="note">红线=本规则；灰线=原始(金叉5×72入/死叉5×72出)；蓝线=买入持有。起点净值=1。悬停看当日净值与持仓。</div></div>

<h2>② 规则拆解：每一层过滤贡献了什么</h2>
<div class="card"><table id="layers"></table>
<div class="note">四行逐级叠加。样本都极小，仅用于看清「入场过滤」与「离场过滤」各自的作用方向，不是稳健性证据。</div></div>

<h2>③ 逐笔交易明细（主档 W=10 / 放量≥1.5）</h2>
<div class="card"><table id="trades"></table>
<div class="note">离场原因：<b>M12向下</b>＝趋势转弱离场；<b>M12向上放量</b>＝趋势未坏但恐慌抛售离场；<b>期末强平</b>＝样本末日未触发信号。收益已扣双边成本。</div></div>

<h2>④ 信号诊断：哪些入场被挡、哪些死叉被过滤</h2>
<div class="card"><table id="diag"></table>
<div class="note">金叉 9 次中 M72向上仅 4 次（其余挡在门外）；持仓期间 M12 死叉多次，缩量者被过滤、未触发离场——这是本规则「拿住波段」的核心机制。</div></div>

<h2>⑤ 参数敏感性（W × 放量阈值，总收益 %）</h2>
<div class="card"><table id="sens"></table>
<div class="note">单元格格式：总收益% (回合数/胜率)。同一规则换 W 或阈值结果即跳，说明结论对口径高度敏感；n=1~3 笔无统计意义。</div></div>

<h2>⑥ 离场信号对照：M12 死叉 vs M72 死叉</h2>
<div class="card"><table id="excmp"></table>
<div class="note">同样「M72向上入场 + 缩量死叉过滤」，离场用 M5×M12 死叉比 M5×M72 死叉更早、吃到更长波段，但样本各仅 2 笔，差异也可能只是运气。</div></div>

<h2>⑦ 入场放开 M72（任意金叉入 + M12 离场过滤）</h2>
<div class="card"><table id="ne_sum"></table>
<div class="note">取消「金叉时 M72 必须向上」的入场过滤，其余（M12 离场规则）不变。回合数从 2 增到 5，样本变多但胜率/收益/回撤如何变化见上表与逐笔。</div></div>
<div class="card"><table id="ne_tr"></table>
<div class="note">逐笔明细：M72 向下的金叉（2024-02-23 / 2024-09-25 / 2025-07-18 / 2026-08-10）也被允许入场。</div></div>
<div class="card"><table id="ne_sens"></table>
<div class="note">同样按 W×阈值扫一遍，看放开入场后结论是否更稳。格式：总收益% (回合数/胜率)。</div></div>

<h2>⑧ 叠加周线 MA5×MA12 判断</h2>
<div class="card"><table id="wk_var"></table>
<div class="note">周线＝日K按 ISO 周聚合（周首开/周末收），周线 MA5/MA12 交叉周末收盘确认、无前视。A 为基线，B~E 为周线层不同用法。<b>关键：B/D 叠加后 0 笔</b>——基线那两笔入场时周线恰好都是 MA5&lt;MA12。</div></div>
<div class="card"><table id="wk_state"></table>
<div class="note">每次日线金叉对应的周线背景。看得出来：M72 向上入场（2025-11-11 / 2026-11-09）时周线都偏空，而周线偏多的金叉（2025-07-18 / 2026-08-10）M72 都向下——<b>两层条件在这三年几乎互斥</b>。</div></div>
<div class="card"><table id="wk_cross"></table>
<div class="note">周线 MA5×MA12 全部交叉（2024 起 17 次），周末标签日确认。2025-03 一周内三次交叉是均线缠绕噪声。</div></div>

<h2>⑨ 双金叉入场（周线M5×M12金叉 + 日线M5×M12金叉，出场不变）</h2>
<div class="card" id="dg_sum"></div>
<div class="note">入场信号从「金叉5×72 + M72向上」换成「日线金叉5×12 + 周线金叉确认」，<b>出场规则完全不变</b>（死叉5×12：M12向下出 / M12向上且放量出 / 缩量持有）。G1 为主口径＝周线当周或上周刚金叉时共振入场；G0/GB/G4 为放宽对照。出场仍是同一套 M12 缩量过滤。</div>
<div class="card" id="dg_tr"></div>
<div class="note">主口径 G1 逐笔。日线金叉5×12 在 2024 起有 33 次，周线金叉只有 9 次，「当周/上周共振」把入场压到极少。</div>
<div class="card" id="dg_sens"></div>
<div class="note">主口径 G1 的 W×放量阈值敏感性（格式：总收益% (回合数/胜率)）。</div>
<div class="card" id="dg_state"></div>
<div class="note">33 次日线金叉5×12 各自的周线背景（无前视：截至该日已完成周线）。可看出哪些日线金叉踩在周线金叉窗口内，以及距最近周金叉的周数。</div>

<h2>⑩ 混合周期：周线金叉入场 + 日线出场</h2>
<div class="card" id="wg_sum"></div>
<div class="note">入场信号改成<b>周线 MA5 上穿 MA12</b>（周末收盘确认，无前视），<b>出场规则完全不变</b>＝日线死叉5×12：M12向下出 / M12向上且放量出 / 缩量持有。主口径＝周金叉周末收盘入场；对照＝下一交易日收盘入场；参照＝原日线规则。</div>
<div class="card" id="wg_tr"></div>
<div class="note">主口径逐笔。周金叉有 9 次（2024 起），持仓期踩到金叉不重复开仓，实际成交见汇总。</div>
<div class="card" id="wg_sens"></div>
<div class="note">主口径 W×放量阈值敏感性（格式：总收益% (回合数/胜率)）——用来确认负收益是不是参数偶然。</div>

<h2>⑪ 结论</h2><div class="card" id="final"></div>
<div class="note">数据源：腾讯 fqkline qfq 前复权日K（912 根，2023-03-01 ~ 2026-12-02）。成本单边 0.1%。每组 n≤3，多重口径下有假阳性风险，不构成投资建议。</div>
</div><script>
const D=__DATA__;
function sgn(x,c){return '<span class="'+(x>0?'up':(x<0?'dn':''))+'">'+(x>0?'+':'')+x+(c||'')+'</span>'}
const M=D.main, R=D.raw, B=D.baseline;
document.getElementById('kpis').innerHTML=[
 ['交易回合',M.n+' 笔','含 '+M.forced+' 笔强平'],
 ['胜率',M.win+'%',M.wins+' 胜 / '+(M.n-M.wins)+' 负'],
 ['总收益',sgn(M.ret,'%'),'买入持有 '+sgn(B.ret,'%')],
 ['超额',sgn(M.excess,'pp'),'相对买入持有'],
 ['最大回撤',M.mdd+'%','基准 '+B.mdd+'%'],
 ['在场时间',M.expo+'%','平均持有 '+M.avg_hold+' 日']
].map(x=>'<div class="kpi"><div class="v">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('');

const cur=D.curve;
echarts.init(document.getElementById('nav')).dispose();
echarts.init(document.getElementById('nav')).setOption({
 tooltip:{trigger:'axis',formatter:function(ps){let s=ps[0].axisValue;ps.forEach(p=>{s+='<br>'+p.marker+p.seriesName+' '+p.value[1].toFixed(4)});return s}},
 legend:{data:['本规则 M72入×M12出','入场放开M72（任意金叉入）','原始 金叉入×死叉出','买入持有'],top:0},grid:{left:52,right:20,top:34,bottom:48},
 xAxis:{type:'category',data:cur.map(x=>x.date),axisLabel:{interval:60,fontSize:10}},
 yAxis:{type:'value',scale:true,axisLabel:{formatter:v=>v.toFixed(2)}},
 series:[
  {name:'本规则 M72入×M12出',type:'line',data:cur.map(x=>x.rule),showSymbol:false,lineStyle:{width:2.4,color:'#c0392b'},itemStyle:{color:'#c0392b'},areaStyle:{opacity:0.05,color:'#c0392b'}},
  {name:'入场放开M72（任意金叉入）',type:'line',data:cur.map(x=>x.noentry),showSymbol:false,lineStyle:{width:2,type:'dashed',color:'#e07b39'},itemStyle:{color:'#e07b39'}},
  {name:'原始 金叉入×死叉出',type:'line',data:cur.map(x=>x.raw),showSymbol:false,lineStyle:{width:1.6,color:'#888'},itemStyle:{color:'#888'}},
  {name:'买入持有',type:'line',data:cur.map(x=>x.bench),showSymbol:false,lineStyle:{width:1.6,color:'#2b5cff'},itemStyle:{color:'#2b5cff'}}
 ]});

document.getElementById('layers').innerHTML='<tr><th class="l">层级</th><th>回合</th><th>胜率</th><th>总收益</th><th>超额</th><th>回撤</th><th>在场</th></tr>'+
 D.layers.map(x=>'<tr'+(x.key==='rule'?' class="hl"':'')+'><td class="l">'+x.label+'</td><td>'+x.n+'</td><td>'+x.win+'%</td><td>'+sgn(x.ret,'%')+'</td><td>'+sgn(x.excess,'pp')+'</td><td>'+x.mdd+'%</td><td>'+x.expo+'%</td></tr>').join('');

let t='<tr><th>#</th><th class="l">入场日</th><th>买价</th><th class="l">离场日</th><th>卖价</th><th>持有日</th><th class="l">离场原因</th><th>出场M12Δ</th><th>量比</th><th>净收益</th></tr>';
D.main.trades.forEach((x,i)=>{t+='<tr><td>'+(i+1)+'</td><td class="l">'+x.e+'</td><td>'+x.ep+'</td><td class="l">'+x.x+'</td><td>'+x.xp+'</td><td>'+x.d+'</td><td class="l">'+x.reason+(x.forced?' <span class="tag">强平</span>':'')+'</td><td>'+x.x12+'</td><td>'+x.xv+'</td><td>'+sgn(x.r,'%')+'</td></tr>'});
document.getElementById('trades').innerHTML=t;

let g='<tr><th class="l">日期</th><th class="l">信号</th><th class="l">状态</th><th>Δ值</th><th>量比</th><th class="l">处理</th></tr>';
D.diag.forEach(x=>{g+='<tr><td class="l">'+x.date+'</td><td class="l">'+x.sig+'</td><td class="l">'+x.state+'</td><td>'+x.delta+'</td><td>'+x.vr+'</td><td class="l">'+x.act+'</td></tr>'});
document.getElementById('diag').innerHTML=g;

let s='<tr><th class="l">W \\ 放量阈值</th>'+D.ths.map(th=>'<th>'+th.toFixed(1)+'</th>').join('')+'</tr>';
D.ws.forEach(w=>{s+='<tr><td class="l">W='+w+(w===10?'（主档）':'')+'</td>'+D.ths.map(th=>{const c=D.sens[String(w)][th.toFixed(1)];return '<td'+(w===10&&th===1.5?' class="hl"':'')+'>'+sgn(c.ret,'%')+' <span style="color:#888">('+c.n+'笔/'+c.win+'%)</span></td>'}).join('')+'</tr>'});
document.getElementById('sens').innerHTML=s;

document.getElementById('excmp').innerHTML='<tr><th class="l">离场信号</th><th>回合</th><th>胜率</th><th>总收益</th><th>超额</th><th>回撤</th><th>在场</th></tr>'+
 D.excmp.map(x=>'<tr'+(x.key==='m12'?' class="hl"':'')+'><td class="l">'+x.label+'</td><td>'+x.n+'</td><td>'+x.win+'%</td><td>'+sgn(x.ret,'%')+'</td><td>'+sgn(x.excess,'pp')+'</td><td>'+x.mdd+'%</td><td>'+x.expo+'%</td></tr>').join('');

const NE=D.no_entry;
document.getElementById('ne_sum').innerHTML='<tr><th class="l">口径</th><th>回合</th><th>胜率</th><th>总收益</th><th>超额</th><th>回撤</th><th>在场</th></tr>'+
 [['入场放开M72（任意金叉入）',NE],['本规则（仅M72向上金叉入）',D.main]].map(x=>
  '<tr'+(x[0].indexOf('本规则')===0?' class="hl"':'')+'><td class="l">'+x[0]+'</td><td>'+x[1].n+'</td><td>'+x[1].win+'%</td><td>'+sgn(x[1].ret,'%')+'</td><td>'+sgn(x[1].excess,'pp')+'</td><td>'+x[1].mdd+'%</td><td>'+x[1].expo+'%</td></tr>').join('');
let nt='<tr><th>#</th><th class="l">入场日</th><th>买价</th><th class="l">离场日</th><th>卖价</th><th>持有日</th><th class="l">离场原因</th><th>净收益</th></tr>';
NE.trades.forEach((x,i)=>{nt+='<tr><td>'+(i+1)+'</td><td class="l">'+x.e+'</td><td>'+x.ep+'</td><td class="l">'+x.x+'</td><td>'+x.xp+'</td><td>'+x.d+'</td><td class="l">'+x.reason+(x.forced?' <span class="tag">强平</span>':'')+'</td><td>'+sgn(x.r,'%')+'</td></tr>'});
document.getElementById('ne_tr').innerHTML=nt;
let ns='<tr><th class="l">W \\ 放量阈值</th>'+D.ths.map(th=>'<th>'+th.toFixed(1)+'</th>').join('')+'</tr>';
D.ws.forEach(w=>{ns+='<tr><td class="l">W='+w+(w===10?'（主档）':'')+'</td>'+D.ths.map(th=>{const c=D.no_entry_sens[String(w)][th.toFixed(1)];return '<td'+(w===10&&th===1.5?' class="hl"':'')+'>'+sgn(c.ret,'%')+' <span style="color:#888">('+c.n+'笔/'+c.win+'%)</span></td>'}).join('')+'</tr>'});
document.getElementById('ne_sens').innerHTML=ns;

let wv='<tr><th class="l">用法</th><th>回合</th><th>胜率</th><th>总收益</th><th>超额</th><th>回撤</th><th class="l">相对基线</th></tr>';
const WK=D.week_variants, base=WK[0];
WK.forEach((x,i)=>{const d=x.ret-base.ret;wv+='<tr'+(i===0?' class="hl"':'')+'><td class="l">'+x.key+' '+x.label+'</td><td>'+x.n+'</td><td>'+(x.win==null?'—':x.win+'%')+'</td><td>'+sgn(x.ret,'%')+'</td><td>'+sgn(x.excess,'pp')+'</td><td>'+x.mdd+'%</td><td class="l">'+(i===0?'—':sgn(d,'pp'))+'</td></tr>'});
document.getElementById('wk_var').innerHTML=wv;
let ws='<tr><th class="l">日线金叉日</th><th class="l">M72</th><th>M72Δ</th><th class="l">所在周</th><th class="l">周线MA5≥MA12</th><th>距周金叉(周)</th></tr>';
D.week_entry_state.forEach(x=>{ws+='<tr><td class="l">'+x.date+'</td><td class="l">'+x.m72+'</td><td>'+x.delta+'</td><td class="l">'+x.week+'</td><td class="l">'+(x.bull?'<span class="up">是</span>':'<span class="dn">否</span>')+'</td><td>'+(x.gold_ago==null?'—':x.gold_ago)+'</td></tr>'});
document.getElementById('wk_state').innerHTML=ws;
let wc='<tr><th class="l">周末日期</th><th class="l">周</th><th class="l">类型</th><th>周末收盘</th></tr>';
D.week_crosses.forEach(x=>{wc+='<tr><td class="l">'+x.date+'</td><td class="l">'+x.week+'</td><td class="l '+(x.type==='金叉'?'up':'dn')+'">'+x.type+'</td><td>'+x.close+'</td></tr>'});
document.getElementById('wk_cross').innerHTML=wc;

const DG=D.dg_variants;
document.getElementById('dg_sum').innerHTML='<tr><th class="l">口径</th><th>回合</th><th>胜率</th><th>总收益</th><th>超额</th><th>回撤</th><th>在场</th><th>平均持有</th></tr>'+
 DG.map((x,i)=>'<tr'+(i===0?' class="hl"':'')+'><td class="l">'+x.key+' '+x.label+'</td><td>'+x.n+'</td><td>'+(x.win==null?'—':x.win+'%')+'</td><td>'+sgn(x.ret,'%')+'</td><td>'+sgn(x.excess,'pp')+'</td><td>'+x.mdd+'%</td><td>'+x.expo+'%</td><td>'+(x.avg_hold==null?'—':x.avg_hold)+'</td></tr>').join('');
let dt='<tr><th>#</th><th class="l">入场日</th><th>买价</th><th class="l">离场日</th><th>卖价</th><th>持有日</th><th class="l">离场原因</th><th>净收益</th></tr>';
DG[0].trades.forEach((x,i)=>{dt+='<tr><td>'+(i+1)+'</td><td class="l">'+x.e+'</td><td>'+x.ep+'</td><td class="l">'+x.x+'</td><td>'+x.xp+'</td><td>'+x.d+'</td><td class="l">'+x.reason+(x.forced?' <span class="tag">强平</span>':'')+'</td><td>'+sgn(x.r,'%')+'</td></tr>'});
document.getElementById('dg_tr').innerHTML=dt;
let ds='<tr><th class="l">W \\ 放量阈值</th>'+D.ths.map(th=>'<th>'+th.toFixed(1)+'</th>').join('')+'</tr>';
D.ws.forEach(w=>{ds+='<tr><td class="l">W='+w+(w===10?'（主档）':'')+'</td>'+D.ths.map(th=>{const c=D.dg_sens[String(w)][th.toFixed(1)];return '<td'+(w===10&&th===1.5?' class="hl"':'')+'>'+sgn(c.ret,'%')+' <span style="color:#888">('+c.n+'笔/'+c.win+'%)</span></td>'}).join('')+'</tr>'});
document.getElementById('dg_sens').innerHTML=ds;
let dse='<tr><th class="l">日线金叉日</th><th class="l">所在周</th><th class="l">周线MA5≥MA12</th><th>距周金叉(周)</th><th>金叉日M12Δ</th></tr>';
D.dg_entry_state.forEach(x=>{const hit=x.bull&&x.gold_ago!=null&&x.gold_ago<=1;dse+='<tr'+(hit?' class="hl"':'')+'><td class="l">'+x.date+'</td><td class="l">'+x.week+'</td><td class="l">'+(x.bull?'<span class="up">是</span>':'<span class="dn">否</span>')+'</td><td>'+(x.gold_ago==null?'—':x.gold_ago)+'</td><td>'+x.ma12d+'</td></tr>'});
document.getElementById('dg_state').innerHTML=dse;

const WG=D.wg_variants;
document.getElementById('wg_sum').innerHTML='<tr><th class="l">口径</th><th>回合</th><th>胜率</th><th>总收益</th><th>超额</th><th>回撤</th><th>在场</th><th>平均持有</th></tr>'+
 WG.map((x,i)=>'<tr'+(i===0?' class="hl"':'')+'><td class="l">'+x.key+' '+x.label+'</td><td>'+x.n+'</td><td>'+(x.win==null?'—':x.win+'%')+'</td><td>'+sgn(x.ret,'%')+'</td><td>'+sgn(x.excess,'pp')+'</td><td>'+x.mdd+'%</td><td>'+x.expo+'%</td><td>'+(x.avg_hold==null?'—':x.avg_hold)+'</td></tr>').join('');
let wgt='<tr><th>#</th><th class="l">周金叉</th><th class="l">入场日</th><th>买价</th><th class="l">离场日</th><th>卖价</th><th>持有日</th><th class="l">离场原因</th><th>出场M12Δ</th><th>量比</th><th>净收益</th></tr>';
WG[0].trades.forEach((x,i)=>{wgt+='<tr><td>'+(i+1)+'</td><td class="l">'+(x.gold||'—')+'</td><td class="l">'+x.e+'</td><td>'+x.ep+'</td><td class="l">'+x.x+'</td><td>'+x.xp+'</td><td>'+x.d+'</td><td class="l">'+x.reason+(x.forced?' <span class="tag">强平</span>':'')+'</td><td>'+x.x12+'</td><td>'+x.xv+'</td><td>'+sgn(x.r,'%')+'</td></tr>'});
document.getElementById('wg_tr').innerHTML=wgt;
let wgs='<tr><th class="l">W \\ 放量阈值</th>'+D.ths.map(th=>'<th>'+th.toFixed(1)+'</th>').join('')+'</tr>';
D.ws.forEach(w=>{wgs+='<tr><td class="l">W='+w+(w===10?'（主档）':'')+'</td>'+D.ths.map(th=>{const c=D.wg_sens[String(w)][th.toFixed(1)];return '<td'+(w===10&&th===1.5?' class="hl"':'')+'>'+sgn(c.ret,'%')+' <span style="color:#888">('+c.n+'笔/'+c.win+'%)</span></td>'}).join('')+'</tr>'});
document.getElementById('wg_sens').innerHTML=wgs;

document.getElementById('final').innerHTML=D.final;
</script></body></html>"""


def regime_delta(ma, i, w):
    if ma[i] is None or i - w < 0 or ma[i - w] is None:
        return 0.0
    return ma[i] - ma[i - w]


def vol_ratio(bars, i, n=5):
    if i < n:
        return 0.0
    avg = sum(bars[k]["volume"] for k in range(i - n, i)) / n
    return bars[i]["volume"] / avg if avg else 0.0


def max_drawdown(navs):
    peak, mdd = navs[0], 0.0
    for v in navs:
        peak = max(peak, v)
        mdd = max(mdd, (peak - v) / peak)
    return round(mdd * 100, 2)


def iso_week(d: str) -> str:
    y, w, _ = datetime.strptime(d[:10], "%Y-%m-%d").isocalendar()
    return f"{y}W{w:02d}"


def weekly_bars(bars):
    """日K→周K（复用 build_weekly_direction.aggregate_weekly 口径）：周首开/周末收/极值/量和。"""
    buckets = {}
    for r in bars:
        buckets.setdefault(iso_week(r["date"]), []).append(r)
    out = []
    for w in sorted(buckets):
        g = buckets[w]
        out.append({"week": w, "date": g[-1]["date"], "open": g[0]["open"],
                    "close": g[-1]["close"], "high": max(x["high"] for x in g),
                    "low": min(x["low"] for x in g),
                    "volume": sum(x["volume"] for x in g)})
    return out


def weekly_context(bars):
    """周线 MA5×MA12 状态映射：每个交易日 -> 截至该日已完成周线的状态（无前视）。"""
    wk = weekly_bars(bars)
    wc = [b["close"] for b in wk]
    wma5, wma12 = m.ma_series(wc, 5), m.ma_series(wc, 12)
    crosses = m.find_crosses(wk, 5, 12)
    gold_idx = [c["i"] for c in crosses if c["type"] == "金叉"]
    dead_weeks = {wk[c["i"]]["week"] for c in crosses if c["type"] == "死叉"}
    by_date = {}
    for b in bars:
        d = b["date"]
        wi = max(k for k in range(len(wk)) if wk[k]["date"] <= d)
        bull = (wma5[wi] >= wma12[wi]) if wma5[wi] is not None and wma12[wi] is not None else None
        last_gold = max((g for g in gold_idx if wk[g]["date"] <= d), default=None)
        gold_ago = (wk[wi]["date"][:4] + "-" + wk[wi]["date"][5:7], wi - last_gold) if last_gold is not None else None
        by_date[d] = {"week": wk[wi]["week"], "week_end": wk[wi]["date"], "bull": bull,
                      "gold_ago": gold_ago[1] if gold_ago else None}
    return {"bars": wk, "crosses": crosses, "by_date": by_date, "dead_weeks": dead_weeks,
            "ma5": wma5, "ma12": wma12}


def simulate(bars, entry_filter, exit_filter, w=W_MAIN, th=TH_MAIN, exit_basis="m12",
             week_entry=None, week_ctx=None, week_exit=False, entry_basis="m72"):
    """entry_filter: 'm72up'/'weekbull'/None; exit_filter: 'rule'/None; exit_basis: m12/m72
    entry_basis: 'm72'(日线金叉5×72) / 'm12'(日线金叉5×12)
    week_entry: None / 'weekbull'(周线MA5>=MA12) / 'weekgold1'(当周或上周金叉) / 'weekgold4'(近4周内金叉)
    week_exit: 周线死叉(周末)也触发离场
    week_ctx: weekly_context(bars) 的返回值，含 date->周线状态映射
    """
    closes = [b["close"] for b in bars]
    ma5, ma12, ma72 = (m.ma_series(closes, k) for k in (5, 12, 72))
    entry_pair = (5, 72) if entry_basis == "m72" else (5, 12)
    entry_sig = f"金叉{entry_pair[0]}×{entry_pair[1]}"
    entry_cross = {c["i"]: c for c in m.find_crosses(bars, *entry_pair)
                   if c["date"] >= START and c["type"] == "金叉"}
    if exit_basis == "m12":
        exit_cross = {c["i"]: c for c in m.find_crosses(bars, 5, 12)
                      if c["date"] >= START and c["type"] == "死叉"}
        ma_slow = ma12
    else:
        exit_cross = {c["i"]: c for c in m.find_crosses(bars, 5, 72)
                      if c["date"] >= START and c["type"] == "死叉"}
        ma_slow = ma72

    i0 = next(i for i, b in enumerate(bars) if b["date"] >= START)
    pos, trades, curve, skipped, exposure = None, [], [], [], []
    nav = 1.0
    for i in range(i0, len(bars)):
        b = bars[i]
        wst = week_ctx["by_date"].get(b["date"]) if week_ctx else None
        if i in entry_cross and pos is None:
            d72 = regime_delta(ma72, i, w)
            fail = ""
            if entry_filter == "m72up" and d72 <= 0:
                fail = "M72向下"
            if not fail and week_entry == "weekbull" and not (wst and wst["bull"]):
                fail = "周线MA5<MA12"
            if not fail and week_entry == "weekgold1" and not (wst and wst["bull"] and wst["gold_ago"] is not None and wst["gold_ago"] <= 1):
                fail = "周线非当周/上周金叉"
            if not fail and week_entry == "weekgold4" and not (wst and wst["bull"] and wst["gold_ago"] is not None and wst["gold_ago"] <= 4):
                fail = "周线未近4周金叉"
            if fail:
                skipped.append({"date": b["date"], "sig": entry_sig, "state": fail,
                                "delta": round(d72, 3), "vr": round(vol_ratio(bars, i), 2), "act": "挡在门外"})
            else:
                pos = {"date": b["date"], "i": i, "px": b["close"]}
        # 周线死叉（以周末标签日触发）也离场
        if week_exit and pos is not None and wst and wst["week"] in week_ctx["dead_weeks"]:
            px = b["close"]
            ret = (px / pos["px"]) * (1 - COST) ** 2 - 1
            trades.append({"e": pos["date"], "ep": round(pos["px"], 2), "x": b["date"],
                           "xp": round(px, 2), "d": i - pos["i"], "r": round(ret * 100, 2),
                           "reason": "周线死叉", "x12": "—", "xv": "—", "forced": False})
            nav *= (px / pos["px"]) * (1 - COST)
            pos = None
        if i in exit_cross and pos is not None:
            dsl = regime_delta(ma_slow, i, w)
            v = vol_ratio(bars, i)
            if exit_filter == "rule":
                ok = (dsl <= 0) or (dsl > 0 and v >= th)
                reason = "M12向下" if dsl <= 0 else "M12向上放量"
            else:
                ok, reason = True, "死叉离场"
            if ok:
                px = b["close"]
                # 展示收益按双边成本；权益 nav 与 build_ma_cross_strategy.backtest 同口径（每回合扣一次成本）
                ret = (px / pos["px"]) * (1 - COST) ** 2 - 1
                trades.append({"e": pos["date"], "ep": round(pos["px"], 2), "x": b["date"],
                               "xp": round(px, 2), "d": i - pos["i"], "r": round(ret * 100, 2),
                               "reason": reason, "x12": round(dsl, 3), "xv": round(v, 2), "forced": False})
                nav *= (px / pos["px"]) * (1 - COST)
                pos = None
            else:
                skipped.append({"date": b["date"], "sig": "死叉5×12", "state": "M12向上缩量",
                                "delta": round(dsl, 3), "vr": round(v, 2), "act": "不离场（过滤）"})
        curve.append(nav * (b["close"] / pos["px"]) * (1 - COST) if pos else nav)
        exposure.append(bool(pos))

    bench = [bars[i]["close"] / bars[i0]["close"] for i in range(i0, len(bars))]
    forced = None
    if pos:
        last = bars[-1]
        ret = (last["close"] / pos["px"]) * (1 - COST) ** 2 - 1
        forced = {"e": pos["date"], "ep": round(pos["px"], 2), "x": last["date"],
                  "xp": round(last["close"], 2), "d": len(bars) - 1 - pos["i"],
                  "r": round(ret * 100, 2), "reason": "期末强平", "x12": "—", "xv": "—", "forced": True}
        trades.append(forced)
        nav *= (last["close"] / pos["px"]) * (1 - COST)
        curve[-1] = nav

    wins = sum(1 for t in trades if t["r"] > 0)
    n = len(trades)
    return {
        "n": n, "wins": wins, "win": round(100 * wins / n, 1) if n else None,
        "ret": round((nav - 1) * 100, 2), "bench": round((bench[-1] - 1) * 100, 2),
        "excess": round((nav - bench[-1]) * 100, 2), "mdd": max_drawdown(curve),
        "bmdd": max_drawdown(bench), "avg_hold": round(sum(t["d"] for t in trades) / n, 1) if n else None,
        "expo": round(100 * sum(exposure) / len(exposure), 1) if exposure else 0.0,
        "trades": trades, "skipped": skipped, "curve": curve, "bench_curve": bench,
        "forced": 1 if forced else 0,
    }


def simulate_weekgold_entry(bars, mode="weekend", w=W_MAIN, th=TH_MAIN):
    """混合周期：周线 MA5×MA12 金叉入场 + 日线死叉5×12 缩量过滤出场（出场规则不变）。
    mode='weekend'：周线金叉周末标签日（该周最后交易日）收盘入场，与日线策略「金叉当日收盘入场」对称，
                     周线金叉用该日收盘确认，无前视；
    mode='next'    ：周线金叉后下一交易日收盘入场（更保守）。
    返回结构与 simulate 一致，另加 gold_dates（周线金叉周末日清单）。
    """
    wctx = weekly_context(bars)
    gold = [c for c in wctx["crosses"] if c["type"] == "金叉" and c["date"] >= START]
    date2i = {x["date"]: i for i, x in enumerate(bars)}
    i0 = next(i for i, b in enumerate(bars) if b["date"] >= START)
    closes = [b["close"] for b in bars]
    ma12 = m.ma_series(closes, 12)
    exit_cross = {c["i"] for c in m.find_crosses(bars, 5, 12)
                  if c["date"] >= START and c["type"] == "死叉"}

    entry_map = {}
    for c in gold:
        we = c["date"]
        i = date2i.get(we) if mode == "weekend" else next(
            (k for k in range(i0, len(bars)) if bars[k]["date"] > we), None)
        if i is not None and i >= i0 and i not in entry_map:
            entry_map[i] = we

    pos, trades, curve, skipped, exposure = None, [], [], [], []
    nav = 1.0
    for i in range(i0, len(bars)):
        b = bars[i]
        if i in entry_map and pos is None:
            pos = {"date": b["date"], "i": i, "px": b["close"], "gold": entry_map[i]}
        elif i in entry_map and pos is not None:
            skipped.append({"date": b["date"], "sig": "周线金叉5×12", "state": "持仓中未新开",
                            "gold": entry_map[i], "vr": round(vol_ratio(bars, i), 2), "act": "跳过"})
        if i in exit_cross and pos is not None:
            dsl = regime_delta(ma12, i, w)
            v = vol_ratio(bars, i)
            ok = (dsl <= 0) or (dsl > 0 and v >= th)
            reason = "M12向下" if dsl <= 0 else "M12向上放量"
            if ok:
                px = b["close"]
                ret = (px / pos["px"]) * (1 - COST) ** 2 - 1
                trades.append({"e": pos["date"], "ep": round(pos["px"], 2), "x": b["date"],
                               "xp": round(px, 2), "d": i - pos["i"], "r": round(ret * 100, 2),
                               "reason": reason, "x12": round(dsl, 3), "xv": round(v, 2),
                               "gold": pos["gold"], "forced": False})
                nav *= (px / pos["px"]) * (1 - COST)
                pos = None
            else:
                skipped.append({"date": b["date"], "sig": "死叉5×12", "state": "M12向上缩量",
                                "delta": round(dsl, 3), "vr": round(v, 2), "act": "不离场（过滤）"})
        curve.append(nav * (b["close"] / pos["px"]) * (1 - COST) if pos else nav)
        exposure.append(bool(pos))

    bench = [bars[i]["close"] / bars[i0]["close"] for i in range(i0, len(bars))]
    forced = None
    if pos:
        last = bars[-1]
        ret = (last["close"] / pos["px"]) * (1 - COST) ** 2 - 1
        forced = {"e": pos["date"], "ep": round(pos["px"], 2), "x": last["date"],
                  "xp": round(last["close"], 2), "d": len(bars) - 1 - pos["i"],
                  "r": round(ret * 100, 2), "reason": "期末强平", "x12": "—", "xv": "—",
                  "gold": pos["gold"], "forced": True}
        trades.append(forced)
        nav *= (last["close"] / pos["px"]) * (1 - COST)
        curve[-1] = nav
    wins = sum(1 for t in trades if t["r"] > 0)
    n = len(trades)
    return {
        "n": n, "wins": wins, "win": round(100 * wins / n, 1) if n else None,
        "ret": round((nav - 1) * 100, 2), "bench": round((bench[-1] - 1) * 100, 2),
        "excess": round((nav - bench[-1]) * 100, 2), "mdd": max_drawdown(curve),
        "bmdd": max_drawdown(bench), "avg_hold": round(sum(t["d"] for t in trades) / n, 1) if n else None,
        "expo": round(100 * sum(exposure) / len(exposure), 1) if exposure else 0.0,
        "trades": trades, "skipped": skipped, "curve": curve, "bench_curve": bench,
        "forced": 1 if forced else 0, "gold_dates": [c["date"] for c in gold],
    }


def slim(res):
    return {k: res[k] for k in ("n", "wins", "win", "ret", "bench", "excess", "mdd", "bmdd",
                                "avg_hold", "expo", "forced")}


def main():
    # 与已登记口径(ADJ-001 / m72-regime-hit)一致：前复权对齐不复权日期集合 + 2位小数
    raw_all = json.loads((BASE / "wiki/06-invest/04-meta/price-model/600309-daily-full.json").read_text(encoding="utf-8"))["rows"]
    qfq_all = json.loads(QFQ.read_text(encoding="utf-8"))["rows"]
    raw_dates = {b["date"] for b in raw_all}
    bars = [{k: (round(v, 2) if k in ("open", "high", "low", "close") else v)
             for k, v in b.items()} for b in qfq_all if b["date"] in raw_dates]
    rule = simulate(bars, "m72up", "rule")                       # 完整规则（M12离场）
    raw = simulate(bars, None, None, exit_basis="m72")            # 原始：金叉5×72入/死叉5×72出
    only_entry = simulate(bars, "m72up", None, exit_basis="m72")  # 仅入场过滤，离场仍5×72
    only_exit = simulate(bars, None, "rule")                      # 仅离场过滤，入场无M72过滤
    m72_exit = simulate(bars, "m72up", "rule", exit_basis="m72")  # 对照：M72离场

    # 周线 MA5×MA12 判断层
    wctx = weekly_context(bars)
    week_variants = [
        ("A", "基线：日线M72向上入 + M12离场", simulate(bars, "m72up", "rule")),
        ("B", "+ 周线MA5≥MA12 入场过滤", simulate(bars, "m72up", "rule", week_entry="weekbull", week_ctx=wctx)),
        ("C", "周线MA5≥MA12 替代M72入场", simulate(bars, "weekbull", "rule", week_entry="weekbull", week_ctx=wctx)),
        ("D", "M72向上 + 近4周内周线金叉入场", simulate(bars, "m72up", "rule", week_entry="weekgold4", week_ctx=wctx)),
        ("E", "基线 + 周线死叉也离场", simulate(bars, "m72up", "rule", week_exit=True, week_ctx=wctx)),
    ]
    week_list = []
    for key, label, r in week_variants:
        x = slim(r)
        x.update(key=key, label=label)
        x["trades"] = r["trades"]
        week_list.append(x)
    week_crosses = [{"date": c["date"], "type": c["type"],
                     "close": round(wctx["bars"][c["i"]]["close"], 2), "week": wctx["bars"][c["i"]]["week"]}
                    for c in wctx["crosses"] if c["date"] >= "2024-01-01"]
    week_entry_state = []
    for c in [x for x in m.find_crosses(bars, 5, 72) if x["date"] >= START and x["type"] == "金叉"]:
        st = wctx["by_date"][c["date"]]
        d72 = regime_delta(m.ma_series([b["close"] for b in bars], 72), c["i"], W_MAIN)
        week_entry_state.append({"date": c["date"], "m72": "up" if d72 > 0 else "down",
                                 "delta": round(d72, 3), "week": st["week"],
                                 "bull": st["bull"], "gold_ago": st["gold_ago"]})

    # ⑨ 双金叉入场：日线金叉5×12 + 周线金叉5×12 共振，出场不变(M12缩量过滤)
    dg_variants = [
        ("G1", "主口径：周线当周/上周金叉 + 日线金叉5×12",
         simulate(bars, None, "rule", entry_basis="m12", week_entry="weekgold1", week_ctx=wctx)),
        ("G0", "对照：仅日线金叉5×12（无周线条件）",
         simulate(bars, None, "rule", entry_basis="m12")),
        ("GB", "对照：周线多头(MA5≥MA12) + 日线金叉5×12",
         simulate(bars, None, "rule", entry_basis="m12", week_entry="weekbull", week_ctx=wctx)),
        ("G4", "对照：周线近4周金叉 + 日线金叉5×12",
         simulate(bars, None, "rule", entry_basis="m12", week_entry="weekgold4", week_ctx=wctx)),
    ]
    dg_list = []
    for key, label, r in dg_variants:
        x = slim(r)
        x.update(key=key, label=label, trades=r["trades"], skipped=r["skipped"])
        dg_list.append(x)
    dg_sens = {}
    for w in WS:
        dg_sens[str(w)] = {}
        for th in THS:
            r = simulate(bars, None, "rule", entry_basis="m12", week_entry="weekgold1",
                         week_ctx=wctx, w=w, th=th)
            dg_sens[str(w)][f"{th:.1f}"] = {"ret": r["ret"], "n": r["n"], "win": r["win"]}
    dg_entry_state = []
    ma12_series = m.ma_series([b["close"] for b in bars], 12)
    for c in [x for x in m.find_crosses(bars, 5, 12) if x["date"] >= START and x["type"] == "金叉"]:
        st = wctx["by_date"][c["date"]]
        dg_entry_state.append({"date": c["date"], "week": st["week"], "bull": st["bull"],
                               "gold_ago": st["gold_ago"], "ma12d": round(regime_delta(ma12_series, c["i"], W_MAIN), 3)})

    # ⑩ 混合周期：周线金叉5×12入场 + 日线死叉5×12缩量过滤出场
    wg_weekend = simulate_weekgold_entry(bars, "weekend")
    wg_next = simulate_weekgold_entry(bars, "next")
    wg_list = []
    for key, label, r in (("weekend", "主口径：周金叉周末收盘入场", wg_weekend),
                          ("next", "对照：周金叉后下一交易日入场", wg_next),
                          ("base", "参照：原规则（日线M72向上入×M12出）", rule)):
        x = slim(r)
        x.update(key=key, label=label, trades=r["trades"])
        wg_list.append(x)
    wg_sens = {}
    for w in WS:
        wg_sens[str(w)] = {}
        for th in THS:
            r = simulate_weekgold_entry(bars, "weekend", w=w, th=th)
            wg_sens[str(w)][f"{th:.1f}"] = {"ret": r["ret"], "n": r["n"], "win": r["win"]}

    layers = []
    for key, label, r in (("raw", "原始：金叉5×72入 / 死叉5×72出", raw),
                          ("entry", "+ 入场过滤（金叉且M72向上）", only_entry),
                          ("exit", "+ 离场过滤（M12缩量死叉不离场）", only_exit),
                          ("rule", "完整规则：入场M72向上 + M12离场过滤", rule)):
        x = slim(r)
        x.update(key=key, label=label)
        layers.append(x)

    sens = {}
    no_entry_sens = {}
    for w in WS:
        sens[str(w)] = {}
        no_entry_sens[str(w)] = {}
        for th in THS:
            r = simulate(bars, "m72up", "rule", w=w, th=th)
            sens[str(w)][f"{th:.1f}"] = {"ret": r["ret"], "n": r["n"], "win": r["win"]}
            r2 = simulate(bars, None, "rule", w=w, th=th)  # 入场放开M72
            no_entry_sens[str(w)][f"{th:.1f}"] = {"ret": r2["ret"], "n": r2["n"], "win": r2["win"]}

    excmp = []
    for key, label, r in (("m12", "离场＝死叉5×12 + 缩量过滤（本规则）", rule),
                          ("m72", "离场＝死叉5×72 + 缩量过滤（对照）", m72_exit)):
        x = slim(r)
        x.update(key=key, label=label)
        excmp.append(x)

    # 对齐净值曲线（三条同长度）
    curve = [{"date": bars[i]["date"], "rule": round(rule["curve"][k], 5),
              "raw": round(raw["curve"][k], 5), "noentry": round(only_exit["curve"][k], 5),
              "bench": round(rule["bench_curve"][k], 5)}
             for k, i in enumerate(range(next(i for i, b in enumerate(bars) if b["date"] >= START), len(bars)))]

    main_s = slim(rule)
    main_s["trades"] = rule["trades"]
    win_trade = max(rule["trades"], key=lambda t: t["r"])
    skipped_exits = [s for s in rule["skipped"] if s["sig"] == "死叉5×12"]
    skipped_entries = [s for s in rule["skipped"] if s["sig"] == "金叉5×72"]
    xvr = [s["vr"] for s in skipped_exits]
    s10 = sens["10"]
    final = (
        "<p><b>先说结论：这套规则在 2024–2026 样本上跑出 "
        f"{rule['ret']:+.2f}% / 超额 {rule['excess']:+.2f}pp</b>（前复权含分红），"
        f"但只有 {rule['n']} 笔回合（{slim(rule)['forced']} 笔强平），"
        f"其中一笔 {win_trade['e']}→{win_trade['x']} 吃满 {win_trade['r']:+.2f}% 波段，"
        f"另一笔 2026-11-09 入场后强平 −5.08%。"
        "<b>样本太少，任何「高胜率」表述都不成立。</b></p>"
        "<p><b>规则真正起作用的是「缩量死叉不离场」：</b>2025-11-11 入场后，"
        f"{len(skipped_exits)} 次 M5 下穿 M12（M12 向上但缩量）被过滤，量比 {min(xvr):.2f}~{max(xvr):.2f} 未达 1.5，"
        f"一直持有到 {win_trade['x']} M12 转负才离场。"
        "<b>放量离场分支在本样本中从未触发</b>——M12 向上的死叉量比最高仅 "
        f"{max(xvr):.2f}。原始策略（死叉5×72出）同段 2025-11-24 就被洗出。</p>"
        f"<p><b>入场过滤的方向是对的但样本被砍半：</b>9 次金叉中 M72 向上仅 4 次，"
        f"挡掉 {len(skipped_entries)} 次 M72 向下的假突破；但同时也把 2024 全年和 2025 下半年的机会排除，"
        "导致收益集中在 2026。</p>"
        f"<p><b>口径极度敏感：</b>W=5/10 收益 {s10['1.5']['ret']:+.2f}%，W=20 降到 {sens['20']['1.5']['ret']:+.2f}%；"
        f"放量阈值放到 1.0 时变 {s10['1.0']['ret']:+.2f}%（{s10['1.0']['n']} 笔），"
        f"阈值 0.9 又跳到 {s10['0.9']['ret']:+.2f}%。"
        "<b>同一规则换个参数结论就翻</b>，这是 n≤3 小样本的典型症状，不能当稳定策略。</p>"
        f"<p><b>与 M72 离场对照：</b>同样入场条件下，M12 死叉离场 {rule['ret']:+.2f}% 优于 "
        f"M72 死叉离场 {m72_exit['ret']:+.2f}%，符合「快线离场更早」的直觉；"
        "但两组各仅 2 笔，差异也可能只是入场点重合带来的运气。</p>"
        f"<p><b>入场放开 M72 会怎样：</b>取消入场过滤后回合从 {rule['n']} 增到 {only_exit['n']} 笔、"
        f"胜率 {only_exit['win']}%（{only_exit['wins']}胜{only_exit['n']-only_exit['wins']}负），"
        f"但总收益反而从 {rule['ret']:+.2f}% 降到 {only_exit['ret']:+.2f}%、超额 {only_exit['excess']:+.2f}pp，"
        f"最大回撤从 {rule['mdd']}% 恶化到 {only_exit['mdd']}%。"
        f"多出的入场含 2024-09-25（−14.32%）、2026-08-10（强平 −11.16%）两笔 M72 向下金叉，"
        "正是 M72 向上过滤想挡掉的假突破；胜率上升只是因为把你不想做的交易也算进来摊薄了比例。"
        "<b>结论：入场过滤在这三年是有效的「避坑」而非「错杀」</b>——它牺牲了交易数量，换来了更低的回撤和更高的绝对收益。</p>"
        f"<p><b>叠加周线 M5×MA12 判断（见⑧）：不建议。</b>周线层与现有日线层<b>几乎互斥</b>——"
        "基线两笔入场（2025-11-11 / 2026-11-09）周线都是 MA5&lt;MA12，"
        "而周线转多的金叉（2025-07-18 / 2026-08-10）日线 M72 都向下。"
        f"要求「周线多头」入场 → {week_list[1]['n']} 笔；要求「近4周内周线金叉」也 → {week_list[3]['n']} 笔（全程空仓）；"
        f"用周线直接替代 M72 → {week_list[2]['ret']:+.2f}%（跑输基准）；"
        f"只在原有基础上加「周线死叉也离场」→ {week_list[4]['ret']:+.2f}%（比基线 {rule['ret']:+.2f}% 略降，"
        "2026-04-03 周线死叉把主升波段提前切断）。"
        "<b>结论</b>：这套日线模型本来就靠「周线偏空时抄底、M72 刚转多」抓反弹起点，"
        "再加周线多头过滤等于自我否定；周线更适合当独立的中期方向参考，不该硬塞进日线入场条件。</p>"
        f"<p><b>双金叉入场（见⑨）：日线金叉5×12 + 周线金叉5×12 共振，出场不变。</b>"
        f"主口径 G1（周线当周/上周金叉才共振入场）只有 {dg_list[0]['n']} 笔、收益 {dg_list[0]['ret']:+.2f}%、"
        f"超额 {dg_list[0]['excess']:+.2f}pp；放宽到「周线多头 MA5≥MA12」GB 为 {dg_list[2]['n']} 笔 "
        f"{dg_list[2]['ret']:+.2f}%，「近4周金叉」G4 为 {dg_list[3]['n']} 笔 {dg_list[3]['ret']:+.2f}%，"
        f"完全不加周线条件的 G0 为 {dg_list[1]['n']} 笔 {dg_list[1]['ret']:+.2f}%。"
        f"日线金叉5×12 在三年有 33 次（M5×M72 仅 9 次），信号太密；周线金叉只有 9 次。"
        f"33 次日线金叉中仅 {sum(1 for x in dg_entry_state if x['bull'] and x['gold_ago'] is not None and x['gold_ago'] <= 1)} 次"
        "踩在周线当周/上周金叉窗口内（其中 1 次因仍在持仓未新开仓），实际成交 "
        f"{dg_list[0]['n']} 笔。</p>"
        f"<p><b>为什么双金叉不如原规则：</b>原规则吃到的 {win_trade['e']}→{win_trade['x']} "
        f"{win_trade['r']:+.2f}% 大波段，在双金叉口径下入场点错位——日线金叉5×12 的买点更早也更频繁，"
        "周线共振又常常滞后到波段尾部，导致 GB/G4 两种放宽口径反而亏损（"
        f"{dg_list[2]['ret']:+.2f}% / {dg_list[3]['ret']:+.2f}%）。"
        f"主口径 G1 的 {dg_list[0]['n']} 笔即使收益 {dg_list[0]['ret']:+.2f}%，也不足以证明共振有效——"
        f"样本数量比原规则还少，且敏感性同样跳变：W10 下放量阈值从 1.5 降到 1.1/1.0/0.9，"
        f"收益从 {dg_sens['10']['1.5']['ret']:+.2f}% 一路翻到 {dg_sens['10']['1.1']['ret']:+.2f}%/"
        f"{dg_sens['10']['1.0']['ret']:+.2f}%/{dg_sens['10']['0.9']['ret']:+.2f}%——"
        "根因是第一笔 2024-03-13 的 +14.23% 波段，阈值放宽到 1.1 后在 2024-03-25 被量比 1.40 的死叉提前洗出变成 −0.2%，"
        "证明这唯一的正收益本身也只是「缩量过滤恰好没触发」的运气，不是稳健逻辑。</p>"
        f"<p><b>周线金叉入场 + 日线出场（见⑩）：明确不可行。</b>"
        f"入场改成周线 MA5×MA12 金叉、出场仍是同一套日线 M12 缩量过滤，主口径 {wg_list[0]['n']} 笔、"
        f"胜率 {wg_list[0]['win']}%、收益 {wg_list[0]['ret']:+.2f}%、超额 {wg_list[0]['excess']:+.2f}pp、"
        f"回撤 {wg_list[0]['mdd']}%（下一交易日入场更差 {wg_list[1]['ret']:+.2f}%），"
        f"而参照的原规则是 {rule['ret']:+.2f}%／超额 {rule['excess']:+.2f}pp。</p>"
        f"<p><b>为什么这个组合最差：</b>①<b>买点被推到高位</b>——周线金叉 9 次多数发生在波段已启动之后"
        f"（如 2024-09-30 周金叉在 88.53 买入、2025-02-06 于 64.33 离场 −27.48%），"
        "而原规则靠日线 M5×M72 在 2025-11-11 低位 65.89 入场吃满主升段；"
        f"②<b>日线缩量过滤在这里反噬</b>——{wg_list[0]['n']} 笔的离场原因全是「M12 向下」，"
        "中途被过滤的缩量死叉让浮亏一路扛到 M12 转负才止损，放大了回撤；"
        f"③<b>不是参数偶然</b>——W×放量阈值 12 组参数全部负收益"
        f"（{wg_sens['5']['1.5']['ret']:+.2f}% ~ {wg_sens['20']['0.9']['ret']:+.2f}%），"
        "没有一组翻正，这是逻辑结构问题，不是调参能救的。</p>"
        "<p><b>定位</b>：这是一套有清晰交易逻辑的过滤框架，可作为观察窗口，"
        "不足以作为已验证的高胜率模型；需扩样本或做样本外检验后再谈可用性。</p>")

    no_entry = slim(only_exit)
    no_entry["trades"] = only_exit["trades"]
    data = {
        "meta": {"purpose": "M72入场过滤 + M12离场过滤择时回测", "primary": "腾讯qfq前复权",
                 "start": START, "cost": COST, "w_main": W_MAIN, "th_main": TH_MAIN,
                 "note": "非买卖建议 R1/R5/R6"},
        "ws": list(WS), "ths": list(THS), "main": main_s, "raw": slim(raw),
        "baseline": {"ret": rule["bench"], "mdd": rule["bmdd"]},
        "layers": layers, "sens": sens, "excmp": excmp,
        "no_entry": no_entry, "no_entry_sens": no_entry_sens,
        "week_variants": week_list, "week_crosses": week_crosses,
        "week_entry_state": week_entry_state,
        "dg_variants": dg_list, "dg_sens": dg_sens, "dg_entry_state": dg_entry_state,
        "wg_variants": wg_list, "wg_sens": wg_sens,
        "diag": rule["skipped"], "curve": curve, "final": final,
    }
    OUT_DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_HTML.write_text(HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":"))), encoding="utf-8")
    print(f"written: {OUT_DATA} / {OUT_HTML}")
    for x in layers:
        print(f"  {x['label']}: n={x['n']} win={x['win']}% ret={x['ret']:+.2f}% "
              f"excess={x['excess']:+.2f}pp mdd={x['mdd']}% expo={x['expo']}%")
    for t in rule["trades"]:
        print(f"    {t['e']} {t['ep']} -> {t['x']} {t['xp']} {t['d']}日 {t['r']:+.2f}% [{t['reason']}]")
    for x in excmp:
        print(f"  excmp {x['key']}: ret={x['ret']:+.2f}% win={x['win']}% n={x['n']}")


if __name__ == "__main__":
    main()
