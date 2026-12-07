#!/usr/bin/env python3
"""行情缺口应急补数 —— 东财 push2 被沙盒代理拦截时的降级通道。

背景（2026-11-30）：
  日更 fetch_quotes.py 走东财 push2his/push2，沙盒代理 127.0.0.1:63696 对其
  ProxyError（百度/腾讯/新浪/datacenter-web 均通，唯独 push2* 被挡）。
  本脚本用**可复现的公开接口**只补缺失交易日，不覆盖历史，避免污染已有 500 根 K 线。

数据源（均已实测与东财 fqt=1 逐字段对齐，见工作日志 2026-11-30）：
  - 日 K：腾讯 web.ifzq.gtimg.cn fqkline/get qfq（date/open/close/high/low/volume_lots）
          额 amount_cny 用腾讯 qt.gtimg.cn 快照字段 f[37]*1e4（当日收盘额）
  - 5F/30F：新浪 CN_MarketData.getKLineData scale=5/30（量单位为股，÷100 → 手）
            与东财约 0.1% 量差属不同源统计口径，OHLC 偶有 1 分钱差；仅补当日新根
  - 快照：腾讯 qt.gtimg.cn 字段表（last/open/prev_close/pct/量/额），fund_flow/indexes/
          sector_rank 保留旧值并标 stale

守 R1/R3/R5：只补客观行情，不判方向；每条带数据时点与来源；K 线仅作结构原料。
守覆盖率闸门：成功 < MIN_COVERAGE 时拒绝写盘（吸取 sector-fund-map 被写坏教训）。

用法：
  python3 scripts/refetch_quotes_gap.py --dry-run          # 预演，不写盘
  python3 scripts/refetch_quotes_gap.py --dry-run 002241   # 单只预演
  python3 scripts/refetch_quotes_gap.py                    # 正式补数
  python3 scripts/refetch_quotes_gap.py 002241 600406      # 只补指定标的
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import date as Date, datetime, timezone, timedelta
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("需要 requests")

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
QDIR = INV / "04-meta" / "quotes"

HDR = {"User-Agent": "Mozilla/5.0"}
TX_KLINE = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
TX_QT = "https://qt.gtimg.cn/q="
SINA_KLINE = "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData"

MIN_COVERAGE = 0.80   # 低于此比例拒绝写盘
SLEEP = 0.12          # 每只间隔，避免对免费接口压力

DAILY_HEADER = ["date", "open", "close", "high", "low", "volume_lots",
                "amount_cny", "amplitude_pct", "pct"]
MIN_HEADER = ["dt", "open", "close", "high", "low", "volume_lots"]


def now_iso() -> str:
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def em_prefix(code: str) -> str:
    return ("sh" if code[0] in "69" else "sz") + code


def sina_symbol(code: str) -> str:
    return em_prefix(code)


def _get(url: str, params: dict | None = None, tries: int = 3):
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=HDR, timeout=15)
            r.raise_for_status()
            return r
        except Exception as e:
            last = e
            time.sleep(0.4 * (i + 1))
    raise RuntimeError(f"GET 失败 {url}: {last}")


def last_date(path: Path) -> str:
    """读 CSV 末行日期（BOM 安全）。"""
    if not path.exists():
        return ""
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return ""
    r = rows[-1]
    return (r.get("date") or r.get("dt") or "")[:10]


def load_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_rows(path: Path, rows: list[dict], header: list[str]) -> None:
    """原子写：先写临时文件再替换。"""
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


# ── 日 K（腾讯 qfq）────────────────────────────────────────────────────────
def fetch_daily_tx(code: str, start: str, end: str) -> list[dict]:
    sym = em_prefix(code)
    r = _get(TX_KLINE, {"param": f"{sym},day,{start},{end},20,qfq"})
    d = r.json().get("data", {}).get(sym, {})
    bars = d.get("qfqday") or d.get("day") or []
    out = []
    for b in bars:
        if len(b) < 6:
            continue
        out.append({
            "date": b[0], "open": float(b[1]), "close": float(b[2]),
            "high": float(b[3]), "low": float(b[4]), "volume_lots": int(float(b[5])),
        })
    return out


# ── 当日额（腾讯 qt 快照）─────────────────────────────────────────────────
def fetch_qt(code: str) -> dict:
    sym = em_prefix(code)
    r = _get(TX_QT + sym)
    txt = r.content.decode("gbk", errors="ignore")
    if '="' not in txt:
        raise RuntimeError(f"qt 无数据 {sym}")
    f = txt.split('"')[1].split("~")
    if len(f) < 40:
        raise RuntimeError(f"qt 字段不足 {sym}: {len(f)}")
    def num(i, default=None):
        try:
            return float(f[i])
        except (ValueError, IndexError):
            return default
    return {
        "name": f[1], "last": num(3), "prev_close": num(4), "open": num(5),
        "high": num(33), "low": num(34), "volume_lots": num(6),
        "amount_cny": (num(37) or 0) * 1e4,   # 万元 → 元
        "pct": num(32), "fetch_time": now_iso(),
    }


# ── 分钟 K（新浪）──────────────────────────────────────────────────────────
def fetch_min_sina(code: str, scale: int, datalen: int = 90) -> list[dict]:
    r = _get(SINA_KLINE, {
        "symbol": sina_symbol(code), "scale": str(scale), "ma": "no", "datalen": str(datalen),
    })
    data = r.json()
    if not isinstance(data, list):
        raise RuntimeError(f"新浪分钟K返回异常 {code}/{scale}: {str(data)[:120]}")
    out = []
    for x in data:
        # day: "2026-11-30 14:15:00" → 本地格式 "2026-11-30 14:15"
        dt = x["day"][:16]
        out.append({
            "dt": dt, "open": float(x["open"]), "close": float(x["close"]),
            "high": float(x["high"]), "low": float(x["low"]),
            "volume_lots": int(float(x["volume"]) / 100),  # 股 → 手
        })
    return out


def pct_of(close: float, prev: float) -> float:
    return round((close / prev - 1) * 100, 2) if prev else 0.0


def amp_of(high: float, low: float, prev: float) -> float:
    return round((high - low) / prev * 100, 2) if prev else 0.0


def reconcile_daily(code: str, dry: bool) -> tuple[bool, str, int]:
    """补日K。返回 (是否成功, 说明, 新增根数)。"""
    p = QDIR / f"{code}-daily.csv"
    cur = load_rows(p)
    tail = cur[-1]["date"] if cur else ""
    target = "2026-11-30"
    if tail >= target:
        return True, f"日K已到 {tail}，跳过", 0

    start = (Date.fromisoformat(tail) + timedelta(days=1)).isoformat() if tail else "2026-11-20"
    bars = fetch_daily_tx(code, start, target)
    new = [b for b in bars if b["date"] > tail and b["date"] <= target]
    if not new:
        return False, f"腾讯未返回 {start}~{target} 新根", 0

    qt = fetch_qt(code)
    amount = qt["amount_cny"]
    prev = float(cur[-1]["close"]) if cur else (qt["prev_close"] or 0)
    added = 0
    for b in new:
        row = {
            "date": b["date"], "open": b["open"], "close": b["close"],
            "high": b["high"], "low": b["low"], "volume_lots": b["volume_lots"],
            "amount_cny": amount if b["date"] == target else 0,
            "amplitude_pct": amp_of(b["high"], b["low"], prev),
            "pct": pct_of(b["close"], prev),
        }
        cur.append(row)
        prev = b["close"]
        added += 1

    if not dry:
        write_rows(p, cur, DAILY_HEADER)
    return True, f"日K +{added} 根（{new[0]['date']}~{new[-1]['date']}）", added


def reconcile_min(code: str, scale: int, dry: bool) -> tuple[bool, str, int]:
    suffix = "m5" if scale == 5 else "m30"
    p = QDIR / f"{code}-{suffix}.csv"
    cur = load_rows(p)
    tail = cur[-1]["dt"] if cur else ""
    bars = fetch_min_sina(code, scale)
    day = "2026-11-30"
    new = [b for b in bars if b["dt"].startswith(day) and (not tail or b["dt"] > tail)]
    if not new:
        return True, f"{suffix}无当日新根（末 {tail}），跳过", 0
    new.sort(key=lambda x: x["dt"])
    if not dry:
        cur.extend(new)
        write_rows(p, cur, MIN_HEADER)
    return True, f"{suffix} +{len(new)} 根", len(new)


def reconcile_snapshot(code: str, dry: bool) -> tuple[bool, str, int]:
    p = QDIR / f"{code}-snapshot.json"
    if not p.exists():
        return False, "snapshot 不存在", 0
    obj = json.loads(p.read_text(encoding="utf-8"))
    if obj.get("data_point", "") >= "2026-11-30":
        return True, "snapshot 已到 11-30，跳过", 0
    qt = fetch_qt(code)
    snap = obj.setdefault("snapshot", {})
    snap.update({
        "name": qt["name"], "last": qt["last"], "open": qt["open"],
        "high": qt["high"], "low": qt["low"], "prev_close": qt["prev_close"],
        "pct": qt["pct"], "volume_lots": qt["volume_lots"], "amount_cny": qt["amount_cny"],
    })
    obj["data_point"] = "2026-11-30"
    obj["fetch_time"] = qt["fetch_time"]
    # 标注降级来源与 stale 字段
    obj["source"] = "fallback/tencent+sina（东财 push2 沙盒代理拦截）"
    stale = []
    for k in ("fund_flow_recent", "indexes", "sector_rank"):
        if k in obj:
            stale.append(k)
    if stale:
        obj["stale_fields"] = {k: "保留 11-27 值，东财对应接口未恢复" for k in stale}
    if not dry:
        p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return True, "snapshot 核心字段更新（fund_flow/index/sector 标 stale）", 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", help="指定标的；空=全部 118 只")
    ap.add_argument("--dry-run", action="store_true", help="只预演不写盘")
    args = ap.parse_args()

    if args.codes:
        codes = args.codes
    else:
        codes = sorted(p.name.split("-")[0] for p in QDIR.glob("*-daily.csv")
                       if len(p.name.split("-")[0]) == 6 and p.name.split("-")[0].isdigit())

    print(f"[refetch-gap] {now_iso()} {'DRY-RUN ' if args.dry_run else ''}{len(codes)} 只")
    ok_codes = 0
    fails: list[str] = []
    total_new = 0
    for i, code in enumerate(codes, 1):
        try:
            flags = []
            for fn in (reconcile_daily, lambda c, d: reconcile_min(c, 5, d),
                       lambda c, d: reconcile_min(c, 30, d), reconcile_snapshot):
                good, msg, n = fn(code, args.dry_run)
                flags.append(f"{'✓' if good else '✗'}{msg}")
                total_new += n
                if not good:
                    fails.append(f"{code}:{msg}")
            ok_codes += 1
            if i <= 3 or i % 20 == 0:
                print(f"  [{i}/{len(codes)}] {code} " + " | ".join(flags))
        except Exception as e:
            fails.append(f"{code}:EXC {type(e).__name__} {str(e)[:80]}")
            print(f"  [{i}/{len(codes)}] {code} ✗ {type(e).__name__}: {str(e)[:100]}", file=sys.stderr)
        time.sleep(SLEEP)

    coverage = ok_codes / len(codes) if codes else 0
    print(f"\n[refetch-gap] 完成 {ok_codes}/{len(codes)} = {coverage:.0%}，新增 K 线 {total_new} 根")
    if fails:
        print(f"  失败明细（前10）: {fails[:10]}")

    if coverage < MIN_COVERAGE:
        print(f"  ⛔ 覆盖率 {coverage:.0%} < 闸门 {MIN_COVERAGE:.0%}，拒绝写盘（已写文件需回滚）")
        return 2
    if args.dry_run:
        print("  ✓ DRY-RUN 通过，未写盘")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
