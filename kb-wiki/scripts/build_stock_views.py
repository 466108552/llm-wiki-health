#!/usr/bin/env python3
"""单股档案窗口生成器（只读聚合）。

从各权威域抽取一只股票的**已有结论**，聚合生成 12-stock-views/{代码}-{中文名}.md。
本脚本只搬运/摘要已落盘的内容，**不编造任何判断**：某维度是空骨架就显示「待投喂」。

原则（对齐投资域契约 R1–R6）：
  - 只读：不改任何权威页，只写 12-stock-views/ 下的派生视图页。
  - 不编造：抽不到实质内容 → 输出「待投喂 → 权威页链接」。
  - 不混写：每维只写「当前结论 + 状态 + 权威页链接」，详细记录留在权威域。
  - 状态灯：标注是否参与判断（财报/人事 ✅ R1-R4；缠论/比价 ❌ R5；九法只定时机 R6）。
  - 幂等：重复运行覆盖生成，可安全定时刷新。

用法：
  python3 scripts/build_stock_views.py            # 生成/刷新全部单股视图
  python3 scripts/build_stock_views.py --dry-run  # 只打印将生成的文件名与统计，不写盘
  python3 scripts/build_stock_views.py --code 300750  # 只生成指定代码
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
WIKI_ROOT = KB_ROOT / "wiki"
INV = WIKI_ROOT / "06-invest"
ASSETS = INV / "02-assets"
CHAN_TRACKING = INV / "10-chan" / "02-tracking"
CHAN_COMPARISON = INV / "10-chan" / "05-comparison"
QIANKUN_ENTRY = INV / "11-qiankun" / "03-entry"
MA_DIR = INV / "04-meta" / "ma"
STAGE_DIR = INV / "04-meta" / "market-stage"
QTR_DIR = INV / "04-meta" / "quarters"
VAL_DIR = INV / "04-meta" / "valuation"
EVENTS = INV / "07-events"
REG_EVENTS = INV / "04-meta" / "events"   # 监管立案公告（v3 治理闸同源）
REVIEWS = INV / "08-reviews"
VIEWS = INV / "12-stock-views"

FM_RE = re.compile(r"^---\n(.*?)\n---", re.S)
# 中文/数字/字母/连接符的代码-中文名文件名，如 300750-宁德时代.md
ASSET_FILENAME_RE = re.compile(r"^(\d{6})-(.+)\.md$")
PLACEHOLDERS = ("待投喂", "待更新", "待填", "待登记", "待核", "—", "", "（待投喂）")


# ---------- 基础解析 ----------

def parse_fm(text: str) -> dict:
    """轻量 frontmatter 解析：标量 + 锚点列表（够用，不依赖 yaml）。"""
    m = FM_RE.match(text)
    if not m:
        return {}
    raw = m.group(1)
    fm: dict = {}
    anchors: list[dict] = []
    cur: dict | None = None
    for line in raw.splitlines():
        a = re.match(r"^\s*-\s+id:\s*(.+)$", line)
        if a:
            if cur:
                anchors.append(cur)
            cur = {"id": a.group(1).strip().strip('"\'')}
            continue
        kv = re.match(r"^\s+(\w+):\s*(.+)$", line)
        if kv and cur is not None:
            val = kv.group(2)
            # 去行内注释（如 anchor_kind: people   # 人事锚点...）
            val = re.split(r"\s+#", val, maxsplit=1)[0]
            cur[kv.group(1)] = val.strip().strip('"\'')
            continue
        top = re.match(r"^([A-Za-z_]\w*):\s*(.*)$", line)
        if top:
            key, val = top.group(1), top.group(2).strip()
            if key == "tracking_anchors":
                continue
            if val.startswith("[") and val.endswith("]"):
                fm[key] = [v.strip().strip('"\'') for v in val[1:-1].split(",") if v.strip()]
            else:
                fm[key] = val.strip('"\'')
    if cur:
        anchors.append(cur)
    if anchors:
        fm["tracking_anchors"] = anchors
    return fm


def strip_fm(text: str) -> str:
    m = FM_RE.match(text)
    return text[m.end():] if m else text


def substantive(s: str) -> bool:
    """判断是否实质内容（排除各种占位符）。"""
    s = s.strip()
    if not s:
        return False
    if s in PLACEHOLDERS:
        return False
    # 整行只有占位符 stacks（如全是 "|" 和空格的空表格数据行）
    if re.fullmatch(r"[\|\s\-:（）()]+", s):
        return False
    return True


def extract_table_rows(body: str, section_hint: str | None = None) -> list[list[str]]:
    """抽取 markdown 表格的数据行（跳过表头与分隔行），可限定小节。"""
    scope = body
    if section_hint:
        sm = re.search(rf"^##+\s+[^\n]*{re.escape(section_hint)}[^\n]*$\n(.*?)(?=^##+ |\Z)",
                       body, re.M | re.S)
        if sm:
            scope = sm.group(1)
    rows: list[list[str]] = []
    for line in scope.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(re.fullmatch(r":?-+:?", c) for c in cells):  # 分隔行
            continue
        rows.append(cells)
    return rows[1:] if len(rows) > 1 else []  # 去掉表头


def collect_mentions(root: Path, token: str, *, skip_index: bool = True) -> list[tuple[str, str]]:
    """在全域 md 中找提及 token 的页，返回 (相对路径, 命中行摘要)。

    只返回命中行的实质文本，且排除占位/模板页；用于「事件/复盘/入场」结论聚合。
    """
    hits: list[tuple[str, str]] = []
    if not root.exists():
        return hits
    for md in sorted(root.rglob("*.md")):
        if skip_index and md.name == "_index.md":
            continue
        if "templates" in md.parts:
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        if token not in text:
            continue
        rel = md.relative_to(KB_ROOT).as_posix()
        # 取含 token 的表格数据行或列表行，去 frontmatter
        for line in strip_fm(text).splitlines():
            if token in line and substantive(line):
                hits.append((rel, line.strip()[:160]))
                break
    return hits


# ---------- 维度聚合 ----------

@dataclass
class Stock:
    code: str
    name: str
    asset_path: Path
    fm: dict
    body: str
    mentions: dict[str, list[tuple[str, str]]] = field(default_factory=dict)


def find_stocks() -> list[Stock]:
    stocks = []
    for md in sorted(ASSETS.glob("*.md")):
        m = ASSET_FILENAME_RE.match(md.name)
        if not m:
            continue
        code, name = m.group(1), m.group(2)
        text = md.read_text(encoding="utf-8", errors="ignore")
        stocks.append(Stock(code, name, md, parse_fm(text), strip_fm(text)))
    return stocks


def link(rel: str, label: str) -> str:
    """生成指向库内权威页的 wikilink。"""
    target = rel if rel.startswith("wiki/") else "wiki/06-invest/" + rel
    target = target.removesuffix(".md")
    return f"[[{target}\\|{label}]]"


def wikilink_for(path: Path, label: str) -> str:
    rel = path.relative_to(KB_ROOT).as_posix()
    return link(rel, label)


def anchors_block(stock: Stock) -> tuple[str, int]:
    """公司页 tracking_anchors → 锚点表；返回 (markdown, 实质锚点数)。"""
    anchors = stock.fm.get("tracking_anchors", [])
    if not anchors:
        return f"> 公司页未登记锚点 → {wikilink_for(stock.asset_path, '标的页')}\n", 0
    lines = [
        "| id | 锚点 | 当前值 | 状态 | 证伪条件 | 类型 |",
        "|----|------|--------|------|---------|------|",
    ]
    filled = 0
    for a in anchors:
        cur = a.get("current", "待更新")
        if substantive(cur):
            filled += 1
        kind = "人事/里子" if a.get("anchor_kind") == "people" else "业务锚点"
        note = " ⚠️待核" if a.get("verify_status") == "待核" and substantive(cur) else ""
        lines.append(
            f"| `{a.get('id','')}` | {a.get('desc','')} | {cur}{note} | "
            f"{a.get('status','待观察')} | {a.get('falsify_if','')} | {kind} |"
        )
    lines.append(f"\n> 锚点定义与来源见 {wikilink_for(stock.asset_path, '标的页')}；"
                 f"变更须经 A/B 级事件 + 人工确认。\n")
    return "\n".join(lines) + "\n", filled


def regulatory_block(code: str) -> tuple[int, str, str]:
    """监管立案公告（已发生事实，非调查结论）——v3 治理闸同源，只读 events CSV。"""
    p = REG_EVENTS / f"{code}-events.csv"
    items: list[tuple[str, str]] = []
    if p.exists():
        with p.open(encoding="utf-8-sig", newline="") as f:
            for e in csv.DictReader(f):
                t = e.get("title") or ""
                if "立案告知书" in t:
                    items.append(((e.get("date") or "")[:10], t))
    items.sort()
    if not items:
        return 0, "无立案公告登记", ""
    person_tokens = ("实际控制人", "董事长", "董事", "高级管理人员", "高管")
    brief = []
    for d, t in items:
        who = "个人(实控人/董事)" if any(k in t for k in person_tokens) else "公司主体"
        brief.append(f"{d} {who}")
    md = ("> [!DANGER] 治理与合规风险（**已发生公告事实**，非调查结论）\n"
          + "".join(f"> - {b}\n" for b in brief)
          + f"> - 原始公告：`04-meta/events/{code}-events.csv`；"
          + f"排序影响见 {link('13-market-views/stock-worth-now', '当下值得投资排序')} V4 治理闸。\n\n")
    return len(items), "；".join(brief), md


def mention_block(hits: list[tuple[str, str]], authority_rel: str, authority_label: str,
                  empty_note: str = "待投喂") -> tuple[str, int]:
    """把命中行聚合为「来源 + 摘要」列表；无命中显示空态。"""
    if not hits:
        return f"> {empty_note} → {link(authority_rel, authority_label)}\n", 0
    lines = ["| 来源页 | 记录摘要 |", "|--------|---------|"]
    seen: set[str] = set()
    n = 0
    for rel, snippet in hits:
        key = (rel, snippet)
        if key in seen:
            continue
        seen.add(key)
        clean = snippet.replace("|", "\\|")[:140]
        lines.append(f"| {link(rel, Path(rel).stem)} | {clean} |")
        n += 1
        if n >= 20:  # 防止视图页膨胀
            break
    lines.append(f"\n> 完整记录见 {link(authority_rel, authority_label)}\n")
    return "\n".join(lines) + "\n", n


def quarter_block(code: str) -> tuple[str, int]:
    """季度序列快照（读 04-meta/quarters/*.json，不重算、不编造）。"""
    p = QTR_DIR / f"{code}-quarters.json"
    if not p.exists():
        return (f"> 缺季度序列 → `python3 scripts/fetch_quarters.py {code}`\n"), 0
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return "> 季度文件解析失败，请重跑 fetch_quarters.py\n", 0
    oi = d.get("order_vs_inventory", {})
    st = d.get("single_quarter_trend", {})
    qs = st.get("quarters") or []
    rev = st.get("revenue_yi") or []
    yoy = st.get("revenue_yoy_pct") or []
    gms = st.get("gross_margin_pct") or []
    ocf = st.get("ocf_yi") or []

    def cell(arr, i, fmt):
        v = arr[i] if i < len(arr) else None
        if v is None:
            return "—"
        return fmt.format(v)

    lines = [
        "**近 4 个单季（差分口径：同比看趋势，环比看季节）**：",
        "",
        "| 季度 | 营收(亿) | 单季同比 | 毛利率 | 经营现金流(亿) |",
        "|------|---------|---------|--------|---------------|",
    ]
    for i, q in enumerate(qs):
        lines.append(f"| {q} | {cell(rev, i, '{:.2f}')} | {cell(yoy, i, '{:+.2f}%')} "
                     f"| {cell(gms, i, '{:.2f}%')} | {cell(ocf, i, '{:.2f}')} |")
    lines += [
        "",
        f"- **现金流三项**：{d.get('cashflow_pattern', '—')}",
        f"- **订单 vs 存货**：{oi.get('verdict', '—')}",
        "",
        "> 单季由累计差分得出（Q2=H1−Q1、Q3=9M−H1、Q4=FY−9M），毛利额为近似值；"
        "**Q3/Q4 是消费电子旺季，环比增长是季节性常态，同比才有信息量**。季报未审计。",
        "> 只记录事实，不构成买卖建议（R1）。",
    ]
    return "\n".join(lines) + "\n", 1


def valband_block(code: str) -> tuple[str, int]:
    """估值历史分位（读 04-meta/valuation/*.json）。"""
    p = VAL_DIR / f"{code}-band.json"
    if not p.exists():
        return (f"> 缺估值分位 → `python3 scripts/build_valuation_band.py {code}`\n"), 0
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return "> 估值分位文件解析失败，请重跑 build_valuation_band.py\n", 0
    lines = [
        f"**历史自身分位（{d.get('as_of')} 收盘 {d.get('close')} 元）**：",
        "",
        "| 窗口 | PE_TTM | PE 分位 | PB_MRQ | PB 分位 | 判定（以 PB 为主） |",
        "|------|--------|--------|--------|--------|------------------|",
    ]
    for k in ("1y", "3y", "5y"):
        w = (d.get("windows") or {}).get(k) or {}
        pe, pb = w.get("pe_ttm") or {}, w.get("pb_mrq") or {}
        if not pe.get("n"):
            continue
        lines.append(f"| {k} | {pe['current']} | {pe['percentile']}% | {pb['current']} "
                     f"| {pb['percentile']}% | {pb['tag']} |")
    w5 = (d.get("windows") or {}).get("5y") or {}
    pe5, pb5 = w5.get("pe_ttm") or {}, w5.get("pb_mrq") or {}
    lines += [
        "",
        f"- 5 年 PB 全域 {pb5.get('min')}–{pb5.get('max')}、中位 {pb5.get('median')}；"
        f"PE_TTM 全域 {pe5.get('min')}–{pe5.get('max')}、中位 {pe5.get('median')}",
        "",
        "> 与上表「相对同业溢价」是**两个参照系**：相对同业贵、相对自身可能在低位，须分开读。"
        "PE_TTM ≠ PE动，不得混用；PE 分位受利润波动污染，以 PB 带为主。分位不等于估值结论（R1）。",
    ]
    return "\n".join(lines) + "\n", 1


def ma_block(code: str) -> tuple[str, int]:
    """九法所需的 5/12/72 均线快照（读 04-meta/ma/*.json，不重算、不编造）。"""
    p = MA_DIR / f"{code}-ma.json"
    if not p.exists():
        return (f"> 缺 5/12/72 均线数据 → `python3 scripts/build_ma_lines.py {code}`\n"), 0
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return "> 均线文件解析失败，请重跑 build_ma_lines.py\n", 0
    s, al, cx = d.get("snapshot", {}), d.get("alignment", {}), d.get("cross", {})

    def cell(k: str, field: str, suffix: str = "") -> str:
        v = (s.get(k) or {}).get(field)
        return "—" if v is None else f"{v:.2f}{suffix}"

    lines = [
        f"**均线结构（{d.get('date')} 收盘，前复权）**："
        f"MA5 {cell('ma5','value')} / MA12 {cell('ma12','value')} / MA72 {cell('ma72','value')} 元 → "
        f"**{al.get('tag','—')}**",
        "",
        "| 均线 | 数值（元 CNY） | 5 日斜率 | 收盘偏离 |",
        "|------|---------------|---------|---------|",
    ]
    for k, label in (("ma5", "5 日"), ("ma12", "12 日"), ("ma72", "72 日")):
        lines.append(f"| {label} | {cell(k,'value')} | {cell(k,'slope_5d_pct','%')} | "
                     f"{cell(k,'price_vs_pct','%')} |")
    m5, m12 = cx.get("ma5_ma12"), cx.get("ma12_ma72")
    lines.append("")
    lines.append("- 排列：{}（{}）".format(al.get("tag", "—"), al.get("detail", "—")))
    if m5:
        lines.append(f"- MA5×MA12 最近：{m5['type']} @ {m5['date']}（{m5['bars_ago']} 根前）")
    if m12:
        lines.append(f"- MA12×MA72 最近：{m12['type']} @ {m12['date']}（{m12['bars_ago']} 根前）")
    st = None
    sp = STAGE_DIR / f"{code}-stage.json"
    if sp.exists():
        try:
            st = json.loads(sp.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            st = None
    if st:
        lines.append("")
        lines.append(f"- **市场阶段候选**：**{st.get('candidate')}**"
                     + (f"（命中优先级 {st.get('hit_priority')}）" if st.get("hit_priority") else "（无阶段全过）")
                     + (f"　⚠️ {st['conflict']}" if st.get("conflict") else "")
                     + "　→ 决定九法「上涨格局」前提是否成立")
    lines.append("")
    lines.append("> 5/12/72 为九法原文口径（`SRC-20261129-QK-002`「移動平均：72多、12多、5多　屬於上漲多頭格局」）；"
                 "排列/斜率阈值为自建。均线只描述已发生位置关系，不构成入场依据（R5/R6）。")
    return "\n".join(lines) + "\n", 1


def finance_block(stock: Stock) -> tuple[str, int]:
    """公司页「关键财务」表格，空则空态。"""
    rows = extract_table_rows(stock.body, "关键财务")
    data = [r for r in rows if any(substantive(c) for c in r)]
    if not data:
        return (f"> 待投喂 → {wikilink_for(stock.asset_path, '标的页 §关键财务')} · "
                f"{link('03-foundation/stock-analysis-framework', '财报检查清单')}（过滤器，非触发器）\n", 0)
    lines = ["| 指标 | 数值 | 单位/币种 | 数据时点 |", "|------|------|----------|---------|"]
    for r in data:
        cells = (r + [""] * 4)[:4]
        lines.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    lines.append(f"\n> 数据源见 {wikilink_for(stock.asset_path, '标的页')}；"
                 f"估值反例警示见 {link('03-foundation/stock-analysis-framework', '股票分析框架')}。\n")
    return "\n".join(lines) + "\n", len(data)


def valuation_block(stock: Stock) -> tuple[str, int]:
    """公司页「估值位置」固定节（只记倍数与分位，R1 不给目标价）。"""
    rows = extract_table_rows(stock.body, "估值位置")
    data = [r for r in rows if any(substantive(c) for c in r)]
    if not data:
        return ("> 待投喂 → " + wikilink_for(stock.asset_path, "标的页 §估值位置") +
                "（倍数与分位，不给目标价 R1）\n", 0)
    lines = ["| 指标 | 数值 | 口径/单位 | 数据时点 |", "|------|------|----------|---------|"]
    for r in data:
        cells = (r + [""] * 4)[:4]
        lines.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    lines.append("\n> 只记倍数与相对位次，不参与价值锚点判断、不给目标价（R1）；"
                 "权威数据见 " + wikilink_for(stock.asset_path, "标的页 §估值位置") + "。\n")
    return "\n".join(lines) + "\n", len(data)


def chip_block(stock: Stock) -> tuple[str, int]:
    """公司页「筹码结构（股东户数）」固定节——散户化判断，R1 不给买卖建议。

    只聚合该节的第一个表（现行指标），转折明细留在权威页避免视图膨胀。
    """
    m = re.search(r"^##\s+[^\n]*筹码结构[^\n]*$\n(.*?)(?=^##\s|\Z)",
                  stock.body, re.M | re.S)
    if not m:
        return ("> 待投喂 → " + wikilink_for(stock.asset_path, "标的页 §筹码结构") +
                "（股东户数 × 股价配对 × 历史分位）\n", 0)
    rows, started = [], False
    for line in m.group(1).splitlines():
        s = line.strip()
        if s.startswith("|"):
            started = True
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(re.fullmatch(r":?-+:?", c) for c in cells):
                continue
            rows.append(cells)
        elif started:
            break
    data = rows[1:] if rows else []
    if not data:
        return ("> 待投喂 → " + wikilink_for(stock.asset_path, "标的页 §筹码结构") + "\n", 0)
    lines = ["| 指标 | 数值 | 口径 |", "|------|------|------|"]
    for r in data:
        cells = (r + [""] * 3)[:3]
        lines.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    lines.append("\n> 户数绝对值跨股票不可比，只比环比/户均/自身分位；口径已做股本变动校正"
                 "（送转期标 `口径失效`）。只记事实与状态，不构成买卖建议（R1）。"
                 "分位窗口 = 全部回溯期，随上市时长不同（各股期数见上表），跨股横比分位须注意窗口差异；"
                 "户数为月/季频披露，存在滞后。"
                 "时序见 `04-meta/holder/holder.csv`，权威页 "
                 + wikilink_for(stock.asset_path, "标的页 §筹码结构") + "。\n")
    return "\n".join(lines) + "\n", len(data)


def render(stock: Stock, stats: dict[str, int]) -> str:
    token = stock.name
    code = stock.code
    # 所属赛道 slug（公司页正文里的 06-themes/xxx 链接）→ 投资空间回链
    theme_slugs = sorted(set(re.findall(r"06-themes/([a-z0-9-]+)", stock.body)))
    # 池外补充组（off-track）不生成赛道页，也没有独立的 13-market-views/sector-* 页；
    # 无条件拼链接会产出灰链（kb_lint 报断链），故先判存在性。
    mkt = INV / "13-market-views"
    if theme_slugs:
        space_rows = "\n".join(
            link(f"13-market-views/sector-{s}", f"{s} 行业/板块窗口")
            if (mkt / f"sector-{s}.md").exists()
            else f"- {s}（未建独立板块窗口：池外补充组不生成赛道页）"
            for s in theme_slugs
        )
    else:
        space_rows = f"- 未映射赛道 → {link('06-themes/_index', '赛道域')}"
    stats["themes"] = len(theme_slugs)

    # 各域提及该公司的页（事件/复盘/入场；缠论追踪按文件名精确匹配）
    hits_events = collect_mentions(EVENTS, token)
    hits_reviews = collect_mentions(REVIEWS, token)
    hits_entry = collect_mentions(QIANKUN_ENTRY, token)

    anchor_md, anchor_n = anchors_block(stock)
    fin_md, fin_n = finance_block(stock)
    quarter_md, quarter_n = quarter_block(code)
    val_md, val_n = valuation_block(stock)
    valband_md, valband_n = valband_block(code)
    chip_md, chip_n = chip_block(stock)
    evt_md, evt_n = mention_block(hits_events, "07-events/_index", "事件索引")
    rev_md, rev_n = mention_block(hits_reviews, "08-reviews/judgment-log", "判断日志",
                                  "暂无绑定该标的的判断记录")
    entry_md, entry_n = mention_block(hits_entry, "11-qiankun/03-entry/_index", "九法入场索引",
                                      "价值闸门未过或待投喂，未建入场判定")
    ma_md, ma_n = ma_block(code)
    gov_n, gov_brief, gov_md = regulatory_block(code)

    # 缠论追踪页：按文件名精确匹配
    chan_page = next(iter(sorted(CHAN_TRACKING.glob(f"{code}-*.md"))), None)
    if chan_page and substantive(strip_fm(chan_page.read_text(encoding="utf-8", errors="ignore"))):
        chan_md = (f"> 已登记结构记录 → {wikilink_for(chan_page, '缠论追踪页')}（仅复盘，R5）\n")
        chan_n = 1
    else:
        chan_md = f"> 待投喂 → {link('10-chan/02-tracking/_index', '缠论追踪索引')}（仅复盘，R5）\n"
        chan_n = 0

    # 比价关系页：按文件名精确匹配（10-chan/05-comparison）
    comp_page = next(iter(sorted(CHAN_COMPARISON.glob(f"{code}-*.md"))), None)
    if comp_page and substantive(strip_fm(comp_page.read_text(encoding="utf-8", errors="ignore"))):
        comp_md = (f"> 已登记四比位次 → {wikilink_for(comp_page, '比价关系页')}（大盘/板块/行业/历年，仅复盘 R5）\n")
        comp_n = 1
    else:
        comp_md = f"> 待投喂 → {link('10-chan/05-comparison/_index', '比价关系索引')}（仅复盘，R5）\n"
        comp_n = 0

    stats.update({
        "anchors": anchor_n, "finance": fin_n, "valuation": val_n, "chip": chip_n,
        "events": evt_n, "reviews": rev_n, "entry": entry_n, "chan": chan_n, "comp": comp_n,
    })

    title = f"{code} {stock.name}"
    return f"""---
title: "{title} — 单股档案窗口"
aliases: [{code}-{stock.name}, {code}档案]
tags: [kind:view, invest:equity, meta:navigation]
created: 2026-11-29
updated: 2026-11-29
status: published
type: overview
layer: L5
domain: equity
member: family
confidence: high
generated_by: scripts/build_stock_views.py
---

# {title} · 单股档案窗口

> [!NOTE] **只读聚合视图**：本页由脚本从各权威域抽取**已有结论**生成，不存副本、不编造判断。
> 想看细节点开每维的权威页；要改数据请改权威页后重跑 `python3 scripts/build_stock_views.py`。
> 红线：R1 不荐股 · R2 不脱敏 · R3 数值三件套 · R4 不追噪音 · R5 技术面不参与判断 · R6 九法只定时机。

## 0. 状态灯（各维度一眼看）

| 维度 | 参与判断 | 当前状态 | 权威页 |
|------|---------|---------|--------|
| 标的画像 / 业务锚点 | ✅ 参与（基本面） | {anchor_n} 条锚点 | {wikilink_for(stock.asset_path, '标的页')} |
| 财报（面子·过滤器） | ✅ 参与（降权） | {fin_n} 行财务 | {wikilink_for(stock.asset_path, '标的页 §关键财务')} |
| 估值位置（倍数/分位） | ⚖️ 参考位次（不参与判断） | {val_n} 行倍数 · 不给目标价 R1 | {wikilink_for(stock.asset_path, '标的页 §估值位置')} |
| 筹码结构（股东户数） | ✅ 参与（市场面·散户化） | {chip_n} 行指标 · 户数×股价×分位 | {wikilink_for(stock.asset_path, '标的页 §筹码结构')} |
| 人事 / 利益（里子） | ✅ 参与（先行） | 见锚点表 `anchor_kind: people` | {link('10-chan/00-three-systems', '三面框架')} |
| 技术面（缠论） | ❌ 不参与（R5） | {'已登记' if chan_n else '待投喂'} | {link('10-chan/02-tracking/_index', '缠论追踪')} |
| 比价关系 | ❌ 不参与（R5） | {'已登记' if comp_n else '待投喂'} | {link('10-chan/05-comparison/_index', '比价关系')} |
| 乾坤九法时机 | ⏱ 只定时机（R6） | {entry_n} 条入场判定 | {link('11-qiankun/03-entry/_index', '九法入场')} |
| 事件 / 判断 / 复盘 | ✅ 参与（A/B 级） | {evt_n} 事件 · {rev_n} 判断 | {link('07-events/_index', '事件索引')} · {link('08-reviews/judgment-log', '判断日志')} |
| 治理 / 合规（立案公告） | ✅ 参与（V4 硬否决） | {gov_brief} | {wikilink_for(stock.asset_path, '标的页 §治理与合规风险')} |

> 状态灯只反映「各域填了多少」，**不构成综合买卖结论**；乘法原则为认知框架，本库不执行。

{gov_md}

## 1. 标的画像 · 业务锚点（02-assets）

{anchor_md}
## 2. 财报分析（面子·过滤器，降权）

{fin_md}
{quarter_md}
## 2bis. 估值位置（倍数与分位，参考位次·R1 不给目标价）

{val_md}
{valband_md}
## 2ter. 筹码结构（股东户数 · 散户化判断）

{chip_md}
## 3. 人事 / 利益（里子·先行判断）

> 从锚点表筛 `anchor_kind: people`（真实意图与底线，禁写笼统评价）。详见 {link('10-chan/00-three-systems', '三面框架 §里子')}。
> 公司页「人事与利益」观察项见 {wikilink_for(stock.asset_path, '标的页 §人事与利益')}。

## 4. 技术面（缠论结构，只复盘·R5）

{chan_md}
> 「买点/卖点」仅为结构名称，不是操作信号；禁止回写价值锚点。

## 5. 比价关系（相对位次，只复盘·R5）

{comp_md}
> 只登记同类相对位次与资金流向，不参与判断（R5）；方法论见 {link('10-chan/00-three-systems', '三面框架 §比价关系')}。

## 6. 乾坤九法时机（双闸门·R6）

> 第一道价值闸门：见 §1/§2 锚点结论（未过则本维信号无效）；第二道时机闸门见下方。

{ma_md}
{entry_md}
> 九法只输出入场时机/做T节奏，禁写目标价与买卖指令，当日出清（R6）。

## 7. 事件 · 判断 · 复盘

### 7.1 相关事件卡
{evt_md}
### 7.2 判断与复盘
{rev_md}

## 8. 投资空间（自上而下 · 只读回链）

> [!NOTE] 本节只做**回链导航**：从市场/行业窗口看本股的空间上下文，不在本页复制结论、不改价值锚点、不构成买卖结论。
> 市场水位 → 行业景气 → 板块位次逐层收敛；空间判断由人结合各窗口自行得出。

- 市场水位 → {link('13-market-views/market', '市场窗口（大盘环境 + 宏观 + 周期）')}
- 行业 / 板块窗口（本股所属赛道）：
{space_rows}
- 方法论 → {link('10-chan/00-three-systems', '三面框架 · 比价关系')}（R5 只作参考位次）

## 关联
- 标的域 → {link('02-assets/_index', '标的域')} · 关注池 → {link('02-assets/_watchlist', '关注池')}
- 总览 → {link('00-dashboard', '仪表盘')} · 单股索引 → {link('12-stock-views/_index', '单股档案窗口')} · 市场索引 → {link('13-market-views/_index', '市场窗口索引')}
- 契约 → {link('AGENTS', '投资域 R1–R4')} · 来源登记 → {link('04-meta/source-registry', 'source-registry')}
"""


def render_index(stocks: list[Stock], stats_by_code: dict[str, dict[str, int]]) -> str:
    lines = [
        "---",
        'title: "单股档案窗口索引"',
        "aliases: [单股窗口, 单股视图, stock-views]",
        "tags: [kind:index, invest:equity, meta:navigation]",
        "created: 2026-11-29",
        "updated: 2026-11-29",
        "status: published",
        "type: index",
        "layer: L5",
        "domain: equity",
        "member: family",
        "confidence: high",
        "generated_by: scripts/build_stock_views.py",
        "---",
        "",
        "# 单股档案窗口索引",
        "",
        "> [!NOTE] **只读聚合视图**：每页由脚本从各权威域抽取一只股票的已有结论生成。",
        "> 刷新：`python3 scripts/build_stock_views.py`。改数据请改权威页，勿手改本目录。",
        "> 这是「看结果」的窗口，不是「填维度」的模板——各维度原文仍在各自权威域。",
        "",
        "| 代码 | 公司 | 档案窗口 | 锚点 | 财务 | 事件 | 判断 | 缠论 | 比价 | 九法入场 | 赛道 |",
        "|------|------|---------|------|------|------|------|------|------|---------|------|",
    ]
    for s in stocks:
        st = stats_by_code.get(s.code, {})
        f = lambda k: f"{st.get(k,0)}" if st.get(k, 0) else "—"
        lines.append(
            f"| {s.code} | {s.name} | {link(f'12-stock-views/{s.code}-{s.name}', '档案')} | "
            f"{f('anchors')} | {f('finance')} | {f('events')} | {f('reviews')} | {f('chan')} | {f('comp')} | {f('entry')} | {f('themes')} |"
        )
    lines += [
        "",
        "> 维度流入：原件 `05-resources` → 抽取 `07-events` → 判断 `02-assets`；"
        "缠论 `10-chan` / 九法 `11-qiankun` 为隔离的技术面子域，只反映状态不参与价值判断。",
        "",
        "## 关联",
        f"- {link('00-dashboard', '总览仪表盘')} · {link('02-assets/_watchlist', '关注池')} · "
        f"{link('09-templates/_index', '模板索引')}",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="生成单股档案窗口（只读聚合各域已有结论）")
    ap.add_argument("--dry-run", action="store_true", help="只打印将生成的文件与统计，不写盘")
    ap.add_argument("--code", help="只生成指定六位代码")
    args = ap.parse_args()

    stocks = find_stocks()
    if args.code:
        stocks = [s for s in stocks if s.code == args.code]
        if not stocks:
            raise SystemExit(f"未找到代码 {args.code} 对应的公司页（02-assets/{{代码}}-{{中文名}}.md）")

    VIEWS.mkdir(parents=True, exist_ok=True)
    stats_by_code: dict[str, dict[str, int]] = {}
    for s in stocks:
        stats: dict[str, int] = {}
        content = render(s, stats)
        stats_by_code[s.code] = stats
        out = VIEWS / f"{s.code}-{s.name}.md"
        if args.dry_run:
            print(f"[dry-run] {out.relative_to(KB_ROOT)}  "
                  f"锚点{stats['anchors']} 财务{stats['finance']} 事件{stats['events']} "
                  f"判断{stats['reviews']} 缠论{stats['chan']} 比价{stats['comp']} 九法{stats['entry']}")
        else:
            out.write_text(content, encoding="utf-8")
            print(f"生成 {out.relative_to(KB_ROOT)}  "
                  f"锚点{stats['anchors']} 财务{stats['finance']} 事件{stats['events']} "
                  f"判断{stats['reviews']} 缠论{stats['chan']} 比价{stats['comp']} 九法{stats['entry']}")

    idx = render_index(stocks, stats_by_code) if not args.code else None
    if idx and not args.dry_run:
        (VIEWS / "_index.md").write_text(idx, encoding="utf-8")
        print(f"生成 {(VIEWS / '_index.md').relative_to(KB_ROOT)}")
    elif idx and args.dry_run:
        print(f"[dry-run] {(VIEWS / '_index.md').relative_to(KB_ROOT)}")


if __name__ == "__main__":
    main()
