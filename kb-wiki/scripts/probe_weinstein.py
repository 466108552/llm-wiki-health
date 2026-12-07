#!/usr/bin/env python3
"""温斯坦四阶段（Stage Analysis）证伪探针（WEINSTEIN-SCAN）：参考层部件 → 趋势线页面档。

四十轮背景（2026-12-05）：002273 水晶光电按标准链路定档 = 只做①·near6·**007**，
页面需要参考层（温斯坦色带 / MA150 / 唐奇安），但既有 `probe_local_stage.py` 的候选表
**只有 ①~④ 四族**，温斯坦与海龟从未进表 —— 309 的 −282.76pp / −549.23pp 是**临时手跑**的，
不能照搬到新标的（TR-13/14/15）。本探针把温斯坦四阶段的一次性手跑**固化成可复跑脚本**，
并强制每个标的产出**自己的** Δ。

四种接法（全部「局部」，不是全局 gate）：
  W1 Stage2 过滤   stage_entry="stage2"：只在「价>MA150 且 MA150 上倾」时允许 **②③** 入场
                   （①回踩支撑不受限 —— 与 C★ gate 同一局部化思路）
  W2 Stage4 禁仓   stage_block="stage4"：Stage4（价<MA150 且 MA150 下倾）内**禁止一切新开仓**（全局）
  W3 ①仓离场      stage_exit1=True：①仓进入 Stage4 ⇒ 离场（结构型，无 ATR，同 exit1 家族）
  W4 RS 过滤       stage_entry="rs"：只在「个股/指数 > 其 MA(rs_ma) 且该均线上倾」时允许 ②③ 入场

🚨 W1 / W4 天然只作用于 ②③ ⇒ **只做①（or3=False）的标的上无作用域**（全 0 变化）。
   这必须判 SCOPE_OK 并写明原因，**不能**记成「温斯坦无效」—— 那会把「没对象」说成「没效果」。
🚨 邻域 W5：stage_ma ∈ {100,120,150,180,200} × {W2,W3} —— 极差 >50pp = 参数悬崖，不可采。
🚨 口径三关（与 LOCALSTAGE-001 同标准）：零自由度邻域平台 / 逐年同号 / 跨标不反向。

输出：04-meta/price-model/weinstein-scan.json（多标汇总，**不**写 {code}-weinstein.json，
     避免与将来单标落盘撞名）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

import _probe_guard as G  # noqa: E402
import probe_local_stage as L  # noqa: E402
import run_trendline_pipeline as P  # noqa: E402

META = BASE / "wiki/06-invest/04-meta/price-model"

# 页面档（与 build_600406_report.py 的 MAIN_CFG 同步；改档必须两边一起改）
PAGE = {
    "600309": dict(near=2.0, pair=(1, 4), or3=True, exit="009a"),
    "600406": dict(near=5.0, pair=(1, 4), or3=False, exit="009a"),
    "002273": dict(near=6.0, pair=(1, 4), or3=False, exit="007",
                   exit_kw=dict(exit_dead12_filter=False, exit_dead72=False, exit_break_sup=True)),
}
EXPECT = {
    "600309": dict(n=31, ret=679.55, mdd=31.83),
    "600406": dict(n=30, ret=404.65, mdd=12.83),
    "002273": dict(n=44, ret=574.14, mdd=38.79),
}
# RS 基准：深市个股对标深证成指，沪市个股对标上证（与页面 __RSBENCH__ 同口径）
RS_BENCH = {"600309": "000001", "600406": "000001", "002273": "399001"}
# 本档天然无作用域（W1/W4 只约束 ②③ ⇒ only1 档没有②③仓位）
SCOPE_ONLY1 = {
    "①W1_Stage2过滤": "只做①（or3=False）⇒ ②③ 放量入场不存在，Stage2 过滤无对象（不是「规则无效」）",
    "④W4_RS过滤": "只做① ⇒ 没有 ②③ 仓位，RS 过滤无对象（不是「规则无效」）",
}


def rs_series(sym, dates):
    """把基准指数收盘按个股交易日对齐（缺失日前值填充；首段无值给 None）。"""
    rows = P.load_series(RS_BENCH[sym], "qfq")
    m = {r["date"]: r["close"] for r in rows}
    out, last = [], None
    for d in dates:
        v = m.get(d)
        if v is not None:
            last = v
        out.append(last)
    return out


def comp(rs):
    nav = 1.0
    for x in rs:
        nav *= (1 + x / 100)
    return round((nav - 1) * 100, 2)


def yearly(base, cand):
    bt, rt = {}, {}
    for t in base["trades"]:
        bt.setdefault(t["e"][:4], []).append(t["r"])
    for t in cand["trades"]:
        rt.setdefault(t["e"][:4], []).append(t["r"])
    rows = []
    for y in sorted(set(bt) | set(rt)):
        rb, rc = comp(bt.get(y, [])), comp(rt.get(y, []))
        rows.append({"year": y, "n_base": len(bt.get(y, [])), "n_cand": len(rt.get(y, [])),
                     "ret_base": rb, "ret_cand": rc, "delta": round(rc - rb, 1)})
    return rows


def run(sym, quiet=False):
    cfg = PAGE[sym]
    exp = EXPECT[sym]
    raw, rc, lines = L.build(sym)
    base_kw = dict(near=cfg["near"], pair=cfg["pair"], or3=cfg["or3"], **(cfg.get("exit_kw") or {}))
    base = L.sim_loc(raw, lines, rc, **base_kw)
    if not quiet:
        print(f"═══ {sym} 温斯坦四阶段证伪 · near={cfg['near']:g} or3={cfg['or3']} {cfg['exit']} ═══")
        print(f"基线：{base['n']} 笔 / {base['win']}% / {base['ret']:+.2f}% / 已实现回撤 {base['mdd']:.2f}% "
              f"/ Calmar {base['calmar']} / 在场 {base['expo']}% / 均持 {base['avg_hold']:.0f} 日")
    if (base["n"] != exp["n"] or abs(base["ret"] - exp["ret"]) > 0.02
            or abs(base["mdd"] - exp["mdd"]) > 0.02):
        print(f"🚨 {sym} 基线不一致（期望 {exp}）⇒ 口径已漂，停止")
        return None
    if not quiet:
        print("✅ 基线自检通过\n")

    dates = [b["date"] for b in raw]
    rs = rs_series(sym, dates)
    bench = RS_BENCH[sym]

    tests = [
        ("①W1_Stage2过滤", "只在Stage2(价>MA150且MA150上倾)允许②③", dict(stage_entry="stage2")),
        ("②W2_Stage4禁仓", "Stage4内禁止一切新开仓", dict(stage_block="stage4")),
        ("③W3_①仓Stage4离场", "①仓进入Stage4即离场", dict(stage_exit1=True)),
    ]
    for n_ in (60, 100, 150, 200):
        tests.append(("④W4_RS过滤", f"只在RS(个股/{bench})>MA{n_}且上倾时允许②③",
                      dict(stage_entry="rs", rs_close=rs, rs_ma=n_)))
    # 邻域：stage_ma 稳健性（W2/W3 各扫 5 档）
    for sma in (100, 120, 150, 180, 200):
        tests.append(("⑤W5_MA邻域·W2", f"Stage4禁仓·MA{sma}", dict(stage_block="stage4", stage_ma=sma)))
        tests.append(("⑥W5_MA邻域·W3", f"①仓Stage4离场·MA{sma}", dict(stage_exit1=True, stage_ma=sma)))

    rows, items = [], []
    for grp, lab, kw in tests:
        r = L.sim_loc(raw, lines, rc, **{**base_kw, **kw})
        kb = {(t["e"], t["x"]) for t in base["trades"]}
        kr = {(t["e"], t["x"]) for t in r["trades"]}
        rows.append((grp, lab, r, kw, len(kb & kr), len(kb - kr), len(kr - kb)))
        items.append({"group": grp, "name": lab,
                      "kw": {k: (v if k != "rs_close" else "<bench-series>") for k, v in kw.items()},
                      "kpi": {k: r[k] for k in ("n", "win", "ret", "mdd", "calmar", "expo", "avg_hold")},
                      "delta_ret": round(r["ret"] - base["ret"], 2),
                      "delta_mdd": round(r["mdd"] - base["mdd"], 2),
                      "same_trades": len(kb & kr)})

    if not quiet:
        print(f"{'接法':<20}{'做法':<40}{'笔数':>5}{'胜率':>7}{'收益%':>11}{'Δpp':>10}{'回撤%':>8}{'ΔDD':>8}")
        for grp, lab, r, _kw, same, _lo, _ga in sorted(rows, key=lambda x: -x[2]["ret"]):
            d = r["ret"] - base["ret"]
            flag = " ✅" if d > 5 else ("  " if d > -5 else " ❌")
            print(f"{grp:<20}{lab:<40}{r['n']:>5}{r['win']:>6.1f}%{r['ret']:>11.2f}{d:>+10.2f}"
                  f"{r['mdd']:>8.2f}{r['mdd']-base['mdd']:>+8.2f}{flag}")

    guard = G.group_verdicts(base, rows, scope_ok=SCOPE_ONLY1 if not cfg["or3"] else ())
    guard_ok = G.assert_clean(guard, strict=False)
    if not quiet:
        print()
    print(G.summary_line(guard))

    # 邻域极差（参数悬崖判定）
    def spread(grp):
        ds = [r[2]["ret"] - base["ret"] for r in rows if r[0] == grp]
        return round(max(ds) - min(ds), 2) if len(ds) > 1 else 0.0
    plateau = {g: spread(g) for g in ("⑤W5_MA邻域·W2", "⑥W5_MA邻域·W3")}

    # 逐年同号（取「该族里对基线伤害最小」的那一档做代表，避免用最差档讲故事）
    rep = {}
    for g in ("②W2_Stage4禁仓", "③W3_①仓Stage4离场"):
        cand = [r for r in rows if r[0] == g]
        if cand:
            b = max(cand, key=lambda x: x[2]["ret"])
            rep[g] = {"name": b[1], "delta_ret": round(b[2]["ret"] - base["ret"], 2),
                      "yearly": yearly(base, b[2])}

    verdict = {}
    for g in ("①W1_Stage2过滤", "②W2_Stage4禁仓", "③W3_①仓Stage4离场", "④W4_RS过滤"):
        cells = [r[2]["ret"] - base["ret"] for r in rows if r[0] == g]
        if not cells:
            continue
        pos = sum(1 for c in cells if c > 0.005)
        z = sum(1 for c in cells if abs(c) <= 0.005)
        verdict[g] = {"n": len(cells), "pos": pos, "zero": z, "neg": len(cells) - pos - z,
                      "best": round(max(cells), 2), "worst": round(min(cells), 2),
                      "verdict": ("无作用域（全 0 变化）" if z == len(cells) else
                                  "全负 ⇒ 证伪" if pos == 0 else
                                  f"部分正 {pos}/{len(cells)} ⇒ 需看邻域/跨标，不单独采")}

    out = {"symbol": sym,
           "params": {"near": cfg["near"], "pair": list(cfg["pair"]), "or3": cfg["or3"],
                      "exit": cfg["exit"], "start": L.START, "rs_bench": bench},
           "baseline": {k: base[k] for k in ("n", "win", "ret", "mdd", "calmar", "expo", "avg_hold")},
           "tests": items, "verdict": verdict, "plateau_gap": plateau,
           "rep_yearly": rep, "guard": guard, "guard_ok": guard_ok}
    if not quiet:
        print(f"\n逐族判定：")
        for g, v in verdict.items():
            print(f"  {g:<20} 正{v['pos']}/零{v['zero']}/负{v['neg']}  最优 {v['best']:+.2f}pp "
                  f"最差 {v['worst']:+.2f}pp  ⇒ {v['verdict']}")
        print(f"  邻域极差：W2 {plateau['⑤W5_MA邻域·W2']:.2f}pp / W3 {plateau['⑥W5_MA邻域·W3']:.2f}pp"
              f"（>50pp ⇒ 参数悬崖）")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    syms = [a.symbol] if a.symbol else ["600309", "600406", "002273"]
    res = {"meta": {"rule": "温斯坦四阶段（Stage Analysis）局部接法证伪",
                    "src": "SRC-20261205-WEINSTEIN-001",
                    "stage_ma": "MA150 ≈ 30周均线；斜率窗口 20 日",
                    "note": "W1/W4 只约束②③ ⇒ only1 档天然无作用域，判 SCOPE_OK 不判无效"},
           "symbols": {}}
    bad = 0
    for s in syms:
        r = run(s)
        if r is None:
            return 1
        res["symbols"][s] = r
        bad += 0 if r["guard_ok"] else 1
        print()
    p = Path(a.out) if a.out else META / "weinstein-scan.json"
    if a.symbol:
        p = META / f"{a.symbol}-weinstein-scan.json"
    p.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"→ {p.relative_to(BASE) if p.is_relative_to(BASE) else p}")
    return 0 if not bad else 2


if __name__ == "__main__":
    sys.exit(main())
