#!/usr/bin/env python3
"""生成《万华化学 季度产能利用→股价传导跟踪》HTML 报告。"""
from pathlib import Path
import json

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/global-supply-demand/quarterly-capacity.json"
OUT = BASE / "wiki/06-invest/13-market-views/600309-quarterly-capacity.html"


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
<title>万华化学 季度产能利用→股价传导</title>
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
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:12px;margin:14px 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.kpi .v{font-size:22px;font-weight:700}.kpi .l{font-size:12px;color:var(--sub);margin-top:2px}
.blue{color:var(--accent)}.red{color:var(--up)}.green{color:var(--down)}.warn{color:var(--warn)}
table{width:100%;border-collapse:collapse;font-size:12px}th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{background:#f0f3f8;color:var(--sub);font-weight:600}td.num{text-align:right;font-variant-numeric:tabular-nums}
.chart{width:100%;height:360px}
.note{font-size:11.5px;color:var(--sub);margin-top:8px}
.bad{color:var(--down);font-weight:700}.good{color:var(--up);font-weight:700}
.tag{display:inline-block;font-size:10px;padding:1px 7px;border-radius:9px;margin-right:4px}
.tag.self{background:#e6f7ee;color:#117a46}.tag.peer{background:#fff2e0;color:#b26a00}
.tag.expand{background:#eef3ff;color:var(--accent)}.tag.maint{background:#f0f3f8;color:var(--sub)}
.disc{background:#fff8f0;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:12px;color:#8a5a12;margin-top:26px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:800px){.grid2{grid-template-columns:1fr}}
</style>
</head>
<body>
<div class="wrap">
<h1>万华化学（600309）季度产能利用 → 股价传导跟踪</h1>
<div class="sub">按月拿不到产能 → 落到季度：单季产量(产能释放代理) · 产销率(需求消化) · 装置事件 · 量-价-利-股价 | 生成 <span id="gen"></span></div>

<div class="boundary" id="boundary"></div>

<div class="card tldr"><h3>一眼看懂</h3><div id="tldr"></div></div>

<div class="kpis" id="kpis"></div>

<h2>1. 为什么落到季度、用什么代理</h2>
<div class="card" id="why"></div>

<h2>2. 季度面板：单季产量 / 产销率 / 价差 / 净利 / 股价</h2>
<div class="card"><div id="panelChart" class="chart" style="height:420px"></div>
<div class="note">单季产量=聚氨酯系列累计差分（2023Q2为H1累计非单季，剔除）；灰区=2025Q1/Q2股价极端下跌期。</div></div>
<div class="card"><table id="panelTable"></table></div>

<h2>3. 传导检验：全样本 vs 剔除极端点</h2>
<div class="card"><div id="linkChart" class="chart" style="height:400px"></div>
<div class="note">同一对变量的全样本 r 与剔除2025Q1/Q2后 r 对比。两者同号且接近=稳健；幅度骤变/反号=不稳定或伪相关。</div></div>
<div class="card"><table id="linkTable"></table></div>

<h2>4. 装置事件按季度归入（供给扰动台账）</h2>
<div class="card"><table id="eventTable"></table>
<div class="note">来自做T事件日历 §7 台账（带日期）。<b>本企业投产=量增（偏多）、同行投产=价压（偏空）、检修/退出=供给收缩（价利好）</b>——方向相反别混。实时状态需外部核实。</div></div>

<h2>5. 传导读法：产能如何走到股价</h2>
<div class="card" id="reading"></div>

<div class="disc" id="disc"></div>
<div class="note" style="margin-top:14px">关联：<a href="600309-capacity-transmission.html">产能→股价（事件代理版）</a> · <a href="600309-global-supply-demand.html">全球供需平衡</a> · <a href="600309-transmission-chain.html">量-价-利润-股价传导链</a> · <a href="600309-trading-event-calendar.md">做T事件规则/供给台账§7</a></div>
</div>

<script>
const D = __PAYLOAD__;
const C={accent:'#2b5cff',up:'#d93a3a',down:'#1a9c5b',warn:'#e8901a',sub:'#5a6478'};
const fv=(x)=>(x===null||x===undefined)?'—':x;
const rf=x=>x===null?'—':(x>0?'+':'')+x;
document.getElementById('gen').textContent=D.meta.generated;

// 边界
document.getElementById('boundary').innerHTML='<b>🚨 数据诚实声明</b>：'+D.meta.boundary;

// 链接检索
const L={};
D.links.forEach(l=>L[l.label]=l);
const lProdNp=L['单季产量 → 归母净利'],lProdPx=L['单季产量 → 季末股价'],
      lSellPx=L['单季销量 → 季末股价'],lRateGm=L['产销率 → 毛利率'],lGmPx=L['毛利率 → 季末股价(同步)'];

// KPI
const kpis=[
  ['单季产量→净利',rf(lProdNp.ex.r),'剔极端r｜n='+lProdNp.ex.n+' 稳健正'],
  ['单季产量→股价',rf(lProdPx.ex.r),'剔极端r｜放量≠股价利好'],
  ['产销率→毛利率',rf(lRateGm.ex.r),'剔极端r｜以量补价实证'],
  ['聚氨酯单季产量','136→180万吨','2024Q1→2026Q3'],
  ['万华MDI产能','380→450万吨','福建技改+70'],
  ['样本','9个单季','2024Q1-2026Q3'],
];
document.getElementById('kpis').innerHTML=kpis.map(k=>
  '<div class="kpi"><div class="v blue">'+k[1]+'</div><div class="l">'+k[0]+'<br>'+k[2]+'</div></div>').join('');

// 一眼看懂
document.getElementById('tldr').innerHTML=
 '<p><b>落到季度后，传导链分两段、方向相反：</b></p>'+
 '<p>① <b>产能释放 → 净利（成立）</b>：单季产量136→180万吨，与归母净利<b class="good">稳健正相关 r='+lProdNp.ex.r+'</b>（剔极端后仍 '+lProdNp.ex.r+'）。产能爬坡确实转化为利润。</p>'+
 '<p>② <b>产量 → 股价（不成立甚至反向）</b>：单季产量 vs 股价 <b class="bad">r='+lProdPx.ex.r+'</b>、单季销量 <b class="bad">r='+lSellPx.ex.r+'</b>（均剔极端）。市场不为"放量"买单。</p>'+
 '<p>③ <b>根因在"以量补价"</b>：产销率 vs 毛利率 <b class="bad">r='+lRateGm.ex.r+'</b>——产销率越高往往意味着在降价放量，毛利率被压。而股价跟的是毛利率（领先2季 r=0.722，见传导链报告），不是产量本身。</p>'+
 '<p><b>结论</b>：季度跟踪产能，看产量确认基本面（净利），但不能用产量预测股价；股价要盯毛利率拐点与价差，供给端看"新增 vs 退出"赛跑。</p>';

// 为什么落季度
document.getElementById('why').innerHTML=
 '<p>你提出"跟踪不到月就采用季"——落实如下：<b>月度产能连续序列属付费库拿不到</b>，万华也<b>不披露设计产能季度表</b>（标的页已登记"⏳待人工、年报仅定性表述"）。</p>'+
 '<table style="margin-top:10px"><tr><th>你要的</th><th>本库可得的季度代理</th><th>怎么算</th></tr>'+
 '<tr><td>每月产能</td><td>单季产量（聚氨酯系列）</td><td>公告累计量差分：Q2=本季累计−上季累计，Q1直接取</td></tr>'+
 '<tr><td>产能利用率</td><td>产销率 = 销量/产量</td><td>不硬造设计产能分母，用产销率看需求消化</td></tr>'+
 '<tr><td>供给扰动</td><td>装置事件按季归入</td><td>做T台账§7带日期事件：检修/复产/投产/退出</td></tr>'+
 '<tr><td>股价</td><td>季末收盘</td><td>周线转季末（复用传导链口径）</td></tr></table>'+
 '<div class="note">🚨 单季产量是<b>产能释放结果</b>的代理，不是设计产能本身；聚氨酯系列含MDI/TDI/聚醚，口径≠纯MDI。</div>';

// 季度面板图
const cr=D.rows.filter(r=>r.is_clean);
echarts.init(document.getElementById('panelChart')).setOption({
 tooltip:{trigger:'axis'},legend:{data:['单季产量(万吨)','单季销量(万吨)','产销率(%)','季末股价(元)'],top:0},
 grid:{left:60,right:60,top:45,bottom:55},
 xAxis:{type:'category',data:cr.map(r=>r.quarter),axisLabel:{rotate:30,fontSize:10}},
 yAxis:[{type:'value',name:'万吨',min:100,max:200},{type:'value',name:'%/元',min:40,max:110}],
 series:[
  {name:'单季产量(万吨)',type:'bar',data:cr.map(r=>r.prod_wt),itemStyle:{color:C.accent},barWidth:16},
  {name:'单季销量(万吨)',type:'bar',data:cr.map(r=>r.sell_wt),itemStyle:{color:'#8fa9ff'},barWidth:16},
  {name:'产销率(%)',type:'line',yAxisIndex:1,data:cr.map(r=>r.sell_rate_pct),smooth:true,lineStyle:{color:C.warn,width:2},itemStyle:{color:C.warn},symbolSize:6},
  {name:'季末股价(元)',type:'line',yAxisIndex:1,data:cr.map(r=>r.price_qend),smooth:true,lineStyle:{color:C.up,width:2},itemStyle:{color:C.up},symbolSize:6,
   markArea:{silent:true,itemStyle:{color:'rgba(150,150,150,.10)'},data:[[{xAxis:'2025Q1'},{xAxis:'2025Q2'}]]}}
 ]});

// 面板表
let ph='<tr><th>季度</th><th>单季产量</th><th>单季销量</th><th>产销率</th><th>价差(元/吨)</th><th>毛利率</th><th>归母(亿)</th><th>季末股价</th></tr>';
D.rows.forEach(r=>{
 const cls=r.is_clean?'':'style="opacity:.5"';
 ph+='<tr '+cls+'><td>'+r.quarter+(r.note?' <span class="note">'+r.note+'</span>':'')+'</td>'+
  '<td class="num">'+fv(r.prod_wt)+'</td><td class="num">'+fv(r.sell_wt)+'</td>'+
  '<td class="num">'+fv(r.sell_rate_pct)+'%</td><td class="num">'+fv(r.spread)+'</td>'+
  '<td class="num">'+fv(r.gm_pct)+'%</td><td class="num">'+fv(r.np_yi)+'</td><td class="num">'+fv(r.price_qend)+'</td></tr>';
});
document.getElementById('panelTable').innerHTML=ph;

// 传导检验图
const lk=D.links;
echarts.init(document.getElementById('linkChart')).setOption({
 tooltip:{trigger:'axis',valueFormatter:v=>v===null?'—':v},legend:{data:['全样本r','剔极端r'],top:0},
 grid:{left:55,right:25,top:45,bottom:95},
 xAxis:{type:'category',data:lk.map(l=>l.label),axisLabel:{rotate:24,fontSize:9,interval:0}},
 yAxis:{type:'value',name:'r',min:-1,max:1},
 series:[
  {name:'全样本r',type:'bar',data:lk.map(l=>l.all.r),itemStyle:{color:C.accent}},
  {name:'剔极端r',type:'bar',data:lk.map(l=>l.ex.r),itemStyle:{color:C.warn}}
 ]});
let lh='<tr><th>传导对</th><th>全样本r(n)</th><th>剔极端r(n)</th><th>判读</th></tr>';
lk.forEach(l=>{
 const stable=(l.all.r!==null&&l.ex.r!==null&&l.all.r*l.ex.r>0&&Math.abs(l.all.r-l.ex.r)<0.35);
 const jd=stable?'<span class="good">稳健</span>':'<span class="bad">不稳定/需警惕</span>';
 lh+='<tr><td>'+l.label+'</td><td class="num">'+rf(l.all.r)+' ('+l.all.n+')</td><td class="num">'+rf(l.ex.r)+' ('+l.ex.n+')</td><td>'+jd+'</td></tr>';
});
document.getElementById('linkTable').innerHTML=lh;

// 事件表
let eh='<tr><th>日期</th><th>季度</th><th>主体</th><th>类型</th><th>产能(万吨)</th><th>事件</th><th>方向</th></tr>';
D.events.forEach(e=>{
 const ac=e.actor==='万华'?'self':'peer';
 const tp=(e.type==='投产'||e.type==='新厂'||e.type==='技改')?'expand':'maint';
 const dirCls=e.dir.indexOf('利空')>=0?'bad':(e.dir.indexOf('利好')>=0?'good':'blue');
 eh+='<tr><td>'+e.date+'</td><td>'+e.quarter+'</td><td><span class="tag '+ac+'">'+e.actor+'</span></td>'+
  '<td><span class="tag '+tp+'">'+e.type+'</span></td><td class="num">'+fv(e.cap_wt)+'</td>'+
  '<td>'+e.desc+'</td><td class="'+dirCls+'">'+e.dir+'</td></tr>';
});
document.getElementById('eventTable').innerHTML=eh;

// 传导读法
const sn=D.supply_notes;
document.getElementById('reading').innerHTML=
 '<p><b>季度跟踪的正确姿势（三步）：</b></p>'+
 '<p>① <b>看单季产量确认基本面</b>：产量爬坡（136→180万吨）与净利稳健正相关（r='+lProdNp.ex.r+'），说明产能释放真实转化为利润。这是"公司变好"的证据。</p>'+
 '<p>② <b>但别用产量推股价</b>：产量/销量与股价剔极端后均为负相关（'+lProdPx.ex.r+' / '+lSellPx.ex.r+'）。市场买的是"价差×毛利率"的预期，不是绝对产量。</p>'+
 '<p>③ <b>盯产销率看是否"以量补价"</b>：产销率↑而毛利率↓（r='+lRateGm.ex.r+'）时，放量是靠降价换来的，毛利率将被压、股价滞后2季承压；反之产销率温和+价差走扩才是健康的量价齐升。</p>'+
 '<p><b>供给端赛跑</b>：'+sn.message+'。'+sn.wh_mdi_capacity+'；'+sn.global_mdi_capacity+'。季度装置事件（第4节）用于判断短期供给脉冲：同行检修/退出利多价差、同行投产利空价差、本企业投产偏量增。</p>'+
 '<div class="note">🚨 当前阶段（复用传导链）：2026前三季归母同比大增，但MDI-纯苯价差处38.5%低位（8642元/吨），'
 '说明净利改善主要非MDI价差驱动（石化/新材料贡献为主），价差代理解释力有限——更印证"产量→净利成立、产量/价差→股价需经毛利率拐点"。</div>';

document.getElementById('disc').innerHTML=
 '<b>免责</b>：单季产量为公告累计差分（聚氨酯系列口径，含MDI/TDI/聚醚），非设计产能、非纯MDI；产销率非产能利用率。'
 '装置事件来自做T台账（公开信息转述），实时状态需外部核实。相关为9个单季小样本的方向性观察，'
 '剔除极端点用于识别伪相关，<b>不构成因果结论或买卖建议</b>。市场有风险，投资需谨慎。';
</script>
</body>
</html>
"""


if __name__ == "__main__":
    build()
