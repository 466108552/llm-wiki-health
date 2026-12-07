#!/usr/bin/env python3
"""600309 · 候选档实测：tight · 只做① · near6 · 009a · M1×M4。

用户 2026-12-05 提问：「价格 + 动态压制线/支撑线 + 买卖点（标准日K线前复权 qfq）
是不是换 tight · 只做① · near6 · 009a  27 51.9% +770.75%」

该组数在 1080 组网格里精确对应 `tight|只做①|M1×M4|near6|009a`
（全网格收益第 1 / Calmar 第 1）。⚠️ 是 M1×M4，不是现行 M1×M3。

本探针只做实测与风险量化，不改页面：
  1) 复现该档并给完整 trades / daily
  2) 集中度：剔除贡献最大的 1/2/3/5 笔后重算收益
  3) 分年度贡献
  4) 与现行档 / 廿三轮档 / M1×M3 同参数对照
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
SYM = "600309"
NEAR = 6
ONLY1 = dict(entry_gold12_vol=False, entry_gold72_vol=False, entry_vol_th=B.ENTRY_VOL_TH)

raw = S.load(SYM, "raw")
hfq = S.load(SYM, "hfq")
hq = {b["date"]: b["close"] for b in hfq}

eps_d = S.daily_endpoints_realhl(raw, 4, B.CONFIRM_D)
candles, _ = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
syn = S.synth_abc_realdate(candles, B.SYN_GAP)
pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
print(f"{SYM} 池 skip<={B.POOL_MAX_SKIP}: 顶{len(pool['top'])}+底{len(pool['bottom'])} · 交易日 {len(raw)}")


def build(pair, near=NEAR, exit_mode="009a", lines=None):
    if lines is None:
        lines = B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)
    r = B.simulate(raw, lines, hq, near=near, with_series=True, entry_near_pair=pair,
                   **ONLY1, **B.EXIT_PRESETS[exit_mode])
    r["calmar"] = round(r["ret"] / r["mdd"], 2) if r["mdd"] else None
    r["dates"] = [s["date"] for s in r["daily"]]
    r["nav"] = [s["nav"] for s in r["daily"]]
    return r


def brief(r):
    return {k: r.get(k) for k in ("n", "win", "ret", "mdd", "calmar", "excess", "bench", "expo", "avg_hold")}


print("跑 target: tight · 只做① · near6 · 009a · M1×M4 ...")
T = build((1, 4))
print("  ", brief(T))
C3 = build((1, 3))
print("对照 M1×M3:", brief(C3))

trades = T["trades"]
print(f"\n笔数 {len(trades)}；单笔收益（按 r 排序前 8）：")
for t in sorted(trades, key=lambda x: -x["r"])[:8]:
    print(f"  {t['e']} → {t['x']}  r={t['r']:+.2f}%  持仓{t['d']}日  {t.get('reason','')}")


def compound(rs):
    nav = 1.0
    for r in rs:
        nav *= (1 + r / 100.0)
    return (nav - 1) * 100


allr = [t["r"] for t in trades]
print(f"\n复利校核: {compound(allr):+.2f}% (报告值 {T['ret']:+.2f}%)")

print("\n=== 集中度：剔除贡献最大的 k 笔 ===")
srt = sorted(allr, reverse=True)
for k in (1, 2, 3, 5, 8):
    print(f"  剔最大 {k} 笔 → {compound(srt[k:]):+9.2f}%  （原 {compound(allr):+.2f}%）")
print("  最大 3 笔:", [round(v, 2) for v in srt[:3]])
print("  负收益笔数:", sum(1 for v in allr if v < 0), "/", len(allr))

print("\n=== 分年度贡献（按离场年份）===")
from collections import defaultdict
byy = defaultdict(list)
for t in trades:
    byy[t["x"][:4]].append(t["r"])
for y in sorted(byy):
    rs = byy[y]
    print(f"  {y}: {len(rs):>2}笔  合计复利 {compound(rs):>+9.2f}%  最好 {max(rs):+.1f}%  最差 {min(rs):+.1f}%")

print("\n=== 与现行档 / 廿三轮档 / 同 pair 摆动 对照 ===")
rows = [
    ("候选 tight·n6·009a·M1×M4", T),
    ("廿三轮 tight·n6·009a·M1×M3", C3),
    ("同 near6·009a·M1×M5（网格）", build((1, 5))),
]
for lab, r in rows:
    b = brief(r)
    print(f"{lab:<32} {b['n']:>3}笔 {b['win']:>5.1f}% {b['ret']:>+10.2f}% mdd {b['mdd']:>6.2f}% Calmar {b['calmar']} excess {b['excess']}")

out = {
    "meta": {
        "sym": SYM, "created": "2026-12-05",
        "purpose": "候选档实测 tight·只做①·near6·009a·M1×M4（全网格 ret/Calmar 双料第 1）",
        "fixed": "全池 skip<=4 · 放量 1.5 · 成本 0.1% · hfq · 2012 起 · realhl/realdate 端点 · tight 选线",
        "note": "只做实测与集中度量化，未落页面；near5/6 为双峰平台（770.52/770.75）",
    },
    "target": {
        "select": "tight", "near": NEAR, "exit": "009a", "pair": "M1×M4",
        "label": "只做① · near6 · 009a · M1×M4",
        **brief(T),
        "dates": T["dates"], "nav": T["nav"], "trades": trades, "daily": T["daily"],
        "concentration": {
            "compound_all": round(compound(allr), 2),
            "drop_top": {str(k): round(compound(sorted(allr, reverse=True)[k:]), 2) for k in (1, 2, 3, 5, 8)},
            "top5": [round(v, 2) for v in srt[:5]],
            "neg_count": sum(1 for v in allr if v < 0),
            "win_count": sum(1 for v in allr if v > 0),
        },
        "yearly": {y: {"n": len(rs), "compound": round(compound(rs), 2)} for y, rs in sorted(byy.items())},
    },
    "compare": {
        "m1m3_same_params": brief(C3),
        "m1m5_same_params": brief(build((1, 5))),
        "page_active_wg15_n6_006": {"n": 45, "win": 55.6, "ret": 505.56, "mdd": 42.03, "calmar": 12.03, "excess": -130.67},
        "grid_rank": {"ret": "1/1080", "calmar": "1/1080", "page_active_ret_rank": "236/1080"},
    },
}
p = META / "600309-m14-n6-009a.json"
p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"\n已写入 {p}")
