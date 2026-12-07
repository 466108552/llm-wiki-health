#!/usr/bin/env python3
"""探针死代码守门（DEADSWITCH）：`零变化 / 结果全等 ⇒ 先怀疑死代码，不要先写结论`。

## 为什么有这个文件

2026-12-05 三十五轮与三十六轮各踩一次**同一类**坑，两次都是「跑出零变化就当成结论」：

  · `stage_block="stage4"` 只参与 `_sma` 的开关计算，**入场处从未引用**
    ⇒「Stage4 全局禁开仓 = 零变化（28 笔逐笔全等）」其实是**死代码**，不是「gate 已吸收 Stage4」。
  · 温斯坦 RS 的 `_rma` 因指数缺一天而整体 None ⇒ `_isrs` 恒 False
    ⇒ `rs_ma` 取 60/100/150/200 **结果全等**（−609.49pp 实际是「②③ 全禁」的数字）。

两次的现象完全一样：**一批测试互相之间全等，或全部等于基线**。所以守门只需要看签名，不需要看语义：

  R1 **单开关必须能改变逐笔成交**：某开关的全部候选值都等于基线 ⇒ 该开关在本标的/本档上
     **永不触发**（死接线 / 条件恒假 / 作用域被上游吃空）。🚨 这是硬失败，必须解释。
  R2 **同组多点全等 ⇒ 退化**：一组里 ≥3 个候选彼此逐笔全等（但≠基线）⇒ 该维度没有梯度，
     要么实现被短路，要么阈值根本不在生效区间。⚠ 警告级（可能是真实数据退化，如 hold 20/30/40 全等）。
  R3 **参数覆盖**：引擎签名里出现的参数，若探针注册表里没有非默认候选值 ⇒ UNTESTED。
     🚨 硬失败 —— 这条专门防「新加参数忘了接线」和「加了参数只在注释里提到」。

## 用法

```python
from _probe_guard import audit_params, group_verdicts, assert_clean, diff_trades

# 探针内部（零额外仿真成本：直接用已有行）
v = group_verdicts(base, rows, scope_ok={"600406": {"①入场局部"}})
assert_clean(v, strict=True)

# 引擎参数覆盖（standalone，见 probe_deadswitch.py）
report = audit_params(fn, base_kw, REGISTRY, inert_ok={...})
```

🚨 判定只看 `(e, x, r)` 三元签名，**不看语义**。语义解释是人的活；守门只负责把「零变化」拦在结论之前。
"""
from __future__ import annotations

import inspect
from typing import Any, Callable, Iterable, Sequence

ZERO_R = 1e-9


# ══════════════════════════════════════════════════════════════════════════
# 签名与差异
# ══════════════════════════════════════════════════════════════════════════
def sig(res: dict) -> tuple:
    """逐笔成交签名：入场日 + 离场日 + 单笔收益。笔数与顺序一并锁定。"""
    return tuple((t["e"], t["x"], round(float(t["r"]), 4)) for t in res.get("trades") or ())


def is_zero_change(base: dict, res: dict) -> bool:
    """与基线**逐笔全等**（含笔数、日期、单笔收益）。净值口径相同 ⇒ KPI 也必然全等。"""
    return sig(base) == sig(res)


def diff_trades(base: dict, res: dict) -> tuple[int, list, list]:
    """(未变笔数, 消失笔, 新增笔)。按 (入场日, 离场日) 配对，同键视为同一笔。"""
    ka = {(t["e"], t["x"]): t for t in base.get("trades") or ()}
    kb = {(t["e"], t["x"]): t for t in res.get("trades") or ()}
    same = len(set(ka) & set(kb))
    return (same,
            [t for k, t in ka.items() if k not in kb],
            [t for k, t in kb.items() if k not in ka])


# ══════════════════════════════════════════════════════════════════════════
# R1 / R2：探针测试表的分组判定（零额外仿真）
# ══════════════════════════════════════════════════════════════════════════
def group_verdicts(base: dict, rows: Iterable[tuple],
                   scope_ok: Iterable[str] | dict = ()) -> list[dict]:
    """rows = [(group, name, res, ...), ...]（多余字段忽略）。

    返回每个分组的判定：
      · `DEAD`      组内**全部**候选都与基线逐笔全等 ⇒ 整组开关在本档没有作用域（R1）
      · `DEGENERATE`组内 ≥3 个候选**共用同一个签名**（但该签名≠基线）⇒ 该维度无梯度（R2）
                    ⚠ 典型：关掉 009a 后 k≥2 各档固定止损全部不触发 ⇒ 只剩期末强平 1 笔；
                      「hold 20/30/40 全等」同理。要么实现被短路，要么阈值不在生效区间。
      · `SCOPE_OK`  已声明「本标的本档天然无作用域」（如 600406 只做① ⇒ ②③ 的 gate/分源离场无对象）
                    `scope_ok` 可传 `{组名: 原因}`，原因会一并回传并打印
      · `OK`        至少有一个候选改变了成交，且不足退化条件
    """
    scope_ok = dict(scope_ok) if isinstance(scope_ok, dict) else {k: "" for k in scope_ok}
    by: dict[str, list[tuple]] = {}
    for row in rows:
        by.setdefault(row[0], []).append(row)
    from collections import Counter
    out = []
    for grp, items in by.items():
        sigs = {sig(it[2]) for it in items}
        base_s = sig(base)
        all_zero = all(s == base_s for s in sigs)
        n = len(items)
        max_same = Counter(sig(it[2]) for it in items).most_common(1)[0][1] if items else 0
        if all_zero and grp in scope_ok:
            verdict = "SCOPE_OK"
        elif all_zero:
            verdict = "DEAD"
        elif n >= 3 and max_same >= 3:
            verdict = "DEGENERATE"
        else:
            verdict = "OK"
        v = {"group": grp, "n": n, "verdict": verdict, "distinct": len(sigs),
             "max_same": max_same, "names": [it[1] for it in items], "all_zero": all_zero}
        if verdict == "SCOPE_OK":
            v["note"] = scope_ok[grp] or "（未写原因）"
        out.append(v)
    return out


def assert_clean(verdicts: Sequence[dict], *, strict: bool = True,
                 allow: Iterable[str] = ()) -> bool:
    """打印告警并（strict 时）抛错。返回是否干净。"""
    allow = set(allow)
    dead = [v for v in verdicts if v["verdict"] == "DEAD" and v["group"] not in allow]
    degen = [v for v in verdicts if v["verdict"] == "DEGENERATE" and v["group"] not in allow]
    for v in degen:
        print(f"  ⚠ 退化：{v['group']}（{v['n']} 个候选里 {v['max_same']} 个逐笔全等）⇒ 该维度没有梯度，"
              f"先查实现是否被短路，再当「阈值不敏感」写结论")
    for v in verdicts:
        if v["verdict"] == "SCOPE_OK":
            print(f"  ◦ 天然无作用域已声明：{v['group']} —— {v.get('note')}")
    for v in dead:
        print(f"  🚨 死代码嫌疑：{v['group']}（{v['n']} 个候选全部等于基线）⇒ 开关在本档永不触发。"
              f"先查接线，再当「零变化」写结论")
    if strict and dead:
        raise ProbeGuardError(
            "死代码守门未通过：" + "、".join(f"{v['group']}({v['n']})" for v in dead)
            + " —— 全组零变化。按 QK 踩坑约定，先证明该开关确实被读到且条件可达，"
              "再决定登记证伪还是修实现。若确属「本标的本档天然无作用域」，请加进 scope_ok 显式声明。")
    return not dead


def delta_verdict(vals: Sequence[float], tol: float = 0.005) -> dict:
    """降级版 R1/R2：块里只存了 Δ、没有逐笔签名时用。

    `all_zero`  ⇒ 全部 |Δ|≤tol：整块开关在本档无作用域（**不等于「规则无效」**）
    `all_equal` ⇒ ≥3 项且极差≤tol：该维度没有梯度（阈值不在生效区间 / 实现被短路）
    """
    v = [abs(x) for x in vals]
    if not v:
        return {"n": 0, "all_zero": True, "all_equal": False, "distinct": 0, "spread": 0.0}
    return {"n": len(v), "all_zero": max(v) <= tol,
            "all_equal": (len(v) >= 3 and (max(vals) - min(vals)) <= tol),
            "distinct": len({round(x, 3) for x in vals}),
            "spread": round(max(vals) - min(vals), 2)}


def summary_line(verdicts: Sequence[dict]) -> str:
    """一句话结论：区分「R1 做到」与「R2 还有退化告警」，避免把带告警写成「全通过」。"""
    dead = [v for v in verdicts if v["verdict"] == "DEAD"]
    degen = [v for v in verdicts if v["verdict"] == "DEGENERATE"]
    if dead:
        return (f"🚨 死代码守门未通过：{len(dead)} 组整组零变化（"
                + "、".join(v["group"] for v in dead) + "）⇒ 先查接线/作用域，再读收益")
    if degen:
        return (f"✅ R1 通过（无整组零变化）；⚠ R2 退化 {len(degen)} 组（"
                + "、".join(v["group"] for v in degen) + "）⇒ 该维度无梯度，结论只能写「不敏感」不能写「无效」")
    return "✅ 死代码守门通过：无整组零变化，无同组多点全等"


class ProbeGuardError(RuntimeError):
    pass


# ══════════════════════════════════════════════════════════════════════════
# R3：引擎参数覆盖审计（standalone，需要额外仿真）
# ══════════════════════════════════════════════════════════════════════════
def _kpi(res: dict) -> dict:
    """统一 KPI 取值：`sim_local` 直接给 calmar，`B.simulate` 不给 ⇒ 按 ret/mdd 现算。"""
    d = {k: res.get(k) for k in ("n", "win", "ret", "mdd", "expo", "avg_hold")}
    d["calmar"] = res.get("calmar")
    if d["calmar"] is None:
        d["calmar"] = round(d["ret"] / d["mdd"], 2) if d.get("mdd") else 0.0
    return d


V_ALIVE, V_DEAD, V_FLAT, V_INERT, V_UNTESTED, V_EQUIV, V_SCOPE, V_KNOWN = (
    "ALIVE", "DEAD", "FLAT", "INERT", "UNTESTED", "EQUIV", "SCOPE", "KNOWN-DEAD")


def audit_params(fn: Callable, base_kw: dict, registry: dict,
                 *, inert_ok: Iterable[str] = (), eq_ok: dict | None = None,
                 scope_ok: dict | None = None, known_dead: dict | None = None,
                 extra_base: dict | None = None) -> dict:
    """逐个参数做「单参数 A/B」，判定该参数是否真的被引擎读到。

    registry: {param: [候选值...]}，候选值**不含基线值**（含也无害，会被识别为 INERT 候选）。
    extra_base: {param: {其他参数覆盖}}，用于让**互斥参数**在正确上下文里被测
                （例：`entry_near_gold14` 在 `entry_near_pair` 非空时被完全遮蔽 ⇒ 需先关掉后者）。
    inert_ok: 声明为「只改输出形状/不改成交」的参数（如 with_series）。
    eq_ok: {param: 说明} 声明**已证等价**（如 gold14 ≡ 均线对 (1,4)）⇒ 零变化降级为 ⚠ EQUIV，
           不硬失败，但**仍然逐个跑候选** —— 等价性一旦被打破（未来改了实现），判定自动回到 ALIVE，
           不会因为声明而永久豁免。

    判定：
      ALIVE    至少一个候选改变了逐笔成交
      DEAD     🚨 全部候选逐笔等于基线 ⇒ 该参数在本档永不触发（死接线/条件恒假）
      EQUIV    ⚠ 全部候选等于基线，且已在 eq_ok 里声明等价
      FLAT     ⚠ 候选彼此全等但≠基线 ⇒ 有效但无梯度（开关型生效，或阈值不在生效区间）
      INERT    已在 inert_ok 里声明
      UNTESTED 🚨 引擎有该参数，注册表没有 ⇒ 覆盖率缺口
    """
    eq_ok = eq_ok or {}
    scope_ok = scope_ok or {}
    known_dead = known_dead or {}
    base_kw0 = dict(base_kw)
    base = fn(**base_kw0)
    base_s = sig(base)
    names = [p.name for p in inspect.signature(fn).parameters.values()]
    rows = []
    for p in names:
        if p in ("bars", "lines", "ret_close"):
            continue
        if p not in registry:
            rows.append({"param": p, "verdict": V_UNTESTED, "candidates": [], "distinct": 0})
            continue
        kw = {**base_kw0, **(extra_base or {}).get(p, {})}
        cands = []
        for v in registry[p]:
            res = fn(**{**kw, p: v})
            cands.append({"value": v if not isinstance(v, tuple) else list(v),
                          "n": res["n"], "ret": res.get("ret"), "mdd": res.get("mdd"),
                          "delta_ret": round((res.get("ret") or 0) - (base.get("ret") or 0), 2),
                          "same_trades": diff_trades(base, res)[0],
                          "sig": sig(res)})
        sigs = {c["sig"] for c in cands}
        for c in cands:
            c.pop("sig")
        if p in inert_ok:
            verdict = V_INERT
        elif all(s == base_s for s in sigs):
            if p in eq_ok:
                verdict = V_EQUIV
            elif p in scope_ok:
                verdict = V_SCOPE
            elif p in known_dead:
                verdict = V_KNOWN
            else:
                verdict = V_DEAD
        elif len(sigs) == 1 and len(cands) >= 2:
            verdict = V_FLAT
        else:
            verdict = V_ALIVE
        row = {"param": p, "verdict": verdict, "candidates": cands, "distinct": len(sigs)}
        for src in (eq_ok, scope_ok, known_dead):
            if p in src:
                row["note"] = src[p]
        rows.append(row)
    return {"baseline": _kpi(base),
            "params": rows,
            "summary": {v: sum(1 for r in rows if r["verdict"] == v)
                        for v in (V_ALIVE, V_DEAD, V_EQUIV, V_SCOPE, V_KNOWN,
                                  V_FLAT, V_INERT, V_UNTESTED)}}


def report_audit(rep: dict, label: str = "") -> bool:
    """打印审计表。返回是否通过（无 DEAD / UNTESTED）。"""
    if label:
        print(f"═══ {label} ═══")
    b = rep["baseline"]
    print(f"基线：{b['n']} 笔 / {b['win']}% / {b['ret']:+.2f}% / 回撤 {b['mdd']:.2f}% / Calmar {b['calmar']}")
    mark = {V_ALIVE: "✅", V_DEAD: "🚨", V_EQUIV: "⚠ ", V_FLAT: "⚠ ", V_INERT: "· ",
            V_UNTESTED: "🚨", V_SCOPE: "◦ ", V_KNOWN: "☠ "}
    bad = 0
    print(f"{'':2}{'参数':<24}{'判定':<10}{'候选数':>5}{'不同签名':>9}   明细")
    for r in rep["params"]:
        if r["verdict"] in (V_DEAD, V_UNTESTED):
            bad += 1
        det = " ".join(f"{_fmt(c['value'])}:{c['delta_ret']:+.2f}pp/{c['n']}笔" for c in r["candidates"])
        if r["verdict"] == V_UNTESTED:
            det = "🚨 注册表缺该参数的非默认候选值"
        elif r.get("note"):
            det += f"   ⚠ {r['note']}"
        print(f"{mark[r['verdict']]}{r['param']:<24}{r['verdict']:<10}{len(r['candidates']):>5}"
              f"{r['distinct']:>9}   {det}")
    s = rep["summary"]
    for v, head in ((V_KNOWN, "☠ 已知死代码（已登记，条件恒假/永不触发，不阻塞）"),
                    (V_SCOPE, "◦ 天然无作用域（本标的本档没有对象，不阻塞）")):
        items = [r for r in rep["params"] if r["verdict"] == v]
        if items:
            print(f"\n{head}：")
            for r in items:
                print(f"   · {r['param']} —— {r.get('note') or '（未写原因，请补）'}")
    print(f"\n合计：ALIVE {s[V_ALIVE]} / DEAD {s[V_DEAD]} / EQUIV {s[V_EQUIV]} / SCOPE {s[V_SCOPE]} / "
          f"KNOWN-DEAD {s[V_KNOWN]} / FLAT {s[V_FLAT]} / INERT {s[V_INERT]} / "
          f"UNTESTED {s[V_UNTESTED]} ⇒ {'✅ 通过' if not bad else '🚨 未通过'}")
    return not bad


# ══════════════════════════════════════════════════════════════════════════
# 自检（`python3 scripts/_probe_guard.py --selftest`）：证明守门**真的会红**
# ══════════════════════════════════════════════════════════════════════════
def _selftest() -> int:
    """用四个最小构造验证「红/绿/黄」三态，避免守门自己变成永远绿的装饰品。

    🚨 判据：**回退守门逻辑（例如把 `all_zero` 写死 False）后本自检必须变红**。
    """
    def R(rows):
        return {"n": len(rows), "trades": [{"e": e, "x": x, "r": r} for e, x, r in rows]}

    a = R([("d1", "d2", 1.0), ("d3", "d4", 2.0)])
    b = R([("d1", "d9", 3.0)])
    cases = []

    # 1) 全部等于基线 ⇒ DEAD
    v = group_verdicts(a, [("g", "x", a), ("g", "y", a)])
    cases.append(("全部等于基线 ⇒ DEAD", v[0]["verdict"] == "DEAD"))

    # 2) 有一个不等 ⇒ OK
    v = group_verdicts(a, [("g", "x", b), ("g", "y", a)])
    cases.append(("有一点不等 ⇒ OK", v[0]["verdict"] == "OK"))

    # 3) 3 个候选彼此全等但≠基线 ⇒ DEGENERATE
    c = R([("d1", "dz", 5.0)])
    v = group_verdicts(a, [("g", "x", c), ("g", "y", c), ("g", "z", c)])
    cases.append(("3 个同签名≠基线 ⇒ DEGENERATE", v[0]["verdict"] == "DEGENERATE"))

    # 4) 声明为 SCOPE 后不硬失败；未声明必须抛错
    v = group_verdicts(a, [("g", "x", a), ("g", "y", a)], scope_ok={"g": "只做①无②③"})
    cases.append(("声明 SCOPE 后判 SCOPE_OK", v[0]["verdict"] == "SCOPE_OK"))
    raised = False
    try:
        assert_clean(group_verdicts(a, [("g", "x", a), ("g", "y", a)]), strict=True)
    except ProbeGuardError:
        raised = True
    cases.append(("未声明时 assert_clean 抛错", raised))

    # 5) 引擎参数：忽略入参 ⇒ DEAD；未注册参数 ⇒ UNTESTED
    def fake(near=1, dead=None, used=0):
        # near 的取值必须**逐个不同**，否则 near=2/3 同签名会被正确判成 FLAT 而不是 ALIVE
        return {"n": 1, "trades": [{"e": "d1", "x": ("base" if near == 1 else f"n{near}"),
                                    "r": float(used)}]}
    rep = audit_params(fake, dict(near=1, dead=None, used=0),
                       {"near": [2, 3], "dead": [True, False]})
    got = {r["param"]: r["verdict"] for r in rep["params"]}
    cases.append(("无效入参 ⇒ DEAD", got.get("dead") == "DEAD"))
    cases.append(("未注册参数 ⇒ UNTESTED", got.get("used") == "UNTESTED"))
    cases.append(("有效入参 ⇒ ALIVE", got.get("near") == "ALIVE"))

    bad = [n for n, ok in cases if not ok]
    for n, ok in cases:
        print(f"  {'✅' if ok else '🚨'} {n}")
    print(f"自检 {len(cases) - len(bad)}/{len(cases)} 通过" + (" ⇒ ✅" if not bad else f" ⇒ 🚨 {bad}"))
    return 0 if not bad else 1


def _fmt(v: Any) -> str:
    if isinstance(v, bool) or v is None:
        return str(v)
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, (list, tuple)):
        return "(" + ",".join(_fmt(x) for x in v) + ")"
    return str(v)


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print(__doc__)
    sys.exit(0)
