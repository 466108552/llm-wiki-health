#!/usr/bin/env python3
"""法律风险指标（GOVLEGAL-001，2026-12-06）：从已落盘公告提取法律风险事件。

零新增取数：只读 `04-meta/events/{code}-events.csv`（fetch_events.py 产物）
+ `04-meta/universe/universe.csv`（代码→名称）+ `stock-worth-now/ranking.json`（as_of）。

🚨 判据只认公告**标题**，不臆造责任认定、不预判调查结果（R3/R6）：
  - 主体角色：公司主体 / 个人（实控人、董监高）分级不同；
  - 事件性质：立案、行政处罚、重大诉讼/失信、监管措施、累计诉讼、司法冻结、违规事项；
  - 时效：公司立案无窗（与 V4 治理闸一致）；L1 其余 24 个月、L2 12 个月；L3 只标注。

噪声整条剔除（否则会把常规监管程序误判成风险）：
  尽职调查/内核/承诺函/保荐、非本公司事项、最近五年/三年汇总、管理办法、
  解除司法冻结、反倾销/反补贴、问询函（年报问询是常规披露监管，非违规认定）。
  🚨「公司提起诉讼」= 公司主动维权，降 L3；只有「重大诉讼」才升 L1；
  「撤诉/和解/结案/诉讼终结」= 已化解，降 L3 不进回避级（欣旺达误判案例）。

分级：
  L1 回避级  公司主体立案 / 行政处罚决定书（公司）/ 重大诉讼、重大仲裁 / 失信被执行人
  L2 降级级  个人立案或处罚 / 警示函 / 监管函 / 监管措施 / 纪律处分 /
             累计诉讼仲裁 / 司法冻结 / 违规减持担保经营
  L3 标注级  公司提起诉讼 / 一般仲裁事项 / 整改（仅登记，不改档）

输出：
  04-meta/legal-risk/legal-ranking.json
  04-meta/legal-risk/legal-ranking.csv
  13-market-views/stock-legal-rank.md
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import date
from pathlib import Path

INV = Path("wiki/06-invest")
EVENTDIR = INV / "04-meta" / "events"
UNIVERSE = INV / "04-meta" / "universe" / "universe.csv"
WORTH = INV / "04-meta" / "stock-worth-now" / "ranking.json"
OUTDIR = INV / "04-meta" / "legal-risk"
VIEW = INV / "13-market-views" / "stock-legal-rank.md"

# 事前写死的判据
EXCLUDE = (
    "尽职调查", "内核", "承诺函", "保荐", "财务顾问",
    "非本公司事项", "非本公司",
    "最近五年", "最近三年", "近五年", "近三年",
    "管理办法", "管理制度", "议事规则",
    "解除司法冻结", "解除冻结",
    "反倾销", "反补贴", "问询函", "问询",
)
# 已化解的诉讼不得留在 L1 回避级（欣旺达 2026-02 撤诉/和解误判案例）
RESOLVED = ("撤诉", "和解", "结案", "调解终结", "诉讼终结")
LEVEL_PRI = {"L1": 0, "L2": 1, "L3": 2}
PERSON = ("实际控制人", "董事长", "董事", "监事", "独立董事", "高级管理人员", "高管")
WINDOW_DAYS = {"L1": 24 * 30, "L2": 12 * 30}  # L3 无时效；公司立案无窗
LEVELS = ("L1", "L2", "L3")


def load_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def name_map() -> dict[str, str]:
    out: dict[str, str] = {}
    if not UNIVERSE.exists():
        return out
    with UNIVERSE.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            c, n = (r.get("code") or "").strip(), (r.get("name") or "").strip()
            if c and n:
                out[c] = n
    return out


def classify(title: str) -> tuple[str | None, str | None]:
    """标题 → (等级, 事件类型)；噪声返回 (None, None)。顺序敏感，先匹配先生效。"""
    if not title or any(x in title for x in EXCLUDE):
        return None, None
    if any(x in title for x in RESOLVED):
        return "L3", "诉讼化解(撤诉/和解/结案)"
    person = any(x in title for x in PERSON)

    if "立案告知书" in title or "立案调查" in title:
        return ("L2" if person else "L1"), ("个人立案" if person else "公司立案")
    if any(x in title for x in ("重大诉讼", "重大仲裁", "失信被执行人")):
        return "L1", "重大诉讼/失信"
    if "行政处罚决定书" in title or "行政处罚决定" in title:
        return ("L2" if person else "L1"), ("个人行政处罚" if person else "公司行政处罚")
    if "行政处罚" in title:
        return "L2", "行政处罚(告知书等)"
    if any(x in title for x in ("警示函", "监管函", "监管措施", "纪律处分")):
        return "L2", "监管措施"
    if any(x in title for x in ("累计诉讼", "累计仲裁", "诉讼、仲裁", "诉讼及仲裁")):
        return "L2", "累计诉讼仲裁"
    if any(x in title for x in ("股权被冻结", "股份被冻结", "司法冻结")):
        return "L2", "司法冻结"
    if any(x in title for x in ("违规减持", "违规担保", "违规经营")):
        return "L2", "违规事项"
    if any(x in title for x in ("提起诉讼", "仲裁事项", "诉讼事项", "整改")):
        return "L3", "一般涉诉/整改"
    return None, None


def active(d: str, level: str, kind: str, as_of: str) -> bool:
    """时效：公司立案无窗（V4 同源）；L1 其余 24 月、L2 12 月；L3 恒真。"""
    if level == "L3" or kind == "公司立案" or not as_of:
        return True
    try:
        return (date.fromisoformat(as_of) - date.fromisoformat(d)).days <= WINDOW_DAYS[level]
    except (ValueError, KeyError):
        return True


def main() -> None:
    worth = load_json(WORTH) or {}
    as_of = worth.get("meta", {}).get("src_as_of") or ""
    names = name_map()
    codes = {}

    for p in sorted(EVENTDIR.glob("*-events.csv")):
        code = p.name.split("-")[0]
        if not code.isdigit():
            continue
        hits = []
        with p.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                d = (r.get("date") or "")[:10]
                title = r.get("title") or ""
                level, kind = classify(title)
                if not level:
                    continue
                hits.append({
                    "date": d, "title": title, "url": r.get("url") or "",
                    "level": level, "kind": kind, "active": active(d, level, kind, as_of),
                })
        if not hits:
            continue
        # 等级优先、同级日期倒序：代表公告/flags 必须优先展示最高级事件
        def dkey(e):
            s = "".join(ch for ch in e["date"] if ch.isdigit())
            return -int(s) if s else 0
        hits.sort(key=lambda x: (LEVEL_PRI[x["level"]], dkey(x)))
        live = [h for h in hits if h["active"]]
        best = min((h["level"] for h in live), default=None)
        codes[code] = {
            "name": names.get(code) or (hits[0]["title"].split(":")[0].strip()),
            "level": best,
            "n": len(live),
            "all": len(hits),
            "events": hits,
            "flags": [],
        }

    # 票级化解：同主体后续已撤诉/和解/结案 ⇒ 整组「重大诉讼」降 L3，不留在回避级
    # 🚨 只改诉讼类事件，不动公司立案/行政处罚（欣旺达 2025-12 诉讼 → 2026-02 撤诉案例）
    for v in codes.values():
        if any(h["kind"].startswith("诉讼化解") and h["active"] for h in v["events"]):
            for h in v["events"]:
                if h["level"] == "L1" and h["kind"] == "重大诉讼/失信":
                    h["level"], h["kind"] = "L3", "诉讼化解(同主体后续撤诉/和解)"
    for v in codes.values():
        live = [h for h in v["events"] if h["active"]]
        v["level"] = min((h["level"] for h in live), default=None)
        v["n"] = len(live)
        v["flags"] = [f"{h['level']}-{h['kind']}@{h['date']}" for h in live[:6]]

    summary = Counter(v["level"] for v in codes.values())
    meta = {
        "built_at": str(date.today()),
        "as_of": as_of,
        "source": "04-meta/events/{code}-events.csv (fetch_events.py) + universe.csv + stock-worth-now/ranking.json",
        "files_scanned": len(list(EVENTDIR.glob("*-events.csv"))),
        "codes_with_legal_events": len(codes),
        "active": dict(summary),
        "rules": {
            "exclude": " / ".join(EXCLUDE),
            "resolved_to_L3": " / ".join(RESOLVED),
            "person_tokens": " / ".join(PERSON),
            "L1": "公司立案 / 公司行政处罚决定书 / 重大诉讼、重大仲裁 / 失信被执行人；公司立案无时效，其余24月",
            "L2": "个人立案处罚 / 警示函 / 监管函 / 监管措施 / 纪律处分 / 累计诉讼仲裁 / 司法冻结 / 违规事项；12月窗",
            "L3": "公司提起诉讼 / 一般仲裁 / 整改；只标注不改档",
        },
        "boundary": "只按公告标题机械归类；不判定责任、不预判调查结论、不构成买卖建议（R1/R3/R6）",
    }

    OUTDIR.mkdir(parents=True, exist_ok=True)
    (OUTDIR / "legal-ranking.json").write_text(
        json.dumps({"meta": meta, "codes": codes}, ensure_ascii=False, indent=1), encoding="utf-8")

    cols = ["code", "name", "level", "active", "date", "kind", "title", "url"]
    with (OUTDIR / "legal-ranking.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for c, v in sorted(codes.items()):
            for e in v["events"]:
                w.writerow({"code": c, "name": v["name"], "level": e["level"],
                            "active": e["active"], "date": e["date"], "kind": e["kind"],
                            "title": e["title"], "url": e["url"]})

    # ---- 视图页 ----
    L = [
        "---",
        'title: "个股法律风险事件登记（公告标题机械分级）"',
        'aliases: [法律风险, 法律事件, 立案处罚诉讼登记]',
        'tags: [kind:view, invest:foundation, qk:applied, freq:week]',
        'cssclasses: [sticky-table]',
        f'created: {meta["built_at"]}',
        f'updated: {meta["built_at"]}',
        'status: published', 'type: view', 'layer: L5',
        'domain: general', 'member: family', 'confidence: medium',
        '---', '',
        '# 个股法律风险事件登记（公告标题机械分级）', '',
        f'> [!NOTE] 从 `04-meta/events/` 的 **{meta["files_scanned"]} 只票**公告里机械提取法律风险事件，'
        f'按「主体角色 + 事件性质 + 时效」分 L1/L2/L3；当前 **{len(codes)} 只**有命中，'
        f'其中 L1 {summary.get("L1", 0)} / L2 {summary.get("L2", 0)} / L3 {summary.get("L3", 0)} 只。'
        '🚨 只登记**已发生的公告事实**，不判定责任、不预判调查结论、不是收益预测、不是买卖建议（R1/R3/R6）。', '',
        '## 1. 口径（事前写死）', '',
        '| 等级 | 事件 | 时效 | 排序影响 |',
        '|---|---|---|---|',
        '| L1 回避级 | 公司主体立案 / 公司行政处罚决定书 / 重大诉讼、重大仲裁 / 失信被执行人 | 公司立案无窗；其余 24 月 | 回避（与 V4 治理闸同源去重） |',
        '| L2 降级级 | 个人立案处罚 / 警示函 / 监管函 / 监管措施 / 纪律处分 / 累计诉讼仲裁 / 司法冻结 / 违规事项 | 12 月 | 可投档降一级 |',
        '| L3 标注级 | 公司提起诉讼 / 一般仲裁 / 整改 | 不过期 | 只显示不进排序 |', '',
        '🚨 整条剔除的噪声：' + ' / '.join(EXCLUDE) + '。'
        '其中**问询函**是年报问询等常规披露监管程序，非违规认定；'
        '**尽职调查/承诺函**是券商文件；**最近五年…整改情况**是历史汇总而非当期事件；'
        '**公司提起诉讼**是公司主动维权，只降 L3；'
        '**撤诉/和解/结案**=已化解，降 L3 不进回避级（欣旺达 2026-02 误判修正）。'
        '🚨「重大诉讼」标题无法区分原被告，按重大性归 L1 并保留原文链接，需人工核实角色。', '',
        f'> 时效基准 as_of = `{as_of or "—"}`；超窗事件仍保留在数据集里但标 `active=false`，不参与分级。', '',
    ]

    for lv, title in (("L1", "L1 回避级"), ("L2", "L2 降级级"), ("L3", "L3 标注级")):
        items = [(c, v) for c, v in sorted(codes.items()) if v["level"] == lv]
        L += [f'## {2 + LEVELS.index(lv)}. {title} — {len(items)} 只', '',
              '| 代码 | 名称 | 生效事件数 | 事件（日期·类型） | 代表公告 |',
              '|---|---|---:|---|---|']
        if not items:
            L.append('| — | （无） | — | — | — |')
        for c, v in items:
            ev = "；".join(f"{h['date']} {h['kind']}" for h in v["events"] if h["active"])
            first = next((h for h in v["events"] if h["active"]), v["events"][0])
            t = first["title"].replace("|", "\\|")
            L.append(f"| {c} | {v['name']} | {v['n']} | {ev} | [{t}]({first['url']}) |")
        L.append('')

    L += [
        '## 5. 边界与来源', '',
        '- 数据源：`04-meta/events/{code}-events.csv`（`fetch_events.py` 公告取数）；'
        '代码→名称 `04-meta/universe/universe.csv`；时效基准 `stock-worth-now/ranking.json`。**零新增取数**。',
        '- 复现：`python3 scripts/build_legal_risk.py`；机器读 `04-meta/legal-risk/legal-ranking.json`。',
        '- 消费方：[[wiki/06-invest/13-market-views/stock-worth-now|个股「当下值得投资」排序]]'
        '（L1 回避 / L2 降级，与 V4 治理闸同源去重）。',
        '- 🚨 未命中**不等于无风险**：只扫描了有 `events` 文件的票；公告标题未披露的诉讼、'
        '后续撤案/无罪/和解等结论均不在本页，需人工到交易所公告核实。', '',
        '## 6. 关联', '',
        '- 治理立案闸 → [[wiki/06-invest/13-market-views/stock-worth-now|当下值得投资排序]]',
        '- 退市排雷 → [[wiki/06-invest/13-market-views/stock-delist-risk|个股退市指标多维度筛查]]',
        '- 事件库 → [[wiki/06-invest/04-meta/events/920593-events|920593 事件样例]]', '',
        '> [!WARNING] 本页是知识库内部**已发生公告事实**的机械登记，'
        '不构成任何买入/卖出建议，也不预判监管调查结果（R1/R3/R6）。',
    ]
    VIEW.write_text("\n".join(L) + "\n", encoding="utf-8")

    print(f"scanned={meta['files_scanned']} codes={len(codes)} "
          f"L1={summary.get('L1', 0)} L2={summary.get('L2', 0)} L3={summary.get('L3', 0)}")
    for lv in LEVELS:
        print(f"  {lv}: " + "、".join(f"{c} {v['name']}" for c, v in sorted(codes.items())
                                     if v["level"] == lv))


if __name__ == "__main__":
    main()
