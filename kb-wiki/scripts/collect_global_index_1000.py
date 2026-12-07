#!/usr/bin/env python3
"""收割全球指数周K到每码 1000 根（幂等，按 date 去重合并分段）。

- 港股/美股/A股：直接周K分段（westock data_kline period=week，带 end/start 分段）
- 美股若仅日K可得：日K分段累积后按自然周聚合（与 build_weekly_direction.aggregate_weekly 同口径）
- 只取 ready 指数；watch 不伪造数据
- 输出 global-index-week/all-week.json，每码最多 1000 根（按 date 倒序保留最近）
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
TARGET = 1000

# 数据源客观上限（最低保证根数）：指数发布晚 / 接口历史起点限制，无法补到 1000 根。
# check 用 len >= 该值验收；满 1000 的码也列在这里便于集中维护。
# 2026-12-02 实测：A股/中国香港主板与美股纳指/标普接近上限，美股道指/纳指100/创业板/科创50受起点限制。
DATA_LIMIT: dict[str, int] = {
    "sh000001": 1000, "sz399001": 1000, "sh000300": 1000,
    "hkHSI": 1000, "hkHSCEI": 1000, "hkHSCCI": 1000,
    "usINX": 989, "usIXIC": 939, "usDJI": 916, "usNDX": 987,
    "sz399006": 849, "sh000688": 357,
}
DATA_LIMIT_REASON: dict[str, str] = {
    "sz399006": "创业板指2010-06发布，westock周K最早2010-06-04",
    "sh000688": "科创50指数2020-01发布，westock周K最早2020-01-03",
    "usDJI": "westock美股历史最早2009-05（早期volume=0）",
    "usIXIC": "westock美股历史最早2008-06（早期volume=0）",
    "usINX": "westock美股历史最早2008-01（早期volume=0）",
    "usNDX": "westock美股历史最早2008-01（早期volume=0）",
}


# 2026-12-02 新增：欧洲/亚太/北美 9 国指数走东财周K，目标深度 >500 根（实得约 560 根）。
EM_TARGET = 500


def effective_target(code: str, fetch_mode: str = "") -> int:
    """该指数按数据源口径应达到的最低保证根数。"""
    if fetch_mode == "eastmoney_week":
        return EM_TARGET
    return DATA_LIMIT.get(code, TARGET)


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
    # 工具超长结果会被改写成 "Output has been saved to /path/file.txt."，
    # 路径后可能紧跟句号/引号而非空白，故只锚定到扩展名即可。
    m = re.search(r"saved to:?\s*(\S+?\.(?:txt|json))", t)
    if m and Path(m.group(1)).exists():
        try:
            return json.loads(Path(m.group(1)).read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def merge(nodes: list, store: dict[str, dict[str, dict]], allowed: set[str]) -> int:
    """按 date 去重合并 nodes 到 store[code][date]。"""
    n = 0
    for item in nodes or []:
        if not isinstance(item, dict):
            continue
        sym = item.get("symbol")
        if sym not in allowed:
            continue
        nd = (item.get("data") or {}).get("nodes", [])
        for x in nd:
            if not x.get("date"):
                continue
            if x["date"] not in store[sym]:
                store[sym][x["date"]] = x
                n += 1
    return n


def main() -> int:
    rs = rows()
    ready = [r for r in rs if r["status"] == "ready"]
    allowed = {r["code"] for r in ready}
    day_store: dict[str, dict[str, dict]] = {k: {x["date"]: x for x in v}
                                             for k, v in (json.loads(DAY_STORE.read_text()).items()
                                                          if DAY_STORE.exists() else [])}
    week_store: dict[str, dict[str, dict]] = {k: {x["date"]: x for x in v}
                                              for k, v in (json.loads(WEEK_STORE.read_text()).items()
                                                           if WEEK_STORE.exists() else [])}
    for c in allowed:
        day_store.setdefault(c, {})
        week_store.setdefault(c, {})

    jls = sorted(PROJ.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True) if PROJ.exists() else []
    if not jls:
        print("未找到会话记录", file=sys.stderr)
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
            items = [{"symbol": code, "data": payload}] if code in allowed else []
        else:
            items = payload.get("data", []) if isinstance(payload, dict) else []
        if not isinstance(items, list):
            continue
        if period == "day":
            nday += merge(items, day_store, allowed)
        else:
            nweek += merge(items, week_store, allowed)

    # 日K → 周K（仅 fetch_mode=mcp_day_agg 且日K更长时覆盖）
    for r in ready:
        code = r["code"]
        if r["fetch_mode"] != "mcp_day_agg" or not day_store[code]:
            continue
        daily = sorted(
            [{"date": n["date"], "open": n["open"], "close": n["last"],
              "high": n["high"], "low": n["low"], "volume_lots": n.get("volume") or 0}
             for n in day_store[code].values() if n.get("date") and n.get("last")],
            key=lambda x: x["date"],
        )
        bars = bwd.aggregate_weekly(daily)
        for b in bars:
            node = {"date": b["date"], "open": b["open"], "last": b["close"],
                    "high": b["high"], "low": b["low"], "volume": b["volume"]}
            week_store[code].setdefault(b["date"], node)

    # 落盘：按 date 倒序保留 TARGET 根
    out_day = {k: sorted(v.values(), key=lambda x: x["date"], reverse=True)[:5000]
               for k, v in day_store.items() if k in allowed}
    out_week = {k: sorted(v.values(), key=lambda x: x["date"], reverse=True)[:TARGET]
                for k, v in week_store.items() if k in allowed}
    DAY_DIR.mkdir(parents=True, exist_ok=True)
    WEEK_DIR.mkdir(parents=True, exist_ok=True)
    DAY_STORE.write_text(json.dumps(out_day, ensure_ascii=False), encoding="utf-8")
    WEEK_STORE.write_text(json.dumps(out_week, ensure_ascii=False), encoding="utf-8")

    full = sum(1 for v in out_week.values() if len(v) >= TARGET)
    print(f"日K {len(out_day)} 码（新增节点 {nday}）｜周K {len(out_week)}/{len(ready)} 码（新增节点 {nweek}）")
    for r in ready:
        c = r["code"]
        v = out_week.get(c, [])
        print(f"  {c:<12} {len(v):>5} 根  {v[-1]['date'] if v else '-'} → {v[0]['date'] if v else '-'}")
    print(f"满 {TARGET} 根：{full}/{len(ready)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
