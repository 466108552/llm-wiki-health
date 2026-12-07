#!/usr/bin/env python3
"""超4周失控的根因检验 + 前置预警（无前视 + 样本外）。

问题：为什么会有8%的"超4周区间"失控周？失控前能提前判断吗？

根因假设 H1：区间宽 = 静态σ_2024 × √4 (±7.82%)，但真实周波动率是时变的。
              当实现波动率放大，静态区间就不够宽 → 失控。
           H2：波动率聚集（GARCH效应）——一次失控后紧跟着第二次，成簇出现。

预警检验（全部用 t-1 及更早信息，无前视）：
  规则A: vol4(t-1..t-4) > 阈值  → 下周高风险
  规则B: 上一周已失控 → 下周高风险（聚集）
  规则C: vol4>阈值 OR 上周失控
评估 precision / recall / lift（相对8%基准），并做 2025定阈值→2026验证 的样本外。

样本外诚实性：失控仅8个/100周，统计功效弱；阈值不追求最优拟合，只检验方向性。
非买卖建议(R1/R5/R6)。
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "wiki/06-invest/04-meta/price-model/dual-band-candle.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/loss-control-warning.json"

SIGMA4 = 7.82  # 静态4周区间半宽 pp（来自 dual-band-candle meta）


def feat(rows, i):
    """t-1 及更早可得的特征。"""
    prev = [rows[j]["chg_pct"] / 100.0 for j in range(max(0, i - 8), i)]
    f = {"i": i, "date": rows[i]["date"], "year": rows[i]["date"][:4],
         "loss": rows[i]["cls"] in ("上影之上(超4周)", "下影之下(超4周)"),
         "chg": rows[i]["chg_pct"]}
    f["vol4"] = round(statistics.stdev(prev[-4:]) * 100, 2) if len(prev) >= 4 else None
    f["vol8"] = round(statistics.stdev(prev[-8:]) * 100, 2) if len(prev) >= 8 else None
    # 前4周实现波动 vs 静态σ：比值>1说明近端波动已超基准
    f["vol_ratio"] = round(f["vol4"] / 3.91, 2) if f["vol4"] else None
    # 上一周是否已失控（聚集检验）
    f["prev_loss"] = rows[i - 1]["cls"] in ("上影之上(超4周)", "下影之下(超4周)") if i >= 1 else False
    return f


def metrics(flags, actual):
    """flags: 预警布尔列表; actual: 实际失控布尔列表。"""
    tp = sum(1 for a, b in zip(flags, actual) if a and b)
    fp = sum(1 for a, b in zip(flags, actual) if a and not b)
    fn = sum(1 for a, b in zip(flags, actual) if not a and b)
    n_alert = tp + fp
    n_loss = tp + fn
    prec = tp / n_alert if n_alert else 0
    rec = tp / n_loss if n_loss else 0
    base = n_loss / len(actual) if actual else 0
    lift = prec / base if base else 0
    return {"tp": tp, "fp": fp, "fn": fn, "alerts": n_alert,
            "precision": round(prec * 100, 1), "recall": round(rec * 100, 1),
            "base_rate": round(base * 100, 1), "lift": round(lift, 2)}


def main():
    rows = json.loads(SRC.read_text(encoding="utf-8"))["rows"]
    fs = [feat(rows, i) for i in range(len(rows))]
    valid = [f for f in fs if f["vol4"] is not None]  # 前4周完整

    print("=== H1 根因：失控周 vs 正常周 的实现波动率/静态σ ===")
    loss = [f for f in valid if f["loss"]]
    norm = [f for f in valid if not f["loss"]]
    print(f"  失控周 vol4 均值 {statistics.mean(f['vol4'] for f in loss):.2f}%  "
          f"正常周 {statistics.mean(f['vol4'] for f in norm):.2f}%  "
          f"(静态σ=3.91%, 区间±{SIGMA4}%)")
    print(f"  失控周 vol4/静态σ 均值 {statistics.mean(f['vol_ratio'] for f in loss):.2f}×  "
          f"正常周 {statistics.mean(f['vol_ratio'] for f in norm):.2f}×")
    print(f"  失控周中 vol4≥3.91 的占比: {sum(f['vol4']>=3.91 for f in loss)}/{len(loss)}")
    print(f"  正常周中 vol4≥3.91 的占比: {sum(f['vol4']>=3.91 for f in norm)}/{len(norm)}")

    print("\n=== H2 波动率聚集：上一周失控 → 本周失控率 ===")
    after = [f for f in fs if f["prev_loss"]]
    print(f"  上一周失控的周数 n={len(after)}, 其中本周再失控 {sum(f['loss'] for f in after)} "
          f"→ 失控率 {sum(f['loss'] for f in after)/len(after)*100:.1f}%" if after else "  无样本")
    print(f"  全样本失控率 {sum(f['loss'] for f in fs)}/{len(fs)}={sum(f['loss'] for f in fs)/len(fs)*100:.1f}%")

    print("\n=== 预警规则（全样本，阈值定性检验）===")
    rules = {}
    for th in [3.5, 4.0, 4.5, 5.0]:
        flags = [f["vol4"] is not None and f["vol4"] > th for f in fs]
        m = metrics(flags, [f["loss"] for f in fs])
        rules[f"vol4>{th}"] = m
        print(f"  vol4>{th}: 预警{m['alerts']}次 命中{m['tp']} "
              f"precision={m['precision']}% recall={m['recall']}% lift={m['lift']}×")
    flags_b = [f["prev_loss"] for f in fs]
    rules["prev_loss"] = metrics(flags_b, [f["loss"] for f in fs])
    print(f"  上周失控: {rules['prev_loss']}")
    flags_c = [(f["vol4"] is not None and f["vol4"] > 4.5) or f["prev_loss"] for f in fs]
    rules["vol4>4.5|prev_loss"] = metrics(flags_c, [f["loss"] for f in fs])
    print(f"  组合: {rules['vol4>4.5|prev_loss']}")

    print("\n=== 样本外：2025 定阈值 → 2026 验证（vol4>4.5）===")
    tr = [f for f in fs if f["year"] == "2025"]
    te = [f for f in fs if f["year"] == "2026"]
    def report(tag, data, th=4.5):
        fl = [f["vol4"] is not None and f["vol4"] > th for f in data]
        m = metrics(fl, [f["loss"] for f in data])
        print(f"  {tag}: n={len(data)} 失控{sum(f['loss'] for f in data)} "
              f"precision={m['precision']}% recall={m['recall']}% lift={m['lift']}×")
        return m
    m_tr = report("2025内", tr)
    m_te = report("2026样本外", te)

    # 动态波动率区间：用 t-1 的 vol4 重定区间半宽 = vol4×√4，看覆盖率
    print("\n=== 动态波动率区间 vs 静态区间（覆盖率对比）===")
    for tag, mult in [("静态σ×√4", None), ("动态vol4×√4", "vol4")]:
        cov = 0
        tot = 0
        widths = []
        for f in valid:
            i = f["i"]
            if mult == "vol4":
                half = f["vol4"] * 2  # vol4 是周收益std%，×√4 = ×2
            else:
                half = SIGMA4
            widths.append(half)
            if abs(rows[i]["chg_pct"]) <= half:
                cov += 1
            tot += 1
        print(f"  {tag}: 覆盖 {cov}/{tot}={cov/tot*100:.1f}%  "
              f"平均半宽 {statistics.mean(widths):.2f}pp")

    result = {
        "meta": {
            "subject": "超4周失控根因与前置预警检验",
            "sigma_static_pct": 3.91, "band4_half_pct": SIGMA4,
            "n_weeks": len(rows), "n_loss": len(loss),
            "note": "无前视(仅t-1及更早)；失控8个样本小，统计功效弱；非买卖建议(R1/R5/R6)",
        },
        "root_cause": {
            "loss_vol4_mean": round(statistics.mean(f["vol4"] for f in loss), 2),
            "norm_vol4_mean": round(statistics.mean(f["vol4"] for f in norm), 2),
            "loss_ratio_mean": round(statistics.mean(f["vol_ratio"] for f in loss), 2),
            "norm_ratio_mean": round(statistics.mean(f["vol_ratio"] for f in norm), 2),
            "loss_high_vol_share": f"{sum(f['vol4']>=3.91 for f in loss)}/{len(loss)}",
            "norm_high_vol_share": f"{sum(f['vol4']>=3.91 for f in norm)}/{len(norm)}",
        },
        "clustering": {
            "n_after_loss": len(after),
            "n_reloss": sum(f["loss"] for f in after),
            "reloss_rate": round(sum(f["loss"] for f in after) / len(after) * 100, 1) if after else None,
            "base_rate": round(sum(f["loss"] for f in fs) / len(fs) * 100, 1),
        },
        "rules": rules,
        "oos": {"train_2025": m_tr, "test_2026": m_te},
        "features": fs,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n落盘 {OUT}")


if __name__ == "__main__":
    main()
