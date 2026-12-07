#!/usr/bin/env python3
"""给 02-assets 标的页 frontmatter 追加财务健康度标签（幂等、可 dry-run）。

安全约束：
  1. 只改 frontmatter 的 tags: 一行，正文与其余 frontmatter 一个字节不动
  2. 已含任意 fin: 标签的页面跳过（可重复运行）
  3. 判定复用 analyze_financial_health.classify()（单一口径源）
  4. 默认 dry-run，必须显式 --apply 才写盘

用法：
  /usr/bin/python3 scripts/tag_financial_health.py            # 预览
  /usr/bin/python3 scripts/tag_financial_health.py --apply    # 实际写入
"""
import re
import sys
from pathlib import Path

from analyze_financial_health import ASSETS, collect

TAG_RE = re.compile(r"^tags:\s*\[(.*?)\]\s*$", re.M)


def add_fin_tags(text: str, alerts: list[str]) -> tuple[str, bool]:
    """在 tags 行追加 fin:*，返回 (新文本, 是否改动)。"""
    m = TAG_RE.search(text)
    if not m:
        return text, False
    existing = [t.strip() for t in m.group(1).split(",") if t.strip()]
    if any(t.startswith("fin:") for t in existing):
        return text, False  # 幂等：已有财务标签，跳过
    new_tags = existing + [f"fin:{a}" for a in alerts]
    newline = "tags: [" + ", ".join(new_tags) + "]"
    return text[:m.start()] + newline + text[m.end():], True


def main() -> None:
    apply = "--apply" in sys.argv
    rows = collect()
    changed = 0
    skipped = 0
    preview = []

    for r in rows:
        p = ASSETS / f"{r['code']}-{r['name']}.md"
        if not p.exists():
            skipped += 1
            continue
        raw = p.read_text(encoding="utf-8", errors="ignore")
        new, did = add_fin_tags(raw, r["alerts"])
        if did:
            changed += 1
            preview.append((p.name, ",".join(r["alerts"]), " / ".join(r["evidence"])))
            if apply:
                p.write_text(new, encoding="utf-8")
        else:
            skipped += 1

    mode = "APPLY" if apply else "DRY-RUN"
    print(f"[{mode}] 待改动 {changed} 页 / 跳过 {skipped} 页（跳过=已有 fin 标签或文件不存在）")
    print(f"{'文件':<30} {'标签':<32} 依据")
    for name, tags, reason in preview:
        print(f"{name:<30} {tags:<32} {reason}")
    if not apply:
        print("\n未写盘。确认无误后加 --apply 执行。")


if __name__ == "__main__":
    main()
