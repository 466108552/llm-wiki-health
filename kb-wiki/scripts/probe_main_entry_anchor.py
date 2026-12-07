#!/usr/bin/env python3
"""按**页面当前档**（main-active.json 的 entry/near/exit）实测「入场锚点悬崖」与集中度。

用户 2026-12-05「切一下：tight · 三条OR · near2 · 009a」后，页面 🎯 卡的
「同 near·exit 下 M1×M3 / M1×M5」对照与「集中度（负笔数 / 剔除最大几笔）」原先读
`600309-m14-n6-009a.json`（那是 near6·只做① 的旧快照）⇒ 数字与当前档不同源。

本探针不改页面，只实测落盘 `{SYM}-entry-anchor.json`：
  1) 当前档（pair = main-active.pair）复现，给 n/win/ret/mdd/calmar
  2) 同 entry × 同 near × 同 exit 下，换入场锚点 M1×M3 / M1×M4 / M1×M5
  3) 当前档集中度：负笔数 + 剔除贡献最大 1/2/3/5/8 笔后的复利收益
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
SYM = sys.argv[sys.argv.index("--symbol") + 1] if "--symbol" in sys.argv else "600309"
ANCHORS = [(1, 3), (1, 4), (1, 5)]


def load():
    raw = json.loads((META / f"{SYM}-daily-2010-raw.json").read_text(encoding="utf-8"))["rows"]
    hfq = json.loads((META / f"{SYM}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]
    hq = {b["date"]: b["close"] for b in hfq}
    eps = S.daily_endpoints_realhl(raw, 4, B.CONFIRM_D)
    candles, _ = B.build_synthetic_candles(raw, eps, 5, 72, B.CONFIRM_D)
    syn = S.synth_abc_realdate(candles, B.SYN_GAP)
    pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
    lines = B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)
    return raw, lines, hq


def sim(raw, lines, hq, near, pair, entry_kw, exit_kw):
    return B.simulate(raw, lines, hq, near=near, with_series=False,
                      entry_near_pair=pair, **entry_kw, **exit_kw)


def concen(trades):
    """剔除贡献最大 k 笔（按单笔收益降序）后，剩余笔按 (1+r) 复利累乘 - 1。"""
    rs = sorted((t["r"] / 100.0 for t in trades), reverse=True)
    out = {}
    for k in (1, 2, 3, 5, 8):
        keep = rs[k:]
        nav = 1.0
        for r in keep:
            nav *= (1 + r)
        out[str(k)] = round((nav - 1) * 100, 2)
    return {"n": len(trades), "neg_count": sum(1 for t in trades if t["r"] < 0), "drop_top": out}


def main():
    act = json.loads((META / f"{SYM}-main-active.json").read_text(encoding="utf-8"))["meta"]
    near, exit_m, pair = act["near"], act["exit"], tuple(
        int(x.strip("M")) for x in act["pair"].split("×"))
    entry_id = act.get("entry_id", "only1")
    # 🚨 三十二轮：局部趋势过滤（gate）必须跟随 —— 否则锚点悬崖/集中度算的是「去掉过滤」的旧档
    gate = act.get("gate")
    entry_kw = (dict(entry_gold12_vol=True, entry_gold72_vol=True, entry_vol_th=B.ENTRY_VOL_TH,
                     entry_gate_pxma=gate)
                if entry_id == "or3" else
                dict(entry_gold12_vol=False, entry_gold72_vol=False))
    exit_kw = B.EXIT_PRESETS[exit_m]
    raw, lines, hq = load()

    anchors = {}
    for a, b in ANCHORS:
        r = sim(raw, lines, hq, near, (a, b), entry_kw, exit_kw)
        anchors[f"M{a}×M{b}"] = {"n": r["n"], "win": r["win"], "ret": r["ret"],
                                 "mdd": r["mdd"], "expo": r["expo"],
                                 "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None,
                                 "is_active": (a, b) == pair}
        print(f"  M{a}×M{b}: {r['n']} 笔 / {r['win']}% / {r['ret']:+.2f}% / 回撤 {r['mdd']:.2f}%")

    cur = sim(raw, lines, hq, near, pair, entry_kw, exit_kw)
    payload = {
        "meta": {"sym": SYM, "created": "2026-12-05", "label": act["label"],
                 "entry_id": entry_id, "near": near, "exit": exit_m,
                 "pair": act["pair"], "gate": gate,
                 "scope": "当前档实测：入场锚点悬崖 + 集中度（含局部趋势过滤 gate）"},
        "active": {"pair": act["pair"], **{k: cur[k] for k in ("n", "win", "ret", "mdd", "expo")}},
        "anchors": anchors,
        "concentration": concen(cur["trades"]),
    }
    (META / f"{SYM}-entry-anchor.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"→ {SYM}-entry-anchor.json  负笔 {payload['concentration']['neg_count']}/{cur['n']}  "
          f"剔除 {payload['concentration']['drop_top']}")


if __name__ == "__main__":
    main()
