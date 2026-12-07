#!/usr/bin/env python3
"""按 2025 / 2026 分年度重跑「双区间合成K线·当周收盘落点」统计。

口径与 build_dual_band_candle.py 完全一致（复用其落盘 rows，不重新取数、不改判定）：
  - 1周/13周区间 base×(1±σ√1) = 实体；4周/13周区间 base×(1±σ√4) = 影线端点
  - 当周收盘落点5类：实体内 / 上影线 / 上影之上 / 下影线 / 下影之下
  - base=上周收盘，σ=截至2024-12-31周收益std
分年看跨年稳定性（延续用户一贯的 2025/2026 逐年验证偏好）。
非买卖建议(R1/R5/R6)。
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "wiki/06-invest/04-meta/price-model/dual-band-candle.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/dual-band-candle-byyear.json"

CLASSES = [
    "实体内(两区间都框住)",
    "上影线(超1周未超4周)",
    "上影之上(超4周)",
    "下影线(超1周未超4周)",
    "下影之下(超4周)",
]
SHORT = {
    "实体内(两区间都框住)": "实体内",
    "上影线(超1周未超4周)": "上影线",
    "上影之上(超4周)": "上影之上",
    "下影线(超1周未超4周)": "下影线",
    "下影之下(超4周)": "下影之下",
}


def agg(rows):
    n = len(rows)
    c = Counter(r["cls"] for r in rows)
    core = c["实体内(两区间都框住)"]
    up_sh = c["上影线(超1周未超4周)"]
    up_out = c["上影之上(超4周)"]
    dn_sh = c["下影线(超1周未超4周)"]
    dn_out = c["下影之下(超4周)"]
    return {
        "n": n,
        "counts": {SHORT[k]: c.get(k, 0) for k in CLASSES},
        "pcts": {SHORT[k]: round(c.get(k, 0) / n * 100, 1) if n else None for k in CLASSES},
        "实体内_pct": round(core / n * 100, 1) if n else None,       # 1周区间单独框住
        "区间上_合计_pct": round((up_sh + up_out) / n * 100, 1) if n else None,
        "区间上_超出4周_pct": round(up_out / n * 100, 1) if n else None,
        "区间下_合计_pct": round((dn_sh + dn_out) / n * 100, 1) if n else None,
        "区间下_超出4周_pct": round(dn_out / n * 100, 1) if n else None,
        "4周区间框住_pct": round((core + up_sh + dn_sh) / n * 100, 1) if n else None,
        "超4周_合计_pct": round((up_out + dn_out) / n * 100, 1) if n else None,
    }


def main():
    d = json.loads(SRC.read_text(encoding="utf-8"))
    rows = d["rows"]
    by_year = defaultdict(list)
    for r in rows:
        by_year[r["date"][:4]].append(r)

    years = {}
    for y in sorted(by_year):
        years[y] = agg(by_year[y])
    years["ALL"] = agg(rows)

    # 逐年差值（2026 - 2025）用于稳定性判断
    if "2025" in years and "2026" in years:
        a, b = years["2025"], years["2026"]
        diff = {k: round(b[k] - a[k], 1) for k in
                ["实体内_pct", "区间上_合计_pct", "区间上_超出4周_pct",
                 "区间下_合计_pct", "区间下_超出4周_pct", "超4周_合计_pct"]}
    else:
        diff = {}

    result = {
        "meta": {
            **d["meta"],
            "subject": "双区间合成K线·当周收盘落点——2025/2026 分年度重跑",
            "source": "dual-band-candle.json (同一 rows，口径不变，仅按年聚合)",
            "note": "分年验证跨年稳定性；σ/s1/s4 与合并版一致（截至2024-12-31基准，无前视）。",
        },
        "years": years,
        "diff_2026_minus_2025": diff,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"落盘 {OUT}")
    for y in ["2025", "2026", "ALL"]:
        s = years[y]
        print(f"\n=== {y} (n={s['n']}) ===")
        print("  落点:", s["pcts"])
        print(f"  实体内 {s['实体内_pct']}% | 区间上 {s['区间上_合计_pct']}% (超4周 {s['区间上_超出4周_pct']}%) "
              f"| 区间下 {s['区间下_合计_pct']}% (超4周 {s['区间下_超出4周_pct']}%) "
              f"| 4周框住 {s['4周区间框住_pct']}% | 超4周合计 {s['超4周_合计_pct']}%")
    print("\n2026-2025 差值(pp):", diff)


if __name__ == "__main__":
    main()
