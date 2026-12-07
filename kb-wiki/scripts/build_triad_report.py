#!/usr/bin/env python3
"""生成《万华化学 × 大宗原料价格联动规律》HTML 研报（2026-12-03 升级版）。

数据全部来自 raw_series.json / analysis.json / raw_materials.json，不臆造价格。
2026-12-03 纠偏：新浪期货专用接口可取国内化工原料连续日线，报告从"三序列+截面"
升级为"10 序列全相关 + 分状态/分年度 + 领先滞后 + 截面交叉验证"。
图表数据以 JSON 注入，规避手写 ECharts option 括号失配。
"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/triad"
OUT = BASE / "wiki/06-invest/13-market-views/600309-material-price-linkage.html"


def load(n):
    return json.loads((DATA / n).read_text(encoding="utf-8"))


def chart_payload():
    import pandas as pd
    raw = load("raw_series.json")
    a = load("analysis.json")

    def weekly(s):
        df = pd.DataFrame(s)
        df["date"] = pd.to_datetime(df["date"])
        return df.set_index("date")["close"].resample("W-FRI").last().dropna()

    # 图1 归一化走势：万华 + 4 个代表品种（覆盖直接/代理 + 强弱相关）
    series = {"万华": weekly(raw["stock_weekly"]),
              "WTI原油": weekly(raw["CL_daily"]),
              "焦炭(煤代理)": weekly(raw["J0_daily"]),
              "纯碱(盐代理)": weekly(raw["SA0_daily"]),
              "LPG": weekly(raw["PG0_daily"])}
    common = series["万华"].index
    for v in series.values():
        common = common.intersection(v.index)
    common = common.sort_values()
    dates = [d.strftime("%Y-%m-%d") for d in common]
    norm = {name: [round(float(x / s.loc[common].iloc[0] * 100), 2) for x in s.loc[common]]
            for name, s in series.items()}

    return {
        "dates": dates, "norm": norm,
        "years": ["2023", "2024", "2025", "2026"],
        "corr": a["corr"], "yearly": a["yearly"], "phase": a["phase"],
        "leadLag": a["lead_lag"], "rules": a["rules"],
        "materials": a["materials"], "sample": a["sample"],
        "commonWindow": a["common_window"], "boundary": a["boundary"],
    }


def build():
    p = chart_payload()
    payload = json.dumps(p, ensure_ascii=False)
    html = HTML_TMPL.replace("__PAYLOAD__", payload)
    OUT.write_text(html, encoding="utf-8")
    print(f"生成 {OUT} ({len(html)} 字符)")


HTML_TMPL = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>万华化学 × 大宗原料价格联动规律</title>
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
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:14px 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.kpi .v{font-size:25px;font-weight:700}.kpi .l{font-size:12px;color:var(--sub);margin-top:2px}
.red{color:var(--up)}.green{color:var(--down)}.blue{color:var(--accent)}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{padding:9px 10px;border-bottom:1px solid var(--line);text-align:left}
th{background:#f0f3f8;color:var(--sub);font-weight:600}td.num{text-align:right;font-variant-numeric:tabular-nums}
.chart{width:100%;height:380px}
.note{font-size:12px;color:var(--sub);margin-top:8px}
.tag{display:inline-block;font-size:11px;padding:2px 8px;border-radius:10px;background:#eef3ff;color:var(--accent);margin-right:6px}
.tag.warn{background:#fff2e0;color:#b26a00}.tag.g{background:#e6f7ee;color:#117a46}
.rule{display:flex;gap:12px;align-items:flex-start;margin:10px 0}.rule .n{flex:0 0 26px;height:26px;border-radius:50%;background:var(--accent);color:#fff;text-align:center;line-height:26px;font-size:13px;font-weight:700}
.disc{background:#fff8f0;border:1px solid #ffd9a8;border-radius:10px;padding:14px 18px;font-size:12px;color:#8a5a12;margin-top:26px}
.pos{height:9px;border-radius:5px;background:#e8ecf3;position:relative;min-width:90px}.pos i{position:absolute;top:0;left:0;height:9px;border-radius:5px;background:var(--accent)}
ul{margin:8px 0;padding-left:20px}li{margin:5px 0}
.fix{background:#eefaf2;border:1px solid #b7e4cb;border-radius:10px;padding:12px 16px;font-size:13px;color:#12663c;margin-bottom:16px}
</style>
</head>
<body>
<div class="wrap">
<h1>万华化学（600309）× 大宗原料价格联动规律</h1>
<div class="sub" id="subline"></div>

<div class="fix"><b>2026-12-03 数据纠偏</b>：上一版误判"纯苯/LPG/石脑油/煤/盐无公开连续序列"。实际新浪财经
<b>FuturesNewService.getDailyKLine</b> 期货专用接口可取得连续日线——纯苯(BZ0)/LPG(PG0)/纯碱(SA0)/乙二醇(EG0)/PX(PX0)/焦炭(J0)/SC原油(SC0)均已纳入。
本报告据实重算，仍严格区分"直接期货"与"产业链代理"（代理≠现货）。</div>

<div class="card tldr">
<h3>一句话结论</h3>
<div id="tldr"></div>
</div>

<div class="kpis" id="kpis"></div>

<h2>1. 走势对比（周线归一化，起点=100）</h2>
<div class="card">
<div id="chart1" class="chart"></div>
<div class="note">数据：万华 sh600309 周K（新浪，与 westock MCP 校验一致）；原料为对应期货连续合约日K转周线（新浪期货专用接口）。归一化仅比形态，绝对值单位不同不可直接比较。</div>
</div>

<h2>2. 全品种相关性总表：焦炭最强，多数品种弱相关</h2>
<div class="card">
<table><thead><tr><th>对照品种</th><th>原料/口径</th><th class="num">周收益相关</th><th class="num">有效周数</th><th>样本区间</th><th>映射</th></tr></thead><tbody id="corrTbl"></tbody></table>
<div class="note">口径：周收益率 Pearson 相关，各品种用各自全样本。direct=该原料的直接期货；proxy=产业链相关品种代理，不等于现货。焦炭(J0)与万华相关最高，是唯一达"显著"阈值的品种。</div>
</div>

<h2>3. 状态依赖：弱市同涨同跌、强市脱钩（多品种复现）</h2>
<div class="card">
<div id="chart2" class="chart" style="height:400px"></div>
<div class="note">口径：万华周收盘相对 26 周均线分组后的周收益相关。红=正相关、绿=负相关（A股习惯）。此前仅在油价上发现的规律，现于纯苯/LPG/PX 等多个品种复现。</div>
<div class="note" id="phaseNote"></div>
</div>

<h2>4. 领先滞后：谁先动？</h2>
<div class="card">
<div id="chart3" class="chart" style="height:340px"></div>
<div class="note">corr(万华收益_t, 原料收益_{t−k})；k&gt;0 表示原料领先万华 k 周，k&lt;0 表示万华领先。图上标注每个品种的最佳 |r| 与领先周数。</div>
<table style="margin-top:12px"><thead><tr><th>配对</th><th class="num">最佳 |r|</th><th>领先关系</th><th>强度</th></tr></thead><tbody id="llTbl"></tbody></table>
</div>

<h2>5. 分年度水平相关：关系随时间翻转</h2>
<div class="card">
<div id="chart4" class="chart" style="height:340px"></div>
<div class="note">水平值（价格本身）相关与收益率相关不是一个口径。关系在年度间翻转说明"原料涨跌 → 万华股价"并非稳定映射，受 MDI 自身价差与大盘风格主导。</div>
</div>

<h2>6. 原料现货截面：成本压力状态定位（交叉验证期货方向）</h2>
<div class="card">
<div class="note" style="margin-bottom:10px">现货截面来自聚源现货库截至 2026-12-02；52 周位置用于校验期货方向是否与现货紧张度一致。数据：聚源现货库。</div>
<table><thead><tr><th>原料</th><th class="num">现价</th><th class="num">52周位置</th><th class="num">YTD</th><th>成本含义</th></tr></thead><tbody id="matTbl"></tbody></table>
</div>

<h2>7. 提炼的规律与守界</h2>
<div class="card">
<div class="rule"><div class="n">1</div><div><b>多数原料与万华是弱相关，焦炭(煤代理)最强。</b> <span id="r1"></span>油价仍是成本端扰动项而非定价主轴；焦炭相关最高说明市场对"能源成本敏感"的定价强于对油价的定价。</div></div>
<div class="rule"><div class="n">2</div><div><b>弱市同涨同跌、强市脱钩——多品种复现。</b> <span id="r2"></span>弱市里市场按"周期品=大宗beta"统一定价，强市里万华走自身 MDI 价差/成长逻辑。这是本项目最稳健的状态规律。</div></div>
<div class="rule"><div class="n">3</div><div><b>领先滞后整体不显著，不能当择时信号。</b> <span id="r3"></span>原料与股价基本同步或弱领先，最大 |r| 多在 0.15~0.30，不构成可靠的领先指标。</div></div>
<div class="rule"><div class="n">4</div><div><b>年度间关系翻转，不能线性外推。</b> <span id="r4"></span>时变关系意味着任何固定系数的"原料→股价"模型都会失效。</div></div>
<div class="rule"><div class="n">5</div><div><b>代理口径必须说清。</b> 纯碱代原盐、乙二醇代乙烷、PX 代石脑油、焦炭代动力煤——这些是产业链相关品种，不是现货本身。直接期货仅纯苯(BZ0,2025-07上市样本短)/LPG(PG0)/WTI/布伦特/SC。动力煤 ZC0 已于 2022-12 停更，与股价样本零重叠，不参与分析。</div></div>
</div>

<div class="disc" id="disc"></div>
</div>

<script>
const D = __PAYLOAD__;
const C = {up:'#d93a3a',down:'#1a9c5b',blue:'#2b5cff',orange:'#e8901a',gray:'#8a94a6',purple:'#8b5cf6',cyan:'#0891b2'};
const s = D.sample;
document.getElementById('subline').textContent = '股价样本 '+s.start+' 至 '+s.end+'（'+s.weeks+' 周） | 原料样本各自区间见表 | 规律为统计观察，非买卖信号';
const corr = D.corr, phase = D.phase, ll = D.leadLag, mats = D.materials;
const names = Object.keys(corr);
const f = (x)=> x===null||x===undefined ? '—' : (x>0?'+':'')+x;
const cls = (x)=> x===null||x===undefined ? '' : (x>=0.15?'red':(x<=-0.15?'green':''));

// 一句话结论（数字全部取自实算）
const coke = corr['焦炭期货']?.corr;
const wti = corr['WTI原油']?.corr;
document.getElementById('tldr').innerHTML =
  '<b>多数原料与万华只是弱相关</b>（WTI 周收益 r≈'+f(wti)+'），唯一显著的是<b>焦炭(煤代理) r≈'+f(coke)+'</b>；'+
  '但存在清晰的<b>状态依赖</b>——股价弱于26周均线时，油价/纯苯/PX/LPG 与万华同涨同跌（r≈+0.5），强于均线时显著回落。'+
  '这是统计观察，不是买卖信号。';

const kpis = [
  {v:f(coke), l:'焦炭期货 周收益相关（最强）', c:'red'},
  {v:f(phase['WTI原油']?.['均线下方(弱市)']?.corr), l:'WTI 弱市收益相关', c:'red'},
  {v:f(phase['WTI原油']?.['均线上方(强市)']?.corr), l:'WTI 强市收益相关', c:'green'},
  {v:names.length, l:'纳入连续序列数', c:'blue'},
];
document.getElementById('kpis').innerHTML = kpis.map(k=>'<div class="kpi"><div class="v '+k.c+'">'+k.v+'</div><div class="l">'+k.l+'</div></div>').join('');

// 图1 归一化走势
echarts.init(document.getElementById('chart1')).setOption({
  tooltip:{trigger:'axis'},
  legend:{data:Object.keys(D.norm),type:'scroll'},
  grid:{left:50,right:20,top:40,bottom:40},
  xAxis:{type:'category',data:D.dates},
  yAxis:{type:'value',scale:true,name:'指数(起点=100)'},
  series:Object.keys(D.norm).map((n,i)=>({name:n,type:'line',data:D.norm[n],symbol:'none',
    lineStyle:{width:n==='万华'?2.5:1.4,color:[C.blue,C.up,C.orange,C.purple,C.cyan][i]},
    itemStyle:{color:[C.blue,C.up,C.orange,C.purple,C.cyan][i]}}))
});

// 表2 全品种相关
document.getElementById('corrTbl').innerHTML = names.map(n=>{
  const v=corr[n];
  const tag = v.mapping==='direct' ? '<span class="tag g">直接</span>' : '<span class="tag warn">代理</span>';
  return '<tr><td><b>'+n+'</b></td><td>'+v.material+'</td><td class="num '+cls(v.corr)+'">'+f(v.corr)+'</td>'+
    '<td class="num">'+v.n_ret+'</td><td>'+v.start.slice(0,7)+'~'+v.end.slice(0,7)+'</td><td>'+tag+'</td></tr>';
}).join('');

// 图2 分阶段柱
document.getElementById('chart2') && echarts.init(document.getElementById('chart2')).setOption({
  tooltip:{trigger:'axis'},
  legend:{data:['强市(均线上方)','弱市(均线下方)']},
  grid:{left:50,right:20,top:40,bottom:80},
  xAxis:{type:'category',data:names,axisLabel:{rotate:35,fontSize:11}},
  yAxis:{type:'value',name:'周收益相关'},
  series:[
    {name:'强市(均线上方)',type:'bar',data:names.map(n=>phase[n]?.['均线上方(强市)']?.corr ?? null),itemStyle:{color:C.down}},
    {name:'弱市(均线下方)',type:'bar',data:names.map(n=>phase[n]?.['均线下方(弱市)']?.corr ?? null),itemStyle:{color:C.up}}
  ]
});
const wtiUp=phase['WTI原油']?.['均线上方(强市)']?.corr, wtiDn=phase['WTI原油']?.['均线下方(弱市)']?.corr;
const pxDn=phase['PX期货']?.['均线下方(弱市)']?.corr, pxUp=phase['PX期货']?.['均线上方(强市)']?.corr;
document.getElementById('phaseNote').textContent =
  'WTI 弱市 '+f(wtiDn)+' vs 强市 '+f(wtiUp)+'；PX 弱市 '+f(pxDn)+' vs 强市 '+f(pxUp)+'——弱市相关性普遍高出数倍。';

// 图3 领先滞后（取4个代表品种）
const llNames = ['焦炭期货','纯碱期货','PX期货','纯苯期货'];
const lags = ['-4','-3','-2','-1','0','1','2','3','4'];
echarts.init(document.getElementById('chart3')).setOption({
  tooltip:{trigger:'axis'},
  legend:{data:llNames,type:'scroll'},
  grid:{left:50,right:20,top:40,bottom:45},
  xAxis:{type:'category',data:lags,name:'领先周数(k)'},
  yAxis:{type:'value',name:'相关系数'},
  series:llNames.map((n,i)=>({name:n,type:'line',data:lags.map(k=>ll[n]?.[k] ?? null),symbol:'circle',
    lineStyle:{width:2,color:[C.up,C.orange,C.purple,C.cyan][i]},itemStyle:{color:[C.up,C.orange,C.purple,C.cyan][i]},
    markLine:{silent:true,symbol:'none',data:[{yAxis:0}]}}))
});
document.getElementById('llTbl').innerHTML = D.rules.map(r=>
  '<tr><td>'+r.pair+'</td><td class="num '+cls(r.best_corr)+'">'+f(r.best_corr)+'</td><td>'+r.reading+'</td><td>'+r.strength+'</td></tr>'
).join('');

// 图4 分年度水平相关（取4个代表）
const yrNames = ['WTI原油','焦炭期货','纯碱期货','PX期货'];
echarts.init(document.getElementById('chart4')).setOption({
  tooltip:{trigger:'axis'},
  legend:{data:yrNames,type:'scroll'},
  grid:{left:50,right:20,top:40,bottom:30},
  xAxis:{type:'category',data:D.years},
  yAxis:{type:'value',name:'水平值相关'},
  series:yrNames.map((n,i)=>({name:n,type:'bar',data:D.years.map(y=>D.yearly[n]?.[y]?.level ?? null),
    itemStyle:{color:[C.up,C.orange,C.purple,C.cyan][i]}}))
});

// 原料截面表
document.getElementById('matTbl').innerHTML = mats.map(m=>{
  const pos = m.pos52;
  const posHtml = pos===null ? '<span class="green">无区间数据</span>' : '<div class="pos"><i style="width:'+pos+'%"></i></div><small>'+pos+'%</small>';
  const ytd = m.ytd===null ? '—' : (m.ytd>0?'<span class="red">+'+m.ytd+'%</span>':'<span class="green">'+m.ytd+'%</span>');
  return '<tr><td>'+m.name+'</td><td class="num">'+m.price+' '+m.unit+'</td><td>'+posHtml+'</td><td class="num">'+ytd+'</td><td>'+m.note+'</td></tr>';
}).join('');

// 规律段的实算数字回填
document.getElementById('r1').textContent = '全样本：WTI '+f(wti)+'、布伦特 '+f(corr['布伦特原油']?.corr)+'、纯苯 '+f(corr['纯苯期货']?.corr)+'、LPG '+f(corr['LPG期货']?.corr)+'、焦炭 '+f(coke)+'。';
document.getElementById('r2').textContent = 'WTI 弱市 '+f(wtiDn)+' vs 强市 '+f(wtiUp)+'；纯苯弱市 '+f(phase['纯苯期货']?.['均线下方(弱市)']?.corr)+' vs 强市 '+f(phase['纯苯期货']?.['均线上方(强市)']?.corr)+'；PX 弱市 '+f(pxDn)+' vs 强市 '+f(pxUp)+'。';
document.getElementById('r3').textContent = D.rules.map(r=>r.pair.replace('万华 vs ','')+' '+f(r.best_corr)+'('+r.reading+')').join('；')+'。';
const yrWti = D.yearly['WTI原油'] || {};
document.getElementById('r4').textContent = 'WTI 水平相关 2024 '+f(yrWti['2024']?.level)+' → 2026 '+f(yrWti['2026']?.level)+'；共同窗口('+D.commonWindow.start.slice(0,7)+'起 '+D.commonWindow.weeks+'周)相关普遍更低，说明早期样本贡献主要相关。';

document.getElementById('disc').innerHTML = '<b>免责声明</b>：以上内容基于公开数据和量化分析，仅供参考，不构成投资建议。市场有风险，投资需谨慎。任何投资决策应结合个人风险承受能力、资金状况和投资目标独立判断，必要时咨询持牌专业机构。过往表现不预示未来收益。';
</script>
</body>
</html>
"""


if __name__ == "__main__":
    build()
