#!/usr/bin/env python3
"""通用长周期日K取数器：任意个股 2010 起 raw（不复权）+ qfq + hfq，供滚动趋势线流水线 S0 使用。

PL-TRENDROLL-001 的取数入口，替代 600309/600406 两版硬编码脚本。
口径与 fetch_600406_daily_long.py 完全一致（同源同逻辑，只是 symbol 参数化）：

- raw：新浪 getKLineData scale=240 datalen=5000（不复权 OHLCV），截取 >=start
- qfq/hfq：腾讯 fqkline/get，2 年分段抓取后合并去重，按 raw 交易日对齐
- 输出：{code}-daily-2010-{raw,qfq,hfq}.json → wiki/06-invest/04-meta/price-model/
- 收益主口径：hfq（含分红、正价）；qfq 只做结构对照，负价段不可做收益分母

用法：
    python3 fetch_daily_long.py --symbol 600406
    python3 fetch_daily_long.py --symbol 002415 --start 2010-01-01
    python3 fetch_daily_long.py --symbol sh600036 --end 2025-12-31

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
# 🚨 2026-12-06：腾讯 fqkline/get 整体 501 轮转（web.ifzq ↔ ifzq 先后沦陷）。
#   实测 4 条复权路径，按优先级降级（返回体均为 data.{sym}.{qfq,hfq}day 同构）：
#     1/2 fqkline/get 两 host（历史主路，恢复即用）
#     3   newfqkline/get（同 host 新路径，501 期仍 200）
#     4   proxy.finance.qq.com/ifzqgtimg/...（代理路径，501 期仍 200）
#   🚨 严禁改用新浪 qfq.js/hfq.js 因子自行构造：其复权基准与腾讯漂移（实测 600406
#       ratio 0.87~0.97 逐日不等），混用会污染跨标的回测口径。
TX_HOSTS = [
    "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get",
    "https://ifzq.gtimg.cn/appstock/app/fqkline/get",
    "https://web.ifzq.gtimg.cn/appstock/app/newfqkline/get",
    "https://ifzq.gtimg.cn/appstock/app/newfqkline/get",
    "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/fqkline/get",
]


def norm_symbol(raw):
    """'600406' → ('sh600406', '600406')；也接受已带前缀的输入。"""
    s = raw.strip().lower()
    if s[:2] in ("sh", "sz", "bj"):
        return s, s[2:]
    if not s.isdigit() or len(s) != 6:
        raise ValueError(f"无法识别的代码：{raw}（应为 6 位数字，可带 sh/sz/bj 前缀）")
    if s[0] == "6":
        return "sh" + s, s
    if s[0] in "03":
        return "sz" + s, s
    # 🚨 2026-12-06：北交所 43/83/87/88 老段 + 920 新段（如 920593 鼎智科技）
    if s[0] in "489":
        return "bj" + s, s
    raise ValueError(f"无法推断交易所前缀：{raw}")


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


def dedup(rows):
    seen, out = set(), []
    for r in rows:
        if r["date"] not in seen:
            seen.add(r["date"])
            out.append(r)
    return out


def fetch_raw(sym, start, end):
    rows = json.loads(get(SINA.format(sym=sym)))
    if not isinstance(rows, list) or not rows:
        raise RuntimeError(f"新浪返回空：{sym}（代码错 / 已退市 / 接口变更）")
    out = []
    for d in rows:
        day = d["day"][:10]
        if day < start or day > end:
            continue
        out.append({"date": day, "open": round(float(d["open"]), 2),
                    "high": round(float(d["high"]), 2), "low": round(float(d["low"]), 2),
                    "close": round(float(d["close"]), 2), "volume": round(float(d["volume"]), 2)})
    out.sort(key=lambda r: r["date"])
    return dedup(out)


def fetch_adj(sym, kind, start, end, y_from, y_to):
    """kind = qfq | hfq，按 2 年分段抓，返回 {date: row}。"""
    out = {}
    for y0 in range(y_from, y_to + 1, 2):
        y1 = min(y0 + 1, y_to)
        s, e = f"{y0}-01-01", f"{y1}-12-31"
        if y0 == y_from:
            s = start
        if y1 == y_to:
            e = end
        # 多级路径自动降级：任一 501/超时即切下一条；返回体一致
        # 🚨 except 变量名不可用 e（会遮蔽分段结束日期 e，导致空段分支 UnboundLocalError）
        param = f"param={sym},day,{s},{e},700,{kind}"
        data = None
        for host in TX_HOSTS:
            try:
                data = json.loads(get(f"{host}?{param}", "https://gu.qq.com/", retry=1))
                break
            except Exception as exc:  # noqa: BLE001
                print(f"  {kind} {s}~{e}: host {host.split('//')[1].split('/')[0]} 失败，切换: {str(exc)[:60]}")
                continue
        if data is None:
            raise RuntimeError(f"腾讯复权接口全路径均失败: {param}")
        node = data.get("data", {}).get(sym, {}) if isinstance(data.get("data"), dict) else {}
        arr = node.get(f"{kind}day") or node.get("day") or []
        if not arr:
            # 🚨 2026-12-06：晚上市标的（如 000333 2013-09 上市）从 2010 起的早期段天然为空，
            #   不是接口错误——跳过即可；真正接口故障由 get() 的 HTTP 异常兜底。
            print(f"  {kind} {s}~{e}: 空段（该标的此时未上市或接口无此段），跳过")
            continue
        for r in arr:
            d = r[0][:10]
            if d < start or d > end:
                continue
            out[d] = {"date": d, "open": round(float(r[1]), 2), "close": round(float(r[2]), 2),
                      "high": round(float(r[3]), 2), "low": round(float(r[4]), 2),
                      "volume": round(float(r[5]), 2)}
        print(f"  {kind} {s}~{e}: {len(arr)} rows, cumulative {len(out)}")
        time.sleep(0.4)
    return out


def main():
    ap = argparse.ArgumentParser(description="任意个股 2010 起长周期日K取数（raw+qfq+hfq）")
    ap.add_argument("--symbol", required=True, help="6 位代码，可带前缀，如 600406 / sz002415")
    ap.add_argument("--start", default="2010-01-01")
    ap.add_argument("--end", default=dt.date.today().isoformat())
    ap.add_argument("--out-dir", default=str(META))
    args = ap.parse_args()

    sym, code = norm_symbol(args.symbol)
    start, end = args.start, args.end
    y_from, y_to = int(start[:4]), int(end[:4])
    print(f"═══ {sym}（{code}）{start} ~ {end} ═══")

    print("fetching sina raw ...")
    raw = fetch_raw(sym, start, end)
    if not raw:
        raise SystemExit(f"raw 为空：{sym} 在 {start}~{end} 无数据")
    print(f"raw {len(raw)} rows {raw[0]['date']} ~ {raw[-1]['date']}")

    print("fetching tencent qfq / hfq ...")
    qfq = fetch_adj(sym, "qfq", start, end, y_from, y_to)
    hfq = fetch_adj(sym, "hfq", start, end, y_from, y_to)
    dates = {b["date"] for b in raw}
    q_rows = [qfq[d] for d in sorted(dates) if d in qfq]
    h_rows = [hfq[d] for d in sorted(dates) if d in hfq]
    print(f"aligned qfq {len(q_rows)} / hfq {len(h_rows)}")

    # 数据质量前置告警（流水线 S0 要用）
    q_neg = sum(1 for r in q_rows if r["low"] <= 0)
    h_neg = sum(1 for r in h_rows if r["low"] <= 0)
    print(f"非正价：qfq {q_neg} 根{'（⚠️ 不可做收益分母）' if q_neg else ''} / hfq {h_neg} 根")
    if len(q_rows) != len(raw) or len(h_rows) != len(raw):
        print(f"⚠️ 对齐缺口：raw {len(raw)} / qfq {len(q_rows)} / hfq {len(h_rows)}")

    gen = dt.date.today().isoformat()
    files = {
        f"{code}-daily-2010-raw.json": (raw,
            "新浪财经 getKLineData scale=240 datalen=5000，不复权 OHLCV"),
        f"{code}-daily-2010-qfq.json": (q_rows,
            "腾讯 fqkline qfq 前复权日K（2年分段合并，按 raw 日期对齐）；负价段不可做收益率分母"),
        f"{code}-daily-2010-hfq.json": (h_rows,
            "腾讯 fqkline hfq 后复权日K（2年分段合并，按 raw 日期对齐）；正价含分红，用于长周期收益率"),
    }
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, (rows, src) in files.items():
        if not rows:
            print(f"⚠️ 跳过空文件 {name}")
            continue
        meta = {"source": src, "symbol": sym, "code": code, "n": len(rows),
                "first": rows[0]["date"], "last": rows[-1]["date"],
                "generated": gen, "note": "PL-TRENDROLL-001 流水线专用；价格 round 2 位"}
        path = out_dir / name
        path.write_text(json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        print("written:", path)
    print(f"\n下一步：python3 run_trendline_pipeline.py --symbol {code} --stage check")


if __name__ == "__main__":
    main()
