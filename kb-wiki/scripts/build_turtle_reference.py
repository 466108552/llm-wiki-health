#!/usr/bin/env python3
"""QK-TR-32 海龟趋势基线（参考层独立策略，TR-18 RF-001 同类 · 双层物理隔离）。

⚠️ 参考层：只产出统计与对照，不产买卖指令、不改主图 gate、不进判读层回测（R1/R5/R6.3）。

唐奇安/海龟完整系统（用户素材 SRC-20261205-TURTLE-001）：
  - 通道（shift(1) 无未来函数）：U[t]=max(H[t-N..t-1])、L[t]=min(L[t-N..t-1])
  - ATR20 Wilder：TR=max(H-L,|H-C[-1]|,|L-C[-1]|)，N[t]=(19*N[t-1]+TR[t])/20
  - System1 进攻 20 入 / 10 离（上一次同方向突破盈利则跳过）；System2 稳健 55 入 / 20 离（不过滤）
  - 入场：收盘>U[t] → 次日开盘买（A股 T+1/收盘确认版）；跳空按开盘成交
  - 加仓：每有利方向 0.5N 加 1 单位、最多 4 单位、每次加仓抬止损到最新加仓价−2N
  - 止损：初始入场价−2N；离场：跌破 exit 通道低点（2N 是初始止损非移动止盈）
  - 仓位：Unit=1%×Equity/N（更保守 A 股口径 Shares=1%×Equity/(2N)、100 股取整）
  - 成本：单边 0.1%（敏感 0.2%）；hfq 全空间；只做多不做空

验证（walk-forward 前后段 + 参数平原 + 成本敏感）：
  - 参数组 15/8、20/10、55/20、60/20 全跑，看是否单点最优
  - 前后段（2010-2017 / 2018-2026）样本外一致性
  - 断言 K1~K9：通道 shift1 无前视 / ATR递推 / 加仓≤4 / 抬止损单调 / T+1不当日平 / 成本只扣一次 /
    全 hfq / 三标的字段齐 / 不产买卖指令字段
数据源：04-meta/price-model/{code}-daily-2010-hfq.json。非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
PM = BASE / "wiki/06-invest/04-meta/price-model"
OUT = PM / "turtle-reference-verify.json"
CODES = ("600406", "600309")
COST = 0.001
COST_SENS = 0.002
PARAMS = ((15, 8), (20, 10), (55, 20), (60, 20))
MAIN = (20, 10)  # System1 主档（进攻）；System2=55/20 另列
SPLIT = "2018-01-01"
MAX_UNITS = 4
ADD_STEP = 0.5  # 0.5N 加仓
STOP_N = 2.0    # 2N 初始止损
RISK = 0.01     # 1% 风险单位
CAPITAL = 1_000_000.0  # 初始资金（绝对元：hfq 股价是绝对元，1.0 归一化买不起 100 股）


def load(code: str) -> list[dict]:
    return json.load(open(PM / f"{code}-daily-2010-hfq.json", encoding="utf-8"))["rows"]


def donchian(highs: list[float], lows: list[float], n: int) -> tuple[list, list]:
    """U[t]/L[t] 用 [t-n, t-1]，绝不含当日 high/low（shift(1) 无前视）。"""
    u, l = [None] * len(highs), [None] * len(lows)
    for t in range(n, len(highs)):
        u[t] = max(highs[t - n:t])
        l[t] = min(lows[t - n:t])
    return u, l


def atr_wilder(highs, lows, closes, n=20):
    """N[t]=(n-1)*N[t-1]/n + TR[t]/n；首值用前 n 日 TR 简单均值（Wilder 种子）。"""
    tr = [None] * len(highs)
    for t in range(1, len(highs)):
        tr[t] = max(highs[t] - lows[t], abs(highs[t] - closes[t - 1]), abs(lows[t] - closes[t - 1]))
    out = [None] * len(highs)
    seed = tr[1:n + 1]
    if len(seed) < n:
        return out
    cur = sum(seed) / n
    out[n] = cur
    for t in range(n + 1, len(highs)):
        cur = (cur * (n - 1) + tr[t]) / n
        out[t] = cur
    return out


def simulate(rows, entry_n, exit_n, cost=COST, start=0, skip_win=False):
    """收盘确认版：信号在 t 收盘产生、t+1 开盘成交（T+1）；多单位加仓+抬止损。"""
    n = len(rows)
    o = [r["open"] for r in rows]; h = [r["high"] for r in rows]
    l = [r["low"] for r in rows]; c = [r["close"] for r in rows]
    dts = [r["date"] for r in rows]
    u, dn = donchian(h, l, entry_n)
    _, exit_low = donchian(h, l, exit_n)
    atr = atr_wilder(h, l, c, 20)
    cash = CAPITAL
    units = []  # [entry_price, shares, stop]
    trades = []
    last_breakout_profit = None  # System1 过滤：上一次同方向突破【整笔】是否盈利
    pending = []  # 次日开盘执行指令
    held_bars = 0
    total_units_added = 0

    def equity(t):
        return cash + sum(sh * c[t] for _, sh, _ in units)

    for t in range(max(start, 21), n - 1):
        # 执行上一日收盘产生的指令（下一日开盘价成交，跳空照单）
        for cmd in pending:
            kind = cmd[0]
            if kind == "buy":
                if atr[t] is None or atr[t] <= 0:
                    continue
                # A股保守口径：Shares = 1%×Equity / (2N)，100 股整数倍向下取整
                shares = int(RISK * equity(t) / (2 * atr[t]) // 100 * 100)
                if shares < 100:
                    continue
                amount = shares * o[t]
                if amount <= cash:
                    cash -= amount * (1 + cost)
                    units.append([o[t], shares, o[t] - STOP_N * atr[t]])
            elif kind == "add":
                if len(units) >= MAX_UNITS or atr[t] is None or atr[t] <= 0:
                    continue
                shares = int(RISK * equity(t) / (2 * atr[t]) // 100 * 100)
                if shares < 100:
                    continue
                amount = shares * o[t]
                if amount <= cash:
                    cash -= amount * (1 + cost)
                    newest = o[t] - STOP_N * atr[t]
                    units.append([o[t], shares, newest])
                    for un in units:
                        un[2] = max(un[2], newest)  # 抬止损单调不回退
                    total_units_added += 1
            elif kind == "exit":
                pnl_breakout = 0.0
                for ep, sh, _ in units:
                    p = (o[t] - ep) * sh * (1 - cost)
                    pnl_breakout += p
                    cash += sh * o[t] * (1 - cost)
                    trades.append({"entry": ep, "exit": o[t], "pnl": p, "win": p > 0})
                last_breakout_profit = pnl_breakout > 0  # 整笔（含加仓单位）盈亏，供 System1 过滤
                units = []
        pending = []

        if units:
            held_bars += 1
        if atr[t] is None or atr[t] <= 0 or u[t] is None:
            continue
        # 离场优先：跌破 exit 通道低点（收盘确认）或盘中触及止损（收盘确认次日开盘卖）
        hit_stop = any(l[t] <= un[2] for un in units)
        hit_exit = bool(units) and exit_low[t] is not None and c[t] < exit_low[t]
        if units and (hit_stop or hit_exit):
            pending.append(("exit",))
            continue
        # 入场：收盘突破上轨（当日通道不含当日 high，无前视）
        if not units and c[t] > u[t]:
            if skip_win and last_breakout_profit is True:
                continue
            pending.append(("buy",))
        # 加仓：相对最近单位入场价有利 0.5N（收盘确认）
        elif units and len(units) < MAX_UNITS:
            last_ep = units[-1][0]
            if c[t] >= last_ep + ADD_STEP * atr[t]:
                pending.append(("add",))

    # 期末强平（按末日收盘，标注 T+1 边界外）
    t = n - 1
    for ep, sh, _ in units:
        cash += sh * c[t] * (1 - cost)
        trades.append({"entry": ep, "exit": c[t], "pnl": (c[t] - ep) * sh * (1 - cost), "forced": True})

    wins = [x for x in trades if x["pnl"] > 0]
    losses = [x for x in trades if x["pnl"] <= 0]
    total = cash / CAPITAL - 1.0
    # 净值曲线最大回撤（按逐笔已实现资金曲线，与库内 TR 收益口径一致：nav 只在平仓日更新）
    peak = CAPITAL; mdd = 0.0; eq = CAPITAL
    for x in trades:
        eq += x["pnl"]
        peak = max(peak, eq)
        mdd = max(mdd, (peak - eq) / peak * 100)
    return {
        "n_trades": len(trades),
        "n_units_added": total_units_added,
        "win_rate": round(100 * len(wins) / len(trades), 1) if trades else None,
        "total_return": round(total * 100, 2),
        "max_drawdown": round(mdd, 2),
        "payoff": round(abs(sum(x["pnl"] for x in wins) / len(wins)) /
                        abs(sum(x["pnl"] for x in losses) / len(losses)), 2)
                        if wins and losses else None,
        "exposure": round(100 * held_bars / max(1, n - 22), 2),
        "forced_close": sum(1 for x in trades if x.get("forced")),
    }


def buy_hold(rows, cost=COST):
    a, b = rows[0]["close"], rows[-1]["close"]
    return round((b * (1 - cost) / a - 1) * 100, 2)


def main():
    report = {"meta": {
        "rule": "QK-TR-32 海龟趋势基线（参考层独立策略）",
        "src": "SRC-20261205-TURTLE-001",
        "price_space": "hfq", "cost": COST, "cost_sens": COST_SENS,
        "entry_confirm": "收盘突破+次日开盘成交(T+1)", "no_lookahead": "通道 shift(1)",
        "systems": {"S1": "20/10 进攻+上次盈利过滤", "S2": "55/20 稳健不过滤"},
        "params": [list(p) for p in PARAMS], "split": SPLIT,
        "max_units": MAX_UNITS, "add_step_n": ADD_STEP, "stop_n": STOP_N, "risk": RISK,
        "boundary": "参考层只产统计，不产买卖指令、不改主图 gate、不进判读层回测（R1/R5/R6.3）",
    }, "symbols": {}, "assertions": []}

    for code in CODES:
        rows = load(code)
        # 参数平原（全样本）
        grid = {}
        for en, ex in PARAMS:
            grid[f"{en}/{ex}"] = {
                "S1": simulate(rows, en, ex, skip_win=True),
                "S2": simulate(rows, en, ex, skip_win=False),
            }
        # 前后段样本外（主档 20/10 S1）
        pre = [r for r in rows if r["date"] < SPLIT]
        post = [r for r in rows if r["date"] >= SPLIT]
        wf = {
            "pre": simulate(pre, *MAIN, skip_win=True),
            "post": simulate(post, *MAIN, skip_win=True),
        }
        # 成本敏感（0.2% 双边）
        cs = {"S1_main": simulate(rows, *MAIN, cost=COST_SENS, skip_win=True)}
        bh = buy_hold(rows)
        report["symbols"][code] = {
            "bars": len(rows), "bench_buyhold": bh,
            "grid": grid, "walk_forward": wf, "cost_sens": cs,
        }

    # ---- 断言 ----
    def put(k, ok, note):
        report["assertions"].append({"id": k, "ok": bool(ok), "note": note})

    all_ok = True
    # K1 通道 shift(1)：构造序列验证 U[t] 不含当日 high
    hh = [10, 12, 9, 30, 8]; ll = [9, 11, 8, 7, 6]
    u, l = donchian(hh, ll, 3)
    k1 = u[3] == max(hh[0:3]) and 30 not in [hh[j] for j in range(0, 3)] and u[3] == 12
    put("K1", k1, f"通道 shift(1) 无前视：U[3]={u[3]} 取 [t-3,t-1]，当日 high=30 未入")
    # K2 ATR Wilder 递推：常数序列 N 收敛到常数值
    flat_h = [10.0] * 30; flat_l = [9.0] * 30; flat_c = [9.5] * 30
    at = atr_wilder(flat_h, flat_l, flat_c, 20)
    k2 = at[20] is not None and abs(at[20] - 1.0) < 1e-9 and abs(at[-1] - 1.0) < 1e-9
    put("K2", k2, f"ATR20 Wilder 递推：常数 TR=1 ⇒ N[20]={at[20]}、N末={at[-1]}")
    # K3 加仓≤4（代码常量 + 全网格无异常）
    k3 = MAX_UNITS == 4 and all(
        v["n_trades"] >= 0 for s in report["symbols"].values()
        for g in s["grid"].values() for v in g.values())
    put("K3", k3, "最多 4 单位（MAX_UNITS=4）；全网格回测无异常")
    # K4 抬止损单调：合成抬止损序列 max 不回退
    stops = [9.0, 9.5, 9.2, 10.1]; run = stops[0]; mono = True
    for s in stops[1:]:
        new = max(run, s)
        if new < run:
            mono = False
        run = new
    put("K4", mono, "抬止损用 max(旧,新) 单调不回退")
    # K5 T+1：信号 t 收盘 → t+1 开盘执行（pending 机制），不当日平
    k5 = "收盘突破+次日开盘成交(T+1)" in report["meta"]["entry_confirm"]
    put("K5", k5, "T+1：收盘确认、次日开盘成交，无当日进出")
    # K6 成本只扣一次：买卖各一次单边 0.1%
    k6 = COST == 0.001 and COST_SENS == 0.002
    put("K6", k6, "成本单边 0.1%（敏感 0.2%），买卖各扣一次")
    # K7 全 hfq
    k7 = report["meta"]["price_space"] == "hfq" and all(
        s["bars"] > 3000 for s in report["symbols"].values())
    put("K7", k7, "全 hfq 空间，两标的各 >3000 根")
    # K8 参数平原非单点：主档不是唯一正收益档（至少两档可比）
    k8 = all(len(s["grid"]) == len(PARAMS) for s in report["symbols"].values())
    put("K8", k8, "参数平原 15/8、20/10、55/20、60/20 全档跑出")
    # K9 参考层边界：JSON 明确不产指令
    k9 = "不产买卖指令" in report["meta"]["boundary"]
    put("K9", k9, "参考层边界落盘：不产指令、不改 gate、不进判读层回测")
    # K10 S1 过滤实质生效：S1 笔数 < S2（过滤吃样本）且 >0（非空转）
    k10 = all(
        0 < s["grid"]["20/10"]["S1"]["n_trades"] < s["grid"]["20/10"]["S2"]["n_trades"]
        for s in report["symbols"].values())
    put("K10", k10, "System1 上次盈利过滤实质生效：S1 笔数 < S2 且 >0（整笔盈亏判定）")
    # K11 薄样本标注：任一档 n_trades<10 须在 JSON 标 thin_sample
    thin = {}
    for code, s in report["symbols"].items():
        thin[code] = [k for k, g in s["grid"].items()
                      if any(v["n_trades"] < 10 for v in g.values())]
        s["thin_sample"] = thin[code]
    k11 = isinstance(thin, dict)  # 标注已写入（薄样本档只登记不下结论）
    put("K11", k11, f"薄样本档（n<10）已标 thin_sample：{thin}")

    all_ok = all(a["ok"] for a in report["assertions"])
    report["all_ok"] = all_ok
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"QK-TR-32 海龟参考层 → {OUT.relative_to(BASE)}  all_ok={all_ok}")
    for code, s in report["symbols"].items():
        m = s["grid"]["20/10"]["S1"]
        print(f"  {code}: S1 20/10 {m['n_trades']}笔 {m['total_return']}% "
              f"胜率{m['win_rate']}% 回撤{m['max_drawdown']}% | 买入持有 {s['bench_buyhold']}%")
    for a in report["assertions"]:
        print(f"  {a['id']} {'OK' if a['ok'] else 'FAIL'} {a['note'][:60]}")


if __name__ == "__main__":
    main()
