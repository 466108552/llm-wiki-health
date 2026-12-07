#!/usr/bin/env python3
"""知识库个股「当下值得投资」排序（2026-12-06，用户「给库里的股票，按当下值得投资的角度排一下序」）。

口径（**事前写死，跑完不回头改**）：

不造总分、不做加权。用「质地 × 价格」两轴 + 硬否决分层。
理由：库里既有结论已经把「加权合成分」否掉（`sum_rank` 仅为参考序，不是总分）；
技术侧描述器不进排序（RULEBOOST-001 第 4 次 + 五十五轮四方法收口：中线 2/5 · 造线 0/4 ·
快对 0/20 · 通道分裂 ⇒ 空窗期几何形状对 20 日方向无信息）。所以技术列只显示、不排序。

输入（全部只读现有产物，零新增取数）：
  A 04-meta/stock-composite-rank/ranking.json  质地 comp / fund_pct / 风险信号 / 退市 / 九法 / 缠论
  B 04-meta/valuation/{code}-band.json         PE_TTM、PB_MRQ 各自 3 年均值带内分位
  C 04-meta/quarters/{code}-quarters.json      单季趋势、备货/订单、利润桥（只用于时点标记）
  D 04-meta/events/{code}-events.csv           监管立案告知书（v3 修订新增，治理合规维度）
  E 04-meta/legal-risk/legal-ranking.json     法律风险 L1/L2/L3（v4 修订新增，build_legal_risk.py 产物）
  F 04-meta/universe/universe.csv             api_name（v5 修订新增，ST/*ST 状态与名称同步）
  G 04-meta/workforce/layoff-signals.json     薪酬现金支出下降（v6 修订新增，走下坡路标注）

分层规则：
  A. 硬否决 → 回避清单（不参与排名）
     V1 delist_level ∈ {中, 高}
     V2 risk_level == 高风险（R1–R6 ≥2 条，或 screen L1 否决命中）
     V3 comp 为空（十维未覆盖）→ 单列「数据不足」，**不补 0、不臆造**（R3）
     V4 公司主体被证监会立案（events 标题「关于公司收到…立案告知书」）→ 回避
        个人（实控人/董事/高管）立案近 12 个月内 → 可投档降一级；更早只标注不降级
     V5 法律风险 L1（公司行政处罚/重大诉讼/失信）→ 回避（与 V4 同源去重）
        L2（个人处罚/警示函/监管函/累计诉讼/司法冻结）→ 降一级；L3 只标注
     V6 股票被实施风险警示（api_name 精确前缀 ST / *ST）→ 回避
        名称统一用 universe.api_name 覆盖旧名，消除 ST 状态被旧名掩盖
     ⚠ 资金占用（D7）仅登记线索、不设硬闸：events 732 条命中全是常规专项报告/制度，
        标题不含占用金额，无法机械判定；唯一事实线索是 universe.role 人工标注（待核实）
  B. 质地档（fund_pct = 131 只池内秩分位，换池会变）
     A ≥75 / B 50~75 / C 25~50 / D <25
  C. 价格档（3 年自历史分位，取 PB 与 PE 中「更贵」的那个 —— PB 为主 PE 为辅，
     与 band.json caveat「判断估值位置以 PB 带为主、PE 带为辅」一致）
     max(pb3, pe3) ≤40 便宜 / ≤70 合理 / >70 贵；两者皆缺 → 价格缺
  D. 五档（性质，不是名次）
     T1 优选  质地 A/B × 便宜
     T2 可看  质地 A/B × 合理
     T3 待价  质地 A/B × 贵       （好公司，当下不便宜，等回调）
     T4 备选  质地 C × 便宜/合理   （便宜但质地平庸，只作研究线索）
     T5 淘汰  质地 C × 贵、质地 D × 任意、价格缺且质地 ≤C
     待补     价格数据缺 + 质地 A/B
  E. 排序键：档位 → fund_pct 降 → max(pb3,pe3) 升 → code 升

时点标记（**不改排序，只标注**，因为它们是「已发生事实」不是「预测」）：
  T-a 近两季归母同比均 <0（单季口径差分）
  T-b 存货/合同负债 >4 且 合同负债同比 ≤0（备货快于订单）
  T-c 财务费用同比 >100% 且归母同比 <0（利润被费用吃掉）
  T-d 周线九法分 ≥+2 但 tier=偏空（结构与周线方向背离）
  T-e 毛利率比自身 3 年均值高 >10pp 且 PE3y 分位 <20（**利润高点低 PE**：便宜来自
      盈利峰值而非估值收缩，周期顶的经典陷阱；反例 603986 毛利率 37.6%→66.2%、PE 分位 2.4%）
  W- 用工收缩（v6 修订新增，走下坡路标注）：薪酬现金支出同比下降 → 备注列标注，
      S1/S2 明确标「走下坡路」，S3 微降只标「温和下降」。**只标注、不进排序、不硬否决**：
      它是薪酬现金代理变量，不是员工人数、不等于裁员认定（LAYOFF-001）。
      前缀用 W- 而非 L-，避免与法律风险 L1/L2/L3 撞车。

v2 修订（同日，首轮结果暴露后补，记在这里而不是偷偷改）：
  首轮把「亏损股」和「增速崩坏股」放进了 T1 优选 —— 派斯林（归母 −0.32 亿仍判 T1）、
  震有科技（归母同比 −238% 仍判 T1）。根因：质地用十维 composite，而 m2 成长性只是十维中的
  一维，权重不足以否决；R4「归母同比 <−30%」在库里原本只是**标注信号**，我沿用了标注口径。
  修订：把两条从「标注」升为**可投档（T1/T2）降级闸**，不新增阈值、全用库里既有口径。
    P1 亏损 = quarters.latest.np_yi ≤ 0（注意：不能用同比符号判，派斯林是「亏损收窄」同比 +62%）
    P2 增速崩坏 = 归母同比 ≤ −30%（= 库里 R4 原阈值）
    penalty = P1 + P2；T1/T2 遇 penalty=1 → 落 T4 备选，penalty≥2 → 落 T5；
    T3（好但贵）遇 penalty≥1 → 落 T5。

v3 修订（同日，用户指出 920593 鼎智科技 2026-11-25 被证监会立案却仍列 T1 优选）：
  根因不是「没数据」——`04-meta/events/920593-events.csv` 已落盘公司 11-25 与实控人 11-04
  两条立案公告；而是 V1/V2 只读 delist_level 与财务 R1–R6，**完全没消费 events**，属
  「数据落盘但没接线」的静默退化。修订：新增 V4 监管立案闸，公司主体立案直接回避；
  个人立案以 12 个月为窗做一级降级（603019 中科曙光 2024-04 董事个人立案超窗，只标注）。
  时点保护：事件日期必须 ≤ as_of，禁未来事件回灌。治理字段只标注、不臆造调查结论。

v4 修订（同日，用户「增加风险指标，收集法律相关风险」，选 A 全量接入）：
  消费 `04-meta/legal-risk/legal-ranking.json`（`build_legal_risk.py` 从公告标题机械分级）。
  L1 回避 / L2 可投档降一级 / L3 只标注；与 V4 治理闸同源去重，不双罚。
  🚨 只认公告标题、不判责任、不预判调查结果；问询函/尽调承诺函/历史五年汇总/解除冻结/
  原告诉讼/撤诉和解全部过滤或降 L3，避免把常规监管程序误判成法律风险。

v5 修订（同日，用户「是不是还有什么风险没有收集的，比如 ST 等」，选 A 全量补）：
  _ROOT 因不是「没数据」而是「数据在另一个文件没接线」——`universe.csv` 的 api_name
  已是 ST臻镭/ST联光，但 `stock-composite-rank/ranking.json` 的 name 仍是旧名臻镭科技/
  联创光电，页面照旧名显示，读者看不出是 ST 股；退市页 D1–D10 无 ST 状态列，
  events 的「风险警示」公告也不被 V4/V5 消费。修订：新增 V6 ST/*ST 硬否决，
  name 统一用 api_name 覆盖；ST 按代码精确前缀识别（禁裸 grep "ST"——会把
  EAST/ITER 里的 ST 误命中）。
  🚨 资金占用原计划做 V7 硬闸，但核查 732 条 events 命中**全部**是「专项审计报告/
  汇总表/防范管理制度」等常规合规文件，标题不含占用金额，机器无法判定占用是否发生；
  唯一事实线索是 universe.role 的人工标注（600363 16.92 亿）。故**不设硬闸**，
  只登记线索 + 披露数据源缺口，避免造出一条看似机械、实则不可复算的假闸。

守界：R1 不荐股；R5 缠论只登记结构事实；R6 判读卡/信号不升格为买卖点。
本排序是**横截面相对位置**，不是收益预测，也不是买卖建议。技术面当下多数偏空，
说明的是「当前时点结构状态」，不改变基本面层的相对次序。

输出：
  04-meta/stock-worth-now/ranking.json
  04-meta/stock-worth-now/ranking.csv
  13-market-views/stock-worth-now.md
"""
from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path

INV = Path("wiki/06-invest")
SRC = INV / "04-meta" / "stock-composite-rank" / "ranking.json"
VALDIR = INV / "04-meta" / "valuation"
QTDIR = INV / "04-meta" / "quarters"
EVENTDIR = INV / "04-meta" / "events"
LEGAL = INV / "04-meta" / "legal-risk" / "legal-ranking.json"
LAYOFF = INV / "04-meta" / "workforce" / "layoff-signals.json"
UNIVERSE = INV / "04-meta" / "universe" / "universe.csv"
OUTDIR = INV / "04-meta" / "stock-worth-now"
VIEW = INV / "13-market-views" / "stock-worth-now.md"
RISKVIEW = INV / "13-market-views" / "stock-risk-overview.md"

# ---- 阈值（事前写死）----------------------------------------------------
Q_A, Q_B, Q_C = 75.0, 50.0, 25.0          # 质地档：池内秩分位
P_CHEAP, P_FAIR = 40.0, 70.0              # 价格档：max(pb3,pe3) 分位
RISK_VETO = "高风险"
DELIST_VETO = {"中", "高"}

TIERS = ["T1 优选", "T2 可看", "T3 待价", "T4 备选", "T5 淘汰", "待补数据", "回避", "数据不足"]


def load_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def q_tier(pct):
    if pct is None:
        return None
    if pct >= Q_A:
        return "A"
    if pct >= Q_B:
        return "B"
    if pct >= Q_C:
        return "C"
    return "D"


def p_tier(pb3, pe3):
    vals = [v for v in (pb3, pe3) if v is not None]
    if not vals:
        return None, None
    worst = max(vals)
    if worst <= P_CHEAP:
        return "便宜", worst
    if worst <= P_FAIR:
        return "合理", worst
    return "贵", worst


def grade(q, p):
    """质地 × 价格 → 五档。q/p 任一为 None 时走缺数据分支。"""
    if q is None or p is None:
        if q in ("A", "B"):
            return "待补数据"
        return "T5 淘汰" if q == "D" else "待补数据"
    if q in ("A", "B"):
        return {"便宜": "T1 优选", "合理": "T2 可看", "贵": "T3 待价"}[p]
    if q == "C":
        return "T4 备选" if p in ("便宜", "合理") else "T5 淘汰"
    return "T5 淘汰"


def qt_flags(code: str, comp_pct=None):
    """时点标记 + 降级闸所需的已发生事实。

    返回 dict：
      flags    时点标记列表（只标注）
      loss     是否亏损（quarters.latest.np_yi <= 0）
      gm_delta 当前毛利率 − 自身 3 年均值（pp，缺失为 None）
    """
    info = {"flags": [], "loss": False, "gm_delta": None}
    d = load_json(QTDIR / f"{code}-quarters.json")
    d3 = load_json(INV / "04-meta" / "dimensions" / f"{code}.json")
    if d:
        lt = d.get("latest") or {}
        np_yi = lt.get("np_yi")
        if np_yi is not None and np_yi <= 0:
            info["loss"] = True
        sq = d.get("single_quarter_trend") or {}
        np_yoy = sq.get("np_yoy_pct") or []
        if len(np_yoy) >= 2 and np_yoy[-1] is not None and np_yoy[-2] is not None:
            if np_yoy[-1] < 0 and np_yoy[-2] < 0:
                info["flags"].append(f"T-a近两季归母同比负({np_yoy[-2]:.1f}/{np_yoy[-1]:.1f})")
        oi = d.get("order_vs_inventory") or {}
        ratio = oi.get("inventory_over_contract_liab")
        cl_yoy = oi.get("contract_liab_yoy_pct")
        if ratio is not None and cl_yoy is not None and ratio > 4 and cl_yoy <= 0:
            info["flags"].append(f"T-b备货快于订单(存货/合同负债{ratio:.1f},合同负债同比{cl_yoy:.1f}%)")
        pb = d.get("profit_bridge") or {}
        fe = pb.get("finance_expense_yoy_pct")
        np_y = pb.get("np_yoy_pct")
        if fe is not None and np_y is not None and fe > 100 and np_y < 0:
            info["flags"].append(f"T-c费用吞噬利润(财务费用同比+{fe:.0f}%,归母{np_y:.1f}%)")
        gm_now = lt.get("gross_margin_pct")
        if d3 and gm_now is not None:
            gm3 = ((d3.get("dims") or {}).get("m3") or {}).get("raw", {}).get("gm_avg3")
            if gm3 is not None:
                info["gm_delta"] = gm_now - gm3
                if info["gm_delta"] > 10 and comp_pct is not None and comp_pct < 20:
                    info["flags"].append(
                        f"T-e利润高点低PE(毛利率{gm3:.1f}%→{gm_now:.1f}%,+{info['gm_delta']:.0f}pp,PE分位{comp_pct:.0f}%)")
    return info


PERSON_TOKENS = ("实际控制人", "董事长", "董事", "高级管理人员", "高管")


def regulatory_events(code: str, as_of: str | None):
    """读 events/{code}-events.csv 的「立案告知书」，按主体拆分（v3 新增）。

    主体判定只看公告标题，不臆造调查结论：
      含 实际控制人/董事/高管 → person（个人层面）
      其余「关于公司收到…立案告知书」 → company（公司主体）
    时点保护：d > as_of 一律丢弃，禁未来事件回灌。
    """
    out = {"company": [], "person": [], "flag": None, "down": False, "veto": None}
    p = EVENTDIR / f"{code}-events.csv"
    if not p.exists():
        return out
    try:
        rows = list(csv.DictReader(p.open(encoding="utf-8-sig")))
    except Exception:
        return out
    for e in rows:
        title = e.get("title") or ""
        if "立案告知书" not in title:
            continue
        d = (e.get("date") or "")[:10]
        if not d or (as_of and d > as_of):
            continue
        item = {"date": d, "title": title, "url": e.get("url")}
        (out["person"] if any(t in title for t in PERSON_TOKENS) else out["company"]).append(item)

    flags = []
    if out["company"]:
        c = sorted(out["company"], key=lambda x: x["date"])[-1]
        out["veto"] = f"V4公司主体立案({c['date']})"
        flags.append(f"G-公司立案@{c['date']}")
    if out["person"]:
        q = sorted(out["person"], key=lambda x: x["date"])[-1]
        flags.append(f"G-个人立案@{q['date']}")
        try:
            if as_of and (date.fromisoformat(as_of) - date.fromisoformat(q["date"])).days <= 365:
                out["down"] = True
        except ValueError:
            pass
    out["flag"] = "；".join(flags) if flags else None
    return out


def load_universe():
    """读 universe.csv 的 api_name / role（v5 新增）——ST 状态与人工风险线索来源。

    🚨 api_name 必须**精确前缀** ^ST / ^*ST 才是风险警示；禁裸 grep "ST"，
    会把 role 里的 EAST/ITER 误判成 ST（已实测踩坑）。
    """
    out = {}
    if not UNIVERSE.exists():
        return out
    try:
        rows = list(csv.DictReader(UNIVERSE.open(encoding="utf-8-sig")))
    except Exception:
        return out
    for e in rows:
        code = (e.get("code") or "").strip()
        if code:
            out[code] = {
                "api_name": (e.get("api_name") or "").strip(),
                "name": (e.get("name") or "").strip(),
                "role": (e.get("role") or "").strip(),
            }
    return out


def st_state(code, uni):
    """返回 (kind, veto, flag)；kind ∈ {'*ST', 'ST', None}。"""
    api = (uni.get(code) or {}).get("api_name") or ""
    if api.startswith("*ST"):
        return "*ST", f"V6退市风险警示(*ST/{api})", f"S-{api}"
    if api.startswith("ST"):
        return "ST", f"V6其他风险警示(ST/{api})", f"S-{api}"
    return None, None, None


def occupation_hint(code, uni):
    """D7 资金占用线索：只从 universe.role 人工标注提取，**不设硬闸**。

    events 的 732 条「资金占用」命中经抽样全部是「专项审计报告 / 汇总表 /
    防范管理制度」等常规合规文件，标题不含占用金额，机器无法判定占用是否发生。
    """
    text = (uni.get(code) or {}).get("role") or ""
    if "占用" not in text:
        return None
    import re
    m = re.search(r"占用\s*([\d.]+)\s*亿", text)
    amt = f"{m.group(1)}亿元" if m else "金额待核"
    return f"C-控股股东资金占用线索({amt},人工标注待核实)"


def layoff_flag(code: str, layoff: dict) -> str | None:
    """薪酬现金支出下降 → 走下坡路标注（只标注，不进排序、不硬否决）。

    W- 前缀避开法律风险 L1/L2/L3。S1/S2 明确写「走下坡路」，S3 微降只写「温和下降」。
    数据源 build_layoff_signals.py（年报 PAY_STAFF_CASH 代理变量，非员工人数）。
    """
    v = layoff.get(code) or {}
    yoy = v.get("staff_yoy_pct")
    if yoy is None or yoy >= 0:
        return None
    lvl = v.get("level") or "S3"
    if lvl in ("S1", "S2"):
        return f"W-{lvl}走下坡路(薪酬现金{yoy:.1f}%↓/营收{v.get('revenue_yoy_pct')}%)"
    return f"W-S3薪酬现金温和下降({yoy:.1f}%↓)"


def demote(tier: str) -> str:
    """可投档降一级；T4/T5 已在可投档之外，不再降。"""
    return {"T1 优选": "T2 可看", "T2 可看": "T3 待价", "T3 待价": "T4 备选"}.get(tier, tier)


def write_risk_overview(meta, recs, veto, nodata, uni):
    """风险维度总览：已接闸 + ST 清单 + 资金占用缺口 + 未收集维度（全动态，禁写死样本数）。"""
    st_items = []
    for code, u in sorted(uni.items()):
        api = u.get("api_name") or ""
        kind = "*ST" if api.startswith("*ST") else ("ST" if api.startswith("ST") else None)
        if not kind:
            continue
        hit = next((x for x in veto if x["code"] == code), None)
        if hit is None:
            hit = next((x for x in nodata if x["code"] == code), None)
        if hit is None:
            hit = next((x for x in recs if x["code"] == code), None)
        st_items.append((code, u.get("name") or api, api, kind,
                         (hit.get("veto") or hit.get("tier") or "—") if hit else "不在池内",
                         (u.get("role") or "")[:120]))
    occ_items = []
    for code, u in sorted(uni.items()):
        h = occupation_hint(code, uni)
        if h:
            occ_items.append((code, u.get("name") or code, h))

    # v6：用工收缩线索（build_layoff_signals.py 产物），只读，不进排序
    layoff_doc = load_json(INV / "04-meta" / "workforce" / "layoff-signals.json") or {}
    layoff = layoff_doc.get("codes") or {}
    layoff_meta = layoff_doc.get("meta") or {}
    ly_cnt = layoff_meta.get("levels") or {}
    layoff_hi = [(c, v) for c, v in sorted(layoff.items()) if v.get("level") in ("S1", "S2")]

    from collections import Counter
    veto_reason = Counter((x.get("veto") or "").split("(")[0] for x in veto)

    L = ['---',
         'title: "个股风险维度总览（已接闸 · ST · 数据源缺口）"',
         'aliases: [风险总览, 风险维度全景, ST风险清单]',
         'tags: [kind:view, invest:screening, qk:applied, freq:week]',
         'cssclasses: [sticky-table]',
         f'created: {meta["built_at"]}', f'updated: {meta["built_at"]}',
         'status: published', 'type: view', 'layer: L5',
         'domain: general', 'member: family', 'confidence: medium',
         '---', '',
         '# 个股风险维度总览（已接闸 · ST · 数据源缺口）', '',
         f'> [!NOTE] 汇总排序页 [[wiki/06-invest/13-market-views/stock-worth-now|当下值得投资排序]]'
         f'已接的 V1–V6 硬否决、P1/P2 降级闸与 **ST 风险警示**，并显式列出**没有可靠数据源的风险**'
         f'（资金占用 D7 / 内控非标 D8 / 控制权争夺 D9 / 财务造假 D10）。'
         f'**薪酬现金支出下降**（§5，走下坡路线索）已进排序页「用工收缩」备注列，只标注不改档。'
         f'样本 {meta["universe"]} 只 → 可排 {meta["ranked"]} / 回避 {meta["veto"]} / 数据不足 {meta["nodata"]}。'
         '**只登记公告与标注事实，不判责任、不预判调查结论，不构成买卖建议**（R1/R5/R6）。', '',
         '## 1. 已接闸与覆盖状态', '',
         '| 闸 | 判据 | 数据源 | 动作 | 本次命中 |', '|---|---|---|---|---:|',
         '| V1 | 退市等级 ∈ 中/高 | `stock-composite-rank/ranking.json` | 回避 | '
         f'{sum(1 for x in veto if (x.get("veto") or "").startswith("V1"))} |',
         '| V2 | 财务高风险（R1–R6 ≥2 或 screen L1） | 同上 | 回避 | '
         f'{sum(1 for x in veto if (x.get("veto") or "").startswith("V2"))} |',
         '| V3 | 十维未覆盖 | `dimensions/{code}.json` 缺失 | 数据不足、不补 0 | '
         f'{len(nodata)} |',
         '| V4 | 公司主体立案告知书 | `events/{code}-events.csv` | 回避 | '
         f'{sum(1 for x in veto if (x.get("veto") or "").startswith("V4"))} |',
         '| V5 | 法律风险 L1 | `legal-risk/legal-ranking.json` | 回避 | '
         f'{sum(1 for x in veto if (x.get("veto") or "").startswith("V5"))} |',
         '| V6 | ST / *ST 风险警示 | `universe.csv.api_name` 精确前缀 | 回避 | '
         f'{sum(1 for x in veto if (x.get("veto") or "").startswith("V6"))} |',
         '| P1/P2 | 亏损 / 增速 ≤−30% | `quarters/{code}-quarters.json` | 可投档降一级 | 只标注不改档 |',
         '| 个人立案 | 实控人/董事/高管，≤12 月 | `events/{code}-events.csv` | 可投档降一级 | 超窗只标注 |',
         '| 法律风险 L2/L3 | 警示函/监管函/累计诉讼等 | `legal-risk/legal-ranking.json` | L2 降级 / L3 标注 | 不双罚 |',
         '',
         '> 回避原因分布：' + '；'.join(f'{k} {v} 只' for k, v in veto_reason.most_common()) + '。', '',
         '## 2. ST / *ST 风险警示清单', '',
         f'共 **{len(st_items)}** 只，均按 `universe.api_name` 精确前缀识别。'
         '🚨 禁裸 `grep "ST"`——会把 `EAST/ITER` 等英文串里的 ST 误命中（已实测踩坑）。', '',
         '| 代码 | 原名称 | 接口名(现名) | 类型 | 当前落档 | 人工备注（节选） |',
         '|---|---|---|---|---|---|']
    for code, nm, api, kind, where, role in st_items:
        L.append(f'| {code} | {nm} | {api} | {kind} | {where} | {role or "—"} |')
    if not st_items:
        L.append('| — | — | — | — | 池内无 ST 标的 | — |')

    L += ['', '## 3. 资金占用（D7）：数据源缺口', '',
          '> [!WARNING] **不设硬闸**。原计划从 `events` 732 条「资金占用」命中做闸，'
          '抽样核查发现**全部**是「非经营性资金占用及关联往来专项审计报告 / 汇总表 / '
          '防范控股股东资金占用管理制度」等常规合规文件——标题不含占用金额，机器无法判定占用是否发生。'
          '若据此设闸，等于造出一条看似机械、实则不可复算的假闸（同 V4「数据落盘未接线」的反面：'
          '数据有，但不是风险信号）。', '',
          '| 代码 | 名称 | 线索（人工标注） |', '|---|---|---|']
    for code, nm, h in occ_items:
        L.append(f'| {code} | {nm} | {h} |')
    if not occ_items:
        L.append('| — | — | 无人工标注线索（**未标注不等于无占用**） |')
    L += ['', '正确动作：读公告正文取占用余额与归还状态，或另建结构化占用台账；'
          '补齐后再按退市页 D7 门槛（控股股东占用 ≥2 亿或 >净资产 30%、限期未还）机械判定。', '',
          '## 4. 未收集 / 无可靠数据源维度', '',
          '| 维度 | 门槛 | 现状 | 下一步 |', '|---|---|---|---|',
          '| D7 资金占用 | 控股股东占用 ≥2 亿或 >净资产 30%，限期未还 | 退市页标「未检」；events 无可用信号 | 建结构化占用台账 |',
          '| D8 内控非标 | 内控审计无法表示/否定 → 递进 ST→*ST→退市 | 退市页标「未检」；审计类 2207 条标题未分级 | 先做非标意见标题分级 |',
          '| D9 控制权争夺 | 无序争夺致无法获取有效信息 | 退市页标「未检」 | 无公告源，人工跟踪 |',
          '| D10 财务造假 | 1 年 ≥2 亿且 ≥30% / 2 年 ≥3 亿且 ≥20% / 连续 3 年 | 退市页标「未检」 | 需处罚决定书结构化字段 |',
          '| D4/D5 面值与市值 | 连续 20 日 <1 元 / 市值低于门槛 | 仅单日快照；events 命中 0 条 | 接日线连续计数 |',
          '| 质押 / 担保 / 解禁 / 减持 / 重组 | — | events 命中 579/4955/183/748/230 条 | 「解除质押、对子公司担保」噪声大，须先分级再定闸 |',
          '| 商誉减值 | — | events 命中 23 条 | 样本少，仅登记 |',
          '| 员工数历史 / 裁员 | 员工同比、用工剪刀差 | 🚨 无可靠自动源（新浪/同花顺返回空、东财 F10 只有当前值）；'
          'events 命中 0 条 | 已改用薪酬现金代理变量，见 §5 |', '',
          '## 5. 用工收缩线索（薪酬现金下降 = 走下坡路）', '',
          '> [!WARNING] 📉 **薪酬现金支出下降视作企业走下坡路线索**：已同步到'
          '[[wiki/06-invest/13-market-views/stock-worth-now|排序页]]「用工收缩」备注列'
          '（`W-` 前缀：**S1/S2 走下坡路**、S3 温和下降），**只标注、不进排序、不硬否决**。'
          '🚨 但 `PAY_STAFF_CASH`（现金流量表「支付给职工以及为职工支付的现金」）'
          '是薪酬现金支出代理变量，**不等于员工人数**；下降可能来自降薪、社保口径或合并范围变化，'
          '**不等于裁员认定**。事件库「裁员/减员/人员优化」命中 **0 条**，历史员工数无可靠自动源，'
          '故**不臆造员工同比**（R1/R3/R6）。', '',
          f"覆盖 **{layoff_meta.get('covered', '—')}** 只：S1 **{ly_cnt.get('S1', 0)}** / "
          f"S2 **{ly_cnt.get('S2', 0)}** / S3 **{ly_cnt.get('S3', 0)}** / "
          f"无信号 **{ly_cnt.get('无信号', 0)}**。年报口径，同报告期比较（取最近两个完整年报）。", '',
          '| 级 | 判据 |', '|---|---|',
          '| S1 强收缩 | 职工现金同比 ≤ −10% **且**营收同比 > 0（增收减人） |',
          '| S2 收缩 | 职工现金同比 ≤ −10%；或剪刀差 ≤ −20pp 且职工现金同比 < 0（**含双降**，非必然裁员） |',
          '| S3 观察 | 职工现金同比 < 0 但未达 S2 |', '',
          '### S1 / S2 明细', '',
          '| 代码 | 名称 | 级 | 职工现金同比 | 营收同比 | 剪刀差 | 年报 | 职工现金(亿) |',
          '|---|---|---|---:|---:|---:|---|---|']
    for code, v in layoff_hi:
        cash, years = v.get("staff_cash_yi") or {}, v.get("years") or []
        y1 = years[0] if years else None
        cash_s = "—" if y1 is None or cash.get(y1) is None else f"{cash[y1]:.2f}"
        L.append(f"| {code} | {v.get('name')} | {v['level']} | {v.get('staff_yoy_pct')}% | "
                 f"{v.get('revenue_yoy_pct')}% | {v.get('scissors_pp')}pp | "
                 f"{'/'.join(years)} | {cash_s} |")
    if not layoff_hi:
        L.append('| — | — | — | — | — | — | — | — |')
    L += ['', '> **走下坡路判读**：S1（增收减人）与 S2（收缩/双降）都是用工投入回撤，'
          '作为企业走下坡路线索登记；双降更是业务收缩信号。但仍**不是裁员认定**——'
          '合并范围变化、会计政策变更会污染同比，须回溯年报附注。'
          '复现：`python3 scripts/build_layoff_signals.py`；标注口径随 `rank_stocks_now.py` 重跑。', '',
          '## 6. 来源与复现', '',
          '- `[[wiki/06-invest/13-market-views/stock-worth-now|个股当下值得投资排序]]`（V1–V6 落档结果）',
          '- `[[wiki/06-invest/13-market-views/stock-legal-rank|法律风险事件登记]]`（V5 明细）',
          '- `[[wiki/06-invest/13-market-views/stock-delist-risk|退市指标多维度筛查]]`（D1–D10 门槛与未检清单）',
          '- `04-meta/universe/universe.csv`（ST 状态、名称同步、人工风险线索）',
          '- `04-meta/events/{code}-events.csv`（V4 立案、V6 风险警示公告）',
          '- `04-meta/workforce/layoff-signals.json`（用工收缩代理信号；明细见 §5）',
          '- 复现：`python3 scripts/rank_stocks_now.py`（本页随排序页同源重跑）；'
          '`python3 scripts/build_layoff_signals.py`（§5 信号）', '',
          '> [!WARNING] 本页是风险维度**登记与缺口披露**，不是风险评分、不是买卖建议。'
          '「未命中」不等于「无风险」，公告标题未披露的事实需人工核实（R1/R3/R6）。']
    RISKVIEW.parent.mkdir(parents=True, exist_ok=True)
    RISKVIEW.write_text("\n".join(L) + "\n", encoding="utf-8")


def main():
    rank = load_json(SRC)
    rows = rank["main"] + rank["uncovered"]
    legal_doc = load_json(LEGAL) or {}
    legal = legal_doc.get("codes") or {}
    layoff_doc = load_json(LAYOFF) or {}
    layoff = layoff_doc.get("codes") or {}
    uni = load_universe()

    recs, veto, nodata = [], [], []
    for r in rows:
        code = r["code"]
        comp = r.get("comp")
        risk = r.get("risk_level")
        dl = r.get("delist_level")
        as_of = r.get("as_of")
        gov = regulatory_events(code, as_of)
        lg = legal.get(code) or {}
        lg_level = lg.get("level")
        # v5：名称统一用 universe.api_name，消除 ST 状态被旧名掩盖
        name = (uni.get(code) or {}).get("api_name") or r.get("name")
        st_kind, st_veto, st_flag = st_state(code, uni)
        occ = occupation_hint(code, uni)

        # A. 硬否决
        if dl in DELIST_VETO:
            veto.append({**r, "name": name, "veto": f"V1退市风险({dl})",
                         "st_state": st_kind or "—", "occupation_hint": occ or "—"})
            continue
        if st_veto:
            veto.append({**r, "name": name, "veto": st_veto, "st_state": st_kind,
                         "governance": gov["flag"], "occupation_hint": occ or "—"})
            continue
        if risk == RISK_VETO:
            veto.append({**r, "name": name, "veto": "V2财务高风险(≥2信号或screen否决)",
                         "st_state": st_kind or "—", "occupation_hint": occ or "—"})
            continue
        if gov["veto"]:
            veto.append({**r, "name": name, "veto": gov["veto"], "governance": gov["flag"],
                         "st_state": st_kind or "—", "occupation_hint": occ or "—"})
            continue
        if lg_level == "L1":
            veto.append({**r, "name": name, "veto": f"V5法律风险L1({lg.get('n', 0)}条)",
                         "governance": "；".join((lg.get("flags") or [])[:3]),
                         "st_state": st_kind or "—", "occupation_hint": occ or "—"})
            continue
        if comp is None:
            nodata.append({**r, "name": name, "veto": "V3十维未覆盖",
                           "st_state": st_kind or "—", "occupation_hint": occ or "—"})
            continue

        fund_pct = r.get("fund_pct")
        q = q_tier(fund_pct)
        p, worst = p_tier(r.get("pb3_pct"), r.get("pe3_pct"))
        tier = grade(q, p)

        info = qt_flags(code, r.get("pe3_pct"))
        flags = info["flags"]
        if st_flag:
            flags.append(st_flag)
        if occ:
            flags.append(occ)

        # v2 降级闸：P1 亏损 / P2 增速崩坏（= 库里 R4 阈值），只作用于可投档
        pen, why = 0, []
        if info["loss"]:
            pen += 1
            why.append("亏损")
        gm = r.get("growth")
        if gm is not None and gm <= -30:
            pen += 1
            why.append(f"增速崩坏({gm:.0f}%)")
        if pen:
            flags.append("P" + "/".join(why))
            if tier in ("T1 优选", "T2 可看"):
                tier = "T4 备选" if pen == 1 else "T5 淘汰"
            elif tier == "T3 待价" and pen >= 1:
                tier = "T5 淘汰"

        # v3 治理闸：个人立案近 12 个月 → 可投档降一级（公司主体已在硬否决层剔除）
        if gov["flag"]:
            flags.append(gov["flag"])
        if gov["down"] and tier in ("T1 优选", "T2 可看", "T3 待价"):
            tier = demote(tier)
        # v4 法律风险闸：L2 降一级；与 V4 同源去重，已降过不再双罚
        if lg.get("flags"):
            flags.extend((lg["flags"] or [])[:2])
        if lg_level == "L2" and not gov["down"] and tier in ("T1 优选", "T2 可看", "T3 待价"):
            tier = demote(tier)

        if (r.get("jf_score") or 0) >= 2 and r.get("tier") == "偏空":
            flags.append(f"T-d结构/周线背离(九法{r['jf_score']:+d},tier偏空)")

        recs.append({
            "code": code, "name": name, "sector_cn": r.get("sector_cn"),
            "tier": tier,
            "st_state": st_kind or "—", "occupation_hint": occ or "—",
            "q_grade": q, "p_grade": p, "price_worst": worst,
            "comp": round(comp, 2), "fund_pct": fund_pct,
            "pe3_pct": r.get("pe3_pct"), "pb3_pct": r.get("pb3_pct"),
            "pe": r.get("pe"), "growth": r.get("growth"), "rev_yoy": r.get("rev_yoy"),
            "gross_margin": r.get("gross_margin"), "peg": r.get("peg"),
            "style": r.get("style"), "risk_level": risk,
            "risk_signals": r.get("risk_signals") or [],
            "delist_level": dl,
            "jf_score": r.get("jf_score"), "ch_score": r.get("ch_score"),
            "weekly_tier": r.get("tier"),
            "flags": flags,
            "governance": gov["flag"],
            "legal_level": lg_level or "—",
            "legal_events": (lg.get("flags") or [])[:6],
            "as_of": r.get("as_of"), "quarters_date": r.get("quarters_date"),
        })

    # v6：薪酬现金支出下降 → 走下坡路标注（三区统一：只标注、不改档、不硬否决）
    for x in recs:
        f = layoff_flag(x["code"], layoff)
        if f:
            x["flags"].append(f)
            x["layoff_flag"] = f
        else:
            x["layoff_flag"] = "—"
    for zone in (veto, nodata):
        for x in zone:
            x["layoff_flag"] = layoff_flag(x["code"], layoff) or "—"

    order = {t: i for i, t in enumerate(TIERS)}
    recs.sort(key=lambda x: (
        order[x["tier"]],
        -(x["fund_pct"] if x["fund_pct"] is not None else -1),
        (x["price_worst"] if x["price_worst"] is not None else 1e9),
        x["code"],
    ))

    from collections import Counter
    cnt = Counter(x["tier"] for x in recs)
    meta = {
        "built_at": str(date.today()),
        "src_as_of": rank["meta"].get("built_at"),
        "universe": len(rows),
        "ranked": len(recs),
        "veto": len(veto),
        "nodata": len(nodata),
        "tiers": {t: cnt.get(t, 0) for t in TIERS if cnt.get(t, 0)},
        "rules": {
            "A_veto": "V1 delist∈{中,高} / V2 risk=高风险 / V3 comp 空 / V4 公司主体立案 / V5 法律风险L1 / V6 ST或*ST风险警示",
            "B_quality": f"fund_pct ≥{Q_A:g}=A, ≥{Q_B:g}=B, ≥{Q_C:g}=C, else D",
            "C_price": f"max(pb3,pe3) ≤{P_CHEAP:g}=便宜, ≤{P_FAIR:g}=合理, else 贵",
            "D_tiers": "T1 A/B×便宜 / T2 A/B×合理 / T3 A/B×贵 / T4 C×便宜合理 / T5 C×贵+任意D",
            "v2_gate": "P1 亏损(quarters.np_yi≤0) + P2 增速≤-30%(=R4)；penalty=1 时 T1/T2→T4、T3→T5；penalty≥2 →T5",
            "v3_governance": "V4 公司主体立案→回避；个人(实控人/董事/高管)立案≤12个月→可投档降一级、超窗只标注；事件日≤as_of",
            "v4_legal": "L1(公司行政处罚/重大诉讼/失信)→回避；L2(个人处罚/警示函/监管函/累计诉讼/司法冻结)→降一级；L3只标注；与V4同源去重；问询函/尽调/历史汇总/原告诉讼/撤诉和解已过滤",
            "v5_st": "V6 api_name精确前缀ST/*ST→回避(禁裸grep ST,EAST会误命中)；name统一用api_name覆盖旧名，消除ST状态被掩盖",
            "v6_occupation": "D7资金占用无可靠数据源:events 732条命中全为常规专项报告/汇总表/防范制度,标题无金额不可机械判定;仅universe.role人工标注作线索,不设硬闸待人工核实",
            "v7_layoff": "W-薪酬现金支出下降(走下坡路标注):S1/S2明确标注,S3温和下降;只进备注列不进排序不硬否决;代理变量非员工人数不等于裁员(LAYOFF-001)",
            "E_sort": "tier → fund_pct desc → max(pb3,pe3) asc → code",
            "no_tech_in_rank": "jf_score/ch_score/weekly_tier 只显示不进排序（R5 描述器非预测器）",
        },
        "compliance": "R1 不荐股；相对排序不是收益预测、不是买卖建议；无新增取数，只读现存 JSON",
    }

    OUTDIR.mkdir(parents=True, exist_ok=True)
    (OUTDIR / "ranking.json").write_text(
        json.dumps({"meta": meta, "ranked": recs, "veto": veto, "nodata": nodata},
                   ensure_ascii=False, indent=1), encoding="utf-8")

    cols = ["tier", "code", "name", "sector_cn", "q_grade", "p_grade", "price_worst",
            "fund_pct", "comp", "pe3_pct", "pb3_pct", "pe", "growth", "rev_yoy",
            "gross_margin", "peg", "style", "risk_level", "risk_signals",
            "delist_level", "jf_score", "ch_score", "weekly_tier", "flags",
            "governance", "st_state", "occupation_hint", "legal_level", "legal_events",
            "layoff_flag", "as_of", "quarters_date"]
    with (OUTDIR / "ranking.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for x in recs:
            r = {**x}
            r["risk_signals"] = " ".join(x["risk_signals"])
            r["flags"] = " ".join(x["flags"])
            r["legal_events"] = " ".join(x["legal_events"])
            w.writerow(r)

    # ---- 视图页 ----
    def tbl(items, n=None):
        out = ["| # | 代码 | 名称 | 质地 | 价格 | 十维分位 | 十维分 | PB3y | PE3y | 增速% | 毛利% | 风险 | ST | 法律风险 | 用工收缩 | 时点标记 |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for i, x in enumerate(items[:n] if n else items, 1):
            def f(v, d=1):
                return "—" if v is None else f"{v:.{d}f}"
            out.append(
                f"| {i} | {x['code']} | {x['name']} | {x['q_grade'] or '—'} | {x['p_grade'] or '—'} "
                f"| {f(x['fund_pct'])} | {f(x['comp'])} | {f(x['pb3_pct'])} | {f(x['pe3_pct'])} "
                f"| {f(x['growth'])} | {f(x['gross_margin'])} | {x['risk_level']} "
                f"| {x['st_state']} | {x['legal_level']} | {x.get('layoff_flag') or '—'} "
                f"| {'；'.join(f for f in x['flags'] if not f.startswith('W-')) or '—'} |")
        return out

    L = []
    L += ['---',
          'title: "个股「当下值得投资」排序（质地 × 价格 五档）"',
          'aliases: [当下值得投资, 质地价格五档, 个股投资价值排序]',
          'tags: [kind:view, invest:foundation, qk:applied, freq:week]',
          'cssclasses: [sticky-table]',
          f'created: {meta["built_at"]}',
          f'updated: {meta["built_at"]}',
          'status: published', 'type: view', 'layer: L5',
          'domain: general', 'member: family', 'confidence: medium',
          '---', '',
          '# 个股「当下值得投资」排序（质地 × 价格 五档）', '',
          f'> [!NOTE] 不造总分、不加权：先按硬否决剔人，再用「十维质地分位 × 3 年自历史估值分位」'
          f'切成五档。样本 {meta["universe"]} 只 → 可排 {meta["ranked"]} 只，'
          f'回避 {meta["veto"]} 只、数据不足 {meta["nodata"]} 只。'
          f'**相对排序不是收益预测，也不是买卖建议**（R1/R5/R6）。源数据 as_of {meta["src_as_of"]}。', '',
          '## 1. 口径（事前写死）', '',
          '| 层 | 规则 |', '|---|---|',
          f'| 质地 | `fund_pct`（131 只池内秩分位）：≥{Q_A:g}=A，≥{Q_B:g}=B，≥{Q_C:g}=C，其余 D |',
          f'| 价格 | `max(PB3y分位, PE3y分位)`（PB 为主 PE 为辅，取更贵者）：≤{P_CHEAP:g}=便宜，≤{P_FAIR:g}=合理，其余 贵 |',
          '| T1 | 质地 A/B × 便宜 |', '| T2 | 质地 A/B × 合理 |',
          '| T3 | 质地 A/B × 贵（好公司，当下不便宜） |',
          '| T4 | 质地 C × 便宜/合理（便宜但平庸，只作线索） |',
          '| T5 | 质地 C × 贵、质地 D × 任意 |',
          '| 回避 | 退市风险（中/高）／财务高风险（R1–R6 ≥2 条或 screen L1 否决）／**V4 公司主体被证监会立案**（`events` 公告标题判定，事件日 ≤ as_of）／**V5 法律风险 L1**／**V6 ST 或 *ST 风险警示** |',
          '| 治理降级 | 实控人/董事/高管立案且事件日在 as_of 前 12 个月内：可投档降一级；超窗只标注不降级；不臆造调查结论 |',
          '| 法律风险 | **L1**（公司行政处罚/重大诉讼/失信）→回避；**L2**（个人处罚/警示函/监管函/累计诉讼/司法冻结）→可投档降一级；**L3** 只显示不排序；与 V4 同源去重不双罚 |',
          '| ST 状态 | `universe.api_name` **精确前缀** `ST`/`*ST` → 回避，名称同步用 api_name（禁裸 grep：`EAST/ITER` 会误命中） |',
          '| 资金占用 D7 | **无可靠数据源、只登记线索**：events 732 条命中全是常规专项报告/制度，标题无金额不可机械判定；唯一线索是 `universe.role` 人工标注，待人工核实、不设硬闸 |',
          '| 用工收缩 W- | 薪酬现金支出同比下降 = **走下坡路线索**：S1/S2 明确标注「走下坡路」，S3 微降标「温和下降」；**只进备注列，不进排序、不硬否决**；是薪酬现金代理变量，不是员工人数、不等于裁员认定（LAYOFF-001） |',
          '| 数据不足 | 十维未覆盖，**不补 0、不臆造** |',
          '| 降级闸 | P1 亏损（`quarters.np_yi ≤0`）／P2 增速 ≤−30%（库里 R4 原阈值）：penalty=1 时 T1/T2→T4、T3→T5，penalty≥2→T5 |',
          '| 排序键 | 档位 → 质地分位降 → 价格分位升 → 代码 |',
          '| 技术面 | 九法分 / 缠论分 / 周线 tier **只显示不进排序**（R5 描述器非预测器） |', '',
          '## 2. 五档分布', '',
          '| 档 | 只数 |', '|---|---|']
    for t in TIERS:
        if cnt.get(t):
            L.append(f"| {t} | {cnt[t]} |")

    for t, title in [("T1 优选", "T1 优选（质地 A/B × 便宜）"),
                     ("T2 可看", "T2 可看（质地 A/B × 合理）"),
                     ("T3 待价", "T3 待价（质地 A/B × 当前贵）")]:
        items = [x for x in recs if x["tier"] == t]
        L += ['', f'## 3. {title} — {len(items)} 只', '']
        L += tbl(items, 30) if items else ['（无）']

    for t in ("T4 备选", "T5 淘汰"):
        items = [x for x in recs if x["tier"] == t]
        L += ['', f'## 4. {t} — {len(items)} 只（只列前 15）', '']
        L += tbl(items, 15) if items else ['（无）']

    L += ['', f'## 5. 回避清单（{len(veto)} 只，硬否决）', '',
          '| 代码 | 名称 | 否决原因 | 风险信号 | 退市 | ST | 治理事件 | 用工收缩 | 十维分 |',
          '|---|---|---|---|---|---|---|---|---|']
    for x in sorted(veto, key=lambda y: y["code"]):
        comp_s = "—" if x.get("comp") is None else format(x["comp"], ".1f")
        L.append(f"| {x['code']} | {x.get('name')} | {x['veto']} | "
                 f"{' '.join(x.get('risk_signals') or []) or '—'} | {x.get('delist_level')} | "
                 f"{x.get('st_state') or '—'} | {x.get('governance') or '—'} "
                 f"| {x.get('layoff_flag') or '—'} | {comp_s} |")

    L += ['', f'## 6. 数据不足（{len(nodata)} 只，十维未覆盖）', '',
          '| 代码 | 名称 | 行业 | PB3y | PE3y | 增速% | 备注 |', '|---|---|---|---|---|---|---|']
    for x in sorted(nodata, key=lambda y: y["code"]):
        def f(v, d=1):
            return "—" if v is None else f"{v:.{d}f}"
        L.append(f"| {x['code']} | {x.get('name')} | {x.get('sector_cn')} | "
                 f"{f(x.get('pb3_pct'))} | {f(x.get('pe3_pct'))} | {f(x.get('growth'))} | "
                 f"补 dimensions/{x['code']}.json 后才可入档"
                 f"{'；' + x['layoff_flag'] if x.get('layoff_flag') and x['layoff_flag'] != '—' else ''} |")

    L += ['', '## 7. 时点提示（不改变排序）', '',
          '- 财务费用吞噬利润 = 利润桥里财务费用同比 >100% 而归母同比 <0，属**已发生**科目而非预测。',
          '- 备货快于订单 = 存货 ÷ 合同负债 >4 且合同负债同比 ≤0，属**订单未跟上备货**的存货风险。',
          '- 近两季归母同比均负 = 单季差分口径连续为负，属**趋势确认**不是拐点判断。',
          '- 结构/周线背离 = 九法分 ≥+2 但周线 tier 偏空，只登记两者不同向。',
          '- **用工收缩 W-** = 年报「支付给职工的现金」同比下降，**视作企业走下坡路线索**：'
          'S1（增收减人）/ S2（收缩，含双降）标「走下坡路」，S3 微降标「温和下降」。'
          '只是薪酬现金代理变量，不等于员工人数、不等于裁员认定；**不进排序、不硬否决**。',
          '- 治理事件 = `events/{code}-events.csv` 标题含「立案告知书」：公司主体立案直接回避；'
          '实控人/董事/高管立案在 as_of 前 12 个月内降一级、超窗只标注；'
          '**只登记公告事实，不预判调查结果**（v3 修订，触发案例 920593）。',
          '- 法律风险 = `legal-risk/legal-ranking.json`（标题机械分级）：问询函/尽调承诺函/'
          '最近五年汇总/解除冻结/原告诉讼/撤诉和解均过滤或降 L3；**未命中不等于无风险**，'
          '公告标题未披露的诉讼需人工核实（v4 修订）。',
          '- ST 风险警示 = `universe.api_name` 精确前缀（v5 修订）：名称同步用 api_name，'
          '消除「页面显示旧名、读者看不出是 ST」；ST 有摘帽可能，摘帽后须改 universe 并重跑。',
          '- 资金占用 D7 = **只登记线索不设硬闸**（v5 修订）：events 732 条「资金占用」命中'
          '经抽样**全部**是常规专项审计报告/汇总表/防范管理制度，标题不含占用金额，机器无法'
          '判定占用是否发生；唯一事实线索是 `universe.role` 人工标注（600363 16.92 亿）。'
          '**未标注不等于无占用**，需读公告正文或另建结构化数据源。', '',
          '## 8. 来源',
          '',
          '- `[[wiki/06-invest/04-meta/stock-composite-rank/ranking.json|三榜并列 ranking]]`（质地、风险、退市）',
          '- `04-meta/valuation/{code}-band.json`（PE/PB 3 年自历史分位）',
          '- `04-meta/quarters/{code}-quarters.json`（单季趋势、备货/订单、利润桥）',
          '- `04-meta/events/{code}-events.csv`（监管立案公告，v3 治理闸输入）',
          '- `04-meta/legal-risk/legal-ranking.json`（法律风险三级分类，v4 输入；明细见 [[wiki/06-invest/13-market-views/stock-legal-rank|法律风险事件登记]]）',
          '- `04-meta/universe/universe.csv`（ST 状态与名称同步，v5 输入）',
          '- `04-meta/workforce/layoff-signals.json`（薪酬现金下降走下坡路标注，v6 输入；'
          '明细见 [[wiki/06-invest/13-market-views/stock-risk-overview#5-用工收缩线索裁员代理变量|风险总览 §5]]）',
          '- 复现：`python3 scripts/rank_stocks_now.py`', '',
          '## 9. 关联', '',
          '- **质地 A 池逐只详解** → [[wiki/06-invest/13-market-views/stock-quality-a-pool|质地 A 池 · 全面详细分析]]',
          '- 三榜并列 → [[wiki/06-invest/13-market-views/stock-composite-rank|知识库个股三榜并列排名]]',
          '- 排雷 → [[wiki/06-invest/13-market-views/stock-delist-risk|个股退市指标多维度筛查]]',
          '- **风险总览** → [[wiki/06-invest/13-market-views/stock-risk-overview|个股风险维度总览（V1–V6 + 数据源缺口）]]', '',
          '> [!WARNING] 本页是知识库内部横截面相对位置，**不构成任何买入/卖出建议**；'
          '技术面当前多数标偏空只说明时点结构状态，不改变基本面层相对次序。']
    VIEW.parent.mkdir(parents=True, exist_ok=True)
    VIEW.write_text("\n".join(L) + "\n", encoding="utf-8")
    write_risk_overview(meta, recs, veto, nodata, uni)

    print(f"universe={len(rows)} ranked={len(recs)} veto={len(veto)} nodata={len(nodata)}")
    for t in TIERS:
        if cnt.get(t):
            print(f"  {t}: {cnt[t]}")
    print("\nT1 前 12：")
    for x in [y for y in recs if y["tier"] == "T1 优选"][:12]:
        print(f"  {x['code']} {x['name'][:6]:<7} q={x['q_grade']} pct={x['fund_pct']:.1f} "
              f"pb3={x['pb3_pct']} pe3={x['pe3_pct']} g={x['growth']} {';'.join(x['flags'])}")
    print("\nT2 前 12：")
    for x in [y for y in recs if y["tier"] == "T2 可看"][:12]:
        print(f"  {x['code']} {x['name'][:6]:<7} q={x['q_grade']} pct={x['fund_pct']:.1f} "
              f"pb3={x['pb3_pct']} pe3={x['pe3_pct']} g={x['growth']} {';'.join(x['flags'])}")


if __name__ == "__main__":
    main()
