# llm-wiki-health — 个人家庭健康知识库

> 参照 `llm-wiki-dcs/kb-wiki` 的五分架构（01-05 + AGENTS.md 契约 + 模板 + shturl + scripts）建成的**家庭健康**知识库。
> 定位：**只做记录、整理、溯源，不做诊断、不替代就医。**

## 目录

```
llm-wiki-health/
├── .gitignore
├── README.md              ← 本文件
└── kb-wiki/               ← 知识库本体（Obsidian 仓库，用 Obsidian 直接打开这个目录）
    ├── AGENTS.md          ← 顶层契约（AI 执行手册，含三条红线）
    ├── schema.md          ← 目录规划
    ├── index.md           ← 总导航
    ├── shturl             ← 操作日志（仅追加）
    ├── config/health-kb.yaml
    ├── scripts/           ← kb_lint / build_index / kb_search
    └── wiki/
        ├── 01-family/     成员域（self / spouse 六层：档案/慢病/用药/体检/化验/就诊）
        ├── 02-clinical/   临床域（10 域：筛查/心血管代谢/内分泌/消化/呼吸/骨骼肌肉/神经心理/用药/眼耳鼻喉口腔/妇幼）
        ├── 03-foundation/ 底座（glossary/rules/concepts/comparisons/topics/standards）
        ├── 04-meta/       元信息（知识地图/关系/标签/查询/自动清单）
        └── 05-resources/  imports（人类投喂区，只写不删）+ templates（12 个模板）
```

## 五分钟上手

```bash
cd kb-wiki

# 1) 检查库健康度（断链/孤立页/标签/数值三件套/脱敏/处方措辞）
python3 scripts/kb_lint.py

# 2) 生成全库页面清单
python3 scripts/build_index.py

# 3) 检索
python3 scripts/kb_search.py "血脂四项怎么读"
```

## 投喂素材（人类唯一入口）

把体检报告 / 化验单 / 处方丢进 `kb-wiki/wiki/05-resources/imports/inbox/`，然后说一句：
**"整理 inbox"** 或 **"按模板建记录页"**，AI 会完成：识别成员与日期 → 建结构化记录 → 回链主题页 → 更新索引 → 记 shturl。

## 三条红线（详见 AGENTS.md §1.1）

1. **不诊断** — 只记录报告原文 + 医生结论；AI 推断必须标 `🔄 推测`
2. **不脱敏即不建页** — 身份证/社保号/完整手机号/住址只留末 4 位
3. **数值必带三件套** — 数值 + 单位 + 参考区间，缺一项 lint 报错

## Obsidian 建议

- Vault 根目录选 `kb-wiki/`
- 开启「Wikilinks」「Attachment folder = `wiki/05-resources/imports/notes`」
- 模板目录已就位（`wiki/05-resources/templates/`），可在 Obsidian 模板插件里指向它

## 与 DCS 库的对应关系

| DCS 库 | 本库 |
|--------|------|
| 01-business（业务域） | 01-family（成员域） |
| 02-services（系统服务） | 02-clinical（临床域） |
| 03-foundation（底座） | 03-foundation（术语/规则/概念） |
| 04-meta / 05-resources | 同构 |
| AGENTS.md 十二节契约 | 同构 + 健康域新增 §1.1 红线 / §4.8 记录页 / §4.9 溯源 |
