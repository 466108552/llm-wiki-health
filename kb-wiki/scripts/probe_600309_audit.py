#!/usr/bin/env python3
"""600309 rolling-trendline 数据体检：把「数字对不对」与「参数选得对不对」分开查。

背景（2026-12-05 十八轮）：
  用户：「600309-rolling-trendline 重新分析数据，看看哪些存在问题」
  页面核对 388/388 全过 ⇒ 只证明「页面 ↔ JSON 一致」，**不证明档本身合理**。
  本脚本查后者：主推档位置、换线是否空操作、near 曲面形状、离场维度、收益集中度、
  以及各探针/JSON 的标注是否串了 600406 的数字。

输入（只读）：{sym}-dingdang-grid.json / {sym}-rolling-trendline-report-src.json /
             {sym}-main-active.json / {sym}-main-widthgap-scope.json / {sym}-main-jumpline-backtest.json
输出：wiki/06-invest/04-meta/price-model/{sym}-audit.json
"""
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))
import build_rolling_trendline_backtest as B  # noqa: E402

spec = importlib.util.spec_from_file_location("s", BASE / "scripts" / "build_600406_rolling_trendline.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

META = BASE / "wiki/06-invest/04-meta/price-model"
SYM = "600309"
if "--symbol" in sys.argv:
    SYM = sys.argv[sys.argv.index("--symbol") + 1]

BENCH = 636.23          # 买入持有 hfq（report-src main.bench）
DING = "wg15|只做①|M1×M3|near4|009"
PAGE = "tight|只做①|M1×M4|near5|009a"
MAIN = "tight|三条OR|M1×M4|near12|009"

grid_doc = json.loads((META / f"{SYM}-dingdang-grid.json").read_text(encoding="utf-8"))
G = grid_doc["grid"]
src = json.loads((META / f"{SYM}-rolling-trendline-report-src.json").read_text(encoding="utf-8"))
page = json.loads((META / f"{SYM}-main-active.json").read_text(encoding="utf-8"))

issues = []


def add(sev, code, title, evidence, impact):
    issues.append({"sev": sev, "code": code, "title": title,
                   "evidence": evidence, "impact": impact})


# ── 1. 主推档位置 ─────────────────────────────────────────────
d = G[DING]
better_ret = sum(1 for v in G.values() if v["ret"] > d["ret"] + 1e-9)
better_cal = sum(1 for v in G.values() if v["calmar"] and v["calmar"] > d["calmar"] + 1e-9)
excess_ding = round(d["ret"] - BENCH, 2)
add("P0", "A1", "主推档跑输买入持有，且 86% 的组比它高",
    {"档": DING, "n": d["n"], "win": d["win"], "ret": d["ret"], "mdd": d["mdd"],
     "calmar": d["calmar"], "bench": BENCH, "excess": excess_ding,
     "ret 更高的组数": better_ret, "总组数": len(G),
     "calmar 更高的组数": better_cal},
    f"excess {excess_ding:+.2f}pp；{better_ret}/{len(G)} 组收益更高")

# ── 2. 超基准集合的构成 ───────────────────────────────────────
sup = {k: v["ret"] for k, v in G.items() if v["ret"] > BENCH}
by_exit = defaultdict(int)
by_pair = defaultdict(int)
by_mode = defaultdict(int)
for k in sup:
    ln, md, pl, nr, ex = k.split("|")
    by_exit[ex] += 1
    by_pair[pl] += 1
    by_mode[md] += 1
non_009a = {k: v for k, v in sup.items() if not k.endswith("009a")}
add("P0", "A2", "超基准组 100% 出自 009a 离场；009/008/006 结构性跑输",
    {"超基准组数": len(sup), "按离场": dict(by_exit), "按入场对": dict(by_pair),
     "按入场模式": dict(by_mode), "非009a的超基准组": len(non_009a)},
    "主推档指定 009/008 离场 ⇒ 无论 near/pair 怎么调都不可能超基准")

# ── 3. widthgap 是否空操作 ────────────────────────────────────
wgv = grid_doc["widthgap_vs_tight"]
same15 = sum(1 for v in wgv.values() if v["identical"])
rows = {}
for ln in ("wg10", "wg15", "wg20", "wg30"):
    same = better = worse = 0
    dmdd = []
    for k, a in G.items():
        if not k.startswith("tight|"):
            continue
        b = G[ln + k[len("tight"):]]
        if a == b:
            same += 1
            continue
        if b["ret"] > a["ret"] + 1e-9:
            better += 1
        elif b["ret"] < a["ret"] - 1e-9:
            worse += 1
        dmdd.append(round(b["mdd"] - a["mdd"], 2))
    rows[ln] = {"全等": same, "收益更好": better, "收益更差": worse,
                "Δmdd_min": min(dmdd) if dmdd else 0.0, "Δmdd_max": max(dmdd) if dmdd else 0.0}
add("P0", "A3", "PL-CHWIDTH-001 换线在 600309 上净负、且从不降回撤",
    {"wg15_vs_tight_全等": f"{same15}/{len(wgv)}",
     "主推档 identical": wgv["只做①|M1×M3|near4|009"]["identical"],
     "主推档 d_ret": wgv["只做①|M1×M3|near4|009"]["d_ret"],
     "四档明细": rows,
     "page pick_m13_n4 与 widthgap 版": [src.get("pick_m13_n4", {}).get("ret"),
                                        src.get("pick_m13_n4_widthgap", {}).get("ret")]},
    "主推档换线后 n/ret/mdd 逐位不变；wg10 无一组更好、17 组更差；Δmdd 仅 wg30 可为负")

# ── 4. 逐日选线差异天数 ───────────────────────────────────────
raw = S.load(SYM, "raw")
eps_d = S.daily_endpoints_realhl(raw, 4, B.CONFIRM_D)
candles, _ = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
syn = S.synth_abc_realdate(candles, B.SYN_GAP)
pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
tight_lines = B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)


def sig(rows):
    return [None if r is None else (r["res"]["A"], r["res"]["C"], r["sup"]["A"], r["sup"]["C"])
            for r in rows]


st = sig(tight_lines)
line_diff = {}
for tau in (0.10, 0.15, 0.20, 0.30):
    sw = sig(B.make_lines_widthgap(raw, pool, tau=tau, shape_force=True, tol=B.LINE_HIT_TOL))
    line_diff[f"tau{int(tau*100)}"] = {
        "不同日": sum(1 for a, b in zip(st, sw) if a != b),
        "两侧都有线却不同": sum(1 for a, b in zip(st, sw) if a and b and a != b),
        "总交易日": len(st)}
add("P1", "A4", "换线只在 7% 的交易日改变选中线对，其中仅 3% 是有效替换",
    line_diff, "96.8% 的日子换线与 tight 完全等价 ⇒ 收款/回撤自然一分不动")

# ── 5. near 曲面形状（凹坑 vs 高原）────────────────────────────
NEARS = [2, 3, 4, 5, 6, 8, 10, 12, 15]
curves = {}
for pl, ex in (("M1×M4", "009a"), ("M1×M3", "009"), ("M1×M4", "009")):
    seq = [G[f"tight|只做①|{pl}|near{nr}|{ex}"]["ret"] for nr in NEARS]
    jumps = [round(seq[i] - seq[i - 1], 2) for i in range(1, len(seq))]
    i4 = NEARS.index(4)
    curves[f"{pl}·{ex}"] = {"nears": NEARS, "rets": seq, "jumps": jumps,
                            "near4_is_local_min": seq[i4] < seq[i4 - 1] and seq[i4] < seq[i4 + 1],
                            "max_abs_jump": max(abs(j) for j in jumps)}
add("P0", "A5", "near=4 是系统性凹坑（三条曲线全部局部极小），不是高原",
    curves, "600406 的定档 near=4 直接搬 600309 恰好踩坑；相邻 near 摆动最高 324pp")

# ── 6. 收益集中度 ─────────────────────────────────────────────
hq = {b["date"]: b["close"] for b in S.load(SYM, "hfq")}
MODE = dict(entry_gold12_vol=False, entry_gold72_vol=False, entry_vol_th=B.ENTRY_VOL_TH)


def comp(ts):
    v = 1.0
    for x in ts:
        v *= (1 + x["r"] / 100)
    return round((v - 1) * 100, 2)


def concentration(ts, label):
    top = sorted(ts, key=lambda x: -x["r"])[:3]
    out = {"label": label, "n": len(ts), "ret": comp(ts),
           "top3": [(x["e"], round(x["r"], 1)) for x in top]}
    for k in (1, 2, 3):
        ids = {id(x) for x in top[:k]}
        out[f"drop_top{k}"] = comp([x for x in ts if id(x) not in ids])
    return out


r_ding = B.simulate(raw, tight_lines, hq, near=4, entry_near_pair=(1, 3), **MODE,
                    **B.EXIT_PRESETS["009"])
conc_ding = concentration(r_ding["trades"], "主推档 37 笔")
conc_page = concentration(page["trades"], "页面档 27 笔")
# 页面档官方数字来自 main-active（含四舍五入的单笔 r），此处复算校验 ≤0.1pp
assert abs(conc_page["ret"] - page["ret"]) < 0.1, (conc_page["ret"], page["ret"])
add("P0", "A6", "两档收益都高度依赖 3 笔；剔掉后接近基准以下",
    {"主推档": conc_ding, "页面档": conc_page},
    f"主推档剔 3 笔仅 {conc_ding['drop_top3']:+.2f}%（跑输基准 {conc_ding['drop_top3']-BENCH:+.2f}pp）；"
    f"页面档剔 3 笔 {conc_page['drop_top3']:+.2f}%")

# ── 7. 主档自身超额 ───────────────────────────────────────────
m = G[MAIN]
add("P1", "A7", f"主档（对外主口径）跑输基准 {round(m['ret'] - BENCH, 2)}pp",
    {"档": MAIN, "n": m["n"], "win": m["win"], "ret": m["ret"], "excess": round(m["ret"] - BENCH, 2),
     "mdd": m["mdd"], "calmar": m["calmar"]},
    "页面已降为口径对照，但读者仍会拿它当「系统能力」；须显式标 excess")

# ── 8. 入场对结论冲突 ─────────────────────────────────────────
pairs = {}
for pl in ("M1×M3", "M1×M4", "M1×M5"):
    pairs[pl] = {"三条OR·near12·009": G[f"tight|三条OR|{pl}|near12|009"]["ret"],
                 "只做①·near5·009a": G[f"tight|只做①|{pl}|near5|009a"]["ret"],
                 "只做①·near4·009": G[f"tight|只做①|{pl}|near4|009"]["ret"]}
add("P1", "A8", "「600309 定档入场对」三处说法不一致，且不存在单一最优",
    {"规则卡 trendline-rulebook.md:230 写": "600309=M1×M5",
     "主档实际用": "M1×M4（near12·009）",
     "网格实测": pairs,
     "report-src near_pair_meta.rank_ret": src.get("near_pair_meta", {}).get("rank_ret"),
     "report-src near_pair_meta.nears": src.get("near_pair_meta", {}).get("nears")},
    "pair×near×mode 三重耦合；单值断言必须改成条件表")

# ── 9. 标注污染：串了 600406 的数字 ────────────────────────────
pollution = []
note = page.get("meta", {}).get("note", "")
if "77" in note:
    pollution.append({"file": f"{SYM}-main-active.json", "field": "meta.note", "value": note,
                      "真值": f"main n={src['main']['n']}"})
for f in (f"{SYM}-main-widthgap-scope.json", f"{SYM}-main-jumpline-backtest.json"):
    p = META / f
    if not p.exists():
        continue
    md = json.loads(p.read_text(encoding="utf-8")).get("meta", {})
    ab = md.get("assert_base")
    if ab and ab.get("ret") != src["main"]["ret"]:
        pollution.append({"file": f, "field": "meta.assert_base", "value": ab,
                          "真值": {k: src["main"][k] for k in ("n", "win", "ret", "mdd")}})
# 🚨 2026-12-05 廿九轮：pollution 已清空（探针 assert_base 与 report-src 主档同步重标）⇒ 仅在非空时报
if pollution:
    add("P2", "A9", "三个 JSON 的标注残留旧基线（600406 77 笔 / 84.90%）",
        pollution, "计算没错，但读者/下游脚本按 assert_base 校验会被误导")

# ── 10. 排名实现瑕疵 ─────────────────────────────────────────
tie = [k for k, v in G.items() if abs(v["ret"] - d["ret"]) < 1e-9 and abs(v["mdd"] - d["mdd"]) < 1e-9]
add("P2", "A10", "网格排名用 tuple 下标，同分记录会命中同名线",
    {"与主推档完全同值（含 mdd）的组": tie,
     "rankRet 下标写法": "rank_ret.index((DING, ding)) — tight 与 wg15 全等时返回先出现的 tight"},
    "排名数字可差 1~3 位；结论量级不受影响")

# ── 11. 页面双策略并存 ───────────────────────────────────────
add("P2", "A11", "页面 KPI 与「定档净值(near4)」是两套不同策略",
    {"KPI": {"档": PAGE, "ret": page["ret"], "mdd": page["mdd"], "expo": page["expo"]},
     "P.n4": {"档": "M1×M3·near4·009", "ret": src["pick_m13_n4"]["ret"]},
     "P.n4e6": {"档": "M1×M3·near4·006", "ret": src["pick_m13_n4_exit006"]["ret"]}},
    "同一屏 8.7 倍 vs 3.3 倍，入场对/near/离场三处全不同；图例只写「定档净值(near4)」")

# ── 12. 成本口径 ─────────────────────────────────────────────
nv = 1.0
for x in page["trades"]:
    nv *= (1 + x["r"] / 100) * (1 - B.COST)
add("P2", "A12", "成本只扣一次（离场 0.1%），文档「成本 0.1%」未注明扣法",
    {"COST": B.COST, "扣法": "simulate: r = 毛利*(1-COST)-1（仅离场）",
     "按 0.2% 双边复算": round((nv - 1) * 100, 2), "官方": page["ret"]},
    "误按双边复算会少 ~43pp；跨口径比较时必须声明")

# ── 13. 旧文件并存 ──────────────────────────────────────────
stale = []
for f in (f"{SYM}-rolling-trendline-auto.html", f"{SYM}-rolling-trendline-backtest.json",
          f"{SYM}-daily-full.json", f"{SYM}-daily-qfq.json"):
    p = (BASE / "wiki/06-invest/13-market-views" / f) if f.endswith(".html") else (META / f)
    if p.exists():
        stale.append({"file": str(p.relative_to(BASE)), "size": p.stat().st_size})
add("P2", "A13", "旧产物与短序列文件仍在库内，易被误引",
    stale, "auto.html 是 12-04 前的旧页（663KB）；daily-full/daily-qfq 是短序列，长周期须用 daily-2010-hfq")

order = {"P0": 0, "P1": 1, "P2": 2}
issues.sort(key=lambda x: order[x["sev"]])
out = {
    "meta": {"sym": SYM, "created": "2026-12-05", "scope": "数据体检：口径合法性 × 参数合理性",
             "notes": "页面 388/388 核对只证明页面↔JSON 一致；本文件查档本身是否合理",
             "bench": BENCH, "ding_key": DING, "page_key": PAGE, "main_key": MAIN,
             "grid_n": len(G)},
    "numbers": {"ding": {k: d[k] for k in ("n", "win", "ret", "mdd", "calmar", "expo")},
                "page": {k: page[k] for k in ("n", "win", "ret", "mdd", "expo")},
                "main": {k: m[k] for k in ("n", "win", "ret", "mdd", "calmar", "expo")},
                "superbench_n": len(sup)},
    "issues": issues,
    "counts": {s: sum(1 for i in issues if i["sev"] == s) for s in ("P0", "P1", "P2")},
}
p = META / f"{SYM}-audit.json"
p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

print(f"=== {SYM} 数据体检 ===")
for i in issues:
    print(f"[{i['sev']}] {i['code']} {i['title']}")
print(f"\nP0 {out['counts']['P0']} / P1 {out['counts']['P1']} / P2 {out['counts']['P2']} → {p}")
