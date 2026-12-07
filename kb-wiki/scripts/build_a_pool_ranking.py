#!/usr/bin/env python3
"""质地 A 池 · 专属排序页（2026-12-06，用户「将 stock-quality-a-pool 所有的票就加入排序」）。

**零口径重算**：不重新算档位、不新增取数。直接消费 `stock-worth-now/ranking.json` 的
`ranked`（档位已由 `rank_stocks_now.py` 按事前写死口径算好），筛 `q_grade=="A"` 的全部票
（样本数随上游硬否决变化：2026-12-06 V4 治理闸剔除 920593 后 26 → 25），
沿用其原生排序键（档位 → 质地分位降 → 价格分位升 → 代码），只**加全局名次 1..N**。

本页增值点 = **位移对比**：A 池详解页 (`stock-quality-a-pool.md`) 按纯十维分位降序排，
本页按「质地 × 价格」五档投资序排。位移 = 十维序名次 − 投资序名次（正数 = 投资序更靠前），
说明「同样这批票，把价格维度放进来后谁前谁后变了」——这不是新评分，是同一批票的两种切面。

守界（R1/R5/R6）：横截面相对位置，不是收益预测、不是买卖建议；技术面（九法/缠论/周线 tier）
只显示不进排序；时点标记只标注已发生事实。全部字段读自现存 JSON。

复现：`python3 scripts/build_a_pool_ranking.py`
输出：`13-market-views/stock-quality-a-ranking.md`
"""
from __future__ import annotations

import ast
import json
from datetime import date
from pathlib import Path

INV = Path("wiki/06-invest")
META = INV / "04-meta" / "price-model"
WORTH = INV / "04-meta" / "stock-worth-now" / "ranking.json"
VIEW = INV / "13-market-views" / "stock-quality-a-ranking.md"
REPORT_PY = Path("scripts/build_600406_report.py")
Q_A = 75.0  # A 档线，与 rank_stocks_now.py / build_quality_a_deepdive.py 同值


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def load_main_cfg() -> dict:
    """AST 解析 build_report 的 MAIN_CFG 字面量（零副作用，不 import 触发文件读取）。

    🚨 页面 KPI 唯一真源 = MAIN_CFG[code].expect；定档 = near/exit/entry/pair。
    """
    tree = ast.parse(REPORT_PY.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "MAIN_CFG" for t in node.targets):
            return ast.literal_eval(node.value)
    return {}


def sig_num(v, digits=2, plus=False):
    if v is None:
        return "—"
    fmt = f"{{:{'+' if plus else ''}.{digits}f}}"
    return fmt.format(v)


def backtest_block(code: str, main_cfg: dict) -> dict:
    """汇总单只的机器定档 / 页面收益 / 回测 / 前视 / verify。

    数据源（全部已落盘，缺则留「—」，不猜数）：
      - 定档/页面收益：MAIN_CFG[code]（near/exit/entry/expect/mdd）
      - 回测基线/前视：{code}-lookahead.json 的 baseline + L1_wf.delta_ret + L3_converged + L4_next_open
      - verify：{code}-page-verify.json summary（bad 合计）
    """
    out = {"near": "—", "exit": "—", "entry": "—", "ret": "—",
           "n": "—", "win": "—", "mdd": "—", "delta": "—", "conv": "—", "verify": "—", "page": False}
    c = main_cfg.get(code)
    if c:
        n = c["expect"][0]
        # 🚨 0 笔占位档（如 301606 全档无正收益）：明确标注，禁读作 +0.00% 可用收益
        if n == 0:
            out["entry"] = out["near"] = out["exit"] = "无可用档"
            out["ret"] = "—"
            out["page"] = False
        else:
            out["near"] = c["near"]
            out["exit"] = c["exit"]
            out["entry"] = "三条OR" if c.get("entry") == "or3" else "只做①"
            out["ret"] = sig_num(c["expect"][1], 2, plus=True)
            out["mdd"] = sig_num(c.get("expect_mdd"), 2)
            out["page"] = True
    lh = META / f"{code}-lookahead.json"
    if lh.exists() and out["page"]:  # 0 笔占位档不读旧 lookahead，避免与「无可用档」混杂
        d = load(lh)
        b = d.get("baseline") or {}
        if b:
            out["n"] = b.get("n", "—")
            out["win"] = sig_num(b.get("win"), 1)
            if out["mdd"] == "—":
                out["mdd"] = sig_num(b.get("mdd"), 2)
        l1 = d.get("L1_wf") or {}
        if "delta_ret" in l1:
            out["delta"] = sig_num(l1["delta_ret"], 1, plus=True)
        out["conv"] = "收敛" if d.get("L3_converged") else "未收敛"
        l4 = d.get("L4_next_open") or {}
        if l4:
            dv = l4.get("delta_ret") or l4.get("delta")
            if dv is not None:
                out["next_open"] = sig_num(dv, 1, plus=True)
    vf = META / f"{code}-page-verify.json"
    if vf.exists() and out["page"]:
        s = load(vf).get("summary") or {}
        n = sum(x.get("n", 0) for x in s.values())
        bad = sum(x.get("bad", 0) for x in s.values())
        out["verify"] = f"{n}/{n-bad}" if n else "—"
    return out


def sample_best_block(code: str, main_cfg: dict) -> dict:
    """样本内 72 组网格收益最高档（全样本收益冠军）——**本页横比统一口径**。

    数据源：{code}-main-best-grid.json 的 rankRet[0] + grid[key]（零口径重算）。
    🚨 用户要求「所有数据都用样本内最高档比较，否则不公平」：统一了参数口径
    （各票都取各自最优），但引入**新的不公平**——笔数 2~113 差 56×、事后择优含
    前视过拟合。故必须配 `flag` 笔数分层读，禁当收益预测、禁当实盘可用档。
    """
    out = {"key": "—", "entry": "—", "near": "—", "exit": "—", "n": "—",
           "win": "—", "ret": "—", "mdd": "—", "calmar": "—", "flag": "—",
           "delta": "—", "mn": "—", "_dv": None, "_n": None, "_ret": None, "_mdd": None}
    p = META / f"{code}-main-best-grid.json"
    if not p.exists():
        return out
    d = load(p)
    rank, grid = d.get("rankRet") or [], d.get("grid") or {}
    if not rank or rank[0] not in grid:
        return out
    key, v = rank[0], grid[rank[0]]
    parts = key.split("|")  # tight|三条OR|near8|006
    entry_part = parts[1] if len(parts) > 1 else ""
    n, ret, mdd, cal = v.get("n"), v.get("ret"), v.get("mdd"), v.get("calmar")
    out.update({
        "key": key,
        "entry": "三条OR" if "三条OR" in entry_part else ("只做①" if "只做①" in entry_part else entry_part),
        "near": (parts[2] if len(parts) > 2 else "").replace("near", ""),
        "exit": parts[3] if len(parts) > 3 else "",
        "n": n if n is not None else "—",
        "win": sig_num(v.get("win"), 1),
        "ret": sig_num(ret, 2, plus=True),
        "mdd": sig_num(mdd, 2),
        "calmar": sig_num(cal, 2),
        "_n": n, "_ret": ret, "_mdd": mdd,
    })
    # 🚨 笔数分层：口径统一 ≠ 真公平，必须让读者一眼看到小样本/DD0 虚高（可叠加）
    flags = []
    if n == 0:
        out["entry"] = out["near"] = out["exit"] = "无可用档"
        flags.append("无可用档")
    else:
        # 笔数分档互斥（小/中/足），DD0 作为可叠加风险
        if n < 10:
            flags.append("⚠️小样本")
        elif n >= 50:
            flags.append("样本较足")
        else:
            flags.append("中等样本")
        if mdd == 0:
            flags.append("⚠️DD0")
    out["flag"] = "+".join(flags)
    c = main_cfg.get(code)
    if c and c["expect"][0] > 0:
        out["mn"] = c["expect"][0]
        dv = (ret or 0) - c["expect"][1]
        out["_dv"] = dv
        out["delta"] = sig_num(dv, 1, plus=True)
    return out


def num(v):
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.1f}"
    return str(v)


def short_flags(x: dict) -> str:
    """时点标记只取代码前缀，详情回链 A 池详解页。"""
    out = []
    for f in x.get("flags", []):
        tag = f.split("(")[0].split("/")[0]
        if tag and tag not in out:
            out.append(tag)
    return " ".join(out) if out else "—"


def main():
    worth = load(WORTH)
    recs = worth["ranked"]

    # A 池 = ranked 中 q_grade=A 的全部票，沿用原生顺序（档位→质地降→价格升→代码）
    # 🚨 样本数随上游硬否决变化：2026-12-06 V4 治理闸剔除 920593 后 26 → 25，禁写死。
    pool = [x for x in recs if x.get("q_grade") == "A"]
    N = len(pool)
    assert N >= 1, f"A 池为空，检查上游 rank_stocks_now.py"

    # 十维序（A 池详解页口径：纯 fund_pct 降序）
    ten_dim = sorted(pool, key=lambda x: -(x.get("fund_pct") or 0))
    ten_rank = {x["code"]: i for i, x in enumerate(ten_dim, 1)}

    # 🚨 本页统一口径 = 样本内最高档（用户「所有数据都用样本内最高档比较，否则不公平」）
    # 机器定档保留为 §4 对照，不参与排序、不作主比较口径。
    main_cfg = load_main_cfg()
    sb = {x["code"]: sample_best_block(x["code"], main_cfg) for x in pool}
    bt = {x["code"]: backtest_block(x["code"], main_cfg) for x in pool}

    L = []

    # ---- frontmatter ----
    L += [
        "---",
        f'title: "质地 A 池 · 投资价值排序（{N} 只，回测统一样本内最高档）"',
        "aliases: [A池排序, 质地A池排名, A档投资价值序, A池样本内最高, A池统一档回测]",
        "tags: [kind:view, invest:foundation, qk:applied, freq:week]",
        "cssclasses: [sticky-table]",
        f"created: {date.today()}",
        f"updated: {date.today()}",
        "status: published",
        "type: view",
        "layer: L5",
        "domain: general",
        "member: family",
        "confidence: medium",
        "---",
        "",
        f"# 质地 A 池 · 投资价值排序（{N} 只，回测统一样本内最高档）",
        "",
        f"> [!NOTE] 把 [[wiki/06-invest/13-market-views/stock-quality-a-pool|质地 A 池详解]]的 {N} 只，"
        "按 [[wiki/06-invest/13-market-views/stock-worth-now|当下值得投资排序]]的「质地 × 价格」五档"
        f"**排出全局名次 1–{N}**；**全页回测统一用「样本内最高档」**（每只票各自 72 组网格收益冠军）——"
        "用户口径：各票机器定档参数不同（only1/or3、near 2~15），不统一则横比不公平。"
        "机器定档保留为 §4 对照。🚨 口径统一只解决了参数不一致，**仍未消除事后择优与笔数差异**（2~113 笔），"
        "收益数字**不是收益预测，也不是买卖建议**（R1/R5/R6）。",
        "",
        "## 1. 口径（零重算，与本源逐项一致）",
        "",
        "| 项 | 口径 |",
        "|---|---|",
        f"| 样本 | `stock-worth-now/ranking.json` 中 `q_grade=A`（`fund_pct`≥75）的 {N} 只（V4 治理闸剔除公司主体立案票；本源 as_of 见下） |",
        "| 排序键 | 档位 → 质地分位降 → 价格分位升 → 代码（与本源 ranked 逐位一致） |",
        f"| 全局名次 | 1–{N}，按上述排序键顺序编号 |",
        "| 十维序 | A 池详解页口径：纯 `fund_pct` 降序（不含价格） |",
        "| 位移 | 十维序名次 − 投资序名次；正数 = 加入价格维度后更靠前 |",
        "| 技术面 | 九法/缠论/周线 tier **只显示不进排序**（R5 描述器非预测器） |",
        "| 法律风险 | 来自本源 `legal_level`：**L1 已在本源回避出池**；L2 本源降一级、L3 只标注；明细见 [[wiki/06-invest/13-market-views/stock-legal-rank|法律风险事件登记]] |",
        "| **回测统一口径** | **全页（§2 定档/收益列 + §3 主表）取 `*-main-best-grid.json` 的 `rankRet[0]`**：每票 72 组网格收益冠军，参数各自最优，**只显示不进排序** |",
        "| 笔数分层 | 样本内最高档按笔数标 `⚠️小样本`(<10) / `⚠️DD0` / `中等` / `样本较足`(≥50)；口径统一≠真公平 |",
        "| 机器定档（对照） | §4 保留 `MAIN_CFG` + `*-lookahead.json` + `*-page-verify.json` 三判据稳健档作对照，**非本页主比较口径**；near/exit/entry 禁跨标搬（PL-TRENDROLL-001） |",
        f"| 源数据 | `as_of {worth.get('meta', {}).get('src_as_of', '—')}` |",
        "",
        f"## 2. 全局名次（1–{N}，质地 × 价格投资序）",
        "",
        "> **定档/收益列 = 该票样本内最高档**（72 组收益冠军，各票参数统一取各自最优），"
        "逐标回测明细见 [[wiki/06-invest/13-market-views/stock-quality-a-ranking#3-样本内最高档--逐标回测本页主口径|§3]]；"
        "⚠️ 笔数差异与事后择优见 §3 分层标记，**不是收益预测**（R1/R5/R6）。",
        "",
        "| 名次 | 代码 | 名称 | 档位 | 质地分位 | 价格分位 | 十维序 | 位移 | 增速% | 风险 | 法律风险 | 周线 | 样本内最高档(入场/near/离场) | 收益% | 笔数 | 时点标记 |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|---|---|---|---|---:|---:|---|",
    ]
    for i, x in enumerate(pool, 1):
        tr = ten_rank[x["code"]]
        delta = tr - i
        ds = f"+{delta}" if delta > 0 else str(delta)
        s = sb[x["code"]]
        ding = f"{s['entry']}/{s['near']}/{s['exit']}" if s["entry"] != "—" else "—"
        L.append(
            f"| {i} | {x['code']} | {x['name']} | {x['tier']} | {num(x.get('fund_pct'))} | "
            f"{num(x.get('price_worst'))} | {tr} | {ds} | {num(x.get('growth'))} | "
            f"{x.get('risk_level') or '—'} | {x.get('legal_level') or '—'} "
            f"| {x.get('weekly_tier') or '—'} | {ding} | "
            f"{s['ret']} | {s['n']} | {short_flags(x)} |"
        )

    # ---- §3 样本内最高档（本页主比较口径）----
    tiny = [x for x in pool if isinstance(sb[x["code"]]["_n"], int)
            and 0 < sb[x["code"]]["_n"] < 10]
    dd0 = [x for x in pool if sb[x["code"]]["_mdd"] == 0 and (sb[x["code"]]["_n"] or 0) > 0]
    novalid = [x for x in pool if sb[x["code"]]["entry"] == "无可用档"]
    full = [x for x in pool if sb[x["code"]]["flag"] == "样本较足"]
    L += [
        "",
        "## 3. 样本内最高档 · 逐标回测（本页主口径）",
        "",
        "> [!IMPORTANT] 每只票从各自 **72 组网格**取 `rankRet[0]`（全样本收益冠军），"
        "统一以「各票样本内最优档」横比——用户口径：机器定档参数各异（only1/or3、near 2~15），"
        "不统一则横比不公平。同口径：tight 线 · M1×M4 · 成本 0.1% · hfq · 2012 起。"
        "🚨 **事后择优天然含前视与过拟合**；`笔数分层` 列标出小样本/DD0，"
        "**禁当收益预测、禁当实盘可用档、非买卖建议**（TR-18 / R1/R5/R6）。",
        "",
        "| 代码 | 名称 | 入场 | near | 离场 | 收益% | 笔数 | 胜率% | 回撤% | Calmar | 笔数分层 | 机器定档收益%(对照) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    for x in pool:
        c, s, b = x["code"], sb[x["code"]], bt[x["code"]]
        L.append(
            f"| {c} | {x['name']} | {s['entry']} | {s['near']} | {s['exit']} | "
            f"{s['ret']} | {s['n']} | {s['win']} | {s['mdd']} | {s['calmar']} | "
            f"{s['flag']} | {b['ret']} |"
        )
    L += [
        "",
        f"**{len(tiny)} 只笔数<10**（{[x['code'] for x in tiny] or '无'}）；"
        f"**{len(dd0)} 只 DD=0**（{[x['code'] for x in dd0] or '无'}）；"
        f"**{len(full)} 只笔数≥50**（样本较足）；"
        f"**{len(novalid)} 只无可用档**（{[x['code'] for x in novalid] or '无'}）。",
        "",
        "> [!WARNING] **口径统一 ≠ 真公平**：参数一致了，但笔数 2~113 差 56×、"
        "收益冠军由全样本事后挑出（含前视）。`⚠️小样本`/`⚠️DD0` 行的高收益极可能是噪声，"
        "横比时须先看笔数分层；机器定档收益列仅作对照，不参与本页比较。",
        "",
    ]

    # ---- §4 机器定档（对照，非主口径）----
    cliff = [x for x in pool if (sb[x["code"]]["_dv"] or 0) > 100]
    ok_n = sum(1 for x in pool if bt[x["code"]]["page"])
    neg_n = sum(1 for x in pool
                if isinstance(bt[x["code"]]["delta"], str)
                and bt[x["code"]]["delta"].startswith("-"))
    unconv_n = sum(1 for x in pool if bt[x["code"]]["conv"] == "未收敛")
    L += [
        "",
        "## 4. 机器定档 · walk-forward 与页面对齐（对照，非本页比较口径）",
        "",
        "> [!NOTE] 本表保留 `pick_main_config.py` 三判据稳健档（邻域极差≤50pp / 最大年占比≤55% / 正收益硬前提），"
        "**非机械选收益最高、也非用户指定**；附 walk-forward 前视核对与页面三源对齐，**仅供对照 §3 主口径**。"
        "🚨 Δ前视为负 = walk-forward 复算低于页面档；birth 未收敛 = 收益不稳定。"
        "逐标 near/exit/pair 禁跨标搬，非买卖建议。",
        "",
        "| 代码 | 名称 | 入场 | near | 离场 | 页面收益% | 笔数 | 胜率% | 回撤% | Δ前视pp | birth | verify | 页 |",
        "|---|---|---|---:|---|---:|---:|---:|---:|---:|---|---|---|",
    ]
    for x in pool:
        c, b = x["code"], bt[x["code"]]
        page = (f"[[wiki/06-invest/13-market-views/{c}-rolling-trendline|打开]]"
                if b["page"] else "—")
        L.append(
            f"| {c} | {x['name']} | {b['entry']} | {b['near']} | {b['exit']} | {b['ret']} | "
            f"{b['n']} | {b['win']} | {b['mdd']} | {b['delta']} | {b['conv']} | "
            f"{b['verify']} | {page} |"
        )
    L += [
        "",
        f"覆盖 **{ok_n}/{N}** 只正式页；**{neg_n} 只 `Δ前视<0`**、**{unconv_n} 只 birth 未收敛**；"
        f"**{len(cliff)}/{N} 只样本内最高收益超出机器定档 >100pp**（过拟合悬崖）。",
        "",
        "> [!WARNING] Δ前视 = `L1_wf.delta_ret`（walk-forward 复算 − 页面档收益），负号表示全样本结构层吃到未来信息；"
        "verify 列是页面三源对齐项数（通过/总计）。**600309 对照差**：页面档额外带 `exit1=(30,8.0)` ①仓止损、"
        "72 组网格不含此规则（同 key 页面 32 笔 +792.49% vs 网格 31 笔 +679.55%），两列口径不同不可直接比。",
        "",
    ]

    # ---- 位移解读：|位移|>=10 全部列出（避免并列截断漏项） ----
    moves = sorted(
        [(ten_rank[x["code"]] - i, x) for i, x in enumerate(pool, 1)],
        key=lambda t: (-abs(t[0]), t[1]["code"]),
    )
    moves = [m for m in moves if abs(m[0]) >= 10]
    L += [
        "",
        f"## 5. 位移 ≥10 名的 {len(moves)} 只（价格维度改变了档位）",
        "",
        "> 位移的根因是**档位差**：`价格分位` 决定落在 T1（便宜）/T2（合理）/T3（贵），"
        "而档位优先于质地分位排序。所以「质地分位很高但价格不便宜」会落到 T2/T3 而后移，"
        "「质地分位较低但价格便宜」落 T1 而前移。价格分位是档位的输入，不是独立加分项。",
        "",
        "| 代码 | 名称 | 十维序 → 投资序 | 位移 | 档位 | 价格分位 |",
        "|---|---|---|---:|---|---:|",
    ]
    for d, x in moves:
        tr = ten_rank[x["code"]]
        inv = pool.index(x) + 1
        L.append(
            f"| {x['code']} | {x['name']} | {tr} → {inv} | {d:+d} | "
            f"{x['tier']} | {num(x.get('price_worst'))} |"
        )

    L += [
        "",
        "> [!WARNING] A 档只代表「在这 131 只池子里基本面排前 25%」，不代表绝对优秀、不代表便宜、"
        "也不代表现在会涨。分数是秩分，换池会整体位移。**位移是同一批票的两种切面，不是新评分、更不是收益预测**。",
        "",
        "## 6. 来源与复现",
        "",
        "- `04-meta/stock-worth-now/ranking.json`（档位 / 质地 / 价格 / 时点标记 / 法律风险，排序唯一数据源）",
        "- `04-meta/legal-risk/legal-ranking.json`（法律风险 L1/L2/L3 机械分级，明细见 [[wiki/06-invest/13-market-views/stock-legal-rank|法律风险事件登记]]）",
        "- `04-meta/price-model/{code}-main-best-grid.json`（**§2/§3 主口径**：72 组网格 `rankRet[0]` = 样本内收益冠军）",
        "- `04-meta/price-model/{code}-picked-config.json`（机器定档三判据）",
        "- `04-meta/price-model/{code}-lookahead.json`（回测基线 / Δ前视 / birth 收敛）",
        "- `04-meta/price-model/{code}-page-verify.json`（页面三源对齐 verify）",
        "- `scripts/build_600406_report.py` 的 `MAIN_CFG`（页面 KPI 唯一真源，AST 解析无副作用）",
        "- 复现：`python3 scripts/build_a_pool_ranking.py`（读现存 JSON，零口径重算）",
        f"- 链路：`python3 scripts/build_a_pool_trendline.py`（历史 25 只完整 8 步 + 机器定档；920593 已因 V4 治理闸出池）",
        "- 本源：`python3 scripts/rank_stocks_now.py`（档位计算，口径见其 docstring）",
        "",
        "## 7. 关联",
        "",
        "- 质地 A 池详解 → [[wiki/06-invest/13-market-views/stock-quality-a-pool|质地 A 池 · 全面详细分析]]",
        "- 投资序本源 → [[wiki/06-invest/13-market-views/stock-worth-now|个股「当下值得投资」排序（质地 × 价格 五档）]]",
        "- 三榜并列 → [[wiki/06-invest/13-market-views/stock-composite-rank|知识库个股三榜并列排名]]",
        "- 结构判读 → [[wiki/06-invest/13-market-views/stock-chan-jiufa|个股九法+缠论判读]]",
        "- 逐标定档页 → [[wiki/06-invest/13-market-views/600309-rolling-trendline|滚动趋势线正式页（方法源）]]",
    ]

    VIEW.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"A 池排序页 written: {VIEW} ({len(pool)} 只, {len(L)} 行)")
    for i, x in enumerate(pool, 1):
        print(f"  {i:2} {x['code']} {x['name']:<6} {x['tier']:<8} 十维序{ten_rank[x['code']]:2} 位移{ten_rank[x['code']]-i:+d}")


if __name__ == "__main__":
    main()
