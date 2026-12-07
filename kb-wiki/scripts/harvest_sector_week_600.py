#!/usr/bin/env python3
"""从 tool-results 收割所有板块周K，按 symbol 合并去重，每板块保留最近600根。

用法：
  python3 scripts/harvest_sector_week_600.py [--dry]
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TR = Path.home() / (
    ".workbuddy/projects/Users-mozw-Documents-githup-llm-wiki-health/"
    "93bc914b-9a13-401f-ab35-878113d40e47/tool-results"
)
AGENT_HARVEST = Path("/tmp/sw_harvest")
UNIVERSE = ROOT / "wiki/06-invest/04-meta/sectors/sw-sectors-universe.csv"
OUT = ROOT / "wiki/06-invest/04-meta/quotes/sector-week/all-week.json"
TARGET = 600


def load_nodes_file(p: Path) -> dict[str, list[dict]]:
    try:
        d = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return {}
    data = d.get("data") if isinstance(d, dict) else None
    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return {}
    out: dict[str, list[dict]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        sym = item.get("symbol")
        if not sym or not str(sym).startswith("pt0"):
            continue
        nodes = (item.get("data") or {}).get("nodes", [])
        if isinstance(nodes, list) and nodes:
            out[str(sym)] = nodes
    return out


def harvest() -> dict[str, dict[str, dict]]:
    """返回 {symbol: {date: node}}"""
    store: dict[str, dict[str, dict]] = defaultdict(dict)
    # 递归扫描整个会话目录：历史分段拉取结果部分落在 subagents/<agent>/tool-results/，
    # 只扫 TR 顶层会漏掉 43 个分段文件，导致每码只剩 ~60 根、
    # 周K库从 248k 根骤降到 64k 根（2026-12-04 事故）。
    files = sorted(TR.parent.rglob("mcp-westock-mcp-data_kline-*.txt"))
    if AGENT_HARVEST.exists():
        files += sorted(AGENT_HARVEST.glob("*.json")) + sorted(AGENT_HARVEST.glob("*.txt"))
    print("harvest_files", len(files))
    for p in files:
        for sym, nodes in load_nodes_file(p).items():
            for n in nodes:
                date = n.get("date")
                if not date:
                    continue
                store[sym][date] = n
    return store


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    codes = [r["code"] for r in csv.DictReader(UNIVERSE.open(encoding="utf-8"))]
    store = harvest()
    print(f"harvested_symbols {len(store)} / universe {len(codes)}")

    final: dict[str, list[dict]] = {}
    stats = []
    for code in codes:
        bydate = store.get(code, {})
        # 原始为降序(新->旧)；按date降序排列后取前TARGET根
        nodes = sorted(bydate.values(), key=lambda x: x.get("date", ""), reverse=True)
        zero = sum(1 for n in nodes if float(n.get("volume") or 0) == 0)
        valid_from = next(
            (n["date"] for n in nodes if float(n.get("volume") or 0) > 0), None
        )
        final[code] = nodes[:TARGET]
        stats.append((code, len(nodes), len(final[code]), zero, valid_from))

    full = sum(1 for s in stats if s[2] >= TARGET)
    print(f"full_600 {full}/{len(codes)}")
    print(
        "bar_dist",
        {n: sum(1 for s in stats if s[2] == n) for n in sorted({s[2] for s in stats})},
    )
    print("total_bars", sum(s[2] for s in stats))
    print("zero_volume_bars", sum(s[3] for s in stats))
    print("volume_valid_from_sample", stats[0][4], "last", stats[-1][4])
    missing = [s[0] for s in stats if s[2] < TARGET]
    if missing:
        print("missing_count", len(missing), "first", missing[:20])

    if not args.dry:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(final, ensure_ascii=False), encoding="utf-8")
        print("written", OUT, OUT.stat().st_size)


if __name__ == "__main__":
    main()
