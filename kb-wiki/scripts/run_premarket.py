#!/usr/bin/env python3
"""万华化学盘前一键链路：抓取 → 加权结论 → 落盘（供 launchd / automation 调用）。

为什么要有统一入口
    fetch 与 build 分两支脚本便于单独调试，但定时任务不该记住两个命令和参数顺序。
    本入口固定顺序：fetch（联网，失败如实记录）→ build（基于已落盘 factors 出结论），
    任一步失败都以非 0 退出码结束，便于 launchd 日志与 automation 失败可见。

用法
  python3 scripts/run_premarket.py                      # 当日完整链路
  python3 scripts/run_premarket.py --date 2026-12-03    # 指定归属日（补跑）
  python3 scripts/run_premarket.py --days 3             # 回溯窗口
  python3 scripts/run_premarket.py --skip-fetch         # 只用已落盘 factors 重算结论
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = sys.executable


def run(script: str, extra: list[str]) -> int:
    cmd = [PY, str(HERE / script), *extra]
    print(f"$ {' '.join(cmd)}", flush=True)
    r = subprocess.run(cmd, cwd=str(HERE.parent))
    return r.returncode


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="归属日 YYYY-MM-DD")
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--skip-fetch", action="store_true", help="跳过抓取，只重算结论")
    args = ap.parse_args()

    day = args.date or date.today().isoformat()
    common = ["--date", day]
    if not args.skip_fetch:
        rc = run("fetch_premarket_factors.py", common + ["--days", str(args.days)])
        if rc != 0:
            print(f"[FATAL] 抓取失败（exit={rc}），不基于残缺数据出结论", file=sys.stderr)
            return rc
    rc = run("build_premarket_brief.py", common)
    if rc != 0:
        print(f"[FATAL] 结论生成失败（exit={rc}）", file=sys.stderr)
        return rc
    print(f"[OK] 盘前链路完成 {day}：04-meta/premarket/{day}-factors.json → "
          "13-market-views/600309-premarket-brief.md + 600309-monthly-holiday-calendar.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
