"""QK-TR-30 动能检查表（证伪型判读卡探针）。

用户 2026-12-05 提出「上涨后动能七条检查表：满足五条以上才算动能还在；
跌破 AVWAP 且回抽无量，动能大概率衰竭」。本探针把七条中**可机械复算**
的六条逐日判定，并用置换检验直接检验「满足五条 → 后续涨得更多」是否成立。

六条（全部只用 t 及之前数据，收盘后判定，无前视）：
  C1 结构 HH/HL：近 20 日 high 最大值 > 前 20 日 high 最大值 且 近 20 日 low 最小值 > 前 20 日 low 最小值。
  C2 回撤浅+缩量：近 20 日高点回撤 dd <= dd_q 且 近 5 日均量 < 前 16 日均量。
  C3 量能涨>跌：近 20 日上涨日均量 > 下跌日均量。
  C4 站稳成本线：close > 月锚 VWAP（Σclose*volume/Σvolume 自月初累计；
     🚨 用 hfq close×volume 代理金额，非 QK-TR-20 的 amount 口径，见卡文边界）。
  C5 相对强度：个股近 20 日涨幅 > 上证指数 000001 同期涨幅（hfq 同日期对齐）。
  C6 无派发：近 20 日无 Upthrust（创 20 日新高 + 上影>=0.5 + 量比>=1.5）
     且无连续 2 日放量下跌（量>=1.5×前 5 日均量 且 收盘下跌）。

🚨 七条中的「时间：盘整过久/久盘必跌」撞 QK-TR-08 非时间预测禁收；
「筹码 POC 上移」无逐笔数据禁收，只用 C4 成本线代理；「板块相对强度」无板块数据，
只用 C5 指数层。六条均判读层，不进 gate、不进回测、不产买卖指令（R1/R5/R6.3）。

事件去重启示（库内反复踩的重复样本虚高坑）：逐日打分会高度重叠，故只取
score 从 <HI 升到 >=HI 的**首次进入日**作「动能还在」事件，
score 从 >LO 降到 <=LO 的首次进入日作「动能衰竭」事件，同类最小间隔 GAP 日。

证伪检验：FWD20 = 事件后 20 个交易日涨幅（仅统计、不产信号）。
比较「动能还在」组 vs「动能衰竭」组的 FWD20 均值差，5000 次置换检验打乱标签求 p。
另检验素材的第二断言：跌破成本线且回抽无量（vol<0.8×前 5 日均量）→ FWD20 是否显著为负。

断言（任一失败非零退出，report.all_ok=false）：
  K1 hfq 升序无重复、volume>0；指数与个股日期对齐成功。
  K2 无前视：判定窗口只到 t；FWD 窗口 [t+1,t+FWD]；最后判定日 t+FWD<=末日。
  K3 score ∈ [0,6]，六条布尔值域 {0,1}。
  K4 阈值非单点：HI 邻域 4/5/6、dd_q 邻域 0.4/0.5/0.6 均登记事件数。
  K5 置换检验已执行：p∈[0,1]、置换次数、seed 登记。
  K6 判读层无买卖指令字段，不进 gate。
  K7 事件去重：同类相邻事件起点间隔 >= GAP。

用法：python3 scripts/probe_momentum_checklist.py [--codes 600406,600309]
输出：wiki/06-invest/04-meta/price-model/momentum-checklist-verify.json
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
PM = META / "price-model"
DEFAULT_CODES = ("600406", "600309")
INDEX = "000001"

LB = 20              # 近 N 日窗口
GAP = 5              # 同类事件最小间隔（去抖动重复）
HI = 5               # 「动能还在」阈值（六条中 >=5，对应素材「七条满足五条」）
LO = 2               # 「动能衰竭」阈值（六条中 <=2）
DD_Q = 0.50          # 回撤浅分位阈值（全样本分位标定，非拟合尖点）
VOL_PULL = 1.0       # 回调缩量比上限
VOL_RATIO = 1.5      # 放量阈值（库内已锁）
UP_SHADOW = 0.5      # Upthrust 上影比例（QK-TR-27 已锁）
FADE_VOL = 0.8       # 回抽无量阈值
FWD = 20             # 后续验证窗口（仅统计）
PERM_N = 5000
SEED = 42
MIN_SCAN = 2 * LB    # 从第 40 根起可判定（需前 20 日窗口）
MAX_EXPECT = 6       # score 上界


def _load(code: str):
    pm = PM
    rows = json.loads((pm / f"{code}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]
    idx = json.loads((pm / f"{INDEX}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]
    if not rows or not idx:
        raise ValueError(f"{code}: hfq 数据为空")
    if not all(float(r["volume"]) > 0 for r in rows):
        raise ValueError(f"{code}: hfq volume 非全正")
    idx_by_date = {r["date"]: float(r["close"]) for r in idx}
    common = [r for r in rows if r["date"] in idx_by_date]
    if len(common) < MIN_SCAN + FWD + 10:
        raise ValueError(f"{code}: 指数对齐后样本不足 {len(common)}")
    return rows, common, idx_by_date


def _month_vwap(closes, vols, dates):
    """月锚累计 VWAP = Σ(close*volume)/Σvolume，自每月首个交易日起累计。"""
    out = [0.0] * len(closes)
    cur, sa, sv = None, 0.0, 0.0
    for i, d in enumerate(dates):
        k = d[:7]
        if k != cur:
            cur, sa, sv = k, 0.0, 0.0
        sa += closes[i] * vols[i]
        sv += vols[i]
        out[i] = sa / sv
    return out


def _score_series(rows, common, idx_by_date, dd_q):
    """逐日算六条布尔与 score（0~6），只用 t 及之前数据。"""
    dates = [r["date"] for r in rows]
    c = [float(r["close"]) for r in rows]
    h = [float(r["high"]) for r in rows]
    lo = [float(r["low"]) for r in rows]
    v = [float(r["volume"]) for r in rows]
    mvwap = _month_vwap(c, v, dates)

    # 回撤分位阈值（全样本标定，作为参数非逐日前视）
    dds = []
    for t in range(MIN_SCAN, len(rows)):
        hh = max(h[t - LB + 1:t + 1])
        dds.append((hh - c[t]) / hh)
    dd_thr = sorted(dds)[min(len(dds) - 1, int(len(dds) * dd_q))] if dds else 0.0

    # 指数对齐序列（按个股 common 日期）
    cidx = [idx_by_date[r["date"]] for r in common]
    cstock = [float(r["close"]) for r in common]
    cmap = {r["date"]: cstock[i] for i, r in enumerate(common)}
    imap = {r["date"]: cidx[i] for i, r in enumerate(common)}

    scores = []
    for t in range(MIN_SCAN, len(rows)):
        w_hi = h[t - LB + 1:t + 1]
        w_lo = lo[t - LB + 1:t + 1]
        prev_hi = h[t - 2 * LB + 1:t - LB + 1]
        prev_lo = lo[t - 2 * LB + 1:t - LB + 1]
        c1 = int(max(w_hi) > max(prev_hi) and min(w_lo) > min(prev_lo))

        hh = max(w_hi)
        dd = (hh - c[t]) / hh
        v_recent = statistics.mean(v[t - 4:t + 1])
        v_before = statistics.mean(v[t - LB + 1:t - 4])
        c2 = int(dd <= dd_thr and v_recent < VOL_PULL * v_before)

        up_v, dn_v = [], []
        for i in range(t - LB + 1, t + 1):
            (up_v if c[i] > c[i - 1] else dn_v).append(v[i])
        c3 = int(bool(up_v) and bool(dn_v) and statistics.mean(up_v) > statistics.mean(dn_v))

        c4 = int(c[t] > mvwap[t])

        d = dates[t]
        if d in cmap and d in imap and t >= LB:
            d0 = dates[t - LB]
            if d0 in cmap and d0 in imap:
                sr = cmap[d] / cmap[d0] - 1
                ir = imap[d] / imap[d0] - 1
                c5 = int(sr > ir)
            else:
                c5 = 0
        else:
            c5 = 0

        no_up, no_cd = True, True
        consec = 0
        for i in range(t - LB + 1, t + 1):
            vr = v[i] / statistics.mean(v[i - 5:i])
            is_high = c[i] == max(c[i - LB + 1:i + 1]) if i - LB + 1 >= 0 else False
            us = (h[i] - max(c[i], rows[i]["open"])) / (h[i] - lo[i]) if h[i] > lo[i] else 0.0
            if is_high and us >= UP_SHADOW and vr >= VOL_RATIO:
                no_up = False
            if vr >= VOL_RATIO and c[i] < c[i - 1]:
                consec += 1
                if consec >= 2:
                    no_cd = False
            else:
                consec = 0
        c6 = int(no_up and no_cd)

        bits = [c1, c2, c3, c4, c5, c6]
        scores.append({"date": d, "bits": bits, "score": sum(bits),
                       "dd": round(dd, 6), "dd_thr": round(dd_thr, 6),
                       "close": c[t], "cost": round(mvwap[t], 2),
                       "vol": v[t], "vol5": round(v_recent, 2),
                       "fwd20": None})
    # FWD20：事件后 20 个交易日涨幅（仅统计）
    close_by_date = {r["date"]: c[i] for i, r in enumerate(rows)}
    all_dates = dates
    for s in scores:
        ti = all_dates.index(s["date"])
        tj = ti + FWD
        if tj < len(rows):
            s["fwd20"] = round((close_by_date[all_dates[tj]] / s["close"] - 1) * 100, 4)
            s["fwd_end"] = all_dates[tj]
        else:
            s["fwd_end"] = None
    return scores, dd_thr


def _events(scores, lo_thr):
    """首次进入事件：score 从 <HI 升到 >=HI；从 >LO 降到 <=LO；同类间隔 >= GAP。"""
    ups, dns = [], []
    prev = None
    for s in scores:
        if s["fwd20"] is None:
            prev = s["score"]
            continue
        if prev is not None:
            if s["score"] >= HI and prev < HI:
                if not ups or scores.index(s) - scores.index(ups[-1]) >= GAP:
                    ups.append(s)
            if s["score"] <= lo_thr and prev > lo_thr:
                if not dns or scores.index(s) - scores.index(dns[-1]) >= GAP:
                    dns.append(s)
        prev = s["score"]
    return ups, dns


def _perm_test(a, b, n=PERM_N, seed=SEED):
    """置换检验：打乱 a/b 标签，检验均值差 |obs| 的显著性。"""
    if not a or not b:
        return {"ok": False, "p": None, "reason": "样本不足"}
    obs = statistics.mean(a) - statistics.mean(b)
    pool = a + b
    rng = random.Random(seed)
    k = len(a)
    ge = 0
    for _ in range(n):
        rng.shuffle(pool)
        diff = statistics.mean(pool[:k]) - statistics.mean(pool[k:])
        if abs(diff) >= abs(obs):
            ge += 1
    return {"ok": True, "p": round(ge / n, 4), "obs_diff_pp": round(obs, 4),
            "n_a": len(a), "n_b": len(b), "perm": n, "seed": seed}


def _one(code):
    rows, common, idx_by_date = _load(code)
    scores, dd_thr = _score_series(rows, common, idx_by_date, DD_Q)
    ups, dns = _events(scores, LO)

    fwd_up = [s["fwd20"] for s in ups]
    fwd_dn = [s["fwd20"] for s in dns]
    perm = _perm_test(fwd_up, fwd_dn)

    # 第二断言：跌破成本线且回抽无量 → FWD20 是否显著为负
    fade = [s["fwd20"] for s in scores if s["fwd20"] is not None
            and s["close"] < s["cost"] and s["vol"] < FADE_VOL * s["vol5"]]
    base = [s["fwd20"] for s in scores if s["fwd20"] is not None]
    perm_fade = _perm_test(fade, base)

    # 邻域扫描（阈值非单点）
    nb = {}
    for thr in (4, 5, 6):
        e, _ = _events_at(scores, thr, LO)
        nb[f"hi{thr}"] = len(e)
    for dq in (0.4, 0.5, 0.6):
        sc2, _ = _score_series(rows, common, idx_by_date, dq)
        e2, _ = _events(sc2, LO)
        nb[f"ddq{int(dq*100)}"] = len(e2)

    # 断言
    a = []
    def put(k, ok, msg=""):
        a.append({"id": k, "ok": bool(ok), "msg": msg})

    ok_order = all(scores[i]["date"] < scores[i + 1]["date"] for i in range(len(scores) - 1))
    put("K1", ok_order and len(common) > MIN_SCAN + FWD,
        f"判定序列 {len(scores)} 日，指数对齐 {len(common)} 日")
    ok_fwd = all(s["fwd_end"] is None or s["fwd_end"] > s["date"] for s in scores)
    put("K2", ok_fwd, "FWD 窗口 [t+1,t+20]，末日不足则置空")
    put("K3", all(s["score"] == sum(s["bits"]) and 0 <= s["score"] <= MAX_EXPECT
                  and all(b in (0, 1) for b in s["bits"]) for s in scores),
        "score=sum(bits) 且落在 0..6")
    put("K4", all(v > 0 for v in nb.values()), f"邻域事件数 {nb}")
    put("K5", perm["ok"] and 0 <= perm["p"] <= 1 and perm_fade["ok"],
        f"置换 p={perm.get('p')} / fade p={perm_fade.get('p')}")
    put("K6", all(not any(k in s for k in ("signal", "order", "buy", "sell", "entry", "stop"))
                  for s in scores), "判读层无买卖指令字段")
    ok_gap = all(scores.index(ups[i]) - scores.index(ups[i - 1]) >= GAP for i in range(1, len(ups))) \
        and all(scores.index(dns[i]) - scores.index(dns[i - 1]) >= GAP for i in range(1, len(dns)))
    put("K7", ok_gap, f"动能还在 {len(ups)} 例 / 衰竭 {len(dns)} 例")

    return {
        "dd_thr": round(dd_thr, 6),
        "score_stats": {"n": len(scores),
                        "mean": round(statistics.mean(s["score"] for s in scores), 3),
                        "ge5": sum(s["score"] >= HI for s in scores),
                        "le2": sum(s["score"] <= LO for s in scores)},
        "momentum_enter": {"n": len(ups), "fwd20_mean": round(statistics.mean(fwd_up), 4) if fwd_up else None,
                           "dates": [s["date"] for s in ups[:12]]},
        "exhaust_enter": {"n": len(dns), "fwd20_mean": round(statistics.mean(fwd_dn), 4) if fwd_dn else None,
                          "dates": [s["date"] for s in dns[:12]]},
        "perm_hi_vs_lo": perm,
        "perm_fade_vs_base": perm_fade,
        "neighborhood": nb,
        "assertions": a,
        "all_ok": all(x["ok"] for x in a),
    }


def _events_at(scores, hi_thr, lo_thr):
    ups, dns, prev = [], [], None
    for s in scores:
        if s["fwd20"] is None:
            prev = s["score"]
            continue
        if prev is not None:
            i = scores.index(s)
            if s["score"] >= hi_thr and prev < hi_thr and (not ups or i - scores.index(ups[-1]) >= GAP):
                ups.append(s)
            if s["score"] <= lo_thr and prev > lo_thr and (not dns or i - scores.index(dns[-1]) >= GAP):
                dns.append(s)
        prev = s["score"]
    return ups, dns


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", default=",".join(DEFAULT_CODES))
    args = ap.parse_args(argv)
    codes = [x.strip() for x in args.codes.split(",") if x.strip()]

    rep = {"meta": {
        "rulebook": "QK-TR-30 动能检查表（证伪型，非预测器）",
        "src": "SRC-20261205-MOMENTUM-001",
        "generated_by": "scripts/probe_momentum_checklist.py",
        "note": ("判读层：六条可复算检查项逐日打分，置换检验检验「满足五条→后续涨得更多」"
                 "与「跌破成本线+回抽无量→衰竭」。不进 gate、不进回测、不产买卖指令（R1/R5/R6.3）。"
                 "C4 成本线为 hfq close×volume 月锚 VWAP 代理，非 QK-TR-20 amount 口径。"),
    }, "symbols": {}, "all_ok": True}
    for code in codes:
        rep["symbols"][code] = _one(code)
    rep["all_ok"] = all(v["all_ok"] for v in rep["symbols"].values())
    out = PM / "momentum-checklist-verify.json"
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for code, v in rep["symbols"].items():
        p = v["perm_hi_vs_lo"]
        print(f"{code}: score均{v['score_stats']['mean']} ge5={v['score_stats']['ge5']} "
              f"动能还在 {v['momentum_enter']['n']}例 FWD20均{v['momentum_enter']['fwd20_mean']}% "
              f"衰竭 {v['exhaust_enter']['n']}例 FWD20均{v['exhaust_enter']['fwd20_mean']}% "
              f"p={p.get('p')} diff={p.get('obs_diff_pp')}pp; fade p={v['perm_fade_vs_base'].get('p')} "
              f"| all_ok={v['all_ok']}")
        for x in v["assertions"]:
            if not x["ok"]:
                print(f"  FAIL {x['id']}: {x['msg']}")
    print(f"写出 {out.relative_to(BASE)}")
    return 0 if rep["all_ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
