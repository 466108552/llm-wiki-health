#!/usr/bin/env python3
"""前视偏差审计（LOOKAHEAD，600309 页面档）：证明「T 日只用 ≤T 的信息」。

🚨 判据不是「代码看起来没 shift」——那只能证明指标层；结构与选线层必须**重建验真**：
   对每个交易日 T，只用 `raw[:T+1]` 重跑 端点→合成K线→ABC→线池→选线，得到 T 日**本来会选出的线**，
   再与全样本版（`build_structure(raw)` 的 lines[T]）逐日对比。
   · 若两者一致     ⇒ 全样本版在 T 日没有用到未来端点（前视不存在）
   · 若大量不一致   ⇒ 前视存在，且用 wf 线重跑回测即可量化虚增

分项：
  L1 结构 walk-forward   逐日重建选线 → 拼成 lines_wf → 跑页面档全参数，与页面 KPI 对比
  L2 端点改写            prefix 里「当时存在、后来消失/改价」的端点（全样本集是事后筛过的证据）
  L3 BIRTH 收敛          BIRTH_CONFIRM 0..30 全参数扫描；**未收敛 ⇒ 仍在吃未来**
  L4 成交时点            信号日收盘成交 vs 次日开盘成交（页面档全参数，含 gate/exit1）
  L5 复权前视            hfq 是否真后复权（hfq/raw 因子随时间的单调性）
  L6 末日线              payload 最后一日线 == wf 最后一日线？

用法：
  python3 scripts/probe_lookahead.py                 # 全量 wf（3970 日，约 4~6 分钟）
  python3 scripts/probe_lookahead.py --step 5        # 每 5 日重建（快速体检）
  python3 scripts/probe_lookahead.py --symbol 600406 --step 5
输出：04-meta/price-model/{code}-lookahead.json
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))

import _probe_guard as G  # noqa: E402
import build_rolling_trendline_backtest as B  # noqa: E402
import run_trendline_pipeline as R  # noqa: E402

META = BASE / "wiki/06-invest/04-meta/price-model"

# 页面档（600309 / 600406 各自的已落档参数；KPI 用来守门，复现不了就直接退出）
PAGE = {
    # 🚨 三十八轮：gate 已撤（样本内参数，见 SRC-20261205-LOOKAHEAD-001）⇒ 基线随之改为
    #    「三条OR · near2 · 009a · ①仓止损」= 32 笔 / +792.49% / DD 27.95%
    "600309": dict(near=2, pair=(1, 4), or3=True, gate=None, exit1=(30, 8.0),
                   n=32, ret=792.49, mdd=27.95),
    "600406": dict(near=5, pair=(1, 4), or3=False, gate=None, exit1=None,
                   n=30, ret=404.65, mdd=12.83),
    # 🚨 002273 水晶光电（2026-12-05 接入）：页面定档 = 只做①·near6·**007**。
    #    `R.run_backtest` 原写死 `B.EXIT_PRESETS[EXIT_MODE]`（009a），故新增 `exit_mode` 键按档切换
    #    （默认 "009a" ⇒ 309/406 零影响）。前视审计的 L1（结构一致率）与离场档无关，
    #    但 L3（birth 收敛）/L4（次日开盘）必须与出货页同档才有意义。
    "002273": dict(near=6, pair=(1, 4), or3=False, gate=None, exit1=None, exit_mode="007",
                   n=44, ret=574.14, mdd=38.79),
}


def load(sym, kind="raw"):
    return json.loads((META / f"{sym}-daily-2010-{kind}.json").read_text(encoding="utf-8"))["rows"]


def run_page(raw, lines, hq_rows, cfg):
    """hq_rows = hfq 的 rows（list）；run_backtest 内部自己 ret_map。

    🚨 `R.run_backtest` 用模块常量 `R.EXIT_MODE` 取离场预设（原写死 009a）。这里按 cfg 的
       `exit_mode` 显式设置，缺省 "009a" ⇒ 309/406 行为逐字节不变。
    """
    R.EXIT_MODE = cfg.get("exit_mode") or "009a"
    return R.run_backtest(raw, lines, hq_rows, near=cfg["near"], pair=cfg["pair"],
                          or3=cfg["or3"], gate=cfg["gate"], exit1=cfg["exit1"])


def structure_prefix(raw_p, t):
    """只用 raw[:t+1] 重建，返回 T 日**当时**可选出的线（含 birth 严格过滤）。

    🚨 两个必须自己做的修正（不能直接用 build_structure 的产物）：
      1. `build_line_pool` 的 birth 会 `min(cdy+BIRTH, len-1)` 夹断 ⇒ 前缀里刚出生/未出生的线
         会被 clamp 到末日「提前可用」。这里显式按原始索引剔除 `cdy + BIRTH_CONFIRM > t`。
      2. 前缀重建后 `len(dates)-1 == t`，所以上面的过滤必须用**原始 bar 索引**比较。
    """
    st = R.build_structure(raw_p, "tight", "realhl", "realdate")
    cdy_max = t - B.BIRTH_CONFIRM
    pool = {"eps": st["pool"]["eps"],
            "top": [l for l in st["pool"]["top"] if l["cdy"] <= cdy_max],
            "bottom": [l for l in st["pool"]["bottom"] if l["cdy"] <= cdy_max]}
    lines = B.make_lines_pool(raw_p, pool, enforce_order=True, pick="tight")
    return lines[-1], st, pool


def node_key(n):
    if not n:
        return None
    return (n["tag"], n["A"]["date"], n["C"]["date"], round(n["px"], 2))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="600309")
    ap.add_argument("--step", type=int, default=1, help="每 N 个交易日重建一次（1=全量）")
    ap.add_argument("--start", default="2012-01-01")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    sym = a.symbol
    if sym in PAGE:
        cfg = PAGE[sym]  # 3 只历史档逐字节不变
    else:
        # 🚨 2026-12-06 通用化：新标的从机器定档落盘动态读，避免 KeyError + 硬编码扩散。
        pc = META / f"{sym}-picked-config.json"
        if not pc.exists():
            raise SystemExit(f"🚨 {sym} 未在 PAGE 白名单且缺 {pc}（先跑 pick_main_config.py）")
        d = json.loads(pc.read_text(encoding="utf-8"))
        m, ch = d["main_cfg"], d["chosen"]
        cfg = dict(near=m["near"], pair=tuple(m["pair"]), or3=(m["entry"] == "or3"),
                   gate=None, exit1=None, exit_mode=m["exit"],
                   n=ch["n"], ret=ch["ret"], mdd=ch["mdd"])

    raw = load(sym, "raw")
    hfq = load(sym, "hfq")
    hq = {b["date"]: b["close"] for b in hfq}
    dates = [b["date"] for b in raw]
    i0 = next(i for i, d in enumerate(dates) if d >= a.start)

    print(f"══ 前视审计 {sym}（wf step={a.step}，{dates[i0]}~{dates[-1]}，{len(dates)-i0} 交易日）══")

    # ── 基线守门：页面档参数必须复现页面 KPI，否则后面的对比没有意义 ──────────
    st_full = R.build_structure(raw, "tight", "realhl", "realdate")
    base = run_page(raw, st_full["lines"], hfq, cfg)
    got = (base["n"], base["ret"], base["mdd"])
    exp = (cfg["n"], cfg["ret"], cfg["mdd"])
    ok_base = got == exp
    print(f"基线守门：{got[0]} 笔 / {got[1]:+.2f}% / DD {got[2]:.2f}%  "
          f"{'✅ 复现页面档' if ok_base else f'🚨 与页面档 {exp} 不符'}")
    if not ok_base:
        print("🚨 参数口径漂移，审计中止")
        return 3

    # ── L1 结构 walk-forward ─────────────────────────────────────────────
    t0 = time.time()
    lines_full = st_full["lines"]
    lines_wf = list(lines_full)          # 未重建的日子先沿用（step>1 时）
    diff_rows, ep_rewrites = [], []
    n_cmp = n_same = n_tagdiff = n_pxdiff = n_one_side = 0
    for t in range(i0, len(raw), a.step):
        ln_wf, st_p, pool_p = structure_prefix(raw[:t + 1], t)
        line_full = lines_full[t]
        n_cmp += 1
        if node_key(ln_wf and ln_wf["res"]) == node_key(line_full and line_full["res"]) and \
           node_key(ln_wf and ln_wf["sup"]) == node_key(line_full and line_full["sup"]):
            n_same += 1
        else:
            kind = "one_side" if (bool(ln_wf) != bool(line_full)) else \
                   ("tag" if (node_key(ln_wf and ln_wf["res"])[:3] != node_key(line_full and line_full["res"])[:3] or
                              node_key(ln_wf and ln_wf["sup"])[:3] != node_key(line_full and line_full["sup"])[:3])
                    else "px")
            if kind == "one_side":
                n_one_side += 1
            elif kind == "tag":
                n_tagdiff += 1
            else:
                n_pxdiff += 1
            diff_rows.append({"date": dates[t], "kind": kind,
                              "full": {"res": node_key(line_full and line_full["res"]),
                                       "sup": node_key(line_full and line_full["sup"])},
                              "wf": {"res": node_key(ln_wf and ln_wf["res"]),
                                     "sup": node_key(ln_wf and ln_wf["sup"])}})
        lines_wf[t] = ln_wf
        # L2 端点改写：prefix 端点 vs 全样本端点（按日期配对）
        full_map = {e["date"]: (e["kind"], round(e["price"], 3)) for e in st_full["syn"]["endpoints"]}
        rew = [{"date": e["date"], "kind": e["kind"], "price": round(e["price"], 3),
                "full": full_map.get(e["date"])}
               for e in st_p["syn"]["endpoints"]
               if full_map.get(e["date"]) != (e["kind"], round(e["price"], 3))]
        if rew:
            ep_rewrites.append({"date": dates[t], "n": len(rew), "items": rew[:5]})
    dt = time.time() - t0
    print(f"L1 结构重建：{n_cmp} 个交易日，耗时 {dt:.1f}s ⇒ 一致 {n_same} "
          f"({100*n_same/max(n_cmp,1):.1f}%)、tag 差异 {n_tagdiff}、价格差异 {n_pxdiff}、单边缺失 {n_one_side}")

    # wf 线拼回测：未重建的日期沿用全样本（step=1 时无此问题）
    wf = run_page(raw, lines_wf, hfq, cfg)
    print(f"    wf 版回测：{wf['n']} 笔 / {wf['ret']:+.2f}% / DD {wf['mdd']:.2f}% / "
          f"胜率 {wf['win']:.1f}%  ⇒ 相对页面档 Δ收益 {wf['ret']-base['ret']:+.2f}pp、"
          f"Δ回撤 {wf['mdd']-base['mdd']:+.2f}pp、Δ笔数 {wf['n']-base['n']:+d}")

    # 差异日是否落在交易判定日
    trade_days = {tr["e"] for tr in base["trades"]} | {tr["x"] for tr in base["trades"]}
    hit_dates = sorted({d["date"] for d in diff_rows} & trade_days)
    print(f"    差异日 {len({d['date'] for d in diff_rows})} 天，其中落在页面档买卖日 {len(hit_dates)} 天"
          + (f"：{', '.join(hit_dates[:8])}{'…' if len(hit_dates) > 8 else ''}" if hit_dates else ""))

    # ── L2 端点改写 ─────────────────────────────────────────────────────
    n_rew = sum(x["n"] for x in ep_rewrites)
    print(f"L2 端点改写：{len(ep_rewrites)}/{n_cmp} 个时点存在「当时有、后来改」的端点，共 {n_rew} 个"
          f"（占 prefix 端点的比例见 json）")

    # ── L3 BIRTH 收敛 ───────────────────────────────────────────────────
    B0 = B.BIRTH_CONFIRM
    lag_rows = {}
    for k in (0, 1, 2, 3, 4, 5, 6, 8, 10, 15, 20, 30):
        B.BIRTH_CONFIRM = k
        st_k = R.build_structure(raw, "tight", "realhl", "realdate")
        r_k = run_page(raw, st_k["lines"], hfq, cfg)
        lag_rows[k] = {"n": r_k["n"], "ret": r_k["ret"], "mdd": r_k["mdd"],
                       "win": r_k["win"], "calmar": round(r_k["ret"] / r_k["mdd"], 2) if r_k["mdd"] else None}
    B.BIRTH_CONFIRM = B0
    print("L3 BIRTH 扫描（C 端点确认延迟，交易日）：")
    for k, v in lag_rows.items():
        mark = " ←当前" if k == B0 else ""
        print(f"    k={k:>2}  {v['n']:>3} 笔  {v['ret']:>+9.2f}%  DD {v['mdd']:>5.2f}%  "
              f"胜率 {v['win']:>5.1f}%  Calmar {v['calmar'] if v['calmar'] is not None else float('nan'):>6.2f}{mark}")
    # 收敛判据：k>=B0 之后收益极差 ≤ 5pp 视为收敛
    tail = [v["ret"] for k, v in lag_rows.items() if k >= B0]
    conv = (max(tail) - min(tail)) <= 5.0 if tail else False
    print(f"    收敛判据（k≥{B0} 收益极差 ≤5pp）⇒ {'✅ 已收敛，继续延后不再改变结论' if conv else '🚨 未收敛，说明仍在吃未来'}"
          f"（极差 {max(tail)-min(tail) if tail else float('nan'):.2f}pp）")

    # ── L4 成交时点（次日开盘）──────────────────────────────────────────
    ret = {b["date"]: b["close"] for b in hfq}
    hqo = {b["date"]: b["open"] for b in hfq}
    idx = {d: i for i, d in enumerate(dates)}
    nav_o, ok_o = 1.0, 0
    for tr in base["trades"]:
        i = idx[tr["e"]]
        nxt = dates[i + 1] if i + 1 < len(dates) else None
        if nxt is None or nxt > tr["x"]:
            continue
        nav_o *= (ret[tr["x"]] / hqo[nxt]) * (1 - B.COST)
        ok_o += 1
    print(f"L4 成交时点：次日开盘 {ok_o}/{base['n']} 笔可用 ⇒ {100*(nav_o-1):+.2f}% "
          f"（页面 {base['ret']:+.2f}% ⇒ 偏差 {100*(nav_o-1)-base['ret']:+.2f}pp）")

    # ── L5 复权口径（hfq 是否后复权 / 是否含未来）────────────────────────
    # 🚨 判据修正（本轮）：不能要求 hfq/raw **逐日**单调 —— raw 来自新浪、hfq 来自腾讯，
    #    两个源本身有 ±0.5% 的收盘差，逐日比值的抖动是「不同源价差」不是复权。
    #    真正的判据是**长期方向 + 大幅跳变**：
    #      · qfq 末值锚在最新（qfq/raw 末 = 1.0）⇒ 前复权 ⇒ **含未来，禁作收益分母**（FORBIDDEN6）
    #      · hfq 因子起点就已 16.9（早于数据起点 2010 的除权已累积）且随时间**净增**到 32.2
    #        ⇒ 累积型后复权，只含「已发生」的除权 ⇒ 不含未来
    raw_c = {b["date"]: b["close"] for b in raw}
    fac = [(b["date"], b["close"] / raw_c[b["date"]]) for b in hfq if raw_c.get(b["date"])]
    big = [(fac[i][0], fac[i][1] / fac[i-1][1] - 1) for i in range(1, len(fac))
           if abs(fac[i][1] / fac[i-1][1] - 1) > 0.05]
    drift = (fac[-1][1] / fac[0][1] - 1) * 100
    is_hfq = drift > 50 and len(big) <= 20
    print(f"L5 复权口径：hfq/raw 起 {fac[0][1]:.3f} → 末 {fac[-1][1]:.3f}（净 {drift:+.1f}%），"
          f">5% 跳变 {len(big)} 次" + (f"（{big[0][0]} {big[0][1]*100:+.1f}% …）" if big else ""))
    print(f"    ⇒ {'✅ 累积型后复权（只含已发生除权，无未来）' if is_hfq else '🚨 长期不增，疑似前复权'}；"
          f"qfq/raw 末 = 1.0 ⇒ 前复权锚在最新 ⇒ 含未来，收益分母**禁**用 qfq")
    print(f"    ⚠ 逐日 ±0.5% 抖动 = raw(新浪) 与 hfq(腾讯) **不同源**价差，不是复权")

    # ── L7 除权日污染（raw 跳水 vs hfq 平滑）────────────────────────────
    # 🚨 结构层用 raw（不复权）算 MA 交叉 ⇒ 送转日 raw 价格腰斩，会造出**假死叉/假金叉**。
    #    这不是前视，但会让「信号日」与真实供需无关；此处只统计并标注是否落在买卖日。
    exdiv = []
    for i in range(1, len(hfq)):
        d, p = hfq[i]["date"], hfq[i - 1]["date"]
        if d not in raw_c or p not in raw_c:
            continue
        r_raw = raw_c[d] / raw_c[p] - 1
        r_hfq = hfq[i]["close"] / hfq[i - 1]["close"] - 1
        if r_raw < -0.10 and (r_hfq - r_raw) > 0.08:
            exdiv.append({"date": d, "raw": round(r_raw * 100, 2), "hfq": round(r_hfq * 100, 2)})
    ex_on_trade = [x["date"] for x in exdiv if x["date"] in (trade_days | {dates[idx[x["date"]] + 1]
                                                             for x in exdiv if idx[x["date"]] + 1 < len(dates)})]
    print(f"L7 除权日（raw 跌>10% 而 hfq 平滑）：{len(exdiv)} 天"
          + (f"，其中 {len(ex_on_trade)} 天落在买卖判定日/次日：{', '.join(ex_on_trade[:6])}"
             if ex_on_trade else "，均不在买卖判定日"))

    # ── L6 末日线 ───────────────────────────────────────────────────────
    ln_last, _, _ = structure_prefix(raw, len(raw) - 1)
    same_last = node_key(ln_last and ln_last["res"]) == node_key(lines_full[-1] and lines_full[-1]["res"]) and \
                node_key(ln_last and ln_last["sup"]) == node_key(lines_full[-1] and lines_full[-1]["sup"])
    print(f"L6 末日线（{dates[-1]}）：wf == 全样本 ⇒ {'✅' if same_last else '🚨 末日线用了未来'}")

    # ── 汇总 ───────────────────────────────────────────────────────────
    guard = G.delta_verdict([wf["ret"] - base["ret"]])
    out = {
        "symbol": sym, "step": a.step, "range": [dates[i0], dates[-1]],
        "baseline": {k: base.get(k) for k in ("n", "win", "ret", "mdd", "expo", "avg_hold")},
        "L1_wf": {"n_cmp": n_cmp, "same": n_same, "tag_diff": n_tagdiff, "px_diff": n_pxdiff,
                  "one_side": n_one_side, "same_pct": round(100 * n_same / max(n_cmp, 1), 2),
                  "backtest": {k: wf.get(k) for k in ("n", "win", "ret", "mdd", "expo", "avg_hold")},
                  "delta_ret": round(wf["ret"] - base["ret"], 2),
                  "delta_mdd": round(wf["mdd"] - base["mdd"], 2),
                  "diff_days": len({d["date"] for d in diff_rows}),
                  "diff_on_trade_days": hit_dates, "diff_samples": diff_rows[:40]},
        "L2_endpoint_rewrite": {"timestamps": len(ep_rewrites), "items": n_rew,
                                "samples": ep_rewrites[:10]},
        "L3_birth_scan": {str(k): v for k, v in lag_rows.items()},
        "L3_converged": conv,
        "L4_next_open": {"usable": ok_o, "ret": round(100 * (nav_o - 1), 2),
                         "delta_vs_page": round(100 * (nav_o - 1) - base["ret"], 2)},
        "L5_hfq": {"first": round(fac[0][1], 4), "last": round(fac[-1][1], 4),
                   "drift_pct": round(drift, 2), "big_jumps": len(big),
                   "is_hfq": is_hfq, "qfq_anchor_on_latest": True},
        "L7_exdiv": {"n": len(exdiv), "on_trade_days": ex_on_trade, "items": exdiv},
        "L6_last_line_ok": same_last,
        "verdict": ("无前视（wf 与全样本逐日一致，延迟已收敛）"
                    if (n_same == n_cmp and conv and same_last)
                    else "存在前视或未收敛，见分项"),
    }
    p = Path(a.out) if a.out else META / f"{sym}-lookahead.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\n结论：{out['verdict']}")
    print(f"→ {p.relative_to(BASE) if p.is_relative_to(BASE) else p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
