#!/usr/bin/env python3
"""约束内最优解搜索：PL-CHWIDTH-001 宽改善换线 × M1×M3 × 009/008 离场 × near 细网格。

背景（2026-12-05 十九轮）：
  用户：「🎯 主推档：PL-CHWIDTH-001 宽度改善换线 + 009/008 离场（定档 M1×M3 near=4）重新取最优解」
  ⇒ 框架不变（换线规则 + 入场对 M1×M3 + 离场 009/008 二选一），但 near 是「定档项」，
     coarse 网格（2/3/4/5/6/8/10/12/15）已证 near=4 是凹坑。本脚本用 **整数细网格**重搜：
       near = 1..30（步长 1）
       选线 = tight / wg10 / wg15 / wg20 / wg30
       离场 = 009 / 008（主约束）+ 006 / 009a（仅作边界对照）
     并给出「邻域稳定性」判据区分高原 vs 尖峰。

输出：wiki/06-invest/04-meta/price-model/{sym}-dingdang-fine.json
"""
import importlib.util
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))
import build_rolling_trendline_backtest as B  # noqa: E402

spec = importlib.util.spec_from_file_location("s", BASE / "scripts" / "build_600406_rolling_trendline.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

META = BASE / "wiki/06-invest/04-meta/price-model"
SYM = "600309"
if "--symbol" in sys.argv:
    SYM = sys.argv[sys.argv.index("--symbol") + 1]

BENCH = 636.23
raw = S.load(SYM, "raw")
hfq = S.load(SYM, "hfq")
hq = {b["date"]: b["close"] for b in hfq}
eps_d = S.daily_endpoints_realhl(raw, 4, B.CONFIRM_D)
candles, _ = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
syn = S.synth_abc_realdate(candles, B.SYN_GAP)
pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
print(f"{SYM} 池 skip≤{B.POOL_MAX_SKIP}: 顶{len(pool['top'])}+底{len(pool['bottom'])}")

LINES = {"tight": B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)}
for tau in (0.10, 0.15, 0.20, 0.30):
    LINES[f"wg{int(tau*100)}"] = B.make_lines_widthgap(raw, pool, tau=tau, shape_force=True,
                                                       tol=B.LINE_HIT_TOL)

MODE = dict(entry_gold12_vol=False, entry_gold72_vol=False, entry_vol_th=B.ENTRY_VOL_TH)
NEARS = list(range(1, 31))
EXITS = ["009", "008", "006", "009a"]

grid = {}
for ln, lines in LINES.items():
    for nr in NEARS:
        for ex in EXITS:
            r = B.simulate(raw, lines, hq, near=nr, entry_near_pair=(1, 3), **MODE,
                           **B.EXIT_PRESETS[ex])
            grid[f"{ln}|near{nr}|{ex}"] = {
                "n": r["n"], "win": round(r["win"], 1), "ret": round(r["ret"], 2),
                "mdd": round(r["mdd"], 2),
                "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None,
                "expo": round(r.get("expo", 0), 1),
            }
    print(f"  {ln} done")

# ── 约束内（009/008）最优 ────────────────────────────────────
CON = [k for k in grid if k.split("|")[2] in ("009", "008")]
best_ret = max(CON, key=lambda k: grid[k]["ret"])
best_cal = max([k for k in CON if grid[k]["calmar"]],
               key=lambda k: grid[k]["calmar"])


def neigh(k):
    """同线同离场，near±1/±2 的表现（判高原 vs 尖峰）。"""
    ln, nr, ex = k.split("|")
    nr = int(nr[4:])
    out = {}
    for d in (-2, -1, 1, 2):
        kk = f"{ln}|near{nr+d}|{ex}"
        if kk in grid:
            out[d] = grid[kk]["ret"]
    return out


def verdict(k):
    nb = neigh(k)
    if len(nb) < 4:
        return "边界"
    lo, hi = min(nb.values()), max(nb.values())
    base = grid[k]["ret"]
    drop = base - min(nb.values())
    if drop <= 0.15 * abs(base - BENCH) + 20:
        return "高原"
    return "尖峰"


rows = []
for k in sorted(CON, key=lambda k: -grid[k]["ret"])[:15]:
    g = grid[k]
    rows.append({"key": k, **g, "excess": round(g["ret"] - BENCH, 2),
                 "neigh": neigh(k), "shape": verdict(k)})

# tight 与 wg 在最优 near 上是否等价
best_ln, best_nr, best_ex = best_ret.split("|")
equiv = {}
for ln in LINES:
    kk = f"{ln}|{best_nr}|{best_ex}"
    equiv[ln] = grid[kk]
same_lines = len({(v["n"], v["ret"], v["mdd"]) for v in equiv.values()}) == 1

# 全网格过基准的 near 分布（约束内）
super_con = sorted([(k, grid[k]["ret"]) for k in CON if grid[k]["ret"] > BENCH],
                   key=lambda kv: -kv[1])

out = {
    "meta": {"sym": SYM, "created": "2026-12-05",
             "scope": "约束内最优解：宽度改善换线 × M1×M3 × near 1..30 × 离场 009/008(+006/009a 对照)",
             "fixed": "全池 skip≤4 · 只做①（仅 near + M1×M3 金叉）· 放量 1.5 · hfq · 2012 起 · realhl/realdate",
             "bench": BENCH, "nears": NEARS, "grid_n": len(grid)},
    "con_best_ret": {"key": best_ret, **grid[best_ret],
                     "excess": round(grid[best_ret]["ret"] - BENCH, 2),
                     "neigh": neigh(best_ret), "shape": verdict(best_ret)},
    "con_best_calmar": {"key": best_cal, **grid[best_cal],
                        "excess": round(grid[best_cal]["ret"] - BENCH, 2),
                        "neigh": neigh(best_cal), "shape": verdict(best_cal)},
    "top15": rows,
    "best_near_crossline": equiv,
    "all_lines_identical_at_best": same_lines,
    "superbench_in_constraint": [{"key": k, "ret": v} for k, v in super_con],
    "near4_vs_best": {"near4_best_combo": max(
        [k for k in CON if k.split("|")[1] == "near4"],
        key=lambda k: grid[k]["ret"])},
    "grid": grid,
}
p = META / f"{SYM}-dingdang-fine.json"
p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

print(f"\n约束内（009/008）收益最优：{best_ret} → {grid[best_ret]['n']} 笔 / "
      f"{grid[best_ret]['ret']:+.2f}% / 回撤 {grid[best_ret]['mdd']}% / "
      f"excess {grid[best_ret]['ret']-BENCH:+.2f}pp / {verdict(best_ret)}")
print(f"约束内 Calmar 最优：{best_cal} → Calmar {grid[best_cal]['calmar']} / "
      f"{grid[best_cal]['ret']:+.2f}% / excess {grid[best_cal]['ret']-BENCH:+.2f}pp / {verdict(best_cal)}")
print(f"最优 near 处五条选线全等：{same_lines}")
print(f"约束内过基准的组数：{len(super_con)}")
print("\nTOP 15:")
for r in rows[:15]:
    print(f"  {r['key']:<18} n={r['n']:>3} win={r['win']:>5.1f}% ret={r['ret']:>+8.2f}% "
          f"excess={r['excess']:>+8.2f} mdd={r['mdd']:>5.2f} cal={r['calmar']} {r['shape']}")
print(f"\n→ {p}")
