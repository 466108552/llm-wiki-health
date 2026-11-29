#!/usr/bin/env python3
"""只重抓 daily.csv（字段映射修好后必须全池重抓，否则 pct 列仍是振幅）。"""
import pathlib
import re
import sys
import time

sys.path.insert(0, "scripts")
import fetch_quotes as F   # noqa: E402

codes = [p.stem.split("-")[0] for p in sorted(pathlib.Path("wiki/06-invest/02-assets").glob("*.md"))
         if re.match(r"^\d{6}-", p.name)]
print("codes", len(codes))

ok = fail = 0
bad = []
for i, code in enumerate(codes, 1):
    name, prefix = F.DEFAULT.get(code) or (F.name_of(code), F.em_prefix(code))
    try:
        rows, fixes = F.fetch_daily(f"{prefix}.{code}", 500)   # 与 refresh-scope.yaml 的 --days 500 对齐
        if not rows:
            fail += 1
            continue
        F.write_csv(F.OUT_DIR / f"{code}-daily.csv", rows)
        # 自查：pct 与相邻 close 变化率应一致（容差 0.05pct，留前复权四舍五入）
        d = max(abs((rows[j]["close"] / rows[j - 1]["close"] - 1) * 100 - (rows[j]["pct"] or 0))
                for j in range(1, len(rows)) if rows[j].get("pct") is not None)
        if d > 0.05:
            bad.append((code, round(d, 3)))
        ok += 1
        if i % 20 == 0:
            print(f"  {i}/{len(codes)}")
    except Exception as e:
        print(f"FAIL {code} {e}")
        fail += 1
    time.sleep(0.1)

print(f"done daily: ok {ok} fail {fail}")
if bad:
    print(f"⚠️ pct 与实算偏差 >0.05pct 的 {len(bad)} 只：{bad[:8]}（复权日可容忍，需抽查）")
else:
    print("✅ 全池 pct 与相邻收盘变化率一致（容差 0.05pct）")
