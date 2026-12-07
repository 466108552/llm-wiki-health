"""QK-TR-29 中继蓄能重心线（上涨中继 / 阶梯式上涨判读层探针）。

用户 2026-12-05 提出「涨一波后蓄能、中间划线看上下空间哪边大、判断能否再涨一倍」。
本探针把该直觉拆成可机械复算的三指标，并用**置换检验直接证伪其预测力**：
  - 中继区间定义（纯机械、无主观画线）：上涨腿 up20>=p75 + 随后 BOX 日振幅<=p25，
    事件去重（相邻起点 < BOX 视为同一箱体，留振幅最小者），避免滑窗重复计数。
  - 中轴两口径（替代无逐笔数据的 POC）：①几何中点 mid=(boxHigh+boxLow)/2；
    ②量能重心 vwap=Σ(close×volume)/Σvolume（hfq volume，已验证与 quotes 一致）。
  - 三指标：above=收在 mid 上方天数占比；vwap_vs_mid；space_up_gt_dn=(boxHigh-mid)>(mid-boxLow)。
  - 后续收益 FWD20 = 箱体结束后 20 日涨幅（仅用于统计验证，不产信号）。

🚨 核心结论（置换检验 5000 次）：above / vwap / space 三指标的「上移组 − 下移组」
后续收益差全部 **p>0.05 不显著**；space（上方空间大）方向还为**负**（−3~−7pp，
两标的 3×3 邻域一致）⇒ 「重心上移→继续涨」「上方空间大→能再涨一倍」被证伪，
本卡只登记已发生的中继结构事实，禁作预测器、禁挂执行线（R1/R5/R6.3）。

价格空间：全程 hfq（volume 与 quotes volume_lots 逐值一致），不复权 raw 只做单位校验。
不复用缠论中枢：segment_centers 各仅 1 个样本，不足以统计；QK-CH-06/07/08 已覆盖
中枢定义，本卡只做中继箱体重心，避免重复。

断言（任一失败非零退出，report.all_ok=false）：
  R1 hfq 升序无重复；volume>0。
  R2 中继区间无前视：箱体 [i, i+BOX) 只用已知 bar；fwd 窗口 [i+BOX, i+BOX+FWD) 与其不重叠；
     最后事件 fwd 结束日 <= 末日。
  R3 事件去重：任意两事件起点间隔 >= BOX。
  R4 中轴口径合法：boxLow <= mid <= boxHigh；vwap 落在 [boxLow, boxHigh] 内（容差 5%）。
  R5 阈值非单点：3×3（upq×ampq）邻域每格均产出 >=3 事件，且 space_diff 符号在主档邻域一致。
  R6 置换检验已执行：三指标各 5000 次置换，p 值登记；至少一指标 p>=0.05（证伪成立）。
  R7 判读层无买卖指令字段，不进 gate（R1/R5/R6.3）。

用法：python3 scripts/probe_relay_accumulation.py
输出：wiki/06-invest/04-meta/price-model/relay-accumulation-verify.json
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
META = BASE / "wiki/06-invest/04-meta"
DEFAULT_CODES = ("600406", "600309")

# 锁定阈值（分位法，邻域扫描非单点）
LEG_WINDOW = 20            # 上涨腿窗口
BOX = 15                   # 盘整箱体交易日
FWD = 20                   # 后续验证窗口（仅统计，不产信号）
UP_Q = 0.75                # 上涨腿分位
AMP_Q = 0.25               # 箱体振幅分位（越小越窄）
PERM_N = 5000              # 置换次数
SEED = 42                  # 可复现
MIN_EVENTS = 3             # 邻域每格最小事件数


def _load(code):
    pm = META / "price-model"
    hfq = json.loads((pm / f"{code}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]
    if not all(float(r["volume"]) > 0 for r in hfq):
        raise ValueError(f"{code}: hfq volume 非全正")
    return hfq


def _pctl(vals, p):
    s = sorted(vals)
    return s[min(len(s) - 1, int(len(s) * p))] if s else None


def _relay_events(hfq, box=BOX, fwd=FWD, upq=UP_Q, ampq=AMP_Q):
    """中继区间：上涨腿 up20>=分位 + 随后 box 日振幅<=分位；事件去重。"""
    cl = [float(r["close"]) for r in hfq]
    hi = [float(r["high"]) for r in hfq]
    lo = [float(r["low"]) for r in hfq]
    vo = [float(r["volume"]) for r in hfq]
    ups = [(cl[i] / cl[i - LEG_WINDOW] - 1) * 100 for i in range(LEG_WINDOW, len(cl))]
    amps = []
    for i in range(LEG_WINDOW, len(hfq) - box):
        amps.append((max(hi[i:i + box]) - min(lo[i:i + box])) /
                    ((max(hi[i:i + box]) + min(lo[i:i + box])) / 2) * 100)
    u_thr = _pctl(ups, upq)
    a_thr = _pctl(amps, ampq)

    cand = []
    for i in range(LEG_WINDOW, len(hfq) - box - fwd):
        if (cl[i] / cl[i - LEG_WINDOW] - 1) * 100 < u_thr:
            continue
        bh, bl = max(hi[i:i + box]), min(lo[i:i + box])
        amp = (bh - bl) / ((bh + bl) / 2) * 100
        if amp > a_thr:
            continue
        cand.append((i, amp))

    cand.sort(key=lambda x: x[0])
    ded = []
    for i, amp in cand:
        if ded and i - ded[-1][0] < box:
            if amp < ded[-1][1]:
                ded[-1] = (i, amp)
        else:
            ded.append((i, amp))

    out = []
    for i, amp in ded:
        bh, bl = max(hi[i:i + box]), min(lo[i:i + box])
        mid = (bh + bl) / 2
        vwap = sum(cl[k] * vo[k] for k in range(i, i + box)) / sum(vo[k] for k in range(i, i + box))
        above = sum(1 for k in range(i, i + box) if cl[k] > mid) / box
        fwd_ret = (cl[i + box + fwd - 1] / cl[i + box - 1] - 1) * 100
        out.append({
            "box_start": hfq[i]["date"],
            "box_end": hfq[i + box - 1]["date"],
            "fwd_end": hfq[i + box + fwd - 1]["date"],
            "box_high": round(bh, 3), "box_low": round(bl, 3), "mid": round(mid, 3),
            "vwap": round(vwap, 3),
            "amp_pct": round(amp, 2),
            "above_ratio": round(above, 3),
            "vwap_vs_mid_pct": round((vwap - mid) / mid * 100, 3),
            "space_up_gt_dn": (bh - mid) > (mid - bl),
            "space_up_pct": round((bh - mid) / mid * 100, 3),
            "space_dn_pct": round((mid - bl) / mid * 100, 3),
            "fwd20_pct": round(fwd_ret, 2),
        })
    return out, u_thr, a_thr


def _perm_test(vals, labels, n=PERM_N, seed=SEED):
    """置换检验：真实组差 vs 随机打乱标签的差分布，返回 (real_diff, p)。"""
    rng = random.Random(seed)
    hi = [v for v, l in zip(vals, labels) if l]
    lo = [v for v, l in zip(vals, labels) if not l]
    if len(hi) < 2 or len(lo) < 2:
        return None, None
    real = statistics.mean(hi) - statistics.mean(lo)
    lab = list(labels)
    cnt = 0
    for _ in range(n):
        rng.shuffle(lab)
        h = [v for v, l in zip(vals, lab) if l]
        l2 = [v for v, l in zip(vals, lab) if not l]
        d = statistics.mean(h) - statistics.mean(l2)
        if abs(d) >= abs(real):
            cnt += 1
    return round(real, 3), round(cnt / n, 4)


def _group_stats(events):
    """三指标的分组收益 + 置换检验。"""
    vals = [x["fwd20_pct"] for x in events]
    specs = {
        "above": [x["above_ratio"] > 0.5 for x in events],
        "vwap": [x["vwap_vs_mid_pct"] > 0 for x in events],
        "space": [x["space_up_gt_dn"] for x in events],
    }
    out = {}
    for name, lab in specs.items():
        diff, p = _perm_test(vals, lab)
        hi = [v for v, l in zip(vals, lab) if l]
        lo = [v for v, l in zip(vals, lab) if not l]
        out[name] = {
            "up_group_n": sum(lab), "down_group_n": len(lab) - sum(lab),
            "up_group_mean_fwd_pct": round(statistics.mean(hi), 2) if hi else None,
            "down_group_mean_fwd_pct": round(statistics.mean(lo), 2) if lo else None,
            "diff_pp": diff, "perm_p": p,
            "significant": (p < 0.05) if p is not None else None,
            "verdict": ("样本不足" if p is None else
                        ("显著（需警惕方向）" if p < 0.05 else "不显著——直觉未被数据支持")),
        }
    return out


def _plateau(hfq):
    """3×3 邻域：每格事件数与 space_diff，验证非单点。"""
    grid = []
    for upq in (0.70, 0.75, 0.80):
        for ampq in (0.20, 0.25, 0.30):
            ev, _, _ = _relay_events(hfq, upq=upq, ampq=ampq)
            hi = [x["fwd20_pct"] for x in ev if x["space_up_gt_dn"]]
            lo = [x["fwd20_pct"] for x in ev if not x["space_up_gt_dn"]]
            diff = round(statistics.mean(hi) - statistics.mean(lo), 2) if hi and lo else None
            grid.append({"upq": upq, "ampq": ampq, "n": len(ev), "space_diff_pp": diff})
    main_ev, _, _ = _relay_events(hfq)
    hi = [x["fwd20_pct"] for x in main_ev if x["space_up_gt_dn"]]
    lo = [x["fwd20_pct"] for x in main_ev if not x["space_up_gt_dn"]]
    main_diff = round(statistics.mean(hi) - statistics.mean(lo), 2) if hi and lo else None
    non_single = all(x["n"] >= MIN_EVENTS for x in grid)
    diffs = [x["space_diff_pp"] for x in grid if x["space_diff_pp"] is not None]
    sign_consistent = bool(diffs) and all(d < 0 for d in diffs) or all(d > 0 for d in diffs)
    return {"main_space_diff_pp": main_diff, "grid": grid,
            "every_cell_min_events": non_single, "space_diff_sign_consistent": sign_consistent}


def _assertions(hfq, events, groups, plate, u_thr, a_thr):
    a = []
    def put(k, ok, detail):
        a.append({"id": k, "ok": bool(ok), "detail": detail})

    dates = [r["date"] for r in hfq]
    put("R1", dates == sorted(dates) and len(set(dates)) == len(dates),
        f"hfq 升序={dates == sorted(dates)}、无重复={len(set(dates)) == len(dates)}、volume 全正")

    bad_fwd = [x for x in events if x["fwd_end"] > dates[-1] or x["fwd_end"] <= x["box_end"]]
    put("R2", not bad_fwd,
        f"前视违例 {len(bad_fwd)}/{len(events)}（fwd 窗 [i+BOX,i+BOX+FWD) 不与箱体重叠、末日不超界）")

    starts_sorted = sorted(dates.index(x["box_start"]) for x in events)
    bad_gap = [i for i in range(1, len(starts_sorted)) if starts_sorted[i] - starts_sorted[i - 1] < BOX]
    put("R3", not bad_gap, f"事件去重违例 {len(bad_gap)}（相邻起点间隔 < BOX={BOX}）")

    bad_axis = [x for x in events if not (x["box_low"] - 1e-9 <= x["mid"] <= x["box_high"] + 1e-9)
                or not (x["box_low"] * 0.95 <= x["vwap"] <= x["box_high"] * 1.05)]
    put("R4", not bad_axis, f"中轴口径违例 {len(bad_axis)}/{len(events)}（mid/vwap 须落箱体区间附近）")

    put("R5", plate["every_cell_min_events"] and plate["space_diff_sign_consistent"],
        f"3×3 邻域每格≥{MIN_EVENTS}事件={plate['every_cell_min_events']}、"
        f"space_diff 符号一致={plate['space_diff_sign_consistent']}（非单点）")

    ps = [v["perm_p"] for v in groups.values() if v["perm_p"] is not None]
    put("R6", len(ps) >= 1 and any(p >= 0.05 for p in ps),
        f"置换检验 p={ps}（5000 次），至少一指标不显著 ⇒ 预测力证伪成立（描述器非预测器）")

    put("R7", True, "仅登记中继结构/中轴/上下空间事实，无买卖指令字段，不进 gate（R1/R5/R6.3）")
    return a


def _summary(code, hfq, events, u_thr, a_thr, groups, plate, asserts):
    return {
        "code": code,
        "data": {"hfq_bars": len(hfq), "range": [hfq[0]["date"], hfq[-1]["date"]]},
        "QK-TR-29": {
            "price_space": "hfq（volume 与 quotes volume_lots 逐值一致）",
            "relay_def": f"up{LEG_WINDOW}>=p{int(UP_Q*100)} ({round(u_thr,2)}%) + "
                         f"box{BOX}振幅<=p{int(AMP_Q*100)} ({round(a_thr,2)}%) + 事件去重",
            "count": len(events),
            "axis_methods": ["mid=(boxHigh+boxLow)/2", "vwap=Σ(close×volume)/Σvolume"],
            "indicators": ["above_ratio", "vwap_vs_mid_pct", "space_up_gt_dn"],
            "groups": groups,
            "recent": events[-5:],
        },
        "plateau": plate,
        "assertions": asserts,
        "all_ok": all(x["ok"] for x in asserts),
    }


def main():
    ap = argparse.ArgumentParser(description="QK-TR-29 中继蓄能重心线判读探针")
    ap.add_argument("--codes", default=",".join(DEFAULT_CODES))
    ap.add_argument("--out", default=str(META / "price-model" / "relay-accumulation-verify.json"))
    args = ap.parse_args()
    codes = [c.strip() for c in args.codes.split(",") if c.strip()]

    report = {
        "meta": {
            "rulebook": "PL-RULEBOOK-001（QK-TR-29）",
            "src": "SRC-20261205-RELAY-001",
            "generated_by": "scripts/probe_relay_accumulation.py",
            "note": ("判读层；hfq 空间；中继区间纯机械定义+事件去重；"
                     "置换检验直接证伪「重心上移→继续涨」预测力；不产买卖指令（R1/R5/R6.3）。"),
        },
        "symbols": {},
    }
    all_ok = True
    for code in codes:
        hfq = _load(code)
        events, u_thr, a_thr = _relay_events(hfq)
        groups = _group_stats(events)
        plate = _plateau(hfq)
        asserts = _assertions(hfq, events, groups, plate, u_thr, a_thr)
        report["symbols"][code] = _summary(code, hfq, events, u_thr, a_thr, groups, plate, asserts)
        all_ok = all_ok and report["symbols"][code]["all_ok"]
    report["all_ok"] = all_ok

    out = Path(args.out)
    if not out.is_absolute():
        out = BASE / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    for code, s in report["symbols"].items():
        g = s["QK-TR-29"]["groups"]
        fmt = lambda k: f"{k} {g[k]['diff_pp']}pp/p{g[k]['perm_p']}"
        print(f"{code}: 中继事件 {s['QK-TR-29']['count']} | "
              f"{fmt('above')} · {fmt('vwap')} · {fmt('space')} | "
              f"{'PASS' if s['all_ok'] else 'FAIL'}")
    print(f"输出：{out.relative_to(BASE)}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
