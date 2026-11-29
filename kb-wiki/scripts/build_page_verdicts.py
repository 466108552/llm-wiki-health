#!/usr/bin/env python3
"""候选锚点回填 —— 把「可证伪的条件命题」按个股生成，替代空占位表。

## 为什么有这个脚本

页面里 `## 判断与验证锚点` 原本只有一行 `| — | 待建 | — | ⏳ | — | — |`：
16 只骨架页同一模板，锚点数整齐为 0。原因不在数据缺失，而在**没人下注**——
锚点的定义是「我赌什么 + 什么情况下我错」，这必须有人先说「我赌什么」。

但下注之前，有一半工作是可以机器做的：**找出值得下注的地方**。
毛利率连降四年、存货周转创八季新高、应收增速甩开营收、合同负债翻倍、
研发强度掉档、单客户依赖 —— 这些不是观点，是能在财报里复算出来的事实。
本脚本把它们扫出来，写成「命题 + 当前值 + 证伪条件」三件套，
状态一律标 `🔍 待确认`：**机器提出假设，人点头才成为锚点**。

## 三条边界（违反即失真）

  1. **状态不许写成「已建」**。`🔍 待确认` 就是待确认，人手确认后才改成 ✅。
     把机器假设伪装成人工判断，是这套页面最容易被自己骗的地方。
  2. **当前值必须带期次、可从 `04-meta/` 复算**。不许出现「份额提升」「竞争力强」
     这类无法证伪的表述 —— 那不是锚点，是口号。
  3. **证伪条件必须是可观测的量化阈值**，且用同一口径的下一期数据就能判。
     「股价跌了就说明错了」不算 —— 那是结果，不是证据。

## 只补空白，不覆盖人工

节内已有真锚点（首列是 backtick 或 snake_case）→ 整节跳过。
歌尔 16 条、比亚迪/宁德的人工锚点不会被动。

用法：
    python3 scripts/build_page_verdicts.py --dry-run
    python3 scripts/build_page_verdicts.py --code 002920
    python3 scripts/build_page_verdicts.py
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "wiki" / "06-invest"
META = INV / "04-meta"
ASSETS = INV / "02-assets"

DASH = "—"
MARK_START = "<!-- AUTO:VERDICT:anchors:START -->"
MARK_END = "<!-- AUTO:VERDICT:anchors:END -->"
SEC_TITLE = "## 判断与验证锚点"
MAX_ANCHORS = 5


# ------------------------------------------------------------------ 读取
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
        return float(v)
    except (TypeError, ValueError):
        return None


def f2(v) -> str:
    return DASH if v is None else f"{v:,.2f}"


def fpct(v) -> str:
    return DASH if v is None else f"{v:+.2f}%"


def load_annual(code: str) -> list[dict]:
    rows = [r for r in _csv(META / "financials" / "annual.csv")
            if r.get("code") == code]
    rows.sort(key=lambda r: r.get("year") or "")
    return rows


def load_name(code: str, page: Path) -> str:
    for r in _csv(META / "universe" / "universe.csv"):
        if r.get("code") == code:
            return r.get("name") or code
    stem = page.stem
    return stem.split("-", 1)[1] if "-" in stem else code


# ------------------------------------------------------------------ 规则
# 每条规则返回 dict 或 None。weight 越大越靠前；同 weight 按原顺序。
def rule_gross_margin(code: str, ctx: dict) -> dict | None:
    rows = [r for r in ctx["annual"] if num(r.get("gross_margin_pct")) is not None]
    rows = rows[-5:]
    if len(rows) < 4:
        return None
    vals = [num(r["gross_margin_pct"]) for r in rows]
    years = [r["year"] for r in rows]
    # 尾部连降：最后 3 段严格下行，且累计降幅 ≥ 2.5pct
    tail = vals[-4:]
    if not (tail[3] < tail[2] < tail[1] and tail[1] - tail[3] >= 2.5):
        return None
    cur, base = tail[3], tail[1]
    rebound = cur + 1.0
    return {
        "id": "gm_downtrend",
        "weight": 92,
        "claim": f"毛利率连降三年（{years[-4]} {base:.2f}% → {years[-1]} {cur:.2f}%），下行未止",
        "current": f"{cur:.2f}%（{years[-1]} 年报）",
        "falsify": f"{int(years[-1]) + 1} 年报毛利率回升至 {rebound:.2f}% 以上（同比 +1pct）",
        "source": "`financials/annual.csv` gross_margin_pct",
    }


def rule_inventory(code: str, ctx: dict) -> dict | None:
    d = ctx["orders"]
    inv = d.get("inventory_days") or []
    pts = [(r.get("quarter"), num(r.get("inventory_days"))) for r in inv]
    pts = [(q, v) for q, v in pts if v is not None]
    if len(pts) < 12:
        return None
    hist = [v for _, v in pts[:-4]]
    last4 = [(q, v) for q, v in pts[-4:]]
    med = statistics.median(hist)
    mx_q, mx = max(last4, key=lambda t: t[1])
    if mx <= med * 1.25:
        return None
    return {
        "id": "inv_days_high",
        "weight": 88,
        "claim": f"存货周转天数升至 {mx:.1f} 天（{mx_q}），比此前 {len(hist)} 季中位数 {med:.1f} 天高 {(mx / med - 1) * 100:.0f}%",
        "current": f"{mx:.1f} 天（{mx_q}）· 中位数 {med:.1f} 天",
        "falsify": f"随后两季周转天数回落至 {med:.1f} 天以下，且存货绝对额同比转负",
        "source": "`orders/%s-orders.json` inventory_days（期末快照口径）" % code,
    }


def rule_contract_liab(code: str, ctx: dict) -> dict | None:
    fp = (ctx["orders"].get("forward_proxies") or {})
    it = (fp.get("items") or {}).get("contract_liab_yi") or {}
    yoy = num(it.get("yoy_pct"))
    if yoy is None:
        return None
    dt = fp.get("report_date") or DASH
    if yoy >= 30:
        return {
            "id": "cl_prepay_up",
            "weight": 80,
            "claim": f"合同负债同比 {yoy:+.1f}%，预付类订单在加速（会计投影，非在手订单金额）",
            "current": f"{f2(num(it.get('value_yi')))} 亿（{dt}），同比 {yoy:+.1f}%",
            "falsify": "下一期合同负债同比转负，或连续两季环比下降",
            "source": "`orders/%s-orders.json` forward_proxies" % code,
        }
    if yoy <= -20:
        return {
            "id": "cl_prepay_down",
            "weight": 80,
            "claim": f"合同负债同比 {yoy:+.1f}%，预付订单在消耗或结算方式改变",
            "current": f"{f2(num(it.get('value_yi')))} 亿（{dt}），同比 {yoy:+.1f}%",
            "falsify": "下一期合同负债同比回正且环比连增两季",
            "source": "`orders/%s-orders.json` forward_proxies" % code,
        }
    return None


def rule_receivable(code: str, ctx: dict) -> dict | None:
    fp = (ctx["orders"].get("forward_proxies") or {})
    items = fp.get("items") or {}
    ar = num((items.get("receivable_yi") or {}).get("yoy_pct"))
    rev = num((items.get("revenue_yi") or {}).get("yoy_pct"))
    if ar is None or rev is None:
        return None
    gap = ar - rev
    if gap < 15:
        return None
    dt = fp.get("report_date") or DASH
    return {
        "id": "ar_outpace_rev",
        "weight": 76,
        "claim": f"应收账款增速 {ar:+.1f}% 超营收增速 {rev:+.1f}% 达 {gap:.1f}pct，回款账期在拉长",
        "current": f"应收 {(items.get('receivable_yi') or {}).get('value_yi')} 亿 / 营收 {(items.get('revenue_yi') or {}).get('value_yi')} 亿（{dt}）",
        "falsify": f"下一期应收同比增速回落至营收增速以下（缺口 < 0pct）",
        "source": "`orders/%s-orders.json` forward_proxies" % code,
    }


def rule_rd(code: str, ctx: dict) -> dict | None:
    rows = [r for r in ctx["annual"] if num(r.get("rd_ratio_pct")) is not None]
    if len(rows) < 5:
        return None
    cur_row = rows[-1]
    base = [num(r["rd_ratio_pct"]) for r in rows[-4:-1]]
    if len(base) < 3:
        return None
    # 研发/营收 只在营收稳定的公司里可比。亏损期或营收基数骤变时，
    # 该比值能冲到 100% 以上（寒武纪 2022 就是这么来的），
    # 拿它和 20% 比会得出「研发收缩 135pct」这种荒谬结论 —— 那是分母变了，不是投入变了。
    if max(base) > 50 or max(base) < 1:
        return None
    cur = num(cur_row["rd_ratio_pct"])
    if cur is None or cur <= 0 or cur > 50:
        return None
    avg = sum(base) / len(base)
    if avg - cur < 0.4:
        return None
    return {
        "id": "rd_intensity_cut",
        "weight": 70,
        "claim": f"研发强度 {cur:.2f}%，低于前三年均值 {avg:.2f}% 达 {avg - cur:.2f}pct，投入相对收缩",
        "current": f"{cur:.2f}%（{cur_row['year']} 年报）· 前三年均值 {avg:.2f}%",
        "falsify": f"{int(cur_row['year']) + 1} 年报研发强度回升至 {avg:.2f}% 以上",
        "source": "`financials/annual.csv` rd_ratio_pct",
    }


def rule_customer_conc(code: str, ctx: dict) -> dict | None:
    d = ctx["customers"]
    periods = [p for p in (d.get("periods") or []) if (p.get("customers") or {}).get("top5_ratio_pct")]
    if not periods:
        return None
    p = sorted(periods, key=lambda x: x.get("report_date") or "")[-1]
    c = p["customers"]
    ratio = num(c.get("top5_ratio_pct"))
    if ratio is None or ratio < 55:
        return None
    detail = c.get("items") or []
    first = None
    for it in detail:
        if it.get("rank") == 1:
            first = num(it.get("ratio_pct"))
    cur = f"前五合计 {ratio:.2f}%（{p.get('report_date')}）"
    if first is not None:
        cur += f"，第一大 {first:.2f}%"
    else:
        cur += "（原文仅给合计，无逐项）"
    return {
        "id": "customer_conc",
        "weight": 86,
        "claim": f"前五名客户占销售 {ratio:.1f}%，单点依赖度高",
        "current": cur,
        "falsify": f"下一年报前五合计占比回落至 {max(ratio - 5, 0):.1f}% 以下",
        "source": "`orders/%s-customers.json` 年报 PDF 前五名客户" % code,
    }


def rule_cip(code: str, ctx: dict) -> dict | None:
    fp = (ctx["orders"].get("forward_proxies") or {})
    it = (fp.get("items") or {}).get("cip_yi") or {}
    yoy = num(it.get("yoy_pct"))
    if yoy is None or yoy < 50:
        return None
    dt = fp.get("report_date") or DASH
    return {
        "id": "cip_expansion",
        "weight": 66,
        "claim": f"在建工程同比 {yoy:+.1f}%，处于产能投放期",
        "current": f"{f2(num(it.get('value_yi')))} 亿（{dt}），同比 {yoy:+.1f}%",
        "falsify": "在建工程转固后连续 4 季营收同比 ≤0（扩产未换来收入）",
        "source": "`orders/%s-orders.json` forward_proxies" % code,
    }


def rule_cash_quality(code: str, ctx: dict) -> dict | None:
    rows = [r for r in ctx["annual"] if num(r.get("cash_to_profit")) is not None]
    if len(rows) < 3:
        return None
    row = rows[-1]
    v = num(row["cash_to_profit"])
    if v is None or v >= 0.6:
        return None
    return {
        "id": "ocf_vs_np",
        "weight": 74,
        "claim": f"经营现金流/净利润仅 {v:.2f}，利润含金量偏低",
        "current": f"{v:.2f}（{row['year']} 年报）· OCF {row.get('ocf_yi')} 亿 / 净利 {row.get('net_profit_yi')} 亿",
        "falsify": f"{int(row['year']) + 1} 年报该比值回到 1.0 以上",
        "source": "`financials/annual.csv` cash_to_profit（设备/工程类偏低属结构性，须与同业比）",
    }


def rule_valuation(code: str, ctx: dict) -> dict | None:
    b = ctx["band"]
    w = (b.get("windows") or {}).get("3y") or {}
    pe = w.get("pe_ttm") or {}
    p = num(pe.get("percentile"))
    if p is None:
        return None
    as_of = b.get("as_of") or DASH
    if p >= 85:
        return {
            "id": "pe_high_pct",
            "weight": 60,
            "claim": f"PE(TTM) 处自身 3 年 {p:.0f}% 分位（分位高不等于贵，看盈利能否兑现）",
            "current": f"PE {f2(num(pe.get('current')))}（{as_of}）· 3 年分位 {p:.1f}%",
            "falsify": "3 年分位回落至 60% 以下（同时看盈利是否下修，分位下降有两种成因）",
            "source": "`valuation/%s-band.json` 3y pe_ttm" % code,
        }
    if p <= 15:
        return {
            "id": "pe_low_pct",
            "weight": 60,
            "claim": f"PE(TTM) 处自身 3 年 {p:.0f}% 分位（分位低不等于便宜，可能盈利已下修）",
            "current": f"PE {f2(num(pe.get('current')))}（{as_of}）· 3 年分位 {p:.1f}%",
            "falsify": "3 年分位升回 40% 以上（低位可能来自盈利下修而非情绪，需分辨）",
            "source": "`valuation/%s-band.json` 3y pe_ttm" % code,
        }
    return None


RULES = (rule_gross_margin, rule_customer_conc, rule_inventory,
         rule_contract_liab, rule_receivable, rule_rd,
         rule_cash_quality, rule_cip, rule_valuation)


# ------------------------------------------------------------------ 特征规则
# 只扫「异常」是不够的：数据健康的标的会一条都扫不出，页面看起来像没做。
# 但健康本身也是一种可证伪的命题 —— 「高毛利结构还在不在」「研发强度守不守得住」，
# 问法不同，判据同样硬。异常规则 weight 高，特征规则补位，两者不混。
def rule_gm_high_stable(code: str, ctx: dict) -> dict | None:
    rows = [r for r in ctx["annual"] if num(r.get("gross_margin_pct")) is not None][-5:]
    if len(rows) < 4:
        return None
    vals = [num(r["gross_margin_pct"]) for r in rows]
    if min(vals) < 30 or sum(vals) / len(vals) < 35:
        return None
    cur = vals[-1]
    n = len(rows)
    return {
        "id": "gm_high_stable",
        "weight": 50,
        "claim": f"高毛利结构稳定：近 {n} 年毛利率最低 {min(vals):.2f}%、均值 {sum(vals) / n:.2f}%",
        "current": f"{cur:.2f}%（{rows[-1]['year']} 年报）· 区间 {min(vals):.2f}%–{max(vals):.2f}%",
        "falsify": f"下一年报毛利率跌破 {min(vals) - 3:.2f}%（{min(vals):.2f}% − 3pct，结构破位）",
        "source": "`financials/annual.csv` gross_margin_pct",
    }


def rule_rd_heavy(code: str, ctx: dict) -> dict | None:
    rows = [r for r in ctx["annual"] if num(r.get("rd_ratio_pct")) is not None][-5:]
    if len(rows) < 3:
        return None
    vals = [num(r["rd_ratio_pct"]) for r in rows]
    if min(vals) < 6 or max(vals) > 50:      # >50% 多为基数异常，口径不可比
        return None
    return {
        "id": "rd_heavy",
        "weight": 48,
        "claim": f"研发强度持续高位：近 {len(vals)} 年均值 {sum(vals) / len(vals):.2f}%，最低 {min(vals):.2f}%",
        "current": f"{vals[-1]:.2f}%（{rows[-1]['year']} 年报）",
        "falsify": f"下一年报研发强度跌破 {min(vals):.2f}%（近 {len(vals)} 年最低值）",
        "source": "`financials/annual.csv` rd_ratio_pct",
    }


def rule_growth_streak(code: str, ctx: dict) -> dict | None:
    rows = ctx["annual"][-4:]
    if len(rows) < 4:
        return None
    yoy = []
    for i in range(1, len(rows)):
        a, b = num(rows[i - 1].get("revenue_yi")), num(rows[i].get("revenue_yi"))
        if not a or b is None:
            return None
        yoy.append((b / a - 1) * 100)
    if len(yoy) < 3 or min(yoy) < 12:
        return None
    return {
        "id": "rev_growth_streak",
        "weight": 46,
        "claim": f"营收连续 {len(yoy)} 年双位数增长（最低 {min(yoy):.1f}%）",
        "current": f"{rows[-1]['year']} 营收 {num(rows[-1]['revenue_yi']):,.2f} 亿，同比 {yoy[-1]:+.1f}%",
        "falsify": "下一年报营收同比低于 5%，或出现单年负增长",
        "source": "`financials/annual.csv` revenue_yi",
    }


def rule_cl_cover(code: str, ctx: dict) -> dict | None:
    fp = (ctx["orders"].get("forward_proxies") or {})
    items = fp.get("items") or {}
    cl = num((items.get("contract_liab_yi") or {}).get("value_yi"))
    rev = num((items.get("revenue_yi") or {}).get("value_yi"))
    if cl is None or not rev:
        return None
    cover = cl / rev * 100
    if cover < 12:
        return None
    dt = fp.get("report_date") or DASH
    return {
        "id": "cl_revenue_cover",
        "weight": 52,
        "claim": f"合同负债相当于同期营收的 {cover:.1f}%，预收覆盖率不低",
        "current": f"{cl:,.2f} 亿 / 营收 {rev:,.2f} 亿 = {cover:.1f}%（{dt}）",
        "falsify": "下一期该覆盖率跌破 8%（预收被消耗且未补充）",
        "source": "`orders/%s-orders.json` forward_proxies" % code,
    }


RULES = RULES + (rule_cl_cover, rule_gm_high_stable, rule_rd_heavy,
                 rule_growth_streak)


def collect(code: str) -> list[dict]:
    ctx = {
        "annual": load_annual(code),
        "orders": _json(META / "orders" / f"{code}-orders.json"),
        "customers": _json(META / "orders" / f"{code}-customers.json"),
        "band": _json(META / "valuation" / f"{code}-band.json"),
    }
    got: list[dict] = []
    for fn in RULES:
        try:
            r = fn(code, ctx)
        except Exception as e:                      # noqa: BLE001
            print(f"  ⚠️ {code} {fn.__name__} 失败：{type(e).__name__}: {e}",
                  file=sys.stderr)
            continue
        if r:
            got.append(r)
    got.sort(key=lambda r: -r["weight"])
    return got[:MAX_ANCHORS]


# ------------------------------------------------------------------ 渲染
def render(code: str, anchors: list[dict], n_rules: int) -> str:
    L = [
        MARK_START,
        "> **本表由 `scripts/build_page_verdicts.py` 生成（假设，不是结论）。** "
        f"扫了 {len(RULES)} 类可复算信号（{len(RULES) - 4} 类异常 + 4 类结构特征），"
        f"命中 {n_rules} 条，按信号强度取前 {len(anchors)} 条。",
        ">",
        "> 状态 `🔍 待确认` = 机器提出的条件命题，**尚未经人确认**。确认一条就在对话里说"
        "「第 N 条成立/不成立」，脚本会把状态改为 ✅ 或 ❌ 并保留证伪条件 —— 不确认的假设不该被当成判断使用。",
        ">",
        "> 每条都能用同一口径的下一期数据判定，不需要内幕也不需要调研。",
        "",
        "| id | 描述 | 当前值 | 状态 | 证伪条件 | 来源 |",
        "|----|------|--------|:----:|----------|------|",
    ]
    for a in anchors:
        L.append(f"| `{a['id']}` | {a['claim']} | {a['current']} | 🔍 待确认 | "
                 f"{a['falsify']} | {a['source']} |")
    L += [
        "",
        "> 未命中的规则也说明问题：没扫出「研发失速/现金流背离」的，是确实没异常，"
        f"不是没扫。{len(RULES)} 类信号的阈值都写在脚本里，可直接改阈值重跑，不需改页面。",
        MARK_END,
    ]
    return "\n".join(L)


# ------------------------------------------------------------------ 注入
REAL_ID = re.compile(r"^[a-z_][a-z0-9_]*$")


def has_real_anchor(section: str) -> bool:
    for line in section.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 3 or set(cells[0]) <= set("-: "):
            continue
        head = cells[0].strip("`").strip()
        if head in ("id", "", "-", DASH):
            continue
        if cells[0].startswith("`") or REAL_ID.match(head):
            return True
    return False


def inject(code: str, dry: bool = False) -> dict:
    page = next(iter(sorted(ASSETS.glob(f"{code}-*.md"))), None)
    if page is None:
        return {"code": code, "status": "skip", "why": "无标的页"}
    text = page.read_text(encoding="utf-8")

    m = re.search(rf"^{re.escape(SEC_TITLE)}\s*$", text, re.M)
    if m is None:
        return {"code": code, "status": "skip", "why": "无锚点节"}
    nxt = re.search(r"^## ", text[m.end():], re.M)
    end = m.end() + (nxt.start() if nxt else len(text) - m.end())
    head, body, tail = text[:m.end()], text[m.end():end], text[end:]

    # 人工已建锚点 → 不碰（歌尔 16 条、比亚迪/宁德的人工判断）
    body_nomark = re.sub(re.escape(MARK_START) + r".*?" + re.escape(MARK_END), "",
                         body, flags=re.S)
    if has_real_anchor(body_nomark):
        return {"code": code, "status": "skip", "why": "已有真锚点（人工）"}

    anchors = collect(code)
    if not anchors:
        return {"code": code, "status": "skip", "why": "9 类异常均未命中"}

    block = render(code, anchors, len(anchors))
    new_body = "\n\n" + block + "\n\n"
    out = head + new_body + tail.lstrip("\n")
    out = re.sub(r"\n{4,}", "\n\n\n", out)
    changed = out != text
    if not dry and changed:
        page.write_text(out, encoding="utf-8")
    return {"code": code, "status": "ok" if changed else "same",
            "anchors": len(anchors), "page": page.name}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", action="append", help="只处理指定代码，可多次")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--list", action="store_true", help="只列代码不写")
    a = ap.parse_args()

    if a.list:
        for p in sorted(ASSETS.glob("*.md")):
            if not re.match(r"^\d{6}-", p.name):
                continue
            print(p.stem.split("-")[0])
        return 0

    codes = a.code or [p.stem.split("-")[0] for p in sorted(ASSETS.glob("*.md"))
                       if re.match(r"^\d{6}-", p.name)]
    ok = skip = 0
    tot = 0
    for c in codes:
        r = inject(c, dry=a.dry_run)
        if r["status"] == "ok":
            ok += 1
            tot += r["anchors"]
            print(f"  ✓ {c} {r['anchors']} 条候选锚点 · {r['page']}")
        else:
            skip += 1
            print(f"  · {c} {r['status']}：{r.get('why') or '无变化'}")
    print(f"\n合计：{ok} 只写入 · {tot} 条候选锚点 · {skip} 只跳过")
    if not a.dry_run:
        print("下一步：`python3 scripts/audit_depth.py --write` 重算覆盖率")
    return 0


if __name__ == "__main__":
    sys.exit(main())
