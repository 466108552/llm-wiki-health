#!/usr/bin/env python3
"""市场/行业/板块只读窗口生成器（自上而下看整体）。

从各权威域抽取**已有结论**，聚合生成 13-market-views/ 下的只读视图页：
  - market.md          市场水位（大盘环境 + 宏观指标 + 周期位置）
  - sector-{slug}.md   行业/板块窗口（赛道逻辑 + 验证锚点 + 板块位次与比价 + 代表标的）
  - _index.md          总索引

只搬运/摘要已落盘内容，**不编造判断**：无实质内容显示「待投喂」。
聚焦用户选定的两个空间维度：市场水位+行业景气、板块位次+比价。
比价/板块位次按 R5 只作参考位次，不参与价值判断（状态灯标注）。

用法：
  python3 scripts/build_market_views.py            # 生成/刷新
  python3 scripts/build_market_views.py --dry-run  # 只打印不写盘
"""
from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
WIKI_ROOT = KB_ROOT / "wiki"
INV = WIKI_ROOT / "06-invest"
THEMES = INV / "06-themes"
ASSETS = INV / "02-assets"
EVENTS = INV / "07-events"
FOUNDATION = INV / "03-foundation"
MARKET_REGIME = INV / "11-qiankun" / "01-concepts" / "market-regime.md"
VIEWS = INV / "13-market-views"

FM_RE = re.compile(r"^---\n(.*?)\n---", re.S)
PLACEHOLDERS = ("待投喂", "待更新", "待填", "（待填）", "待登记", "待核", "待定义",
                "—", "", "（待投喂）", "（待定义）")


def parse_fm(text: str) -> dict:
    """轻量 frontmatter：标量 + 锚点列表（与 build_stock_views.py 一致）。"""
    m = FM_RE.match(text)
    if not m:
        return {}
    fm: dict = {}
    anchors: list[dict] = []
    cur: dict | None = None
    for line in m.group(1).splitlines():
        a = re.match(r"^\s*-\s+id:\s*(.+)$", line)
        if a:
            if cur:
                anchors.append(cur)
            cur = {"id": a.group(1).strip().strip('"\'')}
            continue
        kv = re.match(r"^\s+(\w+):\s*(.+)$", line)
        if kv and cur is not None:
            val = re.split(r"\s+#", kv.group(2), maxsplit=1)[0]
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
    s = s.strip()
    if not s or s in PLACEHOLDERS:
        return False
    if re.fullmatch(r"[\|\s\-:（）()❓]+", s):
        return False
    return True


def link(rel: str, label: str) -> str:
    target = rel if rel.startswith("wiki/") else "wiki/06-invest/" + rel
    target = target.removesuffix(".md")
    return f"[[{target}\\|{label}]]"


def extract_rows(body: str, section_hint: str | None = None) -> list[list[str]]:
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
        if all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        rows.append(cells)
    return rows[1:] if len(rows) > 1 else []


def theme_slugs() -> list[str]:
    return sorted(p.stem for p in THEMES.glob("*.md") if p.stem != "_index")


def find_stocks_by_theme() -> dict[str, list[tuple[str, str, str]]]:
    """扫描公司页「所属赛道」字段，建立 slug -> [(代码, 中文名, 持仓状态)]。"""
    by_theme: dict[str, list[tuple[str, str, str]]] = {}
    for md in sorted(ASSETS.glob("*.md")):
        m = re.match(r"^(\d{6})-(.+)\.md$", md.name)
        if not m:
            continue
        code, name = m.group(1), m.group(2)
        text = md.read_text(encoding="utf-8", errors="ignore")
        slugs = set(re.findall(r"06-themes/([a-z0-9-]+)", text))
        fm = parse_fm(text)
        holding = "-"
        # 基本信息表里的持仓状态行：只取「持有/观察/空仓」关键词，避免截断 wikilink
        for row in extract_rows(strip_fm(text), "基本信息"):
            if row and "持仓" in row[0] and len(row) > 1:
                hm = re.search(r"持有|观察|空仓|待建", row[1])
                if hm:
                    holding = hm.group(0)
                break
        for slug in slugs:
            by_theme.setdefault(slug, []).append((code, name, holding))
    return by_theme


def anchor_summary(code: str, name: str) -> str:
    """该股锚点中有实质值的数量与状态，作为板块位次的客观对照。"""
    p = ASSETS / f"{code}-{name}.md"
    if not p.exists():
        return "待投喂"
    text = p.read_text(encoding="utf-8", errors="ignore")
    fm = parse_fm(text)
    anchors = fm.get("tracking_anchors", [])
    if not anchors:
        return "无锚点"
    filled = sum(1 for a in anchors if substantive(str(a.get("current", ""))))
    people = sum(1 for a in anchors if a.get("anchor_kind") == "people")
    return f"{filled}/{len(anchors)} 锚点有值" + (f"（含{people}人事）" if people else "")


def render_market(stats: dict[str, int]) -> str:
    """市场水位窗口：大盘环境 + 宏观指标 + 周期位置。全部只读聚合，标存疑。"""
    regime_text = MARKET_REGIME.read_text(encoding="utf-8", errors="ignore") if MARKET_REGIME.exists() else ""
    fw_text = (FOUNDATION / "stock-analysis-framework.md").read_text(encoding="utf-8", errors="ignore")
    wd_note = ""
    if (VIEWS / 'sector-weekly-direction.md').exists():
        wd_note = (f"> 周线方向全量排名 → {link('13-market-views/sector-weekly-direction', '申万414板块周线方向排名')}"
                   "（低点周→当前周，方向参考，不荐股）\n")
    gidx_note = ""
    if (VIEWS / 'global-index-weekly-direction.md').exists():
        gidx_note = (f"> 全球大盘周线方向 → {link('13-market-views/global-index-weekly-direction', '全球主要大盘指数周线方向排名')}"
                     "（12 码可算 + 8 码缺口登记，不荐股）\n")

    # 大盘格局表（原表存疑，照录并警示）
    regime_rows = [r for r in extract_rows(strip_fm(regime_text), "一、原表照录")
                   if r and substantive(r[0])]
    stats["regime_rows"] = len(regime_rows)
    if regime_rows:
        table = ["| 趋势 | 判断 | 大盘强弱 | 仓位(原表) | 操作策略(原表) |",
                 "|------|------|---------|-----------|---------------|"]
        for r in regime_rows[:6]:
            cells = (r + [""] * 6)[:6]
            table.append("| " + " | ".join(c.replace("|", "\\|") for c in [cells[0], cells[1], cells[2], cells[3], cells[4]]) + " |")
        regime_md = "\n".join(table) + "\n"
    else:
        regime_md = f"> 待投喂 → {link('11-qiankun/01-concepts/market-regime', '大盘格局')}\n"

    # 宏观指标清单
    macro_rows = [r for r in extract_rows(strip_fm(fw_text), "1.1 宏观指标口径")
                  if r and substantive(r[0])]
    stats["macro_rows"] = len(macro_rows)
    macro_md = "\n".join(f"- {r[0]}：{r[1] if len(r) > 1 else ''}" for r in macro_rows) + "\n" if macro_rows else \
               f"> 待投喂 → {link('03-foundation/stock-analysis-framework', '股票分析框架')}\n"

    # 周期位置（框架里只有要素，无当前值）
    cycle_rows = [r for r in extract_rows(strip_fm(fw_text), "1.2 分析维度矩阵")
                  if r and "周期" in r[0]]
    cycle_md = (f"> {cycle_rows[0][1] if cycle_rows and len(cycle_rows[0]) > 1 else '复苏/繁荣/停滞/衰退'}（框架要素，当前位置待投喂）\n")

    # 九法大盘判读入口（build_index_qiankun.py 日更）。文件不存在就不写，避免断链。
    idxqk = VIEWS / "index-qiankun.md"
    idxqk_md = (
        "> 九法大盘判读（脚本日更）→ "
        + link("13-market-views/index-qiankun", "上证 / 深证 × 价·向·量 + 势")
        + "　含「52 周新低次日反转」「首根量 vs 全天量」「阈值标定」三节\n\n"
    ) if idxqk.exists() else ""

    return f"""---
title: "市场水位窗口"
aliases: [市场窗口, 大盘水位, market-view]
tags: [kind:view, invest:foundation, meta:navigation]
created: 2026-11-29
updated: 2026-11-29
status: published
type: overview
layer: L5
domain: general
member: family
confidence: high
generated_by: scripts/build_market_views.py
---

# 市场水位窗口

> [!NOTE] **只读聚合视图**：从权威域抽取已有结论生成，不存副本、不编造。改数据请改权威页后重跑脚本。
> 聚焦「市场水位 + 行业景气」「板块位次 + 比价」两个空间维度；比价按 R5 只作参考，不参与价值判断。

## 1. 市场水位（大盘环境）

> 权威页：{link('11-qiankun/01-concepts/market-regime', '大盘格局与仓位对照')} · {link('03-foundation/stock-analysis-framework', '股票分析框架 §宏观指标')}

{idxqk_md}
### 1.1 大盘趋势 → 仓位对照（原表照录，⚠️数据存疑不执行）
{regime_md}
> [!WARNING] 原表仓位与趋势方向相悖（越弱越重仓），标 `待核`，**不据此调仓**。详见 {link('11-qiankun/01-concepts/market-regime', '存疑点')}。

### 1.2 宏观指标口径（框架清单，当前值待投喂）
{macro_md}
> [!WARNING] "降息→股市跌"为原作者个人口径，与主流框架相反，照录不采信。

### 1.3 周期位置
{cycle_md}

## 2. 行业景气（各赛道窗口）

> 全部赛道 → {link('13-market-views/_index', '市场窗口索引')} · 赛道权威页 → {link('06-themes/_index', '赛道域')}
> 每个赛道窗口含：赛道逻辑 / 验证锚点 / 板块位次与比价 / 代表标的。景气状态由赛道锚点确认。

## 3. 板块位次与比价（R5 参考，不参与判断）

> 比价关系衡量同类标的的相对位次与资金流向。本库按 R5 只登记参考位次，**不构成买卖结论**。
> 方法论：{link('10-chan/00-three-systems', '三面框架 §比价关系')}。各板块具体位次见对应赛道窗口 §3。
{wd_note}{gidx_note}
## 关联
- 窗口索引 → {link('13-market-views/_index', '市场窗口索引')} · 单股窗口 → {link('12-stock-views/_index', '单股档案')}
- 总览 → {link('00-dashboard', '仪表盘')} · 契约 → {link('AGENTS', '投资域 R1–R6')}
"""



META = INV / "04-meta"


def _jload(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def quant_cols(code: str) -> tuple[str, str, str]:
    """赛道内可比的三列客观量：PE_TTM(1年分位) / 板块毛利率位次 / 阶段候选。

    为什么加：原表只有「锚点有无」，骨架页全是「无锚点」→ 赛道窗口信息量为零，
    无法回答「同一条赛道里谁贵、谁经营更硬」。这三列都来自 04-meta 派生层，
    不引入任何判断（分位与位次都是相对量，R1/R5 合规）。
    """
    val = _jload(META / "valuation" / f"{code}-band.json")
    pe = ((val.get("windows") or {}).get("1y") or {}).get("pe_ttm") or {}
    pe_s = f"{pe['current']:.1f}（{pe['percentile']:.0f}%）" if pe.get("current") and pe.get("percentile") is not None else "—"

    peer = _jload(META / "peer-ops" / f"{code}-peer-ops.json")
    gm = (peer.get("stats") or {}).get("XSMLL") or {}
    gm_s = f"{gm['self']:.1f}% / {gm['percentile']:.0f}%" if gm.get("self") is not None and gm.get("percentile") is not None else "—"

    st = _jload(META / "market-stage" / f"{code}-stage.json")
    stage_s = st.get("candidate") or "—"
    return pe_s, gm_s, stage_s


def render_sector(slug: str, stocks: list[tuple[str, str, str]], stats: dict[str, int]) -> str:
    p = THEMES / f"{slug}.md"
    text = p.read_text(encoding="utf-8", errors="ignore") if p.exists() else ""
    fm = parse_fm(text)
    title = fm.get("title", slug)
    body = strip_fm(text)

    # 赛道逻辑（## 赛道逻辑 段落实质内容）
    logic_m = re.search(r"^##\s+赛道逻辑\s*$\n(.*?)(?=^## |\Z)", body, re.M | re.S)
    logic = (logic_m.group(1).strip() if logic_m else "").strip()
    if not substantive(logic):
        logic_md = f"> 待投喂 → {link(f'06-themes/{slug}', '赛道页 §赛道逻辑')}\n"
    else:
        logic_md = "\n".join(l for l in logic.splitlines() if l.strip())[:500] + "\n"

    # 验证锚点表
    anchor_rows = [r for r in extract_rows(body, "验证锚点") if r and substantive(r[0])]
    stats["anchors"] = len(anchor_rows)
    if anchor_rows:
        table = ["| 锚点 | 可证伪信号 | 数据来源 | 当前状态 |",
                 "|------|-----------|---------|---------|"]
        for r in anchor_rows[:12]:
            cells = (r + [""] * 4)[:4]
            table.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
        anchor_md = "\n".join(table) + "\n"
    else:
        anchor_md = f"> 待定义 → {link(f'06-themes/{slug}', '赛道页 §验证锚点')}\n"

    # 板块位次与比价：同赛道标的的锚点状态对照（客观事实，不评判股价）
    stats["stocks"] = len(stocks)
    if stocks:
        table = ["| 标的 | 代码 | PE_TTM（1年分位） | 毛利率／板块位次 | 阶段候选 | 锚点状态 | 单股窗口 |",
                 "|------|------|-----------------|-----------------|----------|----------|---------|"]
        for code, name, holding in stocks:
            pe_s, gm_s, stage_s = quant_cols(code)
            table.append(f"| {name} | {code} | {pe_s} | {gm_s} | {stage_s} | "
                         f"{anchor_summary(code, name)} | "
                         f"{link(f'12-stock-views/{code}-{name}', '档案')} |")
        rank_md = "\n".join(table) + "\n"
        rank_md += ("\n> 三列都是**相对量**：PE_TTM 为自身 1 年历史分位（不是横向比价）；"
                    "毛利率位次 = 该股毛利率在其东财板块内的百分位（0% 最差 / 100% 最好，已按「越大越好」归一）；"
                    "阶段候选见 `04-meta/market-stage/`。**均不构成买卖结论**（R1/R5）。\n")
    else:
        rank_md = f"> 本赛道暂无标的映射 → {link('02-assets/_watchlist', '关注池')}\n"

    # 该赛道相关事件
    hits = []
    for md in sorted(EVENTS.rglob("*.md")):
        if md.name == "_index.md" or "templates" in md.parts:
            continue
        t = md.read_text(encoding="utf-8", errors="ignore")
        if slug in t.lower() or title in t:
            hits.append((md.relative_to(KB_ROOT).as_posix(), md.stem))
    evt_md = ("\n".join(f"- {link(r, label)}" for r, label in hits[:10]) + "\n") if hits else \
             f"> 待投喂 → {link('07-events/_index', '事件索引')}\n"
    stats["events"] = len(hits)

    # f-string 内层不能带反斜杠（PEP 701 要 3.12+，定时任务用的是系统 3.9.6），
    # 所以先算好再插值 —— 否则整个脚本在 3.9 下连 import 都过不去。
    stock_lines = "".join(
        f"- {name}（{code}）→ {link(f'12-stock-views/{code}-{name}', '档案窗口')}\n"
        for code, name, _ in stocks) if stocks else "> 待投喂\n"

    return f"""---
title: "{title} — 行业/板块窗口"
aliases: [{slug}板块, {slug}行业]
tags: [kind:view, invest:theme, meta:navigation]
created: 2026-11-29
updated: 2026-11-29
status: published
type: overview
layer: L5
domain: theme
member: family
confidence: high
generated_by: scripts/build_market_views.py
---

# {title} · 行业/板块窗口

> [!NOTE] **只读聚合视图**：从赛道权威页与标的页抽取已有结论，不存副本、不编造。
> 聚焦「行业景气」（验证锚点）+「板块位次与比价」（同赛道标的客观对照）。改数据请改权威页后重跑脚本。

## 1. 行业景气（赛道逻辑 + 验证锚点）

权威页：{link(f'06-themes/{slug}', '赛道页')}

### 1.1 赛道逻辑
{logic_md}
### 1.2 验证锚点（可证伪）
{anchor_md}
> 锚点变更须经 A/B 级事件 + 人工确认，见 {link('03-foundation/schema/event', '事件卡 Schema')}。

## 2. 板块位次与比价（R5 参考，不参与判断）

> 下表是**同赛道标的的客观对照**（估值分位 / 经营位次 / 结构阶段），不是股价强弱排名，也不排序推荐。
> 缠论比价关系（同类相对强弱/资金流向）按 R5 只作参考，{link('10-chan/00-three-systems', '方法论')}，不构成买卖结论。
{rank_md}

## 3. 相关事件
{evt_md}

## 4. 代表标的 → 单股窗口
{stock_lines}

## 关联
- 市场水位 → {link('13-market-views/market', '市场窗口')} · 窗口索引 → {link('13-market-views/_index', '市场窗口索引')}
- 赛道权威页 → {link('06-themes/_index', '赛道域')} · 关注池 → {link('02-assets/_watchlist', '关注池')}
"""


def render_index(slugs: list[str], theme_titles: dict[str, str],
                 by_theme: dict[str, list[tuple[str, str, str]]],
                 stats_by: dict[str, dict[str, int]]) -> str:
    lines = [
        "---",
        'title: "市场/行业/板块窗口索引"',
        "aliases: [市场窗口, 板块窗口, market-views]",
        "tags: [kind:index, invest:foundation, meta:navigation]",
        "created: 2026-11-29", "updated: 2026-11-29", "status: published",
        "type: index", "layer: L5", "domain: general", "member: family", "confidence: high",
        "generated_by: scripts/build_market_views.py", "---", "",
        "# 市场/行业/板块窗口索引", "",
        "> [!NOTE] **只读聚合视图**：自上而下看整体，用于判断个股投资空间。",
        "> 刷新：`python3 scripts/build_market_views.py`。改数据请改权威页，勿手改本目录。",
        "> 聚焦两个空间维度：市场水位+行业景气、板块位次+比价（R5 参考，不参与价值判断）。", "",
        "## 1. 市场水位",
        f"- {link('13-market-views/market', '市场水位窗口')}（大盘环境 + 宏观指标 + 周期位置）",
        *([f"- {link('13-market-views/index-qiankun', '大盘指数 × 乾坤九法')}"
           "（上证 / 深证 × 价·向·量 + 势，脚本日更）"]
          if (VIEWS / 'index-qiankun.md').exists() else []),
        *( [f"- {link('13-market-views/global-index-weekly-direction', '全球主要大盘指数周线方向排名')}"
            "（12 码可算 + 8 码缺口登记）"]
           if (VIEWS / 'global-index-weekly-direction.md').exists() else [] ), "",
        "## 2. 行业 / 板块窗口",
        *( [f"- {link('13-market-views/sector-weekly-direction', '申万414板块周线方向排名')}"
            "（低点周→当前周 红绿+量能，方向参考）"]
           if (VIEWS / 'sector-weekly-direction.md').exists() else [] ),
        "| 赛道 | 行业窗口 | 景气锚点 | 板块标的 | 赛道权威页 |",
        "|------|---------|---------|---------|-----------|",
    ]
    for slug in slugs:
        st = stats_by.get(slug, {})
        f = lambda k: str(st.get(k, 0)) if st.get(k, 0) else "—"
        title = theme_titles.get(slug, slug)
        lines.append(f"| {title} | {link(f'13-market-views/sector-{slug}', '窗口')} | "
                     f"{f('anchors')} | {f('stocks')} | {link(f'06-themes/{slug}', '赛道页')} |")
    lines += [
        "",
        "> 数据流：原件 `05-resources` → 抽取 `07-events` → 行业编译 `06-themes` → 窗口聚合 `13-market-views`。",
        "> 窗口不新增判断层，比价维度按 R5 只作参考，不构成买卖结论。",
        "", "## 关联",
        f"- {link('00-dashboard', '总览仪表盘')} · {link('12-stock-views/_index', '单股档案窗口')} · "
        f"{link('06-themes/_index', '赛道域')}", "",
    ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="生成市场/行业/板块只读窗口")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    VIEWS.mkdir(parents=True, exist_ok=True)
    slugs = theme_slugs()
    by_theme = find_stocks_by_theme()
    theme_titles = {s: parse_fm((THEMES / f"{s}.md").read_text(encoding="utf-8", errors="ignore")).get("title", s)
                    for s in slugs}

    market_stats: dict[str, int] = {}
    market = render_market(market_stats)
    if args.dry_run:
        print(f"[dry-run] market.md  大盘{market_stats['regime_rows']}行 宏观{market_stats['macro_rows']}行")
    else:
        (VIEWS / "market.md").write_text(market, encoding="utf-8")
        print(f"生成 market.md  大盘{market_stats['regime_rows']}行 宏观{market_stats['macro_rows']}行")

    stats_by: dict[str, dict[str, int]] = {}
    for slug in slugs:
        stats: dict[str, int] = {}
        content = render_sector(slug, by_theme.get(slug, []), stats)
        stats_by[slug] = stats
        out = VIEWS / f"sector-{slug}.md"
        if args.dry_run:
            print(f"[dry-run] {out.name}  锚点{stats['anchors']} 标的{stats['stocks']} 事件{stats['events']}")
        else:
            out.write_text(content, encoding="utf-8")
            print(f"生成 {out.name}  锚点{stats['anchors']} 标的{stats['stocks']} 事件{stats['events']}")

    idx = render_index(slugs, theme_titles, by_theme, stats_by)
    if args.dry_run:
        print("[dry-run] _index.md")
    else:
        (VIEWS / "_index.md").write_text(idx, encoding="utf-8")
        print("生成 _index.md")


if __name__ == "__main__":
    main()
