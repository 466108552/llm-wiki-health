#!/usr/bin/env python3
"""个股退市指标多维度筛查（2024 退市新规口径）——知识库内部风险登记，非退市判定。

为什么做这一层：三榜一屏对比只能看到「值不值得研究」，看不到「会不会踩到退市」。
退市是本金归零级风险，必须在研究清单之前先过一遍硬指标。本脚本把退市新规
拆成可机读的维度，逐股登记「命中 / 未命中 / 未检」，让一屏对比能先排除高危标的。

## 维度与阈值（2024-04 沪深交易所退市新规，财务类自 2025 年报适用）
财务类（强制退市，触及即 *ST，次年仍触及退市）：
  D1 亏损+低营收   扣非前后净利孰低<0 且 营收<门槛  → 主板 3 亿 / 科创创业 1 亿
                   （2024 新规主板由 1 亿提至 3 亿；净利以扣非前后孰低为准）
  D2 净资产为负     最近年报期末净资产<0（本库用 总市值÷PB 反推每股口径近似，标推算）
  D3 审计非标       财报被出具无法表示/否定意见（screen v3 条款；仅 28 只已检，余「未检」）
交易类（强制退市，无整理期）：
  D4 面值           连续 20 日收盘价<1 元 → 本库只有单日快照，命中标「疑似·需核实连续20日」
  D5 市值           连续 20 日总市值<门槛 → 主板 5 亿 / 科创创业 3 亿（2024 新规主板由 3 亿提至 5 亿）
  D6 股东人数       期末股东户数<2000（holder.csv，季度口径）
规范类（2024 新增，递进 ST→*ST→退市）：
  D7 资金占用       控股股东非经营性占用≥2 亿 或 >净资产30% 且限期未还
  D8 内控非标       内控审计无法表示/否定意见
  D9 控制权无序争夺
重大违法类：
  D10 财务造假      1 年造假≥2亿且占比≥30% / 2 年累计≥3亿且占比≥20% / 连续 3 年造假

## 数据边界（R3 缺数据不臆造）
  - D7/D8/D9/D10 无结构化数据源 → 一律「未检」，绝不写「通过」。
  - D4/D5 只有单日行情快照，规则要求是「连续 20 个交易日」，命中只标疑似、不判退市。
  - 净资产为 D2 用 quotes.csv 的 总市值/PB 反推（近似值，非年报所有者权益科目），标注「推算」。
  - 港股/美股（代码非 6 位数字）不适用 A 股退市规则 → 整行标「非A股·规则不适用」。
  - screen 的 v3「未见非标公告」≠ 审计通过，只覆盖 28 只；余 100+ 只 D3 标「未检」。

## 守界
  R1 不荐股；R3 缺数据不臆造；R6 不把「未命中」写成「安全」。
  本脚本是退市**指标登记**，不是交易所退市判定，不构成买卖建议。

## 输出
  04-meta/delist-risk/risk.json     meta + 逐股全维度
  04-meta/delist-risk/ranking.csv   一屏对比主表
  13-market-views/stock-delist-risk.md  退市风险视图（高危/连亏/疑似清单）
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_weekly_direction as bwd  # noqa: E402

INV = bwd.INV
RANKDIR = INV / "04-meta" / "stock-composite-rank"
OUTDIR = INV / "04-meta" / "delist-risk"
VIEWDIR = INV / "13-market-views"
FIN = INV / "04-meta" / "financials"
HOLDER = INV / "04-meta" / "holder" / "holder.csv"
SCRDIR = INV / "04-meta" / "screen"

DASH = "—"
UNCHECKED = "未检"
NA = "非A股"
APPLICABLE = "A股"

# 2024 退市新规门槛（亿元）
REV_FLOOR = {"主板": 3.0, "科创": 1.0, "创业": 1.0, "北交": 1.0}
MV_FLOOR = {"主板": 5.0, "科创": 3.0, "创业": 3.0, "北交": 3.0}
PAR_VALUE = 1.0          # 面值退市 1 元
HOLDER_MIN = 2000        # 股东人数退市 <2000
OCCUPY_YI = 2.0          # 资金占用 2 亿
OCCUPY_NA_PCT = 30.0     # 或净资产 30%

CSV_HEADER = [
    "代码", "名称", "分组", "市场", "板块",
    "D1亏损低营收", "D2净资产负", "D3审计非标", "D4面值<1元", "D5市值<门槛", "D6股东<2000",
    "D7资金占用", "D8内控非标", "D9控制权", "D10造假",
    "最新年报净利(亿)", "最新年报扣非(亿)", "最新年报营收(亿)", "营收门槛(亿)",
    "当前股价(元)", "当前市值(亿)", "市值门槛(亿)", "推算净资产(亿)", "股东户数",
    "退市风险等级", "触发维度", "数据说明",
]


def esc(x) -> str:
    return str(x).replace("|", "\\|")


def num(v):
    if v is None or v == "" or v == DASH:
        return None
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def market_board(code: str) -> tuple[str, str]:
    """返回 (市场, 板块)。代码非 6 位纯数字 → 非A股（港股/美股）。"""
    if not (code.isdigit() and len(code) == 6):
        return NA, DASH
    if code.startswith(("600", "601", "603", "605")):
        return APPLICABLE, "主板"
    if code.startswith(("000", "001", "002", "003")):
        return APPLICABLE, "主板"
    if code.startswith(("300", "301")):
        return APPLICABLE, "创业"
    if code.startswith("688"):
        return APPLICABLE, "科创"
    if code.startswith(("8", "4", "920")):
        return APPLICABLE, "北交"
    return APPLICABLE, "主板"  # 其余 A 股按主板从严


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main() -> int:
    rank = json.loads((RANKDIR / "ranking.json").read_text(encoding="utf-8"))
    pool = rank["main"] + rank["uncovered"]

    # 财务：最新年报 + 连续亏损年数
    annual: dict[str, list[dict]] = {}
    for r in read_csv(FIN / "annual.csv"):
        annual.setdefault(r["code"], []).append(r)
    for rs in annual.values():
        rs.sort(key=lambda x: x.get("year", ""), reverse=True)

    # 行情：市值 / PB / 股价
    quotes = {r["code"]: r for r in read_csv(FIN / "quotes.csv")}

    # 股东户数：取最新期末
    holders: dict[str, dict] = {}
    for r in read_csv(HOLDER):
        c = r["code"]
        if c not in holders or r.get("end_date", "") > holders[c].get("end_date", ""):
            holders[c] = r

    # screen 审计条款（v3）—— 仅已检标的
    scr: dict[str, dict] = {}
    for p in SCRDIR.glob("*.json"):
        try:
            o = json.loads(p.read_text(encoding="utf-8"))
            scr[p.stem] = o
        except (OSError, ValueError):
            continue

    recs: list[dict] = []
    for x in pool:
        code = x["code"]
        market, board = market_board(code)
        row: dict = {
            "code": code, "name": x["name"], "sector_cn": x["sector_cn"],
            "market": market, "board": board,
        }

        if market == NA:
            row.update({
                "d1": NA, "d2": NA, "d3": NA, "d4": NA, "d5": NA, "d6": NA,
                "d7": NA, "d8": NA, "d9": NA, "d10": NA,
                "np": None, "deduct": None, "rev": None, "rev_floor": None,
                "price": None, "mv": None, "mv_floor": None, "na": None, "holder": None,
                "level": "不适用",
                "triggers": [],
                "note": "港股/美股代码，A股退市规则不适用；境外市场退市规则另判，本库未覆盖",
            })
            recs.append(row)
            continue

        rs = annual.get(code, [])
        latest = rs[0] if rs else {}
        np_yi = num(latest.get("net_profit_yi"))
        ded_yi = num(latest.get("deduct_np_yi"))
        rev_yi = num(latest.get("revenue_yi"))
        rev_floor = REV_FLOOR.get(board, 3.0)

        q = quotes.get(code, {})
        price = num(q.get("price"))
        mv = num(q.get("total_mv_yi"))
        pb = num(q.get("pb"))
        na = mv / pb if (mv is not None and pb not in (None, 0)) else None  # 净资产推算
        mv_floor = MV_FLOOR.get(board, 5.0)

        h = holders.get(code, {})
        holder_num = num(h.get("holder_num"))

        # D1 亏损 + 低营收（扣非前后孰低）
        lower = min(v for v in (np_yi, ded_yi) if v is not None) if (np_yi is not None or ded_yi is not None) else None
        d1 = "命中" if (lower is not None and lower < 0 and rev_yi is not None and rev_yi < rev_floor) else "未命中"
        if lower is None or rev_yi is None:
            d1 = UNCHECKED

        # D2 净资产为负（推算）
        d2 = "命中(推算)" if (na is not None and na < 0) else ("未命中(推算)" if na is not None else UNCHECKED)

        # D3 审计非标：仅 screen 已检且 v3 命中；未检标未检
        so = scr.get(code)
        if so:
            v3 = next((v for v in (so.get("veto") or []) if v.get("id") == "v3"), None)
            d3 = "命中" if v3 and v3.get("hit") else "未见非标公告(≠通过)"
        else:
            d3 = UNCHECKED

        # D4 面值（单日快照，规则需连续20日）
        d4 = "疑似·需核实连续20日" if (price is not None and price < PAR_VALUE) else ("未命中(单日)" if price is not None else UNCHECKED)

        # D5 市值（单日快照）
        d5 = "疑似·需核实连续20日" if (mv is not None and mv < mv_floor) else ("未命中(单日)" if mv is not None else UNCHECKED)

        # D6 股东人数
        d6 = "命中" if (holder_num is not None and holder_num < HOLDER_MIN) else ("未命中" if holder_num is not None else UNCHECKED)

        # D7-D10 无结构化数据源
        d7 = d8 = d9 = d10 = UNCHECKED

        # 连续亏损年数（年报口径，退市前兆参考）
        loss_years = 0
        for r in rs[:5]:
            v = num(r.get("net_profit_yi"))
            if v is not None and v < 0:
                loss_years += 1
            else:
                break

        triggers: list[str] = []
        if d1 == "命中":
            triggers.append("D1财务组合")
        if d2.startswith("命中"):
            triggers.append("D2净资产负")
        if d3 == "命中":
            triggers.append("D3审计非标")
        if d4.startswith("疑似"):
            triggers.append("D4面值")
        if d5.startswith("疑似"):
            triggers.append("D5市值")
        if d6 == "命中":
            triggers.append("D6股东数")

        # 分级：命中退市硬指标→高；连续>=2年亏损或单条疑似→关注；否则未见(可检维度内)
        if triggers:
            level = "高"
        elif loss_years >= 2:
            level = "中"
            triggers.append(f"连续{loss_years}年亏损")
        elif loss_years == 1:
            level = "观察"
            triggers.append("最近年报亏损")
        else:
            level = "未见(可检维度)"

        row.update({
            "d1": d1, "d2": d2, "d3": d3, "d4": d4, "d5": d5, "d6": d6,
            "d7": d7, "d8": d8, "d9": d9, "d10": d10,
            "np": np_yi, "deduct": ded_yi, "rev": rev_yi, "rev_floor": rev_floor,
            "price": price, "mv": mv, "mv_floor": mv_floor, "na": na, "holder": holder_num,
            "loss_years": loss_years, "level": level, "triggers": triggers,
            "note": ("净资产=总市值÷PB推算(近似,非年报科目)；D4/D5单日快照非连续20日；"
                     "D3仅screen已检28只；D7-D10无数据源未检"),
        })
        recs.append(row)

    order = {"高": 0, "中": 1, "观察": 2, "未见(可检维度)": 3, "不适用": 4}
    recs.sort(key=lambda x: (order.get(x["level"], 9), x["code"]))

    def fmt(v, d=2, suf=""):
        return DASH if v is None else f"{v:.{d}f}{suf}"

    # CSV
    OUTDIR.mkdir(parents=True, exist_ok=True)
    VIEWDIR.mkdir(parents=True, exist_ok=True)
    with (OUTDIR / "ranking.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADER)
        for r in recs:
            w.writerow([
                r["code"], r["name"], r["sector_cn"], r["market"], r["board"],
                r["d1"], r["d2"], r["d3"], r["d4"], r["d5"], r["d6"],
                r["d7"], r["d8"], r["d9"], r["d10"],
                fmt(r.get("np")), fmt(r.get("deduct")), fmt(r.get("rev")), fmt(r.get("rev_floor")),
                fmt(r.get("price")), fmt(r.get("mv")), fmt(r.get("mv_floor")), fmt(r.get("na")),
                fmt(r.get("holder"), 0), r["level"], "、".join(r["triggers"]) or "无", r["note"],
            ])

    cnt = Counter(r["level"] for r in recs)
    hi = [r for r in recs if r["level"] == "高"]
    mid = [r for r in recs if r["level"] in ("中", "观察")]
    meta = {
        "built_at": date.today().isoformat(),
        "rule": "2024-04 沪深退市新规；财务类自2025年报适用",
        "thresholds": {
            "D1": {"主板营收(亿)": 3.0, "科创创业北交营收(亿)": 1.0, "净利口径": "扣非前后孰低"},
            "D2": "净资产<0（本库用 总市值÷PB 推算，近似）",
            "D3": "审计无法表示/否定（screen v3，仅28只已检）",
            "D4": f"收盘价<{PAR_VALUE}元（单日快照，规则需连续20日）",
            "D5": {"主板市值(亿)": 5.0, "科创创业北交市值(亿)": 3.0, "说明": "单日快照，规则需连续20日"},
            "D6": f"股东户数<{HOLDER_MIN}（季度口径）",
            "D7": f"资金占用≥{OCCUPY_YI}亿或>{OCCUPY_NA_PCT}%净资产（无数据源·未检）",
            "D8": "内控非标审计意见（无数据源·未检）",
            "D9": "控制权无序争夺（无数据源·未检）",
            "D10": "财务造假量化门槛（无数据源·未检）",
        },
        "counts": {
            "total": len(recs), "gao": cnt.get("高", 0), "zhong": cnt.get("中", 0),
            "guancha": cnt.get("观察", 0), "weijian": cnt.get("未见(可检维度)", 0),
            "na": cnt.get("不适用", 0),
        },
        "compliance": (
            "R1 不荐股；R3 缺数据记未检不臆造；R6 不把未命中写成安全。"
            "本脚本是退市指标登记，非交易所退市判定，不构成买卖建议。"
        ),
    }
    (OUTDIR / "risk.json").write_text(
        json.dumps({"meta": meta, "records": recs}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # 视图
    out = [
        "---",
        'title: "个股退市指标多维度筛查（2024 退市新规）"',
        "aliases: [退市风险筛查, 退市指标, 退市雷达]",
        "tags: [kind:view, invest:screening, qk:applied, freq:week]",
        f"created: {date.today().isoformat()}", f"updated: {date.today().isoformat()}",
        "status: published", "type: view", "layer: L5",
        "domain: general", "member: family", "confidence: medium",
        "---", "",
        "# 个股退市指标多维度筛查（2024 退市新规）", "",
        "> [!NOTE] 这是**退市指标登记**，不是交易所退市判定，也不构成买卖建议（R1）。"
        "分「高/中/观察/未见(可检维度)/不适用」五级；**「未检」不等于「通过」**（R3/R6）。", "",
        "## 1. 维度与门槛", "",
        "| 维度 | 指标 | 门槛 | 规则性质 | 本库数据 |",
        "|---|---|---|---|---|",
        "| D1 亏损+低营收 | 扣非前后净利孰低<0 且 营收<门槛 | 主板3亿/科创创业1亿 | 财务类强制退市 | 年报财务数据 |",
        "| D2 净资产为负 | 最近年报期末净资产<0 | <0 | 财务类强制退市 | 总市值÷PB推算(近似) |",
        "| D3 审计非标 | 财报无法表示/否定意见 | 命中即*ST | 财务类强制退市 | screen v3（28只已检） |",
        "| D4 面值 | 收盘价<1元 | 连续20日<1元 | 交易类强制退市·无整理期 | 单日快照(疑似需核实) |",
        "| D5 市值 | 总市值<门槛 | 主板5亿/科创创业3亿，连续20日 | 交易类强制退市·无整理期 | 单日快照(疑似需核实) |",
        "| D6 股东人数 | 期末股东户数<2000 | <2000 | 交易类强制退市 | holder.csv季度 |",
        "| D7 资金占用 | 控股股东占用≥2亿或>净资产30% | 限期未还 | 规范类(2024新增) | 无数据源·未检 |",
        "| D8 内控非标 | 内控审计无法表示/否定 | 递进ST→*ST→退市 | 规范类(2024新增) | 无数据源·未检 |",
        "| D9 控制权争夺 | 无序争夺致无法获取有效信息 | 递进ST→*ST→退市 | 规范类(2024新增) | 无数据源·未检 |",
        "| D10 财务造假 | 1年≥2亿且≥30%/2年≥3亿且≥20%/连续3年 | 量化门槛 | 重大违法强制退市 | 无数据源·未检 |", "",
        f"> 覆盖 {cnt.get('高',0)} 高 / {cnt.get('中',0)} 中 / {cnt.get('观察',0)} 观察 / "
        f"{cnt.get('未见(可检维度)',0)} 未见(可检维度) / {cnt.get('不适用',0)} 非A股（境外退市规则本库未覆盖）。", "",
        "## 2. 高风险清单（命中任一退市指标）", "",
        "> [!warning] 命中硬指标≠立即退市；D4/D5 仅单日快照需核实连续 20 日，财务类以经审计年报为准。"
        "清单是**排雷线索**，需人工到交易所公告核实。", "",
        "| 代码 | 名称 | 板块 | 触发维度 | D1 | D2 | D3 | D4 | D5 | D6 | 年报净利(亿) | 年报营收(亿) | 市值(亿) |",
        "|---|---|---|---|---|---|---|---|---|---|---:|---:|---:|",
    ]
    if not hi:
        out.append("| — | — | — | 池内无命中退市硬指标标的 | — | — | — | — | — | — | — | — | — |")
    for r in hi:
        out.append(
            f"| {r['code']} | {esc(r['name'])} | {r['board']} | {esc('、'.join(r['triggers']))} | "
            f"{r['d1']} | {r['d2']} | {r['d3']} | {r['d4']} | {r['d5']} | {r['d6']} | "
            f"{fmt(r.get('np'))} | {fmt(r.get('rev'))} | {fmt(r.get('mv'))} |"
        )

    out += [
        "", f"## 3. 连续亏损观察清单（{len(mid)} 只，退市前兆参考）", "",
        "> 连续亏损本身不是退市条件（需叠加营收门槛），但作为前兆单列，提示重点跟踪。", "",
        "| 代码 | 名称 | 板块 | 等级 | 触发 | 年报净利(亿) | 年报营收(亿) | 营收门槛(亿) | 连亏年数 |",
        "|---|---|---|---|---|---:|---:|---:|---:|",
    ]
    for r in mid:
        out.append(
            f"| {r['code']} | {esc(r['name'])} | {r['board']} | {r['level']} | "
            f"{esc('、'.join(r['triggers']))} | {fmt(r.get('np'))} | {fmt(r.get('rev'))} | "
            f"{fmt(r.get('rev_floor'))} | {r.get('loss_years', 0)} |"
        )

    out += [
        "", "## 4. 一屏全表（含窗口内全部标的）", "",
        "| 代码 | 名称 | 市场 | 板块 | D1 | D2 | D3 | D4 | D5 | D6 | D7-D10 | 等级 | 触发 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in recs:
        out.append(
            f"| {r['code']} | {esc(r['name'])} | {r['market']} | {r['board']} | "
            f"{r['d1']} | {r['d2']} | {r['d3']} | {r['d4']} | {r['d5']} | {r['d6']} | "
            f"{r['d7']}/{r['d8']}/{r['d9']}/{r['d10']} | {r['level']} | {esc('、'.join(r['triggers']) or '无')} |"
        )

    out += [
        "", "## 5. 数据边界与守界", "",
        "- **规则版本**：2024-04 沪深退市新规；财务类自 2025 年报适用，主板营收门槛 1 亿→3 亿、市值门槛 3 亿→5 亿。",
        "- **境外标的**：港股/美股代码（01347/00981/PONY 等）不适用 A 股退市规则，标「不适用」；本库未收录境外退市规则。",
        "- **净资产**：用 `总市值 ÷ PB` 反推，是近似值，不等同年报「归属于母公司所有者权益」科目。",
        "- **面值/市值**：规则要求「连续 20 个交易日」，本库只有 2026-12-02 单日快照，命中只标「疑似·需核实」。",
        "- **审计/规范/造假**：D3 仅 screen 已检 28 只；D7-D10 无结构化数据源，一律「未检」，**不臆造为通过**。",
        "- **R1/R3/R6**：不荐股、缺数据不臆造、未命中不写成安全。本视图是排雷线索，不是交易所判定或买卖建议。", "",
        "## 6. 关联", "",
        "- 一屏对比主表 → [[wiki/06-invest/13-market-views/stock-composite-rank|个股三榜并列]]（已挂退市风险列）",
        "- 财务硬信号 → [[wiki/06-invest/13-market-views/stock-composite-rank|财务风险判定]] · 筛选规则 `config/screen-rules.yaml`",
        "- 数据源 → `04-meta/financials/annual.csv` · `04-meta/financials/quotes.csv` · `04-meta/holder/holder.csv`",
        "- 索引 → [[wiki/06-invest/13-market-views/_index|市场视图索引]]", "",
    ]
    (VIEWDIR / "stock-delist-risk.md").write_text("\n".join(out), encoding="utf-8")

    print(f"退市筛查已生成：{len(recs)}只 | 高{cnt.get('高',0)} 中{cnt.get('中',0)} "
          f"观察{cnt.get('观察',0)} 未见{cnt.get('未见(可检维度)',0)} 非A股{cnt.get('不适用',0)}")
    print(f"  {OUTDIR/'ranking.csv'}")
    print(f"  {OUTDIR/'risk.json'}")
    print(f"  {VIEWDIR/'stock-delist-risk.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
