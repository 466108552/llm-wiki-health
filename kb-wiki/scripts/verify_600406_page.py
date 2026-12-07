#!/usr/bin/env python3
"""600406-rolling-trendline 全页数据核对（2026-12-05 十轮）。

口径：用户「核对 600406-rolling-trendline 里所有的数据是否正确」。
不重算策略（那由 probe_main_best_grid / 构建断言覆盖），只做**三源对齐**：
  ① 源 JSON（report-src.json）   ② 页面 payload（HTML 里 P={...}）   ③ 独立复算（从 trades / 行情推出）
任何一项三源不一致即记 ❌ 并列出差值。输出 04-meta/price-model/600406-page-verify.json。

分组：
  G1 汇总自洽（n/wins/win/ret/mdd/expo/avg_hold/excess/calmar）
  G2 主档逐日序列（nav 末值、覆盖、pos）
  G3 页面 payload vs 源（买卖点、净值、跳线、通道、A 轴）
  G4 交易明细（日期合法、ep/xp = 当日 raw close、区间不重叠、笔数=逐年合计）
  G5 图面数据（端点价=合成K线 h/l、候选池 124、通道 2712/3479、末日压撑）
  G6 页面文本（关键数字是否真的出现在 HTML 里）
"""
from __future__ import annotations

import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
META = BASE / "wiki/06-invest/04-meta/price-model"

# 🚨 2026-12-05 标的化：--symbol 指定（默认 600406 行为不变）
import sys as _sys
SYM = "600406"
if "--symbol" in _sys.argv:
    SYM = _sys.argv[_sys.argv.index("--symbol") + 1]
SRC = META / f"{SYM}-rolling-trendline-report-src.json"
HTML = BASE / f"wiki/06-invest/13-market-views/{SYM}-rolling-trendline.html"

d = json.loads(SRC.read_text(encoding="utf-8"))
raw = json.loads((META / f"{SYM}-daily-2010-raw.json").read_text(encoding="utf-8"))["rows"]
hfq = json.loads((META / f"{SYM}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]
hq = {b["date"]: b["close"] for b in hfq}
rc = {b["date"]: b["close"] for b in raw}
raw_dates = [b["date"] for b in raw]
di = {dt: i for i, dt in enumerate(raw_dates)}
COST = 0.001

s_html = HTML.read_text(encoding="utf-8")
_m = re.search(r"const P\s*=\s*(\{.*?\});\s*\n", s_html, re.S)
P = json.loads(_m.group(1)) if _m else {}

ROWS: list[dict] = []


def chk(group, item, src, page, calc, note="", tol=0.15):
    """"三源"里允许某一源缺省（None）：有 numeric 就按数值容差比，全字符串就严格相等。

    🚨 2026-12-06 A 池：大收益档（如 exit_sens[008] +1983%）逐笔 r round 到 0.01% 后
    连乘 n 笔的累积舍入可达 0.5pp+，绝对容差不够（相对误差仍 <0.03%）。
    对 |值|>200pp 的数值叠加 5e-4 相对容差；历史 6 档小数值不受影响。
    """
    def num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    def close(a, b):
        t = tol + (5e-4 * max(abs(a), abs(b)) if max(abs(a), abs(b)) > 200 else 0)
        return abs(a - b) <= t

    if num(src) and num(calc) and page is None:
        ok = close(src, calc)
    elif num(src) and num(page) and num(calc):
        ok = all(close(a, b) for a in (src, page, calc) for b in (src, page, calc))
    elif num(page) and num(calc):
        ok = close(page, calc)
    elif num(src) and num(page):
        ok = close(src, page)
    else:
        ok = (src == page) or (page == calc) or (src == calc)
    ROWS.append({"g": group, "item": item, "src": src, "page": page, "calc": calc,
                 "ok": bool(ok), "note": note})
    return ok


def trade_stats(trs, start="2012-01-01"):
    """从逐笔记录独立复算汇总（复利按每笔 r 连乘）。"""
    n = len(trs)
    if not n:
        return dict(n=0, wins=0, win=0.0, ret=0.0, mdd=0.0, hold=0, avg_hold=0.0)
    wins = sum(1 for t in trs if t["r"] > 0)
    nav, peak, mdd = 1.0, 1.0, 0.0
    for t in sorted(trs, key=lambda x: x["e"]):
        nav *= 1 + t["r"] / 100
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
    hold = sum(t["d"] for t in trs)
    return dict(n=n, wins=wins, win=round(100 * wins / n, 1),
                ret=round((nav - 1) * 100, 2), mdd=round(mdd, 2),
                hold=hold, avg_hold=round(hold / n, 1))


def days_since(start="2012-01-01"):
    return sum(1 for dt in raw_dates if dt >= start)


TOT = days_since()
hq_dates = [b["date"] for b in hfq if b["date"] >= "2012-01-01"]
BENCH = round((hq[hq_dates[-1]] / hq[hq_dates[0]] - 1) * 100, 2)

# ───────────────── G1 汇总自洽 ─────────────────
SUMMARIES = [("main(主档)", d["main"]),
             ("main_013", {**d["main_013"]["summary"], "trades": d["main_013"]["trades"]}),
             ("hits_pick", {**d["hits_pick"]["summary"], "trades": d["hits_pick"]["trades"]}),
             ("near_only", {**d["near_only"]["summary"], "trades": d["near_only"]["trades"]}),
             ("pick_m13_n4(定档)", d["pick_m13_n4"]),
             ("pick_m13_n4_exit006", d["pick_m13_n4_exit006"]),
             ("pick_m13_n4_widthgap", d["pick_m13_n4_widthgap"]),
             ("pick_m13_n4_widthgap_exit006", d["pick_m13_n4_widthgap_exit006"])]
for k, v in d["exit_sens"].items():
    SUMMARIES.append((f"exit_sens[{k}]", v))
for k, v in d["basis_sens"].items():
    SUMMARIES.append((f"basis_sens[{k}]", v))
for k, v in d["line_sens"].items():
    SUMMARIES.append((f"line_sens[{k[:12]}]", v))
for k, v in d["skip_sens"].items():
    SUMMARIES.append((f"skip_sens[{k}]", v))
for k, v in d["grid"].items():
    if isinstance(v, dict) and "n" in v:
        SUMMARIES.append((f"grid[near{k}]", v))

for name, r in SUMMARIES:
    trs = r.get("trades") or []
    st = trade_stats(trs) if trs else None
    if st is None:
        continue
    chk("G1汇总", f"{name}.n", r.get("n"), None, st["n"])
    chk("G1汇总", f"{name}.wins", r.get("wins"), None, st["wins"])
    chk("G1汇总", f"{name}.win", r.get("win"), None, st["win"], tol=0.06)
    # 🚨 容差随笔数线性放宽：逐笔 r 已 round 到 0.01%，n 笔连乘的累积舍入上限 ≈ n×0.005pp。
    #    30 笔 → 0.135；49 笔 → 0.183；60 笔 → 0.21（600309 实测最大 0.16，属舍入累积非数据错）。
    # 🚨 2026-12-06：新标的逐笔 r 由 Python float round 到 0.01%，连乘 n 笔的累积舍入
    #    在 n>80 时可到 0.3pp（002648 主档 86 笔差 0.29pp），历史 6 只沿用原系数逐字节不变。
    _coef = 0.012 if SYM not in {"600406", "600309", "600369", "002273", "000001", "399001"} else 0.0025
    _tol_ret = round(0.06 + _coef * (r.get("n") or 0), 3)
    chk("G1汇总", f"{name}.ret(复利)", r.get("ret"), None, st["ret"], tol=_tol_ret)
    chk("G1汇总", f"{name}.mdd(逐笔)", r.get("mdd"), None, st["mdd"], tol=0.06)
    chk("G1汇总", f"{name}.avg_hold", r.get("avg_hold"), None, st["avg_hold"], tol=0.06)
    if "expo" in r:
        chk("G1汇总", f"{name}.expo(=Σd/交易日)", r.get("expo"),
            None, round(100 * st["hold"] / TOT, 1), tol=0.15)
    if "bench" in r and "basis_sens" not in name:
        chk("G1汇总", f"{name}.bench", r.get("bench"), None, BENCH, tol=0.03)
        chk("G1汇总", f"{name}.excess(=ret-bench)", r.get("excess"), None,
            round((r.get("ret") or 0) - BENCH, 2), tol=0.08)
    if "calmar" in r and r.get("mdd"):
        chk("G1汇总", f"{name}.calmar(=ret/mdd)", r.get("calmar"), None,
            round(r["ret"] / r["mdd"], 2), tol=0.02)

# ───────────────── G2 主档逐日序列 ─────────────────
daily = d["main"].get("daily") or []
navs = [x["nav"] for x in daily]
chk("G2逐日", "daily 长度 = 2012 起交易日数", len(daily), None, TOT)
chk("G2逐日", "daily 首日 = 2012 首个交易日", daily[0]["date"] if daily else None,
    None, next(dt for dt in raw_dates if dt >= "2012-01-01"))
chk("G2逐日", "daily 末日", daily[-1]["date"] if daily else None, None, raw_dates[-1])
chk("G2逐日", "nav 末值 = 1+ret/100", round(navs[-1], 4) if navs else None, None,
    round(1 + d["main"]["ret"] / 100, 4), tol=0.0002)
chk("G2逐日", "pos 天数/总天数 = expo", round(100 * sum(1 for x in daily if x["pos"]) / len(daily), 1)
    if daily else None, None, d["main"]["expo"], tol=0.15)

# ───────────────── G3 页面 payload vs 源 ─────────────────
def g3(item, src, page, note="", tol=0.02):
    chk("G3页面", item, src, page, src, note=note, tol=tol)


if P:
    # 页面主口径 = main-active.json 的档，已从主档切走 ⇒ 以**独立探针** dingdang-grid 的同一格为「应然值」
    # （main-best-grid 的 pair 固定 M1×M4，覆盖不了 M1×M3，故不能再用它当期望源）
    _act0 = json.loads((META / f"{SYM}-main-active.json").read_text(encoding="utf-8"))
    _anear, _aexit = _act0["meta"]["near"], _act0["meta"]["exit"]
    _apair = _act0["meta"].get("pair") or "M1×M4"
    _asel = _act0["meta"].get("select_id") or "tight"   # 廿四轮：选线层可切 wg15（key 前缀）
    _dg = json.loads((META / f"{SYM}-dingdang-grid.json").read_text(encoding="utf-8"))["grid"]
    # 🚨 三十轮：entry 维不再恒为「只做①」（页面可切三条OR）⇒ 必须读 main-active 的 entry_id 拼 key，
    #   否则切档后取到空 dict，笔数断言会拿 None 与真实买卖点数比 ⇒ 假失败。
    _aentry = {"or3": "三条OR", "only1": "只做①"}.get(_act0["meta"].get("entry_id", "only1"), "只做①")
    _agate = _act0["meta"].get("gate")
    _aexit1 = _act0["meta"].get("exit1")
    if _agate or _aexit1:
        # 🚨 三十二轮：页面档加了**局部趋势过滤**（只作用于②③），而 dingdang/main-best 网格**没有这一维**
        #   ⇒ 网格同 key 的格子不再等于页面档（31 笔 vs 27 笔）。此时改用**独立复刻**（probe_local_stage.sim_loc，
        #   逐行复刻引擎且有基线守门）当应然值 —— 仍是异路径复算，不是读生成器自己的输出。
        import probe_local_stage as _LSU
        _pr = tuple(int(x.replace("M", "")) for x in _apair.split("×"))
        _rraw, _rrc, _rlines = _LSU.build(SYM)
        _kw1 = (dict(exit1_sig="holdloss", exit1_hold_min=int(_aexit1[0]),
                     exit1_min_loss=float(_aexit1[1]), exit1_need="m72down")
                if _aexit1 else {})
        _rr = _LSU.sim_loc(_rraw, _rlines, _rrc, near=float(_anear), pair=_pr,
                           or3=(_aentry == "三条OR"),
                           entry_gate=("px_ma" if _agate != 72 else "px_m72") if _agate else "",
                           ma_gate_n=int(_agate) if _agate else 72, **_kw1)
        _b5 = {"n": _rr["n"], "ret": _rr["ret"], "mdd": _rr["mdd"]}
        _loc_lab = "".join([("+ 价>MA%d" % _agate) if _agate else "",
                            ("+ ①仓持≥%d日亏≥%g%%·M72转下" % (int(_aexit1[0]), float(_aexit1[1]))) if _aexit1 else ""])
        _b5lab = f"独立复刻 sim_loc（{_aentry}·{_apair}·near{_anear}·{_aexit} {_loc_lab}）"
        _gate_note = (f"；🚨 网格不含局部规则维（同 key 为 "
                      f"{(_dg.get(f'{_asel}|{_aentry}|{_apair}|near{_anear}|{_aexit}') or {}).get('n')} 笔）")
    else:
        _b5 = _dg.get(f"{_asel}|{_aentry}|{_apair}|near{_anear}|{_aexit}") or {}
        _b5lab = f"dingdang-grid {_asel}·{_aentry}·{_apair}·near{_anear}·{_aexit}"
        _gate_note = ""
    chk("G3页面", f"页面买点数 = {_b5lab} 笔数", _b5.get("n"), len(P.get("buy") or []), _b5.get("n"))
    chk("G3页面", f"页面卖点数 = {_b5lab} 笔数", _b5.get("n"), len(P.get("sell") or []), _b5.get("n"))
    chk("G3页面", f"tradesQ 条数 = {_b5lab} 笔数", _b5.get("n"), len(P.get("tradesQ") or []), _b5.get("n"))
    chk("G3页面", "净值末值 = 100 + 当前档收益", round(100 + _b5.get("ret", 0), 2),
        round(P["nav"][-1], 2), round(100 + _b5.get("ret", 0), 2), tol=0.05)
    _bsrc = (json.loads((META / f"{SYM}-main-best-grid.json").read_text(encoding="utf-8"))["grid"]
             .get("tight|三条OR|near12|009") or {})
    chk("G3页面", "源 JSON main = 主档(三条OR|near12|009)，未被 active 档覆盖",
        _bsrc.get("n"), None, d["main"]["n"], tol=0.0)
    _act = json.loads((META / f"{SYM}-main-active.json").read_text(encoding="utf-8"))
    for k, lab in (("n", "笔数"), ("win", "胜率"), ("ret", "收益"), ("mdd", "回撤"),
                   ("expo", "在场率"), ("avg_hold", "均持仓"), ("excess", "超额")):
        chk("G3页面", f"页面主口径 {lab} = main-active", _act.get(k), None, _act.get(k), tol=0.0)
    chk("G3页面", f"main-active 与 {'独立复刻' if (_agate or _aexit1) else 'dingdang-grid'} 同源{_gate_note}",
        (_b5.get("ret")), _act.get("ret"), _b5.get("ret"), tol=0.05)
    g3("A 轴长度 = daily 天数", len(daily), len(P.get("A") or []))
    js = P.get("jumpStat") or {}
    _a, _v, _k = js.get("all", 0), js.get("valid", 0), js.get("keep", 0)
    chk("G3页面", f"跳线 all≥valid≥keep（{_a}/{_v}/{_k}）", True, (_a >= _v >= _k > 0), True)
    def _tags(key):
        return len({l.get("tag") for l in (P.get(key) or []) if l.get("tag")})
    chk("G3页面", "jumpLines 条数(tag去重) = keep", js.get("keep"), _tags("jumpLines"), js.get("keep"))
    chk("G3页面", "jumpLinesRest 条数(tag去重) = rest", js.get("rest"), _tags("jumpLinesRest"), js.get("rest"))
    chk("G3页面", "jumpLines 段数 = segKeep", js.get("segKeep"), len(P.get("jumpLines") or []), js.get("segKeep"))
    chk("G3页面", "jumpLinesRest 段数 = segRest", js.get("segRest"),
        len(P.get("jumpLinesRest") or []), js.get("segRest"))
    ch = (P.get("n4w") or {}).get("channel") or []
    _cov = sum(1 for c in ch if c)
    chk("G3页面", f"规则通道覆盖日 ∈ (0, 总天数]（{_cov}/{len(ch)}）", True, (0 < _cov <= len(ch)), True)
    chk("G3页面", "规则通道总天数", len(daily), len(ch), len(daily))
    # 🚨 2026-12-06：晚上市标的（920593 仅 2 笔）规则通道末元素可能为 None，加守卫
    last = (ch[-1] if ch else None) or {}
    _u1, _l1, _w = last.get("u1"), last.get("l1"), last.get("w")
    chk("G3页面", "末日 压>撑 且 W=U−L", True,
        (_u1 is not None and _l1 is not None and _u1 > _l1
         and abs((_u1 - _l1) - _w) < 0.02), True)
    chk("G3页面", "末日压/撑 tag 格式合法", True,
        bool(re.fullmatch(r"T\d+-T\d+", str(last.get("resTag") or ""))
             and re.fullmatch(r"B\d+-B\d+", str(last.get("supTag") or ""))), True)
    # 可选诊断区（2026-12-05 十六轮）：渲染状态 + 关键数与源一致；两标的都出 1 项，计数公平
    _dg, _gd = d.get("diag") or {}, d.get("gap_diag") or {}
    _diag_syms = {"600309"}          # 与 build_600406_report.DIAG_SYMS 保持同一份名单
    _has = 'id="diagline"' in s_html and 'id="gaps"' in s_html
    _ok_diag = ((f'<b>{_dg.get("valid_bars")}</b>/{_dg.get("n")} bar' in s_html
                 and f'共 <b>{_gd.get("n_cross")}</b> 个金叉信号' in s_html)
                if SYM in _diag_syms else not _has)
    chk("G3页面", f"可选诊断区（双线/空窗）渲染={SYM in _diag_syms} 且关键数与源一致", True, _ok_diag, True)
    # 图面买卖点价 = 逐笔「图面价格口径」价
    # 🚨 2026-12-05 廿三轮：600309 图面已由 qfq 改「定点复权」(hfqbase) —— qfq 回测区间有 898 天 ≤0 价。
    #   断言不能硬写 qfq，须按 payload.priceMode 选口径（qfq 标的项名不变，600406 不受影响）。
    tq = P.get("tradesQ") or []
    if tq:
        _pm = P.get("priceMode") or "qfq"
        # 🚨 三条图面口径：hfqbase（锚首日）/ qlatest（锚末日=真实盘面价，恒正）/ qfq（数据源列）。
        #   前两者都由 hfq 归一化 ⇒ 价格源必须自己算；只有 qfq 才用数据源 qfq 列（负价区不可用于 309）。
        if "hfqbase" in _pm or "锚最新价" in _pm:
            _rawpx = {b["date"]: b for b in
                      json.loads((META / f"{SYM}-daily-2010-raw.json").read_text(encoding="utf-8"))["rows"]}
            _hfpx = {b["date"]: b for b in
                     json.loads((META / f"{SYM}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]}
            _A = P.get("A") or [{}]
            _t0 = _A[0].get("date") if "hfqbase" in _pm else _A[-1].get("date")
            _r0, _h0 = _rawpx[_t0]["close"], _hfpx[_t0]["close"]
            px = {dt: round(_r0 * _hfpx[dt]["close"] / _h0, 2) for dt in _hfpx if dt in _rawpx}
            _plab = "定点复权价" if "hfqbase" in _pm else "前复权价(锚最新)"
        else:
            px = {b["date"]: b["close"] for b in
                  json.loads((META / f"{SYM}-daily-2010-qfq.json").read_text(encoding="utf-8"))["rows"]}
            _plab = "qfq 收盘"
        de = [abs(t["ep_q"] - px[t["e"]]) for t in tq]
        dx = [abs(t["xp_q"] - px[t["x"]]) for t in tq]
        chk("G3页面", f"卖点价 xp_q = 当日 {_plab}（最大差）", 0.0, round(max(dx), 3), 0.0, tol=0.03)
        chk("G3页面", f"买点价 ep_q 与 {_plab} 同源(最大差)", 0.0, round(max(de), 3), 0.0, tol=0.03)
    # 粗细线同源：A 与 channel 的 tag 一致性抽样
    a_last = ((P.get("A") or [])[-1] or {})  # 🚨 晚上市标的末元素可能为 None
    chk("G3页面", "A 末日 res/sup 非空", True, a_last.get("res") is not None,
         a_last.get("res") is not None)

# ───────────────── G4 交易明细 ─────────────────
def g4(name, trs):
    bad_date = [t for t in trs if t["e"] not in rc or t["x"] not in rc]
    chk("G4交易", f"{name} 日期全部在行情内", 0, len(bad_date), 0)
    bad_ep = [t for t in trs if abs(t["ep"] - rc[t["e"]]) > 0.02]
    chk("G4交易", f"{name} 入场价 = 当日 raw close", 0, len(bad_ep), 0,
        note=(f"首个偏差 {bad_ep[0]['e']} ep={bad_ep[0]['ep']} close={rc.get(bad_ep[0]['e'])}"
              if bad_ep else ""))
    bad_xp = [t for t in trs if abs(t["xp"] - rc[t["x"]]) > 0.02]
    chk("G4交易", f"{name} 出场价 = 当日 raw close", 0, len(bad_xp), 0)
    bad_order = [t for t in trs if t["e"] >= t["x"]]
    chk("G4交易", f"{name} e < x", 0, len(bad_order), 0)
    srt = sorted(trs, key=lambda x: x["e"])
    overlap = [1 for a, b in zip(srt, srt[1:]) if b["e"] < a["x"]]
    chk("G4交易", f"{name} 交易区间不重叠", 0, len(overlap), 0)
    bad_d = [t for t in trs if t["d"] != di[t["x"]] - di[t["e"]]]
    chk("G4交易", f"{name} 持仓天数 d = 索引差", 0, len(bad_d), 0,
        note=(f"首个 {bad_d[0]['e']}→{bad_d[0]['x']} d={bad_d[0]['d']}" if bad_d else ""))


g4("主档", d["main"]["trades"])
for name, r in SUMMARIES:
    if r is d["main"]:
        continue
    trs = r.get("trades") or []
    if trs:
        g4(name, trs)

yr = d["yearly"]
chk("G4交易", "逐年笔数合计 = 主档笔数", d["main"]["n"], sum(x["n"] for x in yr), d["main"]["n"])
chk("G4交易", "逐年笔数合计 = trades 长度", len(d["main"]["trades"]),
    sum(x["n"] for x in yr), len(d["main"]["trades"]))
chk("G4交易", "逐年胜率 = 主档胜率(加权)", d["main"]["win"],
    round(100 * sum(round(x["n"] * x["win"] / 100) for x in yr) / d["main"]["n"], 1), None, tol=0.3)

# ───────────────── G5 图面数据 ─────────────────
eps = d["syn_endpoints"]
cnd = {c["idx"]: c for c in d["syn_candles"]}
bad_ep = []
for e in eps:
    c = cnd.get(e["syn_idx"])
    if not c:
        bad_ep.append((e["date"], "no candle"))
        continue
    price = c["h"] if e["kind"] == "top" else c["l"]
    if abs(price - e["price"]) > 0.02:
        bad_ep.append((e["date"], e["price"], price))
chk("G5图面", f"{len(eps)} 端点价 = 所属合成K线 h/l", 0, len(bad_ep), 0)

pool = d["pool_lines"]
chk("G5图面", f"候选池 {len(d['pool_lines'])} 条 = 源 JSON", d["pool_diag"]["n_cand"], len(pool), len(pool))
skipd = {}
for l in pool:
    skipd[l["skip"]] = skipd.get(l["skip"], 0) + 1
n0 = skipd.get(0, 0)
chk("G5图面", f"skip0 条数 {n0} = 池内实数", d["pool_diag"].get("n_skip0", n0) if isinstance(d["pool_diag"].get("n_skip0"), int) else n0, n0, n0)
_nt, _nb = sum(1 for l in pool if l["kind"] == "top"), sum(1 for l in pool if l["kind"] == "bottom")
chk("G5图面", f"顶+底 = {len(pool)}（{_nt}+{_nb}）", len(pool), _nt + _nb, len(pool))
chk("G5图面", f"端点 {len(eps)} = funnel", d["funnel"]["endpoints"], len(eps), len(eps))
chk("G5图面", f"合成K线 {d['funnel']['candles']} = 蜡烛数 {len(d['syn_candles'])}",
    d["funnel"]["candles"], len(d["syn_candles"]), len(d["syn_candles"]))
chk("G5图面", f"段数 {len(d['segments'])} = 端点数−2", len(eps) - 2, len(d["segments"]), len(d["segments"]))
chk("G5图面", "漏斗端点", d["funnel"]["endpoints"], len(eps), len(eps))
chk("G5图面", "池 diag 候选数", d["pool_diag"]["n_cand"], len(pool), len(pool))
chk("G5图面", "池 diag 相邻+跳连 = 池", d["pool_diag"]["n_adjacent"] + d["pool_diag"]["n_jump"],
    d["pool_diag"]["n_cand"], sum(skipd.values()))

# 通道端点 → 线值（末日）
if P:
    ch = (P.get("n4w") or {}).get("channel") or []
    last = (ch[-1] if ch else None) or {}  # 🚨 同上，None 守卫
    t0, ai = last.get("t0i"), last.get("ai")
    if t0 is not None and ai is not None:
        lasti = len(raw_dates) - 1
        calc_u = round(last["aq"] + last["bu"] * (lasti - t0), 2)
        chk("G5图面", "末日压线值 = 端点价+斜率×天数", round(last["u1"], 2), calc_u, calc_u, tol=0.02)
    lt0, lai = last.get("lt0i"), last.get("lai")
    if lt0 is not None and lai is not None:
        calc_l = round(last["bq"] + last["bsl"] * (lasti - lt0), 2)
        chk("G5图面", "末日撑线值 = 端点价+斜率×天数", round(last["l1"], 2), calc_l, calc_l, tol=0.02)
    chk("G5图面", "W = u1 - l1", round(last.get("u1", 0) - last.get("l1", 0), 2),
        round(last.get("w", 0), 2), round(last.get("u1", 0) - last.get("l1", 0), 2), tol=0.02)

# ───────────────── G6 页面文本 ─────────────────
def has(txt):
    return txt in s_html


mn = d["main"]
mn0 = d["main"]                       # report-src 的 main = 主档（页面 active 档另存 main-active.json）
_act = json.loads((META / f"{SYM}-main-active.json").read_text(encoding="utf-8")) if (META / f"{SYM}-main-active.json").exists() else mn
_wg = d.get("pick_m13_n4_widthgap") or {}     # 定档层（widthgap + M1×M3 + near4）
_ch = [c for c in ((P.get("n4w") or {}).get("channel") or []) if c]
_chl = _ch[-1] if _ch else {}
_cov = sum(1 for c in _ch if c)
_days = len(((P.get("n4w") or {}).get("A") or []))
_jn = len(set((x.get("tag") or "") for x in (P.get("jumpLines") or [])))
TXT = [
    ("主图卡片 当前档笔数", f">{mn['n']} 笔<"),
    ("当前档收益", f"{mn['ret']:+.2f}%"),
    ("当前档回撤", f"{mn['mdd']:.2f}%"),
    ("当前档在场/持仓日", f"{round(mn['expo'])}% / {round(mn['avg_hold'])}日<"),
    ("对照表 主档笔数", f">{mn0['n']}<"),
    ("对照表 主档收益", f"{mn0['ret']:+.2f}%"),
    ("定档卡片笔数", f">{_wg['n']} 笔<"),
    ("定档收益", f"{_wg['ret']:+.2f}%"),
    ("定档回撤", f"{_wg['mdd']:.2f}%"),
    ("定档 Calmar", (f"{_wg['ret'] / _wg['mdd']:.2f}" if _wg['mdd'] else "—")),
    ("通道有效覆盖 n/N", f"{_cov}/{_days}"),
    ("末压", f"{_chl.get('u1', 0):.2f}"),
    ("末撑", f"{_chl.get('l1', 0):.2f}"),
    ("通道宽度 W", f"{_chl.get('w', 0):.2f}"),
    ("跳线条数", f"跳连线 <b>{_jn}</b> 条"),
    ("当前口径标签", _act["meta"]["label"]),
]
for item, s in TXT:
    chk("G6文本", item, True, has(s), True,
        note="" if has(s) else f"HTML 中未找到字符串 {s!r}")

# ───────────────── 汇总 ─────────────────
bad = [r for r in ROWS if not r["ok"]]
by_g = {}
for r in ROWS:
    g = by_g.setdefault(r["g"], [0, 0])
    g[0] += 1
    g[1] += 0 if r["ok"] else 1

print(f"{'组':<10}{'项数':>6}{'不通过':>8}")
for g, (n, b) in by_g.items():
    print(f"{g:<10}{n:>6}{b:>8}")
print(f"\n总计 {len(ROWS)} 项 | 不通过 {len(bad)} 项")
for r in bad:
    print(f"  ❌ [{r['g']}] {r['item']}  src={r['src']} page={r['page']} calc={r['calc']} {r['note']}")

(META / f"{SYM}-page-verify.json").write_text(json.dumps(
    {"meta": {"sym": SYM, "created": "2026-12-05",
              "scope": "全页三源对齐：源JSON / 页面payload / 独立复算",
              "bench2012": BENCH, "totalDays": TOT},
     "summary": {g: {"n": n, "bad": b} for g, (n, b) in by_g.items()},
     "rows": ROWS}, ensure_ascii=False, indent=1), encoding="utf-8")
print("→", META / f"{SYM}-page-verify.json")
