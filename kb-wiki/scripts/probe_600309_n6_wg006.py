#!/usr/bin/env python3
"""600309 · 页面切档实测：widthgap(τ=0.15) + 006 + near6 + M1×M3。

用户 2026-12-05 指令：现行页面口径（tight · 只做① · near6 · 009a · M1×M3）
换成 widthgap（PL-CHWIDTH-001）与 006（仅近压制 + 死叉M12）。

⚠️ 与 near4·006 档不同：wg15 在该档**不再与 tight 逐笔全等**（45 vs 46 笔），
   所以图面线条必须真画 wg15，不能沿用 tight 全池。

产出 600309-n6-wg006.json：
  meta / target（含 daily 完整逐日序列 + trades + switch + skip_sens）
  compare.current（当前档 near6·009a·tight）
  compare.tight_n6_006（同 near/离场、仅换回 tight）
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
PAIR = (1, 3)
TAU = 0.15
EXIT = "006"

raw = S.load(SYM, "raw")
hfq = S.load(SYM, "hfq")
hq = {b["date"]: b["close"] for b in hfq}
dates = [b["date"] for b in raw]

eps_d = S.daily_endpoints_realhl(raw, 4, B.CONFIRM_D)
candles, _ = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
syn = S.synth_abc_realdate(candles, B.SYN_GAP)
pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
print(f"{SYM} 池 skip≤{B.POOL_MAX_SKIP}: 顶{len(pool['top'])}+底{len(pool['bottom'])} · 交易日 {len(raw)}")

ONLY1 = dict(entry_gold12_vol=False, entry_gold72_vol=False, entry_vol_th=B.ENTRY_VOL_TH)


def build(select, near=NEAR, pair=PAIR, exit_mode=EXIT):
    if select == "tight":
        lines = B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)
    else:
        lines = B.make_lines_widthgap(raw, pool, tau=TAU, shape_force=True, tol=B.LINE_HIT_TOL)
    r = B.simulate(raw, lines, hq, near=near, with_series=True, entry_near_pair=pair,
                   **ONLY1, **B.EXIT_PRESETS[exit_mode])
    r["calmar"] = round(r["ret"] / r["mdd"], 2) if r["mdd"] else None
    r["switch"] = {
        "tight_all": B.count_line_switches(B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL), dates),
        "widthgap_all": B.count_line_switches(lines, dates),
        "tight_last30": B.count_line_switches(B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL),
                                              dates, start=dates[-30]),
        "widthgap_last30": B.count_line_switches(lines, dates, start=dates[-30]),
    }
    r["dates"] = [s["date"] for s in r["daily"]]
    r["nav"] = [s["nav"] for s in r["daily"]]
    return r


def brief(r):
    return {k: r.get(k) for k in ("n", "win", "ret", "mdd", "calmar", "excess", "bench", "expo", "avg_hold")}


print("跑 target: wg15 · 只做① · near6 · 006 · M1×M3 ...")
T = build("wg15")
print("  ", brief(T))
print("跑对照: tight · 只做① · near6 · 006 · M1×M3 ...")
TC = build("tight")
print("  ", brief(TC))
print("跑对照: tight · 只做① · near6 · 009a · M1×M3（= 现行页面档）...")
CUR = build("tight", exit_mode="009a")
print("  ", brief(CUR))

# skip 敏感性（skip 0..6 重建池 + 宽线）
print("跑 skip 敏感性 ...")
skip_sens = {}
for sk in range(0, 7):
    pl = B.build_line_pool(raw, syn, sk)
    ln = B.make_lines_widthgap(raw, pl, tau=TAU, shape_force=True, tol=B.LINE_HIT_TOL)
    r = B.simulate(raw, ln, hq, near=NEAR, entry_near_pair=PAIR, **ONLY1, **B.EXIT_PRESETS[EXIT])
    skip_sens[str(sk)] = {
        "n_cand": len(pl["top"]) + len(pl["bottom"]),
        "n": r["n"], "win": r["win"], "ret": r["ret"], "excess": r["excess"],
        "mdd": r["mdd"], "expo": r["expo"],
    }

out = {
    "meta": {
        "sym": SYM, "created": "2026-12-05",
        "purpose": "页面切档实测：widthgap(τ=0.15) + 006 + near6 + M1×M3",
        "fixed": "全池 skip≤4 · 放量 1.5 · 成本 0.1% · hfq · 2012 起 · realhl/realdate 端点",
        "note": ("wg15 在本档**不与 tight 逐笔全等**（笔数/收益均变）⇒ 图面线条须按 wg15 重画；"
                 "006 的 near 为双重语义：入场「距支撑 0~near」+ 离场「距压制 −near~0」"),
    },
    "target": {
        "select": "wg15", "near": NEAR, "exit": EXIT, "pair": "M1×M3",
        "label": f"只做① · near{NEAR} · {EXIT}（wg15 选线）",
        **brief(T),
        "dates": T["dates"], "nav": T["nav"],
        "trades": T["trades"], "daily": T["daily"],
        "switch": T["switch"], "skip_sens": skip_sens,
        "rule": f"PL-CHWIDTH-001 宽度改善换线 τ={TAU} + 扩张(dW/dt>0)强制换线",
    },
    "compare": {
        "tight_n6_006": brief(TC),
        "current_near6_009a_tight": brief(CUR),
        "page_active_before": {"n": 27, "win": 48.1, "ret": 566.81, "mdd": 32.20, "calmar": 17.60},
    },
}
p = META / "600309-n6-wg006.json"
p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"\n已写入 {p}")

print("\n=== 对照汇总 ===")
for k, v in [("target wg15·n6·006", brief(T)),
             ("tight·n6·006", brief(TC)),
             ("current tight·n6·009a", brief(CUR))]:
    print(f"{k:<24} {v['n']:>3}笔 {v['win']:>5.1f}% {v['ret']:>+9.2f}% mdd {v['mdd']:>6.2f}% Calmar {v['calmar']}")
print("换线次数:", T["switch"])
