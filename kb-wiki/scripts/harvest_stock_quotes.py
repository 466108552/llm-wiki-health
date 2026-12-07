#!/usr/bin/env python3
"""收割个股 data_kline 落盘结果（周线/日线），按 code + date 去重合并。

westock data_kline 批量返回：
{"data":{"data":[{"symbol":..,"data":{"nodes":[...]}}],"errors":[]}}
大结果落盘到 tool-results/mcp-westock-mcp-data_kline-*.txt（纯 JSON）。

周期判别（落盘文件不含 period 参数）：按同一 symbol 的相邻节点中位间隔——
- 周线：相邻约 7 天（中位 >= 5 天）
- 日线：相邻约 1~3 天（中位 < 5 天）
据此把每个 (symbol, nodes) 归入周K或日K，再按 date 去重合并，
按 date 倒序保留目标根数（周 500 / 日 1000）。

⚠️ 不臆造行情：只解析真实落盘结果，只保留 universe 内 180 只 code。
"""
from __future__ import annotations

import json
import statistics
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect_stock_quotes as cq  # noqa: E402

PROJ = Path.home() / ".workbuddy" / "projects" / "Users-mozw-Documents-githup-llm-wiki-health"


def parse_day(s: str) -> date:
    return date.fromisoformat(s[:10])


def median_gap(nodes: list[dict]) -> float:
    ds = sorted({parse_day(n["date"]) for n in nodes if n.get("date")})
    gaps = [(b - a).days for a, b in zip(ds, ds[1:])]
    return statistics.median(gaps) if gaps else 0.0


def load_json(txt: str):
    t = txt.strip()
    if not t:
        return None
    try:
        return json.loads(t)
    except Exception:
        return None


def main() -> int:
    codes = cq.all_codes()
    allowed = {r["westock"] for r in codes}
    # 每个 symbol 的原始节点池（去重前）
    week_pool: dict[str, dict[str, dict]] = {c: {} for c in allowed}
    day_pool: dict[str, dict[str, dict]] = {c: {} for c in allowed}

    files = sorted(PROJ.glob("**/tool-results/mcp-westock-mcp-data_kline-*.txt"))
    nfiles = nrec = 0
    for path in files:
        outer = load_json(path.read_text(encoding="utf-8"))
        if not outer:
            continue
        d = outer.get("data")
        if not isinstance(d, dict):
            continue
        payload = d.get("data")
        if not isinstance(payload, list):
            continue
        nfiles += 1
        for item in payload:
            if not isinstance(item, dict) or not isinstance(item.get("data"), dict):
                continue
            sym = item.get("symbol")
            if sym not in allowed:
                continue
            nodes = item["data"].get("nodes", [])
            if not nodes:
                continue
            nrec += 1
            gap = median_gap(nodes)
            target = week_pool if gap >= 5 else day_pool
            for n in nodes:
                dt = n.get("date")
                if dt:
                    target[sym][dt] = n

    out_week = {c: sorted(v.values(), key=lambda x: x["date"], reverse=True)[:cq.TARGET_WEEK]
                for c, v in week_pool.items() if v}
    out_day = {c: sorted(v.values(), key=lambda x: x["date"], reverse=True)[:cq.TARGET_DAY]
               for c, v in day_pool.items() if v}
    cq.WEEK_DIR.mkdir(parents=True, exist_ok=True)
    cq.DAY_DIR.mkdir(parents=True, exist_ok=True)
    cq.WEEK_STORE.write_text(json.dumps(out_week, ensure_ascii=False), encoding="utf-8")
    cq.DAY_STORE.write_text(json.dumps(out_day, ensure_ascii=False), encoding="utf-8")

    fullw = sum(1 for v in out_week.values() if len(v) >= cq.TARGET_WEEK)
    fulld = sum(1 for v in out_day.values() if len(v) >= cq.TARGET_DAY)
    print(f"扫描落盘文件 {nfiles} 个 / 有效记录 {nrec} 条")
    print(f"周K {len(out_week)}/{len(codes)} 码（满{cq.TARGET_WEEK}根 {fullw}）｜"
          f"日K {len(out_day)}/{len(codes)} 码（满{cq.TARGET_DAY}根 {fulld}）")
    # 周期判别抽样
    sample = list(out_week)[:3] + list(out_day)[:3]
    for c in sample:
        w = len(out_week.get(c, []))
        dd = len(out_day.get(c, []))
        print(f"  {c}: 周{w} 日{dd}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
