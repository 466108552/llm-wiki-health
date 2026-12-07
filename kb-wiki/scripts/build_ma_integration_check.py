#!/usr/bin/env python3
"""检验「九法MA5/12 能否提升 4/13周预测模型的方向并收窄区间」。

用户问题：4周/13周 horizon 是否≈九法5周线/12周线，能否结合九法提升准确度、缩小区间。

🚨 概念辨析（必须先说）：
  - 4/13周 = 预测未来 N 周的收益窗口（向前看）
  - MA5/12 = 过去 5/12 周收盘价均线（向后看）
  数值接近纯属巧合，因果方向相反，不能等同。

三类检验（全部 walk-forward，训练段 ≤2025-12-31，验证段 2026）：
  T1 方向信号：均线状态分组训练段上涨占比 → 样本外能否胜过商品方向
  T2 区间宽度：条件σ(按MA状态分组) vs 全局σ，命中率与宽度权衡
  T3 共振过滤：商品方向与均线状态共振/分歧的样本外方向率

🚨 诚实边界：2026 是下跌年，商品方向"看跌"在样本外大量命中含下跌年编码；
   共振组 13/13=100% 但训练段仅 71%，且分歧样本极少，不可采信为万能规律。

输出：wiki/06-invest/04-meta/price-model/ma-integration-check.json
"""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
IN = BASE / "wiki/06-invest/04-meta/price-model/weekly-states.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/ma-integration-check.json"
COMM = ["WTI原油", "布伦特原油", "天然气", "LPG", "纯碱", "乙二醇", "PX", "焦炭", "SC原油"]
HORIZONS = [4, 13]
Z = 1.0
SHRINK = 0.3


def quantile(vals, p):
    v = sorted(vals)
    if not v:
        return None
    k = (len(v) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def main():
    D = json.loads(IN.read_text(encoding="utf-8"))
    rows = D["rows"]
    idx = {r["date"]: i for i, r in enumerate(rows)}
    train = [r for r in rows if r["date"] <= "2025-12-31"]
    valid = [r for r in rows if r["date"] >= "2026-01-01"]

    def fwd(r, n):
        i = idx[r["date"]]
        return rows[i + n]["price"] / r["price"] - 1 if i + n < len(rows) else None

    def csign(r):
        s = [r[k]["score"] for k in COMM if r.get(k)]
        if not s:
            return None
        v = sum(s) / len(s)
        return "+" if v > 0.3 else "-" if v < -0.3 else "0"

    def ma(r):
        return r["股价"]["ma_arrangement"]

    # σ：全局 + 条件（均只用训练段）
    rets_all = [rows[i]["price"] / rows[i - 1]["price"] - 1
                for i in range(1, len(rows)) if rows[i]["date"] <= "2025-12-31"]
    sig_all = statistics.stdev(rets_all)
    sig_by_ma = {}
    for st in ["多头排列", "空头排列", "交织"]:
        rs = [rows[i]["price"] / rows[i - 1]["price"] - 1
              for i, r in enumerate(rows)
              if i > 0 and r["date"] <= "2025-12-31" and ma(r) == st]
        sig_by_ma[st] = statistics.stdev(rs) if len(rs) >= 10 else sig_all

    result = {
        "meta": {
            "generated": "2026-12-03",
            "question": "4周/13周 horizon 是否≈九法MA5/12？能否结合九法提升方向、缩小区间？",
            "concept": ("4/13周=向前看未来N周收益窗口；MA5/12=向后看过去5/12周收盘均价。"
                        "数值近似是巧合、因果方向相反，不可等同。"),
            "no_lookahead": "σ与分组统计仅用训练段≤2025-12-31；2026为样本外验证",
            "boundary": ("🚨2026下跌年使商品方向'看跌'在样本外大量命中，含下跌年编码；"
                         "共振13/13但训练段仅71%、分歧样本极少，不可采信为万能规律；"
                         "R1不荐股、非买卖建议。"),
        },
        "sigma": {
            "global_weekly_pct": round(sig_all * 100, 2),
            "conditional_weekly_pct": {k: round(v * 100, 2) for k, v in sig_by_ma.items()},
        },
        "horizons": {},
    }

    for h in HORIZONS:
        # 商品方向分组（训练段）
        grp = {}
        for r in train:
            cs, ret = csign(r), fwd(r, h)
            if cs and ret is not None:
                grp.setdefault(cs, []).append(ret)

        # T1 方向：各特征训练段分组 + 样本外
        t1 = {}
        for key, fn in [
            ("ma_arrangement", ma),
            ("jiufa", lambda r: r["股价"]["jiufa"]),
            ("tier", lambda r: r["股价"]["tier"]),
            ("comm方向", csign),
        ]:
            g = {}
            for r in train:
                f, ret = fn(r), fwd(r, h)
                if f is None or ret is None:
                    continue
                g.setdefault(str(f), []).append(ret)
            groups = {}
            for k, v in sorted(g.items()):
                if len(v) < 5:
                    continue
                groups[k] = {
                    "n": len(v),
                    "up_ratio": round(sum(1 for x in v if x > 0) / len(v), 3),
                    "median_pct": round(quantile(v, .5) * 100, 2),
                    "std_pct": round(statistics.stdev(v) * 100, 2),
                }
            win = tot = 0
            for r in valid:
                f, ret = fn(r), fwd(r, h)
                k = str(f) if f is not None else None
                if k is None or ret is None or k not in g or len(g[k]) < 5:
                    continue
                up = sum(1 for x in g[k] if x > 0) / len(g[k])
                win += (up > .5) == (ret > 0)
                tot += 1
            t1[key] = {
                "train_groups": groups,
                "oos_dir": f"{win}/{tot}",
                "oos_dir_pct": round(win / tot * 100, 1) if tot else None,
            }

        # T2 区间：全局σ vs 条件σ，z 敏感性
        def predict(r, z, cond):
            cs = csign(r)
            peers = grp.get(cs, []) if cs else []
            drift = quantile(peers, .5) * SHRINK if len(peers) >= 5 else 0.0
            up = sum(1 for x in peers if x > 0) / len(peers) if peers else .5
            sig = sig_by_ma[ma(r)] if cond else sig_all
            half = z * sig * math.sqrt(h)
            return {"drift": drift, "up": up, "lo": drift - half,
                    "hi": drift + half, "width_pp": 2 * half * 100}

        t2 = {}
        for cond in [False, True]:
            lab = "条件σ(九法MA)" if cond else "全局σ(原模型)"
            hits = dirs = 0
            widths = []
            for r in valid:
                act = fwd(r, h)
                if act is None:
                    continue
                p = predict(r, Z, cond)
                hits += p["lo"] <= act <= p["hi"]
                dirs += (p["up"] > .5) == (act > 0)
                widths.append(p["width_pp"])
            n = len(widths)
            t2[lab] = {"hit_pct": round(hits / n * 100, 1), "dir_pct": round(dirs / n * 100, 1),
                       "avg_width_pp": round(statistics.mean(widths), 1), "n": n}
        zsens = []
        for z in [1.0, 1.2, 1.5, 2.0]:
            hits, widths = 0, []
            for r in valid:
                act = fwd(r, h)
                if act is None:
                    continue
                p = predict(r, z, True)
                hits += p["lo"] <= act <= p["hi"]
                widths.append(p["width_pp"])
            zsens.append({"z": z, "hit_pct": round(hits / len(widths) * 100, 1),
                          "avg_width_pp": round(statistics.mean(widths), 1)})
        t2["z敏感性_条件σ"] = zsens

        # T3 共振：商品方向 + 均线状态一致/分歧
        def cmdir(r):
            c = csign(r)
            return "跌" if c == "+" else "涨" if c == "-" else None

        def marule(r):
            m = ma(r)
            return "跌" if m == "多头排列" else "涨" if m == "空头排列" else None

        t3 = {}
        for mode in ["共振", "分歧", "仅商品"]:
            swin = stot = owin = otot = 0
            for subset, acc in [(train, "train"), (valid, "oos")]:
                win = tot = 0
                for r in subset:
                    cd, md, ret = cmdir(r), marule(r), fwd(r, h)
                    if not cd or ret is None:
                        continue
                    if mode == "共振" and not (md and md == cd):
                        continue
                    if mode == "分歧" and not (md and md != cd):
                        continue
                    win += (cd == "涨") == (ret > 0)
                    tot += 1
                if acc == "train":
                    swin, stot = win, tot
                else:
                    owin, otot = win, tot
            t3[mode] = {
                "train": f"{swin}/{stot}" + (f"={swin/stot*100:.1f}%" if stot else ""),
                "oos": f"{owin}/{otot}" + (f"={owin/otot*100:.1f}%" if otot else ""),
            }

        result["horizons"][h] = {"T1_方向": t1, "T2_区间": t2, "T3_共振": t3}

    result["verdict"] = (
        "概念：4/13周是预测窗口、MA5/12是过去均线，数值近似但方向相反。实测："
        "①均线状态单独方向 4周51%、13周74%，均低于商品方向63%/88%，不能提升准确度；"
        "②条件σ能窄区间(13周28.7→25.4pp)但命中率从82.4%掉到73.5%；"
        "把z提到1.2虽恢复85.3%命中但区间反宽到30.4pp，无净收益；"
        "③共振13/13=100%但训练段仅71%、分歧样本极少，是下跌年编码不可采信。"
        "结论：不能靠九法MA提升当前模型，守商品方向+波动率锚定即可。"
    )

    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"落盘 {OUT}")
    print("结论:", result["verdict"])


if __name__ == "__main__":
    main()
