#!/usr/bin/env python3
"""申万 414 板块周线方向指标批量计算与排名总表。

输入：
  04-meta/sectors/sw-sectors-universe.csv        （414 个申万一级/二级/三级板块）
  04-meta/quotes/sector-week/all-week.json       （data_kline period=week 累积库）

输出：
  04-meta/weekly-direction/sectors/{code}.json   （逐板块，可复核 weekly_rows）
  04-meta/weekly-direction/sectors/ranking.csv   （全量排名总表，UTF-8 BOM）
  04-meta/weekly-direction/sectors/ranking.json  （机器可读总表）
  13-market-views/sector-weekly-direction.md     （知识库只读视图）

口径完全复用 build_weekly_direction.py：周实体判红绿、最近摆动低点为锚、
当前未收盘周不计数、数量项 + 量能项合成 [-2,+2] 方向分。只判方向，不荐股。

数据质量：westock 板块周K 在 2026-07-03 / 2026-12-02 两个周末节点 low=0，
若不处理会被误判成摆动低点；本脚本把 low<=0 替换为 min(open, close, high)，
并在逐板块 JSON 的 data_quality.low_imputed 记录具体周。
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_weekly_direction as bwd  # noqa: E402

INV = bwd.INV
UNIVERSE = INV / "04-meta" / "sectors" / "sw-sectors-universe.csv"
WEEKSTORE = INV / "04-meta" / "quotes" / "sector-week" / "all-week.json"
OUTDIR = INV / "04-meta" / "weekly-direction" / "sectors"
RANK_CSV = OUTDIR / "ranking.csv"
RANK_JSON = OUTDIR / "ranking.json"
VIEW = INV / "13-market-views" / "sector-weekly-direction.md"

LEVEL_CN = {"sw1": "申万一级", "sw2": "申万二级", "sw3": "申万三级"}
LABEL_ORDER = ["多方强势", "偏多", "中性", "偏空", "空方强势"]


def esc(x) -> str:
    return str(x).replace("|", "\\|")


def clean_bars(nodes: list[dict]) -> tuple[list[dict], list[str]]:
    bars = bwd.nodes_to_weekly(nodes)
    imputed: list[str] = []
    for b in bars:
        if b["low"] <= 0:
            b["low"] = min(x for x in (b["open"], b["close"], b["high"]) if x > 0)
            imputed.append(b["week"])
    return bars, imputed


def sort_key(r: dict) -> tuple:
    ratio = r["volume"]["ratio"]
    return (
        -r["score"]["total"],
        -(ratio if ratio is not None else -1),
        -r["window"]["share_diff_pct"],
    )


def write_view(rows: list[dict], generated_at: str, as_of: str) -> None:
    by_level = Counter(r["level"] for r in rows)
    by_label = Counter(r["score"]["label"] for r in rows)
    line = ["| 排名 | 层级 | 代码 | 名称 | 低点周 | 红:绿 | 占比差 | 量能比 | 方向分 | 标签 |",
            "|---:|---|---|---|---|---:|---:|---:|---:|---|"]
    for r in rows:
        w = r["window"]
        line.append(
            f"| {r['rank']} | {LEVEL_CN.get(r['level'], r['level'])} | {r['code']} | {esc(r['name'])} | "
            f"{r['anchor']['week']} | {w['red']}:{w['green']} | {w['share_diff_pct']:+.1f}pct | "
            f"{r['volume']['ratio'] if r['volume']['ratio'] is not None else '—'}× | "
            f"{r['score']['total']:+d} | {r['score']['label']} |"
        )
    label_counts = " · ".join(f"{k} {by_label.get(k, 0)}" for k in LABEL_ORDER)
    # 数据源客观历史上限的板块（不足600根但非拉取缺口），动态标注
    capped_rows = [r for r in rows if r["data_quality"].get("bars", 600) < 600]
    capped_note = ""
    if capped_rows:
        detail = "；".join(
            f"{r['name']} {r['code']} {r['data_quality']['bars']}根"
            for r in capped_rows
        )
        capped_note = (
            f"\n> **数据源历史上限豁免**：{len(capped_rows)} 个板块不足 600 根，"
            f"已用带 `start` 单码查询验证更早区间返回空，属真实缺失、不臆造、不做无谓补拉。{detail}。\n"
        )
    text = f"""---
title: "申万 414 板块周线方向排名"
aliases: [申万板块周线排名, 板块方向总表, 414板块周线]
tags: [kind:view, invest:foundation, meta:navigation]
created: 2026-12-02
updated: 2026-12-02
status: published
type: overview
layer: L5
domain: general
member: family
confidence: medium
generated_by: scripts/build_sector_weekly_direction_batch.py
---

# 申万 414 板块周线方向排名

> [!NOTE] **只读聚合视图**：机械计算，不荐股、不给买卖点（R1/R6）。只回答「上一次低点周→当前周，红K是否更多、红K是否放量」这一方向问题。
> 数据时点：{as_of}（周K，当前周未收盘不计数）｜生成时间：{generated_at}
> 数据源：腾讯自选股 MCP `data_kline(period=week)`，每板块分段拉取合并至 600 根周K（2021-12 起）；清单与抓取时点见 `04-meta/sectors/sw-sectors-universe.csv`。{capped_note}
## 1. 覆盖范围与排序口径

- 覆盖：申万一级 {by_level.get('sw1', 0)} · 二级 {by_level.get('sw2', 0)} · 三级 {by_level.get('sw3', 0)}，共 {len(rows)} 个板块。
- 方向分：数量项（红绿占比差 > 10pct 为 +1、< -10pct 为 -1）+ 量能项（红K均量/绿K均量 > 1.20 为 +1、< 0.83 为 -1），取值 -2 ~ +2。
- 排序：**总分降序 → 量能比降序 → 数量占比差降序**。这是机械排序，不是强弱排序，更不是买入排序。
- 分布：{label_counts}。
- 数据质量：① 每板块 600 根周K（分段拼接：end=2026-12-02/2021-12-01/2016-12-01）；② 2021-12-03 之前板块指数接口 `volume=0`（无量K），**量能比只用 `volume>0` 的周**，红绿K数量仍按全部已收盘周统计；③ 对 `low<=0` 的异常周K按 `min(open, close, high)` 回填低点（防止假摆动低点）。三项均记入逐板块 JSON `data_quality`。

## 2. 全量排名

> 机器可读总表：`04-meta/weekly-direction/sectors/ranking.csv` / `ranking.json`；逐板块明细：`04-meta/weekly-direction/sectors/{{code}}.json`。
> 板块量能单位不跨板块比较，量能比只在同一板块内部可比。

{chr(10).join(line)}

## 3. 边界

1. 只看方向，不进乾坤九法双闸门、不进价值闸门；不输出买卖指令（R1/R6）。
2. 九法的「量」是首根 5min 短窗口，本表是周量比长窗口，两者并列不混用。
3. 低点周需后 2 周确认，起点是事后可见；当前周未收盘，不计入红绿数量与量能统计。
4. 申万三级板块数量多、成分窄，方向分噪音高于一级板块；同名跨层级不可直接横比绝对点位。

## 关联
- [[wiki/06-invest/03-foundation/weekly-direction-indicator|周线方向指标（方法与阈值）]]
- [[wiki/06-invest/13-market-views/_index|市场/行业/板块窗口索引]]
- [[wiki/06-invest/13-market-views/market|市场水位窗口]]
"""
    VIEW.write_text(text, encoding="utf-8")


def main() -> int:
    universe = list(csv.DictReader(UNIVERSE.open(encoding="utf-8")))
    store = json.loads(WEEKSTORE.read_text(encoding="utf-8"))
    missing = [r["code"] for r in universe if r["code"] not in store]
    if missing:
        print(f"缺周K：{len(missing)} 个，请先补拉：{missing[:10]}", file=sys.stderr)
        return 2

    OUTDIR.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    imputed_total = 0
    for r in universe:
        code = r["code"]
        bars, imputed = clean_bars(store[code])
        if len(bars) < 12:
            print(f"跳过 {code} {r['name']}：周K不足 {len(bars)} 根", file=sys.stderr)
            continue
        imputed_total += len(imputed)
        res = bwd.compute(bars, r["name"], ignore_zero_volume=True)
        volume_zero_total = sum(1 for b in bars if b["volume"] <= 0)
        valid_from = next((b["week"] for b in bars if b["volume"] > 0), None)
        payload = {
            "code": code,
            "name": r["name"],
            "level": r["level"],
            "sector_code": r["sector_code"],
            "source": {
                "provider": "westock MCP data_kline",
                "period": "week",
                "limit": 600,
                "segments": ["end=2026-12-02 limit=260", "end=2021-12-01 limit=260",
                             "end=2016-12-01 limit=90"],
                "universe_fetch": r.get("fetched_at"),
                "raw": "04-meta/quotes/sector-week/all-week.json",
            },
            "data_quality": {
                "bars": len(bars),
                "volume_zero_bars": volume_zero_total,
                "volume_valid_from": valid_from,
                "volume_note": "2021-12-03 之前板块指数接口 volume=0；量能比只用 volume>0 的周",
                "low_imputed": imputed,
                "low_imputed_note": "low<=0 按 min(open, close, high) 回填，避免假摆动低点",
            },
            **res,
        }
        (OUTDIR / f"{code}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        rows.append(payload)

    rows.sort(key=sort_key)
    for i, r in enumerate(rows, 1):
        r["rank"] = i
        r["level_rank"] = sum(1 for x in rows[:i] if x["level"] == r["level"])

    csv_fields = [
        "rank", "level_rank", "level", "code", "name", "as_of", "current_week",
        "anchor_week", "weeks_back", "closed_weeks", "red", "green", "doji",
        "share_diff_pct", "red_avg", "green_avg", "vol_ratio", "q", "v", "total", "label",
    ]
    with RANK_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(csv_fields)
        for r in rows:
            w.writerow([
                r["rank"], r["level_rank"], LEVEL_CN.get(r["level"], r["level"]),
                r["code"], r["name"], r["as_of"], r["current_week"]["week"],
                r["anchor"]["week"], r["anchor"]["weeks_back"], r["window"]["closed_weeks"],
                r["window"]["red"], r["window"]["green"], r["window"]["doji"],
                r["window"]["share_diff_pct"], r["volume"]["red_avg"], r["volume"]["green_avg"],
                r["volume"]["ratio"], r["score"]["quantity"], r["score"]["volume"],
                r["score"]["total"], r["score"]["label"],
            ])

    generated_at = bwd.now_iso()
    as_of = rows[0]["as_of"] if rows else "—"
    summary = {
        "generated_at": generated_at,
        "as_of": as_of,
        "source": "westock MCP data_kline period=week 分段合并600根",
        "method": "build_weekly_direction.compute；方向分=数量项+量能项，范围[-2,+2]",
        "sort": "total desc, vol_ratio desc, share_diff_pct desc",
        "count": len(rows),
        "low_imputed_total": imputed_total,
        "label_counts": dict(Counter(r["score"]["label"] for r in rows)),
        "level_counts": dict(Counter(r["level"] for r in rows)),
        "rows": rows,
    }
    RANK_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_view(rows, generated_at, as_of)

    print(f"逐板块JSON {len(rows)} 份 → {OUTDIR.relative_to(bwd.KB)}")
    print(f"排名总表 → {RANK_CSV.relative_to(bwd.KB)} / {RANK_JSON.relative_to(bwd.KB)}")
    print(f"知识库视图 → {VIEW.relative_to(bwd.KB)}")
    print(f"方向分布 {summary['label_counts']}｜异常低点回填 {imputed_total} 处")
    return 0


if __name__ == "__main__":
    sys.exit(main())
