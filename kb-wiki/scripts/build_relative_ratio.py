#!/usr/bin/env python3
"""相对强弱比率偏离分析（PL-RELRATIO-001）

研究问题：个股/大盘、个股/板块的比率关系，差异过大时
「要么出问题了，要么会被修正」——到底哪种更常见，有无规律。

方法：
  1. spread = log(个股净值) - log(基准净值)，起点归一（都用 hfq 后复权）
  2. dev = (spread - MA_W(spread)) / std_W(spread)  —— 去趋势偏离（关键！）
     🚨 不能用 spread 绝对水平判回归：长期趋势会污染，得出假"延续"结论
  3. 事件去重：首次穿越 ±thr、与上次间隔≥cooldown 根，避免连续重复样本高估回归率
  4. 归宿三分：反转修正 / 趋势放缓(回区间) / 延续强化
  5. 随机对照：等数量随机日的反向率，判断"反向修正"是否真有优势

基准：大盘 000001（日线）；板块 pt01801034 化学制品 / pt01850339 其他化学制品（周线）

边界：纯历史描述性统计，非买卖建议 R1/R5/R6；单标的样本内。
"""
import argparse
import datetime
import json
import math
import pathlib
import random
import statistics as st

ROOT = pathlib.Path(__file__).resolve().parent.parent
META = ROOT / "wiki" / "06-invest" / "04-meta"
OUT = META / "opening-behavior" / "relative-ratio-analysis.json"
W_DAY = 250          # 日线滚动窗（1年）
W_WEEK = 52          # 周线滚动窗（1年）
THR = 2.0            # 极端偏离阈值
COOL_DAY = 60        # 日线事件间隔
COOL_WEEK = 12       # 周线事件间隔


def load(path):
    return json.loads(pathlib.Path(path).read_text())


def iso_week(date_str):
    d = datetime.date.fromisoformat(date_str)
    y, w, _ = d.isocalendar()
    return f"{y}W{w:02d}"


def dev_series(spread, window):
    """去趋势偏离 dev = (spread - MA_W) / std_W(spread)。"""
    out = [None] * len(spread)
    for i in range(window, len(spread)):
        w = spread[i - window:i]
        sd = st.pstdev(w)
        if sd > 0:
            out[i] = (spread[i] - st.mean(w)) / sd
    return out


def extract_events(dev, keys, thr, cooldown):
    """首次穿越 ±thr 且间隔≥cooldown 的事件索引。"""
    ev, last = [], -9999
    for i in range(1, len(keys)):
        if dev[i] is None or dev[i - 1] is None:
            continue
        if abs(dev[i]) > thr and abs(dev[i - 1]) <= thr and i - last >= cooldown:
            ev.append(i)
            last = i
    return ev


def classify(dev_val, dev_future, thr):
    """归宿三分：反转修正 / 趋势放缓(回区间) / 延续强化。"""
    sign = 1 if dev_val > 0 else -1
    if dev_future * sign < 0:
        return "反转修正"
    if abs(dev_future) < thr:
        return "趋势放缓"
    return "延续强化"


def fate_stats(ev, dev, spread, keys, horizons, thr):
    out = {}
    for h in horizons:
        rows = []
        for i in ev:
            if i + h >= len(keys) or dev[i] is None or dev[i + h] is None:
                continue
            d0, d1 = dev[i], dev[i + h]
            rows.append({
                "date": keys[i],
                "dir": "超买" if d0 > 0 else "超卖",
                "dev0": round(d0, 2),
                "dev1": round(d1, 2),
                "spread_chg": round(spread[i + h] - spread[i], 4),
                "fate": classify(d0, d1, thr),
            })
        cnt = {k: sum(1 for r in rows if r["fate"] == k) for k in ("反转修正", "趋势放缓", "延续强化")}
        n = len(rows)
        out[str(h)] = {
            "n": n,
            "counts": cnt,
            "pct": {k: round(v / n * 100, 1) if n else None for k, v in cnt.items()},
            "avg_spread_chg": round(st.mean(r["spread_chg"] for r in rows), 4) if rows else None,
            "by_dir": {
                lab: {
                    "n": sum(1 for r in rows if r["dir"] == lab),
                    "avg_spread_chg": round(st.mean(r["spread_chg"] for r in rows if r["dir"] == lab), 4)
                    if any(r["dir"] == lab for r in rows) else None,
                }
                for lab in ("超买", "超卖")
            },
            "cases": rows,
        }
    return out


def random_control(dev, keys, n_ev, horizons, seed=42, trials=200):
    """随机对照：等数量随机日的反向率分布。"""
    random.seed(seed)
    out = {}
    for h in horizons:
        rates = []
        pool = [i for i in range(len(keys) - h) if dev[i] is not None and dev[i + h] is not None]
        for _ in range(trials):
            samp = random.sample(pool, min(n_ev, len(pool)))
            rates.append(sum(1 for i in samp if dev[i] * dev[i + h] < 0) / len(samp))
        rates.sort()
        out[str(h)] = {
            "mean_pct": round(st.mean(rates) * 100, 1),
            "p05_pct": round(rates[int(0.05 * trials)] * 100, 1),
            "p95_pct": round(rates[int(0.95 * trials)] * 100, 1),
        }
    return out


def analyze_daily(sym, bench, horizons):
    s = load(META / "price-model" / f"{sym}-daily-2010-hfq.json")["rows"]
    m = load(META / "price-model" / f"{bench}-daily-2010-hfq.json")["rows"]
    sm = {r["date"]: r["close"] for r in s}
    mm = {r["date"]: r["close"] for r in m}
    keys = sorted(set(sm) & set(mm))
    s0, m0 = sm[keys[0]], mm[keys[0]]
    spread = [math.log(sm[d] / s0) - math.log(mm[d] / m0) for d in keys]
    dev = dev_series(spread, W_DAY)
    ev = extract_events(dev, keys, THR, COOL_DAY)
    return {
        "symbol": sym,
        "benchmark": bench,
        "freq": "day",
        "window": W_DAY,
        "n_bars": len(keys),
        "range": [keys[0], keys[-1]],
        "n_events": len(ev),
        "n_overbought": sum(1 for i in ev if dev[i] > 0),
        "n_oversold": sum(1 for i in ev if dev[i] < 0),
        "fate": fate_stats(ev, dev, spread, keys, horizons, THR),
        "random_control": random_control(dev, keys, len(ev), horizons),
        "last_dev": round(dev[-1], 2) if dev[-1] is not None else None,
        "last_spread": round(spread[-1], 3),
    }


def analyze_weekly(sym, sector_code, sector_name, horizons):
    s = load(META / "price-model" / f"{sym}-daily-2010-hfq.json")["rows"]
    sm = {r["date"]: r["close"] for r in s}
    sw = {}
    for d, c in sorted(sm.items()):
        sw[iso_week(d)] = c
    bars = load(META / "quotes" / "sector-week" / "all-week.json")[sector_code]
    sec = {iso_week(r["date"]): r["last"] for r in sorted(bars, key=lambda r: r["date"])}
    keys = sorted(k for k in (set(sw) & set(sec)) if k >= "2015W15")
    s0, b0 = sw[keys[0]], sec[keys[0]]
    spread = [math.log(sw[k] / s0) - math.log(sec[k] / b0) for k in keys]
    dev = dev_series(spread, W_WEEK)
    ev = extract_events(dev, keys, THR, COOL_WEEK)
    return {
        "symbol": sym,
        "benchmark": sector_code,
        "benchmark_name": sector_name,
        "freq": "week",
        "window": W_WEEK,
        "n_bars": len(keys),
        "range": [keys[0], keys[-1]],
        "n_events": len(ev),
        "n_overbought": sum(1 for i in ev if dev[i] > 0),
        "n_oversold": sum(1 for i in ev if dev[i] < 0),
        "fate": fate_stats(ev, dev, spread, keys, horizons, THR),
        "random_control": random_control(dev, keys, len(ev), horizons),
        "last_dev": round(dev[-1], 2) if dev[-1] is not None else None,
        "last_spread": round(spread[-1], 3),
    }


def naive_check(sym, bench):
    """对照：用 spread 绝对水平（含长期趋势）判回归——展示为何是陷阱。"""
    s = load(META / "price-model" / f"{sym}-daily-2010-hfq.json")["rows"]
    m = load(META / "price-model" / f"{bench}-daily-2010-hfq.json")["rows"]
    sm = {r["date"]: r["close"] for r in s}
    mm = {r["date"]: r["close"] for r in m}
    keys = sorted(set(sm) & set(mm))
    s0, m0 = sm[keys[0]], mm[keys[0]]
    spread = [math.log(sm[d] / s0) - math.log(mm[d] / m0) for d in keys]
    z = dev_series(spread, W_DAY)
    out = {}
    for h in (20, 60, 120):
        hi = [spread[i + h] - spread[i] for i in range(W_DAY, len(keys) - h) if z[i] and z[i] > THR]
        lo = [spread[i + h] - spread[i] for i in range(W_DAY, len(keys) - h) if z[i] and z[i] < -THR]
        out[str(h)] = {
            "overbought_n": len(hi),
            "overbought_reverse_pct": round(sum(1 for x in hi if x < 0) / len(hi) * 100, 1) if hi else None,
            "overbought_avg_chg": round(st.mean(hi), 4) if hi else None,
            "oversold_n": len(lo),
            "oversold_reverse_pct": round(sum(1 for x in lo if x > 0) / len(lo) * 100, 1) if lo else None,
            "oversold_avg_chg": round(st.mean(lo), 4) if lo else None,
        }
    return {"note": "spread 含长期上升趋势，绝对水平判回归会被污染，得出假'延续'结论", "result": out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="600309")
    ap.add_argument("--bench", default="000001")
    a = ap.parse_args()
    sym, bench = a.symbol, a.bench

    payload = {
        "meta": {
            "method": "PL-RELRATIO-001 相对强弱比率偏离分析",
            "built_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "data": "hfq 后复权；板块周线来自 westock MCP data_kline 分段合并600根",
            "thr": THR,
            "fate_def": "反转修正=dev反向穿越0；趋势放缓=|dev|回落到阈值内但同号；延续强化=|dev|仍在阈值外且同号",
        },
        "daily_stock_vs_market": analyze_daily(sym, bench, (20, 60, 120, 250)),
        "weekly_stock_vs_sector_sw2": analyze_weekly(sym, "pt01801034", "化学制品", (4, 12, 26)),
        "weekly_stock_vs_sector_sw3": analyze_weekly(sym, "pt01850339", "其他化学制品", (4, 12, 26)),
        "naive_absolute_spread_trap": naive_check(sym, bench),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"已写入 {OUT.relative_to(ROOT)}")
    for key in ("daily_stock_vs_market", "weekly_stock_vs_sector_sw2", "weekly_stock_vs_sector_sw3"):
        r = payload[key]
        print(f"\n=== {key} ({r['benchmark']}) ===")
        print(f"  样本 {r['n_bars']} 根 {r['range'][0]}~{r['range'][1]}，事件 {r['n_events']}（超买{r['n_overbought']}/超卖{r['n_oversold']}）")
        for h, f in r["fate"].items():
            p = f["pct"]
            rc = r["random_control"][h]
            print(f"  h={h:>3}: 反转{p['反转修正']:>5}% 放缓{p['趋势放缓']:>5}% 延续{p['延续强化']:>5}% "
                  f"(n={f['n']:>2}) | 随机反向对照{rc['mean_pct']}% ±{rc['p05_pct']}~{rc['p95_pct']}%")


if __name__ == "__main__":
    main()
