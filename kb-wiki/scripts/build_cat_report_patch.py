#!/usr/bin/env python3
"""把 CAT-001（缠论ABC端点转择）结果幂等注入 600309-backtest-2024base.html。"""
from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/price-model/chan-abc-trendline.json"
HTML = BASE / "wiki/06-invest/13-market-views/600309-backtest-2024base.html"

SECTION = """<!-- CAT-001:BEGIN -->
<h2>⑦k 缠论 ABC 的 A/C 端点连线 + 放量＝转择点？（CAT-001·日线·2024起）</h2>
<div class="card">
<div class="boundary" style="margin:0 0 12px"><b>用户本次澄清</b>：高点/低点不是局部 pivot，而是<b>缠论 ABC 结构的 A 与 C</b>——日线标准包含处理 → 三根分型 → 严格老笔（顶底交替、分型中心索引差≥4），连续三笔 A→B→C 中 A、C 为同类型端点；<b>端点价取该原始K线的开盘价或收盘价，不用 K 线最高/最低价</b>。转多＝A/C 两高点依次降低连下降线，收盘放量首次上穿；转空＝A/C 两低点依次抬高连上升线，收盘放量首次下穿。A/C 需「分型中心原始索引+5交易日」确认、量比用前20日均量（无前视）。这是缠论笔结构与自定义价位的<b>机械组合，不是缠论买卖点</b>，不判背驰、不做级别递归。数据源：新浪日K OHLCV 900日（2023预置＋2024–2026检验）。</div>
<div id="cat_kpis"></div>
<div id="cat_dir_table" style="margin-top:14px"></div>
<div class="chart-s" id="c_cat1" style="height:380px;margin-top:12px"></div>
<div class="chart-s" id="c_cat2" style="height:380px;margin-top:12px"></div>
<div class="note" id="cat_note"></div>
</div>
<!-- CAT-001:END -->
"""

JS = """// CAT-001:BEGIN
const CATPR=CAT.primary, CATM=CAT.merged, CATS=CAT.sens, CATB=CAT.baseline['20'];
const CATV=CATM['放量']['ALL'], CATN=CATM['未放量']['ALL'];
document.getElementById('cat_kpis').innerHTML=
 '<div class="kpis" style="margin-top:0">'+
 [['缠论笔端点(close)',CAT.meta.structure_close.strokes+'笔 / '+CAT.meta.structure_close.fractals+'分型','端点价=开/收，非K线高低'],
  ['转多放量(主口径)',CATPR['转多_放量']['ALL'].n+'次 · win20 '+CATPR['转多_放量']['ALL'].win20+'%','2024两次/2025一次，2026零次'],
  ['转空放量(主口径)',CATPR['转空_放量']['ALL'].n+'次（未触发≠判错）','缠论上升线放量跌破从未出现；未放量'+CATPR['转空_未放量']['ALL'].n+'次 win20 '+CATPR['转空_未放量']['ALL'].win20+'%'],
  ['放量越C vs 未放量',CATV.exceed_C_pct+'% vs '+CATN.exceed_C_pct+'%','穿越后20日内创更高/更低价＝惯性，不等于方向判对']].map(x=>
  '<div class="kpi"><div class="v blue">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('')+'</div>';

(function(){
 const rows=[
  ['CAT-001 主口径(close,g4,c5)+放量','3 次 · 20日 3/3 判对','0 次（放量跌破从未触发）','未放量16次 win20 50%，≈基准51.2%'],
  ['CAT-001 36口径合并','9 次 · win20 62.5%','2 次 · win20 50%','转空样本 n=2，无统计意义'],
  ['TB-001 局部 pivot + 放量','3 次 · win20 66.7%','3 次 · win20 66.7%','端点定义一换，转空信号就出现'],
  ['JTL-001 九法强顺向(10日去聚集)','2 次 · 2/2 判对','4 次 · 4/4 判对','不预放量；转空反而多于转多']
 ];
 document.getElementById('cat_dir_table').innerHTML=
  '<div class="boundary" style="margin-bottom:8px"><b>转多 / 转空成功次数对照（用户问：只有3次转多吗？没有转空成功吗？）</b>——0 次是<b>该口径下事件未触发</b>，不是"转空判错 0 次成功"；换端点定义或放宽放量过滤后，转空样本就会出现。</div>'+
  '<table style="width:100%;border-collapse:collapse;font-size:12px">'+
  '<tr style="background:#eef3fb"><th style="padding:6px;text-align:left">口径</th><th style="padding:6px;text-align:left">转多</th><th style="padding:6px;text-align:left">转空</th><th style="padding:6px;text-align:left">备注</th></tr>'+
  rows.map(r=>'<tr><td style="padding:6px;border-bottom:1px solid #e5e9f0"><b>'+r[0]+'</b></td>'+
   '<td style="padding:6px;border-bottom:1px solid #e5e9f0">'+r[1]+'</td>'+
   '<td style="padding:6px;border-bottom:1px solid #e5e9f0">'+r[2]+'</td>'+
   '<td style="padding:6px;border-bottom:1px solid #e5e9f0">'+r[3]+'</td></tr>').join('')+'</table>';
})();

(function(){
 const keys=['转多_放量','转多_未放量','转空_放量','转空_未放量'];
 const n=keys.map(k=>CATPR[k]['ALL'].n);
 const w20=keys.map(k=>CATPR[k]['ALL'].win20), w60=keys.map(k=>CATPR[k]['ALL'].win60);
 const ex=keys.map(k=>CATPR[k]['ALL'].exceed_C_pct);
 const gx=['转多·放量','转多·未放量','转空·放量','转空·未放量'];
 echarts.init(document.getElementById('c_cat1')).setOption({
  title:{text:'缠论A/C主口径(close,g4,c5)：4类事件胜率 / 越C（横轴=样本数）',left:'center',textStyle:{fontSize:12}},
  tooltip:{trigger:'axis',axisPointer:{type:'shadow'},valueFormatter:v=>v===null?'无样本':v+'%'},
  legend:{data:['20日胜率','60日胜率','越C'],top:26,textStyle:{fontSize:11}},
  grid:{left:52,right:28,top:62,bottom:36},
  xAxis:{type:'category',data:gx.map((g,i)=>g+' (n='+n[i]+')'),axisLabel:{fontSize:11,interval:0}},
  yAxis:{type:'value',max:105,axisLabel:{formatter:'{value}%'},splitLine:{lineStyle:{type:'dashed'}}},
  series:[
   {name:'20日胜率',type:'bar',data:w20,itemStyle:{color:'#2b5cff'},label:{show:true,position:'top',fontSize:11,formatter:p=>p.value===null?'无样本':p.value+'%'}},
   {name:'60日胜率',type:'bar',data:w60,itemStyle:{color:'#2fa96b'},label:{show:true,position:'top',fontSize:11,formatter:p=>p.value===null?'无样本':p.value+'%'}},
   {name:'越C',type:'bar',data:ex,itemStyle:{color:'#e8901a'},label:{show:true,position:'top',fontSize:11,formatter:p=>p.value===null?'无样本':p.value+'%'}}
  ]});
})();

(function(){
 const groups=[['close','up','close·转多'],['close','down','close·转空'],['open','up','open·转多'],['open','down','open·转空']];
 const series=groups.map(([field,dir,label],gi)=>({
  name:label,type:'scatter',symbolSize:13,
  itemStyle:{color:dir==='up'?'#2b5cff':'#e8901a'},
  data:Object.keys(CATS).filter(k=>k.startsWith(field+'_')&&k.endsWith('_'+dir)&&CATS[k].win20!==null)
    .map(k=>({value:[gi,CATS[k].win20],name:k,
      info:{key:k,n:CATS[k].vol_n,w20:CATS[k].win20,w60:CATS[k].win60}}))
 }));
 echarts.init(document.getElementById('c_cat2')).setOption({
  title:{text:'36种参数口径放量信号 win20：转多50%~100%、转空多为0/50%（小样本噪声）',left:'center',textStyle:{fontSize:12}},
  tooltip:{trigger:'item',formatter:p=>p.data.info.key+'<br>n='+p.data.info.n+' · win20 '+p.data.info.w20+'% · win60 '+(p.data.info.w60===null?'无样本':p.data.info.w60+'%')},
  legend:{data:groups.map(x=>x[1]),top:26,textStyle:{fontSize:11}},
  grid:{left:52,right:28,top:62,bottom:44},
  xAxis:{type:'category',data:groups.map(x=>x[1]),axisLabel:{fontSize:12,interval:0}},
  yAxis:{type:'value',min:0,max:105,axisLabel:{formatter:'{value}%'},splitLine:{lineStyle:{type:'dashed'}}},
  series:series.map((s,i)=>i===0?{...s,markLine:{symbol:'none',data:[{yAxis:CATB.win_up}],lineStyle:{type:'dashed',color:'#c0392b'},label:{formatter:'基准 '+CATB.win_up+'%',fontSize:10}}}:s)
 });
})();

document.getElementById('cat_note').innerHTML=
 '<b>结论：把端点收紧到缠论 ABC 的 A/C 后，信号更稀疏；转多放量3次全对但仍是小样本，转空放量直接消失——没有获得稳健预测力，唯一稳定的仍是“惯性”。</b>'+
 '①<b>主口径（close、min_gap=4、confirm=5）</b>：转多放量仅 '+CATPR['转多_放量']['ALL'].n+' 次（2024-02-06、2024-09-19、2025-11-10），20日方向3/3判对（基准仅 '+CATB.win_up+'%），但 n=3 无法排除偶然；'+
 '转空放量 <b>0 次</b>（未放量 '+CATPR['转空_未放量']['ALL'].n+' 次、win20 '+CATPR['转空_未放量']['ALL'].win20+'%）——<b>"0 次"是该口径下放量跌破事件从未触发，不是"转空判错 0 次成功"</b>；见上方四口径对照表：局部 pivot 口径转空放量 3 次 win20 66.7%、36 口径合并转空 2 次、九法强顺向(去聚集)转空 4 次 4/4 判对。<b>端点定义一变，转空样本就出现</b>，所以"没有转空成功"只在 CAT 主口径＋放量这一格成立，换口径并不成立。'+
 '②<b>与 §⑦j（局部 pivot 口径）对照</b>：旧口径转多/转空放量各3次、win20均66.7%；新口径转多3次全对但转空归零。<b>端点定义一换，样本与结论就变</b>，说明所谓“胜率”对口径高度敏感，不是稳定规律。'+
 '③<b>参数一换就翻</b>：36种口径（open/close × min_gap 3/4/5 × confirm 3/5/8 × 双向）里，转多放量 win20 在 close_g4 为100%、close_g3/g5 掉到50%、open 口径50%~66.7%；转空放量多为0%或50%。与 §⑦j 的“12口径25%~100%乱跳”同病。'+
 '④<b>唯一稳定的信息：越C惯性</b>——合并样本放量后20日内越过 C 点 '+CATV.exceed_C_pct+'%（n='+CATV.n+'）远高于未放量 '+CATN.exceed_C_pct+'%（n='+CATN.n+'），转多放量各口径几乎100%。放量穿越 A/C 连线后更可能继续创出更高/更低价，但这只描述短期惯性，<b>不等于20日后方向判对</b>（合并放量 win20 '+CATV.win20+'%，仅略高于未放量 '+CATN.win20+'%）。'+
 '⑤<b>当前结构（截至 '+CAT.meta.last+'，描述不预测）</b>：下降线 A='+CAT.meta.latest_state.up.A+' → C='+CAT.meta.latest_state.up.C+'，当日外推 '+CAT.meta.latest_state.up.line_now+' 元，收盘 '+CAT.meta.latest_state.up.close+' 元仍在线下 '+CAT.meta.latest_state.up.close_vs_line_pct+'%；上升线 A='+CAT.meta.latest_state.down.A+' → C='+CAT.meta.latest_state.down.C+'，外推 '+CAT.meta.latest_state.down.line_now+' 元，收盘在线上 '+CAT.meta.latest_state.down.close_vs_line_pct+'%。<b>两线均未发生放量穿越 → 当前无转择信号</b>。'+
 '<b>定位</b>：缠论 A/C 端点让“趋势线”更客观（不再随手挑局部高低点），可作为<b>结构描述与关注提示</b>；但放量穿越既不能稳定预测方向，也不能替代 MA 的方向判断。与 §⑦i/⑦j 一致：MA能判方向、趋势线能描述结构，<b>两者都不能外推未来</b>。非买卖建议(R1/R5/R6)。';
// CAT-001:END
"""


def inject_once(text: str, data: dict) -> str:
    cat_json = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # 1) HTML 章节：有标记则替换，无标记则插到 ⑧ 之前
    if "<!-- CAT-001:BEGIN -->" in text:
        a = text.index("<!-- CAT-001:BEGIN -->")
        b = text.index("<!-- CAT-001:END -->", a) + len("<!-- CAT-001:END -->")
        text = text[:a] + SECTION.rstrip() + text[b:]
    else:
        anchor = "<h2>⑧ 可用性结论与守界</h2>"
        if anchor not in text:
            raise SystemExit("未找到 ⑧ 锚点")
        text = text.replace(anchor, SECTION + "\n" + anchor, 1)
    # 2) 数据常量：插在 script 起始处
    if "const CAT =" not in text:
        text = text.replace("<script>\n", "<script>\nconst CAT = " + cat_json + ";\n", 1)
    else:
        a = text.index("const CAT = ")
        b = text.index(";\n", a)
        text = text[:a] + "const CAT = " + cat_json + text[b:]
    # 3) 渲染 JS：插在 ⑦j 渲染段之前
    if "// CAT-001:BEGIN" not in text:
        anchor = "// ===== ⑦j 趋势线突破+放量 转择点（TB-001）====="
        if anchor not in text:
            raise SystemExit("未找到 ⑦j JS 锚点")
        text = text.replace(anchor, JS + anchor, 1)
    else:
        a = text.index("// CAT-001:BEGIN")
        b = text.index("// CAT-001:END", a) + len("// CAT-001:END")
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
