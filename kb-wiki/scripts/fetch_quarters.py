#!/usr/bin/env python3
"""季度序列取数：累计口径 + 单季差分 + 现金流三项 + 资产负债表关键项。

为什么需要这个脚本（真实痛点）：
  04-meta/financials/statements.csv 只有「最新一期」累计数，而累计口径会掩盖单季节奏
  —— 消费电子 Q4 是旺季、Q1 是淡季，9M 累计的「营收 +0.17%、毛利率 +0.49pct」
  看不出是「逐季改善」还是「Q3 单季独好」。判断拐点必须拆单季。

同时取三项关键数据（此前完全缺失）：
  1) 现金流三项拆开 — 经营/投资/筹资。只有 OCF 一个数时，无法区分
     「备货占用」（存货增）与「应收恶化」与「扩产资本开支」
  2) 资产负债表关键项 — 存货/应收/合同负债/在建工程/商誉/有息负债
     · 合同负债 = 订单前瞻（预收款），与存货增速对比可判「备货有无订单支撑」
     · 有息负债 + 财务费用 = 判断利息是否在侵蚀利润
  3) 单季差分 — Q1=Q1，Q2=H1-Q1，Q3=9M-H1，Q4=FY-9M
     单季毛利率 = (本期累计毛利额 - 上期累计毛利额) / 单季营收

数据源：东方财富 datacenter-web（F10 三表），仅 requests。
守 R1：只输出财务事实与比率，不给目标价、不构成买卖建议。

产出（04-meta/quarters/，AI R/W 可追溯数据层，不碰 05-resources 只读区）：
  - {code}-cumulative.csv    累计口径（每期一行，含资产负债与现金流三项）
  - {code}-single-quarter.csv 单季差分（每季一行）
  - {code}-quarters.json     摘要（最新期、单季趋势、订单/存货/负债联动判读素材）
  - _fetch_manifest.json     取数时间/接口/口径

用法：
  python3 scripts/fetch_quarters.py 002241
  python3 scripts/fetch_quarters.py 002241 --periods 24 --page <md>
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from lib_sec import name_of

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip install requests")

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
OUT_DIR = INV / "04-meta" / "quarters"

DC = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}
CST = timezone(timedelta(hours=8))

KNOWN = {"002241": "歌尔股份", "300750": "宁德时代", "002594": "比亚迪"}


def secucode(code: str) -> str:
    if code.startswith(("60", "68", "ticker")):
        return f"{code}.SH"
    if code.startswith(("4", "8", "9")):
        return f"{code}.BJ"
    return f"{code}.SZ"


def _get(report: str, sec: str, size: int, sort_col: str) -> list[dict]:
    params = {
        "reportName": report, "columns": "ALL",
        "filter": f'(SECUCODE="{sec}")',
        "pageNumber": 1, "pageSize": size,
        "sortColumns": sort_col, "sortTypes": -1,
        "source": "WEB", "client": "WEB",
    }
    try:
        r = requests.get(DC, params=params, headers=HDR, timeout=25).json()
    except Exception as e:  # 网络失败不静默
        print(f"  ⚠️ {report} 请求失败：{e}", file=sys.stderr)
        return []
    return (r.get("result") or {}).get("data") or []


def num(v):
    return v if isinstance(v, (int, float)) else None


def yi(v, nd=2):
    return round(v / 1e8, nd) if isinstance(v, (int, float)) else None


def load(code: str, periods: int) -> tuple[list[dict], list[dict], list[dict], list[dict], list[dict]]:
    sec = secucode(code)
    cpd = _get("RPT_LICO_FN_CPD", sec, periods, "REPORTDATE")
    bal = _get("RPT_F10_FINANCE_GBALANCE", sec, periods, "REPORT_DATE")
    cf = _get("RPT_F10_FINANCE_GCASHFLOW", sec, periods, "REPORT_DATE")
    inc = _get("RPT_F10_FINANCE_GINCOME", sec, periods, "REPORT_DATE")
    # MAINFINADATA 是**独立口径的第二来源**：提供累计扣非净利（CPD 只有扣非每股收益）
    # 与官方单季同比（DJD_*_YOY），用来交叉校验本脚本的差分结果。
    mf = _get("RPT_F10_FINANCE_MAINFINADATA", sec, periods, "REPORT_DATE")
    print(f"  拉取：CPD {len(cpd)} 期 / 资产负债 {len(bal)} 期 / 现金流 {len(cf)} 期"
          f" / 利润表 {len(inc)} 期 / 主要指标 {len(mf)} 期")
    return cpd, bal, cf, inc, mf


def build(code: str, cpd: list[dict], bal: list[dict], cf: list[dict],
          inc: list[dict], mf: list[dict] | None = None) -> tuple[list[dict], list[dict]]:
    bmap = {(x.get("REPORT_DATE") or "")[:10]: x for x in bal}
    cmap = {(x.get("REPORT_DATE") or "")[:10]: x for x in cf}
    imap = {(x.get("REPORT_DATE") or "")[:10]: x for x in inc}
    mmap = {(x.get("REPORT_DATE") or "")[:10]: x for x in (mf or [])}
    rows = []
    rawmap: dict[str, dict] = {}   # 元为单位、未舍入，专供单季差分与同比计算
    for r in sorted(cpd, key=lambda x: x.get("REPORTDATE") or ""):
        d = (r.get("REPORTDATE") or "")[:10]
        if not d:
            continue
        b, c, ic = bmap.get(d, {}), cmap.get(d, {}), imap.get(d, {})
        m = mmap.get(d, {})
        rev = num(r.get("TOTAL_OPERATE_INCOME"))
        npm = num(r.get("PARENT_NETPROFIT"))
        gm = num(r.get("XSMLL"))
        ocf = num(c.get("NETCASH_OPERATE"))

        short_loan = num(b.get("SHORT_LOAN")) or 0
        cur_1y = num(b.get("NONCURRENT_LIAB_1YEAR")) or 0
        long_loan = num(b.get("LONG_LOAN")) or 0
        bond = num(b.get("BOND_PAYABLE")) or 0
        short_bond = num(b.get("SHORT_BOND_PAYABLE")) or 0
        int_debt = short_loan + cur_1y + long_loan + bond + short_bond
        lease = num(b.get("LEASE_LIAB"))
        cash = num(b.get("MONETARYFUNDS"))
        ta, tl = num(b.get("TOTAL_ASSETS")), num(b.get("TOTAL_LIABILITIES"))

        # 累计毛利额（用于单季差分）
        gp = rev * gm / 100 if (rev is not None and gm is not None) else None

        # 汇兑及其他（残差）：财务费用 = 利息费用 − 利息收入 + 汇兑损益 + 手续费等
        # 接口的 EXCHANGE_INCOME 字段恒为 None（实测三只 0/12 期有值，已废弃），
        # 故只能用「财务费用 − 利息费用 + 利息收入」反算，读作「汇兑损益 + 手续费净额」。
        fe_v = num(ic.get("FINANCE_EXPENSE"))
        ie_v = num(ic.get("FE_INTEREST_EXPENSE"))
        ii_v = num(ic.get("FE_INTEREST_INCOME"))
        fx_res = (fe_v - ie_v + ii_v) if None not in (fe_v, ie_v, ii_v) else None

        # 差分与同比必须在「元」精度上算：先用 亿 四舍五入再相除，
        # 会把 40% 的同比误差放大到 0.1~0.2pct（实测曾因此与官方口径出现 22 处假不一致）。
        rawmap[d] = {
            "revenue": rev, "gp": gp, "np": npm,
            "deduct": num(m.get("KCFJCXSYJLR")),
            "ocf": ocf, "icf": num(c.get("NETCASH_INVEST")), "fcf": num(c.get("NETCASH_FINANCE")),
            "fe": fe_v, "ie": ie_v, "fx": fx_res,
        }

        rows.append({
            "code": code,
            "report_date": d,
            "report_type": r.get("DATATYPE") or "",
            # —— 利润表（累计口径）——
            "revenue_yi": yi(rev),
            "revenue_yoy_pct": round(num(r.get("YSTZ")), 4) if num(r.get("YSTZ")) is not None else None,
            "np_yi": yi(npm),
            "np_yoy_pct": round(num(r.get("SJLTZ")), 4) if num(r.get("SJLTZ")) is not None else None,
            # 扣非净利（累计）：来自 MAINFINADATA，CPD 只给扣非每股收益
            "deduct_np_yi": yi(num(m.get("KCFJCXSYJLR"))),
            "deduct_np_yoy_pct": round(num(m.get("KCFJCXSYJLR_YOY")), 4) if num(m.get("KCFJCXSYJLR_YOY")) is not None else None,
            "gross_margin_pct": round(gm, 4) if gm is not None else None,
            "gross_profit_yi": yi(gp),
            "roe_pct": num(r.get("WEIGHTAVG_ROE")),
            # 财务费用三件套（累计）：判断利息是否在吃掉利润
            "finance_expense_yi": yi(fe_v),
            "finance_expense_yoy_pct": round(num(ic.get("FINANCE_EXPENSE_YOY")), 2) if num(ic.get("FINANCE_EXPENSE_YOY")) is not None else None,
            "interest_expense_yi": yi(ie_v),
            "interest_expense_yoy_pct": round(num(ic.get("FE_INTEREST_EXPENSE_YOY")), 2) if num(ic.get("FE_INTEREST_EXPENSE_YOY")) is not None else None,
            "interest_income_yi": yi(ii_v),
            "interest_income_yoy_pct": round(num(ic.get("FE_INTEREST_INCOME_YOY")), 2) if num(ic.get("FE_INTEREST_INCOME_YOY")) is not None else None,
            "fx_and_fee_yi": yi(fx_res),
            # —— 现金流三项（累计）——
            "ocf_yi": yi(ocf),
            "icf_yi": yi(num(c.get("NETCASH_INVEST"))),
            "fcf_yi": yi(num(c.get("NETCASH_FINANCE"))),
            "capex_pay_yi": yi(num(c.get("CONSTRUCT_LONG_ASSET"))),
            "staff_cash_yi": yi(num(c.get("PAY_STAFF_CASH"))),
            # —— 资产负债表 ——
            "inventory_yi": yi(num(b.get("INVENTORY"))),
            "inventory_yoy_pct": round(num(b.get("INVENTORY_YOY")), 2) if num(b.get("INVENTORY_YOY")) is not None else None,
            "receivable_yi": yi(num(b.get("ACCOUNTS_RECE"))),
            "receivable_yoy_pct": round(num(b.get("ACCOUNTS_RECE_YOY")), 2) if num(b.get("ACCOUNTS_RECE_YOY")) is not None else None,
            "contract_liab_yi": yi(num(b.get("CONTRACT_LIAB"))),
            "contract_liab_yoy_pct": round(num(b.get("CONTRACT_LIAB_YOY")), 2) if num(b.get("CONTRACT_LIAB_YOY")) is not None else None,
            "cip_yi": yi(num(b.get("CIP"))),
            "cip_yoy_pct": round(num(b.get("CIP_YOY")), 2) if num(b.get("CIP_YOY")) is not None else None,
            "goodwill_yi": yi(num(b.get("GOODWILL"))),
            "monetary_yi": yi(cash),
            "lease_liab_yi": yi(lease),
            "interest_debt_yi": yi(int_debt),
            "interest_debt_with_lease_yi": yi(int_debt + lease) if lease is not None else None,
            "net_debt_yi": yi(int_debt - cash) if cash is not None else None,
            "total_assets_yi": yi(ta),
            "total_liab_yi": yi(tl),
            "debt_ratio_pct": round(tl / ta * 100, 2) if (ta and tl) else None,
            # —— 官方单季同比（独立口径，仅用于交叉校验，不参与计算）——
            "official_djd_toi_yoy": round(num(m.get("DJD_TOI_YOY")), 2) if num(m.get("DJD_TOI_YOY")) is not None else None,
            "official_djd_dpnp_yoy": round(num(m.get("DJD_DPNP_YOY")), 2) if num(m.get("DJD_DPNP_YOY")) is not None else None,
            "official_djd_deduct_yoy": round(num(m.get("DJD_DEDUCTDPNP_YOY")), 2) if num(m.get("DJD_DEDUCTDPNP_YOY")) is not None else None,
        })

    # —— 单季差分：Q1=Q1，Q2=H1-Q1，Q3=9M-H1，Q4=FY-9M ——
    acc = {r["report_date"]: r for r in rows}
    sq = []
    sq_raw: dict[str, dict] = {}   # 单季原始值（元），供同比计算
    for r in rows:
        d = r["report_date"]
        mmdd = d[5:]
        if mmdd == "03-31":
            prev_d = None
            label = f"{d[:4]}Q1"
        elif mmdd == "06-30":
            prev_d, label = f"{d[:4]}-03-31", f"{d[:4]}Q2"
        elif mmdd == "09-30":
            prev_d, label = f"{d[:4]}-06-30", f"{d[:4]}Q3"
        elif mmdd == "12-31":
            prev_d, label = f"{d[:4]}-09-30", f"{d[:4]}Q4"
        else:
            continue
        if prev_d is not None and prev_d not in rawmap:
            continue   # 缺上期基期：无法差分，整季不出行（不猜）

        cur_raw = rawmap[d]
        prev_raw = rawmap.get(prev_d) if prev_d else None

        def dif_raw(key):
            """返回单季原始值（元）。Q1 即累计；其余 = 本期累计 − 上期累计。"""
            cur = cur_raw.get(key)
            if cur is None:
                return None
            if prev_raw is None:
                return cur                       # Q1
            pv = prev_raw.get(key)
            return None if pv is None else cur - pv

        def to_yi(v, nd=2):
            return None if v is None else round(v / 1e8, nd)

        rev_r = dif_raw("revenue")
        gp_r = dif_raw("gp")
        np_r = dif_raw("np")
        ded_r = dif_raw("deduct")
        gm_s = round(gp_r / rev_r * 100, 2) if (rev_r and gp_r is not None and rev_r != 0) else None

        ly_label = f"{int(d[:4]) - 1}Q{label[-1]}"
        ly_raw = sq_raw.get(ly_label)

        def yoy(cur, key):
            if cur is None or not ly_raw:
                return None
            base = ly_raw.get(key)
            if not base:
                return None
            # 基期为亏损时，分母必须取绝对值：否则「亏损 → 盈利」会被算成负增长，
            # 符号整反（实测 2023Q4 歌尔净利转正，差分给出 -109.37%，官方为 +109.37%）。
            return round((cur - base) / abs(base) * 100, 2)

        sq_raw[label] = {"revenue": rev_r, "np": np_r, "deduct": ded_r}

        sq.append({
            "code": code, "quarter": label, "report_date": d,
            "revenue_yi": to_yi(rev_r),
            "revenue_yoy_pct": yoy(rev_r, "revenue"),
            "np_yi": to_yi(np_r),
            "np_yoy_pct": yoy(np_r, "np"),
            "deduct_np_yi": to_yi(ded_r),
            "deduct_yoy_pct": yoy(ded_r, "deduct"),
            "gross_profit_yi": to_yi(gp_r),
            "gross_margin_pct": gm_s,
            "ocf_yi": to_yi(dif_raw("ocf")),
            "icf_yi": to_yi(dif_raw("icf")),
            "fcf_yi": to_yi(dif_raw("fcf")),
            "finance_expense_yi": to_yi(dif_raw("fe")),
            "interest_expense_yi": to_yi(dif_raw("ie")),
            "fx_and_fee_yi": to_yi(dif_raw("fx")),
            # 官方单季同比（独立口径），供 cross_check 比对
            "official_djd_toi_yoy": r.get("official_djd_toi_yoy"),
            "official_djd_dpnp_yoy": r.get("official_djd_dpnp_yoy"),
            "official_djd_deduct_yoy": r.get("official_djd_deduct_yoy"),
        })
    return rows, sq


def cross_check(code: str, sq: list[dict]) -> dict:
    """用「官方单季同比」校验本脚本的差分结果。

    为什么这个校验有意义：本脚本的单季值由累计数相减得出（自实现差分），
    而东财 MAINFINADATA 的 DJD_*_YOY 是**平台按单季口径直接给出的同比**（独立实现）。
    两条路径互相独立，若一致则说明差分链没写错；若不一致必须停下查。

    （旧实现是拿另一份自己写的季度 CSV 互校——同源同错，校验意义弱，已废弃。）
    """
    pairs = [
        ("revenue_yoy_pct", "official_djd_toi_yoy", "单季营收同比", 0.05),
        ("np_yoy_pct", "official_djd_dpnp_yoy", "单季净利同比", 0.05),
        ("deduct_yoy_pct", "official_djd_deduct_yoy", "单季扣非同比", 0.05),
    ]
    diffs, compared, skipped = [], 0, []
    for x in sq:
        for mine_key, off_key, label, tol in pairs:
            a, b = x.get(mine_key), x.get(off_key)
            if a is None or b is None:
                skipped.append(f"{x['quarter']} {label}")
                continue
            compared += 1
            if abs(a - b) > tol:
                diffs.append(f"{x['quarter']} {label}: 差分 {a} vs 官方 {b}")
    return {
        "status": "ok" if (compared and not diffs) else ("diff" if diffs else "skip"),
        "compared_fields": compared,
        "diff_count": len(diffs),
        "diffs": diffs[:8],
        "skipped": skipped[:6],
        "note": "本脚本「累计相减」差分 vs 东财 DJD_*_YOY「官方单季口径」，两条独立实现互校，容差 0.05",
    }


def summarize(code: str, name: str, rows: list[dict], sq: list[dict]) -> dict:
    latest = rows[-1] if rows else {}
    last4 = sq[-4:]

    # —— 订单 vs 存货：不能只看同比增速 ——
    # 同比增速的基数效应会骗人（合同负债 +50.98% 看着比存货 +37.96% 好，
    # 但合同负债基数只 31.89 亿，绝对增量 16 亿；存货基数 162.74 亿，绝对增量 62 亿）。
    # 故主判据用「绝对增量比」，辅以「存货/合同负债 比值趋势」与单季合同负债增量。
    acc = {r["report_date"]: r for r in rows}
    year = int((latest.get("report_date") or "2026")[:4])
    ystart = acc.get(f"{year - 1}-12-31") or acc.get(f"{year}-03-31")
    inv_now, cl_now = latest.get("inventory_yi"), latest.get("contract_liab_yi")
    inv_ys, cl_ys = (ystart or {}).get("inventory_yi"), (ystart or {}).get("contract_liab_yi")
    inv_delta = round(inv_now - inv_ys, 2) if (inv_now is not None and inv_ys is not None) else None
    cl_delta = round(cl_now - cl_ys, 2) if (cl_now is not None and cl_ys is not None) else None
    ratio_now = round(inv_now / cl_now, 2) if (inv_now and cl_now) else None
    ratio_ys = round(inv_ys / cl_ys, 2) if (inv_ys and cl_ys) else None

    # 单季合同负债增量（最近一季是否在改善）
    cl_sq_delta = None
    if len(rows) >= 2:
        a, b = rows[-1].get("contract_liab_yi"), rows[-2].get("contract_liab_yi")
        if a is not None and b is not None:
            cl_sq_delta = round(a - b, 2)

    if inv_delta is None or cl_delta is None:
        verdict = "缺年初基数，无法判读"
    elif cl_delta <= 0:
        verdict = f"订单前瞻转弱（合同负债较年初 {cl_delta} 亿），存货增 {inv_delta} 亿无订单支撑 → 积压风险"
    elif cl_delta >= inv_delta:
        verdict = f"订单支撑充分（合同负债较年初 +{cl_delta} 亿 ≥ 存货 +{inv_delta} 亿）"
    else:
        cover = round(cl_delta / inv_delta * 100, 1)
        trend = ""
        if ratio_now and ratio_ys:
            trend = f"；存货/合同负债 由 {ratio_ys} 升至 {ratio_now}" if ratio_now > ratio_ys else f"；存货/合同负债 由 {ratio_ys} 降至 {ratio_now}（改善）"
        verdict = (f"备货快于订单（存货较年初 +{inv_delta} 亿，合同负债仅 +{cl_delta} 亿，"
                   f"订单仅覆盖备货的 {cover}%）{trend}")
        if cl_sq_delta is not None:
            verdict += f"；最近一季合同负债单季 +{cl_sq_delta} 亿" if cl_sq_delta > 0 else f"；最近一季合同负债单季 {cl_sq_delta} 亿"

    # 单季毛利率方向：Q4 是季节性低毛利季（集中结算降价返利），跨 Q4 比较会得出假趋势
    gms = [(x["quarter"], x["gross_margin_pct"]) for x in last4 if x["gross_margin_pct"] is not None]
    if len(gms) >= 2:
        base, cur = gms[0], gms[-1]
        trend = "上行" if cur[1] > base[1] else ("下行" if cur[1] < base[1] else "持平")
        tail = (f"；基期 {base[0]} 属季节性低毛利季（Q4 集中结算降价返利），"
                f"跨 Q4 比较会得出假趋势，趋势应以同季对比为准") if base[0].endswith("Q4") else ""
        gm_note = f"近 {len(gms)} 季毛利率 {base[1]:.2f}% → {cur[1]:.2f}%（{trend}）{tail}"
    else:
        gm_note = "单季毛利率不足两期，无法判断方向"

    # 三项现金流联动：只有 OCF 一个数时看不出「靠什么撑」
    o_, i_, f_ = latest.get("ocf_yi"), latest.get("icf_yi"), latest.get("fcf_yi")
    if None not in (o_, i_, f_):
        if o_ < 0 and i_ < 0 and f_ > 0:
            cash_pat = (f"经营 {o_:.2f} 亿 + 投资 {i_:.2f} 亿均为净流出，靠筹资 +{f_:.2f} 亿补足 "
                        f"→ 举债同时维持扩产与备货，不是内生现金支撑")
        elif o_ > 0 and i_ < 0:
            cash_pat = f"经营 +{o_:.2f} 亿为正、投资 {i_:.2f} 亿净流出 → 内生现金覆盖投资，结构健康"
        else:
            cash_pat = f"经营 {o_:.2f} 亿 / 投资 {i_:.2f} 亿 / 筹资 {f_:.2f} 亿"
    else:
        cash_pat = "现金流三项不全，无法判读"

    # —— 利润桥：毛利端 vs 财务费用端，找出「不增利」的真因 ——
    fe, fe_yoy = latest.get("finance_expense_yi"), latest.get("finance_expense_yoy_pct")
    ie, ie_yoy = latest.get("interest_expense_yi"), latest.get("interest_expense_yoy_pct")
    gm_now = latest.get("gross_margin_pct")
    # 去年同期毛利率（同月日、上一年）
    d_latest = latest.get("report_date") or ""
    ly = acc.get(f"{int(d_latest[:4]) - 1}{d_latest[4:]}") if d_latest else None
    gm_prev = (ly or {}).get("gross_margin_pct")
    gm_delta = round(gm_now - gm_prev, 2) if (gm_now is not None and gm_prev is not None) else None
    fe_delta = None
    if fe is not None and fe_yoy is not None:
        base = fe / (1 + fe_yoy / 100) if fe_yoy > -100 else None
        if base:
            fe_delta = round(fe - base, 2)
    np_yi, np_yoy = latest.get("np_yi"), latest.get("np_yoy_pct")
    implied = None
    if np_yi and np_yoy is not None and fe_delta:
        base_np = np_yi / (1 + np_yoy / 100) if np_yoy > -100 else None
        if base_np:
            implied = round((np_yi + fe_delta) / base_np * 100 - 100, 1)

    profit_bridge = {
        "gross_margin_pct": gm_now, "gross_margin_delta_pct_point": gm_delta,
        "finance_expense_yi": fe, "finance_expense_yoy_pct": fe_yoy,
        "finance_expense_delta_yi": fe_delta,
        "interest_expense_yi": ie, "interest_expense_yoy_pct": ie_yoy,
        "interest_income_yi": latest.get("interest_income_yi"),
        "interest_income_yoy_pct": latest.get("interest_income_yoy_pct"),
        "np_yi": np_yi, "np_yoy_pct": np_yoy,
        "implied_np_yoy_if_fe_flat_pct": implied,
        "note": ("毛利端改善但财务费用暴增 → 利润被利息吃掉。"
                 f"若财务费用与去年持平（少花 {fe_delta} 亿），净利增幅粗算约 +{implied}%（假设其他项不变，非精确预测）")
                if (gm_delta and gm_delta > 0 and fe_delta and fe_delta > 0 and implied) else
                "毛利端与费用端未出现明显反向，无需拆解",
    }

    return {
        "code": code, "name": name,
        "cashflow_pattern": cash_pat,
        "profit_bridge": profit_bridge,
        "as_of": latest.get("report_date"),
        "latest": {
            "report_type": latest.get("report_type"),
            "revenue_yi": latest.get("revenue_yi"),
            "revenue_yoy_pct": latest.get("revenue_yoy_pct"),
            "np_yi": latest.get("np_yi"),
            "np_yoy_pct": latest.get("np_yoy_pct"),
            "deduct_np_yi": latest.get("deduct_np_yi"),
            "deduct_np_yoy_pct": latest.get("deduct_np_yoy_pct"),
            "gross_margin_pct": latest.get("gross_margin_pct"),
            "ocf_yi": latest.get("ocf_yi"),
            "icf_yi": latest.get("icf_yi"),
            "fcf_yi": latest.get("fcf_yi"),
            "inventory_yi": latest.get("inventory_yi"),
            "contract_liab_yi": latest.get("contract_liab_yi"),
            "lease_liab_yi": latest.get("lease_liab_yi"),
            "interest_debt_yi": latest.get("interest_debt_yi"),
            "interest_debt_with_lease_yi": latest.get("interest_debt_with_lease_yi"),
            "net_debt_yi": latest.get("net_debt_yi"),
            "fx_and_fee_yi": latest.get("fx_and_fee_yi"),
            "debt_ratio_pct": latest.get("debt_ratio_pct"),
        },
        "order_vs_inventory": {
            "contract_liab_yoy_pct": latest.get("contract_liab_yoy_pct"),
            "inventory_yoy_pct": latest.get("inventory_yoy_pct"),
            "inventory_delta_vs_yearstart_yi": inv_delta,
            "contract_liab_delta_vs_yearstart_yi": cl_delta,
            "contract_liab_single_q_delta_yi": cl_sq_delta,
            "inventory_over_contract_liab": ratio_now,
            "inventory_over_contract_liab_yearstart": ratio_ys,
            "verdict": verdict,
        },
        "single_quarter_trend": {
            "quarters": [x["quarter"] for x in last4],
            "revenue_yi": [x["revenue_yi"] for x in last4],
            "revenue_yoy_pct": [x["revenue_yoy_pct"] for x in last4],
            "np_yoy_pct": [x["np_yoy_pct"] for x in last4],
            "deduct_np_yi": [x["deduct_np_yi"] for x in last4],
            "deduct_yoy_pct": [x["deduct_yoy_pct"] for x in last4],
            "gross_margin_pct": [x["gross_margin_pct"] for x in last4],
            "ocf_yi": [x["ocf_yi"] for x in last4],
            "note": gm_note,
        },
        "caveats": [
            "单季由累计差分得出（Q2=H1-Q1 等），若某期缺报则该季整季不出行，不补齐",
            "单季同比基期为亏损时按 |基期| 作分母，与东财官方 DJD 口径一致",
            "单季毛利率 = (本期累计毛利额 − 上期累计毛利额) / 单季营收，毛利额由 累计营收×累计毛利率 反算，为近似值",
            "汇兑及其他 = 财务费用 − 利息费用 + 利息收入（残差），含手续费净额，非纯汇兑损益；"
            "接口 EXCHANGE_INCOME 字段实测恒为 None（三只 0/12 期有值，已废弃）",
            "存货结构（原材料/在产品/库存商品/发出商品）接口不提供，只能读年报附注，本脚本无此数据",
            "所有数值为财务报表口径，未经审计口径调整（年报审计、季报未审）",
        ],
    }


def write_csv(path: Path, rows: list[dict]):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def pct_s(v, plus: bool = True) -> str:
    """同比百分数格式化：0.1672 → +0.17%（接口值已是百分数，不再缩放）"""
    if v is None:
        return "—"
    return f"{v:+.2f}%" if plus else f"{v:.2f}%"


def md_block(code: str, name: str, summary: dict, sq: list[dict]) -> str:
    lt = summary["latest"]
    oi = summary["order_vs_inventory"]
    lines = [
        f"### 最新一期（{lt['report_type']} · {summary['as_of']}）",
        "",
        "| 指标 | 数值 | 口径 |",
        "|------|------|------|",
        f"| 营业总收入（累计） | {lt['revenue_yi']} 亿元 | 同比 {pct_s(lt['revenue_yoy_pct'])} |",
        f"| 归母净利润（累计） | {lt['np_yi']} 亿元 | 同比 {pct_s(lt['np_yoy_pct'])} |",
        f"| 扣非净利润（累计） | {lt.get('deduct_np_yi')} 亿元 | 同比 {pct_s(lt.get('deduct_np_yoy_pct'))}（剔除非经常性损益，看主业） |",
        f"| 毛利率（累计） | {lt['gross_margin_pct']:.2f}% | 销售毛利率 |",
        f"| 经营现金流净额 | {lt['ocf_yi']:.2f} 亿元 | 累计 |",
        f"| 投资现金流净额 | {lt['icf_yi']:.2f} 亿元 | 累计（负=净流出） |",
        f"| 筹资现金流净额 | {lt['fcf_yi']:.2f} 亿元 | 累计 |",
        f"| 存货 | {lt['inventory_yi']} 亿元 | 同比 {oi['inventory_yoy_pct']}%，较年初 {oi['inventory_delta_vs_yearstart_yi']:+} 亿 |",
        f"| 合同负债 | {lt['contract_liab_yi']} 亿元 | 同比 {oi['contract_liab_yoy_pct']}%，较年初 {oi['contract_liab_delta_vs_yearstart_yi']:+} 亿（订单前瞻） |",
        f"| 有息负债 | {lt['interest_debt_yi']} 亿元 | 短借+一年内到期+长借+债券（**不含租赁负债**） |",
        f"| 有息负债（含租赁） | {lt.get('interest_debt_with_lease_yi')} 亿元 | 上式 + 租赁负债 {lt.get('lease_liab_yi')} 亿（本库唯一口径） |",
        f"| 净有息负债 | {lt['net_debt_yi']} 亿元 | 有息负债 − 货币资金 |",
        f"| 资产负债率 | {lt['debt_ratio_pct']}% | 总负债/总资产 |",
        f"| 存货/合同负债 | {oi['inventory_over_contract_liab']} | 年初 {oi['inventory_over_contract_liab_yearstart']}（越低=备货越有订单支撑） |",
        "",
        "**利润被谁吃掉（累计口径拆解）**",
        "",
        "| 项目 | 本期 | 同比 | 对净利的含义 |",
        "|------|------|------|-------------|",
    ]
    pb = summary.get("profit_bridge") or {}
    if pb.get("gross_margin_pct") is not None:
        lines.append(f"| 销售毛利率 | {pb['gross_margin_pct']:.2f}% | {pb['gross_margin_delta_pct_point']:+.2f} pct | "
                     f"{'毛利端改善' if (pb['gross_margin_delta_pct_point'] or 0) > 0 else '毛利端恶化'} |")
    if pb.get("finance_expense_yi") is not None:
        lines.append(f"| 财务费用 | {pb['finance_expense_yi']:.2f} 亿元 | {pct_s(pb['finance_expense_yoy_pct'])}"
                     f"（多花 {pb['finance_expense_delta_yi']} 亿） | "
                     f"{'侵蚀利润' if (pb['finance_expense_delta_yi'] or 0) > 0 else '减轻负担'} |")
    if pb.get("interest_expense_yi") is not None:
        lines.append(f"| 其中：利息费用 | {pb['interest_expense_yi']:.2f} 亿元 | {pct_s(pb['interest_expense_yoy_pct'])} | 有息负债上升的直接代价 |")
    if pb.get("interest_income_yi") is not None:
        lines.append(f"| 其中：利息收入 | {pb['interest_income_yi']:.2f} 亿元 | {pct_s(pb['interest_income_yoy_pct'])} | 存款减少/被备货占用 |")
    if lt.get("fx_and_fee_yi") is not None:
        lines.append(f"| 汇兑及其他（残差） | {lt['fx_and_fee_yi']:.2f} 亿元 | 累计 | 财务费用−利息费用+利息收入，含手续费；海外收入占比高时汇兑是主要扰动 |")
    lines.append(f"| 归母净利润 | {pb.get('np_yi')} 亿元 | {pct_s(pb.get('np_yoy_pct'))} | 结果 |")
    lines += [
        "",
        f"> **{pb.get('note', '')}**",
        "",
        f"> **现金流三项联动**：{summary['cashflow_pattern']}",
        "",
        f"> **订单 vs 存货**：{oi['verdict']}",
        "",
        "### 近 4 个单季（差分口径）",
        "",
        "| 季度 | 营收(亿) | 单季同比 | 毛利率 | 扣非同比 | 经营现金流(亿) |",
        "|------|---------|---------|--------|---------|---------------|",
    ]
    for x in sq[-4:]:
        ry = pct_s(x["revenue_yoy_pct"])
        gm = f"{x['gross_margin_pct']:.2f}%" if x["gross_margin_pct"] is not None else "—"
        oc = f"{x['ocf_yi']:.2f}" if x["ocf_yi"] is not None else "—"
        dy = pct_s(x.get("deduct_yoy_pct"))
        lines.append(f"| {x['quarter']} | {x['revenue_yi']} | {ry} | {gm} | {dy} | {oc} |")
    lines += [
        "",
        f"> {summary['single_quarter_trend']['note']}。单季由累计差分得出（Q4=年报−三季报），"
        "单季毛利率为近似值（毛利额由累计营收×累计毛利率反算）。",
        f"> 差分结果已与东财官方单季口径（DJD_*_YOY）交叉校验：{summary.get('cross_check', {}).get('compared_fields', 0)} 项比对、"
        f"{summary.get('cross_check', {}).get('diff_count', '—')} 项差异。",
        "> 数据源：东方财富 F10 三表 + 主要指标，脚本 `scripts/fetch_quarters.py` 可复现。只记录事实，不构成买卖建议（R1）。",
    ]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code", nargs="?", default="002241")
    ap.add_argument("--periods", type=int, default=24, help="拉取期数（默认 24 期≈6 年）")
    ap.add_argument("--page", help="把表格写入该 md 页面的 QUARTERS 标记区")
    args = ap.parse_args()

    code = args.code
    name = KNOWN.get(code) or name_of(code)
    print(f"[{code} {name}] 季度序列取数")
    cpd, bal, cf, inc, mf = load(code, args.periods)
    if not cpd:
        sys.exit("  ❌ 未取到季报数据，检查代码或网络")

    rows, sq = build(code, cpd, bal, cf, inc, mf)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    write_csv(OUT_DIR / f"{code}-cumulative.csv", rows)
    write_csv(OUT_DIR / f"{code}-single-quarter.csv", sq)

    summary = summarize(code, name, rows, sq)
    summary["cross_check"] = cross_check(code, sq)
    summary["fetch_time"] = datetime.now(CST).isoformat(timespec="seconds")
    summary["source"] = "东方财富 datacenter-web F10 三表"
    (OUT_DIR / f"{code}-quarters.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

    man = OUT_DIR / "_fetch_manifest.json"
    meta = json.loads(man.read_text(encoding="utf-8")) if man.exists() else {}
    meta[code] = {
        "name": name, "periods": len(rows), "quarters": len(sq),
        "fetch_time": summary["fetch_time"],
        "interfaces": ["RPT_LICO_FN_CPD", "RPT_F10_FINANCE_GBALANCE",
                       "RPT_F10_FINANCE_GCASHFLOW", "RPT_F10_FINANCE_GINCOME",
                       "RPT_F10_FINANCE_MAINFINADATA"],
        "caveat": "季报未审计；单季为累计差分近似",
    }
    man.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    lt = summary["latest"]
    print(f"  最新 {lt['report_type']}：营收 {lt['revenue_yi']} 亿（{lt['revenue_yoy_pct']}%）"
          f" / 净利 {lt['np_yi']} 亿（{lt['np_yoy_pct']}%）")
    print(f"  单季已差分 {len(sq)} 季 → {sq[-1]['quarter']} 营收 {sq[-1]['revenue_yi']} 亿")
    print(f"  订单 vs 存货：{summary['order_vs_inventory']['verdict']}")
    cc = summary["cross_check"]
    if cc.get("status") == "ok":
        print(f"  ✅ 交叉校验：差分单季同比 vs 东财官方 DJD 口径，比对 {cc['compared_fields']} 项，0 差异")
    elif cc.get("status") == "diff":
        print(f"  ⚠️ 交叉校验不一致 {cc['diff_count']} 项：{cc['diffs'][:3]}")
    else:
        print(f"  ℹ️ 交叉校验跳过：{cc.get('note')}")
    if summary.get("profit_bridge", {}).get("implied_np_yoy_if_fe_flat_pct"):
        pb = summary["profit_bridge"]
        print(f"  利润桥：毛利率 {pb['gross_margin_delta_pct_point']:+.2f}pct，"
              f"财务费用 +{pb['finance_expense_delta_yi']} 亿（{pb['finance_expense_yoy_pct']}%）"
              f" → 若利息不增净利约 +{pb['implied_np_yoy_if_fe_flat_pct']}%")
    print(f"  → {OUT_DIR / (code + '-cumulative.csv')}")

    if args.page:
        p = Path(args.page)
        t = p.read_text(encoding="utf-8")
        # 页面已有 FUNDAMENTAL_PACE 区块时拒绝再插 QUARTERS：同一页两套单季表 = 读者必踩的口径歧义。
        # 页面展示统一走 build_quarterly_view.py（它引用 quarters/ 产物并附带存货结构/分部/预期/分位）。
        if "<!-- FUNDAMENTAL_PACE:BEGIN" in t and "<!-- QUARTERS:BEGIN" not in t:
            print(f"  ⏭️ {p} 已有 FUNDAMENTAL_PACE 区块，跳过 QUARTERS 插入"
                  f"（页面展示请用 build_quarterly_view.py，避免两套单季表并存）")
            return
        blk = (f"<!-- QUARTERS:BEGIN 由 scripts/fetch_quarters.py 生成，勿手改 -->\n"
               f"{md_block(code, name, summary, sq)}"
               f"<!-- QUARTERS:END -->")
        if "<!-- QUARTERS:BEGIN" in t and "<!-- QUARTERS:END -->" in t:
            i = t.index("<!-- QUARTERS:BEGIN")
            j = t.index("<!-- QUARTERS:END -->") + len("<!-- QUARTERS:END -->")
            t = t[:i] + blk + t[j:]
        else:
            t = t.rstrip() + "\n\n" + blk + "\n"
        p.write_text(t, encoding="utf-8")
        print(f"  已写入 {p}")


if __name__ == "__main__":
    main()
