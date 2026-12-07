#!/usr/bin/env python3
"""万华化学（600309）盘前结论页 + 月度节假日拆分生成器。

输入：04-meta/premarket/YYYY-MM-DD-factors.json（由 fetch_premarket_factors.py 抓取）
输出：
  13-market-views/600309-premarket-brief.md          当日盘前结论（方向倾向/强度/驱动/证伪点）
  13-market-views/600309-monthly-holiday-calendar.md 月度拆分 + 2026 节假日影响表

分析口径（全部来自事件规则页 E01–E21 的边界约定，不新增判断）
  - 方向分 bias：+1 偏多 / -1 偏空 / 0 中性或条件性；weight 为规则页给的权重系数；
  - E16 非计划停车权重 1.0 > E01 计划内检修 0.4（明牌可提前备库）；
  - E18 汇兑不进价差 → weight=0，只在财报日作为扰动提示；
  - E19 库存/开工率是调制器：命中时不单独定方向，提示按需判断是否放大/衰减供给类事件；
  - E21 乙烷气源/运力是**状态灯**：bias 恒 0、weight 0，只进 §4 供应安全灯，不进净分
    （同一规则内方向相反：许可收紧偏空、船队交付偏多，给任一符号都会伪造方向）；
  - 净分 net = Σ(bias×weight)，映射到五档倾向；线索条数≠强度，避免"新闻多=信号强"误判。

节假日口径（国务院办公厅 2025-11-04 通知，2026 年安排，已核实）
  - 元旦 1/1–1/3、春节 2/15–2/23（9天，2/14 与 2/28 上班）、清明 4/4–4/6、
    劳动节 5/1–5/5（5/9 上班）、端午 6/19–6/21、中秋 9/25–9/27、国庆 10/1–10/7（9/20、10/10 上班）；
  - 对价格的影响按卓创/天天化工网已核实事实写：节前供需两淡/有价无市、节中开工低、
    节后"开门红"（聚合MDI 近12年节后10天上涨概率约83%，2020疫情/2018例外）——历史规律非预测。

守界（R1/R5/R6）：结论是「线索加权后的观察倾向 + 核验清单」，不是买卖建议、不是操作位；
价格数值只在 factors.json 里有标题自述时才引用，脚本不臆造任何当日价格。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CST = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "wiki" / "06-invest"
FACTORS_DIR = INV / "04-meta" / "premarket"
VIEWS = INV / "13-market-views"
OUT_BRIEF = VIEWS / "600309-premarket-brief.md"
OUT_MONTH = VIEWS / "600309-monthly-holiday-calendar.md"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_trading_event_calendar import BOUNDARY, EVENT_RULES  # noqa: E402

RULE_NAME = {r["id"]: r["name"] for r in EVENT_RULES}

# 规则 → (bias 方向分, weight 权重, 一句话理由)。权重来自规则页边界 E01/E12/E16/E18/E19/E20。
RULE_SCORE = {
    "E16": (+1, 1.00, "非计划断供不可提前备库，供给端真触发器，权重最高"),
    "E12": (+1, 0.60, "同行供给收缩偏多；计划内例行检修下调，非计划上调"),
    "E01": (+1, 0.40, "计划内检修是明牌、可提前备库，权重系统性下调"),
    "E02": (-1, 0.50, "复产→价格上行支撑减弱（价格端偏空，量端偏多）"),
    "E03": (0, 0.70, "原料大涨是条件性：只涨成本不涨产品才偏空，须看价差"),
    "E04": (0, 1.00, "经营数据公告是价差裁决的最高优先级入口，事实登记"),
    "E05": (0, 0.80, "财报看实际 vs 隐含 Q4 45.64 亿，不预先定方向"),
    "E06": (+1, 0.50, "回购提议≠实施，实施进度才是持续信号"),
    "E07": (0, 0.30, "除权是机械调整非涨跌；看分红/归母是否跌破30%"),
    "E08": (-1, 0.20, "质押弱信号，连续多笔+股价下行才升级"),
    "E09": (0, 0.40, "说明会口径先行，事实登记"),
    "E10": (0, 0.50, "需求数据看方向，且必须拆到品种下游权重"),
    "E11": (0, 0.70, "分项价差核验，乙烷剪刀差是石化独立偏多变量"),
    "E13": (0, 0.70, "售价四层口径，看价差方向而非绝对价格"),
    "E14": (0, 0.50, "本企业投产偏量、同行投产偏价，标题难判主体时不定方向"),
    "E15": (-1, 0.40, "capex/折旧偏空、成长偏多；在建工程+20% 是证伪线"),
    "E17": (-1, 0.40, "贸易政策条件性偏空；已定价边际冲击低权，新立案才是增量"),
    "E18": (0, 0.00, "汇兑是利润表扰动，不进入价差计算"),
    "E19": (0, 0.00, "库存/开工率是调制器，不单独定方向"),
    "E20": (+1, 0.20, "新材料长期成长，低频；看分板块毛利率连续两季抬升"),
    "E21": (0, 0.00, "状态灯：方向随子事件反转（许可收紧偏空/船队交付偏多），bias 恒 0 不进净分"),
}

# 供应安全灯的三条锚点（来源：卡脖子拆解 §2.4/§2.5/§7，中泰证券 2026-12-01 研报交叉印证）
SUPPLY_ANCHORS = (
    ("气源结构",
     "2024 进口 554 万吨中美国 551 万吨＝**99%**；国产仅中石油伴生气 260 万吨/年且不对外供应",
     "出现非美国湾岸规模化到货 / 中石油对外销售商品乙烷 / 「十五五」新增乙烷收储 → 重估「无第二来源」判断"),
    ("VLEC 运力",
     "锁定 **19 艘**（自有 3 + AW Shipping 合资 9 + 太平洋气体船期租 7）；截至 2026-11 已交付 7、在建 12",
     "在建转交付加快 → 到岸运费与现货波动率下修；出现延期/改单 → 上修"),
    ("到岸成本",
     "美对华 VLEC 按净吨收费 **50→140 美元/2028**（行业深度口径 🔄）",
     "收费提前落地或加码 → 乙烷成本护城河测算需下修"),
)

# 2026 国务院放假安排（2025-11-04 通知）
HOLIDAYS = [
    ("元旦", date(2026, 1, 1), date(2026, 1, 3), "1/4 上班"),
    ("春节", date(2026, 2, 15), date(2026, 2, 23), "2/14、2/28 上班"),
    ("清明节", date(2026, 4, 4), date(2026, 4, 6), ""),
    ("劳动节", date(2026, 5, 1), date(2026, 5, 5), "5/9 上班"),
    ("端午节", date(2026, 6, 19), date(2026, 6, 21), ""),
    ("中秋节", date(2026, 9, 25), date(2026, 9, 27), ""),
    ("国庆节", date(2026, 10, 1), date(2026, 10, 7), "9/20、10/10 上班"),
]

MONTH_NOTES = {
    1: ("元旦 1/1–1/3；春节前备货窗口开启", "节前备货分化：2026年1月聚合MDI均价14007.89元/吨、环比-3.94%（卓创）；检修重启期供应增、需求淡", "卓创月评 + 春节前窗口"),
    2: ("春节 2/15–2/23（9天，史上最长）", "节前供需两淡/有价无市、贸易商退市；节中厂家开工低；节后贸易商‘开门红’试探拉涨——近12年节后10天上涨约83%（2020疫情/2018例外）", "卓创2月月评 + 天天化工网 + 历史统计（非预测）"),
    3: ("无长假", "传统旺季启动，看挂牌/结算价与下游开工复苏确认；节后涨势能否持续取决于需求", "卓创3月预测 + E10 需求"),
    4: ("清明 4/4–4/6", "Q2 旺季；2026年4月初聚合MDI曾冲至20700元/吨年内高点（供给错配样本，非每年）", "生意社价格 + E16 供给"),
    5: ("劳动节 5/1–5/5", "Q2 营收/归母全年较高但毛利率回落（17.7%均值）；假期物流与开工短停", "季节性均值 + E10"),
    6: ("端午 6/19–6/21", "2026年6月下旬供给扰动样本：万华福建80万吨检修+科思创北美不可抗力等，全球近两成产能低负", "证券时报 e公司 + E16"),
    7: ("无长假", "Q3 毛利率均值最低（16.1%）、高温淡季；验证价差能否覆盖成本", "季节性 + E03/E11"),
    8: ("无长假", "半年报窗口（8月下旬），看分板块毛利率与汇兑对冲比例（E18）", "REPORT_CALENDAR + E05/E20"),
    9: ("中秋 9/25–9/27", "‘金九银十’启动，看挂牌挺价与现货成交重心裂口（E13）", "E13 + E10"),
    10: ("国庆 10/1–10/7", "节后开门红效应；但 Q4 聚合MDI 传统淡季（冰冷/建筑），归母最低、OCF 最高", "季节性 + 卓创节后规律"),
    11: ("无长假", "Q4 淡季，需求偏弱；三季报已出，看隐含 Q4 45.64 亿能否兑现", "锚点 consensus_q4 + E10"),
    12: ("无长假", "年末收官，次年隐含值与检修计划陆续公布；关注节前备货与来年春节错位", "E04/E05 + 春节窗口"),
}


def esc(s: str) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def holiday_status(day: date) -> tuple[str, str]:
    """返回 (状态, 说明)；节前7天 / 假期中 / 节后5天 三个窗口。"""
    for name, s, e, extra in HOLIDAYS:
        if s <= day <= e:
            return "休市中", f"{name}假期 {s.isoformat()}–{e.isoformat()}（{extra}）"
        if 0 < (s - day).days <= 7:
            return "节前窗口", f"距{name}还有 {(s - day).days} 天；节前备货/退市节奏主导，成交重心比报价更重要"
        if 0 < (day - e).days <= 5:
            return "节后窗口", f"{name}结束 {(day - e).days} 天；留意‘开门红’试探拉涨能否被需求确认"
    if day.weekday() >= 5:
        return "周末", "周末无 A 股交易；海外消息与公告照常，作为下一交易日盘前线索"
    return "交易日", "正常交易日"


def load_factors(day: date) -> dict:
    p = FACTORS_DIR / f"{day.isoformat()}-factors.json"
    if not p.exists():
        return {"meta": {"as_of": day.isoformat(), "item_count": 0, "missing": True},
                "rule_hits": {}, "items": []}
    return json.loads(p.read_text(encoding="utf-8"))


def analyze(factors: dict) -> dict:
    hits = factors.get("rule_hits") or {}
    net = 0.0
    drivers = []
    for rid, n in sorted(hits.items(), key=lambda x: -x[1]):
        bias, w, why = RULE_SCORE.get(rid, (0, 0, "未登记规则"))
        net += bias * w * min(n, 2) / 2  # 去重后单规则最多计 2 条（2 条即满权），防重复稿放大
        if bias or w:
            drivers.append((rid, n, bias, w, why))
    # 五档倾向
    if net >= 0.8:
        stance, level = "偏多倾向", "强"
    elif net >= 0.3:
        stance, level = "偏多倾向", "中"
    elif net <= -0.8:
        stance, level = "偏空倾向", "强"
    elif net <= -0.3:
        stance, level = "偏空倾向", "中"
    else:
        stance, level = "中性/等待价差裁决", "弱"
    # 调制器提示
    mod = []
    if "E19" in hits:
        mod.append("**E19 库存/开工率命中**：本条不独立定方向——低库存会放大供给扰动、高库存会吸收涨价，请先核库存水位再定权重")
    if "E18" in hits:
        mod.append("**E18 汇兑命中**：利润表扰动，不进入价差；财报日与‘利润不及预期’单独隔离")
    if "E01" in hits and "E16" in hits:
        mod.append("**计划内与不可抗力同时出现**：先按 E16 判断是否有非计划断供，E01 计划内检修权重低")
    if "E17" in hits:
        mod.append("**E17 贸易政策命中**：按‘受影响产品→中国原产占比→海外基地能否覆盖→出口数据是否已反映’四步核，已定价冲击低权")
    if "E21" in hits:
        mod.append("**E21 乙烷气源/运力命中**：方向随子事件反转（许可收紧偏空 / 船队交付偏多），"
                   "本页只登记进 §4 供应安全灯，**不计入方向分**")
    return {"net": round(net, 2), "stance": stance, "level": level,
            "drivers": drivers, "modifiers": mod}


def supply_light(factors: dict) -> list[str]:
    """§4 供应安全灯：E21 只登记三锚点与线索，方向由子事件决定，不进净分。"""
    n = (factors.get("rule_hits") or {}).get("E21", 0)
    if n:
        status = f"**{n} 条 E21 线索**（方向由子事件决定，见下表；**不计入方向分**）"
    else:
        status = ("**本窗口无 E21 线索**——只说明这轮没抓到乙烷/运力新闻，"
                  "**不等于无风险**（该维度此前从未进入自动比对）")
    out = [
        "## 4. 供应安全灯（E21 · 不产方向票）", "",
        f"- **本轮状态**：{status}",
        "- **为什么不进方向分**：同一规则内方向相反——出口许可收紧/气源断供→偏空（到岸成本升或减产），"
        "船队交付/长协锁定→偏多（运费与现货波动下降）。给任一符号都会伪造方向；"
        "与 E03/E11 的价差口径也**不可互抵**（剪刀差偏多、许可收紧偏空，同时命中会抵消成净零）。", "",
        "| 锚点 | 基线（已核实事实） | 变动后要改什么 |",
        "|---|---|---|",
    ]
    for name, base, action in SUPPLY_ANCHORS:
        out.append(f"| **{name}** | {base} | {esc(action)} |")
    items = [it for it in (factors.get("items") or []) if "E21" in (it.get("rule_ids") or [])]
    if items:
        out += ["", "**本窗口 E21 明细**：", "", "| 日期 | 标题 | 通道 |", "|---|---|---|"]
        for it in items[:10]:
            out.append(f"| {it['date']} | {esc(it['title'])} | {esc(it.get('source', '—'))} |")
    else:
        out += ["", "- 本窗口无 E21 明细条目（如实登记，不臆造）。"]
    out += ["", "> 三锚点来源：[[wiki/06-invest/13-market-views/600309-supply-chain-chokepoint|卡脖子拆解]]"
            " §2.4/§2.5/§7（中泰证券 2026-12-01 研报 + 江南造船/山东省国资委/太平洋气体船命名公告交叉印证；"
            "净吨收费为行业深度口径 🔄）。", ""]
    return out


def build_brief(day: date, factors: dict, res: dict) -> str:
    meta = factors["meta"]
    status, status_note = holiday_status(day)
    lines = [
        "---",
        f'title: "万华化学 600309 · 盘前结论 {day.isoformat()}"',
        "aliases: [万华盘前, 600309盘前结论]",
        "tags: [kind:view, invest:screening, qk:applied]",
        f"created: {day.isoformat()}", f"updated: {day.isoformat()}",
        "status: published", "type: view", "layer: L5",
        "domain: general", "member: family", "confidence: medium",
        "---", "",
        f"# 万华化学 600309 · 盘前结论（{day.isoformat()}）", "",
        "> [!warning] **非买卖建议（R1/R5/R6）**：本页是「互联网线索 → E01–E21 规则加权 → 观察倾向」的"
        "事实登记与核验清单，不是买卖信号、不是操作位。线索命中≠事件成立，价格数值需外部核实。", "",
        "## 1. 今日结论", "",
        f"- **方向倾向**：**{res['stance']}**（强度 {res['level']}，净分 {res['net']:+.2f}）",
        f"- **交易日状态**：**{status}** — {status_note}",
        f"- **线索基数**：{meta.get('item_count', 0)} 条（抓取时点 {meta.get('fetched_at', '—')}，"
        f"窗口 {meta.get('window_days', '—')} 天）",
        f"- **一句话**：{'线索偏供给端，但须以价差与成交重心核验为准' if res['stance'] == '偏多倾向' else ('线索偏需求/贸易端压制，关注价差是否实质收窄' if res['stance'] == '偏空倾向' else '信号不足以定方向，等 E04 经营数据或 E13 现货成交重心裁决')}。", "",
        "## 2. 驱动规则（按线索条数排序，权重来自规则页边界）", "",
        "| 规则 | 线索数 | 方向 | 权重 | 为什么这样定权 |",
        "|---|---:|:---:|---:|---|",
    ]
    for rid, n, bias, w, why in res["drivers"]:
        b = "偏多" if bias > 0 else ("偏空" if bias < 0 else "中性/条件")
        lines.append(f"| E{rid[1:]} {RULE_NAME.get(rid, '')} | {n} | {b} | {w:.2f} | {esc(why)} |")
    if not res["drivers"]:
        lines.append("| — | 0 | — | — | 今日无命中线索，不臆造方向 |")
    lines += ["", "## 3. 调制器与核验提醒", ""]
    if res["modifiers"]:
        for m in res["modifiers"]:
            lines.append(f"- {m}")
    else:
        lines.append("- 无特殊调制器命中。")
    lines += [
        "- **核验顺序**（E04/E13 优先）：经营数据公告 > 现货成交重心 > 同行供给台账 > 检修/复产公告 > 单条新闻情绪。",
        "",
    ]
    lines += supply_light(factors)
    lines += [
        "## 5. 今日线索明细（原始标题，未改写）", "",
        "| 日期 | 规则 | 标题 | 通道 |",
        "|---|---|---|---|",
    ]
    for it in (factors.get("items") or [])[:30]:
        tag = it.get("rule_id") or ("待核验" if it.get("needs_verify") else "—")
        lines.append(f"| {it['date']} | {esc(tag)} | {esc(it['title'])} | {esc(it.get('source', '—'))} |")
    if not factors.get("items"):
        lines.append("| — | — | 无抓到相关线索（如实登记，不臆造） | — |")
    lines += [
        "",
        "> 完整线索与抓取时点见 `04-meta/premarket/" + day.isoformat() + "-factors.json`"
        "（数据文件非笔记，故用反引号引用避免灰链）；"
        "规则边界见 [[wiki/06-invest/13-market-views/600309-trading-event-calendar|做T事件联动提醒]]（§4 边界列 / §11 方向票速览）。", "",
        "## 6. 关联", "",
        "- [[wiki/06-invest/13-market-views/600309-monthly-holiday-calendar|月度节假日拆分]]",
        "- [[wiki/06-invest/13-market-views/600309-full-chain-map|全链条变量地图]]",
        "- [[wiki/06-invest/02-assets/600309-万华化学|万华化学标的页]]", "",
    ]
    return "\n".join(lines)


def build_month(day: date) -> str:
    lines = [
        "---",
        'title: "万华化学 600309 · 月度节假日与价格影响拆分"',
        "aliases: [万华月度节假日, 600309节假日影响]",
        "tags: [kind:view, invest:screening, qk:applied]",
        f"created: {day.isoformat()}", f"updated: {day.isoformat()}",
        "status: published", "type: view", "layer: L5",
        "domain: general", "member: family", "confidence: medium",
        "---", "",
        "# 万华化学 600309 · 月度节假日与价格影响拆分", "",
        "> [!note] 把「影响价格的因素」拆到 12 个月，并把 2026 节假日（春节 9 天等）作为独立变量标出。"
        "节假日通过 **开工 / 物流 / 备货 / 成交重心** 四个通道影响价格，而不是直接决定涨跌；"
        "下表为已核实事实与历史规律，不是当月预测（R1/R6）。", "",
        "## 1. 2026 节假日安排（国务院办公厅 2025-11-04 通知，已核实）", "",
        "| 节日 | 放假区间 | 天数 | 调休/上班 | 对 MDI 链的主要通道 |",
        "|---|---|---:|---|---|",
    ]
    channel = {
        "元旦": "年末收官+短假，成交清淡；次年挂牌与检修计划预热",
        "春节": "**最长9天**：节前终端停工/贸易商退市→有价无市；节中厂家低负荷；节后‘开门红’试探拉涨（历史规律）",
        "清明节": "短假，3–4月旺季验证窗口，需求端边际变化",
        "劳动节": "5天，物流与下游短停；Q2旺季尾段",
        "端午节": "短假，6月供给扰动高发期（2026样本）",
        "中秋节": "短假，‘金九银十’启动，挂牌与成交重心裂口观察",
        "国庆节": "7天，节后开门红；但Q4聚合MDI传统淡季",
    }
    for name, s, e, extra in HOLIDAYS:
        lines.append(f"| **{name}** | {s.isoformat()}–{e.isoformat()} | {(e - s).days + 1} | {esc(extra or '—')} | {esc(channel.get(name, ''))} |")
    lines += [
        "",
        "> [!tip] **春节是全年最大变量**：节前 7 天进入「节前窗口」（备货/退市节奏主导，成交重心比报价重要）；"
        "节后 5 天为「节后窗口」。近 12 年聚合MDI 节后 10 天上涨概率约 83%（2020 疫情、2018 为例外）——"
        "这是历史统计不是预测，需以当年需求复苏与供应恢复速度为准。", "",
        "## 2. 月度拆分（12 个月 × 节假日 × 价格通道）", "",
        "| 月 | 节假日窗口 | 已核实的季节/事件形态 | 观察入口 |",
        "|:--:|---|---|---|",
    ]
    for m in range(1, 13):
        hol, shape, src = MONTH_NOTES[m]
        lines.append(f"| **{m}月** | {esc(hol)} | {esc(shape)} | {esc(src)} |")
    lines += [
        "",
        "## 3. 季节性基准（23 季单季数据，2021Q1–2026Q3）", "",
        "| 季度 | 形态 | 做T提示 |",
        "|---|---|---|",
        "| Q1 | 毛利率均值最高（19.3%）、营收低基数；春节在 1–2 月 | 节前备货与节后开门红是主线，别把节中清淡当恶化 |",
        "| Q2 | 营收/归母较高、毛利率回落（17.7%） | 旺季看价差能否覆盖成本，年报隐含值可证伪 |",
        "| Q3 | 毛利率均值最低（16.1%） | 高温淡季；2026Q3 因价差改善达 15.4%（同比+2.63pct） |",
        "| Q4 | 归母最低（34亿）、OCF 最高（127亿，回款集中）；聚合MDI 传统淡季 | 环比走弱多为季节性，不当基本面恶化 |", "",
        "## 4. 守界", "",
        "- 节假日影响的是**成交节奏与库存通道**，不是单向涨跌；节前清淡/节后拉涨均为历史规律，需当年核验（R1/R6）。",
        "- 月度表中的具体价格均为已核实历史样本（卓创/生意社/证券时报），**不是当月价格预测**；当日价格以盘前简报抓取线索为准。",
        "- 交易日门禁沿用 daily_refresh 口径（沪深300 当日有新 K 线），节假日表只用于「节前/节中/节后」窗口提示，不替代交易日判定。",
        "", "## 5. 关联", "",
        "- [[wiki/06-invest/13-market-views/600309-premarket-brief|当日盘前结论]]",
        "- [[wiki/06-invest/13-market-views/600309-trading-event-calendar|做T事件联动提醒（E01–E21）]]",
        "- [[wiki/06-invest/13-market-views/600309-full-chain-map|全链条变量地图]]", "",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="归属日 YYYY-MM-DD，默认今天")
    ap.add_argument("--dry-run", action="store_true", help="只打印结论不落盘")
    args = ap.parse_args()
    day = date.fromisoformat(args.date) if args.date else datetime.now(CST).date()
    factors = load_factors(day)
    res = analyze(factors)
    brief = build_brief(day, factors, res)
    month = build_month(day)
    if args.dry_run:
        print(f"方向倾向 {res['stance']} / 强度 {res['level']} / 净分 {res['net']:+.2f}")
        print(f"盘前页 {len(brief.splitlines())} 行 / 月度页 {len(month.splitlines())} 行")
        return 0
    VIEWS.mkdir(parents=True, exist_ok=True)
    OUT_BRIEF.write_text(brief, encoding="utf-8")
    OUT_MONTH.write_text(month, encoding="utf-8")
    print(f"盘前结论已生成：{OUT_BRIEF}")
    print(f"月度拆分已生成：{OUT_MONTH}")
    print(f"  倾向 {res['stance']}（{res['level']}，净分 {res['net']:+.2f}）/ 驱动 {len(res['drivers'])} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
