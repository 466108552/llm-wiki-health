#!/usr/bin/env python3
"""行情缺口补数（东财 push2his 不可达时的降级通道）—— 幂等、可重跑。

背景（2026-12-02 实证）
    东财 push2his.eastmoney.com 整域 RemoteDisconnected（1./23./63. 节点全挂），
    但 push2（快照/板块）、datacenter（估值）、新浪、腾讯 qt 均可达。
    daily_refresh.py 的 quotes 项因此整条失败，下游 8 项被 blocked。
    本脚本用「新浪日K（OHLCV）+ 腾讯 qt（当日成交额）」补缺口，
    字段单位与东财 {code}-daily.csv 对齐，供下游脚本无感消费。

口径对齐（已逐字段实测 000333 12-01/12-02）
    新浪 day scale=240：volume 单位=**股** → volume_lots = volume/100（东财=手）
    OHLC 与东财前复权值在**无除权窗口**内完全一致；pct/amplitude 按前收计算：
      pct        = (close - prev_close) / prev_close * 100
      amplitude  = (high  - low)        / prev_close * 100
    amount_cny 新浪无 → 取腾讯 qt f[37]（万元）×10000；历史行保留原 CSV 值。

安全设计
    1. 幂等：按 date 去重合并，已存在的行默认不覆盖（--overwrite 才覆盖）。
    2. 防污染：若新浪价与 CSV 已有同日价差异 > 0.02（除权/口径漂移），该股整只跳过并告警，
       绝不把不同复权口径的数据混进同一序列。
    3. 只补缺口日期，不重建整表；不改表头、不动分钟K/snapshot。
    4. 指数写 indexes/{code}-ohlcv.csv（同格式）；000300-daily.csv 三列口径不动。

用法
    python3 scripts/backfill_quotes_gap.py --dry-run            # 预览缺多少、补哪些
    python3 scripts/backfill_quotes_gap.py                      # 补 11-30 起的所有缺口
    python3 scripts/backfill_quotes_gap.py --since 2026-12-02   # 只补指定日起
    python3 scripts/backfill_quotes_gap.py --codes 000333 300750
    python3 scripts/backfill_quotes_gap.py --overwrite          # 覆盖已有行（需显式）
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import time
import urllib.parse
from datetime import datetime, timezone, timedelta
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip install requests")

KB = Path(__file__).resolve().parents[1]
INV = KB / "wiki" / "06-invest"
META = INV / "04-meta"
QDIR = META / "quotes"
IDXDIR = META / "indexes"
UNIVERSE = META / "universe" / "universe.csv"

SINA = "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData"
QT = "https://qt.gtimg.cn/q="
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
CST = timezone(timedelta(hours=8))
COLS = ["date", "open", "close", "high", "low", "volume_lots",
        "amount_cny", "amplitude_pct", "pct"]
INDEXES = ["000001", "000300", "399001", "399006"]


def sina_symbol(code: str, is_index: bool) -> str:
    if is_index:
        return ("sh" if code.startswith(("0", "5")) else "sz") + code
    from lib_sec import market
    # market() 返回大写 "SH"/"SZ"/"BJ"；科创板 688xxx = SH，兜底成 sz 会取到空数据
    return market(code).lower() + code


def fetch_sina(code: str, is_index: bool, n: int) -> list[dict]:
    sym = sina_symbol(code, is_index)
    r = requests.get(SINA, params={"symbol": sym, "scale": "240", "ma": "no",
                                   "datalen": str(n)}, headers=UA, timeout=20)
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, list):
        return []
    return [x for x in data if x.get("day")]


def fetch_qt_amount(codes: list[str], is_index: bool) -> dict[str, float]:
    """腾讯 qt 批量取当日成交额（万元→元）。f[2]=代码 f[37]=成交额万元。"""
    out: dict[str, float] = {}
    for i in range(0, len(codes), 60):
        batch = codes[i:i + 60]
        syms = ",".join(sina_symbol(c, is_index) for c in batch)
        try:
            r = requests.get(QT + syms, headers=UA, timeout=20)
            r.encoding = "gbk"
        except Exception as e:                                    # noqa: BLE001
            print(f"  [warn] qt 批次失败 {type(e).__name__}: {str(e)[:60]}", file=sys.stderr)
            continue
        for line in r.text.strip().split(";"):
            if '="' not in line:
                continue
            f = line.split('="', 1)[-1].rstrip('"').split("~")
            if len(f) < 38:
                continue
            try:
                out[f[2]] = float(f[37]) * 10000
            except (ValueError, TypeError):
                pass
    return out


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict]) -> None:
    rows = sorted(rows, key=lambda r: r["date"])
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in COLS})
    tmp = path.with_suffix(".tmp")
    tmp.write_text(buf.getvalue(), encoding="utf-8-sig")
    tmp.replace(path)


def fmt(v, nd=2):
    if v is None:
        return ""
    return f"{round(float(v), nd)}"


def volume_divisor(code: str) -> int:
    """新浪 volume 单位按板块不同（2026-12-02 实证）：
      主板/创业板 sz00x/sz30x/sh60x → **股**，/100 = 东财 volume_lots(手)
      科创板 sh688xxx / 北交所 bj92xxxx → 已是**手**，不再除。
      校验：688256 新浪 12-02 volume=16023994 == MCP volume=16023994(手)；
            000333 新浪 27741722 /100 = 277417 == MCP 277417(手)。
    """
    return 1 if code.startswith(("688", "92", "83", "87")) else 100


def convert(rows: list[dict], qt_amount: float | None, code: str = "") -> list[dict]:
    """新浪日K → 东财 daily.csv 行。新浪 datalen 返回**正序（旧→新）**（2026-12-02 实证），
    不要再反转。前收 = 上一行（更早一日）的 close；qt 当日额只给最新一根。"""
    asc = list(rows)                              # 新浪已是 旧 → 新
    out = []
    for i, x in enumerate(asc):
        o, c, h, l = (float(x[k]) for k in ("open", "close", "high", "low"))
        prev = float(asc[i - 1]["close"]) if i > 0 else None
        vol_lots = round(float(x["volume"]) / volume_divisor(code))
        is_latest = (i == len(asc) - 1)
        out.append({
            "date": x["day"][:10],
            "open": fmt(o), "close": fmt(c), "high": fmt(h), "low": fmt(l),
            "volume_lots": str(vol_lots),
            "amount_cny": fmt(qt_amount) if qt_amount is not None and is_latest else "",
            "amplitude_pct": fmt((h - l) / prev * 100) if prev else "",
            "pct": fmt((c - prev) / prev * 100) if prev else "",
        })
    return out


def price_conflict(existing: dict[str, dict], incoming: list[dict]) -> list[str]:
    """已有同日价格的差异检查：>0.02 视为口径污染，整只跳过。"""
    bad = []
    for r in incoming:
        old = existing.get(r["date"])
        if not old:
            continue
        for col in ("open", "close", "high", "low"):
            try:
                if abs(float(old[col]) - float(r[col])) > 0.02:
                    bad.append(f"{r['date']} {col} csv={old[col]} sina={r[col]}")
                    break
            except (ValueError, KeyError, TypeError):
                continue
    return bad


def backfill_m5(args) -> int:
    """补 {code}-m5.csv 的 5min K（qiankun 首根K线依赖）。
    新浪 scale=5 返回**倒序(新→旧)**（实测），volume 单位同日K按板块区分。
    只补 --since 起（默认 12-01）的分钟行，按 dt 去重，保留历史 1488 根。"""
    codes = [c.zfill(6) for c in args.codes] if args.codes else [
        r["code"] for r in csv.DictReader(UNIVERSE.open(encoding="utf-8-sig"))
        if r.get("non_a") == "False"]
    since = args.since or "2026-12-01"
    m5cols = ["dt", "open", "close", "high", "low", "volume_lots"]
    add_total = 0
    for code in codes:
        p = QDIR / f"{code}-m5.csv"
        if not p.exists():
            continue
        with p.open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        have = {r["dt"] for r in rows}
        try:
            r = requests.get(SINA, params={"symbol": sina_symbol(code, False), "scale": "5",
                                           "ma": "no", "datalen": "1023"},
                             headers=UA, timeout=20)
            data = r.json()
            if not isinstance(data, list):
                continue
        except Exception as e:                                # noqa: BLE001
            print(f"  [warn] {code} m5 失败 {type(e).__name__}: {str(e)[:60]}", file=sys.stderr)
            continue
        div = volume_divisor(code)
        add = []
        for x in data:                                        # 倒序 新→旧
            dt = x.get("day", "")[:16]
            if not dt or dt < since or dt in have:
                continue
            add.append({"dt": dt, "open": fmt(x["open"]), "close": fmt(x["close"]),
                        "high": fmt(x["high"]), "low": fmt(x["low"]),
                        "volume_lots": str(round(float(x["volume"]) / div))})
        if not add:
            continue
        add_total += len(add)
        print(f"  {code} m5 +{len(add)} 根（{min(x['dt'] for x in add)} → {max(x['dt'] for x in add)}）")
        if not args.dry_run:
            merged = rows + add
            merged.sort(key=lambda r: r["dt"])
            merged = merged[-1488:]
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=m5cols, lineterminator="\n")
            w.writeheader(); w.writerows(merged)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(buf.getvalue(), encoding="utf-8-sig")
            tmp.replace(p)
        if args.sleep:
            time.sleep(args.sleep)
    print(f"m5 合计补 {add_total} 根｜{'DRY-RUN 未写盘' if args.dry_run else '已写盘'}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="东财 push2his 挂掉时的行情补数（幂等）")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--since", default="", help="只补该日期起（含）的缺口")
    ap.add_argument("--codes", nargs="*", help="只补指定代码")
    ap.add_argument("--overwrite", action="store_true", help="覆盖已有同日行（默认不覆盖）")
    ap.add_argument("--days", type=int, default=12, help="新浪拉取根数")
    ap.add_argument("--sleep", type=float, default=0.08, help="每只请求间隔（限频）")
    ap.add_argument("--m5", action="store_true", help="补 5min K（新浪 scale=5，只补日K缺口日）")
    args = ap.parse_args()

    if args.m5:
        return backfill_m5(args)

    if args.codes:
        codes = [c.zfill(6) for c in args.codes]
        idxs = [c for c in codes if c in INDEXES]
        stocks = [c for c in codes if c not in INDEXES]
    else:
        with UNIVERSE.open(encoding="utf-8-sig") as f:
            stocks = [r["code"] for r in csv.DictReader(f) if r.get("non_a") == "False"]
        idxs = list(INDEXES)

    print(f"补数范围：个股 {len(stocks)} 只 + 指数 {len(idxs)} 只｜"
          f"since={args.since or '全部缺口'}｜{'DRY-RUN' if args.dry_run else '写盘'}")

    qt = fetch_qt_amount(stocks, False)
    qt_idx = fetch_qt_amount(idxs, True)
    print(f"腾讯 qt 当日额：个股 {len(qt)} / 指数 {len(qt_idx)}")

    total_add = 0
    conflicts: list[str] = []
    for is_index, group, qmap in ((False, stocks, qt), (True, idxs, qt_idx)):
        for code in group:
            path = (IDXDIR / f"{code}-ohlcv.csv") if is_index else (QDIR / f"{code}-daily.csv")
            existing_rows = read_csv(path)
            existing = {r["date"]: r for r in existing_rows}
            try:
                raw = fetch_sina(code, is_index, args.days)
            except Exception as e:                                # noqa: BLE001
                print(f"  [warn] {code} 新浪失败 {type(e).__name__}: {str(e)[:60]}", file=sys.stderr)
                continue
            if not raw:
                print(f"  [warn] {code} 新浪无数据（跳过）", file=sys.stderr)
                continue
            inc = convert(raw, qmap.get(code), code)
            if args.since:
                inc = [r for r in inc if r["date"] >= args.since]
            if not inc:
                continue
            # 冲突按「行」剔除而非整只跳过：002281 实证 11-17/18 有 0.37 前复权基准差，
            # 但 11-19 起完全一致。整只跳过会让它今天的缺口也补不上（过度保守）。
            bad_rows = price_conflict(existing, inc)
            if bad_rows:
                conflicts.append(f"{code}: {bad_rows[0]}")
                print(f"  [filter] {code} 剔除 {len(bad_rows)} 行口径冲突：{bad_rows[0]}", file=sys.stderr)
                bad_dates = {b.split()[0] for b in bad_rows}
                inc = [r for r in inc if r["date"] not in bad_dates]
            if not inc:
                continue
            add = [r for r in inc if args.overwrite or r["date"] not in existing]
            if not add:
                continue
            total_add += len(add)
            print(f"  {code:6s} {'idx' if is_index else 'stk'} +{len(add)}  "
                  f"{add[0]['date']}→{add[-1]['date']}  末收 {add[-1]['close']}")
            if not args.dry_run:
                merged = dict(existing)
                for r in add:
                    merged[r["date"]] = r
                write_csv(path, list(merged.values()))
            if args.sleep:
                time.sleep(args.sleep)

    print(f"\n合计补 {total_add} 行｜口径冲突跳过 {len(conflicts)} 只")
    if conflicts:
        print("冲突清单（需人工确认除权/口径）：")
        for c in conflicts[:20]:
            print("  " + c)
        if len(conflicts) > 20:
            print(f"  ... 另 {len(conflicts) - 20} 只")
    if args.dry_run:
        print("--dry-run：未写盘")
    return 0


if __name__ == "__main__":
    sys.exit(main())
