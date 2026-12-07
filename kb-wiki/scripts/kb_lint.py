#!/usr/bin/env python3
"""知识库健康检查（唯一入口，健康域 + 投资域通用）。

检查项：
  MISSING_FRONTMATTER   缺少 frontmatter
  MISSING_FIELD         frontmatter 缺必填字段
  FRONTMATTER_YAML      frontmatter 存在裸 `-` 值（YAML 合法性，会被解析成序列起始符）
  BROKEN_LINK           wikilink 指向不存在的页面
  ORPHAN                无任何入链的页面
  UNREGISTERED_TAG      使用了未注册标签
  MISSING_SOURCE        记录页缺 source
  MISSING_UNIT_OR_RANGE 化验/体检记录页缺「单位」或「参考区间」列
  MISSING_TIME_POINT    投资记录页缺「数据时点」列（R3）
  FORBIDDEN_PHRASE      出现处方性措辞（建议停药等）
  SENSITIVE_ID          出现疑似身份证/完整手机号
  STALE                 超过阈值天数未更新
  MISSING_INDEX         目录下缺 _index.md

用法：
  python3 scripts/kb_lint.py               # 文本报告
  python3 scripts/kb_lint.py --json        # 机器可读
  python3 scripts/kb_lint.py --check broken-link,orphan
  python3 scripts/kb_lint.py --exit-code   # 有问题时返回 1
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
WIKI_ROOT = KB_ROOT / "wiki"
# 双域通用：健康域 templates/imports + 投资域 09-templates/05-resources（原始资料只读区）
TEMPLATE_DIRS = {p for p in WIKI_ROOT.rglob("templates") if p.is_dir()}
TEMPLATE_DIRS |= {p for p in WIKI_ROOT.rglob("09-templates") if p.is_dir()}
IMPORT_DIRS = {p for p in WIKI_ROOT.rglob("imports") if p.is_dir()}
INVEST_ROOT = WIKI_ROOT / "06-invest"
if INVEST_ROOT.exists():
    IMPORT_DIRS |= {INVEST_ROOT / "05-resources"}  # 投资域原始资料全区只读
# 标签注册表：健康域 kb-tags-guide.md + 投资域 tag-registry.md
TAG_GUIDES = sorted(WIKI_ROOT.rglob("kb-tags-guide.md")) + sorted(WIKI_ROOT.rglob("tag-registry.md"))


def in_dirs(path: Path, dirs: set[Path]) -> bool:
    return any(d in path.parents or d == path for d in dirs)


def is_skeleton(page: "Page") -> bool:
    """骨架/待投喂页：豁免断链与孤立检查，但仍校验 frontmatter 与标签。"""
    return "state:skeleton" in page.tags

REQUIRED_FIELDS = ["title", "tags", "created", "updated", "status", "type"]
RECORD_TYPES = {"lab-record", "exam-record", "medication", "visit-record"}
INVEST_RECORD_TYPES = {"position", "transaction"}
FORBIDDEN_PHRASES = ["建议停药", "建议加量", "建议换药", "每天服用", "自行用药", "你患有"]
SENSITIVE_PATTERNS = [
    (r"(?<!\d)\d{17}[\dXx](?!\d)", "疑似身份证号"),
    (r"(?<!\d)1[3-9]\d{9}(?!\d)", "疑似完整手机号"),
    (r"(?<!\d)\d{16,19}(?!\d)", "疑似银行卡号"),
]
LINK_RE = re.compile(r"!?\[\[([^\]\|#]+)(?:#[^\]\|]*)?(?:\|[^\]]*)?\]\]")
FORBIDDEN_EXEMPT = ("❌", "禁区", "禁止出现", "禁止输出", "forbidden_phrases")
BUILTIN_TAGS = {"entity", "overview", "comparison", "guide", "knowledge-base", "documentation"}


@dataclass
class Page:
    path: Path
    rel: str
    fm: dict
    body: str
    tags: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    fm_raw: str = ""


def parse_frontmatter(text: str) -> tuple[dict, str, str]:
    if not text.startswith("---"):
        return {}, text, ""
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text, ""
    raw = text[3:end].strip("\n")
    body = text[end + 4 :]
    fm: dict = {}
    current_key = None
    for line in raw.splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        if re.match(r"^\s+-\s+", line) and current_key:
            fm.setdefault(current_key, [])
            if isinstance(fm[current_key], list):
                fm[current_key].append(line.split("-", 1)[1].strip().strip("\"'"))
            continue
        m = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$", line)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        current_key = key
        if val.startswith("[") and val.endswith("]"):
            items = [v.strip().strip("\"'") for v in val[1:-1].split(",") if v.strip()]
            fm[key] = items
        elif val == "":
            fm[key] = []
        else:
            fm[key] = val.strip("\"'")
    return fm, body, raw


def norm_tags(value) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        return [v.strip() for v in re.split(r"[,\s]+", value) if v.strip()]
    return []


def load_pages() -> list[Page]:
    pages = []
    for md in sorted(WIKI_ROOT.rglob("*.md")):
        if in_dirs(md, TEMPLATE_DIRS) or in_dirs(md, IMPORT_DIRS):
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        fm, body, raw = parse_frontmatter(text)
        rel = md.relative_to(KB_ROOT).as_posix()
        links = [m.group(1).strip().rstrip("\\").strip() for m in LINK_RE.finditer(text)]
        pages.append(Page(md, rel, fm, body, norm_tags(fm.get("tags", [])), links, raw))
    return pages


def load_root_links() -> list[str]:
    """库根 md（index.md / AGENTS.md / schema.md）里的链接，参与入链统计。"""
    links: list[str] = []
    for f in KB_ROOT.glob("*.md"):
        links += [m.group(1).strip().rstrip("\\").strip() for m in LINK_RE.finditer(
            f.read_text(encoding="utf-8", errors="ignore"))]
    return links


def load_registered_tags() -> set[str]:
    """合并所有域的标签注册表（健康域 + 投资域 + 未来新增域）。"""
    found: set[str] = set()
    for guide in TAG_GUIDES:
        text = guide.read_text(encoding="utf-8", errors="ignore")
        found |= set(re.findall(r"`([a-z]+:[a-z0-9\-]+)`", text))
    return found | BUILTIN_TAGS


def build_link_index(pages: list[Page]) -> set[str]:
    """可被链接解析的目标集合（库根相对路径，含 _index 与扩展名变体）。"""
    targets = set()
    for p in pages:
        rel = p.rel
        targets.add(rel)
        targets.add(rel[:-3] if rel.endswith(".md") else rel)
        targets.add(p.path.stem)
    for d in WIKI_ROOT.rglob("*"):
        if d.is_dir():
            rel = (d / "_index.md").relative_to(KB_ROOT).as_posix()
            targets.add(rel)
            targets.add(rel[:-3])
            targets.add(rel[:-len("_index.md")])
            targets.add(rel[:-len("_index.md")] + "_index")
    for f in KB_ROOT.glob("*.md"):
        targets.add(f.name)
        targets.add(f.stem)
    # 模板页虽不参与 lint 正文检查，但仍是可链接目标（如 06-invest/09-templates/theme）
    for d in TEMPLATE_DIRS:
        for md in d.rglob("*.md"):
            rel = md.relative_to(KB_ROOT).as_posix()
            targets.add(rel)
            targets.add(rel[:-3])
            targets.add(md.stem)
    # 非 md 资源（PDF / 图片 / 附件）：AGENTS §4.8 要求记录页链接 imports/ 原件，
    # 只索引 md 会把合法的原件链接误判为 BROKEN_LINK。
    # 链接通常写「不带扩展名」的路径（Obsidian 会自动解析），因此同时登记去扩展名变体。
    for f in KB_ROOT.rglob("*"):
        if not f.is_file() or f.suffix.lower() == ".md":
            continue
        if any(part.startswith(".") for part in f.relative_to(KB_ROOT).parts):
            continue  # 跳过 .git / .obsidian / .workbuddy 等
        rel = f.relative_to(KB_ROOT).as_posix()
        targets.add(rel)
        targets.add(f.stem)
        if f.suffix:
            targets.add(rel[: -len(f.suffix)])
    return targets


def resolve(link: str, targets: set[str]) -> bool:
    link = link.strip().strip("/")
    link = link.removesuffix(".md")
    candidates = {link, link + ".md", link + "/_index", link.rstrip("/") + "/_index"}
    if link.endswith("_index"):
        candidates.add(link + ".md")
    return bool(candidates & targets)


def check(pages: list[Page], only: set[str] | None) -> list[dict]:
    issues: list[dict] = []
    registered = load_registered_tags()
    targets = build_link_index(pages)
    inbound: dict[str, int] = {p.rel: 0 for p in pages}

    def add(rule: str, page: Page | None, detail: str, severity: str = "warn") -> None:
        if only and rule.lower().replace("_", "-") not in only:
            return
        issues.append({
            "rule": rule,
            "severity": severity,
            "page": page.rel if page else "-",
            "detail": detail,
        })

    for p in pages:
        if not p.fm:
            add("MISSING_FRONTMATTER", p, "文件无 frontmatter", "error")
            continue
        for f in REQUIRED_FIELDS:
            if not p.fm.get(f):
                add("MISSING_FIELD", p, f"缺字段 {f}", "error")

        # 裸 `-` 当空值写（acct: -）：手写 parser 放得过，但严格 YAML 解析器会报
        # 「sequence entries are not allowed here」，Dataview / pandoc / pyyaml 全读不了。
        # 合法写法是 acct: "-"。
        bare = [ln.split(":", 1)[0] for ln in p.fm_raw.splitlines()
                if re.fullmatch(r"[A-Za-z_][\w-]*\s*:\s*-", ln.strip())]
        if bare:
            add("FRONTMATTER_YAML", p,
                f"字段 {', '.join(bare)} 用了裸 `-`（非法 YAML，应写成 \"-\"）", "error")

        if p.fm.get("type") in RECORD_TYPES and not p.fm.get("source"):
            add("MISSING_SOURCE", p, "记录页缺 source（指向 imports 原件）", "error")

        if p.fm.get("type") in {"lab-record", "exam-record"}:
            if "单位" not in p.body or "参考区间" not in p.body:
                add("MISSING_UNIT_OR_RANGE", p, "记录页缺「单位」或「参考区间」列", "error")

        if p.fm.get("type") in INVEST_RECORD_TYPES:
            if "数据时点" not in p.body:
                add("MISSING_TIME_POINT", p, "投资记录页缺「数据时点」列（R3）", "error")

        for tag in p.tags:
            # year:YYYY（AGENTS §4.5）与 code:六位股票代码（PL-DAILY-001 统一模板）
            # 是生成型维度，按模式放行，无需逐个登记年份/代码
            if tag in registered or re.fullmatch(r"year:\d{4}", tag) or re.fullmatch(r"code:\d{6}", tag):
                continue
            add("UNREGISTERED_TAG", p, f"未注册标签 {tag}", "warn")

        for link in p.links:
            if not resolve(link, targets):
                # 骨架页的外链可指向尚未创建的待投喂页面，不报断链
                if not is_skeleton(p):
                    add("BROKEN_LINK", p, f"断链 [[{link}]]", "error")
            else:
                key = link.strip("/").removesuffix(".md")
                for cand in (key + ".md", key, key + "/_index.md"):
                    if cand in inbound and cand != p.rel:
                        inbound[cand] += 1

        for phrase in FORBIDDEN_PHRASES:
            hit_lines = [
                ln for ln in p.body.splitlines()
                if phrase in ln and not any(k in ln for k in FORBIDDEN_EXEMPT)
            ]
            if hit_lines:
                add("FORBIDDEN_PHRASE", p, f"出现处方性措辞「{phrase}」", "error")

        # 敏感 ID 检查前先剔除 URL：政府文档 ID / 订单号 / 文章 ID 常为 16–19 位数字，非个人敏感信息。
        # 除了带 scheme 的 URL，还要剔除**裸域名**（`m.toutiao.com/article/7704636883518751266`
        # 里的 19 位文章 ID 会被判成银行卡号）——否则来源登记表每贴一条资讯链接就误报一次。
        body_no_url = re.sub(r"https?://[^\s)\]>]+", "", p.body)
        body_no_url = re.sub(
            r"(?:[\w-]+\.)+(?:com|cn|org|net|gov|edu|io|hk|co|ai|top|info)(?:/[^\s)\]>]*)?",
            "", body_no_url)
        for pattern, label in SENSITIVE_PATTERNS:
            if re.search(pattern, body_no_url):
                add("SENSITIVE_ID", p, label, "error")

        upd = str(p.fm.get("updated") or p.fm.get("created") or "")
        try:
            if upd and (date.today() - datetime.strptime(upd, "%Y-%m-%d").date()).days > 180:
                add("STALE", p, f"最后更新 {upd}，超过 180 天", "info")
        except ValueError:
            add("MISSING_FIELD", p, f"updated 日期格式异常：{upd}", "warn")

    # 库根文档（index.md / AGENTS.md / schema.md）提供的入链也算
    for l in load_root_links():
        key = l.strip("/").removesuffix(".md")
        for cand in (key + ".md", key):
            if cand in inbound:
                inbound[cand] += 1

    # 所有域的 relationships.md 都是枢纽页，豁免 ORPHAN
    RELATIONSHUBS = {g.parent / "relationships.md" for g in TAG_GUIDES}
    for p in pages:
        if p.rel.endswith("_index.md") or p.path in RELATIONSHUBS or is_skeleton(p):
            continue
        if inbound.get(p.rel, 0) == 0:
            add("ORPHAN", p, "无入链（孤立页）", "warn")

    # 投资域用 04-meta/index.jsonl + 00-dashboard.md 做索引，不要求每个目录铺 _index.md
    for d in sorted(WIKI_ROOT.rglob("*")):
        if not d.is_dir() or in_dirs(d, IMPORT_DIRS):
            continue
        if INVEST_ROOT and (d == INVEST_ROOT or INVEST_ROOT in d.parents):
            continue
        if not (d / "_index.md").exists():
            add("MISSING_INDEX", None, f"目录缺 _index.md：{d.relative_to(KB_ROOT).as_posix()}", "warn")

    return issues


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", default="")
    ap.add_argument("--exit-code", action="store_true")
    args = ap.parse_args()

    only = {c.strip().lower() for c in args.check.split(",") if c.strip()} or None
    pages = load_pages()
    issues = check(pages, only)

    if args.json:
        print(json.dumps({"pages": len(pages), "issues": issues}, ensure_ascii=False, indent=2))
    else:
        groups: dict[str, list[dict]] = {}
        for i in issues:
            groups.setdefault(i["rule"], []).append(i)
        print(f"📊 知识库健康检查（健康 + 投资）— 页面 {len(pages)} 个，问题 {len(issues)} 项\n")
        if not groups:
            print("✅ 全部通过")
        for rule, items in sorted(groups.items()):
            print(f"▸ {rule}（{len(items)}）")
            for i in items[:30]:
                print(f"   [{i['severity']}] {i['page']} — {i['detail']}")
            if len(items) > 30:
                print(f"   … 另有 {len(items) - 30} 条")
            print()
        errs = sum(1 for i in issues if i["severity"] == "error")
        print(f"结论：error {errs} / warn {sum(1 for i in issues if i['severity'] == 'warn')} "
              f"/ info {sum(1 for i in issues if i['severity'] == 'info')}")

    if args.exit_code and any(i["severity"] == "error" for i in issues):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
