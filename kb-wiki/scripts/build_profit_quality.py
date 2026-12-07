#!/usr/bin/env python3
"""近三年净利/ROE 汇总 + 业绩质变 / 持续下滑 / 财务风险 三档标注。

为什么单独做一层
    页面上已有「核心财务」（最新一期累计）和「十年财务序列」（逐年 16 项指标），
    但**都不会替你下判断**：十年表把 10 年 × 16 列平铺出来，240 个数字，
    人眼扫过去看不出「这家是逐年变差还是单年波动」。
    而「业绩质变 / 持续下滑 / 财务风险」恰恰是**跨年比较**才能得出的结论，
    单年快照永远看不出来 —— 所以必须有一层专门的跨年判定。

口径（三条硬约束，全部可复核）
    1. 归母用 `net_profit_yi`，扣非用 `deduct_np_yi`，ROE 用 `roe_weighted_pct`（加权口径）。
       **归母 ≠ 扣非**：归母含政府补助/资产处置/公允价值变动，扣非只留主业。
       两者背离越大，"报表赚的钱"离"生意赚的钱"越远 —— 这是「质变」的核心判据。
    2. 年份固定 2023 / 2024 / 2025（最近三个完整会计年度）。2026 年报未出，不掺季报。
    3. 只做**事实标注**，不做评级、不给目标价、不推买卖（R1）。
       「高危」= 财务事实的高危，不是股价的高危。

三档判据（全部写死在本文件，改判据改这里）
    质变 Q —— 生意性质变了，不是波动
        Q1 扣非转负     扣非 2025 < 0 且 扣非 2023 > 0（主业由盈转亏）
        Q2 归母转负     归母 2025 < 0 且 归母 2023 > 0
        Q3 主业亏报表盈 归母 2025 > 0 但 扣非 2025 < 0（靠非经常性扭亏）
        Q4 非经常性撑   归母 2025 > 0 且 (归母−扣非)/归母 > 50%
        Q5 增收不增利   营收 3 年累计 > +10% 但归母、扣非均低于 2023
        Q6 毛利率塌陷   毛利率 2025 较 2023 降 ≥ 5pct 且归母下降
        Q7 单年骤降     2025 归母同比 ≤ −20% 且绝对额 ≥ 0.5 亿
    下滑 D —— 趋势性变差（均带降幅门槛，防"四舍五入级连降"）
        D1 归母连降两年（降 ≥10% 且 ≥0.2 亿）   D2 ROE 连降两年（降 ≥2pct）
        D3 营收连降两年（降 ≥5% 且 ≥0.5 亿）    D4 扣非连降两年（降 ≥10% 且 ≥0.2 亿）
    风险 R —— 财务事实恶化
        R1 最新年亏损      R2 连续两年亏损（2023 也亏则标「三年连亏」）
        R3 现金流失血      三年累计与五年累计 OCF 同时为负
        R4 利润不落袋      三年累计 OCF / 三年累计归母 < 0.3
        R5 高杠杆          资产负债率 > 70%
        R6 ROE 转负
        R7 单年现金流转负  2025 OCF < 0 但累计未失血（提示级，属回款节奏）

    分级（组合判据 + 实质门槛，避免单指标误伤）
        「连降」必须带降幅门槛：归母/扣非降 ≥10% 且 ≥0.2 亿、营收降 ≥5% 且 ≥0.5 亿、
        ROE 降 ≥2pct —— 否则西部超导 ROE 12.37→12.22→12.16（三年降 0.21pct）
        这种四舍五入级的「单调递减」也会被打成趋势。

        🔴 高危  R2 连续两年亏损 / R1 且（R3 或 R5）/ R1 且 D3 且 ROE ≤ −5% / R6 且 R5
        🟠 关注  R1 / R3 / R4 / R6 任一，或 Q1/Q2/Q3，或 D1 且 D2 双降
        🟡 提示  仅 R5 高杠杆；或仅 Q4/Q5/Q6；或仅部分 D 项
        🟢 干净  无命中

        R5 单命中只落 🟡：比亚迪 70.7%、浪潮信息 73.6% 的负债里大比例是应付账款与
        合同负债（供应链占款），利润与现金流都在改善，抬到「关注」等于用行业惯例制造警报。

    ⚠️ 已知局限（不掩盖）
        - 高杠杆阈值 70% 对**供应链占款型**制造业偏严：比亚迪 77.9%、中航西飞 75.8%
          的负债里大量是应付账款与合同负债，不是有息负债。故 R5 只作组合条件，
          单独命中只落到 🟠，且结论里注明「负债率含大量经营性占款，需看有息负债」。
        - 单年亏损不等于质变：2024 年一次性减值造成的亏损会在 2025 年自动修复，
          故 Q2 只判「2023 盈利 → 2025 亏损」，中间年份不设卡。
        - 三年窗口抓不到刚发生的变化：2026 年三季报已出的公司若 H2 恶化，本层看不见。

数据源
    04-meta/financials/annual.csv   （scripts/fetch_annual_series.py，合并单表 code+year）
    04-meta/universe/universe.csv   （name / tier）

产出
    04-meta/financials/profit-quality.csv   逐标的判据与标注（机器可读）
    04-meta/profit-quality.md               汇总页（名单 + 全表 + 口径）
    02-assets/*.md                          每页注入「近三年业绩与风险标注」区块

用法
    python3 scripts/build_profit_quality.py --dry-run
    python3 scripts/build_profit_quality.py              # 写 csv + 页 + 回填 85 页
    python3 scripts/build_profit_quality.py --no-page    # 只更新 csv 与汇总页
"""
from __future__ import annotations

import argparse
import csv
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
META = INV / "04-meta"
ASSETS = INV / "02-assets"
ANNUAL = META / "financials" / "annual.csv"
UNIVERSE = META / "universe" / "universe.csv"
OUT_CSV = META / "financials" / "profit-quality.csv"
OUT_MD = META / "profit-quality.md"
CST = timezone(timedelta(hours=8))

YEARS = ("2023", "2024", "2025")
MARK_BEGIN = "<!-- AUTO:PROFIT_QUALITY:START 由 scripts/build_profit_quality.py 生成，勿手改 -->"
MARK_END = "<!-- AUTO:PROFIT_QUALITY:END -->"
SECTION = "## 近三年业绩与风险标注"


# ------------------------------------------------------------------ 基础
def now_iso() -> str:
    return datetime.now(CST).replace(microsecond=0).isoformat()


def rows_of(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(v, default=None) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f


def yi(v: float | None, nd: int = 2) -> str:
    if v is None:
        return "—"
    return f"{v:.{nd}f}"


def pct(v: float | None, nd: int = 1) -> str:
    return "—" if v is None else f"{v:.{nd}f}%"


# ------------------------------------------------------------------ 判定
def judge(y: dict[str, dict]) -> dict:
    """对单只标的做三档判定。y = {year: annual_row}，缺年则在调用前剔除。"""
    g = lambda k, f="net_profit_yi": num(y[k].get(f)) if k in y else None  # noqa: E731
    np3 = [g(k) for k in YEARS]
    dn3 = [g(k, "deduct_np_yi") for k in YEARS]
    roe3 = [g(k, "roe_weighted_pct") for k in YEARS]
    rv3 = [g(k, "revenue_yi") for k in YEARS]
    gm3 = [g(k, "gross_margin_pct") for k in YEARS]
    ocf = g("2025", "ocf_yi")
    ncr = g("2025", "cash_to_profit")
    debt = g("2025", "debt_ratio_pct")

    q, d, r = [], [], []

    # ---- 质变 Q
    if dn3[0] is not None and dn3[2] is not None and dn3[0] > 0 and dn3[2] < 0:
        q.append("Q1 扣非转负")
    if np3[0] is not None and np3[2] is not None and np3[0] > 0 and np3[2] < 0:
        q.append("Q2 归母转负")
    if np3[2] is not None and dn3[2] is not None and np3[2] > 0 and dn3[2] < 0:
        q.append("Q3 主业亏报表盈")
    if np3[2] is not None and dn3[2] is not None and np3[2] > 0 and (np3[2] - dn3[2]) / np3[2] > 0.5:
        q.append("Q4 非经常性占优")
    if None not in (rv3[0], rv3[2], np3[0], np3[2]) and rv3[0] > 0:
        rev_chg = (rv3[2] - rv3[0]) / rv3[0] * 100
        if (rev_chg > 10 and np3[2] < np3[0]
                and dn3[2] is not None and dn3[0] is not None and dn3[2] < dn3[0]):
            q.append(f"Q5 增收不增利(+{rev_chg:.0f}%营收)")
    if None not in (gm3[0], gm3[2]) and (gm3[2] - gm3[0]) <= -5 and np3[0] and np3[2] is not None and np3[2] < np3[0]:
        q.append(f"Q6 毛利率塌陷({gm3[2] - gm3[0]:.1f}pct)")
    # 单年骤降：迈瑞 2025 归母 116.7 → 81.4（−30%）却不是三年单调递减，
    # 只落到「ROE 连降」会把原因藏掉。要求绝对额 ≥0.5 亿，避免小基数百分比失真。
    if (np3[1] is not None and np3[2] is not None and np3[1] > 0 and np3[2] > 0
            and (np3[2] - np3[1]) / np3[1] <= -0.20 and abs(np3[2] - np3[1]) >= 0.5):
        q.append(f"Q7 最新年骤降({(np3[2] - np3[1]) / np3[1] * 100:.0f}%)")

    # ---- 下滑 D
    # ⚠️ 必须带实质门槛，否则「连降」全是噪音：西部超导 ROE 12.37→12.22→12.16
    #    三年只降 0.21pct，也是严格单调递减，但这不是趋势，是四舍五入。
    def down2(xs, rel: float | None = None, abs_drop: float | None = None) -> bool:
        if not all(v is not None for v in xs) or not xs[0] > xs[1] > xs[2]:
            return False
        drop = xs[0] - xs[2]
        if abs_drop is not None and drop < abs_drop:
            return False
        if rel is not None and xs[0] != 0 and drop / abs(xs[0]) < rel:
            return False
        return True

    if down2(np3, rel=0.10, abs_drop=0.20):
        d.append("D1 归母连降2年")
    if down2(roe3, abs_drop=2.0):
        d.append("D2 ROE连降2年")
    if down2(rv3, rel=0.05, abs_drop=0.50):
        d.append("D3 营收连降2年")
    if down2(dn3, rel=0.10, abs_drop=0.20):
        d.append("D4 扣非连降2年")

    # ---- 风险 R
    if np3[2] is not None and np3[2] < 0:
        r.append("R1 最新年亏损")
    if np3[1] is not None and np3[2] is not None and np3[1] < 0 and np3[2] < 0:
        r.append("R2 三年连亏" if (np3[0] is not None and np3[0] < 0) else "R2 连续两年亏损")

    # 现金流必须用累计口径：中航西飞 2025 单年 OCF −83.5 亿，但 2021 −149.6 亿、
    # 2022 +292.9 亿，五年累计约持平 —— 这是军机总装「垫资生产 + 年末集中回款」的
    # 节奏，不是失血。拿单年现金流判死，等于每年换一次结论。
    ocf3 = sum(num(y[k].get("ocf_yi")) for k in YEARS
               if k in y and num(y[k].get("ocf_yi")) is not None) \
        if all(k in y and num(y[k].get("ocf_yi")) is not None for k in YEARS) else None
    # 次新股/新上市公司可能没有 2021（甚至 2022）年报，如宇树科技 688836 仅 2022–2025。
    # 五年累计必须两年齐全才算 —— 缺一年时口径不全，宁可留 None 也不拿三年冒充五年。
    prior_keys = ("2021", "2022")
    prior = [num(y[k].get("ocf_yi")) for k in prior_keys if k in y]
    ocf5 = (ocf3 + sum(prior)) if (ocf3 is not None and len(prior) == len(prior_keys)
                                   and all(v is not None for v in prior)) else None
    np3sum = sum(v for v in np3 if v is not None) if all(v is not None for v in np3) else None

    # 绝对额门槛 0.5 亿：长光华芯三年累计 −0.2 亿属噪声级，不配叫"失血"
    # （它的真问题在 Q3/Q4 —— 主业亏、报表靠非经常性转正，那一条已经进「关注」）
    if ocf3 is not None and ocf3 <= -0.5 and (ocf5 is None or ocf5 < 0):
        r.append(f"R3 现金流失血(三年累计{ocf3:.1f}亿)")
    elif ocf is not None and ocf < 0:
        r.append("R7 单年现金流转负")   # 仅提示：累计未失血，属回款节奏
    if ocf3 is not None and np3sum and np3sum > 0 and ocf3 / np3sum < 0.3:
        r.append(f"R4 利润不落袋(三年净现比{ocf3 / np3sum:.2f})")
    if debt is not None and debt > 70:
        r.append(f"R5 高杠杆({debt:.0f}%)")
    if roe3[2] is not None and roe3[2] < 0:
        r.append("R6 ROE转负")

    has = lambda tag: any(x.startswith(tag) for x in r)  # noqa: E731
    r1, r2, r3 = has("R1"), has("R2"), has("R3")
    r4, r5, r6, r7 = has("R4"), has("R5"), has("R6"), has("R7")
    d1 = any(x.startswith("D1") for x in d)
    d2 = any(x.startswith("D2") for x in d)
    d3 = any(x.startswith("D3") for x in d)
    # 「亏损 + 现金流失血」才是高危；小额亏损但现金流为正的公司不该和高危并列
    # （武汉凡谷 2025 亏 0.12 亿、OCF 仍 +1.34 亿，归「关注」而非「高危」）
    deep_loss = roe3[2] is not None and roe3[2] <= -5

    if r2 or (r1 and (r3 or r5)) or (r1 and d3 and deep_loss) or (r6 and r5):
        level = "🔴 高危"
    elif r1 or r3 or r4 or r6 or any(x.startswith(("Q1", "Q2", "Q3")) for x in q) or (d1 and d2):
        level = "🟠 关注"
    elif r5 or r7 or q or d:
        # R5 单命中落这里：比亚迪 71%、浪潮信息 74% 的负债里大比例是应付账款与
        # 合同负债，利润与现金流都在改善，把它抬到「关注」等于用行业惯例制造警报。
        # R7（单年现金流转负）同理：累计未失血，是回款节奏不是危机。
        level = "🟡 提示"
    else:
        level = "🟢 干净"

    # 结论（事实复述，不含判断词）
    # 结论（事实复述，不含判断词）—— 只写命中的项，不写"综合来看"这类空话
    note = []
    if r1 and r2:
        note.append("三年连续亏损" if "R2 三年连亏" in r else "连续两年亏损")
    elif r1:
        note.append("2025 年亏损")
    if r3 and r1:
        note.append("三年与五年累计经营现金流同时为负，靠外部融资维持")
    elif r3:
        note.append("三年与五年累计经营现金流为负")
    elif r4 and not r1:
        note.append(f"三年累计经营现金流不足以覆盖利润（净现比 {ocf3 / np3sum:.2f}）"
                    if (ocf3 is not None and np3sum) else "三年累计经营现金流弱于利润")
    elif r7:
        note.append("2025 单年经营现金流为负，五年累计未失血（回款节奏）")
    if "Q3 主业亏报表盈" in q:
        note.append("报表盈利全靠非经常性损益")
    elif "Q4 非经常性占优" in q:
        note.append(f"利润中{(np3[2] - dn3[2]) / np3[2] * 100:.0f}%来自非经常性损益")
    # Q5/Q6/Q7 自带数值，直接把判据原样搬进结论，避免"趋势未成"这类什么都没说的话
    for tag in ("Q5", "Q6", "Q7"):
        hit = next((x for x in q if x.startswith(tag)), None)
        if hit:
            note.append(hit.split(" ", 1)[1])
    if d:
        which = [n for n, f in (("归母", d1), ("ROE", d2), ("营收", d3),
                                ("扣非", any(x.startswith("D4") for x in d))) if f]
        note.append(("且" if r1 else "") + "连年走低：" + "/".join(which))
    if r5 and not r1:
        note.append(f"负债率{float(debt):.0f}%（含经营性占款，需另看有息负债）")
    summary = "；".join(note) if note else ("三年指标无明显恶化" if level == "🟢 干净" else "命中个别预警项，趋势未成")

    return {
        "np": np3, "dn": dn3, "roe": roe3, "rev": rv3,
        "q": " / ".join(q), "d": " / ".join(d), "r": " / ".join(r),
        "level": level, "summary": summary,
        "gm_chg": (gm3[2] - gm3[0]) if None not in (gm3[0], gm3[2]) else None,
        "nonrec": ((np3[2] - dn3[2]) / np3[2] * 100) if np3[2] and dn3[2] is not None and np3[2] > 0 else None,
        "ocf": ocf, "netcash": ncr, "debt": debt,
    }


def build() -> list[dict]:
    annual = rows_of(ANNUAL)
    # 2021/2022 一并读入：现金流判据要用五年累计，只留三年会把「回款节奏」误判成「失血」
    want = set(YEARS) | {"2021", "2022"}
    by: dict[str, dict[str, dict]] = {}
    for r in annual:
        if r.get("year") in want:
            by.setdefault(r["code"], {})[r["year"]] = r
    uni = {r["code"]: r for r in rows_of(UNIVERSE) if r.get("non_a") != "True"}

    out = []
    for code in sorted(by):
        y = by[code]
        if not all(k in y for k in YEARS):
            out.append({
                "code": code, "name": (uni.get(code) or {}).get("name", ""),
                "tier": (uni.get(code) or {}).get("tier", ""),
                "missing_years": ",".join(x for x in YEARS if x not in y),
                "level": "⛔ 缺数", "summary": "三年数据不全，无法判定",
                "np": [None] * 3, "dn": [None] * 3, "roe": [None] * 3, "rev": [None] * 3,
                "q": "", "d": "", "r": "", "gm_chg": None, "nonrec": None,
                "ocf": None, "netcash": None, "debt": None,
            })
            continue
        j = judge(y)
        u = uni.get(code) or {}
        out.append({
            "code": code, "name": u.get("name", ""), "tier": u.get("tier", ""),
            "missing_years": "", **j,
        })
    return out


# ------------------------------------------------------------------ 渲染
def render_md(items: list[dict]) -> str:
    stamp = now_iso()
    n = len(items)
    hot = [x for x in items if x["level"].startswith("🔴")]
    watch = [x for x in items if x["level"].startswith("🟠")]
    soft = [x for x in items if x["level"].startswith("🟡")]
    clean = [x for x in items if x["level"].startswith("🟢")]
    lack = [x for x in items if x["level"].startswith("⛔")]

    L = [
        "---",
        'title: "近三年业绩与风险标注（85 只）"',
        "aliases: [profit-quality, 业绩质变, 财务风险标注]",
        "tags: [kind:index, invest:foundation, meta:decision]",
        f"created: {stamp[:10]}",
        f"updated: {stamp[:10]}",
        "status: published",
        "type: entity",
        "layer: L3",
        "domain: equity",
        "confidence: high",
        "verify_status: 数据自动判定（annual.csv 2023–2025），判据与阈值见 §1，可复跑复核",
        "---",
        "",
        "# 近三年业绩与风险标注",
        "",
        "> [!NOTE] 对 85 只标的取 **2023 / 2024 / 2025** 三个完整会计年度的**归母净利润、扣非净利润、"
        "加权 ROE、营业收入**，按「业绩质变 / 持续下滑 / 财务风险」三档共 18 条判据自动标注，"
        "输出四级风险等级。**这是财务事实的标注，不是投资评级**（R1）。",
        "",
        "## 1. 口径与判据（改判据改这里，改完重跑）",
        "",
        "| 项 | 口径 | 说明 |",
        "|----|------|------|",
        "| 归母净利润 | `net_profit_yi`（亿元） | 含政府补助、资产处置、公允价值变动 |",
        "| 扣非净利润 | `deduct_np_yi`（亿元） | 只留主业，剔除上述非经常性损益 |",
        "| ROE | `roe_weighted_pct`（%） | **加权**口径，非摊薄 |",
        "| 窗口 | 2023 / 2024 / 2025 | 2026 年报未出，不掺季报（季报见各标的页「季度序列」） |",
        "| 数据源 | `04-meta/financials/annual.csv` | `scripts/fetch_annual_series.py` 产出 |",
        "",
        "> **归母 ≠ 扣非，这个差就是判据本身。** 归母为正、扣非为负 = 报表赚钱、生意不赚钱，"
        "靠卖资产或补助扭亏 —— 这是「质变」与「普通下滑」的分水岭。",
        "",
        "### 1.1 三档 18 条判据",
        "",
        "| 档 | 编号 | 判据 | 阈值 |",
        "|:--:|:----:|------|------|",
        "| 质变 | Q1 | 扣非转负 | 扣非 2025 < 0 且 2023 > 0 |",
        "| 质变 | Q2 | 归母转负 | 归母 2025 < 0 且 2023 > 0 |",
        "| 质变 | Q3 | 主业亏、报表盈 | 归母 2025 > 0 且扣非 2025 < 0 |",
        "| 质变 | Q4 | 非经常性占优 | (归母−扣非)/归母 > 50% |",
        "| 质变 | Q5 | 增收不增利 | 营收 3 年 > +10%，归母与扣非均低于 2023 |",
        "| 质变 | Q6 | 毛利率塌陷 | 毛利率降 ≥ 5pct 且归母下降 |",
        "| 质变 | Q7 | 单年骤降 | 2025 归母同比 ≤ −20% 且绝对额 ≥ 0.5 亿 |",
        "| 下滑 | D1 | 归母连降两年 | 2023 > 2024 > 2025，且降幅 ≥10%、≥0.2 亿 |",
        "| 下滑 | D2 | ROE 连降两年 | 同上，且降幅 ≥2pct |",
        "| 下滑 | D3 | 营收连降两年 | 同上，且降幅 ≥5%、≥0.5 亿 |",
        "| 下滑 | D4 | 扣非连降两年 | 同上，且降幅 ≥10%、≥0.2 亿 |",
        "| 风险 | R1 | 最新年亏损 | 归母 2025 < 0 |",
        "| 风险 | R2 | 连续两年亏损 | 归母 2024 与 2025 均 < 0（2023 也亏标「三年连亏」） |",
        "| 风险 | R3 | 现金流失血 | 三年累计与五年累计 OCF **同时**为负 |",
        "| 风险 | R4 | 利润不落袋 | 三年累计 OCF ÷ 三年累计归母 < 0.3 |",
        "| 风险 | R5 | 高杠杆 | 资产负债率 > 70% |",
        "| 风险 | R6 | ROE 转负 | ROE 2025 < 0 |",
        "| 风险 | R7 | 单年现金流转负 | OCF 2025 < 0 但累计未失血（提示级） |",
        "",
        "### 1.2 分级规则（组合判据，避免单指标误伤）",
        "",
        "| 等级 | 条件 |",
        "|:----:|------|",
        "| 🔴 高危 | R2 连续两年亏损；或 R1 且（R3 或 R5）；或 R1 且 D3 且 ROE ≤ −5%；或 R6 且 R5 |",
        "| 🟠 关注 | R1 / R3 / R4 / R6 任一；或 Q1/Q2/Q3；或 D1 且 D2 双降 |",
        "| 🟡 提示 | 仅 R5 高杠杆、仅 R7 单年现金流转负；或 Q4/Q5/Q6/Q7；或部分 D 项 |",
        "| 🟢 干净 | 无命中 |",
        "",
        "> [!WARNING] 三个已知局限，读表前必须知道",
        "> 1. **高杠杆 70% 对供应链占款型制造业偏严**：比亚迪 77.9%、中航西飞 75.8% 的负债里"
        "大量是应付账款与合同负债，不是有息负债。所以 R5 只作组合条件，单独命中最多落到 🟠。",
        "> 2. **单年亏损 ≠ 质变**：2024 年一次性减值造成的亏损常在 2025 年自动修复，"
        "故 Q2 只判「2023 盈利 → 2025 亏损」，中间年份不设卡。",
        "> 3. **三年窗口抓不到刚发生的变化**：若 2026 年 H2 才恶化，本层看不见，需看各页「季度序列」。",
        "",
        f"## 2. 分布（{n} 只）",
        "",
        "| 等级 | 只数 | 占比 |",
        "|:----:|:----:|:----:|",
    ]
    for lv, arr in (("🔴 高危", hot), ("🟠 关注", watch), ("🟡 提示", soft),
                    ("🟢 干净", clean), ("⛔ 缺数", lack)):
        L.append(f"| {lv} | {len(arr)} | {len(arr) / n * 100:.0f}% |" if arr or lv != "⛔ 缺数"
                 else f"| {lv} | 0 | 0% |")
    L.append("")

    def table(title: str, arr: list[dict], detail: bool) -> None:
        L.append(f"## {title}（{len(arr)} 只）")
        L.append("")
        if not arr:
            L.append("> 无。")
            L.append("")
            return
        if detail:
            L.append("| 标的 | 代码 | 归母 23/24/25（亿） | 扣非 25（亿） | ROE 23/24/25 | 命中判据 | 一句话 |")
            L.append("|------|:----:|--------------------|--------------:|--------------|----------|--------|")
            for x in sorted(arr, key=lambda a: (a["np"][2] is not None, a["np"][2] or 0)):
                nm = (f"[[wiki/06-invest/02-assets/{x['code']}-{x['name']}\\|{x['name']}]]"
                      if (ASSETS / f"{x['code']}-{x['name']}.md").exists() else (x["name"] or "—"))
                hits = " · ".join(y for y in (x["q"], x["d"], x["r"]) if y) or "—"
                L.append(f"| {nm} | {x['code']} "
                         f"| {yi(x['np'][0])} / {yi(x['np'][1])} / {yi(x['np'][2])} "
                         f"| {yi(x['dn'][2])} "
                         f"| {pct(x['roe'][0])} / {pct(x['roe'][1])} / {pct(x['roe'][2])} "
                         f"| {hits} | {x['summary']} |")
        else:
            L.append("| 标的 | 代码 | 归母 23/24/25（亿） | ROE 23/24/25 | 命中判据 |")
            L.append("|------|:----:|--------------------|--------------|----------|")
            for x in arr:
                nm = (f"[[wiki/06-invest/02-assets/{x['code']}-{x['name']}\\|{x['name']}]]"
                      if (ASSETS / f"{x['code']}-{x['name']}.md").exists() else (x["name"] or "—"))
                hits = " · ".join(y for y in (x["q"], x["d"], x["r"]) if y) or "—"
                L.append(f"| {nm} | {x['code']} "
                         f"| {yi(x['np'][0])} / {yi(x['np'][1])} / {yi(x['np'][2])} "
                         f"| {pct(x['roe'][0])} / {pct(x['roe'][1])} / {pct(x['roe'][2])} "
                         f"| {hits} |")
        L.append("")

    table("3. 🔴 高危：亏损 + 现金流/杠杆共振", hot, True)
    table("4. 🟠 关注：命中风险项或主业已亏、报表仍盈", watch, True)
    table("5. 🟡 提示：趋势走弱或利润结构变化", soft, False)

    L += [
        "## 6. 全表（85 只，按归母 2025 升序）",
        "",
        "| 标的 | 代码 | 营收 25（亿） | 归母 23/24/25（亿） | 扣非 25（亿） | ROE 23/24/25 | 等级 | 命中 |",
        "|------|:----:|-------------:|--------------------|--------------:|--------------|:----:|------|",
    ]
    for x in sorted(items, key=lambda a: (a["np"][2] is None, a["np"][2] or 0)):
        if x["level"].startswith("⛔"):
            L.append(f"| {x['name']} | {x['code']} | — | 缺 {'/'.join(YEARS)} | — | — | ⛔ 缺数 | — |")
            continue
        nm = (f"[[wiki/06-invest/02-assets/{x['code']}-{x['name']}\\|{x['name']}]]"
              if (ASSETS / f"{x['code']}-{x['name']}.md").exists() else (x["name"] or "—"))
        hits = " · ".join(y for y in (x["q"], x["d"], x["r"]) if y) or "—"
        L.append(f"| {nm} | {x['code']} | {yi(x['rev'][2])} "
                 f"| {yi(x['np'][0])} / {yi(x['np'][1])} / {yi(x['np'][2])} | {yi(x['dn'][2])} "
                 f"| {pct(x['roe'][0])} / {pct(x['roe'][1])} / {pct(x['roe'][2])} "
                 f"| {x['level']} | {hits} |")
    L += [
        "",
        "## 7. 怎么用这张表（以及不要怎么用）",
        "",
        "- **先看扣非，再看归母**。归母为正而扣非为负的标的（命中 Q3），"
        "利润表上的「盈利」与主业经营脱钩，增长率没有延续性。",
        "- **区分「连降」与「单年波动」**。D1/D2 要求三年单调递减；只有一年下滑不标注，"
        "因为单年下滑在制造业里是常态（提价周期、订单节奏、减值）。",
        "- **🟡 提示不是风险**。毛利率塌陷、非经常性占比高是**需要解释的现象**，"
        "可能来自会计口径变化或业务结构调整，不必然恶化。",
        "- **🟢 干净不等于好公司**。本层只看三张表里能算出来的四个指标，"
        "看不到订单、客户集中度、技术路线，也不含估值 —— 那些在各标的页与赛道页。",
        "- **不要拿这张表做买卖**。高危是财务事实的高危；一家现金流为负的公司在行业上行期"
        "股价可以翻倍，反之亦然。本层不提供任何时点判断（R1）。",
        "",
        "## 8. 关联",
        "",
        "- [[wiki/06-invest/04-meta/depth-audit\\|深度覆盖审计]] —— 23 维度 × 85 只的缺口清单",
        "- [[wiki/06-invest/04-meta/financials/profit-quality.csv\\|profit-quality.csv]] —— 本文的机器可读底表",
        "- [[wiki/06-invest/04-meta/sectors/_index\\|板块归属与行业基金映射]] —— 行业坐标与 ETF 载体",
        "- [[wiki/06-invest/00-dashboard\\|总览仪表盘]]",
        "",
        f"> 数据时点：{stamp}　|　窗口 2023–2025 年报　|　"
        "重跑：`python3 scripts/build_profit_quality.py`",
        "",
    ]
    return "\n".join(L)


# ------------------------------------------------------------------ 回填标的页
def page_block(x: dict) -> str:
    if x["level"].startswith("⛔"):
        body = f"> 缺数：{'/'.join(YEARS)} 年报不全（缺 {x['missing_years']}），无法判定。"
        return f"{SECTION}\n\n{MARK_BEGIN}\n{body}\n{MARK_END}"
    L = [
        SECTION,
        "",
        MARK_BEGIN,
        "",
        "| 指标 | 2023 | 2024 | 2025 | 三年变化 |",
        "|------|-----:|-----:|-----:|---------|",
    ]
    def chg(a, b, unit=""):
        if a is None or b is None:
            return "—"
        return f"{b - a:+.1f}{unit}"
    L.append(f"| 归母净利润（亿） | {yi(x['np'][0])} | {yi(x['np'][1])} | {yi(x['np'][2])} "
             f"| {chg(x['np'][0], x['np'][2], ' 亿')} |")
    L.append(f"| 扣非净利润（亿） | {yi(x['dn'][0])} | {yi(x['dn'][1])} | {yi(x['dn'][2])} "
             f"| {chg(x['dn'][0], x['dn'][2], ' 亿')} |")
    L.append(f"| ROE（加权，%） | {yi(x['roe'][0])} | {yi(x['roe'][1])} | {yi(x['roe'][2])} "
             f"| {chg(x['roe'][0], x['roe'][2], 'pct')} |")
    L.append(f"| 营业收入（亿） | {yi(x['rev'][0])} | {yi(x['rev'][1])} | {yi(x['rev'][2])} "
             f"| {chg(x['rev'][0], x['rev'][2], ' 亿')} |")
    L += ["", f"**判定：{x['level']}** —— {x['summary']}", ""]
    hits = []
    if x["q"]:
        hits.append(f"- 质变：{x['q']}")
    if x["d"]:
        hits.append(f"- 下滑：{x['d']}")
    if x["r"]:
        hits.append(f"- 风险：{x['r']}")
    if hits:
        L += hits + [""]
    L += [
        f"> 口径：归母含非经常性损益、扣非不含；ROE 为加权口径。"
        f"2025 年扣非 {yi(x['dn'][2])} 亿、经营现金流 {yi(x['ocf'])} 亿、"
        f"净现比（单年）{yi(x['netcash'])}、资产负债率 {pct(x['debt'])}。",
        "> 判据与阈值见 [[wiki/06-invest/04-meta/profit-quality\\|近三年业绩与风险标注]] §1；"
        "**这是财务事实标注，不是评级**（R1）。",
        MARK_END,
    ]
    return "\n".join(L)


def inject(p: Path, block: str, dry: bool) -> str:
    """把区块插到「核心财务 / 关键财务」之后；已有标记则原位替换。返回动作。"""
    s = p.read_text(encoding="utf-8")
    if MARK_BEGIN in s and MARK_END in s:
        head = s.split(MARK_BEGIN)[0]
        tail = s.split(MARK_END, 1)[1]
        # 保留原区块前的标题行（首次注入时写入的 SECTION），避免重复标题
        new = head.rstrip("\n")
        new = re.sub(rf"\n*{re.escape(SECTION)}\s*$", "", new)
        new = new + "\n\n" + block + tail
        if new != s and not dry:
            p.write_text(new, encoding="utf-8")
        return "更新"
    # 首次注入：定位财务段之后
    m = re.search(r"^## (核心财务|关键财务)[^\n]*$", s, re.M)
    if not m:
        return "跳过（无财务段）"
    nxt = re.search(r"^## ", s[m.end():], re.M)
    pos = m.end() + nxt.start() if nxt else len(s)
    new = s[:pos].rstrip("\n") + "\n\n" + block + "\n\n" + s[pos:].lstrip("\n")
    if not dry:
        p.write_text(new, encoding="utf-8")
    return "注入"


# ------------------------------------------------------------------ 主流程
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-page", action="store_true", help="不回填 02-assets 页")
    args = ap.parse_args()

    items = build()
    if not items:
        raise SystemExit("annual.csv 无 2023–2025 数据，先跑 scripts/fetch_annual_series.py")

    # csv
    cols = ["code", "name", "tier", "np_2023", "np_2024", "np_2025",
            "deduct_2023", "deduct_2024", "deduct_2025",
            "roe_2023", "roe_2024", "roe_2025",
            "rev_2023", "rev_2024", "rev_2025",
            "gm_chg_3y_pct", "nonrec_ratio_2025_pct", "ocf_2025_yi",
            "net_cash_ratio_2025", "debt_ratio_2025_pct",
            "q_flags", "d_flags", "r_flags", "level", "summary", "missing_years"]
    if not args.dry_run:
        OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
        with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            for x in items:
                w.writerow([x["code"], x["name"], x["tier"],
                            *[yi(v, 4) if v is not None else "" for v in x["np"]],
                            *[yi(v, 4) if v is not None else "" for v in x["dn"]],
                            *[yi(v, 2) if v is not None else "" for v in x["roe"]],
                            *[yi(v, 4) if v is not None else "" for v in x["rev"]],
                            yi(x["gm_chg"], 2), yi(x["nonrec"], 2), yi(x["ocf"], 4),
                            yi(x["netcash"], 2), yi(x["debt"], 2),
                            x["q"], x["d"], x["r"], x["level"], x["summary"],
                            x["missing_years"]])

    md = render_md(items)
    if not args.dry_run:
        OUT_MD.write_text(md, encoding="utf-8")

    # 回填标的页
    acts: dict[str, int] = {}
    if not args.no_page:
        for x in items:
            fn = ASSETS / f"{x['code']}-{x['name']}.md"
            if not fn.exists():
                acts["无页"] = acts.get("无页", 0) + 1
                continue
            a = inject(fn, page_block(x), args.dry_run)
            acts[a] = acts.get(a, 0) + 1

    cnt = {}
    for x in items:
        cnt[x["level"]] = cnt.get(x["level"], 0) + 1
    print(f"标的 {len(items)} 只｜" + "｜".join(f"{k} {v}" for k, v in sorted(cnt.items())))
    print(f"csv → {OUT_CSV.relative_to(KB_ROOT)}")
    print(f"页  → {OUT_MD.relative_to(KB_ROOT)}（{md.count(chr(10)) + 1} 行）")
    if acts:
        print("页面回填：" + "，".join(f"{k} {v}" for k, v in sorted(acts.items())))
    # 高危/HIT 摘要
    hot = [x for x in items if x["level"].startswith("🔴")]
    print("\n🔴 高危：" + ("、".join(f"{x['code']} {x['name']}" for x in hot) or "无"))
    if args.dry_run:
        print("\n[dry-run] 未写盘")


if __name__ == "__main__":
    main()
