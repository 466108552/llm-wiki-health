#!/usr/bin/env python3
"""质地 A 池 26 只 · 滚动趋势线完整链路批量驱动（APOOL-TRENDLINE-001）。

背景：用户「stock-quality-a-ranking 需要有 机器定档（near/离场/入场）页面收益 回测」
→ 全量 26 只走完整 8 步链路 + 机器定档 + 正式页 + verify，A 池排序页再汇总。

🚨 纪律（PL-TRENDROLL-001 / MEMORY）：
  - 26 只逐标定档，near/exit/pair 禁跨标搬；机器定档用 pick_main_config 三判据（非选收益最高）。
  - 已有完整链路的 4 只（600406/600309/002273/300760）**跳过**：保留历史/已定档，不动原档。
  - 页面 KPI 来自 build_report 的 MAIN_CFG.expect；注册必须 NAMES + MAIN_CFG 两处齐全。
  - 前视按 delta_ret 符号如实写，禁写「回测无前视」；机器定档≠用户指定。
  - 不产买卖建议（R1/R5/R6）。

链路（每只，顺序不可倒）：
  fetch → probe_main_best_grid → pick_main_config → register(NAMES+MAIN_CFG)
  → build_rolling_trendline(report-src) → probe_dingdang_grid → lookahead → param_oos
  → build_report(html) → verify

用法：
  python3 scripts/build_a_pool_trendline.py --only 300124   # 单只试跑
  python3 scripts/build_a_pool_trendline.py                  # 全量（跳过已完成）
  python3 scripts/build_a_pool_trendline.py --force          # 全量含已跳过标的强制重跑
  python3 scripts/build_a_pool_trendline.py --status         # 只看进度
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
SCRIPTS = BASE / "scripts"
META = BASE / "wiki/06-invest/04-meta/price-model"
VIEW = BASE / "wiki/06-invest/13-market-views"
WORTH = META.parent / "stock-worth-now" / "ranking.json"
REPORT = SCRIPTS / "build_600406_report.py"
LOG = META / "apool-trendline-run.json"

# 已有完整链路 + 正式页（4 只）：保留原档，默认跳过
SKIP = {"600406", "600309", "002273", "300760"}


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def a_pool() -> list[tuple[str, str]]:
    d = load(WORTH)
    return [(x["code"], x["name"]) for x in d["ranked"] if x.get("q_grade") == "A"]


def run(cmd: list[str], timeout: int = 900) -> tuple[int, str]:
    t0 = time.time()
    try:
        p = subprocess.run([sys.executable] + cmd, cwd=BASE, capture_output=True,
                           text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, f"TIMEOUT {timeout}s"
    out = (p.stdout or "") + (p.stderr or "")
    return p.returncode, f"[{time.time()-t0:.1f}s] " + out[-1600:]


def register(code: str, name: str, picked: dict) -> str:
    """幂等追加 NAMES + MAIN_CFG 到 build_report（复用 10 候选锚点逻辑）。"""
    src = REPORT.read_text(encoding="utf-8")
    if f'"{code}": {{"near"' in src:
        # 🚨 2026-12-06：已注册但定档可能被重选（如 688255/920593 空档→可用档），
        #   必须按 picked-config 覆盖旧条目，否则 build_report 仍读旧 0 笔档 → 除零/空 trades。
        lines = src.split("\n")
        m = picked["main_cfg"]
        n, ret = m["expect"]
        low = "（⚠ 收益近零，仅结构参考）" if ret < 10 else ""
        label = f'{m["label"]}（机器定档·非用户指定）{low}'
        disc = picked["disclosure"][:88].replace("\n", " ")
        new_entry = (f'    "{code}": {{"near": {m["near"]}, "exit": "{m["exit"]}", '
                     f'"pair": ({m["pair"][0]}, {m["pair"][1]}), "entry": "{m["entry"]}", '
                     f'"label": "{label}", "expect": ({n}, {ret:.2f}), '
                     f'"expect_mdd": {m["expect_mdd"]:.2f}, '
                     f'"expect_calmar": {m["expect_calmar"]:.2f}}},  # {disc}')
        hit = next((i for i, l in enumerate(lines) if f'"{code}": {{"near"' in l), None)
        if hit is not None:
            old = lines[hit].strip()
            new = new_entry.strip()
            if old.split("#")[0] == new.split("#")[0]:
                return "already"
            lines[hit] = new_entry
            REPORT.write_text("\n".join(lines), encoding="utf-8")
            return "updated"
        return "already"
    lines = src.split("\n")
    # NAMES：找含 399001 且以 } 结尾的行（当前是第二行，末尾 10 候选）
    ni = next(i for i, l in enumerate(lines)
              if '"399001": "深证成指"' in l and l.strip().endswith("}"))
    pos = lines[ni].rfind("}")
    lines[ni] = lines[ni][:pos] + f', "{code}": "{name}"' + lines[ni][pos:]
    # MAIN_CFG：插在最后一条注册档（000792）之后
    mi = next(i for i, l in enumerate(lines) if '"000792": {"near"' in l)
    m = picked["main_cfg"]
    n, ret = m["expect"]
    low = "（⚠ 收益近零，仅结构参考）" if ret < 10 else ""
    label = f'{m["label"]}（机器定档·非用户指定）{low}'
    disc = picked["disclosure"][:88].replace("\n", " ")
    entry = (f'    "{code}": {{"near": {m["near"]}, "exit": "{m["exit"]}", '
             f'"pair": ({m["pair"][0]}, {m["pair"][1]}), "entry": "{m["entry"]}", '
             f'"label": "{label}", "expect": ({n}, {ret:.2f}), '
             f'"expect_mdd": {m["expect_mdd"]:.2f}, '
             f'"expect_calmar": {m["expect_calmar"]:.2f}}},  # {disc}')
    lines.insert(mi + 1, entry)
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    return "ok"


# 每步的完成判据文件（存在即跳过，支持断点续跑）
STEP_DONE = {
    "fetch": lambda c: (META / f"{c}-daily-2010-hfq.json").exists(),
    "grid": lambda c: (META / f"{c}-main-best-grid.json").exists(),
    "pick": lambda c: (META / f"{c}-picked-config.json").exists(),
    "trendline": lambda c: (META / f"{c}-rolling-trendline-report-src.json").exists(),
    "dingdang": lambda c: (META / f"{c}-dingdang-grid.json").exists(),
    "lookahead": lambda c: (META / f"{c}-lookahead.json").exists(),
    "oos": lambda c: (META / f"{c}-param-oos.json").exists(),
}


def pipeline(code: str, name: str) -> dict:
    steps = [
        ("fetch", ["scripts/fetch_daily_long.py", "--symbol", code], False),
        ("grid", ["scripts/probe_main_best_grid.py", "--symbol", code], False),
        ("pick", ["scripts/pick_main_config.py", "--symbol", code], False),
        ("trendline", ["scripts/build_600406_rolling_trendline.py", "--symbol", code, "--name", name], False),
        ("dingdang", ["scripts/probe_dingdang_grid.py", "--symbol", code], False),
        # 🚨 新标的 walk-forward 用 step=5（与 10 候选一致）；step=1 全量逐日重建要跑数小时
        ("lookahead", ["scripts/probe_lookahead.py", "--symbol", code, "--step", "5"], False),
        ("oos", ["scripts/probe_param_oos.py", "--symbol", code], False),
    ]
    res: dict = {"name": name, "steps": {}}
    for tag, cmd, _ in steps:
        if STEP_DONE[tag](code):
            res["steps"][tag] = "SKIP(exists)"
            continue
        rc, out = run(cmd)
        res["steps"][tag] = "OK" if rc == 0 else f"FAIL(rc={rc}) {out[-500:]}"
        if rc != 0:
            res["abort"] = tag
            return res
        # pick 后把 picked-config 的 name 修正为中文（pick 的 NAMES 表无 A 池新码）
        if tag == "pick":
            pc = META / f"{code}-picked-config.json"
            if pc.exists():
                d = load(pc)
                if d.get("name") == code:
                    d["name"] = name
                    pc.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    # register（NAMES + MAIN_CFG）
    try:
        pc = load(META / f"{code}-picked-config.json")
        res["steps"]["register"] = "ok" if register(code, name, pc) in ("ok", "already") else "FAIL"
    except Exception as e:  # noqa: BLE001
        res["steps"]["register"] = f"FAIL {e}"
        res["abort"] = "register"
        return res
    # build report
    rc, out = run(["scripts/build_600406_report.py", "--symbol", code, "--name", name])
    res["steps"]["report"] = "OK" if rc == 0 else f"FAIL(rc={rc}) {out[-500:]}"
    if rc != 0:
        res["abort"] = "report"
        return res
    # verify
    rc, out = run(["scripts/verify_600406_page.py", "--symbol", code])
    ok = rc == 0 and "不通过 0" in out
    res["steps"]["verify"] = "OK" if ok else f"CHECK(rc={rc}) {out[-600:]}"
    res["done"] = ok
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description="A 池 26 只滚动趋势线批量链路")
    ap.add_argument("--only", help="只跑单只（试跑）")
    ap.add_argument("--force", action="store_true", help="含 SKIP 标的也强制重跑")
    ap.add_argument("--status", action="store_true", help="只看进度")
    args = ap.parse_args()

    pool = a_pool()
    targets = [(c, n) for c, n in pool if args.force or c not in SKIP]
    if args.only:
        targets = [(c, n) for c, n in pool if c == args.only]
        if not targets:
            raise SystemExit(f"🚨 {args.only} 不在 A 池 26 只中")

    log = load(LOG) if LOG.exists() else {"generated": "", "results": {}}
    if args.status:
        done = [(c, v.get("done")) for c, v in log["results"].items()]
        print(f"进度：{sum(1 for _, d in done if d)}/{len(log['results'])} 成功；"
              f"HTML 总数 {len(list(VIEW.glob('*-rolling-trendline.html')))}")
        for c, v in log["results"].items():
            print(f"  {c} {v.get('name',''):<8} done={v.get('done')} abort={v.get('abort','-')}")
        return

    print(f"═══ A 池链路：目标 {len(targets)} 只（跳过 {sorted(SKIP)}）═══")
    for i, (code, name) in enumerate(targets, 1):
        print(f"\n[{i}/{len(targets)}] {code} {name}")
        t0 = time.time()
        r = pipeline(code, name)
        log["results"][code] = r
        log["generated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        LOG.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
        flag = "✅" if r.get("done") else "❌"
        print(f"  {flag} {code} {name} 用时 {time.time()-t0:.0f}s "
              f"abort={r.get('abort','-')} verify={r['steps'].get('verify','-')[:30]}")
        if r.get("abort"):
            for k, v in r["steps"].items():
                if isinstance(v, str) and v.startswith(("FAIL", "CHECK")):
                    print(f"    {k}: {v[:300]}")


if __name__ == "__main__":
    main()
