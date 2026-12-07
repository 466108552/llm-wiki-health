#!/usr/bin/env python3
"""每日增量刷新编排器 —— 让「资料库该更新的范围」从口头约定变成可执行清单。

为什么要有这个脚本
    此前更新一次资料库是：翻版本日志 → 想哪几个脚本 → 挨个敲 → 忘了季报窗口该补
    inventory → 三周后发现某只标的的行情还停在 10 月。没有一处写着「范围」，也就
    没有一处能回答「昨天到底刷了什么、哪项没刷成功」。
    本脚本把范围收进 `config/refresh-scope.yaml`（唯一事实源），按频率/门禁/依赖排程，
    并把状态渲染回总页 `wiki/06-invest/04-meta/refresh-scope.md`。

分工
    配置 = 范围（更新什么、多久一次、靠谁、落哪）
    脚本 = 调度（今天该跑哪些、按什么顺序、失败怎么算）
    总页 = 人看的账（范围总表 + 每项最近成功时间 + 数据时点 + 跑批记录）
    三者只有一处会变：改范围改配置，跑刷新改 cron/launchd，看状态看总页。

四个设计取舍
    1. 交易日门禁用「沪深300 最新日K == 今天」判定，不内置节假日表 —— 节假日表每年
       要维护、调休还得改，而指数自己知道哪天开市。取不到则退化为工作日判断并记 note。
    2. 公告/预期门禁是 none：周末和节假日公告照发，把 events 绑在交易日上会漏消息。
    3. 依赖失败 → 下游标 blocked 而不是硬跑。拿半成品算出来的阶段判定比没有更危险。
    4. 页面回填默认不跑：每日刷 md 会产生大量无意义 diff，数据层刷新与页面回填分开。

用法
    python3 scripts/daily_refresh.py --dry-run          # 只看今天会跑什么、为什么跳过
    python3 scripts/daily_refresh.py                    # 正式跑（数据层 + 索引/体检）
    python3 scripts/daily_refresh.py --only quotes,ma   # 只跑指定项（忽略频率，仍守交易日门禁）
    python3 scripts/daily_refresh.py --with-pages       # 顺带回填标的面页区块
    python3 scripts/daily_refresh.py --fast             # 跳过 slow 步骤（institution 等）
    python3 scripts/daily_refresh.py --list             # 打印范围总表，不执行

产物
    04-meta/refresh-state.json    每项最近一次结果（脚本自己读，用于频率判断）
    04-meta/refresh-log.csv       追加式流水（谁在什么时候跑了哪项、退出码、耗时）
    04-meta/refresh-scope.md      总页状态区块（AUTO:REFRESH 标记区内自动重写）
    log/daily-refresh-YYYY-MM-DD.log   本次运行的完整控制台输出
"""
from __future__ import annotations

import argparse
import atexit
import csv
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

KB = Path(__file__).resolve().parent.parent          # kb-wiki/
SCRIPTS = KB / "scripts"
INV = KB / "wiki" / "06-invest"
META = INV / "04-meta"
ASSETS = INV / "02-assets"
CFG_PATH = KB / "config" / "refresh-scope.yaml"
LIST_DIR = KB / "config" / "asset-lists"        # 用户给的「来源清单」，只登记不建页
STATE_PATH = META / "refresh-state.json"
LOG_CSV = META / "refresh-log.csv"
PAGE = META / "refresh-scope.md"
LOGDIR = KB / "log"

CST = timezone(timedelta(hours=8))
HIST = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

MARK_BEGIN = "<!-- AUTO:REFRESH:START -->"
MARK_END = "<!-- AUTO:REFRESH:END -->"

GROUP_CN = {"data": "数据层", "page": "页面回填", "meta": "索引/体检"}
STATUS_CN = {"ok": "✅", "fail": "❌", "skip": "⏸", "blocked": "⛔", "running": "⏳"}

_logfile = None


# ---------------------------------------------------------------- 基础设施
def now() -> datetime:
    return datetime.now(CST)


def emit(msg: str = "") -> None:
    print(msg, flush=True)
    if _logfile is not None:
        _logfile.write(msg + "\n")
        _logfile.flush()


def read_json(p: Path, default):
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=CST)


def acquire_lock() -> None:
    """防重叠：定时任务排两档，前一档跑超时会被后一档撞上，两批同时写 CSV 会互相冲掉行。
    PID 已死的锁视为陈旧锁直接接管（沙盒里被 kill 的情况很常见）。"""
    LOGDIR.mkdir(parents=True, exist_ok=True)
    lock = LOGDIR / ".refresh.lock"
    for _ in range(2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            atexit.register(lambda: lock.unlink(missing_ok=True))
            return
        except FileExistsError:
            try:
                pid = int(lock.read_text().strip() or 0)
            except Exception:                                 # noqa: BLE001
                pid = 0
            alive = False
            if pid:
                try:
                    os.kill(pid, 0)
                    alive = True
                except OSError:
                    alive = False
            if alive:
                sys.exit(f"另一次刷新正在运行（pid={pid}）。若确认已死：rm {lock}")
            lock.unlink(missing_ok=True)
    sys.exit(f"取不到运行锁：{lock}")


# ---------------------------------------------------------------- 交易日
def market_state() -> dict:
    """今天到底开不开市 —— 用指数自己的 K 线回答，不维护节假日表。"""
    today = now().date()
    latest, note = None, ""
    try:
        # end 不能省：不带 end 时该接口返回 data=null（静默空，不报错），
        # 与 build_market_stage.fetch_index_daily 保持同一组参数。
        qs = urllib.parse.urlencode({
            "secid": "1.000300", "klt": "101", "fqt": "1",
            "end": "20500101", "lmt": "5",
            "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f53",
        })
        req = urllib.request.Request(f"{HIST}?{qs}", headers={
            "User-Agent": UA, "Referer": "https://quote.eastmoney.com/"})
        with urllib.request.urlopen(req, timeout=10) as r:
            j = json.loads(r.read().decode("utf-8"))
        kl = ((j.get("data") or {}) or {}).get("klines") or []
        if kl:
            latest = kl[-1].split(",")[0]
    except Exception as e:                                   # noqa: BLE001
        note = f"指数接口不可用（{type(e).__name__}），退化为工作日判断"

    if latest:
        is_td = latest == today.isoformat()
        if not is_td:
            note = "周末" if today.weekday() >= 5 else f"今日尚无新 K 线（最新交易日 {latest}）"
    else:
        is_td = today.weekday() < 5
        note = note or ("周末" if today.weekday() >= 5 else "工作日推断")
    return {"is_trading_day": is_td, "latest_trade_date": latest, "note": note}


# ---------------------------------------------------------------- 范围加载
def load_scope() -> dict:
    if not CFG_PATH.exists():
        sys.exit(f"缺范围配置：{CFG_PATH}")
    cfg = yaml.safe_load(CFG_PATH.read_text(encoding="utf-8"))
    items = cfg.get("items") or []
    if not items:
        sys.exit("refresh-scope.yaml 里没有任何 item")
    ids = [it["id"] for it in items]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        sys.exit(f"item id 重复：{sorted(dup)}")
    for it in items:
        for n in it.get("needs") or []:
            if n not in ids:
                sys.exit(f"{it['id']} 依赖不存在的 item：{n}")
    return cfg


def topo(items: list[dict]) -> list[dict]:
    """按 needs 拓扑排序；同层保持配置里的书写顺序（可读性优先）。"""
    by_id = {it["id"]: it for it in items}
    done: set[str] = set()
    out: list[dict] = []
    pending = list(items)
    while pending:
        progressed = False
        for it in list(pending):
            if all(n in done for n in it.get("needs") or []):
                out.append(it)
                done.add(it["id"])
                pending.remove(it)
                progressed = True
        if not progressed:            # 理论不可达（循环依赖），兜底按原序跑完
            out.extend(pending)
            break
    return out


def load_codes(cfg: dict, args, item: dict) -> list[str]:
    if args.codes:
        return list(dict.fromkeys(c.zfill(6) for c in args.codes))
    if item.get("scope") == "fixed":
        return list(item.get("codes") or [])
    uni = META / "universe" / "universe.csv"
    if not uni.exists():
        sys.exit("缺 04-meta/universe/universe.csv，先跑 build_universe.py")
    with uni.open(encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r.get("non_a") == "False"]
    tier = args.tier or (cfg.get("defaults") or {}).get("tier") or "T1"
    want = {t.strip().upper() for t in tier.split(",")}
    # scope 三种语义，必须写进配置（旧版靠「实收数 > T1 数就打印足量」暗示，池子一扩就静默失真）：
    #   all_a —— **全部 A 股**（行情/估值/均线/三大报表：T2 也要有基础盘面）
    #   page  —— **已建页的标的**（页上展示的派生数据，页在就要刷；否则 T2 页停在建页那天）
    #   其它  —— 按 tier 取（默认只跑 T1）
    scope = item.get("scope")
    all_a = scope == "all_a"
    page_set = set(_page_codes()) if scope == "page" else set()
    codes = []
    for r in rows:
        take = all_a or r["tier"] in want or (scope == "page" and r["code"] in page_set)
        if take and r["code"] not in codes:
            codes.append(r["code"])
    if args.max_codes:
        codes = codes[: args.max_codes]
    return codes


def resolve_page(code: str) -> Path | None:
    cands = sorted(ASSETS.glob(f"{code}-*.md"))
    return cands[0] if cands else None


# ---------------------------------------------------------------- 到期判断
def due(item: dict, st: dict, ctx: dict, args) -> tuple[bool, str]:
    """是否该跑。顺序：--force > 频率/下限 > 门禁。

    `--only` 只是「忽略频率」（人工点名要补的项），**不豁免交易日门禁** ——
    非交易日硬跑行情会拿到昨天的 K 线，然后 ma/chan/stage 全按昨天算，
    账面上「刚刷新过」，实际上什么都没更新。要越过门禁请显式 --force。
    """
    if args.force:
        return True, "--force"
    explicit = bool(args.only) or bool(getattr(args, "all", False))

    t = now()
    last = parse_dt(st.get("last_ok"))
    hours = (t - last).total_seconds() / 3600 if last else 1e9

    if not explicit:
        floor = float(item.get("min_hours") or 0)
        if last and hours < floor:
            return False, f"距上次成功 {hours:.1f}h < {floor:g}h"

        cad = item.get("cadence", "daily")
        if cad == "weekly":
            if last and (t - last) < timedelta(days=6):
                return False, f"距上次成功 {(t - last).days} 天 < 6 天"
        elif cad == "quarterly":
            min_days = float(item.get("min_days") or 7)
            if last and (t - last) < timedelta(days=min_days):
                return False, f"距上次成功 {(t - last).days} 天 < {min_days:g} 天"
            months = (ctx["cfg"].get("defaults") or {}).get("season_months") or [1, 4, 7, 8, 10]
            if t.month not in months:
                return False, f"非季报月（{t.month} 月，窗口 {months}）"

    if item.get("gate") == "trading_day" and not ctx["market"]["is_trading_day"]:
        return False, f"非交易日（{ctx['market']['note']}）"
    if explicit:
        return True, "显式指定"
    cad = item.get("cadence", "daily")
    if cad == "weekly":
        return True, "每周"
    if cad == "quarterly":
        return True, "季报窗口"
    return True, ("交易日" if item.get("gate") == "trading_day" else "每日")


# ---------------------------------------------------------------- 命令拼装
def commands_for(item: dict, codes: list[str]) -> list[tuple[str, list[str]]]:
    """返回 [(标签, argv), ...]。batch/global 一条，per_code 每代码一条。"""
    script = SCRIPTS / item["script"]
    if not script.exists():
        return [("缺脚本", [])]
    base = [sys.executable, str(script)]
    kind = item.get("kind", "batch")
    extra = list(item.get("args") or [])

    def render(code: str | None) -> list[str] | None:
        out = []
        for a in extra:
            if "{page}" in a:
                page = resolve_page(code or "")
                if page is None:
                    return None
                out.append(a.replace("{page}", str(page)))
            else:
                out.append(a.replace("{code}", code or ""))
        return out

    if kind == "global":
        ex = render(None)
        if ex is None:
            return []
        return [(item["id"], base + ex)]

    if kind == "batch":
        ex = render(None)
        if ex is None or not codes:
            return []
        return [(f"{item['id']}×{len(codes)}", base + codes + ex)]

    cmds = []
    for c in codes:
        ex = render(c)
        if ex is None:
            continue                      # 无对应页面 → 跳过该代码
        cmds.append((f"{item['id']} {c}", base + [c] + ex))
    return cmds


def run_cmd(argv: list[str], timeout: int) -> tuple[int, str, float]:
    t0 = time.time()
    try:
        p = subprocess.run(argv, capture_output=True, text=True,
                           timeout=timeout, cwd=str(KB))
        lines = (p.stdout or "").strip().splitlines()
        tail = lines[-1][:180] if lines else ""
        if p.returncode != 0:
            err = (p.stderr or "").strip().splitlines()
            tail = f"ERR {(err[-1] if err else '')[:170]}"
        return p.returncode, tail, round(time.time() - t0, 1)
    except subprocess.TimeoutExpired:
        return 124, f"TIMEOUT {timeout}s", round(time.time() - t0, 1)
    except Exception as e:                                    # noqa: BLE001
        return 1, f"EXC {type(e).__name__}: {e}"[:180], round(time.time() - t0, 1)


# ---------------------------------------------------------------- 产物时点
def output_globs(item: dict) -> list[str]:
    """把 outputs 拆成若干 glob。

    yaml 里多产物历来是 `a.md, b/*.json` 这种写法，但旧实现把整串直接丢给
    glob —— 带逗号的 pattern 匹配不到任何文件，于是「产物时点」列恒为 —、
    陈旧告警永远不触发（不是数据新，是根本没在看）。这里按逗号/加号/顿号拆，
    只留像路径的片段，避免把 note 式散文（如「85 页 AUTO:QKDIM 区」）当 glob。
    """
    pat = (item.get("outputs") or "").strip()
    if not pat:
        return []
    out: list[str] = []
    for seg in re.split(r"[,，、+＋]|\s\+\s", pat):
        seg = seg.strip()
        if not seg:
            continue
        looks_like_path = ("*" in seg or "/" in seg
                           or re.search(r"\.(md|json|csv|yaml|ya?ml)$", seg))
        if looks_like_path:
            out.append(seg)
    return out


def outputs_info(item: dict) -> tuple[str, int, datetime | None]:
    globs = output_globs(item)
    if not globs:
        return "—", 0, None
    seen: dict[str, Path] = {}
    for g in globs:
        for p in KB.glob(g):
            seen[str(p)] = p
    files = list(seen.values())
    if not files:
        return "—", 0, None
    newest = max(files, key=lambda p: p.stat().st_mtime)
    mt = datetime.fromtimestamp(newest.stat().st_mtime, CST)
    return mt.strftime("%Y-%m-%d %H:%M"), len(files), mt


SCOPE_CN = {"all_a": "全 A 股", "page": "已建页", "tier": "T1", "fixed": "指定", None: "—"}


def scope_label(it: dict) -> str:
    """取数范围一列 —— 让「这只票到底会不会被刷到」一眼可见，不用去翻 yaml。"""
    return SCOPE_CN.get(it.get("scope"), str(it.get("scope") or "—"))


def freq_label(item: dict, cfg: dict) -> str:
    cad = item.get("cadence", "daily")
    if cad == "weekly":
        base = "每周"
    elif cad == "quarterly":
        months = (cfg.get("defaults") or {}).get("season_months") or []
        base = f"季报月（{'/'.join(str(m) for m in months)}）"
    else:
        base = "每日·交易日" if item.get("gate") == "trading_day" else "每日·含假日"
    # 页面组里 run:always 的项是每日默认跑的，表上要能区分，否则读者会以为
    # 它和同组其它项一样只在 --with-pages 时更新
    if item.get("run") == "always" and item.get("group") == "page":
        base += "｜默认跑"
    return base


# ---------------------------------------------------------------- 覆盖度自检
# 明确「不需要调度」的脚本及理由。新增脚本若既不在此表、也不在 yaml 里，
# 就会被 --coverage 判为 **无入口**，这是发现「数据一直没采」的唯一可靠办法。
MANUAL_ONLY = {
    "kb_search.py": "检索工具，不产数据",
    "lib_sec.py": "公共库，不可独立执行",
    "daily_refresh.py": "本调度器自身",
    "run_asset_pipeline.py": "兼容入口：读同一份 refresh-scope.yaml，不重复计",
    "compose_asset_page.py": "建页工具：模板+占位符合成，新建标的时手动跑",
    "build_asset_pages.py": "骨架生成：--force 会冲掉人工正文，禁止自动跑",
    "build_universe.py": "池子定义：赛道分组手工维护，自动跑会覆盖手改",
    # 一次性补数工具：字段映射修好/接口扩容后全池重抓一遍，跑完即弃，不该进定时任务
    "refetch_daily.py": "一次性补数：字段映射修复后全池重抓 daily.csv",
    "refetch_m5.py": "一次性补数：只补 m5（扩到 1488 根）不动其他周期",
    "backfill_quotes_gap.py": "应急补数：东财 push2his 不可达时用新浪+腾讯 qt 补最新日K，人工仅在故障时跑",
    "build_weekly_direction.py": "单码周线工具：批量入口是 build_weekly_direction_batch.py（已入调度）",
    "collect_global_index_quotes.py": "全球指数 MCP 收割器：由周线 automation 调 MCP 后用 collect_global_index_1000 收割",
    "harvest_sector_week_600.py": "板块周K收割器：由周线 automation 落 /tmp/sw_harvest 后经 update_sector_weekly collect 调用",
    "build_sector_weekly_direction_batch.py": "板块周线批量：由 update_sector_weekly build 调用，不单独调度",
    "update_sector_weekly.py": "板块周线日更：由【投资库·周线日更】automation 调 MCP 后执行（脚本不自主调 MCP）",
    "update_global_index_weekly.py": "全球指数周线日更：由【投资库·周线日更】automation 调 MCP 后执行",
    "collect_global_index_1000.py": "全球指数周K收割器：由周线 automation 经 update_global_index_weekly collect 调用",
    "build_global_index_direction.py": "全球指数周线批量：由 update_global_index_weekly build 调用，不单独调度",
    "collect_global_index_500.py": "全球指数周K一次性补历史，已被 collect_global_index_1000 取代",
    "analyze_stock_style.py": "风格判定只读分析：产出 stock-style-map 清单，随季度人工复查重跑",
    "tag_stock_style.py": "风格标签幂等写入：人工在判定口径调整后跑，不进日常调度",
    "analyze_financial_health.py": "财务四维诊断只读分析：产出 financial-health-map 清单，随季报人工复查重跑",
    "tag_financial_health.py": "财务标签幂等写入：人工在判定口径调整后跑，不进日常调度",
}


def _t1_codes() -> list[str]:
    uni = META / "universe" / "universe.csv"
    if not uni.exists():
        return []
    with uni.open(encoding="utf-8-sig") as f:
        out = []
        for r in csv.DictReader(f):
            if r.get("non_a") == "False" and r.get("tier") == "T1" and r["code"] not in out:
                out.append(r["code"])
        return out


def _page_codes() -> list[str]:
    """**已建标的页**的 A 股代码（按 02-assets/*.md 文件名取，不看 universe 的 tier）。

    为什么需要这个口径：页一旦建成，页上的股东户数/资本行为/十年序列就要持续刷新，
    而它们原先只按 tier=T1 取码 —— T2 的页会永远停在建页那天，且不报错。
    """
    out: list[str] = []
    for p in sorted(ASSETS.glob("*.md")):
        if p.name.startswith("_"):
            continue
        code = p.name.split("-")[0]
        if len(code) == 6 and code.isdigit() and code not in out:
            out.append(code)
    return out


def _a_codes() -> list[str]:
    """全部 A 股代码（不含港股/美股）。scope: all_a 的表用它当分母。"""
    uni = META / "universe" / "universe.csv"
    if not uni.exists():
        return []
    with uni.open(encoding="utf-8-sig") as f:
        out = []
        for r in csv.DictReader(f):
            if r.get("non_a") == "False" and r["code"] not in out:
                out.append(r["code"])
        return out


def coverage_report(cfg: dict) -> int:
    """回答一个问题：**现在有没有哪个数据源，写好了脚本却从来没被调度过。**

    三张表
      1. 脚本入口覆盖：scripts/*.py 逐个对照 refresh-scope.yaml
      2. 合并单表覆盖：outputs 是单个 csv 的项（非逐代码文件），实际收了多少只
      3. 覆盖率缺口：T1 应覆盖 vs 实收，差集点名

    退出码：有「无入口脚本」或「单表覆盖不足 T1 一半」时返回 1，可挂到 CI/定时任务上。
    """
    items = cfg.get("items") or []
    wired = {it["script"] for it in items}
    # scope 反查表：下面「覆盖不足」提示要按项自己的口径算分母，
    # 之前直接引用了不存在的 scope_of → 只要真出现覆盖不足就 NameError（自己把自己的报警搞崩）。
    scope_of = {it["id"]: (it.get("scope") or "tier") for it in items}
    t1 = _t1_codes()
    a_all = _a_codes()
    page_codes = _page_codes()

    print("=" * 78)
    print(f"資料库覆盖度自检 · {now().strftime('%Y-%m-%d %H:%M')} · "
          f"scope {len(items)} 项 / T1 {len(t1)} 只 / A 股 {len(a_all)} 只")
    print("=" * 78)

    # ---- 1. 脚本入口覆盖 ----
    all_scripts = sorted(p.name for p in SCRIPTS.glob("*.py"))
    no_entry, manual = [], []
    for s in all_scripts:
        if s in wired:
            continue
        (manual if s in MANUAL_ONLY else no_entry).append(s)

    print(f"\n[1] 脚本入口覆盖：{len(all_scripts)} 个脚本 → "
          f"已入调度 {len(wired & set(all_scripts))} 个")
    if no_entry:
        print("    ❌ 无任何调度入口（数据可能一直没采）：")
        for s in no_entry:
            print(f"       · {s}")
    else:
        print("    ✅ 除手动建页/池子维护类外，全部脚本均有调度入口")
    if manual:
        print(f"    ⏸ 手动专用 {len(manual)} 个：")
        for s in manual:
            print(f"       · {s:24s} {MANUAL_ONLY[s]}")

    # ---- 2. 合并单表覆盖 ----
    singles: list[tuple[str, str, int, str, int]] = []
    for it in items:
        pat = (it.get("outputs") or "").strip()
        if not pat or "*" in pat or not pat.endswith(".csv"):
            continue
        p = KB / pat
        if not p.exists():
            singles.append((it["id"], pat, 0, "文件不存在", len(t1)))
            continue
        try:
            with p.open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
        except Exception as e:                                # noqa: BLE001
            singles.append((it["id"], pat, 0, f"读失败 {type(e).__name__}", len(t1)))
            continue
        if not rows:
            singles.append((it["id"], pat, 0, "空表", len(t1)))
            continue
        key = "code" if "code" in rows[0] else next(iter(rows[0]))
        n = len({(r.get(key) or "").strip() for r in rows if (r.get(key) or "").strip()})
        # 分母按该项自己的口径：all_a 的表要对全 A 股取数，tier 的表只对 T1
        scope = it.get("scope")
        if scope == "all_a":
            need = len(a_all)
        elif scope == "page":
            need = len([c for c in page_codes if c in set(a_all)])
        else:
            need = len(t1)
        singles.append((it["id"], pat, n, f"{len(rows)} 行", need))

    print(f"\n[2] 合并单表覆盖（单文件累积全池，最容易悄悄漏采）")
    if not singles:
        print("    （无）")
    else:
        print(f"    {'item':16s} {'实收':>5s}  {'应覆盖':>8s}  产物 / 备注")
        short = []
        for iid, pat, n, note, need in singles:
            if not t1:
                ratio = "—"
            elif n >= need:
                ratio = "足量"
            else:
                ratio = f"{n}/{need}"
            flag = ""
            if need and n < need:
                flag = "  ⚠️"
                short.append((iid, n, need, scope_of.get(iid, "tier")))
            print(f"    {iid:16s} {n:>5d}  {ratio:>8s}  {pat.replace('wiki/06-invest/04-meta/','')}{flag}"
                  + (f"  （{note}）" if note else ""))
        if short:
            print("\n    ⚠️ 覆盖不足的项（分母按该项 scope：all_a=全 A 股，tier=T1）：")
            for iid, n, need, sc in short:
                print(f"       · {iid} 实收 {n} / 应覆盖 {need}"
                      f"（{'全 A 股' if sc == 'all_a' else 'T1'}）—— 跑 "
                      f"`python3 scripts/daily_refresh.py --only {iid} --force` 补齐")

    # ---- 3. 来源清单覆盖：清单 × 页面（不是清单 × 台账）----
    # 病根：`universe.csv` 有记录 ≠ 建了页。上一轮按「清单 × universe」对账，
    # 15 只清单标的在池里（T2 仅登记）就被判为「已补齐」，从此永远不进建页队列。
    print("\n[3] 来源清单覆盖（config/asset-lists/*.csv → 页面是否真的建了）")
    list_short: list[tuple[str, list[str]]] = []
    if not LIST_DIR.exists():
        print("    （无 config/asset-lists/，跳过）")
    else:
        for p in sorted(LIST_DIR.glob("*.csv")):
            with p.open(encoding="utf-8-sig") as f:
                lr = [r for r in csv.DictReader(f) if (r.get("non_a") or "").lower() != "true"]
            codes = [c for c in ((r.get("code") or "").strip().zfill(6) for r in lr) if c.strip("0")]
            miss = [c for c in codes if resolve_page(c) is None]
            mark = "✅" if not miss else "❌"
            print(f"    {mark} {p.stem:24s} {len(codes):>3d} 只 → 有页 {len(codes) - len(miss):>3d}"
                  + (f"｜缺 {len(miss)}：{' '.join(miss[:12])}" if miss else ""))
            if miss:
                list_short.append((p.stem, miss))

    # ---- 4. 结论 ----
    short_all = [x for x in singles if x[4] and x[2] < x[4]]
    bad = (bool(no_entry) or bool(list_short)
           or any(need and n < max(1, need // 2) for *_, n, need in [(x[0], x[1], x[2], x[4]) for x in singles]))
    print("\n" + "-" * 78)
    if not no_entry and not short_all and not list_short:
        print("结论：✅ 全部脚本有入口，合并单表覆盖已达各自口径（all_a→全 A 股 / page→已建页 / tier→T1），"
              "来源清单全部有页。")
    elif bad:
        print("结论：❌ 存在结构性缺口（见上）。补齐后重跑本命令应为 ✅。")
        if list_short:
            print("     清单缺页的补法：`python3 scripts/build_asset_pages.py --code CODE`"
                  "（先跑该只的 tier 数据，再回填 5 个区块）")
    else:
        print("结论：⚠️ 入口齐全，但合并单表覆盖未满各自口径 —— 属「可以补但不算漏」，"
              "深页标的必须补，骨架标的可缓。")
    print("-" * 78)
    return 1 if bad else 0


# ---------------------------------------------------------------- 总页渲染
def render_status(cfg: dict, state: dict, last_run: dict | None) -> str:
    items = topo(cfg.get("items") or [])
    today = now().date()
    lines: list[str] = []

    lines.append("### 2.1 本次刷新")
    lines.append("")
    if not last_run:
        lines.append("> 尚未运行过。首次运行：`python3 scripts/daily_refresh.py`")
    else:
        mk = last_run.get("market") or {}
        dot = "🟢 交易日" if mk.get("is_trading_day") else "⚪ 非交易日"
        started = (last_run.get("started_at") or "")[:19].replace("T", " ")
        finished = (last_run.get("finished_at") or "")[:19].replace("T", " ")
        lines.append(f"> 最近一次：**{started[5:]} → {finished[11:]}**"
                     f"（{dot}，{mk.get('note','—')}）｜run `{last_run.get('run_id','')}`")
        lines.append(">")
        lines.append(f"> 执行 **{last_run.get('ran',0)}** · 成功 **{last_run.get('ok',0)}** · "
                     f"失败 **{last_run.get('failed',0)}** · 跳过 {last_run.get('skipped',0)} · "
                     f"阻塞 {last_run.get('blocked',0)} · 耗时 {last_run.get('seconds',0):.1f}s")
        bad = last_run.get("failed_items") or []
        if bad:
            lines.append(">")
            lines.append("> ❌ 失败项：" + "、".join(f"`{b['item']}`({b['tail'][:60]})" for b in bad))
    lines.append("")

    # ---- 范围总表 ----
    lines.append("### 2.2 更新范围总表（每次刷新自动重写）")
    lines.append("")
    lines.append("状态：✅ 成功 · ❌ 失败 · ⏸ 未到期或从未跑 · ⛔ 依赖失败被阻塞。"
                 "「产物时点」取产物文件的最新修改时间，是**这份数据到底新不新**的唯一依据。")
    lines.append("")

    cur_group = None
    stale_notes: list[str] = []
    for it in items:
        g = it.get("group", "data")
        if g != cur_group:
            lines.append("")
            lines.append(f"#### {GROUP_CN.get(g, g)}")
            lines.append("")
            lines.append("| 数据 | 频率 | 取数范围 | 脚本 | 产物时点 | 文件 | 最近成功 | 状态 |")
            lines.append("|------|------|---------|------|---------|:----:|---------|:----:|")
            cur_group = g
        st = (state.get("items") or {}).get(it["id"]) or {}
        when, nfiles, mt = outputs_info(it)
        last_ok = parse_dt(st.get("last_ok"))
        icon = STATUS_CN.get(st.get("status") or "", "⏸")
        stale = ""
        if mt and it.get("cadence") == "daily" and (today - mt.date()).days >= 3:
            stale = " ⚠️"
            stale_notes.append(f"`{it['id']}` 产物停在 {mt.strftime('%Y-%m-%d %H:%M')}")
        badge = f"{icon}{stale}"
        if st.get("status") == "fail":
            badge = f"❌ rc={st.get('rc')}"
        elif st.get("status") == "blocked":
            badge = "⛔"
        lines.append(
            f"| **{it['name']}** | {freq_label(it, cfg)} | {scope_label(it)} | `{it['script']}` | "
            f"{when} | {nfiles or '—'} | "
            f"{last_ok.strftime('%m-%d %H:%M') if last_ok else '—'} | {badge} |")

    lines.append("")
    if stale_notes:
        lines.append("> ⚠️ **陈旧告警**（每日项产物超过 3 天未变，通常意味着该项一直被跳过或一直在失败）："
                     + "；".join(stale_notes))
        lines.append("")
    lines.append("> 依赖链（上游失败 → 下游自动 ⛔，不会拿半成品继续算）：")
    chains = []
    for it in items:
        if it.get("needs"):
            chains.append(f"`{it['id']}` ← " + " + ".join(f"`{n}`" for n in it["needs"]))
    lines.append("> " + "｜".join(chains))
    lines.append("")

    # ---- 历史 ----
    runs = state.get("runs") or []
    if runs:
        lines.append("### 2.3 最近跑批")
        lines.append("")
        lines.append("| 时间 | 交易日 | 执行 | 成功 | 失败 | 跳过 | 耗时 |")
        lines.append("|------|:------:|:----:|:----:|:----:|:----:|-----:|")
        for r in list(reversed(runs))[:10]:
            mk = r.get("market") or {}
            lines.append(
                f"| {(r.get('started_at') or '')[5:16].replace('T',' ')} | "
                f"{'是' if mk.get('is_trading_day') else '否'} | "
                f"{r.get('ran',0)} | {r.get('ok',0)} | {r.get('failed',0)} | "
                f"{r.get('skipped',0)} | {r.get('seconds',0):.1f}s |")
        lines.append("")
    return "\n".join(lines)


def patch_page(body: str) -> tuple[bool, str]:
    if not PAGE.exists():
        return False, f"缺总页：{PAGE}（先手工建一份，或用 --init-page 生成骨架）"
    text = PAGE.read_text(encoding="utf-8")
    if MARK_BEGIN not in text or MARK_END not in text:
        return False, f"总页缺标记区 {MARK_BEGIN} … {MARK_END}"
    head, rest = text.split(MARK_BEGIN, 1)
    _, tail = rest.split(MARK_END, 1)
    new = f"{head}{MARK_BEGIN}\n<!-- 本区由 scripts/daily_refresh.py 生成，手改会被覆盖 -->\n\n{body}\n{MARK_END}{tail}"
    if new == text:
        return True, "总页无变化"
    PAGE.write_text(new, encoding="utf-8")
    return True, f"总页已更新：{PAGE.relative_to(KB)}"


# ---------------------------------------------------------------- 主流程
def main() -> int:
    ap = argparse.ArgumentParser(
        description="按 config/refresh-scope.yaml 的定义刷新资料库数据")
    ap.add_argument("--codes", nargs="*", help="只跑这些代码（覆盖 tier）")
    ap.add_argument("--tier", help="取 universe 的哪个层级，默认配置里的 T1")
    ap.add_argument("--max-codes", type=int, help="最多跑前 N 只（调试用）")
    ap.add_argument("--only", help="只跑这些 item id，逗号分隔（忽略频率门禁）")
    ap.add_argument("--skip", default="", help="跳过这些 item id，逗号分隔")
    ap.add_argument("--with-pages", action="store_true", help="连页面回填组一起跑")
    ap.add_argument("--all", action="store_true",
                    help="一次跑齐：数据层 + 页面回填 + 索引/体检，且忽略频率下限（仍守交易日门禁）")
    ap.add_argument("--coverage", action="store_true",
                    help="只做覆盖度自检：哪些脚本没有调度入口、合并单表的代码覆盖够不够")
    ap.add_argument("--no-meta", action="store_true", help="不跑索引/体检组")
    ap.add_argument("--fast", action="store_true", help="跳过 slow 步骤")
    ap.add_argument("--force", action="store_true", help="无视所有门禁强制跑")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不执行、不写状态")
    ap.add_argument("--list", action="store_true", help="打印范围总表后退出")
    ap.add_argument("--render", action="store_true", help="只按现有状态重渲染总页，不执行任何步骤")
    ap.add_argument("--timeout", type=int, default=None, help="覆盖单次调用超时（秒）")
    ap.add_argument("--no-lock", action="store_true", help="不取运行锁（并行调试用，慎用）")
    args = ap.parse_args()

    cfg = load_scope()
    state = read_json(STATE_PATH, {"items": {}, "runs": []})
    market = market_state()
    ctx = {"cfg": cfg, "market": market}

    items = topo(cfg.get("items") or [])
    only = {s.strip() for s in (args.only or "").split(",") if s.strip()}
    skip = {s.strip() for s in (args.skip or "").split(",") if s.strip()}

    # ---- 选组 ----
    groups = {"data"}
    if args.with_pages or args.all:
        groups.add("page")
    if not args.no_meta:
        groups.add("meta")
    if only or args.all:           # 显式点名 / --all 时不受组限制
        groups = {"data", "page", "meta"}

    if args.coverage:
        return coverage_report(cfg)

    if args.list:
        print(render_status(cfg, state, (state.get("runs") or [None])[-1]))
        return 0

    if args.render:
        ok, msg = patch_page(render_status(cfg, state, (state.get("runs") or [None])[-1]))
        print(msg)
        return 0 if ok else 1

    plan: list[tuple[dict, str, list[tuple[str, list[str]]]]] = []
    skipped: list[tuple[str, str]] = []
    for it in items:
        if only and it["id"] not in only:
            continue
        if it["id"] in skip:
            skipped.append((it["id"], "--skip"))
            continue
        # run: always 豁免组门 —— 有些项写页面但属每日必跑（大盘九法：先判大盘格局
        # 再判个股）。只写 group 会让它悄悄停在手动执行那天，state 里长期为 null。
        if it.get("group", "data") not in groups and it.get("run") != "always":
            skipped.append((it["id"], f"组 {it.get('group')} 未启用"))
            continue
        if args.fast and it.get("slow"):
            skipped.append((it["id"], "--fast 跳过慢步骤"))
            continue
        ok, why = due(it, (state.get("items") or {}).get(it["id"]) or {}, ctx, args)
        if not ok:
            skipped.append((it["id"], why))
            continue
        codes = load_codes(cfg, args, it)
        cmds = commands_for(it, codes)
        if not cmds:
            skipped.append((it["id"], "无可用代码/页面"))
            continue
        plan.append((it, why, cmds))

    total_cmds = sum(len(c) for _, _, c in plan)
    print(f"\n{'='*74}")
    print(f"资料库刷新 · {now().strftime('%Y-%m-%d %H:%M')} · "
          f"{'🟢 交易日' if market['is_trading_day'] else '⚪ 非交易日'}（{market['note']}）")
    print(f"{'='*74}")
    print(f"到期 {len(plan)} 项 / {total_cmds} 次调用｜跳过 {len(skipped)} 项")
    for it, why, cmds in plan:
        print(f"  • {it['id']:16s} {it['name'][:22]:24s} {len(cmds):>2} 次  [{why}]")
    for i, why in skipped:
        print(f"  ⏸ {i:16s} {why}")
    print()

    if args.dry_run:
        print("--dry-run：不执行、不写状态。")
        return 0

    if not args.no_lock:
        acquire_lock()
    LOGDIR.mkdir(parents=True, exist_ok=True)
    global _logfile
    _logfile = (LOGDIR / f"daily-refresh-{now().strftime('%Y%m%d')}.log").open("a", encoding="utf-8")
    _logfile.write(f"\n\n===== run {now().isoformat(timespec='seconds')} =====\n")

    run_id = now().strftime("%Y%m%dT%H%M%S")
    t_start = time.time()
    results: list[dict] = []
    failed_ids: dict[str, int] = {}
    item_state = state.setdefault("items", {})
    cfg_timeout = args.timeout or int((cfg.get("defaults") or {}).get("timeout") or 420)

    for idx, (it, why, cmds) in enumerate(plan, 1):
        iid = it["id"]
        needs = it.get("needs") or []
        dead = [n for n in needs if n in failed_ids]
        if dead:
            emit(f"[{idx}/{len(plan)}] ⛔ {iid} 依赖失败：{', '.join(dead)}")
            item_state[iid] = {**item_state.get(iid, {}), "status": "blocked",
                               "reason": f"依赖失败 {dead}", "last_run": now().isoformat(timespec="seconds")}
            failed_ids[iid] = -1
            results.append({"item": iid, "status": "blocked", "rc": -1, "seconds": 0,
                            "tail": f"依赖失败 {dead}"})
            continue

        emit(f"[{idx}/{len(plan)}] {iid} · {it['name']}")
        item_t0 = time.time()
        rc_all, tails, worst = 0, [], ""
        for label, argv in cmds:
            if not argv:
                tails.append("缺脚本"); rc_all = 1; worst = f"{it['script']} 不存在"
                break
            timeout = cfg_timeout
            if it.get("kind") == "batch":
                timeout = int(cfg_timeout * max(1, math.ceil(len(argv) / 40)))
            rc, tail, secs = run_cmd(argv, timeout)
            emit(f"    {'✓' if rc == 0 else '✗'} {label:26s} {secs:>6.1f}s  {tail[:110]}")
            tails.append(tail)
            if rc != 0:
                rc_all = rc
                worst = f"{label}: {tail}"
        item_secs = round(time.time() - item_t0, 1)

        ok = rc_all == 0
        stamp = now().isoformat(timespec="seconds")
        prev = item_state.get(iid) or {}
        item_state[iid] = {
            "status": "ok" if ok else "fail",
            "rc": rc_all,
            "seconds": item_secs,
            "tail": (worst or tails[-1] if tails else "")[:180],
            "last_run": stamp,
            "last_ok": stamp if ok else prev.get("last_ok"),
            "reason": why,
            "calls": len(cmds),
            "run_id": run_id,
        }
        if not ok:
            failed_ids[iid] = rc_all
        results.append({"item": iid, "status": "ok" if ok else "fail", "rc": rc_all,
                        "seconds": item_secs, "tail": (worst or (tails[-1] if tails else ""))[:180],
                        "calls": len(cmds)})
        emit("")

    elapsed = round(time.time() - t_start, 1)
    ok_n = sum(1 for r in results if r["status"] == "ok")
    bad = [r for r in results if r["status"] == "fail"]
    blocked = [r for r in results if r["status"] == "blocked"]

    run = {
        "run_id": run_id,
        "started_at": datetime.fromtimestamp(t_start, CST).isoformat(timespec="seconds"),
        "finished_at": now().isoformat(timespec="seconds"),
        "market": market,
        "ran": len(results),
        "ok": ok_n,
        "failed": len(bad),
        "blocked": len(blocked),
        "skipped": len(skipped),
        "skipped_items": [{"item": i, "why": w} for i, w in skipped],
        "seconds": elapsed,
        "failed_items": [{"item": r["item"], "tail": r["tail"]} for r in bad + blocked],
        "results": results,
    }
    state["runs"] = (state.get("runs") or [])[-39:] + [run]
    state["updated_at"] = now().isoformat(timespec="seconds")
    state["market"] = market
    write_json(STATE_PATH, state)

    # ---- 追加流水 ----
    new_file = not LOG_CSV.exists()
    with LOG_CSV.open("a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["run_id", "ts", "item", "status", "rc", "seconds", "calls", "tail"])
        for r in results:
            w.writerow([run_id, now().isoformat(timespec="seconds"), r["item"], r["status"],
                        r["rc"], r["seconds"], r.get("calls", 1), r["tail"]])

    # ---- 回写总页 ----
    patched, msg = patch_page(render_status(cfg, state, run))
    emit(msg)

    print(f"\n{'='*74}")
    print(f"完成：成功 {ok_n}/{len(results)}｜失败 {len(bad)}｜阻塞 {len(blocked)}｜"
          f"跳过 {len(skipped)}｜{elapsed:.0f}s")
    for r in bad + blocked:
        print(f"  ✗ {r['item']:16s} rc={r['rc']}  {r['tail'][:100]}")
    print(f"状态 → {STATE_PATH.relative_to(KB)}")
    print(f"流水 → {LOG_CSV.relative_to(KB)}")
    print(f"总页 → {PAGE.relative_to(KB)}")
    if args.all:
        print("· 收齐了没有：python3 scripts/daily_refresh.py --coverage"
              "（查无入口脚本 / 合并单表漏采标的）")
    return 0 if not bad and not blocked else 1


if __name__ == "__main__":
    sys.exit(main())
