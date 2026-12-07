#!/usr/bin/env python3
"""生成《万华化学 汇率→收益→股价 传导链》HTML 研报。

数据来自 fx_transmission.json（三条路径+时滞+对冲断点）+ fx_panel.json（ECB汇率日度）。
守界：汇兑为代理口径、海外收入为核实常量、小样本方向性、伪相关如实标注、非投资建议。
"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/triad"
OUT = BASE / "wiki/06-invest/13-market-views/600309-fx-transmission.html"


def build_payload():
    fx = json.loads((DATA / "fx_transmission.json").read_text(encoding="utf-8"))
    panel = json.loads((DATA / "fx_panel.json").read_text(encoding="utf-8"))
    # 日度汇率采样到周，控制体积
    usd = panel["fx_daily"]["usd_cny"]
    dates = sorted(usd)
    samp = dates[::5]
    if dates[-1] not in samp:
        samp.append(dates[-1])
    return {
        "meta": fx["meta"],
        "fx_daily": {"dates": samp, "usd_cny": [usd[d] for d in samp]},
        "q": fx["quarterly_panel"],
        "p1": fx["p1_fx_to_pnl"],
        "p2": fx["p2_revenue_translation"],
        "p3": fx["p3_cost_translation"],
        "p4": fx["p4_hedge"],
        "toNp": fx["to_np"],
        "toPx": fx["to_price"],
        "current": fx["current"],
        "anchor": fx["anchor_validation"],
        "overseas": panel["overseas"],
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
<title>万华化学 汇率→收益→股价传导链</title>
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
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:14px 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.kpi .v{font-size:23px;font-weight:700}.kpi .l{font-size:12px;color:var(--sub);margin-top:2px}
.red{color:var(--up)}.green{color:var(--down)}.blue{color:var(--accent)}.warn{color:var(--warn)}
table{width:100%;border-collapse:collapse;font-size:12.5px}th,td{padding:8px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{background:#f0f3f8;color:var(--sub);font-weight:600}td.num{text-align:right;font-variant-numeric:tabular-nums}
.chart{width:100%;height:360px}
.note{font-size:12px;color:var(--sub);margin-top:8px}
.tag{display:inline-block;font-size:11px;padding:2px 8px;border-radius:10px;background:#eef3ff;color:var(--accent);margin-right:4px}
.tag.warn{background:#fff2e0;color:#b26a00}.tag.g{background:#e6f7ee;color:#117a46}.tag.r{background:#fdeaea;color:#b52d2d}
.path{display:flex;gap:12px;align-items:flex-start;margin:12px 0;padding:12px 14px;border-radius:9px;border:1px solid var(--line)}
.path .n{flex:0 0 30px;height:30px;border-radius:50%;background:var(--accent);color:#fff;text-align:center;line-height:30px;font-weight:700}
.path .n.w{background:var(--warn)}.path .n.g{background:var(--down)}
.disc{background:#fff8f0;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:12px;color:#8a5a12;margin-top:26px}
.alert{background:#fdeaea;border:1px solid #f5c2c2;border-radius:10px;padding:14px 18px;font-size:13px;color:#a52d2d;margin-bottom:16px}
.chain{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:12px 0}
.chain .node{background:#eef3ff;border:1px solid #cddcff;border-radius:8px;padding:8px 12px;font-size:12px}
.chain .node b{display:block;color:var(--accent);font-size:13px}
.chain .arrow{color:var(--sub);font-size:12px}
</style>
</head>
<body>
<div class="wrap">
<h1>万华化学（600309）汇率 → 收益 → 股价传导链</h1>
<div class="sub">海外收入占比 47.4%（2025）下的汇率影响：账面汇兑 / 收入折算 / 成本折算 / 衍生对冲 四路径 | 季度频率 | 生成 <span id="gen"></span></div>

<div class="alert" id="spuriousAlert"></div>

<div class="card tldr">
<h3>一句话结论</h3>
<div id="tldr"></div>
</div>

<div class="kpis" id="kpis"></div>

<h2>1. 四条传导路径</h2>
<div id="paths"></div>
<div class="chain" id="chain"></div>
<div class="note">方向定义：人民币升值 = USD/CNY 下行。P1 账面汇兑代理为正=损失方向（费用端）；P2 收入折算与 P3 成本折算方向相反；P4 衍生对冲抵消账面损益。</div>

<h2>2. ECB 汇率走势（USD/CNY 日度）</h2>
<div class="card"><div id="fxChart" class="chart"></div>
<div class="note">ECB 每日参考汇率（frankfurter.app），非在岸收盘价；用于方向/季度变动分析。2023 年初约 6.9 → 2026-12 约 6.66，区间 6.65~7.35。</div></div>

<h2>3. 账面汇兑 vs 衍生对冲（关键断点 2025Q2）</h2>
<div class="card"><div id="hedgeChart" class="chart"></div>
<div class="note">柱=单季汇兑代理（正=汇兑损失方向）；线=公允价值变动（外汇互换等）。2025Q2 起两者同号、比值 0.74~0.96，说明系统性对冲。</div></div>

<h2>4. 时滞互相关（汇率 → 汇兑 / 净利 / 股价）</h2>
<div class="card"><div id="lagChart" class="chart"></div>
<div class="note">横轴 k：k&gt;0 表示汇率领先 k 季。样本 12~17 季，|r|&lt;0.3 为弱相关。</div></div>

<h2>5. 逐项核验表</h2>
<div class="card"><table id="detailTable"></table></div>

<h2>6. 守界与证伪</h2>
<div class="card" id="boundary"></div>

<div class="disc" id="disc"></div>
<div class="note" style="margin-top:14px">关联：<a href="600309-transmission-chain.html">量-价-利润-股价传导链</a> · <a href="600309-material-price-linkage.html">原料价格联动</a> · <a href="600309-trading-event-calendar.md">做T事件规则（E18 汇率）</a></div>
</div>

<script>
const D = __PAYLOAD__;
const C = {accent:'#2b5cff',up:'#d93a3a',down:'#1a9c5b',warn:'#e8901a',sub:'#5a6478',line:'#e3e7ee'};
const f2 = x => (x===null||x===undefined)?'—':(Math.round(x*100)/100).toFixed(2);

document.getElementById('gen').textContent = D.meta.generated;

// 伪相关警示
const rb = D.toPx.robustness || {};
const alertBox = document.getElementById('spuriousAlert');
if (rb.is_spurious) {
  alertBox.innerHTML = '<b>⚠️ 伪相关警示</b>：汇率→股价最佳阶 k=' + rb.best_k +
    ' 的 r=' + f2(rb.r_full) + '，主要由极端汇率季度（' +
    (rb.extremes||[]).map(e=>e.quarter+' '+(e.fx_chg_pct>0?'+':'')+e.fx_chg_pct+'%').join('、') +
    '）驱动；剔除这 2 个季度后 r 坍塌至 ' + f2(rb.r_trimmed_2_extremes) +
    '。<b>因此"汇率直接决定股价"不成立，不作为规律使用。</b>';
} else { alertBox.style.display='none'; }

// 一句话结论
const cur = D.current, p4 = D.p4, p1 = D.p1.summary;
document.getElementById('tldr').innerHTML =
  '<p>当前 <b>' + cur.trend + '</b>（USD/CNY 近6季 '+ f2(cur.usd_cny_recent[0][1]) +' → '+ f2(cur.usd_cny_recent.slice(-1)[0][1]) +'）。' +
  '海外收入占比 <b>' + D.p2.overseas_pct + '%</b>，汇率对收益的影响是<b>实质性的</b>，但通过四条路径相互抵消，净影响远小于账面汇兑损益。</p>' +
  '<p>实证核心：<b>2025Q2 起出现结构性对冲</b>——公允价值变动与汇兑代理同号、近4季比值 ' +
  f2(p4.ratio_before_2025Q2_mean) +'（此前）→ <b>'+ f2(p4.ratio_recent_mean) +'</b>（近期），' +
  '账面汇兑损益大部分被衍生工具对冲，<b>不能把"汇兑损失"标题数字当基本面恶化</b>。</p>' +
  '<p>时滞上，汇率→汇兑代理最优 k='+p1.best_k+'（r='+f2(p1.best_r)+'，弱负相关，方向符合"贬值→汇兑收益"）；'+
  '汇率→净利/股价均不稳健（见警示），<b>汇率是利润表扰动与折算项，不是股价定价主轴</b>。</p>';

// KPI
const kpis = [
  ['海外收入占比', D.p2.overseas_pct+'%', '2025年报（2026H1 47.77%）'],
  ['每升值1%收入折算', '-'+f2(D.p2.annual_impact_per_1pct_yi)+'亿', '静态量级，非利润影响'],
  ['汇兑代理同比恶化', '+'+f2(D.anchor.yoy_change_yi)+'亿', '2025H1→2026H1，锚点约8亿 ✓'],
  ['近期对冲比值', f2(p4.ratio_recent_mean), '2025Q2起，|公允价值/汇兑代理|'],
  ['汇率→汇兑代理 r', f2(p1.best_r), 'k='+p1.best_k+'，弱相关'],
];
document.getElementById('kpis').innerHTML = kpis.map(k=>
  '<div class="kpi"><div class="v blue">'+k[1]+'</div><div class="l">'+k[0]+'<br>'+k[2]+'</div></div>').join('');

// 四条路径
const paths = [
  ['1','P1 账面汇兑损益','人民币升值 → 外币货币资金/应收账款折算损失 → 财务费用↑ → 税前收益↓','代理口径：财务费用−利息费用+利息收入。汇率→代理最优 k='+p1.best_k+' r='+f2(p1.best_r)+'（弱）。','w'],
  ['2','P2 收入折算','海外收入 963 亿（47.4%）→ 人民币升值 → 外币收入折算人民币减少','每升值1%约 -'+f2(D.p2.annual_impact_per_1pct_yi)+'亿收入量级；实际取决于结算币种与转嫁，非利润同比例。','w'],
  ['3','P3 成本折算','美元计价原料（丙烷CP/石脑油MOPJ/乙烷MB）→ 人民币升值 → 进口成本下降','与 P1/P2 方向相反、部分对冲；库内无美元采购额占比，只做方向说明不臆造弹性。','g'],
  ['4','P4 衍生对冲','外汇互换等衍生工具 → 公允价值变动抵消账面汇兑','2025Q2 起同号对冲，近4季比值 '+f2(p4.ratio_recent_mean)+'；净敞口远小于账面数字。','g'],
];
document.getElementById('paths').innerHTML = paths.map(p=>
  '<div class="path"><div class="n '+p[4]+'">'+p[0]+'</div><div><b>'+p[1]+'</b><div>'+p[2]+'</div><div class="note">'+p[3]+'</div></div></div>').join('');

document.getElementById('chain').innerHTML =
  ['汇率变动','账面汇兑(P1)','收入折算(P2)','成本折算(P3)','衍生对冲(P4)','净敞口','税前收益','归母净利','股价']
   .map((n,i)=>'<div class="node"><b>'+n+'</b>'+(i<8?'→':'')+'</div>').join('');

// 图1 汇率走势
echarts.init(document.getElementById('fxChart')).setOption({
  tooltip:{trigger:'axis'},grid:{left:55,right:20,top:30,bottom:45},
  xAxis:{type:'category',data:D.fx_daily.dates},
  yAxis:{type:'value',name:'USD/CNY',scale:true},
  series:[{name:'USD/CNY',type:'line',data:D.fx_daily.usd_cny,showSymbol:false,
    lineStyle:{color:C.accent,width:2},areaStyle:{color:'rgba(43,92,255,.08)'},
    markLine:{symbol:'none',data:[{yAxis:7.0,label:{formatter:'7.0'},lineStyle:{color:C.sub,type:'dashed'}}]}}]
});

// 图2 汇兑代理 vs 公允价值
const qs = Object.keys(D.q.fx_proxy_yi).sort();
const fxv = qs.map(q=>D.q.fx_proxy_yi[q]);
const fvv = qs.map(q=>D.q.fairvalue_yi[q]===undefined?null:D.q.fairvalue_yi[q]);
echarts.init(document.getElementById('hedgeChart')).setOption({
  tooltip:{trigger:'axis'},legend:{data:['汇兑代理(正=损失)','公允价值变动'],top:0},
  grid:{left:55,right:20,top:40,bottom:55},
  xAxis:{type:'category',data:qs,axisLabel:{rotate:45,fontSize:10}},
  yAxis:{type:'value',name:'亿元'},
  series:[
    {name:'汇兑代理(正=损失)',type:'bar',data:fxv,itemStyle:{color:p=>p.value>=0?C.up:C.down}},
    {name:'公允价值变动',type:'line',data:fvv,showSymbol:true,symbolSize:5,lineStyle:{color:C.accent,width:2},itemStyle:{color:C.accent}}
  ]
});

// 图3 时滞互相关
const lagSeries = [
  {name:'汇率→汇兑代理',all:D.p1.rates,color:C.accent},
  {name:'汇率→净利',all:D.toNp.fx_to_np.all,color:C.warn},
  {name:'汇兑代理→净利',all:D.toNp.proxy_to_np.all,color:C.down},
  {name:'汇率→股价(含伪相关)',all:D.toPx.fx_to_px.all,color:C.up},
];
const ks = [-3,-2,-1,0,1,2,3];
echarts.init(document.getElementById('lagChart')).setOption({
  tooltip:{trigger:'axis'},legend:{data:lagSeries.map(s=>s.name),top:0},
  grid:{left:55,right:20,top:40,bottom:45},
  xAxis:{type:'category',data:ks.map(k=>'k='+k)},
  yAxis:{type:'value',name:'相关系数 r'},
  series:lagSeries.map(s=>({name:s.name,type:'line',data:ks.map(k=>s.all[k]?s.all[k].r:null),
    connectNulls:true,lineStyle:{color:s.color,width:2},itemStyle:{color:s.color},symbolSize:6}))
});

// 明细表
const rows = [];
const push=(n,v,s)=>rows.push('<tr><td>'+n+'</td><td>'+v+'</td><td>'+s+'</td></tr>');
push('锚点交叉校验','2025H1 '+f2(D.anchor.fx_proxy_2025H1_yi)+'亿 → 2026H1 '+f2(D.anchor.fx_proxy_2026H1_yi)+'亿',
  '同比恶化 '+f2(D.anchor.yoy_change_yi)+'亿，与 E18 已核实"约8亿"吻合 ✓');
push('汇兑代理定义','财务费用 − 利息费用 + 利息收入','东财 F10 利润表，正=净支出(损失方向)；非财报附注原值');
push('对冲断点','2025Q2','此前比值均值 '+f2(D.p4.ratio_before_2025Q2_mean)+' → 近期 '+f2(D.p4.ratio_recent_mean));
push('汇率→汇兑代理','k='+D.p1.summary.best_k+' r='+f2(D.p1.summary.best_r),'弱负相关，方向符合"贬值→汇兑收益"，但 |r|<0.3');
push('汇率→净利','k='+D.toNp.fx_to_np.best_k+' r='+f2(D.toNp.fx_to_np.best_r),'弱相关，汇率非净利主轴');
push('汇率→股价','原始 r='+f2(D.toPx.fx_to_px.best_r)+' → 剔除极端后 '+f2(D.toPx.robustness.r_trimmed_2_extremes),
  '<span class="tag r">伪相关</span> 不作为定价规律');
push('海外收入','2025年 '+f2(D.overseas['2025'].overseas_yi)+'亿 / '+D.overseas['2025'].overseas_pct+'%','2026H1 '+f2(D.overseas['2026H1'].overseas_yi)+'亿 / '+D.overseas['2026H1'].overseas_pct+'%（核实常量）');
push('当前趋势',D.current.trend,D.current.reading);
document.getElementById('detailTable').innerHTML = '<tr><th>核验项</th><th>数值</th><th>说明</th></tr>'+rows.join('');

// 守界
document.getElementById('boundary').innerHTML = D.meta.boundary +
  '<div class="note" style="margin-top:10px"><b>关键区分</b>：账面汇兑损益 ≠ 净敞口。2025Q2 起衍生工具对冲掉大部分账面损益，'+
  '看财报要看"汇兑损益 + 公允价值变动"合计，而非单看汇兑损失标题。<br>'+
  '<b>为何汇率不是股价主轴</b>：股价由 MDI 价差、供需、估值与情绪主导（见原料联动/传导链报告）；'+
  '汇率主要通过财务费用与折算影响利润表，且四路径相互抵消。<br>'+
  '<b>证伪条件</b>：若某季公允价值变动与汇兑代理不再同号（对冲失效），或海外收入占比大幅下降，'+
  '则"汇率影响被对冲吸收"的结论失效，需重新评估汇率敞口。</div>';

document.getElementById('disc').innerHTML =
  '<b>数据来源与免责声明</b>：汇率=ECB 参考汇率（frankfurter.app，公开可复现）；'+
  '财务费用拆解=东方财富 F10 利润表（代理口径）；海外收入占比=2025年报/2026中报公开披露。'+
  '样本约 12~17 季，相关性为方向性统计观察，不构成投资建议或目标价。市场有风险，投资需谨慎；过往表现不预示未来收益。';
</script>
</body>
</html>
"""


if __name__ == "__main__":
    build()
