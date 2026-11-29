#!/usr/bin/env python3
"""三源交叉验证：分部结构 × 一致预期 × 机构持仓 × 利润口径。

存在的理由：单个数据域都会骗人。下面这组（以 002241 歌尔为例）四个方向读出来互相矛盾：
  - 看归母净利 → 2025 全年 39.40 亿「创历史新高」，但 62.4% 是非经常性损益；
  - 看扣非净利 → 2025 全年 14.80 亿「大幅下滑」，但 Q4 的 −5.87 亿是资产报废 + 年末计提堆的；
  - 看一致预期 → 2026E 34.31 亿「同比 −12.9%」，但那是 2025 基数含 21.42 亿歌尔光学出表重估；
  - 看基金家数 → 958 → 31「赎回 97%」，其实是中报（全量披露）换季报（仅前十大）的口径切换。
**只有并排放才看得出哪一句成立**，单看任何一条都会得出错结论。本脚本只做并排与换算，
不做买卖判断（R1）；一致预期是「市场看法的记录」，不是本库观点（R5）。

数据只从 04-meta 派生层读（不联网），所以可离线复现。文件按标的代码取，下面以 002241 举例：
  quarters/002241-cumulative.csv      归母 + 扣非（累计，用于差分）
  quarters/002241-single-quarter.csv  单季营收/毛利率（用于 Q4 隐含对照）
  segments/002241-segments.csv        分部（按产品，含成本可反算半期毛利率）
  consensus/002241-consensus.json     一致预期 + 完成度 + 业绩预告
  institution/002241-institution.json 机构趋势 + 口径陷阱 + 北向失效
  institution/002241-top10.csv        十大流通股东（陆股通替代口径）

用法：
  python3 scripts/build_asset_crossview.py 002241
  python3 scripts/build_asset_crossview.py 002241 --page wiki/06-invest/02-assets/002241-歌尔股份.md
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
META = ROOT / "wiki" / "06-invest" / "04-meta"
TAG = "ASSET_CROSSVIEW"

# 产品线展示顺序（分部原文名称，须与 segments 的 item 完全一致，否则该行静默消失）
PRODUCT_ORDER = ["精密零组件", "智能硬件", "智能声学整机"]


# ---------------------------------------------------------------- 读取


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig") as f:
        return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def fnum(v, default=None):
    if v in (None, "", "—", "-"):
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except json.JSONDecodeError:
        return {}


# ---------------------------------------------------------------- 一、利润口径三分


def profit_split(code: str) -> list[dict]:
    """累计 → 单季：归母、扣非、非经常（= 归母 − 扣非）。

    只做同报告期内相减；缺基期（如缺 Q1 却要 Q2）一律留空，不拿累计值冒充单季。
    """
    cum = read_csv(META / "quarters" / f"{code}-cumulative.csv")
    if not cum:
        return []
    by_date = {}
    for r in cum:
        d = r.get("report_date")
        np_, dd = fnum(r.get("np_yi")), fnum(r.get("deduct_np_yi"))
        if d and np_ is not None:
            by_date[d] = {"np": np_, "deduct": dd}

    out = []
    for y in sorted({d[:4] for d in by_date}):
        prev = {"np": 0.0, "deduct": 0.0}
        for q, md in enumerate(["03-31", "06-30", "09-30", "12-31"], start=1):
            d = f"{y}-{md}"
            if d not in by_date:
                continue
            cur = by_date[d]
            np_s = cur["np"] - prev["np"]
            dd_s = None
            if cur["deduct"] is not None and prev["deduct"] is not None:
                dd_s = cur["deduct"] - prev["deduct"]
            out.append({
                "quarter": f"{y}Q{q}",
                "np_sq": round(np_s, 2),
                "deduct_sq": None if dd_s is None else round(dd_s, 2),
                "nonrec_sq": None if dd_s is None else round(np_s - dd_s, 2),
                "cum_np": cur["np"],
                "cum_deduct": cur["deduct"],
            })
            prev = cur
    return out


def attach_yoy(split: list[dict]) -> None:
    idx = {r["quarter"]: r for r in split}
    for r in split:
        y, q = r["quarter"][:4], r["quarter"][4:]
        base = idx.get(f"{int(y) - 1}{q}")
        for k in ("np_sq", "deduct_sq"):
            out_k = k.replace("_sq", "_yoy")
            b = base.get(k) if base else None
            v = r.get(k)
            r[out_k] = (round((v - b) / abs(b) * 100, 2)
                        if b not in (None, 0) and v is not None else None)


# ---------------------------------------------------------------- 二、分部结构


def segment_rows(code: str, dates: list[str]) -> dict:
    rows = read_csv(META / "segments" / f"{code}-segments.csv")
    if not rows:
        return {}
    prod = [r for r in rows if r.get("dim") == "按产品"]
    by = {}
    for r in prod:
        by.setdefault(r["date"], {})[r["item"]] = r
    return {"all": by, "dates": dates}


def half_margin(rows_by_date: dict, item: str) -> dict:
    """年报 − 中报 = 下半年（金额差分后重算毛利率，不能拿两个毛利率直接减）。"""
    out = {}
    for y in sorted({d[:4] for d in rows_by_date}):
        h1, fy = rows_by_date.get(f"{y}-06-30", {}).get(item), rows_by_date.get(f"{y}-12-31", {}).get(item)
        if not h1 or not fy:
            continue
        r1, c1 = fnum(h1.get("revenue_yi")), fnum(h1.get("cost_yi"))
        rf, cf = fnum(fy.get("revenue_yi")), fnum(fy.get("cost_yi"))
        if None in (r1, c1, rf, cf):
            continue
        r2, c2 = rf - r1, cf - c1
        # 分部口径年报/中报两侧都要 >0：中报该分部营收为 0（未开始确认 / 口径合并到别的行）
        # 时 H1 毛利率无分母，早先直接除会 ZeroDivisionError 打断整节。
        if r1 <= 0 or r2 <= 0:
            continue
        out[y] = {"h1_rev": r1, "h1_margin": (r1 - c1) / r1 * 100,
                  "h2_rev": round(r2, 2), "h2_margin": (r2 - c2) / r2 * 100}
    return out


# ---------------------------------------------------------------- 三、一致预期


def consensus_view(code: str) -> dict:
    d = load_json(META / "consensus" / f"{code}-consensus.json")
    if not d:
        return {}
    years = d.get("years") or []
    # 同比一律对「上一年」（实际对实际、预期对预期），不能全对基准年算
    for i, y in enumerate(years):
        prev = years[i - 1] if i else None
        b = (prev or {}).get("net_profit_yi")
        y["yoy_pct"] = (round((y["net_profit_yi"] - b) / abs(b) * 100, 1)
                        if b not in (None, 0) and y.get("net_profit_yi") is not None else None)
    act = [y for y in years if y.get("mark") == "A"]
    base = act[-1] if act else None
    return {"raw": d, "years": years, "base_year": base.get("year") if base else None,
            "progress": d.get("progress") or {}, "rating": d.get("rating") or [],
            "warnings": d.get("warnings") or [], "count": d.get("forecast_inst_count")}


# ---------------------------------------------------------------- 四、机构


def institution_view(code: str) -> dict:
    d = load_json(META / "institution" / f"{code}-institution.json")
    hist = read_csv(META / "institution" / f"{code}-institution-history.csv")
    top10 = read_csv(META / "institution" / f"{code}-top10.csv")
    return {"json": d, "hist": hist, "top10": top10}


# ---------------------------------------------------------------- 渲染


def pct(v, digits=1, sign=True):
    if v is None:
        return "—"
    return f"{v:+.{digits}f}%" if sign else f"{v:.{digits}f}%"


def yi(v, digits=2):
    return "—" if v is None else f"{v:.{digits}f}"


def render(code: str) -> str:
    split = profit_split(code)
    attach_yoy(split)
    seg = segment_rows(code, [])
    cons = consensus_view(code)
    inst = institution_view(code)

    L: list[str] = [f"<!-- {TAG}:BEGIN -->",
                    f"> 本区块由 `scripts/build_asset_crossview.py` 生成，勿手改；口径注记随数据一起出。",
                    ""]

    # ---- 一、利润三分
    L += ["### 一、利润口径三分（单季，归母 vs 扣非 → 非经常）", ""]
    if split:
        L += ["| 季度 | 归母（亿） | 同比 | 扣非（亿） | 同比 | 非经常（亿） | 非经常占归母 |",
              "|------|----------:|-----:|----------:|-----:|------------:|------------:|"]
        for r in split[-10:]:
            nr, np_ = r.get("nonrec_sq"), r.get("np_sq")
            share = pct(nr / np_ * 100, 1, sign=False) if (nr is not None and np_ not in (None, 0)) else "—"
            L.append(f"| {r['quarter']} | {yi(np_)} | {pct(r.get('np_yoy'))} | {yi(r.get('deduct_sq'))} | "
                     f"{pct(r.get('deduct_yoy'))} | {yi(nr)} | {share} |")
        big = [r for r in split if r.get("nonrec_sq") is not None and r["np_sq"] not in (None, 0)
               and r["nonrec_sq"] / r["np_sq"] > 0.5]
        if big:
            L += ["", "> 非经常占归母 > 50% 的季度：" + "；".join(
                f"**{r['quarter']}（{r['nonrec_sq']:.2f} / {r['np_sq']:.2f} 亿，{r['nonrec_sq'] / r['np_sq'] * 100:.1f}%）**"
                for r in big) + "。这些季度的归母净利**不可用作经营趋势的起点或终点**。"]
        neg = [r for r in split if r.get("deduct_sq") is not None and r["deduct_sq"] < 0]
        if neg:
            L.append(f"> 单季扣非为负的季度：" + "；".join(
                f"**{r['quarter']}（{r['deduct_sq']:.2f} 亿，归母仍为 {r['np_sq']:.2f} 亿）**" for r in neg)
                + "。主营单季亏损但报表盈利 → 差额全由非经常性损益填平。")
        L += ["", "> 舍入口径：单季值由**累计数两位小数**相减得出，与定期报告直接披露的单季值可能存在 ±0.01 亿量级的差"
                  "——两次四舍五入的残差，不是数据错误。判断方向不受影响，逐分钱对账须回原始报表。"]
    else:
        L.append("缺 `quarters/{}-cumulative.csv`，本节跳过。".format(code))

    # ---- 二、分部结构
    L += ["", "### 二、分部结构（按产品，占比 / 毛利率）", ""]
    by = seg.get("all") or {}
    if by:
        latest = sorted(by)[-1]
        items = [i for i in PRODUCT_ORDER if i in by[latest]]
        items += [i for i in by[latest] if i not in items and "其他" not in i]

        def cell_table(dates: list[str], title: str) -> None:
            """半年与全年不可同排：H1 营收天然约为全年一半，混排会被读成「腰斩」。"""
            if not dates:
                return
            L.extend(["", f"**{title}**", "",
                      "| 产品线 | " + " | ".join(f"{d} 营收/占比/毛利率" for d in dates) + " |",
                      "|--------|" + "|".join(["---"] * len(dates)) + "|"])
            for it in items:
                cells = []
                for d in dates:
                    r = by.get(d, {}).get(it)
                    if not r:
                        cells.append("—")
                        continue
                    cells.append(f"{r['revenue_yi']} / {r['revenue_ratio_pct']}% / "
                                 f"{r.get('gross_margin_pct') or '—'}%")
                L.append(f"| {it} | " + " | ".join(cells) + " |")

        all_dates = sorted(by)
        cell_table([d for d in all_dates if d.endswith("12-31")][-2:], "年报口径（全年，可比）")
        cell_table([d for d in all_dates if d.endswith("06-30")][-2:], "半年报口径（H1，可比）")
        L += ["", "> 🚨 **半年与全年不同排**：H1 营收天然约等于全年一半，混在一行会被读成「腰斩」。"
                  "故按披露类型分两张表；跨表只比结构（占比 / 毛利率），不比金额。"]
        # 半期毛利率（H1 vs H2）
        L += ["", "**半期毛利率（年报−中报反算，避免用两个毛利率相减）**", "",
              "| 产品线 | 年份 | H1 营收 | H1 毛利率 | H2 营收 | H2 毛利率 | H2−H1 |",
              "|--------|:----:|--------:|----------:|--------:|----------:|------:|"]
        for it in items:
            hm = half_margin(by, it)
            for y in sorted(hm)[-2:]:
                v = hm[y]
                L.append(f"| {it} | {y} | {v['h1_rev']:.2f} | {v['h1_margin']:.2f}% | "
                         f"{v['h2_rev']:.2f} | {v['h2_margin']:.2f}% | "
                         f"{v['h2_margin'] - v['h1_margin']:+.2f}pct |")
        swings = []
        for it in items:
            hm = half_margin(by, it)
            for y in sorted(hm):
                v = hm[y]
                if abs(v["h2_margin"] - v["h1_margin"]) >= 3:
                    swings.append({"item": it, "year": y, **v})
        if swings:
            swings.sort(key=lambda x: x["h2_margin"] - x["h1_margin"])
            L += ["", "> 半年内毛利率摆动 ≥3pct：" + "；".join(
                f"**{s['item']} {s['year']}H1 {s['h1_margin']:.2f}% → H2 {s['h2_margin']:.2f}%"
                f"（{s['h2_margin'] - s['h1_margin']:+.2f}pct）**" for s in swings)
                + "。同一年内 H2 与 H1 差这么多，通常是**产品切换 / 客户结构变化 / 年末计提**；"
                  "跨年拿「全年毛利率」比会把这层信息抹平。"]
        L.append("")
        L.append("> 口径：东财 F10 转述年报/半年报分部报告（非一手 PDF），分部划分可能逐年调整；"
                 "毛利率为公司披露口径含分摊假设，**不可与同业分部直接横比**。"
                 "「其他」类不纳入产品线排序。")
    else:
        L.append("缺 `segments/{}-segments.csv`，本节跳过。".format(code))

    # ---- 三、预期 vs 已实现
    L += ["", "### 三、一致预期 vs 已实现（隐含 Q4）", ""]
    if cons.get("years"):
        L += [f"覆盖机构 **{cons.get('count')}** 家 · 基准年为实际值 **{cons.get('base_year')}**", "",
              "| 年份 | 净利（亿） | 同比 | EPS | 隐含 PE | 修正 |", "|:----:|----------:|-----:|----:|--------:|------|"]
        for y in cons["years"]:
            rev = y.get("revision") or {}
            dp = rev.get("delta_pct")
            if dp is None:
                rev_s = rev.get("tag", "—")
            else:
                # 贴阈值的用 3 位：−0.502% 显示成 −0.50% 会与「|≤0.5 记持平」的规则自相矛盾
                nd = 3 if abs(abs(dp) - 0.5) < 0.05 else 2
                rev_s = f"{rev.get('tag', '—')} {dp:+.{nd}f}%"
            mark = "" if y.get("mark") == "A" else "E"
            L.append(f"| {y['year']}{mark} | {yi(y.get('net_profit_yi'))} | {pct(y.get('yoy_pct'))} | "
                     f"{y.get('eps')} | {y.get('implied_pe')} | {rev_s} |")
        pg = cons.get("progress") or {}
        if pg:
            L += ["", f"**当年完成度**：{pg.get('as_of_report')} 累计 {yi(pg.get('realized_cum_yi'))} 亿 / "
                      f"全年预测 {yi(pg.get('full_year_forecast_yi'))} 亿 = **{pg.get('completion_pct')}%**"]
            last_q4 = next((r for r in reversed(split) if r["quarter"].endswith("Q4")), None)
            implied = (pg.get("full_year_forecast_yi") or 0) - (pg.get("realized_cum_yi") or 0)
            if last_q4 and last_q4.get("np_sq") not in (None, 0):
                base = last_q4["np_sq"]
                L.append(f"> **隐含 Q4 = {implied:.2f} 亿**（全年预测 − 前三季累计），"
                         f"对 {last_q4['quarter']} 归母 {base:.2f} 亿为 **{(implied - base) / abs(base) * 100:+.1f}%**。"
                         f"即卖方预期本身已隐含 Q4 的同比降幅，不是「还没反应过来」。")
        rt = cons.get("rating") or []
        if rt:
            L += ["", f"> 评级记录（市场看法，本库不作判断 · R5）：" + "；".join(
                f"{r['window']} {r['rating']}（{r['org_count']} 家）" for r in rt)]
        ws = cons.get("warnings") or []
        if ws:
            latest = ws[0]
            L.append(f"> 最新业绩预告：**{latest['notice_date']}**（针对 {latest['report_date']}）— "
                     f"{latest['content'][:80]}… 此后无新预告。")
    else:
        L.append("缺 `consensus/{}-consensus.json`，本节跳过。".format(code))

    # ---- 四、机构口径
    L += ["", "### 四、机构持仓（先看哪些能比，再看数）", ""]
    hist = inst.get("hist") or []
    if hist:
        L += ["| 报告期 | 披露类型 | 基金家数 | 基金占流通 | 可跨期比较 |",
              "|--------|---------|--------:|----------:|:----------:|"]
        for r in sorted(hist, key=lambda x: (x["report_date"], x["org_type"])):
            if r.get("org_type") != "01":
                continue
            full = "全量" in (r.get("disc_basis") or "")
            L.append(f"| {r['report_date']} | {r.get('disc_basis')} | {r.get('org_count')} | "
                     f"{r.get('free_ratio_pct')}% | {'✅' if full else '❌ 仅前十大'} |")
        fulls = [r for r in hist if r.get("org_type") == "01" and "全量" in (r.get("disc_basis") or "")]
        if len(fulls) >= 2:
            fulls.sort(key=lambda x: x["report_date"])
            a, b = fulls[-2], fulls[-1]
            ca, cb = int(a["org_count"]), int(b["org_count"])
            # 季报期只有「仅前十大」口径；若该股全部披露期都是全量（新股/暂无季报样本），
            # 这个集合为空 —— 早先直接 max() 会抛 ValueError 让整节渲染失败。
            partial = [int(r["org_count"]) for r in hist
                       if r.get("org_type") == "01" and "全量" not in (r.get("disc_basis") or "")
                       and r.get("org_count") not in (None, "")]
            tail_note = (f"季报期（仅前十大）的 {max(partial)} 家"
                         if partial else "季报期（仅前十大）暂无样本") 
            L += ["", f"> **唯一可比的同口径对比**：{a['report_date']} → {b['report_date']}，"
                      f"基金家数 {ca} → {cb}（{(cb - ca) / ca * 100:+.1f}%），"
                      f"占流通 {a['free_ratio_pct']}% → {b['free_ratio_pct']}%。"
                      f"{tail_note}"
                      f"**不可与之连成趋势线**。"]
    top10 = inst.get("top10") or []
    hk = [r for r in top10 if "香港中央结算" in (r.get("holder") or "")]
    if hk:
        hk.sort(key=lambda x: x["report_date"])
        L += ["", "**陆股通替代口径**（北向逐日接口已于 2024-09 停更，改用十大流通股东里的「香港中央结算」）", "",
              "| 报告期 | 持股（亿股） | 占流通 |", "|--------|------------:|-------:|"]
        for r in hk:
            L.append(f"| {r['report_date']} | {r.get('hold_num_yi')} | {r.get('free_ratio_pct')}% |")
        if len(hk) >= 2:
            a, b = hk[-2], hk[-1]
            va, vb = fnum(a.get("hold_num_yi")), fnum(b.get("hold_num_yi"))
            if va not in (None, 0) and vb is not None:
                L += ["", f"> {a['report_date']} → {b['report_date']}：{va} → {vb} 亿股"
                          f"（**{(vb - va) / va * 100:+.1f}%**）。"
                          f"这条是本页唯一还能看的北向痕迹 — 逐日接口已死，季报十大股东仍在披露。"]
    tj = inst.get("json") or {}
    tc = tj.get("top10_concentration") or {}
    if tc:
        L += ["", f"> 十大流通股东合计占流通 **{tc.get('top10_free_ratio_sum_pct')}%**"
                  f"（{tc.get('report_date')}）。注意含控股股东与员工持股计划，**不等于机构筹码**。"]
    caveats = tj.get("caveats") or []
    if caveats:
        shown = caveats[:4]
        L += ["", f"> [!WARNING] 本节 {len(shown)} 条口径陷阱（数据自带，勿删）："]
        for c in shown:
            L += [f"> - {c}"]

    L += ["", f"<!-- {TAG}:END -->"]
    return "\n".join(L) + "\n"


def splice(page: Path, block: str) -> bool:
    text = page.read_text(encoding="utf-8")
    pat = re.compile(rf"<!-- {TAG}:BEGIN -->.*?<!-- {TAG}:END -->\n?", re.S)
    if not pat.search(text):
        print(f"页面无 {TAG} 标记区，请先插入空标记区", file=sys.stderr)
        return False
    page.write_text(pat.sub(block, text, count=1), encoding="utf-8")
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description="三源交叉验证（分部 / 一致预期 / 机构 / 利润口径）")
    ap.add_argument("code", help="证券代码，如 002241")
    ap.add_argument("--page", help="回写目标页（需含 ASSET_CROSSVIEW 标记区）")
    args = ap.parse_args()

    block = render(args.code)
    # 落到 .cache/（已被 .gitignore 忽略）而不是 wiki/ 下：kb_lint 会把 wiki/ 内任何 .md
    # 当页面校验，缺 frontmatter 会报 error。中间产物不该进知识库本体。
    out = ROOT / ".cache" / "crossview" / f"{args.code}-crossview.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(block, encoding="utf-8")
    print(block)
    print(f"完成 → {out}")

    if args.page:
        if splice(Path(args.page), block):
            print(f"已回写 → {args.page}")


if __name__ == "__main__":
    main()
