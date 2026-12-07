#!/usr/bin/env python3
"""生成《万华化学 量-价-利润-股价传导链》HTML 研报。

数据来自 transmission_chain.json（量价面板+时滞）+ analysis.json（原料期货相关）。
2026-12-03 新增。图表 JSON 注入，守界：样本小、代理口径、非买卖信号。
"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/triad"
OUT = BASE / "wiki/06-invest/13-market-views/600309-transmission-chain.html"


def build_payload():
    tc = json.loads((DATA / "transmission_chain.json").read_text(encoding="utf-8"))
    an = json.loads((DATA / "analysis.json").read_text(encoding="utf-8"))
    return {
        "rows": tc["rows"], "links": tc["links"], "stage": tc["current_stage"],
        "boundary": tc["boundary"],
        "materialCorr": {k: v["corr"] for k, v in an["corr"].items()},
    }


def build():
    p = build_payload()
    html = HTML_TMPL.replace("__PAYLOAD__", json.dumps(p, ensure_ascii=False))
    OUT.write_text(html, encoding="utf-8")
    print(f"生成 {OUT} ({len(html)} 字符)")


HTML_TMPL = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>万华化学 量-价-利润-股价传导链</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>
<style>
:root{--bg:#f7f8fa;--card:#fff;--ink:#1a2233;--sub:#5a6478;--line:#e3e7ee;--up:#d93a3a;--down:#1a9c5b;--accent:#2b5cff;--warn:#e8901a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65}
.wrap{max-width:1200px;margin:0 auto;padding:28px 22px 60px}
h1{font-size:26px;margin:0 0 6px}h2{font-size:19px;margin:34px 0 14px;padding-left:11px;border-left:4px solid var(--accent)}
.sub{color:var(--sub);font-size:13px;margin-bottom:20px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:16px;box-shadow:0 1px 3px rgba(20,30,50,.04)}
.tldr{background:linear-gradient(135deg,#eef3ff,#f8faff);border:1px solid #cddcff}
.tldr h3{margin:0 0 10px;color:var(--accent)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin:14px 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.kpi .v{font-size:24px;font-weight:700}.kpi .l{font-size:12px;color:var(--sub);margin-top:2px}
.red{color:var(--up)}.green{color:var(--down)}.blue{color:var(--accent)}
table{width:100%;border-collapse:collapse;font-size:12.5px}th,td{padding:8px 9px;border-bottom:1px solid var(--line);text-align:left}
th{background:#f0f3f8;color:var(--sub);font-weight:600}td.num{text-align:right;font-variant-numeric:tabular-nums}
.chart{width:100%;height:380px}
.note{font-size:12px;color:var(--sub);margin-top:8px}
.tag{display:inline-block;font-size:11px;padding:2px 8px;border-radius:10px;background:#eef3ff;color:var(--accent);margin-right:4px}
.tag.warn{background:#fff2e0;color:#b26a00}.tag.g{background:#e6f7ee;color:#117a46}
.chain{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:12px 0}
.chain .node{background:#eef3ff;border:1px solid #cddcff;border-radius:9px;padding:10px 14px;font-size:13px;min-width:130px}
.chain .node b{display:block;color:var(--accent);font-size:14px}
.chain .arrow{color:var(--sub);font-size:12px;text-align:center}
.rule{display:flex;gap:12px;align-items:flex-start;margin:10px 0}.rule .n{flex:0 0 26px;height:26px;border-radius:50%;background:var(--accent);color:#fff;text-align:center;line-height:26px;font-size:13px;font-weight:700}
.disc{background:#fff8f0;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:12px;color:#8a5a12;margin-top:26px}
.stage{background:#fff6e8;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:13px;color:#8a5a12;margin-bottom:16px}
</style>
</head>
<body>
<div class="wrap">
<h1>万华化学（600309）量-价-利润-股价传导链</h1>
<div class="sub">原料价 → 制品价差 → 单吨毛利×销量(吨) → 归母净利 → 股价，逐级时滞 | 季度频率 | 生成 <span id="gen"></span></div>

<div class="stage" id="stageBox"></div>

<div class="card tldr">
<h3>一句话结论</h3>
<div id="tldr"></div>
</div>

<div class="kpis" id="kpis"></div>

<h2>1. 传导链结构与时滞（每级最优滞后）</h2>
<div class="card">
<div class="chain" id="chainBox"></div>
<div class="note">k&gt;0 表示链尾变量领先链首变量 k 季；k&lt;0 表示链首领先链尾。红=正相关、绿=负相关（A股习惯）。样本 8-12 季，仅方向性观察。</div>
<table style="margin-top:12px"><thead><tr><th>传导环节</th><th class="num">最优滞后k</th><th class="num">相关系数r</th><th class="num">样本n</th><th>解读</th></tr></thead><tbody id="linkTbl"></tbody></table>
</div>

<h2>2. 量（万吨）与价差（元/吨）：单季差分</h2>
<div class="card">
<div id="chart1" class="chart"></div>
<div class="note">量=聚氨酯系列产量/销量，由累计公告差分出单季；价差=聚合MDI价−纯苯价（公告同季口径）。2023Q1/Q2 量数据公告未解析到，留空不臆造。</div>
</div>

<h2>3. 价差×销量 → 毛利代理 → 归母净利</h2>
<div class="card">
<div id="chart2" class="chart"></div>
<div class="note">毛利代理=价差×聚氨酯销量（亿元），是简化模型：未含动力煤/乙烷/石脑油成本，也未含石化/新材料板块，故与真实归母有系统性差异。</div>
</div>

<h2>4. 归母净利 → 季末股价：股价领先业绩约2季</h2>
<div class="card">
<div id="chart3" class="chart"></div>
<div class="note">季末股价取周线当季最后一周收盘。图中把净利右移2季与股价对比，观察"股价提前反映业绩"的形态。</div>
</div>

<h2>5. 争辩与守界</h2>
<div class="card">
<div class="rule"><div class="n">1</div><div><b>链条不是单线的：2026 年净利改善主要不由 MDI 价差驱动。</b> <span id="r1"></span>价差代理在 2026 年解释力有限，必须看石化/新材料分板块毛利率——这是本模型最大的证伪点。</div></div>
<div class="rule"><div class="n">2</div><div><b>时滞方向不矛盾：毛利率领先股价2季，股价领先净利2季。</b> <span id="r2"></span>合起来是"市场先看价差/毛利率定价，业绩报表滞后确认"，符合预期定价逻辑。</div></div>
<div class="rule"><div class="n">3</div><div><b>样本量小，相关仅方向性。</b> 8-12 季的 Pearson 相关易受个别季度扰动；本报告用互相关找最优滞后，不给回归系数、不给目标价、不构成买卖信号。</div></div>
<div class="rule"><div class="n">4</div><div><b>代理口径红线。</b> 价差=聚合MDI−纯苯是简化单吨成本代理；公告量含系列间内部使用量、收入含贸易；纯苯价个别季度（如2024Q1）正则未解析到，留空不补。</div></div>
</div>

<h2>6. 关联</h2>
<div class="card">
<ul>
<li>原料价格联动（10品种连续序列相关）→ 本报告上游：原料价格的周度规律</li>
<li>汇率→收益→股价传导链 → 利润表扰动与折算路径（海外收入47.4%、2025Q2起衍生对冲、账面≠净敞口）</li>
<li>做T事件联动提醒（E01–E20）→ 本报告的下游应用：把时滞规律落到具体事件观察</li>
<li>全链条变量地图 → 十环节全景（现货价轨道A vs 股价轨道B 分开）</li>
<li>数据：`04-meta/triad/operating_panel.json`（公告量价面板）+ `transmission_chain.json`（传导链与时滞）</li>
</ul>
</div>

<div class="disc" id="disc"></div>
</div>

<script>
const D = __PAYLOAD__;
const C = {up:'#d93a3a',down:'#1a9c5b',blue:'#2b5cff',orange:'#e8901a',gray:'#8a94a6',purple:'#8b5cf6'};
document.getElementById('gen').textContent = new Date().toLocaleString('zh-CN');
const rows = D.rows, links = D.links, st = D.stage;
const f = (x)=> x===null||x===undefined ? '—' : (x>0?'+':'')+x;
const cls = (x)=> x===null||x===undefined ? '' : (x>=0.3?'red':(x<=-0.3?'green':''));

document.getElementById('stageBox').innerHTML = '<b>当前传导阶段（机械判据）</b>：'+st.reading+
  '<br>价差最新 '+st.spread_latest+' 元/吨（样本 '+st.spread_pos_pct+'% 分位）；归母最新 '+st.np_latest+' 亿（同比 '+f(st.np_yoy_pct)+'%）。'+
  '<br><b>关键保留</b>：'+st.key_caveat;

const lk = Object.keys(links);
document.getElementById('tldr').innerHTML =
  '传导链逐级可测，但<b>每级都有时滞且样本小</b>：纯苯价→MDI制品价同步(r≈'+
  f(links['纯苯价→MDI制品价']?.best_r)+')，价差→毛利代理同步(r≈'+f(links['价差→毛利代理']?.best_r)+')，'+
  '而<b>股价领先净利约2季</b>(r≈'+f(links['归母净利→季末股价']?.best_r)+')。'+
  '当前价差处低位但净利同比高增，说明链条已非MDI价差单驱动。';

document.getElementById('kpis').innerHTML = [
  {v:f(links['纯苯价→MDI制品价']?.best_r), l:'纯苯→MDI价 同步相关', c:'blue'},
  {v:f(links['价差→毛利代理']?.best_r), l:'价差→毛利代理 同步相关', c:'red'},
  {v:(links['归母净利→季末股价']?.best_k ?? '—')+'季', l:'股价领先净利', c:'green'},
  {v:st.spread_pos_pct+'%', l:'MDI价差样本分位', c:'orange'},
].map(k=>'<div class="kpi"><div class="v '+k.c+'">'+k.v+'</div><div class="l">'+k.l+'</div></div>').join('');

// 链条可视化
const nodeNames=['原料价(纯苯)','制品价(MDI)','价差','销量(吨)','毛利代理','归母净利','季末股价'];
document.getElementById('chainBox').innerHTML = nodeNames.map((n,i)=>
  (i>0?'<div class="arrow">→<br><small>'+(links[Object.keys(links)[Math.min(i-1,Object.keys(links).length-1)]]?.best_k ?? '')+'</small></div>':'')+
  '<div class="node"><b>'+n+'</b>第'+(i+1)+'级</div>').join('');

document.getElementById('linkTbl').innerHTML = lk.map(k=>{
  const v=links[k];
  return '<tr><td>'+k+'</td><td class="num">'+v.best_k+'</td><td class="num '+cls(v.best_r)+'">'+f(v.best_r)+
    '</td><td class="num">'+v.n_a+'/'+v.n_b+'</td><td>'+v.reading+'</td></tr>';
}).join('');

const q = rows.map(r=>r.quarter);
const num = (field)=>rows.map(r=>r[field] ?? null);

// 图1 量+价差
echarts.init(document.getElementById('chart1')).setOption({
  tooltip:{trigger:'axis'},legend:{data:['聚氨酯销量(万吨)','聚氨酯产量(万吨)','价差(元/吨)'],type:'scroll'},
  grid:{left:55,right:60,top:40,bottom:45},xAxis:{type:'category',data:q},
  yAxis:[{type:'value',name:'万吨'},{type:'value',name:'元/吨'}],
  series:[
    {name:'聚氨酯销量(万吨)',type:'bar',data:num('sell_wt'),itemStyle:{color:C.blue}},
    {name:'聚氨酯产量(万吨)',type:'bar',data:num('prod_wt'),itemStyle:{color:C.gray}},
    {name:'价差(元/吨)',type:'line',yAxisIndex:1,data:num('spread_yuan_t'),symbol:'circle',lineStyle:{width:2.5,color:C.up},itemStyle:{color:C.up}}
  ]
});
// 图2 毛利代理 vs 真实归母
echarts.init(document.getElementById('chart2')).setOption({
  tooltip:{trigger:'axis'},legend:{data:['毛利代理(亿)','归母净利(亿)','真实毛利润(亿)'],type:'scroll'},
  grid:{left:55,right:20,top:40,bottom:45},xAxis:{type:'category',data:q},yAxis:{type:'value',name:'亿元'},
  series:[
    {name:'毛利代理(亿)',type:'bar',data:num('gross_proxy_yi'),itemStyle:{color:C.orange}},
    {name:'归母净利(亿)',type:'line',data:num('np_yi'),symbol:'circle',lineStyle:{width:2.5,color:C.up},itemStyle:{color:C.up}},
    {name:'真实毛利润(亿)',type:'line',data:num('gross_profit_yi'),symbol:'circle',lineStyle:{width:1.5,color:C.gray},itemStyle:{color:C.gray}}
  ]
});
// 图3 净利右移2季 vs 股价
const npSeries = num('np_yi');
const npShift2 = [null,null].concat(npSeries.slice(0,-2));
echarts.init(document.getElementById('chart3')).setOption({
  tooltip:{trigger:'axis'},legend:{data:['季末股价(元)','归母净利(右移2季,亿)','归母净利(当季,亿)'],type:'scroll'},
  grid:{left:55,right:60,top:40,bottom:45},xAxis:{type:'category',data:q},
  yAxis:[{type:'value',name:'元'},{type:'value',name:'亿'}],
  series:[
    {name:'季末股价(元)',type:'line',data:num('price_qend'),symbol:'circle',lineStyle:{width:2.5,color:C.blue},itemStyle:{color:C.blue}},
    {name:'归母净利(右移2季,亿)',type:'line',yAxisIndex:1,data:npShift2,symbol:'circle',lineStyle:{width:2,color:C.up},itemStyle:{color:C.up}},
    {name:'归母净利(当季,亿)',type:'line',yAxisIndex:1,data:npSeries,symbol:'none',lineStyle:{width:1,type:'dashed',color:C.gray},itemStyle:{color:C.gray}}
  ]
});

document.getElementById('r1').textContent = 'MDI-纯苯价差最新 '+st.spread_latest+' 元/吨，处样本 '+st.spread_pos_pct+'% 分位；但归母同比 '+f(st.np_yoy_pct)+'%。价差↓而利润↑的背离，指向石化/新材料贡献。';
const npLink=links['归母净利→季末股价']||{}, gmLink=links['毛利率→季末股价']||{};
document.getElementById('r2').textContent = '毛利率→股价 k='+gmLink.best_k+'(r='+f(gmLink.best_r)+')，股价→净利 k='+npLink.best_k+'(r='+f(npLink.best_r)+')，间隔均约2季。';
document.getElementById('disc').innerHTML = '<b>免责声明</b>：以上基于公开公告与量化分析的规律为统计观察，样本小、含代理口径，不构成投资建议或目标价。市场有风险，投资需谨慎。过往表现不预示未来收益。';
</script>
</body>
</html>
"""


if __name__ == "__main__":
    build()
