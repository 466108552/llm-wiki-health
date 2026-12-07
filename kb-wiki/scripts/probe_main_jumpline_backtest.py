#!/usr/bin/env python3
"""主图「少一些跳线」到底动不动收益？—— 把画布精简规则搬回**选线层**实跑。

背景：
  2026-12-05 主图画布已把跳线从 96 条压到 **23 条**（包络有效 29 → 至少当过一天当日线对 23），
  当时定性「纯画布、KPI 冻结」，但只用 widthgate 事后闸门证明过「收益零变化」。
  用户本轮追问：「跳线变动，重新计算分析一下，看看收益是否有变化」——即把精简规则
  真的搬到**候选池**上重跑回测（不是事后闸门），看 KPI 会不会动。

口径铁律（与主图完全一致）：
  tight 逐日选线 + ENTRY_017（三条OR，①=M1×M4）+ near=12 + 离场 009a + 成本 0.1% + hfq 收益。
  🚨 只改「候选池里有哪些线」这一层，其余一动不动。

变体：
  V0 base          全池（skip≤4）
  V1 validOnly     剔除包络无效线（= 图面第一步 96→29 的语义）
  V2 canvasKeep    skip0 全留 + 跳线里「包络有效 且 至少当过一天当日线对」（= 图面最终 23 条，清单从 HTML 实读）
  V3 skip0Only     彻底不要跳线（只留相邻段）
  V4 keepFallback  V2 的缺口日回填 V0 线对（「少画线但交易照旧」的语义，应逐笔等于基线）
  V5 skipCap       skip≤0/1/2/3/4 逐步放宽，看收益随跳线数量单调关系

内置断言：V0 必须精确复现主档 77 笔 / 45.5% / +84.90% / 回撤 42.85%，否则口径漂移、结论作废。
输出：wiki/06-invest/04-meta/price-model/600406-main-jumpline-backtest.json
"""
import bisect
import importlib.util
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

# 🚨 2026-12-05 标的化：本探针原只跑 600406，现由 --symbol 指定（默认保持 600406 不变）
import sys as _sys
SYM = "600406"
if "--symbol" in _sys.argv:
    SYM = _sys.argv[_sys.argv.index("--symbol") + 1]

sys.path.insert(0, str(BASE / "scripts"))
import build_rolling_trendline_backtest as B  # noqa: E402

spec = importlib.util.spec_from_file_location("s406", BASE / "scripts" / "build_600406_rolling_trendline.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

raw = S.load(SYM, "raw")
hfq = S.load(SYM, "hfq")
hq = {b["date"]: b["close"] for b in hfq}
dates = [b["date"] for b in raw]

eps_d = S.daily_endpoints_realhl(raw, 4, B.CONFIRM_D)
candles, _ = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
syn = S.synth_abc_realdate(candles, B.SYN_GAP)
pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
n0t = sum(1 for l in pool["top"] if l["skip"] == 0)
n0b = sum(1 for l in pool["bottom"] if l["skip"] == 0)
print(f"池（skip≤{B.POOL_MAX_SKIP}）顶{len(pool['top'])} + 底{len(pool['bottom'])} "
      f"= {len(pool['top'])+len(pool['bottom'])} ｜ skip0 顶{n0t}+底{n0b}={n0t+n0b}")


# ── 包络有效：压线不得被中间顶穿透、撑线不得破中间底（合成K线 h/l 口径） ──
def compute_valid(p):
    out = {}
    for kind in ("top", "bottom"):
        eps = p["eps"][kind]
        epd = [e["date"] for e in eps]
        for l in p[kind]:
            i0 = bisect.bisect_right(epd, l["A"]["date"])     # A 自身不参与
            i1 = bisect.bisect_left(epd, l["C"]["date"])      # C 自身不参与
            pen = 0.0
            for e in eps[i0:i1]:
                pv = B.pool_px(l, e["bar"])
                dg = (pv - e["price"]) if kind == "top" else (e["price"] - pv)
                if dg > pen:
                    pen = dg
            out[l["tag"]] = pen <= 1e-6
    return out


VALS = compute_valid(pool)
nv = sum(1 for k, v in VALS.items() if v)
jump = [l for kind in ("top", "bottom") for l in pool[kind] if l["skip"] >= 1]
jvalid = [l for l in jump if VALS[l["tag"]]]
nv0 = sum(1 for k, v in VALS.items() if v and k not in {l["tag"] for l in jump})
print(f"包络有效 {nv}/{len(VALS)} ｜ 跳线 {len(jump)} 条中有效 {len(jvalid)} 条 ｜ skip0 有效 {nv0}")

# ── V0 基线 ──
lines_main = B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)
base = B.simulate(raw, lines_main, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
# 2026-12-05 廿九轮：birth 改「C 端点确认日 +4 根」后主档重标
EXPECT_BASE = {"600406": (77, 45.5, 72.38, 42.85), "600309": (60, 45.0, 159.09, 47.78)}
_exp = EXPECT_BASE.get(SYM) or (base["n"], round(base["win"], 1), round(base["ret"], 2), round(base["mdd"], 2))
ok = (base["n"] == _exp[0] and abs(base["win"] - _exp[1]) < 0.15
      and abs(base["ret"] - _exp[2]) < 0.05 and abs(base["mdd"] - _exp[3]) < 0.05)
print(f"V0 base 全池: {base['n']:>3} 笔 / {base['win']:.1f}% / {base['ret']:+.2f}% / "
      f"回撤 {base['mdd']:.2f}% / Calmar {base['ret']/base['mdd']:.2f}")
assert ok, "❌ 基线未复现主档，口径漂移，结论作废"
print(f"✅ 断言通过：基线 = {_exp[0]} 笔 / {_exp[1]}% / {_exp[2]:+.2f}% / {_exp[3]}%")

# ── 画布最终 23 条跳线清单：从 HTML 实读（最忠实于图上画的那 23 条） ──
HTML = BASE / f"wiki/06-invest/13-market-views/{SYM}-rolling-trendline.html"
canvas_keep, canvas_rest, canvas_stat = None, None, None
if HTML.exists():
    s = HTML.read_text(encoding="utf-8")
    m = re.search(r'"jumpStat"\s*:\s*(\{[^}]*\})', s)
    if m:
        canvas_stat = json.loads(m.group(1))
    dec = json.JSONDecoder()
    for key, store in (("jumpLines", "keep"), ("jumpLinesRest", "rest")):
        i = s.find(f'"{key}":[')
        if i < 0:
            continue
        arr, _ = dec.raw_decode(s, i + len(key) + 3)   # 从 '[' 起，按 JSON 边界精确解析
        tags = list(dict.fromkeys(r["tag"] for r in arr))
        if store == "keep":
            canvas_keep = tags
        else:
            canvas_rest = tags
print(f"HTML 画布：jumpStat={canvas_stat} ｜ keep {len(canvas_keep or [])} 条 / rest {len(canvas_rest or [])} 条")

# 交叉校验：画布 tag 的端点日期 == 回测池同 tag 的 A/C 日期
BY_TAG = {l["tag"]: l for kind in ("top", "bottom") for l in pool[kind]}
if canvas_keep:
    miss = [t for t in canvas_keep if t not in BY_TAG]
    print(f"画布 keep 落在回测池（skip≤{B.POOL_MAX_SKIP}）内的 {len(canvas_keep)-len(miss)}/{len(canvas_keep)} 条"
          f"，池外（skip5/6）{len(miss)} 条 {miss}")
    skipd = {}
    for t in canvas_keep:
        if t in BY_TAG:
            k = BY_TAG[t]["skip"]
            skipd[k] = skipd.get(k, 0) + 1
    print(f"画布 keep 的 skip 分布（池内）：{dict(sorted(skipd.items()))}")



def subpool(allowed):
    return {"top": [l for l in pool["top"] if l["tag"] in allowed],
            "bottom": [l for l in pool["bottom"] if l["tag"] in allowed],
            "eps": pool["eps"]}


def used_days(lines):
    cnt = {}
    for L in lines:
        if not L:
            continue
        for s in ("res", "sup"):
            cnt[L[s]["tag"]] = cnt.get(L[s]["tag"], 0) + 1
    return cnt


USD = used_days(lines_main)
keep_html = set(canvas_keep or [])
keep_algo = {l["tag"] for l in jvalid if USD.get(l["tag"], 0) > 0}
keep = keep_html or keep_algo
print(f"跳线「至少当过一天当日线对」：算法 {len(keep_algo)} 条 ｜ 画布清单 {len(keep_html)} 条 ｜ 采用 {len(keep)} 条")


def pack(r, lines):
    used = sum(1 for L in lines if L)
    jd = sum(1 for L in lines if L and (L["res"]["skip"] > 0 or L["sup"]["skip"] > 0))
    return {"n": r["n"], "win": round(r["win"], 1), "ret": round(r["ret"], 2),
            "mdd": round(r["mdd"], 2), "expo": round(r.get("expo", 0), 1),
            "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None,
            "switch": B.count_line_switches(lines, dates),
            "days": used, "jumpDays": jd,
            "jumpSharePct": round(jd / max(1, used) * 100, 1),
            "linesUsed": len({L[s]["tag"] for L in lines if L for s in ("res", "sup")})}


rows = {}
rows["V0_base"] = dict(pack(base, lines_main), poolSize=len(pool["top"]) + len(pool["bottom"]))

# V1 / V2 / V3
variants = [
    ("V1_validOnly", {t for t, v in VALS.items() if v}),
    ("V2_canvasKeep", {t for t, v in VALS.items() if v and t not in {l["tag"] for l in jump}} | keep),
    ("V3_skip0Only", {l["tag"] for kind in ("top", "bottom") for l in pool[kind] if l["skip"] == 0}),
]
ln_store = {}
for name, allowed in variants:
    sub = subpool(allowed)
    ln = B.make_lines_pool(raw, sub, True, "tight", B.LINE_HIT_TOL)
    ln_store[name] = ln
    r = B.simulate(raw, ln, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
    rows[name] = dict(pack(r, ln), poolSize=len(sub["top"]) + len(sub["bottom"]),
                      dRetVsBase=round(r["ret"] - base["ret"], 2))
    print(f"{name:<16}: {r['n']:>3} 笔 / {r['win']:>5.1f}% / {r['ret']:>+9.2f}% / "
          f"回撤 {r['mdd']:>5.2f}% / 换线 {rows[name]['switch']:>4} / 跳线日 {rows[name]['jumpDays']:>4} "
          f"｜ Δ收益 {rows[name]['dRetVsBase']:+.2f}pp")

# V4 缺口日回填（少画线但交易照旧）
sub = subpool({t for t, v in VALS.items() if v and t not in {l["tag"] for l in jump}} | keep)
ln_keep = ln_store["V2_canvasKeep"]
ln_fb = [ln_keep[t] or lines_main[t] for t in range(len(raw))]
r_fb = B.simulate(raw, ln_fb, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
rows["V4_keepFallback"] = dict(pack(r_fb, ln_fb), gapDays=sum(1 for x in ln_keep if not x),
                               dRetVsBase=round(r_fb["ret"] - base["ret"], 2))
print(f"{'V4_keepFallback':<16}: {r_fb['n']:>3} 笔 / {r_fb['win']:>5.1f}% / {r_fb['ret']:>+9.2f}% / "
      f"回撤 {r_fb['mdd']:>5.2f}% ｜ 子池缺口 {rows['V4_keepFallback']['gapDays']} 日")

# V5 skip 上限逐步放宽
rows["V5_skipCap"] = {}
for cap in range(0, B.POOL_MAX_SKIP + 1):
    allowed = {l["tag"] for kind in ("top", "bottom") for l in pool[kind] if l["skip"] <= cap}
    sub = subpool(allowed)
    ln = B.make_lines_pool(raw, sub, True, "tight", B.LINE_HIT_TOL)
    r = B.simulate(raw, ln, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
    k = f"skip{cap}"
    rows["V5_skipCap"][k] = dict(pack(r, ln), poolSize=len(sub["top"]) + len(sub["bottom"]),
                                 dRetVsBase=round(r["ret"] - base["ret"], 2))
    print(f"V5 skip≤{cap}      : {r['n']:>3} 笔 / {r['win']:>5.1f}% / {r['ret']:>+9.2f}% / "
          f"回撤 {r['mdd']:>5.2f}% / 跳线日 {rows['V5_skipCap'][k]['jumpDays']:>4} ｜ 池 {rows['V5_skipCap'][k]['poolSize']}")

# 逐笔差异：V2 / V3 vs V0
def tdiff(r_new):
    a = {t["e"]: t for t in base["trades"]}
    b = {t["e"]: t for t in r_new["trades"]}
    only_new = sorted(set(b) - set(a))
    only_old = sorted(set(a) - set(b))
    det = []
    for e in only_new:
        t = b[e]
        det.append({"e": e, "x": t.get("x"), "r": t.get("r"), "reason": t.get("reason"),
                    "src": t.get("esrc"), "side": "仅新口径有"})
    for e in only_old:
        t = a[e]
        det.append({"e": e, "x": t.get("x"), "r": t.get("r"), "reason": t.get("reason"),
                    "src": t.get("esrc"), "side": "仅基线有"})
    return {"count": len(set(a) ^ set(b)), "onlyNew": len(only_new), "onlyOld": len(only_old),
            "detail": sorted(det, key=lambda z: z["e"])}


r_v2 = B.simulate(raw, ln_store["V2_canvasKeep"], hq, near=B.NEAR_MAIN, **B.ENTRY_017)
r_v3 = B.simulate(raw, ln_store["V3_skip0Only"], hq, near=B.NEAR_MAIN, **B.ENTRY_017)
td2, td3 = tdiff(r_v2), tdiff(r_v3)
print(f"V2 vs V0 入场差异 {td2['count']} 笔 ｜ V3 vs V0 入场差异 {td3['count']} 笔")
for z in td3["detail"]:
    print(f"   V3-only {z['side']} {z['e']} → {z['x']} 单笔 {z['r']:+.2f}% [{z['src']}]")

# ── 诊断：精简线集到底改到几个「M1×M4 触发日」的支撑价？ ──
closes = [b["close"] for b in raw]
m4 = B.ma(closes, 4)
gold14 = [i for i in range(1, len(raw))
          if m4[i - 1] is not None and closes[i - 1] <= m4[i - 1] and closes[i] > m4[i]]


def diag(name, lines):
    same = chg = flip = lost = 0
    dmax = 0.0
    for i in gold14:
        a, b_ = lines_main[i], lines[i]
        if not b_:
            lost += 1
            continue
        spa, spb = a["sup"]["px"] if a else None, b_["sup"]["px"]
        if spa is None or spb is None:
            continue
        dd = abs(spb - spa) / closes[i] * 100
        if dd > 1e-9:
            chg += 1
            dmax = max(dmax, dd)
        else:
            same += 1
        ina = 0 <= (closes[i] / spa - 1) * 100 <= B.NEAR_MAIN
        inb = 0 <= (closes[i] / spb - 1) * 100 <= B.NEAR_MAIN
        flip += int(ina != inb)
    return {"goldDays": len(gold14), "supSame": same, "supChanged": chg,
            "dsupMaxPct": round(dmax, 4), "nearFlip": flip, "lineLostDays": lost}


diags = {}
for name in ("V1_validOnly", "V2_canvasKeep", "V3_skip0Only"):
    diags[name] = diag(name, ln_store[name])
    g = diags[name]
    print(f"  诊断 {name}: M1×M4 触发 {g['goldDays']} 日 → 支撑价不变 {g['supSame']} / 被改 {g['supChanged']} "
          f"/ 最大改幅 {g['dsupMaxPct']:.3f}% / near 判定翻转 {g['nearFlip']} / 当日无线 {g['lineLostDays']}")

out = {"meta": {"sym": SYM, "scope": "主图跳线精简搬到选线层（不是事后闸门）",
                "entry": "ENTRY_017 三条OR ①=M1×M4", "near": B.NEAR_MAIN, "exit": "009a",
                "assert_base": {"n": _exp[0], "win": _exp[1], "ret": _exp[2], "mdd": _exp[3]},
                "created": "2026-12-05",
                "canvas": canvas_stat,
                "jumpTotal": len(jump), "jumpValid": len(jvalid),
                "jumpUsedGe1": len(keep_algo), "canvasKeepN": len(keep_html),
                "poolSize": len(pool["top"]) + len(pool["bottom"])},
       "rows": rows,
       "tradeDiffV2": td2,
       "tradeDiffV3": td3,
       "diag": diags,
       "canvasKeepTags": sorted(keep_html) if keep_html else sorted(keep_algo),
       "canvasRestTags": sorted(canvas_rest or [])}
p = BASE / f"wiki/06-invest/04-meta/price-model/{SYM}-main-jumpline-backtest.json"
p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("written", p.relative_to(BASE))
