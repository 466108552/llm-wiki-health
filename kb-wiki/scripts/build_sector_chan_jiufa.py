#!/usr/bin/env python3
"""申万 414 板块：九法 + 缠论 周线方向判读（全球指数同口径迁移）。

判读计算全部复用 build_global_chan_jiufa 的纯函数，与全球指数完全同口径：
  九法周线方向（红绿K+量能比+十字星参考）+ 九法势(MA5/12/72) + 九法阶段
  + 缠论三层结构（走势类型完全分类/构件链/背驰 + ABC段定位 + 三类买卖点结构登记）
  三维机械投票（九法方向 / MA势 / 缠论末段）定「综合方向」，阶段与ABC只定位不改票。

与全球指数的唯一差异：
  - 输入 = sw-sectors-universe.csv（414）+ sector-week/all-week.json（600根周K）
  - 元数据用 level(sw1/sw2/sw3) + sector_code 替代 country/region
  - 数据源历史上限豁免：3 个板块不足 600 根（如实记录，不臆造）
  - 板块指数 2021-12 前 volume=0：量能项记 0，不跨板块比绝对量

守界（与全球一致，写死在输出里）：R1 不荐股、R5 缠论只登记结构事实、阶段由人确认(R6.2)。

输出：
  04-meta/sector-chan-jiufa/{code}.json        （逐板块，414 份）
  04-meta/sector-chan-jiufa/ranking.csv/json   （全量排名总表）
  13-market-views/sector-chan-jiufa.md          （总导航 + 全量 414 排名）
  13-market-views/sector-chan-jiufa-sw{1,2,3}.md（分层明细视图）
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

INV = bwd.INV
UNIVERSE = INV / "04-meta" / "sectors" / "sw-sectors-universe.csv"
WEEKSTORE = INV / "04-meta" / "quotes" / "sector-week" / "all-week.json"
OUTDIR = INV / "04-meta" / "sector-chan-jiufa"
RANK_CSV = OUTDIR / "ranking.csv"
RANK_JSON = OUTDIR / "ranking.json"
VIEWDIR = INV / "13-market-views"

LEVEL_CN = {"sw1": "申万一级", "sw2": "申万二级", "sw3": "申万三级"}
LEVELS = ["sw1", "sw2", "sw3"]
CSV_HEADER = ["排名", "层级", "代码", "板块", "周K根数", "数据时点",
              "九法方向", "九法分", "低点周", "已收盘周", "红K", "绿K", "占比差pct",
              "红K均量", "绿K均量", "量能比", "数量项", "量能项",
              "十字星个数", "十字星最近周", "十字星量状态", "十字星位置", "十字星方向参考",
              "MA5", "MA12", "MA72", "MA排列", "MA实际排序", "MA两两关系", "MA交织型", "九法阶段", "阶段说明",
              "缠论走势类型", "走势判据", "置信", "退化中枢", "中枢数", "构件链K合型笔段枢",
              "缠论类一结构", "缠论类二结构", "缠论类三结构",
              "缠论ABC角色", "缠论A段", "缠论B段", "缠论C段", "当前段性质", "缠论末段",
              "中枢位置", "背驰候选", "综合方向", "同向票数"]


def esc(x) -> str:
    return str(x).replace("|", "\\|")


def fmt_ratio(x) -> str:
    return g._fmt_ratio(x)


def build_row(bars: list[dict], r: dict, built: str) -> tuple[dict, dict]:
    """复用全球纯函数，产出 (逐板块 payload, 排名行)。"""
    jf, jv = g.jiu_fa_snapshot(bars, r)
    ma = g.ma_snapshot(bars)
    mv = g.vote_of(ma["arrangement"])
    st = g.stage_snapshot(bars, ma)
    cn = g.chan_snapshot(bars)
    verdict = g.combined_verdict(jv, mv, cn["vote"])

    level = r["level"]
    payload = {
        "code": r["code"], "name": r["name"], "level": level,
        "level_cn": LEVEL_CN.get(level, level), "sector_code": r.get("sector_code", ""),
        "as_of": bars[-1]["date"], "built_at": built,
        "data_quality": {
            "bars": len(bars),
            "volume_zero_bars": sum(1 for b in bars if b["volume"] <= 0),
            "volume_valid_from": next((b["week"] for b in bars if b["volume"] > 0), None),
            "low_imputed": [],
            "volume_note": "板块指数 2021-12 前 volume=0；量能项只用 volume>0 的周，记 0 不臆造，不跨板块比绝对量",
        },
        "jiufa": {"ma": ma, "direction": jf, "stage": st},
        "chan": cn,
        "verdict": verdict,
        "compliance": g.COMPLIANCE,
    }
    # low<=0 回填由 g.clean_bars 完成，这里从 bars 反推不可行，改由 main 传 imputed 补
    d = jf["detail"]
    abcmap = {s["role"]: s for s in cn["abc"]["segments"]}
    row = {
        "code": r["code"], "name": r["name"], "level": level,
        "level_cn": LEVEL_CN.get(level, level),
        "bars": len(bars), "as_of": bars[-1]["date"],
        "doji_count": jf["doji"]["count"],
        "doji_latest": jf["doji"]["latest"],
        "doji_hint": jf["doji"]["direction_hint"],
        "jiufa_label": jf["score"]["label"], "jiufa_total": jf["score"]["total"],
        "anchor": jf["anchor"]["week"], "current_week": jf["current_week"]["week"],
        "closed_weeks": d["closed_weeks"],
        "red": d["red"], "green": d["green"], "share_diff_pct": d["share_diff_pct"],
        "red_avg": d["red_avg"], "green_avg": d["green_avg"], "ratio": d["ratio"],
        "q": d["quantity_vote"], "v": d["volume_vote"],
        "volume_unavailable": jf["volume"]["unavailable"], "window_short": d["window_short"],
        "ma5": ma["ma5"], "ma12": ma["ma12"], "ma72": ma["ma72"],
        "ma20": ma["ma20"], "ma60": ma["ma60"], "ma_arr": ma["arrangement"],
        "ma_order": ma["order"], "ma_pairwise": ma["pairwise"],
        "ma_interlace": ma["interlace"], "ma_crosses": ma["crosses"],
        "slopes": ma["slopes"],
        "stage": st["candidate"],
        "stage_failed": (st["conflict"] if st["conflict"] else
                         ("无阶段全过（逐条见 JSON）" if st["candidate"] == "阶段未定" else "")),
        "struct_first": g._struct_short(cn["structural_points"]["first"]),
        "struct_second": g._struct_short(cn["structural_points"]["second"]),
        "struct_third": g._struct_short(cn["structural_points"]["third"]),
        "sg1": g._struct_badge(cn["structural_points"]["first"]),
        "sg2": g._struct_badge(cn["structural_points"]["second"]),
        "sg3": g._struct_badge(cn["structural_points"]["third"]),
        "movement": cn["movement"]["type"],
        "movement_basis": cn["movement"]["basis"],
        "movement_conf": cn["movement"]["confidence"],
        "movement_degraded": cn["movement"]["degraded"],
        "center_count": cn["movement"]["center_count"],
        "chain": cn["component_chain"],
        "abc": cn["abc"]["current_role"], "abc_char": cn["abc"]["c_character"],
        "endpoint_conflicts": cn["endpoint_conflicts"],
        "abc_a": g.abc_cell(abcmap.get("A")), "abc_b": g.abc_cell(abcmap.get("B")),
        "abc_c": g.abc_cell(abcmap.get("C")),
        "abc_swing": cn["abc"]["swing_note"],
        "last_seg_dir": (cn["last_segment"]["direction"] if cn["last_segment"] else "—"),
        "center_pos": cn["price_vs_center"], "div_cand": cn["divergence"]["candidates"],
        "tier": verdict["tier"], "agreement": verdict["agreement"],
    }
    return payload, row


def sort_rows(rows: list[dict]) -> None:
    rows.sort(key=lambda x: (g.TIER_ORDER[x["tier"]], -x["agreement"], -x["jiufa_total"],
                             -(x["ratio"] if x["ratio"] is not None and x["ratio"] != float("inf") else -1)))
    for i, x in enumerate(rows, 1):
        x["rank"] = i
    # 层级内排名
    for lvl in LEVELS:
        for i, x in enumerate([z for z in rows if z["level"] == lvl], 1):
            x["level_rank"] = i


def csv_row(x: dict) -> list:
    ch = x["chain"]
    chain_txt = "/".join(str(ch[k]) for k in
                         ("k_bars", "merged_bars", "fractals", "strokes",
                          "segments", "segment_centers"))
    return [x["rank"], LEVEL_CN.get(x["level"], x["level"]), x["code"], x["name"],
            x["bars"], x["as_of"],
            x["jiufa_label"], x["jiufa_total"], x["anchor"], x["closed_weeks"],
            x["red"], x["green"], x["share_diff_pct"],
            round(x["red_avg"], 2), round(x["green_avg"], 2), fmt_ratio(x["ratio"]),
            x["q"], x["v"],
            x["doji_count"],
            (x["doji_latest"]["week"] if x["doji_latest"] else "—"),
            (x["doji_latest"]["vol_state"] if x["doji_latest"] else "—"),
            (x["doji_latest"]["zone"] if x["doji_latest"] else "—"),
            (x["doji_latest"]["direction_hint"] if x["doji_latest"] else "—"),
            x["ma5"], x["ma12"], x["ma72"],
            x["ma_arr"], x["ma_order"],
            "/".join(x["ma_pairwise"][k].replace("MA", "")
                     for k in ("5v12", "12v72", "5v72")),
            x["ma_interlace"], x["stage"], x["stage_failed"],
            x["struct_first"], x["struct_second"], x["struct_third"],
            x["movement"], x["movement_basis"], x["movement_conf"],
            (",".join(f"C{i}" for i in x["movement_degraded"]) or "—"),
            x["center_count"], chain_txt,
            x["abc"], x["abc_a"], x["abc_b"], x["abc_c"], x["abc_char"], x["last_seg_dir"],
            x["center_pos"], x["div_cand"], x["tier"], x["agreement"]]


def _dist_line(rows: list[dict]) -> str:
    out = []
    for key, lab in (("sg1", "类一"), ("sg2", "类二"), ("sg3", "类三")):
        c = Counter(x[key][1] for x in rows)
        bar = lambda n: ("█" * n) if n else "·"
        out.append(f"{lab}  🟢买 {c['买']:3} {bar(c['买'])}  🔴卖 {c['卖']:3} {bar(c['卖'])}  "
                   f"⬜未现 {c['未现']:3} {bar(c['未现'])}  ⛔前提 {c['前提']:3} {bar(c['前提'])}")
    return "\n".join(out)


def frontmatter(title: str, aliases: str, built: str) -> list[str]:
    return [
        "---",
        f'title: "{title}"',
        f"aliases: [{aliases}]",
        "tags: [kind:view, invest:foundation, qk:applied, freq:week]",
        f"created: {built[:10]}", f"updated: {built[:10]}",
        "status: published", "type: view", "layer: L5",
        "domain: general", "member: family", "confidence: medium",
        "---",
        "",
    ]


def write_overview(rows: list[dict], built: str, capped: list[dict]) -> None:
    by_tier = Counter(x["tier"] for x in rows)
    by_level = Counter(x["level"] for x in rows)
    tier_counts = " · ".join(f"{t} {by_tier[t]}" for t in g.TIERS)
    lines = frontmatter("申万 414 板块 九法+缠论 周线方向判读（总览）",
                        "板块九法缠论总览,414板块方向总表", built)
    lines += [
        "# 申万 414 板块 九法+缠论 周线方向判读（总览）",
        "",
        "> [!NOTE] 把全球指数的**九法 + 缠论**同口径判读迁移到申万 414 板块：红绿K+量能比、MA5/12/72、"
        "五阶段候选、缠论三层结构（走势类型/构件链/背驰+ABC+三类买卖点结构登记），三维机械投票判方向。"
        "只判方向，不荐股、不给买卖点（R1/R5/R6）。",
        "",
        f"> 生成时间：{built}｜覆盖 {len(rows)} 板块（申万一级 {by_level['sw1']} · 二级 {by_level['sw2']} · "
        f"三级 {by_level['sw3']}）｜综合方向：{tier_counts}。",
        "",
        "## 1. 分层明细视图",
        "",
        "| 层级 | 板块数 | 明细视图 |",
        "|---|---:|---|",
    ]
    for lvl in LEVELS:
        sub = [x for x in rows if x["level"] == lvl]
        c = Counter(x["tier"] for x in sub)
        dist = " · ".join(f"{t} {c[t]}" for t in g.TIERS)
        lines.append(f"| {LEVEL_CN[lvl]} | {len(sub)} | "
                     f"[[wiki/06-invest/13-market-views/sector-chan-jiufa-{lvl}\\|{LEVEL_CN[lvl]}明细]] "
                     f"（{dist}） |")
    lines += [
        "",
        "> 机器可读：`04-meta/sector-chan-jiufa/ranking.csv`（51列）/ `ranking.json`（含全部明细字段）；"
        "逐板块 JSON：`04-meta/sector-chan-jiufa/{code}.json`。",
        "",
        "## 2. 全量 414 板块排名",
        "",
        "> 排序：综合方向档位 → 同向票数 → 九法方向分 → 量能比，是方向一致性排序，不是强弱或买入排序。",
        "",
        "| 排名 | 层级 | 代码 | 板块 | 九法方向 | 九法势 | 九法阶段 | 缠论走势类型 | 缠论ABC | 综合方向 | 同向票 |",
        "|---:|---|---|---|---|---|---|---|---|---|---:|",
    ]
    for x in rows:
        mv = x["ma_arr"] + ("（" + x["ma_interlace"] + "）" if x["ma_arr"] == "交织" else "")
        lines.append(
            f"| {x['rank']} | {x['level_cn']} | {x['code']} | {esc(x['name'])} | "
            f"{x['jiufa_label']}({x['jiufa_total']:+d}) | {mv} | {x['stage']} | "
            f"{esc(x['movement'])} | {x['abc']}段·{x['abc_char']} | **{x['tier']}** | {x['agreement']}/3 |")
    lines += [
        "",
        "## 3. 数据质量与边界",
        "",
        f"- **数据源历史上限豁免**：{len(capped)} 个板块不足 600 根周K（"
        + "；".join(f"{z['name']} {z['code']} {z['bars']}根" for z in capped)
        + "），属真实缺失、不臆造。",
        "- **无量能**：板块指数 2021-12 前 `volume=0`，量能项记 0、不跨板块比绝对量；"
        "红绿K数量仍用全部已收盘周。",
        "- **低点回填**：`low<=0` 的异常周K按 `min(open, close, high)` 回填，防假摆动低点。",
        f"- **守界**：{g.COMPLIANCE}。",
        "- **SELF-DEFINED**：九法原文是日内 5min 工具；周线方向/MA/五阶段均为本库级别上移口径。"
        "缠论 ABC 只是最近 3 条交替线段的编号，与波浪 ABC 不等价。",
        "",
        "## 4. 关联",
        "",
        "- 同口径 → [[wiki/06-invest/13-market-views/global-index-chan-jiufa|全球指数九法+缠论判读]]",
        "- 单维方向 → [[wiki/06-invest/13-market-views/sector-weekly-direction|申万 414 板块周线方向排名]]",
        "- 方法 → [[wiki/06-invest/03-foundation/weekly-direction-indicator|周线方向指标]] · "
        "[[wiki/06-invest/10-chan/01-concepts/movement-type|缠论走势类型完全分类]]",
        "- 索引 → [[wiki/06-invest/13-market-views/_index|市场视图索引]]",
        "",
    ]
    (VIEWDIR / "sector-chan-jiufa.md").write_text("\n".join(lines), encoding="utf-8")


def write_level_view(lvl: str, rows: list[dict], built: str, capped: list[dict]) -> None:
    sub = [x for x in rows if x["level"] == lvl]
    by_tier = Counter(x["tier"] for x in sub)
    by_stage = Counter(x["stage"] for x in sub)
    by_movement = Counter(x["movement"] for x in sub)
    tier_counts = " · ".join(f"{t} {by_tier[t]}" for t in g.TIERS)
    stage_counts = " · ".join(f"{s} {by_stage[s]}" for s in g.STAGE_ORDER if by_stage[s])
    movement_counts = " · ".join(f"{k} {v}" for k, v in by_movement.most_common())
    cn = LEVEL_CN[lvl]
    lines = frontmatter(f"申万{cn}板块 九法+缠论 周线方向判读",
                        f"{cn}板块九法缠论,{cn}方向判读", built)
    lines += [
        f"# 申万{cn}板块 九法+缠论 周线方向判读",
        "",
        f"> [!NOTE] 对 {len(sub)} 个{cn}板块，逐项展开**九法周线方向（红绿K+量能比+十字星）**、"
        "**九法势（MA5/12/72 数值与排序）**、**九法阶段**、**缠论三层结构（走势类型/构件链/背驰 + ABC段定位 + 三类买卖点结构登记）**，"
        "三维机械投票判方向。与全球指数完全同口径，只判方向、不荐股（R1/R5/R6）。",
        "",
        f"> 生成时间：{built}｜覆盖 {len(sub)} {cn}板块｜综合方向：{tier_counts}｜"
        f"九法阶段：{stage_counts}｜缠论走势类型：{movement_counts}。",
        "",
        "## 1. 口径与读法",
        "",
        "| 维度 | 数据 | 机械判据 | 作用 |",
        "|---|---|---|---|",
        "| 九法周线方向 | 上一次低点周→当前周，已收盘周实体红/绿K + 红K均量÷绿K均量 | 数量占比差 >+10pct 记 +1、<-10pct 记 -1；量能比 >1.2 记 +1、<0.83 记 -1 | 总分符号入投票 |",
        "| 九法势（MA） | 周线 MA5/12/72 数值 + 实际从高到低排序 + 5周斜率 | 5>12>72 多头 / 5<12<72 空头 / 其余交织（列三对关系） | 多头 +1 / 空头 -1 / 交织 0 |",
        "| 九法阶段 | 五阶段判据逐条走（三线方向+结构+量能，优先级 1→5） | 第一个判据全过即命中 | 只定位，不改票 |",
        "| 缠论·层次一走势类型 | 线段中枢数量 + 相对位置 | 1中枢=盘整；≥2依次上移不重叠=上涨趋势、下移=下跌趋势 | 只定位，不改票 |",
        "| 缠论·层次二/三 | 构件链逐级计数 + 相邻同向段 MACD 面积对比 | 背驰候选须人工看图 | 只登记结构，不判买卖点 |",
        "| 缠论ABC + 三类买卖点 | 最近3条交替线段编A/B/C；背驰+中枢外/回踩不破/回抽不回 机械近似 | 末段方向入投票；ABC只定位 | 买卖点只登记结构候选（非操作位） |",
        "",
        f"> [!WARNING] **SELF-DEFINED + 守界**：{g.COMPLIANCE}。"
        "十字星只作方向参考（不改九法分、不进投票）；缠论 ABC 与波浪 ABC 不等价。完整口径见 "
        "[[wiki/06-invest/13-market-views/global-index-chan-jiufa|全球指数判读]]。",
        "",
        "## 2. 综合方向排名",
        "",
        "> 排序：综合方向档位 → 同向票数 → 九法方向分 → 量能比。方向一致性排序，不是强弱或买入排序。",
        "",
        "| 排名 | 代码 | 板块 | 九法方向 | 九法势 | 九法阶段 | 缠论走势类型 | 缠论ABC | 综合方向 | 同向票 |",
        "|---:|---|---|---|---|---|---|---|---|---:|",
    ]
    for x in sub:
        mv = x["ma_arr"] + ("（" + x["ma_interlace"] + "）" if x["ma_arr"] == "交织" else "")
        lines.append(
            f"| {x['level_rank']} | {x['code']} | {esc(x['name'])} | "
            f"{x['jiufa_label']}({x['jiufa_total']:+d}) | {mv} | {x['stage']} | "
            f"{esc(x['movement'])} | {x['abc']}段·{x['abc_char']} | **{x['tier']}** | {x['agreement']}/3 |")
    lines += [
        "",
        "## 3. 九法周线方向明细",
        "",
        "| 排名 | 板块 | 锚点周→当前周 | 已收盘周 | 红:绿 | 占比差 | 红K均量 | 绿K均量 | 量能比 | 十字星参考 | 九法分 |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    for x in sub:
        dj = x["doji_latest"]
        dj_txt = (f"{dj['zone']}·{dj['vol_state']}→{dj['direction_hint']}" if dj else "—")
        lines.append(
            f"| {x['level_rank']} | {esc(x['name'])} | {x['anchor']}→{x['current_week']} | "
            f"{x['closed_weeks']} | {x['red']}:{x['green']} | {x['share_diff_pct']:+.1f}pct | "
            f"{x['red_avg']:,.0f} | {x['green_avg']:,.0f} | {fmt_ratio(x['ratio'])} | "
            f"{esc(dj_txt)} | {x['jiufa_total']:+d} |")
    lines += [
        "",
        "> 量能比无数据的板块显示「无量」，量能项记 0 不臆造（逐板块 JSON `jiufa.direction.volume.unavailable=true`）。",
        "",
        "## 4. 九法势（MA5/12/72）明细",
        "",
        "| 排名 | 板块 | MA5 | MA12 | MA72 | 实际排序 | 排列 | 两两关系 | 交叉事件 | 阶段 |",
        "|---:|---|---:|---:|---:|---|---|---|---|---|",
    ]
    for x in sub:
        cr = x["ma_crosses"] or {}
        cr_txt = " / ".join(
            f"{k.replace('ma', '').replace('_', '×')} {cr[k]['type']}@{cr[k]['bars_ago']}周前"
            for k in ("ma5_ma12", "ma12_ma72") if k in cr) or "—"
        lines.append(
            f"| {x['level_rank']} | {esc(x['name'])} | {x['ma5']} | {x['ma12']} | {x['ma72']} | "
            f"{x['ma_order']} | {x['ma_arr']} | {x['ma_interlace']} | {cr_txt} | {x['stage']} |")
    lines += [
        "",
        "> 交织标签三对全写 `5?12·12?72·5?72`，直接可读谁在谁上；交叉事件标最近金叉/死叉距今周数。",
        "",
        "## 5. 缠论走势类型与结构",
        "",
        "| 排名 | 板块 | 走势类型（层次一） | 中枢数 | 构件链 K/合/型/笔/段/枢 | ABC角色 | 当前段 | 中枢位置 | 背驰候选 |",
        "|---:|---|---|---:|---|---|---|---|---:|",
    ]
    for x in sub:
        ch = x["chain"]
        chain = "/".join(str(ch[k]) for k in
                         ("k_bars", "merged_bars", "fractals", "strokes", "segments", "segment_centers"))
        lines.append(
            f"| {x['level_rank']} | {esc(x['name'])} | {esc(x['movement'])}"
            f"{' ⚠️' if x['movement_degraded'] else ''} | {x['center_count']} | {chain} | "
            f"{x['abc']}·{x['abc_char']} | {esc(x['abc_swing'])} | {x['center_pos']} | {x['div_cand']} |")
    lines += [
        "",
        "> ⚠️ 中枢宽度退化 >50% 标疑，不冒充「干净盘整」；走势类型只作结构定位、不改票。",
        "",
        "## 6. 缠论三类买卖点：结构登记（非操作位）",
        "",
        "> 缠论标准买卖点依赖次级别走势；本库只有周线单级别、不递归，下表是**周线笔/背驰机械近似候选**，"
        "须人工看图确认，不判买卖、不给操作位、不进投票（R5/C3）。完整判据流程见 "
        "[[wiki/06-invest/13-market-views/global-index-chan-jiufa|全球指数判读]] §8.1。",
        "",
        "分布（🟢买 / 🔴卖 / ⬜未现 / ⛔前提）：",
        "",
        "```",
        _dist_line(sub),
        "```",
        "",
        "| 排名 | 板块 | 类一 · 背驰+中枢外 | 类二 · 回踩不破 | 类三 · 回抽不回 |",
        "|---:|---|---|---|---|",
    ]
    for x in sub:
        lines.append(
            f"| {x['level_rank']} | {esc(x['name'])} | {x['sg1'][0]} | "
            f"{x['sg2'][0]} | {x['sg3'][0]} |")
    lines += [
        "",
        "> 格内 = 色块方向 · 最近候选日期(YY-MM-DD) · 全历史处数。历史出现 ≠ 当前有效；"
        "完整候选见逐板块 JSON `chan.structural_points`。",
        "",
        "## 7. 数据质量与边界",
        "",
        f"- 数据源历史上限豁免：{len(capped)} 个板块不足 600 根（"
        + "；".join(f"{z['name']} {z['code']} {z['bars']}根" for z in capped if z["level"] == lvl)
        + "），不臆造。",
        "- 板块指数 2021-12 前 `volume=0`，量能项记 0、不跨板块比绝对量；`low<=0` 按 min(O,C,H) 回填。",
        f"- 守界：{g.COMPLIANCE}。",
        "- 申万三级板块成分窄、方向分噪音高于一级；同名跨层级不可直接横比绝对点位。",
        "",
        "## 8. 关联",
        "",
        "- 总览 → [[wiki/06-invest/13-market-views/sector-chan-jiufa|板块九法缠论总览]]",
        "- 同口径 → [[wiki/06-invest/13-market-views/global-index-chan-jiufa|全球指数九法+缠论判读]]",
        "- 单维方向 → [[wiki/06-invest/13-market-views/sector-weekly-direction|板块周线方向排名]]",
        "",
    ]
    (VIEWDIR / f"sector-chan-jiufa-{lvl}.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    universe = list(csv.DictReader(UNIVERSE.open(encoding="utf-8")))
    store = json.loads(WEEKSTORE.read_text(encoding="utf-8"))
    missing = [r["code"] for r in universe if r["code"] not in store]
    if missing:
        print(f"缺周K：{len(missing)} 个 → {missing[:10]}", file=sys.stderr)
        return 2

    OUTDIR.mkdir(parents=True, exist_ok=True)
    built = g.now_iso()
    rows: list[dict] = []
    capped: list[dict] = []
    for r in universe:
        nodes = store.get(r["code"]) or []
        if len(nodes) < 72:
            print(f"⚠️ {r['code']} {r['name']} 周K不足72根({len(nodes)})，跳过")
            continue
        bars, imputed = g.clean_bars(nodes)
        if len(bars) < 600:
            capped.append({"name": r["name"], "code": r["code"], "bars": len(bars),
                           "level": r["level"]})
        payload, row = build_row(bars, r, built)
        payload["data_quality"]["low_imputed"] = imputed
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

    write_overview(rows, built, capped)
    for lvl in LEVELS:
        write_level_view(lvl, rows, built, capped)

    by_tier = Counter(x["tier"] for x in rows)
    by_stage = Counter(x["stage"] for x in rows)
    by_movement = Counter(x["movement"] for x in rows)
    print(f"落盘 {len(rows)} 板块｜综合方向：" + " · ".join(f"{t} {by_tier[t]}" for t in g.TIERS))
    print("九法阶段：" + " · ".join(f"{s} {by_stage[s]}" for s in g.STAGE_ORDER if by_stage[s]))
    print("缠论走势类型：" + " · ".join(f"{k} {v}" for k, v in by_movement.most_common()))
    print(f"数据源上限豁免：{len(capped)} 个板块")
    print(f"视图 → 总览 + {len(LEVELS)} 分层 → {VIEWDIR.relative_to(bwd.KB)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
