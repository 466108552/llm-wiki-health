#!/usr/bin/env python3
"""主图「少一些跳线」：按宽度改善门槛给每条跳线记账，只画真正上场过的线。

用户 2026-12-05 四轮：「不是需要变化，只要想少一些跳线」——纯画布，不动 KPI。

做法（与 probe_jump_widthgate 同一套闸门语义，只多记一笔「谁上场」）：
  逐日取 tight 线对（现主图口径）→ 若含 skip≥1 的跳线，比较它与「纯 skip0 线对」的宽度：
    α = (W_skip0 − W_当前) / W_skip0
  ① α ≥ τ  → 跳线准入，当日记该跳线 1 天「上场日」
  ② α < τ  → 退回 skip0 线对，跳线当日 0 分
  然后按「上场日 ≥ MIN_DAYS」筛线 —— 从未显著改善宽度的跳线直接不画。

输出：wiki/06-invest/04-meta/price-model/600406-jump-line-keep.json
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
dates = [b["date"] for b in raw]

eps_d = S.daily_endpoints_realhl(raw, 4, B.CONFIRM_D)
candles, _ = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
syn = S.synth_abc_realdate(candles, B.SYN_GAP)
pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
lines_main = B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)

# ── 逐日记账：每条跳线「上场日」与「被拒日」 ──
used = {}      # tag -> 出现在 tight 线对里的天数
alpha_sum = {} # tag -> 准入当日 α 累计（用于显示平均改善幅度）


def alpha_of(t, L):
    d, c = dates[t], raw[t]["close"]
    adj_t = [(B.pool_px(l, t), l) for l in pool["top"] if l["skip"] == 0
             and l["birth"] <= d and B.pool_px(l, t) > 0 and B.pool_px(l, t) >= c]
    adj_b = [(B.pool_px(l, t), l) for l in pool["bottom"] if l["skip"] == 0
             and l["birth"] <= d and B.pool_px(l, t) > 0 and B.pool_px(l, t) <= c]
    if not adj_t or not adj_b:
        return None
    rp0, _ = min(adj_t, key=lambda x: x[0])
    sp0, _ = max(adj_b, key=lambda x: x[0])
    if rp0 < sp0:
        return None
    w_ref, w_cur = rp0 - sp0, L["rp"] - L["sp"]
    if w_ref <= 0:
        return None
    return (w_ref - w_cur) / w_ref


for t, L in enumerate(lines_main):
    if not L:
        continue
    tags = [L["res"]["tag"], L["sup"]["tag"]]
    for tg in tags:
        used[tg] = used.get(tg, 0) + 1
    if L["res"]["skip"] == 0 and L["sup"]["skip"] == 0:
        continue
    a = alpha_of(t, L)
    if a is None:
        continue
    for tg in tags:
        if tg not in alpha_sum:
            alpha_sum[tg] = []
        alpha_sum[tg].append(a)

TAUS = (0.0, 0.10, 0.15, 0.20, 0.30, 0.50)
MINS = (1, 3, 5, 10, 20)
BY_TAG = {l["tag"]: l for kind in ("top", "bottom") for l in pool[kind]}
jump_tags = sorted([tg for tg in used if tg in BY_TAG and BY_TAG[tg]["skip"] >= 1])
print(f"tight 线对出现过的跳线（skip≥1）{len(jump_tags)} 条")

stats = {}
for tg in jump_tags:
    a = alpha_sum.get(tg, [])
    stats[tg] = {"usedDays": used[tg],
                 "alphaDays": len(a),
                 "alphaAvg": round(sum(a) / len(a), 4) if a else None}

matrix = {}
for tau in TAUS:
    acc = {tg: sum(1 for x in alpha_sum.get(tg, []) if x >= tau) for tg in jump_tags}
    row = {}
    for mn in MINS:
        kept = [tg for tg in jump_tags if acc[tg] >= mn]
        row[f"min{mn}"] = {"kept": len(kept), "tags": kept}
    matrix[f"tau{tau:.2f}"] = row
    print(f"  τ={tau:.0%}: " + " | ".join(f"≥{mn}日→{row[f'min{mn}']['kept']}条" for mn in MINS))

out = {"meta": {"sym": SYM, "scope": "主图跳线按宽度改善门槛精简（纯画布）",
                "jumpTotal": len(jump_tags), "created": "2026-12-05",
                "rule": "逐日 tight 线对含 skip≥1 时，α=(W_skip0−W_当前)/W_skip0 ≥ τ 记 1 上场日；"
                        "上场日 < minDays 的跳线不画"},
       "tau": list(TAUS), "minDays": list(MINS),
       "stats": stats, "matrix": matrix}
dst = BASE / f"wiki/06-invest/04-meta/price-model/{SYM}-jump-line-keep.json"
dst.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("written", dst)
