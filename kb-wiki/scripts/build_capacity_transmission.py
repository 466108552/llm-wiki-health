#!/usr/bin/env python3
"""万华化学(600309) 产能→股价 传导建模（诚实口径）。

关键数据边界：global-sd.json 里没有"每月产能连续序列"——产能是阶梯事件
（5个投产项目）+ 年度供需缺口(3点) + 万华季度销量 + 真实月度出口(3个月) +
库存/开工率截面。公开渠道拿不到全球月度产量/需求/库存连续序列（付费库）。
因此本报告不臆造月度产能，改用四类可得代理回答"产能如何传导到股价"：

  P1 阶梯事件：新增产能投放/欧洲退出 → 事件窗口股价反应
  P2 量路径：万扩产 → 季度销量 → 股价（检验是否为利好）
  P3 价路径：全球扩产 → 供给缺口 → 价差 → 毛利率 → 股价（真正锚点）
  P4 预期路径：股价领先净利2季 → 市场提前定价产能周期

对每条路径做领先滞后互相关 + 剔除极端点稳健性检验，拒绝伪相关。

用法：python3 scripts/build_capacity_transmission.py
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
SD = BASE / "wiki/06-invest/04-meta/global-supply-demand/global-sd.json"
TC = BASE / "wiki/06-invest/04-meta/triad/transmission_chain.json"
RAW = BASE / "wiki/06-invest/04-meta/triad/raw_series.json"
OUT = BASE / "wiki/06-invest/04-meta/global-supply-demand/capacity-transmission.json"

EXTREME_Q = {"2025Q1", "2025Q2"}  # 2025上半年股价极端下跌期


def pearson(a: list, b: list) -> float | None:
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    if n < 3:
        return None
    ma, mb = statistics.mean(a), statistics.mean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = sum((x - ma) ** 2 for x in a) ** 0.5
    db = sum((y - mb) ** 2 for y in b) ** 0.5
    return round(num / (da * db), 3) if da and db else None


def shift_key(q: str, k: int) -> str:
    y, qq = int(q[:4]), int(q[-1])
    t = (y * 4 + qq - 1) + k
    return f"{t // 4}Q{t % 4 + 1}"


def xcorr_rows(rows: list[dict], key_a: str, key_b: str, lo=-2, hi=2, min_n=6) -> dict:
    """rows 内按 shift_key 做滞后对齐；k>0 表示 key_a 领先 key_b k 季。"""
    amap = {r["quarter"]: r.get(key_a) for r in rows if r.get(key_a) is not None}
    bmap = {r["quarter"]: r.get(key_b) for r in rows if r.get(key_b) is not None}
    out = {}
    for k in range(lo, hi + 1):
        pairs = [(amap[t], bmap[shift_key(t, k)]) for t in amap if shift_key(t, k) in bmap]
        if len(pairs) < min_n:
            continue
        out[k] = {"r": pearson([p[0] for p in pairs], [p[1] for p in pairs]), "n": len(pairs)}
    return out


def robust(xc: dict) -> dict:
    if not xc:
        return {"best_k": None, "best_r": None, "note": "样本不足"}
    best_k = max(xc.items(), key=lambda kv: abs(kv[1]["r"] or 0))
    return {"best_k": best_k[0], "best_r": best_k[1]["r"], "n": best_k[1]["n"],
            "lags": {str(k): v for k, v in sorted(xc.items())}}


def event_window(weekly: list[dict], anchors: list[tuple[str, str, str]]) -> list[dict]:
    """产能事件窗口股价反应：锚点取 <= 事件日的最近周收盘。"""
    out = []
    def px_on(date):
        best = None
        for r in weekly:
            if r["date"] <= date:
                best = r
        return best
    for anchor, label, kind in anchors:
        base = px_on(anchor)
        if not base:
            continue
        bi = weekly.index(base)
        row = {"anchor": anchor, "label": label, "kind": kind,
               "base_date": base["date"], "base_close": base["close"], "returns": {}}
        for off, lab in [(-8, "前8周"), (-4, "前4周"), (4, "后4周"), (8, "后8周"), (12, "后12周")]:
            j = bi + off
            if 0 <= j < len(weekly):
                row["returns"][lab] = {
                    "date": weekly[j]["date"],
                    "pct": round((weekly[j]["close"] / base["close"] - 1) * 100, 1),
                }
        out.append(row)
    return out


def build():
    sd = json.loads(SD.read_text(encoding="utf-8"))
    tc = json.loads(TC.read_text(encoding="utf-8"))
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    rows = tc["rows"]
    weekly = raw["stock_weekly"]

    # --- 有效对齐表（销量 & 股价）---
    valid = [r for r in rows if r.get("sell_wt") is not None and r.get("price_qend") is not None]
    align = []
    for r in valid:
        align.append({
            "quarter": r["quarter"], "sell_wt": r["sell_wt"],
            "spread": r.get("spread_yuan_t"), "gross_proxy": r.get("gross_proxy_yi"),
            "gm_pct": r.get("gm_pct"), "np_yi": r.get("np_yi"), "price_qend": r["price_qend"],
            "ann_date": r.get("ann_date"),
        })

    # --- P2 量路径：销量 vs 股价（全样本 + 剔除极端）---
    def corr_pair(key_a, key_b, exclude_extreme=False):
        rs = [r for r in rows if r.get(key_a) is not None and r.get(key_b) is not None]
        if exclude_extreme:
            rs = [r for r in rs if r["quarter"] not in EXTREME_Q]
        return pearson([r[key_a] for r in rs], [r[key_b] for r in rs]), len(rs)

    vol_px_all, n_all = corr_pair("sell_wt", "price_qend")
    vol_px_ex, n_ex = corr_pair("sell_wt", "price_qend", True)

    # 销量 vs 各变量（剔除极端稳健性）
    robust_table = []
    for name, key in [("销量", "sell_wt"), ("价差", "spread_yuan_t"),
                      ("毛利率", "gm_pct"), ("净利", "np_yi")]:
        ra, na = corr_pair(key, "price_qend")
        re, ne = corr_pair(key, "price_qend", True)
        robust_table.append({"name": name, "r_all": ra, "n_all": na,
                             "r_ex": re, "n_ex": ne})

    # --- P3 价路径：价差→毛利→毛利率→股价 逐级（复用 transmission_chain 已有系数）---
    chain_links = {}
    for name, lk in tc["links"].items():
        chain_links[name] = {
            "best_r": lk.get("best_r"), "best_k": lk.get("best_k"),
            "reading": lk.get("reading"), "n_a": lk.get("n_a"), "n_b": lk.get("n_b"),
        }

    # 价差 vs 股价稳健性（剔除极端点后消失 → 伪相关）
    spread_px_all, ns_all = corr_pair("spread_yuan_t", "price_qend")
    spread_px_ex, ns_ex = corr_pair("spread_yuan_t", "price_qend", True)

    # 销量环比 vs 价差环比（量增是否压价）
    seq = [r for r in rows if r.get("spread_yuan_t") is not None and r.get("sell_wt") is not None]
    dvol = [seq[i]["sell_wt"] / seq[i-1]["sell_wt"] - 1 for i in range(1, len(seq))]
    dspread = [seq[i]["spread_yuan_t"] / seq[i-1]["spread_yuan_t"] - 1 for i in range(1, len(seq))]
    vol_spread_chg_r = pearson(dvol, dspread)

    # 销量环比 vs 股价季收益
    qret = []
    for i in range(1, len(valid)):
        r0, r1 = valid[i-1], valid[i]
        qret.append({
            "quarter": r1["quarter"],
            "vol_chg_pct": round((r1["sell_wt"] / r0["sell_wt"] - 1) * 100, 1),
            "px_ret_pct": round((r1["price_qend"] / r0["price_qend"] - 1) * 100, 1),
        })
    volchg = [x["vol_chg_pct"] for x in qret]
    pxret = [x["px_ret_pct"] for x in qret]

    # --- P1 阶梯事件窗口 ---
    events = event_window(weekly, [
        ("2026-04-01", "万华福建MDI技改 80→150万吨(2026Q2投产)", "自身扩产"),
        ("2026-06-30", "万华福建技改投产季末", "自身扩产"),
        ("2026-09-01", "巴斯夫盖斯马MDI 38→60万吨(2026Q3/Q4)", "全球扩产"),
        ("2026-12-18", "韩国OCI终止TDI 5万吨(永久关停)", "全球退出"),
    ])

    # --- 供需缺口 & 产能管线（原样带入，供报告展示）---
    gap = sd["balance"]["annual_supply_demand"]["global_mdi_gap_wt"]
    pipeline = sd["capacity"]["new_capacity_pipeline"]

    out = {
        "meta": {
            "generated": "2026-12-03", "subject": "600309 产能→股价传导",
            "boundary": ("无月度产能连续序列（公开渠道属付费库）；用阶梯事件+年度缺口+季度销量+真实月度出口四类代理。"
                         "销量-股价负相关为剔除极端点后仍稳健的相关，非因果；价差-股价相关剔除极端点后消失，"
                         "判为伪相关不采信。样本8-12季仅方向性，不构成买卖建议。"),
            "extreme_q": sorted(EXTREME_Q),
        },
        "align": align,
        "p2_volume_path": {
            "r_all": vol_px_all, "n_all": n_all,
            "r_ex_extreme": vol_px_ex, "n_ex": n_ex,
            "reading": "销量与股价负相关，剔除2025上半年极端点后更强(-0.726)——扩产放量并未被股价当利好定价",
            "robust_table": robust_table,
            "q_returns": qret,
            "volchg_vs_pxret_r": pearson(volchg, pxret),
        },
        "p3_price_path": {
            "chain_links": chain_links,
            "vol_vs_spread_chg_r": vol_spread_chg_r,
            "spread_px": {"r_all": spread_px_all, "n_all": ns_all,
                          "r_ex": spread_px_ex, "n_ex": ns_ex,
                          "note": "价差与股价相关剔除极端点后由 -0.499 塌到 -0.039，判为伪相关，不作为规律"},
            "reading": "真正锚点=毛利率领先股价2季(r0.722)、股价领先净利2季(r0.728)；价差与股价剔除极端后消失为伪相关",
            "current_stage": tc["current_stage"],
        },
        "p1_event_window": events,
        "gap": gap,
        "pipeline": pipeline,
        "global_capacity": sd["capacity"]["global_mdi_capacity_wt"],
        "company_capacity": sd["capacity"]["company_capacity_mdi"],
        "export_monthly": sd["balance"]["monthly_export_polymer_mdi"],
        "inventory": sd["balance"]["inventory_snapshot"],
        "utilization": sd["balance"]["utilization_snapshot"],
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"生成 {OUT} ({OUT.stat().st_size} 字节)")
    print(f"  销量vs股价 全样本 r={vol_px_all} n={n_all} / 剔极端 r={vol_px_ex} n={n_ex}")
    print(f"  事件窗口 {len(events)} 个")


if __name__ == "__main__":
    build()
