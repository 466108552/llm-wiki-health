#!/usr/bin/env python3
"""抽象维度矩阵 —— 把 22 只标的放进同一把尺子。

## 解决的问题

原有审计数的是「页面上有没有某一节」，23 项里混了两类东西：

  · 通用项（毛利率序列、估值分位）—— 任何标的都算得出
  · 证据项（客户前五明细、分产品出货量）—— 只有深页、只有某些行业有

同一把尺子量两类东西，结果是深页 23/23、骨架页 19/23，看起来像「谁做得不够」，
实际是尺子不可比。本脚本按 `config/dimension-framework.yaml` 定义的 10 个抽象维度
重算：不问你有没有客户明细，只问「收入有多集中」；不问你有没有在手订单，
只问「预收覆盖了多少营收」。缺证据就降级，维度照样成立。

## 输出

  · `04-meta/dimension-matrix.md`      22 × 10 矩阵 + 分维排名 + 口径说明
  · `04-meta/dimensions/{code}.json`   单只明细（含原始值、分位、置信度）
  · 每只标的页 `## 维度画像`（AUTO:DIMS 标记区，幂等）

## 三条红线

  1. **分位是池内相对位置，不是绝对好坏**。22 只里排第 1 只是「在这 22 只里靠前」。
  2. **缺数据记 `—`，不补 0**。补 0 等于把「查不到」判成「差」，会把骨架页系统性压低。
  3. **不给综合分排名当结论**。综合分只表示「十个维度合起来在这池里的位置」，
     任何单一维度都可能是决定性因素 —— 页面里排名只作索引，不作推荐。
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from datetime import datetime, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "wiki" / "06-invest"
META = INV / "04-meta"
ASSETS = INV / "02-assets"
OUT_JSON = META / "dimensions"
MATRIX_MD = META / "dimension-matrix.md"
CFG = ROOT / "config" / "dimension-framework.yaml"

MARK_START = "<!-- AUTO:DIMS:START -->"
MARK_END = "<!-- AUTO:DIMS:END -->"
DIMS_TITLE = "## 维度画像"
DASH = "—"


# ------------------------------------------------------------------ 基础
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


def num(v):
    if v is None or v == "":
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x


def f2(v, nd=2, suffix=""):
    return DASH if v is None else f"{v:,.{nd}f}{suffix}"


def sig(v, nd=2):
    return DASH if v is None else f"{v:+.{nd}f}"


# ------------------------------------------------------------------ 取数
def codes_of_pool(pat: str) -> list[str]:
    rx = re.compile(pat)
    out = []
    for p in sorted(ASSETS.glob("*.md")):
        if rx.match(p.name):
            out.append(p.stem.split("-")[0])
    return out


def latest_annual(code: str, k: int = 3) -> list[dict]:
    rows = [r for r in _csv(META / "financials" / "annual.csv") if r.get("code") == code]
    rows.sort(key=lambda r: r.get("year") or "")
    return rows[-k:]


def latest_cum(code: str) -> dict:
    rows = _csv(META / "quarters" / f"{code}-cumulative.csv")
    if not rows:
        return {}
    rows.sort(key=lambda r: r.get("report_date") or "")
    return rows[-1]


def segs_latest(code: str) -> list[dict]:
    rows = _csv(META / "segments" / f"{code}-segments.csv")
    if not rows:
        return []
    dates = [r.get("date") or "" for r in rows]
    d = max(dates)
    same = [r for r in rows if r.get("date") == d]
    # 分部维度各家叫法不同：按产品 / 按行业 / 按业务 / 按应用，都能当业务线算 HHI；
    # 只有「按地区」会把 HHI 算歪（同一个产品卖给几个大区，会被当成多元化）。
    # 旧版硬性要求 dim 含「产品」，于是只按行业披露的公司（如国盾量子把量子计算/通信/测量
    # 记成「按行业」）被判成「缺生意结构维度」——那是假缺口，不是没数据。
    cand = [r for r in same if "地区" not in (r.get("dim") or "")]
    for key in ("产品", "行业", "业务", "应用"):
        pick = [r for r in cand if key in (r.get("dim") or "")]
        if pick:
            return pick
    return cand


def cust_latest(code: str) -> dict:
    d = _json(META / "orders" / f"{code}-customers.json")
    ps = [p for p in (d.get("periods") or []) if (p.get("customers") or {}).get("top5_ratio_pct")]
    if not ps:
        return {}
    ps.sort(key=lambda p: p.get("report_date") or "")
    return ps[-1]


def anchors_of(code: str) -> tuple[int, int]:
    page = next(iter(sorted(ASSETS.glob(f"{code}-*.md"))), None)
    if page is None:
        return 0, 0
    text = page.read_text(encoding="utf-8")
    m = re.search(r"^## 判断与验证锚点\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        return 0, 0
    n = ok = 0
    for line in m.group(1).splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 4 or set(cells[0]) <= set("-: "):
            continue
        head = cells[0].strip("`").strip()
        if head in ("id", "", "-", DASH):
            continue
        if not (cells[0].startswith("`") or re.match(r"^[a-z_][a-z0-9_]*$", head)):
            continue
        n += 1
        if "✅" in " ".join(cells):
            ok += 1
    return n, ok


# ------------------------------------------------------------------ 指标计算
def annual_avg(rows: list[dict], key: str, winsor=None):
    vals = []
    for r in rows:
        v = num(r.get(key))
        if v is None:
            continue
        if winsor:
            v = max(min(v, winsor[1]), winsor[0])
        vals.append(v)
    return sum(vals) / len(vals) if vals else None


def cagr(rows: list[dict], key: str):
    vals = [(r.get("year"), num(r.get(key))) for r in rows]
    vals = [(y, v) for y, v in vals if v is not None]
    if len(vals) < 4:
        return None
    (y0, v0), (y1, v1) = vals[0], vals[-1]
    try:
        n = int(y1) - int(y0)
    except (TypeError, ValueError):
        return None
    if n <= 0 or v0 <= 0 or v1 <= 0:
        return None                      # 负基数算 CAGR 无意义，宁缺
    return ((v1 / v0) ** (1.0 / n) - 1) * 100


def count_in(text: str, pat: str) -> int:
    if not text:
        return 0
    return len(re.findall(pat, text))


def insider_row(code: str) -> dict:
    for r in _csv(META / "insider" / "insider.csv"):
        if r.get("code") == code:
            return r
    return {}


def events_of(code: str) -> list[dict]:
    return _csv(META / "events" / f"{code}-events.csv")


def collect_one(code: str, winsor) -> dict:
    ann3 = latest_annual(code, 3)
    cum = latest_cum(code)
    out: dict[str, dict] = {}

    # m1 生意结构
    segs = segs_latest(code)
    m1 = {}
    if segs:
        ratios = [num(s.get("revenue_ratio_pct")) for s in segs]
        ratios = [r / 100.0 for r in ratios if r]
        if ratios:
            hhi = sum(r * r for r in ratios)
            m1["seg_hhi_inv"] = 1 - hhi
    c = cust_latest(code)
    if c:
        top5 = num((c.get("customers") or {}).get("top5_ratio_pct"))
        if top5 is not None:
            m1["cust_top1_inv"] = 1 - top5 / 100.0
    out["m1"] = m1

    # m2 成长性
    m2 = {}
    rc = cagr(latest_annual(code, 4), "revenue_yi")
    if rc is not None:
        m2["rev_cagr3"] = rc
    npc = cagr(latest_annual(code, 4), "net_profit_yi")
    if npc is not None:
        m2["np_cagr3"] = npc
    if cum:
        v = num(cum.get("revenue_yoy_pct"))
        if v is not None:
            m2["rev_yoy_latest"] = v
    out["m2"] = m2

    # m3 盈利能力
    m3 = {}
    for k, src in (("gm_avg3", "gross_margin_pct"),
                   ("nm_avg3", "net_margin_pct"),
                   ("roe_avg3", "roe_weighted_pct")):
        v = annual_avg(ann3, src)
        if v is not None:
            m3[k] = v
    out["m3"] = m3

    # m4 盈利质量
    m4 = {}
    v = annual_avg(ann3, "cash_to_profit", winsor)
    if v is not None:
        m4["ocf_np_avg3"] = v
    v = annual_avg(ann3, "deduct_ratio_pct")
    if v is not None:
        m4["deduct_avg3"] = v
    if cum:
        rev = num(cum.get("revenue_yoy_pct"))
        ar = num(cum.get("receivable_yoy_pct"))
        if rev is not None and ar is not None:
            m4["ar_gap_inv"] = rev - ar
    out["m4"] = m4

    # m5 资产效率
    m5 = {}
    od = _json(META / "orders" / f"{code}-orders.json")
    inv = od.get("inventory_days") or []
    if inv:
        v = num(inv[-1].get("inventory_days"))
        if v is not None:
            m5["inv_days_inv"] = -v
    last_ann = ann3[-1] if ann3 else {}
    v = num(last_ann.get("capex_to_ocf_pct"))
    if v is not None:
        m5["capex_ocf_inv"] = -v
    out["m5"] = m5

    # m6 财务安全
    m6 = {}
    if cum:
        v = num(cum.get("debt_ratio_pct"))
        if v is not None:
            m6["debt_ratio_inv"] = -v
        nd, ta = num(cum.get("net_debt_yi")), num(cum.get("total_assets_yi"))
        if nd is not None and ta:
            m6["net_debt_ratio_inv"] = -(nd / ta * 100)
    out["m6"] = m6

    # m8 估值位置
    m8 = {}
    band = _json(META / "valuation" / f"{code}-band.json")
    w3 = (band.get("windows") or {}).get("3y") or {}
    for key, kk in (("pe_cheap", "pe_ttm"), ("pb_cheap", "pb_mrq")):
        p = num((w3.get(kk) or {}).get("percentile"))
        if p is not None:
            m8[key] = 100 - p
    out["m8"] = m8

    # m9 资本行为
    # 字段名踩过坑：insider.csv 用的是 dividends_recent（不是 dividends），
    # events.csv 的分类列是 category（不是 type）。取错字段不会报错，只会静默算成 0，
    # 结果整列 M9 全是「最差」—— 空值比错值好，但对账时最容易漏。
    m9 = {}
    ins = insider_row(code)
    div_txt = ins.get("dividends_recent") or ""
    if div_txt:
        m9["dividend_n"] = count_in(div_txt, r"10\s*派")
    # 只数「实质性」公告：回购进展/方案、激励计划授予/草案。
    # 「律师事务所关于调整行权价的法律意见书」「监事会审核意见」这类是程序性文件，
    # 同一件事能刷出 4~6 条，直接计数会把 129 条噪音当成「资本行为很积极」。
    n = 0
    seen = 0
    for e in events_of(code):
        t = (e.get("title") or "") + (e.get("category") or "")
        if "回购" in t:
            if "法律意见" not in t and "监事会" not in t and "通知" not in t:
                n += 1
                seen += 1
        elif "激励" in t:
            if ("授予" in t or "草案" in t or "考核" in t) and "法律意见" not in t and "监事会" not in t:
                n += 1
                seen += 1
    if seen:
        m9["buyback_incentive_n"] = n
    out["m9"] = m9

    # m10 证伪强度
    n, ok = anchors_of(code)
    m10 = {}
    if n:
        m10["anchor_n"] = n
        m10["anchor_confirmed_ratio"] = ok / n * 100
    out["m10"] = m10

    return out


# ------------------------------------------------------------------ 分位
def percentile_ranks(values: dict[str, float]) -> dict[str, float]:
    """池内百分位（0–100）。缺失的票不参与排名，也不给分。"""
    items = [(k, v) for k, v in values.items() if v is not None]
    if not items:
        return {}
    items.sort(key=lambda t: t[1])
    n = len(items)
    if n == 1:
        return {items[0][0]: 50.0}
    out = {}
    for i, (k, _) in enumerate(items):
        out[k] = i / (n - 1) * 100
    return out


# ------------------------------------------------------------------ 主流程
def build() -> dict:
    cfg = yaml.safe_load(CFG.read_text(encoding="utf-8"))
    pool = cfg.get("pool") or {}
    codes = codes_of_pool(pool.get("code_pattern") or r"^\d{6}-")
    dims = cfg.get("dimensions") or []
    guard = cfg.get("guard") or {}
    winsor = guard.get("winsorize") or [-3, 5]
    min_ratio = guard.get("min_metrics_ratio", 0.5)
    min_dims = guard.get("min_dimensions", 6)

    raw = {c: collect_one(c, winsor) for c in codes}

    # m7 相对竞争：依赖池内中位，故在 raw 收齐后补算
    gms = [r["m3"]["gm_avg3"] for r in raw.values() if r["m3"].get("gm_avg3") is not None]
    grs = [r["m2"]["rev_cagr3"] for r in raw.values() if r["m2"].get("rev_cagr3") is not None]
    gm_med = statistics.median(gms) if gms else None
    gr_med = statistics.median(grs) if grs else None
    for c in codes:
        m7 = {}
        gm = raw[c]["m3"].get("gm_avg3")
        if gm is not None and gm_med is not None:
            m7["gm_premium"] = gm - gm_med
        gr = raw[c]["m2"].get("rev_cagr3")
        if gr is not None and gr_med is not None:
            m7["growth_premium"] = gr - gr_med
        raw[c]["m7"] = m7

    # 每个指标池内分位
    pct: dict[str, dict[str, float]] = {}
    for d in dims:
        for mt in d["metrics"]:
            key = mt["key"]
            vals = {c: raw[c].get(d["id"], {}).get(key) for c in codes}
            pct[key] = percentile_ranks(vals)

    # 维度分
    rows = []
    for c in codes:
        dim_scores = {}
        dim_conf = {}
        for d in dims:
            ms = d["metrics"]
            got = [(m["key"], pct[m["key"]].get(c)) for m in ms]
            got = [(k, v) for k, v in got if v is not None]
            if not got or len(got) < len(ms) * min_ratio:
                dim_scores[d["id"]] = None
                dim_conf[d["id"]] = "none"
                continue
            dim_scores[d["id"]] = sum(v for _, v in got) / len(got)
            dim_conf[d["id"]] = "high" if len(got) == len(ms) else "low"
        have = [v for v in dim_scores.values() if v is not None]
        composite = sum(have) / len(have) if len(have) >= min_dims else None
        rows.append({
            "code": c,
            "name": name_of(c),
            "dims": dim_scores,
            "conf": dim_conf,
            "composite": composite,
            "n_dims": len(have),
            "raw": raw[c],
        })

    return {"codes": codes, "dims": dims, "rows": rows,
            "pct": pct, "medians": {"gm": gm_med, "growth": gr_med},
            "guard": guard}


_BAND_CACHE: dict[str, dict] = {}


def band_q(code: str) -> dict:
    """自身历史的估值分位（1y / 3y / 5y），全部从 band.csv 现算。

    为什么不直接读 band.json 的 percentile：那张表只有 pe/pb 两项，没有市值；
    而「PE 分位低到底是跌出来的还是盈利涨出来的」必须拿市值分位交叉验证。
    同一张表里的数字必须同源同窗，混用两份会让读法失效。
    """
    if code in _BAND_CACHE:
        return _BAND_CACHE[code]
    rows = _csv(META / "valuation" / f"{code}-band.csv")
    rows = sorted((r for r in rows if r.get("date") and num(r.get("close"))),
                  key=lambda r: r["date"])
    out: dict = {}
    if len(rows) < 60:
        _BAND_CACHE[code] = out
        return out
    bj = _json(META / "valuation" / f"{code}-band.json")
    asof = bj.get("as_of") or rows[-1]["date"]
    last = rows[-1]
    out["close"] = num(last.get("close"))
    out["pe"] = num(last.get("pe_ttm"))
    out["pb"] = num(last.get("pb_mrq"))
    out["mv"] = num(last.get("total_mv_yi"))
    out["asof"] = asof
    wins = {}
    for label, yrs in (("1y", 1), ("3y", 3), ("5y", 5)):
        try:
            cut = (datetime.strptime(asof, "%Y-%m-%d")
                   - timedelta(days=int(round(365.25 * yrs)))).strftime("%Y-%m-%d")
        except ValueError:
            wins[label] = []
            continue
        wins[label] = [r for r in rows if r["date"] >= cut]

    def q(win, key, cur):
        if cur is None:
            return None
        vals = [num(r.get(key)) for r in win]
        vals = [v for v in vals if v is not None]
        if not vals:
            return None
        return sum(1 for v in vals if v <= cur) / len(vals) * 100

    for key, cur in (("pe", out["pe"]), ("pb", out["pb"]), ("mv", out["mv"])):
        col = {"pe": "pe_ttm", "pb": "pb_mrq", "mv": "total_mv_yi"}[key]
        for label in ("1y", "3y", "5y"):
            out[key + label[0]] = q(wins[label], col, cur)

    ago = wins["1y"][0] if wins["1y"] else None
    if ago:
        out["date_ago"] = ago["date"]
        out["pe_ago"] = num(ago.get("pe_ttm"))
        out["close_ago"] = num(ago.get("close"))
        if out["pe"] and out["pe_ago"] and out["close"] and out["close_ago"]:
            out["d_close"] = (out["close"] / out["close_ago"] - 1) * 100
            eps = out["close"] / out["pe"]
            eps_ago = out["close_ago"] / out["pe_ago"]
            out["d_eps"] = (eps / eps_ago - 1) * 100
            out["d_pe"] = (out["pe"] / out["pe_ago"] - 1) * 100
    _BAND_CACHE[code] = out
    return out


def name_of(code: str) -> str:
    for r in _csv(META / "universe" / "universe.csv"):
        if r.get("code") == code:
            return r.get("name") or code
    for p in sorted(ASSETS.glob(f"{code}-*.md")):
        stem = p.stem
        return stem.split("-", 1)[1] if "-" in stem else code
    return code


# ------------------------------------------------------------------ 渲染
def render_matrix(res: dict) -> str:
    dims, rows = res["dims"], res["rows"]
    n = len(rows)
    hdr = " | ".join(d["id"].upper() for d in dims)
    L = [
        "---",
        f'title: "抽象维度矩阵（{n} 只 × 10 维）"',
        "aliases: [dimension-matrix, 维度矩阵, 抽象维度, 维度覆盖]",
        "tags: [kind:registry, invest:foundation, meta:map]",
        f"created: {datetime.now().strftime('%Y-%m-%d')}",
        f"updated: {datetime.now().strftime('%Y-%m-%d')}",
        "status: published",
        "type: overview",
        "layer: L1",
        "domain: general",
        "member: family",
        "confidence: high",
        "---",
        "",
        f"# 抽象维度矩阵（{n} 只 × 10 维）",
        "",
        f"> 生成：`scripts/build_dimension_matrix.py`（{datetime.now().strftime('%Y-%m-%d %H:%M')}）"
        f"｜口径：`config/dimension-framework.yaml`｜本期池 **{len(rows)} 只**",
        ">",
        f"> **读法**：每个格子是**池内百分位（0–100）**，不是绝对好坏。70 = 在这 {n} 只里排前 30%。",
        "> `—` = 该维数据不足（记缺失，不补 0）；`70*` = 维内只有部分指标有数据（置信度低）。",
        ">",
        "> **综合分只作索引**，不作推荐。任何单一维度都可能是否决项。",
        "",
        "## 1. 维度定义",
        "",
        "| id | 维度 | 它问什么 | 指标 | 方向 |",
        "|:--:|:--|:--|:--|:--|",
    ]
    for d in dims:
        ms = "、".join(m["label"] for m in d["metrics"])
        L.append(f"| **{d['id'].upper()}** | {d['name']} | {d['question']} | {ms} | "
                 f"{'越高越好' if d.get('direction') == 'higher_is_better' else '越低越好'} |")

    L += ["", "## 2. 矩阵", "",
          f"| 代码 | 名称 | {hdr} | 综合 | 维度数 | 短板 |",
          "|:--:|:--|" + ":--:|" * (len(dims) + 3)]

    for r in sorted(rows, key=lambda x: -(x["composite"] if x["composite"] is not None else -1)):
        cells = []
        for d in dims:
            v = r["dims"].get(d["id"])
            if v is None:
                cells.append(DASH)
            else:
                star = "*" if r["conf"].get(d["id"]) == "low" else ""
                cells.append(f"{v:.0f}{star}")
        scored = {k: v for k, v in r["dims"].items() if v is not None}
        weak = min(scored, key=lambda k: scored[k]) if scored else None
        weak_label = next((d["name"] for d in dims if d["id"] == weak), DASH) if weak else DASH
        comp = f"{r['composite']:.1f}" if r["composite"] is not None else DASH
        L.append(f"| {r['code']} | {r['name']} | " + " | ".join(cells) +
                 f" | **{comp}** | {r['n_dims']}/{len(dims)} | {weak_label} |")

    # 分维排名
    L += ["", "## 3. 分维前三 / 后三", ""]
    for d in dims:
        scored = [(r["name"], r["dims"][d["id"]]) for r in rows
                  if r["dims"].get(d["id"]) is not None]
        if len(scored) < 4:
            continue
        scored.sort(key=lambda t: -t[1])
        top = "、".join(f"{n} {v:.0f}" for n, v in scored[:3])
        bot = "、".join(f"{n} {v:.0f}" for n, v in scored[-3:])
        L.append(f"- **{d['id'].upper()} {d['name']}** —— 前：{top}｜后：{bot}")

    # ------------------------------------------------ 估值位置（自身历史）
    L += ["", "## 3. 估值位置：52 周 / 3 年 / 5 年分位", "",
          f"> **与 §2 的 M8 是两个参照系，别混**：M8 是**池内横比**（{n} 只互相排位），"
          "本节是**自身历史**（每只跟自己过去比）。一只票完全可以池内最便宜、"
          "同时在自己 5 年高位 —— 这不矛盾，是两把尺子。", "",
          "> 分位 = 窗口内「不高于当前值」的交易日占比。PE / PB / 市值同源同窗（`band.csv`），"
          "市值分位是关键校验：**PE 低且市值也低 = 跌出来的；PE 低而市值不低 = 盈利涨出来的**。", "",
          "| 代码 | 名称 | PE(TTM) | PE 52周 | PE 3年 | PE 5年 | PB | PB 52周 "
          "| 市值(亿) | 市值52周 | 一年变化：股价 / 盈利 / PE |",
          "|:--|:--|--:|--:|--:|--:|--:|--:|--:|--:|:--|"]
    data = [(band_q(r["code"]).get("pe1"), r, band_q(r["code"])) for r in rows]
    data = [t for t in data if t[2]]
    data.sort(key=lambda t: (t[0] is None, t[0] if t[0] is not None else 999))
    for _, r, b in data:
        def pc(k):
            v = b.get(k)
            return DASH if v is None else "{:.0f}%".format(v)

        # 亏损股 PE 为空不是缺数据，是「分母为负、倍数无意义」——
        # 写成 `—` 会被当成抓取失败，写成「亏损」读者才知道该看 PB。
        pe_s = "亏损" if b.get("pe") is None else f2(b.get("pe"))
        chg = DASH
        if b.get("d_close") is not None:
            chg = "{:+.0f}% / {:+.0f}% / {:+.0f}%".format(
                b["d_close"], b["d_eps"], b["d_pe"])
        elif b.get("close_ago") and b.get("close"):
            d = (b["close"] / b["close_ago"] - 1) * 100
            if b.get("pe") is None:
                chg = "{:+.0f}% / 持续亏损 / —".format(d)
            else:
                chg = "{:+.0f}% / 扭亏（PE 由负转正）/ —".format(d)
        L.append("| {} | {} | {} | **{}** | {} | {} | {} | {} | {} | {} | {} |".format(
            r["code"], r["name"], pe_s, pc("pe1"), pc("pe3"), pc("pe5"),
            f2(b.get("pb")), pc("pb1"), f2(b.get("mv"), 1), pc("mv1"), chg))

    # 分位分布的三个问句，比逐行读 22 条更快
    q1 = [r["name"] for _, r, b in data if (b.get("pe1") or 100) <= 25]
    q9 = [r["name"] for _, r, b in data if (b.get("pe1") or 0) >= 75]
    diverge = []
    for _, r, b in data:
        pe1, mv1 = b.get("pe1"), b.get("mv1")
        if pe1 is None or mv1 is None:
            continue
        if pe1 <= 30 <= mv1:
            diverge.append(r["name"] + "（盈利增厚）")
        elif pe1 >= 70 >= mv1:
            diverge.append(r["name"] + "（盈利收缩）")
    roe_div = []
    for _, r, b in data:
        pe1, pb1 = b.get("pe1"), b.get("pb1")
        if pe1 is None or pb1 is None:
            continue
        if pe1 - pb1 >= 40:
            roe_div.append(r["name"] + "（ROE 下滑）")
        elif pb1 - pe1 >= 40:
            roe_div.append(r["name"] + "（ROE 抬升）")
    L += ["", "**快速读法**", "",
          "- 52 周 PE 分位 **≤25%（历史低位）**：" + ("、".join(q1) or "无"),
          "- 52 周 PE 分位 **≥75%（历史高位）**：" + ("、".join(q9) or "无"),
          "- **PE 与市值分位背离**（低 PE 高市值 = 盈利增厚 / 高 PE 低市值 = 盈利收缩）："
          + ("、".join(diverge) or "无，全部同向"),
          "- **PE 与 PB 分位背离**（`PE = PB ÷ ROE`，两者背离只可能来自 ROE 变动）："
          + ("、".join(roe_div) if roe_div else "无，PE 与 PB 同向，说明 ROE 稳定"),
          "",
          "> 「一年变化」列是归因核心：**股价 -30% / 盈利 +5% / PE -32%** 说明跌出来的是真便宜；"
          "**股价 -20% / 盈利 -30% / PE +14%** 则是越跌越贵，这种低分位不能当安全边际。", ""]

    # 缺失矩阵
    L += ["", "## 5. 哪些维度算不出来，为什么", ""]
    gaps = []
    for d in dims:
        miss = [r["name"] for r in rows if r["dims"].get(d["id"]) is None]
        if miss:
            gaps.append(f"- **{d['id'].upper()} {d['name']}**：{len(miss)} 只算不出 —— "
                        f"{'、'.join(miss[:6])}{' 等' if len(miss) > 6 else ''}")
    L += gaps or ["- 10 维全部可算，无缺口。"]

    L += [
        "",
        "## 6. 口径与局限（必读）",
        "",
        "| 项 | 说明 |",
        "|:--|:--|",
        f"| 分位基准 | **本池 {n} 只**。换池子必须重算，跨池比分位无意义 |",
        "| 缺失处理 | 记 `—` 不补 0。补 0 会把「查不到」判成「差」，系统性压低骨架页 |",
        "| 反向后指标 | 存货周转天数、资产负债率、capex/OCF 取负后参与分位（越低越好） |",
        "| 负基数 | 净利为负时不计 CAGR（数学上无意义），该指标缺席但维度不缺席 |",
        "| 客户前五 | 只覆盖部分标的，缺则 m1 只用产品线 HHI，标 `*` 表示置信度低 |",
        "| 估值分位 | 是**自身历史**位置，不是绝对估值。分位低可能来自盈利下修 |",
        f"| 两套分位 | §2 是**池内横比**（{n} 只排位），§3 是**自身历史**（跟自己比）。"
        "同一只票两处可能给出相反结论，必须分开读 |",
        "| 综合分 | 有分维度的等权平均。少于 6 维有分则不给综合分 |",
        "| **不含九法** | 乾坤九法（日内行为）是 **Q 层**，见 `qiankun-matrix.md`，"
        "**不进本页综合分** —— 日频信号混进年频画像会把「经营烂但日内活跃」的票抬上来 |",
        "",
        f"> 这一层与 `depth-audit.md` 的分工：本页回答「{n} 只放在一起谁在哪」，"
        "depth-audit 回答「单只页面还缺哪些证据」。前者用于横向看，后者用于纵向补。",
        "",
        "> 三层口径全貌：**M 层（本页，生意 × 10 维，有综合分）** · "
        "**Q 层（`qiankun-matrix.md`，日内行为 × 6 项，无综合分）** · "
        "**L 层（`depth-audit.md`，页面证据 23 项 + 锚点）**。三层永不合并加权。",
    ]
    return "\n".join(L) + "\n"


FMT = {
    "seg_hhi_inv": ("产品分散度", lambda v: f"{v:.2f}"),
    "cust_top1_inv": ("前五客户占", lambda v: f"{100 * (1 - v):.0f}%"),
    "rev_cagr3": ("营收 3 年 CAGR", lambda v: f"{v:+.1f}%"),
    "np_cagr3": ("净利 3 年 CAGR", lambda v: f"{v:+.1f}%"),
    "rev_yoy_latest": ("最新营收同比", lambda v: f"{v:+.1f}%"),
    "gm_avg3": ("毛利率 3 年均值", lambda v: f"{v:.1f}%"),
    "nm_avg3": ("净利率 3 年均值", lambda v: f"{v:.1f}%"),
    "roe_avg3": ("ROE 3 年均值", lambda v: f"{v:.1f}%"),
    "ocf_np_avg3": ("OCF/净利 3 年均值", lambda v: f"{v:.2f}x"),
    "deduct_avg3": ("扣非占比 3 年均值", lambda v: f"{v:.1f}%"),
    "ar_gap_inv": ("营收增速领先应收", lambda v: f"{v:+.1f}pct"),
    "inv_days_inv": ("存货周转", lambda v: f"{-v:.0f} 天"),
    "capex_ocf_inv": ("capex/OCF", lambda v: f"{-v:.0f}%"),
    "debt_ratio_inv": ("资产负债率", lambda v: f"{-v:.0f}%"),
    "net_debt_ratio_inv": ("净负债/总资产", lambda v: f"{-v:.1f}%"),
    "gm_premium": ("毛利率较池内中位", lambda v: f"{v:+.1f}pct"),
    "growth_premium": ("增速较池内中位", lambda v: f"{v:+.1f}pct"),
    "pe_cheap": ("PE 便宜度", lambda v: f"{v:.0f}"),
    "pb_cheap": ("PB 便宜度", lambda v: f"{v:.0f}"),
    "dividend_n": ("分红记录", lambda v: f"{v:.0f} 条"),
    "buyback_incentive_n": ("回购/激励公告", lambda v: f"{v:.0f} 条"),
    "anchor_n": ("锚点", lambda v: f"{v:.0f} 条"),
    "anchor_confirmed_ratio": ("已确认", lambda v: f"{v:.0f}%"),
}


def render_page_block(res: dict, code: str) -> str:
    dims, rows = res["dims"], res["rows"]
    r = next((x for x in rows if x["code"] == code), None)
    if r is None:
        return ""
    L = [
        MARK_START,
        DIMS_TITLE,
        "",
        f"> 抽象维度层（`config/dimension-framework.yaml`）：10 维同一口径、池内分位。"
        f"综合 **{f2(r['composite'], 1)}**（{r['n_dims']}/10 维有分）。"
        "分位是池内相对位置，不是绝对好坏。",
        "",
        "| 维度 | 分位 | 关键指标（本股实际值） |",
        "|:--|--:|:--|",
    ]
    for d in dims:
        v = r["dims"].get(d["id"])
        raw = r["raw"].get(d["id"]) or {}
        if d["id"] == "m8":
            # M8 的「便宜度 96」看不出在哪个窗口的什么位置，改写成原始分位。
            # 分位是给人看的刻度，便宜度是给排序用的标量 —— 页面上要前者。
            b = band_q(code)
            segs = []
            if b.get("pe") is not None and b.get("pe1") is not None:
                segs.append("PE {}（52周 {:.0f}% · 3年 {} · 5年 {}）".format(
                    f2(b["pe"]), b["pe1"],
                    DASH if b.get("pe3") is None else "{:.0f}%".format(b["pe3"]),
                    DASH if b.get("pe5") is None else "{:.0f}%".format(b["pe5"])))
            if b.get("pb") is not None and b.get("pb1") is not None:
                segs.append("PB {}（52周 {:.0f}% · 3年 {}）".format(
                    f2(b["pb"]), b["pb1"],
                    DASH if b.get("pb3") is None else "{:.0f}%".format(b["pb3"])))
            star = "*" if r["conf"].get(d["id"]) == "low" else ""
            score = DASH if v is None else "{:.0f}{}".format(v, star)
            L.append("| {} {} | {} | {} |".format(
                d["id"].upper(), d["name"], score,
                "；".join(segs) if segs else "数据不足"))
            continue
        parts = []
        for m in d["metrics"]:
            k = m["key"]
            if k not in raw:
                continue
            label, fn = FMT.get(k, (m["label"], lambda x: f"{x:.2f}"))
            try:
                parts.append(f"{label} {fn(raw[k])}")
            except (TypeError, ValueError):
                continue
        shown = "；".join(parts[:3]) if parts else "数据不足"
        star = "*" if r["conf"].get(d["id"]) == "low" else ""
        score = DASH if v is None else f"{v:.0f}{star}"
        L.append(f"| {d['id'].upper()} {d['name']} | {score} | {shown} |")
    L += [
        "",
        "> 完整矩阵与口径见 [[wiki/06-invest/04-meta/dimension-matrix\|抽象维度矩阵]]。"
        "`*` 表示该维只有部分指标有数据，置信度低。",
        MARK_END,
    ]
    return "\n".join(L)


AUDIT_MD = META / "depth-audit.md"
AUDIT_START = "<!-- AUTO:DIMLAYER:START -->"
AUDIT_END = "<!-- AUTO:DIMLAYER:END -->"


def render_dimlayer(res: dict) -> str:
    """抽象维度层摘要 —— 回填 depth-audit.md，作为比 23 项证据层更上层的口径。"""
    dims, rows = res["dims"], res["rows"]
    comp = [r["composite"] for r in rows if r["composite"] is not None]
    full = sum(1 for r in rows if r["n_dims"] == len(dims))
    L = [
        AUDIT_START,
        "### 2.1 十维度可算性",
        "",
        f"- 池 **{len(rows)} 只 × {len(dims)} 维**：**{full} 只 10/10 全可算**"
        f"（缺维的只有 {'、'.join(r['name'] for r in rows if r['n_dims'] < len(dims)) or '无'}）",
        f"- 综合分区间 **{min(comp):.1f} – {max(comp):.1f}**，中位 **{statistics.median(comp):.1f}**",
        "",
        "| 维度 | 可算 | 低置信 | 池内中位分位 | 口径一句话 |",
        "|:--|:--:|:--:|--:|:--|",
    ]
    for d in dims:
        ok = [r["dims"][d["id"]] for r in rows if r["dims"].get(d["id"]) is not None]
        low = sum(1 for r in rows if r["conf"].get(d["id"]) == "low")
        med = statistics.median(ok) if ok else 0
        L.append(f"| {d['id'].upper()} {d['name']} | {len(ok)}/{len(rows)} | {low} | "
                 f"{med:.0f} | {d['question']} |")

    L += ["", "### 2.2 短板分布（每只最弱的那一维）", "",
          "| 短板维度 | 只数 | 标的 |", "|:--|:--:|:--|"]
    weak_map: dict[str, list[str]] = {}
    for r in rows:
        scored = {k: v for k, v in r["dims"].items() if v is not None}
        if not scored:
            continue
        k = min(scored, key=lambda x: scored[x])
        weak_map.setdefault(k, []).append(r["name"])
    for k, names in sorted(weak_map.items(), key=lambda t: -len(t[1])):
        label = next((d["name"] for d in dims if d["id"] == k), k)
        L.append(f"| {k.upper()} {label} | {len(names)} | {'、'.join(names)} |")

    L += [
        "",
        f"> 短板集中在一两个维度，说明是**池子结构**问题（比如这 {len(rows)} 只里设备/材料类偏多，"
        "资产效率天然偏低），不是某几只做得差。看短板分布比看排名有用。",
        AUDIT_END,
    ]
    return "\n".join(L)


def write_audit(res: dict, dry: bool) -> str:
    if not AUDIT_MD.exists():
        return "no-audit-page"
    text = AUDIT_MD.read_text(encoding="utf-8")
    block = render_dimlayer(res)
    rx = re.compile(re.escape(AUDIT_START) + r".*?" + re.escape(AUDIT_END), re.S)
    if rx.search(text):
        out = rx.sub(block, text)
    else:
        out = text
        ins = re.search(r"^### A\.1 概览\s*$", out, re.M)
        if ins:
            out = out[:ins.start()] + block + "\n\n" + out[ins.start():]
        else:
            out = out.rstrip() + "\n\n" + block + "\n"
    if out == text:
        return "same"
    if not dry:
        AUDIT_MD.write_text(out, encoding="utf-8")
    return "ok"


def inject_page(code: str, block: str, dry: bool) -> str:
    page = next(iter(sorted(ASSETS.glob(f"{code}-*.md"))), None)
    if page is None or not block:
        return "skip"
    text = page.read_text(encoding="utf-8")
    rx = re.compile(re.escape(MARK_START) + r".*?" + re.escape(MARK_END), re.S)
    if rx.search(text):
        out = rx.sub(block, text)
    else:
        anchor = re.search(r"^## 判断与验证锚点\s*$", text, re.M)
        if anchor is None:
            anchor = re.search(r"^## 关联\s*$", text, re.M)
        if anchor is None:
            return "skip"
        out = text[:anchor.start()] + block + "\n\n" + text[anchor.start():]
    out = re.sub(r"\n{4,}", "\n\n\n", out)
    if out == text:
        return "same"
    if not dry:
        page.write_text(out, encoding="utf-8")
    return "ok"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-pages", action="store_true", help="只出矩阵，不改标的页")
    ap.add_argument("--no-audit", action="store_true", help="不回填 depth-audit.md")
    a = ap.parse_args()

    res = build()
    OUT_JSON.mkdir(parents=True, exist_ok=True)

    for r in res["rows"]:
        payload = {
            "code": r["code"], "name": r["name"],
            "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "pool_size": len(res["rows"]),
            "composite": r["composite"], "n_dims": r["n_dims"],
            "dims": {d["id"]: {"name": d["name"], "score": r["dims"].get(d["id"]),
                               "confidence": r["conf"].get(d["id"]),
                               "raw": r["raw"].get(d["id"]) or {}}
                     for d in res["dims"]},
        }
        (OUT_JSON / f"{r['code']}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    md = render_matrix(res)
    if not a.dry_run:
        MATRIX_MD.write_text(md, encoding="utf-8")
    audit_st = "skip" if a.no_audit else write_audit(res, a.dry_run)

    ok = same = skip = 0
    if not a.no_pages:
        for r in res["rows"]:
            st = inject_page(r["code"], render_page_block(res, r["code"]), a.dry_run)
            ok += st == "ok"
            same += st == "same"
            skip += st == "skip"

    comp = [r for r in res["rows"] if r["composite"] is not None]
    print(f"\n池 {len(res['rows'])} 只 · 10 维 · 综合分可算 {len(comp)} 只")
    print(f"矩阵 → {MATRIX_MD.relative_to(ROOT)}")
    print(f"明细 → {OUT_JSON.relative_to(ROOT)}/{{code}}.json（{len(res['rows'])} 份）")
    if not a.no_pages:
        print(f"标的页维度画像：写入 {ok} · 无变化 {same} · 跳过 {skip}")
    print(f"审计页抽象层回填：{audit_st}")
    if comp:
        top = max(comp, key=lambda r: r["composite"])
        print(f"综合分最高：{top['name']} {top['composite']:.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
