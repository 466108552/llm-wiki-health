# scripts/ — 维护脚本

> 零第三方依赖，只用 Python 标准库。**禁止硬编码用户绝对路径**（用脚本相对路径）。

## 脚本清单

| 脚本 | 用途 | 常用命令 |
|------|------|---------|
| `kb_lint.py` | 健康检查唯一入口（11 类检查） | `python3 scripts/kb_lint.py` / `--json` / `--check=broken-link,orphan` / `--exit-code` |
| `build_index.py` | 生成全库页面清单 + 统计 | `python3 scripts/build_index.py` / `--stats` |
| `kb_search.py` | 术语展开检索（标题/别名/标签/正文加权） | `python3 scripts/kb_search.py "血脂四项" --member self --top 5` |

## kb_lint.py 检查项

| 规则 | 级别 | 含义 |
|------|------|------|
| `MISSING_FRONTMATTER` | error | 无 frontmatter |
| `MISSING_FIELD` | error | 缺 title/tags/created/updated/status/type |
| `BROKEN_LINK` | error | wikilink 指向不存在页面 |
| `MISSING_SOURCE` | error | 记录页缺 source（指向 imports 原件） |
| `MISSING_UNIT_OR_RANGE` | error | 化验/体检页缺「单位」或「参考区间」列 |
| `FORBIDDEN_PHRASE` | error | 出现处方性措辞（建议停药/建议加量…） |
| `SENSITIVE_ID` | error | 疑似身份证/完整手机号/银行卡 |
| `UNREGISTERED_TAG` | warn | 标签未在 `04-meta/kb-tags-guide.md` 注册 |
| `ORPHAN` | warn | 无入链孤立页 |
| `MISSING_INDEX` | warn | 目录缺 `_index.md` |
| `STALE` | info | 超 180 天未更新 |

自动跳过：`05-resources/templates/`（含占位符）、`05-resources/imports/`（人类原始素材区）。

## 约定

- 脚本一律从 `Path(__file__).resolve().parents[1]` 推库根，不写死 `/Users/...`
- 新增检查项必须同步更新本文件 + `AGENTS.md` §九 命令表
- 输出必须支持 `--json`，便于自动化流水线消费
