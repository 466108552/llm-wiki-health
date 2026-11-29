#!/usr/bin/env python3
"""把带占位符的页面模板合成到 wiki（只替换脚本区块，正文由人写）。

占位符
    {{PACE}}    FUNDAMENTAL_PACE 标记区（build_quarterly_view）
    {{PEER}}    PEER_OPS 标记区（build_peer_ops）
    {{CROSS}}   ASSET_CROSSVIEW 标记区（build_asset_crossview）
    {{CHAN}}    「## 缠论结构 … 下一个 ## 之前」整节（build_asset_pages 生成，无标记区）

为什么这么做：三个区块是脚本产物、必须逐字保留（重跑脚本才能继续回填）；
正文是人写的判断。直接 Write 整页会把区块拍平，重跑脚本就再也填不进去。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

WIKI = Path(__file__).resolve().parents[1] / "wiki" / "06-invest" / "02-assets"


def block(text: str, tag: str) -> str:
    m = re.search(rf"<!-- {tag}:BEGIN.*?<!-- {tag}:END -->", text, re.S)
    if not m:
        raise SystemExit(f"源页缺 {tag} 区块")
    return m.group(0)


def section(text: str, head: str, nxt: str = "## ") -> str:
    m = re.search(rf"^{re.escape(head)}.*?(?=^{re.escape(nxt)})", text, re.S | re.M)
    if not m:
        raise SystemExit(f"源页缺「{head}」节")
    return m.group(0).rstrip() + "\n"


def main() -> None:
    tpl, target = Path(sys.argv[1]), Path(sys.argv[2])
    src = target.read_text(encoding="utf-8")
    out = tpl.read_text(encoding="utf-8")
    for ph, val in (
        ("{{PACE}}", block(src, "FUNDAMENTAL_PACE")),
        ("{{PEER}}", block(src, "PEER_OPS")),
        ("{{CROSS}}", block(src, "ASSET_CROSSVIEW")),
        ("{{MA}}", section(src, "## 均线与市场阶段")),
        ("{{CHAN}}", section(src, "## 缠论结构")),
    ):
        if ph not in out:
            raise SystemExit(f"模板缺占位符 {ph}")
        out = out.replace(ph, val)
    leftovers = re.findall(r"\{\{[A-Z]+\}\}", out)
    if leftovers:
        raise SystemExit(f"未替换的占位符：{leftovers}")
    target.write_text(out, encoding="utf-8")
    print(f"→ {target}  ({len(out.splitlines())} 行)")


if __name__ == "__main__":
    main()
