#!/usr/bin/env python3
"""只补 m5（不动 daily/m30/snapshot/flow）—— 85 只全量重抓 daily 没必要，m5 才是唯一变了的。"""
import csv
import pathlib
import re
import sys
import time

sys.path.insert(0, "scripts")
import fetch_quotes as F   # noqa: E402

ASSETS = pathlib.Path("wiki/06-invest/02-assets")
codes = [p.stem.split("-")[0] for p in sorted(ASSETS.glob("*.md"))
         if re.match(r"^\d{6}-", p.name)]
print("codes", len(codes))

ok = fail = 0
for i, code in enumerate(codes, 1):
    name, prefix = F.DEFAULT.get(code) or (F.name_of(code), F.em_prefix(code))
    secid = f"{prefix}.{code}"
    try:
        m5 = F.fetch_m5(secid)
        if not m5:
            print(f"EMPTY {code}")
            fail += 1
            continue
        F.write_csv(F.OUT_DIR / f"{code}-m5.csv", m5)
        ok += 1
        if i % 10 == 0:
            print(f"  {i}/{len(codes)} 最近 {code} {len(m5)} 根")
    except Exception as e:
        print(f"FAIL {code} {e}")
        fail += 1
    time.sleep(0.12)          # 别把东财打急

print(f"done m5: ok {ok} fail {fail}")
