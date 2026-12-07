#!/usr/bin/env python3
"""指数专用长周期日K取数器：sh000001（上证指数）/ sz399001（深证成指），2010 起。

与个股 fetch_daily_long.py 的关键差异（指数不能照搬个股口径）：

1. **撞码**：'000001' 个股是平安银行(sz)，指数是上证(sh)。新浪代码必须显式带 sh/sz 前缀；
   落盘文件名用纯 6 位 code（000001/399001），与 price-model 既有个股文件无冲突。
2. **无复权**：指数点位本身即价格指数，不存在分红送股除权 → qfq/hfq 无意义。
   三份 raw/qfq/hfq **同源落盘**（内容相同），仅用于满足流水线 S0 的 {sym}-daily-2010-{kind}.json
   文件契约；meta 里显式标注 "指数无复权，三份同源"，不引入个股的负价/对齐问题。
3. **收益口径**：hfq = raw = 价格指数点位比值，**不含股息**（上证/深成均为价格指数）。
   这点必须在结论页守界写明：指数的"买入持有基准"是点位收益，非全收益指数。

用法：
    python3 fetch_index_daily_long.py --symbol sh000001
    python3 fetch_index_daily_long.py --symbol sz399001 --start 2010-01-01
    python3 fetch_index_daily_long.py --all                      # 两个指数一起

非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
META = BASE / "wiki/06-invest/04-meta/price-model"
SINA = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        "CN_MarketData.getKLineData?symbol={sym}&scale=240&ma=no&datalen=5000")

INDEXES = {
    "sh000001": ("000001", "上证指数"),
    "sz399001": ("399001", "深证成指"),
}


def get(url, retry=3):
    last = None
    for k in range(retry):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"})
            return urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "ignore")
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (k + 1))
    raise RuntimeError(f"fetch failed {url[:90]}: {last}")


def fetch_raw(sym, start, end):
    rows = json.loads(get(SINA.format(sym=sym)))
    if not isinstance(rows, list) or not rows:
        raise RuntimeError(f"新浪返回空：{sym}（代码错 / 接口变更）")
    out = []
    seen = set()
    for d in rows:
        day = d["day"][:10]
        if day < start or day > end or day in seen:
            continue
        seen.add(day)
        out.append({"date": day, "open": round(float(d["open"]), 2),
                    "high": round(float(d["high"]), 2), "low": round(float(d["low"]), 2),
                    "close": round(float(d["close"]), 2), "volume": round(float(d["volume"]), 2)})
    out.sort(key=lambda r: r["date"])
    return out


def fetch_one(sym, start, end, out_dir):
    if sym not in INDEXES:
        raise SystemExit(f"未登记的指数代码 {sym}，可选：{', '.join(INDEXES)}")
    code, name = INDEXES[sym]
    print(f"═══ {sym}（{name} / {code}）{start} ~ {end} ═══")
    raw = fetch_raw(sym, start, end)
    if not raw:
        raise SystemExit(f"raw 为空：{sym}")
    neg = sum(1 for r in raw if r["low"] <= 0)
    print(f"raw {len(raw)} 根 {raw[0]['date']} ~ {raw[-1]['date']}；非正价 {neg} 根")
    gen = dt.date.today().isoformat()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # 指数无复权：三份同源。仅满足流水线文件契约，不引入个股复权语义。
    for kind in ("raw", "qfq", "hfq"):
        src = ("新浪财经 getKLineData scale=240 datalen=5000，指数点位（不复权）" if kind == "raw"
               else f"指数无复权 → {kind} 与 raw 同源复制（仅满足流水线 S0 文件契约，不含股息）")
        meta = {"source": src, "symbol": sym, "code": code, "name": name,
                "n": len(raw), "first": raw[0]["date"], "last": raw[-1]["date"],
                "generated": gen, "adjustment": "none（指数无分红除权）",
                "note": "PL-TRENDROLL-001 指数专用；价格 round 2 位；hfq=raw=价格指数点位，非全收益"}
        path = out_dir / f"{code}-daily-2010-{kind}.json"
        path.write_text(json.dumps({"meta": meta, "rows": raw}, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        print("written:", path)
    print(f"下一步：python3 run_trendline_pipeline.py --symbol {code} --stage check\n")


def main():
    ap = argparse.ArgumentParser(description="指数专用长周期日K取数（新浪 sh000001/sz399001）")
    ap.add_argument("--symbol", choices=list(INDEXES), help="指数代码，如 sh000001")
    ap.add_argument("--all", action="store_true", help="两个指数一起取")
    ap.add_argument("--start", default="2010-01-01")
    ap.add_argument("--end", default=dt.date.today().isoformat())
    ap.add_argument("--out-dir", default=str(META))
    args = ap.parse_args()
    if not args.symbol and not args.all:
        raise SystemExit("需指定 --symbol 或 --all")
    syms = list(INDEXES) if args.all else [args.symbol]
    for s in syms:
        fetch_one(s, args.start, args.end, args.out_dir)


if __name__ == "__main__":
    main()
