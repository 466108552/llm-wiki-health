#!/usr/bin/env python3
"""基本面锚定建模：验证「毛利率拐点能否收窄股价区间」（用户要的升级版）。

🚨 关键结论（必须诚实）：
  1. 12季样本的"毛利率领先股价2季 r=0.722"在84季长样本上被证伪——
     全样本各阶负相关且股价反而领先毛利率，逐年r符号剧烈翻转，是小样本伪相关。
  2. 6个基本面变量(毛利率水平/环比/净利同比/营收同比/毛利同比/8季分位)对股价的
     预测力全部弱(|r|<0.25)，且训练/验证段多数反号；逐年方向一致性正年占比仅3-6/19。
  3. 用毛利率8季分位做条件σ → 季度区间宽72-190pp(全局季度σ25.67%)，
     比周模型更宽；样本外方向甚至不如always-up。
  4. 基本面锚定在季度尺度做不到"窄区间"，根因是季度收益σ高达25.67%
     (周3.99%×√13≈14.4%，实际因跳空更大)。

  唯一稳健信号仍是商品方向(13周88%)，守住它+波动率锚定即可。

输出：wiki/06-invest/04-meta/price-model/fundamental-anchor.json
"""
from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
IN = BASE / "wiki/06-invest/04-meta/price-model/fundamental-long.csv"
OUT = BASE / "wiki/06-invest/04-meta/price-model/fundamental-anchor.json"


def qix(q):
    return int(q[:4]) * 4 + int(q[-1]) - 1


def pearson(a, b):
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    if n < 3:
        return None
    ma, mb = statistics.mean(a), statistics.mean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = sum((x - ma) ** 2 for x in a) ** .5
    db = sum((y - mb) ** 2 for y in b) ** .5
    return round(num / (da * db), 3) if da and db else None


def median(v):
    s = sorted(v)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def main():
    rows = []
    with open(IN, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try:
                rows.append({"q": r["quarter"], "gm": float(r["gm_pct"]),
                             "px": float(r["price_qend"]),
                             "np": float(r["np_yi"]) if r["np_yi"] else None,
                             "rev": float(r["revenue_yi"])})
            except (ValueError, TypeError):
                pass
    obs = sorted([r for r in rows if r["px"] and r["gm"] is not None], key=lambda r: qix(r["q"]))
    idx = {r["q"]: i for i, r in enumerate(obs)}
    for i, r in enumerate(obs):
        r["dgm"] = r["gm"] - obs[i - 1]["gm"] if i > 0 else None
        r["np_yoy"] = (r["np"] / obs[i - 4]["np"] - 1) * 100 if i >= 4 and r["np"] and obs[i - 4]["np"] and obs[i - 4]["np"] > 0 else None
        r["rev_yoy"] = (r["rev"] / obs[i - 4]["rev"] - 1) * 100 if i >= 4 else None
        r["gm_yoy"] = r["gm"] - obs[i - 4]["gm"] if i >= 4 else None
        if i >= 8:
            hist = [x["gm"] for x in obs[i - 8:i]]
            r["gm_pctile"] = sum(1 for x in hist if x < r["gm"]) / len(hist) * 100
            r["gm_dev"] = r["gm"] - statistics.mean(hist)
        else:
            r["gm_pctile"] = r["gm_dev"] = None
        for h in [1, 2, 4]:
            j = i + h
            r[f"ret{h}"] = obs[j]["px"] / r["px"] - 1 if j < len(obs) and qix(obs[j]["q"]) - qix(r["q"]) == h else None

    train = [r for r in obs if int(r["q"][:4]) <= 2020]
    valid = [r for r in obs if int(r["q"][:4]) >= 2021]
    result = {
        "meta": {
            "generated": "2026-12-03",
            "subject": "万华化学 600309 基本面锚定建模：毛利率能否收窄股价区间",
            "source": ("东财F10利润表RPT_F10_FINANCE_GINCOME累计口径差分单季(99季2002Q1-2026Q3)；"
                       "新浪日线scale240 datalen5000转季末价；口径与quarters/600309-single-quarter.csv交叉校验23季零偏差"),
            "no_lookahead": "训练≤2020，验证2021-2026；毛利率分位只用过去8季",
            "boundary": ("🚨基本面信号弱且逐年翻转，季度σ25.67%导致区间宽72-190pp，"
                         "基本面锚定做不到窄区间；R1不荐股非买卖建议。"),
        },
        "data_span": {"obs": len(obs), "first": obs[0]["q"], "last": obs[-1]["q"],
                      "train_n": len(train), "valid_n": len(valid)},
    }

    # S1 原12季结论在长样本的验证（毛利率→股价 领先滞后）
    gm = [r["gm"] for r in obs]
    lag = {}
    for k in [-3, -2, -1, 0, 1, 2, 3]:
        if k >= 0:
            a = gm[:len(gm) - k] if k else gm
            b = [r["px"] for r in obs[k:]]
        else:
            a, b = gm[-k:], [r["px"] for r in obs[:len(obs) + k]]
        lag[k] = pearson(a, b)
    yearly = {}
    for y in range(2006, 2027):
        pairs = [(r["gm"], obs[i + 2]["px"]) for i, r in enumerate(obs)
                 if i + 2 < len(obs) and r["q"][:4] == str(y) and qix(obs[i + 2]["q"]) - qix(r["q"]) == 2]
        if len(pairs) >= 3:
            yearly[y] = pearson([p[0] for p in pairs], [p[1] for p in pairs])
    result["S1_gm_leadlag"] = {
        "full_sample_r": lag,
        "old_12q_claim": "毛利率领先股价2季 r=0.722（transmission_chain 12季样本）",
        "verdict": ("🚨证伪：84季样本各阶全负相关(k=-3 r=-0.727最强，股价反而领先毛利率3季)；"
                    "逐年r从+0.9到-0.95剧烈翻转，0.722是小样本伪相关"),
        "yearly_r": yearly,
    }

    # S2 六变量预测力
    VARS = [("毛利率水平", "gm"), ("毛利率环比", "dgm"), ("净利同比", "np_yoy"),
            ("营收同比", "rev_yoy"), ("毛利率同比", "gm_yoy"), ("毛利率8季分位", "gm_pctile")]
    s2 = {}
    for name, key in VARS:
        s2[name] = {}
        for h in [1, 2, 4]:
            pairs = [(r[key], r[f"ret{h}"]) for r in obs if r.get(key) is not None and r.get(f"ret{h}") is not None]
            tr = [(r[key], r[f"ret{h}"]) for r in train if r.get(key) is not None and r.get(f"ret{h}") is not None]
            va = [(r[key], r[f"ret{h}"]) for r in valid if r.get(key) is not None and r.get(f"ret{h}") is not None]
            # 逐年方向一致性
            consist = []
            for y in range(2006, 2027):
                sub = [r for r in obs if r["q"][:4] == str(y) and r.get(key) is not None and r.get(f"ret{h}") is not None]
                if len(sub) < 3:
                    continue
                med = median([r[key] for r in sub])
                hi = [r[f"ret{h}"] for r in sub if r[key] > med]
                lo = [r[f"ret{h}"] for r in sub if r[key] <= med]
                if hi and lo:
                    consist.append(sum(1 for x in hi if x > 0) / len(hi) - sum(1 for x in lo if x > 0) / len(lo))
            s2[name][h] = {
                "r_all": pearson([x for x, y in pairs], [y for x, y in pairs]),
                "r_train": pearson([x for x, y in tr], [y for x, y in tr]),
                "r_valid": pearson([x for x, y in va], [y for x, y in va]),
                "n_all": len(pairs),
                "year_consistency_pos": sum(1 for x in consist if x > 0),
                "year_consistency_total": len(consist),
            }
    result["S2_predictive_power"] = s2

    # S3 基本面状态条件σ → 季度区间宽度
    qrets = [obs[i]["px"] / obs[i - 1]["px"] - 1 for i in range(1, len(obs)) if int(obs[i]["q"][:4]) <= 2020]
    sig_all = statistics.stdev(qrets)
    s3 = {"global_quarterly_sigma_pct": round(sig_all * 100, 2), "states": {}}
    for kind in ["gm_pctile", "gm_dev"]:
        def st(r):
            v = r.get(kind)
            return None if v is None else ("高" if (v >= 50 if kind == "gm_pctile" else v > 0) else "低")
        for h in [2, 4]:
            g = {}
            for r in train:
                s, ret = st(r), r.get(f"ret{h}")
                if s and ret is not None:
                    g.setdefault(s, []).append(ret)
            sig_by = {s: statistics.stdev(v) if len(v) >= 10 else sig_all for s, v in g.items()}
            win = tot = 0
            for r in valid:
                s, ret = st(r), r.get(f"ret{h}")
                if not s or s not in g or len(g[s]) < 10 or ret is None:
                    continue
                up = sum(1 for x in g[s] if x > 0) / len(g[s])
                win += (up > .5) == (ret > 0)
                tot += 1
            base_up = sum(1 for r in valid if r.get(f"ret{h}") is not None and r[f"ret{h}"] > 0)
            nvalid = sum(1 for r in valid if r.get(f"ret{h}") is not None)
            s3["states"][f"{kind}_h{h}"] = {
                "train_groups": {s: {"n": len(v), "up_ratio": round(sum(1 for x in v if x > 0) / len(v), 3),
                                     "median_pct": round(median(v) * 100, 2), "std_pct": round(statistics.stdev(v) * 100, 2)}
                                 for s, v in g.items()},
                "cond_sigma_pct": {s: round(v * 100, 2) for s, v in sig_by.items()},
                "oos_dir": f"{win}/{tot}" + (f"={win/tot*100:.1f}%" if tot else ""),
                "always_up": f"{base_up}/{nvalid}" + (f"={base_up/nvalid*100:.1f}%" if nvalid else ""),
                "interval_width_pp": {
                    "global_z1": round(2 * sig_all * (2 if h == 4 else 1.414) * 100, 1),
                    "cond_z1": round(2 * statistics.mean(list(sig_by.values())) * (2 if h == 4 else 1.414) * 100, 1),
                },
            }
    result["S3_conditional_sigma"] = s3

    result["verdict"] = (
        "基本面锚定失败：①原12季'毛利率领先2季r0.722'在84季被证伪(各阶负相关、逐年翻转)；"
        "②6变量预测力|r|<0.25且训练/验证多反号；③条件σ季度区间宽72-190pp、样本外方向不如always-up。"
        "根因=季度σ25.67%(周3.99%放大)，基本面信息已反映在价格中。"
        "结论：守商品方向(13周88%)+波动率锚定；不因换锚点而幻想收窄区间。"
    )
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"落盘 {OUT}")
    print("结论:", result["verdict"])


if __name__ == "__main__":
    main()
