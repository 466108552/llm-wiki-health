#!/usr/bin/env python3
"""板块轮动两层检验（PL-SECTORROT-001）

把 PL-LEADLAG-001 的「抢跑/接力」框架上移一层（板块之间）与下沉一层（板块内部个股）。

两层口径（用户定档：分层最优）
  A 板块间轮动：申万一级 31 行业（周K 600根，2015-04~2026-12），相对上证 000001 周线超额动量
                top5/bot5，未来 4/12 周谁跑赢，按大盘 250 周位置分层。
                ——检验「低位轮到落后补涨、高位抢跑延续」在板块之间是否成立。
  B 板块内轮动：15 个主题赛道成分股（日线），个股相对「本赛道逐日等权收益」超额动量
                top1/4 vs bot1/4，未来 20/60 日谁跑赢。
                ——检验板块内部是「龙头延续」还是「高低切换」。

关键实现
  - 周K按 ISO 周去重（数据里 2026-12-02/12-03 是同一周两次抽样，保留最新一根）。
  - 赛道指数用「当日可用成分的对数收益等权均值」，不用全成分交集 —— 否则
    robot(18只)、chip-localization(11只) 因新股只剩 71/54 根共同交易日。
  - 个股超额用对数收益差 + 前缀和加速，避免逐时点重扫窗口。
  - 胜率配二项检验 z 值（z>1.96 视为显著偏离 50%）。

边界：描述性统计，非买卖建议 R1/R5/R6；单市场单阶段，周线起点受 600 根上限约束。
用法
  python3 scripts/build_sector_rotation.py                 # 两层都跑
  python3 scripts/build_sector_rotation.py --mode between  # 只跑板块间
  python3 scripts/build_sector_rotation.py --mode inner
  python3 scripts/build_sector_rotation.py --json          # 只打印输出路径
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import math
import pathlib
import statistics as st

ROOT = pathlib.Path(__file__).resolve().parent.parent
META = ROOT / "wiki" / "06-invest" / "04-meta"
SW = META / "sectors" / "sw-sectors-universe.csv"
SECWEEK = META / "quotes" / "sector-week" / "all-week.json"
IDXRAW = META / "price-model" / "000001-daily-2010-raw.json"
ALLDAY = META / "quotes" / "stock-day" / "all-day.json"
UNI = META / "universe" / "universe.csv"
OUT_B = META / "opening-behavior" / "sector-rotation.json"
OUT_I = META / "opening-behavior" / "sector-inner-rotation.json"

TOPK = 5          # 板块间：31 行业取 top5 / bot5
MIN_LB_DAYS = 300  # 板块内：赛道有效交易日下限（短于此只登记不回测）


def load(p):
    return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))


def wkey(d: str) -> str:
    y, w, _ = datetime.date.fromisoformat(d).isocalendar()
    return f"{y}-W{w:02d}"


def dedup_week(rows: list[dict]) -> list[dict]:
    """按 ISO 周去重，每周保留日期最新一根（处理同周重复抽样）。"""
    by = {}
    for r in rows:
        k = wkey(r["date"])
        if k not in by or r["date"] > by[k]["date"]:
            by[k] = r
    return sorted(by.values(), key=lambda x: x["date"])


def zsig(wins: int, n: int):
    """胜率偏离 50% 的二项检验 z 值。"""
    if not n:
        return None
    return round((wins - n * 0.5) / math.sqrt(n * 0.25), 2)


def zconservative(wins: int, n: int, fw: int):
    """重叠滚动窗口的保守 z：按未来窗口长度折减有效独立样本。

    日频 top/bot 用 lookback+fwd 重叠窗口，相邻时点信号高度相关，
    原始二项 z 会把 n 当成独立样本而夸大显著性（实测能到 |z|>10）。
    以 n/(fw+1) 作独立块数近似（block bootstrap 的粗估），z 按 sqrt(fw+1) 折减。
    仅作方向性参考，不等于正式显著性检验。
    """
    z = zsig(wins, n)
    if z is None:
        return None
    return round(z / math.sqrt(fw + 1), 2)


def pct(x):
    return round(x * 100, 2)


# ============================================================
# A 板块间轮动（申万一级 / 周线）
# ============================================================
def build_between():
    wk = load(SECWEEK)
    sw1 = [r for r in csv.DictReader(SW.open(encoding="utf-8-sig")) if r["level"] == "sw1"]
    sec = {}
    for r in sw1:
        rows = dedup_week(wk.get(r["code"], []))
        if len(rows) >= 200:
            sec[r["name"]] = {x["date"]: x["last"] for x in rows}
    idx = {x["date"]: x["close"] for x in dedup_week(load(IDXRAW)["rows"])}
    common = sorted(set.intersection(*[set(v) for v in sec.values()]) & set(idx))
    d0 = common[0]
    names = sorted(sec)
    cum = {s: {d: math.log(px[d] / px[d0]) - math.log(idx[d] / idx[d0]) for d in common}
           for s, px in sec.items()}

    # 大盘 250 周位置分位
    pos = []
    for i, d in enumerate(common):
        w = [idx[common[j]] for j in range(max(0, i - 249), i + 1)]
        pos.append((idx[d] - min(w)) / (max(w) - min(w)) if max(w) > min(w) else 0.5)

    # 横截面离散度（板块相对大盘）
    disp = []
    for i in range(1, len(common)):
        mr = idx[common[i]] / idx[common[i - 1]] - 1
        ex = [sec[s][common[i]] / sec[s][common[i - 1]] - 1 - mr for s in names]
        disp.append((mr, st.pstdev(ex)))
    disp_groups = {}
    for lab, pred in [("up>0.5%", lambda r: r > 0.005),
                      ("down<-0.5%", lambda r: r < -0.005),
                      ("flat", lambda r: abs(r) <= 0.005)]:
        v = [x[1] for x in disp if pred(x[0])]
        disp_groups[lab] = {"n": len(v), "avg_disp_pct": round(st.mean(v) * 100, 3) if v else None}
    dispersion = {"n_weeks": len(disp), "avg_disp_pct": round(st.mean(x[1] for x in disp) * 100, 3),
                  "by_market_move": disp_groups,
                  "note": "31行业围绕大盘中线：横截面超额离散度；大盘大涨时离散略升"}

    def rank(lb, fw, pf=None):
        w, tv, bv = [], [], []
        for i in range(lb, len(common) - fw):
            if pf and not pf(pos[i]):
                continue
            d, fut = common[i], common[i + fw]
            mom = {s: cum[s][d] - cum[s][common[i - lb]] for s in names}
            srt = sorted(names, key=lambda s: mom[s])
            top, bot = srt[-TOPK:], srt[:TOPK]
            t = st.mean(cum[s][fut] - cum[s][d] for s in top)
            b = st.mean(cum[s][fut] - cum[s][d] for s in bot)
            w.append(t > b)
            tv.append(t)
            bv.append(b)
        n = len(w)
        return {"n": n,
                "lead_win_rate_pct": round(sum(w) / n * 100, 1) if n else None,
                "lead_avg_excess_pct": pct(st.mean(tv)) if n else None,
                "lag_avg_excess_pct": pct(st.mean(bv)) if n else None,
                "gap_pp": pct(st.mean(tv) - st.mean(bv)) if n else None,
                "z": zsig(sum(w), n),
                "z_conservative": zconservative(sum(w), n, fw)}

    full = {}
    for lb, fw in [(12, 4), (12, 12), (24, 12), (52, 12), (52, 26)]:
        full[f"lb{lb}w_fw{fw}w"] = rank(lb, fw)

    by_pos = {}
    for lab, lo, hi in [("low<30%", 0, 0.3), ("mid30-70%", 0.3, 0.7), ("high>70%", 0.7, 1.01)]:
        by_pos[lab] = rank(24, 12, lambda p, lo=lo, hi=hi: lo <= p < hi)

    # 大盘启动段（20周均线上穿 + 均线上行）
    ma = [st.mean(idx[common[j]] for j in range(max(0, i - 19), i + 1)) for i in range(len(common))]
    starts = []
    for i in range(52, len(common) - 12):
        if idx[common[i]] > ma[i] and idx[common[i - 1]] <= ma[i - 1] and ma[i] > ma[i - 20]:
            if all(not (i - 20 <= s <= i) for s in starts):
                starts.append(i)
    cases = []
    sw, st_, sb = [], [], []
    for i in starts:
        d, fut = common[i], common[i + 12]
        srt = sorted(names, key=lambda s: cum[s][d])
        top, bot = srt[-TOPK:], srt[:TOPK]
        t = st.mean(cum[s][fut] - cum[s][d] for s in top)
        b = st.mean(cum[s][fut] - cum[s][d] for s in bot)
        sw.append(t > b)
        st_.append(t)
        sb.append(b)
        cases.append({"date": d, "mkt_fwd12w_pct": round(math.log(idx[fut] / idx[d]) * 100, 1),
                      "lead_excess_pct": pct(t), "lag_excess_pct": pct(b)})
    n = len(sw)
    startup = {"n": n, "lead_win_rate_pct": round(sum(sw) / n * 100, 1) if n else None,
               "lead_avg_excess_pct": pct(st.mean(st_)) if n else None,
               "lag_avg_excess_pct": pct(st.mean(sb)) if n else None,
               "z": zsig(sum(sw), n), "cases": cases,
               "note": "周线启动段样本少；与低位分层对照看抢跑是否在趋势初期领先"}

    return {
        "meta": {"method": "PL-SECTORROT-001-A 板块间轮动",
                 "built_at": datetime.datetime.now().isoformat(timespec="seconds"),
                 "data": "申万一级31行业周K(600根) + 上证000001 raw 日线聚周线；ISO周去重",
                 "universe_n": len(names), "range": [common[0], common[-1]],
                 "n_weeks": len(common), "top_k": TOPK,
                 "stat_note": "z=二项原始值；z_conservative 按 sqrt(fw+1) 折减重叠窗口自相关，仅作方向性参考；|z_conservative|>1.96 才算稳健显著"},
        "dispersion_around_market": dispersion,
        "momentum_full_sample": full,
        "momentum_by_market_position": by_pos,
        "market_startup_segments": startup,
    }


# ============================================================
# B 板块内个股轮动（主题赛道 / 日线）
# ============================================================
def build_inner():
    d = load(ALLDAY)
    uni = [r for r in csv.DictReader(UNI.open(encoding="utf-8-sig")) if r["non_a"] == "False"]

    def key(code):
        return ("sh" if code[0] in "69" else "sz") + code

    by = {}
    for r in uni:
        k = key(r["code"])
        if k in d:
            by.setdefault(r["sector"], []).append((k, r["name"]))
    alldates = sorted({x["date"] for v in d.values() for x in v})

    def logpx(k):
        return {x["date"]: math.log(x["last"]) for x in d[k]}

    per_sector = {}
    for s, mem in by.items():
        if len(mem) < 4:
            continue
        px = {k: logpx(k) for k, _ in mem}
        min_n = max(3, math.ceil(0.6 * len(mem)))
        rets = {}
        for i in range(1, len(alldates)):
            prev, cur = alldates[i - 1], alldates[i]
            rr = {}
            for k, _ in mem:
                if prev in px[k] and cur in px[k]:
                    rr[k] = px[k][cur] - px[k][prev]
            if len(rr) >= min_n:
                rets[cur] = rr
        days = sorted(rets)
        if len(days) < MIN_LB_DAYS:
            per_sector[s] = {"members": len(mem), "valid_days": len(days), "status": "short_history",
                             "note": "新股上市过短/成分交集不足，只登记不回测"}
            continue

        # 个股相对赛道等权超额（对数收益差），前缀和加速
        exc = {k: {} for k, _ in mem}
        for dt in days:
            avg = st.mean(rets[dt].values())
            for k, rv in rets[dt].items():
                exc[k][dt] = rv - avg
        pre, cnt = {}, {}
        for k, _ in mem:
            p, c = [0.0] * (len(days) + 1), [0] * (len(days) + 1)
            for j, dt in enumerate(days):
                p[j + 1] = p[j] + exc[k].get(dt, 0.0)
                c[j + 1] = c[j] + (1 if dt in exc[k] else 0)
            pre[k], cnt[k] = p, c

        # 大盘日线位置（映射日期→250日分位），供分层
        mkt = {r["date"]: r["close"] for r in load(IDXRAW)["rows"]}
        mkt_dates = sorted(mkt)
        mpos = {}
        for i, dt in enumerate(mkt_dates):
            w = [mkt[mkt_dates[j]] for j in range(max(0, i - 249), i + 1)]
            mpos[dt] = (mkt[dt] - min(w)) / (max(w) - min(w)) if max(w) > min(w) else 0.5

        def rank(lb, fw, pf=None):
            w, tv, bv = [], [], []
            for i in range(lb, len(days) - fw):
                if pf:
                    pp = mpos.get(days[i])
                    if pp is None or not pf(pp):
                        continue
                scored = {}
                for k, _ in mem:
                    nw = cnt[k][i] - cnt[k][i - lb]
                    nf = cnt[k][i + fw] - cnt[k][i]
                    if nw >= lb * 0.6 and nf >= fw * 0.6:
                        mw = (pre[k][i] - pre[k][i - lb]) / nw
                        mf = (pre[k][i + fw] - pre[k][i]) / nf
                        scored[k] = (mw, mf)
                if len(scored) < max(2, math.ceil(0.5 * len(mem))):
                    continue
                srt = sorted(scored, key=lambda k: scored[k][0])
                kk = max(2, len(scored) // 4)
                top, bot = srt[-kk:], srt[:kk]
                t = st.mean(scored[k][1] for k in top)
                b = st.mean(scored[k][1] for k in bot)
                w.append(t > b)
                tv.append(t)
                bv.append(b)
            n = len(w)
            return {"n": n,
                    "lead_win_rate_pct": round(sum(w) / n * 100, 1) if n else None,
                    "lead_avg_excess_pct": pct(st.mean(tv)) if n else None,
                    "lag_avg_excess_pct": pct(st.mean(bv)) if n else None,
                    "gap_pp": pct(st.mean(tv) - st.mean(bv)) if n else None,
                    "z": zsig(sum(w), n),
                    "z_conservative": zconservative(sum(w), n, fw)}

        combos = {}
        for lb, fw in [(20, 20), (60, 20), (120, 60)]:
            combos[f"lb{lb}d_fw{fw}d"] = rank(lb, fw)
        by_pos = {}
        for lab, lo, hi in [("low<30%", 0, 0.3), ("mid30-70%", 0.3, 0.7), ("high>70%", 0.7, 1.01)]:
            by_pos[lab] = rank(120, 60, lambda p, lo=lo, hi=hi: lo <= p < hi)
        per_sector[s] = {"members": len(mem), "valid_days": len(days),
                         "range": [days[0], days[-1]], "status": "ok",
                         "combos": combos, "by_market_position": by_pos}

    # 跨赛道汇总：按赛道等权（先赛道内取均值，再跨赛道平均），避免大赛道主导
    ok = {s: v for s, v in per_sector.items() if v.get("status") == "ok"}
    agg = {}
    for combo in ["lb20d_fw20d", "lb60d_fw20d", "lb120d_fw60d"]:
        gaps = [(s, v["combos"][combo]["gap_pp"], v["combos"][combo]["n"]) for s, v in ok.items()
                if v["combos"][combo]["n"] >= 30]
        if not gaps:
            continue
        wins = sum(1 for _, g, _ in gaps if g and g > 0)
        agg[combo] = {"n_sectors": len(gaps), "sector_win_rate_pct": round(wins / len(gaps) * 100, 1),
                      "avg_gap_pp": round(st.mean(g for _, g, _ in gaps), 3),
                      "z": zsig(wins, len(gaps)),
                      "by_sector": {s: {"gap_pp": g, "n": n} for s, g, n in gaps}}

    return {
        "meta": {"method": "PL-SECTORROT-001-B 板块内个股轮动",
                 "built_at": datetime.datetime.now().isoformat(timespec="seconds"),
                 "data": "15主题赛道成分股(all-day.json) + 上证000001日线；逐日可用成分等权对数收益",
                 "n_sectors_total": len(by), "n_sectors_backtested": len(ok),
                 "min_valid_days": MIN_LB_DAYS,
                 "stat_note": "日频重叠窗口自相关强：原始 z 会被夸大（实测 |z|>10）；以 z_conservative（按 sqrt(fw+1) 折减）为准，仅作方向性参考；赛道等权汇总 n 为赛道数（≤13），统计功效低"},
        "aggregate_by_sector_equal_weight": agg,
        "per_sector": per_sector,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["between", "inner", "all"], default="all")
    ap.add_argument("--json", action="store_true", help="只输出 JSON 路径")
    a = ap.parse_args()

    outputs = []
    if a.mode in ("between", "all"):
        p = build_between()
        OUT_B.parent.mkdir(parents=True, exist_ok=True)
        OUT_B.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
        outputs.append(OUT_B)
    if a.mode in ("inner", "all"):
        p = build_inner()
        OUT_I.parent.mkdir(parents=True, exist_ok=True)
        OUT_I.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
        outputs.append(OUT_I)

    if a.json:
        for o in outputs:
            print(str(o.relative_to(ROOT)))
        return
    for o in outputs:
        print("已写入", o.relative_to(ROOT))

    if a.mode in ("between", "all"):
        p = json.loads(OUT_B.read_text(encoding="utf-8"))
        m = p["meta"]
        print(f"\n=== A 板块间轮动：{m['universe_n']}行业 {m['range'][0]}~{m['range'][1]} 共{m['n_weeks']}周 ===")
        d = p["dispersion_around_market"]
        print(f"  板块围绕大盘离散度 {d['avg_disp_pct']}%")
        for k, v in p["momentum_full_sample"].items():
            print(f"  {k}: 抢跑胜率{v['lead_win_rate_pct']}% 抢跑{v['lead_avg_excess_pct']}% 落后{v['lag_avg_excess_pct']}% 差{v['gap_pp']}pp z保={v['z_conservative']}")
        print("  -- 按大盘位置(24w/12w) --")
        for k, v in p["momentum_by_market_position"].items():
            print(f"  {k}: n={v['n']} 抢跑胜率{v['lead_win_rate_pct']}% 差{v['gap_pp']}pp z保={v['z_conservative']}")
        s = p["market_startup_segments"]
        print(f"  启动段 n={s['n']}: 抢跑胜率{s['lead_win_rate_pct']}% 差{round((s['lead_avg_excess_pct'] or 0)-(s['lag_avg_excess_pct'] or 0),2)}pp")

    if a.mode in ("inner", "all"):
        p = json.loads(OUT_I.read_text(encoding="utf-8"))
        m = p["meta"]
        print(f"\n=== B 板块内轮动：回测{m['n_sectors_backtested']}/{m['n_sectors_total']}赛道 ===")
        for combo, v in p["aggregate_by_sector_equal_weight"].items():
            print(f"  {combo}: 赛道胜率{v['sector_win_rate_pct']}% 平均差{v['avg_gap_pp']}pp z={v['z']}")
        for s, v in p["per_sector"].items():
            if v.get("status") != "ok":
                print(f"  {s}: 仅登记({v['valid_days']}天)")
            else:
                c = v["combos"]["lb120d_fw60d"]
                print(f"  {s}: {v['members']}只 {v['valid_days']}天 120/60 抢跑胜率{c['lead_win_rate_pct']}% 差{c['gap_pp']}pp z保={c['z_conservative']}")


if __name__ == "__main__":
    main()
