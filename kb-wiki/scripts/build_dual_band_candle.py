#!/usr/bin/env python3
"""把 1周/13周 与 4周/13周 两组区间合成一根"K线"，看当周收盘落在哪里。

用户口径（澄清后）：
  - 1周/13周 产生两个数：区间上下界 = base×(1±σ√1)  → 合成K线【实体】(窄)
  - 4周/13周 产生两个数：区间上下界 = base×(1±σ√4)  → 合成K线【上下影线端点】(宽)
  - 四个数合为一根 OHLC 形态K线：上影顶=B_hi, 实体顶=A_hi, 实体底=A_lo, 下影底=B_lo
  - 看【当周实际收盘】落点5分类：
      ① 实体内(A_lo~A_hi) = 两区间都框住 → 区间中
      ② 上影线内(A_hi~B_hi) = 超1周区间、未超4周 → 区间上(未超)
      ③ 上影之上(>B_hi) = 超4周区间 → 区间上(超出)
      ④ 下影线内(B_lo~A_lo) = 超1周、未超4周 → 区间下(未超)
      ⑤ 下影之下(<B_lo) = 超4周 → 区间下(超出)

基准 base = 上一周收盘；实际 = 当周收盘；样本 2025+2026 样本外。
σ 取截至2024-12-31周收益std（与模型一致）。真实周K来自新浪 scale=1200。
非买卖建议(R1/R5/R6)。
"""
from __future__ import annotations

import json
import math
import statistics
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
STATES = BASE / "wiki/06-invest/04-meta/price-model/weekly-states-2024base.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/dual-band-candle.json"


def fetch_weekly():
    u = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
         "CN_MarketData.getKLineData?symbol=sh600309&scale=1200&ma=no&datalen=200")
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0",
                                             "Referer": "https://finance.sina.com.cn/"})
    raw = json.loads(urllib.request.urlopen(req, timeout=20).read().decode())
    return [{"date": b["day"], "close": float(b["close"])} for b in raw]


def classify(close, a_lo, a_hi, b_lo, b_hi):
    if a_lo <= close <= a_hi:
        return "实体内(两区间都框住)"
    if a_hi < close <= b_hi:
        return "上影线(超1周未超4周)"
    if close > b_hi:
        return "上影之上(超4周)"
    if b_lo <= close < a_lo:
        return "下影线(超1周未超4周)"
    return "下影之下(超4周)"


def main():
    d = json.loads(STATES.read_text(encoding="utf-8"))
    rows = d["rows"]
    rets = [rows[i]["price"] / rows[i - 1]["price"] - 1
            for i in range(1, len(rows)) if rows[i]["date"] <= "2024-12-31"]
    sigma = statistics.stdev(rets)
    s1 = sigma * math.sqrt(1)
    s4 = sigma * math.sqrt(4)
    bars = fetch_weekly()

    rowsout = []
    counts = {}
    for i in range(1, len(bars)):
        dt = bars[i]["date"]
        if dt < "2025-01-01":
            continue
        base = bars[i - 1]["close"]
        actual = bars[i]["close"]
        a_lo, a_hi = base * (1 - s1), base * (1 + s1)
        b_lo, b_hi = base * (1 - s4), base * (1 + s4)
        cls = classify(actual, a_lo, a_hi, b_lo, b_hi)
        counts[cls] = counts.get(cls, 0) + 1
        rowsout.append({
            "date": dt, "base": round(base, 2), "actual": round(actual, 2),
            "chg_pct": round((actual / base - 1) * 100, 2),
            "A_lo": round(a_lo, 2), "A_hi": round(a_hi, 2),   # 1周区间=实体
            "B_lo": round(b_lo, 2), "B_hi": round(b_hi, 2),   # 4周区间=影线端点
            "cls": cls,
        })
    n = len(rowsout)
    # 聚合
    core = counts.get("实体内(两区间都框住)", 0)
    up_shadow = counts.get("上影线(超1周未超4周)", 0)
    up_out = counts.get("上影之上(超4周)", 0)
    dn_shadow = counts.get("下影线(超1周未超4周)", 0)
    dn_out = counts.get("下影之下(超4周)", 0)
    summary = {
        "实体内_两区间都框住": f"{core}/{n}={core/n*100:.1f}%" if n else "NA",
        "上影线_超1周未超4周": f"{up_shadow}/{n}={up_shadow/n*100:.1f}%" if n else "NA",
        "上影之上_超4周": f"{up_out}/{n}={up_out/n*100:.1f}%" if n else "NA",
        "下影线_超1周未超4周": f"{dn_shadow}/{n}={dn_shadow/n*100:.1f}%" if n else "NA",
        "下影之下_超4周": f"{dn_out}/{n}={dn_out/n*100:.1f}%" if n else "NA",
        "区间中_pct": round(core / n * 100, 1) if n else None,
        "区间上_合计_pct": round((up_shadow + up_out) / n * 100, 1) if n else None,
        "区间上_超出4周_pct": round(up_out / n * 100, 1) if n else None,
        "区间下_合计_pct": round((dn_shadow + dn_out) / n * 100, 1) if n else None,
        "区间下_超出4周_pct": round(dn_out / n * 100, 1) if n else None,
        "1周区间框住_pct": round((core + up_shadow + dn_shadow) / n * 100, 1) if n else None,
        "4周区间框住_pct": round((core + up_shadow + dn_shadow) / n * 100, 1) if n else None,
    }
    result = {
        "meta": {
            "generated": "2026-12-03", "base_year": 2024,
            "subject": "1周/13周与4周/13周区间合成一根K线——当周收盘落点分布",
            "sigma_weekly_pct": round(sigma * 100, 2),
            "s1_pct": round(s1 * 100, 2), "s4_pct": round(s4 * 100, 2),
            "method": "1周区间base×(1±σ√1)=实体；4周区间base×(1±σ√4)=影线端点；base=上周收盘；实际=当周收盘",
            "boundary": "合成K线只是两组区间宽度的几何叠放，非真实OHLC；当周收盘单点判定，不看窗口内极点；非买卖建议(R1/R5/R6)。",
        },
        "summary": summary, "rows": rowsout,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"落盘 {OUT}  样本周数={n}")
    print(f"σ周={summary['sigma_weekly_pct'] if 'sigma_weekly_pct' in summary else round(sigma*100,2)}pp  s1=±{result['meta']['s1_pct']}pp  s4=±{result['meta']['s4_pct']}pp")
    for k in ["实体内_两区间都框住","上影线_超1周未超4周","上影之上_超4周","下影线_超1周未超4周","下影之下_超4周"]:
        print(f"  {k}: {summary[k]}")
    print(f"  区间中 {summary['区间中_pct']}% | 区间上合计 {summary['区间上_合计_pct']}% (超4周 {summary['区间上_超出4周_pct']}%) | 区间下合计 {summary['区间下_合计_pct']}% (超4周 {summary['区间下_超出4周_pct']}%)")


if __name__ == "__main__":
    main()
