#!/usr/bin/env python3
"""人事资本行为取数（基本面里子第一维）：分红/解禁自动 + 增减持/回购/激励待核清单。

与 fetch_financials.py / fetch_workforce.py 同源同风格：东方财富 datacenter-web，仅 requests。
守 R1：只输出资本行为客观事实，不给买卖建议；守 R3：每条数值带单位+公告期+来源。

数据分级（关键：不臆造）：
  - 自动可取（一手接口，filter 已验证生效）：
      分红明细  RPT_SHAREBONUS_DET（每期方案/含税金额/股权登记日/除权日）
      限售解禁  RPT_LIFT_STAGE（解禁日/股数/占比/类型；接口排序异常 → 脚本内排序）
  - 接口探测失败 → 输出待人工核对清单（不编造数值）：
      高管增减持  datacenter-web 全部候选报表名均不存在（RPT_ACCEPTOR_HOLDERTRADE_NEW 等 14 个已试），
                  核对入口：data.eastmoney.com/executive/gdzjc.html + 巨潮公告检索
      回购        RPTA_WEB_BUYBACK 存在但 filter 被忽略（返回全市场数据，不能用于定位单只标的）
                  核对入口：巨潮资讯公告检索（知识库已有 SRC-20260410-001 公告一手源）
      股权激励    RPT_F10_EH_EQUITY 实为限售解禁类数据（IS_FREE_WINDOW 等），非激励计划
                  核对入口：F10「股权激励」页 + 年报「激励计划执行情况」

产出（落 04-meta/insider/，AI R/W 可追溯数据层，不碰 05-resources 只读区）：
  - insider.csv          各标的资本行为自动值（分红/解禁）+ 待核占位
  - manual-checklist.csv 增减持/回购/激励人工核对清单（URL + 口径 + 锚点映射）
  - _fetch_manifest.json 取数时间/接口/字段/分级状态

用法：
  python3 scripts/fetch_insider.py                 # 默认三只
  python3 scripts/fetch_insider.py 002241          # 指定标的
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
OUT_DIR = INV / "04-meta" / "insider"

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}
DC = "https://datacenter-web.eastmoney.com/api/data/v1/get"
CST = timezone(timedelta(hours=8))

DEFAULT = {
    "002241": ("歌尔股份", "SRC-20260410-001"),
    "300750": ("宁德时代", "SRC-20261129-TH-001"),
    "002594": ("比亚迪", "SRC-20261106-001"),
}

# 待人工核对清单：接口取不到 → 给核对入口与口径，绝不编造
MANUAL_CHECKS = {
    "高管增减持": {
        "url": "https://data.eastmoney.com/executive/gdzjc.html",
        "metric": "董监高/实控人买卖日期·方向·股数·价格·变动后持股",
        "reason": "datacenter-web 14 个候选报表名均不存在；网页接口需抓包",
        "anchor_id": "insider_intent",
        "fallback": "巨潮资讯公告检索 static.cninfo.com.cn（增减持/变动公告）",
    },
    "回购": {
        "url": "https://static.cninfo.com.cn/",
        "metric": "回购方案（金额区间/价格上限）→ 实施进展 → 完成公告",
        "reason": "RPTA_WEB_BUYBACK 存在但 filter 被忽略（返回全市场），无法定位单只标的",
        "anchor_id": "insider_intent",
        "fallback": "知识库公告一手源（如歌尔 SRC-20260410-001）",
    },
    "股权激励": {
        "url": "https://emweb.securities.eastmoney.com/PC_HSF10/ShareholderResearch/Index?type=web&code=SZ{code}",
        "metric": "激励计划草案/授予/归属/注销各期要素",
        "reason": "RPT_F10_EH_EQUITY 实为限售解禁类数据，非激励计划",
        "anchor_id": "insider_intent",
        "fallback": "年报「股权激励」章节",
    },
}


def _get(url, params=None, timeout=20):
    r = requests.get(url, params=params, headers=HDR, timeout=timeout)
    r.raise_for_status()
    return r.json()


def num(v):
    return v if isinstance(v, (int, float)) else None


def fetch_dividends(code: str, limit=5) -> dict:
    """分红明细：每期方案摘要（含税每10股派息/转增，股权登记日/除权日）。"""
    try:
        d = _get(DC, {
            "reportName": "RPT_SHAREBONUS_DET", "columns": "ALL",
            "filter": f'(SECURITY_CODE="{code}")',
            "pageNumber": 1, "pageSize": limit,
            "sortColumns": "PLAN_NOTICE_DATE", "sortTypes": -1,
        })
        rows = (d.get("result") or {}).get("data") or []
        out = []
        for r in rows:
            if (r.get("SECURITY_CODE") or "") != code:  # 双保险：确认 filter 生效
                continue
            out.append({
                "plan_notice_date": (r.get("PLAN_NOTICE_DATE") or "")[:10],
                "impl_profile": r.get("IMPL_PLAN_PROFILE"),  # 如 "10派1.50元(含税…)"
                "pretax_bonus_rmb": num(r.get("PRETAX_BONUS_RMB")),
                "report_date": (r.get("REPORT_DATE") or "")[:10],
            })
        return {"rows": out, "status": "自动(一手接口)" if out else "接口空"}
    except Exception as e:
        return {"rows": [], "status": f"取数失败:{type(e).__name__}"}


def fetch_lifts(code: str, limit=50) -> dict:
    """限售解禁：接口排序异常 → 取后脚本内按解禁日倒排，只留未来+最近。"""
    try:
        d = _get(DC, {
            "reportName": "RPT_LIFT_STAGE", "columns": "ALL",
            "filter": f'(SECURITY_CODE="{code}")',
            "pageNumber": 1, "pageSize": limit,
        })
        rows = (d.get("result") or {}).get("data") or []
        rows = [r for r in rows if (r.get("SECURITY_CODE") or "") == code]
        rows.sort(key=lambda r: r.get("FREE_DATE") or "", reverse=True)
        out = [{
            "free_date": (r.get("FREE_DATE") or "")[:10],
            "free_shares_wan": num(r.get("FREE_SHARES")),
            "free_ratio_pct": round(num(r.get("FREE_RATIO")) * 100, 2) if num(r.get("FREE_RATIO")) else None,
            "type": r.get("FREE_SHARES_TYPE"),
        } for r in rows[:5]]
        return {"rows": out, "status": "自动(一手接口)" if out else "接口空"}
    except Exception as e:
        return {"rows": [], "status": f"取数失败:{type(e).__name__}"}


def build_row(code: str) -> dict:
    name, src = DEFAULT.get(code) or (name_of(code), "未登记")
    div = fetch_dividends(code)
    lift = fetch_lifts(code)
    divs = "; ".join(f"{r['plan_notice_date']} {r['impl_profile']}" for r in div["rows"][:3])
    lifts = "; ".join(f"{r['free_date']} 解禁{r['free_shares_wan']}万股({r['free_ratio_pct']}%)" for r in lift["rows"][:3])
    return {
        "code": code, "name": name,
        "dividends_recent": divs or "", "dividends_status": div["status"],
        "lift_recent": lifts or "", "lift_status": lift["status"],
        "exec_trade": "",      # 高管增减持：接口不可用 → 待人工
        "buyback": "",         # 回购：filter 失效 → 待人工
        "equity_incentive": "",  # 激励计划：接口缺失 → 待人工
        "manual_status": "增减持/回购/激励待人工核对（见 manual-checklist.csv）",
        "source_id": src,
        "compliance": "R1无买卖建议 / R3数值带单位+公告期 / 待核项不臆造",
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
        print(f"[{r['code']} {r['name']}]")
        print(f"  分红: {r['dividends_recent'] or '—'} ({r['dividends_status']})")
        print(f"  解禁: {r['lift_recent'] or '—'} ({r['lift_status']})")
        print(f"  待人工: {r['manual_status']}")

    # 合流写盘：主键 code。首版直接 open("w") 整表覆盖 —— 跑 2 只就把另外 19 只的行冲掉，
    # 表现为「insider.csv 一直只有 3 只」，看起来像没采，实际是采完被覆盖。
    path = OUT_DIR / "insider.csv"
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
    print(f"insider.csv: {len(merged)} 行（本次 {len(rows)}，保留旧 {len(kept)}）")

    # 人工核对清单同样按 (code, check) 合流，否则补一只标的就丢别只的待办
    chk_path = OUT_DIR / "manual-checklist.csv"
    chk_old: list[dict] = []
    if chk_path.exists():
        try:
            with chk_path.open(encoding="utf-8-sig") as f:
                chk_old = list(csv.DictReader(f))
        except Exception:                                     # noqa: BLE001
            chk_old = []
    chk_new = {(code, check) for code in codes for check in MANUAL_CHECKS}
    chk_kept = [r for r in chk_old if (r.get("code"), r.get("check")) not in chk_new]
    with chk_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["code", "check", "url", "metric", "reason", "anchor_id", "fallback"])
        w.writeheader()
        w.writerows(chk_kept)
        for code in codes:
            for check, cfg in MANUAL_CHECKS.items():
                w.writerow({"code": code, "check": check,
                            "url": cfg["url"].replace("{code}", code),
                            "metric": cfg["metric"], "reason": cfg["reason"],
                            "anchor_id": cfg["anchor_id"], "fallback": cfg["fallback"]})
    print(f"manual-checklist.csv: 保留旧 {len(chk_kept)} 行 + 本次 {len(chk_new)} 行")

    manifest = {
        "fetch_time": now, "codes": codes,
        "apis": {
            "分红明细": "RPT_SHAREBONUS_DET → IMPL_PLAN_PROFILE/PRETAX_BONUS_RMB/PLAN_NOTICE_DATE（filter 已验证生效，脚本内双保险复核 SECURITY_CODE）",
            "限售解禁": "RPT_LIFT_STAGE → FREE_DATE/FREE_SHARES/FREE_RATIO（接口排序异常，脚本内排序）",
        },
        "grading": {
            "自动(一手接口)": ["dividends_recent", "lift_recent"],
            "待人工(不臆造)": ["exec_trade 高管增减持", "buyback 回购", "equity_incentive 股权激励"],
        },
        "warnings": [
            "高管增减持：datacenter-web 14 个候选报表名均不存在（RPT_ACCEPTOR_HOLDERTRADE_NEW 等），网页接口需抓包；走巨潮公告检索",
            "回购：RPTA_WEB_BUYBACK 的 filter 参数被忽略，返回全市场数据，禁止用于单只标的定位",
            "RPT_F10_EH_EQUITY 名字像股权激励，实为限售解禁类数据，勿混用",
            "判断层（承诺背书/利益绑定动机/A-B级事件分级）永远留人工，脚本只供事实层",
        ],
        "outputs": ["insider.csv", "manual-checklist.csv"],
        "compliance": "R1/R3 守；落 04-meta（AI R/W），不碰 05-resources 只读区",
    }
    (OUT_DIR / "_fetch_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成 → {OUT_DIR}")


if __name__ == "__main__":
    main()
