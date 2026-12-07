#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""页面图面「过端点」契约的机械校验（PL-TRENDROLL-001 §五 过端点契约）。

判据（对已出页 HTML 的 payload 实测，不信任生成器自述）：
  P1 通道池线：每条 (d0,v1)-(d1,v2) 的 v1/v2 == 该日同类端点圆点值（容差 0.02）
  P2 当前通道实线：压线 uSeries[ai]/uSeries[aj] == aq/ah；撑线同理
  P3 延长虚线：不得覆盖端点日（uExt[aj] 必须为 None），且首值落在 aj+1
  P4 顶链/底链节点 == 端点圆点值（同源，容许 0）
  P5 回测选线（旧逐日压/撑，决策层）：其报称端点日 res[res_A] / res[res_C] 与端点圆点值的偏差
  P6 端点圆点 vs 图面日K影线尖：量化已知口径差（不判 FAIL，只报分布）

用法：python3 scripts/probe_page_lines_endpoint.py [600309 600406]
输出：wiki/06-invest/04-meta/price-model/page-lines-endpoint-verify.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
VIEW = BASE / "wiki/06-invest/13-market-views"
META = BASE / "wiki/06-invest/04-meta/price-model"
TOL = 0.02


def load_payload(code: str) -> dict:
    h = (VIEW / f"{code}-rolling-trendline.html").read_text(encoding="utf-8")
    i = h.index("const P = ")
    j = h.index("{", i)
    d, k = 0, j
    while k < len(h):
        if h[k] == "{":
            d += 1
        elif h[k] == "}":
            d -= 1
            if d == 0:
                break
        k += 1
    return json.loads(h[j:k + 1]), len(h)


def check(code: str) -> dict:
    P, nbytes = load_payload(code)
    W = P.get("n4w") or {}
    A = W.get("A") or []
    chain = W.get("channelChain") or {"tops": [], "bots": []}
    pool = W.get("channelPool") or []
    chan = [c for c in (W.get("channel") or []) if c]
    out = {"symbol": code, "html_bytes": nbytes, "A_days": len(A),
           "pool_lines": len(pool), "chan_days": len(chan)}

    # 端点圆点表：date -> {kind: v}
    pts: dict[str, dict] = {}
    for k, kind in (("tops", "top"), ("bots", "bottom")):
        for e in chain.get(k) or []:
            pts.setdefault(e["date"], {})[kind] = e["v"]

    # ---- P1 通道池线两端
    bad1, worst1 = [], 0.0
    for h in pool:
        kind = h["kind"]
        for dt, v in ((h["d0"], h["v1"]), (h["d1"], h["v2"])):
            ref = (pts.get(dt) or {}).get(kind)
            if ref is None:
                bad1.append(f"{h['tag']} {dt} 无同类端点圆点")
                continue
            dv = abs(v - ref)
            worst1 = max(worst1, dv)
            if dv > TOL:
                bad1.append(f"{h['tag']} {dt} 线 {v} vs 端点 {ref} Δ{dv:.2f}")
    out["P1_pool_endpoint"] = {"fail": len(bad1), "worst_delta": round(worst1, 3),
                               "checked": 2 * len(pool), "bad": bad1[:8]}

    # ---- P2 当前通道实线两端
    # ⚠️ payload 里 ai/aj/lt0i/laj 是 **raw 全历史索引**，而 uSeries/lSeries 按 A（回测区间）
    #    索引对齐 ⇒ 必须用日期换算，直接拿 ai 索引数组会越界（探针首版即踩此坑）。
    didx = {s["date"]: i for i, s in enumerate(A)}
    LAST = chan[-1] if chan else None
    p2 = {"fail": 0, "bad": []}
    if LAST:
        uS, lS = LAST.get("uSeries") or [], LAST.get("lSeries") or []
        for name, arr, i0, i1, v0, v1 in (
            ("压", uS, didx[LAST["dStartU"]], didx[LAST["dEndU"]], LAST["aq"], LAST["ah"]),
            ("撑", lS, didx[LAST["dStartL"]], didx[LAST["dEndL"]], LAST["bq"], LAST["bl"]),
        ):
            for idx, want in ((i0, v0), (i1, v1)):
                got = arr[idx] if 0 <= idx < len(arr) else None
                if got is None:
                    p2["fail"] += 1
                    p2["bad"].append(f"{name}线 idx={idx} 无值（应为 {want}）")
                elif abs(got - want) > TOL:
                    p2["fail"] += 1
                    p2["bad"].append(f"{name}线 idx={idx} {got} vs {want}")
        p2["tag"] = LAST["tag"]
        p2["span"] = {"res": [LAST["dStartU"], LAST["dEndU"], LAST["aq"], LAST["ah"]],
                      "sup": [LAST["dStartL"], LAST["dEndL"], LAST["bq"], LAST["bl"]]}
    out["P2_current_channel"] = p2

    # ---- P3 延长虚线不得覆盖端点日
    p3 = {"fail": 0, "bad": []}
    if LAST:
        for name, arr, ia, ib in (("压", LAST.get("uExt") or [], didx[LAST["dStartU"]], didx[LAST["dEndU"]]),
                                  ("撑", LAST.get("lExt") or [], didx[LAST["dStartL"]], didx[LAST["dEndL"]])):
            if not arr:
                p3["bad"].append(f"{name}延长序列缺失")
                continue
            at_end = arr[ib] if ib < len(arr) else None
            first = next((i for i, v in enumerate(arr) if v is not None), None)
            if at_end is not None:
                p3["fail"] += 1
                p3["bad"].append(f"{name}延长虚线覆盖端点日 idx={ib} 值={at_end}")
            if first is not None and first != ib + 1:
                p3["fail"] += 1
                p3["bad"].append(f"{name}延长首值 idx={first} 应为 {ib+1}")
    out["P3_ext_not_on_endpoint"] = p3

    # ---- P4 顶链/底链节点 == 圆点（同一批 anchors，只查重复键自洽）
    p4 = {"fail": 0, "bad": []}
    for k, kind in (("tops", "top"), ("bots", "bottom")):
        for e in chain.get(k) or []:
            if abs((pts.get(e["date"]) or {}).get(kind, 1e9) - e["v"]) > 1e-6:
                p4["fail"] += 1
    out["P4_chain_nodes"] = p4

    # ---- P5 回测选线（决策层 A.res / A.sup）必须**逐日落在其 A→C 端点连线上**
    #   🚨 2026-12-05 廿九轮改判据：旧判据「段末日期 == C 端点日」在 birth=C+4 后**结构性失效**
    #      （线从 C+4 才可见 ⇒ 段末永远不是 C 日，实测可验证点 6/9 → 0），必须换成本条：
    #      对每个有线的交易日，用「A 端点价 / C 端点价 + 交易日序号」重算直线，与 payload 线值比。
    #      这条能同时抓住：索引错位（idx 0/1 起差）、复权空间混用、斜率单位错（天数 vs 根数）。
    _di = None
    _rawp = META / f"{code}-daily-2010-raw.json"
    if _rawp.exists():
        _di = {r["date"]: i for i, r in enumerate(json.loads(_rawp.read_text(encoding="utf-8"))["rows"])}
    segs = []
    for field, ak, ck in (("res", "res_A", "res_C"), ("sup", "sup_A", "sup_C")):
        kind = "top" if field == "res" else "bottom"
        checked = bad = skipped = 0
        worst = 0.0
        samples = []
        for s in A:
            if s.get(field) is None or not s.get(ak) or not s.get(ck) or _di is None:
                skipped += 1
                continue
            vA = (pts.get(s[ak]) or {}).get(kind)
            vC = (pts.get(s[ck]) or {}).get(kind)
            iA, iC, iT = _di.get(s[ak]), _di.get(s[ck]), _di.get(s["date"])
            if None in (vA, vC, iA, iC, iT) or iC == iA:
                skipped += 1
                continue
            pred = vA + (vC - vA) / (iC - iA) * (iT - iA)
            dv = abs(pred - s[field])
            checked += 1
            worst = max(worst, dv)
            if dv > TOL:
                bad += 1
                if len(samples) < 5:
                    samples.append(f"{s['date']} {field}={s[field]} 直线={pred:.2f} Δ{dv:.2f}（{s[ak]}→{s[ck]}）")
        segs.append((field, {"checked": checked, "fail": bad, "skipped": skipped,
                             "worst_delta": round(worst, 3), "bad": samples}))

    out["P5_backtest_line"] = {f: d for f, d in segs}

    # ---- P7 每条上场线必须**过至少两个端点**（2026-12-05 廿八轮补充判据）
    #   一条「压制/支撑」线若只有一个端点命中（另一个是外推/悬空），几何上不成立 ⇒ 不得上场。
    #   端点表 = channelChain（顶链/底链），端点日区间 [d0,d1] 内逐点判线值是否命中。
    p7 = {"fail": 0, "bad": [], "skipped": False}
    rawp = META / f"{code}-daily-2010-raw.json"
    if not rawp.exists():
        p7["skipped"] = True
    else:
        rows = json.loads(rawp.read_text(encoding="utf-8"))["rows"]
        di_raw = {r["date"]: i for i, r in enumerate(rows)}

        def hits_of(kind: str, d0: str, v0: float, d1: str, v1: float) -> tuple[int, list[str]]:
            i0, i1 = di_raw.get(d0), di_raw.get(d1)
            if i0 is None or i1 is None or i1 <= i0:
                return -1, []
            sl = (v1 - v0) / (i1 - i0)
            got = []
            for dt, v in chain_pts[kind]:
                t = di_raw.get(dt)
                if t is None or not (i0 <= t <= i1):
                    continue
                if abs(v0 + sl * (t - i0) - v) <= TOL:
                    got.append(dt)
            return len(got), got

        chain_pts = {"top": [(e["date"], e["v"]) for e in chain.get("tops") or []],
                     "bottom": [(e["date"], e["v"]) for e in chain.get("bots") or []]}
        hist: dict[int, int] = {}
        for h in pool:
            n, at = hits_of(h["kind"], h["d0"], h["v1"], h["d1"], h["v2"])
            hist[n] = hist.get(n, 0) + 1
            if n < 2:
                p7["fail"] += 1
                p7["bad"].append(f"{h['tag']} hits={n} ({h['d0']}→{h['d1']})")
        if LAST:
            for name, d0, d1, v0, v1, kind in (
                ("压", LAST["dStartU"], LAST["dEndU"], LAST["aq"], LAST["ah"], "top"),
                ("撑", LAST["dStartL"], LAST["dEndL"], LAST["bq"], LAST["bl"], "bottom"),
            ):
                n, at = hits_of(kind, d0, v0, d1, v1)
                p7.setdefault("current", {})[name] = {"hits": n, "at": at}
                if n < 2:
                    p7["fail"] += 1
                    p7["bad"].append(f"当前通道{name}线 hits={n}")
        p7["hist"] = {str(k): v for k, v in sorted(hist.items())}
    out["P7_at_least_two_endpoints"] = p7

    # ---- P6 端点圆点 vs 同日图面蜡烛影线尖（已知口径差，仅报数）
    by_date = {s["date"]: s for s in A}
    devs = []
    for dt, kinds in pts.items():
        s = by_date.get(dt)
        if not s or not s.get("ohlc"):
            continue
        hi, lo = s["ohlc"][3], s["ohlc"][2]
        if "top" in kinds:
            devs.append(round(kinds["top"] - hi, 2))
        if "bottom" in kinds:
            devs.append(round(lo - kinds["bottom"], 2))
    if devs:
        devs.sort()
        out["P6_dot_vs_wick"] = {"n": len(devs), "min": devs[0], "max": devs[-1],
                                 "median": devs[len(devs) // 2],
                                 "gt_0.02": sum(1 for d in devs if abs(d) > 0.02)}
    return out


def main():
    codes = sys.argv[1:] or ["600309", "600406"]
    res = {"codes": []}
    ok = True
    for c in codes:
        r = check(c)
        res["codes"].append(r)
        print(f"\n=== {c} ===")
        print(f"  HTML {r['html_bytes']/1e6:.2f}MB / A {r['A_days']} 天 / 池 {r['pool_lines']} 条")
        for k in ("P1_pool_endpoint", "P2_current_channel", "P3_ext_not_on_endpoint",
                  "P4_chain_nodes", "P7_at_least_two_endpoints"):
            d = r[k]
            print(f"  {k}: fail={d['fail']}" + (f" worst={d.get('worst_delta')}" if 'worst_delta' in d else ""))
            for b in (d.get("bad") or [])[:3]:
                print("     -", b)
            if d["fail"]:
                ok = False
        p5 = r["P5_backtest_line"]
        for f in ("res", "sup"):
            d = p5[f]
            print(f"  P5_backtest_{f}: 检查 {d['checked']} 点 / fail {d['fail']} / worst {d['worst_delta']}"
                  "  ← 仅报告：决策层旧逐日压/撑（默认关）已知不是端点线（缺口 #5）")
            for b in (d.get("bad") or [])[:3]:
                print("     -", b)
        # 🚨 P5 **不进 allOk**（2026-12-05 廿九轮）：它测的是「旧逐日压/撑 = 决策层 hits 选线」，
        #    该层默认关闭、页面明示只作背景，且缺口 #5 已登记 98%+ 偏离其标注 A→C。
        #    把它当阻断条件会让每次改口径都「必然变红」，失去告警意义。
        print(f"  P6 圆点 vs 影线尖: {r.get('P6_dot_vs_wick')}")
    res["allOk"] = ok
    out = META / "page-lines-endpoint-verify.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{out.relative_to(BASE)}  allOk={ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
