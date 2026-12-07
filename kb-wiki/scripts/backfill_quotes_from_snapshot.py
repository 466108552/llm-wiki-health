#!/usr/bin/env python3
"""从 04-meta/quotes/*-snapshot.json 回填 financials/quotes.csv（只补缺失行）。

背景（2026-12-01）：东财 push2 被沙盒代理挡，新标的用 ingest_stock.py 走
腾讯 qt + 新浪降级通道，行情落在 quotes/*-snapshot.json。但 build_asset_pages.py
的 block_basic 读的是 financials/quotes.csv（东财通道产物），两个源没打通 →
新页「最新价/PE/市值」全空。本脚本补这个链路，不覆盖已有行。

用法：
  python3 scripts/backfill_quotes_from_snapshot.py 920579 002979 ...
  python3 scripts/backfill_quotes_from_snapshot.py --all   # 所有有 snapshot 但 quotes.csv 缺行的
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
META = KB / "wiki/06-invest/04-meta"
QDIR = META / "quotes"
OUT = META / "financials/quotes.csv"

COLS = ["code", "name", "price", "pe_dyn", "pb", "total_mv_yi",
        "float_mv_yi", "chg_pct", "board_code", "fetch_time"]


def rnd(v, nd=2):
    try:
        return round(float(v), nd) if v is not None else ""
    except (TypeError, ValueError):
        return ""


def main() -> None:
    args = sys.argv[1:]
    rows = list(csv.DictReader(OUT.open(encoding="utf-8-sig")))
    have = {r["code"] for r in rows}
    if args and args[0] == "--all":
        targets = [p.stem.replace("-snapshot", "") for p in sorted(QDIR.glob("*-snapshot.json"))]
    else:
        targets = args
    added = []
    for code in targets:
        if code in have:
            continue
        p = QDIR / f"{code}-snapshot.json"
        if not p.exists():
            print(f"SKIP {code}: 无 snapshot", file=sys.stderr)
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        s = d.get("snapshot") or {}
        added.append(dict(
            code=code, name=s.get("name") or d.get("name") or code,
            price=rnd(s.get("last")), pe_dyn=rnd(s.get("pe_ttm")), pb=rnd(s.get("pb")),
            total_mv_yi=rnd((s.get("mkt_cap_cny") or 0) / 1e8) if s.get("mkt_cap_cny") else "",
            float_mv_yi=rnd((s.get("float_cap_cny") or 0) / 1e8) if s.get("float_cap_cny") else "",
            chg_pct=rnd(s.get("pct")), board_code=d.get("board") or "",
            fetch_time=d.get("data_point") or "",
        ))
    if not added:
        print("无需回填（目标行均已存在）")
        return
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows + added)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(buf.getvalue(), encoding="utf-8-sig")
    tmp.replace(OUT)
    print(f"回填 {len(added)} 行 → {OUT.relative_to(KB)}")
    for r in added:
        print(f"  {r['code']} {r['name']} 价{r['price']} PE{r['pe_dyn']} 市值{r['total_mv_yi']}亿")


if __name__ == "__main__":
    main()
