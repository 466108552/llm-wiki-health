#!/usr/bin/env python3
"""家庭健康知识库检索（术语展开 + 多源评分）。

用法：
  python3 scripts/kb_search.py "血脂四项怎么读"
  python3 scripts/kb_search.py "self 血糖" --member self --top 5

评分：标题命中 ×5 / 别名命中 ×4 / 标签命中 ×3 / 正文命中 ×1，长度归一化。
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
WIKI_ROOT = KB_ROOT / "wiki"
TEMPLATES = WIKI_ROOT / "05-resources" / "templates"
IMPORTS = WIKI_ROOT / "05-resources" / "imports"
TOKEN_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9\-]{1,}|[\u4e00-\u9fa5]{2,}")


def parse(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    fm = {}
    for line in text[3:end].splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.+)$", line)
        if m:
            fm[m.group(1)] = m.group(2).strip().strip("\"'")
    return fm, text[end + 4 :]


def tokens(s: str) -> set[str]:
    out = set()
    for t in TOKEN_RE.findall(s):
        out.add(t.lower())
        if len(t) > 3 and re.match(r"[\u4e00-\u9fa5]", t):
            for i in range(len(t) - 1):
                out.add(t[i : i + 2])
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="+")
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--member", default="")
    args = ap.parse_args()
    q = " ".join(args.query)
    q_tokens = tokens(q)

    results = []
    for md in list(WIKI_ROOT.rglob("*.md")):
        if TEMPLATES in md.parents:
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        fm, body = parse(text)
        if args.member and fm.get("member") and fm["member"] != args.member:
            continue
        title = fm.get("title", md.stem)
        aliases = fm.get("aliases", "")
        tags = fm.get("tags", "")
        score = 0.0
        score += 5 * len(q_tokens & tokens(title))
        score += 4 * len(q_tokens & tokens(aliases))
        score += 3 * len(q_tokens & tokens(tags))
        score += 1 * len(q_tokens & tokens(body))
        if q.lower() in text.lower():
            score += 6
        if score > 0:
            snippet = ""
            m = re.search(rf".{{0,40}}{re.escape(q[:12])}.{{0,60}}", body)
            if m:
                snippet = m.group(0).replace("\n", " ")
            results.append((score, md.relative_to(KB_ROOT).as_posix(), title, fm.get("type", "?"), snippet))

    results.sort(key=lambda x: -x[0])
    print(f"🔍 查询：{q}  （命中 {len(results)}）\n")
    for score, rel, title, ptype, snippet in results[: args.top]:
        print(f"[{score:>4.0f}] {title}  ({ptype})")
        print(f"       [[{rel[:-3]}]]")
        if snippet:
            print(f"       …{snippet}…")
        print()

    if not results:
        print("未命中。建议：")
        print("  1. 先看 wiki/04-meta/kb-tags-guide.md 确认标签口径")
        print("  2. 检查该指标是否尚未建立主题页（2 源原则）")
        print("  3. 原件可能仍在 wiki/05-resources/imports/inbox/ 未结构化")


if __name__ == "__main__":
    main()
