---
title: "事件卡模板"
aliases: [event-template]
tags: [kind:event, invest:event]
created: 2026-11-29
updated: 2026-11-29
status: draft
type: topic
layer: L2/L5
domain: event
member: family
confidence: medium
---

# {YYYY-MM-DD} {事件名}

> [!NOTE] LLM 只做抽取与初筛，不写长判断。完整规则见 [[wiki/06-invest/03-foundation/schema/event|事件卡 Schema]]。

## 1. 事件卡（结构化字段）

```yaml
id: EVT-YYYYMMDD-NNN
date: YYYY-MM-DD
company: {公司中文名}
code: {6 位代码}
source_id: SRC-YYYYMMDD-NNN
source_type: 公告 / 监管 / 互动易 / 纪要 / 研报 / 媒体
title: {公告或文件原名}
summary: 一句话事实，不含评价
anchor_links:
  - {公司页 tracking_anchors[].id}
value_dimensions:
  - 改变验证锚点 / 改变收入驱动因子 / 改变竞争格局 / 改变风险判断 / 改变时间表 / 改变对人的判断（人事/利益）
direction: 确认 / 削弱 / 推翻 / 中性 / 待观察
materiality: 高 / 中 / 低
certainty: 高 / 中 / 低
time_horizon: 短期 / 中期 / 长期
value_grade: A / B / C / D
needs_human_review: true
evidence_quote: "原文关键句（原样摘录，禁止改写数值）"
counter_condition: 若后续 XX 数据不达 YY，则本判断失效
action: 更新公司页锚点 / 仅存档 / 加入待验证清单
```

## 2. 事实（原文）
> 原文：……

- 来源登记：[[wiki/06-invest/04-meta/source-registry|来源登记表]] → `SRC-…`
- 原始资料：[[wiki/06-invest/05-resources/_manifest|原始资料清单]]

## 3. 初筛说明（🔄 推测）
- 命中的价值类型：……
- 影响的锚点：……（如为人事信息，填 `insider_intent`）
- 为什么是这个分级：……
- 人事信息提示：若揭示管理层底线/真实意图（非例行变动/承诺背弃/非常规资本运作）→ 直接 A 级，即使无财务数据

## 4. 归并状态（L2/L5 工作流）
- [ ] 待人工确认（A/B 级必做）
- [ ] 待归并到赛道页 / 标的页
- [ ] 已归并至 → {赛道页 / 标的页链接}
- [ ] 复查日期（B 级必填）：YYYY-MM-DD

> 归并后本页保留原始抽取，赛道页/标的页吸收结论，避免知识碎片。C/D 级只留索引，不扩散。

## 关联
- [[wiki/06-invest/07-events/_index|事件流索引]]
- [[wiki/06-invest/02-assets/_watchlist|关注池]]
- [[wiki/06-invest/00-dashboard|总览仪表盘]]
