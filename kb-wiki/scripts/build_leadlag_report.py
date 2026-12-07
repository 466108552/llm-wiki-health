#!/usr/bin/env python3
"""生成《万华化学 单季产销→股价 领先滞后检验》HTML 报告。"""
from pathlib import Path
import json

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/triad/leadlag-production-sales.json"
OUT = BASE / "wiki/06-invest/13-market-views/600309-production-sales-leadlag.html"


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
<title>万华化学 单季产销→股价 领先滞后检验</title>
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
.tag.ok{background:#e6f7ee;color:#117a46}.tag.no{background:#ffeaea;color:#c0392b}
.disc{background:#fff8f0;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:12px;color:#8a5a12;margin-top:26px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:800px){.grid2{grid-template-columns:1fr}}
</style>
</head>
<body>
<div class="wrap">
<h1>万华化学（600309）单季产销 → 股价：领先滞后检验</h1>
<div class="sub">用户问「单季产销和股价是不是领先一季到二季」· 公网补全 Q4 与历史后重算 | 生成 <span id="gen"></span></div>

<div class="boundary" id="boundary"></div>
<div class="card tldr"><h3>一眼看懂</h3><div id="tldr"></div></div>
<div class="kpis" id="kpis"></div>

<h2>① 数据补全：从 9 季 → 29 季</h2>
<div class="card">
<div id="coverage"></div>
<div class="chart" id="c_cover"></div>
<div class="note">产量/销量为公告累计数差分出的单季值（聚氨酯系列）；季末股价取日线收盘。补全前仅 2024Q1–2026Q3 的 9 季且 Q4 全缺，补全后 2019Q1–2026Q3 共 29 季（含 7 个 Q4）。</div>
</div>

<h2>② 领先滞后矩阵（水平值）</h2>
<div class="card">
<div class="note">k&gt;0 = 产销领先股价 k 季；k&lt;0 = 股价领先产销。红=正相关，绿=负相关，绝对值越大色越深。</div>
<div class="chart" id="c_matrix"></div>
<table id="t_matrix"></table>
</div>

<h2>③ 去伪相关：差分口径 + 逐年符号</h2>
<div class="grid2">
<div class="card"><h3 style="margin-top:0">一阶差分 vs 股价收益</h3><div class="chart" id="c_diff" style="height:300px"></div><div class="note">若水平值相关只是共同趋势，差分后应消失或反号。</div></div>
<div class="card"><h3 style="margin-top:0">逐年相关性（k=-2）</h3><div id="t_yearly"></div><div class="note">同一年内相关符号翻转 = 跨年趋势伪造的整体相关。</div></div>
</div>

<h2>④ 结论与操作含义</h2>
<div class="card" id="verdict"></div>

<div class="disc" id="disc"></div>
</div>
<script>
const D = __PAYLOAD__;
const f = (x,n=3)=> x===null||x===undefined?'—':(typeof x==='number'?x.toFixed(n):x);
const col = r => r===null?'#bbb':(r>=0?`rgba(217,58,58,${Math.min(.15+Math.abs(r)*.8,.9)})`:`rgba(26,156,91,${Math.min(.15+Math.abs(r)*.8,.9)})`);
document.getElementById('gen').textContent = D.meta.generated;
document.getElementById('boundary').innerHTML = '<b>数据口径</b>：'+D.meta.source+'。'+D.meta.convention+'。'+D.meta.boundary;
document.getElementById('tldr').innerHTML =
 '<p><span class="tag no">否</span><b>不支持「单季产销领先股价 1–2 季」。</b>公网补 Q4 与历史后样本从 9 季扩到 '+D.obs.length+' 季，结论反转：</p>'+
 '<ul><li><b>产销率</b>与股价各滞后阶 |r|≤0.16，<b>无稳定领先关系</b>。</li>'+
 '<li><b>产量/销量</b>水平值看似「股价领先 1–2 季」（r≈0.32–0.34），但<b>逐年符号翻转、差分后反号</b> → 跨年趋势伪相关。</li>'+
 '<li>股价定价锚点仍是<b>毛利率拐点（领先 2 季 r=0.722）</b>；产销只用于确认基本面（产量→净利正相关）。</li></ul>'+
 '<p class="note">用户此前看到的「销量与股价负相关 r=-0.726」来自 9 季小样本 + 2025 极端期，补数据后不成立。</p>';

// KPI
const rate=D.matrix['产销率'].matrix, prod=D.matrix['单季产量'].matrix, sell=D.matrix['单季销量'].matrix;
document.getElementById('kpis').innerHTML = [
 ['样本季数', D.obs.length, '2019Q1–2026Q3'],
 ['产销率 k=+1', f(rate['1'].r_ex), '剔极端 · 近乎零'],
 ['产销率 k=+2', f(rate['2'].r_ex), '剔极端 · 近乎零'],
 ['产量 k=-2（股价领先）', f(prod['-2'].r_ex), '水平值 · 差分后反号'],
 ['销量 k=-2（股价领先）', f(sell['-2'].r_ex), '水平值 · 差分后反号'],
 ['产量 k=+2（产销领先）', f(prod['2'].r_ex), '剔极端 · 近乎零']
].map(([l,v,s])=>`<div class="kpi"><div class="v blue">${v}</div><div class="l">${l}<br><span style="font-size:10px">${s}</span></div></div>`).join('');

// 覆盖图
const cov = D.rows.filter(r=>r.price_qend!==null);
echarts.init(document.getElementById('c_cover')).setOption({
 tooltip:{trigger:'axis'}, grid:{left:50,right:50,top:30,bottom:50},
 legend:{data:['单季产量','季末股价'],bottom:0},
 xAxis:{type:'category',data:cov.map(r=>r.quarter),axisLabel:{interval:3,fontSize:10}},
 yAxis:[{type:'value',name:'万吨'},{type:'value',name:'元'}],
 series:[
  {name:'单季产量',type:'bar',data:cov.map(r=>r.prod_wt),itemStyle:{color:'#2b5cff'}},
  {name:'季末股价',type:'line',yAxisIndex:1,data:cov.map(r=>r.price_qend),smooth:true,symbol:'none',lineStyle:{color:'#d93a3a',width:2}}
 ]});
document.getElementById('coverage').innerHTML =
 `<b>公告 ${D.meta.source.match(/全量\s*(\d+)\s*期/)?.[1]||'37'} 期（2017Q1–2026Q3）</b>，含 9 个年报 Q4；股价日线 2000 根（2018-08 起）。干净对齐样本 <b>${D.obs.length} 季</b>。`;

// 矩阵热图
const vars=['产销率','单季产量','单季销量'], ks=[-4,-3,-2,-1,0,1,2,3,4];
const heat=[];
vars.forEach((v,vi)=>ks.forEach((k,ki)=>{const x=D.matrix[v].matrix[k]; if(x&&x.r_ex!==null) heat.push([ki,vi,x.r_ex]);}));
echarts.init(document.getElementById('c_matrix')).setOption({
 tooltip:{position:'top',formatter:p=>`${vars[p.value[1]]} k=${ks[p.value[0]]>0?'+':''}${ks[p.value[0]]}<br>r(剔极端)=${p.value[2]}`},
 grid:{left:80,right:30,top:20,bottom:55},
 xAxis:{type:'category',data:ks.map(k=>(k>0?'+':'')+k),axisLabel:{formatter:v=>'k='+v}},
 yAxis:{type:'category',data:vars},
 visualMap:{min:-0.5,max:0.5,calculable:true,orient:'horizontal',left:'center',bottom:0,inRange:{color:['#1a9c5b','#f4f7fb','#d93a3a']}},
 series:[{type:'heatmap',data:heat,label:{show:true,formatter:p=>f(p.value[2],2)},itemStyle:{borderColor:'#fff',borderWidth:2}}]});

let t='<tr><th>指标</th>'+ks.map(k=>`<th class="num">k=${k>0?'+':''}${k}</th>`).join('')+'</tr>';
vars.forEach(v=>{t+='<tr><td>'+v+'</td>'+ks.map(k=>{const x=D.matrix[v].matrix[k];const r=x?x.r_ex:null;return `<td class="num" style="color:${r===null?'#bbb':(r>0?'#d93a3a':'#1a9c5b')}">${f(r,2)}<br><span style="font-size:9px;color:#999">n${x?x.n_ex:0}</span></td>`;}).join('')+'</tr>';});
document.getElementById('t_matrix').innerHTML=t;

// 差分对比
const dks=[-2,-1,0,1,2];
echarts.init(document.getElementById('c_diff')).setOption({
 tooltip:{trigger:'axis'},legend:{data:vars,bottom:0},grid:{left:50,right:20,top:30,bottom:50},
 xAxis:{type:'category',data:dks.map(k=>(k>0?'+':'')+k)},yAxis:{type:'value',name:'r'},
 series:vars.map((v,i)=>({name:v,type:'bar',data:dks.map(k=>D.diff_check[v][k].r),itemStyle:{color:['#2b5cff','#e8901a','#9b59b6'][i]}}))});

// 逐年表
let yt='<tr><th>年份</th><th>n</th><th>年内 r（k=-2）</th><th>符号</th></tr>';
for(const [y,x] of Object.entries(D.yearly_sign['单季产量'])){
 const r=x.r; const s=r===null?'—':(r>0?'<span class="good">正</span>':'<span class="bad">负</span>');
 yt+=`<tr><td>${y}</td><td class="num">${x.n}</td><td class="num">${f(r)}</td><td>${s}</td></tr>`;}
document.getElementById('t_yearly').innerHTML=yt;

// 结论
const chg=D.changes;
document.getElementById('verdict').innerHTML =
 '<p><b>直接回答：</b>不是。「领先一季到二季」在补全数据后<b>不成立</b>。</p>'+
 '<ol><li><b>水平值假象</b>：产量 k=-2 的 r='+f(prod['-2'].r_ex)+'、销量 k=-2 的 r='+f(sell['-2'].r_ex)+
 '，看着像「股价领先 1–2 季」。但逐年 r 从 2022 的 +0.266 翻到 2025 的 −0.912、2026 又 +0.874，是跨年量价趋势凑出来的。</li>'+
 '<li><b>差分证伪</b>：产量 k=-2 差分后 r='+f(D.diff_check['单季产量']['-2'].r)+'（反号），产销率 k=-2 差分后 r='+f(D.diff_check['产销率']['-2'].r)+
 ' 但 k=+2 变 '+f(D.diff_check['产销率']['2'].r)+'——方向随阶数乱跳，无稳定领先结构。</li>'+
 '<li><b>产销率本身无关</b>：同步 r='+f(rate['0'].r_ex)+'，k=+1 r='+f(rate['1'].r_ex)+'，k=+2 r='+f(rate['2'].r_ex)+'，均接近 0。</li>'+
 '<li><b>正确用法</b>：产销数据确认基本面（单季产量→归母净利 r≈0.68）；股价盯毛利率拐点（领先 2 季 r=0.722），供给端看装置事件「新增 vs 退出」。</li></ol>'+
 '<p class="note">变化率口径（去共同趋势）：产销率 '+f(chg['产销率'].r_ex)+'、产量 '+f(chg['单季产量'].r_ex)+'、销量 '+f(chg['单季销量'].r_ex)+'，均弱。</p>';

document.getElementById('disc').innerHTML='<b>边界</b>：'+D.meta.boundary+'。相关非因果，不做买卖建议。数据均为公告原文数字，解析不到留空；早期公告单位「吨」已换算为「万吨」。';
</script>
</body>
</html>
"""

if __name__ == "__main__":
    build()
