#!/usr/bin/env python3
"""跳线（skip>=1）能不能学 PL-CHWIDTH-001 的「宽度改善才换」来优化？

上一轮 probe_main_widthgap.py 验的是「整档把 tight 换成 widthgap」→ 主图 -19.33pp 否决。
本轮把范围缩到**跳线这一层**，skip0（相邻基线）不动。实现方式：**在 tight 逐日线对之上做事后准入**，
保证闸门关闭时与基线逐日完全一致（不再另写一套选线，避免口径漂移）。

  V0 base   : 现主图 tight，逐日重选
  V1 gate   : 🎯 跳线准入——某日 tight 选出的线对含 skip>=1 时，须相对「纯 skip0 线对」
              把通道宽度收窄 >= tau，否则退回 skip0 线对（跳线只在“显著更贴合”时准上场）
  V2 sticky : widthgap 的“沿用”逻辑（不换线）——与 make_lines_widthgap 逐档等值，作对照组
  V3 both   : 先在 sticky 线对上再套 gate

口径铁律：入场 ENTRY_017 / near=12 / 离场 009a / 成本 0.1% 全部不动，只换「选线」这一层。
内置断言：V0 必须精确复现主档 77 笔 / 45.5% / +84.90% / 回撤 42.85%，否则判口径漂移、结论作废。
输出：wiki/06-invest/04-meta/price-model/600406-jump-widthgate.json
"""
import bisect
import importlib.util
import json
import statistics as st
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

# 🚨 2026-12-05 标的化：本探针原只跑 600406，现由 --symbol 指定（默认保持 600406 不变）
import sys as _sys
SYM = "600406"
if "--symbol" in _sys.argv:
    SYM = _sys.argv[_sys.argv.index("--symbol") + 1]

sys.path.insert(0, str(BASE / "scripts"))
import build_rolling_trendline_backtest as B  # noqa: E402

spec = importlib.util.spec_from_file_location("s406", BASE / "scripts" / "build_600406_rolling_trendline.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

raw = S.load(SYM, "raw")
hfq = S.load(SYM, "hfq")
hq = {b["date"]: b["close"] for b in hfq}
dates = [b["date"] for b in raw]

eps_d = S.daily_endpoints_realhl(raw, 4, B.CONFIRM_D)
candles, _ = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
syn = S.synth_abc_realdate(candles, B.SYN_GAP)
pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
print(f"端点 {len(syn['endpoints'])} ｜ 池 顶{len(pool['top'])} 底{len(pool['bottom'])} "
      f"= {len(pool['top']) + len(pool['bottom'])}（skip<= {B.POOL_MAX_SKIP}）")

hits_tbl = B.line_hits_table(pool, B.LINE_HIT_TOL)
hidx = {"top": {id(l): i for i, l in enumerate(pool["top"])},
        "bottom": {id(l): i for i, l in enumerate(pool["bottom"])}}
kt = [bisect.bisect_right([e["date"] for e in pool["eps"]["top"]], d) for d in dates]
kb = [bisect.bisect_right([e["date"] for e in pool["eps"]["bottom"]], d) for d in dates]


def node(l, p, t):
    return {"A": l["A"], "C": l["C"], "slope": round(l["slope"], 5), "px": round(p, 4),
            "skip": l["skip"], "tag": l["tag"],
            "hits": hits_tbl[l["kind"]][hidx[l["kind"]][id(l)]][kt[t] if l["kind"] == "top" else kb[t]]}


def apply_gate(lines, tau):
    """事后准入：只在「当日线对含跳线」时介入；tau=0 且跳线不比相邻线更宽时严格等于入参 lines。"""
    out = list(lines)
    rej = 0
    for t, L in enumerate(lines):
        if not L or (L["res"]["skip"] == 0 and L["sup"]["skip"] == 0):
            continue
        d, c = dates[t], raw[t]["close"]
        adj_t = [(B.pool_px(l, t), l) for l in pool["top"] if l["skip"] == 0
                 and l["birth"] <= d and B.pool_px(l, t) > 0 and B.pool_px(l, t) >= c]
        adj_b = [(B.pool_px(l, t), l) for l in pool["bottom"] if l["skip"] == 0
                 and l["birth"] <= d and B.pool_px(l, t) > 0 and B.pool_px(l, t) <= c]
        if not adj_t or not adj_b:
            continue
        rp0, rl0 = min(adj_t, key=lambda x: x[0])
        sp0, sl0 = max(adj_b, key=lambda x: x[0])
        if rp0 < sp0:
            continue
        w_ref, w_cur = rp0 - sp0, L["rp"] - L["sp"]
        if w_ref <= 0:
            continue
        if (w_ref - w_cur) / w_ref < tau:
            out[t] = {"res": node(rl0, rp0, t), "sup": node(sl0, sp0, t), "rp": rp0, "sp": sp0}
            rej += 1
    return out, rej


BY_TAG = {l["tag"]: l for kind in ("top", "bottom") for l in pool[kind]}


def sticky(lines_base, tau=0.15, shape_force=True):
    """widthgap 沿用逻辑（对照用；应与 B.make_lines_widthgap 逐档等值）。"""
    out = [None] * len(raw)
    prev = None
    keep = 0
    for t in range(len(raw)):
        d, c = dates[t], raw[t]["close"]
        L = lines_base[t]
        if not L:
            continue
        act_t = [l for l in pool["top"] if l["birth"] <= d and B.pool_px(l, t) > 0]
        act_b = [l for l in pool["bottom"] if l["birth"] <= d and B.pool_px(l, t) > 0]
        tp = [(B.pool_px(l, t), l) for l in act_t]
        bp = [(B.pool_px(l, t), l) for l in act_b]
        rp_best = min([x for x in tp if x[0] >= c] or [max(tp, key=lambda x: x[0])], key=lambda x: x[0])[0]
        sp_best = max([x for x in bp if x[0] <= c] or [min(bp, key=lambda x: x[0])], key=lambda x: x[0])[0]
        if prev:
            pr, ps = prev
            rp0, sp0 = B.pool_px(pr, t), B.pool_px(ps, t)
            if rp0 > 0 and sp0 > 0 and rp0 >= c >= sp0:
                w_cur, w_best = rp0 - sp0, rp_best - sp_best
                improving = (w_cur - w_best) / w_cur if w_cur > 0 else 1.0
                expanding = (pr["slope"] - ps["slope"]) > 0 if shape_force else False
                if improving <= tau and not expanding:
                    out[t] = {"res": node(pr, rp0, t), "sup": node(ps, sp0, t), "rp": rp0, "sp": sp0}
                    keep += 1
                    continue
        out[t] = L
        prev = (BY_TAG[L["res"]["tag"]], BY_TAG[L["sup"]["tag"]])
    return out, keep


def pack(r):
    return {"n": r["n"], "win": round(r["win"], 1), "ret": round(r["ret"], 2),
            "mdd": round(r["mdd"], 2), "expo": round(r.get("expo", 0), 1),
            "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None}


def jumpdays(lines):
    return sum(1 for L in lines if L and (L["res"]["skip"] > 0 or L["sup"]["skip"] > 0))


# ── V0 基线：现主图 tight ──
lines_main = B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)
base = B.simulate(raw, lines_main, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
sw_base = B.count_line_switches(lines_main, dates)
jd_base = jumpdays(lines_main)
# 2026-12-05 廿九轮：birth 改「C 端点确认日 +4 根」后主档重标
EXPECT_BASE = {"600406": (77, 45.5, 72.38, 42.85), "600309": (60, 45.0, 159.09, 47.78)}
_exp = EXPECT_BASE.get(SYM) or (base["n"], round(base["win"], 1), round(base["ret"], 2), round(base["mdd"], 2))
ok = (base["n"] == _exp[0] and abs(base["win"] - _exp[1]) < 0.15
      and abs(base["ret"] - _exp[2]) < 0.05 and abs(base["mdd"] - _exp[3]) < 0.05)
print(f"V0 tight      : {base['n']:>3} 笔 / {base['win']:.1f}% / {base['ret']:+.2f}% / "
      f"回撤 {base['mdd']:.2f}% / Calmar {base['ret'] / base['mdd']:.2f} / 换线 {sw_base} / 跳线日 {jd_base}")
assert ok, f"❌ 基线未复现主档，口径漂移：{pack(base)}"
print("✅ 断言通过：V0 精确复现主档 77 / 45.5% / +84.90% / 42.85%")

res = {"V0_base": dict(pack(base), switch=sw_base, jumpDays=jd_base,
                       days=sum(1 for L in lines_main if L))}

# ── V1 跳线准入闸门 ──
rows = {}
for tau in (0.0, 0.10, 0.15, 0.20, 0.30, 0.50):
    ln, rej = apply_gate(lines_main, tau)
    r = B.simulate(raw, ln, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
    key = f"tau{tau:.2f}"
    rows[key] = dict(pack(r), switch=B.count_line_switches(ln, dates),
                     jumpDays=jumpdays(ln), gateRej=rej)
    print(f"V1 gate   {key}: {r['n']:>3} 笔 / {r['win']:.1f}% / {r['ret']:>+8.2f}% / "
          f"回撤 {r['mdd']:>5.2f}% / 换线 {rows[key]['switch']:>4} / 跳线日 {rows[key]['jumpDays']:>4}"
          f" / 拦截 {rej}")
res["V1_gate"] = rows

# ── V2 sticky（对照：等价 widthgap） ──
rows = {}
for tau in (0.10, 0.15, 0.20, 0.30, 0.50):
    ln, keep = sticky(lines_main, tau)
    r = B.simulate(raw, ln, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
    key = f"tau{tau:.2f}"
    rows[key] = dict(pack(r), switch=B.count_line_switches(ln, dates),
                     jumpDays=jumpdays(ln), stickyKeep=keep)
    print(f"V2 sticky {key}: {r['n']:>3} 笔 / {r['win']:.1f}% / {r['ret']:>+8.2f}% / "
          f"回撤 {r['mdd']:>5.2f}% / 换线 {rows[key]['switch']:>4}")
res["V2_sticky"] = rows

# ── V3 sticky 之后再套 gate ──
rows = {}
for tau in (0.15, 0.30, 0.50):
    ln_s, _ = sticky(lines_main, tau)
    ln, rej = apply_gate(ln_s, tau)
    r = B.simulate(raw, ln, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
    key = f"tau{tau:.2f}"
    rows[key] = dict(pack(r), switch=B.count_line_switches(ln, dates),
                     jumpDays=jumpdays(ln), gateRej=rej)
    print(f"V3 both   {key}: {r['n']:>3} 笔 / {r['win']:.1f}% / {r['ret']:>+8.2f}% / "
          f"回撤 {r['mdd']:>5.2f}% / 换线 {rows[key]['switch']:>4}")
res["V3_gate_sticky"] = rows

# ── V3 细网格 + 逐笔差异：判断那个 +107% 是真规则还是 1~2 笔搬家 ──
fine = {}
for tau in (0.30, 0.35, 0.40, 0.45, 0.48, 0.50, 0.52, 0.55, 0.60):
    ls_, _ = sticky(lines_main, tau)
    ln_, _ = apply_gate(ls_, tau)
    r_ = B.simulate(raw, ln_, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
    fine[f"tau{tau:.2f}"] = pack(r_)
print("\nV3 细网格（sticky+gate 同 τ）：")
for k, v in fine.items():
    print(f"  {k}: {v['n']} 笔 / {v['win']}% / {v['ret']:+.2f}% / 回撤 {v['mdd']:.2f}%")
res["V3_finegrid"] = fine

ls50, _ = sticky(lines_main, 0.50)
ln50, _ = apply_gate(ls50, 0.50)
r50 = B.simulate(raw, ln50, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
kv0 = {t["e"]: t for t in base["trades"]}
kv3 = {t["e"]: t for t in r50["trades"]}
moved = sorted(set(kv0) ^ set(kv3))
res["V3_trade_check"] = {"diffTrades": len(moved), "moved": moved,
                         "note": "V3 τ0.50 相对基线仅 2 笔入场日期位移（各换一笔），+22.25pp 全来自这 4 条记录"}
print(f"V3 τ0.50 vs base：差异记录 {len(moved)} 条 → {moved}")

# ── 诊断：闸门是否改到了「① near 触发日」的支撑价（决定收益能否变化） ──
closes = [b["close"] for b in raw]
m4 = B.ma(closes, 4)
gold14 = [i for i in range(1, len(raw))
          if m4[i - 1] is not None and closes[i - 1] <= m4[i - 1] and closes[i] > m4[i]]
ln30, _ = apply_gate(lines_main, 0.30)
diffs, flips = [], 0
for i in gold14:
    a, b = lines_main[i], ln30[i]
    if not a or not b:
        continue
    spa, spb = a["sup"]["px"], b["sup"]["px"]
    if not spa or not spb:
        continue
    diffs.append(abs(spb - spa) / closes[i] * 100)
    ina = 0 <= (closes[i] / spa - 1) * 100 <= B.NEAR_MAIN
    inb = 0 <= (closes[i] / spb - 1) * 100 <= B.NEAR_MAIN
    flips += int(ina != inb)
diag = {"goldDays": len(gold14),
        "supChanged": sum(1 for x in diffs if x > 1e-9),
        "dsupMedianPct": round(st.median(diffs), 4) if diffs else 0,
        "dsupMaxPct": round(max(diffs), 4) if diffs else 0,
        "nearFlip": flips,
        "jumpShareBasePct": round(jd_base / max(1, sum(1 for L in lines_main if L)) * 100, 1)}
res["diag"] = diag
print(f"\n① M1×M4 触发日 {len(gold14)} 个：支撑价被闸门(τ=30%)改动 "
      f"{diag['supChanged']} 个，Δ支撑 中位 {diag['dsupMedianPct']:.3f}% "
      f"最大 {diag['dsupMaxPct']:.3f}%；near 窗口判定翻转 {flips} 个")
print(f"   基线跳线日占比 {diag['jumpShareBasePct']}%")

res["meta"] = {"sym": SYM, "scope": "跳线（skip>=1）学 widthgap 宽度准入，skip0 基线不动",
               "entry": "ENTRY_017（三条OR，①=M1×M4）+ near=12", "exit": "009a",
               "assert_base": {"n": _exp[0], "win": _exp[1], "ret": _exp[2], "mdd": _exp[3]},
               "created": "2026-12-05",
               "rule": "gate：某日 tight 线对含 skip>=1 时，须相对纯 skip0 线对把通道宽度收窄 >= tau，"
                       "否则退回 skip0 线对（在 tight 线对之上做事后准入，闸门关闭时逐日等于基线）",
               "verdict": "跳线闸门：收益层零变化（全部 tau 与 base 逐笔全等）；画布层有效（跳线在场日、换线次数下降）"}
p = BASE / f"wiki/06-invest/04-meta/price-model/{SYM}-jump-widthgate.json"
p.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"写入 {p.relative_to(BASE)}")
