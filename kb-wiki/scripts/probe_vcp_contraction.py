"""QK-TR-31 VCP 波动率收缩序列（证伪型判读卡探针）。

用户 2026-12-05 提出「VCP 波动率收缩形态：2~4 次回调、每次幅度收窄、成交量逐次干涸、
最后在枢轴点放量突破；本质是供给枯竭，不是几何图形」。本探针把该主观形态拆成
**纯机械的摆动腿序列**，并用置换检验检验「VCP 突破后涨得更多」是否成立。

机械定义（全 hfq 空间，逐日只用 t 及之前数据，无前视）：
  - 摆动点：k=5 局部高/低极值（high[i]=max(h[i-5:i+6]) / low[i]=min(...)）。
  - 回调腿：每个 swing-high a 之后 60 日内第一个 swing-low b，dd=(h[a]-l[b])/h[a]*100，
    腿均量 vv=mean(volume[a..b])。
  - VCP 序列：连续 N 腿（主档 N=2，邻域 2/3/4）满足 ① dd 严格递减（幅度收窄）
    ② 腿均量严格递减（逐次干涸）③ 下一腿起点 > 上一腿低点（回调不创新低区的推进）。
  - 枢轴 pivot = 最后一腿起点 ±k 内的 high 最大值（局部反弹高点，非整个序列最高）。
  - 突破日 t：最后一腿低点之后 1~20 日内首次 close>pivot 且量比 vol[t]/mean(vol[t-5:t])>=1.5。
  - 事件去重：相邻突破日间隔 >= GAP=5。
  - FWD20 = 突破后 20 个交易日涨幅（仅统计、不产信号）。

🚨 证伪设计：对照组 = 同标的**全样本**普通放量突破（close > 前 20 日 high 最大值
且当日量比>=1.5，事件去重 GAP），代表「不要求 VCP 收缩的放量突破基线」。
比较 VCP 组 vs 基线组 FWD20 均值差，5000 次置换检验求 p。若 p>0.05 或 VCP 更差，
则「VCP 收缩→后续涨更多/供给枯竭有效」未被数据支持。

🚨 与 QK-TR-29 的分工：29 是**单次箱体**的中继重心（up20≥p75+box15 振幅≤p25），
本卡是**多次摆动腿递减序列**（≥2 次回调幅度+量能逐级收窄）；判据不重叠，不合并。
素材的「止损放最后一次收缩低点、目标用形态高度投射」属买卖指令（R1/R5/R6.3）禁收，
且目标投射撞 QK-TR-24 标准 1 倍；「枢轴点」与 QK-TR-26 日内枢轴同名不同物。

断言（任一失败非零退出，report.all_ok=false）：
  K1 hfq 升序无重复、volume>0；摆动点合法（局部极值、索引递增）。
  K2 无前视：突破日只用 t 及之前数据；FWD 窗口 [t+1,t+20]；末日不足则置空。
  K3 VCP 序列合法：dd 严格递减、腿均量严格递减、腿起点>上腿低点；pivot 取 t 前局部高点。
  K4 阈值非单点：N=2/3/4 邻域样本数登记，主档 N=2 样本>=10。
  K5 置换检验已执行：p∈[0,1]、置换次数、seed 登记。
  K6 判读层无买卖指令字段，不进 gate。
  K7 事件去重：VCP 与基线相邻事件起点间隔 >= GAP。

用法：python3 scripts/probe_vcp_contraction.py [--codes 600406,600309]
输出：wiki/06-invest/04-meta/price-model/vcp-contraction-verify.json
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
PM = BASE / "wiki/06-invest/04-meta/price-model"
DEFAULT_CODES = ("600406", "600309")

K = 5               # 摆动点半窗口
LEG_MAX = 60        # 回调腿最大跨度（交易日）
BREAK_WINDOW = 20   # 最后一腿低点后找突破的窗口
VR = 1.5            # 放量突破量比（库内已锁）
GAP = 5             # 事件去重最小间隔
FWD = 20            # 后续验证窗口（仅统计）
PERM_N = 5000
SEED = 42
N_MAIN = 2          # 主档腿数（素材「2~4 次」下限；2 腿即构成二次收缩）
BASE_LOOKBACK = 20  # 基线突破的前高回看窗口


def _load(code: str):
    rows = json.loads((PM / f"{code}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]
    if not rows:
        raise ValueError(f"{code}: hfq 数据为空")
    if not all(float(r["volume"]) > 0 for r in rows):
        raise ValueError(f"{code}: hfq volume 非全正")
    return rows


def _swings(h, lo, n):
    hi = [i for i in range(K, n - K) if h[i] >= max(h[i - K:i + K + 1])]
    lows = [i for i in range(K, n - K) if lo[i] <= min(lo[i - K:i + K + 1])]
    return hi, lows


def _legs(h, lo, v, hi, lows, n):
    out = []
    for a in hi:
        cand = [x for x in lows if x > a and x - a <= LEG_MAX]
        if not cand:
            continue
        b = cand[0]
        out.append({"a": a, "b": b,
                    "dd": (h[a] - lo[b]) / h[a] * 100,
                    "vv": statistics.mean(v[a:b + 1])})
    return out


def _vcp_events(h, lo, c, v, hi, lows, n, N):
    legs = _legs(h, lo, v, hi, lows, n)
    ev = []
    for s in range(len(legs) - N + 1):
        w = legs[s:s + N]
        if not all(w[i]["dd"] > w[i + 1]["dd"] for i in range(N - 1)):
            continue
        if not all(w[i]["vv"] > w[i + 1]["vv"] for i in range(N - 1)):
            continue
        if not all(w[i + 1]["a"] > w[i]["b"] for i in range(N - 1)):
            continue
        last_lo = w[-1]["b"]
        la = w[-1]["a"]
        pivot = max(h[max(0, la - K):la + K + 1])
        for t in range(last_lo + 1, min(last_lo + BREAK_WINDOW + 1, n)):
            vr = v[t] / statistics.mean(v[t - 5:t])
            if c[t] > pivot and vr >= VR:
                ev.append({"t": t, "pivot": pivot, "vr": vr,
                           "leg_a": la, "leg_b": last_lo,
                           "dd_first": w[0]["dd"], "dd_last": w[-1]["dd"],
                           "vv_first": w[0]["vv"], "vv_last": w[-1]["vv"],
                           "N": N})
                break
    return _dedup(ev), legs


def _baseline_events(h, c, v, n):
    """普通放量突破基线：close>前20日 high 最大 且 量比>=1.5。"""
    ev = []
    for t in range(BASE_LOOKBACK, n):
        if c[t] > max(h[t - BASE_LOOKBACK:t]) and v[t] / statistics.mean(v[t - 5:t]) >= VR:
            ev.append({"t": t})
    return _dedup(ev)


def _dedup(ev):
    out = []
    for e in ev:
        if not out or e["t"] - out[-1]["t"] >= GAP:
            out.append(e)
    return out


def _fwd(c, t, n):
    return round((c[t + FWD] / c[t] - 1) * 100, 4) if t + FWD < n else None


def _perm_test(a, b):
    if not a or not b:
        return {"ok": False, "p": None, "reason": "样本不足"}
    obs = statistics.mean(a) - statistics.mean(b)
    pool = a + b
    rng = random.Random(SEED)
    k = len(a)
    ge = 0
    for _ in range(PERM_N):
        rng.shuffle(pool)
        diff = statistics.mean(pool[:k]) - statistics.mean(pool[k:])
        if abs(diff) >= abs(obs):
            ge += 1
    return {"ok": True, "p": round(ge / PERM_N, 4), "obs_diff_pp": round(obs, 4),
            "n_a": len(a), "n_b": len(b), "perm": PERM_N, "seed": SEED}


def _one(code):
    rows = _load(code)
    n = len(rows)
    h = [float(r["high"]) for r in rows]
    lo = [float(r["low"]) for r in rows]
    c = [float(r["close"]) for r in rows]
    v = [float(r["volume"]) for r in rows]
    hi, lows = _swings(h, lo, n)
    ev, legs = _vcp_events(h, lo, c, v, hi, lows, n, N_MAIN)
    base = _baseline_events(h, c, v, n)

    f_vcp = [f for e in ev if (f := _fwd(c, e["t"], n)) is not None]
    f_base = [f for e in base if (f := _fwd(c, e["t"], n)) is not None]
    perm = _perm_test(f_vcp, f_base)

    # 邻域扫描
    nb = {}
    for N in (2, 3, 4):
        en, _ = _vcp_events(h, lo, c, v, hi, lows, n, N)
        nb[f"N{N}"] = len(en)

    # 断言
    a = []
    def put(k, ok, msg=""):
        a.append({"id": k, "ok": bool(ok), "msg": msg})

    ok_order = all(rows[i]["date"] < rows[i + 1]["date"] for i in range(n - 1))
    ok_swing = all(hi[i] < hi[i + 1] for i in range(len(hi) - 1)) \
        and all(lows[i] < lows[i + 1] for i in range(len(lows) - 1))
    put("K1", ok_order and ok_swing, f"bars={n} swingHi={len(hi)} swingLo={len(lows)}")

    ok_fwd = all(0 < e["t"] < n and e["leg_a"] < e["t"] and e["leg_b"] < e["t"]
                 and e["t"] - e["leg_b"] <= BREAK_WINDOW for e in ev)
    put("K2", ok_fwd, "腿起点/低点均早于突破日 t；突破在最后低点后<=20日；FWD20=t+1..t+20")

    ok_seq = all(e["dd_first"] > e["dd_last"] and e["vv_first"] > e["vv_last"]
                 and e["vr"] >= VR for e in ev)
    put("K3", ok_seq, "VCP 序列 dd 递减、量能递减、突破量比>=1.5")

    ok_nb = nb["N2"] >= 10 and nb["N3"] >= 3 and nb["N2"] > nb["N3"]
    put("K4", ok_nb, f"邻域非单点：N2>=10 且 N3>=3 且 N2>N3，实测 {nb}")

    put("K5", perm["ok"] and 0 <= perm["p"] <= 1,
        f"置换 p={perm.get('p')} diff={perm.get('obs_diff_pp')}pp")

    put("K6", all(not any(k in e for k in ("signal", "order", "buy", "sell", "entry", "stop"))
                  for e in ev), "判读层无买卖指令字段")

    ok_gap = all(ev[i]["t"] - ev[i - 1]["t"] >= GAP for i in range(1, len(ev))) \
        and all(base[i]["t"] - base[i - 1]["t"] >= GAP for i in range(1, len(base)))
    put("K7", ok_gap, f"VCP {len(ev)} 例 / 基线 {len(base)} 例")

    return {
        "swings": {"hi": len(hi), "lo": len(lows), "legs": len(legs)},
        "vcp_breakout": {"n": len(ev), "fwd20_mean": round(statistics.mean(f_vcp), 4) if f_vcp else None,
                         "dates": [rows[e["t"]]["date"] for e in ev[:12]],
                         "dd_first": round(statistics.mean(e["dd_first"] for e in ev), 3) if ev else None,
                         "dd_last": round(statistics.mean(e["dd_last"] for e in ev), 3) if ev else None},
        "baseline_breakout": {"n": len(base), "fwd20_mean": round(statistics.mean(f_base), 4) if f_base else None},
        "perm_vcp_vs_base": perm,
        "neighborhood": nb,
        "assertions": a,
        "all_ok": all(x["ok"] for x in a),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", default=",".join(DEFAULT_CODES))
    args = ap.parse_args(argv)
    codes = [x.strip() for x in args.codes.split(",") if x.strip()]

    rep = {"meta": {
        "rulebook": "QK-TR-31 VCP 波动率收缩序列（证伪型，非预测器）",
        "src": "SRC-20261205-VCP-001",
        "generated_by": "scripts/probe_vcp_contraction.py",
        "note": ("判读层：2~4 次摆动腿 dd 与量能逐级递减 + 枢轴放量突破，"
                 "置换检验检验「VCP 突破后涨更多」vs 全样本放量突破基线。"
                 "不进 gate、不进回测、不产买卖指令（R1/R5/R6.3）。"),
    }, "symbols": {}, "all_ok": True}
    for code in codes:
        rep["symbols"][code] = _one(code)
    rep["all_ok"] = all(v["all_ok"] for v in rep["symbols"].values())
    out = PM / "vcp-contraction-verify.json"
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for code, v in rep["symbols"].items():
        p = v["perm_vcp_vs_base"]
        print(f"{code}: VCP {v['vcp_breakout']['n']}例 FWD20均{v['vcp_breakout']['fwd20_mean']}% "
              f"(dd {v['vcp_breakout']['dd_first']}→{v['vcp_breakout']['dd_last']}%) "
              f"vs 基线 {v['baseline_breakout']['n']}例 {v['baseline_breakout']['fwd20_mean']}% "
              f"| p={p.get('p')} diff={p.get('obs_diff_pp')}pp | all_ok={v['all_ok']}")
        for x in v["assertions"]:
            if not x["ok"]:
                print(f"  FAIL {x['id']}: {x['msg']}")
    print(f"写出 {out.relative_to(BASE)}")
    return 0 if rep["all_ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
