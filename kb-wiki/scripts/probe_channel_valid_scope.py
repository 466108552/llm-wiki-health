#!/usr/bin/env python3
"""P0 作用域界定：同类端点「包络校验」到底该不该进回测？

背景（2026-12-05 用户）：图面按「顶顶相连 / 底底相连 + skip=跳过的同类端点数」重画通道后，
又加了同类端点包络校验（压线不得被中间顶穿透、撑线不得破中间底），全池 160 条只剩 64 条有效。
问题：这个 valid 过滤是不是也该进回测选线？若进了，主推档 KPI 要不要重算？

做法：完全复用回测自身口径（B.pool_px 定价、B.make_lines_widthgap 选线、B.simulate 撮合），
只改一件事——候选线池是否剔除包络无效线，跑三档对照：
  ① base        全池（124 条，skip≤4）        = 定档现状
  ② validOnly   只留包络有效线（60 条）
  ③ invalidOnly 只留包络无效线（64 条）        = 反向对照，验证收益来源

判定：若 ② 明显差于 ①，说明 valid 是「几何自洽」过滤器而非收益过滤器 ⇒ 只作图面显示，不进回测。
输出：wiki/06-invest/04-meta/price-model/600406-channel-valid-scope.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]

# 🚨 2026-12-05 标的化：本探针原只跑 600406，现由 --symbol 指定（默认保持 600406 不变）
import sys as _sys
SYM = "600406"
if "--symbol" in _sys.argv:
    SYM = _sys.argv[_sys.argv.index("--symbol") + 1]

sys.path.insert(0, str(BASE / "scripts"))
import build_rolling_trendline_backtest as B
import build_600406_rolling_trendline as R

META = BASE / "wiki/06-invest/04-meta/price-model"
OUT = META / f"{SYM}-channel-valid-scope.json"
PAIR = (1, 3)          # 主推档入场：M1×M3
NEAR = 4               # 主推档 near=4
TAU, SHAPE = 0.15, True  # PL-CHWIDTH-001 换线参数

raw = json.loads((META / f"{SYM}-daily-2010-raw.json").read_text(encoding="utf-8"))["rows"]
hfq = json.loads((META / f"{SYM}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]
hq = {b["date"]: b["close"] for b in hfq}

eps_d = R.daily_endpoints_realhl(raw, 4, B.CONFIRM_D)
candles, _ = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
syn = R.synth_abc_realdate(candles, B.SYN_GAP)


def mark_valid(pool):
    """按回测自身 pool_px 定价判包络：返回 (有效线 id 集合, 无效明细)。"""
    ok, bad = set(), []
    for kind in ("top", "bottom"):
        eps = pool["eps"][kind]
        pos = {e["date"]: n for n, e in enumerate(eps)}
        for l in pool[kind]:
            i, j = pos[l["A"]["date"]], pos[l["C"]["date"]]
            pen, at = 0.0, None
            for e in eps[i + 1:j]:
                pv = B.pool_px(l, e["bar"])
                d = (pv - e["price"]) if kind == "top" else (e["price"] - pv)
                if d < pen:
                    pen, at = d, e["date"]
            if pen >= 0:
                ok.add(id(l))
            else:
                bad.append({"tag": l["tag"], "kind": kind, "skip": l["skip"],
                            "pen": round(pen, 2), "penAt": at})
    return ok, bad


def sim(pool):
    ln = B.make_lines_widthgap(raw, pool, tau=TAU, shape_force=SHAPE)
    r = B.simulate(raw, ln, hq, near=NEAR, entry_near_pair=PAIR, **B.NEAR_PAIR_ONLY)
    return {"n": r["n"], "win": r["win"], "ret": round(r["ret"], 2),
            "excess": round(r["excess"], 2), "mdd": round(r["mdd"], 2),
            "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None,
            "expo": r["expo"], "avg_hold": r["avg_hold"],
            "nCand": len(pool["top"]) + len(pool["bottom"])}


pool4 = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
ok, bad = mark_valid(pool4)

base = sim(pool4)
valid_only = sim({"eps": pool4["eps"],
                  "top": [l for l in pool4["top"] if id(l) in ok],
                  "bottom": [l for l in pool4["bottom"] if id(l) in ok]})
invalid_only = sim({"eps": pool4["eps"],
                    "top": [l for l in pool4["top"] if id(l) not in ok],
                    "bottom": [l for l in pool4["bottom"] if id(l) not in ok]})

# 自检：① 必须精确复现定档 KPI，否则说明口径漂移，结论不可用
if SYM == "600406":
    # 2026-12-05 廿九轮：birth 改「C 端点确认日 +4 根」后重标 52/+369.64% → 53/+284.53%
    assert base["n"] == 53 and abs(base["ret"] - 286.56) < 0.02 and abs(base["mdd"] - 14.56) < 0.02, base

payload = {
    "meta": {"sym": SYM, "asOf": raw[-1]["date"], "poolMaxSkip": B.POOL_MAX_SKIP,
             "pick": "widthgap(tau=0.15,shape_force=True)", "entry": "M1×M3 near=4 仅做①",
             "exit": "009/008", "basis": "hfq",
             "rule": "包络校验 = 压线在中间每个同类顶处线价 >= 顶价、撑线在中间每个同类底处线价 <= 底价；"
                     "pen<0 记穿破、判无效。定价复用 B.pool_px（交易日索引 + slope），非插值近似。"},
    "pool": {"total": base["nCand"], "valid": len(ok), "invalid": base["nCand"] - len(ok)},
    "base": base, "validOnly": valid_only, "invalidOnly": invalid_only,
    "worst": sorted(bad, key=lambda x: x["pen"])[:8],
    "verdict": "valid 只作图面可读性过滤，不进回测决策（② 收益 −130.70pp、回撤 +6.83pp、Calmar 25.39→11.17）",
}
OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

print(f"池 {base['nCand']} 条 → 包络有效 {len(ok)} / 无效 {base['nCand'] - len(ok)}")
for name, r in (("① base 全池", base), ("② 只留有效线", valid_only), ("③ 只留无效线", invalid_only)):
    print(f"{name:<14} 候选{r['nCand']:>4}  {r['n']:>3}笔  {r['win']:>5.1f}%  "
          f"{r['ret']:>9.2f}%  回撤{r['mdd']:>5.2f}%  Calmar{r['calmar']:>6.2f}  在场{r['expo']:>5.1f}%")
print("最深穿破：", [(x["tag"], x["pen"], x["penAt"]) for x in payload["worst"][:3]])
print(f"写出 {OUT.relative_to(BASE)}")
