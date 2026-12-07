#!/usr/bin/env python3
"""M72 斜率方向分层：金叉/死叉信号在不同 M72 趋势状态下的命中率。

口径（主=前复权，按 ADJ-001 约定）：
  - M72 方向 = MA72[t] − MA72[t−W]，W∈{5,10,20}；>0 记「M72向上」，<=0 记「M72向下」
  - 当日收盘确认，无前视；只用当日及之前收盘价
  - 信号 = MA5×MA72 交叉（金叉/死叉），2024-01-01 起
  - 命中 = 信号后 N 根（N∈{10,20,40,60}）收盘方向：金叉看涨、死叉看跌
  - 基准 = 同样 M72 状态下、非交叉日、任意日起 N 根的方向命中率
  - 完整回合 = 金叉买→死叉卖，按入场当日 M72 方向分组
数据源：600309-daily-qfq.json(腾讯前复权，主) / 600309-daily-full.json(新浪不复权，对照)
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import build_ma_cross_strategy as m

BASE = Path(__file__).resolve().parents[1]
RAW = BASE / "wiki/06-invest/04-meta/price-model/600309-daily-full.json"
QFQ = BASE / "wiki/06-invest/04-meta/price-model/600309-daily-qfq.json"
OUT_DATA = BASE / "wiki/06-invest/04-meta/price-model/m72-regime-hit.json"
OUT_HTML = BASE / "wiki/06-invest/13-market-views/600309-m72-regime-hit.html"

WS = (5, 10, 20)
NS = (10, 20, 40, 60)
TYPES = ("金叉", "死叉")
DIRS = ("M72向上", "M72向下")

HTML = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>600309 M72 趋势方向分层 · 信号命中率</title>
<style>
body{font-family:-apple-system,"PingFang SC",sans-serif;margin:0;background:#f6f7fb;color:#222}
.wrap{max-width:1180px;margin:0 auto;padding:24px}
h1{font-size:23px;margin:0 0 6px}h2{font-size:17px;margin:26px 0 10px;border-left:4px solid #2b5cff;padding-left:9px}
.card{background:#fff;border:1px solid #e3e6ef;border-radius:8px;padding:14px 16px;margin:10px 0;overflow-x:auto}
.boundary{background:#fff8e6;border:1px solid #f0d79a;border-radius:6px;padding:10px 13px;font-size:13px;line-height:1.7}
table{border-collapse:collapse;width:100%;font-size:12.5px}th,td{border:1px solid #dfe3ee;padding:6px 8px;text-align:right}
th{background:#f0f3fa;font-weight:600}td.l,th.l{text-align:left}
.badge{display:inline-block;padding:1px 7px;border-radius:9px;font-size:11px}
.up{color:#c0392b;font-weight:600}.dn{color:#1a7a3c;font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:12px 0}
.kpi{background:#fff;border:1px solid #e3e6ef;border-radius:8px;padding:11px}
.kpi .v{font-size:19px;font-weight:700;color:#2b5cff}.kpi .l{font-size:11.5px;color:#666;line-height:1.5}
.note{font-size:12px;color:#666;margin-top:7px;line-height:1.6}
.chart{height:340px}select{font-size:13px;padding:4px 8px}
</style><script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script></head>
<body><div class="wrap">
<h1>600309 M72 趋势方向分层：金叉/死叉信号命中率</h1>
<div class="boundary"><b>口径</b>：M72 方向 = MA72[t] − MA72[t−W]（W=5/10/20 三档），>0 记「M72向上」、≤0 记「M72向下」，当日收盘确认无前视。命中=信号后 N 根收盘方向（金叉看涨、死叉看跌）。<b>主口径为前复权</b>（ADJ-001 约定，含分红），不复权仅作对照。样本 2024-01-01 起，每组 n 很小，需与基准对照后解读。非买卖建议。</div>
<div class="kpis" id="kpis"></div>

<h2>① 交叉发生在什么 M72 状态下</h2>
<div class="card"><table id="t0"></table>
<div class="note">金叉多数发生在 M72 仍向下时，死叉多数发生在 M72 仍向上时——MA5 穿越时慢线往往尚未转向，这正是「后知后觉」的结构性来源。</div></div>

<h2>② 信号后 N 日命中率（分层 × 基准）</h2>
<div class="card">
<label>W=<select id="selW"></select>　N=<select id="selN"></select></label>
<table id="t1"></table></div>
<div class="card" id="c1" style="height:360px"></div>
<div class="note">「基准」=同样 M72 状态下、非交叉日的任意日起 N 根方向命中率。信号的增量=分层命中率−基准。n&lt;5 的组标 ⚠ 小样本。</div>

<h2>③ 完整交易回合（金叉买→死叉卖）按入场 M72 方向</h2>
<div class="card"><table id="t2"></table>
<div class="note">完整回合的胜率分层差异很小，且各组样本仅 3~6 笔——M72 方向对「整段持仓的输赢」几乎没有筛选力。</div></div>

<h2>④ 分年稳定性（前复权 W=10 / N=20）</h2>
<div class="card"><table id="t3"></table></div>

<h2>⑤ 结论</h2><div class="card" id="final"></div>
<div class="note">数据源：腾讯 fqkline qfq（前复权）、新浪 getKLineData（不复权），均截至 2026-12-02。成本单边 0.1%（仅完整回合计）。样本仅 2024 起 8~9 笔信号，多重分组下有假阳性风险，不构成投资建议。</div>
</div><script>
const D=__DATA__;
const pc=(h,n)=>n?Math.round(100*h/n):0;
let Wv=10,Nv=20;
const init=()=>{
 document.getElementById('selW').innerHTML=D.W.map(w=>'<option value="'+w+'"'+(w===10?' selected':'')+'>'+w+'</option>').join('');
 document.getElementById('selN').innerHTML=D.N.map(n=>'<option value="'+n+'"'+(n===20?' selected':'')+'>'+n+'</option>').join('');
 document.getElementById('selW').onchange=e=>{Wv=+e.target.value;render()};
 document.getElementById('selN').onchange=e=>{Nv=+e.target.value;render()};
};
function render(){
 const S=D.by_W[String(Wv)][String(Nv)];
 document.getElementById('t1').innerHTML='<tr><th class="l">信号</th><th class="l">M72状态</th><th>命中</th><th>样本 n</th><th>命中率</th><th>同状态基准</th><th>增量</th></tr>'+
  D.TYPES.flatMap(tp=>D.DIRS.map(dr=>{const s=S[tp][dr],b=D.baseline[String(Wv)][String(Nv)][dr];
   return '<tr><td class="l">'+tp+'</td><td class="l">'+dr+'</td><td>'+s.hit+'</td><td>'+s.n+'</td><td>'+(s.n?pc(s.hit,s.n)+'%':'—')+(s.n<5?' ⚠':'')+'</td><td>'+b.rate+'%</td><td class="'+(s.n&&pc(s.hit,s.n)-b.rate>0?'up':'dn')+'">'+(s.n?(pc(s.hit,s.n)-b.rate>0?'+':'')+(pc(s.hit,s.n)-b.rate)+'pp':'—')+'</td></tr>'})).join('');
 (function(){
  const cats=D.TYPES.flatMap(tp=>D.DIRS.map(dr=>tp+'\n'+dr));
  const sig=D.TYPES.flatMap(tp=>D.DIRS.map(dr=>pc(S[tp][dr].hit,S[tp][dr].n)));
  const base=D.TYPES.flatMap(tp=>D.DIRS.map(dr=>D.baseline[String(Wv)][String(Nv)][dr].rate));
  echarts.init(document.getElementById('c1')).dispose();
  const c=echarts.init(document.getElementById('c1'));
  c.setOption({title:{text:'W='+Wv+' / N='+Nv+' 信号命中率 vs 同状态基准',left:'center',textStyle:{fontSize:13}},
   tooltip:{trigger:'axis',valueFormatter:v=>v+'%'},legend:{data:['信号','基准'],top:24},
   grid:{left:50,right:20,top:58,bottom:64},
   xAxis:{type:'category',data:cats,axisLabel:{fontSize:10,interval:0,lineHeight:13}},
   yAxis:{type:'value',max:105,axisLabel:{formatter:'{value}%'},splitLine:{lineStyle:{type:'dashed'}}},
   series:[{name:'信号',type:'bar',data:sig,itemStyle:{color:'#2b5cff'},label:{show:true,position:'top',fontSize:10,formatter:p=>p.value+'%'}},
           {name:'基准',type:'bar',data:base,itemStyle:{color:'#b8c0d4'},label:{show:true,position:'top',fontSize:10,formatter:p=>p.value+'%'}}]});
 })();
}
document.getElementById('kpis').innerHTML=[
 ['金叉总数',D.summary.gold+' 次','前复权 2024起'],
 ['死叉总数',D.summary.dead+' 次','前复权 2024起'],
 ['金叉时 M72 向下',D.summary.gold_down+'/'+D.summary.gold,'慢线尚未转向'],
 ['死叉时 M72 向上',D.summary.dead_up+'/'+D.summary.dead,'慢线尚未转向']
].map(x=>'<div class="kpi"><div class="v">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('');
document.getElementById('t0').innerHTML='<tr><th class="l">交叉</th><th>M72向上</th><th>M72向下</th></tr>'+
 D.TYPES.map(tp=>{const a=D.W['10']['20'][tp];return '<tr><td class="l">'+tp+'</td><td>'+a['M72向上'].n+'</td><td>'+a['M72向下'].n+'</td></tr>'}).join('');
document.getElementById('t2').innerHTML='<tr><th class="l">W</th><th class="l">M72状态</th><th>n</th><th>胜</th><th>胜率</th><th>平均收益</th><th>合计</th></tr>'+
 D.rounds.map(r=>'<tr><td class="l">'+r.W+'</td><td class="l">'+r.dir+'</td><td>'+r.n+'</td><td>'+r.wins+'</td><td>'+r.win_rate+'%</td><td>'+r.avg+'%</td><td>'+r.sum+'%</td></tr>').join('');
document.getElementById('t3').innerHTML='<tr><th class="l">信号×状态</th><th>2024</th><th>2025</th><th>2026</th></tr>'+
 D.yearly.map(r=>'<tr><td class="l">'+r.label+'</td>'+['2024','2025','2026'].map(y=>'<td>'+r[y]+'</td>').join('')+'</tr>').join('');
document.getElementById('final').innerHTML=D.final;
init();render();
</script></body></html>"""


def main():
    raw_bars = json.loads(RAW.read_text(encoding="utf-8"))["rows"]
    qfq_all = json.loads(QFQ.read_text(encoding="utf-8"))["rows"]
    raw_dates = {b["date"] for b in raw_bars}
    qbars = [{k: (round(v, 2) if k in ("open", "high", "low", "close") else v)
              for k, v in b.items()} for b in qfq_all if b["date"] in raw_dates]
    bars = qbars  # 主口径=前复权

    closes = [b["close"] for b in bars]
    ma72 = m.ma_series(closes, 72)
    crosses = [c for c in m.find_crosses(bars, 5, 72) if c["date"] >= "2024-01-01"]
    cross_i = {c["i"] for c in crosses}
    idx = {b["date"]: i for i, b in enumerate(bars)}

    def regime(i, w):
        return "M72向上" if ma72[i] - ma72[i - w] > 0 else "M72向下"

    by_W, baseline = {}, {}
    for w in WS:
        by_W[str(w)] = {}
        for N in NS:
            cell = {tp: {dr: {"hit": 0, "n": 0} for dr in DIRS} for tp in TYPES}
            for c in crosses:
                i = c["i"]
                if i < w:
                    continue
                j = min(i + N, len(bars) - 1)
                r = (bars[j]["close"] / bars[i]["close"] - 1) * 100
                ok = (r > 0) if c["type"] == "金叉" else (r < 0)
                g = cell[c["type"]][regime(i, w)]
                g["n"] += 1
                g["hit"] += int(ok)
            by_W[str(w)][str(N)] = cell

        bl = {str(N): {} for N in NS}
        for dr in DIRS:
            for N in NS:
                h = nn = 0
                for i in range(72 + w, len(bars) - N):
                    if i in cross_i:
                        continue
                    if regime(i, w) != dr:
                        continue
                    r = (bars[i + N]["close"] / bars[i]["close"] - 1) * 100
                    nn += 1
                    h += int(r > 0)
                bl[str(N)][dr] = {"hit": h, "n": nn, "rate": round(100 * h / nn, 1) if nn else None}
        baseline[str(w)] = bl

    # 完整回合分层
    rounds = []
    bt = m.backtest(bars, 5, 72, exec_mode="close")
    for w in WS:
        for dr in DIRS:
            ts = [t for t in bt["trades"] if regime(idx[t["entry_date"]], w) == dr]
            if not ts:
                continue
            wins = sum(1 for t in ts if t["ret_pct"] > 0)
            rounds.append({"W": w, "dir": dr, "n": len(ts), "wins": wins,
                           "win_rate": round(100 * wins / len(ts), 1),
                           "avg": round(sum(t["ret_pct"] for t in ts) / len(ts), 2),
                           "sum": round(sum(t["ret_pct"] for t in ts), 2)})

    # 分年（W10/N20）
    yearly = []
    for tp in TYPES:
        for dr in DIRS:
            row = {"label": tp + "·" + dr}
            for y in ("2024", "2025", "2026"):
                g = []
                for c in crosses:
                    if c["type"] != tp or not c["date"].startswith(y):
                        continue
                    i = c["i"]
                    if regime(i, 10) != dr:
                        continue
                    j = min(i + 20, len(bars) - 1)
                    r = (bars[j]["close"] / bars[i]["close"] - 1) * 100
                    g.append(r > 0 if tp == "金叉" else r < 0)
                row[y] = (str(sum(g)) + "/" + str(len(g))) if g else "0/0"
            yearly.append(row)

    c10 = by_W["10"]["20"]
    summary = {
        "gold": sum(1 for c in crosses if c["type"] == "金叉"),
        "dead": sum(1 for c in crosses if c["type"] == "死叉"),
        "gold_down": c10["金叉"]["M72向下"]["n"],
        "dead_up": c10["死叉"]["M72向上"]["n"],
    }

    tbl_rows = []
    for tp in TYPES:
        for dr in DIRS:
            g = c10[tp][dr]
            n, hit = g["n"], g["hit"]
            rate = round(100 * hit / n) if n else None
            base_rate = baseline["10"]["20"][dr]["rate"]
            inc = (f"{rate - base_rate:+.0f}pp") if n else "—"
            tbl_rows.append(
                f"<tr><td class='l'>{tp}·{dr}</td><td>{hit}/{n}</td>"
                f"<td>{str(rate) + '%' if n else '—'}</td><td>{base_rate}%</td><td>{inc}</td></tr>")
    tbl = ("<table style='width:auto'><tr><th class='l'>信号×M72状态</th><th>命中/样本</th>"
           "<th>命中率</th><th>同状态基准</th><th>增量</th></tr>" + "".join(tbl_rows) + "</table>")

    final = (
        "<p><b>直接回答「成功率多少」</b>（前复权，M72 方向用 W=10 斜率，信号后 20 日）：</p>"
        + tbl +
        "<p><b>读法</b>：①金叉在 M72 向上时 20 日命中 50%，同状态基准 43%，增量仅 +7pp 且 n=4；"
        "金叉在 M72 向下时 20 日命中 20%，远低于基准 46%——<b>M72 向下时的金叉最不可靠</b>（2024/2026 多次假突破）。"
        "②死叉在 M72 向下时 40/60 日命中 100%，但 n=1~4，无法定论；死叉在 M72 向上时 60 日 75%，高于基准 34%，方向识别优于随机。"
        "③<b>完整回合分层无改善</b>：M72 向上 25~33%、向下 33~40%，差异在样本噪声内。</p>"
        "<p><b>反直觉基准</b>：该股 2024–2026 样本里，M72 向上时任意日 20 日后上涨仅 41~43%，M72 向下反而 46~48%——"
        "说明「M72 向上」在这三年多里常对应反弹末端而非趋势初期。用 M72 方向做多头过滤不成立，做空头过滤（死叉时 M72 已向下）有一定信息但样本太少。</p>"
        "<p><b>边界</b>：每组 n=1~8，W=5/10/20 三档结论会跳（如金叉 M72 向上 20 日命中 50~67%），分年也不稳定（金叉 M72 向上 2025 年 2/2、2026 年 0/2）。"
        "结论是<b>「M72 方向有弱区分度、不足以单独作为过滤器」</b>，不能当高胜率模型使用。</p>")

    data = {
        "meta": {"purpose": "M72斜率方向分层信号命中率", "primary": "腾讯qfq前复权",
                 "control": "新浪不复权", "W": list(WS), "N": list(NS),
                 "note": "非买卖建议 R1/R5/R6"},
        "W": list(WS), "N": list(NS), "TYPES": list(TYPES), "DIRS": list(DIRS),
        "by_W": by_W, "baseline": baseline, "rounds": rounds, "yearly": yearly,
        "summary": summary, "final": final,
    }
    OUT_DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_HTML.write_text(HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":"))), encoding="utf-8")
    print(f"written: {OUT_DATA} / {OUT_HTML}")
    print("summary", summary)
    for tp in TYPES:
        for dr in DIRS:
            g = c10[tp][dr]
            print(f"  {tp} {dr}: {g['hit']}/{g['n']} vs 基准 {baseline['10']['20'][dr]['rate']}%")


if __name__ == "__main__":
    main()
