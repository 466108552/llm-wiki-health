#!/usr/bin/env python3
"""股东户数 / 筹码结构取数（散户化判断）：户数时序 × 股价配对 × 历史分位。

与 fetch_financials.py / fetch_insider.py / fetch_workforce.py 同源同风格：东方财富，仅 requests。
守 R1：只输出客观事实与状态标签，不给目标价、不给买卖建议。

为什么必须做股本校正（核心坑）：
  送转股会让户数暴增，不校正就会把「10 送 8」读成「散户涌入 +98%」的假信号。
  校验式：户数 × 户均总股本 = 隐含总股本；跨期变化 >10% 即判股本变动，该期标 `口径失效·股本变动`。
  实测：比亚迪 2025-06 隐含总股本 +80.80%、2025-09 +65.93%（送转期）；
        歌尔 2026-10 股权激励 +0.04%、宁德 2026-09 +0.01%（量级可忽略，可正常解读）。

三个可比口径（户数绝对值跨股票不可比：比亚迪 71 万户 vs 宁德 34 万户）：
  1. 户数环比变化率    → 筹码分散 / 集中
  2. 户均自由流通股    → 反向指标（户数越少该值越高）
  3. 户数自身历史分位  → 相对自身、不看同业（分位高＝历史最散户）

筹码状态 = 环比方向 × 历史分位 × 股价方向（只用环比会把「95% 分位略降」误判成主力吸筹）：
  分位 ≥80%（高位区）：集中→高位松动·仍散户化 / 分散→散户化加剧·顶部特征 / 稳定→筹码黏滞
  分位 ≤20%（低位区）：集中→高度集中·主力控盘 / 分散→由集中转分散·早期散户化
  中位区：看价量配合 → 散户追高 / 散户接盘 / 主力吸筹 / 无人问津

产出（落 04-meta/holder/，AI R/W 可追溯数据层，不碰 05-resources 只读区）：
  - holder.csv           各期户数/环比/户均/股价/分位/筹码状态
  - _fetch_manifest.json 取数时间/接口/口径/校正规则

用法：
  python3 scripts/fetch_holders.py                 # 默认三只
  python3 scripts/fetch_holders.py 002241          # 指定标的
  python3 scripts/fetch_holders.py --periods 80    # 指定回溯期数
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from lib_sec import em_prefix, name_of

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip install requests")

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
OUT_DIR = INV / "04-meta" / "holder"

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}
DC = "https://datacenter-web.eastmoney.com/api/data/v1/get"
KLINE = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
CST = timezone(timedelta(hours=8))

SRC = "SRC-20261129-HOLDER-001"
DEFAULT = {
    "002241": ("歌尔股份", "0"),
    "300750": ("宁德时代", "0"),
    "002594": ("比亚迪", "0"),
}

CHG_BAND = 5.0      # 户数环比 ±5% 内视为筹码稳定
SPLIT_BAND = 10.0   # 隐含总股本跨期变化 >10% 视为股本变动（送转/增发）


def _get(url, params, timeout=20):
    r = requests.get(url, params=params, headers=HDR, timeout=timeout)
    r.raise_for_status()
    return r.json()


def _monthly_closes(sid: str) -> dict[tuple[int, int], float]:
    """月线收盘（前复权），键=(年, 月)。用于把户数变化与股价变化配对。"""
    d = _get(KLINE, {
        "secid": sid, "klt": 103, "fqt": 1,
        "beg": "20200101", "end": "20500101",
        "fields1": "f1,f2", "fields2": "f51,f53",
    }).get("data") or {}
    out = {}
    for k in d.get("klines") or []:
        p = k.split(",")
        if len(p) >= 2:
            out[(int(p[0][:4]), int(p[0][5:7]))] = float(p[1])
    return out


def _chip_status(chg_h, chg_p, shares_chg, pct):
    """筹码状态 = 环比方向 × 历史分位 × 股价方向（返回 (状态, 说明)）。"""
    if shares_chg is not None and abs(shares_chg) > SPLIT_BAND:
        return "口径失效·股本变动", "本期股本变化，户数不可与前期直接比"
    if chg_h is None or chg_p is None:
        return "数据不足", "缺户数或价格"

    flow = "集中" if chg_h < -CHG_BAND else ("分散" if chg_h > CHG_BAND else "稳定")
    zone = None if pct is None else ("高" if pct >= 80 else ("低" if pct <= 20 else "中"))

    if zone == "高":
        if flow == "集中":
            return "高位筹码松动·仍散户化", f"分位{pct}%（历史最散户区间）环比转集中，风险未出清"
        if flow == "分散":
            return "散户化加剧·顶部特征", f"分位{pct}% 且环比再分散，典型高位派发"
        return "散户化高位·筹码黏滞", f"分位{pct}%，户数不再增但也没减，套牢盘沉淀"
    if zone == "低":
        if flow == "集中":
            return "筹码高度集中·主力控盘", f"分位{pct}% 且环比集中，最健康结构"
        if flow == "分散":
            return "筹码由集中转分散·早期散户化", f"分位{pct}% 低位但环比分散，需警惕派发起点"
        return "筹码集中·稳定", f"分位{pct}%，户数平稳"
    if flow == "分散" and chg_p > 0:
        return "散户追高·筹码分散", f"分位{pct}% 价涨户增，散户高位接盘"
    if flow == "分散" and chg_p <= 0:
        return "散户接盘·套牢沉淀", f"分位{pct}% 价跌户增，越跌越买"
    if flow == "集中" and chg_p > 0:
        return "主力吸筹·筹码集中", f"分位{pct}% 价涨户减，散户获利离场"
    if flow == "集中" and chg_p <= 0:
        return "无人问津·深套不动", f"分位{pct}% 价跌户减，割肉离场"
    return "筹码稳定", f"分位{pct}%，户数变动在 ±5% 带内"


def fetch_holders(code: str, name: str, sid: str, periods: int) -> list[dict]:
    d = _get(DC, {
        "reportName": "RPT_F10_EH_HOLDERNUM", "columns": "ALL",
        "filter": f'(SECURITY_CODE="{code}")',
        "pageNumber": 1, "pageSize": periods,
        "sortColumns": "END_DATE", "sortTypes": -1,
    })
    raw = (d.get("result") or {}).get("data") or []
    if not raw:
        return []
    closes = _monthly_closes(sid)
    raw = sorted(raw, key=lambda r: r.get("END_DATE") or "")  # 升序，便于算环比
    all_nums = [r.get("HOLDER_TOTAL_NUM") for r in raw if r.get("HOLDER_TOTAL_NUM")]

    rows = []
    for i, r in enumerate(raw):
        dt = (r.get("END_DATE") or "")[:10]
        if len(dt) < 7:
            continue
        y, m = int(dt[:4]), int(dt[5:7])
        num_c = r.get("HOLDER_TOTAL_NUM")
        avg_free = r.get("AVG_FREE_A_SHARES")
        avg_total = r.get("AVG_TOTAL_SHARES")
        prev = raw[i - 1] if i > 0 else None

        chg_h = chg_avg = chg_p = shares_chg = None
        if prev and num_c and prev.get("HOLDER_TOTAL_NUM"):
            chg_h = round((num_c / prev["HOLDER_TOTAL_NUM"] - 1) * 100, 2)
        if prev and avg_free and prev.get("AVG_FREE_A_SHARES"):
            chg_avg = round((avg_free / prev["AVG_FREE_A_SHARES"] - 1) * 100, 2)
        if prev:
            pd_ = (prev.get("END_DATE") or "")[:10]
            c_now = closes.get((y, m))
            c_pre = closes.get((int(pd_[:4]), int(pd_[5:7]))) if len(pd_) >= 7 else None
            if c_now and c_pre:
                chg_p = round((c_now / c_pre - 1) * 100, 2)
        implied = num_c * avg_total if (num_c and avg_total) else None
        if implied and prev and prev.get("HOLDER_TOTAL_NUM") and prev.get("AVG_TOTAL_SHARES"):
            prev_implied = prev["HOLDER_TOTAL_NUM"] * prev["AVG_TOTAL_SHARES"]
            if prev_implied:
                shares_chg = round((implied / prev_implied - 1) * 100, 2)

        pct = round(sum(1 for v in all_nums if v <= num_c) / len(all_nums) * 100, 1) if num_c else None
        status, note = _chip_status(chg_h, chg_p, shares_chg, pct)
        api_chg = r.get("TOTAL_NUM_RATIO")
        rows.append({
            "code": code, "name": name, "end_date": dt,
            "holder_num": num_c,
            "holder_chg_pct": chg_h,
            "holder_chg_pct_api": api_chg,
            "chg_verify": "" if (api_chg is None or chg_h is None
                                 or abs(api_chg - chg_h) < 0.5) else "⚠️ 自算与接口不一致",
            "avg_free_shares": round(avg_free, 0) if avg_free else None,
            "avg_free_chg_pct": chg_avg,
            "avg_hold_amt": round(r["AVG_HOLD_AMT"], 0) if r.get("AVG_HOLD_AMT") else None,
            "price_close": closes.get((y, m)),
            "price_chg_pct": chg_p,
            "shares_chg_pct": shares_chg,
            "holder_num_percentile": pct,
            "chip_status": status,
            "note": note,
            "data_source": "东财 RPT_F10_EH_HOLDERNUM + push2his 月线",
        })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", help="6 位代码，默认 002241/300750/002594")
    ap.add_argument("--periods", type=int, default=60, help="回溯期数，默认 60")
    args = ap.parse_args()

    codes = args.codes or list(DEFAULT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(CST).isoformat(timespec="seconds")

    all_rows, summary = [], []
    for code in codes:
        name, prefix = DEFAULT.get(code) or (name_of(code), em_prefix(code))
        hd = fetch_holders(code, name, f"{prefix}.{code}", args.periods)
        all_rows.extend(hd)
        if not hd:
            print(f"[{code} {name}] 无数据")
            continue
        latest = hd[-1]
        peak = max(hd, key=lambda r: r["holder_num"] or 0)
        low = min(hd, key=lambda r: r["holder_num"] or 0)
        splits = [r["end_date"] for r in hd if "口径失效" in r["chip_status"]]
        summary.append({
            "code": code, "name": name, "periods": len(hd),
            "span": f"{hd[0]['end_date']} ~ {hd[-1]['end_date']}",
            "latest_num": latest["holder_num"],
            "latest_chg_pct": latest["holder_chg_pct"],
            "latest_percentile": latest["holder_num_percentile"],
            "latest_status": latest["chip_status"],
            "peak_num": peak["holder_num"], "peak_date": peak["end_date"],
            "low_num": low["holder_num"], "low_date": low["end_date"],
            "split_periods": splits,
        })
        print(f"[{code} {name}] {len(hd)} 期 {summary[-1]['span']} | "
              f"最新 {latest['holder_num']:,} 户 环比 {latest['holder_chg_pct']}% "
              f"分位 {latest['holder_num_percentile']}% | {latest['chip_status']}")
        if splits:
            print(f"    ⚠️ 股本变动期（已校正）：{', '.join(splits)}")

    if all_rows:
        path = OUT_DIR / "holder.csv"
        old_rows = []
        if path.exists():
            try:
                with path.open(encoding="utf-8-sig") as f:
                    old_rows = list(csv.DictReader(f))
            except Exception:
                old_rows = []
        # 主键 (code, end_date)：只替换本次覆盖的期次，别的标的原样保留
        new_keys = {(r["code"], r["end_date"]) for r in all_rows}
        kept = [r for r in old_rows if (r.get("code"), r.get("end_date")) not in new_keys]
        merged = kept + [{k: ("" if v is None else v) for k, v in r.items()} for r in all_rows]
        keys = list(dict.fromkeys(k for r in merged for k in r))
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(merged)
        print(f"holder.csv: {len(merged)} 行（本次 {len(all_rows)}，保留旧 {len(kept)}）")

    manifest = {
        "fetch_time": now, "codes": codes, "periods": args.periods,
        "source": SRC,
        "apis": {
            "股东户数": "RPT_F10_EH_HOLDERNUM（END_DATE/HOLDER_TOTAL_NUM/TOTAL_NUM_RATIO/"
                        "AVG_FREE_A_SHARES/AVG_TOTAL_SHARES/AVG_HOLD_AMT）",
            "月线": "push2his kline klt=103 fqt=1（前复权月收盘，用于户数×股价配对）",
        },
        "caliber": {
            "可比口径": ["户数环比变化率", "户均自由流通股(反向)", "户数自身历史分位"],
            "股本校正": f"隐含总股本=户数×户均总股本；跨期变化 >{SPLIT_BAND}% 判股本变动，标 口径失效·股本变动",
            "稳定带": f"户数环比 ±{CHG_BAND}% 内视为筹码稳定",
            "分位": "相对自身全部回溯期，越高＝历史越散户",
        },
        "summary": summary,
        "compliance": "R1：仅客观事实与状态标签，无目标价与买卖建议；数据落 04-meta/holder（AI R/W），不碰 05-resources 只读区",
    }
    (OUT_DIR / "_fetch_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成 → {OUT_DIR}")


if __name__ == "__main__":
    main()
