#!/usr/bin/env python3
"""新标的建链向导 —— 调度器 daily_refresh.py 的薄壳，不持有任何步骤表。

为什么改成薄壳（v0.17 重构）
    本脚本原先自带一张 `FULL_STEPS` 12 步表，而 `config/refresh-scope.yaml` 另有一张
    20 项表。同一件事被定义两遍，后果已经发生过三次：
      · 新增 `fetch_annual_series` / `fetch_holders` / `fetch_insider` / `fetch_workforce`
        只加进 yaml 没加进 FULL_STEPS（或反之），两条路径跑出来的数据不一样；
      · `build_qiankun_signals` 两张表都没写 → 乾坤信号一直只有 3 只标的，
        而页面照常渲染，没有任何地方报错；
      · 改一张表忘了另一张，`--level full` 跑完仍缺分部数据。
    本质是「同一定义两处维护」必然漂移。现在步骤只存在于 refresh-scope.yaml，
    本脚本只剩两个职责：**把 --level 翻译成 daily_refresh 的参数**、**留一份调用记录**。

    full  → daily_refresh.py --all --force      （数据层 + 页面区块 + 索引 + 体检，逐项跳过频率门限）
    light → daily_refresh.py --only quotes,valuation,ma --force
            （T2 标的只要行情/估值/均线，够赛道页挂一行，不跑季报/分部/机构）

    为什么要 --force：新建标的时行情、季报都还没落盘，频率门限会把它判成「距上次成功
    不足 6h」而跳过；而行情又必须过交易日门禁（非交易日拿不到新 K 线）。--force 只绕
    频率、不绕门禁，正是新建标的需要的语义。

依赖顺序、失败传播、状态持久化全部交给 daily_refresh.py（读 yaml 做拓扑排序，
上游失败下游标 blocked）。要看今天跑了什么：`04-meta/refresh-scope.md`。

用法
    python3 scripts/run_asset_pipeline.py --codes 002371 688012 --level full
    python3 scripts/run_asset_pipeline.py --tier T1 --level full --fast
    python3 scripts/run_asset_pipeline.py --from-universe --level light --dry-run
    python3 scripts/run_asset_pipeline.py --codes 600309 --level full --skip-institution

产物
    04-meta/universe/pipeline-log.csv   本入口的调用记录（与 refresh-log.csv 互补：
                                        这里是「谁用什么参数触发的」，那里是「每项跑成什么样」）
"""
from __future__ import annotations

import argparse
import csv
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
KB = SCRIPTS.parent
UNI = KB / "wiki" / "06-invest" / "04-meta" / "universe"
CST = timezone(timedelta(hours=8))

# level → 透传给 daily_refresh 的参数（这里只做翻译，不定义步骤）
LEVELS = {
    "full":  ["--all", "--force"],
    "light": ["--only", "quotes,valuation,ma", "--force"],
}


def now() -> str:
    return datetime.now(CST).isoformat(timespec="seconds")


LOG_KEYS = ["ran_at", "codes", "level", "extra", "rc", "seconds", "argv", "tail"]


def _normalize(r: dict) -> dict:
    """旧版日志是「逐步骤」格式（code/name/step/script），新版是「逐次调用」。

    直接混写会让 DictWriter 抛 `dict contains fields not in fieldnames`（已踩过一次）。
    这里把旧行映射到新列，历史不丢：step → extra，script → argv。
    """
    if "step" in r:
        return {"ran_at": r.get("ran_at", ""), "codes": r.get("code", ""),
                "level": r.get("level", ""), "extra": r.get("step", ""),
                "rc": r.get("rc", ""), "seconds": r.get("seconds", ""),
                "argv": r.get("script", ""), "tail": r.get("tail", "")}
    return {k: (r.get(k) or "") for k in LOG_KEYS}


def append_log(row: dict) -> Path:
    out = UNI / "pipeline-log.csv"
    old: list[dict] = []
    if out.exists():
        try:
            with out.open(encoding="utf-8-sig") as f:
                old = [_normalize(r) for r in csv.DictReader(f) if r.get("ran_at")]
        except Exception:                                     # noqa: BLE001
            old = []
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=LOG_KEYS)
        w.writeheader()
        # 只留最近 50 次，避免无限增长
        w.writerows((old + [row])[-50:])
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description="新标的建链向导（内部委托 daily_refresh.py，步骤见 refresh-scope.yaml）")
    ap.add_argument("--codes", nargs="*", help="显式代码列表（优先于 --tier）")
    ap.add_argument("--tier", help="从 universe 取指定 tier（T1 / T2 / T1,T2）")
    ap.add_argument("--from-universe", action="store_true", help="universe 全部 A 股")
    ap.add_argument("--level", choices=["full", "light"], default="full")
    ap.add_argument("--skip-institution", action="store_true", help="跳过最慢的机构持仓")
    ap.add_argument("--fast", action="store_true", help="跳过所有 slow 步骤（PDF 解析等）")
    ap.add_argument("--timeout", type=int, help="单次调用超时秒")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不执行")
    ap.add_argument("--no-lock", action="store_true", help="透传：不取运行锁（并行调试）")
    args = ap.parse_args()

    cmd = [sys.executable, str(SCRIPTS / "daily_refresh.py")]

    if args.codes:
        codes = list(dict.fromkeys(c.zfill(6) for c in args.codes))
        cmd += ["--codes", *codes]
        scope_desc = ",".join(codes)
    elif args.tier:
        cmd += ["--tier", args.tier]
        scope_desc = f"tier={args.tier}"
    elif args.from_universe:
        cmd += ["--tier", "T1,T2"]
        scope_desc = "universe 全部 A 股"
    else:
        sys.exit("需给 --codes 或 --tier/--from-universe")

    cmd += LEVELS[args.level]
    extra = []
    if args.skip_institution:
        cmd += ["--skip", "institution"]
        extra.append("skip=institution")
    if args.fast:
        cmd += ["--fast"]
        extra.append("fast")
    if args.timeout:
        cmd += ["--timeout", str(args.timeout)]
    if args.no_lock:
        cmd += ["--no-lock"]
    if args.dry_run:
        cmd += ["--dry-run"]

    print(f"建链 · {scope_desc} · level={args.level}", flush=True)
    print(f"→ {' '.join(cmd[1:])}\n", flush=True)

    t0 = time.time()
    if args.dry_run:
        p = subprocess.run(cmd, cwd=str(KB))
        rc, tail = p.returncode, ""
    else:
        p = subprocess.run(cmd, cwd=str(KB), capture_output=True, text=True)
        lines = (p.stdout or "").strip().splitlines()
        tail = (lines[-1][:200] if lines else "")
        rc = p.returncode
        # 子进程把完整输出憋在管道里，人会以为卡住 → 原样回放
        if p.stdout:
            sys.stdout.write(p.stdout)
        if rc != 0 and p.stderr:
            sys.stderr.write(p.stderr[-2000:])
    secs = round(time.time() - t0, 1)

    if not args.dry_run:
        out = append_log({"ran_at": now(), "codes": scope_desc, "level": args.level,
                          "extra": ";".join(extra), "rc": rc, "seconds": secs,
                          "argv": " ".join(cmd[2:]), "tail": tail})
        print(f"\n{'✓' if rc == 0 else '✗'} {secs:.1f}s · 调用记录 → {out.relative_to(KB)}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
