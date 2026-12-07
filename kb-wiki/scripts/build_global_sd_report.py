#!/usr/bin/env python3
"""生成《万华化学 全球化学制品供需平衡》HTML 报告。

数据来自 global-sd.json。核心：数据分层展示（L1年度/L2月度出口/L3截面/L4价格点位/L5产能管线/L6公司量），
每个维度明确标注可得性——公开只有年度口径+真实月度出口+库存截面+价格点位，
全球月度产量/需求/库存连续序列需付费库，不臆造。
"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/global-supply-demand/global-sd.json"
OUT = BASE / "wiki/06-invest/13-market-views/600309-global-supply-demand.html"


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
<title>万华化学 全球化学制品供需平衡</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>
<style>
:root{--bg:#f7f8fa;--card:#fff;--ink:#1a2233;--sub:#5a6478;--line:#e3e7ee;--accent:#2b5cff;--warn:#e8901a;--up:#d93a3a;--down:#1a9c5b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65}
.wrap{max-width:1200px;margin:0 auto;padding:28px 22px 60px}
h1{font-size:26px;margin:0 0 6px}h2{font-size:19px;margin:34px 0 14px;padding-left:11px;border-left:4px solid var(--accent)}
.sub{color:var(--sub);font-size:13px;margin-bottom:20px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:16px;box-shadow:0 1px 3px rgba(20,30,50,.04)}
.tldr{background:linear-gradient(135deg,#eef3ff,#f8faff);border:1px solid #cddcff}
.tldr h3{margin:0 0 10px;color:var(--accent)}
.boundary{background:#fff8f0;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:13px;color:#8a5a12;margin-bottom:16px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:12px;margin:14px 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.kpi .v{font-size:23px;font-weight:700}.kpi .l{font-size:12px;color:var(--sub);margin-top:2px}
.blue{color:var(--accent)}.red{color:var(--up)}.green{color:var(--down)}.warn{color:var(--warn)}
table{width:100%;border-collapse:collapse;font-size:12px}th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{background:#f0f3f8;color:var(--sub);font-weight:600}td.num{text-align:right;font-variant-numeric:tabular-nums}
.chart{width:100%;height:380px}
.note{font-size:11.5px;color:var(--sub);margin-top:8px}
.lv{display:inline-block;font-size:10px;padding:1px 7px;border-radius:9px;background:#eef3ff;color:var(--accent);margin-right:5px;font-weight:600}
.lv.paid{background:#fff2e0;color:#b26a00}
.tag{display:inline-block;font-size:10px;padding:1px 7px;border-radius:9px;margin-right:4px}
.tag.live{background:#e6f7ee;color:#117a46}.tag.plan{background:#fff2e0;color:#b26a00}.tag.done{background:#eef3ff;color:var(--accent)}
.disc{background:#fff8f0;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:12px;color:#8a5a12;margin-top:26px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:800px){.grid2{grid-template-columns:1fr}}
</style>
</head>
<body>
<div class="wrap">
<h1>万华化学（600309）全球化学制品供需平衡</h1>
<div class="sub">MDI/TDI/聚氨酯：全球产能格局 · 新增产能管线 · 年度供需 · 月度出口 · 库存分位 · 价格点位 | 生成 <span id="gen"></span></div>

<div class="boundary" id="boundary"></div>

<div class="card tldr"><h3>一眼看懂</h3><div id="tldr"></div></div>

<div class="kpis" id="kpis"></div>

<h2>1. 全球 MDI 产能格局（L1 年度）</h2>
<div class="grid2">
<div class="card"><div id="capPie" class="chart"></div><div class="note">全球产能约1112万吨（另一口径1155），CR5 86%~91%。万华450万吨居首。</div></div>
<div class="card"><div id="tdiBar" class="chart"></div><div class="note">全球TDI产能368万吨，万华147万吨（约40%）居首。数据层级 L1。</div></div>
</div>

<h2>2. 后续新增产能管线（L5 项目清单）</h2>
<div class="card"><table id="pipelineTable"></table>
<div class="note">2026-2028 全球新增约112万吨，其中中国80万吨（万华福建占70万吨）；2027-2029 增量有限（锦湖10万吨）。同时欧洲计划关停70-110万吨、韩国OCI终止TDI 5万吨——"新增+退出"双向重构。</div></div>

<h2>3. 全球供需平衡与缺口（L1 年度）</h2>
<div class="grid2">
<div class="card"><div id="demandChart" class="chart"></div><div class="note">全球MDI需求730→760→780万吨（2024-2026E）；供需缺口22/22/61万吨（2026-2028，国投证券口径）。</div></div>
<div class="card"><div id="gapChart" class="chart"></div><div class="note">缺口逐年扩大，但口径定义需原始报告确认——仅作方向参考，非精确预测。</div></div>
</div>

<h2>4. 中国月度出口（L2 真实月度 · 海关口径）</h2>
<div class="card"><div id="exportChart" class="chart"></div>
<div class="note">聚合MDI 5/6/7月出口 10.08/10.9/10.2万吨，同比 +49%/+56%/+59%；连续三个月超10万吨。1-7月累计60.71万吨(+27.41%)，纯MDI 7.31万吨(+0.07%)。<b>这是本报告中唯一的真实月度序列</b>。</div></div>

<h2>5. 库存与开工率（L3 截面）</h2>
<div class="grid2">
<div class="card"><table id="invTable"></table><div class="note">国内MDI库存6.4万吨，处2020年以来13.6%分位（华安证券）。库存是价格弹性的放大器。</div></div>
<div class="card"><table id="utilTable"></table><div class="note">开工率62%~90%区间波动，检修期供给收缩。此表为截面点位，非连续序列。</div></div>
</div>

<h2>6. 价格与价差（L4 时点/区间点位）</h2>
<div class="card"><div id="priceChart" class="chart"></div>
<div class="note">聚合MDI 2026：年初14000→4月高点20700→10月18400→12月18167元/吨。价差2010年以来71%~73%分位。<b>连续日/月基准价需生意社会员或卓创/隆众付费，此处只有时点。</b></div></div>
<div class="card"><table id="spreadTable"></table></div>

<h2>7. 数据可得性声明（必读）</h2>
<div class="card" id="availability"></div>

<div class="disc" id="disc"></div>
<div class="note" style="margin-top:14px">关联：<a href="600309-transmission-chain.html">量-价-利润-股价传导链</a> · <a href="600309-material-price-linkage.html">原料价格联动</a> · <a href="600309-fx-transmission.html">汇率传导链</a> · <a href="600309-trading-event-calendar.md">做T事件规则（E15/E16/E19）</a></div>
</div>

<script>
const D = __PAYLOAD__;
const C = {accent:'#2b5cff',up:'#d93a3a',down:'#1a9c5b',warn:'#e8901a',sub:'#5a6478',line:'#e3e7ee'};
const f = x => (x===null||x===undefined)?'—':x;

document.getElementById('gen').textContent = D.meta.generated;

// 数据边界
document.getElementById('boundary').innerHTML =
  '<b>🚨 数据分层声明</b>：你要的"全球每月产量/需求/库存/销量/价格"中，'+
  '<b>全球月度产量/需求/库存连续序列是卓创/隆众/ICIS付费数据，公开渠道拿不到</b>。'+
  '本报告严格按可得性分层：L1年度产能需求（研报）· L2月度出口（海关真实月度）· L3库存开工率截面 · L4价格时点 · L5产能管线 · L6公司季度量。'+
  '<b>不臆造连续月度序列</b>。';

// 一眼看懂
const cap = D.capacity, bal = D.balance, pr = D.price;
const capWt = cap.global_mdi_capacity_wt['2026_central'];
document.getElementById('tldr').innerHTML =
  '<p>全球MDI产能 <b>'+capWt+' 万吨/年</b>（CR5 86%~91%），需求 2026E <b>780 万吨</b>，'+
  '万华以 <b>450 万吨</b>（约34%）居首。供需缺口 2026-2028 为 22/22/61 万吨，'+
  '叠加欧洲关停70-110万吨——<b>寡头格局下供给端对价格高度敏感</b>。</p>'+
  '<p>月度可得的真实信号是<b>出口</b>：聚合MDI 5/6/7月连续超10万吨（同比+49%~+59%），'+
  '海外减产缺口由中国出口填补。库存处 <b>13.6% 分位低位</b>，是价格弹性的放大器。</p>'+
  '<p>价格强周期：聚合MDI年初14000→4月20700→12月18167元/吨；'+
  'MDI每涨1000元/吨→万华净利+25.7亿（敏感度口径）。价格与供需的传导链见关联报告。</p>';

// KPI
const kpis = [
  ['全球MDI产能', capWt+'万吨', 'CR5 86%~91%（L1）'],
  ['万华MDI产能', '450万吨', '全球约34%第一（L1）'],
  ['2026-28新增', '112万吨', '中国80万/万华70万（L5）'],
  ['聚合MDI 1-7月出口', '60.71万吨', '同比+27.41%（L2真实月度）'],
  ['国内MDI库存', '6.4万吨', '13.6%分位低位（L3）'],
  ['聚合MDI现价', '18167元/吨', '12-02生意社（L4点位）'],
];
document.getElementById('kpis').innerHTML = kpis.map(k=>
  '<div class="kpi"><div class="v blue">'+k[1]+'</div><div class="l">'+k[0]+'<br>'+k[2]+'</div></div>').join('');

// 产能饼图
const comps = cap.company_capacity_mdi;
echarts.init(document.getElementById('capPie')).setOption({
  tooltip:{trigger:'item',formatter:'{b}: {c}万吨 ({d}%)'},
  legend:{type:'scroll',bottom:0,textStyle:{fontSize:10}},
  series:[{type:'pie',radius:['35%','65%'],data:comps.map(c=>({name:c.company,value:c.capacity})),
    label:{formatter:'{b}\n{c}',fontSize:10}}]
});
const tdi = cap.global_tdi_capacity_wt.detail;
echarts.init(document.getElementById('tdiBar')).setOption({
  tooltip:{trigger:'axis'},grid:{left:90,right:30,top:20,bottom:30},
  xAxis:{type:'value',name:'万吨'},yAxis:{type:'category',data:Object.keys(tdi)},
  series:[{type:'bar',data:Object.values(tdi),itemStyle:{color:C.accent},barWidth:26,
    label:{show:true,position:'right'}}]
});

// 新增产能表
const pipe = cap.new_capacity_pipeline;
let ph = '<tr><th>项目</th><th>产能(万吨)</th><th>投产时点</th><th>状态</th><th>地区</th></tr>';
pipe.forEach(p=>{
  const cls = p.status==='规划'?'plan':(p.status==='在建'?'plan':(p.status==='已投产'?'done':'live'));
  ph += '<tr><td>'+p.project+'</td><td class="num">+'+p.capacity+'</td><td>'+p.timing+'</td><td><span class="tag '+cls+'">'+p.status+'</span></td><td>'+p.region+'</td></tr>';
});
document.getElementById('pipelineTable').innerHTML = ph;

// 需求 + 缺口
const dem = bal.annual_supply_demand.global_mdi_demand_wt;
echarts.init(document.getElementById('demandChart')).setOption({
  tooltip:{trigger:'axis'},grid:{left:55,right:30,top:30,bottom:35},
  xAxis:{type:'category',data:dem.map(d=>d.year+'E')},
  yAxis:{type:'value',name:'万吨',min:700},
  series:[{type:'bar',data:dem.map(d=>d.demand),itemStyle:{color:C.accent},barWidth:50,
    label:{show:true,position:'top'}}]
});
const gap = bal.annual_supply_demand.global_mdi_gap_wt;
echarts.init(document.getElementById('gapChart')).setOption({
  tooltip:{trigger:'axis'},grid:{left:55,right:30,top:30,bottom:35},
  xAxis:{type:'category',data:gap.map(g=>g.year+'E')},
  yAxis:{type:'value',name:'缺口万吨'},
  series:[{type:'line',data:gap.map(g=>g.gap),smooth:true,lineStyle:{color:C.warn,width:3},
    itemStyle:{color:C.warn},symbolSize:9,label:{show:true}}]
});

// 月度出口
const exp = bal.monthly_export_polymer_mdi;
echarts.init(document.getElementById('exportChart')).setOption({
  tooltip:{trigger:'axis'},legend:{data:['出口量(万吨)','同比(%)'],top:0},
  grid:{left:55,right:55,top:40,bottom:35},
  xAxis:{type:'category',data:exp.map(e=>e.month)},
  yAxis:[{type:'value',name:'万吨'},{type:'value',name:'同比%'}],
  series:[
    {name:'出口量(万吨)',type:'bar',data:exp.map(e=>e.wt),itemStyle:{color:C.accent},barWidth:45,label:{show:true,position:'top'}},
    {name:'同比(%)',type:'line',yAxisIndex:1,data:exp.map(e=>e.yoy_pct),lineStyle:{color:C.up,width:2},itemStyle:{color:C.up},symbolSize:8}
  ]
});

// 库存表
const inv = bal.inventory_snapshot;
let ih = '<tr><th>时点</th><th>数值</th><th>口径</th></tr>';
inv.forEach(x=>{ih += '<tr><td>'+x.date+'</td><td class="num">'+(x.wt?f(x.wt)+'万吨':'—')+'</td><td>'+x.basis+'</td></tr>';});
document.getElementById('invTable').innerHTML = ih;
const util = bal.utilization_snapshot;
let uh = '<tr><th>时点</th><th>品种</th><th>开工率</th></tr>';
util.forEach(x=>{uh += '<tr><td>'+x.date+'</td><td>'+x.product+'</td><td class="num">'+x.rate_pct+'%</td></tr>';});
document.getElementById('utilTable').innerHTML = uh;

// 价格点位
const pm = pr.polymer_mdi_2026, pure = pr.pure_mdi_2026;
// 纯MDI与聚合MDI的时点口径不同，只有"2026-05"可对齐（聚合18700 / 纯24200），
// 其余纯MDI点位（2026H1均价、Q2均价、2025-06）口径不同，不强行塞进同一x轴，避免误导。
const pureByPeriod = {};
pure.forEach(p=>{ if(p.period==='2026-05') pureByPeriod[p.period]=p.price; });
echarts.init(document.getElementById('priceChart')).setOption({
  tooltip:{trigger:'axis'},legend:{data:['聚合MDI','纯MDI(仅可对齐点)'],top:0},
  grid:{left:60,right:30,top:40,bottom:60},
  xAxis:{type:'category',data:pm.map(p=>p.period),axisLabel:{rotate:25,fontSize:10}},
  yAxis:{type:'value',name:'元/吨'},
  series:[
    {name:'聚合MDI',type:'line',data:pm.map(p=>p.price),connectNulls:true,lineStyle:{color:C.accent,width:2},itemStyle:{color:C.accent},symbolSize:7},
    {name:'纯MDI(仅可对齐点)',type:'scatter',data:pm.map(p=>pureByPeriod[p.period]||null),symbolSize:13,itemStyle:{color:C.warn}}
  ]
});
const sp = pr.spread_2026;
let sh = '<tr><th>指标</th><th>数值</th><th>说明</th></tr>'+
  '<tr><td>MDI年均价差</td><td class="num">'+sp.mdi_avg_spread+'元/吨</td><td>同比+'+sp.mdi_avg_spread_yoy_pct+'%，峰值'+sp.mdi_peak_spread+'</td></tr>'+
  '<tr><td>聚合MDI价差(8月)</td><td class="num">'+sp.polymer_mdi_spread_08+'</td><td>2010年以来'+sp.polymer_mdi_spread_pctile+'%分位</td></tr>'+
  '<tr><td>纯MDI价差(8月)</td><td class="num">'+sp.pure_mdi_spread_08+'</td><td>'+sp.pure_mdi_spread_pctile+'%分位</td></tr>'+
  '<tr><td>TDI年均价差</td><td class="num">'+sp.tdi_avg_spread+'</td><td>同比+'+sp.tdi_avg_spread_yoy_pct+'%</td></tr>'+
  '<tr><td>万华完全成本(26Q2)</td><td class="num">'+sp.wh_fully_loaded_cost_2026Q2+'元/吨</td><td>烟台MDI</td></tr>'+
  '<tr><td>利润敏感度</td><td colspan="2">'+sp.sensitivity+'</td></tr>';
document.getElementById('spreadTable').innerHTML = sh;

// 可得性声明
const lv = D.meta.levels;
let av = '<b>按维度的数据可得性</b><table style="margin-top:10px"><tr><th>你要的维度</th><th>本库可得</th><th>层级/来源</th><th>缺口</th></tr>'+
  '<tr><td>全球每月产量</td><td>❌ 仅年度/季度</td><td>L1研报 + L6公司季度</td><td>需卓创/隆众/ICIS付费月度</td></tr>'+
  '<tr><td>全球每月需求量</td><td>❌ 仅年度</td><td>L1研报730/760/780万吨</td><td>需付费库月度消费</td></tr>'+
  '<tr><td>全球每月库存量</td><td>⚠️ 截面点位</td><td>L3库存6.4万吨/13.6%分位</td><td>需付费库连续库存</td></tr>'+
  '<tr><td>每月销量</td><td>✅ 出口月度</td><td>L2海关聚合MDI月度</td><td>全球销量需付费库</td></tr>'+
  '<tr><td>价格</td><td>⚠️ 时点/区间</td><td>L4价格点位+生意社报价</td><td>连续日/月基准价需会员</td></tr>'+
  '<tr><td>后续新增产能</td><td>✅ 项目清单</td><td>L5含企业/产能/时点/状态</td><td>规划项目时点可能变动</td></tr></table>'+
  '<div class="note" style="margin-top:10px"><b>口径提醒</b>：多来源口径存在差异（全球产能1112 vs 1155万吨、CR5 86%~91%、万华市占33%~41%），'+
  '报告保留区间而非强行统一。供需缺口定义需原始报告确认。规划产能不等于实际投产，按公告进度更新。</div>';
document.getElementById('availability').innerHTML = av;

document.getElementById('disc').innerHTML =
  '<b>数据来源</b>：'+Object.values(D.meta.sources).join('；')+
  '<br><b>免责声明</b>：以上为公开信息整理与分层标注，样本与口径有限，仅供研究参考，不构成投资建议或目标价。市场有风险，投资需谨慎。';
</script>
</body>
</html>
"""


if __name__ == "__main__":
    build()
