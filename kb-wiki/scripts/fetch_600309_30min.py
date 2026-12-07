#!/usr/bin/env python3
"""抓 600309 的 30 分钟K线（新浪 getKLineData scale=30，datalen 上限约 5000 根）。

数据可得性（2026-12-03 实测）：
  - 新浪 scale=30 datalen=5000 → 5000 根，2024-05-09 15:00 ~ 2026-12-03 15:00，626 个交易日
  - 新浪 datalen>5000 仍只回 5001 根（服务器上限）
  - 腾讯 ifzq m30 → 仅 320 根（约 40 天）；东财 push2his klt=30 → 仅 256 根
  → 30 分钟历史深度天花板约 2.5 年，无法覆盖 2012 起的日线全周期。
不复权（新浪口径）；与日线 raw 同源，可直接对齐 d_sup。
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
META = BASE / "wiki/06-invest/04-meta/price-model"
OUT = META / "600309-30min-raw.json"
URL = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
       "CN_MarketData.getKLineData?symbol=sh600309&scale=30&ma=no&datalen=5000")


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    rows = json.loads(urllib.request.urlopen(req, timeout=60).read().decode())
    bars = [{"t": r["day"], "d": r["day"][:10], "hm": r["day"][11:16],
             "open": float(r["open"]), "high": float(r["high"]), "low": float(r["low"]),
             "close": float(r["close"]), "volume": float(r["volume"])} for r in rows]
    bars.sort(key=lambda x: x["t"])
    days = sorted({b["d"] for b in bars})
    out = {"meta": {"symbol": "600309", "scale": 30, "source": "新浪 getKLineData scale=30 datalen=5000",
                    "n": len(bars), "first": bars[0]["t"], "last": bars[-1]["t"],
                    "days": len(days), "bars_per_day": round(len(bars) / len(days), 2),
                    "adjusted": False, "fetched": "2026-12-03"},
           "rows": bars}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"written {OUT}  n={len(bars)}  {bars[0]['t']} → {bars[-1]['t']}  days={len(days)}")


if __name__ == "__main__":
    main()
