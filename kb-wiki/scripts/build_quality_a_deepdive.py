#!/usr/bin/env python3
"""质地 A 池 · 全面详细分析收录（2026-12-06，用户「质地 A 全面详细分析收录，生成对应的页面」）。

口径：
  A 档定义沿用 `scripts/rank_stocks_now.py`：`fund_pct`（十维 composite 在 131 只池内的秩分位）≥75。
  本页只做**收录 + 横截面详解**，不改排序、不加权、不新建估值模型。
  逐只页（`02-assets/{code}-{name}.md` 745 行 / `12-stock-views/{code}-{name}.md` 381 行）**已存在**，
  本页只回链、不复制，避免同一事实两处维护。

输入（零新增取数，全部只读 04-meta 派生层）：
  `stock-worth-now/ranking.json`      档位 / 质地 / 价格 / 时点标记 / 风险
  `dimensions/{code}.json`            十维 m1–m10 分数 + raw + confidence
  `valuation/{code}-band.json`        1y/3y/5y 的 PE_TTM 与 PB_MRQ 分位 + 中位 + 区间
  `quarters/{code}-quarters.json`     latest / single_quarter_trend / order_vs_inventory / profit_bridge

输出：
  `13-market-views/stock-quality-a-pool.md`

守界：R1 不荐股、不给目标价；R3 缺数据记「—」不补 0；R5 缠论只登记结构事实；R6 判读卡不升格为买卖点。
本页是**横截面相对位置 + 已发生事实的汇总**，不是收益预测，也不是买卖建议。
"""
from __future__ import annotations

import json
from pathlib import Path

INV = Path("wiki/06-invest")
META = INV / "04-meta"
OUT = INV / "13-market-views" / "stock-quality-a-pool.md"

Q_A = 75.0  # A 档阈值，与 rank_stocks_now.py 同值

DIM_SHORT = {
    "m1": "生意结构", "m2": "成长性", "m3": "盈利能力", "m4": "盈利质量", "m5": "资产效率",
    "m6": "财务安全", "m7": "相对竞争", "m8": "估值位置", "m9": "资本行为", "m10": "证伪强度",
}


def load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def num(v, d=1, dash="—"):
    try:
        return dash if v is None else f"{float(v):.{d}f}"
    except Exception:
        return dash


def pct(v, d=1, dash="—"):
    """带符号百分比。"""
    try:
        if v is None:
            return dash
        return f"{float(v):+.{d}f}%"
    except Exception:
        return dash


def window(vd, win, key, field="percentile"):
    try:
        return ((vd.get("windows") or {}).get(win) or {}).get(key, {}).get(field)
    except Exception:
        return None


def main():
    rank = load(META / "stock-worth-now" / "ranking.json")
    rows = [x for x in rank["ranked"] if x.get("q_grade") == "A"]
    rows.sort(key=lambda x: -(x.get("fund_pct") or 0))

    rec = []
    for x in rows:
        code = x["code"]
        dim = load(META / "dimensions" / f"{code}.json") or {}
        val = load(META / "valuation" / f"{code}-band.json") or {}
        qtr = load(META / "quarters" / f"{code}-quarters.json") or {}

        ds = (dim.get("dims") or {})
        dims = {}
        for k in DIM_SHORT:
            d = ds.get(k) or {}
            dims[k] = {"name": d.get("name") or DIM_SHORT[k],
                       "score": d.get("score"), "raw": d.get("raw") or {},
                       "conf": d.get("confidence")}

        lt = qtr.get("latest") or {}
        sq = qtr.get("single_quarter_trend") or {}
        oi = qtr.get("order_vs_inventory") or {}
        pb = qtr.get("profit_bridge") or {}

        rec.append({
            "code": code, "name": x.get("name"), "sector": x.get("sector_cn"),
            "tier": x["tier"], "p_grade": x.get("p_grade"),
            "fund_pct": x.get("fund_pct"), "comp": x.get("comp"),
            "pe": x.get("pe"), "pb3": x.get("pb3_pct"), "pe3": x.get("pe3_pct"),
            "growth": x.get("growth"), "rev_yoy": x.get("rev_yoy"),
            "gm": x.get("gross_margin"), "peg": x.get("peg"), "style": x.get("style"),
            "risk": x.get("risk_level"), "risk_signals": x.get("risk_signals") or [],
            "legal": x.get("legal_level") or "—", "legal_events": x.get("legal_events") or [],
            "weekly": x.get("weekly_tier"), "jf": x.get("jf_score"), "ch": x.get("ch_score"),
            "flags": x.get("flags") or [],
            "dims": dims, "dim_conf": dim.get("n_dims"),
            "w1_pe": window(val, "1y", "pe_ttm"), "w1_pb": window(val, "1y", "pb_mrq"),
            "pe3_field": window(val, "3y", "pe_ttm"), "pb3_field": window(val, "3y", "pb_mrq"),
            "w5_pe": window(val, "5y", "pe_ttm"), "w5_pb": window(val, "5y", "pb_mrq"),
            "pe_med": window(val, "3y", "pe_ttm", "median"),
            "pb_med": window(val, "3y", "pb_mrq", "median"),
            "pb_cur": window(val, "3y", "pb_mrq", "current"),
            "pe_cur": window(val, "3y", "pe_ttm", "current"),
            "val_asof": val.get("as_of"),
            "rev": lt.get("revenue_yi"), "np": lt.get("np_yi"), "np_yoy": lt.get("np_yoy_pct"),
            "rev_yoy_q": lt.get("revenue_yoy_pct"), "deduct": lt.get("deduct_np_yi"),
            "gm_q": lt.get("gross_margin_pct"), "ocf": lt.get("ocf_yi"),
            "inv": lt.get("inventory_yi"), "cl": lt.get("contract_liab_yi"),
            "debt_ratio": lt.get("debt_ratio_pct"), "net_debt": lt.get("net_debt_yi"),
            "report": lt.get("report_type"),
            "sq_q": sq.get("quarters") or [], "sq_rev": sq.get("revenue_yoy_pct") or [],
            "sq_np": sq.get("np_yoy_pct") or [], "sq_gm": sq.get("gross_margin_pct") or [],
            "oi_verdict": oi.get("verdict"), "oi_ratio": oi.get("inventory_over_contract_liab"),
            "oi_cl_yoy": oi.get("contract_liab_yoy_pct"),
            "bridge_note": pb.get("note"), "fin_exp_yoy": pb.get("finance_expense_yoy_pct"),
            "cashflow": qtr.get("cashflow_pattern"),
        })

    # ---------- 通用取值 ----------
    def strong_weak(r):
        items = [(k, v["score"]) for k, v in r["dims"].items() if v["score"] is not None]
        if not items:
            return [], []
        s = sorted(items, key=lambda t: -t[1])
        return s[:3], s[-3:][::-1]

    L = []
    L += [
        "---",
        f'title: "质地 A 池 · 全面详细分析（{len(rec)} 只，十维分位 ≥75）"',
        'aliases: [质地A池, A档个股详解, 十维前25%个股]',
        'tags: [kind:view, invest:foundation, qk:applied, freq:week]',
        'cssclasses: [sticky-table]',
        'created: 2026-12-06',
        'updated: 2026-12-06',
        'status: published',
        'type: view',
        'layer: L5',
        'domain: general',
        'member: family',
        'confidence: medium',
        '---',
        "",
        f"# 质地 A 池 · 全面详细分析（{len(rec)} 只）",
        "",
        "> [!NOTE] 从 `[[wiki/06-invest/13-market-views/stock-worth-now|当下值得投资排序]]` 里把**质地 A**"
        f"（十维 composite 在 131 只池内秩分位 ≥{Q_A:g}，即前 25%）全部挑出来，逐只把**十维明细 / 估值三窗 / "
        "财务硬数据 / 单季趋势 / 备货订单 / 风险与时点标记**摊平收录。"
        "**横截面相对位置不是收益预测，也不是买卖建议**（R1/R5/R6）；逐只长页已存在，本节只回链不复制。",
        "",
        "## 0. 口径与守界",
        "",
        "| 项 | 口径 |",
        "|---|---|",
        f"| A 档门槛 | `fund_pct` ≥ {Q_A:g}（十维 composite 在 131 只池内的秩分位，换池会变） |",
        "| 十维 | m1 生意结构 / m2 成长性 / m3 盈利能力 / m4 盈利质量 / m5 资产效率 / m6 财务安全 / m7 相对竞争 / m8 估值位置 / m9 资本行为 / m10 证伪强度；分数为池内秩分，缺失记「—」不补 0 |",
        "| 估值 | 只用自身纵向分位（PE_TTM / PB_MRQ 的 1/3/5 年带内位置），不外推目标价；band.json 明示「以 PB 带为主、PE 带为辅」 |",
        "| 财报 | 东财三大表 + 单季差分口径；单位亿元；报告期见各只 `latest.report_type` |",
        "| 时点标记 | T-a 两季归母同比负 / T-b 备货快于订单 / T-c 费用吞噬利润 / T-e 利润高点低 PE / P 降级闸命中 |",
        "| 技术面 | 九法分 / 缠论分 / 周线 tier **只登记结构事实**，不进排序、不作入场依据（R5/R6） |",
        "| 法律风险 | 源自本源 `legal_level`（公告标题机械分级 L1/L2/L3）；L1 已在本源回避出池，L2 降级、L3 只标注。明细见 [[wiki/06-invest/13-market-views/stock-legal-rank|法律风险事件登记]] |",
        "",
    ]

    # ---------- 1 一览 ----------
    L += [f"## 1. 一览（按十维分位降序，{len(rec)} 只）", "",
          "| # | 代码 | 名称 | 行业 | 档 | 十维分位 | 十维分 | 3y PB分位 | 3y PE分位 | 归母增速 | 毛利% | 风险 | 法律风险 | 周线 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rec, 1):
        L.append(f"| {i} | {r['code']} | {r['name']} | {r['sector'] or '—'} | {r['tier'].split()[0]} "
                 f"| {num(r['fund_pct'])} | {num(r['comp'])} | {num(r['pb3'])} | {num(r['pe3'])} "
                 f"| {pct(r['growth'])} | {num(r['gm'])} | {r['risk']} | {r['legal']} | {r['weekly']} |")
    L.append("")

    # ---------- 2 十维矩阵 ----------
    L += ["## 2. 十维矩阵（分数越高 = 在 131 只池内越靠前）", "",
          "| 代码 | 名称 | m1 生意 | m2 成长 | m3 盈利 | m4 质 | m5 效率 | m6 安全 | m7 竞争 | m8 估值 | m9 资本 | m10 证伪 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rec:
        cells = " | ".join(num(r["dims"][k]["score"], 0) for k in DIM_SHORT)
        L.append(f"| {r['code']} | {r['name']} | {cells} |")
    L += ["",
          "> 读法：**m8 估值位置**是「越低越便宜」的反向口径已折算进分数（分高 = 便宜），"
          "但**利润峰值期的低 PE 会在这里误判成便宜**（见 §6 兆易创新 T-e 条）；"
          "**m10 证伪强度**低（分数低）代表「可被证伪的锚点少」，不是「更可信」。", ""]

    # ---------- 3 估值三窗 ----------
    L += ["## 3. 估值三窗（自身纵向分位，不是同业横比）", "",
          "| 代码 | 名称 | PB 现值 / 3y中位 | 1y PB | 3y PB | 5y PB | 1y PE | 3y PE | 5y PE | 风格 | PEG |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rec:
        L.append(f"| {r['code']} | {r['name']} | {num(r['pb_cur'], 2)} / {num(r['pb_med'], 2)} "
                 f"| {num(r['w1_pb'], 0)} | {num(r['pb3'])} | {num(r['w5_pb'], 0)} "
                 f"| {num(r['w1_pe'], 0)} | {num(r['pe3'])} | {num(r['w5_pe'], 0)} "
                 f"| {r['style']} | {num(r['peg'], 2)} |")
    L += ["",
          "> PB 比 PE 稳定（PE 受单季利润波动影响大）。**1y / 3y / 5y 三窗方向不一致 = 结论对窗口敏感**，"
          "此时不要单看 3y 一个数。`PEG` 缺省表示增速 <5% 或 PE 无效，不是「很贵」。", ""]

    # ---------- 4 财务质量 ----------
    L += ["## 4. 财务硬数据（累计口径，报告期见 §6 各只）", "",
          "| 代码 | 名称 | 营收(亿) | 归母(亿) | 归母同比 | 扣非(亿) | 毛利率% | 经营现金流(亿) | 存货/合同负债 | 合同负债同比 | 负债率% |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rec:
        L.append(f"| {r['code']} | {r['name']} | {num(r['rev'])} | {num(r['np'])} | {pct(r['np_yoy'])} "
                 f"| {num(r['deduct'])} | {num(r['gm_q'])} | {num(r['ocf'])} "
                 f"| {num(r['oi_ratio'], 2)} | {pct(r['oi_cl_yoy'])} | {num(r['debt_ratio'])} |")
    L.append("")

    # ---------- 5 单季趋势 ----------
    L += ["## 5. 单季趋势（近 4 季差分口径）", "",
          "| 代码 | 名称 | 季度 | 营收同比 | 归母同比 | 毛利率 |",
          "|---|---|---|---|---|---|"]
    for r in rec:
        if not r["sq_q"]:
            L.append(f"| {r['code']} | {r['name']} | — | — | — | — |")
            continue
        rev = r["sq_rev"] + [None] * (len(r["sq_q"]) - len(r["sq_rev"]))
        nps = r["sq_np"] + [None] * (len(r["sq_q"]) - len(r["sq_np"]))
        gms = r["sq_gm"] + [None] * (len(r["sq_q"]) - len(r["sq_gm"]))
        L.append(f"| {r['code']} | {r['name']} | {'→'.join(str(q) for q in r['sq_q'])} "
                 f"| {' / '.join(pct(v, 1) for v in rev)} "
                 f"| {' / '.join(pct(v, 1) for v in nps)} "
                 f"| {' / '.join(num(v) for v in gms)} |")
    L += ["",
          "> 单季由累计差分得出，缺报的季不出行、不补齐；同比基期为亏损时按 |基期| 作分母（东财 DJD 口径）。", ""]

    # ---------- 6 逐只详解 ----------
    L += [f"## 6. 逐只详解（{len(rec)} 只）", ""]
    for i, r in enumerate(rec, 1):
        top, bottom = strong_weak(r)
        L += [f"### 6.{i} {r['code']} {r['name']}",
              "",
              f"- **行业 / 档位**：{r['sector'] or '—'}｜{r['tier']}｜价格档「{r['p_grade'] or '—'}」"
              f"｜风格 {r['style']}",
              f"- **质地依据**：十维 composite {num(r['comp'])}，池内分位 {num(r['fund_pct'])}（A 档线 {Q_A:g}）。"
              f"最强三维 = " + ("／".join(f"{DIM_SHORT[k]}{num(v, 0)}" for k, v in top) or "—")
              + "；最弱三维 = " + ("／".join(f"{DIM_SHORT[k]}{num(v, 0)}" for k, v in bottom) or "—"),
              f"- **估值位置**：PB {num(r['pb_cur'], 2)}（3y 中位 {num(r['pb_med'], 2)}），PB 分位 "
              f"1y {num(r['w1_pb'], 0)} / 3y {num(r['pb3'])} / 5y {num(r['w5_pb'], 0)}；"
              f"PE {num(r['pe_cur'], 2)}，PE 分位 1y {num(r['w1_pe'], 0)} / 3y {num(r['pe3'])} / 5y {num(r['w5_pe'], 0)}",
              f"- **财务（{r['report'] or '—'}）**：营收 {num(r['rev'])} 亿（同比 {pct(r['rev_yoy_q'])}），"
              f"归母 {num(r['np'])} 亿（同比 {pct(r['np_yoy'])}），扣非 {num(r['deduct'])} 亿，"
              f"毛利率 {num(r['gm_q'])}%，经营现金流 {num(r['ocf'])} 亿，负债率 {num(r['debt_ratio'])}%",
              ]
        if r["oi_ratio"] is not None:
            L.append(f"- **备货/订单**：存货 ÷ 合同负债 {num(r['oi_ratio'], 2)}，合同负债同比 "
                     f"{pct(r['oi_cl_yoy'])}" + (f"｜{r['oi_verdict']}" if r["oi_verdict"] else ""))
        if r["bridge_note"]:
            L.append(f"- **利润桥（源文结论）**：{r['bridge_note']}；财务费用同比 {pct(r['fin_exp_yoy'], 0)}")
        if r["cashflow"]:
            L.append(f"- **现金流结构**：{r['cashflow']}")
        if r["risk_signals"]:
            L.append(f"- **风险信号**：{'；'.join(r['risk_signals'])}（等级：{r['risk']}）")
        else:
            L.append(f"- **风险信号**：R1–R6 均未触发（等级：{r['risk']}）")
        if r["flags"]:
            L.append(f"- **时点标记**：{'；'.join(r['flags'])}")
        L.append(f"- **结构事实**（只登记不判方向）：九法分 {r['jf']}｜缠论分 {r['ch']}｜周线 {r['weekly']}")
        L.append(f"- **回链**：[[wiki/06-invest/02-assets/{r['code']}-{r['name']}|{r['name']} 标的页]] · "
                 f"[[wiki/06-invest/12-stock-views/{r['code']}-{r['name']}|{r['name']} 单股窗口]]")
        L.append("")

    # ---------- 7 分层读法 ----------
    t1 = [r for r in rec if r["tier"].startswith("T1")]
    t2 = [r for r in rec if r["tier"].startswith("T2")]
    t3 = [r for r in rec if r["tier"].startswith("T3")]
    L += ["## 7. 分层怎么读", "",
          f"- **T1 质地 A × 便宜（{len(t1)} 只）**：质地与价格同向，是这批里唯一「两边都不吃亏」的组合。"
          f"注意其中仍有 {sum(1 for r in t1 if r['risk_signals'])} 只带 1 条风险信号、"
          f"{sum(1 for r in t1 if r['weekly'] == '偏空')} 只周线偏空 —— 便宜不等于已经止跌。",
          f"- **T2 质地 A × 合理（{len(t2)} 只）**：质地最硬（含池内分位最高的 "
          + (max(t2, key=lambda x: x['fund_pct'])['name'] if t2 else "—")
          + "），但价格只到「合理」，买入依赖回调而非追高。",
          f"- **T3 质地 A × 贵（{len(t3)} 只）**：好公司当下不便宜，但**贵的原因各不相同** —— "
          + "；".join(
              f"{r['name']} 贵在 " + "/".join(
                  ([t for t, v in (("PB", r["pb3"]), ("PE", r["pe3"])) if v is not None and v > 70] or ["窗口敏感"]))
              + f"（3y PB {num(r['pb3'], 0)} / PE {num(r['pe3'], 0)}）"
              for r in t3)
          + "。正确用法是**当观察名单**，不是当买点 —— 等的是价格，不是等基本面变好。",
          "",
          "> [!WARNING] A 档只代表「在这 131 只池子里基本面排前 25%」，**不代表绝对优秀**、不代表便宜、"
          "也不代表现在会涨。分数是秩分，换池（新增标的）会整体位移。所有数字来自 `04-meta` 派生层，"
          "未经一手年报逐项核验，判断与锚点仍待人工建（见各只标的页 `verify_status`）。", "",
          "## 8. 来源与复现", "",
          "- `04-meta/stock-worth-now/ranking.json`（档位 / 质地 / 价格 / 时点标记）",
          "- `04-meta/dimensions/{code}.json`（十维 m1–m10）",
          "- `04-meta/valuation/{code}-band.json`（1/3/5 年 PE_TTM · PB_MRQ 分位带）",
          "- `04-meta/quarters/{code}-quarters.json`（累计 + 单季差分 + 备货订单 + 利润桥）",
          "- 复现：`python3 scripts/build_quality_a_deepdive.py`",
          "",
          "## 9. 关联", "",
          f"- **A 池名次** → [[wiki/06-invest/13-market-views/stock-quality-a-ranking|质地 A 池 · 投资价值排序（{len(rec)} 只全局名次 + 十维序位移）]]",
          "- 排序口径 → [[wiki/06-invest/13-market-views/stock-worth-now|个股「当下值得投资」排序（质地 × 价格 五档）]]",
          "- 三榜并列 → [[wiki/06-invest/13-market-views/stock-composite-rank|知识库个股三榜并列排名]]",
          "- 排雷 → [[wiki/06-invest/13-market-views/stock-delist-risk|个股退市指标多维度筛查]]",
          "- 结构 → [[wiki/06-invest/13-market-views/stock-chan-jiufa|个股九法+缠论判读]]",
          ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"A 档 {len(rec)} 只 → {OUT}  ({len(L)} 行)")
    for r in rec:
        print(f"  {r['code']} {r['name']:<6} {r['tier'].split()[0]} pct={num(r['fund_pct'])} "
              f"pb3={num(r['pb3'])} pe3={num(r['pe3'])}")


if __name__ == "__main__":
    main()
