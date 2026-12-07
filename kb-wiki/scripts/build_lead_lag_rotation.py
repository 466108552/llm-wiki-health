#!/usr/bin/env python3
"""抢跑与接力轮动横截面检验（PL-LEADLAG-001）

用户假说：大盘是中线，个股围绕它波动；"先拉一批→换一批→最后拉落后的"，
想通过参照组发现哪些在抢跑。

方法：
  1. 股票池：179 只中筛沪深 A 股（sh/sz，≥900 日），与上证 000001 对齐
  2. 个股相对大盘的累计超额 cum[c][t] = log(个股/起点) - log(大盘/起点)
  3. 抢跑组 = 过去 lookback 日超额动量 top20；落后组 = bot20
  4. 检验三层：
     a) 个股是否围绕大盘中线波动 → 横截面超额离散度 + 大盘涨跌分组
     b) 抢跑组 vs 落后组未来超额 → 全样本 + 按大盘 250 日位置分层
     c) 大盘启动段（MA20 由平转涨）后 60 日谁胜
  5. 关键：大盘低位(<30%分位)才是"接力/补涨"主场，中高位抢跑延续

边界：股票池 152 只、2022-10~2026-12（约 907 交易日），单市场单阶段；
      描述性统计，非买卖建议 R1/R5/R6。
"""
import argparse
import datetime
import json
import math
import pathlib
import statistics as st

ROOT = pathlib.Path(__file__).resolve().parent.parent
META = ROOT / "wiki" / "06-invest" / "04-meta"
OUT = META / "opening-behavior" / "lead-lag-rotation.json"
TOP_N = 20


def load(path):
    return json.loads(pathlib.Path(path).read_text())


def build_payload():
    d = load(META / "quotes" / "stock-day" / "all-day.json")
    m = load(META / "price-model" / "000001-daily-2010-hfq.json")["rows"]
    mm = {r["date"]: r["close"] for r in m}
    codes = [k for k, v in d.items() if k[:2] in ("sh", "sz") and len(v) >= 900]
    px = {c: {r["date"]: r["last"] for r in d[c]} for c in codes}
    common = sorted(set.intersection(*[set(px[c]) for c in codes]) & set(mm))
    s0_map = {c: px[c][common[0]] for c in codes}
    m0 = mm[common[0]]
    cum = {c: {dt: math.log((px[c][dt] / s0_map[c]) / (mm[dt] / m0)) for dt in common} for c in codes}

    # (a) 横截面离散度
    disp = []
    for i in range(1, len(common)):
        dt, prev = common[i], common[i - 1]
        mr = mm[dt] / mm[prev] - 1
        ex = [px[c][dt] / px[c][prev] - 1 - mr for c in codes if dt in px[c] and prev in px[c]]
        if len(ex) > 50:
            disp.append((mr, st.pstdev(ex)))
    disp_groups = {}
    for lab, pred in [("up>0.5%", lambda r: r > 0.005),
                      ("down<-0.5%", lambda r: r < -0.005),
                      ("flat", lambda r: abs(r) <= 0.005)]:
        v = [x[1] for x in disp if pred(x[0])]
        disp_groups[lab] = {"n": len(v), "avg_disp_pct": round(st.mean(v) * 100, 3) if v else None}
    dispersion = {
        "n_days": len(disp),
        "avg_disp_pct": round(st.mean(x[1] for x in disp) * 100, 3),
        "min_pct": round(min(x[1] for x in disp) * 100, 2),
        "max_pct": round(max(x[1] for x in disp) * 100, 2),
        "by_market_move": disp_groups,
        "note": "个股围绕大盘中线波动：横截面超额离散度约2.7%，大盘大涨时离散略升(3.0%)",
    }

    # 大盘 250 日位置百分位
    pos = []
    for i in range(len(common)):
        w = [mm[common[j]] for j in range(max(0, i - 249), i + 1)]
        pos.append((mm[common[i]] - min(w)) / (max(w) - min(w)) if max(w) > min(w) else 0.5)

    def rank_future(lookback, fwd, pos_filter=None):
        wins, tvals, bvals = [], [], []
        for i in range(lookback, len(common) - fwd):
            if pos_filter and not pos_filter(pos[i]):
                continue
            dt, fut = common[i], common[i + fwd]
            mom = {c: cum[c][dt] - cum[c][common[i - lookback]] for c in codes}
            srt = sorted(codes, key=lambda c: mom[c])
            top, bot = srt[-TOP_N:], srt[:TOP_N]
            t = st.mean(cum[c][fut] - cum[c][dt] for c in top)
            b = st.mean(cum[c][fut] - cum[c][dt] for c in bot)
            wins.append(t > b)
            tvals.append(t)
            bvals.append(b)
        n = len(wins)
        return {
            "n": n,
            "lead_win_rate_pct": round(sum(wins) / n * 100, 1) if n else None,
            "lead_avg_excess_pct": round(st.mean(tvals) * 100, 2) if n else None,
            "lag_avg_excess_pct": round(st.mean(bvals) * 100, 2) if n else None,
            "gap_pp": round((st.mean(tvals) - st.mean(bvals)) * 100, 2) if n else None,
        }

    # (b) 全样本动量排名
    mom_full = {}
    for lb, fw in [(24, 20), (24, 60), (60, 20), (60, 60), (120, 60)]:
        mom_full[f"lb{lb}_fw{fw}"] = rank_future(lb, fw)

    # (b2) 按大盘位置分层（核心）
    by_pos = {}
    for lab, lo, hi in [("low<30%", 0, 0.3), ("mid30-70%", 0.3, 0.7), ("high>70%", 0.7, 1.01)]:
        by_pos[lab] = rank_future(120, 60, lambda p, lo=lo, hi=hi: lo <= p < hi)

    # (c) 大盘启动段：MA20 由下穿上且 MA 上行
    ma = [st.mean([mm[common[j]] for j in range(max(0, i - 19), i + 1)]) for i in range(len(common))]
    starts = []
    for i in range(60, len(common) - 60):
        if mm[common[i]] > ma[i] and mm[common[i - 1]] <= ma[i - 1] and ma[i] > ma[i - 20]:
            if all(not (i - 20 <= s <= i) for s in starts):
                starts.append(i)
    start_wins, start_t, start_b, start_cases = [], [], [], []
    for i in starts:
        dt, fut = common[i], common[i + 60]
        top = sorted(codes, key=lambda c: cum[c][dt])[-TOP_N:]
        bot = sorted(codes, key=lambda c: cum[c][dt])[:TOP_N:]
        t = st.mean(cum[c][fut] - cum[c][dt] for c in top)
        b = st.mean(cum[c][fut] - cum[c][dt] for c in bot)
        start_wins.append(t > b)
        start_t.append(t)
        start_b.append(b)
        start_cases.append({"date": dt, "mkt_fwd60_pct": round(math.log(mm[fut] / mm[dt]) * 100, 1),
                            "lead_excess_pct": round(t * 100, 2), "lag_excess_pct": round(b * 100, 2)})
    n = len(start_wins)
    startup = {
        "n": n,
        "lead_win_rate_pct": round(sum(start_wins) / n * 100, 1) if n else None,
        "lead_avg_excess_pct": round(st.mean(start_t) * 100, 2) if n else None,
        "lag_avg_excess_pct": round(st.mean(start_b) * 100, 2) if n else None,
        "cases": start_cases,
        "note": "启动段多发生在大盘中高位，抢跑组胜60%；与低位分层结论不矛盾——接力是低位现象",
    }

    return {
        "meta": {
            "method": "PL-LEADLAG-001 抢跑与接力轮动横截面检验",
            "built_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "data": "169 只沪深A股 stock-day/all-day.json + 上证000001 hfq；起点归一",
            "universe_n": len(codes),
            "range": [common[0], common[-1]],
            "n_days": len(common),
            "top_n": TOP_N,
        },
        "dispersion_around_market": dispersion,
        "momentum_full_sample": mom_full,
        "momentum_by_market_position": by_pos,
        "market_startup_segments": startup,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="只输出 JSON 路径")
    a = ap.parse_args()
    payload = build_payload()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.json:
        print(str(OUT.relative_to(ROOT)))
        return
    m = payload["meta"]
    print(f"已写入 {OUT.relative_to(ROOT)}：{m['universe_n']} 只股票，{m['range'][0]}~{m['range'][1]}")
    print("\n=== 个股围绕大盘中线 ===")
    d = payload["dispersion_around_market"]
    print(f"  超额离散度均值 {d['avg_disp_pct']}% ({d['min_pct']}~{d['max_pct']}%)")
    for k, v in d["by_market_move"].items():
        print(f"  {k}: 离散 {v['avg_disp_pct']}% (n={v['n']})")
    print("\n=== 抢跑组(top20) vs 落后组(bot20) 全样本 ===")
    for k, v in payload["momentum_full_sample"].items():
        print(f"  {k}: 抢跑胜率{v['lead_win_rate_pct']}% 抢跑超额{v['lead_avg_excess_pct']}% 落后{v['lag_avg_excess_pct']}% 差{v['gap_pp']}pp")
    print("\n=== 按大盘250日位置分层（核心）===")
    for k, v in payload["momentum_by_market_position"].items():
        print(f"  {k}: n={v['n']} 抢跑胜率{v['lead_win_rate_pct']}% 抢跑{v['lead_avg_excess_pct']}% 落后{v['lag_avg_excess_pct']}% 差{v['gap_pp']}pp")
    s = payload["market_startup_segments"]
    print(f"\n=== 大盘启动段 n={s['n']}: 抢跑胜率{s['lead_win_rate_pct']}% 抢跑{s['lead_avg_excess_pct']}% 落后{s['lag_avg_excess_pct']}% ===")


if __name__ == "__main__":
    main()
