#!/usr/bin/env python3
"""生成全库页面清单 04-meta/_auto-inventory.md（不覆盖手写索引）。

用法：
  python3 scripts/build_index.py            # 生成清单
  python3 scripts/build_index.py --stats    # 只打印统计
"""
from __future__ import annotations

import argparse
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
WIKI_ROOT = KB_ROOT / "wiki"
TEMPLATES = WIKI_ROOT / "05-resources" / "templates"
IMPORTS_ROOT = WIKI_ROOT / "05-resources" / "imports"
OUT = WIKI_ROOT / "04-meta" / "_auto-inventory.md"


def fm_field(text: str, key: str) -> str:
    if not text.startswith("---"):
        return ""
    end = text.find("\n---", 3)
    if end == -1:
        return ""
    m = re.search(rf"^{key}\s*:\s*(.+)$", text[3:end], re.M)
    return m.group(1).strip().strip("\"'") if m else ""


def collect():
    rows = []
    for md in sorted(WIKI_ROOT.rglob("*.md")):
        if TEMPLATES in md.parents or IMPORTS_ROOT in md.parents:
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        # 本文件自身写入后会变长，字符数无法稳定 → 不记录，避免每次运行都产生 diff（幂等性）
        is_self = md.resolve() == OUT.resolve()
        rows.append({
            "rel": md.relative_to(KB_ROOT).as_posix(),
            "title": fm_field(text, "title") or md.stem,
            "type": fm_field(text, "type") or "unknown",
            "status": fm_field(text, "status") or "unknown",
            "member": fm_field(text, "member") or "-",
            "domain": fm_field(text, "domain") or "-",
            "chars": "（本页）" if is_self else len(text),
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stats", action="store_true")
    args = ap.parse_args()

    rows = collect()
    by_dir = defaultdict(list)
    for r in rows:
        by_dir[str(Path(r["rel"]).parent)].append(r)

    types = Counter(r["type"] for r in rows)
    members = Counter(r["member"] for r in rows)
    statuses = Counter(r["status"] for r in rows)

    print(f"页面总数 {len(rows)}")
    print("按类型：", dict(types.most_common()))
    print("按成员：", dict(members.most_common()))
    print("按状态：", dict(statuses.most_common()))
    if args.stats:
        return

    lines = [
        "---",
        'title: "全库页面清单（自动生成）"',
        'tags: ["kind:index", "meta:map"]',
        f"created: {date.today().isoformat()}",
        f"updated: {date.today().isoformat()}",
        "status: published",
        "type: index",
        'domain: "general"',
        'member: "family"',
        "confidence: high",
        "---",
        "",
        "# 📋 全库页面清单（自动生成）",
        "",
        f"> 由 `scripts/build_index.py` 生成于 {date.today().isoformat()}，请勿手工编辑。",
        f"> 页面 **{len(rows)}** 个 · 类型分布：{dict(types.most_common())}",
        "",
    ]
    for d in sorted(by_dir):
        lines.append(f"## `{d}` （{len(by_dir[d])}）")
        lines.append("")
        lines.append("| 页面 | title | type | status | member | 字符 |")
        lines.append("|------|-------|------|--------|--------|------|")
        for r in sorted(by_dir[d], key=lambda x: x["rel"]):
            lines.append(
                f"| [[{r['rel'][:-3]}\\|{Path(r['rel']).name}]] | {r['title']} | {r['type']} "
                f"| {r['status']} | {r['member']} | {r['chars']} |"
            )
        lines.append("")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"已生成 {OUT.relative_to(KB_ROOT)}")


if __name__ == "__main__":
    main()
