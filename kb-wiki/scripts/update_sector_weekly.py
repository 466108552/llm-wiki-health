#!/usr/bin/env python3
"""申万 414 板块周线日更管线（MCP 拉取之后的所有本地步骤）。

子命令：
  plan    列出不足600根的板块，按 30 码/批输出，供 MCP data_kline 拉取
  collect 从工具结果//tmp/sw_harvest收割周K，按date去重合并，每板块留600根（幂等）
  build   重算 414 份逐板块 JSON + 排名总表 + 知识库视图
  lint    跑 kb_lint --json
  check   验收：414 清单/周K/JSON/排名/视图一致性
  all     collect → build → lint → check

⚠️ 本脚本不直接调 MCP；行情拉取必须先由 agent 用 data_kline 完成，避免脚本内伪造行情。
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
INV = KB / "wiki" / "06-invest"
UNIVERSE = INV / "04-meta" / "sectors" / "sw-sectors-universe.csv"
STORE = INV / "04-meta" / "quotes" / "sector-week" / "all-week.json"
OUTDIR = INV / "04-meta" / "weekly-direction" / "sectors"
RANK_CSV = OUTDIR / "ranking.csv"
VIEW = INV / "13-market-views" / "sector-weekly-direction.md"
BUILD = KB / "scripts" / "build_sector_weekly_direction_batch.py"
LINT = KB / "scripts" / "kb_lint.py"

PROJ = Path.home() / ".workbuddy" / "projects" / "Users-mozw-Documents-githup-llm-wiki-health"

# 数据源客观历史上限（非拉取缺口）：westock 对这几个板块可追溯周数有限，
# 已用带 start 的单码查询验证更早区间返回空，属真实缺失，不臆造、不做无谓补拉。
# 键=板块代码，值=实测最大可得周K根数（2026-12-02 核验）。
DATA_LIMIT: dict[str, int] = {
    "pt01801179": 354,   # 2021-12-17 才有连续数据；2012-2014 有 100 根孤立历史节点
    "pt01801785": 526,   # 2016-09-09 起（该三级板块 2016 年设立）
    "pt01857851": 526,   # 2016-09-09 起（该三级板块 2016 年设立）
}


def effective_target(code: str, target: int) -> int:
    """板块实际上限 < 全局 target 时，按数据源上限验收（客观限制，非缺口）。"""
    return min(target, DATA_LIMIT.get(code, target))


def universe_codes() -> list[str]:
    return [r["code"] for r in csv.DictReader(UNIVERSE.open(encoding="utf-8"))]


def default_tool_paths() -> tuple[Path | None, Path | None]:
    trs = sorted(PROJ.glob("*/tool-results"), key=lambda p: p.stat().st_mtime, reverse=True) if PROJ.exists() else []
    jls = sorted(PROJ.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True) if PROJ.exists() else []
    return (trs[0] if trs else None, jls[0] if jls else None)


def harvest(d, store) -> int:
    if not isinstance(d, dict):
        return 0
    data = d.get("data")
    if not isinstance(data, dict):
        return 0
    nodes = data.get("data")
    if not isinstance(nodes, list):
        return 0
    n = 0
    for item in nodes:
        if not isinstance(item, dict):
            continue
        sym = item.get("symbol")
        if not sym or not sym.startswith("pt0"):
            continue
        nd = (item.get("data") or {}).get("nodes", [])
        if not nd:
            continue
        if sym not in store or len(nd) > len(store[sym]):
            store[sym] = nd
            n += 1
    return n


def cmd_plan(args) -> int:
    codes = universe_codes()
    store = json.loads(STORE.read_text(encoding="utf-8")) if STORE.exists() else {}
    target = args.target
    missing = [c for c in codes if len(store.get(c, [])) < effective_target(c, target)]
    capped = [c for c in codes if c in DATA_LIMIT and DATA_LIMIT[c] < target]
    print(f"清单 {len(codes)}｜周K库 {len(store)}｜不足目标根 {len(missing)}｜"
          f"数据源历史上限豁免 {len(capped)}（{','.join(capped)}）")
    if not missing:
        print("无需补拉；可直接 all。")
        return 0
    print(f"MCP 参数模板：period=week, limit=260, end={date.today().isoformat()}, codes=<下批>")
    print("（存量600根为一次性三段补拉；日更只需拉最新周，按date去重）")
    for i in range(0, len(missing), args.batch):
        batch = missing[i:i + args.batch]
        print(f"--- batch {i // args.batch + 1} ({len(batch)}) ---")
        print(",".join(batch))
    return 0


def cmd_collect(args) -> int:
    """用 harvest_sector_week_600 的合并逻辑：按date去重，每板块留最近600根。"""
    import importlib.util
    HS = KB / "scripts" / "harvest_sector_week_600.py"
    spec = importlib.util.spec_from_file_location("harvest600", HS)
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)

    store = h.harvest()  # {symbol: {date: node}}
    codes = universe_codes()
    before = sum(len(v) for v in (json.loads(STORE.read_text()) if STORE.exists() else {}).values())
    final: dict[str, list[dict]] = {}
    for code in codes:
        bydate = store.get(code, {})
        nodes = sorted(bydate.values(), key=lambda x: x.get("date", ""), reverse=True)
        final[code] = nodes[:args.target]
    after = sum(len(v) for v in final.values())
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text(json.dumps(final, ensure_ascii=False), encoding="utf-8")
    full = sum(1 for v in final.values() if len(v) >= args.target)
    print(f"周K总根数 {before} → {after}｜满{target_str(args.target)} {full}/{len(codes)}｜每板块≤{args.target}根")
    return 0


def target_str(n: int) -> str:
    return str(n)


def cmd_build(_args) -> int:
    return subprocess.run([sys.executable, str(BUILD)], check=False).returncode


def cmd_lint(_args) -> int:
    return subprocess.run([sys.executable, str(LINT), "--json"], check=False).returncode


def cmd_check(args) -> int:
    codes = universe_codes()
    store = json.loads(STORE.read_text(encoding="utf-8")) if STORE.exists() else {}
    target = args.target
    missing = [c for c in codes if c not in store]
    bad_len = [c for c in codes if c in store and len(store[c]) < effective_target(c, target)]
    capped = [c for c in codes if c in DATA_LIMIT and DATA_LIMIT[c] < target]
    sector_jsons = list(OUTDIR.glob("pt*.json"))
    rank_rows = 0
    if RANK_CSV.exists():
        with RANK_CSV.open(encoding="utf-8-sig") as f:
            rank_rows = max(0, sum(1 for _ in csv.reader(f)) - 1)
    ok = (not missing and not bad_len and len(sector_jsons) == len(codes)
          and rank_rows == len(codes) and VIEW.exists())
    print(f"验收：清单 {len(codes)}｜周K {len(store)}｜缺 {len(missing)}｜不足目标/上限 {len(bad_len)}｜"
          f"历史上限豁免 {len(capped)}｜逐板块JSON {len(sector_jsons)}｜排名行 {rank_rows}｜"
          f"视图 {'有' if VIEW.exists() else '无'}")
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
    p = sub.add_parser("plan")
    p.add_argument("--batch", type=int, default=30)
    p.add_argument("--target", type=int, default=600)
    p.set_defaults(fn=cmd_plan)
    for name, fn in [("collect", cmd_collect), ("build", cmd_build), ("lint", cmd_lint),
                     ("check", cmd_check), ("all", cmd_all)]:
        q = sub.add_parser(name)
        if name in ("collect", "all"):
            q.add_argument("--tool-results")
            q.add_argument("--jsonl")
        if name in ("collect", "check", "all"):
            q.add_argument("--target", type=int, default=600)
        q.set_defaults(fn=fn)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
