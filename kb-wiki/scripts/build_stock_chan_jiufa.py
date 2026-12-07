#!/usr/bin/env python3
"""知识库个股（180 只）：九法 + 缠论 周线主判读 + 日线次级结构。

判读计算全部复用 build_global_chan_jiufa 的纯函数，与全球指数/申万板块完全同口径：
  周线主判读 = 九法周线方向（红绿K+量能比+十字星参考）+ 九法势(MA5/12/72)
             + 九法阶段 + 缠论三层结构 + 三维机械投票定「综合方向」。
  日线次级结构 = 同口径纯函数跑日线，登记 MA 势 / 缠论走势类型 / ABC / 三类买卖点结构，
             仅作「小级别结构参考」，遵循「大级别定方向、小级别找结构」，
             **不进周线主投票、不越权给买卖点**（R5/C3）。

与全球/板块的差异：
  - 输入 = universe.csv（180 只）+ stock-week/all-week.json（≤500 根周K）
           + stock-day/all-day.json（≤1000 根日K）
  - 元数据用 sector / sector_cn / type / non_a
  - 15 个 sector 分组视图 + 总览 + 周线全量排名 + 日线次级结构表
  - 数据源历史深度上限豁免：新股/次新股不足 500 周 / 1000 日，按实测根数如实记录

守界（写死在输出里）：R1 不荐股、R5 缠论只登记结构事实、R6 阶段不升格入场窗口；
个股额外强调：本页是结构判读登记，不是个股操作建议，不输出任何价位/仓位/买卖指令。

输出：
  04-meta/stock-chan-jiufa/{code}.json          （逐股，含周线主判读 + 日线次级结构）
  04-meta/stock-chan-jiufa/ranking.csv/json     （周线全量排名总表）
  13-market-views/stock-chan-jiufa.md           （总导航 + 全量 180 排名）
  13-market-views/stock-chan-jiufa-{sector}.md  （15 个分组明细视图）
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_weekly_direction as bwd  # noqa: E402
import build_global_chan_jiufa as g  # noqa: E402
import collect_stock_quotes as cq  # noqa: E402

INV = bwd.INV
UNIVERSE = cq.UNIVERSE
WEEKSTORE = cq.WEEK_STORE
DAYSTORE = cq.DAY_STORE
OUTDIR = INV / "04-meta" / "stock-chan-jiufa"
RANK_CSV = OUTDIR / "ranking.csv"
RANK_JSON = OUTDIR / "ranking.json"
VIEWDIR = INV / "13-market-views"
MIN_BARS = 72  # MA72 / 缠论中枢最低门槛

CSV_HEADER = ["排名", "分组", "代码", "名称", "类型", "周K根数", "日K根数", "数据时点",
              "九法方向", "九法分", "低点周", "已收盘周", "红K", "绿K", "占比差pct",
              "红K均量", "绿K均量", "量能比", "数量项", "量能项",
              "十字星个数", "十字星最近周", "十字星量状态", "十字星位置", "十字星方向参考",
              "MA5", "MA12", "MA72", "MA排列", "MA实际排序", "MA两两关系", "MA交织型", "九法阶段", "阶段说明",
              "缠论走势类型", "走势判据", "置信", "退化中枢", "中枢数", "构件链K合型笔段枢",
              "缠论类一结构", "缠论类二结构", "缠论类三结构",
              "缠论ABC角色", "缠论A段", "缠论B段", "缠论C段", "当前段性质", "缠论末段",
              "中枢位置", "背驰候选",
              "日线MA势", "日线走势类型", "日线ABC角色", "日线中枢位置",
              "综合方向", "同向票数"]


def esc(x) -> str:
    return str(x).replace("|", "\\|")


def fmt_ratio(x) -> str:
    return g._fmt_ratio(x)


def sanitize_nodes(nodes: list[dict]) -> tuple[list[dict], dict]:
    """清洗个股行情异常节点，避免假价格污染结构判读（不改全局 clean_bars）。

    - OHLC 全 <=0（如 qfq 前复权负价伪影）：剔除，不臆造价格
    - close(last)>0 但 open/high/low<=0：用 close 回填缺失 OHLC，记入 repaired
    返回 (清洗后节点, {dropped, repaired, reason})。
    """
    if not nodes:
        return [], {"dropped": 0, "repaired": 0, "reason": ""}
    out, dropped, repaired = [], [], []
    for n in nodes:
        op = n.get("open", 0) or 0
        hi = n.get("high", 0) or 0
        lo = n.get("low", 0) or 0
        cl = n.get("close", n.get("last", 0)) or 0  # westock 用 last
        vals = [op, hi, lo, cl]
        if not any(isinstance(v, (int, float)) and v > 0 for v in vals):
            dropped.append(n.get("date", ""))
            continue
        m = dict(n)
        if cl > 0:
            if m.get("open", 0) <= 0:
                m["open"] = round(cl, 4); repaired.append(n.get("date", ""))
            if m.get("high", 0) <= 0:
                m["high"] = round(cl, 4)
            if m.get("low", 0) <= 0:
                m["low"] = round(cl, 4)
        out.append(m)
    return out, {"dropped": len(dropped), "repaired": len(repaired),
                 "dropped_dates": dropped[:10], "repaired_dates": repaired[:10],
                 "reason": "qfq复权负价/零价节点：全无效剔除，单close有效则回填OHLC，不臆造价格"}


def build_row(wbars: list[dict], dbars: list[dict | None], r: dict, built: str,
              wsan: dict | None = None, dsan: dict | None = None) -> tuple[dict, dict]:
    """复用全球纯函数，产出 (逐股 payload, 排名行)。"""
    # ===== 周线主判读 =====
    jf, jv = g.jiu_fa_snapshot(wbars, r)
    ma = g.ma_snapshot(wbars)
    mv = g.vote_of(ma["arrangement"])
    st = g.stage_snapshot(wbars, ma)
    cn = g.chan_snapshot(wbars)
    verdict = g.combined_verdict(jv, mv, cn["vote"])

    # ===== 日线次级结构（不进主投票）=====
    dpart = None
    if dbars and len(dbars) >= MIN_BARS:
        dma = g.ma_snapshot(dbars)
        dcn = g.chan_snapshot(dbars)
        dpart = {
            "bars": len(dbars), "as_of": dbars[-1]["date"],
            "ma": {"ma5": dma["ma5"], "ma12": dma["ma12"], "ma72": dma["ma72"],
                   "arrangement": dma["arrangement"], "order": dma["order"],
                   "interlace": dma["interlace"]},
            "ma_vote": g.vote_of(dma["arrangement"]),
            "movement": dcn["movement"], "component_chain": dcn["component_chain"],
            "abc": dcn["abc"], "price_vs_center": dcn["price_vs_center"],
            "structural_points": {
                "first": g._struct_short(dcn["structural_points"]["first"]),
                "second": g._struct_short(dcn["structural_points"]["second"]),
                "third": g._struct_short(dcn["structural_points"]["third"]),
            },
            "divergence": {"candidates": dcn["divergence"]["candidates"]},
            "note": "日线仅作小级别结构登记，不进周线主投票、不判买卖点（R5/C3）",
        }

    payload = {
        "code": r["code"], "name": r["name"],
        "sector": r["sector"], "sector_cn": r["sector_cn"],
        "type": r["type"], "non_a": r["non_a"],
        "as_of": wbars[-1]["date"], "built_at": built,
        "data_quality": {
            "week_bars": len(wbars), "day_bars": len(dbars) if dbars else 0,
            "week_volume_zero_bars": sum(1 for b in wbars if b["volume"] <= 0),
            "day_volume_zero_bars": sum(1 for b in (dbars or []) if b["volume"] <= 0),
            "data_limit_note": "数据源历史深度上限：新股/次新股不足 500 周 / 1000 日，按实测根数如实记录，不臆造",
            "week_sanitize": wsan, "day_sanitize": dsan,
        },
        "weekly": {
            "jiufa": {"ma": ma, "direction": jf, "stage": st},
            "chan": cn, "verdict": verdict,
        },
        "daily_structure": dpart,
        "compliance": g.COMPLIANCE + "；个股额外：本页为结构判读登记，不是个股操作建议，不输出任何价位/仓位/买卖指令。",
    }

    d = jf["detail"]
    abcmap = {s["role"]: s for s in cn["abc"]["segments"]}
    row = {
        "code": r["code"], "name": r["name"],
        "sector": r["sector"], "sector_cn": r["sector_cn"], "type": r["type"],
        "week_bars": len(wbars), "day_bars": len(dbars) if dbars else 0,
        "as_of": wbars[-1]["date"],
        "doji_count": jf["doji"]["count"], "doji_latest": jf["doji"]["latest"],
        "jiufa_label": jf["score"]["label"], "jiufa_total": jf["score"]["total"],
        "anchor": jf["anchor"]["week"], "current_week": jf["current_week"]["week"],
        "closed_weeks": d["closed_weeks"], "red": d["red"], "green": d["green"],
        "share_diff_pct": d["share_diff_pct"], "red_avg": d["red_avg"], "green_avg": d["green_avg"],
        "ratio": d["ratio"], "q": d["quantity_vote"], "v": d["volume_vote"],
        "ma5": ma["ma5"], "ma12": ma["ma12"], "ma72": ma["ma72"],
        "ma_arr": ma["arrangement"], "ma_order": ma["order"],
        "ma_pairwise": ma["pairwise"], "ma_interlace": ma["interlace"], "ma_crosses": ma["crosses"],
        "stage": st["candidate"],
        "stage_failed": (st["conflict"] if st["conflict"] else
                         ("无阶段全过（逐条见 JSON）" if st["candidate"] == "阶段未定" else "")),
        "movement": cn["movement"]["type"], "movement_basis": cn["movement"]["basis"],
        "movement_conf": cn["movement"]["confidence"], "movement_degraded": cn["movement"]["degraded"],
        "center_count": cn["movement"]["center_count"], "chain": cn["component_chain"],
        "struct_first": g._struct_short(cn["structural_points"]["first"]),
        "struct_second": g._struct_short(cn["structural_points"]["second"]),
        "struct_third": g._struct_short(cn["structural_points"]["third"]),
        "sg1": g._struct_badge(cn["structural_points"]["first"]),
        "sg2": g._struct_badge(cn["structural_points"]["second"]),
        "sg3": g._struct_badge(cn["structural_points"]["third"]),
        "abc": cn["abc"]["current_role"], "abc_char": cn["abc"]["c_character"],
        "abc_a": g.abc_cell(abcmap.get("A")), "abc_b": g.abc_cell(abcmap.get("B")),
        "abc_c": g.abc_cell(abcmap.get("C")), "abc_swing": cn["abc"]["swing_note"],
        "last_seg_dir": (cn["last_segment"]["direction"] if cn["last_segment"] else "—"),
        "center_pos": cn["price_vs_center"], "div_cand": cn["divergence"]["candidates"],
        # 日线次级（列展示用）
        "d_ma_arr": (dpart["ma"]["arrangement"] if dpart else "数据不足"),
        "d_movement": (dpart["movement"]["type"] if dpart else "数据不足"),
        "d_abc": (dpart["abc"]["current_role"] if dpart else "—"),
        "d_center_pos": (dpart["price_vs_center"] if dpart else "—"),
        "tier": verdict["tier"], "agreement": verdict["agreement"],
    }
    return payload, row


def sort_rows(rows: list[dict]) -> None:
    rows.sort(key=lambda x: (g.TIER_ORDER[x["tier"]], -x["agreement"], -x["jiufa_total"],
                             -(x["ratio"] if x["ratio"] is not None and x["ratio"] != float("inf") else -1)))
    for i, x in enumerate(rows, 1):
        x["rank"] = i


def csv_row(x: dict) -> list:
    ch = x["chain"]
    chain_txt = "/".join(str(ch[k]) for k in
                         ("k_bars", "merged_bars", "fractals", "strokes", "segments", "segment_centers"))
    return [x["rank"], x["sector_cn"], x["code"], x["name"], x["type"],
            x["week_bars"], x["day_bars"], x["as_of"],
            x["jiufa_label"], x["jiufa_total"], x["anchor"], x["closed_weeks"],
            x["red"], x["green"], x["share_diff_pct"],
            round(x["red_avg"], 2), round(x["green_avg"], 2), fmt_ratio(x["ratio"]),
            x["q"], x["v"], x["doji_count"],
            (x["doji_latest"]["week"] if x["doji_latest"] else "—"),
            (x["doji_latest"]["vol_state"] if x["doji_latest"] else "—"),
            (x["doji_latest"]["zone"] if x["doji_latest"] else "—"),
            (x["doji_latest"]["direction_hint"] if x["doji_latest"] else "—"),
            x["ma5"], x["ma12"], x["ma72"], x["ma_arr"], x["ma_order"],
            "/".join(x["ma_pairwise"][k].replace("MA", "")
                     for k in ("5v12", "12v72", "5v72")),
            x["ma_interlace"], x["stage"], x["stage_failed"],
            x["struct_first"], x["struct_second"], x["struct_third"],
            x["movement"], x["movement_basis"], x["movement_conf"],
            (",".join(f"C{i}" for i in x["movement_degraded"]) or "—"),
            x["center_count"], chain_txt,
            x["abc"], x["abc_a"], x["abc_b"], x["abc_c"], x["abc_char"], x["last_seg_dir"],
            x["center_pos"], x["div_cand"],
            x["d_ma_arr"], x["d_movement"], x["d_abc"], x["d_center_pos"],
            x["tier"], x["agreement"]]


def frontmatter(title: str, aliases: str, built: str) -> list[str]:
    return [
        "---",
        f'title: "{title}"',
        f"aliases: [{aliases}]",
        "tags: [kind:view, invest:foundation, qk:applied, freq:week]",
        f"created: {built[:10]}", f"updated: {built[:10]}",
        "status: published", "type: view", "layer: L5",
        "domain: general", "member: family", "confidence: medium",
        "---", "",
    ]


def _rank_table(rows: list[dict]) -> list[str]:
    out = ["| 排名 | 分组 | 代码 | 名称 | 九法方向 | 九法势 | 九法阶段 | 缠论走势类型 | 缠论ABC | 日线势 | 综合方向 | 同向票 |",
           "|---:|---|---|---|---|---|---|---|---|---|---|---:|"]
    for x in rows:
        mv = x["ma_arr"] + ("（" + x["ma_interlace"] + "）" if x["ma_arr"] == "交织" else "")
        out.append(
            f"| {x['rank']} | {esc(x['sector_cn'])} | {x['code']} | {esc(x['name'])} | "
            f"{x['jiufa_label']}({x['jiufa_total']:+d}) | {mv} | {x['stage']} | "
            f"{esc(x['movement'])} | {x['abc']}段·{x['abc_char']} | {x['d_ma_arr']} | "
            f"**{x['tier']}** | {x['agreement']}/3 |")
    return out


def write_overview(rows: list[dict], built: str, insufficient: list[dict], sectors: list[tuple[str, str]]) -> None:
    by_tier = Counter(x["tier"] for x in rows)
    tier_counts = " · ".join(f"{t} {by_tier[t]}" for t in g.TIERS)
    lines = frontmatter("知识库个股 九法+缠论 周线主判读 + 日线次级结构（总览）",
                        f"个股九法缠论总览,{len(rows)}只个股方向总表", built)
    lines += [
        "# 知识库个股 九法+缠论 周线主判读 + 日线次级结构（总览）",
        "",
        "> [!NOTE] 把全球指数/申万板块的**九法 + 缠论**同口径判读迁移到知识库个股池："
        "周线主判读（红绿K+量能比、MA5/12/72、五阶段候选、缠论三层结构）三维机械投票定方向；"
        "日线仅作小级别结构登记（大级别定方向、小级别找结构），不进主投票。"
        "**只判方向、不荐股、不给买卖点**（R1/R5/R6）。",
        "",
        f"> 生成时间：{built}｜覆盖 {len(rows)} 只（{len(sectors)} 个主题分组）｜"
        f"周线综合方向：{tier_counts}。",
        "",
        "## 1. 主题分组明细视图",
        "",
        "| 分组 | 代码 | 只数 | 明细视图 |",
        "|---|---|---:|---|",
    ]
    for sc, scn in sectors:
        sub = [x for x in rows if x["sector"] == sc]
        c = Counter(x["tier"] for x in sub)
        dist = " · ".join(f"{t} {c[t]}" for t in g.TIERS)
        lines.append(f"| {scn} | {sc} | {len(sub)} | "
                     f"[[wiki/06-invest/13-market-views/stock-chan-jiufa-{sc}\\|{scn}明细]] "
                     f"（{dist}） |")
    lines += [
        "",
        "> 机器可读：`04-meta/stock-chan-jiufa/ranking.csv`（57列）/ `ranking.json`（含全部明细字段，"
        "含日线次级结构）；逐股 JSON：`04-meta/stock-chan-jiufa/{code}.json`（周线主判读 + 日线次级结构）。",
        "",
        f"## 2. 全量 {len(rows)} 只个股排名（周线主判读）",
        "",
        "> 排序：综合方向档位 → 同向票数 → 九法方向分 → 量能比，是方向一致性排序，"
        "**不是个股强弱或买入排序**。日线势列仅供小级别结构参考，不参与本排序。",
        "",
    ]
    lines += _rank_table(rows)
    lines += [
        "",
        "## 3. 数据质量与边界",
        "",
        f"- **数据量**：周线目标 500 根 / 日线目标 1000 根；周线中位 500、日线中位 1000。"
        f"不足门槛（<{MIN_BARS} 根）的 {len(insufficient)} 只新股不判读、单列于各分组视图的数据边界节。",
        "- **数据源历史深度上限**：新股/次新股不足 500 周 / 1000 日，按实测根数如实记录，不臆造；"
        "逐股 JSON `data_quality` 记录周/日实际根数。",
        "- **低点回填**：`low<=0` 的异常周K按 `min(open, close, high)` 回填，防假摆动低点。",
        "- **无量能**：窗口内 `volume=0` 视为历史接口无数据，量能项记 0、不臆造、不跨个股比绝对量。",
        f"- **守界**：{g.COMPLIANCE} 个股额外：本页为结构判读登记，不是个股操作建议，不输出任何价位/仓位/买卖指令。",
        "- **SELF-DEFINED**：九法原文是日内 5min 工具；周线方向/MA/五阶段为本库级别上移口径；"
        "缠论 ABC 只是最近 3 条交替线段的编号，与波浪 ABC 不等价。",
        "",
        "## 4. 关联",
        "",
        "- 同口径 → [[wiki/06-invest/13-market-views/global-index-chan-jiufa|全球指数九法+缠论判读]] · "
        "[[wiki/06-invest/13-market-views/sector-chan-jiufa|申万板块九法+缠论判读]]",
        "- 方法 → [[wiki/06-invest/03-foundation/weekly-direction-indicator|周线方向指标]] · "
        "[[wiki/06-invest/10-chan/01-concepts/movement-type|缠论走势类型完全分类]] · "
        "[[wiki/06-invest/10-chan/01-concepts/level|级别]]",
        "- 索引 → [[wiki/06-invest/13-market-views/_index|市场视图索引]]",
        "",
    ]
    (VIEWDIR / "stock-chan-jiufa.md").write_text("\n".join(lines), encoding="utf-8")


def write_sector_view(sc: str, scn: str, rows: list[dict], insufficient: list[dict], built: str) -> None:
    sub = [x for x in rows if x["sector"] == sc]
    ins = [x for x in insufficient if x["sector"] == sc]
    by_tier = Counter(x["tier"] for x in sub)
    tier_counts = " · ".join(f"{t} {by_tier[t]}" for t in g.TIERS)
    lines = frontmatter(f"{scn}个股 九法+缠论 周线主判读 + 日线次级结构",
                        f"{scn}个股九法缠论,{scn}方向判读", built)
    lines += [
        f"# {scn}个股 九法+缠论 周线主判读 + 日线次级结构",
        "",
        f"> [!NOTE] 对 {len(sub)} 只{scn}个股，逐项展开**周线九法方向（红绿K+量能比+十字星）**、"
        "**九法势（MA5/12/72 数值与排序）**、**九法阶段**、**缠论三层结构（走势类型/构件链/背驰+ABC+三类买卖点结构登记）**，"
        "三维机械投票判方向；日线仅作小级别结构登记。与全球指数/板块完全同口径，"
        "**只判方向、不荐股、不给买卖点**（R1/R5/R6）。",
        "",
        f"> 生成时间：{built}｜覆盖 {len(sub)} 只｜周线综合方向：{tier_counts}。",
        "",
        "## 1. 综合方向排名（周线主判读）",
        "",
        "> 排序：综合方向档位 → 同向票数 → 九法方向分 → 量能比。方向一致性排序，不是个股强弱或买入排序。",
        "",
    ]
    lines += _rank_table(sub)
    lines += [
        "",
        "## 2. 九法周线方向明细",
        "",
        "| 代码 | 名称 | 锚点周→当前周 | 已收盘周 | 红:绿 | 占比差 | 红K均量 | 绿K均量 | 量能比 | 十字星参考 | 九法分 |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    for x in sub:
        dj = x["doji_latest"]
        dj_txt = (f"{dj['zone']}·{dj['vol_state']}→{dj['direction_hint']}" if dj else "—")
        lines.append(
            f"| {x['code']} | {esc(x['name'])} | {x['anchor']}→{x['current_week']} | "
            f"{x['closed_weeks']} | {x['red']}:{x['green']} | {x['share_diff_pct']:+.1f}pct | "
            f"{x['red_avg']:,.0f} | {x['green_avg']:,.0f} | {fmt_ratio(x['ratio'])} | "
            f"{esc(dj_txt)} | {x['jiufa_total']:+d} |")
    lines += [
        "",
        "## 3. 九法势（MA5/12/72）与阶段明细",
        "",
        "| 代码 | 名称 | MA5 | MA12 | MA72 | 实际排序 | 排列 | 两两关系(含5v72) | 交叉事件 | 阶段 |",
        "|---|---|---:|---:|---:|---|---|---|---|---|",
    ]
    for x in sub:
        cr = x["ma_crosses"] or {}
        cr_txt = " / ".join(
            f"{k.replace('ma', '').replace('_', '×')} {cr[k]['type']}@{cr[k]['bars_ago']}周前"
            for k in ("ma5_ma12", "ma12_ma72") if cr.get(k)) or "—"
        pairs = "/".join(x["ma_pairwise"][k].replace("MA", "") for k in ("5v12", "12v72", "5v72"))
        lines.append(
            f"| {x['code']} | {esc(x['name'])} | {x['ma5']} | {x['ma12']} | {x['ma72']} | "
            f"{x['ma_order']} | {x['ma_arr']} | {pairs}（{x['ma_interlace']}） | {cr_txt} | {x['stage']} |")
    lines += [
        "",
        "> 交织标签三对全写 `5?12·12?72·5?72`，直接可读谁在谁上；交叉事件标最近金叉/死叉距今周数。",
        "",
        "## 4. 缠论走势类型与结构",
        "",
        "| 代码 | 名称 | 走势类型（层次一） | 中枢数 | 构件链 K/合/型/笔/段/枢 | ABC角色 | 当前段 | 中枢位置 | 背驰候选 |",
        "|---|---|---|---:|---|---|---|---|---:|",
    ]
    for x in sub:
        ch = x["chain"]
        chain = "/".join(str(ch[k]) for k in
                         ("k_bars", "merged_bars", "fractals", "strokes", "segments", "segment_centers"))
        lines.append(
            f"| {x['code']} | {esc(x['name'])} | {esc(x['movement'])}"
            f"{' ⚠️' if x['movement_degraded'] else ''} | {x['center_count']} | {chain} | "
            f"{x['abc']}·{x['abc_char']} | {esc(x['abc_swing'])} | {x['center_pos']} | {x['div_cand']} |")
    lines += [
        "",
        "## 5. 缠论三类买卖点：结构登记（非操作位）",
        "",
        "> 缠论标准买卖点依赖次级别走势；本库只有单级别、不递归，下表是**周线笔/背驰机械近似候选**，"
        "须人工看图确认，不判买卖、不给操作位、不进投票（R5/C3）。完整判据见 "
        "[[wiki/06-invest/13-market-views/global-index-chan-jiufa|全球指数判读]] §8.1。",
        "",
        "| 代码 | 名称 | 类一 · 背驰+中枢外 | 类二 · 回踩不破 | 类三 · 回抽不回 |",
        "|---|---|---|---|---|",
    ]
    for x in sub:
        lines.append(f"| {x['code']} | {esc(x['name'])} | {x['sg1'][0]} | {x['sg2'][0]} | {x['sg3'][0]} |")
    lines += [
        "",
        "## 6. 日线次级结构（小级别参考，不进主投票）",
        "",
        "> 「大级别定方向、小级别找结构」：日线同口径登记 MA 势 / 缠论走势类型 / ABC / 中枢位置，"
        "**不进周线主投票、不越权给买卖点**（R5/C3）。完整候选见逐股 JSON `daily_structure`。",
        "",
        "| 代码 | 名称 | 日线根数 | 日线MA势 | 日线走势类型 | 日线ABC | 日线中枢位置 |",
        "|---|---|---:|---|---|---|---|",
    ]
    for x in sub:
        lines.append(
            f"| {x['code']} | {esc(x['name'])} | {x['day_bars']} | {x['d_ma_arr']} | "
            f"{esc(x['d_movement'])} | {x['d_abc']} | {x['d_center_pos']} |")
    lines += [
        "",
        "## 7. 数据质量与边界",
        "",
        f"- 数据源历史深度上限：新股/次新股不足 500 周 / 1000 日，按实测根数如实记录，不臆造。",
        f"- 不足门槛（<{MIN_BARS} 根）未判读："
        + ("；".join(f"{z['name']} {z['code']}（周{z['week_bars']}/日{z['day_bars']}）" for z in ins) if ins else "无")
        + "。",
        "- `volume=0` 视为历史接口无数据，量能项记 0、不臆造；`low<=0` 按 min(O,C,H) 回填。",
        f"- 守界：{g.COMPLIANCE} 个股额外：本页不是个股操作建议，不输出任何价位/仓位/买卖指令。",
        "",
        "## 8. 关联",
        "",
        "- 总览 → [[wiki/06-invest/13-market-views/stock-chan-jiufa|个股九法缠论总览]]",
        "- 同口径 → [[wiki/06-invest/13-market-views/global-index-chan-jiufa|全球指数判读]] · "
        "[[wiki/06-invest/13-market-views/sector-chan-jiufa|板块判读]]",
        "- 索引 → [[wiki/06-invest/13-market-views/_index|市场视图索引]]",
        "",
    ]
    (VIEWDIR / f"stock-chan-jiufa-{sc}.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    codes = cq.all_codes()
    # all_codes() 不含 sector_cn，从 universe 补分组中文名
    sec_cn = {r["sector"]: r["sector_cn"] for r in csv.DictReader(UNIVERSE.open(encoding="utf-8-sig"))}
    for r in codes:
        r["sector_cn"] = sec_cn.get(r["sector"], r["sector"])
    # universe 含跨 sector 重复 code（如 688122 西部超导 fusion+aircraft），
    # 个股判读按 westock 码去重，保留首条，避免同一只票重复出表/覆盖 JSON
    seen: set[str] = set()
    codes = [r for r in codes if not (r["westock"] in seen or seen.add(r["westock"]))]
    wstore = json.loads(WEEKSTORE.read_text(encoding="utf-8"))
    dstore = json.loads(DAYSTORE.read_text(encoding="utf-8"))

    OUTDIR.mkdir(parents=True, exist_ok=True)
    built = g.now_iso()
    rows: list[dict] = []
    insufficient: list[dict] = []
    for r in codes:
        ws = r["westock"]
        wn = wstore.get(ws) or []
        dn = dstore.get(ws) or []
        if len(wn) < MIN_BARS:
            insufficient.append({"code": r["code"], "name": r["name"], "sector": r["sector"],
                                 "sector_cn": r["sector_cn"], "week_bars": len(wn), "day_bars": len(dn),
                                 "type": r["type"]})
            continue
        wn, wsan = sanitize_nodes(wn)
        dn, dsan = sanitize_nodes(dn) if dn else ([], {"dropped": 0, "repaired": 0, "reason": ""})
        wbars, _ = g.clean_bars(wn)
        dbars, _ = g.clean_bars(dn) if dn else ([], [])
        # 清洗后可能低于门槛，重新判定
        if len(wbars) < MIN_BARS:
            insufficient.append({"code": r["code"], "name": r["name"], "sector": r["sector"],
                                 "sector_cn": r["sector_cn"], "week_bars": len(wbars), "day_bars": len(dbars),
                                 "type": r["type"]})
            continue
        payload, row = build_row(wbars, dbars, r, built, wsan, dsan)
        (OUTDIR / f"{r['code']}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        rows.append(row)

    sort_rows(rows)
    with RANK_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADER)
        for x in rows:
            w.writerow(csv_row(x))
    RANK_JSON.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    sectors = sorted({(x["sector"], x["sector_cn"]) for x in rows})
    write_overview(rows, built, insufficient, sectors)
    for sc, scn in sectors:
        write_sector_view(sc, scn, rows, insufficient, built)

    by_tier = Counter(x["tier"] for x in rows)
    by_stage = Counter(x["stage"] for x in rows)
    by_movement = Counter(x["movement"] for x in rows)
    print(f"落盘 {len(rows)} 只判读 + {len(insufficient)} 只新股未判读｜周线综合方向："
          + " · ".join(f"{t} {by_tier[t]}" for t in g.TIERS))
    print("九法阶段：" + " · ".join(f"{s} {by_stage[s]}" for s in g.STAGE_ORDER if by_stage[s]))
    print("缠论走势类型：" + " · ".join(f"{k} {v}" for k, v in by_movement.most_common()))
    print(f"CSV {len(CSV_HEADER)} 列｜分组视图 {len(sectors)} 个")
    print(f"视图 → 总览 + {len(sectors)} 分组 → {VIEWDIR.relative_to(bwd.KB)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
