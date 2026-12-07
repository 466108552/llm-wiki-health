#!/usr/bin/env python3
"""两种信息组合成K线的方式对比——能否提高"框住当周收盘"的效果。

基线(DBC-001)：中心=base(无脑居中)，实体=base±σ√1，影线=base±σ√4。
核心疑点：中心浪费了62.5%有效的13周方向信号。测试把它们组合进来。

组合方案（全部无前视，方向用 build_exec_signal_matrix 同款 roll_dirs(13)）：
  A 基线(无方向)    : 中心=base, 实体σ√1, 影线σ√4
  B 方向注入中心    : 中心=base×(1+drift), drift=±0.3×σ√1 (13周信号), 无信号周用base
  C 方向+不对称影线 : 中心同B, 涨→上影×1.3下影×0.7, 跌反之
  D 静态实体+动态影线: 中心=base, 实体静态σ√1, 影线=动态σ_roll4×√4
  E B+D融合        : 中心同B, 实体静态σ√1, 影线动态σ_roll4×√4

评估(100周, 2025+2026分年):
  - 实体命中率(收盘在实体内, 越高越好=窄区间精度)
  - 影线框住率(收盘在影线内, 越高越好=兜底)
  - 超影线失控率(越低越好)
  - 平均实体半宽 / 影线半宽
  - 效率 = 实体命中率 / 实体半宽
裁决: 看实体命中率提升是否伴随宽度牺牲, 及跨年稳定性。
非买卖建议(R1/R5/R6)。
"""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
STATES = BASE / "wiki/06-invest/04-meta/price-model/weekly-states-2024base.json"
DYN = BASE / "wiki/06-invest/04-meta/price-model/dynamic-sigma-test.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/candle-combo.json"
COMM = ["WTI原油", "布伦特原油", "天然气", "LPG", "纯碱", "乙二醇", "PX", "焦炭", "SC原油"]


def main():
    d = json.loads(STATES.read_text(encoding="utf-8"))
    rows = d["rows"]
    idx = {r["date"]: i for i, r in enumerate(rows)}
    dyn = json.loads(DYN.read_text(encoding="utf-8"))
    dyn_by_date = {r["date"]: r for r in dyn["sigma_records"]}

    def cs(r):
        s = [r[k]["score"] for k in COMM if r.get(k)]
        if not s:
            return None
        v = sum(s) / len(s)
        return "+" if v > 0.3 else "-" if v < -0.3 else "0"

    def fwd(r, n):
        i = idx[r["date"]]
        return rows[i + n]["price"] / r["price"] - 1 if i + n < len(rows) else None

    rets = [rows[i]["price"] / rows[i - 1]["price"] - 1
            for i in range(1, len(rows)) if rows[i]["date"] <= "2024-12-31"]
    sigma = statistics.stdev(rets)
    s1 = sigma * math.sqrt(1)
    s4 = sigma * math.sqrt(4)

    def roll_dirs(t, h, minn=6):
        ti = idx[t["date"]]
        g = {}
        for r in rows[:ti]:
            if idx[r["date"]] + h >= len(rows):
                continue
            v = cs(r)
            ret = fwd(r, h)
            if v and ret is not None:
                g.setdefault(v, []).append(ret)
        return {k: ("涨" if sum(1 for x in vs if x > 0) / len(vs) > 0.5 else "跌")
                for k, vs in g.items() if len(vs) >= minn}

    v25 = [r for r in rows if "2025-01-01" <= r["date"] <= "2025-12-31"]
    v26 = [r for r in rows if r["date"] >= "2026-01-01"]
    valid = v25 + v26

    # 无前视方向信号(13周)
    dirs = {}
    for r in valid:
        v = cs(r)
        if v and v != "0":
            dirs[r["date"]] = roll_dirs(r, 13).get(v)

    # 构造每周各方案的K线四数并判定落点
    schemes = ["A基线无方向", "B方向注入中心", "C方向+不对称影线", "D静态实体+动态影线", "E融合B+D"]
    recs = []
    for r in valid:
        dt = r["date"]
        base = r["price"]
        i = idx[dt]
        actual = rows[i + 1]["price"] if i + 1 < len(rows) else None  # 当周收盘=下周开盘基准前的本周收盘
        # 用 dual-band 口径: base=上周收盘, actual=本周收盘
        base_prev = rows[i - 1]["price"]
        actual = rows[i]["price"]
        pred = dirs.get(dt)
        drift = (0.3 * s1) if pred == "涨" else (-0.3 * s1) if pred == "跌" else 0.0
        center = base_prev * (1 + drift)
        # 动态σ_roll4 (t-1可得, 用上周记录)
        dynrec = dyn_by_date.get(dt, {})
        s_dyn = dynrec.get("s_roll4")
        s4_dyn = (s_dyn / 100 * math.sqrt(4)) if s_dyn else s4
        s1_dyn = (s_dyn / 100 * math.sqrt(1)) if s_dyn else s1

        k = {}
        # A
        k["A基线无方向"] = (base_prev - s1 * base_prev, base_prev + s1 * base_prev,
                        base_prev - s4 * base_prev, base_prev + s4 * base_prev)
        # B
        k["B方向注入中心"] = (center - s1 * center, center + s1 * center,
                          center - s4 * center, center + s4 * center)
        # C 不对称影线
        up = 1.3 if pred == "涨" else (0.7 if pred == "跌" else 1.0)
        dn = 0.7 if pred == "涨" else (1.3 if pred == "跌" else 1.0)
        k["C方向+不对称影线"] = (center - s1 * center, center + s1 * center,
                            center - s4 * dn * center, center + s4 * up * center)
        # D
        k["D静态实体+动态影线"] = (base_prev - s1 * base_prev, base_prev + s1 * base_prev,
                              base_prev - s4_dyn * base_prev, base_prev + s4_dyn * base_prev)
        # E
        k["E融合B+D"] = (center - s1 * center, center + s1 * center,
                       center - s4_dyn * center, center + s4_dyn * center)

        rec = {"date": dt, "year": dt[:4], "actual": actual, "pred": pred}
        for sc in schemes:
            a_lo, a_hi, b_lo, b_hi = k[sc]
            if a_lo <= actual <= a_hi:
                cls = "实体内"
            elif a_hi < actual <= b_hi:
                cls = "上影线"
            elif actual > b_hi:
                cls = "超上影"
            elif b_lo <= actual < a_lo:
                cls = "下影线"
            else:
                cls = "超下影"
            rec[sc] = {"cls": cls, "a_lo": a_lo, "a_hi": a_hi, "b_lo": b_lo, "b_hi": b_hi,
                       "half1": (a_hi - a_lo) / 2, "half4": (b_hi - b_lo) / 2}
        recs.append(rec)

    def agg(subset, sc):
        n = len(subset)
        cnt = {c: sum(1 for r in subset if r[sc]["cls"] == c)
               for c in ["实体内", "上影线", "下影线", "超上影", "超下影"]}
        core = cnt["实体内"]
        framed = core + cnt["上影线"] + cnt["下影线"]
        loss = cnt["超上影"] + cnt["超下影"]
        h1 = statistics.mean(r[sc]["half1"] for r in subset)
        h4 = statistics.mean(r[sc]["half4"] for r in subset)
        return {"n": n, "core": core, "core_pct": round(core / n * 100, 1),
                "framed_pct": round(framed / n * 100, 1),
                "loss_pct": round(loss / n * 100, 1),
                "half1": round(h1, 2), "half4": round(h4, 2),
                "eff": round(core / n * 100 / h1, 2),
                "dist": cnt}

    result = {"schemes": {}, "byyear": {}}
    print(f"基线σ: σ={sigma*100:.2f}%  实体±{s1*100:.2f}pp  影线±{s4*100:.2f}pp")
    print(f"有方向信号周: {sum(1 for r in recs if r['pred'])}/{len(recs)}")
    print("\n=== 全样本(n=100) 各组合方案 ===")
    for sc in schemes:
        a = agg(recs, sc)
        result["schemes"][sc] = a
        print(f"  {sc:16s} 实体命中={a['core_pct']:5.1f}% 影线框住={a['framed_pct']:5.1f}% "
              f"失控={a['loss_pct']:4.1f}% 实体半宽={a['half1']:.2f} 影线半宽={a['half4']:.2f} "
              f"效率={a['eff']}")

    print("\n=== 分年实体命中率(2025 / 2026) ===")
    for sc in schemes:
        a25 = agg([r for r in recs if r["year"] == "2025"], sc)
        a26 = agg([r for r in recs if r["year"] == "2026"], sc)
        result["byyear"][sc] = {"2025": a25, "2026": a26}
        print(f"  {sc:16s} 实体 {a25['core_pct']:5.1f}% / {a26['core_pct']:5.1f}%  "
              f"(差{a25['core_pct']-a26['core_pct']:+.1f}pp)  "
              f"失控 {a25['loss_pct']:4.1f}% / {a26['loss_pct']:4.1f}%")

    result["meta"] = {
        "subject": "两种信息组合成K线的方式对比——能否提高框住效果",
        "base_sigma_pct": round(sigma * 100, 2),
        "n_weeks": len(recs), "n_with_signal": sum(1 for r in recs if r["pred"]),
        "method": "A基线/B方向注入中心/C不对称影线/D动态影线/E融合；方向=13周信号无前视；落点用当周收盘",
        "note": "效率=实体命中率/实体半宽; 非买卖建议(R1/R5/R6)",
    }
    result["records"] = recs
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n落盘 {OUT}")


if __name__ == "__main__":
    main()
