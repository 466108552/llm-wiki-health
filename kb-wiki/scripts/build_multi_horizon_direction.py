#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
万华化学 600309：多周期判断"下一周涨跌"命中率 —— 严谨无前视检验

用户问题：用多周期，判断下一周是涨还是跌，命中率是多少？

背景：之前所有方向判断都是 4周/13周窗口；本脚本专门测 h=1（下一周）。
无前视口径：所有信号只用 t-1 周末及之前的信息，预测 t-1→t 的涨跌方向。
验证期 2025+2026 共100周；σ基准无关（纯方向）。
对照基准 = 永远看涨 = 50.5%（2025 55.8% / 2026 43.5%）。任何信号必须超过它才有用。

测试信号族：
 1. 单周期动量：过去 k 周累计涨跌方向 k∈{1,2,3,4,8,13,26,52}
 2. 单周期均线：t-1 相对 MA{k} 上/下 k∈{5,12,20,72}
 3. 状态字段：九法tier / 九法label / ma_vote / chan_vote / center_pos / score（t-1）
 4. 多周期投票：多个周期方向多数投票（2/3/4/5/6 周期组合 + 加权）
 5. 反转用法：把最强信号反向（检验反转效应）

指标：命中率(全/2025/2026)、相对永远看涨超额、是否跨年都>各自基准。
"""
import json, statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT / "wiki/06-invest/04-meta/price-model/weekly-states-2024base.json"
OUT = ROOT / "wiki/06-invest/04-meta/price-model/multi-horizon-direction.json"

rows = json.loads(WS.read_text(encoding="utf-8"))["rows"]
idx = {r["date"]: i for i, r in enumerate(rows)}

# 验证期每周：actual_dir（t-1→t），基准
valid = []
for i, r in enumerate(rows):
    if r["date"] < "2025-01-01" or i == 0:
        continue
    prev = rows[i - 1]
    actual_dir = "涨" if r["price"] > prev["price"] else "跌"
    valid.append({"date": r["date"], "year": r["date"][:4], "i": i,
                  "price": r["price"], "actual": actual_dir})

def base_rate(sub):
    return 100 * sum(1 for v in sub if v["actual"] == "涨") / len(sub) if sub else None

BASE = {"all": base_rate(valid),
        "2025": base_rate([v for v in valid if v["year"] == "2025"]),
        "2026": base_rate([v for v in valid if v["year"] == "2026"])}

# ---------- 信号生成器（都返回 '涨'/'跌'/None，t-1 可得） ----------
def mom(k, i):
    """过去 k 周累计涨跌方向（t-1 收盘 vs t-1-k 收盘）"""
    if i - k < 0:
        return None
    return "涨" if rows[i - 1]["price"] > rows[i - 1 - k]["price"] else "跌"

def ma(k, i):
    """t-1 收盘相对 MA{k}（用 t-1 及之前 k 周收盘）"""
    if i - k < 0:
        return None
    win = [rows[j]["price"] for j in range(i - k, i)]
    m = sum(win) / len(win)
    return "涨" if rows[i - 1]["price"] > m else "跌"

def state(field, i):
    s = rows[i - 1]["股价"]
    v = s.get(field)
    if field == "tier":
        return "涨" if v == "偏多" else "跌" if v == "偏空" else None
    if field == "jiufa_label":
        return "涨" if v in ("多方强势", "偏多") else "跌" if v in ("空方强势", "偏空") else None
    if field == "ma_vote":
        return "涨" if v == 1 else "跌" if v == -1 else None
    if field == "chan_vote":
        return "涨" if v == 1 else "跌" if v == -1 else None
    if field == "center_pos":
        return "涨" if v == "中枢上方" else "跌" if v == "中枢下方" else None
    if field == "score":
        return "涨" if v and v > 0 else "跌" if v and v < 0 else None
    return None

# 构建所有单周期信号
SINGLE = {}
for k in [1, 2, 3, 4, 8, 13, 26, 52]:
    SINGLE[f"动量{k}周"] = lambda i, k=k: mom(k, i)
for k in [5, 12, 20, 72]:
    SINGLE[f"MA{k}"] = lambda i, k=k: ma(k, i)
for f in ["tier", "jiufa_label", "ma_vote", "chan_vote", "center_pos", "score"]:
    SINGLE[f"状态_{f}"] = lambda i, f=f: state(f, i)

def evaluate(sigfn, reverse=False):
    """返回命中率 dict"""
    buckets = {"all": [0, 0], "2025": [0, 0], "2026": [0, 0]}
    cover = [0, 0]
    for v in valid:
        s = sigfn(v["i"])
        if s is None:
            continue
        if reverse:
            s = "跌" if s == "涨" else "涨"
        cover[1] += 1
        cover[0] += 1 if s in ("涨", "跌") else 0
        ok = 1 if s == v["actual"] else 0
        buckets["all"][0] += ok; buckets["all"][1] += 1
        buckets[v["year"]][0] += ok; buckets[v["year"]][1] += 1
    res = {}
    for b, (hit, n) in buckets.items():
        res[b] = {"hit": round(100 * hit / n, 1) if n else None,
                  "n": n,
                  "excess": round(100 * hit / n - BASE[b], 1) if n else None}
    res["coverage"] = round(100 * cover[1] / len(valid), 1)
    res["beat_base_all"] = res["all"]["excess"] is not None and res["all"]["excess"] > 0
    res["beat_base_both_years"] = (res["2025"]["excess"] is not None and res["2025"]["excess"] > 0 and
                                   res["2026"]["excess"] is not None and res["2026"]["excess"] > 0)
    return res

single_res = {name: evaluate(fn) for name, fn in SINGLE.items()}

# ---------- 多周期投票 ----------
def vote(i, members, weights=None):
    votes = []
    for name in members:
        s = SINGLE[name](i)
        if s is None:
            continue
        w = weights.get(name, 1) if weights else 1
        votes.append((s, w))
    if not votes:
        return None
    up = sum(w for s, w in votes if s == "涨")
    dn = sum(w for s, w in votes if s == "跌")
    if up == dn:
        return None
    return "涨" if up > dn else "跌"

COMBOS = {
    "投票_动量1+4": ["动量1周", "动量4周"],
    "投票_动量1+13": ["动量1周", "动量13周"],
    "投票_动量4+13": ["动量4周", "动量13周"],
    "投票_动量1+4+13": ["动量1周", "动量4周", "动量13周"],
    "投票_动量4+13+26": ["动量4周", "动量13周", "动量26周"],
    "投票_全动量6": ["动量1周", "动量2周", "动量4周", "动量8周", "动量13周", "动量26周"],
    "投票_MA5+12": ["MA5", "MA12"],
    "投票_MA12+72": ["MA12", "MA72"],
    "投票_价量状态": ["动量4周", "MA12", "状态_chan_vote"],
    "投票_六状态": ["状态_tier", "状态_jiufa_label", "状态_ma_vote", "状态_chan_vote", "状态_center_pos", "状态_score"],
}
combo_res = {name: evaluate(lambda i, m=m: vote(i, m)) for name, m in COMBOS.items()}

# 反转用法：对全样本最强的几个信号反向
rev_candidates = ["动量1周", "动量2周", "状态_tier", "状态_jiufa_label", "状态_center_pos", "投票_六状态"]
rev_res = {name: evaluate(SINGLE[name], reverse=True) if name in SINGLE else
           evaluate(lambda i, m=COMBOS[name]: (lambda s: None if s is None else ("跌" if s == "涨" else "涨"))(vote(i, m)))
           for name in rev_candidates}

out = {
    "meta": {
        "window": [valid[0]["date"], valid[-1]["date"]],
        "n_weeks": len(valid),
        "method": "信号取t-1周末，预测t-1→t涨跌；纯方向无σ；无前视",
        "baseline": BASE,
        "baseline_note": "永远看涨基准：全样本50.5%、2025 55.8%、2026 43.5%。信号须超过它才算有用。",
    },
    "single": single_res,
    "combo": combo_res,
    "reverse": rev_res,
}
OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

# ---------- 打印 ----------
def fmt(name, r):
    return (f"{name:<18} 命中{r['all']['hit']:>5}% (超基准{str(r['all']['excess']):>5}pp) "
            f"25/26 {str(r['2025']['hit']):>5}/{str(r['2026']['hit']):>5}% "
            f"覆盖{r['coverage']:>5}% 跨年胜基准={'Y' if r['beat_base_both_years'] else 'N'}")

print(f"=== 基准：永远看涨 全{BASE['all']}% / 2025 {BASE['2025']}% / 2026 {BASE['2026']}% ===\n")
print("=== 单周期信号 ===")
for n, r in single_res.items():
    print(fmt(n, r))
print("\n=== 多周期投票 ===")
for n, r in combo_res.items():
    print(fmt(n, r))
print("\n=== 反转用法 ===")
for n, r in rev_res.items():
    print(fmt(n, r))
print(f"\n写出: {OUT}")
