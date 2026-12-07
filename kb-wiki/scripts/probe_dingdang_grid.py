#!/usr/bin/env python3
"""定档层全景网格：选线 × 入场对 × 入场模式 × near × 离场，找「主推档」在 600309 上的真实位置。

背景（2026-12-05 十七轮）：
  用户：「600309-rolling-trendline 重新分析，先最优组合。主推档：PL-CHWIDTH-001 宽度改善换线
        + 009/008 离场（定档 M1×M3 near=4）」
  600406 那边主推档是 **另一套系统**（widthgap 换线 + M1×M3 + near4 + 009/008 = 52 笔 / +369.64%），
  与主图自身档（tight + M1×M4 + nearN）不可混读。600309 升级 P1 后必须重标这一套，
  并且要回答「它到底是不是最优」。

固定（一个字不动）：
  全池 skip≤4 · ②③ 放量阈值 1.5 · 成本 0.1% · hfq 收益 · 起点 2012-01-01 · 端点=realhl/realdate

枚举：
  选线  tight / widthgap(τ=0.10 / 0.15 / 0.20 / 0.30，shape_force=True)
  入场对 (M1×M3) / (M1×M4) / (M1×M5)
  入场模式 三条OR(①②③) / 只做①(仅 near + Mnear)
  near  2,3,4,5,6,8,10,12,15
  exit  006 / 008 / 009 / 009a
  = 5 × 3 × 2 × 9 × 4 = 1080 组

断言：
  600406：widthgap15|只做①|M1×M3|near4|009 → 52 笔 / 55.8% / +369.64% / 14.56%（与原定档逐位一致）
  600309：widthgap15|只做①|M1×M3|near4|009 → 37 笔 / 54.1% / +234.32% / 38.82%（P1 重标）
输出：wiki/06-invest/04-meta/price-model/{sym}-dingdang-grid.json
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

SYM = "600406"
if "--symbol" in sys.argv:
    SYM = sys.argv[sys.argv.index("--symbol") + 1]

raw = S.load(SYM, "raw")
hfq = S.load(SYM, "hfq")
hq = {b["date"]: b["close"] for b in hfq}
dates = [b["date"] for b in raw]

eps_d = S.daily_endpoints_realhl(raw, 4, B.CONFIRM_D)
candles, _ = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
syn = S.synth_abc_realdate(candles, B.SYN_GAP)
pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
print(f"{SYM} 池 skip≤{B.POOL_MAX_SKIP}: 顶{len(pool['top'])}+底{len(pool['bottom'])} · 交易日 {len(raw)}")

LINES = {"tight": B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)}
for tau in (0.10, 0.15, 0.20, 0.30):
    LINES[f"wg{int(tau * 100)}"] = B.make_lines_widthgap(
        raw, pool, tau=tau, shape_force=True, tol=B.LINE_HIT_TOL)

PAIRS = {(1, 3): "M1×M3", (1, 4): "M1×M4", (1, 5): "M1×M5"}
MODES = {
    "三条OR": dict(**B.ENTRY_OR3),
    "只做①": dict(entry_gold12_vol=False, entry_gold72_vol=False, entry_vol_th=B.ENTRY_VOL_TH),
}
NEARS = [2, 3, 4, 5, 6, 8, 10, 12, 15]
# 🚨 2026-12-05：补入 "007"（002273 定档用它；原枚举缺该档 ⇒ verify 的 G3 查表为空、
#    误报「净值末值」不通过）。对 309/406 只是多枚举一档，不影响既有断言（它们查 009 档）。
EXITS = ["006", "007", "008", "009", "009a"]


def run(lines, pair, mode, near, ex):
    r = B.simulate(raw, lines, hq, near=near, entry_near_pair=pair,
                   **MODES[mode], **B.EXIT_PRESETS[ex])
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
        "expo": round(r.get("expo", 0), 1), "hold": round(r.get("avg_hold", 0), 1),
        "yearly": {k: {"n": v["n"], "sum": round(v["sum"], 1)} for k, v in sorted(yr.items())},
    }


grid = {}
for ln, lines in LINES.items():
    for pair, plab in PAIRS.items():
        for mode in MODES:
            for nr in NEARS:
                for ex in EXITS:
                    k = f"{ln}|{mode}|{plab}|near{nr}|{ex}"
                    grid[k] = run(lines, pair, mode, nr, ex)

# 🚨 2026-12-06 四十三轮：`DING` 原先**全局硬编码** "wg15|只做①|M1×M3|near4|009"。
#    600369（页面档 只做①·near2·006）一跑就在 `rank_cal.index(DING)` 抛
#    `ValueError: 'wg15|只做①|M1×M3|near4|009' is not in list` ⇒ 新标的产不出网格 ⇒ verify 缺表报 FileNotFound。
#    改为**按标的注册**「PL-CHWIDTH-001 对照档」；未注册的标的（369 / 两指数）跳过该节，不崩、不假报。
DING = {
    "600406": "wg15|只做①|M1×M3|near4|009",
    "600309": "wg15|只做①|M1×M3|near4|009",
}.get(SYM)
# 2026-12-05 廿九轮：birth 改「C 端点确认日 +4 根」后全表重标（去前视）
EXPECT = {
    "600406": {"main": (77, 45.5, 72.38, 42.85), "ding": (53, 54.7, 286.56, 14.56)},
    "600309": {"main": (60, 45.0, 159.09, 47.78), "ding": (35, 51.4, 104.08, 38.82)},
}
exp = EXPECT.get(SYM)
ding = grid.get(DING) if DING else None
if ding is None:
    print(f"\n【PL-CHWIDTH-001 对照档】⚠ 本标的未注册对照档（或该键不在本网格维度内）⇒ 跳过该节，"
          f"只产全景网格。页面档请看 {SYM}-main-active.json")
else:
    print(f"\n【主推档 PL-CHWIDTH-001】{DING} → {ding['n']} 笔 / {ding['win']}% / "
          f"{ding['ret']:+.2f}% / 回撤 {ding['mdd']}% / Calmar {ding['calmar']}")
if exp and ding is not None:
    e = exp["ding"]
    ok = (e[0] is None) or (ding["n"] == e[0] and abs(ding["ret"] - e[2]) < 0.05 and abs(ding["mdd"] - e[3]) < 0.05)
    if e[0] is None:
        print(f"⚠️ 未登记锚点（新口径首跑）：{ding['n']} 笔 / {ding['ret']:+.2f}% / 回撤 {ding['mdd']}%")
    else:
        print(("✅" if ok else "❌") + f" 断言：主推档应为 {e[0]} 笔 / {e[2]:+.2f}% / 回撤 {e[3]}%")
        assert ok, f"主推档未复现：{ding}"

# 主图自身主档（tight 三条OR M1×M4 near12 009）用于对照
mk = "tight|三条OR|M1×M4|near12|009"
_act = META / f"{SYM}-main-active.json"
page = json.loads(_act.read_text(encoding="utf-8")) if _act.exists() else None

rank_ret = sorted(grid.items(), key=lambda kv: -kv[1]["ret"])
rank_cal = sorted([kv for kv in grid.items() if kv[1]["calmar"] and kv[1]["ret"] > 0],
                  key=lambda kv: -kv[1]["calmar"])

print("\n=== 收益 TOP 12 ===")
for k, v in rank_ret[:12]:
    print(f"{k:<36} {v['n']:>3} 笔 / {v['win']:>5.1f}% / {v['ret']:>+8.2f}% / 回撤 {v['mdd']:>5.2f}% / Calmar {v['calmar']}")
print("\n=== Calmar TOP 12 ===")
for k, v in rank_cal[:12]:
    print(f"{k:<36} Calmar {v['calmar']:>6} ｜ {v['n']:>3} 笔 / {v['win']:>5.1f}% / {v['ret']:>+8.2f}% / 回撤 {v['mdd']:>5.2f}%")

# 主推档 vs 最优：逐笔差异规模
best_k, best_v = rank_ret[0]
if ding is not None:
    print(f"\n主推档排名（收益）：{rank_ret.index((DING, ding)) + 1}/{len(grid)}")
    print(f"主推档排名（Calmar）：{[k for k, _ in rank_cal].index(DING) + 1}/{len(rank_cal)}")
    print(f"最优档 {best_k} 比主推档收益 {best_v['ret'] - ding['ret']:+.2f}pp、回撤 {best_v['mdd'] - ding['mdd']:+.2f}pp")
else:
    print(f"\n最优档 {best_k}：{best_v['n']} 笔 / {best_v['win']}% / {best_v['ret']:+.2f}% / 回撤 {best_v['mdd']}%")

# widthgap 相对 tight 的空操作检验（同 entry/pair/near/exit）
wg_vs_tight = {}
for pair, plab in PAIRS.items():
    for mode in MODES:
        for nr in NEARS:
            for ex in EXITS:
                a = grid[f"tight|{mode}|{plab}|near{nr}|{ex}"]
                b = grid[f"wg15|{mode}|{plab}|near{nr}|{ex}"]
                k = f"{mode}|{plab}|near{nr}|{ex}"
                wg_vs_tight[k] = {
                    "ret_tight": a["ret"], "ret_wg": b["ret"], "d_ret": round(b["ret"] - a["ret"], 2),
                    "mdd_tight": a["mdd"], "mdd_wg": b["mdd"], "d_mdd": round(b["mdd"] - a["mdd"], 2),
                    "n_tight": a["n"], "n_wg": b["n"], "identical": a == b,
                }
n_same = sum(1 for v in wg_vs_tight.values() if v["identical"])
print(f"\n=== widthgap(τ15) vs tight：{n_same}/{len(wg_vs_tight)} 组逐位全等 ===")
diff_rows = sorted([(k, v) for k, v in wg_vs_tight.items() if not v["identical"]],
                   key=lambda kv: -abs(kv[1]["d_ret"]))[:10]
for k, v in diff_rows:
    print(f"  {k:<34} 收益 {v['d_ret']:>+8.2f}pp / 回撤 {v['d_mdd']:>+6.2f}pp / 笔 {v['n_tight']}→{v['n_wg']}")

out = {
    "meta": {
        "sym": SYM, "created": "2026-12-05",
        "scope": "定档层全景：选线 × 入场对 × 入场模式 × near × 离场",
        "fixed": "全池 skip≤4 · 放量 1.5 · 成本 0.1% · hfq · 2012 起 · realhl/realdate 端点",
        "lines": {k: (f"widthgap τ0.{k[2:]} + 扩张强制" if k.startswith("wg") else "逐日 tight 最贴") for k in LINES},
        "pairs": {v: list(k) for k, v in PAIRS.items()},
        "modes": {"三条OR": "①②③", "只做①": "仅 near(条件①)"},
        "nears": NEARS, "exits": EXITS, "grid_n": len(grid),
        "ding_key": DING,
        "assert_main": exp["main"] if exp else None,
        "assert_ding": exp["ding"] if exp else None,
    },
    "ding": ding,
    "main_ref": grid[mk],
    "page_active": page,
    "grid": grid,
    "rankRet": [k for k, _ in rank_ret],
    "rankCalmar": [k for k, _ in rank_cal],
    "widthgap_vs_tight": wg_vs_tight,
    "widthgap_same_n": n_same,
}
p = META / f"{SYM}-dingdang-grid.json"
p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"\n→ {p}")
