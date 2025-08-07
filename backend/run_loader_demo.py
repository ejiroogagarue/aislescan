from pipeline.loader import load_weekly_flyers
import pandas as pd 

df = load_weekly_flyers("data/raw")

# print("Rows kept:", len(df))
# print(df[["store","name", "categories"]].head())
df.to_parquet("stage1.parquet", index=False)
df= pd.read_parquet("stage1.parquet")
df.to_csv("stage1_preview.csv", index=False)
print("Wrote", len(df), "rows to stage1_preview.csv")
print(df.head())
