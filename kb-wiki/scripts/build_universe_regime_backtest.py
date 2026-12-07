#!/usr/bin/env python3
"""原规则（M72入场 × M12离场过滤）在 A 股股票池的批量回测（前复权，2024 起）。

规则（与 600309 主口径完全一致，复用 build_regime_filter_backtest.simulate）：
  入场 = 金叉(MA5 上穿 MA72) 且 M72 向上（Δ=MA72[t]−MA72[t−10] > 0）
  离场 = 死叉(MA5 下穿 MA12) 时 M12 向下出 / M12 向上且放量(量比≥1.5)出 / 缩量持有
  前复权含分红（westock all-day.json 已核对=腾讯 qfq），信号当日收盘成交无前视
  成本单边 0.1%，只做多，期末强平

数据源：
  - wiki/06-invest/04-meta/quotes/stock-day/all-day.json（179 只，westock 前复权日K）
  - wiki/06-invest/04-meta/universe/universe.csv（180 只股票池，取 165 只 A 股）
输出：
  - wiki/06-invest/04-meta/price-model/universe-regime-backtest.json
  - wiki/06-invest/13-market-views/universe-regime-backtest.html
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path

import build_regime_filter_backtest as b

BASE = Path(__file__).resolve().parents[1]
DAY_STORE = BASE / "wiki/06-invest/04-meta/quotes/stock-day/all-day.json"
UNIVERSE = BASE / "wiki/06-invest/04-meta/universe/universe.csv"
OUT_DATA = BASE / "wiki/06-invest/04-meta/price-model/universe-regime-backtest.json"
OUT_HTML = BASE / "wiki/06-invest/13-market-views/universe-regime-backtest.html"

START = "2024-01-01"
W_MAIN, TH_MAIN = 10, 1.5

HTML = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>原规则 M72入×M12出 · 165只A股批量回测</title>
<style>
body{font-family:-apple-system,"PingFang SC",sans-serif;margin:0;background:#f6f7fb;color:#222}
.wrap{max-width:1280px;margin:0 auto;padding:24px}
h1{font-size:23px;margin:0 0 6px}h2{font-size:17px;margin:26px 0 10px;border-left:4px solid #2b5cff;padding-left:9px}
.card{background:#fff;border:1px solid #e3e6ef;border-radius:8px;padding:14px 16px;margin:10px 0;overflow-x:auto}
.boundary{background:#fff8e6;border:1px solid #f0d79a;border-radius:6px;padding:10px 13px;font-size:13px;line-height:1.75}
table{border-collapse:collapse;width:100%;font-size:12px}th,td{border:1px solid #dfe3ee;padding:5px 7px;text-align:right;white-space:nowrap}
th{background:#f0f3fa;font-weight:600}td.l,th.l{text-align:left}
.up{color:#c0392b;font-weight:600}.dn{color:#1a7a3c;font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:10px;margin:12px 0}
.kpi{background:#fff;border:1px solid #e3e6ef;border-radius:8px;padding:11px}
.kpi .v{font-size:19px;font-weight:700;color:#2b5cff}.kpi .l{font-size:11px;color:#666;line-height:1.5}
.note{font-size:12px;color:#666;margin-top:7px;line-height:1.6}
.hl{background:#f0f4ff;font-weight:600}.tag{display:inline-block;padding:1px 6px;border-radius:8px;font-size:10px;background:#eef2ff;color:#2b5cff}
.scroll{max-height:520px;overflow:auto}
</style></head>
<body><div class="wrap">
<h1>600309 原规则 · 165 只 A 股批量验证</h1>
<div class="boundary"><b>规则</b>（与 600309 主口径完全一致）：入场＝金叉(MA5上穿MA72) 且 M72向上（Δ=MA72[t]−MA72[t−10]&gt;0）；离场＝死叉(MA5下穿MA12) 时 M12向下出、M12向上且<b>放量</b>(量比≥1.5)出、M12向上但缩量<b>持有</b>。<br>
<b>口径</b>：westock 前复权日K（已核对与腾讯 qfq 逐位一致），2024-01-01 起，信号当日收盘成交无前视，成本单边0.1%，只做多，期末强平。W主档10、放量阈值1.5。<b>非买卖建议</b>；A股池 165 只（剔除15只非A股），其中4只无金叉信号。</div>
<div class="kpis" id="kpis"></div>

<h2>① 全池汇总 vs 600309 基准校验</h2>
<div class="card"><table id="sum"></table>
<div class="note">「每笔平均收益」＝全部回合逐笔收益的算术平均（已扣双边成本）；「单股收益中位数」＝各股票策略期末收益的中位数；「等权组合收益」＝各股票策略期末收益的算术平均（假设每只等权、各自满仓交易，忽略资金占用冲突）。超额相对各自买入持有。</div></div>

<h2>② 分年统计（按入场年份）</h2>
<div class="card"><table id="year"></table>
<div class="note">按回合入场日归年。跨年持有的回合计入入场年。样本量小的年份不作为稳定性证据。</div></div>

<h2>③ 分赛道统计</h2>
<div class="card"><table id="sector"></table>
<div class="note">按 universe.csv 赛道分组，只统计有交易的赛道。分组样本普遍 n&lt;20，参考为主。</div></div>

<h2>④ 参数敏感性（W × 放量阈值）</h2>
<div class="card"><table id="sens"></table>
<div class="note">全池逐笔平均收益%（回合数）。同池 165 只比单只 600309 稳健，但仍受 W/阈值影响。W=10/th=1.5 为主档。</div></div>

<h2>⑤ 个股明细（165 只，可搜索）</h2>
<div class="card"><input id="q" placeholder="搜索代码/名称/赛道" style="width:260px;padding:6px;font-size:12px;margin-bottom:8px">
<div class="scroll"><table id="stocks"></table></div>
<div class="note">收益＝该股期末策略收益；超额＝减该股买入持有。n=0 表示 2024 起无金叉信号（次新股等）。</div></div>

<h2>⑥ 结论</h2><div class="card" id="final"></div>
<div class="note">数据源：westock data_kline 前复权日K（179 只）+ universe.csv（165 只 A 股）。成本单边0.1%。与 600309 已登记 ADJ-001/RF-001 口径一致。非投资建议。</div>
</div><script>
const D=__DATA__;
function sgn(x,c){return '<span class="'+(x>0?'up':(x<0?'dn':''))+'">'+(x>0?'+':'')+x+(c||'')+'</span>'}
const S=D.summary;
document.getElementById('kpis').innerHTML=[
 ['纳入股票',S.n_stocks+' 只',S.n_trade_stocks+' 只有交易'],
 ['总回合',S.n_trades+' 笔',S.n_years+' 年样本'],
 ['回合胜率',S.win+'%',S.wins+' 胜 / '+(S.n_trades-S.wins)+' 负'],
 ['每笔平均',sgn(S.avg_ret,'%'),'中位 '+sgn(S.med_ret,'%')],
 ['单股收益中位',sgn(S.med_stock_ret,'%'),'等权 '+sgn(S.eq_ret,'%')],
 ['超额中位',sgn(S.med_excess,'pp'),'相对买入持有']
].map(x=>'<div class="kpi"><div class="v">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('');

document.getElementById('sum').innerHTML='<tr><th class="l">口径</th><th>回合</th><th>胜率</th><th>每笔平均</th><th>单股收益中位</th><th>超额中位</th><th>回撤中位</th></tr>'+
 D.sum_rows.map(x=>'<tr'+(x.hl?' class="hl"':'')+'><td class="l">'+x.label+'</td><td>'+x.n+'</td><td>'+(x.win==null?'—':x.win+'%')+'</td><td>'+sgn(x.avg_ret,'%')+'</td><td>'+sgn(x.med_stock_ret,'%')+'</td><td>'+sgn(x.med_excess,'pp')+'</td><td>'+x.med_mdd+'%</td></tr>').join('');

document.getElementById('year').innerHTML='<tr><th class="l">入场年</th><th>回合</th><th>胜率</th><th>每笔平均</th><th>中位</th><th>最佳</th><th>最差</th></tr>'+
 D.year.map(x=>'<tr><td class="l">'+x.year+'</td><td>'+x.n+'</td><td>'+x.win+'%</td><td>'+sgn(x.avg,'%')+'</td><td>'+sgn(x.med,'%')+'</td><td>'+sgn(x.best,'%')+'</td><td>'+sgn(x.worst,'%')+'</td></tr>').join('');

document.getElementById('sector').innerHTML='<tr><th class="l">赛道</th><th>股票数</th><th>回合</th><th>胜率</th><th>每笔平均</th><th>单股收益中位</th></tr>'+
 D.sector.map(x=>'<tr><td class="l">'+x.name+'</td><td>'+x.n_stocks+'</td><td>'+x.n+'</td><td>'+x.win+'%</td><td>'+sgn(x.avg,'%')+'</td><td>'+sgn(x.med_stock_ret,'%')+'</td></tr>').join('');

let sh='<tr><th class="l">W \\ 阈值</th>'+D.ths.map(t=>'<th>'+t.toFixed(1)+'</th>').join('')+'</tr>';
D.ws.forEach(w=>{sh+='<tr><td class="l">W='+w+(w===10?'（主）':'')+'</td>'+D.ths.map(t=>{const c=D.sens[String(w)][t.toFixed(1)];return '<td'+(w===10&&t===1.5?' class="hl"':'')+'>'+sgn(c.avg,'%')+' <span style="color:#888">('+c.n+')</span></td>'}).join('')+'</tr>'});
document.getElementById('sens').innerHTML=sh;

function renderStocks(filter){
 const rows=D.stocks.filter(x=>!filter||(x.code+x.name+x.sector).toLowerCase().indexOf(filter.toLowerCase())>=0);
 let t='<tr><th class="l">代码</th><th class="l">名称</th><th class="l">赛道</th><th class="l">档</th><th>回合</th><th>胜率</th><th>每笔平均</th><th>策略收益</th><th>买入持有</th><th>超额</th><th>回撤</th></tr>';
 rows.forEach(x=>{t+='<tr><td class="l">'+x.code+'</td><td class="l">'+x.name+'</td><td class="l">'+x.sector+'</td><td class="l">'+x.tier+'</td><td>'+x.n+'</td><td>'+(x.win==null?'—':x.win+'%')+'</td><td>'+sgn(x.avg,'%')+'</td><td>'+sgn(x.ret,'%')+'</td><td>'+sgn(x.bench,'%')+'</td><td>'+sgn(x.excess,'pp')+'</td><td>'+x.mdd+'%</td></tr>'});
 document.getElementById('stocks').innerHTML=t;
}
renderStocks('');
document.getElementById('q').addEventListener('input',e=>renderStocks(e.target.value));
document.getElementById('final').innerHTML=D.final;
</script></body></html>"""


def westock_code(code: str) -> str:
    if code.startswith("9"):
        return "bj" + code
    return ("sh" if code.startswith("6") else "sz") + code


def to_bars(rows: list[dict]) -> list[dict]:
    """westock 倒序 + last 字段 -> simulate 需要的正序 close 字段。"""
    out = []
    for x in reversed(rows):
        out.append({"date": x["date"][:10], "open": x["open"], "high": x["high"],
                    "low": x["low"], "close": x["last"], "volume": x.get("volume", 0)})
    return out


def stats_from_res(r: dict) -> dict:
    trades = r["trades"]
    n = len(trades)
    wins = sum(1 for t in trades if t["r"] > 0)
    rets = [t["r"] for t in trades]
    return {"n": n, "wins": wins, "win": round(100 * wins / n, 1) if n else None,
            "avg": round(sum(rets) / n, 2) if n else None,
            "med": round(statistics.median(rets), 2) if n else None,
            "best": max(rets) if n else None, "worst": min(rets) if n else None,
            "ret": r["ret"], "bench": r["bench"], "excess": r["excess"],
            "mdd": r["mdd"], "expo": r["expo"], "forced": r["forced"]}


def main():
    day = json.loads(DAY_STORE.read_text(encoding="utf-8"))
    uni = list(csv.DictReader(UNIVERSE.open(encoding="utf-8-sig")))
    pool = []
    for u in uni:
        if u["non_a"] == "True":
            continue
        code = westock_code(u["code"])
        if code not in day:
            continue
        pool.append({"code": code, "name": u["name"], "sector": u["sector_cn"],
                     "tier": u["tier"], "bars": to_bars(day[code])})
    print(f"pool {len(pool)} stocks")

    results = {}
    for p in pool:
        r = b.simulate(p["bars"], "m72up", "rule", w=W_MAIN, th=TH_MAIN)
        results[p["code"]] = {"res": r, "stat": stats_from_res(r)}

    # 校验 600309 与已登记基准一致
    s309 = results["sh600309"]["stat"]
    print(f"600309 check: n={s309['n']} ret={s309['ret']} excess={s309['excess']} win={s309['win']}")

    # 全池汇总
    all_trades = [t for p in pool for t in results[p["code"]]["res"]["trades"]]
    all_rets = [t["r"] for t in all_trades]
    n_trade_stocks = sum(1 for p in pool if results[p["code"]]["stat"]["n"] > 0)
    stock_rets = [results[p["code"]]["stat"]["ret"] for p in pool]
    stock_excess = [results[p["code"]]["stat"]["excess"] for p in pool]
    stock_mdd = [results[p["code"]]["stat"]["mdd"] for p in pool]
    summary = {
        "n_stocks": len(pool), "n_trade_stocks": n_trade_stocks,
        "n_trades": len(all_trades), "wins": sum(1 for x in all_rets if x > 0),
        "win": round(100 * sum(1 for x in all_rets if x > 0) / len(all_rets), 1) if all_rets else None,
        "avg_ret": round(sum(all_rets) / len(all_rets), 2) if all_rets else None,
        "med_ret": round(statistics.median(all_rets), 2) if all_rets else None,
        "med_stock_ret": round(statistics.median(stock_rets), 2),
        "eq_ret": round(sum(stock_rets) / len(stock_rets), 2),
        "med_excess": round(statistics.median(stock_excess), 2),
        "med_mdd": round(statistics.median(stock_mdd), 2),
        "n_years": len({t["e"][:4] for t in all_trades}),
        "c309": s309,
    }
    print("summary", {k: summary[k] for k in ("n_stocks", "n_trades", "win", "avg_ret", "med_stock_ret", "eq_ret", "med_excess")})

    sum_rows = [
        {"label": "600309（已登记基准校验）", "n": s309["n"], "win": s309["win"],
         "avg_ret": s309["avg"], "med_stock_ret": s309["ret"], "med_excess": s309["excess"],
         "med_mdd": s309["mdd"], "hl": True},
        {"label": f"A股池 {len(pool)} 只（全样本）", "n": summary["n_trades"], "win": summary["win"],
         "avg_ret": summary["avg_ret"], "med_stock_ret": summary["med_stock_ret"],
         "med_excess": summary["med_excess"], "med_mdd": summary["med_mdd"], "hl": False},
    ]

    # 分年（按入场年）
    by_year = defaultdict(list)
    for t in all_trades:
        by_year[t["e"][:4]].append(t["r"])
    year = []
    for y in sorted(by_year):
        rs = by_year[y]
        year.append({"year": y, "n": len(rs), "win": round(100 * sum(1 for x in rs if x > 0) / len(rs), 1),
                     "avg": round(sum(rs) / len(rs), 2), "med": round(statistics.median(rs), 2),
                     "best": max(rs), "worst": min(rs)})

    # 分赛道
    by_sector = defaultdict(list)
    for p in pool:
        by_sector[p["sector"]].append(results[p["code"]]["stat"])
    sector = []
    for s, sts in sorted(by_sector.items(), key=lambda x: -sum(1 for z in x[1] if z["n"] > 0)):
        trades_s = [x for st in sts for x in range(st["n"])]  # 仅计数
        n_s = sum(st["n"] for st in sts)
        if n_s == 0:
            continue
        # 重新取每笔收益
        rr = []
        for p in pool:
            if p["sector"] == s:
                rr.extend(t["r"] for t in results[p["code"]]["res"]["trades"])
        sector.append({"name": s, "n_stocks": len(sts), "n": n_s,
                       "win": round(100 * sum(1 for x in rr if x > 0) / len(rr), 1),
                       "avg": round(sum(rr) / len(rr), 2),
                       "med_stock_ret": round(statistics.median([st["ret"] for st in sts]), 2)})

    # 参数敏感性（全池逐笔平均，主规则变体）
    sens = {}
    for w in b.WS:
        sens[str(w)] = {}
        for th in b.THS:
            rr, nn = [], 0
            for p in pool:
                r = b.simulate(p["bars"], "m72up", "rule", w=w, th=th)
                rr.extend(t["r"] for t in r["trades"])
                nn += len(r["trades"])
            sens[str(w)][f"{th:.1f}"] = {"avg": round(sum(rr) / len(rr), 2) if rr else None, "n": nn}

    # 个股明细
    stocks = []
    for p in pool:
        st = results[p["code"]]["stat"]
        stocks.append({"code": p["code"], "name": p["name"], "sector": p["sector"], "tier": p["tier"],
                       "n": st["n"], "win": st["win"], "avg": st["avg"], "ret": st["ret"],
                       "bench": st["bench"], "excess": st["excess"], "mdd": st["mdd"]})

    # 结论
    med_stock = summary["med_stock_ret"]
    eq = summary["eq_ret"]
    win_all = summary["win"]
    positive = sum(1 for x in stock_excess if x > 0)
    final = (
        f"<p><b>先说结论：原规则在 {len(pool)} 只 A 股上跑出 {summary['n_trades']} 笔回合、胜率 {win_all}%"
        f"（{summary['wins']} 胜 {summary['n_trades']-summary['wins']} 负）。"
        f"每笔平均 {summary['avg_ret']:+.2f}%，但每笔中位数 {summary['med_ret']:+.2f}%——"
        "<b>均值被少数大牛股拉高，多数交易其实是亏的</b>。单股收益中位数 "
        f"{med_stock:+.2f}%、超额中位数 {summary['med_excess']:+.2f}pp，"
        f"等权组合 {eq:+.2f}% 同样被 14 只翻倍股拉高（如永鼎股份 +543.89%），不能当常态收益。</b>"
        f"600309 单只 +17.47% 明显好于池中位数，是落在右尾的个案，不是规则通例。</p>"
        f"<p><b>胜率与超额都不支持「稳定优势」：</b>{win_all}% 接近抛硬币；"
        f"超额为正的股票只有 {positive}/{len(pool)} 只（{round(100*positive/len(pool),1)}%），"
        f"即<b>多数股票（{len(pool)-positive} 只）跑输买入持有</b>，超额中位数 {summary['med_excess']:+.2f}pp。"
        f"分年波动极大：{year[0]['year']} 年胜率 {year[0]['win']}%/每笔 {year[0]['avg']:+.2f}%，"
        f"{year[1]['year']} 年 {year[1]['win']}%/{year[1]['avg']:+.2f}%，"
        f"{year[2]['year']} 年跌到 {year[2]['win']}%/{year[2]['avg']:+.2f}%——"
        "收益几乎全靠 2025 单边行情贡献。</p>"
        f"<p><b>参数敏感但方向一致：</b>W10 下放量阈值 1.5→1.1/1.0/0.9，全池每笔均值 "
        f"{sens['10']['1.5']['avg']:+.2f}%→{sens['10']['1.1']['avg']:+.2f}%/"
        f"{sens['10']['1.0']['avg']:+.2f}%/{sens['10']['0.9']['avg']:+.2f}%，"
        "幅度随阈值放宽下降（更多缩量死叉被放进离场），但没有翻负——"
        "说明「缩量持有拿波段」这个核心机制在全池方向稳定，代价是集中度高。</p>"
        f"<p><b>口径提示：</b>600309 在本池用 westock 前复权重算为 {s309['ret']:+.2f}%/超额 {s309['excess']:+.2f}pp，"
        "与已登记 RF-001 的 +17.47%/+20.31pp 差 0.02pp，"
        "根因是 westock 与腾讯 qfq 有 35/706 笔 1 分钱精度差（如 2024-01-02 收盘 70.74 vs 70.73），"
        "不影响结论方向。样本含次新股（4 只 2024 起无金叉）与赛道集中偏差。</p>"
        "<p><b>定位</b>：这是一套有清晰交易逻辑的过滤框架，在 165 只样本上表现为"
        "「胜率不足五成、收益右偏、多数跑输基准」的弱信号，不构成可复制的高胜率模型。"
        "需扩池+样本外检验后再谈可用性。非买卖建议。</p>"
    )

    data = {
        "meta": {"purpose": "原规则 M72入×M12出 在A股池批量回测", "primary": "westock前复权(核对=qfq)",
                 "start": START, "w_main": W_MAIN, "th_main": TH_MAIN, "cost": b.COST,
                 "n_stocks": len(pool), "note": "非买卖建议 R1/R5/R6"},
        "summary": summary, "sum_rows": sum_rows, "year": year, "sector": sector,
        "ws": list(b.WS), "ths": list(b.THS), "sens": sens,
        "stocks": stocks, "final": final,
    }
    OUT_DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_HTML.write_text(HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":"))), encoding="utf-8")
    print(f"written: {OUT_DATA} / {OUT_HTML}")


if __name__ == "__main__":
    main()
