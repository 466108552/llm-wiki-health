#!/usr/bin/env python3
"""T1 标的「数据骨架页」生成器。

定位
    歌尔股份页（1100 行）是人工 + 12 个脚本共同长出来的：数据区段脚本填，
    判断区段（锚点/观察结论/历史证伪）人工写。新标的不可能一次到歌尔级，
    硬凑只会产出编造的判断。故本脚本只做**可复现的那一半**：
    把 04-meta 派生层的数据装配成页，判断区段留白并显式标注「未建」。

契约
    R1 不给目标价/买卖建议 → 本页无任何区间、评级、仓位。
    R3 数值三件套 → 每个表头标「单位 + 数据时点 + 来源脚本」。
    不编造 → 缺数据写「未取（需先跑 xxx.py）」，不写估计值。

升级路径（页面顶部 WARNING 里写明）
    数据骨架 → 补一手核验（客户集中度/订单/产能/用工）→ 建锚点与证伪阈值 → 歌尔级

用法
    python3 scripts/build_asset_pages.py --dry-run
    python3 scripts/build_asset_pages.py --tier T1            # 只给 T1 且未建页的生成
    python3 scripts/build_asset_pages.py --code 002371 --force
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

INV = Path(__file__).resolve().parent.parent / "wiki" / "06-invest"
META = INV / "04-meta"
ASSETS = INV / "02-assets"
THEMES = INV / "06-themes"
CHAN_DIR = INV / "10-chan" / "02-tracking"
UNI = META / "universe" / "universe.csv"
CST = timezone(timedelta(hours=8))


# ------------------------------------------------------------------ 读派生层
def jload(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def csv_rows(p: Path) -> list[dict]:
    try:
        with p.open(encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))
    except Exception:
        return []


def fnum(v, nd: int = 2):
    try:
        if v in (None, "", "-", "None"):
            return None
        return round(float(v), nd)
    except (TypeError, ValueError):
        return None


def fmt(v, nd: int = 2, suffix: str = "") -> str:
    x = fnum(v, nd)
    return "—" if x is None else f"{x:,.{nd}f}{suffix}"


def sgn(v, nd: int = 2, suffix: str = "%") -> str:
    x = fnum(v, nd)
    if x is None:
        return "—"
    return f"{x:+.{nd}f}{suffix}"


def load_uni() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in csv_rows(UNI):
        if r["non_a"] == "True":
            continue
        out.setdefault(r["code"], r)
        # 跨赛道：合并 sector 列表
        cur = out[r["code"]]
        cur.setdefault("sectors", set()).add((r["sector"], r["sector_cn"]))
    return out


def sector_links(u: dict) -> str:
    secs = sorted(u.get("sectors") or [])
    parts = []
    for slug, cn in secs:
        if (THEMES / f"{slug}.md").exists():
            parts.append(f"[[wiki/06-invest/06-themes/{slug}\\|{cn}]]")
        else:
            parts.append(cn)
    return " · ".join(parts) if parts else "—"


# ------------------------------------------------------------------ 各区块
def block_basic(code: str, u: dict) -> str:
    q = next((r for r in csv_rows(META / "financials" / "quotes.csv") if r["code"] == code), {})
    st = next((r for r in csv_rows(META / "financials" / "statements.csv") if r["code"] == code), {})
    name = u.get("name") or q.get("name") or code
    L = [
        "## 基本信息",
        "",
        "| 项 | 值 | 来源/时点 |",
        "|----|----|-----------|",
        f"| 代码 / 简称 | `{code}` / {name} | universe + 行情快照 |",
        f"| 行业板块 | {st.get('board') or '—'}（`{st.get('board_code') or '—'}`） | 东财 F10 |",
        f"| 所属赛道 | {sector_links(u)} | `04-meta/universe/` |",
        f"| 在赛道里的角色 | {u.get('role') or '—'}（🔄 研报转述，未回溯原文） | universe |",
        f"| 最新价 | {fmt(q.get('price'))} 元 | 行情快照 {q.get('fetch_time', '')[:10] or '—'} |",
        f"| PE(动) / PB | {fmt(q.get('pe_dyn'))} / {fmt(q.get('pb'))} | 同上 |",
        f"| 总市值 / 流通市值 | {fmt(q.get('total_mv_yi'))} / {fmt(q.get('float_mv_yi'))} 亿元 | 同上 |",
        "",
        "> 只记倍数与分位，不给目标价（R1）。",
        "> ⚠️ 口径差异：此处的 **PE(动)** 是行情接口的动态市盈率，与下文「估值历史分位」表的 **PE_TTM** "
        "不是同一口径（TTM 取最近四个季度已披露利润），两者不可直接比较。",
    ]
    return "\n".join(L)


def block_fin(code: str) -> str:
    st = next((r for r in csv_rows(META / "financials" / "statements.csv") if r["code"] == code), {})
    if not st:
        return "## 核心财务\n\n> 未取：需先跑 `scripts/fetch_financials.py {code}`。".format(code=code)
    L = [
        f"## 核心财务（{st.get('report_date') or '—'}，累计口径）",
        "",
        "| 指标 | 值 | 同比 |",
        "|------|----:|-----:|",
        f"| 营业收入 | {fmt(st.get('revenue_yi'))} 亿元 | {sgn(st.get('revenue_yoy_pct'))} |",
        f"| 归母净利润 | {fmt(st.get('net_profit_yi'))} 亿元 | {sgn(st.get('net_profit_yoy_pct'))} |",
        f"| 扣非净利润 | {fmt(st.get('deduct_np_yi'))} 亿元 | — |",
        f"| 毛利率 | {fmt(st.get('gross_margin_pct'))}% | — |",
        f"| ROE（加权） | {fmt(st.get('roe_pct'))}% | — |",
        f"| 经营现金流 | {fmt(st.get('ocf_yi'))} 亿元 | — |",
        f"| 净现比 | {fmt(st.get('net_cash_ratio'))} | — |",
        f"| 存货 / 应收 | {fmt(st.get('inventory_yi'))} / {fmt(st.get('receivable_yi'))} 亿元 | 存货 {sgn(st.get('inventory_yoy_pct'))} |",
        "",
        f"> 单位 亿元 / %；来源 `scripts/fetch_financials.py`（东财 RPT_LICO_FN_CPD + 三大表），报告期 {st.get('report_date') or '—'}。",
    ]
    return "\n".join(L)


def block_quarters(code: str) -> str:
    rows = csv_rows(META / "quarters" / f"{code}-single-quarter.csv")
    if not rows:
        return f"## 季度序列（单季差分）\n\n> 未取：需先跑 `scripts/fetch_quarters.py {code}`。"
    rows = [r for r in rows if r.get("quarter")]
    tail = rows[-8:]
    L = [
        "## 季度序列（单季差分 · 近 8 季）",
        "",
        "| 季度 | 营收（亿） | 同比 | 毛利率 | 归母（亿） | 扣非（亿） | 经营现金流（亿） |",
        "|:----:|----------:|-----:|-------:|-----------:|-----------:|-----------------:|",
    ]
    for r in tail:
        L.append(f"| {r['quarter']} | {fmt(r.get('revenue_yi'))} | {sgn(r.get('revenue_yoy_pct'))} | "
                 f"{fmt(r.get('gross_margin_pct'))}% | {fmt(r.get('np_yi'))} | {fmt(r.get('deduct_np_yi'))} | "
                 f"{fmt(r.get('ocf_yi'))} |")
    L += ["",
          f"> 单季 = 累计差分（Q1=Q1、Q2=H1−Q1、Q3=9M−H1、Q4=FY−9M），缺基期留空。"
          f"来源 `scripts/fetch_quarters.py`，至 {rows[-1].get('report_date') or tail[-1]['quarter']}。"]
    return "\n".join(L)


def block_val(code: str) -> str:
    d = jload(META / "valuation" / f"{code}-band.json")
    w = d.get("windows") or {}
    if not w:
        return f"## 估值历史分位\n\n> 未取：需先跑 `scripts/build_valuation_band.py {code}`。"
    L = [
        f"## 估值历史分位（自身纵向，收盘 {d.get('as_of') or '—'}）",
        "",
        "| 窗口 | PE_TTM | 分位 | PB_MRQ | 分位 | 样本 |",
        "|:----:|-------:|-----:|-------:|-----:|-----:|",
    ]
    for k in ("1y", "3y", "5y"):
        v = w.get(k) or {}
        pe, pb = v.get("pe_ttm") or {}, v.get("pb_mrq") or {}
        L.append(f"| {k} | {fmt(pe.get('current'))} | {fmt(pe.get('percentile'), 1)}%（{pe.get('tag') or '—'}） | "
                 f"{fmt(pb.get('current'))} | {fmt(pb.get('percentile'), 1)}%（{pb.get('tag') or '—'}） | "
                 f"{pe.get('n') or '—'} |")
    L += ["",
          f"> 分位为窗口内自身历史位置，**不是横向比价**；样本 {d.get('samples')} 个交易日，"
          f"剔除异常 PE {d.get('dropped_pe_count')} 个。来源 `scripts/build_valuation_band.py`（RPT_VALUEANALYSIS_DET）。"]
    return "\n".join(L)


def block_ma_stage(code: str) -> str:
    """均线 + 市场阶段。字段结构见 04-meta/{ma,market-stage}/*.json：
    snapshot.ma5 = {value, slope_5d_pct, price_vs_pct}（不是裸数值），
    evaluation[i].checks[] 才是逐条判据（首版读 e["reason"] 全空）。
    """
    ma = jload(META / "ma" / f"{code}-ma.json")
    st = jload(META / "market-stage" / f"{code}-stage.json")
    if not ma and not st:
        return (f"## 均线与市场阶段\n\n> 未取：需先跑 `scripts/build_ma_lines.py {code}` "
                f"与 `build_market_stage.py {code}`。")
    L = ["## 均线与市场阶段", ""]
    snap = ma.get("snapshot") or {}
    al = ma.get("alignment") or {}
    if snap:
        L += [
            f"**均线（{ma.get('date') or '—'}，前复权）**",
            "",
            "| 线 | 值 | 5日斜率 | 价相对线 |",
            "|:--:|---:|--------:|---------:|",
        ]
        for k, label in (("ma5", "MA5"), ("ma12", "MA12"), ("ma20", "MA20"),
                         ("ma60", "MA60"), ("ma72", "MA72")):
            v = snap.get(k) or {}
            if not isinstance(v, dict):
                v = {"value": v}
            L.append(f"| {label} | {fmt(v.get('value'))} | {sgn(v.get('slope_5d_pct'))} | "
                     f"{sgn(v.get('price_vs_pct'))} |")
        L += ["", f"**三线排列：{al.get('tag') or '—'}**（{al.get('detail') or '—'}"
                  + (f"，自 {al.get('since')}" if al.get("since") else "") + "）"]
        L.append("")
        L.append("> 九法主判据是**一手原文**的 5/12/72 三线组合"
                 "（`11-qiankun/01-concepts/market-stage.md` §1.1：72多/12多/5多 = 上涨多头格局）；"
                 f"均线只描述位置，**不构成买卖信号**。阈值口径：{al.get('evidence_src') or 'SELF-DEFINED'}。")
    if st:
        L += ["", f"**市场阶段候选（{st.get('date') or '—'}）：`{st.get('candidate') or '—'}`**"
                  f"（命中优先级 {st.get('hit_priority') or '—'}；判据分「判据/加强/记录」三类）", ""]
        cand = st.get("candidate")
        for e in (st.get("evaluation") or []):
            hit = e.get("passed_all")
            mark = "✅" if hit else "❌"
            if hit:
                L.append(f"- {mark} **{e.get('priority')}. {e.get('stage')}** ← 命中")
                for c in (e.get("checks") or []):
                    tick = "✔" if c.get("passed") else "✘"
                    L.append(f"  - {tick} [{c.get('kind') or '—'}] {c.get('label')}：{c.get('detail') or ''}")
            else:
                # 未命中的阶段只留「卡在哪一条」，否则 19 只 × 5 阶段 × 6 判据 = 页面被撑爆
                fails = [c.get("label") for c in (e.get("checks") or [])
                         if not c.get("passed") and c.get("kind") == "判据"]
                L.append(f"- {mark} {e.get('priority')}. {e.get('stage')} —— 卡在："
                         + ("；".join(fails[:2]) if fails else "未满足全部判据"))
        if st.get("conflict"):
            L += ["", f"> ⚠️ **指标冲突**：{st['conflict']}"]
        for cv in (st.get("caveats") or [])[:3]:
            L.append(f"> - {cv}")
        L += ["", "> 阶段只回答「现在像什么」，不给方向预测；优先序 1→5 逐条判，先命中先定。"]
    return "\n".join(L)


def block_chan(code: str) -> str:
    d = jload(META / "chan-structure" / f"{code}-chan.json")
    page = CHAN_DIR / f"{code}-{u_name(code)}.md"
    if not d:
        return f"## 缠论结构\n\n> 未取：需先跑 `scripts/build_chan_structure.py {code}`。"
    cand = [x for x in (d.get("divergences") or []) if str(x.get("verdict", "")).startswith("背驰候选")]
    L = [
        f"## 缠论结构（日线，{d.get('raw_bars')} 根原始 K / 合并后 {d.get('merged_bars')} 根）",
        "",
        "| 项 | 数量 |",
        "|----|-----:|",
        f"| 分型 | {len(d.get('fractals') or [])} |",
        f"| 笔 | {len(d.get('strokes') or [])} |",
        f"| 线段 | {len(d.get('segments') or [])} |",
        f"| 线段中枢 | {len(d.get('segment_centers') or [])} |",
        f"| 背驰比对 / 候选 | {len(d.get('divergences') or [])} / {len(cand)} |",
        "",
    ]
    if page.exists():
        L.append(f"详细结构与背驰表见 [[wiki/06-invest/10-chan/02-tracking/{page.stem}\\|{code} 缠论追踪]]。")
    if cand:
        L.append("")
        L.append("背驰候选（**仅相邻同向两段比较，不做级别递归**，须人工看图）：")
        for x in cand[:3]:
            c = x.get("curr") or {}
            L.append(f"- {x.get('level')} {'顶' if x.get('direction') == 'up' else '底'}背驰 "
                     f"{c.get('end_date')} 止 {c.get('end_price')}，面积缩水 {x.get('area_shrink_pct')}%")
    L += ["", "> R5：缠论只做复盘与结构描述，**不参与买卖判断**。"]
    return "\n".join(L)


def block_holder(code: str) -> str:
    rows = [r for r in csv_rows(META / "holder" / "holder.csv") if r.get("code") == code]
    if not rows:
        return "## 筹码结构（股东户数）\n\n> 未取：需先跑 `scripts/fetch_holders.py " + code + "`。"
    rows.sort(key=lambda r: r.get("end_date") or "")
    tail = rows[-6:]
    L = [
        "## 筹码结构（股东户数，期别口径）",
        "",
        "| 截止日 | 股东户数 | 环比 | 户均持股市值（万元） | 收盘价 |",
        "|:------:|--------:|-----:|----------------:|-------:|",
    ]
    for r in reversed(tail):
        # 东财 AVG_HOLD_AMT 的单位是**元**（如 002241 169645 元 ≈ 16.96 万元）；
        # 早先表头直接写「户均持股（万元）」却没换算，等于把 17 万写成 17 亿。
        amt = fnum(r.get("avg_hold_amt"))
        amt_wan = amt / 10000 if amt is not None else None
        L.append(f"| {r.get('end_date')} | {r.get('holder_num')} | {sgn(r.get('holder_chg_pct'))} | "
                 f"{fmt(amt_wan)} | {fmt(r.get('price_close'))} |")
    L += ["", f"> 户均持股市值 = 东财 `AVG_HOLD_AMT`（原值单位**元**）÷10000 折万元；"
          f"户数增加 + 户均持股下降 = 散户化（筹码分散）。来源 `scripts/fetch_holders.py`。"]
    return "\n".join(L)


def u_name(code: str) -> str:
    for r in csv_rows(UNI):
        if r["code"] == code and r["non_a"] == "False":
            return re.sub(r"[\\/:*?\"<>|]", "", r["name"])
    return ""


# ------------------------------------------------------------------ 组装
def render(code: str, u: dict) -> str:
    name = u.get("name") or u_name(code) or code
    today = datetime.now(CST).strftime("%Y-%m-%d")
    head = f'''---
title: "{code} {name}"
aliases: []
tags: [kind:asset, invest:equity]
created: {today}
updated: {today}
status: published
type: entity
layer: L2
domain: equity
member: family
confidence: low
acct: "-"
verify_status: 数据骨架（判断与锚点未建，脚本生成）
tracking_anchors: []
---

# {code} {name}

> [!WARNING] 本页是**数据骨架**，不是歌尔级页面。
> 数字全部来自 `04-meta/` 派生层（脚本可复现、可重跑），但**判断、锚点、观察结论一律未建**——
> 歌尔页那 15 个锚点背后是一手年报逐页核过、客户集中度逐项对过，这里没有，也不编。
> 升级顺序：① 补一手核验（客户集中度 / 订单可见度 / 产能 / 用工）→ ② 建锚点与证伪阈值 → ③ 写观察结论。
'''
    body = [
        block_basic(code, u),
        block_fin(code),
        "<!-- AUTO:WORKFORCE:START 由 scripts/build_workforce.py 生成，勿手改 -->\n<!-- AUTO:WORKFORCE:END -->",
        block_quarters(code),
        "## 财务节奏（脚本回填区）\n\n<!-- FUNDAMENTAL_PACE:BEGIN 由 scripts/build_quarterly_view.py 生成，勿手改 -->\n<!-- FUNDAMENTAL_PACE:END -->",
        block_val(code),
        block_ma_stage(code),
        "## 同业经营横比（脚本回填区）\n\n> 把「估值溢价」放到经营分母上检验：毛利率/净利率/ROE/周转/负债率的板块位次。\n\n<!-- PEER_OPS:BEGIN 由 scripts/build_peer_ops.py 生成，勿手改 -->\n<!-- PEER_OPS:END -->",
        "## 三源交叉验证（脚本回填区）\n\n<!-- ASSET_CROSSVIEW:BEGIN -->\n<!-- ASSET_CROSSVIEW:END -->",
        block_holder(code),
        block_chan(code),
        '''## 判断与验证锚点

> ⏳ **未建立**。歌尔级页面在此处列 15 个锚点，每个含 `current / source / falsify_if / verify_status`。
> 建锚点的前提是有一手可核实数据（公告 PDF / 交易所披露），否则锚点只是二手观点，会被自己的 `falsify_if` 反复打脸。
> 参考格式：[[wiki/06-invest/02-assets/002241-歌尔股份\\|歌尔股份 §判断与验证锚点]]。

| id | 描述 | 当前值 | 状态 | 证伪条件 | 来源 |
|----|------|--------|:----:|----------|------|
| — | 待建 | — | ⏳ | — | — |''',
        f'''## 赛道归属

- 所属赛道：{sector_links(u)}
- 在赛道里的角色：{u.get('role') or '—'}（🔄 券商研报转述）
- 标的池登记：`04-meta/universe/universe.csv`（层级 {u.get('tier') or '—'}）

> 跨赛道标的要注意「赛道分散 ≠ 组合分散」：真正分散要看**收入驱动因子**
> （车企定点 / 运营商订单 / 央国企算力招标），不是看挂了几个赛道标签。''',
        f'''## 关联
- 赛道：{sector_links(u)}
- 标的总表：[[wiki/06-invest/02-assets/_index\\|标的索引]]
- 数据管线：`scripts/run_asset_pipeline.py --codes {code} --level full`
- 来源登记：[[wiki/06-invest/04-meta/source-registry\\|source-registry]]''',
    ]
    return head + "\n" + "\n\n".join(body) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", default=None, help="只生成该层级（T1/T2）；默认 T1")
    ap.add_argument("--code", help="只生成指定代码")
    ap.add_argument("--force", action="store_true", help="已存在也覆盖（慎用：会冲掉人工内容）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    uni = load_uni()
    tier = args.tier or "T1"
    codes = [args.code] if args.code else [c for c, u in uni.items() if u.get("tier") == tier]
    print(f"候选 {len(codes)} 只（tier={tier}）")

    made, skip = [], []
    for code in codes:
        u = uni.get(code) or {}
        name = u.get("name") or u_name(code) or code
        safe = re.sub(r'[\\/:*?"<>|]', '', name)   # 文件名非法字符
        fn = ASSETS / f"{code}-{safe}.md"
        if fn.exists() and not args.force:
            skip.append(fn.name)
            continue
        md = render(code, u)
        print(f"  + {fn.name}（{md.count(chr(10)) + 1} 行）")
        if not args.dry_run:
            ASSETS.mkdir(parents=True, exist_ok=True)
            fn.write_text(md, encoding="utf-8")
        made.append(fn.name)

    print(f"\n生成 {len(made)}｜跳过已存在 {len(skip)}")
    if skip:
        print("  已存在（如需覆盖加 --force，但会冲掉人工内容）：" + ", ".join(skip[:8]))
    if not args.dry_run and made:
        print("\n下一步（把回填区填满）：")
        print("  python3 scripts/build_quarterly_view.py --all --dir wiki/06-invest/02-assets")
        print("  python3 scripts/build_peer_ops.py CODE --page ...")
        print("  python3 scripts/build_asset_crossview.py CODE --page ...")


if __name__ == "__main__":
    main()
