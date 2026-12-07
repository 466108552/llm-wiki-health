#!/usr/bin/env python3
"""给 02-assets 标的页 frontmatter 追加风格标签（幂等、可 dry-run）。

安全约束：
  1. 只改 frontmatter 内的 tags: 一行，正文与其余 frontmatter 一个字节不动
  2. 已含任意 style: 标签的页面跳过（可重复运行）
  3. 判定复用 analyze_stock_style.py 的分类函数（单一口径源）
  4. 默认 dry-run，必须显式 --apply 才写盘

用法：
  python3 scripts/tag_stock_style.py            # 预览
  python3 scripts/tag_stock_style.py --apply    # 实际写入
"""
import re
import sys
from pathlib import Path

from analyze_stock_style import ASSETS, extract, classify

TAG_RE = re.compile(r"^tags:\s*\[(.*?)\]\s*$", re.M)


def add_style_tag(text, style):
    """在 tags 行追加 style:<style>，返回 (新文本, 是否改动)。"""
    m = TAG_RE.search(text)
    if not m:
        return text, False
    existing = [t.strip() for t in m.group(1).split(",") if t.strip()]
    if any(t.startswith("style:") for t in existing):
        return text, False  # 幂等：已有风格标签，跳过
    new_tags = existing + [f"style:{style}"]
    newline = "tags: [" + ", ".join(new_tags) + "]"
    return text[:m.start()] + newline + text[m.end():], True


def main():
    apply = "--apply" in sys.argv
    changed = 0
    skipped = 0
    preview = []

    for p in sorted(ASSETS.glob("[0-9]*.md")):
        raw = p.read_text(encoding="utf-8", errors="ignore")
        style, reason = classify(extract(p))
        new, did = add_style_tag(raw, style)
        if did:
            changed += 1
            preview.append((p.name, style, reason))
            if apply:
                p.write_text(new, encoding="utf-8")
        else:
            skipped += 1

    mode = "APPLY" if apply else "DRY-RUN"
    print(f"[{mode}] 待改动 {changed} 页 / 跳过 {skipped} 页（跳过=已有 style 标签或非标的页）")
    print(f"{'文件':<28} {'风格':<10} 依据")
    for name, style, reason in preview:
        print(f"{name:<28} {style:<10} {reason}")
    if not apply:
        print("\n未写盘。确认无误后加 --apply 执行。")


if __name__ == "__main__":
    main()
