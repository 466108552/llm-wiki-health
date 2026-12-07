#!/usr/bin/env python3
"""把 04-meta/workforce 的人员流动数据注入标的页 AUTO:WORKFORCE 区块。

设计原则：
- 只写有据可查的字段；招聘侧无快照的标的显式标「⏳待人工」，绝不臆造。
- 有标记则原位替换（幂等），无标记则插到「核心财务 / 用工与薪酬」段之后。
- 不改人工正文（歌尔手工深页的「用工与薪酬」章节保留，区块作为结构化摘要另置）。
"""
from __future__ import annotations
import argparse
import csv
import re
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
ASSETS = KB / "wiki/06-invest/02-assets"
WF = KB / "wiki/06-invest/04-meta/workforce/workforce.csv"

MARK_BEGIN = "<!-- AUTO:WORKFORCE:START 由 scripts/build_workforce.py 生成，勿手改 -->"
MARK_END = "<!-- AUTO:WORKFORCE:END -->"
SECTION = "## 人员流动 · 招什么人 / 裁什么人（AUTO）"


def load_wf() -> dict[str, dict]:
    with WF.open(encoding="utf-8-sig") as f:
        return {r["code"]: r for r in csv.DictReader(f)}


def fmt_num(v: str) -> str:
    if not v:
        return "—"
    try:
        return f"{int(float(v)):,}"
    except (ValueError, TypeError):
        return v


def page_block(r: dict) -> str:
    lines = [MARK_BEGIN, SECTION, ""]
    lines += [
        "> [!NOTE] 数据来自 `04-meta/workforce/workforce.csv`：员工数走 F10 一手接口，"
        "员工同比/招聘结构须人工回溯（R3 数值+单位+报告期）。"
        "「招什么人/裁什么人」为基本面事实标注，不进价值闸门、不进九法时机，R1 不荐股。"
        "框架见 [[wiki/06-invest/03-foundation/stock-analysis-framework|股票分析框架 §2.1]]。",
        "",
        "| 观测项 | 值 | 数据时点 | 来源 / 分级 |",
        "|--------|-----|---------|------------|",
    ]
    # 员工数（自动）
    emp = fmt_num(r.get("employee_num", ""))
    emp_asof = r.get("employee_as_of") or "—"
    emp_status = r.get("employee_status") or "—"
    lines.append(f"| 员工总数 | {emp} 人 | {emp_asof} | {emp_status} |")
    # 营收 + 同比（自动）
    rev = r.get("revenue_yi") or ""
    yoy = r.get("revenue_yoy_pct") or ""
    rev_s = f"{rev} 亿元" if rev else "—"
    if yoy:
        try:
            rev_s += f"（同比 {float(yoy):+.2f}%）"
        except ValueError:
            pass
    lines.append(
        f"| 营收（对照分母） | {rev_s} | {r.get('revenue_report_date') or '—'} | "
        f"{r.get('revenue_status') or '—'} |"
    )
    # 用工剪刀差（自动列，多数待人工）
    scissors = r.get("workforce_scissors_pct") or ""
    sc_s = f"{scissors}pct" if scissors else "—"
    lines.append(
        f"| 用工剪刀差（员工增速−营收增速） | {sc_s} | — | {r.get('scissors_status') or '⏳ 待人工（F10 无员工历史序列）'} |"
    )
    # 招什么人 / 裁什么人
    hired = r.get("hiring_focus") or ""
    fired = r.get("layoff_focus") or ""
    status = r.get("hire_status") or "⏳ 待人工"
    evid = r.get("hire_evidence") or "—"
    asof = r.get("hire_as_of") or "—"
    lines.append(f"| **招什么人** | {hired or '⏳ 待人工（招聘平台有 WAF，不自动抓取）'} | {asof} | {status} / {evid} |")
    lines.append(f"| **裁什么人** | {fired or '⏳ 待人工（须回溯公告/裁员新闻）'} | {asof} | {status} / {evid} |")
    lines += ["", MARK_END]
    return "\n".join(lines)


def inject(p: Path, block: str, dry: bool) -> str:
    s = p.read_text(encoding="utf-8")
    if MARK_BEGIN in s and MARK_END in s:
        head = s.split(MARK_BEGIN)[0]
        tail = s.split(MARK_END, 1)[1]
        new = head.rstrip("\n")
        new = re.sub(rf"\n*{re.escape(SECTION)}\s*$", "", new)
        new = new + "\n\n" + block + tail
        if new != s and not dry:
            p.write_text(new, encoding="utf-8")
        return "更新"
    # 首次注入：优先插到「用工与薪酬」段之后，其次「核心财务」段之后
    anchor = None
    for pat in (r"^## 用工与薪酬[^\n]*$", r"^## 核心财务[^\n]*$", r"^## 关键财务[^\n]*$"):
        m = re.search(pat, s, re.M)
        if m:
            anchor = m
            break
    if not anchor:
        return "跳过（无锚点段）"
    nxt = re.search(r"^## ", s[anchor.end():], re.M)
    pos = anchor.end() + nxt.start() if nxt else len(s)
    new = s[:pos].rstrip("\n") + "\n\n" + block + "\n\n" + s[pos:].lstrip("\n")
    if not dry:
        p.write_text(new, encoding="utf-8")
    return "注入"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", nargs="*", help="只处理指定代码；默认全库已建页")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    wf = load_wf()
    pages = sorted(ASSETS.glob("*.md"))
    if args.codes:
        wanted = set(args.codes)
        pages = [p for p in pages if p.name[:6] in wanted]
    stat = {"注入": 0, "更新": 0, "跳过": 0}
    for p in pages:
        code = p.name[:6]
        r = wf.get(code)
        if not r:
            stat["跳过"] += 1
            print(f"SKIP {code}（无 workforce 记录）")
            continue
        a = inject(p, page_block(r), args.dry_run)
        key = a.split("（")[0]
        stat[key] = stat.get(key, 0) + 1
        print(f"{a} {code} {p.name}")
    print(f"\n汇总：{stat}  共 {len(pages)} 页")


if __name__ == "__main__":
    main()
