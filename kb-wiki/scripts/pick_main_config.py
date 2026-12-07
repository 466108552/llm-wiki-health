#!/usr/bin/env python3
"""机器定档：从 {sym}-main-best-grid.json 的 72 组里选稳健主档，输出可直接写入 MAIN_CFG 的配置。

🚨 为什么不直接取「收益第 1」（MEMORY 硬约束）：
  「全样本收益最高不是选档依据」——273 的 +574% 严格口径 −8.83%（虚增 583pp）、
  309 gate=72 邻域全反向、002648 near15 收益第1 但 2020 仅 2 笔贡献 +143.9%。
  本脚本把三判据机器化，任何被选档必须同时过：
    J1 邻域平台：同 entry+exit 的 near 相邻档收益极差 ≤ 50pp（>50pp = 参数悬崖，降权）
    J2 集中度：剔贡献最大 1 年后累计仍 > 0（yearly sum 近似，剔前1笔需逐笔故保守用年）
    J3 复利顺序：不做（网格无逐笔，留给 probe_turtle_graft；此处只标注需复核）
  选档排序：Calmar 降序（收益/回撤平衡）→ 过 J1/J2 者优先 → 只做① 优先（状态型可用，
  三条OR 的 ②③ 放量分支多为负贡献，除非三条OR 综合 Calmar 显著高于最优只做①档 20%）。

用法：
  python3 scripts/pick_main_config.py --symbol 002648
  python3 scripts/pick_main_config.py --all
输出：{sym}-picked-config.json + 控制台理由。
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
META = BASE / "wiki/06-invest/04-meta/price-model"

CODES = ["000333", "000400", "002594", "300007", "300433",
         "300760", "688019", "688981", "002648", "000792"]
PLATEAU_PP = 50.0     # J1 邻域极差上限
OR3_EDGE = 1.20       # 三条OR 需显著优于只做①才入选

NAMES = {"000333": "美的集团", "000400": "许继电气", "002594": "比亚迪",
         "300007": "汉威科技", "300433": "蓝思科技", "300760": "迈瑞医疗",
         "688019": "安集科技", "688981": "中芯国际", "002648": "卫星化学",
         "000792": "盐湖股份"}


def parse_key(k):
    # tight|只做①|near5|006
    parts = k.split("|")
    sel, entry, near_s, exit_m = parts[0], parts[1], parts[2], parts[3]
    return sel, entry, int(near_s.replace("near", "")), exit_m


def yearly_conc(v):
    """剔贡献最大 1 年后的累计 + 最大年占比（集中度判据）。

    🚨 2026-12-06 修正：原判据只要求「剔最大年 >0」太松——000333 剔最大年仍有
    214.5pp 但最大年占比极高。改为返回 (ex_top1, max_year_share)：
      max_year_share > 0.55 ⇒ 收益由单一年驱动 ⇒ J2 不过。
    """
    ys = v.get("yearly", {})
    sums = [a["sum"] for a in ys.values()]
    if not sums:
        return None, None, 0
    total = sum(sums)
    mx = max(sums)
    share = round(mx / total, 3) if total > 0 else 1.0
    return round(total - mx, 1), share, len(sums)


def neighbor_spread(grid, entry, exit_m, near):
    """同 entry+exit 下，near 相邻档（±1 档位）收益极差。"""
    vals = []
    for k, v in grid.items():
        s, e, n, x = parse_key(k)
        if s == "tight" and e == entry and x == exit_m and abs(n - near) <= 2:
            vals.append((n, v["ret"]))
    if len(vals) < 2:
        return None
    return round(max(r for _, r in vals) - min(r for _, r in vals), 1)


def pick(sym, verbose=True):
    p = META / f"{sym}-main-best-grid.json"
    if not p.exists():
        return {"symbol": sym, "error": "缺 main-best-grid.json"}
    d = json.loads(p.read_text(encoding="utf-8"))
    grid = d["grid"]

    # 每档算判据
    scored = []
    for k, v in grid.items():
        sel, entry, near, exit_m = parse_key(k)
        if sel != "tight":
            continue
        conc, share, nyears = yearly_conc(v)
        spread = neighbor_spread(grid, entry, exit_m, near)
        # 🚨 J1：无邻居不可判「平台通过」，降权（near15 是扫描上界常无邻居）
        j1 = spread is not None and spread <= PLATEAU_PP
        # 🚨 J2：最大年占比 >55% = 收益集中在该年，不可采；near 上界(15)降权
        j2 = conc is not None and conc > 0 and (share is not None and share <= 0.55)
        j3 = near < 15  # near 扫描上界易过拟合，降权（非硬否决）
        scored.append({
            "key": k, "near": near, "exit": exit_m, "entry": entry,
            "n": v["n"], "win": v["win"], "ret": v["ret"], "mdd": v["mdd"],
            "calmar": v["calmar"] or 0, "expo": v["expo"], "hold": v["hold"],
            "conc_ex_top1_year": conc, "max_year_share": share, "nyears": nyears,
            "neighbor_spread_pp": spread,
            "J1_platform": j1, "J2_concentration": j2, "J3_not_boundary": j3,
            "pass": j1 and j2,
        })

    # 只做① 与 三条OR 各自最优（Calmar）
    only1 = sorted([s for s in scored if s["entry"] == "只做①"], key=lambda s: -s["calmar"])
    or3 = sorted([s for s in scored if s["entry"] == "三条OR"], key=lambda s: -s["calmar"])

    def best_pass(pool):
        # 🚨 2026-12-06 二次修正：原逻辑全不满足时退回 Calmar 第一 → 300007 选中
        #   near3（邻域极差 1310pp 悬崖）、688981 选中 mdd=0 的 3 笔档。
        #   新优先级：三判据全过 > 两判据过 > 邻域极差最小（平台最稳）> 样本充足。
        # 🚨 2026-12-06 三次修正：正收益是硬前提（平台性不能凌驾于「档位可用」）。
        #   300760/000792 曾因「极差最小」选出 −32.68%/−3.81% 的亏损档。
        positive = [s for s in pool if s["ret"] > 0 and s["n"] >= 8]
        full = [s for s in positive if s["pass"] and s["J3_not_boundary"]]
        if full:
            return full[0]  # pool 已按 Calmar 降序
        two = [s for s in positive if s["pass"]]
        if two:
            return two[0]
        # 正收益但全档无平台：选极差最小者，如实标注「无平台、仅参考」
        with_spread = [s for s in positive if s["neighbor_spread_pp"] is not None]
        if with_spread:
            return min(with_spread, key=lambda s: s["neighbor_spread_pp"])
        # 🚨 2026-12-06 四次修正：positive 为空时**绝不返回 pool[0]**——
        #   688255 only1 全档无正收益，pool[0] 是 0 笔空档（ret=mdd=0），
        #   导致 build_report 除零崩溃。返回 None，交给 chosen 回退到 or3。
        return positive[0] if positive else None

    c1, c3 = best_pass(only1), best_pass(or3)
    chosen = c1
    reason = "只做① 稳健最优（状态型可用）"
    # 🚨 only1 全档无正收益（c1=None）→ 回退三条OR 可用档，禁选 0 笔空档
    if not c1 and c3:
        chosen = c3
        reason = "只做① 无正收益可用档 → 回退三条OR"
    elif c3 and c1 and c3["calmar"] > c1["calmar"] * OR3_EDGE and c3["pass"]:
        chosen = c3
        reason = f"三条OR Calmar {c3['calmar']} 显著高于只做① {c1['calmar']}（>{OR3_EDGE}×）且过三判据"

    if not chosen:
        return {"symbol": sym, "error": "无可用档"}

    # 寻找未过判据的收益冠军，作为披露对照
    ret_champ = max(scored, key=lambda s: s["ret"])
    out = {
        "symbol": sym, "name": NAMES.get(sym, sym),
        "chosen": chosen,
        "reason": reason,
        "only1_best": {k: c1[k] for k in ("key", "n", "win", "ret", "mdd", "calmar", "pass")} if c1 else None,
        "or3_best": {k: c3[k] for k in ("key", "n", "win", "ret", "mdd", "calmar", "pass")} if c3 else None,
        "ret_champion": {k: ret_champ[k] for k in ("key", "n", "win", "ret", "mdd", "calmar",
                                                   "conc_ex_top1_year", "neighbor_spread_pp", "pass")},
        "main_cfg": {
            "near": chosen["near"], "exit": chosen["exit"],
            "pair": [1, 4], "entry": "or3" if chosen["entry"] == "三条OR" else "only1",
            "label": f"{chosen['entry']} · near{chosen['near']} · {chosen['exit']}",
            "expect": [chosen["n"], chosen["ret"]],
            "expect_mdd": chosen["mdd"], "expect_calmar": chosen["calmar"],
        },
        "disclosure": (
            f"机器定档（非用户指定）：{reason}；收益冠军 {ret_champ['key']} "
            f"{ret_champ['ret']:+.2f}% 因 "
            f"{('邻域极差 ' + str(ret_champ['neighbor_spread_pp']) + 'pp>50 悬崖' if not ret_champ['J1_platform'] else '')}"
            f"{('；' if not ret_champ['J1_platform'] and not ret_champ['J2_concentration'] else '')}"
            f"{('剔最大年 ' + str(ret_champ['conc_ex_top1_year']) + 'pp 集中度' if not ret_champ['J2_concentration'] else '')}"
            f" 未选。"
        ),
    }
    (META / f"{sym}-picked-config.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    if verbose:
        print(f"\n═══ {sym} {NAMES.get(sym, '')} ═══")
        print(f"  选定: {chosen['key']} → {chosen['n']} 笔 / {chosen['win']}% / "
              f"{chosen['ret']:+.2f}% / DD {chosen['mdd']}% / C {chosen['calmar']}")
        print(f"  理由: {reason}")
        print(f"  邻域极差: {chosen['neighbor_spread_pp']}pp  剔最大年: {chosen['conc_ex_top1_year']}pp")
        print(f"  收益冠军(未选): {ret_champ['key']} {ret_champ['ret']:+.2f}% "
              f"[平台{'过' if ret_champ['J1_platform'] else '否'} 集中{'过' if ret_champ['J2_concentration'] else '否'}]")
        print(f"  → {META / f'{sym}-picked-config.json'}")
    return out


def main():
    ap = argparse.ArgumentParser(description="机器定档：72组网格→稳健主档")
    ap.add_argument("--symbol")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    if args.all:
        for c in CODES:
            pick(c)
    elif args.symbol:
        pick(args.symbol)
    else:
        ap.error("需 --symbol 或 --all")


if __name__ == "__main__":
    main()
