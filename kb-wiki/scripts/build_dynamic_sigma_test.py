#!/usr/bin/env python3
"""周动态σ vs 静态σ：系统检验能否改善区间覆盖/宽度，且跨年稳定。

静态σ（现行）：σ_2024=3.91% 固定，区间=base×(1±σ√h)，h=执行周数
动态σ候选（全部 t-1 可得，无前视）：
  - roll4/roll8/roll13: 过去N周周收益std（滚动）
  - ewma(λ=0.94): 风险度量常用衰减加权
  - static_floor: max(静态σ, 滚动σ) 取大者（防低波动期跳空）
评估 h=1 和 h=4 两个区间：
  - 覆盖率（收盘落在区间内比例）
  - 平均半宽 pp（越窄越好，但要覆盖得住）
  - 效率=覆盖率/平均半宽（每pp宽度买到的覆盖）
  - 2025/2026 分年样本外
诚实原则：不预设动态更好；样本小(100周)，看方向性而非最优拟合。
非买卖建议(R1/R5/R6)。
"""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
STATES = BASE / "wiki/06-invest/04-meta/price-model/weekly-states-2024base.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/dynamic-sigma-test.json"


def ewma_std(rets, lam=0.94):
    if len(rets) < 2:
        return None
    # 标准 EWMA 方差递推
    m = rets[0]
    s2 = 0.0
    for i, r in enumerate(rets):
        if i == 0:
            m = r
            continue
        w = 1 - lam
        newm = lam * m + w * r
        s2 = lam * (s2 + w * (r - m) ** 2)
        m = newm
    return math.sqrt(s2 / (1 - lam ** (len(rets) - 1))) if s2 > 0 else statistics.stdev(rets)


def main():
    rows = json.loads(STATES.read_text(encoding="utf-8"))["rows"]
    prices = [(r["date"], r["price"]) for r in rows]
    # 静态σ
    rets_2024 = [prices[i][1] / prices[i - 1][1] - 1 for i in range(1, len(prices))
                 if prices[i][0] <= "2024-12-31"]
    sig_static = statistics.stdev(rets_2024)
    # 测试周：2025-01-01 之后
    test_idx = [i for i in range(1, len(prices)) if prices[i][0] >= "2025-01-01"]

    # 为每周算各类σ(t-1可得)
    records = []
    for i in test_idx:
        dt = prices[i][0]
        ret_hist = [prices[j][1] / prices[j - 1][1] - 1 for j in range(1, i + 1)]
        base = prices[i - 1][1]
        actual = prices[i][1]
        rec = {"date": dt, "year": dt[:4], "base": base, "actual": actual,
               "chg": (actual / base - 1) * 100}
        rec["s_static"] = sig_static
        for N in (4, 8, 13):
            rec[f"s_roll{N}"] = statistics.stdev(ret_hist[-N:]) if len(ret_hist) >= N else None
        rec["s_ewma"] = ewma_std(ret_hist[-26:], lam=0.94) if len(ret_hist) >= 26 else None
        records.append(rec)

    SIGMAP = {
        "静态σ_2024": "s_static",
        "滚动4周": "s_roll4",
        "滚动8周": "s_roll8",
        "滚动13周": "s_roll13",
        "EWMA0.94": "s_ewma",
        "滚动8_static_floor": None,  # max(static, roll8)
    }

    def sigma_of(rec, key):
        if key is None:  # 滚动8_static_floor: 取静态与滚动8的较大者
            return max(rec["s_static"], rec["s_roll8"] or rec["s_static"])
        return rec[key]

    def evaluate(subset, key, h):
        cov = 0
        widths = []
        for r in subset:
            s = sigma_of(r, key)
            if s is None:
                continue
            half = s * math.sqrt(h) * 100
            widths.append(half)
            if abs(r["chg"]) <= half:
                cov += 1
        n = len(widths)
        return {"n": n, "cov": cov, "coverage": round(cov / n * 100, 1) if n else None,
                "half_width": round(statistics.mean(widths), 2) if widths else None}

    print(f"静态σ={sig_static*100:.2f}%  4周区间半宽=±{sig_static*math.sqrt(4)*100:.2f}pp")
    print("\n=== h=1 周区间：覆盖率 / 平均半宽 / 效率(覆盖÷宽度) ===")
    h1 = {}
    for name, key in SIGMAP.items():
        a = evaluate(records, key, 1)
        a["eff"] = round(a["coverage"] / a["half_width"], 2) if a["coverage"] else None
        h1[name] = a
        print(f"  {name:20s} 覆盖={a['coverage']:5.1f}% 半宽={a['half_width']:5.2f}pp 效率={a['eff']}")

    print("\n=== h=4 周区间 ===")
    h4 = {}
    for name, key in SIGMAP.items():
        a = evaluate(records, key, 4)
        a["eff"] = round(a["coverage"] / a["half_width"], 2) if a["coverage"] else None
        h4[name] = a
        print(f"  {name:20s} 覆盖={a['coverage']:5.1f}% 半宽={a['half_width']:5.2f}pp 效率={a['eff']}")

    print("\n=== h=4 分年样本外 ===")
    byyear = {}
    for y in ("2025", "2026"):
        sub = [r for r in records if r["year"] == y]
        byyear[y] = {}
        for name, key in SIGMAP.items():
            a = evaluate(sub, key, 4)
            byyear[y][name] = a
            print(f"  {y} {name:20s} 覆盖={a['coverage']:5.1f}% 半宽={a['half_width']:5.2f}pp")

    # 动态σ的σ序列与静态对比：动态σ平均是否系统性低于静态（导致区间偏窄）
    print("\n=== 动态σ相对静态σ的水平（平均倍数）===")
    for name, key in SIGMAP.items():
        if name == "静态σ_2024":
            continue
        vals = [sigma_of(r, key) / r["s_static"] for r in records if sigma_of(r, key)]
        print(f"  {name:20s} 平均 {statistics.mean(vals):.2f}×静态  中位 {statistics.median(vals):.2f}×  "
              f"低于静态的周占比 {sum(v<1 for v in vals)}/{len(vals)}")

    result = {
        "meta": {
            "subject": "周动态σ vs 静态σ 系统检验",
            "sigma_static_pct": round(sig_static * 100, 2),
            "n_weeks": len(records), "test_period": "2025-01-01 ~ 2026-12-02",
            "note": "无前视(σ_t用t-1及更早)；样本100周，看方向性；非买卖建议(R1/R5/R6)",
        },
        "h1": h1, "h4": h4, "byyear_h4": byyear,
        "sigma_records": [{k: (round(v * 100, 2) if isinstance(v, float) and k.startswith("s_") else v)
                           for k, v in r.items()} for r in records],
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n落盘 {OUT}")


if __name__ == "__main__":
    main()
