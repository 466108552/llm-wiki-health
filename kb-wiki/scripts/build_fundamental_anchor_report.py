#!/usr/bin/env python3
"""生成《万华化学基本面锚定建模：能否收窄股价区间》HTML 报告。"""
from pathlib import Path
import json

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/price-model/fundamental-anchor.json"
WIDTHS = BASE / "wiki/06-invest/04-meta/price-model/interval-width-tradeoff.json"
OUT = BASE / "wiki/06-invest/13-market-views/600309-fundamental-anchor.html"


def build():
    d = json.loads(DATA.read_text(encoding="utf-8"))
    w = json.loads(WIDTHS.read_text(encoding="utf-8"))
    payload = {"anchor": d, "width": w}
    html = HTML_TMPL.replace("__PAYLOAD__", json.dumps(payload, ensure_ascii=False))
    OUT.write_text(html, encoding="utf-8")
    print(f"生成 {OUT} ({len(html)} 字符)")


HTML_TMPL = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>万华化学基本面锚定：能否收窄股价区间</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>
<style>
:root{--bg:#f7f8fa;--card:#fff;--ink:#1a2233;--sub:#5a6478;--line:#e3e7ee;--accent:#2b5cff;--warn:#e8901a;--up:#d93a3a;--down:#1a9c5b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65}
.wrap{max-width:1200px;margin:0 auto;padding:28px 22px 60px}
h1{font-size:26px;margin:0 0 6px}h2{font-size:19px;margin:34px 0 14px;padding-left:11px;border-left:4px solid var(--accent)}
h3{font-size:15px;margin:18px 0 10px}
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
.bad{color:var(--down);font-weight:700}.good{color:var(--up);font-weight:700}
.tag{display:inline-block;font-size:10px;padding:1px 8px;border-radius:9px;margin-right:4px}
.tag.ok{background:#e6f7ee;color:#117a46}.tag.no{background:#ffeaea;color:#c0392b}.tag.mid{background:#fff2e0;color:#b26a00}
.disc{background:#fff8f0;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:12px;color:#8a5a12;margin-top:26px}
</style>
</head>
<body>
<div class="wrap">
<h1>万华化学（600309）基本面锚定：能否收窄股价区间？</h1>
<div class="sub">用 84 季长样本检验「毛利率拐点能否替代波动率锚定、收窄预测区间」| 含区间宽度-命中率权衡 | 生成 <span id="gen"></span></div>

<div class="boundary" id="boundary"></div>
<div class="card tldr"><h3>一眼看懂：基本面锚定这条路走不通</h3><div id="tldr"></div></div>
<div class="kpis" id="kpis"></div>

<h2>① 先证伪：12 季的「毛利率领先股价 2 季」是伪相关</h2>
<div class="card">
<div id="s1"></div>
<div class="chart" id="c_lag"></div>
<div id="s1_yearly"></div>
</div>

<h2>② 六个基本面变量：预测力全弱、逐年翻转</h2>
<div class="card"><div id="s2"></div><div class="note">r=基本面变量与未来 N 季股价收益的相关系数；正年占比=逐年「高组上涨占比−低组」为正的年份数。信号若稳健，应训练/验证同号且多数年份同向。</div></div>

<h2>③ 条件σ 定区间：比周模型更宽</h2>
<div class="card"><div id="s3"></div></div>

<h2>④ 真正的答案：区间宽度 vs 命中率权衡</h2>
<div class="card">
<div id="w_intro"></div>
<div id="w_table"></div>
<div class="chart" id="c_width"></div>
<div class="note">🚨「对称区间命中」=实际收益落在中心±宽度内；「单侧命中」是方向判断+单边界，不等价于对称区间，会显著虚高，不可当"窄区间高命中"宣传。2026 是下跌年，方向高命中含下跌年编码。</div>
</div>

<h2>⑤ 结论与守界</h2>
<div class="card" id="verdict"></div>
<div class="disc" id="disc"></div>
</div>
<script>
const P=__PAYLOAD__, A=P.anchor, W=P.width;
const f=(x,n=1)=> x===null||x===undefined||x==='—'?'—':(typeof x==='number'?x.toFixed(n):x);
document.getElementById('gen').textContent=A.meta.generated;
document.getElementById('boundary').innerHTML='<b>方法</b>：'+A.meta.source+'<br><b>防前视</b>：'+A.meta.no_lookahead+'<br><b>守界</b>：'+A.meta.boundary;

document.getElementById('tldr').innerHTML=
 '<p>你问的是：<b>能不能用基本面（毛利率拐点）替代纯波动率，把区间收窄到有操作意义？</b></p>'+
 '<p><b>答案：不能。</b>三层证据：</p><ol>'+
 '<li>上一版那个"毛利率领先股价2季 r=0.722"是 <b>12 季小样本伪相关</b>——扩到 84 季后各阶全变负相关、逐年符号从 +0.9 翻到 -0.95。</li>'+
 '<li>系统测了 6 个基本面变量，预测力 <b>|r| 全 &lt; 0.25</b>，训练/验证段多数反号，逐年方向一致性仅 3-6/19 年为正。</li>'+
 '<li>用毛利率状态定条件σ，季度区间宽 <b>72-190pp</b>（季度σ25.67%），比周模型还宽，样本外方向甚至不如"always-up"。</li>'+
 '</ol><p><b>根因</b>：基本面信息早已反映在价格里，且季度收益波动(σ25.67%×√周期)远大于周度——换锚点不会凭空消灭波动。'+
 '真正能做的不是"收窄区间"，而是<b>按你的容错选宽度、接受对应命中率</b>（见 §④）。</p>';

document.getElementById('kpis').innerHTML=
 '<div class="kpi"><div class="v blue">'+A.data_span.obs+'</div><div class="l">长样本观测季('+A.data_span.first.slice(0,4)+'-'+A.data_span.last.slice(0,4)+')</div></div>'+
 '<div class="kpi"><div class="v red">'+f(A.S3_conditional_sigma.global_quarterly_sigma_pct)+'%</div><div class="l">季度收益σ(周3.99%放大)</div></div>'+
 '<div class="kpi"><div class="v bad">&lt;0.25</div><div class="l">6变量预测力|r|上限</div></div>'+
 '<div class="kpi"><div class="v green">88.2%</div><div class="l">唯一可用:商品方向13周</div></div>';

// S1
const lag=A.S1_gm_leadlag.full_sample_r;
document.getElementById('s1').innerHTML='<p><b>旧结论</b>：'+A.S1_gm_leadlag.old_12q_claim+'</p>'+
 '<p><b class="bad">长样本证伪</b>：'+A.S1_gm_leadlag.verdict+'</p>'+
 '<p class="note">k&gt;0=毛利率领先股价k季，k&lt;0=股价领先毛利率。全样本最强在 k=-3（股价领先毛利率3季），与旧结论方向相反。</p>';
let lt='<table><tr><th>k</th>'+Object.keys(lag).map(k=>'<th>'+k+'</th>').join('')+'</tr><tr><td>r</td>'+
 Object.values(lag).map(v=>'<td class="num '+(v<0?'bad':'good')+'">'+f(v,3)+'</td>').join('')+'</tr></table>';
document.getElementById('s1').innerHTML+=lt;
let yr=A.S1_gm_leadlag.yearly_r;
let yt='<h3>逐年 r（毛利率 → 领先 2 季股价）：符号剧烈翻转</h3><table><tr><th>年</th>'+
 Object.keys(yr).map(y=>'<th>'+y+'</th>').join('')+'</tr><tr><td>r</td>'+
 Object.values(yr).map(v=>'<td class="num '+(v<0?'bad':'good')+'">'+f(v,2)+'</td>').join('')+'</tr></table>';
document.getElementById('s1_yearly').innerHTML=yt;
echarts.init(document.getElementById('c_lag')).setOption({
 title:{text:'毛利率→股价 领先滞后相关（84季）',left:'center',textStyle:{fontSize:13}},
 tooltip:{trigger:'axis'},grid:{left:50,right:20,bottom:30,top:40},
 xAxis:{type:'category',data:Object.keys(lag),name:'k(季)'},yAxis:{type:'value',name:'r'},
 series:[{type:'bar',data:Object.values(lag).map(v=>({value:v,itemStyle:{color:v<0?'#1a9c5b':'#d93a3a'}}))}]
});

// S2
let s2='<table><tr><th>变量</th><th>h</th><th>r全样本</th><th>r训练(≤2020)</th><th>r验证(2021+)</th><th>逐年一致正年</th><th>判定</th></tr>';
for(const [name,v] of Object.entries(A.S2_predictive_power)){
  for(const [h,x] of Object.entries(v)){
    const signOk=(x.r_train!==null&&x.r_valid!==null&&x.r_train*x.r_valid>0);
    s2+=`<tr><td>${name}</td><td class="num">${h}</td><td class="num">${f(x.r_all,3)}</td><td class="num">${f(x.r_train,3)}</td><td class="num">${f(x.r_valid,3)}</td><td class="num">${x.year_consistency_pos}/${x.year_consistency_total}</td><td>${signOk?'<span class="tag mid">同号但弱</span>':'<span class="tag no">反号</span>'}</td></tr>`;
  }
}
s2+='</table>';
document.getElementById('s2').innerHTML=s2;

// S3
let s3='<p>全局季度σ=<b class="red">'+f(A.S3_conditional_sigma.global_quarterly_sigma_pct)+'%</b>（周σ3.99%按√13放大，实际因跳空更大）。用毛利率状态分组定条件σ后：</p>'+
 '<table><tr><th>状态口径</th><th>分组训练std</th><th>条件σ</th><th>区间宽(全局z1)</th><th>区间宽(条件z1)</th><th>样本外方向</th><th>always-up</th></tr>';
for(const [k,v] of Object.entries(A.S3_conditional_sigma.states)){
  const gs=Object.entries(v.train_groups).map(([s,g])=>s+' '+f(g.std_pct)+'%').join(' / ');
  const cs=Object.entries(v.cond_sigma_pct).map(([s,c])=>s+' '+f(c)+'%').join(' / ');
  s3+=`<tr><td>${k}</td><td>${gs}</td><td>${cs}</td><td class="num">${f(v.interval_width_pp.global_z1,0)}pp</td><td class="num bad">${f(v.interval_width_pp.cond_z1,0)}pp</td><td class="num">${v.oos_dir}</td><td class="num">${v.always_up}</td></tr>`;
}
s3+='</table><div class="note">条件σ反而更宽（因高位组波动更大），且样本外方向 h2 与 always-up 持平、h4 仅略高——基本面锚定无任何净收益。</div>';
document.getElementById('s3').innerHTML=s3;

// Width tradeoff
document.getElementById('w_intro').innerHTML='<p>既然换锚点无效，实用做法是<b>明确你的容错</b>：想要多窄的区间，就接受对应命中率。下表基于周模型（商品方向漂移），2026 样本外。</p>';
let wt='<table><tr><th>horizon</th><th>区间宽度(±pp)</th><th>对称区间命中(无漂移)</th><th>对称区间命中(商品漂移)</th><th>单侧命中(方向+单边界)</th><th>方向准确率</th></tr>';
for(const [h,rows] of Object.entries(W.widths)){
  for(const x of rows){
    wt+=`<tr><td>${h}周</td><td class="num">±${x.w}</td><td class="num">${f(x.hit0)}%</td><td class="num ${x.hit1>=x.hit0?'good':''}">${f(x.hit1)}%</td><td class="num">${f(x.hit_one_side)}%</td><td class="num">${f(x.dir)}%</td></tr>`;
  }
}
wt+='</table>';
document.getElementById('w_table').innerHTML=wt;
// chart: 13周 对称命中 vs 宽度
const w13=W.widths['13'];
echarts.init(document.getElementById('c_width')).setOption({
 title:{text:'13周：区间越窄命中越低（对称 vs 单侧）',left:'center',textStyle:{fontSize:13}},
 tooltip:{trigger:'axis'},legend:{bottom:0,data:['对称(商品漂移)','单侧(方向+单边界)']},
 grid:{left:50,right:20,bottom:40,top:40},
 xAxis:{type:'category',data:w13.map(x=>'±'+x.w)},yAxis:{type:'value',name:'命中率%',max:100},
 series:[
  {name:'对称(商品漂移)',type:'line',data:w13.map(x=>x.hit1),smooth:true,itemStyle:{color:'#2b5cff'}},
  {name:'单侧(方向+单边界)',type:'line',data:w13.map(x=>x.hit_one_side),smooth:true,itemStyle:{color:'#e8901a'}}
 ]
});

document.getElementById('verdict').innerHTML=
 '<p><b>能不能得到"区间不太夸张"的可用模型？——分层回答：</b></p><ol>'+
 '<li><span class="tag no">证伪</span><b>基本面锚定</b>：毛利率信号在长样本是伪相关，6变量全弱，条件σ区间更宽。不要用它替代波动率锚定。</li>'+
 '<li><span class="tag ok">可用</span><b>季度方向</b>（13周 88.2%）：商品方向信号仍有真实信息，用于"未来一季偏涨/偏跌"判断。</li>'+
 '<li><span class="tag mid">权衡</span><b>窄区间</b>：13周 ±5% 对称命中仅 32%、±15% 才 85%；要窄就得接受低命中，这是 σ 决定的硬约束，不是模型能突破的。</li>'+
 '<li><span class="tag no">警惕</span><b>单侧命中虚高</b>：方向+单边界看似 90%+，但那不是对称区间，且 2026 下跌年方向高命中含年份编码。</li>'+
 '</ol><p><b>机制诚实</b>：股价年化σ28.7%，任何 13 周对称区间想同时"窄(&lt;10pp)"且"高命中(&gt;80%)"在数学上做不到——两者由同一波动率决定。'+
 '降波动只能靠<b>更短周期</b>或<b>接受方向而非点位</b>，不是换基本面锚点。</p>'+
 '<p><b>最终建议</b>：用商品方向判季度方向；需要区间时按 §④ 按容错选宽度；不做全年点位预测；任何输出非买卖建议。</p>';
document.getElementById('disc').innerHTML='<b>守界</b>：'+A.meta.boundary+'；'+W.meta.boundary;
</script>
</body>
</html>
"""

if __name__ == "__main__":
    build()
