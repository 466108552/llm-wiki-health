#!/usr/bin/env python3
"""2024-2026 日K高低点（缠论端点）+ 转多/转空信号清单页。

三个视图：
  1) 端点清单：加「M5 穿 M72 前后的点都算」过滤规则——
     金叉(MA5上穿MA72)：前最近【低点】+ 后最近【高点】；
     死叉(MA5下穿MA72)：前最近【高点】+ 后最近【低点】；
     后点限制在下一次交叉之前，避免跨段串点。端点与交叉双向对应。
     默认显示筛后25点(29条关系，4点双归属)，勾选「全部端点」可看原始51点。
  2) 信号清单：CAT 主口径 30 次穿越 + JTL 九法强顺向 6 次，标注转多/转空
  3) 逐日K线：全部日K OHLCV，筛后端点/信号当日高亮
MA 口径：日K收盘价简单均线 MA5/MA72（复用 build_ma_lines.py 乾坤九法口径），
交叉用相邻两日 MA5 vs MA72 比较，交叉当日收盘确认，无前视。规则为本模型自建 SELF-DEFINED。
数据源：600309-daily-full.json / chan-abc-trendline.json / jiufa-trendline-model.json（均已存在，无新增取数）
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
import build_chan_abc_trendline as cat  # noqa: E402

META_DIR = BASE / "wiki/06-invest/04-meta/price-model"
OUT = BASE / "wiki/06-invest/13-market-views/600309-daily-highlow-signals.html"
START = "2024-01-01"


def main():
    meta, bars = cat.load()
    by_date = {b["date"]: b for b in bars}

    merged = cat.ch.merge_inclusive(bars)
    fs = cat.fractals_with_field(bars, merged, "close")
    strokes = cat.strokes_from(fs, 4)
    eps = [e for e in cat.endpoints(strokes) if e["date"] >= START]

    # ---- M5 × M72 交叉（日K收盘价简单均线，交叉当日确认，无前视）----
    dates_all = [b["date"] for b in bars]
    closes_all = [b["close"] for b in bars]
    n = len(bars)
    ma5 = [None] * n
    ma72 = [None] * n
    for i in range(n):
        if i >= 4:
            ma5[i] = sum(closes_all[i - 4:i + 1]) / 5
        if i >= 71:
            ma72[i] = sum(closes_all[i - 71:i + 1]) / 72
    crosses = []
    for i in range(1, n):
        if None in (ma5[i], ma72[i], ma5[i - 1], ma72[i - 1]):
            continue
        if ma5[i - 1] <= ma72[i - 1] and ma5[i] > ma72[i]:
            crosses.append({"i": i, "date": dates_all[i], "type": "金叉"})
        if ma5[i - 1] >= ma72[i - 1] and ma5[i] < ma72[i]:
            crosses.append({"i": i, "date": dates_all[i], "type": "死叉"})
    crosses = [c for c in crosses if c["date"] >= START]
    date_to_i = {d: i for i, d in enumerate(dates_all)}

    # 规则：金叉=前低+后高 / 死叉=前高+后低；后点限下一次交叉之前（避免跨段）
    picked = {}  # date -> 关系数组（一个端点可服务多个交叉）
    for k, c in enumerate(crosses):
        nxt_i = crosses[k + 1]["i"] if k + 1 < len(crosses) else None
        if c["type"] == "金叉":
            want_pre, want_post = "bottom", "top"
        else:
            want_pre, want_post = "top", "bottom"
        prior = [e for e in eps if e["date"] < c["date"] and e["kind"] == want_pre]
        post = [e for e in eps if c["date"] < e["date"]
                and (nxt_i is None or date_to_i[e["date"]] < nxt_i)
                and e["kind"] == want_post]
        for e, side in [(prior[-1] if prior else None, "前"),
                        (post[0] if post else None, "后")]:
            if not e:
                continue
            gap = (c["i"] - date_to_i[e["date"]]) if side == "前" \
                else (date_to_i[e["date"]] - c["i"])
            picked.setdefault(e["date"], []).append({
                "cross_date": c["date"], "cross_type": c["type"],
                "side": side, "gap": gap,
            })

    # 端点清单：端点价(open/close) + 当日K线真实 high/low + M5×M72 穿前标注
    endpoints = []
    for e in eps:
        b = by_date.get(e["date"])
        rels = picked.get(e["date"], [])
        endpoints.append({
            "date": e["date"], "year": e["date"][:4],
            "kind": e["kind"], "ep": e["price"],
            "high": b["high"] if b else None, "low": b["low"] if b else None,
            "open": b["open"] if b else None, "close": b["close"] if b else None,
            "vol": b["volume"] if b else None,
            "picked": bool(rels), "rels": rels,
            "cross_date": rels[0]["cross_date"] if rels else None,
            "cross_type": rels[0]["cross_type"] if rels else None,
            "side": rels[0]["side"] if rels else None,
            "gap": rels[0]["gap"] if rels else None,
        })

    # 信号清单
    catd = json.loads((META_DIR / "chan-abc-trendline.json").read_text(encoding="utf-8"))
    signals = []
    for e in catd["signals"]["up"] + catd["signals"]["down"]:
        signals.append({
            "date": e["date"], "year": e["year"], "model": "CAT主口径",
            "dir": "转多" if e["dir"] == "up" else "转空",
            "vol": "放量" if e["volume_ok"] else "未放量",
            "vr": e["vol_ratio"], "a": e["A"], "c": e["C"],
            "cross": e["cross_pct"], "s20": e["sret20"], "s60": e["sret60"],
            "exC": e["exceed_C"],
        })
    jtld = json.loads((META_DIR / "jiufa-trendline-model.json").read_text(encoding="utf-8"))
    strong = [e for e in jtld["合并口径_36参数去重"]["dedup"]["cool10"]["events"]
              if e["score"]["consistency"] >= 2]
    for e in strong:
        j = e["jiufa"]
        signals.append({
            "date": e["date"], "year": e["year"], "model": "九法强顺向",
            "dir": "转多" if e["dir"] == "up" else "转空",
            "vol": j["vol"], "vr": None,
            "a": e["A"], "c": e["C"], "cross": e["cross_pct"],
            "s20": e["sret20"], "s60": e["sret60"], "exC": e.get("exceed_C"),
            "score": e["score"]["total"],
        })
    signals.sort(key=lambda x: (x["date"], x["model"]))

    ep_dates = {e["date"]: e["kind"] for e in endpoints if e["picked"]}
    cat_sig_dates = {}
    for s in signals:
        cat_sig_dates.setdefault(s["date"], []).append(s["dir"] + "·" + s["model"])

    daily = []
    for b in bars:
        if b["date"] < START:
            continue
        daily.append({
            "date": b["date"], "year": b["date"][:4],
            "open": b["open"], "high": b["high"], "low": b["low"],
            "close": b["close"], "volume": b["volume"],
            "ep": ep_dates.get(b["date"]), "sig": cat_sig_dates.get(b["date"]),
        })

    n_picked = sum(1 for e in endpoints if e["picked"])
    n_rels = sum(len(e["rels"]) for e in endpoints)
    blob = json.dumps({
        "meta": {"source": meta["source"], "symbol": meta["symbol"],
                 "n_bars": len(daily), "first": daily[0]["date"], "last": daily[-1]["date"],
                 "n_endpoints": len(endpoints), "n_picked": n_picked, "n_rels": n_rels,
                 "n_signals": len(signals), "n_crosses": len(crosses),
                 "note": "端点价=缠论笔端点的开/收价（用户口径，不用K线high/low）；"
                         "过滤规则=金叉取前低+后高/死叉取前高+后低(后点限下一交叉前),MA5×MA72日K收盘简单均线,"
                         "交叉当日确认无前视,SELF-DEFINED；一个端点可服务多个交叉(rels数组)；"
                         "sret按方向取符号，正=判对"},
        "endpoints": endpoints, "signals": signals, "daily": daily,
    }, ensure_ascii=False, separators=(",", ":"))

    html = HTML.replace("__DATA__", blob)
    OUT.write_text(html, encoding="utf-8")
    print(f"已生成 {OUT}（{len(html)} 字符）")
    print(f"  原始端点 {len(endpoints)} → 穿前后点 {n_picked}（关系 {n_rels} 条）/ 交叉 {len(crosses)} / 信号 {len(signals)} / 日K {len(daily)}")
    for y in ("2024", "2025", "2026"):
        print(f"  {y}: 穿前后点 {sum(1 for e in endpoints if e['year'] == y and e['picked'])}, "
              f"信号 {sum(1 for s in signals if s['year'] == y)}, "
              f"日K {sum(1 for d in daily if d['year'] == y)}")


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>600309 日K高低点与转多转空清单（2024–2026）</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js"></script>
<style>
:root{--bg:#f7f9fc;--card:#fff;--ink:#1f2733;--muted:#6b7688;--line:#e5e9f0;
--blue:#2b5cff;--green:#2fa96b;--red:#d64545;--orange:#e8901a}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;font-size:14px;line-height:1.5}
.wrap{max-width:1500px;margin:0 auto;padding:24px 28px 60px}
h1{font-size:24px;margin:0 0 6px}h2{font-size:18px;margin:26px 0 12px}
.sub{color:var(--muted);font-size:13px;margin-bottom:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin-bottom:18px;box-shadow:0 2px 10px rgba(30,50,90,.04)}
.boundary{background:#fff8ec;border:1px solid #f3dfb8;border-radius:8px;padding:10px 14px;font-size:13px;color:#7a5a20}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:14px 0}
.kpi{background:#f9fbff;border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.kpi .v{font-size:22px;font-weight:700;color:var(--blue)}
.kpi .l{font-size:12px;color:var(--muted);margin-top:3px}
.tabs{display:flex;gap:8px;margin:0 0 12px;flex-wrap:wrap}
.tab{padding:8px 16px;border:1px solid var(--line);border-radius:8px;background:#fff;cursor:pointer;font-size:13px}
.tab.on{background:var(--blue);color:#fff;border-color:var(--blue)}
.filters{display:flex;gap:8px;align-items:center;margin:10px 0;flex-wrap:wrap}
.filters label{font-size:12px;color:var(--muted)}
.fbtn{padding:5px 12px;border:1px solid var(--line);border-radius:6px;background:#fff;cursor:pointer;font-size:12px}
.fbtn.on{background:#eaf0ff;border-color:var(--blue);color:var(--blue);font-weight:600}
input[type=search]{padding:6px 10px;border:1px solid var(--line);border-radius:6px;font-size:13px;width:220px}
.tblwrap{overflow:auto;max-height:620px;border:1px solid var(--line);border-radius:8px;background:#fff}
table{border-collapse:collapse;width:100%;font-size:13px}
th{position:sticky;top:0;background:#eef3fb;z-index:1;padding:9px 10px;text-align:left;white-space:nowrap;border-bottom:1px solid var(--line);cursor:pointer}
td{padding:7px 10px;border-bottom:1px solid #eef1f6;white-space:nowrap}
tbody tr:nth-child(even){background:#fafbfd}
tbody tr.sig{background:#fff7e8}tbody tr.sig:nth-child(even){background:#fff4de}
.badge{display:inline-block;padding:2px 7px;border-radius:5px;font-size:11px;font-weight:600}
.up{background:#fdecec;color:var(--red)}.dn{background:#e8f6ee;color:var(--green)}
.epH{background:#eaf0ff;color:var(--blue)}.epL{background:#eef8f2;color:var(--green)}
.note{font-size:12px;color:var(--muted);margin-top:8px}
.disc{font-size:12px;color:var(--muted);border-top:1px solid var(--line);padding-top:14px;margin-top:24px}
</style>
</head>
<body>
<div class="wrap">
<h1>600309 日K高低点 × 转多/转空清单</h1>
<div class="sub" id="sub"></div>
<div class="boundary"><b>口径</b>：高低点＝缠论笔端点（顶/底分型中心那根原始K线），端点价取<b>开盘价或收盘价</b>（你定的口径，不用K线 real high/low；表里两列都给出供对照）。<b>过滤规则（你的要求）：M5 穿 M72 前后的点都算</b>——金叉(MA5上穿MA72)取前最近<b>低点</b>+后最近<b>高点</b>、死叉取前最近<b>高点</b>+后最近<b>低点</b>，后点限制在下一次交叉之前避免跨段串点；MA 用日K收盘价简单均线，交叉当日收盘确认无前视。原始 51 点筛到 <b>25 点</b>（29 条关系，4 点同时服务两交叉；2024:8 / 2025:6 / 2026:11）。默认只显示筛后点，勾选「全部端点」可看原始 51 点。转多/转空标注来自两套已验证模型：CAT 主口径（A/C 端点连线＋放量穿越）与九法强顺向（10日去聚集、一致性≥2）。<b>sret 按方向取符号，正数＝该方向判对</b>。该过滤规则为本模型自建 SELF-DEFINED，非九法原文。非买卖建议。</div>
<div class="kpis" id="kpis"></div>
<div class="card">
<div class="tabs">
<div class="tab on" data-v="ep">① 高低点（缠论端点）</div>
<div class="tab" data-v="sig">② 转多/转空信号</div>
<div class="tab" data-v="daily">③ 逐日K线（含标注）</div>
</div>
<div class="filters">
<label>年份</label><span id="yf"></span>
<label>搜索</label><input type="search" id="q" placeholder="日期 / 价格关键词">
<label id="allEpsLbl"><input type="checkbox" id="allEps"> 全部端点（含未穿M72）</label>
<label id="onlyLbl" style="display:none"><input type="checkbox" id="only"> 仅看有标注</label>
</div>
<div class="tblwrap"><table id="tbl"><thead id="th"></thead><tbody id="tb"></tbody></table></div>
<div class="note" id="cnt"></div>
</div>
<div class="disc">数据源：新浪财经日K不复权 OHLCV；缠论端点与信号为脚本机械识别。本页为数据清单，不构成投资建议；市场有风险，投资需谨慎。</div>
</div>
<script>
const D=__DATA__;
let view='ep', year='ALL', sortK='date', sortDir=1;
const esc=s=>String(s==null?'—':s);
function kpi(){
  const ys=['2024','2025','2026'];
  const pk=D.endpoints.filter(e=>e.picked);
  const nH=pk.filter(e=>e.kind==='top').length, nL=pk.filter(e=>e.kind==='bottom').length;
  const su=D.signals.filter(s=>s.dir==='转多').length, sd=D.signals.filter(s=>s.dir==='转空').length;
  document.getElementById('sub').textContent=D.meta.symbol+' · '+D.meta.first+' ~ '+D.meta.last+' · '+D.meta.n_bars+' 根日K · 数据源：'+D.meta.source;
  document.getElementById('kpis').innerHTML=[
   ['穿前后高低点',pk.length+' 个','原始'+D.endpoints.length+'个 → M5穿M72前后筛后；顶'+nH+' / 底'+nL],
   ['交叉 / 关系',D.meta.n_crosses+' / '+D.meta.n_rels,'16交叉29关系，4点双归属'],
   ['转多 / 转空',su+' / '+sd+' 次','CAT主口径+九法强顺向'],
   ['筛后分年',ys.map(y=>y+':'+pk.filter(e=>e.year===y).length).join(' '),'2024/2025/2026']
  ].map(x=>'<div class="kpi"><div class="v">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('');
  document.getElementById('yf').innerHTML=['ALL',...ys].map(y=>'<button class="fbtn'+(y===year?' on':'')+'" data-y="'+y+'">'+(y==='ALL'?'全部':y)+'</button>').join('');
}
const COLS={
 ep:[['date','高低点日期'],['year','年'],['kind','高/低'],['ep','端点价(开/收)'],['side','前/后'],['cross_type','确认交叉'],['cross_date','交叉日'],['gap','间隔根数'],['open','当日开'],['high','当日高'],['low','当日低'],['close','当日收']],
 sig:[['date','日期'],['year','年'],['model','模型'],['dir','方向'],['vol','量能'],['a','A点'],['c','C点'],['cross','穿越%'],['s20','20日判对%'],['s60','60日判对%'],['exC','越C']],
 daily:[['date','日期'],['year','年'],['open','开'],['high','高'],['low','低'],['close','收'],['volume','成交量'],['ep','端点'],['sig','信号标注']]
};
function rows(){
 let r = view==='ep'?D.endpoints.slice():view==='sig'?D.signals.slice():D.daily.slice();
 if(view==='ep'&&!document.getElementById('allEps').checked) r=r.filter(x=>x.picked);
 if(year!=='ALL') r=r.filter(x=>x.year===year);
 const q=document.getElementById('q').value.trim();
 if(q) r=r.filter(x=>JSON.stringify(x).includes(q));
 if(view==='daily'&&document.getElementById('only').checked)
   r=r.filter(x=>x.ep||x.sig);
 r.sort((a,b)=>{let x=a[sortK],y=b[sortK];if(x==null)x='';if(y==null)y='';
   return (x<y?-1:x>y?1:0)*sortDir;});
 return r;
}
function cell(k,v,row){
 if(k==='kind') return '<span class="badge '+(v==='top'?'epH':'epL')+'">'+(v==='top'?'高':'低')+'</span>';
 if(k==='cross_type') return v==null?'—':('<span class="badge '+(v==='金叉'?'up':'dn')+'">'+v+'</span>');
 if(k==='side') return v==null?'—':('<span class="badge '+(v==='前'?'epH':'epL')+'">'+v+'</span>');
 if(k==='cross_date'&&row.rels&&row.rels.length>1)
   return '<span title="'+row.rels.map(r=>r.side+'·'+r.cross_type+'@'+r.cross_date+'('+r.gap+'根)').join(' / ')+'">'+v+' +'+(row.rels.length-1)+'</span>';
 if(k==='dir') return '<span class="badge '+(v==='转多'?'up':'dn')+'">'+v+'</span>';
 if(k==='ep'&&view==='daily'&&v) return '<span class="badge '+(v==='top'?'epH':'epL')+'">'+(v==='top'?'高':'低')+'</span>';
 if(k==='sig'&&view==='daily'&&v) return v.map(s=>'<span class="badge '+(s.startsWith('转多')?'up':'dn')+'">'+s+'</span>').join(' ');
 if(k==='exC') return v==null?'—':(v?'是':'否');
 if(k==='vol'&&view==='sig') return '<span class="badge '+(v==='放量'?'up':'')+'">'+esc(v)+'</span>';
 if(k==='s20'||k==='s60'||k==='cross') return v==null?'—':(v>0?'+':'')+v;
 if(k==='volume'||k==='vol') return v==null?'—':Number(v).toLocaleString();
 return esc(v);
}
function render(){
 const cs=COLS[view];
 document.getElementById('th').innerHTML='<tr>'+cs.map(c=>'<th data-k="'+c[0]+'">'+c[1]+(sortK===c[0]?(sortDir>0?' ↑':' ↓'):'')+'</th>').join('')+'</tr>';
 const r=rows();
 document.getElementById('tb').innerHTML=r.map(row=>{
   const marked=view==='sig'||(view==='daily'&&(row.ep||row.sig));
   return '<tr'+(marked?' class="sig"':'')+'>'+cs.map(c=>'<td>'+cell(c[0],row[c[0]],row)+'</td>').join('')+'</tr>';
 }).join('');
 document.getElementById('cnt').textContent='显示 '+r.length+' / '+(view==='ep'?D.endpoints.length:view==='sig'?D.signals.length:D.daily.length)+' 条';
 document.querySelectorAll('th').forEach(th=>th.onclick=()=>{const k=th.dataset.k;if(sortK===k)sortDir*=-1;else{sortK=k;sortDir=1}render()});
}
document.querySelectorAll('.tab').forEach(t=>t.onclick=()=>{
 document.querySelectorAll('.tab').forEach(x=>x.classList.remove('on'));t.classList.add('on');
 view=t.dataset.v;sortK='date';sortDir=1;
 document.getElementById('onlyLbl').style.display=view==='daily'?'inline':'none';
 document.getElementById('allEpsLbl').style.display=view==='ep'?'inline':'none';
 document.getElementById('q').value='';render();
});
document.getElementById('yf').onclick=e=>{if(!e.target.dataset.y)return;
 year=e.target.dataset.y;
 document.querySelectorAll('#yf .fbtn').forEach(b=>b.classList.remove('on'));e.target.classList.add('on');render()};
document.getElementById('q').oninput=render;
document.getElementById('only').onchange=render;
document.getElementById('allEps').onchange=()=>{
 document.getElementById('tbl').querySelectorAll('th').forEach(th=>{if(th.dataset.k==='date'){sortK='date';sortDir=1}});
 render()};
kpi();
document.getElementById('allEpsLbl').style.display='inline';render();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
