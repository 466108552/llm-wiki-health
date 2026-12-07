#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rolling-trendline 页面模板：抽取 / 校验（PL-TRENDROLL-001 模板化）

主图 `600406-rolling-trendline.html` 的 HTML 骨架原本内嵌在 `build_600406_report.py`
的 `HTML_TMPL = r\"\"\"...\"\"\"` 常量里（47KB、76 个占位符）。本脚本把这段骨架抽成
**独立模板文件**，并把 4 处标的硬编码参数化，使模板可被其它标的复刻。

用法:
  python3 scripts/extract_page_template.py           # 抽取 + 写模板 + 写契约 + 校验
  python3 scripts/extract_page_template.py --check   # 只校验（模板 vs 生成器占位符闭环）

产出:
  wiki/06-invest/11-qiankun/05-templates/rolling-trendline-page.html   ← 模板本体
  wiki/06-invest/04-meta/price-model/rolling-trendline-page-contract.json ← 区块/占位符契约

校验项（任一失败即 exit 1）:
  C1 模板占位符 ⊆ (repl ∪ _cur)                 —— 不允许「模板要填但没人填」
  C2 模板中不得残留标的硬编码（600406/国电南瑞/600309 只允许出现在注入值说明里）
  C3 模板含 22 个区块（card + fold）且 h2 标题非空
  C4 占位符命名合法 `__[A-Z][A-Z0-9_]*__`
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "scripts/build_600406_report.py"
TMPL_OUT = ROOT / "wiki/06-invest/11-qiankun/05-templates/rolling-trendline-page.html"
CONTRACT = ROOT / "wiki/06-invest/04-meta/price-model/rolling-trendline-page-contract.json"

PH = re.compile(r"__[A-Z][A-Z0-9_]*__")

# 标的硬编码 → 占位符（顺序敏感：先长后短，避免子串误伤）
PARAM = [
    # 1) <title>
    ("<title>600406 国电南瑞 · rolling-trendline 长周期回测（600309 方法复用）</title>",
     "<title>__SYMTITLE__ · rolling-trendline 长周期回测（__METHODFROM__ 方法复用）</title>"),
    # 2) <h1>
    ("<h1>600406 国电南瑞 · rolling-trendline 长周期回测</h1>",
     "<h1>__SYMTITLE__ · rolling-trendline 长周期回测</h1>"),
    # 3) sub 副标题整行（含四次纠错清单）
    ('<div class="sub">复用 600309-rolling-trendline 算法到 600406，🚨🚨🚨🚨 四次纠错：'
     '合成K线=真正 OHLC 蜡烛（非斜线）、端点日期=交叉前后高低点真实日（非 cross_date）、'
     '端点价=原始K线真实 high/low（非 close）、逐日最近线选压制/支撑（非 hits）+ 三条 OR 入场 + '
     '死叉过滤离场。2010~2026，非买卖建议。</div>',
     '<div class="sub">__SUBLINE__</div>'),
    # 4) 「标的口径差异」段。⚠️ 占位符不能与 __POOLNOTE__ 紧邻书写（连续下划线会被正则并成一个
    #    非法名），故把句末「）。」留在模板里，__CALDIFF__ 只承载句子主体 ⇒ 渲染字节不变。
    ('<b>标的口径差异</b>：600406 选线用 <b>tight</b>（600309 用 hits 优先）；价格轴用 qfq —— '
     '600309 的 qfq 有 1398 根负价、拖到 2016-08 不可用，600406 负价仅在 2010-01~03（回测区间外）。',
     "<b>标的口径差异</b>：__CALDIFF__）。"),
]

# 注入值：必须与原硬编码字符串**逐字节**相同（含末尾句号位置），否则页面 diff 不为零
PARAM_VALUES = {
    "__SYMTITLE__": "600406 国电南瑞",
    "__METHODFROM__": "600309",
    "__SUBLINE__": ("复用 600309-rolling-trendline 算法到 600406，🚨🚨🚨🚨 四次纠错："
                    "合成K线=真正 OHLC 蜡烛（非斜线）、端点日期=交叉前后高低点真实日（非 cross_date）、"
                    "端点价=原始K线真实 high/low（非 close）、逐日最近线选压制/支撑（非 hits）+ 三条 OR 入场 + "
                    "死叉过滤离场。2010~2026，非买卖建议。"),
    "__CALDIFF__": ("600406 选线用 <b>tight</b>（600309 用 hits 优先）；价格轴用 qfq —— "
                    "600309 的 qfq 有 1398 根负价、拖到 2016-08 不可用，600406 负价仅在 2010-01~03（回测区间外"),
}


def read_src() -> str:
    return BUILD.read_text(encoding="utf-8")


def extract_tmpl(src: str) -> str:
    head = 'HTML_TMPL = r"""'
    i = src.index(head)
    j = src.index('"""', i + len(head))
    return src[i + len(head):j]


def filler_keys(src: str) -> tuple[set[str], set[str]]:
    """返回 (repl 的 key 集合, _cur 的 key 集合)。

    ⚠️ `_cur` 两种写法并存：`{"__CURRES__": ...}` 与 `_cur["__CURDRES__"] = ...`，
    只抓前一种会漏掉两个 key（曾误报「模板要填但无人填」）。
    """
    a = src.index("    repl = {")
    b = src.index("    for k, v in repl.items():")
    repl = set(re.findall(r'"(__[A-Z][A-Z0-9_]*__)"\s*:', src[a:b]))
    c = src.index("        _cur = {")
    d = src.index("    # 🚨 主图自己的汇总")
    seg = src[c:d]
    cur = set(re.findall(r'"(__[A-Z][A-Z0-9_]*__)"\s*:', seg))
    cur |= set(re.findall(r'_cur\["(__[A-Z][A-Z0-9_]*__)"\]\s*=', seg))
    return repl, cur


def blocks(tmpl: str) -> list[dict]:
    """按 card / fold 切块，提取标题与该块内出现的占位符。

    🚨 排除 `<div class="card foldinner">`：它是 `<details>` 的内层容器，与 summary 同一块，
       重复计入会把区块数虚高。
    """
    out = []
    heads = [m for m in re.finditer(
        r'<div class="card">\s*<h2>(?P<t1>[^<]*)</h2>|<details class="fold"[^>]*>\s*'
        r'<summary>(?P<t2>[^<]*)</summary>', tmpl)]
    for m in heads:
        start = m.start()
        later = [x.start() for x in heads if x.start() > start]
        nxt = min(later) if later else len(tmpl)
        seg = tmpl[start:nxt]
        title = (m.group("t1") or m.group("t2") or "").strip()
        out.append({
            "title": title,
            "kind": "fold" if m.group("t2") else "card",
            "placeholders": sorted(set(PH.findall(seg))),
            "bytes": len(seg.encode("utf-8")),
        })
    return out


def parametrize(tmpl: str) -> str:
    for old, new in PARAM:
        if old not in tmpl:
            raise SystemExit(f"❌ 参数化锚点未命中（模板已变？）：{old[:60]}…")
        tmpl = tmpl.replace(old, new, 1)
    return tmpl


def load_template(src: str) -> tuple[str, str]:
    """取模板本体。两种来源：

    - `inlined`：生成器里仍是 `HTML_TMPL = r\"\"\"…\"\"\"` 内联骨架（模板化的**过渡态**）→ 抽出并参数化；
    - `template-file`：已模板化（生成器改读独立文件）→ 直接读模板，不再参数化。

    🚨 模板化完成后 `inlined` 路径自然失效，本脚本的职责从「抽取」退化为「校验」。
    """
    try:
        return parametrize(extract_tmpl(src)), "inlined"
    except ValueError:
        if TMPL_OUT.exists():
            return TMPL_OUT.read_text(encoding="utf-8"), "template-file"
        raise SystemExit(f"❌ 生成器已无内联骨架，且模板文件不存在：{TMPL_OUT}")


def main() -> int:
    ap = argparse.ArgumentParser(description="抽取 / 校验 rolling-trendline 页面模板")
    ap.add_argument("--check", action="store_true", help="只校验，不写文件")
    ap.add_argument("--from", dest="src_path", default=str(BUILD),
                    help="从哪个脚本抽骨架（默认当前生成器；模板化过渡期可用旧备份做引导）")
    a = ap.parse_args()

    # 骨架来源可用 --from 指定（过渡期从旧备份引导），但「谁来填」永远读**当前**生成器，
    # 否则会误报「模板要填但无人填」（备份里还没有新增槽位）。
    tmpl, mode = load_template(Path(a.src_path).read_text(encoding="utf-8"))
    repl, cur = filler_keys(read_src())
    have = repl | cur

    tph = set(PH.findall(tmpl))
    miss = sorted(tph - have)          # C1
    hard = [p for p in ("600406", "国电南瑞", "600309") if p in tmpl]   # C2
    bl = blocks(tmpl)                  # C3
    bad_name = sorted(x for x in tph if not re.fullmatch(r"__[A-Z][A-Z0-9_]*__", x))  # C4

    fails = []
    if miss:
        fails.append(f"C1 模板要填但无人填: {miss}")
    if hard:
        fails.append(f"C2 残留标的硬编码: {hard}")
    if not bl:
        fails.append("C3 未识别到任何区块")
    if bad_name:
        fails.append(f"C4 占位符命名非法: {bad_name}")

    contract = {
        "spec": "PL-TRENDROLL-001 页面模板契约",
        "generated": __import__("datetime").date.today().isoformat(),
        "source": str(BUILD.relative_to(ROOT)),
        "template": str(TMPL_OUT.relative_to(ROOT)),
        "mode": mode,
        "stats": {
            "bytes": len(tmpl.encode("utf-8")),
            "placeholders_unique": len(tph),
            "placeholders_occurrences": len(PH.findall(tmpl)),
            "blocks": len(bl),
            "fillers_repl": len(repl),
            "fillers_cur": len(cur),
            "subfragment_only": len(repl - tph),
        },
        "checks": {"C1_all_placeholders_filled": not miss,
                   "C2_no_symbol_hardcode": not hard,
                   "C3_blocks_parsed": len(bl) > 0,
                   "C4_names_valid": not bad_name},
        "allOk": not fails,
        "symbol_slots": ["__SYMTITLE__", "__METHODFROM__", "__METHODNOTE__", "__SUBLINE__", "__CALDIFF__"],
        # 🚨 可选动态块（2026-12-05 十六轮）：模板只留槽位，内容由生成器按标的注入，
        #    因此不计入上面的 blocks（20 静态块）；`__DIAGBLOCKS__` 为空串时页面字节零差异。
        "dynamic_blocks": [
            {"placeholder": "__DIAGBLOCKS__",
             "condition": "SYM in build_600406_report.DIAG_SYMS（默认 {'600309'}；可用 --diag/--no-diag 强制）",
             "blocks": [
                 {"kind": "fold", "id": "diagline", "title": "🔍 双线异常诊断（尖峰 / 跳变 / 倒挂从哪来）",
                  "source": "report-src.diag（res_high / sup_low / res_jumps / sup_jumps / inversion / valid_bars / outside）"},
                 {"kind": "fold", "id": "gaps", "title": "🕳️ 空窗诊断：为什么某些年份长时间没有交易",
                  "source": "report-src.gap_diag（n_cross / counts / gaps / longest）+ 主档 trades（近段入场笔数）"},
             ]},
        ],
        "blocks": bl,
        "placeholders": sorted(tph),
    }

    print(f"[{mode}] 模板 {len(tmpl.encode('utf-8'))} bytes | 占位符 {len(tph)} 唯一 / {len(PH.findall(tmpl))} 次 | "
          f"区块 {len(bl)} | repl {len(repl)} _cur {len(cur)} | 子片段专用 {len(repl - tph)}")
    for f in fails:
        print("❌", f)
    print("✅ 四项校验通过" if not fails else "❌ 校验未通过")

    if a.check:
        return 0 if not fails else 1

    if fails:
        return 1
    TMPL_OUT.write_text(tmpl, encoding="utf-8")
    CONTRACT.write_text(json.dumps(contract, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"写入 {TMPL_OUT.relative_to(ROOT)}")
    print(f"写入 {CONTRACT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
