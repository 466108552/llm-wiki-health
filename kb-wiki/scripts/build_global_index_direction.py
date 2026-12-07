#!/usr/bin/env python3
"""全球主要大盘指数周线方向指标（与申万板块同一算法）。

输入：04-meta/sectors/global-index-universe.csv + 04-meta/quotes/global-index-week/all-week.json
输出：04-meta/weekly-direction/global/{code}.json + ranking.csv/json + 13-market-views/global-index-weekly-direction.md

口径完全复用 build_weekly_direction.compute；watch 状态指数不伪造数据，只登记缺口。
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_weekly_direction as bwd  # noqa: E402
from collect_global_index_1000 import (  # noqa: E402
    DATA_LIMIT, DATA_LIMIT_REASON, TARGET, EM_TARGET, effective_target,
)

INV = bwd.INV
UNIVERSE = INV / "04-meta" / "sectors" / "global-index-universe.csv"
WEEKSTORE = INV / "04-meta" / "quotes" / "global-index-week" / "all-week.json"
OUTDIR = INV / "04-meta" / "weekly-direction" / "global"
RANK_CSV = OUTDIR / "ranking.csv"
RANK_JSON = OUTDIR / "ranking.json"
VIEW = INV / "13-market-views" / "global-index-weekly-direction.md"
LABEL_ORDER = ["多方强势", "偏多", "中性", "偏空", "空方强势"]


def esc(x) -> str:
    return str(x).replace("|", "\\|")


def clean_bars(nodes: list[dict]) -> tuple[list[dict], list[str]]:
    bars = bwd.nodes_to_weekly(nodes)
    imputed = []
    for b in bars:
        if b["low"] <= 0:
            b["low"] = min(x for x in (b["open"], b["close"], b["high"]) if x > 0)
            imputed.append(b["week"])
    return bars, imputed


def sort_key(r: dict) -> tuple:
    ratio = r["volume"]["ratio"]
    return (-r["score"]["total"], -(ratio if ratio is not None else -1),
            -r["window"]["share_diff_pct"])


def write_view(rows: list[dict], watch: list[dict], generated_at: str) -> None:
    by_label = Counter(r["score"]["label"] for r in rows)
    by_region = Counter(r["region"] for r in rows)
    region_text = " / ".join(f"{k} {v}" for k, v in sorted(by_region.items()))
    full = [r for r in rows if r["data_quality"]["bars"] >= r["data_quality"]["target"]]
    # 上限例外只列 westock 组未达 1000 根者；东财组按 >500 根目标不算例外
    limited = [r for r in rows
               if r["source"]["fetch_mode"] != "eastmoney_week" and r["data_quality"]["bars"] < TARGET]
    lines = ["| 排名 | 国家/地区 | 代码 | 指数 | 周K根数 | 数据时点 | 低点周 | 红:绿 | 占比差 | 量能比 | 方向分 | 标签 |",
             "|---:|---|---|---:|---|---|---|---:|---:|---:|---:|---|"]
    for r in rows:
        w = r["window"]
        lines.append(
            f"| {r['rank']} | {esc(r['country'])} | {r['code']} | {esc(r['name'])} | "
            f"{r['data_quality']['bars']} | {r['as_of']} | "
            f"{r['anchor']['week']} | {w['red']}:{w['green']} | {w['share_diff_pct']:+.1f}pct | "
            f"{r['volume']['ratio'] if r['volume']['ratio'] is not None else '—'}× | "
            f"{r['score']['total']:+d} | {r['score']['label']} |"
        )
    watch_lines = ["| 国家/地区 | 代码 | 指数 | 状态 | 数据缺口 |", "|---|---|---|---|---|"]
    for r in watch:
        watch_lines.append(
            f"| {esc(r['country'])} | {r['code']} | {esc(r['name'])} | {r['volume_status']} | {esc(r['note'])} |"
        )
    label_counts = " · ".join(f"{k} {by_label.get(k, 0)}" for k in LABEL_ORDER)
    def _codes(items: list[dict]) -> str:
        return "、".join(f"{r['code']}" for r in sorted(items, key=lambda x: x["code"]))

    full_1000 = [r for r in full
                 if r["source"]["fetch_mode"] != "eastmoney_week" and r["data_quality"]["bars"] >= TARGET]
    full_em = [r for r in full if r["source"]["fetch_mode"] == "eastmoney_week"]
    full_cap = [r for r in full
                if r["source"]["fetch_mode"] != "eastmoney_week" and r["data_quality"]["bars"] < TARGET]
    full_codes = (f"满{TARGET}根 {len(full_1000)}（{_codes(full_1000)}）｜"
                  f"东财>{EM_TARGET}根 {len(full_em)}（{_codes(full_em)}）｜"
                  f"按上限达标 {len(full_cap)}（{_codes(full_cap)}）")
    limited_lines = "\n".join(
        f"- {r['name']}（{r['code']}）：{r['data_quality']['bars']} 根 — "
        f"{r['data_quality'].get('source_limit_note') or DATA_LIMIT_REASON.get(r['code'], '数据源上限')}"
        for r in sorted(limited, key=lambda x: x["data_quality"]["bars"])
    )
    text = f"""---
title: "全球主要大盘指数周线方向排名"
aliases: [全球大盘周线, 全球指数方向, global-index-weekly]
tags: [kind:view, invest:foundation, meta:navigation]
created: 2026-12-02
updated: 2026-12-02
status: published
type: overview
layer: L5
domain: general
member: family
confidence: medium
generated_by: scripts/build_global_index_direction.py
---

# 全球主要大盘指数周线方向排名

> [!NOTE] **只读聚合视图**：与 [[wiki/06-invest/03-foundation/weekly-direction-indicator|周线方向指标]] 完全同一算法。只看方向，不荐股、不给买卖点（R1/R6）。
> 生成时间：{generated_at}。数据时点逐行标注：A股/中国香港及欧洲/亚太为 2026-12-02 收盘，美股/加拿大为 2026-12-01 收盘（北京时间 12-02 早间，跨市场不同步）。

## 1. 覆盖与口径

- 可计算：{len(rows)} 个指数（{region_text}）；待补量能：{len(watch)} 个指数。
- **周K深度**：westock 组目标 {TARGET} 根，东财组（德/英/法/日/韩/印/澳/新/加）目标 >{EM_TARGET} 根；已达各自目标 {len(full)}/{len(rows)} 个（{full_codes}）。
- **数据源上限例外**（{len(limited)} 个，按实际上限验收，不臆造更早历史）：
{limited_lines}
- 数据源：腾讯自选股 MCP `data_kline`（A股/美股走日K聚合周K，中国香港走周K）+ 东方财富 `push2his` 周K（欧洲/亚太/北美 9 国）；缺口指数只登记 domain_search 已核事实，不参与计算。
- 方向分：数量项（红绿占比差 > 10pct 为 +1、< -10pct 为 -1）+ 量能项（红K均量/绿K均量 > 1.20 为 +1、< 0.83 为 -1），取值 -2 ~ +2。
- 量能项口径：**忽略 volume=0 的周**（美股2009前/中国香港2022-03前接口无量），只用有效量周算红绿均量；红绿K数量仍按全部已收盘周统计。
- 排序：**总分降序 → 量能比降序 → 数量占比差降序**。这是机械排序，不是强弱排序，更不是买入排序。
- 分布：{label_counts}。

## 2. 可计算指数排名

> 明细：`04-meta/weekly-direction/global/{{code}}.json`；总表：`ranking.csv / ranking.json`。
> ⚠️ 指数成交量单位跨市场不可直接比大小，量能比只在**同一指数内部**可比。

{chr(10).join(lines)}

## 3. 待补量能观察池（不进排名）

> 这些市场已从 domain_search 得到点位/部分行情，但**没有可核的完整周K成交量序列**；按红线不臆造量能，不参与方向分。

{chr(10).join(watch_lines)}

## 4. 边界

1. 当前周未收盘不计数；低点周需后 2 周确认，起点是事后可见（不用未来函数）。
2. 美股 12-01 收盘与中国/中国香港 12-02 收盘不是同一时点，横向比较只能看方向，不能当同日收盘横比。
3. 本表不进乾坤九法双闸门、不进价值闸门；与九法首根 5min 量口径不同，不混用。
4. 数据源缺失时明确标缺口，不用估算量替代真实量（R3）。

## 关联
- [[wiki/06-invest/03-foundation/weekly-direction-indicator|周线方向指标（方法与阈值）]]
- [[wiki/06-invest/13-market-views/sector-weekly-direction|申万414板块周线方向排名]]
- [[wiki/06-invest/13-market-views/market|市场水位窗口]]
"""
    VIEW.write_text(text, encoding="utf-8")


def main() -> int:
    universe = list(csv.DictReader(UNIVERSE.open(encoding="utf-8-sig")))
    ready = [r for r in universe if r["status"] == "ready"]
    watch = [r for r in universe if r["status"] == "watch"]
    store = json.loads(WEEKSTORE.read_text(encoding="utf-8"))
    missing = [r["code"] for r in ready if r["code"] not in store]
    if missing:
        print(f"缺周K：{missing}", file=sys.stderr)
        return 2

    OUTDIR.mkdir(parents=True, exist_ok=True)
    rows = []
    imputed_total = 0
    for r in ready:
        bars, imputed = clean_bars(store[r["code"]])
        if len(bars) < 12:
            print(f"跳过 {r['code']}：周K不足 {len(bars)}", file=sys.stderr)
            continue
        imputed_total += len(imputed)
        # 与申万板块一致：忽略 volume=0 的周算量能比，红绿K数量仍按全部已收盘周统计
        res = bwd.compute(bars, r["name"], ignore_zero_volume=True)
        zero_vol = sum(1 for b in bars if b["volume"] <= 0)
        vol_valid = next((b["week"] for b in bars if b["volume"] > 0), None)
        payload = {
            "code": r["code"], "name": r["name"], "country": r["country"],
            "region": r["region"], "currency": r["currency"], "level": "market",
            "source": {"provider": ("eastmoney push2his kline" if r["fetch_mode"] == "eastmoney_week"
                                    else "westock MCP data_kline"),
                       "fetch_mode": r["fetch_mode"],
                       "as_of_declared": r["as_of"], "raw": "04-meta/quotes/global-index-week/all-week.json"},
            "data_quality": {
                "bars": len(bars), "target": effective_target(r["code"], r["fetch_mode"]),
                "at_source_limit": len(bars) < effective_target(r["code"], r["fetch_mode"]),
                "source_limit_note": (DATA_LIMIT_REASON.get(r["code"]) or
                                      ("东财周K抓取深度约560根，达到 >500 根目标" if r["fetch_mode"] == "eastmoney_week"
                                       else "数据源上限"))
                if len(bars) < effective_target(r["code"], r["fetch_mode"]) else None,
                "volume_zero_bars": zero_vol, "volume_valid_from": vol_valid,
                "volume_note": "量能比只用 volume>0 的周；红绿K数量按全部已收盘周" if zero_vol else None,
                "low_imputed": imputed, "volume_status": r["volume_status"],
            },
            **res,
        }
        (OUTDIR / f"{r['code']}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        rows.append(payload)

    rows.sort(key=sort_key)
    for i, r in enumerate(rows, 1):
        r["rank"] = i

    with RANK_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["rank", "country", "region", "code", "name", "as_of", "anchor_week",
                    "closed_weeks", "red", "green", "share_diff_pct", "red_avg", "green_avg",
                    "vol_ratio", "q", "v", "total", "label"])
        for r in rows:
            w.writerow([r["rank"], r["country"], r["region"], r["code"], r["name"], r["as_of"],
                        r["anchor"]["week"], r["window"]["closed_weeks"], r["window"]["red"],
                        r["window"]["green"], r["window"]["share_diff_pct"], r["volume"]["red_avg"],
                        r["volume"]["green_avg"], r["volume"]["ratio"], r["score"]["quantity"],
                        r["score"]["volume"], r["score"]["total"], r["score"]["label"]])

    generated_at = bwd.now_iso()
    summary = {
        "generated_at": generated_at,
        "method": "build_weekly_direction.compute；与申万板块同一口径",
        "sort": "total desc, vol_ratio desc, share_diff_pct desc",
        "count": len(rows), "watch_count": len(watch), "low_imputed_total": imputed_total,
        "label_counts": dict(Counter(r["score"]["label"] for r in rows)),
        "rows": rows,
    }
    RANK_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_view(rows, watch, generated_at)

    print(f"逐指数JSON {len(rows)} 份 → {OUTDIR.relative_to(bwd.KB)}")
    print(f"排名总表 → {RANK_CSV.relative_to(bwd.KB)} / {RANK_JSON.relative_to(bwd.KB)}")
    print(f"知识库视图 → {VIEW.relative_to(bwd.KB)}")
    print(f"分布 {summary['label_counts']}｜缺口池 {len(watch)}｜异常低点回填 {imputed_total} 处")
    return 0


if __name__ == "__main__":
    sys.exit(main())
