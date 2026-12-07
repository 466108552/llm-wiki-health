#!/usr/bin/env python3
"""
probe_intraday_live.py — 盘中指定时点抓盘，验证「极值是否已在指定时刻出现」

用户口径（2026-12-07）：明天 12-08 的 10:00 与 14:30 各抓一次 600309，
记录当时日内最高/最低价出现在哪个 5min 桶、是否已创全天极值、与分布统计对照。

判据（写死，禁改后沿用旧结论）：
  - 取数：复用 fetch_quotes.fetch_m5('1.600309')（东财 push2 klt=5 fqt=1，48 根/日）
  - 当日 = 5min 序列末根所属交易日；截止 = 用户指定时点向下对齐的 5min 桶
  - 「已出极值」= 截止前的最高价 >= 全天最高（同一集合，盘中未来不可能更高）
    ⇒ 盘中口径下这个判断恒真，真正有意义的是「极值落在哪个桶 + 距截止多远」
  - 对照分布：09:35 首根高/低各约 29%/30%；15:00 最低价 8.77%（本库 4358 股票日）
  - 🚨 盘中未收盘：截止后的 K 线不存在，「是否守住」需等收盘回填，禁提前下结论
  - 🚨 单次单标的是事件观察，不是分布统计；禁拿一次命中/未命中否定 29% 概率
  - 非买卖建议（R1/R5/R6）

用法：
  python3 scripts/probe_intraday_live.py 600309 --time 10:00
  python3 scripts/probe_intraday_live.py 600309 --time 14:30

输出：04-meta/intraday-extreme/live-check-{code}-{YYYYMMDD}-{HHMM}.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime

KB_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KB_ROOT, "scripts"))

from fetch_quotes import fetch_m5  # noqa: E402

OUT_DIR = os.path.join(KB_ROOT, "wiki/06-invest/04-meta/intraday-extreme")


def secid_for(code: str) -> str:
    # 与 fetch_quotes 一致：6/9 开头沪市(1)，其余深市(0)；9=北交所需特判但本次不涉及
    prefix = "1" if code[0] in "69" else "0"
    return f"{prefix}.{code}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code", help="6 位代码，本次 600309")
    ap.add_argument("--time", required=True, help="检查时点 HH:MM，如 10:00 / 14:30")
    args = ap.parse_args()

    hh, mm = args.time.split(":")
    cut = f"{int(hh):02d}:{int(mm):02d}"
    rows = fetch_m5(secid_for(args.code))
    if not rows:
        print("错误：5min 取数为空")
        sys.exit(1)

    # fetch_m5 的字段是 dt（'YYYY-MM-DD HH:MM'），不是 date
    day = rows[-1]["dt"][:10]
    today = [r for r in rows if r["dt"][:10] == day]
    if not today:
        print("错误：末根日期解析失败")
        sys.exit(1)

    # 截止桶：时点向下对齐（10:00 → 末根标签 '10:00'；09:58 → '09:55'）
    def label(r):
        t = r["dt"][11:16] if "dt" in r else r.get("time", "")
        return t

    upto = [r for r in today if label(r) <= cut]
    if not upto:
        print(f"错误：{cut} 之前无当日 5min 数据（可能未开盘或取数延迟）")
        sys.exit(1)

    hi_bar = max(upto, key=lambda r: r["high"])
    lo_bar = min(upto, key=lambda r: r["low"])
    first = upto[0]
    last = upto[-1]
    full_day = len(today) == 48

    out = {
        "meta": {
            "question": "指定时点抓盘验证极值出现时刻",
            "code": args.code,
            "check_time": cut,
            "trade_date": day,
            "data": "东财 push2 klt=5 fqt=1（fetch_quotes.fetch_m5）",
            "boundary": "盘中未收盘；截止后极值未知；单次单标的事件观察非分布统计；非买卖建议 R1/R5/R6",
            "captured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        },
        "upto": {
            "bars": len(upto),
            "first_bar": label(first),
            "last_bar": label(last),
            "open": first["open"],
            "high": max(r["high"] for r in upto),
            "low": min(r["low"] for r in upto),
            "high_at": label(hi_bar),
            "low_at": label(lo_bar),
            "high_bar_ohlc": [hi_bar["open"], hi_bar["close"], hi_bar["high"], hi_bar["low"]],
            "low_bar_ohlc": [lo_bar["open"], lo_bar["close"], lo_bar["high"], lo_bar["low"]],
            "last_close": last["close"],
            "full_day_48_bars": full_day,
        },
        "compare": {
            "baseline_highest_bucket": "09:35 (29.03%)",
            "baseline_lowest_bucket": "09:35 (30.13%) + 15:00 (8.77%)",
            "high_at_first_bar": label(hi_bar) == "09:35",
            "low_at_first_bar": label(lo_bar) == "09:35",
            "low_in_tail": label(lo_bar) >= "14:15",
            "interpretation": "事件观察：本次极值桶与基线高概率桶是否一致；单次不构成对 29%/30% 概率的证伪或确认",
        },
    }

    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(
        OUT_DIR,
        f"live-check-{args.code}-{day.replace('-', '')}-{cut.replace(':', '')}.json",
    )
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    u = out["upto"]
    print(f"{args.code} {day} 截止 {cut}：{u['bars']} 根")
    print(f"  日内最高 {u['high']} @ {u['high_at']}（首根={out['compare']['high_at_first_bar']}）")
    print(f"  日内最低 {u['low']} @ {u['low_at']}（首根={out['compare']['low_at_first_bar']} / 尾盘={out['compare']['low_in_tail']}）")
    print(f"  最新收 {u['last_close']}  全天48根={full_day}")
    print(f"→ {path}")


if __name__ == "__main__":
    main()
