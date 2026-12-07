#!/usr/bin/env python3
"""区间宽度 vs 命中率权衡表：实用结论——要多窄就接受多低命中。

🚨 严格区分：
- 对称区间命中 = 实际收益落在 [中心-宽度, 中心+宽度]
- 单侧命中 = 方向判断正确 + 单边界（不等价于对称区间，会虚高，不可当窄区间高命中宣传）

2026 样本外，商品方向漂移中心（复用 build_price_model 口径）。
输出：wiki/06-invest/04-meta/price-model/interval-width-tradeoff.json
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
IN = BASE / "wiki/06-invest/04-meta/price-model/weekly-states.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/interval-width-tradeoff.json"
COMM = ["WTI原油", "布伦特原油", "天然气", "LPG", "纯碱", "乙二醇", "PX", "焦炭", "SC原油"]
SHRINK = 0.3
WIDTHS = [3, 5, 8, 10, 12, 15, 20, 25]


def quantile(vals, p):
    v = sorted(vals)
    if not v:
        return None
    k = (len(v) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def main():
    D = json.loads(IN.read_text(encoding="utf-8"))
    rows = D["rows"]
    idx = {r["date"]: i for i, r in enumerate(rows)}
    train = [r for r in rows if r["date"] <= "2025-12-31"]
    valid = [r for r in rows if r["date"] >= "2026-01-01"]

    def fwd(r, n):
        i = idx[r["date"]]
        return rows[i + n]["price"] / r["price"] - 1 if i + n < len(rows) else None

    def csign(r):
        s = [r[k]["score"] for k in COMM if r.get(k)]
        if not s:
            return None
        v = sum(s) / len(s)
        return "+" if v > 0.3 else "-" if v < -0.3 else "0"

    result = {
        "meta": {
            "generated": "2026-12-03",
            "subject": "区间宽度-命中率权衡（2026样本外）",
            "method": "中心=商品方向漂移(同build_price_model)；对称命中=落[中心±宽度]；单侧命中=方向正确+单边界",
            "boundary": ("🚨单侧命中不等价对称区间、会虚高；2026下跌年方向高命中含下跌年编码；"
                         "R1不荐股非买卖建议。"),
        },
        "widths": {},
    }
    for h in [4, 13]:
        grp = {}
        for r in train:
            cs, ret = csign(r), fwd(r, h)
            if cs and ret is not None:
                grp.setdefault(cs, []).append(ret)
        entries = []
        for w in WIDTHS:
            hit0 = hit1 = hitf = 0
            n = dirwin = 0
            for r in valid:
                act = fwd(r, h)
                if act is None:
                    continue
                cs = csign(r)
                peers = grp.get(cs, [])
                drift = quantile(peers, .5) * SHRINK if len(peers) >= 5 else 0.0
                up = sum(1 for x in peers if x > 0) / len(peers) if peers else .5
                half = w / 100
                hit0 += -half <= act <= half
                hit1 += drift - half <= act <= drift + half
                pred_dn = up <= .5
                hitf += 1 if ((pred_dn and act <= drift + half) or (not pred_dn and act >= drift - half)) else 0
                dirwin += (pred_dn) == (act < 0)
                n += 1
            entries.append({
                "w": w,
                "hit0": round(hit0 / n * 100, 1),
                "hit1": round(hit1 / n * 100, 1),
                "hit_one_side": round(hitf / n * 100, 1),
                "dir": round(dirwin / n * 100, 1),
                "n": n,
            })
        result["widths"][h] = entries
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"落盘 {OUT}")
    for h, es in result["widths"].items():
        print(f"  h={h}: " + " | ".join(f"±{e['w']}:对称{e['hit1']}%/单侧{e['hit_one_side']}%" for e in es))


if __name__ == "__main__":
    main()
