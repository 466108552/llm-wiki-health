#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
万华化学 600309：判断"当前处于上涨周期还是下跌周期"（趋势状态识别）—— 多周期严谨检验

用户澄清：不是预测下一周涨跌，而是判断一段时间处于上涨/下跌周期（regime detection）。
九法/缠论本就分涨跌段。本脚本回答：
 Q1 识别命中率：t-1 的九法/缠论状态，能否正确识别"截至t-1的真实趋势方向"？
    —— 真实趋势用多周期窗口 W∈{4,8,13} 周累计涨跌定义（事后但只用t-1及之前，无前视）。
 Q2 前瞻价值：识别出"上涨周期"后，未来 H∈{4,8,13} 周是否真的继续涨？
 Q3 多周期：把多个窗口的真实趋势一致性、多个状态字段投票，是否提升识别？
 Q4 年份编码：识别率/状态分布 2025 vs 2026 是否稳定。

关键口径：
 - 识别对象 = 截至 t-1 的状态（描述"现在处于什么周期"），不是预测 t 周。
 - 真实趋势(t-1) = sign(price[t-1] - price[t-1-W])，W=4/8/13。
 - 状态字段取 t-1 周末（无前视）。验证期 2025+2026 共100周。
 - 基准：状态字段的"多数类"占比（永远猜主类）——识别率须超过它才算有效。
"""
import json, collections
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT / "wiki/06-invest/04-meta/price-model/weekly-states-2024base.json"
OUT = ROOT / "wiki/06-invest/04-meta/price-model/trend-regime-detection.json"

rows = json.loads(WS.read_text(encoding="utf-8"))["rows"]

def sign(x):
    return "涨" if x > 0 else "跌" if x < 0 else "平"

# 验证期（i 需足够回看 13 周）
valid = []
for i, r in enumerate(rows):
    if r["date"] < "2025-01-01" or i < 14:
        continue
    valid.append({"date": r["date"], "year": r["date"][:4], "i": i})

# ---------- 真实趋势（截至 t-1，多周期） ----------
def true_trend(i, W):
    return sign(rows[i - 1]["price"] - rows[i - 1 - W]["price"])

# ---------- 状态字段（t-1，无前视） ----------
def st(i, field):
    s = rows[i - 1]["股价"]
    v = s.get(field)
    if field == "jiufa_label":
        return "涨" if v in ("多方强势", "偏多") else "跌" if v in ("偏空", "空方强势") else None
    if field == "tier":
        return "涨" if v == "偏多" else "跌" if v == "偏空" else None
    if field == "ma_vote":
        return "涨" if v == 1 else "跌" if v == -1 else None
    if field == "ma_arrangement":
        return "涨" if v == "多头排列" else "跌" if v == "空头排列" else None
    if field == "chan_vote":
        return "涨" if v == 1 else "跌" if v == -1 else None
    if field == "center_pos":
        return "涨" if v == "中枢上方" else "跌" if v == "中枢下方" else None
    if field == "votes_九法方向":
        vv = s.get("votes", {}).get("九法方向")
        return "涨" if vv == 1 else "跌" if vv == -1 else None
    if field == "votes_缠论末段":
        vv = s.get("votes", {}).get("缠论末段")
        return "涨" if vv == 1 else "跌" if vv == -1 else None
    return None

FIELDS = ["jiufa_label", "tier", "ma_vote", "ma_arrangement", "chan_vote",
          "center_pos", "votes_九法方向", "votes_缠论末段"]

# 多周期真实趋势一致性：W=4/8/13 是否同向
def trend_consensus(i):
    dirs = [true_trend(i, W) for W in (4, 8, 13)]
    up = sum(1 for d in dirs if d == "涨")
    dn = sum(1 for d in dirs if d == "跌")
    if up >= 2 and dn == 0:
        return "涨"
    if dn >= 2 and up == 0:
        return "跌"
    return "混"  # 不一致/盘整

# ---------- Q1: 识别命中率 ----------
def ident_rate(field, W, year=None):
    sub = [v for v in valid if year is None or v["year"] == year]
    hit = n = 0
    dist = collections.Counter()
    for v in sub:
        i = v["i"]
        s = st(i, field)
        truth = true_trend(i, W)
        if s is None or truth == "平":
            continue
        dist[s] += 1
        n += 1
        hit += 1 if s == truth else 0
    if n == 0:
        return {"hit": None, "n": 0, "majority": None, "excess": None}
    maj = 100 * max(dist.values()) / n
    h = 100 * hit / n
    return {"hit": round(h, 1), "n": n, "majority": round(maj, 1),
            "excess": round(h - maj, 1), "dist": dict(dist)}

ident = {}
for f in FIELDS:
    ident[f] = {}
    for W in (4, 8, 13):
        ident[f][f"W{W}"] = {
            "all": ident_rate(f, W),
            "2025": ident_rate(f, W, "2025"),
            "2026": ident_rate(f, W, "2026"),
        }

# ---------- Q2: 前瞻——识别为上涨周期后，未来 H 周继续涨 ----------
def forward(i, H):
    return sign(rows[i - 1 + H]["price"] - rows[i - 1]["price"]) if i - 1 + H < len(rows) else None

def fwd_rate(field, W, H, year=None):
    sub = [v for v in valid if year is None or v["year"] == year]
    hit = n = 0
    for v in sub:
        i = v["i"]
        s = st(i, field)
        if s is None or s not in ("涨", "跌"):
            continue
        f = forward(i, H)
        if f is None or f == "平":
            continue
        n += 1
        hit += 1 if s == f else 0
    return {"hit": round(100 * hit / n, 1) if n else None, "n": n}

fwd = {}
for f in FIELDS:
    fwd[f] = {}
    for H in (4, 8, 13):
        fwd[f][f"H{H}"] = {
            "all": fwd_rate(f, 4, H),   # 用 W=4 识别
            "2025": fwd_rate(f, 4, H, "2025"),
            "2026": fwd_rate(f, 4, H, "2026"),
        }

# ---------- Q3: 多周期一致性状态（真实趋势共识）的分布 ----------
cons = {"all": collections.Counter(), "2025": collections.Counter(), "2026": collections.Counter()}
for v in valid:
    c = trend_consensus(v["i"])
    cons["all"][c] += 1
    cons[v["year"]][c] += 1
cons = {k: dict(v) for k, v in cons.items()}

# 一致性状态下，前瞻继续涨（H=4/8）
cons_fwd = {}
for H in (4, 8, 13):
    for state in ("涨", "跌"):
        hit = n = 0
        for v in valid:
            if trend_consensus(v["i"]) != state:
                continue
            f = forward(v["i"], H)
            if f is None or f == "平":
                continue
            n += 1
            hit += 1 if f == state else 0
        cons_fwd[f"{state}_H{H}"] = {"hit": round(100 * hit / n, 1) if n else None, "n": n}

out = {
    "meta": {
        "window": [valid[0]["date"], valid[-1]["date"]], "n_weeks": len(valid),
        "method": "识别对象=截至t-1的趋势状态；真实趋势=sign(price[t-1]-price[t-1-W])；状态字段取t-1无前视",
        "note": "基准=状态字段多数类占比(永远猜主类)；识别率须超过它才算有效。前瞻用同一字段判未来H周同向。",
    },
    "ident": ident, "fwd": fwd, "consensus": cons, "consensus_fwd": cons_fwd,
}
OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

# ---------- 打印 ----------
print("=== Q1 识别命中率（识别出截至t-1的真实趋势；基准=多数类）===")
print(f"{'字段':<18}{'W':>4}{'命中':>8}{'基准':>8}{'超额':>8}{'样本':>6}  {'25命中':>8}{'26命中':>8}")
for f in FIELDS:
    for Wk in ("W4", "W8", "W13"):
        a = ident[f][Wk]["all"]; y25 = ident[f][Wk]["2025"]; y26 = ident[f][Wk]["2026"]
        print(f"{f:<18}{Wk:>4}{str(a['hit'])+'%':>8}{str(a['majority'])+'%':>8}{str(a['excess'])+'pp':>8}{a['n']:>6}  "
              f"{str(y25['hit'])+'%':>8}{str(y26['hit'])+'%':>8}")

print("\n=== Q2 前瞻：识别为涨/跌后，未来H周继续同向（W=4识别）===")
print(f"{'字段':<18}{'H4':>18}{'H8':>18}{'H13':>18}")
for f in FIELDS:
    row = f"{f:<18}"
    for Hk in ("H4", "H8", "H13"):
        a = fwd[f][Hk]["all"]
        row += f"{str(a['hit'])+'%(n'+str(a['n'])+')':>18}"
    print(row)

print("\n=== Q3 多周期真实趋势共识分布（W=4/8/13）===")
for k in ("all", "2025", "2026"):
    print(f"  {k}: {cons[k]}")

print("\n=== Q3b 共识为上涨/下跌后，未来H周维持 ===")
for k, v in cons_fwd.items():
    print(f"  {k}: {v['hit']}% (n={v['n']})")

print(f"\n写出: {OUT}")
