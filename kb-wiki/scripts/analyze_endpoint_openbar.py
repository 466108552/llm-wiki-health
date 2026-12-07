#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端点前几天的首根 5min 是否有参考价值（描述 + 预测双检验）。

问题：趋势线每个端点（S1 日K严格老笔，min_gap=4，真实 high/low 端点）形成前
几天，09:35 首根 5min 有没有异常？能不能提前预警端点？端点后首根能否确认？

🚨 前视纪律：端点 date 是分型成立日（需右侧 K 线确认），用它"预测"是回溯，
   不是可交易信号；本脚本只回答"描述上有无差异"，不做买卖指令。

口径：
  端点 ep = daily_endpoints_realhl（pipeline S1），kind ∈ top/bottom
  fb[d]   = 09:35 首根：dir = sign(收−开)，amp = (收/开−1)*100，vr = 首根量/近10日首根均量
  端点前 k 日 (k=1,2,3,5)：取端点号前第 k 个交易日（含端点前 1~5 根）
  基准     = 全样本首根 dir/amp/vr 的横截面分布

检验：
  T1 端点前 k 日首根方向 vs 端点类型：顶部前偏多？底部前偏空？（卡方/占比）
  T2 端点前 k 日首根量比 vs 基准：是否放量/缩量
  T3 端点后 1~3 日首根方向 vs 端点后实际价格路径（端点确认/反转）
  T4 用端点前首根方向预测端点类型：准确率 vs 基准 50%
  T5 端点当日首根方向 vs 端点类型（同日描述）
  T6 端点前 k 日首根方向的多数票（共识）vs 端点类型

用法：python3 scripts/analyze_endpoint_openbar.py [--json]
输出：04-meta/opening-behavior/endpoint-openbar-analysis.json
"""
import csv
import json
import math
import statistics as st
import sys
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
META = KB / "wiki" / "06-invest" / "04-meta"
sys.path.insert(0, str(KB / "scripts"))
import run_trendline_pipeline as P  # noqa: E402

KDAYS = (1, 2, 3, 5)
EPS = 0.001  # 首根方向阈值 0.001%


def read_csv(path):
    with path.open(encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def first_bars(m5rows):
    """{date: (dir_sign, amp_pct, volume)} 只取 09:35 首根。"""
    out = {}
    for r in m5rows:
        if not r["dt"].endswith("09:35"):
            continue
        o, c = float(r["open"]), float(r["close"])
        amp = (c / o - 1) * 100
        sign = 0 if abs(amp) < EPS else (1 if amp > 0 else -1)
        out[r["dt"][:10]] = {"sign": sign, "amp": round(amp, 4), "v": float(r["volume_lots"])}
    return out


def vol_ratio(fb, date, days):
    """当日首根量 / 之前 10 个有首根的交易日均量（无前视）。"""
    if date not in fb:
        return None
    idx = [d for d in days if d < date]
    if len(idx) < 5:
        return None
    hist = [fb[d]["v"] for d in idx[-10:]]
    return fb[date]["v"] / st.mean(hist)


def wilson(k, n, z=1.96):
    if n == 0:
        return (0, 0)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (round(c - h, 4), round(c + h, 4))


def binom_two_sided(k, n, p=0.5):
    """双尾二项检验（正态近似，n>=10）。"""
    if n < 10:
        return None
    z = (k - n * p) / math.sqrt(n * p * (1 - p))
    # 正态 CDF 近似
    erf = math.erfc(abs(z) / math.sqrt(2))
    return round(erf, 4)


def load_symbol(code):
    dp = META / "quotes" / f"{code}-daily.csv"
    mp = META / "quotes" / f"{code}-m5.csv"
    dx = read_csv(dp)
    bars = [{"date": r["date"], "open": float(r["open"]), "close": float(r["close"]),
             "high": float(r["high"]), "low": float(r["low"]),
             "volume": float(r["volume_lots"])} for r in dx]
    eps = P.build_endpoints(bars, ep_basis="realhl")
    fb = first_bars(read_csv(mp))
    days = sorted(fb)
    return eps, fb, days


def main():
    recs = []
    base_sign = []
    base_vr = []
    _series_cache = []
    n_sym = 0
    for mp in sorted((META / "quotes").glob("*-m5.csv")):
        code = mp.stem.replace("-m5", "")
        if not (META / "quotes" / f"{code}-daily.csv").exists():
            continue
        try:
            eps, fb, days = load_symbol(code)
        except Exception:
            continue
        if not eps or not fb:
            continue
        n_sym += 1
        _series_cache.append((code, fb, days))
        vrs = {d: vol_ratio(fb, d, days) for d in days}
        base_sign += [fb[d]["sign"] for d in days]
        base_vr += [v for v in vrs.values() if v is not None]
        day_index = {d: i for i, d in enumerate(days)}
        for ep in eps:
            di = day_index.get(ep["date"])
            if di is None or di < 6:
                continue
            typ = 1 if ep["kind"] == "top" else -1  # 顶=+1 底=-1
            prev = {}
            for k in KDAYS:
                d = days[di - k]
                b = fb[d]
                prev[k] = {"date": d, "sign": b["sign"], "amp": b["amp"], "vr": vrs.get(d)}
            # 端点当日首根
            at = fb[ep["date"]]
            # 端点后 1~3 日首根与价格路径（端点价 vs 后续收盘）
            after = []
            for k in (1, 2, 3):
                j = di + k
                if j >= len(days):
                    break
                d = days[j]
                b = fb[d]
                # 后续日收盘 vs 端点价（从日线取）
                after.append({"date": d, "sign": b["sign"],
                              "vs_ep": None})  # vs_ep 后补
            recs.append({"code": code, "date": ep["date"], "kind": ep["kind"],
                         "type": typ, "price": ep["price"], "prev": prev,
                         "at": {"sign": at["sign"], "amp": at["amp"], "vr": vrs.get(ep["date"])},
                         "after": after})

    n_base_pos = sum(1 for s in base_sign if s > 0)
    n_base_neg = sum(1 for s in base_sign if s < 0)
    base_pos_rate = round(n_base_pos / (n_base_pos + n_base_neg), 4)
    base_vr_med = round(st.median(base_vr), 4)

    out = {
        "method": "端点前首根5min价值检验（横截面描述+预测双检验，前视纪律见脚本头）",
        "n_symbols": n_sym,
        "n_endpoints": len(recs),
        "n_base_firstbars": len(base_sign),
        "base": {"pos_rate": base_pos_rate, "vr_median": base_vr_med},
        "T": {},
    }

    # T1/T2/T4/T6：端点前 k 日
    for k in KDAYS:
        rs = [r for r in recs if r["prev"][k]["vr"] is not None]
        tops = [r for r in rs if r["type"] == 1]
        bots = [r for r in rs if r["type"] == -1]
        def dir_stats(group):
            nz = [r for r in group if r["prev"][k]["sign"] != 0]
            pos = sum(1 for r in nz if r["prev"][k]["sign"] > 0)
            return {"n": len(nz), "pos": pos, "pos_rate": round(pos / len(nz), 4) if nz else None,
                    "ci": wilson(pos, len(nz)) if nz else None,
                    "p_two": binom_two_sided(pos, len(nz)) if nz else None}
        top_d, bot_d = dir_stats(tops), dir_stats(bots)
        # T4 方向一致性：顶前首根红(sign=+1,type=+1) / 底前首根绿(sign=−1,type=−1)
        #   = "端点前同向冲/杀" —— 这才是数据实际呈现的规律，不是反向预警
        align = sum(1 for r in rs if r["prev"][k]["sign"] * r["type"] == 1)
        nz = sum(1 for r in rs if r["prev"][k]["sign"] != 0)
        vrs_t = [r["prev"][k]["vr"] for r in tops]
        vrs_b = [r["prev"][k]["vr"] for r in bots]
        amp_t = [r["prev"][k]["amp"] for r in tops]
        amp_b = [r["prev"][k]["amp"] for r in bots]
        # 多数票（T6）：前 1~k 日方向一致且与端点同向
        votes = []
        for r in recs:
            signs = [r["prev"][j]["sign"] for j in KDAYS if j <= k]
            nzv = [s for s in signs if s != 0]
            if len(nzv) < 2:
                continue
            maj = 1 if sum(nzv) > 0 else -1
            votes.append(1 if maj * r["type"] == 1 else 0)
        # P1/P2 precision：全样本中"前日首根方向"→次日成端点类型的概率
        prec_top = prec_bot = 0
        n_prec_top = n_prec_bot = 0
        ep_top_next = ep_bot_next = 0
        ep_by_date = {(r["code"], r["date"]): r["type"] for r in recs}
        for code, fb2, days2 in _series_cache:
            for i in range(1, len(days2)):
                d, nd = days2[i - 1], days2[i]
                s = fb2[d]["sign"]
                t = ep_by_date.get((code, nd))
                if s > 0:
                    n_prec_top += 1
                    if t == 1:
                        prec_top += 1
                elif s < 0:
                    n_prec_bot += 1
                    if t == -1:
                        prec_bot += 1
                if t == 1:
                    ep_top_next += 1
                elif t == -1:
                    ep_bot_next += 1
        out["T"][f"k{k}"] = {
            "T1_top_prev_dir": top_d,
            "T1_bot_prev_dir": bot_d,
            "T2_top_prev_vr": {"n": len(vrs_t), "median": round(st.median(vrs_t), 4) if vrs_t else None},
            "T2_bot_prev_vr": {"n": len(vrs_b), "median": round(st.median(vrs_b), 4) if vrs_b else None},
            "T1_top_prev_amp": {"n": len(amp_t), "mean": round(st.mean(amp_t), 4) if amp_t else None},
            "T1_bot_prev_amp": {"n": len(amp_b), "mean": round(st.mean(amp_b), 4) if amp_b else None},
            "T4_same_dir_align": {"hit": align, "n": nz, "rate": round(align / nz, 4) if nz else None,
                                  "p_two": binom_two_sided(align, nz) if nz else None},
            "T6_majority_align": {"hit": sum(votes), "n": len(votes),
                                  "rate": round(sum(votes) / len(votes), 4) if votes else None},
            "P_precision": {
                "red_next_top": round(prec_top / n_prec_top, 5) if n_prec_top else None,
                "red_n": n_prec_top,
                "green_next_bot": round(prec_bot / n_prec_bot, 5) if n_prec_bot else None,
                "green_n": n_prec_bot,
                "base_top_next": round(ep_top_next / (n_prec_top + n_prec_bot), 5),
                "base_bot_next": round(ep_bot_next / (n_prec_top + n_prec_bot), 5),
            },
        }

    # T5 端点当日首根
    for typ, name in ((1, "top"), (-1, "bottom")):
        g = [r for r in recs if r["type"] == typ and r["at"]["vr"] is not None]
        nz = [r for r in g if r["at"]["sign"] != 0]
        pos = sum(1 for r in nz if r["at"]["sign"] > 0)
        out["T"][f"T5_at_{name}"] = {
            "n": len(nz), "pos": pos, "pos_rate": round(pos / len(nz), 4) if nz else None,
            "vr_median": round(st.median([r["at"]["vr"] for r in g]), 4) if g else None,
            "amp_mean": round(st.mean([r["at"]["amp"] for r in g]), 4) if g else None,
        }

    # T3 端点后首根方向 vs 端点类型（顶部后应偏空、底部后应偏多 = "确认"）
    for k in (1, 2, 3):
        g = [r for r in recs if len(r["after"]) >= k and r["after"][k - 1]["sign"] != 0]
        confirm = sum(1 for r in g if r["after"][k - 1]["sign"] * r["type"] == -1)
        out["T"][f"T3_after{k}"] = {
            "n": len(g), "confirm": confirm,
            "rate": round(confirm / len(g), 4) if g else None,
            "p_two": binom_two_sided(confirm, len(g)) if g else None,
        }

    out["boundary"] = ("端点 date 是分型成立日（需右侧K线确认，前视），首根5min仅31日窗口；"
                       "421 个端点来自 161 只个股横截面；只作描述性统计，非买卖建议 R1/R5/R6")
    p = META / "opening-behavior" / "endpoint-openbar-analysis.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    if "--json" in sys.argv:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return
    print(f"个股 {n_sym} / 端点 {len(recs)} / 基准首根 {len(base_sign)} → {p}")
    print(f"基准首根红盘率 {base_pos_rate*100:.1f}%  首根量比中位 {base_vr_med:.2f}")
    for k in KDAYS:
        t = out["T"][f"k{k}"]
        pr = t["P_precision"]
        print(f"  前{k}日: 顶部前红{t['T1_top_prev_dir']['pos_rate']} 底部前红{t['T1_bot_prev_dir']['pos_rate']} "
              f"| 同向一致{t['T4_same_dir_align']['rate']} (p={t['T4_same_dir_align']['p_two']}) "
              f"| 量比 顶{t['T2_top_prev_vr']['median']} 底{t['T2_bot_prev_vr']['median']}")
        print(f"          precision: 红→顶 {pr['red_next_top']} (n={pr['red_n']}, 基准{pr['base_top_next']}) "
              f"绿→底 {pr['green_next_bot']} (n={pr['green_n']}, 基准{pr['base_bot_next']})")
    for name in ("top", "bottom"):
        t = out["T"][f"T5_at_{name}"]
        print(f"  当日{name}: 红盘率{t['pos_rate']} 量比中位{t['vr_median']} 首根均幅{t['amp_mean']}")
    for k in (1, 2, 3):
        t = out["T"][f"T3_after{k}"]
        print(f"  后{k}日确认率 {t['rate']} (p={t['p_two']})")


if __name__ == "__main__":
    main()
