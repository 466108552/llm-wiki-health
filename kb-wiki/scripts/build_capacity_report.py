#!/usr/bin/env python3
"""生成《万华化学 产能→股价传导》HTML 报告。数据来自 capacity-transmission.json。"""
from pathlib import Path
import json

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/global-supply-demand/capacity-transmission.json"
OUT = BASE / "wiki/06-invest/13-market-views/600309-capacity-transmission.html"


def build():
    d = json.loads(DATA.read_text(encoding="utf-8"))
    html = HTML_TMPL.replace("__PAYLOAD__", json.dumps(d, ensure_ascii=False))
    OUT.write_text(html, encoding="utf-8")
    print(f"生成 {OUT} ({len(html)} 字符)")


HTML_TMPL = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>万华化学 产能→股价传导</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>
<style>
:root{--bg:#f7f8fa;--card:#fff;--ink:#1a2233;--sub:#5a6478;--line:#e3e7ee;--accent:#2b5cff;--warn:#e8901a;--up:#d93a3a;--down:#1a9c5b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65}
.wrap{max-width:1180px;margin:0 auto;padding:28px 22px 60px}
h1{font-size:26px;margin:0 0 6px}h2{font-size:19px;margin:34px 0 14px;padding-left:11px;border-left:4px solid var(--accent)}
.sub{color:var(--sub);font-size:13px;margin-bottom:20px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:16px;box-shadow:0 1px 3px rgba(20,30,50,.04)}
.tldr{background:linear-gradient(135deg,#eef3ff,#f8faff);border:1px solid #cddcff}
.tldr h3{margin:0 0 10px;color:var(--accent)}
.boundary{background:#fff8f0;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:13px;color:#8a5a12;margin-bottom:16px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:14px 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.kpi .v{font-size:22px;font-weight:700}.kpi .l{font-size:12px;color:var(--sub);margin-top:2px}
.blue{color:var(--accent)}.red{color:var(--up)}.green{color:var(--down)}.warn{color:var(--warn)}
table{width:100%;border-collapse:collapse;font-size:12px}th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{background:#f0f3f8;color:var(--sub);font-weight:600}td.num{text-align:right;font-variant-numeric:tabular-nums}
.chart{width:100%;height:360px}
.note{font-size:11.5px;color:var(--sub);margin-top:8px}
.path{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px;margin:14px 0}
.path .p{border:1px solid var(--line);border-radius:10px;padding:16px;background:#fbfcfe}
.path .p .h{font-weight:700;font-size:14px;margin-bottom:8px}
.path .p .verdict{font-size:12px;margin-top:10px;padding-top:10px;border-top:1px dashed var(--line)}
.bad{color:var(--down);font-weight:700}.good{color:var(--up);font-weight:700}
.tag{display:inline-block;font-size:10px;padding:1px 7px;border-radius:9px;margin-right:4px}
.tag.self{background:#e6f7ee;color:#117a46}.tag.glob{background:#fff2e0;color:#b26a00}
.disc{background:#fff8f0;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:12px;color:#8a5a12;margin-top:26px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:800px){.grid2{grid-template-columns:1fr}}
</style>
</head>
<body>
<div class="wrap">
<h1>万华化学（600309）产能 → 股价传导</h1>
<div class="sub">用可得代理回答"产能如何传导到股价"：阶梯事件 · 量路径 · 价路径 · 预期路径 | 生成 <span id="gen"></span></div>

<div class="boundary" id="boundary"></div>

<div class="card tldr"><h3>一眼看懂</h3><div id="tldr"></div></div>

<div class="kpis" id="kpis"></div>

<h2>1. 为什么没有"每月产能"这条线</h2>
<div class="card" id="why"></div>

<h2>2. 四条传导路径</h2>
<div class="path" id="paths"></div>

<h2>3. 量路径：扩产放量 ≠ 股价利好</h2>
<div class="grid2">
<div class="card"><div id="volPxChart" class="chart"></div><div class="note">季度销量（万吨）与季末股价（元）双轴。灰区=2025上半年股价极端下跌期。</div></div>
<div class="card"><div id="robustChart" class="chart"></div><div class="note">各变量与股价相关系数：全样本 vs 剔除极端点。幅度变化大者判为不稳定/伪相关。</div></div>
</div>
<div class="card"><table id="qretTable"></table><div class="note">销量环比与同期股价收益方向多数相反——放量季常对应股价承压。</div></div>

<h2>4. 价路径：毛利率才是真正锚点</h2>
<div class="card"><div id="chainChart" class="chart"></div>
<div class="note">逐级传导链的相关系数与最优滞后（复用量-价-利润-股价传导链结论）。K&gt;0 表示前者领先后者 K 季。</div></div>
<div class="card"><table id="chainTable"></table></div>

<h2>5. 阶梯事件窗口：产能投放前后的股价反应</h2>
<div class="card"><div id="eventChart" class="chart"></div>
<div class="note">以事件日前最近周收盘为基准（0%），观察前后 4/8/12 周累计收益。样本事件少，仅作方向观察。</div></div>
<div class="card"><table id="eventTable"></table></div>

<h2>6. 供需缺口与产能管线（背景）</h2>
<div class="grid2">
<div class="card"><div id="gapChart" class="chart"></div><div class="note">全球MDI供需缺口 2026/2027/2028 = 22/22/61 万吨（国投证券口径，定义需原始报告确认）。</div></div>
<div class="card"><table id="pipeTable"></table><div class="note">2026-2028 新增112万吨（中国80/万华70），叠加欧洲关停70-110万吨——"新增+退出"双向重构。</div></div>
</div>

<div class="disc" id="disc"></div>
<div class="note" style="margin-top:14px">关联：<a href="600309-global-supply-demand.html">全球供需平衡</a> · <a href="600309-transmission-chain.html">量-价-利润-股价传导链</a> · <a href="600309-material-price-linkage.html">原料价格联动</a> · <a href="600309-fx-transmission.html">汇率传导链</a> · <a href="600309-trading-event-calendar.md">做T事件规则</a></div>
</div>

<script>
const D = __PAYLOAD__;
const C={accent:'#2b5cff',up:'#d93a3a',down:'#1a9c5b',warn:'#e8901a',sub:'#5a6478'};
const f=(x,suf)=>(x===null||x===undefined)?'—':(Math.round(x*100)/100)+(suf||'');
const rfmt=x=>x===null?'—':(x>0?'+':'')+x;
document.getElementById('gen').textContent=D.meta.generated;

// 边界
document.getElementById('boundary').innerHTML='<b>🚨 数据诚实声明</b>：'+D.meta.boundary;

// KPI
const p2=D.p2_volume_path,p3=D.p3_price_path;
const kpis=[
  ['销量vs股价 全样本',rfmt(p2.r_all),'n='+p2.n_all+' 负相关'],
  ['销量vs股价 剔极端',rfmt(p2.r_ex_extreme),'n='+p2.n_ex+' 更稳健'],
  ['毛利率领先股价',rfmt(p3.chain_links['毛利率→季末股价'].best_r),'领先2季'],
  ['股价领先净利',rfmt(p3.chain_links['归母净利→季末股价'].best_r),'领先2季'],
  ['万华MDI产能','450万吨','全球约34%第一'],
  ['26-28新增产能','112万吨','中国80/万华70'],
];
document.getElementById('kpis').innerHTML=kpis.map(k=>
  '<div class="kpi"><div class="v blue">'+k[1]+'</div><div class="l">'+k[0]+'<br>'+k[2]+'</div></div>').join('');

// 一眼看懂
document.getElementById('tldr').innerHTML=
 '<p><b>结论先行：产能放量本身不是股价利好。</b>万华季度销量从124→184万吨一路增长，但销量与股价是<b>负相关</b>——'
 '全样本 r=<b>'+p2.r_all+'</b>，剔除2025上半年极端点后<b class="red">更强（r='+p2.r_ex_extreme+'）</b>，说明这个负相关是稳健的、不是极端点造出来的。</p>'+
 '<p><b>真正的传导锚点是"价"不是"量"：</b>毛利率<b class="red">领先股价2季（r='+p3.chain_links['毛利率→季末股价'].best_r+'）</b>，'
 '股价<b class="red">领先净利2季（r='+p3.chain_links['归母净利→季末股价'].best_r+'）</b>——市场提前2个季度给产能周期定价。'
 '价差与股价的相关剔除极端点后从 '+p3.spread_px.r_all+' 塌到 <b>'+p3.spread_px.r_ex+'</b>（伪相关），不采信。</p>'+
 '<p><b>两条路径分开看：</b>万华自身扩产（福建+70万吨）=量大概率被"以量补价"消化，未必推股价；'
 '全球集中扩产（26-28新增112万吨）=供给压力压价差、利空；欧洲关停70-110万吨=供给收缩利多价差。'
 '净影响取决于"新增 vs 退出"赛跑与需求增速（2026E 780万吨，+2.6%）。</p>';

// 为什么没有月度产能
let gaps=D.gap.map(g=>g.year+':'+g.gap).join(' / ');
document.getElementById('why').innerHTML=
 '<p>你要的"历史每月产能"严格来说<b>不存在于公开数据</b>：产能是装置能力，按项目阶梯式跳变，不会每月更新；'
 '全球月度产量/需求/库存连续序列属卓创/隆众/ICIS<b>付费库</b>。本库严格分层，不臆造月度产能。</p>'+
 '<table style="margin-top:10px"><tr><th>可得维度</th><th>形态</th><th>本报告用途</th></tr>'+
 '<tr><td>新增产能项目</td><td>阶梯事件(5个)</td><td>事件窗口股价反应（第5节）</td></tr>'+
 '<tr><td>全球供需缺口</td><td>年度3点 ('+gaps+'万吨)</td><td>供需背景（第6节）</td></tr>'+
 '<tr><td>万华季度销量</td><td>季度(24Q3起)</td><td>量路径检验（第3节）</td></tr>'+
 '<tr><td>聚合MDI出口</td><td>真实月度(5/6/7月)</td><td>海外需求代理</td></tr>'+
 '<tr><td>价差/毛利率/净利</td><td>季度</td><td>价路径时滞（第4节）</td></tr></table>';

// 四条路径
const paths=[
 {t:'P1 阶梯事件路径',cls:'self',body:'产能投放/退出是离散事件。看事件日前后的股价累计收益，判断市场是否提前定价。',
  v:'<span class="bad">事件少、方向性</span>：福建技改投产季前后股价波动有限，巴斯夫扩产/OCI关停窗口需结合大盘。'},
 {t:'P2 量路径（万华扩产→销量）',cls:'self',body:'万华福建80→150万吨投产，销量124→184万吨。若放量=利好，销量应与股价正相关。',
  v:'<span class="bad">假说被否</span>：销量与股价稳健负相关（剔极端 -0.726），放量季股价多数承压。'},
 {t:'P3 价路径（全球扩产→价差→毛利）',cls:'glob',body:'全球集中扩产压价差→毛利率下降→股价。这是产能影响股价的主通道。',
  v:'<span class="good">主锚点</span>：毛利率领先股价2季（r=0.722）；价差单看是伪相关，须经毛利率传导。'},
 {t:'P4 预期路径（股价领先净利）',cls:'glob',body:'股价领先净利2季，说明市场提前给产能周期和价格拐点定价，等财报确认时股价已走完。',
  v:'<span class="good">可跟踪</span>：股价拐点 → 2季后的净利验证；但样本12季、方向性。'},
];
document.getElementById('paths').innerHTML=paths.map(x=>
 '<div class="p"><div class="h"><span class="tag '+x.cls+'">'+(x.cls==='self'?'\u81ea\u8eab':'\u5168\u7403')+'</span>'+x.t+'</div>'+
 '<div style="font-size:12px;color:var(--sub)">'+x.body+'</div><div class="verdict">'+x.v+'</div></div>').join('');

// 量-股价双轴
const al=D.align;
echarts.init(document.getElementById('volPxChart')).setOption({
 tooltip:{trigger:'axis'},legend:{data:['季度销量(万吨)','季末股价(元)'],top:0},
 grid:{left:55,right:55,top:42,bottom:60},
 xAxis:{type:'category',data:al.map(r=>r.quarter),axisLabel:{rotate:30,fontSize:10}},
 yAxis:[{type:'value',name:'万吨',min:100},{type:'value',name:'元'}],
 series:[
  {name:'季度销量(万吨)',type:'bar',data:al.map(r=>r.sell_wt),itemStyle:{color:C.accent},barWidth:22},
  {name:'季末股价(元)',type:'line',yAxisIndex:1,data:al.map(r=>r.price_qend),smooth:true,
   lineStyle:{color:C.up,width:2},itemStyle:{color:C.up},symbolSize:7,markArea:{
     silent:true,itemStyle:{color:'rgba(150,150,150,.10)'},data:[[{xAxis:'2025Q1'},{xAxis:'2025Q2'}]]}}
 ]});

// 稳健性对比
const rt=D.p2_volume_path.robust_table;
echarts.init(document.getElementById('robustChart')).setOption({
 tooltip:{trigger:'axis',valueFormatter:v=>v===null?'—':v},legend:{data:['全样本','剔除2025Q1/Q2'],top:0},
 grid:{left:55,right:25,top:42,bottom:35},
 xAxis:{type:'category',data:rt.map(x=>x.name)},
 yAxis:{type:'value',name:'r',min:-1,max:1},
 series:[
  {name:'全样本',type:'bar',data:rt.map(x=>x.r_all),itemStyle:{color:C.accent}},
  {name:'剔除2025Q1/Q2',type:'bar',data:rt.map(x=>x.r_ex),itemStyle:{color:C.warn}}
 ]});

// 季度收益表
let qh='<tr><th>季度</th><th>销量环比</th><th>股价季收益</th><th>方向</th></tr>';
D.p2_volume_path.q_returns.forEach(x=>{
 const opp=x.vol_chg_pct*x.px_ret_pct<0;
 qh+='<tr><td>'+x.quarter+'</td><td class="num '+(x.vol_chg_pct>0?'red':'green')+'">'+rfmt(x.vol_chg_pct)+'%</td>'+
    '<td class="num '+(x.px_ret_pct>0?'red':'green')+'">'+rfmt(x.px_ret_pct)+'%</td><td>'+(opp?'<span class="bad">相反</span>':'同向')+'</td></tr>';
});
document.getElementById('qretTable').innerHTML=qh;

// 传导链
const cl=D.p3_price_path.chain_links;
const names=Object.keys(cl);
echarts.init(document.getElementById('chainChart')).setOption({
 tooltip:{trigger:'axis'},grid:{left:60,right:30,top:30,bottom:80},
 xAxis:{type:'category',data:names,axisLabel:{rotate:22,fontSize:10,interval:0}},
 yAxis:{type:'value',name:'|r|',min:0,max:1},
 series:[{type:'bar',data:names.map(n=>Math.abs(cl[n].best_r||0)),
  itemStyle:{color:p=>Math.abs(cl[names[p.dataIndex]].best_r||0)>=0.6?C.up:(Math.abs(cl[names[p.dataIndex]].best_r||0)>=0.4?C.accent:C.warn)},
  label:{show:true,position:'top',formatter:p=>rfmt(cl[names[p.dataIndex]].best_r)}}]});
let ch='<tr><th>传导环节</th><th>最优|r|</th><th>读法（时滞方向）</th></tr>';
names.forEach(n=>{const x=cl[n];
 ch+='<tr><td>'+n+'</td><td class="num">'+rfmt(x.best_r)+'</td><td>'+x.reading+'</td></tr>';});
document.getElementById('chainTable').innerHTML=ch;

// 事件窗口
const ev=D.p1_event_window;
const winLabels=['前8周','前4周','后4周','后8周','后12周'];
const evSeries=ev.map(e=>({name:e.label.slice(0,14),type:'line',
 data:winLabels.map(l=>e.returns[l]?e.returns[l].pct:null),symbolSize:7}));
echarts.init(document.getElementById('eventChart')).setOption({
 tooltip:{trigger:'axis',valueFormatter:v=>v===null?'—':(v>0?'+':'')+v+'%'},legend:{type:'scroll',top:0,textStyle:{fontSize:10}},
 grid:{left:55,right:25,top:50,bottom:35},xAxis:{type:'category',data:winLabels},
 yAxis:{type:'value',name:'累计收益%'},series:evSeries});
let eh='<tr><th>事件</th><th>类型</th><th>基准日/价</th>'+winLabels.map(l=>'<th>'+l+'</th>').join('')+'</tr>';
ev.forEach(e=>{
 eh+='<tr><td>'+e.label+'</td><td><span class="tag '+(e.kind==='自身扩产'?'self':'glob')+'">'+e.kind+'</span></td>'+
  '<td>'+e.base_date+' / '+e.base_close+'</td>'+
  winLabels.map(l=>{const r=e.returns[l];return '<td class="num '+(r?(r.pct>0?'red':'green'):'')+'">'+(r?rfmt(r.pct)+'%':'—')+'</td>';}).join('')+'</tr>';
});
document.getElementById('eventTable').innerHTML=eh;

// 缺口
const gp=D.gap;
echarts.init(document.getElementById('gapChart')).setOption({
 tooltip:{trigger:'axis'},grid:{left:50,right:25,top:30,bottom:35},
 xAxis:{type:'category',data:gp.map(g=>g.year+'E')},yAxis:{type:'value',name:'万吨'},
 series:[{type:'line',data:gp.map(g=>g.gap),smooth:true,lineStyle:{color:C.warn,width:3},
  itemStyle:{color:C.warn},symbolSize:9,label:{show:true}}]});

// 产能管线
let ph='<tr><th>项目</th><th>产能</th><th>时点</th><th>状态</th></tr>';
D.pipeline.forEach(p=>{ph+='<tr><td>'+p.project+'</td><td class="num">+'+p.capacity+'</td><td>'+p.timing+'</td><td>'+p.status+'</td></tr>';});
document.getElementById('pipeTable').innerHTML=ph;

document.getElementById('disc').innerHTML=
 '<b>传导逻辑与免责</b>：产能→股价不是单线条。量路径（自身扩产放量）与价路径（全球供给压价差）方向相反，'
 '叠加预期路径（股价领先净利2季）提前定价。本报告的负相关/领先滞后均为小样本（8-12季）方向性观察，'
 '剔除极端点用于识别伪相关，<b>不构成因果结论或买卖建议</b>。供需缺口口径需原始报告确认，规划产能≠实际投产。';
</script>
</body>
</html>
"""


if __name__ == "__main__":
    build()
