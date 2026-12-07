#!/usr/bin/env python3
"""万华化学传导链建模：原料价 → 制品价差 → 单吨毛利×销量(吨) → 归母净利 → 股价（逐级时滞）。

样本：季度频率（公告量价来自经营数据公告，财务来自 single-quarter.csv，股价来自周线转季末）。
方法：
- 量：累计口径差分出单季（Q1=累计，Q2=H1-Q1，Q3=前三季-H1，Q4=全年-前三季）。
- 价差：聚合MDI价 - 纯苯价（公告同季口径，避免跨口径混比）；注意是"价差代理"非真实单吨成本。
- 毛利代理：价差 × 单季聚氨酯销量（万吨）→ 亿元（价差元/吨 × 万吨 = 万元 → /1e4 亿元）。
- 逐级相关：对相邻两级做 corr(A_t, B_{t+k})，k=-2..+2 季，找最优滞后（k>0=B领先A）。
- 股价级：用季末股价 vs 归母（当季/下季），验证"业绩预期领先股价"还是"同步确认"。

红线：
- 样本量小（12-16季），相关系数只作方向性观察，不作因果推断、不作买卖信号。
- 价差=聚合MDI-纯苯是简化代理，未含动力煤/乙烷/石脑油等成本，不等于真实单吨毛利。
- 公告量含内部使用量、收入含贸易，口径限制写在报告里。
"""
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/triad"


def qkey(year, q):
    return f"{year}Q{q}"


def load_q_finance():
    out = {}
    with open(BASE / "wiki/06-invest/04-meta/quarters/600309-single-quarter.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try:
                out[r["quarter"]] = {
                    "revenue": float(r["revenue_yi"]), "np": float(r["np_yi"]),
                    "gross_profit": float(r["gross_profit_yi"]), "gm": float(r["gross_margin_pct"]),
                }
            except (ValueError, TypeError):
                pass
    return out


def load_q_price():
    """周线转季末收盘价（以周线最后一条落在该季的为准）。"""
    raw = json.loads((DATA / "raw_series.json").read_text(encoding="utf-8"))
    df = pd.DataFrame(raw["stock_weekly"])
    df["date"] = pd.to_datetime(df["date"])
    s = df.set_index("date")["close"].resample("W-FRI").last().dropna()
    out = {}
    for (y, q), grp in s.groupby([s.index.year, s.index.quarter]):
        out[qkey(y, q)] = float(grp.iloc[-1])
    return out


def diff_cumulative(panel):
    """累计量差分出单季；同年 Q1..Q4 累加序列。产销量取聚氨酯系列。"""
    byyear = {}
    for p in panel:
        vol = p.get("volume_wan_ton", {}).get("聚氨酯系列") or {}
        byyear.setdefault(p["year"], {})[p["quarter"]] = {
            "prod": vol.get("产量"), "sell": vol.get("销量"),
            "mdip": (p.get("product_price", {}).get("聚合MDI") or
                     p.get("product_price", {}).get("纯MDI")),
            "benz": p.get("material_price", {}).get("纯苯"),
            "coal": p.get("material_price", {}).get("动力煤"),
            "ann": p["ann_date"],
        }
    out = {}
    for y, qs in byyear.items():
        for q in (1, 2, 3, 4):
            d = qs.get(q)
            if not d:
                continue
            if q == 1:
                out[qkey(y, q)] = d.copy()
            else:
                prev = qs.get(q - 1)
                if not prev or d["prod"] is None or prev["prod"] is None:
                    out[qkey(y, q)] = {**d, "prod": None, "sell": None}
                    continue
                out[qkey(y, q)] = {**d,
                                   "prod": round(d["prod"] - prev["prod"], 1),
                                   "sell": round(d["sell"] - prev["sell"], 1) if (d["sell"] is not None and prev["sell"] is not None) else None}
    return out


def corr_lag(a_series, b_series, max_lag=2, min_n=6):
    """corr(A_t, B_{t+k})；k>0 表示 B 领先 A k 季。返回 {k: (r,n)}。"""
    out = {}
    for k in range(-max_lag, max_lag + 1):
        pairs = []
        for t in sorted(a_series):
            tb = t  # 简化：用 key 偏移四季
            y, q = int(t[:4]), int(t[-1])
            tq = q + k
            ty = y + (tq - 1) // 4
            tq = (tq - 1) % 4 + 1
            tb = qkey(ty, tq)
            if tb in b_series and a_series[t] is not None and b_series[tb] is not None:
                pairs.append((a_series[t], b_series[tb]))
        if len(pairs) >= min_n:
            x = [p[0] for p in pairs]
            y = [p[1] for p in pairs]
            out[k] = {"r": round(float(np.corrcoef(x, y)[0, 1]), 3), "n": len(pairs)}
    return out


def main():
    panel = json.loads((DATA / "operating_panel.json").read_text(encoding="utf-8"))["panel"]
    fin = load_q_finance()
    price = load_q_price()
    vol = diff_cumulative(panel)

    keys = sorted(set(vol) & set(fin), key=lambda k: (int(k[:4]), int(k[-1])))
    rows = []
    for k in keys:
        v = vol[k]
        f = fin[k]
        spread = (v["mdip"] - v["benz"]) if (v["mdip"] is not None and v["benz"] is not None) else None
        gross_proxy = round(spread * v["sell"] / 1e4, 2) if (spread is not None and v["sell"] is not None) else None
        rows.append({
            "quarter": k,
            "prod_wt": v["prod"], "sell_wt": v["sell"],
            "mdip_yuan_t": v["mdip"], "benz_yuan_t": v["benz"],
            "spread_yuan_t": spread, "gross_proxy_yi": gross_proxy,
            "gross_profit_yi": f["gross_profit"], "np_yi": f["np"], "gm_pct": f["gm"],
            "price_qend": price.get(k), "ann_date": v["ann"],
        })

    # 只保留有关键数据的行做相关
    def series(field):
        return {r["quarter"]: r[field] for r in rows if r[field] is not None}

    chain = {
        "asof": "2026-12-03",
        "unit": "量=万吨(单季差分); 价差=聚合MDI或纯MDI价-纯苯价(元/吨); 毛利代理=价差×销量(亿元); 股价=季末周收盘",
        "boundary": ("价差=聚合MDI-纯苯是简化代理，未含动力煤/乙烷/石脑油成本，不等于真实单吨毛利；"
                     "公告量含系列间内部使用、收入含贸易；样本12-16季，相关仅方向性观察不作因果或买卖信号"),
        "rows": rows,
        "links": {},
    }

    # 传导链各级：A→B 的领先滞后
    link_defs = [
        ("纯苯价→MDI制品价", "benz_yuan_t", "mdip_yuan_t"),
        ("制品价→价差", "mdip_yuan_t", "spread_yuan_t"),
        ("价差→毛利代理", "spread_yuan_t", "gross_proxy_yi"),
        ("毛利代理→归母净利", "gross_proxy_yi", "np_yi"),
        ("归母净利→季末股价", "np_yi", "price_qend"),
        ("毛利率→季末股价", "gm_pct", "price_qend"),
    ]
    for label, a, b in link_defs:
        sa, sb = series(a), series(b)
        if len(sa) >= 6 and len(sb) >= 6:
            lags = corr_lag(sa, sb, max_lag=2)
            best = max(lags, key=lambda k: abs(lags[k]["r"])) if lags else None
            chain["links"][label] = {
                "lags": lags,
                "best_k": best,
                "best_r": lags[best]["r"] if best is not None else None,
                "n_a": len(sa), "n_b": len(sb),
                "reading": (f"{b}领先{a} {best}季" if best and best > 0 else
                            f"{a}领先{b} {abs(best)}季" if best and best < 0 else "同步") if best is not None else "样本不足",
            }

    # 当前传导阶段判断（用价差历史位置 + 归母趋势 + 股价位置，机械判据）
    spreads = [r["spread_yuan_t"] for r in rows if r["spread_yuan_t"] is not None]
    if spreads:
        cur_spread = spreads[-1]
        pos = round((cur_spread - min(spreads)) / (max(spreads) - min(spreads)) * 100, 1) if max(spreads) != min(spreads) else 50
        n = rows[-1]["np_yi"] if rows else None
        # 同比：找去年同季
        cur = rows[-1]
        yoy_base = next((r for r in rows if r["quarter"] == f"{int(cur['quarter'][:4])-1}Q{cur['quarter'][-1]}"), None)
        yoy = round((n / yoy_base["np_yi"] - 1) * 100, 1) if (n and yoy_base and yoy_base["np_yi"]) else None
        stage = ("价差低位但净利同比大增→非MDI价差驱动（石化/新材料贡献为主），价差代理解释力有限"
                 if pos < 50 and yoy is not None and yoy > 30 else
                 "价差与净利同向，传导链可用" if pos >= 50 else
                 "价差低位、净利同比承压→成本挤压传导中")
        chain["current_stage"] = {
            "spread_latest": cur_spread, "spread_pos_pct": pos,
            "np_latest": n, "np_yoy_pct": yoy,
            "reading": stage,
            "key_caveat": "2026年前三季归母156.6亿(同比+70%左右)但MDI-纯苯价差处38.5%低位(8642 vs 高点9911)，说明净利改善主要非MDI价差驱动；价差代理解释力有限，须看石化/新材料分板块毛利率。",
        }

    (DATA / "transmission_chain.json").write_text(json.dumps(chain, ensure_ascii=False, indent=2), encoding="utf-8")
    print("=== 季度面板（量/价/价差/毛利代理/归母/股价）===")
    for r in rows:
        print(f"{r['quarter']} 产{r['prod_wt']} 销{r['sell_wt']} MDI{r['mdip_yuan_t']} 苯{r['benz_yuan_t']} "
              f"价差{r['spread_yuan_t']} 毛利代理{r['gross_proxy_yi']} 归母{r['np_yi']} 股价{r['price_qend']}")
    print("\n=== 传导链时滞 ===")
    for label, v in chain["links"].items():
        print(f"{label:22} 最优k={v['best_k']} r={v['best_r']} n=({v['n_a']},{v['n_b']}) {v['reading']}")


if __name__ == "__main__":
    main()
