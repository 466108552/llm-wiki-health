---
title: "投资域总览仪表盘"
aliases: [dashboard, 投资总览]
tags: [kind:dashboard, invest:portfolio, meta:navigation]
created: 2026-11-29
updated: 2026-11-29
status: published
type: overview
layer: L5
domain: general
member: family
confidence: high
acct: all
---

# 投资域总览仪表盘

> [!NOTE] 唯一入口：**当前判断 → 关注池锚点状态 → 缺口**，三块必须同时看。
> 状态只记录，不分析；分析正文在公司页/赛道页。规则见 [[wiki/06-invest/03-foundation/schema/event|事件卡 Schema]]。

## 一、当前判断

| 判断 | 依据（来源） | 置信度 | 验证锚点 |
|------|-------------|--------|---------|
| 12 赛道 / 10 页政策与验证锚点已建（2026-11-29 投喂）+ 134 条标的映射（含池外补充 3 条） | [[wiki/06-invest/04-meta/source-registry\|SRC-20261129-TH-*]] | ✅ 确定 | [[wiki/06-invest/06-themes/_index\|赛道锚点]] |
| 宁德时代 39.1% 全球份额已回溯到 SNE 1–9 月口径 | SRC-20261126-001 | ✅ 确定 | `global_share` |
| 比亚迪匈牙利工厂投产较原计划晚约一年 → 锚点削弱 | SRC-20261029-001（媒体线索，待回溯公告） | 🔄 推测 | `overseas_factory` |

## 二、关注池锚点状态（MVP 10 家 × 3 锚点）

状态图例：✅ 确认 · ⚠️ 削弱 · ❌ 推翻 · ❓ 待观察 · ⏸ 长期无数据

| 公司 | 赛道 | 持仓 | 锚点 1 | 锚点 2 | 锚点 3 | 人事/利益 | 本周事件 | 下一观察点 |
|------|------|------|--------|--------|--------|----------|---------|-----------|
| [[wiki/06-invest/02-assets/300750-宁德时代\|宁德时代]] | ev/power | 持有 | 全球份额 39.1% ✅ | 储能增速 +60% ✅ | 海外产能 ❓ | `insider_intent` 回购60.8亿 ✅ | — | 海外投产节点 |
| [[wiki/06-invest/02-assets/002594-比亚迪\|比亚迪]] | ev | 观察 | 月度销量 49.02万 ✅ | 海外工厂 ⚠️削弱 | 单车利润 0.75万 🔄待核 | `insider_intent` 换届稳定 ✅ | — | 匈牙利工厂进度 |
| [[wiki/06-invest/02-assets/002241-歌尔股份\|歌尔股份（范例）]] | ai/chip | 未入池 | AI眼镜份额 🔄待核 | 声学修复 +35.9% ✅ | 零组件毛利 24.86% ✅ | `insider_intent` 回购12亿 ✅ | — | 现金流背离 |
| （待补） | — | — | — | — | — | — | — | — |
| （待补） | — | — | — | — | — | — | — | — |
| （待补） | — | — | — | — | — | — | — | — |
| （待补） | — | — | — | — | — | — | — | — |
| （待补） | — | — | — | — | — | — | — | — |
| （待补） | — | — | — | — | — | — | — | — |
| （待补） | — | — | — | — | — | — | — | — |

> 比亚迪第 4 锚点「智驾渗透」见公司页。每家公司另含 1 个「人事/利益」锚点（`insider_intent`）——缠论基本面里子。
> 完整锚点定义（含证伪条件/来源）见 [[wiki/06-invest/02-assets/_watchlist|关注池]] 与各公司页。
> 锚点状态变更必须经 **A/B 级事件 + 人工确认**，见 [[wiki/06-invest/03-foundation/schema/event|事件卡 Schema]]。

## 三、本周无更新的锚点（缺口信号）

> **无更新本身是缺口信号。** 每周逐项对照后，把本周无 A/B 级事件的锚点列在这里。

| 公司 | 无更新锚点 | 持续周数 | 处理 |
|------|-----------|---------|------|
| （待投喂） | | | 换信息源 / 降级该锚点 |

> **人事审视固定项**：每周专门问一次「本周有没有修正对『人』的判断的信息？」——非例行人事变动、
> 承诺履行/背弃、非常规资本运作即使无财务数据也是 A 级。见 [[wiki/06-invest/08-reviews/weekly/_index|周复盘]]。

## 四、资料与命中率缺口

- **数据缺口**：持仓/交易尚未投喂 → [[wiki/06-invest/01-portfolio/positions|positions]]
- **标的覆盖**：标的页 **85 只** —— **6 只深页**（歌尔 / 万华化学 / 水晶光电 / 航发动力，四只含 12–16 个人工锚点；比亚迪 / 宁德含人工锚点）+ **79 只数据骨架页**（11 类派生数据全齐、判断区留白标「未建」；其中 **79 只**已有脚本生成的候选锚点 🔍 待确认，6 只 13 类信号零命中 —— 中天科技 / 均胜电子 / 中国卫通 / 中国西电 / 旭光电子 / 航宇科技）；
  赛道池共 **134 条**（A 股 119 条 / 118 只 code，港股美股 15 仅登记），**T1 28 只全部已建页**跑全量数据包，T2 91 只中 **58 只已建页**、其余 33 只仅登记跑轻量包（行情/估值/均线/三大报表）；另有 **池外补充组 3 条**（万华化学 / 水晶光电 / 歌尔股份，驱动因子不落在 12 赛道，见 `universe.csv` 的 `off-track`）→ [[wiki/06-invest/02-assets/_index|标的域]]
  - ⚠️ **页建成 ≠ 可进关注池**：79 只骨架页的判断区仍是「机器提假设、人未点头」，其中含 6 只新 T1（均胜 / 伯特利 / 中国汽研 / 中兴 / 中际旭创 / 中航西飞）与 5 只星间链路标的（光迅 / 长光华芯 / 久之洋 / 光库 / 国盾量子）。按关注池硬条件「无**人工确认**锚点不进池」，这些都不进 §二 的表 → 见 [[wiki/06-invest/02-assets/_watchlist|关注池]] §三之二
- **赛道覆盖**：**12 赛道 / 10 页全覆盖，无缺口** —— 「6G + 低轨卫星」「远程医疗 + 智慧养老」各以一组标题承载两个赛道，此前记的「待补 2」已撤销 → [[wiki/06-invest/06-themes/_index|赛道索引]]
- **锚点缺口**：宁德时代 `overseas_capacity` 未搜到权威投产节点；歌尔 `ai_glasses_share` 份额为二手待核；比亚迪 `overseas_factory` 需回溯公司公告
- **命中率**：本月 A/B 级占比 —（见 [[wiki/06-invest/07-events/2026-11/_index|2026-11 事件索引]]）
  - 长期低于 20% → 收紧锚点与信息源，**不要加公司**
- **数据新鲜度**：不再靠记 —— 每日刷新的**范围与状态**（哪项多久更新、上次成没成、产物停在哪天）见
  [[wiki/06-invest/04-meta/refresh-scope|资料库更新范围总表]]；触发方式是 **WorkBuddy 定时任务每天 16:35**（不是系统 cron/launchd，本机沙盒拒绝注册）；「能不能自动取」的能力边界见
  [[wiki/06-invest/04-meta/data-coverage|数据覆盖矩阵]]；**每只标的的页面比基准页差多少**见
  [[wiki/06-invest/04-meta/depth-audit|标的深度审计]]

## 五、双闸门状态（价值定标的 + 九法定时机）

> 第一道价值闸门见 §二；第二道九法闸门只在价值闸门通过的标的上运行。

| 公司 | 价值闸门 | 九法信号阶段 | 入场窗口 | 做T当日出清 |
|------|---------|-------------|---------|------------|
| （待投喂：需先过价值闸门） | | | | |

- 九法信号阶段：`1主力建仓 → … → 6准备进攻 → 7进行攻击 → 8起攻阶段 → 90突破攻击 → 91持续攻击`，
  6–8 为入场点关注区。信号表见 [[wiki/06-invest/11-qiankun/02-signals/signal-dictionary|判读信号辞典]]。
- **九法不得回写价值锚点**，见 [[wiki/06-invest/11-qiankun/AGENTS|R6 双闸门红线]]。

## 六、导航
- 关注池 → [[wiki/06-invest/02-assets/_watchlist|关注池]]
- 持仓 → [[wiki/06-invest/01-portfolio/accounts|账户]] · [[wiki/06-invest/01-portfolio/positions|持仓]]
- 观察（已判断未参与）→ [[wiki/06-invest/01-portfolio/watchlist|观察清单]]
- 标的 → [[wiki/06-invest/02-assets/_index|标的域]] · **看单股 → [[wiki/06-invest/12-stock-views/_index|单股档案窗口（只读）]]** · **看市场/行业/板块 → [[wiki/06-invest/13-market-views/_index|市场窗口（只读）]]**
- 赛道 → [[wiki/06-invest/06-themes/_index|赛道域]]
- 事件 → [[wiki/06-invest/07-events/_index|事件流]] · [[wiki/06-invest/07-events/2026-11/_index|本月索引]]
- 复盘 → [[wiki/06-invest/08-reviews/judgment-log|判断日志]]
- 时机 → [[wiki/06-invest/11-qiankun/_index|乾坤九法域]] · [[wiki/06-invest/11-qiankun/02-signals/signal-dictionary|信号辞典]] · [[wiki/06-invest/10-chan/_index|缠论复盘域]]
- 深度审计 → [[wiki/06-invest/04-meta/depth-audit|85 只 × 23 维度的覆盖与锚点]]
- 业绩与风险 → [[wiki/06-invest/04-meta/profit-quality|85 只 × 近三年净利/ROE + 业绩质变·持续下滑·财务风险三级标注]]（🔴 12 / 🟠 21 / 🟡 15 / 🟢 37）
- 九法时机 → [[wiki/06-invest/04-meta/qiankun-gate|85 只 × 乾坤九法双闸门判读]]（✅ 过价值闸门 6 / ⛔ 仅行为观察 79 / 方向可检验 21）
- 板块与行业基金 → [[wiki/06-invest/04-meta/sectors/_index|85 只 × 东财行业 × 行业 ETF 六位码]] · [[wiki/06-invest/04-meta/sectors/etf-code-audit|ETF 锚点代码核验（33 条外部方案对账）]]
- 抽象维度 → [[wiki/06-invest/04-meta/dimension-matrix|85 只 × 10 维池内分位（M 层·生意）]] · [[wiki/06-invest/04-meta/qiankun-matrix|85 只 × 7 项日内行为+势（Q 层·九法，不入综合分）]]
- 排序筛选 → [[wiki/06-invest/08-reviews/monthly/screen-2026-11|本期关注池榜单（L5·五维分档 A/B/C）]] · [[wiki/06-invest/04-meta/screen/history.csv|历史快照]]
- 大盘九法 → [[wiki/06-invest/13-market-views/index-qiankun|上证 / 深证 × 价·向·量 + 势（日更，含 52 周新低反转与阈值诊断）]]
- 元信息 → [[wiki/06-invest/04-meta/source-registry|来源登记]] · [[wiki/06-invest/04-meta/tag-registry|标签表]] · [[wiki/06-invest/04-meta/version-log|版本日志]] · **[[wiki/06-invest/04-meta/refresh-scope|更新范围与刷新状态]]**
- 契约 → [[wiki/06-invest/AGENTS|投资域契约]]
