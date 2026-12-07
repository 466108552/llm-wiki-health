#!/usr/bin/env python3
"""拉 600309 全量日线 OHLCV（新浪 scale=240），供趋势线突破/转择点分析。
- 独立数据源，落在 04-meta/price-model/600309-daily-full.json
- 带 2023 预置期：算 swing high 与成交量均线需要 t 之前的数据
- 无前视：所有判定只用当日及之前数据
"""
import json
import pathlib
import time
import urllib.request

OUT = pathlib.Path("wiki/06-invest/04-meta/price-model/600309-daily-full.json")
URL = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
       "CN_MarketData.getKLineData?symbol=sh600309&scale=240&ma=no&datalen={n}")


def fetch(n=900, retry=3):
    u = URL.format(n=n)
    req = urllib.request.Request(u, headers={
        "User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"})
    last = None
    for k in range(retry):
        try:
            raw = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore")
            data = json.loads(raw)
            if not isinstance(data, list) or len(data) < 100:
                raise ValueError(f"unexpected payload len={len(data) if isinstance(data,list) else type(data)}")
            return data
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.2 * (k + 1))
    raise RuntimeError(f"fetch failed: {last}")


def main():
    raw = fetch(900)
    rows = []
    for d in raw:
        try:
            rows.append({
                "date": d["day"][:10],
                "open": float(d["open"]), "high": float(d["high"]),
                "low": float(d["low"]), "close": float(d["close"]),
                "volume": float(d["volume"]),
            })
        except (KeyError, ValueError, TypeError):
            continue
    rows.sort(key=lambda r: r["date"])
    # 去重（新浪偶尔重复）
    seen, uniq = set(), []
    for r in rows:
        if r["date"] not in seen:
            seen.add(r["date"])
            uniq.append(r)
    rows = uniq
    meta = {
        "source": "新浪财经 getKLineData scale=240 日K（不复权原始OHLCV）",
        "symbol": "sh600309", "n": len(rows),
        "first": rows[0]["date"], "last": rows[-1]["date"],
        "note": "swing high 用 open/close 定义（用户口径：不用K线波动最高价）；成交量放大用相对均量判定",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("meta:", json.dumps(meta, ensure_ascii=False))
    n2024 = sum(1 for r in rows if r["date"] >= "2024-01-01")
    print("rows >= 2024-01-01:", n2024, "| 2024/2025/2026:",
          {y: sum(1 for r in rows if r["date"][:4] == y) for y in ("2023", "2024", "2025", "2026")})
    print("written:", OUT)


if __name__ == "__main__":
    main()
