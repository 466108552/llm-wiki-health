#!/usr/bin/env python3
"""离场口径对照（PL-TRENDROLL-001 S6.5 薄壳）——已并入标准管线，本脚本只做单跑入口。

实现全部在 run_trendline_pipeline.scan_exit_modes()，这里**不重写逻辑**，避免两份口径漂移。

用法：
    python3 scripts/scan_exit_modes.py --symbol 600309
    python3 scripts/scan_exit_modes.py --symbol 600406 --main-mode 009a --out /tmp/x.json

等价于：
    python3 scripts/run_trendline_pipeline.py --symbol 600309 --stage exit

非买卖建议 R1/R5/R6。
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_trendline_pipeline as PL  # noqa: E402

META = PL.META


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="600309")
    ap.add_argument("--data-dir", default=str(META))
    ap.add_argument("--out", default="")
    ap.add_argument("--main-mode", default=None, help="哪一档是主档（缺省读配置，再缺省 009a）")
    ap.add_argument("--near", type=float, default=None)
    ap.add_argument("--pair", default=None, help="'1,4' 或 'none'")
    ap.add_argument("--or3", dest="or3", action="store_true", default=None)
    ap.add_argument("--no-or3", dest="or3", action="store_false")
    ap.add_argument("--no-sens", action="store_true", help="跳过阈值敏感性（省 11 次回测）")
    args = ap.parse_args()

    cfg, cfgp = PL.load_config(args.symbol, args.data_dir)

    def pick_of(cli, key, default):
        return cli if cli is not None else cfg.get(key, default)

    near = float(pick_of(args.near, "near", 12.0))
    or3 = bool(pick_of(args.or3, "or3", True))
    pair_raw = pick_of(args.pair, "pair", [1, 4])
    if pair_raw in (None, "", "none", []):
        pair = None
    elif isinstance(pair_raw, str):
        pair = tuple(int(x) for x in pair_raw.split(","))
    else:
        pair = tuple(int(x) for x in pair_raw)
    mode = pick_of(args.main_mode, "exit", "009a")
    PL.EXIT_MODE = mode            # run_backtest 的全局口径必须与 main_mode 一致（内含一致性断言）

    raw = PL.load_series(args.symbol, "raw", args.data_dir)
    hq = PL.load_series(args.symbol, "hfq", args.data_dir)
    st = PL.build_structure(raw, pick_of(None, "pick", "tight"),
                            pick_of(None, "ep", "realhl"),
                            pick_of(None, "date", "realdate"))
    s = st["stats"]
    print(f"{args.symbol} 结构：合成K线 {s['n_syn']} → 端点 {s['n_ep_syn']} → ABC {s['n_abc']} "
          f"→ 候选池 {s['pool_top'] + s['pool_bottom']} 条｜配置 {cfgp.name if cfg else '—'} "
          f"pair={pair} near={near} or3={or3} 主档={mode}")

    em = PL.scan_exit_modes(raw, st["lines"], hq, pair, near, or3, mode, with_sens=not args.no_sens)
    PL.print_exit_table(em)

    outp = Path(args.out) if args.out else (META / f"{args.symbol}-exit-modes.json")
    outp.write_text(json.dumps(em, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n✅ 已写出 {outp}（{outp.stat().st_size / 1024:.1f} KB）")
    print("非买卖建议 R1/R5/R6。")


if __name__ == "__main__":
    main()
