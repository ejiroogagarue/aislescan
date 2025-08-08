# run_stage1.py  ──────────────────────────────────────────
from pathlib import Path
import pandas as pd
from pipeline.loader import load_weekly_flyers
from pipeline.parse import ( parse_entities, parse_prices, normalise_units, compute_ppu)
from pipeline.parse import run_phase2

#--------------Phase 1 Pipeline Demo--------------------# 
RAW_DIR         = "data/raw"
PARQUET_OUT     = Path("stage1.parquet")
CSV_PREVIEW_OUT = Path("stage1_preview.csv")
CSV_ROWS        = 2000       # how many rows you want in the quick-look csv

# Phase-1 load & filter
df = load_weekly_flyers(RAW_DIR)          # new loader already returns the kept rows

# Write full parquet (for Phase 2)
df.to_parquet(PARQUET_OUT, index=False)

# Small CSV for eyeballing
df.head(CSV_ROWS).to_csv(CSV_PREVIEW_OUT, index=False)

print(f"✅  wrote {len(df):,} rows  →  {PARQUET_OUT}")
print(f"👀  preview ({CSV_ROWS} rows)  →  {CSV_PREVIEW_OUT}")
print(df.head())

#--------------Phase 2 Pipeline Demo--------------------
# BASE_DIR = Path(__file__).parent
# LOG_DIR = BASE_DIR / "data" / "logs"
# LOG_DIR.mkdir(parents=True, exist_ok=True)

# #1) load Phase-1 output 
# df = pd.read_parquet(BASE_DIR/ "stage1.parquet")
# #2) Phase-2 pipeline (collect rejections)
# df, rej1 = parse_entities(df)
# df, rej2 = parse_prices(df)
# df, rej3 = normalise_units(df)
# df = compute_ppu(df)

# rejects = pd.concat([rej1, rej2, rej3], ignore_index=True)
# rejects.to_csv(LOG_DIR / "rejects_phase2.csv", index=False)
# #3) save preview & parquet
# df.to_parquet(BASE_DIR / "stage2.parquet", index=False)
# df.to_csv(BASE_DIR / "stage2_preview.csv", index=False)

# print("Phase-2 kept", len(df), "rows | rejected", len(rejects))
# print(df.head())

RAW_DIR = "data/raw"
STAGE1  = Path("stage1.parquet")
STAGE2  = Path("stage2.parquet")
PREVIEW = Path("stage2_preview.csv")

df1 = load_weekly_flyers(RAW_DIR)
df1.to_parquet(STAGE1, index=False)

df2 = run_phase2(df1)
df2.to_parquet(STAGE2, index=False)
df2.head(2000).to_csv(PREVIEW, index=False)

print(f"✅  Stage-2 rows: {len(df2):,}  →  {STAGE2}")
print(df2.head())


