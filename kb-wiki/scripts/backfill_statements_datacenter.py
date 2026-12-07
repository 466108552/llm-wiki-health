#!/usr/bin/env python3
"""只走 datacenter-web 补 statements.csv（绕开被代理挡的 push2）。

背景（2026-12-01）：fetch_financials.py 混用 push2（行情/板块）与 datacenter-web
（财报三表）。沙盒里 push2 被挡 → 整个脚本在 fetch_quote 阶段就退出，财报主表
（走 datacenter-web，可用）根本没跑到。本脚本复用它的 _f10/fetch_statements，
只补 statements.csv，不碰 quotes/peers（那两张表由 backfill_quotes_from_snapshot
和原有数据负责）。

用法：
  python3 scripts/backfill_statements_datacenter.py 920579 002979 ...
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_financials as ff  # noqa: E402
from lib_sec import secucode  # noqa: E402

OUT = ff.OUT_DIR / "statements.csv"


def main() -> None:
    codes = [c.zfill(6) for c in sys.argv[1:]]
    if not codes:
        sys.exit("需给代码列表")
    rows = list(csv.DictReader(OUT.open(encoding="utf-8-sig")))
    have = {r["code"] for r in rows}
    added, failed = [], []
    for code in codes:
        if code in have:
            continue
        try:
            rec = ff.fetch_statements(code, secucode(code))
            if not rec.get("report_date"):
                failed.append((code, "无报告期"))
                continue
            rec["fetch_time"] = "2026-12-01T23:25:00+08:00"
            rec["source"] = "东财 RPT_LICO_FN_CPD + 三表（datacenter-web 单通道，绕开 push2）"
            added.append(rec)
            print(f"OK {code} {rec['report_date']} 营收{rec['revenue_yi']}亿 归母{rec['net_profit_yi']}亿", flush=True)
        except Exception as e:  # noqa: BLE001
            failed.append((code, f"{type(e).__name__}: {str(e)[:60]}"))
            print(f"ERR {code} {failed[-1][1]}", flush=True)
    if added:
        cols = list(rows[0].keys()) if rows else list(added[0].keys())
        with OUT.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in rows + added:
                w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})
        print(f"写入 {len(added)} 行 → {OUT}")
    if failed:
        print("失败:", failed, file=sys.stderr)


if __name__ == "__main__":
    main()
