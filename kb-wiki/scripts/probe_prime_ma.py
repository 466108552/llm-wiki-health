#!/usr/bin/env python3
"""素数均线组合观测力（PRIMEMA-001）：用户 2026-12-06 给的 6 组 5 线组合有没有用？

用户原话（2026-12-06 四十九轮）给了 6 组、每组 5 个 ≤100 的素数周期，用途是「日K均线观察」：
    A 保守替代 5-11-19-43-59   ≈ 5/10/20/40/60
    B 均衡趋势 7-13-29-53-89   ≈ 7/13/30/55/90
    C 长线趋势 11-23-43-67-97  ≈ 10/20/45/65/100
    D 一目素数 5-11-17-29-53   ≈ 9/26/52
    E 多线观察 5-13-31-61-97   ≈ 5/13/30/60/100
    F 超长观察 3-7-17-37-97    ≈ 超短到超长

🚨 语义边界（必须先分清，否则结论会被误用到引擎里）：
    本探针测的是**多均线排列/发散当判读器**（用户用法），
    **不是** `build_structure()` 的端点源（那个是**单一**均线对 M5×M72 驱动合成K线，
    相关结论见 FASTPAIR-001 / probe_fast_pair.py）。两者不可互引。

同时算「传统对照组」⇒ 直接回答用户的问题「换成素数后差异大不大」：
    素数组 vs 传统组，同口径逐项比。若差 ≤2pp ⇒ 换素数没有实质变化。

L1 排列状态频率：严格多排（ma5>ma11>…>ma_last 全升序）/ 严格空排 / 混合
L2 多排后 20 日 / 空排后 20 日：均值、胜率、相对全样本基准的超额
L3 判读力 spread = 多排后 20 日均值 − 空排后 20 日均值
L4 发散度 D=(max−min)/close 分位数 + 粘合/发散分箱后的 20 日振幅
L5 组间一致性：与 B 组（用户推荐组）的多排状态重合率 ⇒ 6 组是不是同一件事
L6 素数 vs 传统对照：逐项差值

用法：
    python3 scripts/probe_prime_ma.py [--symbol 002273] [--syms 6] [--step 5] [--horizon 20]
"""
import argparse
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_trendline_pipeline as P  # noqa: E402

META = Path(__file__).resolve().parent.parent / "wiki/06-invest/04-meta/price-model"
SYMS3 = ("002273", "600309", "600406")
SYMS6 = ("002273", "600309", "600406", "600369", "000001", "399001")

# 用户给的 6 组（素数）
GROUPS = {
    "A保守替代": [5, 11, 19, 43, 59],
    "B均衡趋势": [7, 13, 29, 53, 89],
    "C长线趋势": [11, 23, 43, 67, 97],
    "D一目素数": [5, 11, 17, 29, 53],
    "E多线观察": [5, 13, 31, 61, 97],
    "F超长观察": [3, 7, 17, 37, 97],
}
# 用户标注的「大致替代传统组合」
TRAD = {
    "A保守替代": [5, 10, 20, 40, 60],
    "B均衡趋势": [7, 13, 30, 55, 90],
    "C长线趋势": [10, 20, 45, 65, 100],
    "D一目素数": [9, 26, 52, 52, 52],   # 用户只给 3 个值 ⇒ 退化，单独处理
    "E多线观察": [5, 13, 30, 60, 100],
    "F超长观察": [3, 7, 17, 37, 100],
}


def smas(closes, ns):
    """返回 {n: [ma or None 逐 bar]}"""
    out = {}
    for n in ns:
        arr = [None] * len(closes)
        s = 0.0
        for i, c in enumerate(closes):
            s += c
            if i >= n:
                s -= closes[i - n]
            if i + 1 >= n:
                arr[i] = s / n
        out[n] = arr
    return out


def state_at(ma, ns, i):
    """严格多排 / 严格空排 / 混合；任一 None ⇒ None"""
    v = [ma[n][i] for n in ns]
    if any(x is None for x in v):
        return None
    if all(v[k] > v[k + 1] for k in range(len(v) - 1)):
        return "多排"
    if all(v[k] < v[k + 1] for k in range(len(v) - 1)):
        return "空排"
    return "混合"


def run(sym, groups, trad, step=5, horizon=20):
    raw = P.load_series(sym, "raw")
    # 🚨 用后复权/前复权都行？此处用 raw（与 probe_fast_pair 同口径），只做判读不涉除权收益
    closes = [b["close"] for b in raw]
    n = len(closes)

    # 全样本基准：任意 T 后 horizon 日收益均值（含所有 T，不抽样）
    base_ret = [100 * (closes[i + horizon] / closes[i] - 1) for i in range(n - horizon)]

    res = {}
    all_ns = sorted({x for g in groups.values() for x in g} | {x for g in trad.values() for x in g})
    ma = smas(closes, all_ns)

    for name, ns in groups.items():
        ns = list(dict.fromkeys(ns))          # 去重（D 组传统对照有重复）
        if len(ns) < 2:
            res[name] = None
            continue
        acc = dict(n=0, cnt={"多排": 0, "空排": 0, "混合": 0},
                   ret={"多排": [], "空排": [], "混合": []},
                   Dvals=[], Dbox={})
        # L5 与 B 组一致性需要按 T 存状态
        states = {}
        for T in range(max(ns) + horizon, n - horizon, step):
            s = state_at(ma, ns, T)
            if s is None:
                continue
            acc["n"] += 1
            acc["cnt"][s] += 1
            r = 100 * (closes[T + horizon] / closes[T] - 1)
            acc["ret"][s].append(r)
            states[T] = s
            # 发散度
            v = [ma[x][T] for x in ns]
            D = 100 * (max(v) - min(v)) / closes[T]
            acc["Dvals"].append((D, r))
        res[name] = dict(acc=acc, states=states)

    # 基准
    base_mean = sum(base_ret) / len(base_ret)
    base_win = 100 * sum(1 for x in base_ret if x > 0) / len(base_ret)

    # L4 发散度分箱（用 B 组的标准，各组按自身分位切）
    for name, r in res.items():
        if not r:
            continue
        Dv = sorted(x[0] for x in r["acc"]["Dvals"])
        if not Dv:
            continue
        q1 = Dv[int(len(Dv) * .25)]
        q3 = Dv[int(len(Dv) * .75)]
        r["D_q1"], r["D_q3"] = q1, q3
        box = {"粘合(≤Q1)": [], "中段": [], "发散(≥Q3)": []}
        for D, rr in r["acc"]["Dvals"]:
            k = "粘合(≤Q1)" if D <= q1 else ("发散(≥Q3)" if D >= q3 else "中段")
            box[k].append(rr)
        r["Dbox"] = box

    # L5 与 B 组重合
    if "B均衡趋势" in res and res["B均衡趋势"]:
        bst = res["B均衡趋势"]["states"]
        for name, r in res.items():
            if not r or name == "B均衡趋势":
                continue
            common = set(bst) & set(r["states"])
            if not common:
                r["agree"] = None
                continue
            same = sum(1 for T in common if bst[T] == r["states"][T])
            both_dir = [T for T in common if bst[T] in ("多排", "空排")
                        and r["states"][T] in ("多排", "空排")]
            same_dir = sum(1 for T in both_dir if bst[T] == r["states"][T])
            r["agree"] = (100 * same / len(common),
                          100 * same_dir / len(both_dir) if both_dir else None,
                          len(both_dir))

    # 素数 vs 传统
    for name in groups:
        if name not in trad or not res.get(name):
            continue
        tn = list(dict.fromkeys(trad[name]))
        if len(tn) < 2 or tn == list(dict.fromkeys(groups[name])):
            continue
        tma_ok = all(x in ma for x in tn) and all(ma[x] is not None for x in tn)
        if not tma_ok:
            continue
        racc = dict(n=0, cnt={"多排": 0, "空排": 0, "混合": 0}, ret={"多排": [], "空排": [], "混合": []})
        for T in range(max(tn) + horizon, n - horizon, step):
            s = state_at(ma, tn, T)
            if s is None:
                continue
            racc["n"] += 1
            racc["cnt"][s] += 1
            racc["ret"][s].append(100 * (closes[T + horizon] / closes[T] - 1))
        res[name]["trad"] = racc

    return res, base_mean, base_win, n


def fmt(a):
    return f"{a:+.1f}%" if a is not None else "—"


def report(sym, res, base_mean, base_win, n, horizon):
    print(f"\n{'═'*100}")
    print(f"{sym}  n={n}  bar 基准：全样本 {horizon} 日均值 {base_mean:+.2f}% / 胜率 {base_win:.1f}%")
    print(f"  {'组':<12}{'状态占比 多/空/混':<20}{'多排后20日':>11}{'空排后20日':>11}"
          f"{'spread':>9}{'多排胜率':>9}{'粘合':>8}{'发散':>8}")
    for name, r in res.items():
        if not r:
            print(f"  {name:<12}(退化，跳过)")
            continue
        a = r["acc"]
        tot = a["n"] or 1
        pm = 100 * a["cnt"]["多排"] / tot
        ps = 100 * a["cnt"]["空排"] / tot
        px = 100 * a["cnt"]["混合"] / tot
        rm = sum(a["ret"]["多排"]) / len(a["ret"]["多排"]) if a["ret"]["多排"] else None
        rs = sum(a["ret"]["空排"]) / len(a["ret"]["空排"]) if a["ret"]["空排"] else None
        wm = 100 * sum(1 for x in a["ret"]["多排"] if x > 0) / len(a["ret"]["多排"]) if a["ret"]["多排"] else None
        spread = (rm - rs) if (rm is not None and rs is not None) else None
        bm = sum(r["Dbox"]["粘合(≤Q1)"]) / len(r["Dbox"]["粘合(≤Q1)"]) if r["Dbox"]["粘合(≤Q1)"] else None
        bd = sum(r["Dbox"]["发散(≥Q3)"]) / len(r["Dbox"]["发散(≥Q3)"]) if r["Dbox"]["发散(≥Q3)"] else None
        print(f"  {name:<12}{pm:>5.0f}/{ps:<4.0f}/{px:<8.0f}{fmt(rm):>11}{fmt(rs):>11}"
              f"{fmt(spread):>9}{(f'{wm:.0f}%' if wm is not None else '—'):>9}"
              f"{fmt(bm):>8}{fmt(bd):>8}")

    print(f"\n  ── L5 与「B 均衡趋势」组的状态一致性（同一标的、同一 T）")
    for name, r in res.items():
        if not r or name == "B均衡趋势" or "agree" not in r or r["agree"] is None:
            continue
        ag, agd, nb = r["agree"]
        s = f"三态重合 {ag:.1f}%"
        if agd is not None:
            s += f" ｜ 只看多/空排 {agd:.1f}%（n={nb}）"
        print(f"     {name:<12}{s}")

    print(f"\n  ── L6 素数组 vs 传统对照组（同口径逐项差）")
    any_t = False
    for name, r in res.items():
        if not r or "trad" not in r:
            continue
        any_t = True
        a, t = r["acc"], r["trad"]
        rm = sum(a["ret"]["多排"]) / len(a["ret"]["多排"]) if a["ret"]["多排"] else None
        tm = sum(t["ret"]["多排"]) / len(t["ret"]["多排"]) if t["ret"]["多排"] else None
        rs = sum(a["ret"]["空排"]) / len(a["ret"]["空排"]) if a["ret"]["空排"] else None
        ts = sum(t["ret"]["空排"]) / len(t["ret"]["空排"]) if t["ret"]["空排"] else None
        dp = 100 * a["cnt"]["多排"] / a["n"] - 100 * t["cnt"]["多排"] / t["n"]
        print(f"     {name:<12}多排占比 素{a['cnt']['多排']*100/a['n']:.0f}% / 传{t['cnt']['多排']*100/t['n']:.0f}%"
              f"（差 {dp:+.1f}pp）｜ 多排后 素{fmt(rm)} / 传{fmt(tm)}"
              f"（差 {((rm or 0)-(tm or 0)):+.1f}pp）"
              f"｜ 空排后 素{fmt(rs)} / 传{fmt(ts)}（差 {((rs or 0)-(ts or 0)):+.1f}pp）")
    if not any_t:
        print("     （无可用传统对照）")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default=None)
    ap.add_argument("--syms", default="3", choices=("3", "6"))
    ap.add_argument("--step", type=int, default=5)
    ap.add_argument("--horizon", type=int, default=20)
    args = ap.parse_args()
    syms = (args.symbol,) if args.symbol else (SYMS6 if args.syms == "6" else SYMS3)
    out = {}
    for s in syms:
        print(f"跑 {s} …", flush=True)
        res, bm, bw, n = run(s, GROUPS, TRAD, args.step, args.horizon)
        report(s, res, bm, bw, n, args.horizon)
        out[s] = {"base20": bm, "base_win": bw, "n": n, "groups": {}}
        for name, r in res.items():
            if not r:
                out[s]["groups"][name] = None
                continue
            a = r["acc"]
            out[s]["groups"][name] = {
                "ns": GROUPS[name],
                "n": a["n"],
                "cnt": a["cnt"],
                "ret_mean": {k: (sum(v) / len(v) if v else None) for k, v in a["ret"].items()},
                "ret_n": {k: len(v) for k, v in a["ret"].items()},
                "win_multi": (100 * sum(1 for x in a["ret"]["多排"] if x > 0) / len(a["ret"]["多排"])
                              if a["ret"]["多排"] else None),
                "D_q1": r.get("D_q1"), "D_q3": r.get("D_q3"),
                "Dbox_mean": {k: (sum(v) / len(v) if v else None) for k, v in r["Dbox"].items()},
                "agree": r.get("agree"),
                "trad": ({k: v for k, v in r["trad"].items() if k != "ret"}
                         | {"ret_mean": {k: (sum(v) / len(v) if v else None)
                                         for k, v in r["trad"]["ret"].items()}})
                        if "trad" in r else None,
            }
    tag = "_s6" if args.syms == "6" else ""
    p = META / f"prime-ma-scan{tag}.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n→ 已写 {p}")


if __name__ == "__main__":
    main()
