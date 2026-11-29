#!/usr/bin/env python3
"""财务节奏区块：把「单季序列 + 现金流三项 + 有息负债 + 分部毛利率 + 预期完成度」写进标的页。

为什么要有这支脚本：
  标的页此前只有**累计口径**的年度/季度数字，读不出节奏。而"营收 +0.17%、毛利率 +0.49pct"
  这类累计数会把"逐季改善"和"Q3 单季塌陷"抹成同一个数——这两者对拐点判断完全相反。
  本脚本把 quarters / segments / consensus 三个取数产物拼成一张可复核的区块。

数据来源（全部为 04-meta 下已落盘的取数产物，不联网）：
  04-meta/quarters/{code}-single-quarter.csv  单季差分（营收/净利/扣非/毛利率/现金流三项）
  04-meta/quarters/{code}-cumulative.csv      资产负债表时点值（存货/合同负债/有息负债含租赁）
  04-meta/segments/{code}-segments.json       分部收入/毛利率 + 境外占比
  04-meta/consensus/{code}-consensus.json     一致预期 + 当年完成度
  04-meta/valuation/{code}-band.json          5 年分位（引用，不重复计算）

**单一数据源**：单季数据只认 04-meta/quarters/（fetch_quarters.py 产出，已与东财官方
DJD_*_YOY 单季口径交叉校验 171 项 0 差异）。不再有第二份季度 CSV 供混用。

守 R5：只做**事实陈述与趋势方向标注**（同比连增/连降、毛利率环比升降），
不写"改善/恶化"的褒贬判断，不给买卖结论（R6）。

用法：
  python3 scripts/build_quarterly_view.py 002241 --page <md>
  python3 scripts/build_quarterly_view.py --all --dir wiki/06-invest/02-assets
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from lib_sec import name_of

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
QDIR = INV / "04-meta" / "quarters"
INVDIR = INV / "04-meta" / "inventory"
SEG = INV / "04-meta" / "segments"
CON = INV / "04-meta" / "consensus"
VAL = INV / "04-meta" / "valuation"

DEFAULT = {"002241": "歌尔股份", "300750": "宁德时代", "002594": "比亚迪"}
BEGIN = "<!-- FUNDAMENTAL_PACE:BEGIN 由 scripts/build_quarterly_view.py 生成，勿手改 -->"
END = "<!-- FUNDAMENTAL_PACE:END -->"
RECENT_Q = 8          # 页面展示最近 8 个单季
ANCHOR_HEADING = "## 估值位置"


def load_json(p: Path) -> dict:
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def load_quarters(code: str) -> list[dict]:
    """单季流数据取 single-quarter.csv，时点数据（存货/有息负债）按报告期从 cumulative.csv 借。

    为什么必须借：资产负债表是**时点值**，不能差分。有息负债/存货的期初期末值只能读累计表。
    """
    sq_p, cum_p = QDIR / f"{code}-single-quarter.csv", QDIR / f"{code}-cumulative.csv"
    if not sq_p.exists() or not cum_p.exists():
        return []
    with cum_p.open(encoding="utf-8-sig") as f:
        bal = {r["report_date"]: r for r in csv.DictReader(f) if r["code"] == code}
    out = []
    with sq_p.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["code"] != code:
                continue
            b = bal.get(r["report_date"], {})
            r["interest_bearing_debt_yi"] = b.get("interest_debt_with_lease_yi") or ""
            r["inventory_yi"] = b.get("inventory_yi") or ""
            r["contract_liab_yi"] = b.get("contract_liab_yi") or ""
            out.append(r)
    return [r for r in out if r.get("revenue_yi") not in (None, "")]


def load_inventory_rows(code: str) -> list[dict]:
    p = INVDIR / f"{code}-inventory-structure.csv"
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def f(v, nd=2, dash="—") -> str:
    if v in (None, ""):
        return dash
    try:
        return f"{float(v):,.{nd}f}"
    except (TypeError, ValueError):
        return dash


def signed(v, nd=2) -> str:
    if v in (None, ""):
        return "—"
    try:
        return f"{float(v):+.{nd}f}"
    except (TypeError, ValueError):
        return "—"


def trend_note(q: list[dict]) -> list[str]:
    """客观趋势陈述：只标方向，不判好坏。"""
    out = []
    last = q[-1]
    yoy = [r.get("revenue_yoy_pct") for r in q[-4:]]
    yoy_v = [float(v) for v in yoy if v not in (None, "")]
    if len(yoy_v) >= 2:
        out.append(f"单季营收同比近 {len(yoy_v)} 季：" + " → ".join(f"{v:+.2f}%" for v in yoy_v)
                   + ("（逐季回落）" if all(a > b for a, b in zip(yoy_v, yoy_v[1:]))
                      else "（逐季抬升）" if all(a < b for a, b in zip(yoy_v, yoy_v[1:]))
                      else "（无单边趋势）"))
    dy = [r.get("deduct_yoy_pct") for r in q[-4:]]
    dy_v = [float(v) for v in dy if v not in (None, "")]
    if len(dy_v) >= 2:
        out.append(f"单季扣非同比近 {len(dy_v)} 季：" + " → ".join(f"{v:+.2f}%" for v in dy_v)
                   + "（扣非剔除非经常性损益，与归母背离时说明利润含一次性成分）")
    wild = [v for v in dy_v if abs(v) > 200]
    if wild:
        out.append("⚠️ 上列出现 |同比| > 200% 的季度：基期净利接近零或为负时同比会被放大成失真值，"
                   "只表示方向（转正/转亏），不可读倍数大小")
    gm = [r.get("gross_margin_pct") for r in q[-3:]]
    gm_v = [float(v) for v in gm if v not in (None, "")]
    if len(gm_v) >= 2:
        out.append(f"单季毛利率近 {len(gm_v)} 季：" + " → ".join(f"{v:.2f}%" for v in gm_v)
                   + f"（最新 {signed(gm_v[-1] - gm_v[-2])}pct 环比）")
    ocf, npf = last.get("ocf_yi"), last.get("np_yi")
    if ocf not in (None, "") and npf not in (None, "") and float(npf) != 0:
        out.append(f"最新单季经营现金流 {f(ocf)} 亿 vs 归母 {f(npf)} 亿"
                   f"（单季净现比 {float(ocf) / float(npf):.2f}，与净利同向看才有意义）")
    i_, f_ = last.get("icf_yi"), last.get("fcf_yi")
    if None not in (ocf, i_, f_) and ocf not in ("",) and i_ not in ("",) and f_ not in ("",):
        out.append(f"最新单季三项现金流：经营 {f(ocf)} / 投资 {f(i_)} / 筹资 {f(f_)} 亿"
                   "（三项须联动看：经营为负 + 筹资为正 = 靠外部资金撑）")
    debt_now = last.get("interest_bearing_debt_yi")
    same_q_last_year = next((r for r in q if r["report_date"][:4] == str(int(last["report_date"][:4]) - 1)
                             and r["report_date"][5:7] == last["report_date"][5:7]), None)
    debt_prev = (same_q_last_year or {}).get("interest_bearing_debt_yi")
    if debt_now not in (None, "") and debt_prev not in (None, "") and debt_prev not in ("",):
        d = float(debt_now) - float(debt_prev)
        out.append(f"有息负债（含租赁）{f(debt_prev)} → {f(debt_now)} 亿（同比 {signed(d)} 亿）")
    return out


def block(code: str, name: str) -> str:
    q = load_quarters(code)
    if not q:
        return (f"{BEGIN}\n> ⚠️ 缺 `04-meta/quarters/` 的 {code} 数据，"
                f"先跑 `python3 scripts/fetch_quarters.py {code}`。\n{END}")

    seg = load_json(SEG / f"{code}-segments.json")
    con = load_json(CON / f"{code}-consensus.json")
    val = load_json(VAL / f"{code}-band.json")

    L = [BEGIN, f"### 财务节奏（单季拆解 · 数据至 {q[-1]['quarter']}）", ""]
    L += ["| 季度 | 营收(亿) | 营收同比 | 归母(亿) | 扣非同比 | 毛利率 | 经营流(亿) | 投资流(亿) | 筹资流(亿) | 有息负债(亿) |",
          "|------|--------:|--------:|--------:|--------:|-------:|-----------:|-----------:|-----------:|-------------:|"]
    for r in q[-RECENT_Q:]:
        L.append(f"| {r['quarter']} | {f(r.get('revenue_yi'))} | {signed(r.get('revenue_yoy_pct'))}% | "
                 f"{f(r.get('np_yi'))} | {signed(r.get('deduct_yoy_pct'))}% | "
                 f"{f(r.get('gross_margin_pct'))}% | {f(r.get('ocf_yi'))} | "
                 f"{f(r.get('icf_yi'))} | {f(r.get('fcf_yi'))} | "
                 f"{f(r.get('interest_bearing_debt_yi'))} |")
    L += ["", "**读数（只标方向，不判好坏 · R5）**", ""]
    for n in trend_note(q):
        L.append(f"- {n}")

    # 利润桥 + 订单 vs 存货（来自 quarters json，口径见 fetch_quarters.py）
    qj = load_json(QDIR / f"{code}-quarters.json")
    pb = qj.get("profit_bridge") or {}
    oi = qj.get("order_vs_inventory") or {}
    if pb.get("note") and pb.get("finance_expense_yi") is not None:
        L.append(f"- 利润桥：毛利率 {signed(pb.get('gross_margin_delta_pct_point'))}pct、"
                 f"财务费用 {f(pb['finance_expense_yi'])} 亿（{signed(pb.get('finance_expense_yoy_pct'))}%，"
                 f"多花 {f(pb.get('finance_expense_delta_yi'))} 亿）→ {pb['note']}")
    if oi.get("verdict"):
        L.append(f"- 订单 vs 存货：{oi['verdict']}")
    if qj.get("cashflow_pattern"):
        L.append(f"- 现金流结构：{qj['cashflow_pattern']}")
    if qj.get("latest", {}).get("fx_and_fee_yi") is not None:
        L.append(f"- 汇兑及其他（残差）：{f(qj['latest']['fx_and_fee_yi'])} 亿（财务费用−利息费用+利息收入，含手续费）")

    # 分部结构
    if seg.get("by_product"):
        L += ["", f"**分部结构（{seg['date']}，东财 F10 转述年报/半年报分部报告）**", "",
              "| 分部 | 收入(亿) | 占比 | 毛利率 |", "|------|--------:|-----:|-------:|"]
        for p in seg["by_product"]:
            L.append(f"| {p['item']} | {f(p['revenue_yi'])} | {f(p['revenue_ratio_pct'])}% | "
                     f"{f(p['gross_margin_pct'])}% |")
        if seg.get("overseas_revenue_ratio_pct") is not None:
            L.append("")
            L.append(f"- 境外收入占比 **{f(seg['overseas_revenue_ratio_pct'])}%**"
                     f"（境内 {f(seg.get('domestic_revenue_ratio_pct'))}%）——汇率敞口的量化起点")
        if seg.get("margin_gap_pct") is not None and not seg.get("margin_gap_ok"):
            L.append(f"- ⚠️ 加权毛利率 {seg['blended_gross_margin_pct']}% 与按行业口径 "
                     f"{seg['industry_gross_margin_pct']}% 差 {seg['margin_gap_pct']}pct，"
                     f"分部划径可能不一致，勿直接引用")

    # 存货结构（一手 PDF 附注，回答"存货涨了是备产还是成品堆"）
    inv = load_json(INVDIR / f"{code}-inventory.json")
    if inv.get("latest"):
        lt = inv["latest"]
        rows_i = [r for r in load_inventory_rows(code) if r["report_date"] == lt["report_date"]]
        if rows_i:
            L += ["", f"**存货结构（{lt['report_date']} · {lt['title']}附注 · 一手 PDF · 单位 {str(lt.get('unit_basis', '')).split('（')[0]}，经资产负债表校准）**", "",
                  "| 分类 | 账面余额(亿) | 占比 | 期初(亿) | 变动 | 跌价计提 |",
                  "|------|-----------:|-----:|--------:|-----:|--------:|"]
            for r in rows_i:
                sh = f"{f(r['share_pct'])}%" if r.get("share_pct") not in (None, "") else "—"
                L.append(f"| {r['item']} | {f(r['book_end_yi'])} | {sh} | "
                         f"{f(r['book_begin_yi'])} | {signed(r['change_vs_begin_pct'])}% | "
                         f"{f(r['provision_ratio_pct'])}% |")
            j = lt.get("judgement") or {}
            if j.get("verdict"):
                L.append("")
                L.append(f"- 增量落点：{j['verdict']}")
            L.append(f"- 口径：最新结构数据为 **{lt['report_date']}**，季报不披露存货分类附注，"
                     f"故比最新存货**总额**（含三季报）滞后一期；两者不可直接相减")

    # 一致预期
    if con.get("years"):
        cur_year = int(q[-1]["report_date"][:4])
        e = next((y for y in con["years"] if y["year"] == cur_year and y["mark"] == "E"), None)
        p = con.get("progress")
        if e:
            L += ["", f"**一致预期（{cur_year}E）**", "",
                  f"- EPS {f(e.get('eps'), 4)} / 净利 {f(e.get('net_profit_yi'))} 亿 / ROE {f(e.get('roe_pct'))}%"
                  + (f"；隐含 PE {f(e.get('implied_pe'))}（现价 ÷ 预期 EPS）" if e.get("implied_pe") else "")
                  + f"；修正方向：{e['revision']['tag']}"
                  + (f"（{signed(e['revision']['delta_pct'])}%）" if e["revision"].get("delta_pct") is not None else "")]
            if p:
                L.append(f"- 当年完成度：已实现累计 {f(p['realized_cum_yi'])} 亿 ÷ 全年预期 "
                         f"{f(p['full_year_forecast_yi'])} 亿 = **{f(p['completion_pct'], 1)}%**"
                         f"（{p['as_of_report']} 累计口径，非线性进度）")

    # 估值分位（引用，不重算）
    if val.get("windows", {}).get("5y"):
        w = val["windows"]["5y"]
        pe, pb = w.get("pe_ttm") or {}, w.get("pb_mrq") or {}
        if pe.get("n"):
            L += ["", f"- 5 年分位（{val['as_of']}）：PE_TTM {pe['current']} → {pe['percentile']}% 分位；"
                      f"PB {pb['current']} → {pb['percentile']}% 分位（{pb['tag']}）"]

    cc = load_json(QDIR / f"{code}-quarters.json").get("cross_check") or {}
    L += ["",
          "> 单季 = 同财年累计相减（Q1 取累计）；缺上一季则整季不出行，不猜。"
          "累计口径会把「逐季改善」与「单季独好」抹成同一个数，故本表以单季为准。",
          f"> 单一数据源：`04-meta/quarters/`（`fetch_quarters.py`）。差分结果已与东财官方单季口径"
          f"（DJD_*_YOY）交叉校验 {cc.get('compared_fields', '—')} 项、{cc.get('diff_count', '—')} 项差异；"
          "有息负债取**含租赁负债**口径。",
          "> 分部毛利率为东财 F10 转述年报分部报告，**非一手 PDF**，跨年比较须回年报原文核分部划径。",
          "> 本区块只陈述已发生的财务事实与趋势方向，不构成估值结论或买卖建议（R1/R5/R6）。",
          END]
    return "\n".join(L)


def patch(page: Path, blk: str) -> str:
    if not page.exists():
        return f"页面不存在：{page}"
    t = page.read_text(encoding="utf-8")
    if BEGIN in t and END in t:
        i, j = t.index(BEGIN), t.index(END) + len(END)
        page.write_text(t[:i] + blk + t[j:], encoding="utf-8")
        return "已更新标记区"
    if ANCHOR_HEADING in t:
        i = t.index(ANCHOR_HEADING)
        page.write_text(t[:i] + blk + "\n\n" + t[i:], encoding="utf-8")
        return f"已插入到「{ANCHOR_HEADING}」之前"
    page.write_text(t.rstrip() + "\n\n" + blk + "\n", encoding="utf-8")
    return "已追加到页末（未见锚点标题）"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code", nargs="?", default="002241")
    ap.add_argument("--all", action="store_true", help="三只都跑（需配合 --dir 自动定位页面）")
    ap.add_argument("--page", help="目标 md 页面")
    ap.add_argument("--dir", help="页面目录（--all 时按 {code}-*.md 自动匹配）")
    ap.add_argument("--print", dest="do_print", action="store_true", help="只打印区块，不写文件")
    args = ap.parse_args()

    if args.all and args.dir:
        # --all 的含义是「目录里所有标的」，不是「DEFAULT 里那三只」：
        # 首版写死 DEFAULT，新增 17 个标的页后被静默跳过（只更新了 3 个），
        # 页面上 FUNDAMENTAL_PACE 区留空且不报错。
        import re as _re
        codes = []
        for f in sorted(Path(args.dir).glob("*.md")):
            m = _re.match(r"(\d{6})-", f.name)
            if m:
                codes.append(m.group(1))
        if not codes:
            sys.exit(f"{args.dir} 下没有 {{code}}-*.md 页面")
    else:
        codes = list(DEFAULT) if args.all else [args.code]
    for code in codes:
        name = DEFAULT.get(code) or name_of(code)
        blk = block(code, name)
        if args.do_print:
            print(blk)
            continue
        page = None
        if args.page and not args.all:
            page = Path(args.page)
        elif args.dir:
            cands = sorted(Path(args.dir).glob(f"{code}-*.md"))
            page = cands[0] if cands else None
        if page is None:
            print(f"[{code} {name}] 未指定页面，仅生成区块（用 --page 或 --dir）")
            print(blk)
            continue
        print(f"[{code} {name}] {patch(page, blk)} → {page}")


if __name__ == "__main__":
    main()
