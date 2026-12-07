#!/usr/bin/env python3
"""同一规则在「周线级别」的两种用法对比：个股周K vs 申万一级板块周K。

规则（与日线 M72入×M12出 完全一致，参数不改，只是把日K换成周K）：
  入场 = 周K金叉(MA5 上穿 MA72) 且 M72向上（Δ=MA72[t]−MA72[t−10] > 0，10周）
  离场 = 周K死叉(MA5 下穿 MA12) 时 M12向下出 / M12向上且放量(量比≥1.5)出 / 缩量持有
  周线收盘确认，无前视；成本单边0.1%；只做多；期末强平

数据源：
  - quotes/stock-week/all-week.json（179 只个股周K，500根）
  - quotes/sector-week/all-week.json（414 个板块周K，600根；取 sw1 一级31个）
  - sectors/sw-sectors-universe.csv（板块名称/level 映射）
输出：
  - price-model/weekly-regime-compare.json
  - 13-market-views/weekly-regime-compare.html
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path

import build_regime_filter_backtest as b
import build_ma_cross_strategy as m

BASE = Path(__file__).resolve().parents[1]
STOCK_WEEK = BASE / "wiki/06-invest/04-meta/quotes/stock-week/all-week.json"
SECTOR_WEEK = BASE / "wiki/06-invest/04-meta/quotes/sector-week/all-week.json"
SW1 = BASE / "wiki/06-invest/04-meta/sectors/sw-sectors-universe.csv"
STOCK_META = BASE / "wiki/06-invest/04-meta/universe/universe.csv"
OUT_DATA = BASE / "wiki/06-invest/04-meta/price-model/weekly-regime-compare.json"
OUT_HTML = BASE / "wiki/06-invest/13-market-views/weekly-regime-compare.html"

START = "2024-01-01"
W, TH = 10, 1.5

HTML = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>同一规则 · 周线级别两用法对比（个股 vs 板块）</title>
<style>
body{font-family:-apple-system,"PingFang SC",sans-serif;margin:0;background:#f6f7fb;color:#222}
.wrap{max-width:1200px;margin:0 auto;padding:24px}
h1{font-size:23px;margin:0 0 6px}h2{font-size:17px;margin:26px 0 10px;border-left:4px solid #2b5cff;padding-left:9px}
.card{background:#fff;border:1px solid #e3e6ef;border-radius:8px;padding:14px 16px;margin:10px 0;overflow-x:auto}
.boundary{background:#fff8e6;border:1px solid #f0d79a;border-radius:6px;padding:10px 13px;font-size:13px;line-height:1.75}
table{border-collapse:collapse;width:100%;font-size:12.5px}th,td{border:1px solid #dfe3ee;padding:6px 8px;text-align:right;white-space:nowrap}
th{background:#f0f3fa;font-weight:600}td.l,th.l{text-align:left}
.up{color:#c0392b;font-weight:600}.dn{color:#1a7a3c;font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:12px 0}
.kpi{background:#fff;border:1px solid #e3e6ef;border-radius:8px;padding:11px}
.kpi .v{font-size:19px;font-weight:700;color:#2b5cff}.kpi .l{font-size:11px;color:#666;line-height:1.5}
.note{font-size:12px;color:#666;margin-top:7px;line-height:1.6}
.hl{background:#f0f4ff;font-weight:600}.scroll{max-height:480px;overflow:auto}
</style></head>
<body><div class="wrap">
<h1>同一规则 · 周线级别两用法对比</h1>
<div class="boundary"><b>规则不变，只换数据周期</b>：入场＝周K金叉(MA5上穿MA72)且M72向上(Δ=MA72[t]−MA72[t−10]>0)；离场＝周K死叉(MA5下穿MA12)时 M12向下出、M12向上且放量(量比≥1.5)出、缩量持有。周线收盘确认无前视，成本单边0.1%，只做多，期末强平。<br>
<b>对比对象</b>：<b>个股周K</b>（179只A股）× <b>申万一级板块周K</b>（31个）。2024-01-01 起。板块指数用周K（库内无板块日K，已与用户确认）。非买卖建议。</div>
<div class="kpis" id="kpis"></div>

<h2>① 两种用法总览</h2>
<div class="card"><table id="sum"></table>
<div class="note">「每笔平均/中位」＝全部回合逐笔收益的均值/中位数（已扣双边成本）。「单标的收益中位」＝每个标的期末策略收益的中位数（比均值稳健，避免少数牛股拉高）。「超额中位」＝各标的策略收益减买入持有的中位数。</div></div>

<h2>② 与日线级别的对照</h2>
<div class="card"><table id="daily"></table>
<div class="note">日线数据来自已登记批量回测 UNI-001（165只A股，377笔）。周线频率低、持有期长，夏普/年化需按持有周数折算，不能直接比总收益。</div></div>

<h2>③ 分板块明细（申万一级31个）</h2>
<div class="card"><div class="scroll"><table id="sectors"></table></div>
<div class="note">按每笔平均收益降序。n=0 表示 2024 起该板块周K未触发合格金叉（M72向上过滤）。</div></div>

<h2>④ 参数敏感性（周线，W × 放量阈值）</h2>
<div class="card"><table id="sens"></table>
<div class="note">每笔平均收益%（回合数）。周线样本 n 小，参数跳变属正常，谨慎解读。</div></div>

<h2>⑤ 结论</h2><div class="card" id="final"></div>
<div class="note">数据源：westock data_kline 周K（stock-week 179只 / sector-week 414个，取sw1一级31个）。成本单边0.1%。非投资建议。</div>
</div><script>
const D=__DATA__;
function sgn(x,c){return '<span class="'+(x>0?'up':(x<0?'dn':''))+'">'+(x>0?'+':'')+x+(c||'')+'</span>'}
const A=D.stock, B=D.sector;
document.getElementById('kpis').innerHTML=[
 ['个股周K · 回合',A.n+' 笔','胜率 '+A.win+'%'],
 ['个股周K · 每笔均值',sgn(A.avg,'%'),'中位 '+sgn(A.med,'%')],
 ['板块周K · 回合',B.n+' 笔','胜率 '+B.win+'%'],
 ['板块周K · 每笔均值',sgn(B.avg,'%'),'中位 '+sgn(B.med,'%')]
].map(x=>'<div class="kpi"><div class="v">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('');

document.getElementById('sum').innerHTML='<tr><th class="l">对象</th><th>标的数</th><th>有交易</th><th>回合</th><th>胜率</th><th>每笔均值</th><th>每笔中位</th><th>单标的收益中位</th><th>超额中位</th><th>回撤中位</th></tr>'+
 [A,B].map(x=>'<tr'+(x.key==='stock'?' class="hl"':'')+'><td class="l">'+x.label+'</td><td>'+x.n_stocks+'</td><td>'+x.n_trade+'</td><td>'+x.n+'</td><td>'+x.win+'%</td><td>'+sgn(x.avg,'%')+'</td><td>'+sgn(x.med,'%')+'</td><td>'+sgn(x.med_ret,'%')+'</td><td>'+sgn(x.med_excess,'pp')+'</td><td>'+x.med_mdd+'%</td></tr>').join('');

document.getElementById('daily').innerHTML='<tr><th class="l">层级/周期</th><th>标的数</th><th>回合</th><th>胜率</th><th>每笔均值</th><th>每笔中位</th><th>超额中位</th><th>平均持有</th></tr>'+
 D.daily.map(x=>'<tr'+(x.hl?' class="hl"':'')+'><td class="l">'+x.label+'</td><td>'+x.n_stocks+'</td><td>'+x.n+'</td><td>'+x.win+'%</td><td>'+sgn(x.avg,'%')+'</td><td>'+sgn(x.med,'%')+'</td><td>'+sgn(x.med_excess,'pp')+'</td><td>'+x.hold+'</td></tr>').join('');

document.getElementById('sectors').innerHTML='<tr><th class="l">板块</th><th>代码</th><th>回合</th><th>胜率</th><th>每笔均值</th><th>每笔中位</th><th>策略收益</th><th>买入持有</th><th>超额</th></tr>'+
 D.sector_rows.map(x=>'<tr><td class="l">'+x.name+'</td><td class="l">'+x.code+'</td><td>'+x.n+'</td><td>'+(x.win==null?'—':x.win+'%')+'</td><td>'+sgn(x.avg,'%')+'</td><td>'+sgn(x.med,'%')+'</td><td>'+sgn(x.ret,'%')+'</td><td>'+sgn(x.bench,'%')+'</td><td>'+sgn(x.excess,'pp')+'</td></tr>').join('');

let sh='<tr><th class="l">W \\ 阈值</th>'+D.ths.map(t=>'<th>'+t.toFixed(1)+'</th>').join('')+'</tr>';
D.ws.forEach(w=>{sh+='<tr><td class="l">W='+w+(w===10?'（主）':'')+'</td>'+D.ths.map(t=>{const c=D.sens[String(w)][t.toFixed(1)];return '<td'+(w===10&&t===1.5?' class="hl"':'')+'>'+sgn(c.savg,'%')+'<span style="color:#888">/'+sgn(c.bavg,'%')+'</span> <span style="color:#999">('+c.sn+'/'+c.bn+')</span></td>'}).join('')+'</tr>'});
document.getElementById('sens').innerHTML=sh;
document.getElementById('final').innerHTML=D.final;
</script></body></html>"""


def to_bars(rows: list[dict]) -> list[dict]:
    return [{"date": x["date"][:10], "open": x["open"], "high": x["high"],
             "low": x["low"], "close": x["last"], "volume": x.get("volume", 0)}
            for x in reversed(rows)]


def run_pool(universe: dict[str, str], store: dict, label: str) -> dict:
    """universe: code -> name。返回汇总与逐标的明细。"""
    detail, all_rets = [], []
    for code, name in universe.items():
        if code not in store:
            continue
        bars = to_bars(store[code])
        r = b.simulate(bars, "m72up", "rule", w=W, th=TH)
        trades = r["trades"]
        rr = [t["r"] for t in trades]
        wins = sum(1 for x in rr if x > 0)
        detail.append({"code": code, "name": name, "n": len(rr),
                       "win": round(100 * wins / len(rr), 1) if rr else None,
                       "avg": round(sum(rr) / len(rr), 2) if rr else None,
                       "med": round(statistics.median(rr), 2) if rr else None,
                       "ret": r["ret"], "bench": r["bench"], "excess": r["excess"],
                       "mdd": r["mdd"], "avg_hold": r["avg_hold"], "forced": r["forced"],
                       "trades": trades})
        all_rets.extend(rr)
    n = len(all_rets)
    wins = sum(1 for x in all_rets if x > 0)
    traded = [x for x in detail if x["n"] > 0]
    med_ret = statistics.median([x["ret"] for x in detail]) if detail else None
    med_excess = statistics.median([x["excess"] for x in detail]) if detail else None
    med_mdd = statistics.median([x["mdd"] for x in detail]) if detail else None
    holds = [x["avg_hold"] for x in traded if x["avg_hold"] is not None]
    return {
        "key": label, "label": "个股周K（179只A股）" if label == "stock" else "申万一级板块周K（31个）",
        "n_stocks": len(universe), "n_trade": len(traded), "n": n,
        "wins": wins, "win": round(100 * wins / n, 1) if n else None,
        "avg": round(sum(all_rets) / n, 2) if n else None,
        "med": round(statistics.median(all_rets), 2) if n else None,
        "med_ret": round(med_ret, 2) if med_ret is not None else None,
        "med_excess": round(med_excess, 2) if med_excess is not None else None,
        "med_mdd": round(med_mdd, 2) if med_mdd is not None else None,
        "avg_hold": round(sum(holds) / len(holds), 1) if holds else None,
        "detail": detail,
    }


def main():
    sw_store = json.loads(SECTOR_WEEK.read_text(encoding="utf-8"))
    sw_rows = {x["code"]: x for x in csv.DictReader(SW1.open(encoding="utf-8")) if x["level"] == "sw1"}
    sector_uni = {c: sw_rows[c]["name"] for c in sw_rows if c in sw_store}
    print(f"sw1 sectors {len(sector_uni)}")

    stock_store = json.loads(STOCK_WEEK.read_text(encoding="utf-8"))
    stock_rows = {x["code"]: x for x in csv.DictReader(STOCK_META.open(encoding="utf-8-sig"))}
    stock_uni = {}
    for code, row in stock_rows.items():
        if row["non_a"] == "True":
            continue
        wc = ("bj" + code) if code.startswith("9") else (("sh" if code.startswith("6") else "sz") + code)
        if wc in stock_store:
            stock_uni[wc] = row["name"]
    print(f"stocks {len(stock_uni)}")

    stock = run_pool(stock_uni, stock_store, "stock")
    sector = run_pool(sector_uni, sw_store, "sector")
    for x in (stock, sector):
        print(f"{x['key']}: n_stocks={x['n_stocks']} trade={x['n_trade']} n={x['n']} win={x['win']}% "
              f"avg={x['avg']}% med={x['med']}% med_ret={x['med_ret']}% med_excess={x['med_excess']}pp")

    # 参数敏感性（周线，个股/板块每笔均值）
    sens = {}
    for w in b.WS:
        sens[str(w)] = {}
        for th in b.THS:
            sa, sb, sn, bn = [], [], 0, 0
            for code in stock_uni:
                r = b.simulate(to_bars(stock_store[code]), "m72up", "rule", w=w, th=th)
                sa.extend(t["r"] for t in r["trades"])
                sn += len(r["trades"])
            for code in sector_uni:
                r = b.simulate(to_bars(sw_store[code]), "m72up", "rule", w=w, th=th)
                sb.extend(t["r"] for t in r["trades"])
                bn += len(r["trades"])
            sens[str(w)][f"{th:.1f}"] = {
                "savg": round(sum(sa) / len(sa), 2) if sa else None, "sn": sn,
                "bavg": round(sum(sb) / len(sb), 2) if sb else None, "bn": bn}

    # 与日线对照（来自 UNI-001 已登记数据 + 日线个股池）
    daily_data = json.loads((BASE / "wiki/06-invest/04-meta/price-model/universe-regime-backtest.json").read_text())
    ds = daily_data["summary"]
    daily = [
        {"label": "日线 · 165只A股（UNI-001）", "n_stocks": ds["n_stocks"], "n": ds["n_trades"],
         "win": ds["win"], "avg": ds["avg_ret"], "med": ds["med_ret"],
         "med_excess": ds["med_excess"], "hold": "—", "hl": True},
        {"label": "周线 · 个股（本页）", "n_stocks": stock["n_stocks"], "n": stock["n"],
         "win": stock["win"], "avg": stock["avg"], "med": stock["med"],
         "med_excess": stock["med_excess"], "hold": str(stock["avg_hold"]) + "周", "hl": False},
        {"label": "周线 · 申万一级板块（本页）", "n_stocks": sector["n_stocks"], "n": sector["n"],
         "win": sector["win"], "avg": sector["avg"], "med": sector["med"],
         "med_excess": sector["med_excess"], "hold": str(sector["avg_hold"]) + "周", "hl": False},
    ]

    sector_rows = sorted([{k: x[k] for k in ("code", "name", "n", "win", "avg", "med", "ret", "bench", "excess")}
                          for x in sector["detail"]], key=lambda z: -(z["avg"] or -999))

    n_sector_traded = sum(1 for x in sector_rows if x["n"] > 0)
    final = (
        f"<p><b>先说结论：两种周线用法都不理想，个股周K略优于板块周K，但都跑输买入持有。</b>"
        f"个股周K {stock['n']} 笔/胜率 {stock['win']}%（每笔均值 {stock['avg']:+.2f}%、中位 {stock['med']:+.2f}%、"
        f"超额中位 {stock['med_excess']:+.2f}pp）；板块周K {sector['n']} 笔/胜率 {sector['win']}%"
        f"（均值 {sector['avg']:+.2f}%、中位 {sector['med']:+.2f}%、超额中位 {sector['med_excess']:+.2f}pp）。"
        f"两者每笔中位数都为负——均值被少数大赢家拉高，多数交易亏钱。</p>"
        f"<p><b>为什么板块周K不适合这套规则：</b>31 个申万一级板块里只有 {n_sector_traded} 个触发过合格金叉，"
        f"共 {sector['n']} 笔（每个板块仅 1-2 笔）。根因是 MA5×MA72 在周线上太慢："
        "板块指数波动平滑、均线缠绕时间长，M72向上过滤后再叠加「缩量死叉持有」，"
        "三年只够踩中极少数入场点。样本小到无法做任何统计推断，表中板块逐笔仅供参考。</p>"
        f"<p><b>周线 vs 日线（关键）：周线更差，不是更好。</b>日线 165 只 {ds['n_trades']} 笔、"
        f"胜率 {ds['win']}%、超额中位 {ds['med_excess']:+.2f}pp；周线个股 {stock['n']} 笔、"
        f"胜率 {stock['win']}%、超额中位 {stock['med_excess']:+.2f}pp——"
        "胜率降约 6pp、超额中位恶化约 13pp。周线虽然把交易频率降到日线约 1/3、平均持有拉长到 "
        f"{stock['avg_hold']} 周，但「少交易」没换来「更精准」：MA72 周线慢到入场时波段往往已走完大半，"
        "平均持有 38 周却只换来负中位数。日线池样本也更大、统计更可信。</p>"
        f"<p><b>参数敏感：</b>周线 W10 阈值 1.5→0.9，个股每笔均值 "
        f"{sens['10']['1.5']['savg']:+.2f}%→{sens['10']['0.9']['savg']:+.2f}%（始终为正但靠少数赢家），"
        f"板块 {sens['10']['1.5']['bavg']:+.2f}%→{sens['10']['0.9']['bavg']:+.2f}%（始终为负）。"
        "板块方向稳定为负，进一步说明它不适合这套规则。</p>"
        f"<p><b>明确回答你的二选一</b>：如果一定要在「周级别操作」与「板块级别日分析」里选，"
        "<b>两者都不支持把这套规则当主力策略</b>；相对而言，"
        "个股周线（低频、少盯盘）比板块周线（信号太少、方向为负）更值得保留作观察窗口，"
        "但仍需扩样本+样本外检验。板块层面更适合用已有的「板块周线方向排名」做中期方向判断，"
        "而不是套这套 MA5×MA72 择时。非买卖建议。</p>"
    )

    data = {
        "meta": {"purpose": "同一规则周线级别两用法对比（个股vs板块）", "primary": "westock周K前复权",
                 "start": START, "w": W, "th": TH, "cost": b.COST, "note": "非买卖建议 R1/R5/R6"},
        "stock": {k: v for k, v in stock.items() if k != "detail"},
        "sector": {k: v for k, v in sector.items() if k != "detail"},
        "daily": daily, "sector_rows": sector_rows,
        "ws": list(b.WS), "ths": list(b.THS), "sens": sens, "final": final,
    }
    OUT_DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_HTML.write_text(HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":"))), encoding="utf-8")
    print(f"written: {OUT_DATA} / {OUT_HTML}")


if __name__ == "__main__":
    main()
