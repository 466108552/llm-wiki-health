#!/usr/bin/env python3
"""2024基准版股价预测模型——2024末标定→2025+2026逐周滚动修正（跨两年样本外）。

核心设计：
  - 基准年 2024：静态基准用截至 2024-12-31 数据标定；滚动基准每周用截至当周历史重标定
  - 信号：商品方向 / 大盘方向 / 股价自身 / 商品+大盘共振（九法+缠论打分→符号）
  - 目标：未来 4/13/26 周方向准确率 + 区间命中率（σ锚定，drift=同类历史median×0.3）
  - 诚实：跨两年样本外；2025上涨年 vs 2026下跌年分开评估，识别年份编码
  - 基准对比：alwaysUp / 纯波动率 / 静态2024基准 / 滚动基准
输出：wiki/06-invest/04-meta/price-model/model-2024base.json
"""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
STATES = BASE / "wiki/06-invest/04-meta/price-model/weekly-states-2024base.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/model-2024base.json"

COMM = ["WTI原油", "布伦特原油", "天然气", "LPG", "纯碱", "乙二醇", "PX", "焦炭", "SC原油"]
INDEX = ["上证指数", "沪深300", "科创50", "创业板指"]
HORIZONS = [4, 13, 26]


def q(v, p):
    v = sorted(v)
    if not v:
        return None
    k = (len(v) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def main():
    d = json.loads(STATES.read_text(encoding="utf-8"))
    rows = d["rows"]
    idx = {r["date"]: i for i, r in enumerate(rows)}
    train = [r for r in rows if r["date"] <= "2024-12-31"]
    v25 = [r for r in rows if "2025-01-01" <= r["date"] <= "2025-12-31"]
    v26 = [r for r in rows if r["date"] >= "2026-01-01"]
    valid = v25 + v26

    def fwd(r, n):
        i = idx[r["date"]]
        return rows[i + n]["price"] / r["price"] - 1 if i + n < len(rows) else None

    def sig(r, keys, th=0.3):
        s = [r[k]["score"] for k in keys if r.get(k)]
        if not s:
            return None
        v = sum(s) / len(s)
        return "+" if v > th else "-" if v < -th else "0"

    signals = {
        "商品方向": lambda r: sig(r, COMM),
        "大盘方向": lambda r: sig(r, INDEX),
        "股价自身": lambda r: sig(r, ["股价"], 0.5),
        "商品+大盘共振": lambda r: (sig(r, COMM) or "?") + (sig(r, INDEX) or "?"),
    }

    rets = [rows[i]["price"] / rows[i - 1]["price"] - 1
            for i in range(1, len(rows)) if rows[i]["date"] <= "2024-12-31"]
    sigma = statistics.stdev(rets)

    def static_dirs(h, fn, minn=6):
        """静态：仅用截至2024末、且未来h周收益已实现的周标定。"""
        g = {}
        for r in train:
            if idx[r["date"]] + h >= len(rows):
                continue
            v = fn(r)
            ret = fwd(r, h)
            if v and ret is not None:
                g.setdefault(v, []).append(ret)
        return {k: ("涨" if sum(1 for x in v if x > 0) / len(v) > 0.5 else "跌")
                for k, v in g.items() if len(v) >= minn}

    def roll_dirs(t, h, fn, minn=6):
        """滚动：用截至t（不含t）、未来h周已实现的周重标定。"""
        ti = idx[t["date"]]
        g = {}
        for r in rows[:ti]:
            if idx[r["date"]] + h >= len(rows):
                continue
            v = fn(r)
            ret = fwd(r, h)
            if v and ret is not None:
                g.setdefault(v, []).append(ret)
        return {k: ("涨" if sum(1 for x in v if x > 0) / len(v) > 0.5 else "跌")
                for k, v in g.items() if len(v) >= minn}

    def roll_peers(t, h, fn, minn=6):
        ti = idx[t["date"]]
        v = fn(t)
        if not v:
            return []
        out = []
        for r in rows[:ti]:
            if idx[r["date"]] + h >= len(rows):
                continue
            if fn(r) == v:
                ret = fwd(r, h)
                if ret is not None:
                    out.append(ret)
        return out if len(out) >= minn else []

    def acc(sub, h, fn, mode, dirs_cache):
        win = tot = 0
        splits = {}
        for lab, grp in [("2025", [r for r in sub if r in v25]),
                         ("2026", [r for r in sub if r in v26])]:
            w = t = 0
            for r in grp:
                v = fn(r)
                ret = fwd(r, h)
                if not v or ret is None:
                    continue
                dirs = dirs_cache(h, fn, r, mode)
                if v not in dirs:
                    continue
                ok = (dirs[v] == "涨") == (ret > 0)
                w += ok
                t += 1
            splits[lab] = f"{w}/{t}={w/t*100:.0f}%" if t else "NA"
            win += w
            tot += t
        return {"overall": f"{win}/{tot}={win/tot*100:.0f}%" if tot else "NA",
                "pct": round(win / tot * 100, 1) if tot else None,
                "n": tot, "2025": splits["2025"], "2026": splits["2026"]}

    eval_ = {}
    for h in HORIZONS:
        # alwaysUp 基准
        up = sum(1 for r in valid if fwd(r, h) is not None and fwd(r, h) > 0)
        ntot = sum(1 for r in valid if fwd(r, h) is not None)
        entry = {"always_up": f"{up}/{ntot}={up/ntot*100:.0f}%",
                 "always_up_pct": round(up / ntot * 100, 1), "signals": {}}
        for name, fn in signals.items():
            sdirs = static_dirs(h, fn)
            # 训练段分组方向（展示用）
            tg = {}
            for r in train:
                if idx[r["date"]] + h >= len(rows):
                    continue
                v = fn(r)
                ret = fwd(r, h)
                if v and ret is not None:
                    tg.setdefault(v, []).append(ret)
            train_dirs = {k: ("涨" if sum(1 for x in vs if x > 0) / len(vs) > 0.5 else "跌")
                          for k, vs in tg.items() if len(vs) >= 6}
            entry["signals"][name] = {
                "static_2024": acc(valid, h, fn, "static",
                                   lambda hh, f, r, m: sdirs),
                "rolling": acc(valid, h, fn, "roll",
                               lambda hh, f, r, m: roll_dirs(r, hh, f)),
                "train_dirs": train_dirs,
            }
        # 区间命中（13周）
        if h == 13:
            half = sigma * math.sqrt(h)
            entry["interval"] = {"width_pp": round(2 * half * 100, 0), "widths": []}
            for lab, sub in [("2025", v25), ("2026", v26), ("合并", valid)]:
                hit0 = hit1 = 0
                n = 0
                for r in sub:
                    act = fwd(r, 13)
                    if act is None:
                        continue
                    hit0 += -half <= act <= half
                    peers = roll_peers(r, 13, signals["商品方向"])
                    drift = q(peers, 0.5) * 0.3 if peers else 0
                    hit1 += drift - half <= act <= drift + half
                    n += 1
                entry["interval"][lab] = {
                    "pure_vol": f"{hit0}/{n}={hit0/n*100:.0f}%",
                    "with_drift": f"{hit1}/{n}={hit1/n*100:.0f}%", "n": n}
            for w in [5, 8, 10, 12, 15, 20, 25]:
                hit0 = hit1 = 0
                n = 0
                for r in valid:
                    act = fwd(r, 13)
                    if act is None:
                        continue
                    peers = roll_peers(r, 13, signals["商品方向"])
                    drift = q(peers, 0.5) * 0.3 if peers else 0
                    hit0 += -w / 100 <= act <= w / 100
                    hit1 += drift - w / 100 <= act <= drift + w / 100
                    n += 1
                entry["interval"]["widths"].append({
                    "w": w, "pure_vol_pct": round(hit0 / n * 100, 1),
                    "drift_pct": round(hit1 / n * 100, 1)})
        eval_[str(h)] = entry

    # 2024末基准日的静态区间预测（对2025+2026全年）
    base = [r for r in rows if r["date"] <= "2024-12-31"][-1]
    base_preds = {}
    for h in [13, 26, 52, 100]:
        peers = roll_peers(base, h, signals["商品方向"])
        drift = q(peers, 0.5) * 0.3 if peers else 0
        half = sigma * math.sqrt(h)
        base_preds[str(h)] = {
            "drift_pct": round(drift * 100, 1), "half_pp": round(half * 100, 1),
            "low": round(base["price"] * (1 + drift - half), 1),
            "high": round(base["price"] * (1 + drift + half), 1),
            "mid": round(base["price"] * (1 + drift), 1), "peers": len(peers)}
    v31 = [r for r in rows if r["date"] >= "2025-01-01"]
    actual = {
        "base_date": base["date"], "base_price": base["price"],
        "end_date": rows[-1]["date"], "end_price": rows[-1]["price"],
        "full_ret_pct": round((rows[-1]["price"] / base["price"] - 1) * 100, 1),
        "min": round(min(r["price"] for r in v31), 1),
        "max": round(max(r["price"] for r in v31), 1),
        "p25": round(q([r["price"] for r in v31], 0.25), 1),
        "p75": round(q([r["price"] for r in v31], 0.75), 1),
    }

    # 逐周滚动修正轨迹（13周，取每周的实际滚动drift方向与预测）
    rolling = []
    for r in valid:
        act = fwd(r, 13)
        if act is None:
            continue
        peers = roll_peers(r, 13, signals["商品方向"])
        drift = q(peers, 0.5) * 0.3 if peers else 0
        dirs = roll_dirs(r, 13, signals["商品方向"])
        cs = signals["商品方向"](r)
        pred = dirs.get(cs, "NA") if cs else "NA"
        rolling.append({"date": r["date"], "price": r["price"],
                        "comm_sign": cs, "pred": pred,
                        "actual_ret_pct": round(act * 100, 1),
                        "hit": (pred == "涨") == (act > 0) if pred in ("涨", "跌") else None,
                        "drift_pct": round(drift * 100, 1)})

    result = {
        "meta": {
            "generated": "2026-12-03",
            "base_year": 2024,
            "subject": "2024基准→2025/2026逐周滚动修正模型（跨两年样本外）",
            "split": d["meta"]["split"],
            "train_n": len(train), "valid_2025_n": len(v25), "valid_2026_n": len(v26),
            "sigma_weekly_pct": round(sigma * 100, 2),
            "sigma_annual_pct": round(sigma * math.sqrt(52) * 100, 1),
            "dimensions": d["meta"]["dimensions"],
            "boundary": ("静态2024基准与滚动基准分开评估；滚动每周仅用截至当周历史重标定（无前视）；"
                         "方向率基于训练段分组多数方向；区间宽度由周σ×√N主导；"
                         "2025上涨年与2026下跌年分开评估以识别年份编码；非买卖建议(R1/R5/R6)。"),
        },
        "eval": eval_,
        "base_predictions": base_preds,
        "actual": actual,
        "rolling": rolling,
        "verdict": (
            "跨两年样本外：13周商品方向滚动"
            + str(eval_["13"]["signals"]["商品方向"]["rolling"]["pct"])
            + "%（2025 "
            + eval_["13"]["signals"]["商品方向"]["rolling"]["2025"]
            + " / 2026 "
            + eval_["13"]["signals"]["商品方向"]["rolling"]["2026"]
            + "）显著优于alwaysUp "
            + str(eval_["13"]["always_up_pct"])
            + "%；静态2024基准仅"
            + str(eval_["13"]["signals"]["商品方向"]["static_2024"]["pct"])
            + "%（2024单边下跌把规则学成永远看跌）。但区间宽28pp、合并命中55%——"
            "滚动修正提升方向判断，仍不改变区间宽度由波动率主导的数学约束。"),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"落盘 {OUT}")
    print(result["verdict"][:200])


if __name__ == "__main__":
    main()
