#!/usr/bin/env python3
"""把 JTL-001（九法参数化 A/C 线转择判断模型）幂等注入主报告。"""
from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/price-model/jiufa-trendline-model.json"
HTML = BASE / "wiki/06-invest/13-market-views/600309-backtest-2024base.html"

SECTION = """<!-- JTL-001:BEGIN -->
<h2>⑦l 九法参数化转择判断模型（A/C 线穿越 × 价·向·量·势｜JTL-001）</h2>
<div class="card">
<div class="boundary" style="margin:0 0 12px"><b>用户口径</b>：「突破/跌破这些线在九法中是有参数意义的」——把每次缠论 A/C 端点连线被 close 首次穿越记为事件，<b>不预放量过滤</b>，用九法四参数打分判断转择有效性。参数（原书 SRC-20261129-QK-002/004/006，日线迁移 SELF-DEFINED）：<b>价</b>=今开 vs 昨收（|gap|&lt;0.3% 开平）、<b>向</b>=当日实体（|chg|&lt;0.1% 十字）、<b>量</b>=当日量÷前5日均量（1.5/1.1/0.8）、<b>势</b>=<b>T-1</b> 的 MA5/12/72 排列（多头/空头/交织，无前视）。<b>方向一致性</b>=sign×(价bias+向bias+势bias)，转多 sign=+1／转空 −1；<b>量能确认</b>=放大+1/微增+0.5/微缩0/萎缩−1；总分=两者之和[−4,+4]。评分为本模型自建、须经样本检验，非原书规则。</div>
<div id="jtl_kpis"></div>
<div id="jtl_dir_table" style="margin-top:14px"></div>
<div class="chart-s" id="c_jtl1" style="height:350px;margin-top:12px"></div>
<div class="chart-s" id="c_jtl2" style="height:330px;margin-top:12px"></div>
<div id="jtl_rules" style="margin-top:14px"></div>
<div class="note" id="jtl_note"></div>
</div>
<!-- JTL-001:END -->
"""

JS = """// JTL-001:BEGIN
const JTLM=JTL['合并口径_36参数去重'], JTLD=JTLM.dedup.cool10, JTLDL=JTLM.dedup.line;
const JTLBB=JTL.baseline['20']['ALL'];
const jtlCS=JTLD.by_consistency, jtlVS=JTLD.by_vol;
const ordCS=['强顺向(≥2)','弱顺向(1)','中性(0)','逆向(≤-1)'];
document.getElementById('jtl_kpis').innerHTML=
 '<div class="kpis" style="margin-top:0">'+
 [['去聚集事件',JTLM.n+' → '+JTLD.n+'次','36参数口径去重后，同方向10日内只留首次'],
  ['强顺向(一致性≥2)',jtlCS['强顺向(≥2)'].ALL.n+'次 · win20 '+jtlCS['强顺向(≥2)'].ALL.win20+'%','转多2次+转空4次，6/6判对；转空多于转多'],
  ['弱顺向 / 中性',jtlCS['弱顺向(1)'].ALL.win20+'% / '+jtlCS['中性(0)'].ALL.win20+'%','低于基准 '+JTLBB.win_up+'%/'+JTLBB.win_dn+'%＝无增量，应过滤'],
  ['量能反直觉',jtlVS['萎缩'].ALL.win20+'%(缩量) vs '+jtlVS['放大'].ALL.win20+'%(放量)','缩量穿越更可靠；放量并非九法里的加强条件']].map(x=>
  '<div class="kpi"><div class="v blue">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('')+'</div>';

(function(){
 const ev=JTLD.events.filter(e=>e.score.consistency>=2);
 const up=ev.filter(e=>e.dir==='up'), dn=ev.filter(e=>e.dir==='down');
 const fmt=es=>es.map(e=>e.date+'('+e.sret20+(e.sret60===null?'':('/'+e.sret60))+'%)').join('、')||'无';
 document.getElementById('jtl_dir_table').innerHTML=
  '<div class="boundary" style="margin-bottom:8px"><b>强顺向 6 次的方向拆分（用户问：有没有转空成功的？）——有，转空 4 次且 4/4 判对，比转多还多</b>；sret 已按方向取符号，正数＝该方向判对。</div>'+
  '<table style="width:100%;border-collapse:collapse;font-size:12px">'+
  '<tr style="background:#eef3fb"><th style="padding:6px;text-align:left">方向</th><th style="padding:6px;text-align:left">次数</th><th style="padding:6px;text-align:left">20/60日判对</th><th style="padding:6px;text-align:left">事件明细</th></tr>'+
  '<tr><td style="padding:6px;border-bottom:1px solid #e5e9f0"><b>转多</b></td><td style="padding:6px;border-bottom:1px solid #e5e9f0">'+up.length+'</td>'+
   '<td style="padding:6px;border-bottom:1px solid #e5e9f0">'+up.filter(e=>e.sret20>0).length+'/'+up.filter(e=>e.sret20!==null).length+'（20日）</td>'+
   '<td style="padding:6px;border-bottom:1px solid #e5e9f0">'+fmt(up)+'</td></tr>'+
  '<tr><td style="padding:6px;border-bottom:1px solid #e5e9f0"><b>转空</b></td><td style="padding:6px;border-bottom:1px solid #e5e9f0">'+dn.length+'</td>'+
   '<td style="padding:6px;border-bottom:1px solid #e5e9f0">'+dn.filter(e=>e.sret20>0).length+'/'+dn.filter(e=>e.sret20!==null).length+'（20日）</td>'+
   '<td style="padding:6px;border-bottom:1px solid #e5e9f0">'+fmt(dn)+'</td></tr></table>';
})();

(function(){
 const w20=ordCS.map(k=>jtlCS[k].ALL.win20), w60=ordCS.map(k=>jtlCS[k].ALL.win60);
 const nn=ordCS.map(k=>jtlCS[k].ALL.n);
 echarts.init(document.getElementById('c_jtl1')).setOption({
  title:{text:'10日去聚集后：九法方向一致性与转择判对率（n=样本）',left:'center',textStyle:{fontSize:12}},
  tooltip:{trigger:'axis',axisPointer:{type:'shadow'},valueFormatter:v=>v===null?'—':v+'%'},
  legend:{data:['20日胜率','60日胜率','基准20日(看涨)'],top:22,textStyle:{fontSize:10}},
  grid:{left:44,right:18,top:56,bottom:42},
  xAxis:{type:'category',data:ordCS.map((k,i)=>k+' (n='+nn[i]+')'),axisLabel:{fontSize:11,interval:0}},
  yAxis:{type:'value',min:0,max:105,axisLabel:{formatter:'{value}%'},splitLine:{lineStyle:{type:'dashed'}}},
  series:[
   {name:'20日胜率',type:'bar',data:w20,itemStyle:{color:'#2b5cff'},label:{show:true,position:'top',fontSize:10,formatter:p=>p.value+'%'}},
   {name:'60日胜率',type:'bar',data:w60,itemStyle:{color:'#2fa96b'},label:{show:true,position:'top',fontSize:10,formatter:p=>p.value+'%'}},
   {name:'基准20日(看涨)',type:'line',data:ordCS.map(()=>JTLBB.win_up),symbol:'none',lineStyle:{type:'dashed',color:'#c0392b'}}
  ]});
})();

(function(){
 const ks=['萎缩','放大','微增','微缩'];
 const v20=ks.map(k=>jtlVS[k].ALL.win20), v60=ks.map(k=>jtlVS[k].ALL.win60);
 const nn=ks.map(k=>jtlVS[k].ALL.n);
 echarts.init(document.getElementById('c_jtl2')).setOption({
  title:{text:'量能参数：缩量穿越反而更可靠（十日内去聚集）',left:'center',textStyle:{fontSize:12}},
  tooltip:{trigger:'axis',axisPointer:{type:'shadow'},valueFormatter:v=>v===null?'—':v+'%'},
  legend:{data:['20日胜率','60日胜率'],top:22,textStyle:{fontSize:10}},
  grid:{left:44,right:18,top:56,bottom:40},
  xAxis:{type:'category',data:ks.map((k,i)=>k+' (n='+nn[i]+')')},
  yAxis:{type:'value',min:0,max:105,axisLabel:{formatter:'{value}%'},splitLine:{lineStyle:{type:'dashed'}}},
  series:[
   {name:'20日胜率',type:'bar',data:v20,itemStyle:{color:'#e8901a'},label:{show:true,position:'top',fontSize:10,formatter:p=>p.value+'%'}},
   {name:'60日胜率',type:'bar',data:v60,itemStyle:{color:'#2b5cff'},label:{show:true,position:'top',fontSize:10,formatter:p=>p.value+'%'}}
  ]});
})();

(function(){
 const rows=[['价 gap','开高 +1 / 开平 0 / 开低 −1','今开 vs 昨收，±0.3% 内记开平'],
  ['向 body','红 +1 / 十字 0 / 黑 −1','当日实体 close vs open，±0.1% 内记十字'],
  ['势 align','多头 +1 / 交织 0 / 空头 −1','T−1 的 MA5/12/72 排列（闸门，无前视）'],
  ['量 vol','放大 +1 / 微增 +0.5 / 微缩 0 / 萎缩 −1','当日量÷前5日均量；本样本里缩量反而占优'],
  ['一致性','sign×(价+向+势)','转多 sign=+1，转空 sign=−1；区间 −3~+3'],
  ['判定','一致性 ≥2 才认转择','其余（弱顺向/中性/逆向）过滤，不做方向判断'],
  ['去聚集','同方向 10 交易日内只取首次','同一条线反复穿越不重复计数']];
 document.getElementById('jtl_rules').innerHTML='<div class="boundary"><b>可执行判断规则（机械、可复算）</b></div>'+
 '<table style="width:100%;border-collapse:collapse;font-size:12px">'+
 '<tr style="background:#eef3fb"><th style="padding:6px;text-align:left">要素</th><th style="padding:6px;text-align:left">取值</th><th style="padding:6px;text-align:left">口径</th></tr>'+
 rows.map(r=>'<tr><td style="padding:6px;border-bottom:1px solid #e5e9f0"><b>'+r[0]+'</b></td>'+
  '<td style="padding:6px;border-bottom:1px solid #e5e9f0">'+r[1]+'</td>'+
  '<td style="padding:6px;border-bottom:1px solid #e5e9f0">'+r[2]+'</td></tr>').join('')+'</table>';
})();

document.getElementById('jtl_note').innerHTML=
 '<b>结论：九法的「价×向×势」一致性确实给 A/C 线穿越带来参数意义——但有效的是一致性，不是放量；且样本极小，只能当过滤规则，不能当预测器。</b>'+
 '①<b>强顺向(一致性≥2)是唯一跨年稳定的正向组</b>：10日去聚集后 n='+jtlCS['强顺向(≥2)'].ALL.n+'，20日/60日胜率均 '+jtlCS['强顺向(≥2)'].ALL.win20+'%，'+
 '分年 2024 '+jtlCS['强顺向(≥2)']['2024'].win20+'%(n='+jtlCS['强顺向(≥2)']['2024'].n+')、2025 '+jtlCS['强顺向(≥2)']['2025'].win20+'%(n='+jtlCS['强顺向(≥2)']['2025'].n+')、2026 '+jtlCS['强顺向(≥2)']['2026'].win20+'%(n='+jtlCS['强顺向(≥2)']['2026'].n+')；'+
 '按"A/C线只取首次"去聚集 n='+JTLDL.by_consistency['强顺向(≥2)'].ALL.n+'、win20 '+JTLDL.by_consistency['强顺向(≥2)'].ALL.win20+'%（2025 '+JTLDL.by_consistency['强顺向(≥2)']['2025'].win20+'%）。两种去重都得正向。'+
 '②<b>其余档位应过滤</b>：弱顺向 win20 '+jtlCS['弱顺向(1)'].ALL.win20+'%、中性 '+jtlCS['中性(0)'].ALL.win20+'%，均低于基准 '+JTLBB.win_up+'%/'+JTLBB.win_dn+'% —— 大多数穿越是噪声，一致性阈值把 44 次信号压到 6 次，才看得出增量。'+
 '③<b>量能结论与九法原文相反</b>：缩量（萎缩）'+jtlVS['萎缩'].ALL.win20+'% > 放量（放大）'+jtlVS['放大'].ALL.win20+'% > 微缩 '+jtlVS['微缩'].ALL.win20+'%、微增 '+jtlVS['微增'].ALL.win20+'%。'+
 '原书「首根量放大＝资金参与」是日内首根口径；这里日线全量口径下，缩量穿越下降线更像<b>抛压衰竭</b>而非无人接盘。<b>不把放量当加强条件</b>（§⑦j/⑦k 已证放量无稳定增量）。'+
 '④<b>去聚集是必要步骤</b>：不去聚集时样本 103 次、强顺向 18 次 win20 82.4%，但明细里有 05-23/05-24、03-26/03-28 连续重复穿越；10日冷却后 6 次全对——<b>不去聚集会把一段行情重复计成多次胜利</b>。'+
 '⑤<b>边界</b>：n=6~9、2026 仅 1~2 次，多重分组检验下存在假阳性可能；一致性≥2 要求开高+红K+多头排列（转多）或开低+黑K+空头排列（转空）同时成立，2024–2026 本就稀少。'+
 '<b>用法</b>：把本表当<b>信号过滤器</b>——A/C 线被穿越后先算一致性，≥2 才列入观察（仍需人工看图确认），其余忽略；方向判断仍以 MA 排列为准（§⑦i），趋势线只描述结构。非买卖建议(R1/R5/R6)。';
// JTL-001:END
"""


def inject_once(text: str, data: dict) -> str:
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if "<!-- JTL-001:BEGIN -->" in text:
        a = text.index("<!-- JTL-001:BEGIN -->")
        b = text.index("<!-- JTL-001:END -->", a) + len("<!-- JTL-001:END -->")
        text = text[:a] + SECTION.rstrip() + text[b:]
    else:
        anchor = "<h2>⑧ 可用性结论与守界</h2>"
        if anchor not in text:
            raise SystemExit("未找到 ⑧ 锚点")
        text = text.replace(anchor, SECTION + "\n" + anchor, 1)
    if "const JTL =" not in text:
        text = text.replace("<script>\n", "<script>\nconst JTL = " + blob + ";\n", 1)
    else:
        a = text.index("const JTL = ")
        b = text.index(";\n", a)
        text = text[:a] + "const JTL = " + blob + text[b:]
    if "// JTL-001:BEGIN" not in text:
        anchor = "// ===== ⑦j 趋势线突破+放量 转择点（TB-001）====="
        if anchor not in text:
            raise SystemExit("未找到 ⑦j JS 锚点")
        text = text.replace(anchor, JS + anchor, 1)
    else:
        a = text.index("// JTL-001:BEGIN")
        b = text.index("// JTL-001:END", a) + len("// JTL-001:END")
        text = text[:a] + JS.rstrip() + text[b:]
    return text


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    html = HTML.read_text(encoding="utf-8")
    out = inject_once(html, data)
    HTML.write_text(out, encoding="utf-8")
    print(f"已注入 {HTML}（{len(html)} → {len(out)} 字符）")


if __name__ == "__main__":
    main()
