#!/usr/bin/env python3
"""估值历史分位带：PE_TTM / PB_MRQ 的 5 年分布与当前位置。

为什么需要这个脚本（真实缺口）：
  02-assets 页此前只有「当期 23.7x PE / 2.12x PB + 同业中位 21.27x」的横截面比较，
  完全没有「自身历史分位」——23.7x 对歌尔自己是高位还是低位，横截面比不出来。
  判断「贵不贵」必须同时有：① 横向同业位次 ② 纵向自身历史带。本条补的是 ②。

口径纪律（重要，容易混）：
  · PE_TTM（滚动 12 个月）≠ PE动（动态/预测），本脚本用 PE_TTM，不复用 push2 的 f162。
    两者数值不同属正常（如 002241 于 2026-11-27：PE_TTM 20.83 vs PE动 23.7），不得混用。
  · PB_MRQ（最新报告期净资产）比 PE 稳定：PE 受单季利润波动影响大，
    2022 年歌尔净利骤降时 PE 会虚高到失真。故两条带并列，PB 作主参考。
  · 负 PE（亏损）与极端 PE（>300）从分位计算中剔除，剔除条数必须留痕，不静默丢。

数据源：东方财富 datacenter-web RPT_VALUEANALYSIS_DET（按交易日）。
守 R1：只输出分位与区间，不给目标价、不判「该买/该卖」。

产出（04-meta/valuation/）：
  - {code}-band.csv   逐交易日 PE_TTM / PB_MRQ / 收盘价
  - {code}-band.json  分位摘要（1/3/5 年三档 + 分档标签 + 剔除条数）
  - _fetch_manifest.json

用法：
  python3 scripts/build_valuation_band.py 002241
  python3 scripts/build_valuation_band.py 002241 --page <md>
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip install requests")

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
OUT_DIR = INV / "04-meta" / "valuation"

DC = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}
CST = timezone(timedelta(hours=8))

KNOWN = {"002241": "歌尔股份", "300750": "宁德时代", "002594": "比亚迪"}

PE_MIN, PE_MAX = 0.0, 300.0  # 分位计算的有效区间


def fetch_all(code: str, max_pages: int = 6) -> list[dict]:
    out = []
    for pn in range(1, max_pages + 1):
        params = {
            "reportName": "RPT_VALUEANALYSIS_DET", "columns": "ALL",
            "filter": f'(SECURITY_CODE="{code}")',
            "pageNumber": pn, "pageSize": 500,
            "sortColumns": "TRADE_DATE", "sortTypes": -1,
            "source": "WEB", "client": "WEB",
        }
        try:
            r = requests.get(DC, params=params, headers=HDR, timeout=30).json()
        except Exception as e:
            print(f"  ⚠️ 第 {pn} 页失败：{e}", file=sys.stderr)
            break
        res = r.get("result") or {}
        d = res.get("data") or []
        out.extend(d)
        if pn >= (res.get("pages") or 1) or not d:
            break
    return out


def pct(sorted_vals: list[float], q: float) -> float | None:
    """线性插值分位数（q ∈ [0,1]）"""
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (len(sorted_vals) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


def band_of(cur: float | None, vals: list[float]) -> dict:
    """当前值在给定分布中的分位与区间统计"""
    if cur is None or not vals:
        return {"current": cur, "n": 0}
    s = sorted(vals)
    rank = sum(1 for v in s if v <= cur) / len(s) * 100
    if rank < 20:
        tag = "历史低位（<20% 分位）"
    elif rank < 40:
        tag = "偏低（20–40%）"
    elif rank < 60:
        tag = "中位（40–60%）"
    elif rank < 80:
        tag = "偏高（60–80%）"
    else:
        tag = "历史高位（>80% 分位）"
    return {
        "current": round(cur, 2),
        "n": len(s),
        "percentile": round(rank, 1),
        "tag": tag,
        "p10": round(pct(s, 0.10), 2),
        "p25": round(pct(s, 0.25), 2),
        "median": round(pct(s, 0.50), 2),
        "p75": round(pct(s, 0.75), 2),
        "p90": round(pct(s, 0.90), 2),
        "min": round(s[0], 2),
        "max": round(s[-1], 2),
    }


def build(code: str, raw: list[dict]) -> tuple[list[dict], dict]:
    rows, drop_pe = [], 0
    for x in raw:
        d = (x.get("TRADE_DATE") or "")[:10]
        if not d:
            continue
        pe = x.get("PE_TTM")
        pb = x.get("PB_MRQ")
        pe = pe if isinstance(pe, (int, float)) else None
        pb = pb if isinstance(pb, (int, float)) else None
        if pe is not None and not (PE_MIN < pe < PE_MAX):
            drop_pe += 1
            pe_eff = None
        else:
            pe_eff = pe
        rows.append({
            "code": code, "date": d,
            "close": round(x["CLOSE_PRICE"], 2) if isinstance(x.get("CLOSE_PRICE"), (int, float)) else None,
            "pe_ttm": round(pe_eff, 2) if pe_eff is not None else None,
            "pb_mrq": round(pb, 2) if pb is not None else None,
            "total_mv_yi": round(x["TOTAL_MARKET_CAP"] / 1e8, 2) if isinstance(x.get("TOTAL_MARKET_CAP"), (int, float)) else None,
        })
    rows.sort(key=lambda r: r["date"])

    def window(years: int) -> list[dict]:
        if not rows:
            return []
        end = rows[-1]["date"]
        cut = f"{int(end[:4]) - years}{end[4:]}"
        return [r for r in rows if r["date"] >= cut]

    latest = rows[-1] if rows else {}
    out = {"code": code, "name": KNOWN.get(code, code), "as_of": latest.get("date"),
           "close": latest.get("close"), "windows": {}, "dropped_pe_count": drop_pe}
    for y in (1, 3, 5):
        w = window(y)
        out["windows"][f"{y}y"] = {
            "span": [w[0]["date"], w[-1]["date"]] if w else None,
            "pe_ttm": band_of(latest.get("pe_ttm"), [r["pe_ttm"] for r in w if r["pe_ttm"]]),
            "pb_mrq": band_of(latest.get("pb_mrq"), [r["pb_mrq"] for r in w if r["pb_mrq"]]),
        }
    out["caveats"] = [
        "PE_TTM（滚动）与 PE动（动态预测）为两个口径，本表只用 PE_TTM，不得与 push2 f162 混用",
        f"PE 分位剔除 {drop_pe} 条无效值（≤{PE_MIN} 或 ≥{PE_MAX}，含亏损期），剔除条数已留痕",
        "PB 分位比 PE 稳定（PE 受单季利润波动影响大），判断估值位置以 PB 带为主、PE 带为辅",
        "分位只说明当前值在自身历史中的相对位置，不构成估值判断，更不构成买卖建议（R1）",
    ]
    return rows, out


def md_block(summary: dict) -> str:
    lines = [
        f"**估值历史分位（{summary['as_of']}，收盘 {summary['close']} 元）**",
        "",
        "| 窗口 | PE_TTM 当前 | PE 分位 | PE 区间 P25–P75 | PB 当前 | PB 分位 | PB 区间 P25–P75 | 位置判定 |",
        "|------|-----------|--------|----------------|--------|--------|----------------|---------|",
    ]
    for k in ("1y", "3y", "5y"):
        w = summary["windows"].get(k) or {}
        pe, pb = w.get("pe_ttm") or {}, w.get("pb_mrq") or {}
        if not pe.get("n"):
            continue
        lines.append(
            f"| {k} | {pe['current']} | {pe['percentile']}% | {pe['p25']}–{pe['p75']} | "
            f"{pb['current']} | {pb['percentile']}% | {pb['p25']}–{pb['p75']} | {pb['tag']} |")
    w5 = summary["windows"].get("5y") or {}
    pe5, pb5 = w5.get("pe_ttm") or {}, w5.get("pb_mrq") or {}
    lines += [
        "",
        f"- 5 年 PE_TTM 全域：{pe5.get('min')}–{pe5.get('max')}，中位 {pe5.get('median')}，P10/P90 = {pe5.get('p10')}/{pe5.get('p90')}",
        f"- 5 年 PB_MRQ 全域：{pb5.get('min')}–{pb5.get('max')}，中位 {pb5.get('median')}，P10/P90 = {pb5.get('p10')}/{pb5.get('p90')}",
        f"- 位置判定（以 PB 为主）：**{pb5.get('tag')}**；PE 视角：{pe5.get('tag')}",
        f"- 样本：{w5.get('span', ['—', '—'])[0]} ～ {w5.get('span', ['—', '—'])[1]}，{pb5.get('n')} 个交易日（PE 剔除 {summary['dropped_pe_count']} 条无效值）",
        "",
        "> PE_TTM（滚动）≠ PE动（动态预测），本表不用 push2 的动态 PE；PB 分位比 PE 稳定（PE 受单季利润波动影响大），"
        "故以 PB 带为主判据。**分位只说明自身历史相对位置，不构成估值结论或买卖建议（R1）**。"
        "数据源：东财 RPT_VALUEANALYSIS_DET，脚本 `scripts/build_valuation_band.py` 可复现。",
    ]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code", nargs="?", default="002241")
    ap.add_argument("--page", help="写入该 md 页面的 VALUATION_BAND 标记区")
    args = ap.parse_args()

    code = args.code
    print(f"[{code} {KNOWN.get(code, code)}] 估值历史分位")
    raw = fetch_all(code)
    if not raw:
        sys.exit("  ❌ 未取到估值历史，检查代码或网络")
    rows, summary = build(code, raw)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / f"{code}-band.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    summary["fetch_time"] = datetime.now(CST).isoformat(timespec="seconds")
    summary["source"] = "东方财富 datacenter-web RPT_VALUEANALYSIS_DET"
    summary["samples"] = len(rows)
    (OUT_DIR / f"{code}-band.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

    man = OUT_DIR / "_fetch_manifest.json"
    meta = json.loads(man.read_text(encoding="utf-8")) if man.exists() else {}
    meta[code] = {"name": summary["name"], "samples": len(rows), "as_of": summary["as_of"],
                  "fetch_time": summary["fetch_time"],
                  "interface": "RPT_VALUEANALYSIS_DET",
                  "caveat": "PE_TTM 口径，勿与 push2 PE动 混用"}
    man.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    for k in ("1y", "3y", "5y"):
        w = summary["windows"][k]
        pe, pb = w["pe_ttm"], w["pb_mrq"]
        if pe.get("n"):
            print(f"  {k}: PE_TTM {pe['current']} (分位 {pe['percentile']}%) | "
                  f"PB {pb['current']} (分位 {pb['percentile']}% → {pb['tag']})")
    print(f"  样本 {len(rows)} 个交易日 → {OUT_DIR / (code + '-band.csv')}")

    if args.page:
        p = Path(args.page)
        blk = (f"<!-- VALUATION_BAND:BEGIN 由 scripts/build_valuation_band.py 生成，勿手改 -->\n"
               f"{md_block(summary)}"
               f"<!-- VALUATION_BAND:END -->")
        t = p.read_text(encoding="utf-8")
        if "<!-- VALUATION_BAND:BEGIN" in t and "<!-- VALUATION_BAND:END -->" in t:
            i = t.index("<!-- VALUATION_BAND:BEGIN")
            j = t.index("<!-- VALUATION_BAND:END -->") + len("<!-- VALUATION_BAND:END -->")
            t = t[:i] + blk + t[j:]
        else:
            t = t.rstrip() + "\n\n" + blk + "\n"
        p.write_text(t, encoding="utf-8")
        print(f"  已写入 {p}")


if __name__ == "__main__":
    main()
