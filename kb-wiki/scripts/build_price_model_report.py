#!/usr/bin/env python3
"""生成《万华化学股价预测模型：2025基准→2026滚动修正》HTML 报告。"""
from pathlib import Path
import json

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/price-model/model-result.json"
STATES = BASE / "wiki/06-invest/04-meta/price-model/weekly-states.json"
MA_CHECK = BASE / "wiki/06-invest/04-meta/price-model/ma-integration-check.json"
OUT = BASE / "wiki/06-invest/13-market-views/600309-price-model.html"


def build():
    d = json.loads(DATA.read_text(encoding="utf-8"))
    s = json.loads(STATES.read_text(encoding="utf-8"))
    m = json.loads(MA_CHECK.read_text(encoding="utf-8"))
    payload = {"model": d, "states": {"rows": s["rows"], "meta": s["meta"]}, "ma_check": m}
    html = HTML_TMPL.replace("__PAYLOAD__", json.dumps(payload, ensure_ascii=False))
    OUT.write_text(html, encoding="utf-8")
    print(f"生成 {OUT} ({len(html)} 字符)")


HTML_TMPL = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>万华化学股价预测模型：2025基准→2026滚动修正</title>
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
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:14px 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.kpi .v{font-size:22px;font-weight:700}.kpi .l{font-size:12px;color:var(--sub);margin-top:2px}
.blue{color:var(--accent)}.red{color:var(--up)}.green{color:var(--down)}.warn{color:var(--warn)}
table{width:100%;border-collapse:collapse;font-size:12px}th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{background:#f0f3f8;color:var(--sub);font-weight:600}td.num{text-align:right;font-variant-numeric:tabular-nums}
.chart{width:100%;height:380px}
.note{font-size:11.5px;color:var(--sub);margin-top:8px}
.bad{color:var(--down);font-weight:700}.good{color:var(--up);font-weight:700}
.tag{display:inline-block;font-size:10px;padding:1px 8px;border-radius:9px;margin-right:4px}
.tag.ok{background:#e6f7ee;color:#117a46}.tag.no{background:#ffeaea;color:#c0392b}.tag.mid{background:#fff2e0;color:#b26a00}
.disc{background:#fff8f0;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:12px;color:#8a5a12;margin-top:26px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:800px){.grid2{grid-template-columns:1fr}}
.scroll{max-height:420px;overflow:auto}
</style>
</head>
<body>
<div class="wrap">
<h1>万华化学（600309）股价预测模型：2025 基准 → 2026 滚动修正</h1>
<div class="sub">多维周线（股价 + 9类大宗商品 + 2类汇率）× 九法 + 缠论 → 状态打分 → 波动率锚定区间 + 商品方向信号 | 含「九法MA能否提升」专项检验 | 生成 <span id="gen"></span></div>

<div class="boundary" id="boundary"></div>
<div class="card tldr"><h3>一眼看懂：模型到底能不能用？</h3><div id="tldr"></div></div>
<div class="kpis" id="kpis"></div>

<h2>① 方法：三个维度如何打分</h2>
<div class="card">
<div id="method"></div>
<div class="grid2" style="margin-top:14px">
<div><div id="t_state" class="chart" style="height:300px"></div></div>
<div><div id="t_yearly"></div></div>
</div>
</div>

<h2>② 2025 年末基准：对 2026 全年的区间预测</h2>
<div class="card">
<div id="baseline"></div>
<div class="chart" id="c_base"></div>
<div class="note">基准日 2025-12-31 收盘 74.62 元。区间=z1·σ·√N 波动率带 + 商品状态漂移；商品维度在基准日为偏空(-)。</div>
</div>

<h2>③ 2026 逐周滚动修正：预测 vs 实际</h2>
<div class="card">
<div class="chart" id="c_roll"></div>
<div class="note">每周用当周状态重算未来13周区间；蓝带=预测区间，红线=实际股价，红点=模型中心。</div>
<div id="roll_table" class="scroll" style="margin-top:14px"></div>
</div>

<h2>④ 模型评估：vs 三个基准（诚实对比）</h2>
<div class="card"><div id="eval"></div><div class="note">命中率=实际落入预测区间比例；方向率=涨跌判断正确比例。基准对比是判断模型是否真的有信息量的关键。</div></div>

<h2>⑤ 九法MA能否提升准确度、缩小区间？（专项检验）</h2>
<div class="card">
<div id="ma_concept"></div>
<div id="ma_t1"></div>
<div id="ma_t2"></div>
<div id="ma_t3"></div>
<div id="ma_verdict"></div>
<div class="note">🚨 全部 walk-forward：σ与分组统计仅用训练段≤2025-12-31，2026为样本外。样本仅4年、2026为下跌年，方向高命中含下跌年编码，不可当万能规律。</div>
</div>

<h2>⑥ 可用性结论与守界</h2>
<div class="card" id="verdict"></div>
<div class="disc" id="disc"></div>
</div>
<script>
const P = __PAYLOAD__;
const M = P.model, S = P.states;
const f=(x,n=1)=> x===null||x===undefined?'—':(typeof x==='number'?x.toFixed(n):x);
document.getElementById('gen').textContent=M.meta.generated;
document.getElementById('boundary').innerHTML='<b>方法</b>：'+M.meta.method+'<br><b>防前视</b>：'+M.meta.no_lookahead+'<br><b>守界</b>：'+M.meta.boundary;

// 一眼看懂
const e4=M.eval['4'],e13=M.eval['13'];
document.getElementById('tldr').innerHTML=
 '<p><span class="tag mid">分层结论</span><b>模型在季度尺度有方向信号，但区间宽度由波动率主导——全年区间过宽、不宜当"精准预测"。</b></p>'+
 '<ul>'+
 '<li><b>13周方向 '+f(e13.dir_pct)+'%</b>（30/34）远超 always-up 基准 '+f(e13.bench_always_up_pct)+'% —— 商品方向信号有真实信息；区间命中 '+f(e13.hit_pct)+'% 略高于波动率基准 '+f(e13.bench_vol_hit_pct)+'%。</li>'+
 '<li><b>4周方向 '+f(e4.dir_pct)+'% / 命中 '+f(e4.hit_pct)+'%</b> 与波动率基准持平 —— 短期近似随机漫步，状态无优势。</li>'+
 '<li><b>全年区间太宽</b>：2025末预测2026全年 [53,94] 元（±28%），实际 68.72 落在区间内但无操作意义 —— 用户说的"太夸张没意义"确实成立。</li>'+
 '<li><b>可用形态</b>：季度方向 + 窄幅关键位（4周±8%），不是全年点位预测。</li>'+
 '</ul>';

// KPI
document.getElementById('kpis').innerHTML=[
 ['σ周波动',f(M.meta.sigma_weekly_pct,2)+'%','年化 '+f(M.meta.sigma_annual_pct)+'%'],
 ['13周方向准确率',f(e13.dir_pct)+'%','基准 alwaysUp '+f(e13.bench_always_up_pct)+'%'],
 ['13周区间命中',f(e13.hit_pct)+'%','波动率基准 '+f(e13.bench_vol_hit_pct)+'%'],
 ['4周区间命中',f(e4.hit_pct)+'%','宽 '+f(e4.avg_width_pp)+'pp'],
 ['2026实际全年',f(M.actual_2026.return_pct)+'%','74.62 → 68.72']
].map(([l,v,s])=>`<div class="kpi"><div class="v blue">${v}</div><div class="l">${l}<br><span style="font-size:10px">${s}</span></div></div>`).join('');

// 方法 + 维度状态（2025末）
const base130=S.rows.filter(r=>r['date']==='2025-12-31')[0];
let mt='<p>每维每周复用库内同口径纯函数：<b>九法方向</b>（红绿K+量能比）+ <b>九法势</b>（MA5/12/72）+ <b>缠论末段</b> → 三维投票得分 ∈[-3,+3]；9类商品得分均值符号为「商品方向」。区间中心=商品方向分组历史中位收益×收缩0.3，带宽=z·σ·√N。</p>';
mt+='<table><tr><th>维度</th><th>2025末得分</th><th>方向</th><th>结构</th></tr>';
for(const k of S.meta.dimensions){
  const st=base130[k];
  mt+=`<tr><td>${k}</td><td class="num">${st?st.score:'NA'}</td><td>${st?st.tier:'NA'}</td><td>${st?st.movement.slice(0,14):'历史不足'}</td></tr>`;
}
mt+='</table>';
document.getElementById('method').innerHTML=mt;

// 维度状态图（2025末各维得分）
const dims=S.meta.dimensions, sc=dims.map(k=>base130[k]?base130[k].score:0);
echarts.init(document.getElementById('t_state')).setOption({
 title:{text:'2025-12-31 各维度得分',left:'center',textStyle:{fontSize:13}},
 grid:{left:80,right:30,top:35,bottom:20},
 xAxis:{type:'value',min:-3,max:3},yAxis:{type:'category',data:dims,axisLabel:{fontSize:10}},
 series:[{type:'bar',data:sc.map(v=>({value:v,itemStyle:{color:v>0?'#d93a3a':v<0?'#1a9c5b':'#bbb'}})),label:{show:true,position:'right'}}]});

// 逐年稳定性
let yt='<table><tr><th>年</th><th>商品+</th><th>商品-</th><th>商品0</th></tr>';
for(const [y,v] of Object.entries(M.yearly)){
  const cell=cs=>v[cs]?`涨${(v[cs].up_ratio*100).toFixed(0)}%<br><span style="font-size:9px;color:#999">n${v[cs].n} med${v[cs].median_pct>0?'+':''}${v[cs].median_pct}%</span>`:'—';
  yt+=`<tr><td>${y}</td><td>${cell('+')}</td><td>${cell('-')}</td><td>${cell('0')}</td></tr>`;
}
yt+='</table><div class="note">商品+ → 股价跌、商品- → 股价涨，反向关系4年方向一致但强度波动；2026样本外高命中部分来自"2026下跌年"编码，不可当万能规律。</div>';
document.getElementById('t_yearly').innerHTML=yt;

// 基准预测表
let bt='<table><tr><th> horizon</th><th>商品向</th><th>漂移</th><th>中心价</th><th>区间(元)</th><th>宽度</th><th>样本</th></tr>';
for(const [h,p] of Object.entries(M.baseline)){
  bt+=`<tr><td>${h}周</td><td>${p.comm_sign}</td><td class="num">${f(p.mid_pct*100)}%</td><td class="num">${p.center_yuan}</td><td class="num">[${p.lo_yuan}, ${p.hi_yuan}]</td><td class="num">${p.width_pp}pp</td><td class="num">${p.peers_n}</td></tr>`;
}
bt+=`</table><p class="note">实际：2026 收 ${M.actual_2026.end} 元（${f(M.actual_2026.return_pct)}%），全年周收盘区间 [${M.actual_2026.min_weekly}, ${M.actual_2026.max_weekly}]。预测落在区间内但过宽。</p>`;
document.getElementById('baseline').innerHTML=bt;

// 基准图
const bh=Object.entries(M.baseline);
echarts.init(document.getElementById('c_base')).setOption({
 tooltip:{trigger:'axis'},legend:{data:['预测中心','预测区间下沿','预测区间上沿'],bottom:0},
 grid:{left:50,right:30,top:30,bottom:50},
 xAxis:{type:'category',data:bh.map(x=>x[0]+'周')},yAxis:{type:'value',name:'元',min:40,max:110},
 series:[
  {name:'预测中心',type:'line',data:bh.map(x=>x[1].center_yuan),lineStyle:{color:'#2b5cff',width:3},itemStyle:{color:'#2b5cff'}},
  {name:'预测区间下沿',type:'line',data:bh.map(x=>x[1].lo_yuan),lineStyle:{color:'#9db4ff',type:'dashed'},symbol:'none',areaStyle:{color:'rgba(43,92,255,0.05)',origin:'start'}},
  {name:'预测区间上沿',type:'line',data:bh.map(x=>x[1].hi_yuan),lineStyle:{color:'#9db4ff',type:'dashed'},symbol:'none',areaStyle:{color:'rgba(43,92,255,0.05)',origin:'end'}},
 ]});

// 滚动图
const r13=M.rolling.filter(r=>r.h13.actual_pct!==null);
const dates=r13.map(r=>r.date),price=r13.map(r=>r.price);
const up=r13.map(r=>r.h13.hi_yuan),lo=r13.map(r=>r.h13.lo_yuan),mid=r13.map(r=>r.h13.center_yuan);
echarts.init(document.getElementById('c_roll')).setOption({
 tooltip:{trigger:'axis'},legend:{data:['实际股价','预测区间下沿','预测区间上沿','预测中心'],bottom:0},
 grid:{left:50,right:30,top:30,bottom:55},
 xAxis:{type:'category',data:dates,axisLabel:{interval:4,fontSize:10,rotate:30}},
 yAxis:{type:'value',name:'元',scale:true},
 series:[
  {name:'预测区间下沿',type:'line',data:lo,lineStyle:{opacity:0},symbol:'none',stack:'band',areaStyle:{color:'transparent'}},
  {name:'预测区间上沿',type:'line',data:up.map((v,i)=>v-lo[i]),lineStyle:{opacity:0},symbol:'none',stack:'band',areaStyle:{color:'rgba(43,92,255,0.12)'}},
  {name:'实际股价',type:'line',data:price,lineStyle:{color:'#d93a3a',width:2.5},symbol:'none',z:5},
  {name:'预测中心',type:'line',data:mid,lineStyle:{color:'#2b5cff',width:1.5,type:'dashed'},symbol:'circle',symbolSize:4,itemStyle:{color:'#2b5cff'},z:6}
 ]});

// 滚动表
let rt='<table><tr><th>周</th><th>股价</th><th>商品向</th><th>13周中心</th><th>预测区间</th><th>实际</th><th>命中</th><th>方向</th></tr>';
for(const r of M.rolling){
  const h=r.h13;
  rt+=`<tr><td>${r.date}</td><td class="num">${r.price}</td><td>${h.comm_sign}</td><td class="num">${h.center_yuan}</td><td class="num">[${h.lo_yuan},${h.hi_yuan}]</td><td class="num">${f(h.actual_pct)}%</td><td>${h.hit===null?'—':h.hit?'<span class="good">✓</span>':'<span class="bad">✗</span>'}</td><td>${h.dir_ok===null?'—':h.dir_ok?'<span class="good">✓</span>':'<span class="bad">✗</span>'}</td></tr>`;
}
rt+='</table>';
document.getElementById('roll_table').innerHTML=rt;

// 评估表
let et='<table><tr><th>horizon</th><th>n</th><th>区间命中</th><th>波动率基准</th><th>方向准确率</th><th>无条件基准</th><th>always-up</th><th>平均宽度</th></tr>';
for(const [h,x] of Object.entries(M.eval)){
  et+=`<tr><td>${h}周</td><td class="num">${x.n}</td><td class="num">${f(x.hit_pct)}%</td><td class="num">${f(x.bench_vol_hit_pct)}%</td><td class="num ${x.dir_pct>x.bench_uncond_dir_pct?'good':''}">${f(x.dir_pct)}%</td><td class="num">${f(x.bench_uncond_dir_pct)}%</td><td class="num">${f(x.bench_always_up_pct)}%</td><td class="num">${f(x.avg_width_pp)}pp</td></tr>`;
}
et+='</table>';
document.getElementById('eval').innerHTML=et;

// ==== ⑤ 九法MA融合专项检验 ====
const X=P.ma_check;
document.getElementById('ma_concept').innerHTML=
 '<p><b>先厘清概念：4/13周 ≠ MA5/12周线。</b></p><p>'+X.meta.concept+'</p>'+
 '<p class="note">'+X.meta.no_lookahead+'</p>';

let t1='<h3>T1 方向：均线状态能否胜过商品方向？（样本外 2026）</h3>'+
 '<table><tr><th>horizon</th><th>信号</th><th>训练段多头排列组</th><th>样本外方向率</th><th>对比商品方向</th></tr>';
for(const [h,v] of Object.entries(X.horizons)){
  for(const [k,s] of Object.entries(v.T1_方向)){
    const g=s.train_groups['多头排列'];
    const gtxt=g?`n${g.n} 涨占比${f(g.up_ratio*100,1)}% med${f(g.median_pct)}%`:'—';
    const isComm=k==='comm方向';
    t1+=`<tr><td>${h}周</td><td>${k}</td><td class="num">${gtxt}</td><td class="num ${isComm?'good':''}">${f(s.oos_dir_pct)}% (${s.oos_dir})</td><td>${isComm?'基准':(s.oos_dir_pct!==null&&v.T1_方向['comm方向'].oos_dir_pct!==null?(s.oos_dir_pct>v.T1_方向['comm方向'].oos_dir_pct?'<span class="good">胜</span>':'<span class="bad">不及</span>'):'—')}</td></tr>`;
  }
}
t1+='</table><div class="note">多头排列组训练段涨占比极低(4周22.7%/13周4.5%)说明九法均线与未来收益是<b>反向</b>关系（高位看跌），但样本外方向率仍低于商品方向单因子。</div>';
document.getElementById('ma_t1').innerHTML=t1;

let t2='<h3>T2 区间：条件σ(按MA状态分组) 能否收窄区间？</h3>'+
 '<table><tr><th>horizon</th><th>方案</th><th>命中率</th><th>平均宽度</th><th>判定</th></tr>';
for(const [h,v] of Object.entries(X.horizons)){
  const g=v.T2_区间['全局σ(原模型)'],c=v.T2_区间['条件σ(九法MA)'];
  t2+=`<tr><td>${h}周</td><td>全局σ(原模型)</td><td class="num">${f(g.hit_pct)}%</td><td class="num">${f(g.avg_width_pp)}pp</td><td>基准</td></tr>`;
  t2+=`<tr><td>${h}周</td><td>条件σ(九法MA)</td><td class="num ${c.hit_pct>g.hit_pct?'good':'bad'}">${f(c.hit_pct)}%</td><td class="num ${c.avg_width_pp<g.avg_width_pp?'good':'bad'}">${f(c.avg_width_pp)}pp</td><td>${c.hit_pct>=g.hit_pct&&c.avg_width_pp<=g.avg_width_pp?'<span class="good">优</span>':'<span class="bad">窄了但命中掉</span>'}</td></tr>`;
}
t2+='</table><p class="note">z 敏感性（条件σ）：</p><table><tr><th>h</th><th>z</th><th>命中率</th><th>宽度</th></tr>';
for(const [h,v] of Object.entries(X.horizons)){
  for(const s of v.T2_区间['z敏感性_条件σ']){
    t2+=`<tr><td>${h}周</td><td class="num">${s.z}</td><td class="num">${f(s.hit_pct)}%</td><td class="num">${f(s.avg_width_pp)}pp</td></tr>`;
  }
}
t2+='</table><div class="note">13周：条件σ把区间从28.7pp窄到25.4pp，但命中从82.4%掉到73.5%；z提到1.2虽恢复85.3%命中，区间反宽到30.4pp——<b>没有净收益</b>。</div>';
document.getElementById('ma_t2').innerHTML=t2;

let t3='<h3>T3 共振过滤：商品方向与均线状态一致时是否更准？</h3>'+
 '<table><tr><th>horizon</th><th>模式</th><th>训练段</th><th>样本外2026</th><th>判定</th></tr>';
for(const [h,v] of Object.entries(X.horizons)){
  for(const [k,s] of Object.entries(v.T3_共振)){
    const oosPct=parseFloat(s.oos.split('=')[1]||'0');
    const trPct=parseFloat(s.train.split('=')[1]||'0');
    const credible=oosPct>trPct+20?'<span class="bad">跳跃可疑</span>':'—';
    t3+=`<tr><td>${h}周</td><td>${k}</td><td class="num">${s.train}</td><td class="num ${oosPct>90?'warn':''}">${s.oos}</td><td>${credible}</td></tr>`;
  }
}
t3+='</table><div class="note">13周共振样本外13/13=100%看似完美，但训练段仅71%、且共振全指向"跌"——2026恰是下跌年，这个100%是下跌年编码，分歧组仅3个样本，<b>不可采信</b>。</div>';
document.getElementById('ma_t3').innerHTML=t3;

document.getElementById('ma_verdict').innerHTML=
 '<p><b>结论：不能用九法MA5/12提升当前模型。</b> '+X.verdict.split('结论：')[1]+'</p>'+
 '<p class="note">'+X.meta.boundary+'</p>';

document.getElementById('verdict').innerHTML=
 '<p><b>这套模型能不能用于股价预测？——分层回答：</b></p><ol>'+
 '<li><span class="tag ok">可用</span><b>季度方向（13周）</b>：商品方向信号样本外方向准确率 '+f(e13.dir_pct)+'%（30/34），显著高于 always-up 26.5% 和无条件基准 73.5%。可用于"未来一季度偏涨/偏跌"的方向性判断。</li>'+
 '<li><span class="tag mid">有限</span><b>13周区间</b>：命中 '+f(e13.hit_pct)+'% 略高于波动率基准 '+f(e13.bench_vol_hit_pct)+'%，但宽度约29pp——区间内信息量有限，需配合关键位收窄。</li>'+
 '<li><span class="tag no">不可用</span><b>4周精准区间</b>：命中 '+f(e4.hit_pct)+'% 与波动率基准完全持平，方向 '+f(e4.dir_pct)+'% 接近抛硬币——短期状态无预测力，别用它做短线。</li>'+
 '<li><span class="tag no">不可用</span><b>全年点位</b>：2025末预测区间 [53,94] 元宽达41元，实际68.72虽落入但无操作意义。用户"区间不能太夸张"的要求，在全年尺度上当前模型<b>做不到</b>。</li>'+
 '</ol><p><b>机制诚实说明</b>：商品+→股价跌的反向关系4年方向一致，但2026年恰好商品多数偏多、股价全年下跌，样本外88%高命中部分来自"下跌年"编码，不能当万能规律。样本仅4年、σ年化28.7%是区间过宽的根因。</p>'+
 '<p><b>改进方向</b>：若要收窄区间，需引入更低波的解释变量（如已验证的毛利率拐点领先2季 r0.722）替代纯波动率带宽，本质是转向"基本面锚定"而非"技术状态锚定"。</p>';
document.getElementById('disc').innerHTML='<b>守界</b>：'+M.meta.boundary;
</script>
</body>
</html>
"""

if __name__ == "__main__":
    build()
