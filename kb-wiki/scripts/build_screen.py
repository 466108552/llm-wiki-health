#!/usr/bin/env python3
"""关注池筛选 —— L5 排序层（四层漏斗 L0–L3 + 统一五维打分）。

## 为什么需要这一层

知识库里已经有两张矩阵，都**不做排序**：

  · `04-meta/dimension-matrix.md`  M 层：生意 × 10 维，**池内百分位**
  · `04-meta/qiankun-matrix.md`    Q 层：日内 × 7 项，**行为分布，不入综合分**
  · `12-stock-views/`              聚合视图：只搬运结论，不比较

分位是「在这 85 只里排第几」，不是「够不够格」。全池都烂时第一名也是「相对最好」。
所以必须有第三张表：**绝对阈值 + 一票否决 + 分档**，才回答得了
「现在该研究谁」以及更重要的「现在是不是一个都不该碰」。

## 四层漏斗

  L0 候选池   关注池 T1（universe.csv，28 家）—— 不做全市场（R4 不追噪音）
  L1 一票否决 命中任一 → 不进榜，进「被否决清单」（附条款与数据）
  L2 五维打分 景气 / 盈利质量 / 现金与杠杆 / 估值 / 位置，各 0–2 分，满分 10
  L3 分档     A ≥8 进决策流程 ｜ B 6–7 观察 ｜ C ≤5 出池观察

## 输出

  · `08-reviews/monthly/screen-YYYY-MM.md`   当期榜单（人看的一页）
  · `04-meta/screen/{code}.json`             单只明细（含原始值和每维得分理由）
  · `04-meta/screen/history.csv`             每次运行的快照序列（append，同日覆盖）
  · 每只标的页 `## 可比筛选指标`（AUTO:SCREEN 标记区，幂等）

## 三条红线（本层的边界）

  1. **排序 ≠ 买入**。榜单只回答「谁最值得研究」。买入还要过双闸门
     （价值确认 + 九法时机），本脚本不碰时机、不产价格。
  2. **缺数据记 `—`，不补中性分**。`v2/v4/v5-减持` 三条否决条款没有数据源，
     页面必须写「漏检」，不能默认「通过」—— 漏检写成通过是最贵的错误。
  3. **A 档 0 只是合法结论**。全部 ≤5 时结论就是「现在不投」，不硬凑、
     不为了出一只而调阈值。调阈值可以，但要在 `screen-rules.yaml` 留痕。
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "wiki" / "06-invest"
META = INV / "04-meta"
ASSETS = INV / "02-assets"
REVIEW = INV / "08-reviews" / "monthly"
OUT_DIR = META / "screen"
HISTORY = OUT_DIR / "history.csv"
CFG = ROOT / "config" / "screen-rules.yaml"

MARK_START = "<!-- AUTO:SCREEN:START -->"
MARK_END = "<!-- AUTO:SCREEN:END -->"
TITLE = "## 可比筛选指标"

DASH = "—"
DIM_ORDER = ("s1", "s2", "s3", "s4", "s5")
DIM_SHORT = {"s1": "景气", "s2": "质量", "s3": "现金", "s4": "估值", "s5": "位置"}


# ------------------------------------------------------------------ 基础
def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def f1(v):
    return DASH if v is None else f"{v:.1f}"


def f2(v):
    return DASH if v is None else f"{v:.2f}"


def sgn(v, nd=1):
    """带符号百分数。|v|<1 时多给一位 —— 「-0.0%」看不出是 -0.02 还是 -0.04。"""
    if v is None:
        return DASH
    n = 2 if abs(v) < 1 else nd
    return f"{v:+.{n}f}%"


def pct(v, nd=0):
    return DASH if v is None else f"{v:.{nd}f}%"


# ------------------------------------------------------------------ 池
def load_pool(cfg: dict) -> list[dict]:
    """L0：关注池 = T1（28 家）。排序只在这 28 家里做 —— T2 没有足够锚点，拉进来
    会稀释基准（R4 不追噪音：维护不了 106 家的锚点）。

    但**打分本身对全池 85 只都算**：标的页需要同构的可比指标块，
    否则「池内可比」在页面上就断了一半（有榜的 28 只有，其余没有）。
    """
    src = ROOT / cfg["pool"]["source"]
    pages = {p.name[:6] for p in ASSETS.glob("*.md") if re.match(r"^\d{6}-", p.name)}
    out, seen = [], set()
    for r in read_csv(src):
        if r.get("non_a") == "True":
            continue
        code = r.get("code") or ""
        if cfg["pool"].get("require_page") and code not in pages:
            continue
        if code in seen:          # universe 里 multi_sector 的票会出现两行，只取第一行
            continue
        seen.add(code)
        out.append({"code": code, "name": r.get("name") or code,
                    "sector_cn": r.get("sector_cn") or "",
                    "tier": r.get("tier") or "T2"})
    return sorted(out, key=lambda x: x["code"])


# ------------------------------------------------------------------ 取数
def latest_cum(code: str) -> dict:
    """最新一期累计报表（三季报 / 半年报 / 年报）。口径统一用累计，不用单季。"""
    rows = read_csv(META / "quarters" / f"{code}-cumulative.csv")
    rows = [r for r in rows if num(r.get("revenue_yi")) is not None]
    return rows[-1] if rows else {}


def last_quarters(code: str, k: int = 2) -> list[dict]:
    rows = read_csv(META / "quarters" / f"{code}-single-quarter.csv")
    rows = [r for r in rows if num(r.get("ocf_yi")) is not None]
    return rows[-k:] if rows else []


def daily(code: str) -> list[dict]:
    return [r for r in read_csv(META / "quotes" / f"{code}-daily.csv")
            if num(r.get("close")) and num(r.get("low"))]


def band(code: str) -> dict:
    return read_json(META / "valuation" / f"{code}-band.json")


def lift_rows(code: str) -> list[tuple[str, float]]:
    """insider.csv 的 lift_recent 里解析「日期 + 解禁占比」。

    这条字段只有解禁，没有减持；减持在 manual-checklist.csv（人工），
    所以 L1-v5 的「减持」半边是漏检的 —— 页面上要写清。
    """
    ins = read_csv(META / "insider" / "insider.csv")
    row = next((r for r in ins if r.get("code") == code), None)
    if not row:
        return []
    txt = row.get("lift_recent") or ""
    # 正则三组依次是：日期、股数、占比 —— 只取日期和占比。
    return [(m.group(1), float(m.group(3)))
            for m in re.finditer(r"(\d{4}-\d{2}-\d{2})\s*解禁([\d.]+)万股?\(([\d.]+)%\)", txt)]


def audit_nonstandard(code: str) -> str | None:
    """从公告标题里找审计非标。找不到 ≠ 审计标准 —— 只有年报期的公告才可信。"""
    rows = read_csv(META / "events" / f"{code}-events.csv")
    for r in rows:
        t = r.get("title") or ""
        for kw in ("保留意见", "无法表示意见", "否定意见"):
            if kw in t:
                return f"{r.get('date', '')} {t[:40]}"
    return None


# ------------------------------------------------------------------ 指标
def metrics_of(code: str, name: str) -> dict:
    cum = latest_cum(code)
    sq = last_quarters(code, 2)
    d = daily(code)
    b = band(code)

    close = num(d[-1]["close"]) if d else None
    lows = [num(r["low"]) for r in d[-243:] if num(r.get("low")) is not None]
    low52 = min(lows) if lows else None
    dist = (close - low52) / low52 * 100 if (close and low52) else None

    w3 = (b.get("windows") or {}).get("3y") or {}
    w1 = (b.get("windows") or {}).get("1y") or {}
    pe3 = w3.get("pe_ttm") or {}
    pb1 = w1.get("pb_mrq") or {}

    rev_yoy = num(cum.get("revenue_yoy_pct"))
    np_yoy = num(cum.get("np_yoy_pct"))
    np_yi = num(cum.get("np_yi"))
    deduct_yi = num(cum.get("deduct_np_yi"))
    ocf = num(cum.get("ocf_yi"))
    inv = num(cum.get("inventory_yi"))
    rev = num(cum.get("revenue_yi"))
    cl_yoy = num(cum.get("contract_liab_yoy_pct"))

    # 扣非占比与净现比：归母 ≤ 0 时两者都无意义（负分母会把符号翻正）。
    loss = np_yi is not None and np_yi <= 0
    deduct_pct = (deduct_yi / np_yi * 100) if (deduct_yi is not None and np_yi and np_yi > 0) else None
    cover = (ocf / np_yi) if (ocf is not None and np_yi and np_yi > 0) else None

    pe = num(pe3.get("current"))
    return {
        "code": code, "name": name,
        "report_date": cum.get("report_date") or "",
        "report_type": cum.get("report_type") or "",
        "rev_yoy": rev_yoy, "np_yoy": np_yoy,
        "np_yi": np_yi, "deduct_yi": deduct_yi, "ocf": ocf,
        "deduct_pct": deduct_pct, "cover": cover, "loss": loss,
        "debt": num(cum.get("debt_ratio_pct")),
        "inv_over_rev": (inv / rev * 100) if (inv is not None and rev) else None,
        "cl_yoy": cl_yoy,
        "pe": pe, "pe3_pct": num(pe3.get("percentile")),
        "pb1_pct": num(pb1.get("percentile")),
        "close": close, "low52": low52, "dist": dist,
        "pe5_pct": num(((b.get("windows") or {}).get("5y") or {}).get("pe_ttm", {}).get("percentile")),
        "sq_ocf": [num(r.get("ocf_yi")) for r in sq],
        "sq_labels": [r.get("quarter") or "" for r in sq],
        "as_of": (b.get("as_of") or (d[-1]["date"] if d else "")),
    }


# ------------------------------------------------------------------ L1 否决
def veto_of(m: dict, cfg: dict) -> tuple[list[dict], list[dict]]:
    """返回 (命中的条款, 已启用但未命中的条款)。未落地的条款不在这里 ——
    它们不是「通过」，是「没查」，由 unchecked_terms() 单独交给页面。"""
    hits, passed = [], []
    rules = {v["id"]: v for v in cfg["veto"] if v.get("implemented")}

    # v1 备货无订单：连续 2 季 OCF 为负 + 存货重 + 合同负债不增，三条并联。
    r1 = rules.get("v1")
    if r1:
        need = r1.get("inventory_over_rev_pct", 30)
        ocf_neg2 = len(m["sq_ocf"]) >= 2 and all(x is not None and x < 0 for x in m["sq_ocf"])
        heavy_inv = m["inv_over_rev"] is not None and m["inv_over_rev"] > need
        no_prepay = m["cl_yoy"] is not None and m["cl_yoy"] <= 0
        detail = "单季 OCF {} / 存货÷营收 {} / 合同负债同比 {}".format(
            "、".join(f"{f1(x)} 亿" for x in m["sq_ocf"]) or DASH,
            pct(m["inv_over_rev"], 1), sgn(m["cl_yoy"], 1))
        if ocf_neg2 and heavy_inv and no_prepay:
            hits.append({"id": "v1", "name": r1["name"], "detail": detail})
        else:
            passed.append({"id": "v1", "name": r1["name"], "detail": detail, "hit": False})

    # v3 审计非标：只能从公告标题找，找不到写作「未见」，不写作「通过」。
    r3 = rules.get("v3")
    if r3:
        found = audit_nonstandard(m["code"])
        if found:
            hits.append({"id": "v3", "name": r3["name"], "detail": found})
        else:
            passed.append({"id": "v3", "name": r3["name"],
                           "detail": "未见非标公告（≠ 审计通过）", "hit": False})

    # v5 解禁：只算未来窗口内的，历史解禁（2011/2013 年那种）不构成风险。
    r5 = rules.get("v5")
    if r5:
        win = r5.get("window_days", 183)
        over = r5.get("pct_over", 2)
        today = date.today()
        end = today + timedelta(days=win)
        fut = [(d, r) for d, r in lift_rows(m["code"])
               if today <= date.fromisoformat(d) <= end]
        total = sum(r for _d, r in fut)
        detail = ("未来 {} 天内解禁 {}".format(win, "、".join(f"{d} {r:g}%" for d, r in fut))
                  if fut else "未来 {} 天内无解禁记录".format(win))
        if total > over:
            hits.append({"id": "v5", "name": r5["name"], "detail": detail})
        else:
            passed.append({"id": "v5", "name": r5["name"], "detail": detail, "hit": False})

    return hits, passed


def unchecked_terms(cfg: dict) -> list[dict]:
    return [v for v in cfg["veto"] if not v.get("implemented")]


# ------------------------------------------------------------------ L2 打分
def _growth_score(v, hi, flat):
    if v is None:
        return None
    if v > hi:
        return 2
    if v > flat:
        return 1
    return 0


def score_of(m: dict, cfg: dict) -> dict:
    d = cfg["dims"]
    g = d["s1"]["growth"]
    s1r = _growth_score(m["rev_yoy"], g["hi_pct"], g["flat_pct"])
    s1p = _growth_score(m["np_yoy"], g["hi_pct"], g["flat_pct"])
    # 景气取两者较差档：增收不增利、增利不增收都该扣分。
    s1 = min([x for x in (s1r, s1p) if x is not None]) if (s1r is not None or s1p is not None) else 0

    q = d["s2"]
    if m["loss"]:
        s2, s2_note = 0, "归母为负（{} 亿），净现比无意义".format(f2(m["np_yi"]))
    elif m["deduct_pct"] is None or m["cover"] is None:
        s2, s2_note = 1, "扣非或净现比缺数"
    elif m["deduct_pct"] < q["deduct"]["lo_pct"] or m["cover"] < q["cash_cover"]["lo"]:
        s2, s2_note = 0, "扣非 {} / 净现比 {}".format(pct(m["deduct_pct"]), f2(m["cover"]))
    elif m["deduct_pct"] >= q["deduct"]["hi_pct"] and m["cover"] >= q["cash_cover"]["hi"]:
        s2, s2_note = 2, "扣非 {} / 净现比 {}".format(pct(m["deduct_pct"]), f2(m["cover"]))
    else:
        s2, s2_note = 1, "扣非 {} / 净现比 {}".format(pct(m["deduct_pct"]), f2(m["cover"]))

    if m["ocf"] is None or m["ocf"] < 0:
        s3, s3_note = 0, "OCF {} 亿".format(f2(m["ocf"]))
    elif m["debt"] is not None and m["debt"] > d["s3"]["debt_cap_pct"]:
        s3, s3_note = 1, "OCF +{} 亿，负债率 {}".format(f2(m["ocf"]), pct(m["debt"], 1))
    else:
        s3, s3_note = 2, "OCF +{} 亿，负债率 {}".format(f2(m["ocf"]), pct(m["debt"], 1))

    e = d["s4"]
    peg = None
    if (m["pe"] is not None and m["np_yoy"] is not None
            and m["np_yoy"] >= e["peg"]["min_growth_pct"]):
        peg = m["pe"] / m["np_yoy"]
    if m["pe3_pct"] is None:
        s4, s4_note = 0, "无 PE（亏损或长期亏损）"
    elif m["pe3_pct"] > e["pe_pct"]["hi"] or (peg is not None and peg > e["peg"]["hi"]):
        s4, s4_note = 0, "PE3y分位 {} / PEG {}".format(pct(m["pe3_pct"]), f2(peg))
    elif m["pe3_pct"] < e["pe_pct"]["lo"] and peg is not None and peg < e["peg"]["lo"]:
        s4, s4_note = 2, "PE3y分位 {} / PEG {}".format(pct(m["pe3_pct"]), f2(peg))
    else:
        s4, s4_note = 1, "PE3y分位 {} / PEG {}".format(
            pct(m["pe3_pct"]), f2(peg) if peg is not None else "—(增速<{}%)".format(
                int(e["peg"]["min_growth_pct"])))

    p = d["s5"]
    if m["dist"] is None:
        s5, s5_note = 1, "无 52 周低点"
    elif m["dist"] > p["dist_pct"]["hi"]:
        s5, s5_note = 0, "距低点 {}".format(pct(m["dist"]))
    elif m["dist"] < p["dist_pct"]["mid"] and m["pb1_pct"] is not None and m["pb1_pct"] < p["pb_pct_cap"]:
        s5, s5_note = 2, "距低点 {} / PB分位 {}".format(pct(m["dist"]), pct(m["pb1_pct"]))
    else:
        s5, s5_note = 1, "距低点 {} / PB分位 {}".format(pct(m["dist"]), pct(m["pb1_pct"]))

    scores = {"s1": s1, "s2": s2, "s3": s3, "s4": s4, "s5": s5}
    notes = {"s1": "营收 {} / 归母 {}".format(sgn(m["rev_yoy"]), sgn(m["np_yoy"])),
             "s2": s2_note, "s3": s3_note, "s4": s4_note, "s5": s5_note}
    w = cfg.get("weights") or {}
    total = sum(scores[k] * (w.get(k, 1) or 1) for k in DIM_ORDER)
    cap = sum(2 * (w.get(k, 1) or 1) for k in DIM_ORDER)
    gr = cfg["grades"]
    grade = "A" if total >= gr["A"] else ("B" if total >= gr["B"] else "C")
    return {"scores": scores, "notes": notes, "peg": peg,
            "total": total, "cap": cap, "grade": grade}


def flip_condition(dims: dict, grade: str) -> str:
    """失效条件：A 档写「什么会让它掉档」，B/C 写「什么才能让它升档」。

    没有这一列，三个月后无法复盘对错 —— 只会记得「当时看着还行」。
    """
    degrade = {
        "s1": "营收或归母同比跌破 15%",
        "s2": "净现比跌破 1.0 或扣非占比跌破 70%",
        "s3": "OCF 转负或负债率升破 65%",
        "s4": "PE 三年分位升破 40% 或 PEG 升破 1",
        "s5": "距 52 周低点扩大到 30% 以上",
    }
    upgrade = {
        "s1": "营收与归母同比同时回到 3% 以上",
        "s2": "扣非占比 ≥70% 且净现比 ≥1",
        "s3": "OCF 转正",
        "s4": "PE 三年分位跌破 40% 且 PEG <1",
        "s5": "PB 分位跌破 40%",
    }
    if grade == "A":
        weak = [k for k in DIM_ORDER if dims[k] == 2][:2]
        return "；".join(degrade[k] for k in weak) or "五维无一满分，先补弱势维"
    weak = [k for k in DIM_ORDER if dims[k] == 0][:2]
    return "；".join(upgrade[k] for k in weak) or "无 0 分维，补任一 1 分维即可"


def reason_of(m: dict, res: dict) -> str:
    """一句话理由必须把「为什么是这个分」说清。

    景气取营收与归母的较差档，所以两个数都要露出来 ——
    只写营收 +16% 而景气 0 分（因为归母 -24%），读者会以为算错。
    """
    peg = res.get("peg")
    return "营收 {} / 归母 {} / 净现比 {} / PE3y {}（PEG {}）/ 距低 {}".format(
        sgn(m["rev_yoy"]), sgn(m["np_yoy"]),
        "亏损" if m["loss"] else f2(m["cover"]),
        pct(m["pe3_pct"]), f2(peg) if peg is not None else DASH, pct(m["dist"]))


def next_check(report_date: str) -> str:
    """下次定期报告的最晚披露日（保守取法定上限）。"""
    try:
        y, mo = int(report_date[:4]), int(report_date[5:7])
    except (ValueError, TypeError):
        return DASH
    if mo == 12:
        return f"{y + 1}-04-30"     # 年报 → 次年一季报
    if mo == 9:
        return f"{y + 1}-04-30"     # 三季报 → 年报
    if mo == 6:
        return f"{y}-10-31"         # 半年报 → 三季报
    if mo == 3:
        return f"{y}-08-31"         # 一季报 → 半年报
    return DASH


# ------------------------------------------------------------------ 单只汇总
def collect_one(row: dict, cfg: dict) -> dict:
    m = metrics_of(row["code"], row["name"])
    hits, passed = veto_of(m, cfg)
    res = score_of(m, cfg)
    return {"code": m["code"], "name": m["name"], "sector": row.get("sector_cn", ""),
            "tier": row.get("tier", "T2"),
            "metrics": m, "veto": hits, "veto_pass": passed, "result": res,
            "flip": flip_condition(res["scores"], res["grade"]),
            "reason": reason_of(m, res),
            "next_check": next_check(m["report_date"]),
            "short": [DIM_SHORT[k] for k in DIM_ORDER if res["scores"][k] == 0]}


# ------------------------------------------------------------------ 渲染：标的页
def render_page_block(rec: dict, cfg: dict) -> str:
    m, r = rec["metrics"], rec["result"]
    L = [MARK_START, TITLE, "",
         "> 同构口径（`config/screen-rules.yaml`）：这一节字段对全池完全一致，"
         "所以能横向排序 —— 定制的判断锚点做不到这件事。"
         "分数只回答「谁最值得研究」，**不构成买卖建议**（R1）。",
         "",
         "| 维度 | 分 | 本股实际值 |",
         "|:--|:--:|:--|"]
    for k in DIM_ORDER:
        L.append("| {} | {} | {} |".format(
            DIM_SHORT[k], r["scores"][k], r["notes"][k]))
    L += ["| **合计** | **{}/{}** | **{} 档**{} |".format(
        r["total"], r["cap"], r["grade"],
        "；短板 " + "·".join(rec["short"]) if rec["short"] else "")]

    if rec["veto"]:
        L.append("")
        L.append("> ⛔ **L1 否决命中**：{} —— 不进榜。".format(
            "；".join(f"{h['name']}（{h['detail']}）" for h in rec["veto"])))
    else:
        L.append("")
        L.append("> L1 否决未命中：{}。未落地条款（漏检）见 "
                 "[[wiki/06-invest/08-reviews/monthly/screen-{}\\|本期榜单]]。".format(
                     "；".join(f"{p['name']} {p['detail']}" for p in rec["veto_pass"][:2]),
                     date.today().strftime("%Y-%m")))
    label = "失效条件" if r["grade"] == "A" else "升级条件"
    extra = ""
    if r["grade"] == "A" and rec["short"]:
        extra = "（带短板 {}，靠其他维撑上来，先看短板能不能接受）".format("·".join(rec["short"]))
    L += ["",
          "> {}：{}{}。复查日 {}（下次财报最晚披露），榜单每月重跑。".format(
              label, rec["flip"], extra, rec["next_check"]),
          "> 数据时点 {}（{}）；行情 {}。口径：累计报表同比，非单季。".format(
              rec["metrics"]["report_date"], rec["metrics"]["report_type"],
              rec["metrics"]["as_of"]),
          MARK_END]
    return "\n".join(L)


def inject_page(code: str, block: str, dry: bool) -> str:
    page = next(iter(sorted(ASSETS.glob(f"{code}-*.md"))), None)
    if page is None or not block:
        return "skip"
    text = page.read_text(encoding="utf-8")
    rx = re.compile(re.escape(MARK_START) + r".*?" + re.escape(MARK_END), re.S)
    if rx.search(text):
        out = rx.sub(lambda _m: block, text)
    else:
        # 插在 M 层维度画像之后 —— 两层相邻，读者能直接对照「分位」与「绝对档」。
        anchor = None
        m = re.search(r"<!-- AUTO:DIMS:END -->\s*\n", text)
        if m:
            anchor = m.end()
        else:
            m2 = re.search(r"^## 判断与验证锚点\s*$", text, re.M)
            if m2:
                anchor = m2.start()
            else:
                m3 = re.search(r"^## 关联\s*$", text, re.M)
                if m3:
                    anchor = m3.start()
        if anchor is None:
            return "skip"
        out = text[:anchor] + "\n" + block + "\n" + text[anchor:]
    out = re.sub(r"\n{4,}", "\n\n\n", out)
    if out == text:
        return "same"
    if not dry:
        page.write_text(out, encoding="utf-8")
    return "ok"


# ------------------------------------------------------------------ 渲染：榜单页
def render_board(recs: list[dict], cfg: dict) -> str:
    today = date.today()
    ok = [r for r in recs if not r["veto"]]
    killed = [r for r in recs if r["veto"]]
    by_grade = {g: [r for r in ok if r["result"]["grade"] == g] for g in ("A", "B", "C")}
    for g in by_grade:
        by_grade[g].sort(key=lambda x: (-x["result"]["total"], x["code"]))
    data_date = max((r["metrics"]["report_date"] for r in recs), default=DASH)
    quote_date = max((r["metrics"]["as_of"] for r in recs), default=DASH)

    L = [
        "---",
        f'title: "{today.strftime("%Y-%m")} 关注池筛选榜单"',
        "aliases: [screen, 月度榜单, 关注池筛选]",
        "tags: [kind:index, invest:screening, meta:auto]",
        f"created: {today.isoformat()}",
        f"updated: {today.isoformat()}",
        "status: published",
        "type: index",
        "layer: L5",
        "domain: portfolio",
        "member: family",
        "confidence: high",
        "---",
        "",
        f"# {today.strftime('%Y-%m')} 关注池筛选榜单",
        "",
        f"> [!NOTE] L5 排序层：**{len(ok)} 只走完漏斗**（池内 {len(recs)} 只，"
        f"否决 {len(killed)} 只）→ **A {len(by_grade['A'])} / B {len(by_grade['B'])} / "
        f"C {len(by_grade['C'])}**。财报数据 {data_date}，行情 {quote_date}。"
        "榜单只回答「谁最值得研究」，**不构成买卖建议**（R1）；买入还要过双闸门"
        "（价值确认 + 九法时机）。",
        "",
        "## 1. 榜单",
        "",
        "| 档 | 代码 | 名称 | 总分 | 景气 | 质量 | 现金 | 估值 | 位置 | 短板 "
        "| 一句话理由 | 失效/升级条件 | 复查日 |",
        "|:--:|:--|:--|--:|:--:|:--:|:--:|:--:|:--:|:--|:--|:--|:--|",
    ]
    for g in ("A", "B", "C"):
        for r in by_grade[g]:
            res = r["result"]
            L.append("| **{}** | {} | {} | **{}** | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                g, r["code"], r["name"], res["total"],
                *[res["scores"][k] for k in DIM_ORDER],
                "·".join(r["short"]) or "—",
                r["reason"], r["flip"], r["next_check"]))
    if not by_grade["A"]:
        L += ["", "> **本期 A 档 0 只** —— 这不是脚本失败，是结论：当前没有任何一只"
                  "同时满足五维里的足够多条。见 §5。"]
    L += ["",
          "> 读法：总分只用于**同池横向比较**，等权、未按行业分组。"
          "「短板」列是得 0 分的维度 —— A 档若带短板，说明它靠其他维撑上去的，"
          "必须先看短板能不能接受。分档阈值在 `config/screen-rules.yaml`，可改，改了要留痕。",
          "",
          "## 2. 被否决清单（L1 一票否决）",
          ""]
    if killed:
        L += ["| 代码 | 名称 | 命中条款 | 数据 |", "|:--|:--|:--|:--|"]
        for r in killed:
            for h in r["veto"]:
                L.append(f"| {r['code']} | {r['name']} | {h['id']} {h['name']} | {h['detail']} |")
    else:
        L.append("本期 **无** 标的命中已启用的 3 条否决条款（v1 备货无订单 / "
                 "v3 审计非标 / v5 解禁）。注意这只说明「这 3 条没触发」，"
                 "不等于「公司干净」—— 未落地的 2 条见 §3。")
    L += ["",
          "## 3. 未落地条款（漏检范围，必须知道）",
          "",
          "| 条款 | 规则 | 为什么没跑 |",
          "|:--|:--|:--|"]
    for v in unchecked_terms(cfg):
        L.append(f"| {v['id']} {v['name']} | {v['rule']} | {v.get('why', '')} |")
    miss = unchecked_terms(cfg)
    L += ["",
          "> 这 {} 条是本榜的**盲区**（另加 v5 的**减持半边** —— 自动源只有解禁，"
          "减持只有人工清单、脚本不读）。把没查的写成「通过」是最贵的错误，所以单列。".format(
              len(miss)),
          "",
          "## 4. 五维口径（每只股票都必须有数，不存在「待核」）",
          "",
          "| 维度 | 0 分 | 1 分 | 2 分 |",
          "|:--|:--|:--|:--|",
          "| 景气 | 营收或归母同比 ≤ 3% | 3–15% | > 15% |",
          "| 盈利质量 | 扣非 <50% 或 净现比 <0.5 或 归母为负 | 其余 | 扣非 ≥70% 且 净现比 ≥1 |",
          "| 现金与杠杆 | OCF < 0 | OCF>0 但负债率 >65% | OCF>0 且负债率 ≤65% |",
          "| 估值 | PE 三年分位 >70% 或 PEG >2 | 其余 | 分位 <40% 且 PEG <1 |",
          "| 位置 | 距 52 周低点 >50% | 30–50%，或 <30% 但 PB 分位 ≥40% | <30% 且 PB 分位 <40% |",
          "",
          "> 四处口径决定，与常见写法不同，逐条说明理由：",
          "> **① 景气取营收与归母的较差档**。只看营收会漏掉「增收不增利」（如营收 +0% 但归母 −4%），"
          "只看归母会漏掉「增利不增收」。取 min 才能同时抓住两头。",
          "> **② 盈利质量只留扣非与净现比，不掺净利增速**。把「净利负增」算进质量，"
          "会和景气维重复扣分，一个坏消息罚两次。成长归景气、杠杆归现金维、质量只看「利润是不是真的」。",
          "> **③ 景气设 3% 死区**。0.01% 的同比落在「0–15%」区间本该得 1 分，"
          "但那就是停滞；没有死区，「零增长」会和「增长 12%」同分。",
          "> **④ PEG 只在净利增速 ≥5% 时有效**。增速 1% 时 PEG=20 不是「贵」，是分母趋零，"
          "用它否决会系统性误杀低增速股。无效时 PEG 记 `—`，估值维只用分位、上限 1 分。",
          "",
          "## 5. 分档解读与空仓说明",
          ""]

    a = by_grade["A"]
    if a:
        L.append("**A 档 {} 只**：{}。".format(
            len(a), "、".join(f"{r['name']}（{r['result']['total']} 分）" for r in a)))
        flagged = [r for r in a if r["short"]]
        if flagged:
            L += ["",
                  "⚠️ **A 档里带短板的**：{}。它们靠其他维撑进 A，短板是 0 分不是 1 分 —— "
                  "研究时先回答「这个短板能不能接受」，否则分数会掩盖它。".format(
                      "、".join(f"{r['name']}（{'·'.join(r['short'])}）" for r in flagged))]
    else:
        L.append("**A 档 0 只 —— 本期结论就是「不投」。** 全部标的都 ≤7 分时，"
                 "正确动作是空仓等待，而不是在 B 档里硬挑一只凑数。这是合法结论，不是筛选失败。")
    b = by_grade["B"]
    if b:
        L.append("")
        L.append("**B 档 {} 只（观察，等触发条件）**：{}。".format(
            len(b), "、".join(r["name"] for r in b)))
    L += ["",
          "> 档位不是质量评级，是**动作分级**：A = 进入深度研究/决策流程；"
          "B = 留在池里等触发条件（看每行「失效/升级条件」）；C = 出池观察，"
          "下一期重算时不优先花时间。**C 档不代表公司差**，只代表它当前不满足这五条。",
          "",
          "## 6. 快照与复盘",
          "",
          "每次运行都会把当期结果追加到 `04-meta/screen/history.csv`（同日覆盖，不重不漏），"
          "字段含每维得分与原始指标。复盘时用它回答三个问题：",
          "",
          "1. 上期 A 档这三个月涨了还是跌了？（对照 `04-meta/quotes/` 日线）",
          "2. 上期 C 档有没有打脸？（升级了吗，为什么升级前没看见）",
          "3. 哪一维的 0 分后来被证明是错的？（那一维的阈值就该改）",
          "",
          "> **没有快照，权重永远是拍脑袋的。** 权重现在是等权，"
          "攒够 20–30 次榜单样本再谈加权 —— 一上来就设 30%/25% 等于用想象校准。",
          "",
          "## 关联",
          "- [[wiki/06-invest/04-meta/dimension-matrix|抽象维度矩阵（M 层·生意，池内分位）]]",
          "- [[wiki/06-invest/04-meta/qiankun-matrix|九法维度矩阵（Q 层·日内，不入综合分）]]",
          "- [[wiki/06-invest/04-meta/depth-audit|深度与证据审计]]",
          "- [[wiki/06-invest/08-reviews/monthly/_index|月复盘索引]]",
          "- [[wiki/06-invest/00-dashboard|投资总览]]",
          ""]
    return "\n".join(L)


# ------------------------------------------------------------------ 写盘
def write_outputs(recs: list[dict], cfg: dict, dry: bool) -> dict:
    today = date.today()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    for r in recs:
        payload = {
            "code": r["code"], "name": r["name"], "sector": r["sector"],
            "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "grade": r["result"]["grade"], "total": r["result"]["total"],
            "scores": r["result"]["scores"], "notes": r["result"]["notes"],
            "peg": r["result"]["peg"], "veto": r["veto"],
            "veto_pass": r["veto_pass"],
            "unchecked_terms": [v["id"] for v in unchecked_terms(cfg)],
            "flip": r["flip"], "next_check": r["next_check"],
            "metrics": r["metrics"],
        }
        if not dry:
            (OUT_DIR / f"{r['code']}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    # history：同一天重跑覆盖当天、不覆盖历史日期 —— 快照要能对得上「当时说了什么」。
    head = ["date", "code", "name", "grade", "total", "s1", "s2", "s3", "s4", "s5",
            "rev_yoy", "np_yoy", "deduct_pct", "cover", "debt_pct", "ocf_yi",
            "pe", "pe3_pct", "pb1_pct", "dist_pct", "report_date", "veto"]
    old = [r for r in read_csv(HISTORY) if r.get("date") != today.isoformat()]
    if not dry:
        with HISTORY.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=head)
            w.writeheader()
            for r in old:
                w.writerow({k: r.get(k, "") for k in head})
            for r in recs:
                m, res = r["metrics"], r["result"]
                w.writerow({
                    "date": today.isoformat(), "code": r["code"], "name": r["name"],
                    "grade": res["grade"], "total": res["total"],
                    **{k: res["scores"][k] for k in DIM_ORDER},
                    "rev_yoy": m["rev_yoy"], "np_yoy": m["np_yoy"],
                    "deduct_pct": m["deduct_pct"], "cover": m["cover"],
                    "debt_pct": m["debt"], "ocf_yi": m["ocf"],
                    "pe": m["pe"], "pe3_pct": m["pe3_pct"], "pb1_pct": m["pb1_pct"],
                    "dist_pct": m["dist"], "report_date": m["report_date"],
                    "veto": "|".join(h["id"] for h in r["veto"]),
                })

    board = render_board(recs, cfg)
    path = REVIEW / f"screen-{today.strftime('%Y-%m')}.md"
    if not dry:
        path.write_text(board, encoding="utf-8")
    return {"board": path, "history_rows": len(old) + len(recs)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-pages", action="store_true", help="只出榜单，不改标的页")
    ap.add_argument("--code", help="只跑一只（调试用，仍会重写榜单）")
    a = ap.parse_args()

    cfg = yaml.safe_load(CFG.read_text(encoding="utf-8"))
    pool = load_pool(cfg)
    if a.code:
        pool = [p for p in pool if p["code"] == a.code]
    if not pool:
        print("池为空：检查 universe.csv 与标的页", file=sys.stderr)
        return 1

    allrecs = [collect_one(p, cfg) for p in pool]
    tier = cfg["pool"]["tier"]
    recs = [r for r in allrecs if r["tier"] == tier]
    st = write_outputs(recs, cfg, a.dry_run)

    ok = sum(1 for r in recs if not r["veto"])
    tally = {}
    for r in recs:
        if not r["veto"]:
            tally[r["result"]["grade"]] = tally.get(r["result"]["grade"], 0) + 1
    dist = " / ".join(f"{g} {tally.get(g, 0)}" for g in ("A", "B", "C"))

    note = "  [dry-run]" if a.dry_run else ""
    print(f"榜单池 {len(recs)} 只（全池打分 {len(allrecs)} 只）→ 走完漏斗 {ok} 只，"
          f"否决 {len(recs) - ok} 只；{dist}{note}")
    print(f"榜单 {st['board'].relative_to(ROOT)}；history {st['history_rows']} 行")

    if not a.no_pages:
        tally_pg = {"ok": 0, "same": 0, "skip": 0}
        for r in allrecs:
            s = inject_page(r["code"], render_page_block(r, cfg), a.dry_run)
            tally_pg[s] = tally_pg.get(s, 0) + 1
        print("标的页 " + " / ".join(f"{k} {v}" for k, v in tally_pg.items()))

    med = statistics.median([r["result"]["total"] for r in recs]) if recs else 0
    print(f"总分中位 {med:.0f}，最高 {max(r['result']['total'] for r in recs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
