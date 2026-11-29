#!/usr/bin/env python3
"""指数行情日更 —— 04-meta/indexes/{code}-{ohlcv,m5}.csv

为什么要单独一个脚本
--------------------
大盘九法（build_index_qiankun.py）原本自取自算：`--fetch` 时才联网。它挂在
`group: page` 下，而 page 组默认不跑（要 --with-pages），结果**指数数据从来没
进入过日更** —— 2026-11-30 查 refresh-state.json，`index_qiankun` 为 null，
页面上的日K 停在上一次手动执行。数据层的事不该由页面脚本兼管，故拆出来：

  fetch_index_quotes.py   只取数、只写 04-meta/indexes/（本脚本）
  build_index_qiankun.py  只判读、只写页面与 04-meta/index-qiankun/*.json

四个序列一起更，不只是两个主指数
--------------------------------
上证/深证做九法判读；沪深300/创业板只做**广度参照**（§1.2 谁在涨）。
参照序列若停在旧日期，广度排序会拿不同时点的涨跌幅做比较 —— 这种错不报错。
沪深300 还要额外承担「最近交易日是哪天」的基准，供判读脚本核对各序列有没有掉队。

**不动** `{code}-daily.csv`（三列 date/close/pct）
--------------------------------------------------
那个文件是 build_market_stage.py 的产物与输入，列格式不同，这里只写
`-ohlcv.csv`（九列）与 `-m5.csv`（六列）。

用法
----
  python3 scripts/fetch_index_quotes.py                # 四个序列全刷
  python3 scripts/fetch_index_quotes.py --codes 000001 # 只刷一个
  python3 scripts/fetch_index_quotes.py --no-m5        # 只刷日K（省一次请求）
  python3 scripts/fetch_index_quotes.py --dry-run      # 只看，不写盘
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
IDXDIR = KB / "wiki" / "06-invest" / "04-meta" / "indexes"
MANIFEST = IDXDIR / "_fetch_manifest.json"

try:
    from zoneinfo import ZoneInfo
    CST = ZoneInfo("Asia/Shanghai")
except Exception:                                            # noqa: BLE001
    CST = None

# (code, 名称, secid, 是否取 5min, 角色)
SERIES = [
    ("000001", "上证指数", "1.000001", True, "九法判读"),
    ("399001", "深证成指", "0.399001", True, "九法判读"),
    ("000300", "沪深300", "1.000300", False, "广度参照 + 最近交易日基准"),
    ("399006", "创业板指", "0.399006", False, "广度参照"),
]

DAILY_BARS = 500          # 与 quotes 同口径；250 根会截断缠论/长窗口统计
M5_BARS = 1488            # 东财 klt=5 硬上限 = 31 个交易日，要不到更多

DAILY_HEADER = ["date", "open", "close", "high", "low",
                "volume_lots", "amount_cny", "amplitude_pct", "pct"]
M5_HEADER = ["dt", "open", "close", "high", "low", "volume_lots"]


def now() -> datetime:
    return datetime.now(CST) if CST else datetime.now()


def load_json(p: Path) -> dict:
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8")) or {}
    except Exception:                                        # noqa: BLE001
        return {}


def last_date(p: Path, col: str = "date") -> str | None:
    """取 CSV 末行日期。用 csv 读而不用 tail：BOM 与空行都踩过。"""
    if not p.exists():
        return None
    try:
        with p.open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    except Exception:                                        # noqa: BLE001
        return None
    if not rows:
        return None
    return (rows[-1].get(col) or "")[:10] or None


def write_daily(p: Path, rows: list[dict]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(DAILY_HEADER)
        for r in rows:
            w.writerow([r["date"], r["open"], r["close"], r["high"], r["low"],
                        r["volume_lots"], r["amount_cny"],
                        r.get("amplitude_pct"), r.get("pct")])


def write_m5(p: Path, rows: list[dict]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(M5_HEADER)
        for r in rows:
            w.writerow([r["dt"], r["open"], r["close"], r["high"], r["low"],
                        r["volume_lots"]])


def update_manifest(entries: dict[str, dict]) -> None:
    """合并写 manifest —— 绝不能整份覆盖。

    同一份 _fetch_manifest.json 里还有 build_market_stage.py 写的
    `000300-daily.csv`（三列格式）。整份覆盖会把它删掉，而那个文件的
    记录是「指数同步数据可复现」的唯一线索。
    """
    man = load_json(MANIFEST) or {"files": {}}
    man.setdefault("files", {}).update(entries)
    man["built_at"] = now().isoformat(timespec="seconds")
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", nargs="*", help="只刷这些代码（默认四个全刷）")
    ap.add_argument("--no-m5", action="store_true", help="只刷日K，不取 5min")
    ap.add_argument("--bars", type=int, default=DAILY_BARS, help="日K根数，默认 500")
    ap.add_argument("--dry-run", action="store_true", help="只打印，不写盘")
    args = ap.parse_args()

    try:
        from fetch_quotes import fetch_daily, fetch_m5
    except Exception as e:                                   # noqa: BLE001
        print(f"无法 import fetch_quotes：{type(e).__name__}: {e}", file=sys.stderr)
        return 1

    targets = [s for s in SERIES if not args.codes or s[0] in args.codes]
    if not targets:
        print(f"未知代码 {args.codes}，可选 {[s[0] for s in SERIES]}", file=sys.stderr)
        return 1

    entries: dict[str, dict] = {}
    fails: list[str] = []
    lasts: dict[str, str | None] = {}

    # 先把**现有**末根记下来：新拉的退步了要报警，而不是静默覆盖
    for code, _name, _secid, _m5, _role in SERIES:
        lasts[code] = last_date(IDXDIR / f"{code}-ohlcv.csv")

    for code, name, secid, want_m5, role in targets:
        want_m5 = want_m5 and not args.no_m5
        try:
            daily, bad = fetch_daily(secid, args.bars)
        except Exception as e:                               # noqa: BLE001
            fails.append(f"{name}{code} 日K：{type(e).__name__}: {e}")
            print(f"❌ {name} {code} 日K 抓取失败：{type(e).__name__}: {e}", file=sys.stderr)
            continue
        if len(daily) < 100:
            fails.append(f"{name}{code} 日K 只回 {len(daily)} 根")
            print(f"❌ {name} {code} 日K 只回 {len(daily)} 根，不写盘（宁缺不假）", file=sys.stderr)
            continue

        dpath = IDXDIR / f"{code}-ohlcv.csv"
        m5path = IDXDIR / f"{code}-m5.csv"
        prev_last = lasts.get(code)
        new_last = daily[-1]["date"]

        # 末根退步 = 接口给了更早的窗口，或本地文件比接口还新 —— 两种都不该默默接受
        regress = bool(prev_last and new_last < prev_last)
        note = ""
        if regress:
            note = f"末根倒退：本地 {prev_last} → 接口 {new_last}，保留本地不覆盖"
            print(f"⚠️ {name} {code} {note}", file=sys.stderr)

        m5 = []
        if want_m5:
            try:
                m5 = fetch_m5(secid, M5_BARS)
            except Exception as e:                           # noqa: BLE001
                print(f"⚠️ {name} {code} 5min 抓取失败（日K 照写）：{type(e).__name__}: {e}",
                      file=sys.stderr)

        m5_tail = ""
        if m5:
            m5_tail = f"，5min {len(m5)} 根 → {m5[-1]['dt'][:10]}"
        pct = daily[-1].get("pct")
        msg = (f"{name} {code}：日K {len(daily)} 根 → **{new_last}**"
               f"{f' {pct:+.2f}%' if pct is not None else ''}"
               f"{m5_tail or '（参照不取 5min）'}")

        if not args.dry_run and not regress:
            write_daily(dpath, daily)
            if m5:
                write_m5(m5path, m5)

        ent = {
            "name": name,
            "secid": secid,
            "role": role,
            "daily_bars": len(daily),
            "first_date": daily[0]["date"],
            "last_date": new_last,
            "fetched_at": now().isoformat(timespec="seconds"),
            "source": "东财 push2his kline klt=101 fqt=1（指数日K）",
        }
        if m5:
            ent.update({
                "m5_bars": len(m5),
                "m5_days": len({r["dt"][:10] for r in m5}),
                "m5_first": m5[0]["dt"][:10],
                "m5_last": m5[-1]["dt"][:10],
                "m5_source": "东财 push2his kline klt=5（硬上限 1488 根 ≈ 31 个交易日）",
                "files": [dpath.name, m5path.name],
            })
        else:
            ent["files"] = [dpath.name]
        if bad:
            ent["repaired_dates"] = len(bad)
        entries[dpath.name] = ent
        print(("  [dry-run] " if args.dry_run else "  ") + msg)
        time.sleep(0.2)                                      # 四个请求不必抢

    if args.dry_run:
        print("\n[dry-run] 不写盘")
        return 0

    if entries:
        update_manifest(entries)

    # ── 掉队检查：以沪深300 为「最近交易日」基准（同一接口、同一批） ──
    # 只在全量跑时判：--codes 只刷一只，其余序列本来就该停在原地，不是掉队。
    bench = last_date(IDXDIR / "000300-ohlcv.csv") or lasts.get("000300")
    if bench and not args.codes:
        behind = []
        for code, name, _secid, _m5, _role in SERIES:
            ld = last_date(IDXDIR / f"{code}-ohlcv.csv")
            if ld and ld < bench:
                behind.append(f"{name}{code} {ld}")
        if behind:
            print(f"⚠️ 有序列落后于沪深300 {bench}：" + "、".join(behind)
                  + "（页面会显式标注滞后，不静默混用）", file=sys.stderr)

    if fails:
        print("\n" + "；".join(fails), file=sys.stderr)
        return 1
    print(f"\n写盘 → {IDXDIR.relative_to(KB)}"
          f"（本次 {len(entries)}/{len(SERIES)} 个序列"
          + ("，5min 已跳过" if args.no_m5 else "")
          + "）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
