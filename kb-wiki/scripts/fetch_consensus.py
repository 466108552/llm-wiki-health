#!/usr/bin/env python3
"""机构一致预期 + 业绩预告 + 预期修正方向（"预期差"的量化起点）。

为什么要有这支脚本：
  没有预期就没有"预期差"，而预期差才是股价驱动。当前页面只有已实现的财务事实，
  缺"市场原本以为会怎样"。本脚本给出：
    ① 当年 / 未来两年的一致预期 EPS、BVPS、ROE、净利（YEAR_MARK: A=实际, E=预测）
    ② 预期修正方向（当前预测 vs 一个月前预测 EPS_LASTMONTHS → 上修/下修/持平）
    ③ 当年完成度（已实现累计净利 ÷ 当年一致预期净利）—— 判断"后面要不要补"
    ④ 业绩预告原文区间（亏损/预增/预减，含同比幅度）

数据源：
  · 一致预期 / 评级 / 逐家预测：`PC_HSF10/ProfitForecast/PageAjax`
      yctj_list  年度一致预期（YEAR / YEAR_MARK / EPS / EPS_LASTMONTHS / BVPS / ROE / PARENT_NETPROFIT）
      pjtj       综合评级（近1/2/3月：机构数 + 评级）
      jgyc       逐家机构预测（ORG_NAME_ABBR / PUBLISH_DATE / YEAR1..3 / EPS1..3）
  · 业绩预告：datacenter `RPT_PUBLIC_OP_NEWPREDICT`（NOTICE_DATE / PREDICT_FINANCE / 区间 / 同比幅度%）

守 R1：隐含 PE 是"现价 ÷ 预期 EPS"的客观换算，不是目标价；不给合理估值区间、不给买卖建议。
守 R3：每条数值带单位与时点（PUBLISH_DATE / NOTICE_DATE）。

产出（04-meta/consensus/）：
  {code}-consensus.json   预期表 + 修正方向 + 完成度 + 预告
  {code}-forecasts.csv    逐家机构预测明细
  _fetch_manifest.json

用法：
  python3 scripts/fetch_consensus.py
  python3 scripts/fetch_consensus.py 002241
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
OUT_DIR = INV / "04-meta" / "consensus"
FIN = INV / "04-meta" / "financials"
QDIR = INV / "04-meta" / "quarters"
VAL = INV / "04-meta" / "valuation"
CST = timezone(timedelta(hours=8))

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://emweb.securities.eastmoney.com/"}
AJAJX = "https://emweb.securities.eastmoney.com/PC_HSF10/ProfitForecast/PageAjax"
DC = "https://datacenter-web.eastmoney.com/api/data/v1/get"

DEFAULT = {"002241": ("歌尔股份", "SZ"), "300750": ("宁德时代", "SZ"), "002594": ("比亚迪", "SZ")}
REVISION_TOL = 0.5   # 修正幅度低于 0.5% 记"持平"，避免把四舍五入当上修


def _get(url: str, params: dict, timeout: int = 25) -> dict:
    r = requests.get(url, params=params, headers=HDR, timeout=timeout)
    r.raise_for_status()
    return r.json()


def fetch_forecast(code: str, market: str) -> dict:
    return _get(AJAJX, {"code": f"{market}{code}"})


def fetch_preannounce(code: str, size: int = 20) -> list[dict]:
    j = _get(DC, {"reportName": "RPT_PUBLIC_OP_NEWPREDICT", "columns": "ALL",
                  "filter": f'(SECURITY_CODE="{code}")',
                  "pageNumber": 1, "pageSize": size,
                  "sortColumns": "NOTICE_DATE", "sortTypes": -1})
    return (j.get("result") or {}).get("data") or []


def latest_cum_net_profit(code: str) -> dict | None:
    """已实现最新累计归母净利（用于当年完成度）。

    数据源为 04-meta/quarters/{code}-cumulative.csv（单季唯一实现的伴生产物），
    不再读 financials/quarterly.csv —— 那份重复实现已于 2026-11-29 删除。
    """
    p = QDIR / f"{code}-cumulative.csv"
    if not p.exists():
        return None
    with p.open(encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["code"] == code]
    if not rows:
        return None
    r = rows[-1]
    return {"date": r["report_date"], "cum_net_profit_yi": r.get("np_yi"),
            "quarter": f"{r['report_date'][:4]}Q{(int(r['report_date'][5:7]) + 2) // 3}"}


def latest_close(code: str) -> float | None:
    p = VAL / f"{code}-band.json"
    if not p.exists():
        return None
    try:
        return (json.loads(p.read_text(encoding="utf-8")) or {}).get("close")
    except json.JSONDecodeError:
        return None


def _near_tol(v: float, tol: float = REVISION_TOL) -> bool:
    """修正幅度是否贴在阈值附近（此时显示层需更高精度，否则会被读成「规则未生效」）。"""
    return abs(abs(v) - tol) < 0.05


def revision_tag(cur: float | None, prev: float | None) -> dict:
    if cur is None or prev in (None, 0):
        return {"tag": "无历史预测", "delta_pct": None}
    d = (cur - prev) / abs(prev) * 100
    if d > REVISION_TOL:
        tag = "上修"
    elif d < -REVISION_TOL:
        tag = "下修"
    else:
        tag = "持平"
    # 保留 3 位小数：2 位会把 −0.503% 显示成 −0.5%，读者按页面规则「|≤0.5| 记持平」
    # 一算就会与「下修」标签冲突（实测踩过）。3 位可让边界值自证。
    return {"tag": tag, "delta_pct": round(d, 3), "prev_eps": prev}


def build(code: str, market: str, name: str) -> dict:
    fc = fetch_forecast(code, market)
    yctj = fc.get("yctj_list") or []
    pjtj = fc.get("pjtj") or []
    jgyc = fc.get("jgyc") or []
    pre = fetch_preannounce(code)
    close = latest_close(code)
    cum = latest_cum_net_profit(code)

    years = []
    for r in yctj:
        eps = r.get("EPS")
        net = r.get("PARENT_NETPROFIT")
        item = {
            "year": r.get("YEAR"),
            "mark": r.get("YEAR_MARK"),        # A=实际 / E=一致预期
            "eps": round(eps, 4) if isinstance(eps, (int, float)) else None,
            "bvps": round(r["BVPS"], 4) if isinstance(r.get("BVPS"), (int, float)) else None,
            "roe_pct": round(r["ROE"], 2) if isinstance(r.get("ROE"), (int, float)) else None,
            "net_profit_yi": round(net / 1e8, 2) if isinstance(net, (int, float)) else None,
            "implied_pe": (round(close / eps, 2)
                           if close and isinstance(eps, (int, float)) and eps > 0 else None),
            "implied_pb": (round(close / r["BVPS"], 2)
                           if close and isinstance(r.get("BVPS"), (int, float)) and r["BVPS"] > 0 else None),
        }
        item["revision"] = (revision_tag(eps, r.get("EPS_LASTMONTHS"))
                            if r.get("YEAR_MARK") == "E" else {"tag": "实际值", "delta_pct": None})
        years.append(item)

    # 当年完成度：已实现累计净利 ÷ 当年一致预期净利
    cur_year = datetime.now(CST).year
    fcst_now = next((y for y in years if y["year"] == cur_year and y["mark"] == "E"), None)
    progress = None
    if fcst_now and fcst_now["net_profit_yi"] and cum and cum.get("cum_net_profit_yi"):
        done = float(cum["cum_net_profit_yi"])
        progress = {
            "year": cur_year,
            "as_of_report": cum["date"],
            "realized_cum_yi": done,
            "full_year_forecast_yi": fcst_now["net_profit_yi"],
            "completion_pct": round(done / fcst_now["net_profit_yi"] * 100, 1),
            "note": "已实现为年初至今累计，与全年预测同口径比较；季度间不均衡时完成度不代表线性进度",
        }

    rating = [{"window": p.get("DATE_TYPE"),
               "org_count": (round(p["COMPRE_RATING_NUM"], 2)
                             if isinstance(p.get("COMPRE_RATING_NUM"), (int, float)) else None),
               "rating": p.get("COMPRE_RATING")} for p in pjtj]

    # 逐家机构（只保留有预测年度的条目）
    inst = [{"org": r.get("ORG_NAME_ABBR"), "publish_date": (r.get("PUBLISH_DATE") or "")[:10],
             "year1": r.get("YEAR1"), "mark1": r.get("YEAR_MARK1"), "eps1": r.get("EPS1"), "pe1": r.get("PE1"),
             "year2": r.get("YEAR2"), "eps2": r.get("EPS2"),
             "year3": r.get("YEAR3"), "eps3": r.get("EPS3")}
            for r in jgyc if r.get("ORG_NAME_ABBR")]

    warnings = [{
        "notice_date": (r.get("NOTICE_DATE") or "")[:10],
        "report_date": (r.get("REPORT_DATE") or "")[:10],
        "metric": r.get("PREDICT_FINANCE"),
        "amount_lower_yi": round(r["PREDICT_AMT_LOWER"] / 1e8, 2) if isinstance(r.get("PREDICT_AMT_LOWER"), (int, float)) else None,
        "amount_upper_yi": round(r["PREDICT_AMT_UPPER"] / 1e8, 2) if isinstance(r.get("PREDICT_AMT_UPPER"), (int, float)) else None,
        "yoy_lower_pct": r.get("ADD_AMP_LOWER"),
        "yoy_upper_pct": r.get("ADD_AMP_UPPER"),
        "content": (r.get("PREDICT_CONTENT") or "")[:160],
    } for r in pre]

    revised = [y for y in years if y["revision"]["tag"] in ("上修", "下修")]
    return {
        "code": code, "name": name,
        "as_of": datetime.now(CST).isoformat(timespec="seconds"),
        "close_used": close,
        "years": years,
        "rating": rating,
        "progress": progress,
        "revision_summary": {
            "count": len(revised),
            "detail": [{"year": y["year"], **y["revision"]} for y in revised],
            "rule": f"|修正幅度| ≤ {REVISION_TOL}% 记持平（避免四舍五入被读成上修）",
        },
        "forecast_inst_count": len([i for i in inst if i["org"] != "近六月平均"]),
        "warnings": warnings,
        "gates": {
            "no_target_price": "R1：隐含 PE/PB 为现价÷预期值的客观换算，不是目标估值",
            "no_direction": "R5：一致预期是市场看法的记录，不是本库判断",
        },
        "caveats": [
            "一致预期为卖方覆盖机构均值，覆盖家数少的年份代表性弱（见 forecast_inst_count）",
            "隐含 PE 用当前收盘价，价格变动后需重跑",
            "业绩预告区间为公告原文，正式财报可能落在区间外（预告修正/审计调整）",
        ],
        "_inst_rows": inst,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", help="6 位代码，默认三只")
    args = ap.parse_args()
    codes = args.codes or list(DEFAULT)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {"fetch_time": datetime.now(CST).isoformat(timespec="seconds"),
                "apis": {"一致预期": AJAJX, "业绩预告": DC + " RPT_PUBLIC_OP_NEWPREDICT"},
                "files": {}}

    for code in codes:
        name, market = DEFAULT.get(code) or (name_of(code), market_of(code))
        try:
            d = build(code, market, name)
        except Exception as e:
            print(f"[{code}] ❌ {type(e).__name__}: {e}")
            continue
        inst = d.pop("_inst_rows", [])
        (OUT_DIR / f"{code}-consensus.json").write_text(
            json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        if inst:
            with (OUT_DIR / f"{code}-forecasts.csv").open("w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=list(inst[0]))
                w.writeheader(); w.writerows(inst)

        manifest["files"][code] = {"name": name, "years": len(d["years"]),
                                   "warnings": len(d["warnings"]),
                                   "inst": len(inst)}

        print(f"[{code} {name}] 一致预期（收盘 {d['close_used']}）")
        for y in d["years"]:
            rev = y["revision"]
            if rev.get("delta_pct") is None:
                rev_s = f"  {rev['tag']}"
            else:
                v = rev["delta_pct"]
                # 贴近阈值的用 3 位，避免 −0.503% 显示成 −0.5% 与「|≤0.5 记持平」自相矛盾
                rev_s = "  " + rev["tag"] + f" {v:+.{3 if _near_tol(v) else 2}f}%"
            print(f"   {y['year']}{y['mark']}  EPS {y['eps']}  净利 {y['net_profit_yi']} 亿"
                  f"  ROE {y['roe_pct']}%  隐含PE {y['implied_pe']}{rev_s}")
        if d["progress"]:
            p = d["progress"]
            print(f"   当年完成度：{p['realized_cum_yi']} / {p['full_year_forecast_yi']} 亿"
                  f" = {p['completion_pct']}%（{p['as_of_report']} 累计）")
        if d["rating"]:
            r = d["rating"][0]
            print(f"   评级：{r['rating']}（{r['org_count']} 家 / {r['window']}）")
        if d["warnings"]:
            w0 = d["warnings"][0]
            print(f"   最近预告：{w0['notice_date']} {w0['metric']} "
                  f"{w0['amount_lower_yi']}–{w0['amount_upper_yi']} 亿")

    (OUT_DIR / "_fetch_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成 → {OUT_DIR}")


if __name__ == "__main__":
    main()
