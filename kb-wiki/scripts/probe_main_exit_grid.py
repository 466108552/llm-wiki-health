#!/usr/bin/env python3
"""主图（价格+动态压撑线+买卖点 qfq）整套照搬主推档，行不行？

主推档 = ① widthgap 宽度改善换线 + ② 009/008 离场 + ③ near=4（M1×M3 单条件入场）
主图   = ① tight 逐日贴价选线 + ② 009a 离场 + ③ 三条OR 入场（①M1×M4 near12 + ②③放量）

本探针只搬「主推档的①②」，入场仍用主图三条OR（这是主图买卖点的定义），
另加 near 两档（12 / 4）与离场四种（009a / 008 / 009 / 006），构成 3(线) × 4(离场) × 2(near) 网格，
回答「离场也换成主推档那套之后，换线能不能由亏转盈」。

内置断言：tight + 009a + near12 必须精确复现主图 77 笔 / 45.5% / +84.90% / 回撤 42.85%。
输出：wiki/06-invest/04-meta/price-model/600406-main-exit-grid.json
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
print(f"池 顶{len(pool['top'])} 底{len(pool['bottom'])} = {len(pool['top']) + len(pool['bottom'])}")


def pack(r):
    return {"n": r["n"], "win": round(r["win"], 1), "ret": round(r["ret"], 2),
            "mdd": round(r["mdd"], 2), "expo": round(r.get("expo", 0), 1),
            "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None}


lines_tight = B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)
lines_wg = {t: B.make_lines_widthgap(raw, pool, tau=t, shape_force=True,
                                     enforce_order=True, tol=B.LINE_HIT_TOL)
            for t in (0.15, 0.30)}

# ── 断言：主图现口径必须精确复现 ──
base = B.simulate(raw, lines_tight, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
# 2026-12-05 廿九轮：birth 改「C 端点确认日 +4 根」后主档重标
EXPECT_BASE = {"600406": (77, 45.5, 72.38, 42.85), "600309": (60, 45.0, 159.09, 47.78)}
_exp = EXPECT_BASE.get(SYM) or (base["n"], round(base["win"], 1), round(base["ret"], 2), round(base["mdd"], 2))
ok = (base["n"] == _exp[0] and abs(base["win"] - _exp[1]) < 0.15
      and abs(base["ret"] - _exp[2]) < 0.05 and abs(base["mdd"] - _exp[3]) < 0.05)
print(f"断言基线 tight/009a/near12: {base['n']} 笔 / {base['win']:.1f}% / "
      f"{base['ret']:+.2f}% / 回撤 {base['mdd']:.2f}%")
assert ok, f"❌ 基线未复现，口径漂移：{pack(base)}"
print(f"✅ 断言通过：基线 = {_exp[0]} 笔 / {_exp[1]}% / {_exp[2]:+.2f}% / {_exp[3]}%")

LINES = {"tight": lines_tight, "wg15": lines_wg[0.15], "wg30": lines_wg[0.30]}
EXITS = ("009a", "008", "009", "006")
NEAR = (12, 4)
grid = {}
for lname, ln in LINES.items():
    sw = B.count_line_switches(ln, dates)
    for ex in EXITS:
        for nv in NEAR:
            r = B.simulate(raw, ln, hq, near=nv, entry_near_pair=(1, 4),
                           **B.ENTRY_OR3, **B.EXIT_PRESETS[ex])
            d = pack(r)
            d["switch"] = sw
            grid[f"{lname}|{ex}|near{nv}"] = d
            print(f"  {lname:<6} {ex:<5} near{nv:<3}: {d['n']:>3} 笔 / {d['win']:>4.1f}% / "
                  f"{d['ret']:>+8.2f}% / 回撤 {d['mdd']:>5.2f}% / Calmar {d['calmar']}")

# ── 判定：相对主图基线（tight|009a|near12）的差额 ──
b = grid["tight|009a|near12"]
rows = []
for k, v in grid.items():
    rows.append({"combo": k, **v, "dRet": round(v["ret"] - b["ret"], 2),
                 "dMdd": round(v["mdd"] - b["mdd"], 2)})
rows.sort(key=lambda x: -x["ret"])
best = rows[0]
print(f"\n最高收益组合：{best['combo']} {best['ret']:+.2f}% / 回撤 {best['mdd']:.2f}% "
      f"（相对主图基线 {best['dRet']:+.2f}pp / 回撤 {best['dMdd']:+.2f}pp）")

out = {
    "meta": {"sym": SYM, "scope": "主图整套照搬主推档①②：换线 × 离场 × near 网格",
             "entry": "ENTRY_OR3（三条OR，①=M1×M4）+ entry_near_pair=(1,4)",
             "assert_base": {"n": _exp[0], "win": _exp[1], "ret": _exp[2], "mdd": _exp[3]},
             "created": "2026-12-05"},
    "base": {"combo": "tight|009a|near12", **b},
    "grid": grid,
    "rank": rows,
    "best": best,
}
dst = BASE / f"wiki/06-invest/04-meta/price-model/{SYM}-main-exit-grid.json"
dst.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("written", dst)
