---
title: "检索策略"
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

# 检索策略

> [!NOTE] 回答投资问题前的强制检索顺序，防止凭记忆作答。

## 顺序
1. 术语转译 → [[wiki/06-invest/03-foundation/glossary|术语表]] + [[wiki/06-invest/03-foundation/taxonomy|分类法]]
2. 定位对象 → [[wiki/06-invest/00-dashboard|总览]] + [[wiki/06-invest/04-meta/index.jsonl|索引]]
3. 多源检索 → tags + title + 正文 + 别名（命令：`python3 scripts/kb_search.py "问题"`）
4. 溯源核对 → [[wiki/06-invest/04-meta/source-registry|来源登记]]
5. 三类分离 → 客观数据 / 公开解读 / AI 推断分开标注

## 关联
- [[wiki/06-invest/03-foundation/generation-policy|生成策略]]
