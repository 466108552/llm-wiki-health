#!/usr/bin/env python3
"""把 1周/13周 与 4周/13周 画成"缠论单线段"视图的数据层。

构图（用户口径）：
  - 一根线段 = 一个执行窗口(h周)：起点收盘 → 终点收盘连成"一笔"。
  - 线段上下端 = 窗口内真实波动极点：max(high) 顶 / min(low) 底（缠论笔端点取极值）。
  - 中间两个数 = 该组合的预测区间上下界（基准收盘 × (1±半宽), 半宽=σ√h）。
  - 效果 = 看区间上下界能否框住线段的两极（顶/底极点是否落在区间内）。

数据源：新浪周K(scale=1200) 真实 open/high/low/close，与库内 close 校验。
σ 取截至2024-12-31周收益std（与模型一致）。非买卖建议(R1/R5/R6)。
"""
from __future__ import annotations

import json
import math
import statistics
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
STATES = BASE / "wiki/06-invest/04-meta/price-model/weekly-states-2024base.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/chan-segment-view.json"


def fetch_weekly():
    u = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
         "CN_MarketData.getKLineData?symbol=sh600309&scale=1200&ma=no&datalen=60")
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0",
                                             "Referer": "https://finance.sina.com.cn/"})
    raw = json.loads(urllib.request.urlopen(req, timeout=20).read().decode())
    return [{"date": b["day"], "open": float(b["open"]), "high": float(b["high"]),
             "low": float(b["low"]), "close": float(b["close"])} for b in raw]


def main():
    d = json.loads(STATES.read_text(encoding="utf-8"))
    rows = d["rows"]
    bars = fetch_weekly()
    # 用 date 对齐 close 校验
    cmap = {r["date"][:10]: r["price"] for r in rows}
    chk = [(b["date"], b["close"], cmap[b["date"]]) for b in bars if b["date"] in cmap]
    max_diff = max((abs(a - c) for _, a, c in chk), default=9)
    # σ（截至2024，用库内长序列）
    rets = [rows[i]["price"] / rows[i - 1]["price"] - 1
            for i in range(1, len(rows)) if rows[i]["date"] <= "2024-12-31"]
    sigma = statistics.stdev(rets)

    # 取最近样本外窗口(2025+2026)，按 h 分块不重叠取样
    segs = {}
    for h in [1, 4]:
        half = sigma * math.sqrt(h)
        out = []
        # 从 bars 中筛 2025-01-01 起，按 h 不重叠切段
        sub = [b for b in bars if b["date"] >= "2025-01-01"]
        for i in range(0, len(sub) - h + 1, h):
            win = sub[i:i + h]
            base = win[0]["open"] if h > 1 else win[0]["close"]
            # 预测区间以窗口起点收盘为基准（更贴近实盘"此刻"）
            base = win[0]["close"]
            lo_band = base * (1 - half)
            hi_band = base * (1 + half)
            hi_pole = max(b["high"] for b in win)
            lo_pole = min(b["low"] for b in win)
            end_close = win[-1]["close"]
            out.append({
                "start": win[0]["date"], "end": win[-1]["date"],
                "base": round(base, 2),
                "end_close": round(end_close, 2),
                "band_lo": round(lo_band, 2), "band_hi": round(hi_band, 2),
                "pole_hi": round(hi_pole, 2), "pole_lo": round(lo_pole, 2),
                "pole_hi_in": lo_band <= hi_pole <= hi_band,
                "pole_lo_in": lo_band <= lo_pole <= hi_band,
                "both_poles_in": lo_band <= hi_pole <= hi_band and lo_band <= lo_pole <= hi_band,
                "seg_dir": "涨" if end_close > base else "跌",
            })
        nb = sum(1 for x in out if x["both_poles_in"])
        nh = sum(1 for x in out if x["pole_hi_in"])
        nl = sum(1 for x in out if x["pole_lo_in"])
        segs[str(h)] = {
            "half_pct": round(half * 100, 2),
            "band_width_pp": round(2 * half * 100, 1),
            "n_seg": len(out),
            "both_poles_in": f"{nb}/{len(out)}={nb/len(out)*100:.1f}%" if out else "NA",
            "top_pole_in": f"{nh}/{len(out)}={nh/len(out)*100:.1f}%" if out else "NA",
            "bottom_pole_in": f"{nl}/{len(out)}={nl/len(out)*100:.1f}%" if out else "NA",
            "segments": out,
        }

    result = {
        "meta": {
            "generated": "2026-12-03", "base_year": 2024,
            "subject": "1周/13周 vs 4周/13周——缠论单线段视图（区间数字 vs 波动极点）",
            "sigma_weekly_pct": round(sigma * 100, 2),
            "close_check_max_diff": round(max_diff, 4),
            "close_check_n": len(chk),
            "boundary": ("线段=执行窗口起点收盘→终点收盘一笔；上下极=窗口内真实max(high)/min(low)；"
                         "中间两数=预测区间上下界(基准×(1±σ√h))；效果=区间框住双极的比例；"
                         "只画结构事实不判缠论买卖点；非买卖建议(R1/R5/R6)。"),
        },
        "views": segs,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"落盘 {OUT}")
    print("close校验: n=", len(chk), " max_diff=", round(max_diff, 4))
    for h in ["1", "4"]:
        v = segs[h]
        print(f"\n{h}周执行/13周信号: 半宽±{v['half_pct']}pp 区间宽{v['band_width_pp']}pp "
              f"线段数{v['n_seg']}")
        print(f"  双极全框住 {v['both_poles_in']} | 顶极 {v['top_pole_in']} | 底极 {v['bottom_pole_in']}")
        for s in v["segments"][:5]:
            print(f"   {s['start']}~{s['end']} 基准{s['base']} 区间[{s['band_lo']},{s['band_hi']}] "
                  f"极点[{s['pole_lo']},{s['pole_hi']}] 双极{'✓' if s['both_poles_in'] else '✗'}")


if __name__ == "__main__":
    main()
