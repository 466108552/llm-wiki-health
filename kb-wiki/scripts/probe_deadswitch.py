#!/usr/bin/env python3
"""引擎参数覆盖审计（DEADSWITCH）：`引擎签名里的每个参数，到底有没有被读到？`

## 为什么需要单独一支探针

2026-12-05 两次「零变化」事故都不是出在某条策略想法上，而是**参数根本没接线**：

  · `simulate(stage_block="stage4")` → 只参与 `_sma` 的计算开关，入场处从未引用
  · `sim_loc(rs_close=...)` 的 `_rma` 因指数缺一天整体 None → `_isrs` 恒 False

这类故障在**任何探针里都会表现为「一批测试全等」**，而只要没人怀疑，就会变成一条**看似严谨的结论**。
`_probe_guard.group_verdicts` 管得住「探针跑出来的批内全等」，但管不住**引擎里加了参数、探针却没测**。
本探针补的就是后半段：**签名 ↔ 注册表逐一对账**。

判定（见 `_probe_guard.audit_params`）：

| 判定 | 含义 | 处置 |
|------|------|------|
| ALIVE  | 至少一个候选值改变了逐笔成交 | ✅ |
| DEAD   | 全部候选逐笔等于基线 ⇒ **本档永不触发** | 🚨 必须解释：死接线 / 条件恒假 / 作用域被上游吃空 |
| EQUIV  | 全部等于基线，但已声明**等价**（如 gold14 ≡ 均线对 (1,4)） | ⚠ 仍逐值跑，等价性被打破会自动转 ALIVE |
| FLAT   | 候选彼此全等但 ≠ 基线 ⇒ 开关生效但无梯度 | ⚠ 先查是否被短路，再当「阈值不敏感」 |
| INERT  | 只改输出形状（`with_series`） | · |
| UNTESTED | 引擎有该参数，注册表没有 ⇒ **覆盖率缺口** | 🚨 新加参数忘了接线 |

🚨 基线 = 页面档本身（009a + FROZEN + or3 + gate + exit1），必须逐项复现页 KPI，否则立即退出。
   否则 DEAD/ALIVE 全是口径漂移的副产品。

输出：04-meta/price-model/deadswitch-audit.json
"""
from __future__ import annotations

import argparse
import functools
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

import _probe_guard as G  # noqa: E402
import build_rolling_trendline_backtest as B  # noqa: E402
import run_trendline_pipeline as P  # noqa: E402

META = BASE / "wiki/06-invest/04-meta/price-model"

# 页面档（与 build_600406_report.MAIN_CFG 同步）—— 逐项复现页 KPI 作为基线
PAGE = {
    # 🚨 gate=72 已按 SRC-20261205-LOOKAHEAD-001 撤销（样本内参数）⇒ 基线改为 gate=None
    "600309": dict(near=2.0, entry_near_pair=(1, 4), or3=True,
                   entry_gate_pxma=None, exit1_hold_loss=(30, 8.0),
                   expect=dict(n=32, ret=792.49, mdd=27.95)),
    "600406": dict(near=5.0, entry_near_pair=(1, 4), or3=False,
                   entry_gate_pxma=None, exit1_hold_loss=None,
                   expect=dict(n=30, ret=404.65, mdd=12.83)),
}

# 候选值注册表：每个**引擎参数**至少一个候选值，布尔给两极（与基线相同的那极会自然判为 INERT 候选，
# 不影响判定 —— 判定取「所有候选是否全等于基线」）。
REGISTRY = {
    "near": [1.0, 5.0, 12.0],
    "start": ["2016-01-05", "2020-01-02"],
    "with_series": [True],
    "exit_break_sup": [True, False],
    "exit_dead72": [True, False],
    "exit_dead12_filter": [True, False],
    "exit_vol_th": [1.2, 2.0, 3.0],
    "exit_m12_window": [5, 20],
    "entry_gold12_vol": [True, False],
    "entry_gold72_vol": [True, False],
    "entry_vol_th": [1.2, 2.0, 3.0],
    "entry_near_gold14": [True, False],
    "entry_near_pair": [(2, 3), (3, 5), None],
    "entry_gate_pxma": [30, 50, 100, None],
    "exit1_hold_loss": [None, (20, 5.0), (40, 10.0)],
}
# `entry_near_gold14` 只在 `entry_near_pair` 为空时才被读到（后者优先）⇒ 必须在正确上下文里测
EXTRA_BASE = {"entry_near_gold14": {"entry_near_pair": None}}
# 只改输出形状，不改任何成交
INERT_OK = {"with_series"}
# 已证等价：MA1 就是收盘价、M4 = MA(closes,4)，与 entry_near_pair=(1,4) 完全同源
EQ_OK = {"entry_near_gold14": "gold14 ≡ entry_near_pair=(1,4)（MA1=收盘价、M4 同源）"}

# 🚨 天然无作用域（**按标的**声明，不是「跳过」）：本档没有对象 ⇒ 参数被读到但没有可作用的东西。
#    🚨 作用域绑定档位：600406 = 只做①（or3=False）⇒ ②③ 那把门根本不存在，gate / entry_vol_th 无处可施。
#       这不是「参数坏了」，而是「这一页不用它」—— 换回 or3=True 后本声明失效，DEAD 会立刻回来。
SCOPE = {
    "600309": {},
    "600406": {
        "entry_vol_th": "600406 只做①（or3=False）⇒ ②③ 放量入场不存在，阈值无对象",
        "entry_gate_pxma": "600406 只做①（or3=False）⇒ 局部趋势过滤只作用于 ②③，无对象",
    },
}

# ☠ 已登记的死代码：审计**机械复现**了文档结论，不阻塞，但每次跑都会亮出来。
#    🚨 一旦有人修好条件（例如支撑线允许在价格上方），判定会自动转 ALIVE ⇒ 声明不会永久豁免。
#    🚨🚨 2026-12-05 四十轮修正：本登记**只对 600309 / 600406 成立，不是全局事实**。
#       实测 d_sup<0 的交易日占比：309 = 0/3270（0.0%）、406 = 0/3040（0.0%）、
#       **002273 = 212/3350（6.3%）** ⇒ `exit_break_sup` 在 002273 上是**活代码**：
#       007 比 006 多出的那 1 笔 `2013-05-13→05-22 +1.88%（跌破支撑）` 就是它触发的。
#       「零变化 ⇒ 先怀疑死代码」的反向陷阱：**「登记为死代码」也必须带标的适用范围**，
#       否则新标的接入时会照搬一个假前提（本次差点把 007 档误判成「与 006 等价」而弃用）。
KNOWN_DEAD = {
    "exit_break_sup": "【仅 600309 / 600406】d_sup = c/sup−1 ≥ 0 恒成立（两标的回测线池实测 0 天 <0）"
                      "⇒ 条件在其上永不真，与 006≡007 同源，见 source-registry「跌破支撑＝死代码」条目；"
                      "页面档 009a 亦未启用。🚨 **002273 不适用**（d_sup<0 占 6.3%，该开关活）",
}


def page_kw(sym):
    """按 run_backtest 的口径拼 kw：009a + FROZEN + (or3 / gate / exit1)。"""
    cfg = PAGE[sym]
    ex = B.EXIT_PRESETS["009a"]
    return dict(near=cfg["near"], entry_near_pair=cfg["entry_near_pair"],
                exit_dead72=ex["exit_dead72"], exit_dead12_filter=ex["exit_dead12_filter"],
                exit_break_sup=ex["exit_break_sup"],
                exit_vol_th=P.FROZEN["exit_vol_th"], exit_m12_window=P.FROZEN["exit_m12_window"],
                entry_vol_th=P.FROZEN["entry_vol_th"],
                entry_gold12_vol=cfg["or3"], entry_gold72_vol=cfg["or3"],
                entry_gate_pxma=cfg["entry_gate_pxma"], exit1_hold_loss=cfg["exit1_hold_loss"],
                start=P.FROZEN["trade_start"])


def audit(sym, quiet=False):
    cfg = PAGE[sym]
    exp = cfg["expect"]
    raw = P.load_series(sym, "raw")
    hq = P.load_series(sym, "hfq")
    st = P.build_structure(raw, pick="tight")
    rc = P.ret_map(hq)
    kw = page_kw(sym)

    base = B.simulate(raw, st["lines"], rc, **kw)
    ok = (base["n"] == exp["n"] and abs(base["ret"] - exp["ret"]) <= 0.02
          and abs(base["mdd"] - exp["mdd"]) <= 0.02)
    if not ok:
        print(f"🚨 {sym} 基线不复现页面档（期望 {exp}，实得 {base['n']}/{base['ret']}/{base['mdd']}）"
              f"⇒ 口径已漂，审计无意义，停止")
        return None
    if not quiet:
        print(f"═══ {sym} 引擎参数覆盖审计 · 基线=页面档 ═══")
        print(f"✅ 基线自检通过：{base['n']} 笔 / {base['win']}% / {base['ret']:+.2f}% "
              f"/ 回撤 {base['mdd']:.2f}% / MTM 见 probe_return_truth")

    rep = G.audit_params(functools.partial(B.simulate, raw, st["lines"], rc), kw,
                         dict(REGISTRY),
                         inert_ok=INERT_OK, eq_ok=EQ_OK, extra_base=EXTRA_BASE,
                         scope_ok=SCOPE.get(sym, {}), known_dead=KNOWN_DEAD)
    rep = {"symbol": sym, "page": {k: (list(v) if isinstance(v, tuple) else v)
                                   for k, v in cfg.items() if k != "expect"},
           **rep}
    if not quiet:
        print()
        passed = G.report_audit(rep, label="")
    else:
        passed = all(r["verdict"] not in (G.V_DEAD, G.V_UNTESTED) for r in rep["params"])
    return {"rep": rep, "passed": passed}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--symbols", default="600309,600406")
    ap.add_argument("--json", action="store_true", help="只把报告打到 stdout（机器可读），不打印表格")
    a = ap.parse_args()
    out = {"meta": {"rule": "DEADSWITCH 引擎参数覆盖审计",
                    "src": "SRC-20261205-DEADSWITCH-001",
                    "gate": "签名 ↔ 注册表对账；单参数 A/B；逐笔 (e,x,r) 签名比较",
                    "verdicts": {"ALIVE": "有成交改变", "DEAD": "全部等于基线 ⇒ 永不触发",
                                 "EQUIV": "已声明等价", "FLAT": "有效但无梯度",
                                 "INERT": "只改输出形状", "UNTESTED": "注册表缺候选值"}},
           "symbols": {}}
    bad = 0
    for sym in [s.strip() for s in a.symbols.split(",") if s.strip()]:
        r = audit(sym, quiet=a.json)
        if r is None:
            return 1
        out["symbols"][sym] = r["rep"]
        if not r["passed"]:
            bad += 1
        print()
    p = Path(a.out) if a.out else META / "deadswitch-audit.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(out, ensure_ascii=False))
    else:
        print(f"→ {p.relative_to(BASE) if p.is_relative_to(BASE) else p}")
    return 0 if not bad else 2


if __name__ == "__main__":
    sys.exit(main())
