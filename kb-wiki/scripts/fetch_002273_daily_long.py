#!/usr/bin/env python3
"""拉 002273 水晶光电 2010 年起的长周期日K（新浪不复权 raw + 腾讯 qfq/hfq）。

与 fetch_600369_daily_long.py 完全同口径，仅 symbol 换成 sz002273（深市）：
- raw：新浪 getKLineData scale=240 datalen=5000，截取 >=2010-01-01
- qfq/hfq：腾讯 fqkline/get，按 2 年分段抓取后合并去重
- 日期集合以 raw 为准；hfq/qfq 只保留 raw 中存在的交易日；价格 round(x, 2)
- 收益主口径用 hfq 后复权（含分红，正价）；qfq 只做结构对照，负价段不做分母
"""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
META = BASE / "wiki/06-invest/04-meta/price-model"
START = "2010-01-01"
END = "2026-12-04"
SYMBOL = "sz002273"
CODE = "002273"
SINA = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        f"CN_MarketData.getKLineData?symbol={SYMBOL}&scale=240&ma=no&datalen=5000")
TX = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"


def get(url, referer="https://finance.sina.com.cn/", retry=3):
    last = None
    for k in range(retry):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": referer})
            return urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "ignore")
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (k + 1))
    raise RuntimeError(f"fetch failed {url[:90]}: {last}")


def fetch_raw():
    rows = json.loads(get(SINA))
    out = []
    for d in rows:
        day = d["day"][:10]
        if day < START or day > END:
            continue
        out.append({"date": day, "open": round(float(d["open"]), 2),
                    "high": round(float(d["high"]), 2), "low": round(float(d["low"]), 2),
                    "close": round(float(d["close"]), 2), "volume": round(float(d["volume"]), 2)})
    out.sort(key=lambda r: r["date"])
    return dedup(out)


def fetch_adj(kind):
    """kind = qfq | hfq，按 2 年分段抓，返回 {date: row}。"""
    out = {}
    years = list(range(2010, 2027, 2))
    for y0 in years:
        y1 = min(y0 + 1, 2026)
        s, e = f"{y0}-01-01", f"{y1}-12-31"
        if y0 == 2010:
            s = START
        if y1 == 2026:
            e = END
        url = f"{TX}?param={SYMBOL},day,{s},{e},700,{kind}"
        data = json.loads(get(url, "https://gu.qq.com/"))
        node = data.get("data", {}).get(SYMBOL, {}) if isinstance(data.get("data"), dict) else {}
        arr = node.get(f"{kind}day") or node.get("day") or []
        if not arr:
            raise RuntimeError(f"empty {kind} segment {s}~{e}: code={data.get('code')} msg={data.get('msg')}")
        for r in arr:
            d = r[0][:10]
            if d < START or d > END:
                continue
            out[d] = {"date": d, "open": round(float(r[1]), 2), "close": round(float(r[2]), 2),
                      "high": round(float(r[3]), 2), "low": round(float(r[4]), 2),
                      "volume": round(float(r[5]), 2)}
        print(f"  {kind} {s}~{e}: {len(arr)} rows, cumulative {len(out)}")
        time.sleep(0.4)
    return out


def dedup(rows):
    seen, out = set(), []
    for r in rows:
        if r["date"] not in seen:
            seen.add(r["date"])
            out.append(r)
    return out


def main():
    print("fetching sina raw ...")
    raw = fetch_raw()
    dates = {b["date"] for b in raw}
    print(f"raw {len(raw)} rows {raw[0]['date']} ~ {raw[-1]['date']}")
    print("fetching tencent qfq / hfq ...")
    qfq, hfq = fetch_adj("qfq"), fetch_adj("hfq")
    q_rows = [qfq[d] for d in sorted(dates) if d in qfq]
    h_rows = [hfq[d] for d in sorted(dates) if d in hfq]
    print(f"aligned qfq {len(q_rows)} / hfq {len(h_rows)}")

    files = {
        f"{CODE}-daily-2010-raw.json": (raw, "新浪财经 getKLineData scale=240 datalen=5000，不复权 OHLCV，截取 2010 起"),
        f"{CODE}-daily-2010-qfq.json": (q_rows, "腾讯 fqkline qfq 前复权日K（2年分段合并，按 raw 日期对齐）；负价段不可做收益率分母"),
        f"{CODE}-daily-2010-hfq.json": (h_rows, "腾讯 fqkline hfq 后复权日K（2年分段合并，按 raw 日期对齐）；正价含分红，用于长周期收益率"),
    }
    for name, (rows, src) in files.items():
        meta = {"source": src, "symbol": SYMBOL, "n": len(rows),
                "first": rows[0]["date"], "last": rows[-1]["date"],
                "generated": "2026-12-05", "note": "长周期滚动压制线/支撑线回测专用；价格 round 2 位"}
        path = META / name
        path.write_text(json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
        print("written:", path)


if __name__ == "__main__":
    main()
