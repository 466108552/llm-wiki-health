#!/usr/bin/env python3
"""万华化学股价预测模型——2025基准预测2026 + 2026逐周滚动修正 + 基准对比。

模型设计（诚实版）：
  区间 = 当前价 × (1 + 状态漂移 ± z·σ·√N)
    - σ = 训练段周收益标准差（波动率锚定，避免伪精确）
    - 状态漂移 = 商品方向(comm_sign) 分组历史收益中位数 × 收缩系数
    - 商品方向 = 9类大宗商品九法+缠论得分均值符号（+/0/-）
  方向 = 商品方向分组历史上涨占比 > 50% → 涨，否则跌

🚨 无前视：每周只用截至该周的 rows 计算；训练段 2023-01~2025-12，验证段 2026。
🚨 诚实：区间宽度由波动率主导（13周约±14pp），状态只小幅偏移中心；
         商品反向信号跨年方向一致但强度波动，样本外88%部分来自"2026下跌年"编码。
🚨 守界：R1不荐股、非买卖建议；预测是方向性区间研究，不是操作指令。

输出：wiki/06-invest/04-meta/price-model/model-result.json
"""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
IN = BASE / "wiki/06-invest/04-meta/price-model/weekly-states.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/model-result.json"
Z = 1.0          # 区间 z（约68%正态覆盖）
SHRINK = 0.3     # 状态漂移收缩
COMM_KEYS = ["WTI原油", "布伦特原油", "天然气", "LPG", "纯碱", "乙二醇", "PX", "焦炭", "SC原油"]
HORIZONS = [4, 13, 26, 47]


def quantile(vals, p):
    v = sorted(vals)
    if not v:
        return None
    k = (len(v) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def comm_sign(r):
    scores = [r[k]["score"] for k in COMM_KEYS if r.get(k)]
    if not scores:
        return None
    v = sum(scores) / len(scores)
    return "+" if v > 0.3 else "-" if v < -0.3 else "0"


def main():
    D = json.loads(IN.read_text(encoding="utf-8"))
    rows = D["rows"]
    idx = {r["date"]: i for i, r in enumerate(rows)}
    train = [r for r in rows if r["date"] <= "2025-12-31"]
    valid = [r for r in rows if r["date"] >= "2026-01-01"]

    rets = [rows[i]["price"] / rows[i - 1]["price"] - 1
            for i in range(1, len(rows)) if rows[i]["date"] <= "2025-12-31"]
    sigma = statistics.stdev(rets)

    def fwd(r, n):
        i = idx[r["date"]]
        return rows[i + n]["price"] / r["price"] - 1 if i + n < len(rows) else None

    # 训练段：各商品方向分组的历史收益分布（按 horizon）
    group = {}
    for h in HORIZONS:
        group[h] = {}
        for r in train:
            cs = comm_sign(r)
            ret = fwd(r, h)
            if cs is None or ret is None:
                continue
            group[h].setdefault(cs, []).append(ret)

    def predict(r, h):
        cs = comm_sign(r)
        peers = group[h].get(cs, []) if cs else []
        drift = quantile(peers, 0.5) * SHRINK if len(peers) >= 5 else 0.0
        up_ratio = sum(1 for x in peers if x > 0) / len(peers) if peers else 0.5
        half = Z * sigma * math.sqrt(h)
        return {
            "comm_sign": cs, "peers_n": len(peers),
            "drift": round(drift, 4), "up_ratio": round(up_ratio, 3),
            "direction": "涨" if up_ratio > 0.5 else "跌",
            "lo_pct": round(drift - half, 4), "hi_pct": round(drift + half, 4),
            "mid_pct": round(drift, 4), "width_pp": round(2 * half * 100, 1),
        }

    # 2025-12-31 基准 → 2026 全年预测
    base = [r for r in rows if r["date"] == "2025-12-31"][0]
    base_price = base["price"]
    baseline = {}
    for h in HORIZONS:
        p = predict(base, h)
        p.update({
            "horizon": h,
            "center_yuan": round(base_price * (1 + p["mid_pct"]), 2),
            "lo_yuan": round(base_price * (1 + p["lo_pct"]), 2),
            "hi_yuan": round(base_price * (1 + p["hi_pct"]), 2),
        })
        baseline[h] = p

    actual_year_end = rows[-1]["price"]
    actual_2026 = {
        "start": base_price, "end": actual_year_end,
        "return_pct": round((actual_year_end / base_price - 1) * 100, 2),
        "min_weekly": min(r["price"] for r in valid),
        "max_weekly": max(r["price"] for r in valid),
    }

    # 2026 逐周滚动修正：每周用当周状态预测未来 h 周
    rolling = []
    for r in valid:
        rec = {"date": r["date"], "price": r["price"]}
        for h in [4, 13]:
            p = predict(r, h)
            act = fwd(r, h)
            rec[f"h{h}"] = {
                **p,
                "center_yuan": round(r["price"] * (1 + p["mid_pct"]), 2),
                "lo_yuan": round(r["price"] * (1 + p["lo_pct"]), 2),
                "hi_yuan": round(r["price"] * (1 + p["hi_pct"]), 2),
                "actual_pct": round(act * 100, 2) if act is not None else None,
                "hit": (p["lo_pct"] <= act <= p["hi_pct"]) if act is not None else None,
                "dir_ok": ((p["direction"] == "涨") == (act > 0)) if act is not None else None,
            }
        rolling.append(rec)

    # 评估：模型 vs 三个基准
    eval_ = {}
    for h in [4, 13]:
        sub = [r[f"h{h}"] for r in rolling if r[f"h{h}"]["actual_pct"] is not None]
        n = len(sub)
        hits = sum(1 for x in sub if x["hit"])
        dirs = sum(1 for x in sub if x["dir_ok"])
        # 基准1：波动率区间（无状态漂移）
        bh = sum(1 for x in sub if -Z * sigma * math.sqrt(h) <= x["actual_pct"] / 100 <= Z * sigma * math.sqrt(h))
        # 基准2：无条件方向（训练段整体上涨占比）
        allret = [fwd(r, h) for r in train if fwd(r, h) is not None]
        up0 = sum(1 for x in allret if x > 0) / len(allret)
        bdir = sum(1 for x in sub if (up0 > 0.5) == (x["actual_pct"] > 0))
        # 基准3：always up
        adir = sum(1 for x in sub if x["actual_pct"] > 0)
        eval_[h] = {
            "n": n, "hit": hits, "hit_pct": round(hits / n * 100, 1),
            "dir": dirs, "dir_pct": round(dirs / n * 100, 1),
            "bench_vol_hit": bh, "bench_vol_hit_pct": round(bh / n * 100, 1),
            "bench_uncond_dir": bdir, "bench_uncond_dir_pct": round(bdir / n * 100, 1),
            "bench_always_up": adir, "bench_always_up_pct": round(adir / n * 100, 1),
            "avg_width_pp": round(statistics.mean(x["width_pp"] for x in sub), 1),
            "train_up_ratio": round(up0, 3),
        }

    # 逐年分组稳定性（用于诚实标注信号机制）
    yearly = {}
    for yr in ["2023", "2024", "2025", "2026"]:
        sub = [r for r in rows if r["date"].startswith(yr)]
        yearly[yr] = {}
        for cs in ["+", "-", "0"]:
            re = [fwd(r, 13) for r in sub if comm_sign(r) == cs and fwd(r, 13) is not None]
            if re:
                yearly[yr][cs] = {
                    "n": len(re), "up_ratio": round(sum(1 for x in re if x > 0) / len(re), 3),
                    "median_pct": round(quantile(re, 0.5) * 100, 2),
                }

    meta = {
        "generated": "2026-12-03",
        "subject": "万华化学 600309 股价预测模型：2025基准→2026滚动修正",
        "method": ("区间=当前价×(1+状态漂移±z·σ·√N)；σ=训练段周收益std；"
                   "状态漂移=商品方向分组历史中位收益×收缩0.3；z=1.0；"
                   "商品方向=9类大宗商品九法+缠论得分均值符号"),
        "no_lookahead": "每周仅用截至该周数据；训练2023-01~2025-12，验证2026；分组统计只用训练段",
        "sigma_weekly_pct": round(sigma * 100, 2),
        "sigma_annual_pct": round(sigma * math.sqrt(52) * 100, 1),
        "boundary": ("🚨区间宽度由波动率主导（13周全宽约29pp、47周约55pp），状态仅小幅偏移中心；"
                     "商品反向信号跨年方向一致但强度波动，2026样本外高命中部分来自'2026下跌年'编码；"
                     "样本仅4年、2026剩最后1个月，非统计显著；"
                     "R1不荐股，非买卖建议，不构成任何操作指令。"),
        "z": Z, "shrink": SHRINK,
        "horizons": HORIZONS,
    }
    result = {
        "meta": meta, "baseline": baseline, "actual_2026": actual_2026,
        "rolling": rolling, "eval": eval_, "yearly": yearly,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"落盘 {OUT}")
    print(f"σ周={sigma*100:.2f}% 年化={sigma*math.sqrt(52)*100:.1f}%")
    for h, p in baseline.items():
        print(f"  2025末→未来{h}周: {p['center_yuan']}元 [{p['lo_yuan']},{p['hi_yuan']}] 商品{p['comm_sign']} 漂移{p['mid_pct']*100:+.1f}% n{p['peers_n']}")
    print(f"  2026实际: {base_price}→{actual_year_end} ({actual_2026['return_pct']:+.1f}%) 周区间{actual_2026['min_weekly']}~{actual_2026['max_weekly']}")
    for h, e in eval_.items():
        print(f"  h={h}: 命中{e['hit_pct']}%(宽{e['avg_width_pp']}pp) vs波动率基准{e['bench_vol_hit_pct']}% | 方向{e['dir_pct']}% vs无条件{e['bench_uncond_dir_pct']}%/alwaysUp{e['bench_always_up_pct']}%")


if __name__ == "__main__":
    main()
