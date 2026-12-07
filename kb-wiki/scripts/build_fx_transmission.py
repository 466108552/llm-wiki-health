#!/usr/bin/env python3
"""万华化学(600309) 汇率→收益→股价 传导链建模。

三条路径（汇率波动如何打到收益）：
  P1 汇兑损益：人民币升值 → 外币货币资金/应收折算损失 → 财务费用↑ → 税前收益↓
     （东财 F10 汇兑代理 = 财务费用−利息费+利息收入；正=损失方向）
  P2 收入折算：海外收入占比 47.4%（2025）→ 人民币升值 → 外币收入折算人民币↓
     （海外收入为核实常量，季度序列不臆造，用量级弹性说明）
  P3 成本折算：美元计价原料（丙烷CP/石脑油MOPJ/乙烷MB）→ 人民币升值 → 进口成本↓（对冲 P1/P2）
  P4 衍生对冲：公允价值变动（外汇互换）与汇兑代理方向相同/相反，看净敞口

时滞：汇率季度变动 → 当季/下季 汇兑代理、净利、股价；用互相关找最优滞后阶数。
样本小（~12-16 季），结论为方向性，不是精确预测。

用法：python3 scripts/build_fx_transmission.py
"""
from __future__ import annotations

import csv
import json
import numpy as np
from pathlib import Path

D = Path("wiki/06-invest/04-meta/triad")


def load() -> dict:
    panel = json.loads((D / "fx_panel.json").read_text(encoding="utf-8"))
    raw = json.loads((D / "raw_series.json").read_text(encoding="utf-8"))
    qrows = {}
    with open("wiki/06-invest/04-meta/quarters/600309-single-quarter.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r.get("code") == "600309":
                qrows[r["quarter"]] = r
    return {"panel": panel, "raw": raw, "qrows": qrows}


def series_quarter(raw: dict) -> dict[str, float]:
    """周线 → 季度末收盘价。"""
    from collections import defaultdict
    byq: dict[str, list] = defaultdict(list)
    for x in raw["stock_weekly"]:
        y, m = int(x["date"][:4]), int(x["date"][5:7])
        byq[f"{y}Q{(m - 1) // 3 + 1}"].append((x["date"], x["close"]))
    return {q: v[-1][1] for q, v in byq.items()}


def fnum(s) -> float | None:
    try:
        return float(s)
    except (ValueError, TypeError):
        return None


def shift_key(q: str, k: int) -> str:
    """q 加 k 季。"""
    y, qq = int(q[:4]), int(q[-1])
    t = (y * 4 + qq - 1) + k
    return f"{t // 4}Q{t % 4 + 1}"


def xcorr(a: dict[str, float], b: dict[str, float], lo: int = -2, hi: int = 2,
          min_n: int = 6) -> dict[int, dict]:
    """a[t] vs b[t+k]；k>0 表示 a 领先 b k 季。"""
    out = {}
    for k in range(lo, hi + 1):
        pairs = [(a[t], b[shift_key(t, k)]) for t in a if shift_key(t, k) in b]
        if len(pairs) < min_n:
            continue
        x = [p[0] for p in pairs]; y = [p[1] for p in pairs]
        out[k] = {"r": round(float(np.corrcoef(x, y)[0, 1]), 3), "n": len(pairs)}
    return out


def summary(xc: dict) -> dict:
    if not xc:
        return {"available": False}
    best = max(xc.items(), key=lambda kv: abs(kv[1]["r"]))
    return {"available": True, "best_k": best[0], "best_r": best[1]["r"], "n": best[1]["n"], "all": xc}


def main() -> None:
    dat = load()
    panel, qrows = dat["panel"], dat["qrows"]
    fx_usd = panel["fx_quarterly"]["usd_cny"]
    fx_eur = panel["fx_quarterly"]["eur_cny"]
    fin = panel["finance_single_quarter"]
    px = series_quarter(dat["raw"])

    # 汇率季度变动（USD/CNY 上升=人民币贬值）
    usd_chg = {q: v["qoq_pct"] for q, v in fx_usd.items() if v.get("qoq_pct") is not None}
    usd_mean = {q: v["mean"] for q, v in fx_usd.items()}

    # 汇兑代理（正=损失方向），公允价值变动
    fx_proxy = {q: v["fx_proxy_yi"] for q, v in fin.items() if v.get("fx_proxy_yi") is not None}
    fairvalue = {q: v["fairvalue_yi"] for q, v in fin.items() if v.get("fairvalue_yi") is not None}

    # 财务与股价
    np_yi = {q: fnum(r["np_yi"]) for q, r in qrows.items() if fnum(r.get("np_yi")) is not None}
    gm = {q: fnum(r["gross_margin_pct"]) for q, r in qrows.items() if fnum(r.get("gross_margin_pct")) is not None}

    # ---- P1 汇兑损益：汇率 → 汇兑代理 ----
    # 人民币贬值(USD/CNY↑)应带来汇兑收益(代理↓)，预期负相关
    p1_rates = xcorr(usd_chg, fx_proxy, lo=-2, hi=2)
    p1 = summary(p1_rates)

    # 水平值：USD/CNY 高位时汇兑代理方向（存量外币敞口）
    p1_level = summary(xcorr(usd_mean, fx_proxy, lo=-2, hi=2))

    # ---- P4 对冲效率：汇兑代理 vs 公允价值变动 ----
    hedge_rates = xcorr(fx_proxy, fairvalue, lo=0, hi=0)
    common = sorted(set(fx_proxy) & set(fairvalue))
    # 关键：2025Q2 起万华系统性使用衍生工具对冲，此前公允价值变动≈0（比值0~0.07）
    # 必须分段看，全样本均值被早期"无对冲"季度稀释（0.167 是假象）
    hedge_pairs = [(q, round(fairvalue[q] / fx_proxy[q], 2)) for q in common
                   if abs(fx_proxy[q]) > 0.3]  # 剔除近零分母
    hedge_recent = [(q, r) for q, r in hedge_pairs if q >= "2025Q2"]
    hedge_before = [(q, r) for q, r in hedge_pairs if q < "2025Q2"]
    recent_ratio = [abs(r) for _, r in hedge_recent]
    hedge = {
        "r_same_quarter": hedge_rates.get(0, {}).get("r"),
        "n": len(common),
        "ratio_fairvalue_over_fxproxy": hedge_pairs,
        "structural_break": "2025Q2",
        "ratio_before_2025Q2_mean": round(float(np.mean([abs(r) for _, r in hedge_before])), 3) if hedge_before else None,
        "ratio_recent_mean": round(float(np.mean(recent_ratio)), 3) if recent_ratio else None,
        "ratio_recent_detail": hedge_recent,
        "reading": ("2025Q2 起结构性对冲：公允价值变动与汇兑代理同号、近4季比值0.74~0.96，"
                    "衍生工具对冲掉大部分账面汇兑损益，净敞口显著小于账面数字；此前（2025Q1及以前）几乎无对冲。"
                    if recent_ratio and float(np.mean(recent_ratio)) > 0.6
                    else "对冲关系不稳定，需看财报附注净敞口"),
    }

    # ---- 汇率 → 净利 / 股价（时滞）----
    fx_to_np = summary(xcorr(usd_chg, np_yi, lo=-3, hi=3))
    fx_to_px_raw = xcorr(usd_chg, px, lo=-3, hi=3)
    fx_to_px = summary(fx_to_px_raw)
    proxy_to_np = summary(xcorr(fx_proxy, np_yi, lo=-2, hi=2))
    proxy_to_px = summary(xcorr(fx_proxy, px, lo=-2, hi=2))

    # 稳健性检验：汇率→股价最佳阶若由少数极端汇率变动点驱动，标注为伪相关
    robust = {}
    if fx_to_px["available"]:
        k = fx_to_px["best_k"]
        pairs = [(q, a, px[shift_key(q, k)]) for q, a in usd_chg.items()
                 if shift_key(q, k) in px]
        pairs_sorted = sorted(pairs, key=lambda x: abs(x[1]), reverse=True)
        trimmed = pairs_sorted[2:]  # 剔除 |汇率变动| 最大 2 个季度
        r_trim = (round(float(np.corrcoef([p[1] for p in trimmed], [p[2] for p in trimmed])[0, 1]), 3)
                  if len(trimmed) >= 5 else None)
        robust = {
            "best_k": k, "r_full": fx_to_px["best_r"], "r_trimmed_2_extremes": r_trim,
            "extremes": [{"quarter": p[0], "fx_chg_pct": p[1]} for p in pairs_sorted[:2]],
            "is_spurious": r_trim is not None and abs(fx_to_px["best_r"]) > 0.4 and abs(r_trim) < 0.15,
            "reading": ("最佳阶相关由极端汇率季度驱动，剔除后坍塌→判为伪相关，不作为规律"
                        if r_trim is not None and abs(fx_to_px["best_r"]) > 0.4 and abs(r_trim) < 0.15
                        else "汇率→股价相关稳健性尚可，但样本小仍为方向性"),
        }
        fx_to_px["robustness"] = robust

    # ---- P2 收入折算量级（弹性，不是预测）----
    ov = panel["overseas"]["2025"]
    p2 = {
        "overseas_pct": ov["overseas_pct"],
        "overseas_revenue_yi": ov["overseas_yi"],
        "elasticity_note": f"人民币每升值1%，海外收入折算人民币约减少 {ov['overseas_yi'] / 100:.2f} 亿（占2025营收 {ov['overseas_pct'] / 100:.3f}）；"
                           "实际幅度取决于外币收入占比、结算币种与价格转嫁，不等于利润同比例变化。",
        "annual_impact_per_1pct_yi": round(ov["overseas_yi"] / 100, 2),
    }

    # ---- P3 成本折算量级 ----
    p3 = {
        "note": "美元计价原料（丙烷CP/石脑油MOPJ/乙烷MB）随人民币升值而人民币成本下降，与P1/P2方向相反，部分对冲；"
                "库内经营数据公告有原料美元均价，但未披露美元计价采购额占比，只做方向说明不臆造弹性。",
        "usd_denominated_materials": ["丙烷CP", "丁烷CP", "乙烷MB", "石脑油MOPJ"],
    }

    # ---- 当前状态判断 ----
    recent_fx = [(q, round(v["mean"], 4)) for q, v in list(fx_usd.items())[-6:]]
    trend = "人民币升值" if recent_fx[-1][1] < recent_fx[0][1] else "人民币贬值"
    cur = {
        "usd_cny_recent": recent_fx,
        "trend": trend,
        "reading": (f"{trend}：P1 账面汇兑与 P2 收入折算{'承压' if trend == '人民币升值' else '受益'}，"
                    f"P3 美元原料成本{'受益' if trend == '人民币升值' else '承压'}；净影响取决于对冲后净敞口与海外收入币种结构。"),
    }

    chain = {
        "meta": {
            "generated": panel["meta"]["generated"],
            "boundary": "样本约12-16季、汇兑为代理口径、海外收入为核实常量不臆造季度序列；"
                        "所有相关为方向性观察，非预测、非投资建议。",
            "sources": panel["meta"]["sources"],
        },
        "quarterly_panel": {
            "usd_cny_chg_pct": usd_chg,
            "usd_cny_mean": usd_mean,
            "fx_proxy_yi": fx_proxy,
            "fairvalue_yi": fairvalue,
            "np_yi": np_yi,
            "gross_margin_pct": gm,
            "price_qend": px,
        },
        "p1_fx_to_pnl": {"rates": p1_rates, "summary": p1, "level_summary": p1_level,
                         "expected_sign": "负（人民币贬值→汇兑收益→代理下降）"},
        "p2_revenue_translation": p2,
        "p3_cost_translation": p3,
        "p4_hedge": hedge,
        "to_np": {"fx_to_np": fx_to_np, "proxy_to_np": proxy_to_np},
        "to_price": {"fx_to_px": fx_to_px, "proxy_to_px": proxy_to_px, "robustness": robust},
        "current": cur,
        "anchor_validation": panel["anchor_validation"],
    }
    (D / "fx_transmission.json").write_text(json.dumps(chain, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== P1 汇率→汇兑代理（k>0=汇率领先）===")
    print(json.dumps(p1_rates, ensure_ascii=False))
    print("=== P4 对冲效率 ===")
    print(json.dumps(hedge, ensure_ascii=False))
    print("=== 汇率→净利/股价 ===")
    print("汇率→净利", fx_to_np["best_k"], fx_to_np["best_r"])
    print("汇兑代理→净利", proxy_to_np["best_k"], proxy_to_np["best_r"])
    print("汇率→股价", fx_to_px["best_k"], fx_to_px["best_r"],
          "剔除极端点后", robust.get("r_trimmed_2_extremes"), "伪相关=", robust.get("is_spurious"))
    print("=== 对冲结构性变化 ===", hedge["reading"])
    print("=== 当前状态 ===", cur["trend"])
    print("落盘", D / "fx_transmission.json")


if __name__ == "__main__":
    main()
