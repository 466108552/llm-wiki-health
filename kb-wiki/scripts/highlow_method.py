#!/usr/bin/env python3
"""找高低点通用方法（HIGHLOW-METHOD）：缠论笔端点 + MA 交叉锚点 + 前后配对 + 合成K线 + 高低点连线。

适用范围：任何有日K OHLCV 的 A股标的/指数；用于画趋势线、突破/跌破、合成K线。
不含方向预测、不判背驰、不是买卖点（R1/R5/R6）。

两种后点口径（必须显式区分，不可混用）：
  limited : 后点限制在下一交叉之前 —— 用于「端点清单」，防跨段串点
  relaxed : 后点取交叉后最近同类型端点 —— 用于「合成K线」，保证每段闭合，可能跨段

核心口径：
  - 端点 = 缠论严格老笔端点（包含处理 → 三根分型 → 顶底交替且分型中心索引差>=4）
  - 端点价 = 分型中心那根原始K线的 open 或 close（用户口径，不用 K线 high/low）
  - 锚点 = 日K收盘价简单均线 MA(fast) × MA(slow)，默认 5×72（九法口径）
  - 交叉当日收盘确认，无前视

用法：
  python3 scripts/highlow_method.py --from-json <daily.json> --out <out.json>
  python3 scripts/highlow_method.py --symbol 600309 --start 2024-01-01
  python3 -c "from scripts.highlow_method import analyze; ..."
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
import build_chan_structure as ch  # noqa: E402  包含处理 / 分型
import build_chan_abc_trendline as cat  # noqa: E402  分型端点价替换 / 严格老笔

SINA_URL = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
            "CN_MarketData.getKLineData?symbol={sym}&scale=240&ma=no&datalen={n}")

DEFAULT_PARAMS = {
    "field": "close",       # 端点价取开/收（用户口径）
    "min_gap": 4,           # 严格老笔最小分型中心间距
    "fast": 5,              # MA 快线
    "slow": 72,             # MA 慢线
    "start": "2024-01-01",  # 检验起点
    "confirm": 0,           # 端点确认缓冲（0=不额外延迟；>0 用于无前视压力测试）
}


def normalize_symbol(sym: str) -> str:
    """600309 -> sh600309；000001 -> sz000001；已带前缀原样返回。"""
    s = sym.strip().lower()
    if s[:2] in ("sh", "sz", "bj"):
        return s
    if len(s) == 6 and s.isdigit():
        if s[0] == "6":
            return "sh" + s
        if s[0] in ("0", "3"):
            return "sz" + s
        if s[0] in ("4", "8"):
            return "bj" + s
    raise ValueError(f"无法识别的标的代码: {sym}")


def fetch_daily(sym: str, n: int = 900, retry: int = 3) -> list[dict]:
    """新浪日K不复权 OHLCV；按日期排序并去重。"""
    u = SINA_URL.format(sym=normalize_symbol(sym), n=n)
    req = urllib.request.Request(u, headers={
        "User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"})
    last = None
    for k in range(retry):
        try:
            raw = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore")
            data = json.loads(raw)
            if not isinstance(data, list) or len(data) < 100:
                raise ValueError(f"unexpected payload len={len(data) if isinstance(data, list) else type(data)}")
            rows = []
            for d in data:
                try:
                    rows.append({
                        "date": d["day"][:10], "open": float(d["open"]), "high": float(d["high"]),
                        "low": float(d["low"]), "close": float(d["close"]), "volume": float(d["volume"]),
                    })
                except (KeyError, ValueError, TypeError):
                    continue
            rows.sort(key=lambda r: r["date"])
            seen, uniq = set(), []
            for r in rows:
                if r["date"] not in seen:
                    seen.add(r["date"])
                    uniq.append(r)
            return uniq
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.2 * (k + 1))
    raise RuntimeError(f"fetch failed: {last}")


def ma_series(closes: list[float], win: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    for i in range(win - 1, len(closes)):
        out[i] = sum(closes[i - win + 1:i + 1]) / win
    return out


def find_crosses(bars: list[dict], fast: int, slow: int, start: str) -> list[dict]:
    """MA 交叉：上一根快<=慢且当日快>慢=金叉；反向=死叉。当日收盘确认，无前视。"""
    closes = [b["close"] for b in bars]
    f, s = ma_series(closes, fast), ma_series(closes, slow)
    out = []
    for i in range(1, len(bars)):
        if f[i] is None or s[i] is None or f[i - 1] is None or s[i - 1] is None:
            continue
        if f[i - 1] <= s[i - 1] and f[i] > s[i]:
            out.append({"i": i, "date": bars[i]["date"], "type": "金叉",
                        "fast": round(f[i], 4), "slow": round(s[i], 4)})
        if f[i - 1] >= s[i - 1] and f[i] < s[i]:
            out.append({"i": i, "date": bars[i]["date"], "type": "死叉",
                        "fast": round(f[i], 4), "slow": round(s[i], 4)})
    return [c for c in out if c["date"] >= start]


def analyze(bars: list[dict], params: dict | None = None) -> dict:
    """主入口：从日K算端点/交叉/配对/合成K线/高低点连线。"""
    p = dict(DEFAULT_PARAMS)
    if params:
        p.update(params)
    field, gap, fast, slow, start = p["field"], p["min_gap"], p["fast"], p["slow"], p["start"]
    if field not in ("open", "close"):
        raise ValueError("端点价 field 只能是 open / close")
    if fast >= slow:
        raise ValueError("fast 必须小于 slow")

    by_date = {b["date"]: i for i, b in enumerate(bars)}
    n = len(bars)

    # Step 1: 缠论端点（包含处理→分型→严格老笔），端点价用 open/close
    merged = ch.merge_inclusive(bars)
    fs = cat.fractals_with_field(bars, merged, field)
    strokes = cat.strokes_from(fs, gap)
    eps = [e for e in cat.endpoints(strokes) if e["date"] >= start]

    # Step 2: MA 交叉锚点
    crosses = find_crosses(bars, fast, slow, start)

    # Step 3: 前后配对。金叉=前低后高、死叉=前高后低
    pairs_limited, pairs_relaxed = [], []
    for k, c in enumerate(crosses):
        nxt = crosses[k + 1]["i"] if k + 1 < len(crosses) else None
        want_pre = "bottom" if c["type"] == "金叉" else "top"
        want_post = "top" if c["type"] == "金叉" else "bottom"
        pre = [e for e in eps if e["date"] < c["date"] and e["kind"] == want_pre]
        post_all = [e for e in eps if c["date"] < e["date"] and e["kind"] == want_post]
        post_lim = [e for e in post_all if nxt is None or by_date[e["date"]] < nxt]
        a = pre[-1] if pre else None
        for label, b in (("limited", post_lim[0] if post_lim else None),
                         ("relaxed", post_all[0] if post_all else None)):
            bucket = pairs_limited if label == "limited" else pairs_relaxed
            if a:
                bucket.append({
                    "cross_date": c["date"], "cross_type": c["type"], "mode": label,
                    "side": "前", "point_date": a["date"], "kind": a["kind"], "price": a["price"],
                    "gap": c["i"] - by_date[a["date"]],
                })
            if b:
                bucket.append({
                    "cross_date": c["date"], "cross_type": c["type"], "mode": label,
                    "side": "后", "point_date": b["date"], "kind": b["kind"], "price": b["price"],
                    "gap": by_date[b["date"]] - c["i"],
                })

    # Step 4: 合成K线（relaxed 口径，保证每段闭合）
    candles = []
    for idx, c in enumerate(crosses, 1):
        want_pre = "bottom" if c["type"] == "金叉" else "top"
        want_post = "top" if c["type"] == "金叉" else "bottom"
        pre = [e for e in eps if e["date"] < c["date"] and e["kind"] == want_pre]
        post = [e for e in eps if c["date"] < e["date"] and e["kind"] == want_post]
        if not pre or not post:
            continue
        a, b = pre[-1], post[0]
        o, cl = a["price"], b["price"]
        seg = bars[by_date[a["date"]]:by_date[b["date"]] + 1]
        candles.append({
            "idx": idx, "year": c["date"][:4],
            "cross_date": c["date"], "cross_type": c["type"],
            "start_date": a["date"], "start_kind": a["kind"], "start_price": o,
            "end_date": b["date"], "end_kind": b["kind"], "end_price": cl,
            "open": o, "close": cl, "high": max(o, cl), "low": min(o, cl),
            "span_bars": by_date[b["date"]] - by_date[a["date"]],
            "pre_gap": c["i"] - by_date[a["date"]],
            "post_gap": by_date[b["date"]] - c["i"],
            "seg_true_high": max(x["high"] for x in seg),
            "seg_true_low": min(x["low"] for x in seg),
            "body_up": cl > o,
        })

    # Step 5: 高低点连线（按合成K线序号）
    lines = {
        "high_points": [{"idx": c["idx"], "date": c["end_date"] if c["cross_type"] == "金叉" else c["start_date"],
                         "price": c["high"], "cross": c["cross_date"], "type": c["cross_type"]} for c in candles],
        "low_points": [{"idx": c["idx"], "date": c["start_date"] if c["cross_type"] == "金叉" else c["end_date"],
                        "price": c["low"], "cross": c["cross_date"], "type": c["cross_type"]} for c in candles],
    }

    # Step 6: 自检（每次复用必跑）
    audit = {
        "n_bars": n, "n_endpoints": len(eps), "n_crosses": len(crosses),
        "n_pairs_limited": len(pairs_limited), "n_pairs_relaxed": len(pairs_relaxed),
        "n_candles": len(candles),
        "kind_alternating": all(a["kind"] != b["kind"] for a, b in zip(eps, eps[1:])),
        "pre_type_ok": all(x["kind"] == ("bottom" if x["cross_type"] == "金叉" else "top")
                           for x in pairs_relaxed if x["side"] == "前"),
        "post_type_ok": all(x["kind"] == ("top" if x["cross_type"] == "金叉" else "bottom")
                            for x in pairs_relaxed if x["side"] == "后"),
        "no_lookahead": all((x["point_date"] < x["cross_date"] if x["side"] == "前"
                             else x["point_date"] > x["cross_date"]) for x in pairs_relaxed),
        "candles_closed": all(c["high"] >= c["low"] and c["open"] in (c["high"], c["low"])
                              and c["close"] in (c["high"], c["low"]) for c in candles),
        "param_fingerprint": hashlib.sha256(
            json.dumps(p, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12],
    }
    audit["all_pass"] = all(audit[k] for k in (
        "kind_alternating", "pre_type_ok", "post_type_ok", "no_lookahead", "candles_closed"))

    return {
        "meta": {
            "method": "HIGHLOW-METHOD",
            "source": "新浪日K不复权 OHLCV（或 --from-json 指定数据）",
            "n_bars": n, "first": bars[0]["date"], "last": bars[-1]["date"],
            "note": "端点价=开/收（非K线high/low）；limited=清单口径，relaxed=合成K线口径；"
                    "非缠论笔连线、不判背驰、非买卖建议 R1/R5/R6",
        },
        "params": p, "audit": audit,
        "endpoints": eps, "crosses": crosses,
        "pairs_limited": pairs_limited, "pairs_relaxed": pairs_relaxed,
        "candles": candles, "lines": lines,
    }


def cli() -> None:
    ap = argparse.ArgumentParser(description="找高低点通用方法")
    ap.add_argument("--symbol", default="600309", help="标的，如 600309 / sh600309 / 000001")
    ap.add_argument("--from-json", help="已有日K JSON（含 rows 或 bars）")
    ap.add_argument("--out", help="输出 JSON 路径")
    ap.add_argument("--start", default=DEFAULT_PARAMS["start"])
    ap.add_argument("--field", default=DEFAULT_PARAMS["field"], choices=("open", "close"))
    ap.add_argument("--fast", type=int, default=DEFAULT_PARAMS["fast"])
    ap.add_argument("--slow", type=int, default=DEFAULT_PARAMS["slow"])
    ap.add_argument("--min-gap", type=int, default=DEFAULT_PARAMS["min_gap"])
    ap.add_argument("--bars", type=int, default=900, help="抓取根数（--from-json 时忽略）")
    a = ap.parse_args()

    if a.from_json:
        d = json.loads(Path(a.from_json).read_text(encoding="utf-8"))
        bars = d.get("rows") or d.get("bars")
        if not bars:
            raise SystemExit("JSON 缺少 rows/bars")
        sym = d.get("meta", {}).get("symbol", "unknown")
    else:
        sym = normalize_symbol(a.symbol)
        bars = fetch_daily(sym, a.bars)

    res = analyze(bars, {"start": a.start, "field": a.field, "fast": a.fast,
                         "slow": a.slow, "min_gap": a.min_gap})
    out = Path(a.out) if a.out else BASE / "wiki/06-invest/04-meta/price-model" / f"{sym}-highlow-method.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    au = res["audit"]
    print(f"written: {out}")
    print(f"bars={au['n_bars']} endpoints={au['n_endpoints']} crosses={au['n_crosses']} "
          f"pairs_limited={au['n_pairs_limited']} candles={au['n_candles']}")
    print("audit:", json.dumps(au, ensure_ascii=False))


if __name__ == "__main__":
    cli()
