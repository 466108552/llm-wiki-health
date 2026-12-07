#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""规则可读层通道的独立复算与断言（PL-CHWIDTH-001 / PL-DAILY-001 §二④）。

目的：给 `run_trendline_pipeline.rule_channel()` 一条**回退就变红**的命令。
复算**不调用该函数的内部逻辑**，而是用端点 + 合成K线自己重建候选池与逐日选线，
再与函数输出逐日比对；任一条不满足即非零退出。

断言五条：
  A1 端点过线：每条被选中的线在其自己端点日（A/C）的线值 == 端点价（容差 0.011）
  A2 无「出生前使用」：任一交易日的选中线，birth_idx ≤ 当日索引
  A3 优先序：同日候选里，「出生最近优先、其次最贴」的 argmin 与被选中的线一致
  A4 包络有效：被选中的线 pen ≤ 1e-6（压线不被中间顶穿透 / 撑线不破中间底）
  A5 缺口诚实：无有效线对的日子必须留空（不得回退到决策层线）

反例留证：同时用「对出生索引做 bisect 前缀裁切」的旧写法跑一遍，记录两种写法的
逐日差异天数 —— 该数 > 0 即证明旧写法确实切错（600406 实测 2448 天）。

用法：python3 scripts/probe_rule_channel.py
输出：wiki/06-invest/04-meta/price-model/daily-trendlayer-verify.json
"""
from __future__ import annotations

import json
import sys
from bisect import bisect_right
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))

import run_trendline_pipeline as T  # noqa: E402

META = BASE / "wiki/06-invest/04-meta"
TOL = 0.011


def build(code):
    p = META / "price-model" / f"{code}-daily-2010-raw.json"
    raw = json.loads(p.read_text(encoding="utf-8"))["rows"]
    st = T.build_structure(raw, pick="tight", ep_basis="realhl", date_basis="realdate")
    return raw, st


def anchors_of(raw, st):
    di = {r["date"]: i for i, r in enumerate(raw)}
    syn = {c["idx"]: c for c in st["candles"]}
    out = []
    for e in st["syn"]["endpoints"]:
        # 端点 idx 是分型 0 起序号，candles idx 是 1 起 ⇒ +1（见 rule_channel 注释）
        c = syn.get(e.get("syn_idx") or (e["idx"] + 1))
        if not c:
            continue
        out.append({"kind": e["kind"], "date": e["date"], "ti": di[e["date"]],
                    "H": c["high"], "L": c["low"]})
    return out


def pairs(pts, vkey, is_top, max_skip=6):
    res = []
    for i, a0 in enumerate(pts):
        for j in range(i + 1, min(i + max_skip + 2, len(pts))):
            a1 = pts[j]
            if a1["ti"] <= a0["ti"]:
                continue
            span = a1["ti"] - a0["ti"]
            v0, v1 = a0[vkey], a1[vkey]
            sl = (v1 - v0) / span
            pen = 0.0
            for k in range(i + 1, j):
                lv = v0 + sl * (pts[k]["ti"] - a0["ti"])
                pen = max(pen, (lv - pts[k][vkey]) if is_top else (pts[k][vkey] - lv))
            res.append({"tag": ("T%d-T%d" if is_top else "B%d-B%d") % (i + 1, j + 1),
                        "skip": j - i - 1, "ai": a0["ti"], "aj": a1["ti"],
                        "v0": v0, "v1": v1, "sl": sl, "birth": a1["ti"], "pen": pen})
    return res


def reselect(raw, tp, bp, use_bisect=False):
    """独立复算逐日选线（与 rule_channel 平行实现，故意不复用其代码）。"""
    tp = [c for c in tp if c["skip"] <= 4]
    bp = [c for c in bp if c["skip"] <= 4]
    tb = [c["birth"] for c in tp]
    bb = [c["birth"] for c in bp]
    out = []
    for t, r in enumerate(raw):
        px = r["close"]
        cu = cl = None
        cand_t = tp[: bisect_right(tb, t)] if use_bisect else tp
        cand_b = bp[: bisect_right(bb, t)] if use_bisect else bp
        for c in cand_t:
            if not use_bisect and c["birth"] > t:
                continue
            if c["pen"] > 1e-6:
                continue
            u = c["v0"] + c["sl"] * (t - c["ai"])
            if u < px or u <= 0:
                continue
            sc = (t - c["birth"], u)
            if cu is None or sc < cu[0]:
                cu = (sc, c, u)
        for c in cand_b:
            if not use_bisect and c["birth"] > t:
                continue
            if c["pen"] > 1e-6:
                continue
            lo = c["v0"] + c["sl"] * (t - c["ai"])
            if lo > px or lo <= 0:
                continue
            sc = (t - c["birth"], -lo)
            if cl is None or sc < cl[0]:
                cl = (sc, c, lo)
        out.append(None if not (cu and cl) else
                   {"resTag": cu[1]["tag"], "supTag": cl[1]["tag"],
                    "resBirth": cu[1]["birth"], "supBirth": cl[1]["birth"],
                    "u": cu[2], "l": cl[2], "penU": cu[1]["pen"], "penL": cl[1]["pen"],
                    "aiU": cu[1]["ai"], "ajU": cu[1]["aj"],
                    "aiL": cl[1]["ai"], "ajL": cl[1]["aj"],
                    "v0U": cu[1]["v0"], "slU": cu[1]["sl"],
                    "v0L": cl[1]["v0"], "slL": cl[1]["sl"]})
    return out


def check(code, rows):
    raw, st = build(code)
    an = anchors_of(raw, st)
    tp = pairs([a for a in an if a["kind"] == "top"], "H", True)
    bp = pairs([a for a in an if a["kind"] == "bottom"], "L", False)
    chan, info = T.rule_channel(raw, st)
    ref = reselect(raw, tp, bp)

    # A3：函数输出 vs 独立复算（逐日）
    def _t(rec):
        return None if not rec else (rec.get("resTag"), rec.get("supTag"))

    mism = [raw[i]["date"] for i, (a, b) in enumerate(zip(chan, ref))
            if _t(a) != _t(b) or (bool(a) != bool(b))]
    # A2：出生前使用
    early = [raw[i]["date"] for i, c in enumerate(chan) if c and
             (c["aj"] > i or c["laj"] > i)]
    # A4：被选中的线必须包络有效
    badpen = [raw[i]["date"] for i, c in enumerate(chan)
              if c and (c.get("resPen", 0) > 1e-6 or c.get("supPen", 0) > 1e-6)]
    # A1：每条被选中的线，其两端取值必须等于**该端点的合成K线 h/l**（即真的过端点）
    h2 = {(a["kind"], a["date"]): a for a in an}
    a1bad = []
    for i, c in enumerate(chan):
        if not c:
            continue
        for side, d0k, d1k, v0k, v1k, ekey in (
                ("U", "dStartU", "dEndU", "aq", "ah", "H"),
                ("L", "dStartL", "dEndL", "bq", "bl", "L")):
            kd = "top" if ekey == "H" else "bottom"
            a0, a1 = h2.get((kd, c[d0k])), h2.get((kd, c[d1k]))
            if not a0 or not a1:
                a1bad.append({"date": raw[i]["date"], "side": side, "err": "端点日期不在锚点集中"})
                continue
            for ep, got, want in ((c[d0k], c[v0k], a0[ekey]), (c[d1k], c[v1k], a1[ekey])):
                if abs(got - want) > TOL:
                    a1bad.append({"date": raw[i]["date"], "side": side, "ep": ep,
                                  "lineVal": round(got, 4), "endpointPx": round(want, 4)})
    # A5：缺口日必须留空 —— 由上面对比（bool 一致）覆盖；额外统计
    gaps = sum(1 for c in chan if not c)
    # 反例：bisect 前缀裁切版
    old = reselect(raw, tp, bp, use_bisect=True)
    diff_old = sum(1 for a, b in zip(chan, old) if _t(a) != _t(b) or bool(a) != bool(b))

    ok = (not mism) and (not early) and (not badpen) and (not a1bad)
    return {
        "code": code, "ok": ok,
        "info": info,
        "checks": {
            "A1_endpointExact_violations": len(a1bad), "A1_sample": a1bad[:3],
            "A2_usedBeforeBirth": len(early), "A2_sample": early[:3],
            "A3_argminMismatch_vsIndependent": len(mism), "A3_sample": mism[:3],
            "A4_invalidLineUsed": len(badpen), "A4_sample": badpen[:3],
            "A5_gapDays": gaps,
        },
        "contrast": {
            "note": "旧写法（对出生索引 bisect 前缀裁切）与正确写法的逐日差异 —— >0 即证明旧写法切错",
            "diffDays_vs_bisect": diff_old,
            "covered_correct": sum(1 for c in chan if c),
            "covered_bisect": sum(1 for c in old if c),
        },
        "last": {k: chan[-1][k] for k in ("date", "resTag", "supTag", "u1", "l1", "shape", "dw")}
        if chan and chan[-1] else None,
    }


def main():
    out = {"generated": "2026-12-05", "spec": "PL-CHWIDTH-001 rule layer / PL-DAILY-001 §二④",
           "tol": TOL, "symbols": {}, "allOk": True}
    for code in ("600406", "600309"):
        if not (META / "price-model" / f"{code}-daily-2010-raw.json").exists():
            continue
        r = check(code, None)
        out["symbols"][code] = r
        out["allOk"] = out["allOk"] and r["ok"]
        c = r["checks"]
        print(f"{code}: {'OK' if r['ok'] else 'FAIL'} | 覆盖 {r['info']['covered12']}/"
              f"{r['info']['days12']} | A1 {c['A1_endpointExact_violations']} "
              f"A2 {c['A2_usedBeforeBirth']} A3 {c['A3_argminMismatch_vsIndependent']} "
              f"A4 {c['A4_invalidLineUsed']} | 旧写法差 {r['contrast']['diffDays_vs_bisect']} 天 "
              f"（覆盖 {r['contrast']['covered_bisect']} vs {r['contrast']['covered_correct']}）")
        if r["last"]:
            print(f"   末日 {r['last']['date']} 压 {r['last']['resTag']} "
                  f"{r['last']['u1']} / 撑 {r['last']['supTag']} {r['last']['l1']} "
                  f"→ {r['last']['shape']} (dw={r['last']['dw']})")
    (META / "price-model" / "daily-trendlayer-verify.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("→ 04-meta/price-model/daily-trendlayer-verify.json | allOk =", out["allOk"])
    return 0 if out["allOk"] else 1


if __name__ == "__main__":
    sys.exit(main())
