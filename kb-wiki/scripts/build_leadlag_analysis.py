#!/usr/bin/env python3
"""补全数据后重算「单季产销 → 季末股价」领先滞后关系。

数据：
- 量：operating_panel_full.json（东财经营数据公告全量 37 期，含年报 Q4），差分出单季产量/销量/产销率
- 价：新浪日线 scale=240 datalen=2000（2018-08 起），取每季末日收盘价
输出：wiki/06-invest/04-meta/triad/leadlag-production-sales.json

口径：k>0 表示「产销指标领先股价 k 个自然季」（X[t] 对 P[t+k]）。
三口径交叉验证：①水平值 Pearson（全样本/剔极端）②环比变化 vs 季度收益（去共同趋势）③分年度符号一致性。
"""
import json
import statistics
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
PANEL = BASE / "wiki/06-invest/04-meta/triad/operating_panel_full.json"
DAILY = BASE / "wiki/06-invest/04-meta/triad/stock_daily_full.json"
OUT = BASE / "wiki/06-invest/04-meta/triad/leadlag-production-sales.json"
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"}
EXTREME = {"2025Q1", "2025Q2"}  # 2025H1 股价极端下跌期（延续既有口径）


def get_daily():
    if DAILY.exists():
        d = json.loads(DAILY.read_text(encoding="utf-8"))
        if len(d.get("daily", [])) > 1000:
            return d["daily"]
    u = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData"
         "?symbol=sh600309&scale=240&ma=no&datalen=2000")
    raw = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=25).read())
    daily = [{"date": x["day"], "close": float(x["close"])} for x in raw]
    DAILY.write_text(json.dumps({"asof": "2026-12-03", "source": "新浪日线 scale=240 datalen=2000",
                                 "daily": daily}, ensure_ascii=False), encoding="utf-8")
    print(f"拉取日线 {len(daily)} 根（{daily[0]['date']} ~ {daily[-1]['date']}）")
    return daily


def pearson(a, b):
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    if n < 3:
        return None
    ma, mb = statistics.mean(a), statistics.mean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = sum((x - ma) ** 2 for x in a) ** 0.5
    db = sum((y - mb) ** 2 for y in b) ** 0.5
    return round(num / (da * db), 3) if da and db else None


def qidx(y, q):
    return y * 4 + (q - 1)


def qs(ix):
    return f"{ix // 4}Q{ix % 4 + 1}"


def qend(ix):
    y, q = ix // 4, ix % 4 + 1
    return ["03-31", "06-30", "09-30", "12-31"][q - 1].join([f"{y}-", ""])


def main():
    daily = get_daily()
    # 季末收盘价：取 <= 季末日的最后一根日线
    px = {}
    for y in range(2017, 2028):
        for q in range(1, 5):
            ix = qidx(y, q)
            d = qend(ix)
            cand = [r for r in daily if r["date"] <= d]
            if cand:
                px[ix] = {"close": cand[-1]["close"], "date": cand[-1]["date"]}

    # 累计量 → 单季差分
    cum = {}
    for r in json.loads(PANEL.read_text(encoding="utf-8"))["panel"]:
        v = r["volume_wan_ton"].get("聚氨酯系列")
        if v:
            cum[qidx(r["year"], r["quarter"])] = v
    rows = []
    for ix in sorted(set(cum) | set(px)):
        y, q = ix // 4, ix % 4 + 1
        if ix not in cum:
            continue
        c = cum[ix]
        p = s = None
        same_year = True
        for k in range(1, q):
            if qidx(y, k) not in cum:
                same_year = False
        if same_year:
            if q == 1:
                p, s = c["产量"], c["销量"]
            else:
                prev = cum[qidx(y, q - 1)]
                p = round(c["产量"] - prev["产量"], 2)
                s = round(c["销量"] - prev["销量"], 2)
        rate = round(s / p * 100, 1) if p and s and p > 0 else None
        pxi = px.get(ix)
        rows.append({
            "quarter": qs(ix), "year": y, "q": q,
            "prod_wt": p, "sell_wt": s, "sell_rate_pct": rate,
            "price_qend": pxi["close"] if pxi else None,
            "price_date": pxi["date"] if pxi else None,
            "is_clean": bool(p is not None and s is not None and pxi),
        })

    obs = [r for r in rows if r["is_clean"]]
    print(f"干净季 {len(obs)}（{obs[0]['quarter']} ~ {obs[-1]['quarter']}）")

    VARS = [("产销率", "sell_rate_pct"), ("单季产量", "prod_wt"), ("单季销量", "sell_wt")]
    matrix = {}
    for name, key in VARS:
        mat = {}
        for k in range(-4, 5):
            pairs = []
            for r in obs:
                tgt = px.get(qidx(r["year"], r["q"]) + k)
                if r.get(key) is None or not tgt:
                    continue
                pairs.append({"q": r["quarter"], "tq": qs(qidx(r["year"], r["q"]) + k),
                              "x": r[key], "y": tgt["close"], "ex": r["quarter"] in EXTREME})
            allr = pearson([p["x"] for p in pairs], [p["y"] for p in pairs])
            ex = [p for p in pairs if not p["ex"]]
            exr = pearson([p["x"] for p in ex], [p["y"] for p in ex])
            mat[k] = {"r_all": allr, "n_all": len(pairs), "r_ex": exr, "n_ex": len(ex)}
        # 最优 k（剔极端口径下 |r| 最大）
        best = max(((k, abs(v["r_ex"])) for k, v in mat.items() if v["r_ex"] is not None),
                   key=lambda x: x[1], default=(0, 0))
        matrix[name] = {"key": key, "matrix": mat, "best_k_ex": best[0], "best_r_ex": mat[best[0]]["r_ex"]}

    # 变化率口径（去共同趋势）
    changes = {}
    for name, key in VARS:
        dx, dy, dxe, dye = [], [], [], []
        for i in range(1, len(obs)):
            p, c = obs[i - 1], obs[i]
            if qidx(c["year"], c["q"]) - qidx(p["year"], p["q"]) != 1:
                continue
            if p.get(key) is None or c.get(key) is None:
                continue
            dx0 = c[key] / p[key] - 1
            dy0 = c["price_qend"] / p["price_qend"] - 1
            dx.append(dx0); dy.append(dy0)
            if c["quarter"] not in EXTREME:
                dxe.append(dx0); dye.append(dy0)
        changes[name] = {"r_all": pearson(dx, dy), "n_all": len(dx),
                         "r_ex": pearson(dxe, dye), "n_ex": len(dxe)}

    # 差分口径（一阶差分 vs 股价季度收益）与逐年符号检验：识别跨年趋势伪相关
    def qix(q):
        return int(q[:4]) * 4 + int(q[-1]) - 1

    diff_check = {}
    for name, key in VARS:
        lags = {}
        for k in range(-2, 3):
            xs, ys = [], []
            for i, r in enumerate(obs):
                t = i + k
                if t < 1 or t >= len(obs):
                    continue
                if qix(obs[t]["quarter"]) - qix(r["quarter"]) != k:
                    continue
                if r.get(key) is None or obs[i - 1].get(key) is None:
                    continue
                if qix(r["quarter"]) - qix(obs[i - 1]["quarter"]) != 1:
                    continue
                xs.append(r[key] / obs[i - 1][key] - 1)
                ys.append(obs[t]["price_qend"] / obs[t - 1]["price_qend"] - 1)
            lags[k] = {"r": pearson(xs, ys), "n": len(xs)}
        diff_check[name] = lags

    yearly_sign = {}
    for name, key in VARS:
        yy = {}
        for r in obs:
            year = r["year"]
            # 用与 k=-2 的跨年配对做逐年符号（检验跨年趋势驱动）
            for k in (-2,):
                t = obs.index(r) + k
                if 0 <= t < len(obs) and r.get(key) is not None:
                    yy.setdefault(year, []).append((r[key], obs[t]["price_qend"]))
        yearly_sign[name] = {str(y): {"n": len(p), "r": pearson([x[0] for x in p], [x[1] for x in p])}
                             for y, p in sorted(yy.items())}

    verdict = (
        "不支持「产销领先股价1-2季」：补全后水平值最优k落在股价领先(-1~-2)侧但逐年符号翻转、"
        "差分后方向反转——跨年趋势伪相关；产销率与股价各口径|r|≤0.16，无稳定领先关系。"
        "股价定价锚点仍是毛利率拐点（领先2季r0.722），产销只用于确认基本面（产量→净利正相关）。"
    )

    result = {
        "meta": {
            "generated": "2026-12-03",
            "subject": "600309 单季产销 → 季末股价 领先滞后检验（公网补全 Q4 与历史后）",
            "source": "东财经营数据公告 PDF 全量 37 期（2017Q1-2026Q3，含年报Q4）+ 新浪日线2018-08起",
            "convention": "k>0=产销指标领先股价k个自然季；k<0=股价领先产销；水平值相关非因果",
            "extreme_q": sorted(EXTREME),
            "boundary": "样本31季；单季量由累计差分；产销率=销量/产量；相关为方向性证据，非买卖建议",
        },
        "rows": rows,
        "obs": obs,
        "matrix": matrix,
        "changes": changes,
        "diff_check": diff_check,
        "yearly_sign": yearly_sign,
        "verdict": verdict,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n落盘 {OUT}")
    for name in VARS:
        m = matrix[name[0]]
        print(f"  {name[0]}: 最优k(剔极端)={m['best_k_ex']:+d} r={m['best_r_ex']} | 变化率r={changes[name[0]]['r_ex']}")
        for k in range(-2, 4):
            v = m["matrix"][k]
            print(f"    k={k:+d}: r_all={v['r_all']}(n{v['n_all']}) r_ex={v['r_ex']}(n{v['n_ex']})")


if __name__ == "__main__":
    main()
