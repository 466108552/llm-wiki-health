#!/usr/bin/env python3
"""分部收入 + 分部毛利率 + 境内外收入占比（东财 F10 经营分析）。

为什么要有这支脚本：
  整体毛利率是个混合数。整机组装（智能硬件 / 声学整机）毛利 8–14%，精密零组件 20–25%，
  整体 13.68% 无法告诉你是"结构变了"还是"某块业务本身在恶化"。分部数据能拆开，
  且"按地区"维度直接给出境外收入占比——汇率敞口的量化起点。

数据源：`PC_HSF10/BusinessAnalysis/PageAjax?code=SZ002241` 的 `zygcfx`（主营构成分析）
  MAINOP_TYPE：1=按行业 / 2=按产品 / 3=按地区
  字段：MAIN_BUSINESS_INCOME(元) / MBI_RATIO(小数) / MAIN_BUSINESS_COST / GROSS_RPOFIT_RATIO(小数)

口径声明（重要，不可省）：
  这是**东财转述的年报/半年报「分部报告」**，不是一手 PDF。分部划分口径可能逐年调整
  （尤其"智能硬件"这类合并口径），跨年比较须以年报原文核对。故 JSON 一律标 confidence: medium
  且 caveat 写明"一手 PDF 待核"。

产出（04-meta/segments/）：
  {code}-segments.csv    全历史长表：报告期 × 维度 × 项目
  {code}-segments.json   最新一期摘要 + 占比合计校验 + 加权毛利率交叉校验
  _fetch_manifest.json   取数时间/接口/口径/校验结果

用法：
  python3 scripts/fetch_segments.py            # 三只
  python3 scripts/fetch_segments.py 002241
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
OUT_DIR = INV / "04-meta" / "segments"
CST = timezone(timedelta(hours=8))

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://emweb.securities.eastmoney.com/"}
AJAJX = "https://emweb.securities.eastmoney.com/PC_HSF10/BusinessAnalysis/PageAjax"

# MAINOP_TYPE → 维度名（东财固定编码）
DIM = {"1": "按行业", "2": "按产品", "3": "按地区"}

DEFAULT = {"002241": ("歌尔股份", "SZ"), "300750": ("宁德时代", "SZ"), "002594": ("比亚迪", "SZ")}

RATIO_TOL = 1.0     # 占比合计与 100% 的容差（pct）
MARGIN_TOL = 1.0    # 加权毛利率与整体毛利率的容差（pct）


def _get(url: str, params: dict | None = None, timeout: int = 25) -> dict:
    r = requests.get(url, params=params, headers=HDR, timeout=timeout)
    r.raise_for_status()
    return r.json()


def fetch_business(code: str, market: str) -> dict:
    return _get(AJAJX, {"code": f"{market}{code}"})


def seg_rows(code: str, zygcfx: list[dict]) -> list[dict]:
    """长表：每行 = 一个报告期的一个维度的一个项目。"""
    out = []
    for r in zygcfx:
        dt = (r.get("REPORT_DATE") or "")[:10]
        ty = str(r.get("MAINOP_TYPE") or "")
        rev = r.get("MAIN_BUSINESS_INCOME")
        cost = r.get("MAIN_BUSINESS_COST")
        gm = r.get("GROSS_RPOFIT_RATIO")
        out.append({
            "code": code,
            "date": dt,
            "dim": DIM.get(ty, f"type{ty}"),
            "item": r.get("ITEM_NAME") or "",
            "revenue_yi": round(rev / 1e8, 2) if isinstance(rev, (int, float)) else None,
            "revenue_ratio_pct": round(r["MBI_RATIO"] * 100, 2) if isinstance(r.get("MBI_RATIO"), (int, float)) else None,
            "cost_yi": round(cost / 1e8, 2) if isinstance(cost, (int, float)) else None,
            "gross_margin_pct": round(gm * 100, 2) if isinstance(gm, (int, float)) else None,
            "note": "",
        })
    return sorted(out, key=lambda x: (x["date"], x["dim"], -(x["revenue_yi"] or 0)))


def summarize(code: str, name: str, rows: list[dict]) -> dict:
    """最新一期摘要 + 两项校验：占比合计≈100%、加权毛利率≈按行业整体毛利率。"""
    if not rows:
        return {"code": code, "name": name, "error": "无分部数据"}
    latest = max(r["date"] for r in rows)
    cur = [r for r in rows if r["date"] == latest]

    by_dim: dict[str, list[dict]] = {}
    for r in cur:
        by_dim.setdefault(r["dim"], []).append(r)

    # 校验①：同一维度内占比合计应 ≈ 100%（东财把"其他(补充)"也计入，故通常正好 100）
    checks = []
    for dim, items in by_dim.items():
        tot = sum(i["revenue_ratio_pct"] or 0 for i in items)
        checks.append({"dim": dim, "ratio_sum_pct": round(tot, 2),
                       "ok": abs(tot - 100) <= RATIO_TOL})

    # 校验②：按产品加权毛利率 vs 按行业合计毛利率（两者口径应当接近，差太多说明分部划分不一致）
    prod = by_dim.get("按产品") or []
    ind = by_dim.get("按行业") or []
    weighted = None
    if prod:
        num = sum((p["revenue_ratio_pct"] or 0) * (p["gross_margin_pct"] or 0) for p in prod)
        den = sum(p["revenue_ratio_pct"] or 0 for p in prod)
        weighted = round(num / den, 2) if den else None
    ind_margin = None
    if ind:
        num = sum((i["revenue_ratio_pct"] or 0) * (i["gross_margin_pct"] or 0) for i in ind)
        den = sum(i["revenue_ratio_pct"] or 0 for i in ind)
        ind_margin = round(num / den, 2) if den else None
    margin_gap = (round(weighted - ind_margin, 2)
                  if weighted is not None and ind_margin is not None else None)

    # 境外收入占比（汇率敞口的量化起点）
    region = by_dim.get("按地区") or []
    overseas = next((r for r in region if any(k in r["item"] for k in ("境外", "海外", "国外"))), None)
    domestic = next((r for r in region if "境内" in r["item"] or "国内" in r["item"]), None)

    return {
        "code": code, "name": name,
        "date": latest,
        "confidence": "medium",
        "confidence_note": "东财 F10 转述年报/半年报「分部报告」，非一手 PDF；分部划分口径可能逐年调整，跨年比较须核年报原文",
        "by_product": prod,
        "by_region": region,
        "by_industry": ind,
        "overseas_revenue_ratio_pct": overseas["revenue_ratio_pct"] if overseas else None,
        "domestic_revenue_ratio_pct": domestic["revenue_ratio_pct"] if domestic else None,
        "blended_gross_margin_pct": weighted,
        "industry_gross_margin_pct": ind_margin,
        "margin_gap_pct": margin_gap,
        "margin_gap_ok": (abs(margin_gap) <= MARGIN_TOL) if margin_gap is not None else None,
        "checks": checks,
        "history_dates": sorted({r["date"] for r in rows}, reverse=True),
        "caveats": [
            "分部毛利率为公司披露口径，含分摊假设；不可与同业分部直接横比",
            "「智能硬件」等合并口径可能跨年调整（如 AI 眼镜并入口径变化），趋势判断须回年报原文",
            "占比合计与加权毛利率两项校验见 checks / margin_gap_pct，不通过则本摘要不可用于结论",
        ],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", help="6 位代码，默认三只")
    args = ap.parse_args()
    codes = args.codes or list(DEFAULT)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(CST).isoformat(timespec="seconds")
    manifest = {"fetch_time": now, "api": AJAJX + " (zygcfx 主营构成分析)",
                "files": {}, "note": "MAINOP_TYPE 1=按行业 2=按产品 3=按地区；比率为小数需 ×100"}

    for code in codes:
        name, market = DEFAULT.get(code) or (name_of(code), market_of(code))
        try:
            j = fetch_business(code, market)
        except Exception as e:
            print(f"[{code}] ❌ 取数失败：{type(e).__name__}: {e}")
            continue
        zygcfx = j.get("zygcfx") or []
        if not zygcfx:
            print(f"[{code}] ❌ 无主营构成数据")
            continue

        rows = seg_rows(code, zygcfx)
        with (OUT_DIR / f"{code}-segments.csv").open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader(); w.writerows(rows)

        s = summarize(code, name, rows)
        (OUT_DIR / f"{code}-segments.json").write_text(
            json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")

        manifest["files"][code] = {"name": name, "rows": len(rows),
                                   "latest": s.get("date"), "periods": len(s.get("history_dates") or [])}

        print(f"[{code} {name}] 分部数据 {s['date']}（{len(rows)} 行 / {len(s['history_dates'])} 期）")
        for p in s["by_product"]:
            # 毛利率可能为 None：公司未披露该分部的成本（毛利率算不出来），
            # 直接 :>6.2f 会 TypeError 让整个脚本崩掉 —— 静默崩掉比缺一格更糟。
            gm = p.get("gross_margin_pct")
            gm_s = f"{gm:>6.2f}%" if gm is not None else "     —"
            print(f"   {p['item']:<10} 收入 {p['revenue_yi']:>9.2f} 亿  占比 {p['revenue_ratio_pct']:>5.2f}%"
                  f"  毛利率 {gm_s}")
        if s["overseas_revenue_ratio_pct"] is not None:
            print(f"   境外收入占比 {s['overseas_revenue_ratio_pct']:.2f}%"
                  f"（境内 {s['domestic_revenue_ratio_pct']}%）")
        bad = [c for c in s["checks"] if not c["ok"]]
        if bad:
            print(f"   ⚠️ 占比合计校验未过：{bad}")
        if s["margin_gap_pct"] is not None and not s["margin_gap_ok"]:
            print(f"   ⚠️ 加权毛利率 {s['blended_gross_margin_pct']}% 与按行业 {s['industry_gross_margin_pct']}% "
                  f"差 {s['margin_gap_pct']}pct（> {MARGIN_TOL}）→ 分部口径可能不一致，勿直接引用")

    (OUT_DIR / "_fetch_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成 → {OUT_DIR}")


if __name__ == "__main__":
    main()
