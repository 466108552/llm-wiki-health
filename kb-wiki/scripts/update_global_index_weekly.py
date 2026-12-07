#!/usr/bin/env python3
"""全球主要大盘指数周线日更管线（MCP 拉取之后的所有本地步骤）。

子命令：
  plan    输出待拉取代码与参数（美股/A股 day 400，港指 week 60）
  collect 收割会话记录中的 data_kline 到日K/周K累积库
  build   重算逐指数 JSON + 排名总表 + 知识库视图
  lint    跑 kb_lint --json
  check   验收 12 ready / 9 日K / 12 周K / 12 JSON / 12 排名行
  all     collect → build → lint → check

脚本不直接调 MCP；行情必须由 agent 用 data_kline 获取，避免伪造。
2026-12-02 起：周K深度目标 1000 根；6 个指数受数据源上限豁免（见 collect_global_index_1000.DATA_LIMIT）。
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect_global_index_1000 import DATA_LIMIT, TARGET, EM_TARGET, effective_target  # noqa: E402

KB = Path(__file__).resolve().parents[1]
INV = KB / "wiki" / "06-invest"
UNIVERSE = INV / "04-meta" / "sectors" / "global-index-universe.csv"
DAY_STORE = INV / "04-meta" / "quotes" / "global-index-day" / "all-day.json"
WEEK_STORE = INV / "04-meta" / "quotes" / "global-index-week" / "all-week.json"
OUTDIR = INV / "04-meta" / "weekly-direction" / "global"
RANK_CSV = OUTDIR / "ranking.csv"
VIEW = INV / "13-market-views" / "global-index-weekly-direction.md"
COLLECT = KB / "scripts" / "collect_global_index_1000.py"
BUILD = KB / "scripts" / "build_global_index_direction.py"
LINT = KB / "scripts" / "kb_lint.py"


def ready_rows() -> list[dict]:
    return [r for r in csv.DictReader(UNIVERSE.open(encoding="utf-8-sig")) if r["status"] == "ready"]


def cmd_plan(_args) -> int:
    rows = ready_rows()
    today = date.today().isoformat()
    em_rows = [r for r in rows if r["fetch_mode"] == "eastmoney_week"]
    ws_rows = [r for r in rows if r["fetch_mode"] != "eastmoney_week"]
    full = [r for r in ws_rows if effective_target(r["code"]) == TARGET]
    limited = [r for r in ws_rows if effective_target(r["code"]) < TARGET]
    print(f"ready {len(rows)}｜westock目标 {TARGET} 根｜东财组目标 >{EM_TARGET} 根｜拉取截止 {today}")
    print(f"westock满目标 {len(full)}｜上限豁免 {len(limited)}｜东财组 {len(em_rows)}")
    for r in limited:
        print(f"  {r['code']} {r['name']}: 上限 {effective_target(r['code'])} 根")
    print("--- 日更增量：美股/A股 data_kline period=day limit=400 end=today；港指 period=week 增量 ---")
    print("--- 东财组：push2his klt=102 lmt=280 分段 end=today / end=20210729；收割 collect_global_index_500.py ---")
    print("--- 深度补历史（仅首次/缺口）：用 collect_global_index_1000.py 收割分段，按 date 去重 ---")
    return 0


def run(path: Path, extra: list[str] | None = None) -> int:
    return subprocess.run([sys.executable, str(path), *(extra or [])], check=False).returncode


def cmd_collect(_args) -> int:
    return run(COLLECT)


def cmd_build(_args) -> int:
    return run(BUILD)


def cmd_lint(_args) -> int:
    return run(LINT, ["--json"])


def cmd_check(_args) -> int:
    rows = ready_rows()
    day = json.loads(DAY_STORE.read_text(encoding="utf-8")) if DAY_STORE.exists() else {}
    week = json.loads(WEEK_STORE.read_text(encoding="utf-8")) if WEEK_STORE.exists() else {}
    code_set = {r["code"] for r in rows}
    j = [p for p in OUTDIR.glob("*.json") if p.stem in code_set]
    rank_rows = 0
    if RANK_CSV.exists():
        with RANK_CSV.open(encoding="utf-8-sig") as f:
            rank_rows = max(0, sum(1 for _ in csv.reader(f)) - 1)
    expect_day = sum(1 for r in rows if r["fetch_mode"] == "mcp_day_agg")
    # 深度验收：westock 组按 1000 根/数据源上限，东财 9 国组按 >500 根
    def insufficient(r: dict) -> bool:
        got = len(week.get(r["code"], []))
        want = effective_target(r["code"], r["fetch_mode"])
        if r["fetch_mode"] == "eastmoney_week":
            return got <= want  # 用户口径：>500 根，严格大于
        return got < want

    short = [(r["code"], len(week.get(r["code"], [])), effective_target(r["code"], r["fetch_mode"]))
             for r in rows if insufficient(r)]
    full = sum(1 for r in rows if len(week.get(r["code"], [])) >= TARGET)
    limited = sum(1 for r in rows
                  if r["fetch_mode"] != "eastmoney_week"
                  and TARGET > len(week.get(r["code"], [])) >= effective_target(r["code"], r["fetch_mode"]))
    em_ok = sum(1 for r in rows
                if r["fetch_mode"] == "eastmoney_week"
                and len(week.get(r["code"], [])) > EM_TARGET)
    ok = (len(rows) >= 12 and len(day) >= expect_day and set(week) == code_set
          and len(j) == len(rows) and rank_rows == len(rows) and VIEW.exists() and not short)
    print(f"验收：ready {len(rows)}｜日K {len(day)}/{expect_day}｜周K {len(week)}/{len(rows)}｜"
          f"满{TARGET}根 {full}｜westock上限豁免 {limited}｜东财>{EM_TARGET}根 {em_ok}｜"
          f"逐指数JSON {len(j)}｜排名行 {rank_rows}｜视图 {'有' if VIEW.exists() else '无'}")
    if short:
        for c, got, want in short:
            print(f"  不足：{c} {got}/{want}")
    print("结果：PASS" if ok else "结果：FAIL")
    return 0 if ok else 1


def cmd_all(args) -> int:
    for fn in (cmd_collect, cmd_build, cmd_lint, cmd_check):
        rc = fn(args)
        if rc:
            return rc
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in [("plan", cmd_plan), ("collect", cmd_collect), ("build", cmd_build),
                     ("lint", cmd_lint), ("check", cmd_check), ("all", cmd_all)]:
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
