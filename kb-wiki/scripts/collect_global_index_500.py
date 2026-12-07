#!/usr/bin/env python3
"""收割网页抓取落盘结果中的东财全球指数周K，按 date 去重合并。

数据源：东方财富 push2his kline (klt=102, fields2=f51..f56)
说明：东财全球指数 volume 恒为 0，amount/exchange 记 0，方向计算走 ignore_zero_volume 口径。
不臆造数据：仅解析真实抓取结果，不覆盖已有 12 个 ready 指数。
"""
from __future__ import annotations

import glob
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "wiki/06-invest/04-meta/quotes/global-index-week/all-week.json"
TOOL_ROOT = Path.home() / ".workbuddy" / "projects"

# 东财 secid 代码 -> 知识库内部代码（与 global-index-universe.csv 对齐）
EM_TO_CODE = {
    "GDAXI": "deDAX",
    "FTSE": "gbFTSE",
    "FCHI": "frCAC40",
    "N225": "jpN225",
    "KS11": "krKOSPI",
    "SENSEX": "inSENSEX",
    "AS51": "auAS200",
    "STI": "em.100.STI",
    "TSX": "caTSX",
}
TARGET = 600


def harvest() -> dict[str, dict[str, dict]]:
    found: dict[str, dict[str, dict]] = {v: {} for v in EM_TO_CODE.values()}
    paths = sorted(TOOL_ROOT.glob("**/tool-results/chatcmpl-tool-*-render.txt"))
    for path in paths:
        try:
            outer = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception:
            continue
        content = outer.get("content") or ""
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict) and isinstance(item.get("text"), str):
                    parts.append(item["text"])
            content = "\n".join(parts)
        elif not isinstance(content, str):
            content = str(content)
        for em_code, sym in EM_TO_CODE.items():
            pattern = r'"code":"' + re.escape(em_code) + r'".*?"klines":\[(.*?)\]'
            match = re.search(pattern, content, re.S)
            if not match:
                continue
            try:
                lines = json.loads("[" + match.group(1) + "]")
            except Exception:
                continue
            for line in lines:
                parts = str(line).split(",")
                if len(parts) < 6 or not re.match(r"^\d{4}-\d{2}-\d{2}$", parts[0]):
                    continue
                try:
                    found[sym][parts[0]] = {
                        "date": parts[0],
                        "open": float(parts[1]),
                        "last": float(parts[2]),
                        "high": float(parts[3]),
                        "low": float(parts[4]),
                        "volume": float(parts[5]) if parts[5] else 0,
                        "amount": 0,
                        "exchange": "0.00",
                    }
                except ValueError:
                    continue
    return found


def main() -> None:
    store = json.loads(STORE.read_text(encoding="utf-8"))
    found = harvest()
    added = 0
    for sym, bars in sorted(found.items()):
        if not bars:
            continue
        prev = store.get(sym, {})
        merged = ({x["date"]: x for x in prev} if isinstance(prev, list) else dict(prev))
        new = 0
        for date, bar in bars.items():
            if date not in merged:
                new += 1
            merged[date] = bar
        out = sorted(merged.values(), key=lambda x: x["date"], reverse=True)[:TARGET]
        store[sym] = out
        added += new
        dates = [x["date"] for x in out]
        print(f"{sym:<12} {len(out):>4} 根 (新增 {new:>3})  {dates[-1]} → {dates[0]}")
    STORE.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"总新增节点 {added}｜周K库码数 {len(store)}")


if __name__ == "__main__":
    main()
