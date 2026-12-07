#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""经济周期四阶段定位：从 macro cn_core 快照 → 阶段判定 + 逐条判据留痕 → 周度视图页。

为什么要有这支脚本：
  四阶段（复苏/繁荣/滞涨/衰退）此前只停留在框架，market.md §1.3 长期「当前位置待投喂」。
  手判会漂、会挑对自己有利的那组指标。本脚本把增长×通胀逐条走一遍，输出 passed + 实测值，
  不跳步、不并项。库存/信贷/产能只做一致性校验，不单独改阶段。

守 R1：不荐股、不点名个股、不给买卖点/目标价。
守 R5：只描述已发生的宏观读数，不预测下一步阶段何时到来。
守 R6：只输出「阶段候选 + 风格池方向」，阶段结论由人确认，不生成入场窗口、不当 gate。
守 R3：每条数值带单位 + 数据时点；口径分层（代理变量=官方，阈值分档=自建 SELF-DEFINED）。

输入：04-meta/cycle-position/snapshot-YYYY-MM-DD.json（取最新一份）
产出：04-meta/cycle-position/history.json（判定留痕，逐周追加）+ 13-market-views/cycle-position.md

用法：
  python3 scripts/build_cycle_position.py                 # 自动取最新 snapshot
  python3 scripts/build_cycle_position.py --date 2026-12-04  # 指定快照
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
OUT_DIR = INV / "04-meta" / "cycle-position"
VIEW_PATH = INV / "13-market-views" / "cycle-position.md"
HISTORY = OUT_DIR / "history.json"
CST = timezone(timedelta(hours=8))

# 阈值分档：自建（SELF-DEFINED），见 03-foundation/cycle-positioning-framework.md §三/§四
PPI_HIGH = 3.0          # PPI 同比 >3% 记高通胀
PMI_LINE = 50.0         # PMI 荣枯线
YTM_HIGH = 2.0          # 10Y 国债 >2% 辅助确认通胀预期
CAPU_TIGHT = 75.0       # 产能利用率 >75% 偏紧
CAPU_EXCESS = 70.0      # <70% 偏过剩

# 增长维度各项：(字段, 中文名, 方向语义, 单位)
GROWTH_ITEMS = [
    ("GDP_REAL_GDP_CUR_YOY", "GDP当季实际同比", "higher", "%"),
    ("VAD_IAV_CUM_YOY", "工业增加值累计同比", "higher", "%"),
    ("PMI_PMI_MANU", "制造业PMI", "higher", ""),        # 用 PMI_LINE 判
    ("PMI_PMI_COMPREHENSIVE_CCZS", "综合PMI", "higher", ""),
    ("CONSUMP_CONSUMP_CUR_YOY", "社零当月同比", "higher", "%"),
    ("CONSUMP_CAR_CUM_YOY", "汽车消费累计同比", "higher", "%"),
    ("INV_INV_MANU_CUM_YOY", "制造业投资累计同比", "higher", "%"),
    ("INV_REALESTATE_AMT_CUR_YOY", "地产投资当月同比", "higher", "%"),
    ("INV_REALESTATE_NEW_CUM_YOY", "地产新开工累计同比", "higher", "%"),
    ("INV_REALESTATE_SALED_CUM_YOY", "地产销售累计同比", "higher", "%"),
]

STAGE_META = {
    "复苏": ("进攻池", "成长 / 可选消费 / 地产链", "高增长 + 低通胀 → 盈利与估值同升（戴维斯双击）"),
    "繁荣": ("周期池", "资源 / 原材料 / 设备", "高增长 + 高通胀 → 盈利驱动、估值受压"),
    "滞涨": ("防御池", "必选消费 / 现金 / 上游资源", "低增长 + 高通胀 → 盈利估值双杀"),
    "衰退": ("等待池", "高股息 / 债券 / 成长洼地", "低增长 + 低通胀 → 估值修复先于基本面"),
}


def latest_snapshot() -> Path:
    snaps = sorted(OUT_DIR.glob("snapshot-*.json"), reverse=True)
    if not snaps:
        raise SystemExit(f"[FATAL] 无快照: {OUT_DIR}/snapshot-*.json")
    return snaps[0]


def flatten(snap: dict) -> dict:
    """把分组快照摊平成 字段->值。"""
    out = {}
    for group, payload in snap.items():
        if group.startswith("_") or not isinstance(payload, dict):
            continue
        for k, v in payload.items():
            out[k] = v
    return out


def vintage_of(field: str, v: dict) -> str:
    """字段名 → 数据时点（快照 vintage 按组登记，这里按前缀还原到字段）。"""
    prefixes = [
        ("GDP_", "GDP_REAL_GDP_CUR_YOY"), ("VAD_", "VAD_IAV_CUM_YOY"),
        ("PMI_", "PMI_PMI_MANU"), ("CONSUMP_", "CONSUMP"), ("INV_", "INV"),
        ("FINANCING_", "FINANCING"), ("CURV_", "CURV"), ("CAPU_", "CAPU"),
        ("PPI_", "CPI_PPI"), ("YTM_", "YTM_YIELD_10Y"), ("CURP_", "CURP"),
        ("PROFIT_", "PROFIT"),
    ]
    for pre, key in prefixes:
        if field.startswith(pre):
            return v.get(key, "—")
    return "—"


def fmt_val(val, unit: str = "") -> str:
    """数值格式化：保留 1 位小数，避免 -34.249504% 这类长尾。"""
    if val is None:
        return "—"
    if isinstance(val, float):
        return f"{val:.1f}{unit}"
    return f"{val}{unit}"


def growth_signs(flat: dict) -> list[dict]:
    rows = []
    for field, label, _, unit in GROWTH_ITEMS:
        val = flat.get(field)
        if val is None:
            rows.append({"field": field, "label": label, "val": None, "sign": 0, "unit": unit, "passed": False})
            continue
        line = PMI_LINE if "PMI" in field else 0.0
        sign = 1 if val > line else (-1 if val < line else 0)
        rows.append({"field": field, "label": label, "val": val, "sign": sign,
                     "unit": unit, "line": line, "passed": sign > 0})
    return rows


def judge(snap: dict) -> dict:
    flat = flatten(snap)
    g_rows = growth_signs(flat)
    g_score = sum(r["sign"] for r in g_rows)
    g_state = "高增长" if g_score >= 0 else "低增长"

    ppi = flat.get("PPI_PPI_YOY")
    ppi_prod = flat.get("PPI_PPI_YOY_PRODUCE")
    ytm10 = flat.get("YTM_YIELD_10Y")
    inf_high = (ppi is not None and ppi > PPI_HIGH) or (ytm10 is not None and ytm10 > YTM_HIGH)
    i_state = "高通胀" if inf_high else "低通胀"

    stage = {
        ("高增长", "低通胀"): "复苏", ("高增长", "高通胀"): "繁荣",
        ("低增长", "高通胀"): "滞涨", ("低增长", "低通胀"): "衰退",
    }[(g_state, i_state)]

    # 一致性校验（不改阶段，只标注）
    checks = []
    prod_inv = flat.get("PMI_MANU_PRODUCT_INVENTORY")
    if prod_inv is not None:
        checks.append(("库存", "产成品库存PMI", prod_inv, "补库" if prod_inv > PMI_LINE else "去库"))
    inc_yoy = flat.get("FINANCING_SR_INC_YOY")
    if inc_yoy is not None:
        checks.append(("信贷", "社融增量同比", inc_yoy, "边际收紧" if inc_yoy < 0 else "扩张"))
    capu = flat.get("CAPU_CAPU")
    if capu is not None:
        tag = "偏紧" if capu > CAPU_TIGHT else ("过剩" if capu < CAPU_EXCESS else "中性")
        checks.append(("产能", "产能利用率", capu, tag))

    return {
        "date": snap.get("snapshot_date"),
        "generated_at": datetime.now(CST).isoformat(timespec="seconds"),
        "vintage": snap.get("vintage", {}),
        "growth_score": g_score, "growth_state": g_state, "growth_rows": g_rows,
        "ppi_yoy": ppi, "ppi_produce_yoy": ppi_prod, "ytm10": ytm10, "inflation_state": i_state,
        "stage": stage, "checks": checks,
        "pool": STAGE_META[stage][0], "pool_detail": STAGE_META[stage][1], "logic": STAGE_META[stage][2],
    }


def confirm_stage(hist: list, cur: dict) -> tuple[str, str]:
    """连续 2 期同向才切换；不足 2 期沿用上期并标『首期/待确认』。"""
    if not hist:
        return cur["stage"], "首期判定，无历史序列，待下周确认"
    prev = hist[-1]
    if prev["stage"] == cur["stage"]:
        n = 1
        for h in reversed(hist[:-1]):
            if h["stage"] == cur["stage"]:
                n += 1
            else:
                break
        return cur["stage"], f"连续 {n+1} 期同一阶段，确认"
    return prev["stage"], f"本期算出「{cur['stage']}」与上期「{prev['stage']}」不一致，按纪律维持上期，标存疑待连续确认"


def render_md(cur: dict, confirmed: str, note: str, hist: list) -> str:
    d = cur["date"]
    v = cur["vintage"]
    lines = [
        "---",
        'title: "经济周期四阶段定位（周度）"',
        "aliases: [周期定位, 四阶段周报, cycle-position]",
        "tags: [kind:view, invest:method, meta:auto]",
        f"created: 2026-12-04",
        f"updated: {d}",
        "status: published",
        "type: overview",
        "layer: L4",
        "domain: general",
        "member: family",
        "confidence: medium",
        "generated_by: scripts/build_cycle_position.py",
        "---",
        "",
        "# 经济周期四阶段定位（周度）",
        "",
        f"> [!NOTE] 脚本周更，**只读宏观背景层**。当前判定：**{confirmed}**（{cur['growth_state']} + {cur['inflation_state']}）。{note} 不荐股、不预测、不进执行 gate；个股买卖仍以趋势线主档为准。",
        "",
        f"> 数据时点 {d} · 生成 {cur['generated_at']} · 来源 MCP `data_macro cn_core`（官方口径） · 阈值分档自建（SELF-DEFINED，见 [[wiki/06-invest/03-foundation/cycle-positioning-framework|框架 §四]]）",
        "",
        "## 1. 本周结论",
        "",
        "| 项 | 值 |",
        "|---|---|",
        f"| 增长维度 | {cur['growth_state']}（增长分 {cur['growth_score']:+d}） |",
        f"| 通胀维度 | {cur['inflation_state']}（PPI 同比 {cur['ppi_yoy']}%） |",
        f"| 阶段判定 | **{confirmed}** |",
        f"| 风格池方向 | {cur['pool']}：{cur['pool_detail']} |",
        f"| 逻辑 | {cur['logic']} |",
        f"| 确认状态 | {note} |",
        "",
        "## 2. 增长维度逐条判据（不跳步、不并项）",
        "",
        "| 指标 | 读数 | 分界 | 符号 | 数据时点 |",
        "|---|---:|---:|:---:|---|",
    ]
    for r in cur["growth_rows"]:
        val = fmt_val(r["val"], r["unit"])
        line = r.get("line", "—")
        sign = {1: "+1 高", -1: "−1 低", 0: "0 平"}[r["sign"]]
        lines.append(f"| {r['label']} | {val} | {line} | {sign} | {vintage_of(r['field'], v)} |")
    lines += [
        "",
        f"> 增长分 = 各项符号加总 = **{cur['growth_score']:+d}** → ≥0 记高增长、<0 记低增长。",
        "",
        "## 3. 通胀维度判据",
        "",
        "| 指标 | 读数 | 阈值 | 判定 | 数据时点 |",
        "|---|---:|---:|---|---|",
        f"| PPI 同比 | {fmt_val(cur['ppi_yoy'],'%')} | >{PPI_HIGH}% | {'高通胀' if cur['ppi_yoy'] and cur['ppi_yoy']>PPI_HIGH else '低通胀'} | {v.get('CPI_PPI','—')} |",
        f"| PPI 生产资料同比 | {fmt_val(cur['ppi_produce_yoy'],'%')} | 辅助 | — | {v.get('CPI_PPI','—')} |",
        f"| 10Y 国债收益率 | {fmt_val(cur['ytm10'],'%')} | >{YTM_HIGH}% | {'通胀预期偏高' if cur['ytm10'] and cur['ytm10']>YTM_HIGH else '通胀预期低'} | {v.get('YTM_YIELD_10Y','—')} |",
        "",
        "## 4. 一致性校验（库存 / 信贷 / 产能，只标注不改阶段）",
        "",
        "| 维度 | 指标 | 读数 | 状态 |",
        "|---|---|---:|---|",
    ]
    for dim, label, val, tag in cur["checks"]:
        lines.append(f"| {dim} | {label} | {fmt_val(val)} | {tag} |")
    lines += [
        "",
        "> [!warning] 分歧如实标注：GDP 与工业增加值仍在正增长区间（总量未失速），但 PMI 荣枯线下、地产/汽车/制造业投资深度负增——**总量扩张 vs 需求侧走弱**并存。10Y 国债仅 1.56% 说明债市定价的是低通胀预期，与 PPI 生产资料 +7.4% 的当期读数背离。本框架按『增长维度符号加总 + PPI 分档』机械判定，不替用户做方向取舍；投喂研报口径（如『PPI 首现回落』）与 MCP 最新快照不一致时，以快照为准并保留此标注待下周验证。",
        "",
        "## 5. 阶段切换历史（判定留痕）",
        "",
        "| 日期 | 算出阶段 | 确认阶段 | 增长分 | PPI同比% | 备注 |",
        "|---|---|---|---:|---:|---|",
    ]
    for h in hist:
        lines.append(f"| {h['date']} | {h['stage']} | {h.get('confirmed','')} | {h['growth_score']:+d} | {h['ppi_yoy']} | {h.get('note','')} |")
    lines += [
        "",
        "> [!warning] 硬边界：本页是**导航层**——只回答「该在哪个池子里找票、仓位上限几何」。不点个股、不给买卖点/目标价（R1），不预测下一阶段（R5），不进双闸门、不与九法/缠论加权（R6）。执行层仍为趋势线主档（用户 2026-12-04 定档）。",
        "",
        "## 关联",
        "",
        "- [[wiki/06-invest/03-foundation/cycle-positioning-framework|四阶段定位框架]] · [[wiki/06-invest/13-market-views/market.md|市场水位窗口]] · [[wiki/06-invest/03-foundation/macro-liquidity-frameworks|P0 六条框架]] · [[wiki/06-invest/04-meta/macro-yearly/macro-yearly.md|宏观年度面板]]",
        "",
    ]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="指定快照日期 YYYY-MM-DD（默认取最新）")
    args = ap.parse_args()

    snap_path = OUT_DIR / f"snapshot-{args.date}.json" if args.date else latest_snapshot()
    if not snap_path.exists():
        raise SystemExit(f"[FATAL] 快照不存在: {snap_path}")
    snap = json.loads(snap_path.read_text(encoding="utf-8"))

    history = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []
    history = [h for h in history if h.get("date") != snap.get("snapshot_date")]  # 同日重跑覆盖

    cur = judge(snap)
    confirmed, note = confirm_stage(history, cur)
    cur["confirmed"] = confirmed
    cur["note"] = note
    history.append(cur)
    history.sort(key=lambda h: h["date"])

    HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    VIEW_PATH.write_text(render_md(cur, confirmed, note, history), encoding="utf-8")

    print(f"[OK] 快照 {snap_path.name} → 阶段 {confirmed}（{cur['growth_state']} + {cur['inflation_state']}）")
    print(f"[OK] 增长分 {cur['growth_score']:+d} · PPI {cur['ppi_yoy']}% · {note}")
    print(f"[OK] 视图页 {VIEW_PATH.relative_to(KB_ROOT)} · 历史 {len(history)} 期 → {HISTORY.relative_to(KB_ROOT)}")


if __name__ == "__main__":
    main()
