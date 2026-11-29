---
title: "生成策略"
aliases: []
tags: [kind:rule, invest:foundation, meta:schema]
created: 2026-11-29
updated: 2026-11-29
status: published
type: overview
layer: L2/L4
domain: general
member: family
confidence: high
---

# 生成策略

> [!NOTE] LLM 编译页面时的强制规则。

## 规则
- **模板先行**：新建页必须套 [[wiki/06-invest/09-templates/_index|09-templates]] 对应模板。
- **数值三件套**：数值 + 币种/单位 + 数据时点（R3）。
- **不荐股**：不给目标价、买卖指令、收益承诺（R1）。
- **脱敏**：账号/身份证/手机号仅末 4 位（R2）。
- **推断标注**：AI 推断加 `🔄 推测:` 并 `confidence: low`。
- **索引必更**：增删页后更新 `04-meta/index.jsonl` 与 `00-dashboard.md`。

## 关联
- [[wiki/06-invest/03-foundation/retrieval-policy|检索策略]] · [[wiki/06-invest/AGENTS|投资域契约]]
