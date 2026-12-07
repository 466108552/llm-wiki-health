#!/usr/bin/env python3
"""万华化学(600309) 季度产能利用 → 股价 传导跟踪（用户："跟踪不到月就采用季"）。

数据边界（诚实）：
 - 无"每月产能"连续序列（公开属卓创/隆众/ICIS付费库）；万华也不披露设计产能季度表
   （标的页 600309-万华化学.md 明确"设计产能表⏳待人工，年报仅定性表述"）。
 - 因此不硬算"产能利用率"分母。改用公告面板分系列【单季产量】(累计差分)作为
   "产能释放结果"的真实季度代理 + 【产销率=销量/产量】作为需求消化代理。
 - 装置事件（检修/复产/投产/退出，带日期）来自做T事件日历 §7 台账，按季度归入。

传导链检验：
 单季产量 → 净利（基本面锚）/ 产销率 → 毛利率（以量补价）/ 产量·销量 → 股价（市场是否买单）
 每行做全样本 + 剔除2025Q1/Q2极端点稳健性检验，识别伪相关。

用法：python3 scripts/build_quarterly_capacity.py
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
PANEL = BASE / "wiki/06-invest/04-meta/triad/operating_panel.json"
TC = BASE / "wiki/06-invest/04-meta/triad/transmission_chain.json"
OUT = BASE / "wiki/06-invest/04-meta/global-supply-demand/quarterly-capacity.json"

EX = {"2025Q1", "2025Q2"}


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


def build():
    panel = json.loads(PANEL.read_text(encoding="utf-8"))["panel"]
    tc = json.loads(TC.read_text(encoding="utf-8"))

    # 聚氨酯系列累计量 → 单季差分
    cum = {}
    for r in panel:
        q = f"{r['year']}Q{r['quarter']}"
        pu = r.get("volume_wan_ton", {}).get("聚氨酯系列", {})
        cum[q] = {"prod": pu.get("产量"), "sell": pu.get("销量")}

    def single(q):
        y, qq = int(q[:4]), int(q[-1])
        pq = f"{y}Q{qq-1}" if qq > 1 else None
        c = cum[q]
        prod = sell = None
        if c["prod"] is not None:
            if qq == 1 or not pq or cum.get(pq, {}).get("prod") is None:
                prod = c["prod"]
            else:
                prod = c["prod"] - cum[pq]["prod"]
        if c["sell"] is not None:
            if qq == 1 or not pq or cum.get(pq, {}).get("sell") is None:
                sell = c["sell"]
            else:
                sell = c["sell"] - cum[pq]["sell"]
        return prod, sell

    # 财务/股价映射
    fin = {r["quarter"]: r for r in tc["rows"]}

    rows = []
    for q in sorted(cum):
        prod, sell = single(q)
        f = fin.get(q, {})
        # 2023Q2 是H1累计（Q1缺），不当单季
        clean = q >= "2024Q1" and prod and sell
        rate = round(sell / prod * 100, 1) if prod and sell else None
        rows.append({
            "quarter": q,
            "prod_wt": prod, "sell_wt": sell, "sell_rate_pct": rate,
            "spread": f.get("spread_yuan_t"), "gm_pct": f.get("gm_pct"),
            "np_yi": f.get("np_yi"), "price_qend": f.get("price_qend"),
            "is_clean": bool(clean), "note": "H1累计非单季" if q == "2023Q2" else "",
        })

    clean = [r for r in rows if r["is_clean"]]

    # 装置事件（来自做T事件日历 §7 台账，带日期）
    events = [
        {"date": "2025-04", "quarter": "2025Q2", "actor": "万华", "type": "投产", "cap_wt": 120,
         "desc": "乙烯二期120万吨开车（乙烷/石脑油混进料）", "dir": "量增/石化", "src": "新浪财经盘点2026-01-20"},
        {"date": "2025-06", "quarter": "2025Q2", "actor": "万华", "type": "技改", "cap_wt": 100,
         "desc": "乙烯一期100万吨停产改造（丙烷改乙烷）→2026-01-09复产", "dir": "量减→增", "src": "新浪财经盘点2026-01-20"},
        {"date": "2025年内", "quarter": "2025Q4", "actor": "万华", "type": "新厂", "cap_wt": 33,
         "desc": "福建TDI第二套33万吨建成→TDI总产能144万吨", "dir": "量增", "src": "新浪财经盘点2026-01-20"},
        {"date": "2025-11-15", "quarter": "2025Q4", "actor": "万华", "type": "检修", "cap_wt": 100,
         "desc": "宁波MDI二期100万吨检修约2月→2026-01-17复产", "dir": "供给收缩(价利好)", "src": "events.csv+新浪财经"},
        {"date": "2025-12", "quarter": "2025Q4", "actor": "同行", "type": "降负", "cap_wt": 65,
         "desc": "巴斯夫安特卫普MDI 65万吨低负运行至2026-03", "dir": "供给收缩(价利好)", "src": "国信研报2025-12-19"},
        {"date": "2026-01", "quarter": "2026Q1", "actor": "同行", "type": "检修", "cap_wt": 40,
         "desc": "沙特MDI 40万吨计划检修约1月", "dir": "供给收缩(价利好)", "src": "国信研报2025-12-19"},
        {"date": "2026-02", "quarter": "2026Q1", "actor": "万华", "type": "投产", "cap_wt": 70,
         "desc": "福建MDI技改80→150万吨(+70)→总产能450万吨（公告口径2026Q2）", "dir": "量增", "src": "经营数据公告/国信研报"},
        {"date": "2026-07-15", "quarter": "2026Q3", "actor": "万华", "type": "检修", "cap_wt": None,
         "desc": "匈牙利BC停产检修→08-26复产", "dir": "供给收缩(价利好)", "src": "events.csv"},
        {"date": "2026-08-10", "quarter": "2026Q3", "actor": "万华", "type": "检修", "cap_wt": 110,
         "desc": "烟台MDI 110万吨检修45天→09-30复产", "dir": "供给收缩(价利好)", "src": "events.csv+生意社"},
        {"date": "2026-09", "quarter": "2026Q3", "actor": "同行", "type": "检修", "cap_wt": 20,
         "desc": "东曹(日本)MDI 20万吨检修约45天", "dir": "供给收缩(价利好)", "src": "生意社周报2026-09-11"},
        {"date": "2026-11-11", "quarter": "2026Q4", "actor": "同行", "type": "投产", "cap_wt": 60,
         "desc": "巴斯夫美国盖斯马MDI约60万吨投产(38→60)", "dir": "供给压力(价利空)", "src": "新浪财经2026-11-20"},
        {"date": "2026-11-25", "quarter": "2026Q4", "actor": "万华", "type": "检修", "cap_wt": 100,
         "desc": "宁波MDI二期再停产检修", "dir": "供给收缩(价利好)", "src": "events.csv2026-11-25"},
        {"date": "2026-12-18", "quarter": "2026Q4", "actor": "同行", "type": "退出", "cap_wt": 5,
         "desc": "韩国OCI永久终止TDI 5万吨", "dir": "供给收缩(价利好)", "src": "华安证券2026-09-09"},
    ]
    byq_events = {}
    for e in events:
        byq_events.setdefault(e["quarter"], []).append(e)

    # 相关性：源变量 vs 目标，全样本/剔极端
    def corr(src_key, tgt_key, ex=False):
        pairs = []
        for r in clean:
            if ex and r["quarter"] in EX:
                continue
            a, b = r.get(src_key), r.get(tgt_key)
            if a is not None and b is not None:
                pairs.append((a, b))
        return {"r": pearson([p[0] for p in pairs], [p[1] for p in pairs]), "n": len(pairs)}

    links = []
    for src, tgt, label in [
        ("prod_wt", "np_yi", "单季产量 → 归母净利"),
        ("prod_wt", "price_qend", "单季产量 → 季末股价"),
        ("sell_wt", "price_qend", "单季销量 → 季末股价"),
        ("sell_rate_pct", "gm_pct", "产销率 → 毛利率"),
        ("sell_rate_pct", "price_qend", "产销率 → 季末股价"),
        ("gm_pct", "price_qend", "毛利率 → 季末股价(同步)"),
    ]:
        links.append({
            "label": label, "all": corr(src, tgt), "ex": corr(src, tgt, True),
        })

    out = {
        "meta": {
            "generated": "2026-12-03", "subject": "600309 季度产能利用→股价传导跟踪",
            "boundary": ("无月度产能连续序列（付费库）、万华无设计产能季度表（年报仅定性）。"
                         "不硬算产能利用率分母；用公告面板【单季产量】(累计差分)作产能释放代理、"
                         "【产销率=销量/产量】作需求消化代理；装置事件来自做T台账§7。"
                         "相关为剔除极端点后仍稳健的相关、非因果；样本9季仅方向性，非买卖建议。"),
            "extreme_q": sorted(EX), "unit": "量=万吨(聚氨酯系列单季差分); 价=元/吨; 净利=亿元; 股价=元",
        },
        "rows": rows,
        "links": links,
        "events": events,
        "events_by_q": byq_events,
        "supply_notes": {
            "wh_mdi_capacity": "万华MDI总产能 380→450万吨（福建技改+70，公告口径2026Q2）",
            "global_mdi_capacity": "全球MDI产能约1112万吨（另口径1155），CR5 86%-91%",
            "gap": [{"year": 2026, "gap": 22}, {"year": 2027, "gap": 22}, {"year": 2028, "gap": 61}],
            "message": "新增(26-28共112万吨/中国80/万华70) vs 退出(欧洲70-110万吨/OCI TDI5万吨)双向重构",
        },
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"生成 {OUT} ({OUT.stat().st_size} 字节)")
    for l in links:
        print(f"  {l['label']}: 全r={l['all']['r']}(n{l['all']['n']}) 剔r={l['ex']['r']}(n{l['ex']['n']})")


if __name__ == "__main__":
    build()
