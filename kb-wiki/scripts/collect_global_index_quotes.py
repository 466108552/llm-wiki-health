#!/usr/bin/env python3
"""从会话记录收割全球指数行情：日K累积 + 周K累积（幂等）。

只取 ready 状态的指数；watch 状态只登记缺口，不伪造数据。
data_kline 的美股/A股指数仅支持日K，本脚本按自然周聚合；
中国香港指数直接取周K。未收盘当前周保留但由指标脚本排除统计。
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_weekly_direction as bwd  # noqa: E402

KB = bwd.KB
INV = bwd.INV
UNIVERSE = INV / "04-meta" / "sectors" / "global-index-universe.csv"
DAY_DIR = INV / "04-meta" / "quotes" / "global-index-day"
WEEK_DIR = INV / "04-meta" / "quotes" / "global-index-week"
DAY_STORE = DAY_DIR / "all-day.json"
WEEK_STORE = WEEK_DIR / "all-week.json"
PROJ = Path.home() / ".workbuddy" / "projects" / "Users-mozw-Documents-githup-llm-wiki-health"


def rows() -> list[dict]:
    return list(csv.DictReader(UNIVERSE.open(encoding="utf-8-sig")))


def call_args(call: dict) -> dict:
    a = call.get("arguments")
    if isinstance(a, str):
        try:
            a = json.loads(a)
        except Exception:
            return {}
    if not isinstance(a, dict):
        return {}
    if "data_kline" in str(a.get("toolName", "")) and isinstance(a.get("params"), dict):
        return a["params"]
    return a


def load_result_json(txt: str):
    t = txt.strip()
    if t.startswith("{"):
        try:
            return json.loads(t)
        except Exception:
            return None
    m = re.search(r"saved to:?\s*(\S+?\.(?:txt|json))(?:\s|\n|$)", t)
    if m:
        p = Path(m.group(1))
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                return None
    return None


def harvest(nodes: list, store: dict, allowed: set[str]) -> int:
    n = 0
    for item in nodes or []:
        if not isinstance(item, dict):
            continue
        sym = item.get("symbol")
        if sym not in allowed:
            continue
        nd = (item.get("data") or {}).get("nodes", [])
        if not nd:
            continue
        if sym not in store or len(nd) > len(store[sym]):
            store[sym] = nd
            n += 1
    return n


def main() -> int:
    rs = rows()
    ready = [r for r in rs if r["status"] == "ready"]
    allowed = {r["code"] for r in ready}
    day_store = json.loads(DAY_STORE.read_text(encoding="utf-8")) if DAY_STORE.exists() else {}
    week_store = json.loads(WEEK_STORE.read_text(encoding="utf-8")) if WEEK_STORE.exists() else {}

    jls = sorted(PROJ.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True) if PROJ.exists() else []
    if not jls:
        print("未找到会话记录，无法收割", file=sys.stderr)
        return 2
    jl = jls[0]

    calls: dict[str, dict] = {}
    for line in jl.open(encoding="utf-8"):
        if '"type":"function_call"' not in line:
            continue
        try:
            o = json.loads(line)
        except Exception:
            continue
        if o.get("type") == "function_call":
            calls[o.get("callId")] = call_args(o)

    nday = nweek = 0
    for line in jl.open(encoding="utf-8"):
        try:
            o = json.loads(line)
        except Exception:
            continue
        if o.get("type") != "function_call_result":
            continue
        a = calls.get(o.get("callId"), {})
        period = a.get("period")
        if period not in ("day", "week"):
            continue
        out = o.get("output")
        txt = out.get("text") if isinstance(out, dict) else None
        if not txt:
            continue
        d = load_result_json(txt)
        if not d:
            continue
        payload = d.get("data") or {}
        if isinstance(payload, dict) and "nodes" in payload:
            code = a.get("code")
            items = [{"symbol": code, "data": payload}] if code else []
        else:
            items = payload.get("data", []) if isinstance(payload, dict) else []
        if not isinstance(items, list):
            continue
        if period == "day":
            nday += harvest(items, day_store, allowed)
        else:
            nweek += harvest(items, week_store, allowed)

    # 日K → 周K（仅 ready 且 fetch_mode=mcp_day_agg）
    for r in ready:
        if r["fetch_mode"] != "mcp_day_agg":
            continue
        code = r["code"]
        if code not in day_store:
            continue
        daily = sorted(
            [{"date": n["date"], "open": n["open"], "close": n["last"],
              "high": n["high"], "low": n["low"], "volume_lots": n.get("volume") or 0}
             for n in day_store[code] if n.get("date") and n.get("last")],
            key=lambda x: x["date"],
        )
        bars = bwd.aggregate_weekly(daily)
        nodes = [{"date": b["date"], "open": b["open"], "last": b["close"],
                  "high": b["high"], "low": b["low"], "volume": b["volume"]}
                 for b in bars[::-1]]
        if nodes and (code not in week_store or len(nodes) > len(week_store[code])):
            week_store[code] = nodes

    day_store = {k: v for k, v in day_store.items() if k in allowed}
    week_store = {k: v for k, v in week_store.items() if k in allowed}
    DAY_DIR.mkdir(parents=True, exist_ok=True)
    WEEK_DIR.mkdir(parents=True, exist_ok=True)
    DAY_STORE.write_text(json.dumps(day_store, ensure_ascii=False), encoding="utf-8")
    WEEK_STORE.write_text(json.dumps(week_store, ensure_ascii=False), encoding="utf-8")

    missing = [r["code"] for r in ready if r["code"] not in week_store]
    print(f"日K {len(day_store)} 码（新增 {nday}）→ {DAY_STORE.relative_to(KB)}")
    print(f"周K {len(week_store)}/{len(ready)} 码（新增 {nweek}）→ {WEEK_STORE.relative_to(KB)}")
    if missing:
        print(f"缺周K：{missing}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
