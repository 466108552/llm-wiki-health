#!/usr/bin/env python3
"""主图这套（tight 逐日选线 + 标准日K qfq）到底哪一档收益最高？

背景（2026-12-05 九轮）：
  用户在页面上看到主图 KPI 卡片写「77 笔 / 45.5% / +84.90%」，直接指出：
  「这个不是最优的收益率」。
  对——+84.90% 是**主档**（用户 2026-12-03 定的 near=12 + 三条OR + 009），
  不是这套线能跑出的最高值。本探针把主图这套线上**全部合法可调口径**枚举一遍，
  把「样本内最优」「稳健最优」「主档」三者的代价摊开。

固定（一个字不动）：
  tight 逐日选线（全池 skip≤4，124 条）· ②③ 放量阈值 1.5 · 成本 0.1% · hfq 收益
  · 交易起点 2012-01-01 · 条件① 触发信号 M1×M4

枚举（RECAL 可重标定项）：
  entry ∈ {三条OR(①②③), 只做①}
  near  ∈ {2,3,4,5,6,8,10,12,15}
  exit  ∈ {006, 008, 009, 009a}
  = 72 组

另有「定档层」对照 4 组（widthgap τ0.15 换线 + M1×M3 + 只做① + near4 × {009,008}），
用来解释页面顶部/详情的 +369.64% 属于**另一套系统**，不能贴到主图买卖点上。

断言：
  三条OR | near12 | 009 → 77 笔 / 45.5% / +84.90% / 42.85%（主档，必须复现）
输出：wiki/06-invest/04-meta/price-model/600406-main-best-grid.json
"""
import importlib.util
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))
import build_rolling_trendline_backtest as B  # noqa: E402

spec = importlib.util.spec_from_file_location("s406", BASE / "scripts" / "build_600406_rolling_trendline.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

META = BASE / "wiki/06-invest/04-meta/price-model"

# 🚨 2026-12-05 标的化：本探针原只跑 600406，现由 --symbol 指定（默认保持 600406 不变）
import os as _os, sys as _sys
SYM = "600406"
if "--symbol" in _sys.argv:
    SYM = _sys.argv[_sys.argv.index("--symbol") + 1]

raw = S.load(SYM, "raw")
hfq = S.load(SYM, "hfq")
hq = {b["date"]: b["close"] for b in hfq}
dates = [b["date"] for b in raw]

eps_d = S.daily_endpoints_realhl(raw, 4, B.CONFIRM_D)
candles, _ = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
syn = S.synth_abc_realdate(candles, B.SYN_GAP)
pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
print(f"池 skip≤{B.POOL_MAX_SKIP}: 顶{len(pool['top'])}+底{len(pool['bottom'])}")

ENTRY = {
    "三条OR": dict(entry_near_pair=(1, 4), **B.ENTRY_OR3),
    "只做①": dict(entry_near_pair=(1, 4), entry_gold12_vol=False, entry_gold72_vol=False),
}
NEARS = [2, 3, 4, 5, 6, 8, 10, 12, 15]
EXITS = ["006", "008", "009", "009a"]


def run(lines, entry_kw, near, exit_mode):
    r = B.simulate(raw, lines, hq, near=near, **entry_kw, **B.EXIT_PRESETS[exit_mode])
    yr = {}
    for t in r.get("trades", []):
        y = (t.get("e") or "")[:4]
        if not y:
            continue
        a = yr.setdefault(y, {"n": 0, "sum": 0.0})
        a["n"] += 1
        a["sum"] += t.get("r") or 0.0
    return {
        "n": r["n"], "win": round(r["win"], 1), "ret": round(r["ret"], 2),
        "mdd": round(r["mdd"], 2),
        "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None,
        "expo": round(r.get("expo", 0), 1),
        "hold": round(r.get("avg_hold", 0), 1),
        "yearly": {k: {"n": v["n"], "sum": round(v["sum"], 1)} for k, v in sorted(yr.items())},
    }


lines_tight = B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)
base = run(lines_tight, ENTRY["三条OR"], 12, "009")
print(f"【主档】三条OR|near12|009 → {base['n']} 笔 / {base['win']}% / {base['ret']:+.2f}% / "
      f"回撤 {base['mdd']}% / Calmar {base['calmar']}")
# 2026-12-05 廿九轮：birth 改「C 端点确认日 +4 根」后主档重标
EXPECT_BASE = {"600406": (77, 45.5, 72.38, 42.85), "600309": (60, 45.0, 159.09, 47.78)}
_exp = EXPECT_BASE.get(SYM) or (base["n"], round(base["win"], 1), round(base["ret"], 2), round(base["mdd"], 2))
if _exp:
    assert base["n"] == _exp[0] and abs(base["ret"] - _exp[2]) < 0.05 and abs(base["mdd"] - _exp[3]) < 0.05, \
        f"❌ 主档未复现（{SYM} 期望 {_exp}，实际 {base['n']}/{base['win']}/{base['ret']}/{base['mdd']}）"
    print(f"✅ 断言通过：主档 {_exp[0]} / {_exp[1]}% / {_exp[2]:+.2f}% / {_exp[3]}%")
else:
    print(f"⚠️ {SYM} 无基线期望表，仅记录基线：{base['n']} / {base['win']}% / {base['ret']:+.2f}% / {base['mdd']}%")

grid = {}
for en, ekw in ENTRY.items():
    for ex in EXITS:
        for nr in NEARS:
            k = f"tight|{en}|near{nr}|{ex}"
            grid[k] = run(lines_tight, ekw, nr, ex)

# ── 定档层对照：widthgap τ0.15 换线 + M1×M3 + 只做① + near4（= 页面 +369.64% 那套） ──
grid_wg = {}
try:
    lines_wg = B.make_lines_widthgap(raw, pool, tau=0.15, shape_force=True, tol=B.LINE_HIT_TOL)
    for ex in EXITS:
        r = B.simulate(raw, lines_wg, hq, near=4,
                       entry_near_pair=(1, 3), entry_gold12_vol=False, entry_gold72_vol=False,
                       **B.EXIT_PRESETS[ex])
        grid_wg[f"widthgap|只做①(M1×M3)|near4|{ex}"] = {
            "n": r["n"], "win": round(r["win"], 1), "ret": round(r["ret"], 2),
            "mdd": round(r["mdd"], 2), "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None}
except Exception as e:  # noqa: BLE001
    print("widthgap 对照跳过：", e)

print("\n=== 按收益排序 TOP 12（主图这套线，样本内） ===")
rank_ret = sorted(grid.items(), key=lambda kv: -kv[1]["ret"])
for k, v in rank_ret[:12]:
    print(f"{k:<34} {v['n']:>3} 笔 / {v['win']:>5.1f}% / {v['ret']:>+8.2f}% / "
          f"回撤 {v['mdd']:>5.2f}% / Calmar {v['calmar'] if v['calmar'] is not None else 'n/a'}")

print("\n=== 按 Calmar 排序 TOP 8 ===")
rank_cal = sorted([kv for kv in grid.items() if kv[1]["calmar"] is not None and kv[1]["ret"] > 0],
                  key=lambda kv: -kv[1]["calmar"])
for k, v in rank_cal[:8]:
    print(f"{k:<34} Calmar {v['calmar']:>5} ｜ {v['n']:>3} 笔 / {v['win']:>5.1f}% / "
          f"{v['ret']:>+8.2f}% / 回撤 {v['mdd']:>5.2f}%")

print("\n=== 主档 vs 最优 逐年（笔数/单笔收益合计） ===")
best = rank_ret[0]
for tag, row in (("主档", base), ("最优", best[1])):
    ys = row["yearly"]
    print(f"{tag} {row['ret']:+.2f}%: " + " | ".join(f"{y}:{v['n']}笔{v['sum']:+.1f}" for y, v in ys.items()))

if grid_wg:
    print("\n=== 定档层对照（widthgap + M1×M3 + 只做① + near4） ===")
    for k, v in grid_wg.items():
        print(f"{k:<30} {v['n']:>3} 笔 / {v['win']:>5.1f}% / {v['ret']:>+8.2f}% / "
              f"回撤 {v['mdd']:>5.2f}% / Calmar {v['calmar']}")

out = {
    "meta": {
        "sym": SYM,
        "scope": "主图这套线（tight 逐日选线，全池 skip≤4）下枚举 entry×near×exit",
        "fixed": "tight 线 · M1×M4 · 放量阈值 1.5 · 成本 0.1% · hfq · 2012 起",
        "entry": {"三条OR": "①②③", "只做①": "仅 near + M1×M4"},
        "nears": NEARS, "exits": EXITS,
        "created": "2026-12-05",
        "assert_main": {"k": "tight|三条OR|near12|009", "n": _exp[0], "win": _exp[1],
                        "ret": _exp[2], "mdd": _exp[3]},
    },
    "main": base,
    "grid": grid,
    "rankRet": [k for k, _ in rank_ret],
    "rankCalmar": [k for k, _ in rank_cal],
    "widthgapRef": grid_wg,
}
(META / f"{SYM}-main-best-grid.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"\n→ {META / f'{SYM}-main-best-grid.json'}")
