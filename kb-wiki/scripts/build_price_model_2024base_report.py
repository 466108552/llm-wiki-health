#!/usr/bin/env python3
"""生成《万华化学 2024基准→2025/2026逐周滚动修正模型》HTML 报告。"""
from pathlib import Path
import json

BASE = Path(__file__).resolve().parents[1]
MODEL = BASE / "wiki/06-invest/04-meta/price-model/model-2024base.json"
STATES = BASE / "wiki/06-invest/04-meta/price-model/weekly-states-2024base.json"
MONTHLY = BASE / "wiki/06-invest/04-meta/price-model/monthly-rebalance.json"
OUT = BASE / "wiki/06-invest/13-market-views/600309-backtest-2024base.html"


def build():
    m = json.loads(MODEL.read_text(encoding="utf-8"))
    s = json.loads(STATES.read_text(encoding="utf-8"))
    mr = json.loads(MONTHLY.read_text(encoding="utf-8"))
    payload = {"model": m, "states": {"rows": s["rows"], "meta": s["meta"]},
               "monthly": mr}
    html = HTML_TMPL.replace("__PAYLOAD__", json.dumps(payload, ensure_ascii=False))
    OUT.write_text(html, encoding="utf-8")
    print(f"生成 {OUT} ({len(html)} 字符)")


HTML_TMPL = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>万华化学 2024基准→2025/2026 逐周滚动修正模型</title>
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
.chart{width:100%;height:380px}.chart-s{width:100%;height:300px}
.note{font-size:11.5px;color:var(--sub);margin-top:8px}
.bad{color:var(--down);font-weight:700}.good{color:var(--up);font-weight:700}
.tag{display:inline-block;font-size:10px;padding:1px 7px;border-radius:9px;margin-right:4px}
.tag.ok{background:#e6f7ee;color:#117a46}.tag.no{background:#ffeaea;color:#c0392b}
.tag.mid{background:#fff3e0;color:#a06414}
.disc{background:#fff8f0;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:12px;color:#8a5a12;margin-top:26px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:800px){.grid2{grid-template-columns:1fr}}
</style>
</head>
<body>
<div class="wrap">
<h1>万华化学（600309）2024基准 → 2025/2026 逐周滚动修正模型</h1>
<div class="sub">基准年从 2025 前移到 2024 · 周频新增大盘维度（九法+缠论）· 跨两年样本外检验 | 生成 <span id="gen"></span></div>

<div class="boundary" id="boundary"></div>
<div class="card tldr"><h3>一眼看懂</h3><div id="tldr"></div></div>
<div class="kpis" id="kpis"></div>

<h2>① 基准切换与数据维度</h2>
<div class="card">
<div id="setup"></div>
<div class="note">基准切换：训练/标定只用截至 2024-12-31 的数据；验证段 = 2025 全年 + 2026 至今（约 100 周）。周频在原有 14 维（股价 + 9 商品 + 2 汇率）基础上新增 4 个大盘指数维度，全部用库内九法+缠论同口径纯函数逐周打分（每周仅用截至当周数据，无前视）。</div>
<div id="dims"></div>
</div>

<h2>② 基准日 2024 末 → 2025/2026 全年区间预测 vs 实际</h2>
<div class="card">
<div id="basepred"></div>
<div class="chart" id="c_base"></div>
<div class="note">基准日 2024-12-27（收盘 70.2 元）。区间 = 基准价 ×（1 + 商品方向漂移 ± z·σ·√N），σ 用训练段周收益标准差。实际区间为 2025-01 至今的周收盘最小/最大。</div>
</div>

<h2>③ 静态基准 vs 滚动修正：方向准确率（跨两年样本外）</h2>
<div class="card">
<div class="note">静态 = 只用 2024 末一次标定；滚动 = 每周用截至当周历史重新标定。alwaysUp = 永远预测上涨的基准。2025 是上涨年、2026 是下跌年，分开评估以识别"年份编码"。</div>
<table id="t_acc"></table>
<div class="note" id="acc_note"></div>
</div>

<h2>④ 逐周滚动修正轨迹（13周方向）</h2>
<div class="card">
<div class="chart" id="c_roll"></div>
<div class="note">每点 = 该周商品方向信号 + 滚动重标定的方向预测；红点=预测正确，灰点=预测错误。竖线为 2025/2026 分界。可直观看到 2025 上半年（上涨年）滚动修正能否纠正"永远看跌"的偏差。</div>
</div>

<h2>⑤ 区间宽度—命中率权衡（13周，滚动drift）</h2>
<div class="card">
<div id="tradeoff"></div>
<div class="chart" id="c_width"></div>
<div class="note">对称区间命中 = 实际13周收益落入 ±w% 的比例。宽度由周σ决定（年化28%），"又窄又准"同样做不到。滚动 drift 只在中等宽度（±15~20%）有增益。</div>
</div>

<h2>⑥ 月度重修能收缩区间吗？（用户追问专项）</h2>
<div class="card">
<div class="boundary" style="margin:0 0 12px"><b>先纠概念</b>：区间宽度 = z×σ×√N，由<b>预测窗口 N</b> 决定，与"每周修还是每月修"<b>无关</b>——单纯把重修频率从每周改成每月，13周区间仍是 28pp，不会窄。但你的直觉内核有价值：<b>用13周方向信号定方向（稳），把执行窗口缩到月度4周（区间窄）</b>——这是"季度方向 + 月度执行"双层方案，下面实测。</div>
<div id="m_concept"></div>
<table id="t_freq"></table>
<div class="note">A. 重修频率：13周方向准确率随重修频率下降很小，月度重修作为工程简化可行；月度相位 0-3 也稳健（66.7-70.1%）。</div>
<table id="t_plans" style="margin-top:14px"></table>
<div class="note">B. 三方案同口径对比（同一批 2025+2026 周）：4周执行/13周信号 = 方向62.5%、区间宽15.6pp（比13周28pp窄44%）、命中67.7%；代价是方向率从70.1%降到62.5%。</div>
<div class="grid2" style="margin-top:14px"><div><div class="chart-s" id="c_ladder"></div></div><div><div class="chart-s" id="c_plans"></div></div></div>
<div class="note" id="m_note"></div>
</div>

<h2>⑦ 可用性结论与守界</h2>
<div class="card"><div id="verdict"></div></div>

<div class="disc" id="disc"></div>
</div>

<script>
const P = __PAYLOAD__;
const M = P.model, S = P.states;
const gen = M.meta.generated;
document.getElementById('gen').textContent = gen;
document.getElementById('boundary').innerHTML = '<b>边界</b>：' + M.meta.boundary;
const e13 = M.eval['13'], e4 = M.eval['4'], e26 = M.eval['26'];
const comm13 = e13.signals['商品方向'];
const res13 = comm13.rolling, sta13 = comm13.static_2024;
const fmtp = x => x==null?'NA':x+'%';

document.getElementById('tldr').innerHTML =
 '<p>基准年从2025前移到2024，把样本外从47周扩到约100周（2025上涨年+2026下跌年），这是对模型最严格的一次检验。结论分三层：</p>'+
 '<p>① <b>静态2024基准失效</b>：13周方向仅 <span class="bad">'+fmtp(sta13.pct)+'</span>——2023-24单边下跌把规则学成"永远看跌"，说明此前"商品方向88%"确实是2026下跌年编码，不是万能规律。</p>'+
 '<p>② <b>滚动修正救回方向</b>：每周重标定后13周方向 <span class="blue">'+fmtp(res13.pct)+'</span>（2025 '+res13['2025']+' / 2026 '+res13['2026']+'），显著优于alwaysUp '+fmtp(e13.always_up_pct)+'——这是"按周调整"的真正价值。</p>'+
 '<p>③ <b>区间仍宽</b>：13周区间宽 '+e13.interval.width_pp+'pp、合并命中仅 '+e13.interval['合并'].with_drift+'——滚动修正提升方向，不改"宽度由波动率主导"的数学约束。</p>';

document.getElementById('kpis').innerHTML = [
 ['滚动13周方向',fmtp(res13.pct),'跨两年样本外'],
 ['静态2024基准',fmtp(sta13.pct),'单边下跌学成看跌'],
 ['alwaysUp基准',fmtp(e13.always_up_pct),'永远预测上涨'],
 ['区间宽度',e13.interval.width_pp+'pp','13周σ锚定'],
 ['基准日→实际',M.actual.full_ret_pct+'%','70.2→68.72元'],
].map(x=>'<div class="kpi"><div class="v blue">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('');

document.getElementById('setup').innerHTML =
 '<div class="grid2"><div><b>切分</b><br>训练/标定：≤2024-12-31（'+M.meta.train_n+' 周）<br>'+
 '验证段：2025（'+M.meta.valid_2025_n+' 周）+ 2026（'+M.meta.valid_2026_n+' 周）<br>'+
 '周σ：'+M.meta.sigma_weekly_pct+'%（年化 '+M.meta.sigma_annual_pct+'%）</div>'+
 '<div><b>基准日预测 vs 实际</b><br>'+
 '基准价 '+M.actual.base_price+' 元（'+M.actual.base_date+'）<br>'+
 '期末价 '+M.actual.end_price+' 元（'+M.actual.end_date+'）<br>'+
 '全期实际 '+M.actual.full_ret_pct+'%；区间 '+M.actual.min+'~'+M.actual.max+' 元</div></div>';

// 维度表（大盘高亮）
const idxNames = S.meta.index_dimensions;
let dt='<tr><th>维度</th><th>类型</th><th>覆盖</th><th>作用</th></tr>';
for(const [k,v] of Object.entries(S.meta.series_coverage)){
  const isIdx=idxNames.includes(k);
  const typ=isIdx?'<span class="tag mid">大盘(新增)</span>':(k==='股价'?'<span class="tag ok">标的</span>':(['美元人民币','欧元人民币'].includes(k)?'汇率':'商品/期货'));
  const role=isIdx?'大盘方向信号':(k==='股价'?'标的自身状态':'商品方向合成');
  dt+='<tr><td>'+k+'</td><td>'+typ+'</td><td class="num">'+v.bars+'周 '+v.start.slice(0,7)+'~'+v.end.slice(0,7)+'</td><td>'+role+'</td></tr>';
}
document.getElementById('dims').innerHTML='<table>'+dt+'</table>';

// 基准日预测区间图
let keys=['13','26','52','100'];
let bp=keys.map(k=>M.base_predictions[k]);
document.getElementById('basepred').innerHTML='<table><tr><th>展望</th><th>漂移</th><th>预测区间</th><th>中值</th><th>实际</th></tr>'+
 keys.map((k,i)=>'<tr><td>'+k+'周</td><td class="num">'+bp[i].drift_pct+'%</td><td class="num">'+bp[i].low+'~'+bp[i].high+'元</td><td class="num">'+bp[i].mid+'</td><td class="num">13周约'+M.actual.p25+'~'+M.actual.p75+'</td></tr>').join('')+'</table>';
echarts.init(document.getElementById('c_base')).setOption({
 title:{text:'2024末基准 → 2025/2026 区间预测 vs 实际',left:'center',textStyle:{fontSize:13}},
 tooltip:{trigger:'axis'},legend:{bottom:0,data:['预测低','预测高','实际价']},
 xAxis:{type:'category',data:keys.map(k=>k+'周')},yAxis:{type:'value',name:'元',scale:true},
 series:[
  {name:'预测低',type:'line',data:bp.map(x=>x.low),lineStyle:{opacity:.5},itemStyle:{color:'#1a9c5b'}},
  {name:'预测高',type:'line',data:bp.map(x=>x.high),lineStyle:{opacity:.5},itemStyle:{color:'#d93a3a'}},
  {name:'实际价',type:'line',data:[null,null,M.actual.end_price,M.actual.end_price],itemStyle:{color:'#2b5cff'},lineStyle:{width:3}}
 ]});

// 方向准确率表
let at='<tr><th>信号</th><th>静态2024</th><th>滚动修正</th><th>滚动2025</th><th>滚动2026</th><th>判定</th></tr>';
const hmap={'4':e4,'13':e13,'26':e26};
for(const h of ['4','13','26']){
  const E=hmap[h];
  at+='<tr><td colspan="6" style="background:#eef3ff;font-weight:700">展望 '+h+' 周　（alwaysUp '+fmtp(E.always_up_pct)+'）</td></tr>';
  for(const [name,v] of Object.entries(E.signals)){
    const good=v.rolling.pct!=null && v.rolling.pct>E.always_up_pct;
    const tag=good?'<span class="tag ok">跑赢基准</span>':'<span class="tag no">未跑赢</span>';
    at+='<tr><td>'+name+'</td><td class="num">'+fmtp(v.static_2024.pct)+'</td><td class="num"><b>'+fmtp(v.rolling.pct)+'</b></td><td class="num">'+v.rolling['2025']+'</td><td class="num">'+v.rolling['2026']+'</td><td>'+tag+'</td></tr>';
  }
}
document.getElementById('t_acc').innerHTML=at;
document.getElementById('acc_note').innerHTML='<b>读法</b>：13周商品方向滚动 '+fmtp(res13.pct)+' 跑赢alwaysUp '+fmtp(e13.always_up_pct)+'，但静态基准仅 '+fmtp(sta13.pct)+'——同一套信号，只因标定基准不同就从"失效"变"有效"，说明信号强度高度依赖近期行情结构，不可当固定规律。4周与26周均未跑赢，只有13周有效。';

// 滚动轨迹
const R=M.rolling;
echarts.init(document.getElementById('c_roll')).setOption({
 title:{text:'逐周滚动方向预测（13周）· 红=命中 灰=未中',left:'center',textStyle:{fontSize:13}},
 tooltip:{trigger:'item',formatter:p=>p.data[0]+'<br>预测'+p.data[3]+' 实际13周'+p.data[2]+'%<br>'+(p.data[4]?'命中':'未中')},
 xAxis:{type:'category',data:R.map(r=>r.date),axisLabel:{interval:8,fontSize:9}},
 yAxis:{type:'value',name:'未来13周实际收益%',axisLabel:{formatter:'{value}%'}},
 series:[{type:'scatter',data:R.map(r=>[r.date,r.actual_ret_pct,r.actual_ret_pct,r.pred,r.hit]),
   symbolSize:6,itemStyle:{color:p=>p.data[4]?'#d93a3a':'#b8bec9'}}],
 markLine:{silent:true,symbol:'none',data:[{xAxis:R.findIndex(r=>r.date>='2026-01-01'),label:{formatter:'2026'}}]}
});

// 宽度权衡
const W=e13.interval.widths;
document.getElementById('tradeoff').innerHTML='<table><tr><th>区间宽度</th>'+W.map(x=>'<th>±'+x.w+'%</th>').join('')+'</tr>'+
 '<tr><td>无drift命中</td>'+W.map(x=>'<td class="num">'+x.pure_vol_pct+'%</td>').join('')+'</tr>'+
 '<tr><td>滚动drift命中</td>'+W.map(x=>'<td class="num">'+x.drift_pct+'%</td>').join('')+'</tr></table>';
echarts.init(document.getElementById('c_width')).setOption({
 title:{text:'区间宽度—命中率权衡（13周，合并2025+2026）',left:'center',textStyle:{fontSize:13}},
 tooltip:{trigger:'axis'},legend:{bottom:0,data:['无drift','滚动drift']},
 xAxis:{type:'category',data:W.map(x=>'±'+x.w+'%')},yAxis:{type:'value',name:'命中率%',max:100},
 series:[{name:'无drift',type:'line',data:W.map(x=>x.pure_vol_pct),itemStyle:{color:'#8a93a6'}},
         {name:'滚动drift',type:'line',data:W.map(x=>x.drift_pct),itemStyle:{color:'#2b5cff'},lineStyle:{width:3}}]});

// ===== ⑥ 月度重修专项 =====
const MO = P.monthly, MF = MO.A_rebalance_frequency, MB = MO.B_quarterly_signal_monthly_exec, MC = MO.C_plan_compare;
document.getElementById('m_concept').innerHTML =
 '<div class="kpis" style="margin-top:0">'+
 [['13周区间半宽','±'+MO.meta.half13_pp+'pp','重修频率改变不了'],
  ['4周区间半宽','±'+MO.meta.half4_pp+'pp','月度执行窗口'],
  ['每4周重修方向',MF.freq['4'].pct+'%','vs 每周 '+MF.freq['1'].pct+'%'],
  ['4周执行/13周信号',MC[0].dir_pct+'%','vs 4周自身信号 '+MC[1].dir_pct+'%']].map(x=>
  '<div class="kpi"><div class="v blue">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('')+'</div>';

let ft='<tr><th>重修频率</th><th>13周方向</th><th>2025</th><th>2026</th><th>判定</th></tr>';
for(const [k,v] of Object.entries(MF.freq)){
  const tag=k==='1'?'<span class="tag ok">基准</span>':(v.pct>=65?'<span class="tag ok">可接受</span>':'<span class="tag no">下降</span>');
  ft+='<tr><td>'+v.label+'</td><td class="num"><b>'+v.pct+'%</b></td><td class="num">'+v['2025']+'</td><td class="num">'+v['2026']+'</td><td>'+tag+'</td></tr>';
}
document.getElementById('t_freq').innerHTML=ft;

let pt='<tr><th>方案</th><th>方向准确率</th><th>区间宽度</th><th>区间命中</th><th>读法</th></tr>';
MC.forEach((x,i)=>{
  const tag=i===0?'<span class="tag ok">推荐</span>':(i===2?'<span class="tag mid">方向高但区间宽</span>':'<span class="tag no">无优势</span>');
  pt+='<tr><td>'+x.label+'</td><td class="num"><b>'+x.dir_pct+'%</b></td><td class="num">'+x.width_pp+'pp</td><td class="num">'+x.hit_pct+'%</td><td>'+tag+'</td></tr>';
});
document.getElementById('t_plans').innerHTML=pt;

const WL=MB.width_ladder;
echarts.init(document.getElementById('c_ladder')).setOption({
 title:{text:'4周执行：宽度-命中',left:'center',textStyle:{fontSize:12}},
 tooltip:{trigger:'axis'},legend:{bottom:0,data:['无drift','13周方向drift']},
 xAxis:{type:'category',data:WL.map(x=>'±'+x.w+'%')},yAxis:{type:'value',name:'命中%',max:100},
 series:[{name:'无drift',type:'line',data:WL.map(x=>x.pure_pct),itemStyle:{color:'#8a93a6'}},
         {name:'13周方向drift',type:'line',data:WL.map(x=>x.drift_pct),itemStyle:{color:'#2b5cff'},lineStyle:{width:3}}]});
echarts.init(document.getElementById('c_plans')).setOption({
 title:{text:'三方案：方向 vs 区间命中',left:'center',textStyle:{fontSize:12}},
 tooltip:{trigger:'axis'},legend:{bottom:0,data:['方向%','区间命中%']},
 xAxis:{type:'category',data:MC.map(x=>x.label.replace('执行/','/').replace('信号',''))},yAxis:{type:'value',name:'%',max:100},
 series:[{name:'方向%',type:'bar',data:MC.map(x=>x.dir_pct),itemStyle:{color:'#2b5cff'}},
         {name:'区间命中%',type:'bar',data:MC.map(x=>x.hit_pct),itemStyle:{color:'#e8901a'}}]});

document.getElementById('m_note').innerHTML='<b>答案</b>：单纯每月重修13周方向<b>不能</b>缩窄13周区间（仍28pp），但准确率只掉3.4pp（70.1→66.7），是可行简化。真正收缩要靠<b>季度方向+月度执行</b>：区间窄44%（28→15.6pp）、4周方向62.5%跑赢alwaysUp 54.2%、命中67.7%，且2025/2026方向稳定在62-63%（无年份编码）。代价是方向率与命中都低于13周长区间方案——窄区间不是免费午餐，是宽度-命中权衡。';

document.getElementById('verdict').innerHTML=
 '<p><span class="tag ok">可用</span><b>13周方向判断</b>：滚动修正 '+fmtp(res13.pct)+'（2025 '+res13['2025']+'、2026 '+res13['2026']+'），跑赢alwaysUp '+fmtp(e13.always_up_pct)+'。商品方向信号在跨年样本外仍有效，但必须每周重标定。</p>'+
 '<p><span class="tag no">不可用</span><b>静态基准一次预测</b>：2024末标定仅 '+fmtp(sta13.pct)+'，2025上涨年被判成永远看跌。任何"用某一年状态推算未来两年"的一次性预测都不成立。</p>'+
 '<p><span class="tag no">不可用</span><b>窄区间点位</b>：13周区间宽 '+e13.interval.width_pp+'pp、合并命中 '+e13.interval['合并'].with_drift+'；基准日100周预测区间 [36.7, 91.6] 元虽框住实际 [51.1, 90.9]，但宽到无操作意义。年化σ '+M.meta.sigma_annual_pct+'% 决定宽度下限。</p>'+
 '<p><span class="tag mid">参考</span><b>大盘维度</b>已纳入（'+idxNames.join('、')+'），但大盘方向单独用（13周滚动 '+fmtp(e13.signals['大盘方向'].rolling.pct)+'）不如商品方向；"商品+大盘共振" '+fmtp(e13.signals['商品+大盘共振'].rolling.pct)+' 与商品方向持平，未带来显著增量。</p>'+
 '<p><b>正解</b>：这套模型是"方向+滚动修正"工具，不是点位预测器。用13周商品方向做仓位节奏参考，每周重标定；不要用它给窄价格区间。</p>';

document.getElementById('disc').innerHTML='<b>边界</b>：相关非因果，不做买卖建议。基准切换前的"88%"为2026单年下跌年编码，本报告已用跨两年样本外证伪其普适性。滚动修正每周仅用截至当周历史（无前视），但样本仅约100周、跨两年，结论受样本量限制。数据均为公开序列，某维度历史不足记None不臆造。（R1 不荐股 / R5 缠论只登记结构事实 / R6）';
</script>
</body>
</html>
"""


if __name__ == "__main__":
    build()
