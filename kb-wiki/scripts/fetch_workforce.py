#!/usr/bin/env python3
"""用工信号取数（基本面里子第二维）：员工数/营收剪刀差 + 招聘侧待核清单。

与 fetch_financials.py 同源同风格：东方财富 F10 / datacenter-web，仅 requests。
守 R1：只输出用工与产出的客观事实，不给买卖建议；守 R3：每条数值带单位+报告期+来源。

数据分级（关键：不臆造）：
  - 自动可取（一手/接口真值）：员工数 EMP_NUM（F10 CompanySurvey）、营收及同比（CPD 主表）、
    经营现金流（现金流量表）——剪刀差 = 员工数同比 - 营收同比 中的营收侧自动。
  - 待人工核对（脚本不编造）：员工数同比需历史期数（F10 只给当前值，脚本标 manual）；
    "支付给职工现金""研发人员数""应付职工薪酬"不在标准三表接口 → 输出待核占位，须回溯年报附注；
    招聘侧（猎聘/BOSS/51job）有 WAF → 只输出核对 URL 与口径，不自动抓。

产出（落 04-meta/workforce/，AI R/W 可追溯数据层，不碰 05-resources 只读区）：
  - workforce.csv            各标的用工信号（自动值 + 待核占位）
  - hiring-checklist.csv     招聘侧人工核对清单（URL + 口径 + 锚点映射）
  - _fetch_manifest.json     取数时间/接口/字段/分级状态

用法：
  python3 scripts/fetch_workforce.py                 # 默认三只
  python3 scripts/fetch_workforce.py 002241          # 指定标的
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from lib_sec import market as market_of, name_of

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip install requests")

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
OUT_DIR = INV / "04-meta" / "workforce"

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://emweb.securities.eastmoney.com/"}
DC = "https://datacenter-web.eastmoney.com/api/data/v1/get"
F10 = "https://emweb.securities.eastmoney.com/PC_HSF10/CompanySurvey/PageAjax"
CST = timezone(timedelta(hours=8))

DEFAULT = {
    "002241": ("歌尔股份", "SZ", "SRC-20261129-LB-001"),
    "300750": ("宁德时代", "SZ", "SRC-20261129-GE-001"),
    "002594": ("比亚迪", "SZ", "SRC-20261028-002"),
}

# 招聘侧：仅输出核对入口，不自动抓（WAF 风控）
HIRING_SOURCES = {
    "002241": {"name": "猎聘·歌尔股份", "url": "https://www.liepin.com/company/885718/",
               "metric": "在招职位总数 + 前40岗结构（载板/封装/海外产能/HR岗占比）",
               "manual": True, "reason": "BOSS/51job 有 WAF，猎聘需人工复核快照"},
}


def _get(url, params=None, timeout=20):
    r = requests.get(url, params=params, headers=HDR, timeout=timeout)
    r.raise_for_status()
    return r.json()


def num(v):
    return v if isinstance(v, (int, float)) else None


def fetch_employee_count(code: str, market: str) -> dict:
    """F10 CompanySurvey 的 EMP_NUM（当前员工数，一手接口值）。"""
    try:
        d = _get(F10, {"code": f"{market}{code}"})
        rows = d.get("jbzl") or []
        if not rows:
            return {"value": None, "status": "接口空", "field": "EMP_NUM"}
        row = rows[0]
        return {
            "value": num(row.get("EMP_NUM")),
            "as_of": "F10 当前（报告期随公司披露更新）",
            "status": "自动(一手接口)" if row.get("EMP_NUM") else "字段缺失",
            "field": "EMP_NUM",
            "org_name": row.get("ORG_NAME"),
        }
    except Exception as e:
        return {"value": None, "status": f"取数失败:{type(e).__name__}", "field": "EMP_NUM"}


def fetch_revenue(code: str, market: str) -> dict:
    """CPD 主表：营收（元）+ 同比（YSTZ 已是百分数，不再 ×100）。"""
    try:
        secucode = f"{code}.{ 'SZ' if market == 'SZ' else 'SH'}"
        d = _get(DC, {
            "reportName": "RPT_LICO_FN_CPD", "columns": "ALL",
            "filter": f'(SECUCODE="{secucode}")',
            "pageNumber": 1, "pageSize": 1,
            "sortColumns": "REPORTDATE", "sortTypes": -1,
        })
        data = (d.get("result") or {}).get("data") or []
        if not data:
            return {"revenue_yi": None, "yoy_pct": None, "status": "接口空"}
        r = data[0]
        rev = num(r.get("TOTAL_OPERATE_INCOME"))
        yoy = num(r.get("YSTZ"))  # 接口已返回百分数，如 -2.21 = -2.21%
        return {
            "revenue_yi": round(rev / 1e8, 2) if rev is not None else None,
            "yoy_pct": round(yoy, 2) if yoy is not None else None,
            "report_date": (r.get("REPORTDATE") or "")[:10],
            "status": "自动(一手接口)",
        }
    except Exception as e:
        return {"revenue_yi": None, "yoy_pct": None, "status": f"取数失败:{type(e).__name__}"}


def build_row(code: str) -> dict:
    name, market, src = DEFAULT.get(code) or (name_of(code), market_of(code), "未登记")
    emp = fetch_employee_count(code, market)
    rev = fetch_revenue(code, market)
    # 剪刀差需要员工同比，F10 只给当前值 → 历史值标人工，不臆造
    scissors = None
    status = "待人工核（员工数同比需历史期）"
    if emp["value"] is not None and rev["yoy_pct"] is not None:
        status = "营收侧自动/员工同比待人工"
    return {
        "code": code, "name": name,
        "employee_num": emp["value"], "employee_as_of": emp.get("as_of", ""),
        "employee_status": emp["status"],
        "revenue_yi": rev["revenue_yi"], "revenue_yoy_pct": rev["yoy_pct"],
        "revenue_report_date": rev.get("report_date", ""), "revenue_status": rev["status"],
        "workforce_scissors_pct": scissors,
        "comp_paid_cash_yi": "",      # 不在标准三表接口 → 待回溯年报附注
        "comp_per_head_wan": "",      # 依赖 comp_paid_cash → 待核
        "rd_staff_num": "",           # 待回溯年报"员工构成"
        "scissors_status": status,
        "source_id": src,
        "compliance": "R1无买卖建议 / R3数值带单位+报告期 / 待核项不臆造",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", help="6 位代码，默认 002241/300750/002594")
    args = ap.parse_args()

    codes = args.codes or list(DEFAULT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(CST).isoformat(timespec="seconds")

    rows = [build_row(c) for c in codes]
    for r in rows:
        print(f"[{r['code']} {r['name']}] 员工数={r['employee_num']}({r['employee_status']}) "
              f"营收={r['revenue_yi']}亿({r['revenue_yoy_pct']}%) "
              f"剪刀差={r['scissors_status']}")

    # 合流写盘：主键 code。首版直接 open("w") 整表覆盖 —— 跑 1 只就把其余标的的行冲掉，
    # 表现为「workforce.csv 长期只有 1 只」，看着像没采，实际是采完被覆盖。
    path = OUT_DIR / "workforce.csv"
    old_rows: list[dict] = []
    if path.exists():
        try:
            with path.open(encoding="utf-8-sig") as f:
                old_rows = list(csv.DictReader(f))
        except Exception:                                     # noqa: BLE001
            old_rows = []
    new_keys = {r["code"] for r in rows}
    kept = [r for r in old_rows if r.get("code") not in new_keys]
    merged = kept + [{k: ("" if v is None else v) for k, v in r.items()} for r in rows]
    keys = list(dict.fromkeys(k for r in merged for k in r))
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader(); w.writerows(merged)
    print(f"workforce.csv: {len(merged)} 行（本次 {len(rows)}，保留旧 {len(kept)}）")

    # 招聘侧人工核对清单
    with (OUT_DIR / "hiring-checklist.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["code", "source_name", "url", "metric", "manual", "reason", "anchor_id"])
        w.writeheader()
        for code, hs in HIRING_SOURCES.items():
            for anchor in ("hiring_mix", "hr_self_expansion"):
                w.writerow({"code": code, "source_name": hs["name"], "url": hs["url"],
                            "metric": hs["metric"], "manual": hs["manual"],
                            "reason": hs["reason"], "anchor_id": anchor})
        if not HIRING_SOURCES:
            pass

    manifest = {
        "fetch_time": now, "codes": codes,
        "apis": {"员工数": f"{F10} → jbzl.EMP_NUM", "营收/同比": "RPT_LICO_FN_CPD → TOTAL_OPERATE_INCOME/YSTZ"},
        "grading": {
            "自动(一手接口)": ["employee_num", "revenue_yi", "revenue_yoy_pct"],
            "待人工(不臆造)": ["employee 历史同比", "comp_paid_cash_yi", "comp_per_head_wan",
                              "rd_staff_num", "招聘侧全部指标"],
        },
        "warnings": [
            "YSTZ 接口已返回百分数，禁止再 ×100（+16.72% 错误即源于此，正确为 +0.17%）",
            "F10 EMP_NUM 仅当前值，无历史序列 → 员工同比与剪刀差须人工补齐",
            "支付给职工现金/研发人员数不在标准三表接口 → 必须回溯年报附注，不得估算",
            "招聘侧 BOSS/51job 有 WAF，仅输出核对入口，不自动抓取",
        ],
        "outputs": ["workforce.csv", "hiring-checklist.csv"],
        "compliance": "R1/R3 守；落 04-meta（AI R/W），不碰 05-resources 只读区",
    }
    (OUT_DIR / "_fetch_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成 → {OUT_DIR}")


if __name__ == "__main__":
    main()
