#!/usr/bin/env python3
"""同业经营横比：把「估值溢价」放到经营分母上检验。

解决的问题（此前缺口）
    页面已有 PE 横比（个股倍数 vs 同业中位，溢价百分比），但没有经营横比 →
    **无法判断「贵得有理」还是「贵得没理」**。只看估值溢价是无分母的结论。

数据源
    东财 datacenter-web `RPT_F10_FINANCE_MAINFINADATA`（主要财务指标），单次返回 165 字段，
    含毛利率 XSMLL / 净利率 XSJLL / 加权ROE ROEJQ / 资产负债率 ZCFZL /
    存货周转率 CHZZL / 应收周转率 YSZKZZL / 有息负债率 INTEREST_DEBT_RATIO。
    同业名单取 `04-meta/financials/peers.csv`（与估值横比同源同板块，口径一致）。

口径纪律
    - 统一到**同一报告期**（默认取标的最新期），不混不同季度；
    - 季报指标**未年化**，周转率与 ROE 只做**横向同季对比**，不与年报序列混用；
    - 位次定义：按指标从优到劣排序（毛利率/净利率/ROE/周转率 = 越大越好；负债率/有息负债率 = 越小越好）；
    - 中位数与均值同时给：代工行业利润分布偏斜，均值易被个别公司拉偏，**以中位为主判**。

用法
    python3 scripts/build_peer_ops.py 002241
    python3 scripts/build_peer_ops.py 002241 --page wiki/06-invest/02-assets/002241-歌尔股份.md
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from pathlib import Path

from lib_sec import secucode

import requests

INV = Path(__file__).resolve().parent.parent / "wiki" / "06-invest"
PEERS = INV / "04-meta" / "financials" / "peers.csv"
OUT_DIR = INV / "04-meta" / "peer-ops"

DC = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}

# 指标定义：(字段, 中文名, 单位, 越大越好?, 说明)
METRICS = [
    ("XSMLL", "销售毛利率", "%", True, "赚不赚钱的起点；代工行业看是否高于同业中位"),
    ("XSJLL", "销售净利率", "%", True, "毛利率扣完费用后的留存"),
    ("ROEJQ", "加权ROE", "%", True, "股东资金回报（季报未年化）"),
    ("CHZZL", "存货周转率", "次", True, "越高=存货转得越快；低+存货高＝积压嫌疑"),
    ("YSZKZZL", "应收周转率", "次", True, "越高=回款越快；低＝放宽账期换收入"),
    ("ZCFZL", "资产负债率", "%", False, "总负债/总资产"),
    ("INTEREST_DEBT_RATIO", "有息负债率", "%", False, "有息负债/总资产；比资产负债率更贴近利息压力"),
]

BATCH = 40  # 单请求代码数，避免 URL 过长


def fetch_batch(codes: list[str], period: str | None) -> list[dict]:
    """批量取主财务指标。period 为 'YYYY-MM-DD' 时统一口径，None 时取各家最新。"""
    flt = f'(SECUCODE in ({",".join(chr(34) + secucode(c) + chr(34) for c in codes)}))'
    if period:
        flt += f"(REPORT_DATE='{period}')"
    params = {
        "reportName": "RPT_F10_FINANCE_MAINFINADATA", "columns": "ALL",
        "filter": flt, "pageNumber": 1, "pageSize": 500,
        "sortColumns": "REPORT_DATE", "sortTypes": -1,
        "source": "WEB", "client": "WEB",
    }
    for attempt in range(3):
        try:
            r = requests.get(DC, params=params, headers=HDR, timeout=25).json()
            return (r.get("result") or {}).get("data") or []
        except Exception:  # 网络抖动重试，不静默跳过
            if attempt == 2:
                raise
            time.sleep(1.5)
    return []


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


STATEMENTS = PEERS.parent / "statements.csv"


def board_of(code: str) -> str:
    """从财务主表取板块代码（board_code 形如 BK0737）。"""
    try:
        with STATEMENTS.open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r.get("code") == code:
                    return (r.get("board_code") or "").strip()
    except Exception:
        pass
    return ""


def load_peers(code: str) -> tuple[list[dict], str]:
    """返回（板块成分倍数, 板块代码）。

    ⚠️ 自身可能不在 peers.csv 里：`fetch_peers` 会剔除 PE<=0 或 >500 的行，
       亏损/未盈利标的（如 -U 结尾）因此不入表。首版据此直接 sys.exit，
       把「标的亏损」误报成「没跑 fetch_financials」—— 归因错了，
       修 bug 的人会一直往错方向查。改为回落到 statements.csv 的 board_code。
    """
    if not PEERS.exists():
        sys.exit(f"缺 {PEERS}，先跑：python3 scripts/fetch_financials.py")
    rows = list(csv.DictReader(open(PEERS, encoding="utf-8-sig")))
    mine = [r for r in rows if r["code"] == code]
    if mine:
        board = mine[0]["board"]
    else:
        board = board_of(code)
        if not board:
            sys.exit(f"peers.csv 与 statements.csv 都找不到 {code} 的板块，"
                     f"先跑：python3 scripts/fetch_financials.py {code}")
        print(f"  ⚠️ {code} 自身 PE 无效（亏损或倍数异常）→ 未写入 peers.csv；"
              f"板块取自 statements.csv（{board}）。位次仍按板块算，溢价不参与。")
    group = [r for r in rows if r["board"] == board]
    if not group:
        sys.exit(f"peers.csv 中板块 {board} 无成分股，先跑：python3 scripts/fetch_financials.py {code}")
    return group, board


def pctl(values: list[float], v: float, higher_better: bool) -> float:
    """位次百分位：0% = 板块最差，100% = 最好（已按指标优劣方向归一）。

    注意：必须数「比我差的有多少」，而不是「比我好的有多少」——
    后者得到的是倒数位次（首版就写反了：毛利率 13.68 < 中位 20.02 却显示 80% 位次）。
    """
    if not values or v is None:
        return None
    worse = sum(1 for x in values
                if (x < v if higher_better else x > v))  # 负债率类：比我高 = 比我差
    return round(worse / max(1, len(values) - 1) * 100, 1)


def build(code: str, period: str | None) -> dict:
    group, board = load_peers(code)
    codes = [r["code"] for r in group]
    # 自身 PE 无效时（亏损/-U）不在 peers 里，但经营指标必须取回来做位次
    if code not in codes:
        codes.insert(0, code)
    name_of = {r["code"]: r["name"] for r in group}

    # 先探测统一报告期（用标的自己的最新期）
    probe = fetch_batch([code], period)
    if not probe:
        sys.exit(f"标的 {code} 取不到主财务指标")
    actual_period = period or str(probe[0]["REPORT_DATE"])[:10]
    print(f"  板块 {board}（{len(codes)} 只）｜统一报告期 {actual_period}")

    raw: list[dict] = []
    for i in range(0, len(codes), BATCH):
        part = codes[i:i + BATCH]
        raw += fetch_batch(part, actual_period)
        time.sleep(0.6)  # 温和限速

    # 一家可能多行（如更正），按 UPDATE_DATE 取最后一条
    best: dict[str, dict] = {}
    for r in raw:
        c = r.get("SECURITY_CODE")
        if c not in codes:
            continue
        prev = best.get(c)
        if prev is None or str(r.get("UPDATE_DATE") or "") > str(prev.get("UPDATE_DATE") or ""):
            best[c] = r

    missing = [c for c in codes if c not in best]
    print(f"  取到 {len(best)} 家，缺 {len(missing)} 家"
          + (f"（{'、'.join(missing[:6])}{'...' if len(missing) > 6 else ''}）" if missing else ""))

    # 组装
    table = []
    for c, r in best.items():
        row = {"code": c, "name": name_of.get(c, r.get("SECURITY_NAME_ABBR") or c),
               "is_self": c == code, "report_type": r.get("REPORT_TYPE")}
        for key, *_ in METRICS:
            row[key] = num(r.get(key))
        table.append(row)
    table.sort(key=lambda x: (not x["is_self"], -(x.get("XSMLL") or -999)))

    self_row = next((x for x in table if x["is_self"]), None)
    if not self_row:
        sys.exit(f"{code} 未包含在取回结果中")

    # 每指标统计 + 标的位次
    stats = {}
    for key, label, unit, higher_better, note in METRICS:
        vals = [x[key] for x in table if x[key] is not None]
        v = self_row[key]
        if not vals or v is None:
            stats[key] = {"label": label, "unit": unit, "n": len(vals), "self": v, "note": note}
            continue
        med = statistics.median(vals)
        stats[key] = {
            "label": label, "unit": unit, "note": note,
            "higher_is_better": higher_better,
            "n": len(vals), "self": round(v, 2),
            "median": round(med, 2),
            "mean": round(statistics.fmean(vals), 2),
            "min": round(min(vals), 2), "max": round(max(vals), 2),
            "delta_vs_median": round(v - med, 2),
            "percentile": pctl(vals, v, higher_better),
        }

    # 结论：经营是否支撑估值溢价
    s = stats
    p_gm = (s.get("XSMLL") or {}).get("percentile")
    p_np = (s.get("XSJLL") or {}).get("percentile")
    p_roe = (s.get("ROEJQ") or {}).get("percentile")
    p_ch = (s.get("CHZZL") or {}).get("percentile")
    p_yd = (s.get("YSZKZZL") or {}).get("percentile")
    p_id = (s.get("INTEREST_DEBT_RATIO") or {}).get("percentile")
    verdict = "指标不足，无法判定"
    if None not in (p_gm, p_roe):
        if p_gm >= 60 and p_roe >= 60:
            verdict = "毛利率与 ROE 双高位 → 溢价**有经营支撑**"
        elif p_gm < 40 and p_roe >= 55:
            verdict = ("毛利率处板块低位而 ROE 中上 → **典型代工结构**（毛利薄、靠周转与杠杆放大回报）；"
                       f"周转位次 存货 {p_ch}% / 应收 {p_yd}%，有息负债率位次 {p_id}%（越低越好）"
                       "→ 溢价不能由毛解释，须由份额/新业务叙事解释")
        elif p_gm >= 60 and p_roe < 40:
            verdict = "毛利率高但 ROE 偏低 → 费用或资产效率拖累，溢价**部分成立**"
        elif p_gm < 40 and p_roe < 40:
            verdict = "毛利率与 ROE 双低位 → 溢价**无经营支撑**，属纯估值/叙事溢价"
        elif p_np is not None and p_np < 40:
            verdict = "毛利率接近中位但净利率偏低 → 费用端吃掉了毛利，溢价**缺经营依据**"
        else:
            verdict = "经营接近板块中位 → 溢价需由成长性而非当期效率解释"
        verdict += f"（毛利率位次 {p_gm}%、净利率 {p_np}%、ROE {p_roe}%）"

    return {
        "code": code, "name": self_row["name"], "board": board,
        "period": actual_period, "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "peer_count": len(best), "missing": missing,
        "stats": stats, "verdict": verdict,
        "caveat": ("季报指标未年化，周转率/ROE 仅作横向同季对比，不与年报序列混用；"
                   "以中位为主判（代工行业利润分布偏斜，均值易被单家拉偏）；"
                   "报告期不统一的公司已排除，不做跨期拼接"),
        "rows": table,
    }


def fmt(v, unit=""):
    return "—" if v is None else f"{v}{unit}" if unit != "%" else f"{v}%"


def md_block(p: dict) -> str:
    st = p["stats"]
    lines = [
        f"**同业经营横比（板块 {p['board']} · 统一报告期 {p['period']} · {p['peer_count']} 家）**",
        "",
        "> 补的是「估值溢价有没有经营依据」这个缺口：只有 PE 横比是无分母的结论，这里补分母。",
        "",
        f"| 指标 | {p.get('name', p['code'])} | 同业中位 | 均值 | 区间 | 差中位 | 位次 |",
        "|------|------|---------|------|------|--------|------|",
    ]
    for key, label, unit, _hb, _note in METRICS:
        s = st.get(key) or {}
        if s.get("median") is None:
            lines.append(f"| {label} | {fmt(s.get('self'), unit)} | — | — | — | — | — |")
            continue
        d = s["delta_vs_median"]
        lines.append(
            f"| {label} | **{fmt(s['self'], unit)}** | {fmt(s['median'], unit)} | {fmt(s['mean'], unit)} "
            f"| {fmt(s['min'], unit)}–{fmt(s['max'], unit)} | {d:+.2f}{unit} | **{s['percentile']}%** |"
        )
    lines += ["", f"> **结论**：{p['verdict']}"]
    if p.get("verdict") and "无经营支撑" in p["verdict"] or (p.get("verdict") and "缺经营依据" in p["verdict"]):
        lines.append("> 注意：这不等于「不能持有」，只说明溢价不能由经营效率解释，须由赛道/份额/新业务叙事解释。")
    lines += [
        "",
        f"> {p['caveat']}。位次 0%=板块最差、100%=最好（负债率类已按「越低越好」折算）。",
        f"> 只记录事实与位次，不构成买卖建议（R1）。复算：`python3 scripts/build_peer_ops.py {p['code']}`",
    ]
    if p.get("missing"):
        lines.append(f"> 覆盖提示：{len(p['missing'])} 家因无同期数据被排除，未做跨期拼接。")
    return "\n".join(lines) + "\n"


def write_page(page: Path, block: str) -> None:
    begin, end = "<!-- PEER_OPS:BEGIN", "<!-- PEER_OPS:END -->"
    t = page.read_text(encoding="utf-8")
    i, j = t.find(begin), t.find(end)
    if i < 0 or j < 0:
        sys.exit(f"{page} 缺 {begin} / {end} 标记区，请先手工插入")
    line_start = t.rfind("\n", 0, i) + 1
    head = t[:line_start] + t[i:t.find("\n", i) + 1]
    tail = t[j:]
    page.write_text(head + block + "\n" + tail, encoding="utf-8")
    print(f"  → 已写入 {page} 的 PEER_OPS 区段")


def main() -> None:
    ap = argparse.ArgumentParser(description="同业经营横比（毛利率/净利率/ROE/周转/负债率）")
    ap.add_argument("code", help="证券代码，如 002241")
    ap.add_argument("--period", default=None, help="统一报告期 YYYY-MM-DD，默认取标的最新期")
    ap.add_argument("--page", default=None, help="写入页面的 PEER_OPS 标记区")
    args = ap.parse_args()

    print(f"同业经营横比 {args.code}")
    payload = build(args.code, args.period)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    jp = OUT_DIR / f"{args.code}-peer-ops.json"
    jp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    cp = OUT_DIR / f"{args.code}-peer-ops.csv"
    with open(cp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["code", "name", "is_self", "report_type"] + [m[0] for m in METRICS])
        for r in payload["rows"]:
            w.writerow([r["code"], r["name"], r["is_self"], r.get("report_type")]
                       + [r.get(k) for k, *_ in METRICS])

    st = payload["stats"]
    print(f"  毛利率  {st['XSMLL']['self']}% vs 中位 {st['XSMLL']['median']}%  位次 {st['XSMLL']['percentile']}%")
    print(f"  ROE     {st['ROEJQ']['self']}% vs 中位 {st['ROEJQ']['median']}%  位次 {st['ROEJQ']['percentile']}%")
    print(f"  净利率  {st['XSJLL']['self']}% vs 中位 {st['XSJLL']['median']}%  位次 {st['XSJLL']['percentile']}%")
    print(f"  有息负债率 {st['INTEREST_DEBT_RATIO']['self']}% vs 中位 {st['INTEREST_DEBT_RATIO']['median']}%  位次 {st['INTEREST_DEBT_RATIO']['percentile']}%")
    print(f"  结论：{payload['verdict']}")
    print(f"  → {jp}")
    print(f"  → {cp}")

    if args.page:
        write_page(Path(args.page), md_block(payload))


if __name__ == "__main__":
    main()
