#!/usr/bin/env python3
"""局部阶段分析增强探针（LOCAL-STAGE）：主流程某一段引用分析，而不是整段 gate。

三十一轮已证伪「规则当全局 gate ⇒ 全降收益」。本轮换问法：
**能不能只在主流程的某个局部阶段接入分析？** 局部化有四种切法：

  ① 入场局部：只约束 ②③ 放量入场，① 回踩支撑那一路不受限
     （上一轮「通道扩张日才开仓 −594.90pp」是把三条全砍了，局部化后是否反而正？）
  ② 离场·按来源分口径：②③ 是追突破入场，性质不同于 ① 回踩，理应给不同离场
  ③ 离场·按浮盈分段：只在「已有利润」时启用盈利保护，只在「浮亏」时启用止损
  ④ 离场·按持仓时长：短线仓与长线仓用不同规则

🚨 基线自检守门：600309 必须复现 31 笔 / +679.55% / 31.83%，600406 必须复现 30 笔 / +404.65% / 12.83%，
   不等价立即退出 —— 否则后面所有 Δ 全是口径漂移。
🚨 任何单标的提升都要过三关：跨标的一致 / 逐笔差异可解释 / 不是单点搜参（邻域平台）。
   过不了就登记为证伪，照旧进 source-registry。

输出：04-meta/price-model/{code}-local-stage-scan.json
      🚨 **不要写回 `{code}-local-stage.json`** —— 那是 `probe_local_stage_verify.py` 的落盘（含 candidate /
      neighbourhood / yearly / rejected），两者曾共用同一默认文件名 ⇒ 跑扫描会把证伪结论覆盖掉。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

import _probe_guard as G  # noqa: E402
import build_rolling_trendline_backtest as B  # noqa: E402
import run_trendline_pipeline as P  # noqa: E402

META = BASE / "wiki/06-invest/04-meta/price-model"
COST = 0.001
START = "2012-01-04"

# 🚨 基线 = 「裸三条OR / 只做①」（**不含 gate、不含 exit1**）。
#    三十八轮撤 gate 后，出货页面档 = 本基线 + exit1((30,8.0))；本探针测的是「局部阶段规则
#    相对裸边缘能加多少」，故刻意保留裸基线 —— 所有 Δ 都是**相对裸档**，不是相对出货页。
PAGE = {
    "600309": dict(near=2.0, pair=(1, 4), or3=True, exit="009a"),
    "600406": dict(near=5.0, pair=(1, 4), or3=False, exit="009a"),
    # 002273 水晶光电（2026-12-05 接入，四十轮）：只做①·near6·007（页面定档）。
    # 🚨 2026-12-05 已修 `sim_loc`：补 `d_res` 与 `exit_dead12_filter=False` 的「近压制窗口死叉M12」分支，
    #    与 `B.simulate` 逐笔对齐后才允许本标的进入。修复前同参数 = 2 笔 / 均持 1532 日（假基线）。
    "002273": dict(near=6.0, pair=(1, 4), or3=False, exit="007",
                   exit_kw=dict(exit_dead12_filter=False, exit_dead72=False, exit_break_sup=True)),
}
EXPECT = {
    "600309": dict(n=31, ret=679.55, mdd=31.83),
    "600406": dict(n=30, ret=404.65, mdd=12.83),
    "002273": dict(n=44, ret=574.14, mdd=38.79),
}
# 🚨 死代码守门（DEADSWITCH）：整组测试逐笔等于基线 = 该组开关在本档无作用域，必须显式声明。
#    🚨 作用域绑定档位：600406 是「只做①」（or3=False）⇒ ②③ 根本不存在，所有只作用于 volsrc 仓的开关
#       （入场 gate / ②③ 分源离场）天然无对象。**这不等于「该规则对 600406 无效」**，而是「这一页没有它的作用域」。
GUARD_SCOPE = {
    "600309": {},
    "600406": {
        "①入场局部": "只做①（or3=False）⇒ ②③ 放量入场不存在，入场 gate 无对象",
        "②离场分源": "只做① ⇒ 没有 volsrc 仓位，②③ 分源离场无对象（不是「规则无效」）",
    },
    "002273": {
        "①入场局部": "只做①（or3=False）⇒ ②③ 放量入场不存在，入场 gate 无对象",
        "②离场分源": "只做① ⇒ 没有 volsrc 仓位，②③ 分源离场无对象（不是「规则无效」）",
    },
}


def atr14(bars):
    out, trs = [None], []
    for i in range(1, len(bars)):
        h, l, pc = bars[i]["high"], bars[i]["low"], bars[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        out.append(sum(trs[-14:]) / len(trs[-14:]) if len(trs) >= 14 else None)
    return out


def atr20_wilder(bars):
    """QK-TR-32 K2：ATR20 Wilder 递推，种子 = 前 20 日 TR 均值（简单平均），其后 N=(N_prev*19+TR)/20。

    🚨 与 atr14() 口径不同：atr14 是 n=14 简单平均容错参照带（TR-25），本函数是 n=20 Wilder
    仓位/止损单位（TR-32）。两者禁混用，也禁互换。
    """
    trs = []
    for i in range(1, len(bars)):
        h, l, pc = bars[i]["high"], bars[i]["low"], bars[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    n_bars = len(bars)
    out = [None] * n_bars
    SEED = 20
    if len(trs) >= SEED:
        prev = sum(trs[:SEED]) / SEED
        out[SEED] = prev                      # bars[SEED] 对应第 20 根 TR
        for j in range(SEED, len(trs)):
            prev = (prev * (SEED - 1) + trs[j]) / SEED
            out[j + 1] = prev
    return out


def sim_loc(bars, lines, ret_close, near=2.0, pair=(1, 4), or3=True,
            exit_dead72=False, exit_dead12_filter=True, exit_break_sup=False,
            exit_vol_th=1.5, exit_m12_window=10, entry_vol_th=1.5,
            # ① 入场局部：gate 只作用于 ②③（放量入场），① 不受限
            entry_gate="", entry_gate_arg=None,
            # ② 离场·按来源分口径：vol_src=True 的仓位额外/替换离场规则
            exit_volsrc_dead72=False, exit_volsrc_atr=None,
            # ③ 离场·按浮盈分段
            win_delay=None,        # (阈值%, 延迟根数)：浮盈≥阈值时，死叉后延迟 n 根再走
            win_m72exit=None,      # 阈值%：浮盈≥阈值且 M72 转下 → 立即走
            loss_confirm=None,     # (阈值%, 确认根数)：浮亏≥阈值时，死叉需连续 n 根确认
            loss_atr=None,         # (阈值%, k)：浮亏≥阈值时启用 ATR×k 止损
            loss_breaksup=None,    # 阈值%：浮亏≥阈值时跌破支撑即走
            # ④ 持仓时长局部
            hold_min=None,         # (天数, 延迟根数)：持仓≥天数时，死叉延迟 n 根
            # 证伪用（probe_local_stage_verify）
            m72_win=20,            # 「M72 转下」的回看窗口
            ma_gate_n=72,          # 「价>MA_n」的 n（用于检验该规则是否只在 72 附近成立）
            loss_strict=None,      # 浮亏≥阈值直接离场（不依赖死叉）——收紧止损的对照组
            # ══ QK-TR-32 海龟嫁接（默认 None = 零影响）══
            turtle_stop_n=None,    # k：入场价 − k×N(ATR20 Wilder) 固定止损
            turtle_trail_n=None,   # k：吊灯止损 max(入场−k×N_entry, 期间最高−k×N_t)，单调不回退(K4)
            turtle_entry_hi=None,  # k：唐奇安 k 日高（shift 1）突破作为额外入场源
            # ══ 海龟止损的「作用域」（局部引入；默认 "" = 全仓，与三十三轮同口径）══
            turtle_scope="",       # ""全仓 / "volsrc"只②③追突破仓 / "win"浮盈≥阈值后 / "hold"持仓≥N日后
            turtle_win_th=0.0,     # "win" 作用域的浮盈阈值（%）
            turtle_hold_min=0,     # "hold" 作用域的持仓天数
            # ══ ①仓专用离场（结构型信号；三十四轮方向：不走 ATR，走「入场理由失效」）══
            exit1_sig="",          # "" / "sup" 跌破支撑 / "dead" 死叉M12(不看放量) / "m72" 死叉M72
            exit1_sup_th=0.0,      # "sup"：ds ≤ −阈值(%) 才算破
            exit1_min_loss=0.0,    # 只在浮亏≥该值(%)时启用（0 = 总是启用）
            exit1_hold_min=0,      # "holdloss"：①仓且持仓≥该日数且浮亏≥exit1_min_loss → 离场（**无 ATR**）
            exit1_need="",         # 额外状态前提："" / "m72down" M72 转下 / "px_below_m72" 价在 M72 下方
            # ══ 温斯坦四阶段粗探（Stage Analysis：30 周均线 ≈ MA150 + 斜率）══
            stage_ma=150, stage_slope=20,
            stage_entry="",        # "" / "stage2"：只在 Stage2（价>MA150 且 MA150 上倾）允许 ②③ 入场
            stage_exit1=False,     # True：①仓进入 Stage4（价<MA150 且 MA150 下倾）⇒ 离场
            stage_block="",        # "" / "stage4"：Stage4 内禁止一切新开仓
            rs_close=None, rs_ma=150,   # 温斯坦 RS 线：个股/指数 比值 > 其 MA(rs_ma) 且该均线上倾
            ):
    """逐行复刻 B.simulate 的调度，只在**局部阶段**接分析开关。"""
    dates = [b["date"] for b in bars]
    closes = [b["close"] for b in bars]
    vols = [b.get("volume") or 0 for b in bars]
    m5, m12, m72 = B.ma(closes, 5), B.ma(closes, 12), B.ma(closes, 72)
    _mac = {k: (closes if k == 1 else B.ma(closes, k)) for k in pair}
    atr = atr14(bars)
    _need_turtle = turtle_stop_n is not None or turtle_trail_n is not None or turtle_entry_hi is not None
    natr = atr20_wilder(bars) if _need_turtle else [None] * len(bars)
    highs = [b["high"] for b in bars] if turtle_entry_hi else None
    mgate = [None] * len(closes) if ma_gate_n != 72 else None
    if mgate is not None:
        mgate = B.ma(closes, ma_gate_n)
    else:
        mgate = m72
    widths = []
    for ln in lines:
        widths.append((ln["res"]["px"] / ln["sup"]["px"] - 1) * 100
                      if ln and ln.get("res") and ln.get("sup") and ln["sup"]["px"] else None)
    # 温斯坦：MA150(=30周) 与 20 日斜率 → Stage2 上升 / Stage4 下跌，其余为 1/3 整理
    _sma = B.ma(closes, stage_ma) if (stage_entry or stage_exit1 or stage_block) else None
    def _is2(i):
        return bool(_sma and i >= stage_slope and _sma[i] and _sma[i - stage_slope]
                    and _sma[i] > _sma[i - stage_slope] and closes[i] > _sma[i])
    def _is4(i):
        return bool(_sma and i >= stage_slope and _sma[i] and _sma[i - stage_slope]
                    and _sma[i] < _sma[i - stage_slope] and closes[i] < _sma[i])
    # 温斯坦 RS 线（相对强度）：rs = 个股/指数，判 rs > MA(rs) 且 MA(rs) 上倾 = 强于大盘
    # 🚨 2026-12-05 修退化：旧实现 `if all(_rs_ok)` —— 指数缺**任意一天**（如 2026-12-04 上证无当日）
    #    ⇒ `_rma=None` ⇒ `_isrs` 恒 False ⇒ 该用法退化成「②③ 全部禁止」，
    #    于是 rs_ma 取 60/100/150/200 **结果全等**（−609.49pp 是「全禁②③」的数字，不是 RS 过滤的）。
    #    修法：指数取**前值填充**，与图面 RS 同一处理。
    _rma, _rs = None, None
    if rs_close is not None:
        _rsraw, _last = [], None
        for k in range(len(closes)):
            v = rs_close[k] if k < len(rs_close) else None
            if v is not None:
                _last = v
            _rsraw.append((closes[k] / _last) if _last else None)
        _rs = _rsraw
        _rma = B.ma([v if v is not None else 0.0 for v in _rsraw], rs_ma)
    def _isrs(i):
        return bool(_rma and i >= 20 and _rma[i] and _rma[i - 20]
                    and _rma[i] > _rma[i - 20] and _rs[i] > _rma[i])
    i0 = next(i for i, d in enumerate(dates) if d >= START)
    n = len(bars)
    pos, trades, nav, peak, mdd, expo = None, [], 1.0, 1.0, 0.0, 0
    pend = 0            # 离场延迟计数器
    dead_streak = 0     # 死叉连续根数（供 loss_confirm）
    for i in range(i0, n):
        d, c = dates[i], bars[i]["close"]
        ln = lines[i]
        sup = ln["sup"]["px"] if ln else None
        res = ln["res"]["px"] if ln else None
        ds = (c / sup - 1) * 100 if sup else None
        # 🚨 2026-12-05 补：`exit_dead12_filter=False`（006/007）口径的判据要「近压制窗口」，
        #    必须有 d_res。原实现完全没算 dr ⇒ 该分支缺位 ⇒ 一律退化成「永不离场」。
        dr = (c / res - 1) * 100 if res else None
        mf, ms = _mac[pair[0]], _mac[pair[1]]
        gold_pair = bool(i > 0 and mf[i - 1] is not None and ms[i - 1] is not None
                         and mf[i - 1] <= ms[i - 1] and mf[i] > ms[i])
        gold = bool(m5[i - 1] and m12[i - 1] and m5[i - 1] <= m12[i - 1] and m5[i] > m12[i])
        gold72 = bool(m5[i - 1] and m72[i - 1] and m5[i - 1] <= m72[i - 1] and m5[i] > m72[i])
        dead = bool(m5[i - 1] and m12[i - 1] and m5[i - 1] >= m12[i - 1] and m5[i] < m12[i])
        dead72 = bool(m5[i - 1] and m72[i - 1] and m5[i - 1] >= m72[i - 1] and m5[i] < m72[i])
        m72_down = bool(i >= m72_win and m72[i] and m72[i - m72_win] and m72[i] < m72[i - m72_win])
        base5 = vols[i - 5:i]
        vr = (vols[i] / (sum(base5) / len(base5))) if len(base5) == 5 and sum(base5) > 0 else 0.0
        m12_down = bool(i >= exit_m12_window and m12[i - exit_m12_window]
                        and m12[i] < m12[i - exit_m12_window])
        dead_streak = dead_streak + 1 if dead else 0

        # ① 入场局部：gate 只对 ②③ 生效，① 永远放行
        gate_ok = True
        if entry_gate == "conv":            # 通道收窄
            gate_ok = bool(i >= 5 and widths[i] is not None and widths[i - 5] is not None
                           and widths[i] < widths[i - 5])
        elif entry_gate == "expand":        # 通道扩张
            gate_ok = bool(i >= 5 and widths[i] is not None and widths[i - 5] is not None
                           and widths[i] > widths[i - 5])
        elif entry_gate == "m72up":         # M72（20 日窗口）向上
            gate_ok = bool(i >= 20 and m72[i] and m72[i - 20] and m72[i] > m72[i - 20])
        elif entry_gate == "px_m72":        # 价在 M72 上方
            gate_ok = bool(m72[i] and c > m72[i])
        elif entry_gate == "px_ma":         # 价在 MA_n 上方（n 可换，检验规则稳健性）
            gate_ok = bool(mgate[i] and c > mgate[i])
        # 温斯坦 Stage2 过滤只作用于 ②③（追突破）；Stage4 封锁则是全局
        if stage_entry == "stage2":
            gate_ok = gate_ok and _is2(i)
        elif stage_entry == "rs":
            gate_ok = gate_ok and _isrs(i)

        reason = None
        if pos is None:
            pend, dead_streak = 0, dead_streak
            esrc = None
            if gold_pair and ds is not None and 0 <= ds <= near:
                esrc = f"近支撑+M{pair[0]}叉M{pair[1]}"
                src_vol = False
            elif or3 and gold and vr >= entry_vol_th:
                esrc, src_vol = "金叉M12放量", True
            elif or3 and gold72 and vr >= entry_vol_th:
                esrc, src_vol = "金叉M72放量", True
            elif (turtle_entry_hi and i >= turtle_entry_hi and highs is not None
                  and c > max(highs[i - turtle_entry_hi:i])):
                esrc, src_vol = f"唐奇安{turtle_entry_hi}日高", True
            else:
                src_vol = False
            # 🚨 2026-12-05 修死亡参数：`stage_block` 原来只参与 `_sma` 的开关计算，
            #    **入场处从未引用** ⇒「Stage4 全局禁开仓 = 零变化」是**死代码造成的假结论**
            #    （与「跌破支撑」d_sup≥0 恒成立同源）。此处补上真正的封锁条件。
            _s4_block = (stage_block == "stage4" and _is4(i))
            if (esrc and (not src_vol or gate_ok) and not _s4_block
                    and ret_close.get(d) and ret_close[d] > 0):
                n0 = natr[i]
                init_stop = None
                if turtle_stop_n is not None and n0:
                    init_stop = c - turtle_stop_n * n0
                if turtle_trail_n is not None and n0:
                    _s = c - turtle_trail_n * n0
                    init_stop = _s if init_stop is None else max(init_stop, _s)
                pos = {"e": d, "i": i, "px": c, "rq": ret_close[d],
                       "ds": round(ds, 2) if ds is not None else None,
                       "atr": atr[i], "volsrc": src_vol, "esrc": esrc,
                       "hi": bars[i]["high"], "stop": init_stop}
        else:
            expo += 1
            pf = (ret_close[d] / pos["rq"] - 1) * 100        # 当前浮盈%
            hold = i - pos["i"]

            # ── 基础离场：两档口径互斥，对齐 B.simulate 的 751~756 行
            #    exit_dead12_filter=True  → 009a/009：死叉M12 且（放量 或 M12向下）
            #    exit_dead12_filter=False → 006/007/008：**近压制窗口内**（−near ≤ d_res ≤ 0）死叉M12
            #    🚨 旧实现只写了前者，`filter=False` 时 base_exit 恒 False ⇒ 引擎只实现 009a/008 两档，
            #       006/007 被悄悄降级成「永不离场」（002273 实测 2 笔 / 均持 1532 日）。
            if exit_dead12_filter:
                base_exit = bool(dead and (vr >= exit_vol_th or m12_down))
                tag = "死叉M12"
                if base_exit:
                    tag += ("+放量" if vr >= exit_vol_th else "") + ("+M12向下" if m12_down else "")
            else:
                base_exit = bool(dead and dr is not None and -near <= dr <= 0)
                tag = "近压制+死叉M12"

            # ── ①仓专用离场（结构型）：只作用于「回踩支撑 + M1×M4」那一路，②③ 不受影响
            if exit1_sig and (not pos["volsrc"]) and (not exit1_min_loss or pf <= -abs(exit1_min_loss)):
                if exit1_sig == "sup" and ds is not None and ds <= -abs(exit1_sup_th):
                    base_exit, tag = True, f"①仓跌破支撑{exit1_sup_th:g}%"
                elif exit1_sig == "dead" and dead:
                    base_exit, tag = True, "①仓死叉M12(不看放量)"
                elif exit1_sig == "m72" and dead72:
                    base_exit, tag = True, "①仓死叉M72"
                elif (exit1_sig == "holdloss" and hold >= exit1_hold_min
                      and pf <= -abs(exit1_min_loss)
                      and (not exit1_need
                           or (exit1_need == "m72down" and m72_down)
                           or (exit1_need == "px_below_m72" and m72[i] and c < m72[i]))):
                    base_exit, tag = True, f"①仓持≥{exit1_hold_min}日且亏≥{exit1_min_loss:g}%(无ATR{'+'+exit1_need if exit1_need else ''})"

            # ── 温斯坦：①仓进入 Stage4 ⇒ 离场（结构型，无 ATR，同 exit1 家族）
            if stage_exit1 and (not pos["volsrc"]) and _is4(i):
                base_exit, tag = True, "①仓进入Stage4"

            # ── ② 离场·按来源分口径（②③ 放量入场的仓位额外规则）
            if pos["volsrc"] and exit_volsrc_dead72 and dead72:
                base_exit, tag = True, "死叉M72(②③仓)"
            if pos["volsrc"] and exit_volsrc_atr and pos["atr"] and (c - pos["px"]) < -exit_volsrc_atr * pos["atr"]:
                base_exit, tag = True, f"ATR×{exit_volsrc_atr}(②③仓)"

            # ── QK-TR-32 海龟止损（K4：抬止损取 max，单调不回退；K1 用当日收盘判定）
            #    🚨 吊灯状态始终随最高价递推（stop 从入场起累积），但**只有作用域命中时才判离场**——
            #    否则「浮盈≥X% 后启用」会在启用那一刻拿到一个错的起点。
            if pos.get("stop") is not None:
                pos["hi"] = max(pos["hi"], bars[i]["high"])
                if turtle_trail_n is not None and natr[i]:
                    pos["stop"] = max(pos["stop"], pos["hi"] - turtle_trail_n * natr[i])
                armed = True
                if turtle_scope == "volsrc":
                    armed = bool(pos["volsrc"])
                elif turtle_scope == "win":
                    armed = pf >= turtle_win_th
                elif turtle_scope == "notwin":
                    armed = pf < turtle_win_th
                elif turtle_scope == "hold":
                    armed = hold >= turtle_hold_min
                elif turtle_scope == "holdloss":
                    # 长持 + 已深亏 双条件：只处理「阴跌不止」的仓，放过早期正常回撤
                    armed = (hold >= turtle_hold_min) and pf <= -abs(turtle_win_th)
                if armed and c < pos["stop"]:
                    _kk = turtle_trail_n if turtle_trail_n is not None else turtle_stop_n
                    base_exit, tag = True, f"海龟{_kk:g}N止损({turtle_scope or '全仓'})"

            # ── ③ 离场·按浮盈分段
            if win_m72exit is not None and pf >= win_m72exit and m72_down:
                base_exit, tag = True, f"浮盈≥{win_m72exit:g}%+M72向下"
            if loss_breaksup is not None and pf <= -loss_breaksup and ds is not None and ds < 0:
                base_exit, tag = True, f"浮亏≥{loss_breaksup:g}%+破位"
            if loss_atr is not None and pf <= -loss_atr[0] and pos["atr"] and (c - pos["px"]) < -loss_atr[1] * pos["atr"]:
                base_exit, tag = True, f"浮亏≥{loss_atr[0]:g}%+ATR×{loss_atr[1]}"
            if loss_strict is not None and pf <= -loss_strict:
                base_exit, tag = True, f"浮亏≥{loss_strict:g}%离场"

            # ── 浮亏确认（死叉需连续 n 根，避免假摔砍低点）
            if base_exit and loss_confirm is not None and pf <= -loss_confirm[0]:
                if dead_streak < loss_confirm[1]:
                    base_exit = False

            # ── 延迟（让利润跑）：浮盈阈值 或 持仓时长
            delay_n = None
            if base_exit and win_delay is not None and pf >= win_delay[0]:
                delay_n = win_delay[1]
            if base_exit and hold_min is not None and hold >= hold_min[0]:
                delay_n = max(delay_n or 0, hold_min[1])
            if base_exit and delay_n:
                if pend < delay_n:
                    pend += 1
                    base_exit = False
                else:
                    tag += f"(延迟{delay_n}根)"

            if exit_dead72 and dead72 and not pos["volsrc"]:
                base_exit, tag = True, "死叉M72"
            if base_exit is False and exit_break_sup and ds is not None and ds < 0:
                base_exit, tag = True, "跌破支撑"
            reason = tag if base_exit else None

            if reason:
                rp = ret_close[d]
                if rp is None or rp <= 0:
                    reason = None
                else:
                    r = (rp / pos["rq"]) * (1 - COST) - 1
                    trades.append({"e": pos["e"], "x": d, "d": i - pos["i"],
                                   "r": round(r * 100, 2), "reason": reason,
                                   "esrc": pos["esrc"], "volsrc": pos["volsrc"]})
                    nav *= (1 + r)
                    pos = None
                    pend = 0
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
    if pos and pos["i"] < n - 1:
        d = dates[n - 1]
        r = (ret_close[d] / pos["rq"]) * (1 - COST) - 1
        trades.append({"e": pos["e"], "x": d, "d": n - 1 - pos["i"], "r": round(r * 100, 2),
                       "reason": "期末强平", "esrc": pos["esrc"], "volsrc": pos["volsrc"]})
        nav *= (1 + r)
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
    nt = len(trades)
    wins = sum(1 for t in trades if t["r"] > 0)
    bench = (ret_close[dates[-1]] / ret_close[dates[i0]] - 1) * 100
    return {"n": nt, "win": round(100 * wins / nt, 1) if nt else 0.0,
            "ret": round((nav - 1) * 100, 2), "mdd": round(mdd, 2),
            "calmar": round((nav - 1) * 100 / mdd, 2) if mdd else 0.0,
            "expo": round(100 * expo / (n - i0), 1), "bench": round(bench, 2),
            "avg_hold": round(sum(t["d"] for t in trades) / nt, 1) if nt else 0,
            "trades": trades}


def build(sym):
    raw = P.load_series(sym, "raw")
    hq = P.load_series(sym, "hfq")
    rc = {b["date"]: b["close"] for b in hq}
    st = P.build_structure(raw, pick="tight")
    return raw, rc, st["lines"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="600309")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    sym = a.symbol
    cfg = PAGE[sym]
    exp = EXPECT[sym]
    raw, rc, lines = build(sym)
    base_kw = dict(near=cfg["near"], pair=cfg["pair"], or3=cfg["or3"],
                   **(cfg.get("exit_kw") or {}))

    base = sim_loc(raw, lines, rc, **base_kw)
    print(f"═══ {sym} 局部阶段分析增强 · 裸档(无gate/exit1) near={cfg['near']:g} or3={cfg['or3']} {cfg['exit']} ═══")
    print(f"基线：{base['n']} 笔 / {base['win']}% / {base['ret']:+.2f}% / 已实现回撤 {base['mdd']:.2f}% "
          f"/ Calmar {base['calmar']} / 在场 {base['expo']}% / 均持 {base['avg_hold']:.0f} 日")
    if (base["n"] != exp["n"] or abs(base["ret"] - exp["ret"]) > 0.02
            or abs(base["mdd"] - exp["mdd"]) > 0.02):
        print(f"🚨 与裸档基线不一致（期望 {exp['n']} 笔 / {exp['ret']}% / {exp['mdd']}%）⇒ 口径已漂，停止")
        return 1
    print("✅ 基线自检通过（与页面 main-active 同口径）\n")

    # 逐笔差异（哪几笔被改动）
    def diff_res(a, b):
        ka = {(t["e"], t["x"]): t for t in a["trades"]}
        kb = {(t["e"], t["x"]): t for t in b["trades"]}
        same = len(set(ka) & set(kb))
        return same, [t for k, t in ka.items() if k not in kb], [t for k, t in kb.items() if k not in ka]

    tests = []
    # ① 入场局部：只约束 ②③
    for g, lab in (("conv", "只在通道收窄日允许②③"),
                   ("expand", "只在通道扩张日允许②③"),
                   ("m72up", "只在M72向上时允许②③"),
                   ("px_m72", "只在价>M72时允许②③")):
        tests.append(("①入场局部", lab, dict(entry_gate=g)))
    # ② 离场·按来源分口径
    tests.append(("②离场分源", "②③仓加「死叉M72无条件」", dict(exit_volsrc_dead72=True)))
    for k in (1.0, 1.5, 2.0):
        tests.append(("②离场分源", f"②③仓加ATR×{k}止损", dict(exit_volsrc_atr=k)))
    # ③ 离场·按浮盈分段（盈利保护）
    for th in (10, 20, 30, 50):
        tests.append(("③浮盈保护", f"浮盈≥{th}%且M72转下即走", dict(win_m72exit=float(th))))
    for th, dn in ((10, 3), (20, 3), (20, 5), (30, 5)):
        tests.append(("③浮盈延迟", f"浮盈≥{th}%死叉延迟{dn}根", dict(win_delay=(float(th), dn))))
    # ③ 离场·按浮亏分段（止损/确认）
    for th, cn in ((5, 2), (10, 2), (10, 3), (15, 2)):
        tests.append(("③浮亏确认", f"浮亏≥{th}%死叉需连续{cn}根", dict(loss_confirm=(float(th), cn))))
    for th in (3, 5, 8, 10):
        tests.append(("③浮亏止损", f"浮亏≥{th}%破位即走", dict(loss_breaksup=float(th))))
    for th, k in ((5, 1.5), (8, 1.5), (5, 2.0)):
        tests.append(("③浮亏止损", f"浮亏≥{th}%+ATR×{k}", dict(loss_atr=(float(th), k))))
    # ④ 持仓时长局部
    for hd, dn in ((60, 3), (90, 3), (120, 5)):
        tests.append(("④持仓时长", f"持仓≥{hd}日死叉延迟{dn}根", dict(hold_min=(hd, dn))))

    rows, out_items = [], []
    for grp, lab, kw in tests:
        r = sim_loc(raw, lines, rc, **base_kw, **kw)
        same, lost, gain = diff_res(base, r)
        rows.append((grp, lab, r, same, lost, gain))
        out_items.append({"group": grp, "name": lab, "kw": {k: (list(v) if isinstance(v, tuple) else v)
                                                          for k, v in kw.items()},
                          "kpi": {k: r[k] for k in ("n", "win", "ret", "mdd", "calmar", "expo", "avg_hold")},
                          "delta_ret": round(r["ret"] - base["ret"], 2),
                          "delta_mdd": round(r["mdd"] - base["mdd"], 2),
                          "same_trades": same,
                          "lost": [f"{t['e']}→{t['x']} {t['r']:+.2f}%" for t in lost],
                          "gain": [f"{t['e']}→{t['x']} {t['r']:+.2f}%({t['reason']})" for t in gain]})

    print(f"{'局部':<10}{'做法':<26}{'笔数':>5}{'胜率':>7}{'收益%':>11}{'Δpp':>10}{'回撤%':>8}{'ΔDD':>7}{'Calmar':>8}")
    for grp, lab, r, same, lost, gain in sorted(rows, key=lambda x: -x[2]["ret"]):
        d = r["ret"] - base["ret"]
        flag = " ✅" if d > 5 else ("  " if d > -5 else " ❌")
        print(f"{grp:<10}{lab:<26}{r['n']:>5}{r['win']:>6.1f}%{r['ret']:>11.2f}{d:>+10.2f}"
              f"{r['mdd']:>8.2f}{r['mdd']-base['mdd']:>+7.2f}{r['calmar']:>8.2f}{flag}")

    # ── 🚨 死代码守门（R1 全组零变化 / R2 同组多点全等）—— 先判有没有作用域，再读收益
    guard = G.group_verdicts(base, rows, scope_ok=GUARD_SCOPE.get(sym, ()))
    print()
    guard_ok = G.assert_clean(guard, strict=False)
    print(G.summary_line(guard))

    best = max(rows, key=lambda x: x[2]["ret"])
    print(f"\n最高档：{best[0]} · {best[1]} → {best[2]['n']} 笔 / {best[2]['win']}% / {best[2]['ret']:+.2f}% "
          f"/ 回撤 {best[2]['mdd']:.2f}% (Δ{best[2]['mdd']-base['mdd']:+.2f})")
    print(f"  未变笔数 {best[3]} / {base['n']}，消失 {len(best[4])} 笔，新增 {len(best[5])} 笔")
    for t in best[4][:6]:
        print(f"    消失: {t['e']}→{t['x']} {t['r']:+.2f}% ({t['reason']})")
    for t in best[5][:6]:
        print(f"    新增: {t['e']}→{t['x']} {t['r']:+.2f}% ({t['reason']})")

    out = {"symbol": sym, "params": {"near": cfg["near"], "pair": list(cfg["pair"]),
                                     "or3": cfg["or3"], "exit": cfg["exit"], "start": START},
           "baseline": {k: base[k] for k in ("n", "win", "ret", "mdd", "calmar", "expo", "avg_hold")},
           "tests": out_items,
           "guard": guard, "guard_ok": guard_ok,
           "note": "局部阶段 = 只在主流程某一段接分析（入场只约束②③ / 离场按来源分 / 按浮盈分段 / 按持仓时长）"}
    # 🚨 默认文件名必须与 probe_local_stage_verify.py 的落盘区分（见 docstring）
    p = Path(a.out) if a.out else META / f"{sym}-local-stage-scan.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\n→ {p.relative_to(BASE) if p.is_relative_to(BASE) else p}")
    return 0 if guard_ok else 2


if __name__ == "__main__":
    sys.exit(main())
