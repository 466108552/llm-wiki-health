#!/usr/bin/env python3
"""知识库个股三榜并列排名：周线九法 / 周线缠论 / 十维基本面 + 估值成长风险扩展列。

口径（2026-12-03 用户纠正后确认，替代原「加权总分」口径）：
  - 三者**并列分开**，不再把九法+缠论压成「技术面分」再与基本面加权。
  - 九法分 = weekly.jiufa.direction.score.total (-2~+2)
             + verdict.votes["九法势(MA)"] (-1~+1)  → 范围 -3~+3
  - 缠论分 = weekly.chan.vote (-1~+1)（周线末段方向）
  - 十维分 = dimensions/{code}.json 的 composite 原始分 + 131 只池内分位
  - 三张独立榜：九法榜 / 缠论榜 / 十维榜，各自按自身分数降序
  - 主表三列并列；「名次和」= 九法名次 + 缠论名次 + 十维名次，越小越靠前，
    **仅为参考序，不是总分、不加权**，只在三项齐全标的计算。

2026-12-03 扩展（用户要求「一屏对比所有股票、找无风险与感兴趣标的」）：
  附加五列**只读事实列**，不参与三榜、不改名次和、不加权、不荐股：
  - 风格       = 按 screen-rules 的 growth/pe_pct/peg 规则推 style（value/growth/balanced/unrated）
  - PE3y分位   = valuation/{code}-band.json 的 windows.3y.pe_ttm.percentile
  - 增速       = quarters/{code}-quarters.json 的 latest.np_yoy_pct（归母累计同比，%）
  - PEG        = PE_TTM(当前) / 增速(%)，仅增速≥5%且PE有效时算，否则「—」（同 build_screen 口径）
  - 财务风险   = 基于 financials/quarters/screen 硬数据的**判定信号**（非主观打分）：
                 R1 负债率>70% / R2 净现比<0.8 / R3 扣非占比<70% /
                 R4 归母同比<-30% / R5 存货÷合同负债>4 且 合同负债同比≤0 /
                 R6 screen L1 否决命中(v1/v3/v5)。零信号=低风险；1 条=关注；≥2 条或否决=高风险。
  缺数据记「—」/「未检」，不补 0、不臆造（R3）。

守界：R1 不荐股、R5 缠论只登记结构事实、R6 阶段/信号不升格为买卖点或操作位。
本排名是知识库内部相对排序，不是收益预测，也不是买卖建议。

输出（覆盖原加权版产物）：
  04-meta/stock-composite-rank/ranking.csv   （主表 + 未覆盖，含扩展列）
  04-meta/stock-composite-rank/ranking.json  （meta + main + boards + uncovered + risk_lists）
  13-market-views/stock-composite-rank.md    （三榜并列总览 + 一屏对比 + 无风险/感兴趣候选）
"""
from __future__ import annotations

import csv
import json
import sys
from bisect import bisect_left, bisect_right
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_weekly_direction as bwd  # noqa: E402

INV = bwd.INV
DIMDIR = INV / "04-meta" / "dimensions"
SCDIR = INV / "04-meta" / "stock-chan-jiufa"
OUTDIR = INV / "04-meta" / "stock-composite-rank"
VIEWDIR = INV / "13-market-views"
VALDIR = INV / "04-meta" / "valuation"
QTDIR = INV / "04-meta" / "quarters"
SCRDIR = INV / "04-meta" / "screen"
ASSETDIR = INV / "02-assets"
DELISTDIR = INV / "04-meta" / "delist-risk"

CSV_HEADER = [
    "名次和", "代码", "名称", "分组",
    "九法分", "九法名次", "方向分", "MA票", "九法阶段",
    "缠论分", "缠论名次", "走势类型", "ABC段", "中枢位置",
    "十维分", "十维名次", "十维分位", "周线方向",
    "风格", "PE3y分位", "增速", "PEG", "毛利率", "财务风险", "风险信号",
    "退市风险", "退市触发", "数据状态",
]

# 风格判定阈值（对齐 analyze_stock_style.py 的 STYLE_RULES + screen-rules.yaml）
STYLE_VALUE_PCT_MAX = 30
STYLE_VALUE_GROWTH_MIN, STYLE_VALUE_GROWTH_MAX = 0, 15
STYLE_GROWTH_MIN, STYLE_GROWTH_PEG_MAX = 25, 1.5
STYLE_LOSS_FLOOR = -30
PEG_MIN_GROWTH = 5.0  # 增速 <5% 时 PEG 无意义，不计算（build_screen.py 同口径）

# 财务风险判定阈值（可解释硬指标，非主观打分）
R_DEBT_HI = 70.0          # 资产负债率 > 70%
R_CASH_LO = 0.8           # 净现比(经营现金流/归母) < 0.8
R_DEDUCT_LO = 70.0        # 扣非占归母 < 70%
R_GROWTH_FLOOR = -30.0    # 归母同比 < -30%（亏损/周期底）
R_INV_CL_HI = 4.0         # 存货 ÷ 合同负债 > 4 且合同负债同比 ≤ 0（备货无订单迹象）

DASH = "—"


def esc(x) -> str:
    return str(x).replace("|", "\\|")


def num(v):
    if v is None or v == "" or v == DASH:
        return None
    try:
        f = float(v)
        return f if f == f else None  # 滤 NaN
    except (TypeError, ValueError):
        return None


def percentile(sorted_vals: list[float], v: float) -> float:
    """平均秩分位：并列值取中位秩，0=池内最低，100=池内最高。"""
    n = len(sorted_vals)
    if n <= 1:
        return 100.0
    lo = bisect_left(sorted_vals, v)
    hi = bisect_right(sorted_vals, v)
    return round(((lo + hi - 1) / 2) / (n - 1) * 100, 2)


def load_dims() -> dict[str, dict]:
    out = {}
    for p in DIMDIR.glob("*.json"):
        try:
            o = json.loads(p.read_text(encoding="utf-8"))
            c = o.get("composite")
            if isinstance(c, (int, float)):
                out[p.stem] = {"composite": float(c), "built_at": o.get("built_at", "")}
        except (OSError, ValueError):
            continue
    return out


def load_sc() -> dict[str, dict]:
    out = {}
    for p in SCDIR.glob("*.json"):
        if p.name == "ranking.json":
            continue
        out[p.stem] = json.loads(p.read_text(encoding="utf-8"))
    return out


def load_valuation() -> dict[str, dict]:
    """PE3y 分位 + 当前 PE_TTM/PB_MRQ（valuation 带，覆盖主表 128/128）。"""
    out = {}
    for p in VALDIR.glob("*-band.json"):
        try:
            o = json.loads(p.read_text(encoding="utf-8"))
            w3 = (o.get("windows") or {}).get("3y") or {}
            pe = w3.get("pe_ttm") or {}
            pb = w3.get("pb_mrq") or {}
            out[p.stem.replace("-band", "")] = {
                "pe": num(pe.get("current")),
                "pe3_pct": num(pe.get("percentile")),
                "pb3_pct": num(pb.get("percentile")),
                "as_of": o.get("as_of", ""),
            }
        except (OSError, ValueError):
            continue
    return out


def load_quarters() -> dict[str, dict]:
    """最新季报硬数据 + 订单备货对比（覆盖主表 128/128）。"""
    out = {}
    for p in QTDIR.glob("*-quarters.json"):
        try:
            o = json.loads(p.read_text(encoding="utf-8"))
            out[p.stem.replace("-quarters", "")] = {
                "latest": o.get("latest") or {},
                "order": o.get("order_vs_inventory") or {},
                "as_of": o.get("as_of", ""),
            }
        except (OSError, ValueError):
            continue
    return out


def load_screen() -> dict[str, dict]:
    """screen 的 L1 否决明细；只覆盖 T1 关注池 28 只，其余标「未检」。"""
    out = {}
    for p in SCRDIR.glob("*.json"):
        try:
            o = json.loads(p.read_text(encoding="utf-8"))
            out[p.stem] = {"veto": o.get("veto") or [], "grade": o.get("grade"), "total": o.get("total")}
        except (OSError, ValueError):
            continue
    return out


def load_delist() -> dict[str, dict]:
    """退市指标筛查结果（build_delist_risk.py 产物），只读挂接、不改排名。"""
    p = DELISTDIR / "risk.json"
    if not p.exists():
        return {}
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
        return {r["code"]: r for r in payload.get("records", [])}
    except (OSError, ValueError):
        return {}


def classify_style(pe3_pct, growth, peg) -> tuple[str, str]:
    """风格判定：value / growth / balanced / unrated（同 analyze_stock_style.py）。"""
    if pe3_pct is None or growth is None:
        return "unrated", "缺增速或PE3y分位"
    if growth < STYLE_LOSS_FLOOR:
        return "unrated", f"亏损/周期底 增速{growth:+.1f}%"
    if growth >= STYLE_GROWTH_MIN:
        if peg is not None and peg <= STYLE_GROWTH_PEG_MAX:
            return "growth", f"增速{growth:+.1f}% PEG{peg:.2f}"
        if peg is None:
            return "growth(低置信)", f"增速{growth:+.1f}% PEG缺失"
    if (pe3_pct <= STYLE_VALUE_PCT_MAX
            and STYLE_VALUE_GROWTH_MIN <= growth <= STYLE_VALUE_GROWTH_MAX):
        return "value", f"PE3y{pe3_pct:.0f}%分位 增速{growth:+.1f}%"
    return "balanced", f"PE3y{pe3_pct:.0f}%分位 增速{growth:+.1f}%"


def risk_assess(q: dict, scr: dict) -> tuple[str, list[str], str]:
    """财务风险判定：返回 (等级, 信号列表, 数据状态)。
    等级：低风险(0信号) / 关注(1信号) / 高风险(≥2信号或L1否决)。
    """
    lt = q.get("latest") or {} if q else {}
    order = q.get("order") or {} if q else {}
    signals: list[str] = []

    debt = num(lt.get("debt_ratio_pct"))
    if debt is not None and debt > R_DEBT_HI:
        signals.append(f"R1负债率{debt:.0f}%")
    np_yi = num(lt.get("np_yi"))
    ocf = num(lt.get("ocf_yi"))
    ded = num(lt.get("deduct_np_yi"))
    if np_yi is not None and np_yi > 0:
        if ocf is not None and ocf / np_yi < R_CASH_LO:
            signals.append(f"R2净现比{ocf/np_yi:.2f}")
        if ded is not None and ded / np_yi * 100 < R_DEDUCT_LO:
            signals.append(f"R3扣非{ded/np_yi*100:.0f}%")
    growth = num(lt.get("np_yoy_pct"))
    if growth is not None and growth < R_GROWTH_FLOOR:
        signals.append(f"R4增速{growth:+.0f}%")
    inv = num(lt.get("inventory_yi"))
    cl = num(lt.get("contract_liab_yi"))
    cl_yoy = num(order.get("contract_liab_yoy_pct"))
    if inv is not None and cl not in (None, 0) and cl_yoy is not None:
        if inv / cl > R_INV_CL_HI and cl_yoy <= 0:
            signals.append(f"R5存货/订单{inv/cl:.1f}")
    veto = scr.get("veto") or [] if scr else []
    if veto:
        signals.append("R6否决:" + "/".join(str(v.get("id", "?")) for v in veto))

    if not signals:
        level = "低风险"
    elif len(signals) >= 2 or veto:
        level = "高风险"
    else:
        level = "关注"
    state = "screen已检" if scr else "screen未检"
    return level, signals, state


def derive_extras(code: str, val: dict, q: dict, scr: dict) -> dict:
    pe = val.get("pe")
    pe3 = val.get("pe3_pct")
    growth = q.get("latest", {}).get("np_yoy_pct") if q else None
    growth = num(growth)
    peg = None
    if pe is not None and growth is not None and growth >= PEG_MIN_GROWTH:
        peg = round(pe / growth, 2)
    style, style_reason = classify_style(pe3, growth, peg)
    level, signals, state = risk_assess(q, scr)
    return {
        "style": style,
        "style_reason": style_reason,
        "pe": pe,
        "pe3_pct": pe3,
        "pb3_pct": val.get("pb3_pct"),
        "growth": growth,
        "rev_yoy": num(q.get("latest", {}).get("revenue_yoy_pct")) if q else None,
        "gross_margin": num(q.get("latest", {}).get("gross_margin_pct")) if q else None,
        "peg": peg,
        "risk_level": level,
        "risk_signals": signals,
        "screen_state": state,
        "valuation_date": val.get("as_of", ""),
        "quarters_date": q.get("as_of", "") if q else "",
    }


def build_records() -> tuple[list[dict], list[dict], dict]:
    dims = load_dims()
    val = load_valuation()
    qtr = load_quarters()
    scr = load_screen()
    delist = load_delist()
    fund_sorted = sorted(d["composite"] for d in dims.values())
    recs: list[dict] = []

    for code, sc in load_sc().items():
        jf = sc["weekly"]["jiufa"]
        ch = sc["weekly"]["chan"]
        wv = sc["weekly"]["verdict"]
        direction = int(jf.get("direction", {}).get("score", {}).get("total", 0) or 0)
        ma_vote = int(wv.get("votes", {}).get("九法势(MA)", 0) or 0)
        jf_score = direction + ma_vote
        ch_score = int(ch.get("vote", 0) or 0)
        abc = ch.get("abc", {}) or {}
        abc_label = f"{abc.get('current_role', '—')}段·{abc.get('c_character', '—')}"
        d = dims.get(code)
        rec: dict = {
            "code": code,
            "name": sc.get("name", ""),
            "sector_cn": sc.get("sector_cn", "—"),
            "tier": wv.get("tier", "—"),
            "jf_score": jf_score,
            "direction": direction,
            "ma_vote": ma_vote,
            "stage": (jf.get("stage", {}) or {}).get("candidate", "—"),
            "ch_score": ch_score,
            "movement": (ch.get("movement", {}) or {}).get("type", "—"),
            "abc": abc_label,
            "price_vs_center": ch.get("price_vs_center", "—"),
            "comp": round(d["composite"], 2) if d else None,
            "fund_pct": percentile(fund_sorted, d["composite"]) if d else None,
            "as_of": sc.get("as_of", ""),
        }
        rec.update(derive_extras(code, val.get(code, {}), qtr.get(code), scr.get(code)))
        dl = delist.get(code, {})
        rec["delist_level"] = dl.get("level", "未检")
        rec["delist_triggers"] = dl.get("triggers", [])
        recs.append(rec)

    def assign(items: list[dict], score_key: str, tie_keys: tuple[str, ...] = ()) -> dict[str, int]:
        items.sort(key=lambda x: (-x[score_key],) + tuple(-x[k] for k in tie_keys) + (x["code"],))
        ranks = {}
        for i, x in enumerate(items, 1):
            x["rank"] = i
            ranks[x["code"]] = i
        return ranks

    # 必须逐条拷贝：三榜各自写 rank，若共用同一批 dict 会相互覆盖
    jiufa_board = [dict(x) for x in recs]
    chan_board = [dict(x) for x in recs]
    fund_board = [dict(x) for x in recs if x["comp"] is not None]
    jf_ranks = assign(jiufa_board, "jf_score", ("direction", "ma_vote"))
    ch_ranks = assign(chan_board, "ch_score")
    fund_ranks = assign(fund_board, "comp")

    for x in recs:
        x["jf_rank"] = jf_ranks[x["code"]]
        x["ch_rank"] = ch_ranks[x["code"]]
        x["fund_rank"] = fund_ranks.get(x["code"])

    main = [x for x in recs if x["comp"] is not None]
    for x in main:
        x["sum_rank"] = x["jf_rank"] + x["ch_rank"] + x["fund_rank"]
    main.sort(key=lambda x: (x["sum_rank"], x["fund_rank"], x["code"]))

    uncovered = [x for x in recs if x["comp"] is None]
    uncovered.sort(key=lambda x: (-x["jf_score"], -x["ch_score"], x["code"]))

    # 一屏筛选候选（只读事实，不荐股）
    clean = [x for x in main if x["risk_level"] == "低风险"]
    # 感兴趣候选双重排雷：财务零信号 且 退市风险未命中高/中（用户核心诉求：别踩退市股）
    interesting = [
        x for x in main
        if x["style"] in ("value", "growth") and x["risk_level"] == "低风险"
        and x["delist_level"] not in ("高", "中")
    ]
    clean.sort(key=lambda x: (x["sum_rank"], x["code"]))
    interesting.sort(key=lambda x: (x["sum_rank"], x["code"]))

    meta = {
        "built_at": date.today().isoformat(),
        "method": {
            "jiufa": "周线方向分(-2~+2) + 九法势MA票(-1~+1) = 九法分(-3~+3)",
            "chan": "周线末段 vote(-1~+1) = 缠论分",
            "fundamental": "composite 原始分 + 在池内的平均秩分位",
            "boards": "三榜各自降序，不互相加权",
            "sum_rank": "名次和 = 九法名次 + 缠论名次 + 十维名次；仅为参考序，不是总分、不加权",
            "style": f"value(PE3y≤{STYLE_VALUE_PCT_MAX}%且增速{STYLE_VALUE_GROWTH_MIN}~{STYLE_VALUE_GROWTH_MAX}%) / "
                     f"growth(增速≥{STYLE_GROWTH_MIN}%且PEG≤{STYLE_GROWTH_PEG_MAX}) / balanced / unrated(亏损或数据缺)",
            "pe3_pct": "valuation/{code}-band.json windows.3y.pe_ttm.percentile（当前PE在自身近3年分布的位置）",
            "growth": "quarters/{code}-quarters.json latest.np_yoy_pct（归母累计同比 %）",
            "peg": f"PE_TTM(当前) ÷ 增速(%)，仅增速≥{PEG_MIN_GROWTH:.0f}%且PE有效时计算，否则「—」",
            "risk": "R1负债率>70% / R2净现比<0.8 / R3扣非占比<70% / R4归母同比<-30% / "
                    "R5存货÷合同负债>4且合同负债同比≤0 / R6 screen L1否决命中；"
                    "0信号=低风险，1条=关注，≥2条或否决=高风险",
        },
        "counts": {
            "sc_universe": len(recs),
            "dim_pool": len(dims),
            "main": len(main),
            "uncovered": len(uncovered),
            "clean": len(clean),
            "interesting": len(interesting),
            "valuation_cov": sum(1 for x in recs if x["pe3_pct"] is not None),
            "growth_cov": sum(1 for x in recs if x["growth"] is not None),
            "peg_cov": sum(1 for x in recs if x["peg"] is not None),
            "gm_cov": sum(1 for x in recs if x["gross_margin"] is not None),
            "screen_checked": sum(1 for x in recs if x["screen_state"] == "screen已检"),
            "delist_high": sum(1 for x in recs if x["delist_level"] == "高"),
            "delist_mid": sum(1 for x in recs if x["delist_level"] == "中"),
            "delist_na": sum(1 for x in recs if x["delist_level"] == "不适用"),
        },
        "compliance": (
            "R1 不荐股；R5 缠论只登记结构事实；R6 信号不升格为入场窗口。"
            "扩展列只读事实、不参与排名、不加权；「无风险/感兴趣候选」是研究线索不是买入清单。"
        ),
    }
    return main, uncovered, {
        "meta": meta,
        "main": main,
        "uncovered": uncovered,
        "boards": {"jiufa": jiufa_board, "chan": chan_board, "fundamental": fund_board},
        "risk_lists": {"clean": clean, "interesting": interesting},
    }


def fmt(v, suffix="", digits=1, dash=DASH):
    if v is None:
        return dash
    if isinstance(v, str):
        return v
    return f"{v:.{digits}f}{suffix}"


def csv_rows(main: list[dict], uncovered: list[dict]) -> list[list]:
    rows = []
    for x in main + uncovered:
        is_main = x["comp"] is not None
        rows.append([
            x["sum_rank"] if is_main else DASH,
            x["code"], x["name"], x["sector_cn"],
            x["jf_score"], x["jf_rank"], x["direction"], x["ma_vote"], x["stage"],
            x["ch_score"], x["ch_rank"], x["movement"], x["abc"], x["price_vs_center"],
            x["comp"] if is_main else DASH,
            x["fund_rank"] if is_main else DASH,
            x["fund_pct"] if is_main else DASH,
            x["tier"],
            x["style"], fmt(x["pe3_pct"], "%", 0), fmt(x["growth"], "%", 1),
            fmt(x["peg"], digits=2), fmt(x["gross_margin"], "%", 1),
            x["risk_level"], "、".join(x["risk_signals"]) or "无",
            x["delist_level"], "、".join(x["delist_triggers"]) or "无",
            "三项齐全" if is_main else "十维未覆盖",
        ])
    return rows


def board_table(items: list[dict], kind: str, limit: int = 30) -> list[str]:
    if kind == "jiufa":
        head = ["| 名次 | 代码 | 名称 | 九法分 | 方向分 | MA票 | 九法阶段 |",
                "|---:|---|---|---:|---:|---:|---|"]
        body = [[x["rank"], x["code"], x["name"], x["jf_score"], x["direction"],
                 x["ma_vote"], x["stage"]] for x in items]
    elif kind == "chan":
        head = ["| 名次 | 代码 | 名称 | 缠论分 | 走势类型 | ABC段 | 中枢位置 |",
                "|---:|---|---|---:|---|---|---|"]
        body = [[x["rank"], x["code"], x["name"], x["ch_score"], x["movement"],
                 x["abc"], x["price_vs_center"]] for x in items]
    else:
        head = ["| 名次 | 代码 | 名称 | 十维综合分 | 池内分位 | 周线方向 |",
                "|---:|---|---|---:|---:|---|"]
        body = [[x["rank"], x["code"], x["name"], f"{x['comp']:.2f}",
                 f"{x['fund_pct']:.2f}", x["tier"]] for x in items]
    out = head + ["| " + " | ".join(str(c) for c in r) + " |" for r in body[:limit]]
    if len(body) > limit:
        out.append(f"\n> 仅列前 {limit} 名；全量见 `04-meta/stock-composite-rank/ranking.json` 的 `boards.{kind}`。")
    return out


DELIST_MARK = {"高": "⛔高", "中": "⚠️中", "观察": "🔍观察", "未见(可检维度)": "未见", "不适用": "非A股", "未检": "未检"}


def _delist_cell(x: dict) -> str:
    lvl = x.get("delist_level", "未检")
    mark = DELIST_MARK.get(lvl, lvl)
    trig = "、".join(x.get("delist_triggers", []))
    return f"{mark}" + (f"（{esc(trig)}）" if trig else "")


def _full_row(x: dict) -> str:
    sig = "、".join(x["risk_signals"]) if x["risk_signals"] else "无"
    return (
        f"| {x['sum_rank']} | {x['code']} | {esc(x['name'])} | {esc(x['sector_cn'])} | "
        f"{x['jf_score']:+d} | {x['ch_score']:+d} | {x['comp']:.2f} | {x['fund_rank']} | "
        f"{esc(x['style'])} | {fmt(x['pe3_pct'],'%',0)} | {fmt(x['growth'],'%',1)} | "
        f"{fmt(x['peg'],digits=2)} | {fmt(x['gross_margin'],'%',1)} | "
        f"{x['risk_level']} | {esc(sig)} | "
        f"{_delist_cell(x)} | {x['tier']} |"
    )


FULL_HEAD = [
    "| 名次和 | 代码 | 名称 | 分组 | 九法分 | 缠论分 | 十维分 | 十维名次 | 风格 | PE3y分位 | 增速 | PEG | 毛利率 | 财务风险 | 风险信号 | 退市风险 | 周线方向 |",
    "|---:|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---|---|---|",
]


def view_lines(payload: dict) -> list[str]:
    meta = payload["meta"]
    c = meta["counts"]
    main, uncovered = payload["main"], payload["uncovered"]
    boards = payload["boards"]
    rl = payload["risk_lists"]
    built = meta["built_at"]

    out = [
        "---",
        'title: "知识库个股三榜并列（周线九法 / 周线缠论 / 十维基本面 + 估值成长风险）"',
        "aliases: [个股三榜并列, 九法缠论十维分榜, 个股综合排名, 个股一屏对比]",
        "tags: [kind:view, invest:foundation, qk:applied, freq:week]",
        "cssclasses: [sticky-table]",  # 启用 Obsidian sticky-table-header.css 片段，固定宽表表头
        f"created: {built}", f"updated: {built}",
        "status: published", "type: view", "layer: L5",
        "domain: general", "member: family", "confidence: medium",
        "---", "",
        "# 知识库个股三榜并列（周线九法 / 周线缠论 / 十维基本面 + 估值成长风险）", "",
        "> [!NOTE] 三者**并列分开**、互不加权：九法榜、缠论榜、十维榜各自独立排序；主表另给「名次和」作参考序。**名次和不是总分，不是收益预测，也不是买卖建议**（R1/R5/R6）。新增的风格/估值/成长/风险列是**只读事实列**，不参与排名、不加权。", "",
        "## 1. 口径", "",
        "- **九法分（周线）** = `direction.score.total`（低点周→当前周红绿K+量能比，−2~+2） + `九法势(MA)` 票（−1~+1） → 范围 −3~+3。",
        "- **缠论分（周线）** = `weekly.chan.vote`（末段方向，−1/0/+1）。只取结构事实的方向票，不做级别递归、不判买卖点。",
        "- **十维分** = `dimensions/{code}.json` 的 `composite` 原始分；分位为在池内的平均秩位置（换池会变）。",
        f"- **三张独立榜**：九法榜 {len(boards['jiufa'])} 只 / 缠论榜 {len(boards['chan'])} 只 / 十维榜 {len(boards['fundamental'])} 只，各自按自身分数降序，互不加权（dimensions 全池 {c['dim_pool']} 只，其中 3 只无判读未纳入十维榜）。",
        f"- **名次和** = 九法名次 + 缠论名次 + 十维名次，越小越靠前，仅在 **{c['main']} 只**三项齐全标的计算。它只是三者一致度的粗略参考，**不是总分**；三榜名次来自不同池，跨池名次不可严格等权解释。",
        f"- **覆盖**：{c['sc_universe']} 只判读池全列；{c['uncovered']} 只十维未覆盖单列、名次留空，不臆造。", "",
        "> [!tip] 新增扩展列的口径（2026-12-03）",
        f"- **风格**：`value` = PE3y分位≤{STYLE_VALUE_PCT_MAX}% 且增速 {STYLE_VALUE_GROWTH_MIN}~{STYLE_VALUE_GROWTH_MAX}%；`growth` = 增速≥{STYLE_GROWTH_MIN}% 且 PEG≤{STYLE_GROWTH_PEG_MAX}；其余 `balanced`；亏损/周期底（增速<{STYLE_LOSS_FLOOR}%）或数据缺为 `unrated`。同 [[wiki/06-invest/08-reviews/monthly/screen-2026-12|screen 风格判定]]。",
        f"- **PE3y分位** = 当前 PE_TTM 在自身近 3 年 PE 分布中的百分位（`valuation/{{code}}-band.json` 的 `windows.3y.pe_ttm.percentile`）；越低越处自身历史低位。覆盖 {c['valuation_cov']}/{c['sc_universe']} 只。",
        f"- **增速** = 最新季报归母净利润累计同比（`quarters/{{code}}-quarters.json` 的 `latest.np_yoy_pct`，%）。覆盖 {c['growth_cov']}/{c['sc_universe']} 只。",
        f"- **PEG** = 当前 PE_TTM ÷ 增速(%)，仅增速≥{PEG_MIN_GROWTH:.0f}% 且 PE 有效时计算，否则记「—」（同 `build_screen.py` 口径，避免分母接近 0 误杀低增速股）。覆盖 {c['peg_cov']}/{c['sc_universe']} 只。",
        f"- **毛利率** = 最新季报销售毛利率（`quarters/{{code}}-quarters.json` 的 `latest.gross_margin_pct`，%），报告期随季报（多为 2026Q3）；绝对值高低受行业模式影响（如化工/零售低、软件/医疗器械高），跨行业不可直接比高低，宜看同业与自身趋势。覆盖 {c['gm_cov']}/{c['sc_universe']} 只。只读事实列，不参与排名。",
        "- **财务风险（判断指标）**：逐条硬信号，非主观打分 —— "
        f"R1 资产负债率>{R_DEBT_HI:.0f}% · R2 净现比(经营现金流/归母)<{R_CASH_LO} · "
        f"R3 扣非占归母<{R_DEDUCT_LO:.0f}% · R4 归母同比<{R_GROWTH_FLOOR:.0f}% · "
        f"R5 存货÷合同负债>{R_INV_CL_HI:.0f} 且合同负债同比≤0 · "
        "R6 screen L1 一票否决命中(v1/v3/v5)。**零信号=低风险，1 条=关注，≥2 条或否决=高风险**。"
        f"screen 已检 {c['screen_checked']}/{c['sc_universe']} 只，未检只按前 5 条硬信号判定，不臆造否决结论。",
        f"- **退市风险**：挂接 [[wiki/06-invest/13-market-views/stock-delist-risk|退市指标筛查]]（2024 退市新规），"
        f"分 ⛔高 / ⚠️中 / 🔍观察 / 未见 / 非A股；池内高 {c['delist_high']} 只、中 {c['delist_mid']} 只（连续年报亏损）、"
        f"非A股 {c['delist_na']} 只（港股美股不适用 A 股规则）。**「中/观察」多为营收远超门槛的亏损，非立即退市**；"
        "D7–D10 规范类/造假无数据源标「未检」，不等于通过。此列只读、不改排名。", "",
        f"## 2. 一屏对比：三榜并列 + 估值成长风险 + 退市（{c['main']} 只，按名次和参考序）", "",
        "> 全 17 列；横向滚动查看。九法/缠论/十维/名次和为原三榜口径，右侧七列仅为附加事实，不影响排序。"
        "**先看「退市风险」列排雷，再看排名**：⛔高 / ⚠️中 优先人工核实。", "",
    ]
    out += FULL_HEAD
    for x in main:
        out.append(_full_row(x))

    out += [
        "", f"## 2b. 十维未覆盖（{len(uncovered)} 只，不计名次和）", "",
        "> 有九法+缠论判读，但不在十维基本面池内；名次与十维相关列记「—」，扩展列照常登记。", "",
        "| 代码 | 名称 | 分组 | 九法分 | 缠论分 | 风格 | 毛利率 | 财务风险 | 退市风险 |",
        "|---|---|---|---:|---:|---|---:|---|---|",
    ]
    for x in uncovered:
        out.append(
            f"| {x['code']} | {esc(x['name'])} | {esc(x['sector_cn'])} | "
            f"{x['jf_score']:+d} | {x['ch_score']:+d} | {esc(x['style'])} | "
            f"{fmt(x['gross_margin'],'%',1)} | {x['risk_level']} | {_delist_cell(x)} |"
        )

    out += [
        "", f"## 3. 财务零信号清单（{len(rl['clean'])} 只，主表内 R1–R6 均未触发）", "",
        "> [!warning] 这是**财务硬信号为零**的研究线索，不等于「无风险」或「可买入」；"
        "business model、行业周期、估值是否透支需另判（R1）。", "",
        "| 名次和 | 代码 | 名称 | 分组 | 风格 | PE3y分位 | 增速 | PEG | 毛利率 | 十维分 | 九法分 | 缠论分 | 退市风险 |",
        "|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for x in rl["clean"]:
        out.append(
            f"| {x['sum_rank']} | {x['code']} | {esc(x['name'])} | {esc(x['sector_cn'])} | "
            f"{esc(x['style'])} | {fmt(x['pe3_pct'],'%',0)} | {fmt(x['growth'],'%',1)} | "
            f"{fmt(x['peg'],digits=2)} | {fmt(x['gross_margin'],'%',1)} | "
            f"{x['comp']:.2f} | {x['jf_score']:+d} | {x['ch_score']:+d} | "
            f"{_delist_cell(x)} |"
        )

    out += [
        "", f"## 4. 感兴趣候选（{len(rl['interesting'])} 只：风格 value/growth + 财务零信号）", "",
        "> [!warning] 这是**待研究候选**，不是买入清单。风格低估值或高成长 + 财务硬信号为零 + "
        "**退市风险未命中高/中**才进清单；进场还要过价值确认 + 九法时机双闸门（R1/R6）。"
        "增速>100% 多为低基数反弹，PEG 会虚低，只作登记不作比较。", "",
        "| 名次和 | 代码 | 名称 | 分组 | 风格 | PE3y分位 | 增速 | PEG | 毛利率 | 十维分 | 九法分 | 缠论分 | 周线方向 | 退市风险 |",
        "|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for x in rl["interesting"]:
        out.append(
            f"| {x['sum_rank']} | {x['code']} | {esc(x['name'])} | {esc(x['sector_cn'])} | "
            f"{esc(x['style'])} | {fmt(x['pe3_pct'],'%',0)} | "
            f"{fmt(x['growth'],'%',1)} | {fmt(x['peg'],digits=2)} | {fmt(x['gross_margin'],'%',1)} | "
            f"{x['comp']:.2f} | {x['jf_score']:+d} | {x['ch_score']:+d} | {x['tier']} | {_delist_cell(x)} |"
        )

    out += ["", f"## 5. 九法榜（{len(boards['jiufa'])} 只，按九法分降序）", ""]
    out += board_table(boards["jiufa"], "jiufa")
    out += ["", f"## 6. 缠论榜（{len(boards['chan'])} 只，按缠论分降序）", ""]
    out += board_table(boards["chan"], "chan")
    out += ["", f"## 7. 十维榜（{len(boards['fundamental'])} 只，按 composite 降序）", ""]
    out += board_table(boards["fundamental"], "fundamental")

    out += [
        "", "## 8. 数据边界与守界", "",
        f"- **数据时点**：判读与维度均为 2026-12-02 口径；估值带/季报同为 2026-12-02/2026-09-30 口径；本视图生成于 {built}。",
        "- **九法分**来自周线方向指标（低点周→当前周），当前周未收盘不计数；`volume=0` 视为历史接口无数据、量能项记 0。",
        "- **缠论分**是周线单级别机械末段方向；走势类型/ABC/三类买卖点只作结构定位与登记，不改票、不判操作位。",
        "- **名次和**跨池（三榜池不同），只作粗略一致度参考；不应当作可比的绝对分数。",
        "- **扩展列**来自 valuation/quarters/screen 的既有数据，只读事实，不参与三榜、不加权、不预测收益。",
        "- **财务风险**是六条可解释硬信号的登记，不是审计结论或信用评级；screen 未检标的按前五条判定，不臆造否决。",
        "- **退市风险**来自 2024 退市新规多维筛查，是指标登记非交易所判定；D4/D5 单日快照需核实连续 20 日，D7–D10 无数据源标「未检」不等于通过；港股美股标「不适用」。",
        "- **R1/R5/R6**：不荐股、缠论只登记结构事实、信号不升格为入场窗口。排名靠前、财务零信号或退市未见都不等于买点成立。", "",
        "## 9. 关联", "",
        "- **退市排雷** → [[wiki/06-invest/13-market-views/stock-delist-risk|个股退市指标多维度筛查]]（先看这里排除高危再看排名）",
        "- 技术面明细 → [[wiki/06-invest/13-market-views/stock-chan-jiufa|个股九法+缠论判读]]",
        "- 同口径 → [[wiki/06-invest/13-market-views/global-index-chan-jiufa|全球指数]] · [[wiki/06-invest/13-market-views/sector-chan-jiufa|申万板块]]",
        "- 方法 → [[wiki/06-invest/03-foundation/weekly-direction-indicator|周线方向指标]] · [[wiki/06-invest/10-chan/01-concepts/movement-type|缠论走势类型完全分类]]",
        "- 筛选/风格 → [[wiki/06-invest/08-reviews/monthly/screen-2026-12|当期关注池筛选]] · [[wiki/06-invest/02-assets/300760-迈瑞医疗|标的页可比筛选指标样例]]",
        "- 估值/财务 → 估值带 `04-meta/valuation/{code}-band.json`（PE_TTM/PB_MRQ 的 1/3/5 年分位）、季报硬数据 `04-meta/quarters/{code}-quarters.json`、财务年报 `04-meta/financials/annual.csv`（均为 04-meta 数据文件，非 wiki 页）。",
        "- 索引 → [[wiki/06-invest/13-market-views/_index|市场视图索引]]", "",
    ]
    return out


def main() -> int:
    main_rows, uncovered, payload = build_records()
    OUTDIR.mkdir(parents=True, exist_ok=True)
    VIEWDIR.mkdir(parents=True, exist_ok=True)

    with (OUTDIR / "ranking.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADER)
        w.writerows(csv_rows(main_rows, uncovered))

    (OUTDIR / "ranking.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    (VIEWDIR / "stock-composite-rank.md").write_text(
        "\n".join(view_lines(payload)), encoding="utf-8",
    )
    c = payload["meta"]["counts"]
    print(f"三榜并列已生成：九法榜{len(payload['boards']['jiufa'])} / "
          f"缠论榜{len(payload['boards']['chan'])} / "
          f"十维榜{len(payload['boards']['fundamental'])}；主表{c['main']} + 未覆盖{c['uncovered']}")
    print(f"  扩展列覆盖：PE3y {c['valuation_cov']} / 增速 {c['growth_cov']} / "
          f"PEG {c['peg_cov']} / 毛利率 {c['gm_cov']} / screen已检 {c['screen_checked']}")
    print(f"  财务零信号 {c['clean']} 只 / 感兴趣候选 {c['interesting']} 只")
    print(f"  {OUTDIR/'ranking.csv'}")
    print(f"  {OUTDIR/'ranking.json'}")
    print(f"  {VIEWDIR/'stock-composite-rank.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
