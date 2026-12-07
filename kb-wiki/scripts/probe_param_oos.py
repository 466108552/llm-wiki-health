#!/usr/bin/env python3
"""规则参数样本外检验（PARAM-OOS）：页面档的每个「局部维度」是否只是某段行情的拟合。

🚨 为什么必须有这一层（2026-12-05 三十八轮）：
   `probe_lookahead.py` 只能证明 **端点/指标** 没用未来；但 `gate=72`、`exit1=(30,8.0)`
   这些**规则参数本身是拿全样本 2012-2026 选出来的**。站在 2019 年底的人根本不知道该选 72。
   这就是「参数选择前视」—— 用户要求「T 日不可用 T+N 的规则」时，它和端点前视同等重要。

判据（对每个参数）：
   把样本按 `--split` 切成 S1 / S2，分别算 Δ收益、Δ回撤（相对同段 base）。
   · 两段**同向**（都为正或都为负）⇒ ROBUST，可作实时规则
   · 两段**反向**              ⇒ 🚨 IN-SAMPLE，禁写成「规则」，只能在页面标注为「样本内拟合」
   · 某段零变化                ⇒ SCOPE（该段没有作用对象）

用法：
  python3 scripts/probe_param_oos.py                    # 页面档口径（全样本结构）
  python3 scripts/probe_param_oos.py --split 2018-01-01
输出：04-meta/price-model/{code}-param-oos.json
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))

import build_rolling_trendline_backtest as B  # noqa: E402
import run_trendline_pipeline as R  # noqa: E402

META = BASE / "wiki/06-invest/04-meta/price-model"

CFG = {
    # 🚨 page 已按 SRC-20261205-LOOKAHEAD-001 撤 gate ⇒ 当前页 = exit1 only。
    #    第一组（vs 裸档）回答「这个维度单独值不值」；第二组（vs 页面档）回答
    #    「在当前档之上再叠它，还值不值」——后者才是落档决策口径。
    "600309": dict(near=2, pair=(1, 4), or3=True, gates=(None, 30, 50, 72, 90, 120),
                   exits=(None, (30, 8.0)), page=dict(gate=None, exit1=(30, 8.0))),
    # 🚨 002273 水晶光电（2026-12-05 接入）：本标的的可疑维度**不是 gate**（只做① ⇒ ②③ 无作用域），
    #    而是 **near**（邻域极差 413pp、非单调 ⇒ 疑为参数噪声）与**离场档**（007 vs 006 差 191pp）。
    #    page = 只做① · near6 · 007；裸档 = 同 near 的 009a（30 笔 / +2%）⇒ 单维与边际都在这条线上测。
    "002273": dict(near=6, pair=(1, 4), or3=False, gates=(None,), exits=(None,),
                   nears=(4, 5, 7, 8, 10, 12, 15),
                   exit_modes=("006", "008", "009"),
                   page=dict(gate=None, exit1=None, near=6, exit_mode="007")),
}


def load(sym, kind="raw"):
    return json.loads((META / f"{sym}-daily-2010-{kind}.json").read_text(encoding="utf-8"))["rows"]


def seg(trades, split):
    """按**离场日**切段复利（离场日决定这笔收益落在哪一段）。"""
    out = {}
    for part in ("S1", "S2"):
        nav, peak, mdd, n = 1.0, 1.0, 0.0, 0
        for t in trades:
            ok = (t["x"] < split) if part == "S1" else (t["x"] >= split)
            if not ok:
                continue
            nav *= 1 + t["r"] / 100
            n += 1
            peak = max(peak, nav)
            mdd = max(mdd, (peak - nav) / peak * 100)
        out[part] = {"n": n, "ret": round(100 * (nav - 1), 2), "mdd": round(mdd, 2)}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="600309")
    ap.add_argument("--split", default="2020-01-01")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    sym = a.symbol
    if sym in CFG:
        c = CFG[sym]  # 2 只历史档的研究维度逐字节不变
    else:
        # 🚨 2026-12-06 通用化：新标的无 gate/exit1 局部规则（机器定档只有 near/exit/pair/entry），
        #    故只测两标共有的「near 邻域 + 离场档」两维，维度定义同 002273 分支。
        pc = META / f"{sym}-picked-config.json"
        if not pc.exists():
            raise SystemExit(f"🚨 {sym} 未在 CFG 白名单且缺 {pc}（先跑 pick_main_config.py）")
        d = json.loads(pc.read_text(encoding="utf-8"))
        m = d["main_cfg"]
        n = m["near"]
        c = dict(near=n, pair=tuple(m["pair"]), or3=(m["entry"] == "or3"),
                 gates=(None,), exits=(None,),
                 nears=tuple(sorted({x for x in (max(2, n - 2), max(2, n - 1), n + 1, n + 2, 12)
                                     if x != n and 2 <= x <= 40})),
                 exit_modes=tuple(x for x in ("006", "008", "009", "009a") if x != m["exit"]),
                 page=dict(gate=None, exit1=None, near=n, exit_mode=m["exit"]))

    raw, hfq = load(sym), load(sym, "hfq")
    ret = {b["date"]: b["close"] for b in hfq}
    st = R.build_structure(raw, "tight", "realhl", "realdate")

    def sim(gate=None, exit1=None, near=None, exit_mode="009a"):
        """near/exit_mode 为 None/默认时 = 本标的裸档口径（009a）；309/406 输出逐字节不变。"""
        ex = B.EXIT_PRESETS[exit_mode]
        return B.simulate(raw, st["lines"], ret,
                          near=(c["near"] if near is None else near),
                          exit_dead72=ex["exit_dead72"],
                          exit_dead12_filter=ex["exit_dead12_filter"],
                          exit_break_sup=ex["exit_break_sup"],
                          exit_vol_th=1.5, exit_m12_window=10, entry_vol_th=1.5,
                          entry_gold12_vol=c["or3"], entry_gold72_vol=c["or3"],
                          entry_near_pair=c["pair"], entry_gate_pxma=gate,
                          exit1_hold_loss=exit1, start="2012-01-01")

    base = sim()
    b_seg = seg(base["trades"], a.split)
    print(f"══ 参数样本外 {sym}（切分 {a.split}）══")
    print(f"base（裸三条OR / 只做①）全样本 {base['n']} 笔 {base['ret']:+.2f}% DD {base['mdd']:.2f}%")
    print(f"   S1 {b_seg['S1']['n']:>3} 笔 {b_seg['S1']['ret']:>+9.2f}% DD {b_seg['S1']['mdd']:>5.2f}%"
          f" | S2 {b_seg['S2']['n']:>3} 笔 {b_seg['S2']['ret']:>+9.2f}% DD {b_seg['S2']['mdd']:>5.2f}%")

    rows, marg = [], []

    def add(label, kw, ref=None, bucket=None):
        r = sim(**kw)
        s = seg(r["trades"], a.split)
        ref = ref or b_seg
        d1 = round(s["S1"]["ret"] - ref["S1"]["ret"], 2)
        d2 = round(s["S2"]["ret"] - ref["S2"]["ret"], 2)
        dd1 = round(s["S1"]["mdd"] - ref["S1"]["mdd"], 2)
        dd2 = round(s["S2"]["mdd"] - ref["S2"]["mdd"], 2)
        if d1 == 0 and d2 == 0:
            verdict = "SCOPE"          # 该参数在本标的本档没有作用对象
        elif (d1 > 0) == (d2 > 0) or d1 == 0 or d2 == 0:
            verdict = "ROBUST"
        else:
            verdict = "IN-SAMPLE"      # 🚨 方向相反
        rec = {"label": label, "kw": {k: (list(v) if isinstance(v, tuple) else v)
                                      for k, v in kw.items()},
               "n": r["n"], "ret": r["ret"], "mdd": r["mdd"],
               "S1": {**s["S1"], "d_ret": d1, "d_mdd": dd1},
               "S2": {**s["S2"], "d_ret": d2, "d_mdd": dd2},
               "verdict": verdict}
        (rows if bucket is None else bucket).append(rec)
        mark = {"ROBUST": "✅", "IN-SAMPLE": "🚨", "SCOPE": "◦"}[verdict]
        print(f"  {mark} {label:<16} 全 {r['n']:>3}笔 {r['ret']:>+9.2f}% DD {r['mdd']:>5.2f}%"
              f" | S1 Δ{d1:>+8.2f}pp / DD{d_dd1(dd1):>6}  | S2 Δ{d2:>+8.2f}pp / DD{d_dd1(dd2):>6}")
        return rec

    for g in c["gates"]:
        if g is None:
            continue
        add(f"gate={g}", dict(gate=g))
    for x in c["exits"]:
        if x is None:
            continue
        add(f"exit1={x}", dict(exit1=x))
    # 🚨 near / 离场档 维度（002273 新增；不配置该键的老标的逐字节不变）
    for nr in c.get("nears") or []:
        if nr == c["near"]:
            continue
        add(f"near={nr:g}", dict(near=nr))
    for em in c.get("exit_modes") or []:
        add(f"exit={em}", dict(exit_mode=em))
    _pg = c["page"]
    _pg_dims = [x for x in (("gate", _pg["gate"]), ("exit1", _pg["exit1"]),
                            ("near", _pg.get("near") if _pg.get("near") != c["near"] else None),
                            ("exit_mode", _pg.get("exit_mode") if _pg.get("exit_mode") not in (None, "009a") else None))
                if x[1]]
    add("page（当前档）" if _pg_dims else "page（= 裸档）",
        dict(gate=_pg["gate"], exit1=_pg["exit1"],
             near=_pg.get("near"), exit_mode=_pg.get("exit_mode") or "009a"))

    # ── 第二组：在当前页面档之上再叠一个维度（边际贡献）──────────────────
    # 🚨 为什么必须单列：第一组的 gate 是「裸档 + gate」测的，而页面档另有 exit1。
    #    若 exit1 恰好修掉 gate 在 S1 的伤，那「gate 是样本内参数」的结论就不够彻底。
    pg = c["page"]
    _pg_kw = dict(gate=pg["gate"], exit1=pg["exit1"], near=pg.get("near"),
                  exit_mode=pg.get("exit_mode") or "009a")
    p_seg = seg(sim(**_pg_kw)["trades"], a.split)
    _pg_desc = " + ".join([x for x in [
        ("gate=" + str(pg["gate"])) if pg["gate"] else "",
        "exit1" if pg["exit1"] else "",
        (f"near{pg['near']:g}" if pg.get("near") != c["near"] else ""),
        (f"exit={pg['exit_mode']}" if pg.get("exit_mode") not in (None, "009a") else "")] if x]) or "裸档"
    print(f"\n── 边际：在页面档之上（当前 = {_pg_desc}）──")
    for g in c["gates"]:
        if g is None or g == pg["gate"]:
            continue
        add(f"＋gate={g}", {**_pg_kw, "gate": g}, ref=p_seg, bucket=marg)
    for nr in c.get("nears") or []:
        if nr == pg.get("near"):
            continue
        add(f"＋near={nr:g}", {**_pg_kw, "near": nr}, ref=p_seg, bucket=marg)
    for em in c.get("exit_modes") or []:
        if em == pg.get("exit_mode"):
            continue
        add(f"＋exit={em}", {**_pg_kw, "exit_mode": em}, ref=p_seg, bucket=marg)

    bad = [r for r in rows if r["verdict"] == "IN-SAMPLE"]
    scope = [r for r in rows if r["verdict"] == "SCOPE"]
    bad_m = [r for r in marg if r["verdict"] == "IN-SAMPLE"]
    print()
    for r in bad:
        print(f"🚨 {r['label']}：S1 Δ{r['S1']['d_ret']:+.2f}pp / S2 Δ{r['S2']['d_ret']:+.2f}pp ⇒ "
              f"**方向相反**，是拿全样本选出来的参数，站在 S1 末端不可能选出它")
    for r in scope:
        print(f"◦ {r['label']}：本标的本档无作用对象（只做① ⇒ ②③ 的 gate 无处可施）")
    for r in bad_m:
        print(f"🚨 边际 ＋{r['label'].lstrip('＋')}：S1 Δ{r['S1']['d_ret']:+.2f}pp / "
              f"S2 Δ{r['S2']['d_ret']:+.2f}pp ⇒ 即便叠在页面档之上**仍方向相反**，"
              f"exit1 也修不掉它在 S1 的伤 ⇒ 撤销结论对组合口径同样成立")
    if not bad:
        print("✅ 全部参数两段同向 ⇒ 可作实时规则")

    out = {"symbol": sym, "split": a.split, "range": ["2012-01-01", "2099-01-01"],
           "base": {"n": base["n"], "ret": base["ret"], "mdd": base["mdd"], **b_seg},
           "page": {"n": p_seg["S1"]["n"] + p_seg["S2"]["n"], **pg},
           "params": rows,
           "marginal": {"ref": "page", **p_seg, "params": marg},
           "in_sample": [r["label"] for r in bad],
           "in_sample_marginal": [r["label"] for r in bad_m],
           "scope": [r["label"] for r in scope],
           "verdict": ("存在样本内参数，" + "、".join(r["label"] for r in bad)) if bad else "全部两段同向"}
    p = Path(a.out) if a.out else META / f"{sym}-param-oos.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"→ {p.relative_to(BASE) if p.is_relative_to(BASE) else p}")
    return 0


def d_dd1(v: float) -> str:
    return f"{v:>+6.2f}"


if __name__ == "__main__":
    sys.exit(main())
