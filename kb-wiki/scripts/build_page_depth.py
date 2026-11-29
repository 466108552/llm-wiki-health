#!/usr/bin/env python3
"""页面深度回填 —— 把 04-meta 的事实数据注入 02-assets 页面，补齐维度。

为什么需要它：`audit_depth.py` 数出 16 只骨架页整齐停在 12/23，缺的是
十年财务序列、研发投入、收入驱动因子、成本结构、业务结构演变、客户集中度
和人工判断五节。这些缺口是**模板缺口**（16 只签名完全一致），所以补法是
改一次注入器，不是手写 16 遍。

三条铁律：

  1. **只写可核对的事实**。每个数字带报告期与单位，来源写在节首。
     判断（「份额在提升」「毛利率见底」）一律不写 —— 那是人读完之后的事。
     不写判断的代价是页面看起来「不够聪明」，但写错判断的代价是整页失效。

  2. **三态标注，不许混**：实填 / 待填（人工）/ 未披露。
     待填节的正文首行固定为 `> ⏳ **待人工**：…`，
     `audit_depth.py` 据此把「待填」从「实填」里扣掉 ——
     否则补齐后每页都是 23/23，审计立刻失去意义。

  3. **幂等**。每节用 `<!-- AUTO:DEPTH:key:START/END -->` 包住，
     重跑只替换标记区内的内容，绝不碰人工写入的部分。
     没有标记、但已有同名标题的节（骨架页原有的「均线与市场阶段」）直接跳过。

用法：
    python3 scripts/build_page_depth.py --dry-run          # 只看会改什么
    python3 scripts/build_page_depth.py --code 000738      # 单只
    python3 scripts/build_page_depth.py                    # 全部
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import re
import sys
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "wiki" / "06-invest"
META = INV / "04-meta"
ASSETS = INV / "02-assets"

DASH = "—"


# ------------------------------------------------------------------ 读取
def _csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def num(v, nd: int = 2):
    """空值统一成 None，避免把 '' 当 0 画进表里。"""
    if v is None or v == "":
        return None
    try:
        return round(float(v), nd)
    except (TypeError, ValueError):
        return None


def fmt(v, nd: int = 2) -> str:
    x = num(v, nd)
    return DASH if x is None else f"{x:,.{nd}f}"


def pct(v, nd: int = 2) -> str:
    x = num(v, nd)
    return DASH if x is None else f"{x:+.{nd}f}%" if x else f"{x:.{nd}f}%"


def load_annual(code: str) -> list[dict]:
    rows = [r for r in _csv(META / "financials" / "annual.csv")
            if r.get("code") == code]
    rows.sort(key=lambda r: r.get("year") or "")
    return rows[-10:]


def load_segments(code: str) -> list[dict]:
    return _csv(META / "segments" / f"{code}-segments.csv")


def load_events(code: str) -> list[dict]:
    return _csv(META / "events" / f"{code}-events.csv")


def load_insider(code: str) -> dict:
    for r in _csv(META / "insider" / "insider.csv"):
        if r.get("code") == code:
            return r
    return {}


def load_customers(code: str) -> dict:
    return _json(META / "orders" / f"{code}-customers.json")


def load_quarters(code: str) -> list[dict]:
    """单季序列：只取单季表，累计口径另算（页面已由 build_asset_pages 生成）。"""
    rows = _csv(META / "quarters" / f"{code}-single-quarter.csv")
    rows.sort(key=lambda r: r.get("report_date") or r.get("date") or "")
    return rows


# ------------------------------------------------------------------ 工具
def latest_period(rows: list[dict]) -> str:
    return max((r.get("date") or "" for r in rows), default="")


def is_annual(date_str: str) -> bool:
    return (date_str or "").endswith("12-31")


def col_label(date_str: str) -> str:
    """列头必须能区分年报与中报，否则 2024 年报和 2024 中报会显示成同一列。"""
    if is_annual(date_str):
        return date_str[:4]
    if date_str.endswith("06-30"):
        return date_str[:4] + "H1"
    if date_str.endswith("09-30"):
        return date_str[:4] + "Q3"
    return date_str[:7]


def period_kind(date_str: str) -> str:
    """6-30 是中报口径，混进「全年占比」表会误导。"""
    if is_annual(date_str):
        return "年报（全年）"
    if date_str.endswith("06-30"):
        return "中报（半年）"
    if date_str.endswith("09-30"):
        return "三季报（累计三季）"
    return "报告期"


# ------------------------------------------------------------------ 各节
def sec_ten_year(code: str) -> tuple[str, str, bool]:
    rows = load_annual(code)
    if not rows:
        return ("ten_year", NOTICE("十年财务序列", "缺 `04-meta/financials/annual.csv` 记录"), False)
    L = [
        "## 十年财务序列（脚本回填区）",
        "",
        f"> 数据：`04-meta/financials/annual.csv`｜口径：年报合并报表，金额单位**亿元**"
        f"｜共 {len(rows)} 个年度（{rows[0].get('year')}–{rows[-1].get('year')}）",
        "",
        "| 年份 | 营收 | 扣非净利 | ROE(加权) | 毛利率 | 资产负债率 | 经营现金流 | CAPEX |",
        "|:--:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        L.append(
            f"| {r.get('year')} | {fmt(r.get('revenue_yi'))} | {fmt(r.get('deduct_np_yi'))} | "
            f"{fmt(r.get('roe_weighted_pct'))} | {fmt(r.get('gross_margin_pct'))} | "
            f"{fmt(r.get('debt_ratio_pct'))} | {fmt(r.get('ocf_yi'))} | "
            f"{fmt(r.get('capex_yi'))} |")

    # 只给算术结果，不给「成长性好」这类结论
    first, last = rows[0], rows[-1]
    rv0, rv1 = num(first.get("revenue_yi")), num(last.get("revenue_yi"))
    n = int(last.get("year") or 0) - int(first.get("year") or 0)
    if rv0 and rv1 and rv0 > 0 and n > 0:
        cagr = ((rv1 / rv0) ** (1 / n) - 1) * 100
        L += ["", f"- 营收 CAGR（{first.get('year')}→{last.get('year')}，{n} 年）："
                  f"**{cagr:.2f}%**（{rv0:,.2f} → {rv1:,.2f} 亿元，复利口径）"]
    ocf_pos = sum(1 for r in rows if (num(r.get("ocf_yi")) or 0) > 0)
    L.append(f"- 经营现金流为正的年数：**{ocf_pos}/{len(rows)}**"
             f"（负值意味着当期利润没有变成现金，需对照应收/存货看）")
    L += ["", "> 只列年报口径原值，不做趋势判断。判断写进「观察结论」，并在锚点里给证伪条件。"]
    return ("ten_year", "\n".join(L), True)


def sec_rd(code: str) -> tuple[str, str, bool]:
    rows = [r for r in load_annual(code) if num(r.get("rd_expense_yi")) is not None]
    if not rows:
        return ("rd_series", NOTICE("研发投入序列",
                                    "`annual.csv` 的 `rd_expense_yi` 全为空（接口未返回研发费用）"), False)
    L = [
        "## 研发投入序列（脚本回填区）",
        "",
        f"> 数据：`04-meta/financials/annual.csv`｜口径：年报研发费用，亿元；"
        f"研发强度 = 研发费用 / 营业收入",
        "",
        "| 年份 | 研发费用 | 研发强度 | 营收 |",
        "|:--:|---:|---:|---:|",
    ]
    for r in rows:
        L.append(f"| {r.get('year')} | {fmt(r.get('rd_expense_yi'))} | "
                 f"{fmt(r.get('rd_ratio_pct'))}% | {fmt(r.get('revenue_yi'))} |")
    total = sum(num(r.get("rd_expense_yi")) or 0 for r in rows)
    ratios = [num(r.get("rd_ratio_pct")) for r in rows if num(r.get("rd_ratio_pct")) is not None]
    L += ["", f"- 区间累计研发费用：**{total:,.2f} 亿元**（{len(rows)} 年合计，未折现）"]
    if ratios:
        L.append(f"- 研发强度区间：**{min(ratios):.2f}% – {max(ratios):.2f}%**，"
                 f"中位数 **{sorted(ratios)[len(ratios)//2]:.2f}%**")
    return ("rd_series", "\n".join(L), True)


def sec_revenue_driver(code: str) -> tuple[str, str, bool]:
    rows = [r for r in load_segments(code) if r.get("dim") == "按产品"]
    if not rows:
        return ("revenue_driver", NOTICE("收入驱动因子",
                                         "`segments` 无「按产品」维度数据（接口未披露分部构成）"), False)
    latest = latest_period(rows)
    cur = [r for r in rows if r.get("date") == latest]
    kind = period_kind(latest)
    L = [
        "## 收入驱动因子（脚本回填区）",
        "",
        f"> 数据：`04-meta/segments/{code}-segments.csv`｜口径：**{kind}** 分部构成"
        f"（{latest}），金额亿元。分项占比按披露原值，未重新归一。",
        "",
        "| 产品/服务 | 收入 | 占比 | 毛利率 | 营业成本 |",
        "|:---|---:|---:|---:|---:|",
    ]
    tot = 0.0
    for r in sorted(cur, key=lambda x: -(num(x.get("revenue_yi")) or 0)):
        rev = num(r.get("revenue_yi")) or 0
        tot += rev
        L.append(f"| {r.get('item')} | {fmt(r.get('revenue_yi'))} | "
                 f"{fmt(r.get('revenue_ratio_pct'))}% | {fmt(r.get('gross_margin_pct'))}% | "
                 f"{fmt(r.get('cost_yi'))} |")
    L.append(f"| **合计（披露分项）** | **{tot:,.2f}** | — | — | — |")
    if cur:
        top = max(cur, key=lambda x: num(x.get("revenue_yi")) or 0)
        share = num(top.get("revenue_ratio_pct"))
        L += ["", f"- 最大单项：**{top.get('item')}**，"
                  f"收入 {fmt(top.get('revenue_yi'))} 亿元"
                  + (f"，占 **{share:.2f}%**" if share is not None else "")
                  + "（事实陈述，不含「是否集中」的判断）"]
    L.append("")
    L.append("> 中报口径的占比不等于全年占比（季节性行业差异可达数个百分点），"
             "做同比时必须对齐同一报告期类型。")
    return ("revenue_driver", "\n".join(L), True)


def sec_cost_structure(code: str) -> tuple[str, str, bool]:
    rows = [r for r in load_segments(code) if r.get("dim") == "按产品"]
    cur = [r for r in rows if r.get("date") == latest_period(rows)] if rows else []
    cur = [r for r in cur if num(r.get("cost_yi")) is not None]
    if not cur:
        return ("cost_structure", NOTICE("成本结构",
                                         "分部披露缺营业成本（`cost_yi` 全空）"), False)
    latest = latest_period(rows)
    total = sum(num(r.get("cost_yi")) or 0 for r in cur)
    L = [
        "## 成本结构（脚本回填区）",
        "",
        f"> 数据：`04-meta/segments/{code}-segments.csv`｜口径：**{period_kind(latest)}** "
        f"分部营业成本（{latest}），亿元；占成本比 = 分部成本 / 披露分项合计",
        "",
        "| 产品/服务 | 营业成本 | 占营业成本比 | 收入 | 分部毛利率 |",
        "|:---|---:|---:|---:|---:|",
    ]
    for r in sorted(cur, key=lambda x: -(num(x.get("cost_yi")) or 0)):
        c = num(r.get("cost_yi")) or 0
        L.append(f"| {r.get('item')} | {fmt(r.get('cost_yi'))} | "
                 f"{c / total * 100:.2f}% | {fmt(r.get('revenue_yi'))} | "
                 f"{fmt(r.get('gross_margin_pct'))}% |")
    L.append(f"| **合计** | **{total:,.2f}** | **100.00%** | — | — |")
    L += ["",
          "> 这是**分部营业成本**结构，不是成本项（材料/人工/折旧/能源）结构 —— "
          "后者在年报「营业成本构成」附注里，接口不提供，需人工读 PDF。",
          "> 别把两者的结论混用：分部成本只回答「哪块业务更吃成本」，"
          "回答不了「成本为什么涨」。"]
    return ("cost_structure", "\n".join(L), True)


def sec_biz_mix(code: str) -> tuple[str, str, bool]:
    rows = [r for r in load_segments(code) if r.get("dim") == "按产品"]
    annual = [r for r in rows if is_annual(r.get("date"))]
    src = annual if len(annual) >= 2 else rows
    if not src:
        return ("biz_mix", NOTICE("业务结构演变", "`segments` 无「按产品」多年数据"), False)
    periods = sorted({r.get("date") for r in src})[-5:]
    if len(periods) < 2:
        return ("biz_mix", NOTICE("业务结构演变",
                                  f"「按产品」只有 1 个报告期（{periods[0] if periods else '—'}），"
                                  "无法构成演变序列"), False)

    # 行 = 最新期收入 top 6 的产品；列 = 报告期占比
    grid: dict[str, dict[str, float | None]] = {}
    for r in src:
        if r.get("date") not in periods:
            continue
        item = r.get("item") or "—"
        grid.setdefault(item, {})[r["date"]] = num(r.get("revenue_ratio_pct"))
    latest = periods[-1]
    ranked = sorted(grid, key=lambda k: -(grid[k].get(latest) or 0))[:6]

    L = [
        "## 业务结构演变（脚本回填区）",
        "",
        f"> 数据：`04-meta/segments/{code}-segments.csv`｜口径："
        f"{'年报' if annual else '含中报'}「按产品」收入占比（%），取最近 {len(periods)} 期；"
        f"行按 {latest} 占比排序取前 {len(ranked)} 项",
        "",
        "| 产品/服务 | " + " | ".join(col_label(p) for p in periods) + " |",
        "|:---|" + "---:|" * len(periods),
    ]
    for item in ranked:
        cells = []
        for p in periods:
            v = grid[item].get(p)
            cells.append(DASH if v is None else f"{v:.2f}")
        L.append(f"| {item} | " + " | ".join(cells) + " |")
    L += ["", f"> 空白 = 该期未单独披露（并非 0）。列头为报告期年份（H1=中报、Q3=三季报），"
              f"完整日期 {'、'.join(periods)}。",
          "> ⚠️ **分部名称逐年调整**：同一业务改名后会变成两行（如「发动机控制系统及衍生产品」"
          "→「航空发动机及燃气轮机控制系统」），看着像「新业务出现」。这是披露口径变化，"
          "不是经营变化 —— 脚本不自动合并名称，因为合并错了比分不清更危险。",
          "> 占比变化只说明「结构变了」，不说明「变好」—— 增收不增利的结构升级也常见。"]
    return ("biz_mix", "\n".join(L), True)


BIZ_CATS = {"业绩", "分红", "解禁", "投资/关联交易", "融资/担保",
            "股权激励", "回购", "增减持"}


def _clean_title(ev: dict) -> str:
    """公告标题普遍带「公司名:」前缀，页面上重复 20 遍纯属噪音。"""
    t = (ev.get("title") or "").strip()
    for sep in (":", "："):
        if sep in t:
            head, tail = t.split(sep, 1)
            if head and len(head) <= 8:
                t = tail
    return t[:38]


def sec_timeline(code: str) -> tuple[str, str, bool]:
    rows = load_events(code)
    if not rows:
        return ("timeline", NOTICE("历史时间线", "无 `04-meta/events` 数据"), False)
    # 「其他」类占 6 成（薪酬办法、法律意见书之类），全列会把真正的大事埋掉
    keep = [r for r in rows if (r.get("category") or "其他") != "其他"]
    by_year: dict[str, list[dict]] = {}
    for r in keep:
        by_year.setdefault((r.get("date") or "")[:4], []).append(r)
    L = [
        "## 历史时间线（脚本回填区）",
        "",
        f"> 数据：`04-meta/events/{code}-events.csv`｜口径：公告共 {len(rows)} 条，"
        f"剔除「其他」类后 **{len(keep)}** 条参与时间线；每年最多列 4 条（按日期倒序）",
        "",
        "| 年份 | 关键事件（公告标题原文截断） | 条数 |",
        "|:--:|---|:--:|",
    ]
    for y in sorted(by_year, reverse=True):
        items = sorted(by_year[y], key=lambda x: x.get("date") or "", reverse=True)
        # 「公司治理」多是法律意见书/股东会决议，一条条列出来会把业绩和分红埋掉。
        # 经营类优先；某年经营类不足 2 条才用治理类补位。
        biz = [i for i in items if (i.get("category") or "") in BIZ_CATS]
        gov = [i for i in items if (i.get("category") or "") not in BIZ_CATS]
        show = biz[:4] if len(biz) >= 2 else (biz + gov)[:4]
        head = "；".join(f"{i['date'][5:]} {i.get('category')}：{_clean_title(i)}"
                        for i in show)
        extra = len(items) - len(show)
        L.append(f"| {y} | {head}{f'（另有 {extra} 条）' if extra > 0 else ''} | {len(items)} |")
    L += ["", "> 「其他」类（薪酬管理办法、法律意见书、会议材料等）不进时间线，"
              "但原始 400 条仍在 CSV 里可查。",
          "> 时间线只记「发生过什么」，因果与影响留给判断。"]
    return ("timeline", "\n".join(L), True)


def sec_people(code: str) -> tuple[str, str, bool]:
    r = load_insider(code)
    if not r:
        return ("people", NOTICE("人事与利益", "`insider.csv` 无该标的记录"), False)

    def g(k: str) -> str:
        v = (r.get(k) or "").strip()
        return v if v else ""

    div, lift = g("dividends_recent"), g("lift_recent")
    exec_t, buyback, inc = g("exec_trade"), g("buyback"), g("equity_incentive")
    anything = any([div, lift, exec_t, buyback, inc])
    L = [
        "## 人事与利益（脚本回填区）",
        "",
        f"> 数据：`04-meta/insider/insider.csv`｜口径：分红/解禁来自一手接口，"
        f"增减持/回购/股权激励若为空表示**接口未返回**，不等于「没有」",
        "",
        "| 项目 | 事实（原文，含公告期） | 来源状态 |",
        "|:--|:--|:--|",
        f"| 分红 | {div[:150] if div else '接口未返回'} | {g('dividends_status') or DASH} |",
        f"| 解禁 | {lift[:150] if lift else '接口未返回'} | {g('lift_status') or DASH} |",
        f"| 高管增减持 | {exec_t[:150] if exec_t else '接口未返回'} | {g('manual_status') or '待人工'} |",
        f"| 回购 | {buyback[:150] if buyback else '接口未返回'} | {g('manual_status') or '待人工'} |",
        f"| 股权激励 | {inc[:150] if inc else '接口未返回'} | {g('manual_status') or '待人工'} |",
        "",
    ]
    if anything:
        L.append("> 已填项是**公告原文摘要**（含日期），不是「利好/利空」判断。"
                 "利益是否与中小股东一致，要看授予价、行权条件、减持时点，这些在公告 PDF 正文里。")
    else:
        L.append("> 五项全空 —— 先确认接口是否覆盖该标的，再谈「有没有」。")
    if not all([exec_t, buyback, inc]):
        L.append("> 待人工：`04-meta/insider/manual-checklist.csv` 有逐项核对链接。")
    return ("people", "\n".join(L), bool(anything))


def sec_customers(code: str) -> tuple[str, str, bool]:
    d = load_customers(code)
    periods = [p for p in (d.get("periods") or []) if p.get("customers")]
    if not periods:
        return ("customers", NOTICE(
            "客户集中度",
            "无该标的客户解析产物（年报「前五名客户」只在 PDF 正文，"
            "跑 `scripts/fetch_customer_conc.py " + code + "` 才生成）"), False)
    p = periods[0]
    c = p["customers"]
    L = [
        "## 客户集中度（脚本回填区）",
        "",
        f"> 数据：`04-meta/orders/{code}-customers.json`｜口径：{p.get('title')} "
        f"（{p.get('report_date')}）「前五名客户」原文提取，金额亿元",
        "",
        f"- 前五名客户合计销售额：**{fmt(c.get('top5_total_yi'))} 亿元**，"
        f"占年度销售总额 **{fmt(c.get('top5_ratio_pct'))}%**",
        "",
    ]
    items = c.get("items") or []
    if items:
        L += ["| 名次 | 客户 | 销售额 | 占年度销售比 |",
              "|:--:|:---|---:|---:|"]
        for it in items:
            L.append(f"| {it.get('rank')} | {it.get('label')} | "
                     f"{fmt(it.get('amount_yi'))} | {fmt(it.get('ratio_pct'))}% |")
        L.append("")
        L.append("> 年报只披露「客户一/二/三」，不点名。要判断是哪个客户，"
                 "得靠产业链交叉验证（招股书、对手方公告、券商调研），属于推断不是事实。")
    else:
        L.append("> 该标的年报只给**合计**、不列「客户一~五」逐项金额（一句话式披露）。"
                 "缺的不是解析失败，是原文就没有明细 —— 单客户依赖度只能拿到合计上限。")
    # 有历年年报就顺带给出集中度趋势（单点数字看不出恶化）
    hist = []
    for q in d.get("periods") or []:
        cc = q.get("customers") or {}
        if cc.get("top5_ratio_pct") is None:
            continue
        hist.append((q.get("report_date") or "", cc.get("top5_ratio_pct"),
                     cc.get("top5_total_yi")))
    hist.sort()
    if len(hist) >= 2:
        L += ["", "### 集中度序列", "", "| 报告期 | 前五合计 | 占销售总额 |",
              "|:--:|---:|---:|"]
        for dt, ratio, amt in hist:
            L.append(f"| {dt} | {fmt(amt)} 亿 | {fmt(ratio)}% |")
        L += ["", "> 只有年报披露该指标（半年报法规不强制），故序列是**年度**口径，"
                  "不能按季度滚动。"]
    return ("customers", "\n".join(L), True)


# 前瞻代理指标的固定顺序：合同负债 → 存货 → 应收 → 在建工程 → 营收参照
FWD_ORDER = ["contract_liab_yi", "inventory_yi", "receivable_yi",
             "cip_yi", "revenue_yi"]
# 经营评述里指向「未来产能/订单」的关键词（只用于摘句，不做判断）
CAP_KEYS = ("产能", "扩产", "投产", "达产", "在手订单", "订单", "定点",
            "交付", "新增产线", "募投")


def _pick_capex_sentences(text: str, limit: int = 3) -> list[str]:
    """从公司自述原文里摘含产能/订单关键词的句子。摘录，不改写。"""
    if not text:
        return []
    out: list[str] = []
    for s in re.split(r"[。；;！!]", text):
        s = s.replace("\n", "").strip()
        if len(s) < 12:
            continue
        if not any(k in s for k in CAP_KEYS):
            continue
        if len(s) > 110:
            s = s[:110] + "…"
        out.append(s)
        if len(out) >= limit:
            break
    return out


def sec_order_vis(code: str) -> tuple[str, str, bool]:
    """订单可见度 —— 用「订单在报表上的投影」替代拿不到的在手订单金额。

    为什么不是手工节：在手订单/产能利用率/中标金额确实没有结构化接口，
    但**合同负债、存货、应收、在建工程**是订单与备货的会计投影，一手的、可复现的、
    每季更新的。把它们按同比摊开，读方向足够；剩下真正要人的（出货量实物量、
    产能表、在手订单金额）单独列缺口，不混在一起说「待人工」。
    """
    d = _json(META / "orders" / f"{code}-orders.json")
    if not d:
        return ("order_vis", NOTICE(
            "订单可见度",
            "无该标的产物（跑 `scripts/fetch_orders.py " + code + "` 生成）"), False)

    L = ["## 订单可见度（脚本回填区）", ""]
    fp = d.get("forward_proxies") or {}
    items = fp.get("items") or {}
    rows = [(k, items[k]) for k in FWD_ORDER if k in items]
    if rows:
        L += [
            f"> 数据：`04-meta/orders/{code}-orders.json`｜期次：{fp.get('report_type') or DASH}"
            f"（{fp.get('report_date') or DASH}），同比基数 {fp.get('prev_date') or DASH}",
            ">",
            "> 口径：这些科目是**订单与备货在报表上的投影**，能看方向、能跨期比，"
            "但**金额不等于在手订单**。合同负债只覆盖预付客户，长周期订单的首付比例"
            "各家不同，横向不可比。",
            "",
            "| 科目 | 本期 | 同比 |",
            "|:---|---:|---:|",
        ]
        for _, it in rows:
            L.append(f"| {it.get('label') or DASH} | {fmt(it.get('value_yi'))} 亿 | "
                     f"{pct(it.get('yoy_pct'))} |")
        L.append("")

    inv = d.get("inventory_days") or []
    if inv:
        tail = inv[-5:]
        L += ["### 存货周转天数（期末快照口径）", "",
              "| 期次 | 存货 | 单季营收 | 毛利率 | 周转天数 |",
              "|:--:|---:|---:|---:|---:|"]
        for r in tail:
            L.append(f"| {r.get('quarter') or DASH} | {fmt(r.get('inventory_yi'))} 亿 | "
                     f"{fmt(r.get('revenue_yi'))} 亿 | {fmt(r.get('gross_margin_pct'))}% | "
                     f"{fmt(r.get('inventory_days'), 1)} 天 |")
        L += ["", "> 周转天数 = 期末存货 / 单季营业成本 × 91，期末快照非平均存货，属近似值。"
                  "跨季可比，不可与同行直接比（各家成本结转口径不同）。"]

    pl = d.get("product_lines") or []
    if pl:
        latest = max((r.get("report_date") or "") for r in pl)
        cur = [r for r in pl if r.get("report_date") == latest]
        cur.sort(key=lambda r: -(r.get("revenue_yi") or 0))
        L += ["", f"### 分产品线（{latest}）", "",
              "| 产品线 | 营收 | 占比 | 毛利率 | 营收同比 | 毛利率变动 |",
              "|:---|---:|---:|---:|---:|---:|"]
        for r in cur:
            L.append(f"| {r.get('line') or DASH} | {fmt(r.get('revenue_yi'))} 亿 | "
                     f"{fmt(r.get('ratio_pct'))}% | {fmt(r.get('gross_margin_pct'))}% | "
                     f"{pct(r.get('revenue_yoy_pct'))} | "
                     f"{pct(r.get('gross_margin_delta_pct'))} |")
        L += ["", "> 同比只对「同月日相邻两期」（H1 比 H1、年报比年报），跨报告期不比。"
                  "产品线改名视为口径变化，不自动合并 —— 合并错比分不清更危险。"]

    cm = d.get("commentary") or {}
    sents = _pick_capex_sentences(cm.get("text") or "")
    if sents:
        L += ["", f"### 经营评述原文摘录（{cm.get('report_date') or DASH}，公司自述）", ""]
        for s in sents:
            L.append(f"> 「{s}」")
        L += ["", "> 原文摘录，**不构成产能或订单的确认**。公司自述倾向乐观，"
                  "要核的是「说的投产时间」与「在建工程转固时间」是否对得上。"]

    gaps = [g for g in (d.get("gaps") or []) if (g.get("status") or "") == "open"]
    if gaps:
        L += ["", "### 仍未闭环的缺口（只能人工核）", ""]
        for g in gaps:
            item = (g.get("item") or "").strip()
            L.append(f"- **{item}** —— {(g.get('why_missing') or '').strip()}")
        L += ["", "> 这三类是真人工：实物量只在第三方追踪（IDC/Canalys/行业协会），"
                  "产能表与在手订单只在公告 PDF 正文，无接口也无可复现的替代口径。"]

    return ("order_vis", "\n".join(L), True)


def sec_conclusion(code: str) -> tuple[str, str, bool]:
    return ("conclusion", MANUAL(
        "观察结论",
        "结论必须由人下 —— 本节是整页唯一允许出现「我认为」的地方。",
        ["上面的数据节给出事实，本节给判断，两者不能混",
         "每条结论都要能在「判断与验证锚点」里找到对应的可证伪条件",
         "没有锚点的结论等于观点，不计入页面的验证覆盖"]), False)


# ------------------------------------------------------------------ 待填模板
def NOTICE(title: str, why: str) -> str:
    return f"""## {title}（脚本回填区）

> ⏳ **待人工**：{why}
>
> 本节保留标题占位，等数据源可用后由 `scripts/build_page_depth.py` 自动重写。
> 在此之前，审计口径把它计为「待填」，不计入「实填」维度。"""


def MANUAL(title: str, why: str, steps: list[str]) -> str:
    body = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
    return f"""## {title}

> ⏳ **待人工**：{why}
>
> 怎么填：
{body}
>
> 本节不由脚本生成 —— 重跑 `build_page_depth.py` 不会覆盖这里。"""


# ------------------------------------------------------------------ 注入
SECTION_ORDER = [
    "revenue_driver", "cost_structure", "biz_mix",
    "ten_year", "rd_series", "customers",
    "order_vis", "valuation", "people", "timeline", "conclusion",
]
TITLE = {
    "revenue_driver": "收入驱动因子", "cost_structure": "成本结构",
    "biz_mix": "业务结构演变", "ten_year": "十年财务序列",
    "rd_series": "研发投入序列", "customers": "客户集中度",
    "order_vis": "订单可见度", "valuation": "估值位置",
    "people": "人事与利益",
    "timeline": "历史时间线", "conclusion": "观察结论",
}
MARK_RE = re.compile(r"<!-- AUTO:DEPTH:(\w+):START -->.*?<!-- AUTO:DEPTH:\1:END -->\n?", re.S)


def wrap(key: str, body: str) -> str:
    return f"<!-- AUTO:DEPTH:{key}:START -->\n{body}\n<!-- AUTO:DEPTH:{key}:END -->\n"


def has_heading(text: str, title: str) -> bool:
    return re.search(rf"^##\s*{re.escape(title)}\b", text, re.M) is not None


def build_blocks(code: str) -> tuple[list[tuple[str, str]], dict[str, bool]]:
    """返回 ([(key, 区块)], {key: 是否实填})。"""
    got: dict[str, tuple[str, str, bool]] = {}
    for fn in (sec_revenue_driver, sec_cost_structure, sec_biz_mix,
               sec_ten_year, sec_rd, sec_customers,
               sec_order_vis, sec_valuation, sec_people,
               sec_timeline, sec_conclusion):
        key, body, filled = fn(code)
        got[key] = (key, body, filled)
    blocks = [(k, wrap(k, got[k][1] + "\n")) for k in SECTION_ORDER if k in got]
    flags = {k: got[k][2] for k in got}
    return blocks, flags


def inject(code: str, dry: bool = False) -> dict:
    page = next(iter(sorted(ASSETS.glob(f"{code}-*.md"))), None)
    if page is None:
        return {"code": code, "status": "skip", "why": "无标的页"}

    text = page.read_text(encoding="utf-8")
    blocks, flags = build_blocks(code)

    # 「缺则补」类：骨架页本来就有这几节（无标记，保留不动）；
    # 手写深页（歌尔/比亚迪/宁德）可能缺其中某节，这里按标题存在性判断后补。
    body_only = MARK_RE.sub("", text)
    extra = []
    for key, title, gen in (
        ("ma_stage", "均线与市场阶段", lambda c: _bap_block("block_ma_stage", c)),
        ("quarters", "季度序列", lambda c: _bap_block("block_quarters", c)),
        ("sector", "赛道归属", sec_sector),
    ):
        if has_heading(body_only, title):
            continue
        body = gen(code)
        if body:
            extra.append(wrap(key, body + "\n"))
            flags[key] = True

    new = MARK_RE.sub("", text)
    # 去掉替换后可能留下的连续空行（只在标记区位置）
    new = re.sub(r"\n{4,}", "\n\n\n", new)

    # 人工已写同名节 → 丢弃脚本这一份，不留残影。
    # 深页（歌尔/水晶/万华/航发动力）的「订单可见度（可量化代理）」是逐份年报核过的，
    # 比脚本生成的投影表深得多；两份并存会让读者看到两张口径不同的表，也会让审计
    # 把「有 ⏳ 的那一份」当成整节待填。
    body_only_new = MARK_RE.sub("", new)
    kept = []
    for key, block in blocks:
        if has_heading(body_only_new, TITLE[key]):
            flags[key] = None          # 不计入实填/待填统计（人工节自己算）
            continue
        kept.append(block)
    blocks = kept

    payload = "\n".join(extra + blocks)
    anchor = re.search(r"^## 判断与验证锚点\s*$", new, re.M)
    if anchor is None:
        anchor = re.search(r"^## 关联\s*$", new, re.M)
    if anchor is None:
        return {"code": code, "status": "skip", "why": "找不到插入锚点"}

    out = new[:anchor.start()] + payload + "\n" + new[anchor.start():]
    out = re.sub(r"\n{4,}", "\n\n\n", out)

    filled = sum(1 for v in flags.values() if v is True)
    changed = out != text
    if not dry and changed:
        page.write_text(out, encoding="utf-8")
    return {"code": code, "status": "ok" if changed else "same",
            "filled": filled,
            "pending": sum(1 for v in flags.values() if v is False),
            "page": page.name}


def _bap_block(fn_name: str, code: str) -> str:
    """复用 build_asset_pages 的区块生成器，保证与其余页格式完全一致。

    注意：该脚本曾因 f-string 内嵌反斜杠在 3.9 下编译失败（PEP 701 需 3.12+），
    已修。定时任务用 /usr/bin/python3（3.9.6），任何新写的 f-string 都要避开反斜杠。
    """
    p = ROOT / "scripts" / "build_asset_pages.py"
    try:
        spec = importlib.util.spec_from_file_location("_bap", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return getattr(mod, fn_name)(code)
    except Exception as e:                      # noqa: BLE001
        print(f"  ⚠️ {fn_name} 生成失败（{type(e).__name__}: {e}），跳过", file=sys.stderr)
        return ""


def load_universe_row(code: str) -> dict:
    for r in _csv(META / "universe" / "universe.csv"):
        if r.get("code") == code:
            return r
    return {}


def _dw(text: str) -> int:
    """显示宽度。中文占 2 格 —— 直接 len() 补齐会让分位条起点错位。"""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - _dw(text))


def _pct_bar(pct, width: int = 24) -> str:
    """分位条：0–100 映射成 width 格，当前位置打 o。

    只用 ASCII，不用块字符 —— 同一段文字要进 Obsidian、终端和 diff，
    块字符在非等宽字体下宽度不一致，条形会散。
    """
    if pct is None:
        return ""
    k = int(round(max(0.0, min(100.0, pct)) / 100 * (width - 1)))
    return "|" + "-" * k + "o" + "-" * (width - 1 - k) + "|"


def _tag_of(pct) -> str:
    """七档分位标签。不用 band.json 自带的 tag（只有 <20% 一档，太粗）。"""
    if pct is None:
        return DASH
    if pct <= 10:
        return "极低位"
    if pct <= 25:
        return "低位"
    if pct <= 45:
        return "中低位"
    if pct <= 55:
        return "中位"
    if pct <= 75:
        return "中高位"
    if pct <= 90:
        return "高位"
    return "极高位"


def _ctp_tag(v) -> str:
    """净现比读数分档。经验阈值，非会计准则。"""
    if v is None:
        return DASH
    if v >= 1.2:
        return "现金充沛"
    if v >= 0.9:
        return "健康"
    if v >= 0.7:
        return "偏弱"
    return "警示（利润未转现金）"


def _band_rows(code: str) -> list[dict]:
    """估值日频序列，按日期升序。所有分位都从这一份算，不混用 json 的现成值 ——
    同一张表里四个指标必须同源同窗，否则 PE 用 json、市值用 csv 会算出不可比的数。"""
    rows = _csv(META / "valuation" / f"{code}-band.csv")
    return sorted((r for r in rows if (r.get("date") or "") and num(r.get("close"))),
                  key=lambda r: r["date"])


def _win_rows(rows: list[dict], asof: str, years: float) -> list[dict]:
    try:
        cut = (datetime.strptime(asof, "%Y-%m-%d")
               - timedelta(days=int(round(365.25 * years)))).strftime("%Y-%m-%d")
    except ValueError:
        return []
    return [r for r in rows if r["date"] >= cut]


def _pct_in(rows: list[dict], key: str, cur) -> float | None:
    """窗口内分位：不高于当前值的交易日占比。"""
    if cur is None:
        return None
    vals = [num(r.get(key)) for r in rows]
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return sum(1 for v in vals if v <= cur) / len(vals) * 100


def _ttm_pair(code: str):
    """(营收 TTM, 经营现金流 TTM)，亿元。算不出返回 (None, None)。

    TTM = 本期累计 + 上年全年 − 上年同期累计。直接用最新年报会把 2025 年的
    营收配到 2026 年 11 月的市值上，PS 会系统性偏低（分母滞后近两年）。
    """
    q = [r for r in _csv(META / "quarters" / f"{code}-cumulative.csv")
         if r.get("report_date")]
    if not q:
        return (None, None)
    q.sort(key=lambda r: r["report_date"])
    latest = q[-1]
    rd = latest["report_date"]
    if rd[5:] == "12-31":
        return (num(latest.get("revenue_yi")), num(latest.get("ocf_yi")))
    prev_year = str(int(rd[:4]) - 1)
    same = next((r for r in q if r["report_date"] == prev_year + rd[4:]), None)
    full = next((r for r in _csv(META / "financials" / "annual.csv")
                 if r.get("code") == code and r.get("year") == prev_year), None)
    if same is None or full is None:
        return (num(latest.get("revenue_yi")), num(latest.get("ocf_yi")))
    out = []
    for k in ("revenue_yi", "ocf_yi"):
        a, b, c = num(latest.get(k)), num(same.get(k)), num(full.get(k))
        out.append(a + c - b if None not in (a, b, c) else a)
    return (out[0], out[1])


def sec_valuation(code: str) -> tuple[str, str, bool]:
    """估值位置：先把「这次估值变动是怎么来的」拆开，再给分位刻度。

    为什么不能只给分位：一个「PE 4% 分位」既可能是股价腰斩（便宜是真的），
    也可能是盈利暴增把分母做大（生意变好，但未必便宜）。同一个数字两种相反
    含义，不说清归因，分位就没法用来判断。所以第一块永远是拆解，分位表在它之后。

    与 M8「估值位置」维度的分工：维度层把这里压成 0–100 的「便宜度」用于池内
    横比（排名要单一标量），本节保留原始分位与归因（决策要刻度与因果）。
    """
    bj = _json(META / "valuation" / f"{code}-band.json")
    rows = _band_rows(code)
    if not rows:
        return ("valuation", NOTICE(
            "估值位置", "`04-meta/valuation/{code}-band.csv` 缺失或为空，无日频序列", ), False)

    asof = bj.get("as_of") or rows[-1]["date"]
    close = num(bj.get("close")) or num(rows[-1].get("close"))
    mv = num(rows[-1].get("total_mv_yi"))
    pe = num(rows[-1].get("pe_ttm"))
    pb = num(rows[-1].get("pb_mrq"))
    w1, w3, w5 = (_win_rows(rows, asof, n) for n in (1, 3, 5))
    if len(w1) < 30:
        return ("valuation", NOTICE("估值位置", "52 周窗口不足 30 个交易日（次新股），分位不可信"), False)

    L = ["## 估值位置（52 周 / 3 年 / 5 年分位）", "",
         f"> 数据：`04-meta/valuation/{code}-band.csv`（日频估值）+ `-band.json`（as_of）"
         f"｜**{asof}**｜收盘 **{fmt(close)} 元**"
         + (f"｜总市值 **{fmt(mv)} 亿**" if mv else ""),
         "> 口径：分位 = 窗口内「不高于当前值」的交易日占比。四个指标同源同窗，可直接横比。", ""]

    # ---------------------------------------------------------------- 1 归因
    ago = w1[0]
    pe_ago = num(ago.get("pe_ttm"))
    close_ago = num(ago.get("close"))
    eps_now = close / pe if (close and pe) else None
    eps_ago = close_ago / pe_ago if (close_ago and pe_ago) else None
    L += ["### 1. 先拆归因：这次分位变动是股价跌出来的，还是盈利涨出来的", ""]
    if eps_now and eps_ago and pe_ago:
        d_close = (close / close_ago - 1) * 100
        d_eps = (eps_now / eps_ago - 1) * 100
        d_pe = (pe / pe_ago - 1) * 100
        L += ["| 项 | 一年前（" + ago["date"] + "） | 当前（" + asof + "） | 变化 |",
              "|:--|--:|--:|--:|",
              f"| 股价 | {fmt(close_ago)} | {fmt(close)} | **{d_close:+.1f}%** |",
              f"| 隐含 EPS(TTM)＝股价÷PE | {fmt(eps_ago)} | {fmt(eps_now)} | **{d_eps:+.1f}%** |",
              f"| PE(TTM) | {fmt(pe_ago)} | {fmt(pe)} | **{d_pe:+.1f}%** |", ""]
        if d_close < 0 and d_eps >= 0:
            verdict = (f"股价跌 {abs(d_close):.0f}%、盈利反而涨 {d_eps:.0f}%，PE 因此从 "
                       f"{fmt(pe_ago)} 降到 {fmt(pe)}（{d_pe:+.0f}%）。"
                       "**这是「跌出来的便宜」，而且分母没坏** —— "
                       "低分位的含金量高，剩下要确认的是股价为何被压（赛道杀估值 / 单季不及预期 / 流动性）。")
        elif d_close < 0 and d_eps < 0:
            # 盈利降 → 分母缩小 → PE 必然升。这里若照抄「PE 降」会得出
            # 「PE 降 154%」这种反向结论（航发控制真实是 47→120，PE 涨 154%）。
            faster = "盈利跌得比股价快" if abs(d_eps) > abs(d_close) else "股价跌得比盈利快"
            verdict = (f"股价跌 {abs(d_close):.0f}%、盈利降 {abs(d_eps):.0f}%，"
                       f"{faster}，PE 反而从 {fmt(pe_ago)} 升到 {fmt(pe)}（{d_pe:+.0f}%）。"
                       "**这是「越跌越贵」**：价格在跌，估值却在涨，因为分母塌得更快。"
                       "这种票 PE 分位不能当安全边际看，要改看 PB 与「盈利何时止跌」。")
        elif d_close >= 0 and d_pe < 0:
            verdict = (f"股价涨 {d_close:.0f}%，但盈利涨得更快（{d_eps:+.0f}%），PE 反而降到 "
                       f"{abs(d_pe):.0f}%。**这是最健康的低分位** —— 上涨由盈利驱动，估值被摊薄。")
        elif d_pe >= 0:
            verdict = (f"股价涨 {d_close:.0f}%、盈利 {d_eps:+.0f}%，PE 涨 {d_pe:.0f}%。"
                       "估值扩张在发生，要看扩张是否有盈利兑现支撑，否则是纯情绪。")
        else:
            verdict = f"股价 {d_close:+.0f}%、盈利 {d_eps:+.0f}%，PE {d_pe:+.0f}%。"
        L += [f"> {verdict}", ""]
    else:
        if pe is None and pe_ago is None:
            why = ("**本期与一年前都是亏损**，PE 无意义（分母为负），"
                   "归因拆解不适用。亏损股的估值位置请看 PB 与 PS，以及第 4 块净现比是否转正。")
        elif pe is not None and pe_ago is None:
            why = (f"**一年前亏损、本期已微利**（PE {fmt(pe)}），"
                   "PE 从「无意义」变成「很高」，分位跨了盈亏分界，不可比。"
                   "判断改善要看利润能否延续，而不是看 PE 分位。")
        elif pe is None:
            why = (f"**本期转亏**（一年前 PE {fmt(pe_ago)}），PE 分位失效。"
                   "此时 PB 分位与现金流比 PE 更能说明问题。")
        else:
            why = f"一年前 PE 为 {fmt(pe_ago)}，数据异常，无法拆解。"
        L += [f"> {why}", ""]

    # ---------------------------------------------------------------- 2 分位
    L += ["### 2. 四把尺子的位置（同源同窗）", "",
          "| 指标 | 当前 | 52 周分位 | 3 年分位 | 5 年分位 | 读数 |",
          "|:--|--:|--:|--:|--:|:--|"]
    marks = (("PE(TTM)", "pe_ttm", pe), ("PB(MRQ)", "pb_mrq", pb),
             ("总市值", "total_mv_yi", mv), ("股价", "close", close))
    qs: dict[str, tuple] = {}
    for label, key, cur in marks:
        q1, q3, q5 = (_pct_in(w, key, cur) for w in (w1, w3, w5))
        qs[label] = (q1, q3, q5)
        if cur is None:
            note = "持续亏损，PE 不适用" if label == "PE(TTM)" else "无数据"
            L.append(f"| {label} | {DASH} | {DASH} | {DASH} | {DASH} | {note} |")
            continue
        unit = " 亿" if label == "总市值" else ""
        L.append(f"| {label} | {fmt(cur)}{unit} "
                 f"| **{DASH if q1 is None else f'{q1:.0f}%'}** "
                 f"| {DASH if q3 is None else f'{q3:.0f}%'} "
                 f"| {DASH if q5 is None else f'{q5:.0f}%'} "
                 f"| {_tag_of(q1)} |")
    inner = 23
    scale = _pad("", 8)
    for i, t in enumerate(("0%", "25%", "50%", "75%", "100%")):
        pos = int(round(i / 4 * inner))
        if len(scale) < 8 + pos:
            scale += " " * (8 + pos - len(scale))
        scale += t
    L += ["", "```", scale]
    for label, key, cur in marks:
        q1 = qs[label][0]
        bar = _pct_bar(q1, inner + 2)
        if bar:
            L.append(f"{_pad(label, 8)} {bar} {q1:5.1f}%")
    L += ["```"]

    # 分位内部的分歧，比单个分位数字有用得多
    pe_q1, mv_q1 = qs["PE(TTM)"][0], qs["总市值"][0]
    if pe_q1 is not None and mv_q1 is not None:
        if pe_q1 <= 25 and mv_q1 <= 25:
            L += ["", f"> PE 与总市值**同处低位**（{pe_q1:.0f}% / {mv_q1:.0f}%）→ 市值本身跌下来了，"
                      "PE 低不是纯分母效应，是市场在压这个标的的价格。"]
        elif pe_q1 <= 25 <= mv_q1:
            L += ["", f"> PE 低（{pe_q1:.0f}%）但市值不低（{mv_q1:.0f}%）→ 这是**盈利暴增**把分母做大的典型形态："
                      "生意在变好，但价格没跌，未必是「便宜」，要看增长能否延续。"]
        elif pe_q1 >= 75 >= mv_q1:
            L += ["", f"> PE 高（{pe_q1:.0f}%）而市值低（{mv_q1:.0f}%）→ **盈利在收缩**，"
                      "价格跌得没利润快。这种「跌出来的贵」最需要警惕。"]
    L += [""]

    # ---------------------------------------------------------------- 3 质量匹配
    ann = [r for r in _csv(META / "financials" / "annual.csv") if r.get("code") == code]
    ann = [r for r in ann if num(r.get("net_profit_yi")) is not None]
    rev_ttm, ocf_ttm = _ttm_pair(code)
    ps = mv / rev_ttm if (mv and rev_ttm and rev_ttm > 0) else None
    pcf = mv / ocf_ttm if (mv and ocf_ttm and ocf_ttm > 0) else None
    np_cagr3 = roe3 = None
    if len(ann) >= 4:
        a0, a1 = num(ann[-4].get("net_profit_yi")), num(ann[-1].get("net_profit_yi"))
        if a0 and a1 and a0 > 0 and a1 > 0:
            np_cagr3 = ((a1 / a0) ** (1 / 3) - 1) * 100
    roes = [num(r.get("roe_weighted_pct")) for r in ann[-3:] if num(r.get("roe_weighted_pct")) is not None]
    roe3 = sum(roes) / len(roes) if roes else None
    peg = pe / np_cagr3 if (pe and np_cagr3 and np_cagr3 > 0) else None
    pb_roe = pb / (roe3 / 100) if (pb and roe3 and roe3 > 0) else None

    L += ["### 3. 换个尺子：PS / PCF / PEG / PB–ROE", "",
          "> PE 会被一次性损益和会计口径扭曲；换成收入、现金、增速、净资产四个角度交叉看，"
          "四把尺子指向同一结论时判断才可靠。", "",
          "| 指标 | 当前 | 算法（本股实际数） | 读数 |", "|:--|--:|:--|:--|"]
    if ps:
        tag = "偏低" if ps < 2 else ("中性" if ps < 5 else "偏高")
        L.append(f"| PS(TTM) | **{fmt(ps)}x** | 市值 {fmt(mv, 1)} ÷ 营收 TTM {fmt(rev_ttm, 1)} | {tag}（跨行业不可比，只看自身趋势） |")
    if pcf:
        tag = "健康" if pcf < 15 else ("中性" if pcf < 25 else "偏高")
        L.append(f"| PCF(TTM) | **{fmt(pcf)}x** | 市值 ÷ 经营现金流 TTM {fmt(ocf_ttm, 1)} | {tag}（比 PE 难做假） |")
    if ocf_ttm is not None and ocf_ttm <= 0:
        L.append(f"| PCF(TTM) | {DASH} | 经营现金流 TTM 为负（{fmt(ocf_ttm, 1)} 亿） | 不适用，现金流为负时 PCF 无意义 |")
    # 注释先攒着，等表格行都加完再落 —— 中途插队会把 markdown 表格截断成两截
    tail_notes = []
    if pcf and ocf_ttm and rev_ttm:
        tail_notes.append(
            f"> PCF 与第 4 块净现比会不一致，是正常的：PCF 用 **TTM 现金流**（含最近四个季度），"
            f"净现比用 **年度口径**。本项目 OCF TTM {fmt(ocf_ttm, 1)} 亿，"
            "若明显低于上年全年，说明最近几个季度现金流在恶化 —— PCF 偏高是真实信号，不是算法错。")
    yoy_latest = None
    qrows = [r for r in _csv(META / "quarters" / f"{code}-cumulative.csv") if r.get("np_yoy_pct")]
    if qrows:
        qrows.sort(key=lambda r: r["report_date"])
        yoy_latest = num(qrows[-1].get("np_yoy_pct"))
    if peg is not None:
        tag = "便宜（增速撑得住 PE）" if peg < 1 else ("合理" if peg < 1.5 else "偏贵（PE 跑在增速前面）")
        L.append(f"| PEG | **{fmt(peg)}** | PE {fmt(pe)} ÷ 净利 3 年 CAGR {fmt(np_cagr3, 1)}% | {tag} |")
    elif np_cagr3 is not None and np_cagr3 <= 0:
        L.append(f"| PEG | {DASH} | 净利 3 年 CAGR {fmt(np_cagr3, 1)}%（负增长） | 不适用，负增长算 PEG 会给出假便宜 |")
    if pb_roe:
        tag = "回本期可接受" if pb_roe < 15 else ("回本期偏长" if pb_roe < 25 else "回本期很长")
        L.append(f"| PB–ROE 隐含回本期 | **{fmt(pb_roe, 1)} 年** | PB {fmt(pb)} ÷ ROE 3 年均值 {fmt(roe3, 1)}% | {tag}（ROE 不改善则永远回不了本） |")
    L += ([""] + tail_notes) if tail_notes else []
    if peg is not None and yoy_latest is not None and np_cagr3 and yoy_latest < np_cagr3 * 0.6:
        L += ["", f"> ⚠️ **PEG 用的是历史增速，可能高估便宜程度**：3 年 CAGR {fmt(np_cagr3, 1)}%，"
              f"但最新一期（{qrows[-1].get('report_type') or ''}）净利同比只有 "
              f"{fmt(yoy_latest, 1)}%。增速已明显降档时，PEG 应按降档后的增速重算，"
              "否则会得出「越跌越便宜」的假象。"]
    L += [""]

    # ---------------------------------------------------------------- 4 净现比
    ctp = [r for r in ann if num(r.get("cash_to_profit")) is not None]
    if ctp:
        last5 = ctp[-5:]
        vals = [num(r["cash_to_profit"]) for r in last5]
        avg3 = sum(vals[-3:]) / len(vals[-3:])
        L += ["### 4. 净现比：利润有没有变成现金", "",
              "| 期间 | 净现比 | 读数 |", "|:--|--:|:--|",
              f"| {last5[-1].get('year')} | **{fmt(vals[-1])}** | {_ctp_tag(vals[-1])} |",
              f"| 3 年均值 | {fmt(avg3)} | {_ctp_tag(avg3)} |",
              f"| 5 年区间 | {fmt(min(vals))} – {fmt(max(vals))} | "
              f"{'稳定' if max(vals) - min(vals) < 0.4 else '波动大'} |", "",
              "近 5 年：" + " → ".join(f"{r.get('year')} {fmt(v)}" for r, v in zip(last5, vals))]
        if pe and qs["PE(TTM)"][0] is not None and qs["PE(TTM)"][0] >= 60 and avg3 < 0.8:
            L += ["", f"> ⚠️ PE 处 52 周 {qs['PE(TTM)'][0]:.0f}% 分位（不便宜），而 3 年净现比仅 "
                      f"{fmt(avg3)} —— **贵 + 利润不转现金**同时成立时安全边际最薄。"]
        elif qs["PE(TTM)"][0] is not None and qs["PE(TTM)"][0] <= 40 and avg3 >= 1.0:
            L += ["", f"> PE 处 52 周 {qs['PE(TTM)'][0]:.0f}% 分位（偏低）且 3 年净现比 "
                      f"{fmt(avg3)} ≥ 1 —— **便宜且扎实**，但须确认低分位不是盈利即将下修的前兆。"]
        L += [""]

    # ---------------------------------------------------------------- 5 怎么读
    L += ["### 5. 怎么读这一节", "",
          "- **先看第 1 块**。同一个「PE 4% 分位」，跌出来的和盈利涨出来的含义相反，"
          "不看归因就下结论等于没看。",
          "- **再看第 2 块的分歧**。PE 与市值同向 = 价格在动；PE 低但市值不低 = 盈利在变。"
          "这两个信号指向完全不同的判断。",
          "- **第 3、4 块是交叉校验**。PS/PCF/PEG 任一项与 PE 结论相反时，先信现金流，再信增速，最后信 PE。",
          "",
          "> 分位低 ≠ 便宜：若盈利正在下修，分母缩小会把「便宜的 PE」重新推高。"
          "周期股在盈利顶部时 PE 分位往往极低，那是最贵的时候。",
          ">",
          "> 52 周 / 3 年 / 5 年口径都是**日频估值序列的百分位**（当前值高于过去 N 年多少比例的交易日），"
          "不是「股价在 52 周最高最低之间的位置」。价格区间位置见第 1 块的一年变化。"]
    return ("valuation", "\n".join(L), True)


def sec_sector(code: str) -> str:
    """赛道归属：从 universe.csv 取，不手写 —— 否则改池子后页面不会跟着变。"""
    u = load_universe_row(code)
    if not u:
        return NOTICE("赛道归属", "`universe.csv` 无该标的（未登记则无法判断归属哪条赛道）")
    slug, cn = u.get("sector") or "", u.get("sector_cn") or ""
    tier, role = u.get("tier") or "—", u.get("role") or "—"
    others = (u.get("sectors_all") or "").split("、")
    L = ["## 赛道归属", ""]
    if slug and cn:
        # 赛道页没建就不生成 wikilink —— 断链比没链更糟（lint 会报 error，
        # 阅读时会跳到空页）。off-track（池外补充）本来就不属于 12 赛道，
        # 它没有也不该有专题页。
        target = ROOT / "wiki" / "06-invest" / "06-themes" / (slug + ".md")
        if target.exists():
            L.append(f"- 所属赛道：[[wiki/06-invest/06-themes/{slug}\\|{cn}]]")
        else:
            L.append(f"- 所属赛道：**{cn}**（`06-themes/{slug}.md` 未建，暂不建链）")
    else:
        L.append("- 所属赛道：—（未登记）")
    L.append(f"- 在赛道里的角色：{role}")
    L.append(f"- 标的池登记：`04-meta/universe/universe.csv`（层级 **{tier}**）")
    if len(others) > 1 and any(others):
        L += ["", f"> 跨赛道：{'、'.join(o for o in others if o)} —— "
                  "赛道分散 ≠ 组合分散，真正分散要看收入驱动因子。"]
    return "\n".join(L)


def _ma_stage(code: str) -> str:
    """复用 build_asset_pages.block_ma_stage，保证与其余 21 只格式一致。"""
    p = ROOT / "scripts" / "build_asset_pages.py"
    try:
        spec = importlib.util.spec_from_file_location("_bap", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.block_ma_stage(code)
    except Exception as e:                      # noqa: BLE001
        print(f"  ⚠️ 均线区块生成失败（{type(e).__name__}: {e}），跳过", file=sys.stderr)
        return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    # 位置参数与调度器 per_code 的拼装规则一致（base + [code] + extra）；
    # --code 保留兼容手动调用。两者都没有时跑全部标的页。
    ap.add_argument("code", nargs="?", help="只处理指定代码（位置参数）")
    ap.add_argument("--code", dest="code_opt", help="同上，兼容旧调用")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    one = args.code or args.code_opt
    codes = ([one.zfill(6)] if one else
             sorted(p.name.split("-")[0] for p in ASSETS.glob("[0-9]*.md")))
    if not codes:
        sys.exit(f"未找到标的页：{ASSETS}")

    print(f"{'（dry-run）' if args.dry_run else ''}回填 {len(codes)} 只标的页深度节\n")
    tot_fill = tot_pend = 0
    for code in codes:
        r = inject(code, dry=args.dry_run)
        if r["status"] == "skip":
            print(f"  ⏭ {code} 跳过：{r['why']}")
            continue
        tot_fill += r.get("filled", 0)
        tot_pend += r.get("pending", 0)
        mark = "✓" if r["status"] == "ok" else "="
        print(f"  {mark} {code}  实填 {r['filled']} · 待填 {r['pending']}"
              f"{'' if r['status'] == 'ok' else '（无变化）'}")

    print(f"\n合计：实填 {tot_fill} 节 · 待填 {tot_pend} 节")
    print("下一步：`python3 scripts/audit_depth.py --write` 重算覆盖率")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
