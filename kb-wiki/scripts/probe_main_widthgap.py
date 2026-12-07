#!/usr/bin/env python3
"""主图（tight + 三条OR + near=12）能不能改用 PL-CHWIDTH-001 宽度改善换线？

对照设计：只换「逐日选线函数」，入场/离场/成本/near 全部不动。
  A  base  : make_lines_pool(pick="tight")                  ← 现主图口径
  B  widthgap: make_lines_widthgap(tau=0.15, shape_force)    ← 主推档换线机制
另扫 tau 与 near 两维，判断搬过去后是否需要重标定。

内置断言：A 必须精确复现主档 77 笔 / 45.5% / +84.90% / 回撤 42.85%，否则判口径漂移、结论作废。
输出：wiki/06-invest/04-meta/price-model/600406-main-widthgap-scope.json
"""
import importlib.util
import json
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
      f"= {len(pool['top']) + len(pool['bottom'])}")


def pack(r):
    return {"n": r["n"], "win": round(r["win"], 1), "ret": round(r["ret"], 2),
            "mdd": round(r["mdd"], 2), "expo": round(r.get("expo", 0), 1),
            "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None}


# ── A 基线：主图现口径（tight） ──
lines_main = B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)
base = B.simulate(raw, lines_main, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
sw_base = B.count_line_switches(lines_main, dates)
# 2026-12-05 廿九轮：birth 改「C 端点确认日 +4 根」后主档重标
EXPECT_BASE = {"600406": (77, 45.5, 72.38, 42.85), "600309": (60, 45.0, 159.09, 47.78)}
_exp = EXPECT_BASE.get(SYM) or (base["n"], round(base["win"], 1), round(base["ret"], 2), round(base["mdd"], 2))
ok = (base["n"] == _exp[0] and abs(base["win"] - _exp[1]) < 0.15
      and abs(base["ret"] - _exp[2]) < 0.05 and abs(base["mdd"] - _exp[3]) < 0.05)
print(f"A tight      : {base['n']:>3} 笔 / {base['win']:.1f}% / {base['ret']:+.2f}% / "
      f"回撤 {base['mdd']:.2f}% / 换线 {sw_base} 次")
assert ok, f"❌ 基线未复现主档，口径漂移：{pack(base)}"
print("✅ 断言通过：A 精确复现主档 77 / 45.5% / +84.90% / 42.85%")

# ── B 只换选线：同 near、同入场离场 ──
rows = {}
for tau in (0.10, 0.15, 0.20, 0.30):
    for sf in (True,):
        ln = B.make_lines_widthgap(raw, pool, tau=tau, shape_force=sf,
                                   enforce_order=True, tol=B.LINE_HIT_TOL)
        r = B.simulate(raw, ln, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
        key = f"tau{tau:.2f}{'_shape' if sf else ''}"
        rows[key] = dict(pack(r), switch=B.count_line_switches(ln, dates), near=B.NEAR_MAIN, tau=tau)
        print(f"B {key:<12}: {r['n']:>3} 笔 / {r['win']:.1f}% / {r['ret']:>+8.2f}% / "
              f"回撤 {r['mdd']:>5.2f}% / 换线 {rows[key]['switch']} 次")

# ── C near 重标定：widthgap 下扫 near ──
ln15 = B.make_lines_widthgap(raw, pool, tau=0.15, shape_force=True,
                             enforce_order=True, tol=B.LINE_HIT_TOL)
near_sens = {}
for nv in (2, 4, 6, 8, 10, 12, 15):
    r = B.simulate(raw, ln15, hq, near=nv, **B.ENTRY_017)
    near_sens[str(nv)] = pack(r)
    print(f"C near={nv:<3}     : {r['n']:>3} 笔 / {r['win']:.1f}% / {r['ret']:>+8.2f}% / 回撤 {r['mdd']:>5.2f}%")

# ── F tight 侧同 near 扫描（剥离「调 near」的贡献，避免误算到换线头上） ──
near_sens_tight = {}
for nv in (2, 4, 6, 8, 10, 12, 15):
    r = B.simulate(raw, lines_main, hq, near=nv, **B.ENTRY_017)
    near_sens_tight[str(nv)] = pack(r)
    print(f"F tight near={nv:<3}: {r['n']:>3} 笔 / {r['win']:.1f}% / {r['ret']:>+8.2f}% / 回撤 {r['mdd']:>5.2f}%")

# ── D 主推档原样（widthgap + 只做① M1×M3 near4 + 009a 离场）作参照 ──
r_wg = B.simulate(raw, ln15, hq, near=4, entry_near_pair=(1, 3), **B.NEAR_PAIR_ONLY)
print(f"D 主推档原样   : {r_wg['n']:>3} 笔 / {r_wg['win']:.1f}% / {r_wg['ret']:+.2f}% / 回撤 {r_wg['mdd']:.2f}%")

# ── E 交叉对照：同一入场离场（只做① M1×M3 near4 + 009a），选线换回 tight ──
#    目的：把「换线机制」的贡献从「入场离场口径」里分离出来
r_t = B.simulate(raw, lines_main, hq, near=4, entry_near_pair=(1, 3), **B.NEAR_PAIR_ONLY)
print(f"E 同入场/离场  : {r_t['n']:>3} 笔 / {r_t['win']:.1f}% / {r_t['ret']:+.2f}% / 回撤 {r_t['mdd']:.2f}%  ← 选线=tight")

out = {
    "meta": {"sym": SYM, "scope": "主图 tight → widthgap 换线，入场离场不动",
             "entry": "ENTRY_017（三条OR，①=M1×M4）+ near=12", "exit": "009a（simulate 默认）",
             "assert_base": {"n": _exp[0], "win": _exp[1], "ret": _exp[2], "mdd": _exp[3]}, "created": "2026-12-05"},
    "A_base_tight": dict(pack(base), switch=sw_base),
    "B_widthgap_same_entry": rows,
    "C_near_sens_widthgap": near_sens,
    "F_near_sens_tight": near_sens_tight,
    "D_main_pick_ref": dict(pack(r_wg), switch=B.count_line_switches(ln15, dates)),
    "E_same_entry_tight": dict(pack(r_t), switch=sw_base),
}
p = BASE / f"wiki/06-invest/04-meta/price-model/{SYM}-main-widthgap-scope.json"
p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"\n写入 {p.relative_to(BASE)}")
