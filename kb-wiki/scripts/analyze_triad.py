#!/usr/bin/env python3
"""万华化学(600309) × 油气 × 国内商品期货：变化规律量化分析。

方法（quant-factor-research / systematic-strategies 口径）：
1. 周线对齐（周五收盘），算万华 vs 各原料的收益率 Pearson 相关 + 分阶段(牛/熊)。
2. 领先滞后互相关：corr(万华_t, 原料_{t-k})，k=-4..+4，找最大 |r| 对应领先阶数。
3. 样本策略：每个品种用各自全样本（BZ0 短/PG0 中/J0 长），另设共同窗口(BZ0上市后)横向可比。
4. 原料现货截面状态定位（52周位置+YTD）保留，作为期货方向的交叉验证。
5. 规律提炼：机械判据输出结构化 JSON 供 HTML 报告消费。

红线：方向票/规律是统计观察，非买卖信号；代理品种(PX0/EG0/SA0/J0)只代表产业链相关品种，
不等于现货本身；价格数据全部来自落盘真实数据，不臆造。
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "wiki/06-invest/04-meta/triad"


def to_weekly(series):
    df = pd.DataFrame(series)
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date")["close"].resample("W-FRI").last().dropna()


def corr_ret(a, b):
    """收益率相关（统一口径）；a/b 为周收盘价 Series。"""
    m = pd.concat([a.rename("a"), b.rename("b")], axis=1, sort=True).dropna()
    if len(m) < 10:
        return None, 0
    x = m["a"].pct_change().dropna()
    y = m["b"].pct_change().dropna()
    idx = x.index.intersection(y.index)
    if len(idx) < 8:
        return None, len(idx)
    return round(float(np.corrcoef(x.loc[idx], y.loc[idx])[0, 1]), 3), len(idx)


def corr_level(a, b):
    """水平值相关（辅助口径，用于解释年度翻转）。"""
    m = pd.concat([a.rename("a"), b.rename("b")], axis=1, sort=True).dropna()
    if len(m) < 8:
        return None
    return round(float(m["a"].corr(m["b"])), 3)


def lead_lag(sw, ow, max_lag=4):
    """corr(万华_t, 原料_{t-k})；k>0 表示原料领先万华 k 周。"""
    sr, orr = sw.pct_change(), ow.pct_change()
    out = {}
    for k in range(-max_lag, max_lag + 1):
        m = pd.concat([sr.rename("s"), orr.shift(k).rename("o")], axis=1, sort=True).dropna()
        if len(m) >= 8:
            out[k] = round(float(np.corrcoef(m["s"], m["o"])[0, 1]), 3)
    return out


def main():
    raw = json.loads((DATA / "raw_series.json").read_text(encoding="utf-8"))
    mats = json.loads((DATA / "raw_materials.json").read_text(encoding="utf-8"))

    sw = to_weekly(raw["stock_weekly"])
    sr = sw.pct_change()
    ma26 = sw.rolling(26).mean()

    # 序列清单：外盘油气 + 国内期货（含映射口径）
    series_cfg = {
        "WTI原油": ("CL_daily", "外盘原油", "direct"),
        "布伦特原油": ("OIL_daily", "外盘原油", "direct"),
        "NYMEX天然气": ("NG_daily", "外盘天然气(乙烷/能源代理)", "proxy"),
        "纯苯期货": ("BZ0_daily", "纯苯", "direct"),
        "LPG期货": ("PG0_daily", "LPG", "direct"),
        "纯碱期货": ("SA0_daily", "原盐(下游代理)", "proxy"),
        "乙二醇期货": ("EG0_daily", "乙烷(下游代理)", "proxy"),
        "PX期货": ("PX0_daily", "石脑油(下游代理)", "proxy"),
        "焦炭期货": ("J0_daily", "煤炭(代理)", "proxy"),
        "SC原油期货": ("SC0_daily", "原油(石脑油上游代理)", "proxy"),
    }
    series = {}
    for name, (key, material, mapping) in series_cfg.items():
        if key in raw and raw[key]:
            series[name] = {"w": to_weekly(raw[key]), "material": material, "mapping": mapping,
                            "days": len(raw[key])}

    result = {
        "asof": raw["generated"],
        "sample": {"start": str(sw.index[0].date()), "end": str(sw.index[-1].date()), "weeks": len(sw)},
        "boundary": ("直接期货(纯苯/LPG/WTI/布伦特/SC)可严格算收益相关；"
                     "代理品种(PX0代石脑油/EG0代乙烷/SA0代原盐/J0代煤炭)仅代表产业链相关品种，不等于现货；"
                     "ZC0动力煤停更2022-12，与股价样本(2023起)零重叠，不参与分析"),
        "corr": {}, "yearly": {}, "phase": {}, "lead_lag": {}, "rules": [],
        "materials": [], "common_window": {},
    }

    for name, cfg in series.items():
        w = cfg["w"]
        c, n = corr_ret(sw, w)
        result["corr"][name] = {"corr": c, "n_ret": n, "weeks": len(w),
                                "start": str(w.index[0].date()), "end": str(w.index[-1].date()),
                                "material": cfg["material"], "mapping": cfg["mapping"],
                                "days": cfg["days"]}
        # 分年度水平/收益相关
        yrs = {}
        for y in [2023, 2024, 2025, 2026]:
            sub_s, sub_w = sw[sw.index.year == y], w[w.index.year == y]
            if len(sub_s) >= 10 and len(sub_w) >= 10:
                c_r, n_r = corr_ret(sub_s, sub_w)
                yrs[str(y)] = {"ret": c_r, "level": corr_level(sub_s, sub_w), "n": n_r}
        result["yearly"][name] = yrs
        # 分阶段（26周均线牛/熊），收益口径
        idx_all = ma26[ma26.notna()].index.intersection(w.index)
        ph = {}
        for label, mask in [("均线上方(强市)", sw > ma26), ("均线下方(弱市)", sw <= ma26)]:
            idx = idx_all.intersection(mask[idx_all][mask[idx_all]].index)
            if len(idx) >= 10:
                c_r, n_r = corr_ret(sw.loc[idx], w.loc[idx])
                ph[label] = {"corr": c_r, "n": n_r}
        result["phase"][name] = ph
        # 领先滞后
        result["lead_lag"][name] = lead_lag(sw, w)

    # 共同窗口：所有品种（除已停ZC0）都有数据的最短区间 = BZ0 上市后
    active = [cfg["w"] for cfg in series.values()]
    common = sw.index
    for w in active:
        common = common.intersection(w.index)
    common = common.sort_values()
    if len(common) >= 10:
        sw_c = sw.loc[common]
        cw = {}
        for name, cfg in series.items():
            c, n = corr_ret(sw_c, cfg["w"].loc[common])
            cw[name] = {"corr": c, "n": n}
        result["common_window"] = {
            "start": str(common[0].date()), "end": str(common[-1].date()), "weeks": len(common),
            "corr": cw,
            "note": "共同窗口=BZ0上市后所有品种均有数据的最短区间，用于横向可比；样本短，参考为主",
        }

    # 原料截面状态定位（与期货方向交叉验证）
    for it in mats["items"]:
        if it.get("hi52") and it.get("lo52") and it["hi52"] != it["lo52"]:
            pos = round((it["price"] - it["lo52"]) / (it["hi52"] - it["lo52"]) * 100, 1)
        else:
            pos = None
        result["materials"].append({**it, "pos52": pos})

    # 规则提炼
    for name, ll in result["lead_lag"].items():
        best_k = max(ll, key=lambda k: abs(ll[k]))
        best_r = ll[best_k]
        result["rules"].append({
            "pair": f"万华 vs {name}",
            "best_lag": best_k, "best_corr": best_r,
            "strength": "显著" if abs(best_r) >= 0.3 else ("弱" if abs(best_r) >= 0.15 else "不显著"),
            "reading": (f"{name}领先万华{best_k}周" if best_k > 0 else
                        f"万华领先{name}{abs(best_k)}周" if best_k < 0 else "同步"),
        })

    (DATA / "analysis.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("=== 全样本收益相关 ===")
    for n, v in result["corr"].items():
        print(f"{n:14} r={v['corr']!s:>7} n={v['n_ret']:>3} 周样本={v['weeks']:>3} ({v['start']}→{v['end']}) [{v['mapping']}]")
    print(f"\n=== 共同窗口 {result['common_window'].get('start')}→{result['common_window'].get('end')} ({result['common_window'].get('weeks')}周) ===")
    for n, v in result["common_window"].get("corr", {}).items():
        print(f"{n:14} r={v['corr']!s:>7} n={v['n']}")
    print("\n=== 分阶段 ===")
    for n, ph in result["phase"].items():
        up = ph.get("均线上方(强市)", {}).get("corr")
        dn = ph.get("均线下方(弱市)", {}).get("corr")
        print(f"{n:14} 强市={up!s:>7} 弱市={dn!s:>7}")
    print("\n=== 领先滞后 ===")
    for r in result["rules"]:
        print(f"{r['pair']:24} {r['reading']:18} |r|={abs(r['best_corr']):.3f} {r['strength']}")


if __name__ == "__main__":
    main()
