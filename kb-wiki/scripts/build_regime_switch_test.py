#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
万华化学 600309：按"上涨段/下跌段"分别用不同方式处理 —— 严谨无前视检验

用户问题：能不能按上涨段/下跌段分别用不同方式？九法/缠论都会分涨跌，上涨怎么处理、下跌怎么处理？

检验三步：
 A) 段识别预测力：t-1 周末的九法/缠论状态字段 → t 周实际方向，命中率(全样本+分年)。
    —— 若段标识对下一周方向无预测力，则"分段处理"前提不成立。
 B) 段分布：各标识把 100 周分成上涨段/下跌段各多少（2025/2026），看标识是否顺周期翻年。
 C) 条件化方案(regime switching)：上涨段用一套、下跌段用另一套合成K线方案，
    对比统一 A 基线，实体命中/影线兜底/失控率，分年检验稳定性。
    附"事后完美分段"上限，说明理论天花板。

无前视口径：段标识取 rows[i-1]（t-1 周末状态，已知），预测 rows[i-1]→rows[i]（t 周涨跌），
与 dual-band candle 的 base_prev→actual 完全一致。σ 用 2024 基准(无前视)。
方向信号候选直接复用周状态现成字段，不重算。
"""
import json, statistics, math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT / "wiki/06-invest/04-meta/price-model/weekly-states-2024base.json"
CC = ROOT / "wiki/06-invest/04-meta/price-model/candle-combo.json"
OUT = ROOT / "wiki/06-invest/04-meta/price-model/regime-switch-test.json"

rows = json.loads(WS.read_text(encoding="utf-8"))["rows"]
cc = json.loads(CC.read_text(encoding="utf-8"))
recs = {r["date"]: r for r in cc["records"]}
idx = {r["date"]: i for i, r in enumerate(rows)}

# 2024 基准 σ
rets = [rows[i]["price"] / rows[i - 1]["price"] - 1
        for i in range(1, len(rows)) if rows[i]["date"] <= "2024-12-31"]
sigma = statistics.stdev(rets)
s1, s4 = sigma, sigma * math.sqrt(4)

# ---------- 段标识定义（全部取 t-1 字段，无前视） ----------
def regime_label(prev, scheme):
    """prev = rows[i-1] 的 '股价' 状态；返回 '涨'/'跌'/None(中性不分)"""
    s = prev["股价"]
    if scheme == "九法tier":
        v = s.get("tier")
        return "涨" if v == "偏多" else "跌" if v == "偏空" else None
    if scheme == "九法label":
        v = s.get("jiufa_label")
        if v in ("多方强势", "偏多"):
            return "涨"
        if v in ("空方强势", "偏空"):
            return "跌"
        return None
    if scheme == "均线排列":
        v = s.get("ma_arrangement")
        return "涨" if v == "多头排列" else "跌" if v == "空头排列" else None
    if scheme == "缠论chan_vote":
        v = s.get("chan_vote")
        return "涨" if v == 1 else "跌" if v == -1 else None
    if scheme == "缠论center_pos":
        v = s.get("center_pos")
        return "涨" if v == "中枢上方" else "跌" if v == "中枢下方" else None
    if scheme == "九法score":
        v = s.get("score")
        return "涨" if v and v > 0 else "跌" if v and v < 0 else None
    return None

SCHEMES = ["九法tier", "九法label", "均线排列", "缠论chan_vote", "缠论center_pos", "九法score"]

# 有效 100 周（2025+2026），与 candle-combo 记录一致
valid_dates = [r["date"] for r in rows if r["date"] >= "2025-01-01"]
valid_dates = [d for d in valid_dates if d in recs]

# ---------- A) 段识别预测力 ----------
power = {}
for sch in SCHEMES:
    hit_all = [0, 0]   # [命中, 有段样本]
    hit_y = {"2025": [0, 0], "2026": [0, 0]}
    seg_cnt = {"涨": 0, "跌": 0, "无": 0}
    seg_y = {"2025": {"涨": 0, "跌": 0, "无": 0}, "2026": {"涨": 0, "跌": 0, "无": 0}}
    for dt in valid_dates:
        i = idx[dt]
        prev = rows[i - 1]
        lb = regime_label(prev, sch)
        actual_dir = "涨" if rows[i]["price"] > prev["price"] else "跌"
        yr = dt[:4]
        if lb is None:
            seg_cnt["无"] += 1; seg_y[yr]["无"] += 1
            continue
        seg_cnt[lb] += 1; seg_y[yr][lb] += 1
        ok = 1 if lb == actual_dir else 0
        hit_all[0] += ok; hit_all[1] += 1
        hit_y[yr][0] += ok; hit_y[yr][1] += 1
    ha = round(100 * hit_all[0] / hit_all[1], 1) if hit_all[1] else None
    h25 = round(100 * hit_y["2025"][0] / hit_y["2025"][1], 1) if hit_y["2025"][1] else None
    h26 = round(100 * hit_y["2026"][0] / hit_y["2026"][1], 1) if hit_y["2026"][1] else None
    power[sch] = {
        "hit_all": ha,
        "reverse_hit_all": round(100 - ha, 1) if ha is not None else None,
        "reverse_stable": (h25 is not None and h26 is not None and
                           (100 - h25) >= 50 and (100 - h26) >= 50),
        "n_all": hit_all[1],
        "hit_2025": h25,
        "n_2025": hit_y["2025"][1],
        "reverse_hit_2025": round(100 - h25, 1) if h25 is not None else None,
        "reverse_hit_2026": round(100 - h26, 1) if h26 is not None else None,
        "hit_2026": h26,
        "n_2026": hit_y["2026"][1],
        "seg": seg_cnt,
        "seg_2025": seg_y["2025"],
        "seg_2026": seg_y["2026"],
    }

# ---------- C) 条件化方案 ----------
# 方案定义：上涨段用 X、下跌段用 Y（X/Y ∈ A/B/D/E）；'统一A'为对照
cond_plans = {
    "统一A基线": ("A基线无方向", "A基线无方向"),
    "涨B跌A": ("B方向注入中心", "A基线无方向"),
    "涨A跌D": ("A基线无方向", "D静态实体+动态影线"),
    "涨B跌D": ("B方向注入中心", "D静态实体+动态影线"),
    "涨E跌A": ("E融合B+D", "A基线无方向"),
    "涨E跌D": ("E融合B+D", "D静态实体+动态影线"),
    "统一E融合": ("E融合B+D", "E融合B+D"),
    "统一D动态": ("D静态实体+动态影线", "D静态实体+动态影线"),
}

def stat_of(sel):
    """sel: [(date, scheme)] -> 命中/兜底/失控 全样本+分年"""
    out = {"all": {"n": 0, "core": 0, "frame": 0, "loss": 0},
           "2025": {"n": 0, "core": 0, "frame": 0, "loss": 0},
           "2026": {"n": 0, "core": 0, "frame": 0, "loss": 0}}
    for dt, sc in sel:
        cls = recs[dt][sc]["cls"]
        yr = dt[:4]
        is_loss = cls in ("超上影", "超下影", "上影之上(超4周)", "下影之下(超4周)")
        for bucket in ("all", yr):
            out[bucket]["n"] += 1
            out[bucket]["core"] += 1 if cls == "实体内" else 0
            out[bucket]["frame"] += 0 if is_loss else 1
            out[bucket]["loss"] += 1 if is_loss else 0
    for b in out.values():
        n = b["n"]
        for k in ("core", "frame", "loss"):
            b[k + "_pct"] = round(100 * b[k] / n, 1) if n else None
        b.pop("core"); b.pop("frame"); b.pop("loss")
    return out

# 用最佳段标识（后面由 power 选出）分别跑条件方案；这里对所有 scheme 都跑，供报告选
# reverse=True = 反转用法：判"涨"按跌段处理、判"跌"按涨段处理（因预测力<50%）
def run_cond(segsch, reverse):
    res = {}
    for pname, (up_sc, dn_sc) in cond_plans.items():
        sel = []
        for dt in valid_dates:
            i = idx[dt]
            lb = regime_label(rows[i - 1], segsch)
            if reverse and lb is not None:
                lb = "跌" if lb == "涨" else "涨"
            sc = up_sc if lb == "涨" else dn_sc if lb == "跌" else "A基线无方向"  # 中性段落回A
            sel.append((dt, sc))
        res[pname] = stat_of(sel)
    return res

cond = {}
for segsch in SCHEMES:
    cond[segsch] = run_cond(segsch, reverse=False)
# 反转用法：对每个段标识也跑一遍（存到 cond_rev）
cond_rev = {}
for segsch in SCHEMES:
    cond_rev[segsch] = run_cond(segsch, reverse=True)

# ---------- 事后完美分段上限（用实际方向分段，看理论天花板） ----------
perfect = {}
for pname, (up_sc, dn_sc) in cond_plans.items():
    sel = []
    for dt in valid_dates:
        i = idx[dt]
        actual_dir = "涨" if rows[i]["price"] > rows[i - 1]["price"] else "跌"
        sel.append((dt, up_sc if actual_dir == "涨" else dn_sc))
    perfect[pname] = stat_of(sel)

out = {"meta": {
    "n_weeks": len(valid_dates),
    "window": [valid_dates[0], valid_dates[-1]],
    "sigma_2024_pct": round(sigma * 100, 3),
    "note": "段标识取t-1周末状态无前视，预测t周(base_prev→actual)；σ=2024基准无前视；落点复用candle-combo。"
}, "power": power, "cond": cond, "cond_rev": cond_rev, "perfect": perfect}

OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

# ---------- 打印摘要 ----------
print("=== A) 段识别对下一周方向的预测力（无前视, t-1段→t周方向） ===")
print(f"{'标识':<16}{'全样本命中':>10}{'2025':>10}{'2026':>10}   段分布(涨/跌/无)")
for sch in SCHEMES:
    p = power[sch]
    print(f"{sch:<16}{str(p['hit_all'])+'%':>10}{str(p['hit_2025'])+'%':>10}{str(p['hit_2026'])+'%':>10}   "
          f"{p['seg']['涨']}/{p['seg']['跌']}/{p['seg']['无']}  (25: {p['seg_2025']['涨']}/{p['seg_2025']['跌']}, 26: {p['seg_2026']['涨']}/{p['seg_2026']['跌']})")

print("\n=== B) 条件化方案（以 九法tier 分段为例；命中/兜底/失控 全样本; 分年命中） ===")
segsch = "九法tier"
for pname in cond_plans:
    s = cond[segsch][pname]
    print(f"{pname:<14} 命中{s['all']['core_pct']:>5}% 兜底{s['all']['frame_pct']:>5}% 失控{s['all']['loss_pct']:>4}%  "
          f"| 25/26命中 {s['2025']['core_pct']}/{s['2026']['core_pct']}%  25/26失控 {s['2025']['loss_pct']}/{s['2026']['loss_pct']}%")

print("\n=== 事后完美分段上限（理论天花板） ===")
for pname in ["涨B跌A", "涨A跌D", "涨B跌D", "统一A基线"]:
    s = perfect[pname]
    print(f"{pname:<14} 命中{s['all']['core_pct']:>5}% 失控{s['all']['loss_pct']:>4}%")

print("\n=== D) 反转用法（判涨按跌处理）：以 best 段标识为例 ===")
for sch in ["九法tier", "缠论chan_vote"]:
    p = power[sch]
    print(f"  [{sch}] 反向命中(all/25/26): {p['reverse_hit_all']}% / {p['reverse_hit_2025']}% / {p['reverse_hit_2026']}%  跨年都>50%? {p['reverse_stable']}")
    for pname in ["涨B跌A", "涨A跌D", "涨B跌D"]:
        s = cond_rev[sch][pname]
        print(f"    反转{pname:<10} 命中{s['all']['core_pct']}% 失控{s['all']['loss_pct']}% | 25/26命中 {s['2025']['core_pct']}/{s['2026']['core_pct']}%")

print(f"\n写出: {OUT}")
