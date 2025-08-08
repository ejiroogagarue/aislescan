"""
Milestone 1 - Load all flyer CSVs and keep only edible grocery rows.

Usage
-----
>>> from pipeline.loader import load_weekly_flyers
>>> df = load_weekly_flyers("data/raw")
>>> print(df.head())

"""


from pathlib import Path 
import pandas as pd 
import re , json

# ──────────────────────────────────────────────────────────
# 1️.) CONSTANTS / REGEX
# ──────────────────────────────────────────────────────────
ALLOWED_CATEGORIES = (
    "produce", "meat", "seafood","dairy","bakery",
    "frozen", "snacks", "beverages", "pantry", "deli"
)

BAD_TOKENS = {"hba","pet supplies", "pharmacy", "baby needs"}
BAD_PHRASES = [ "garbage bag", "gift card", "hair colour"]

RAW_REGEX = re.compile(r"(.+?)_products_", re.I)  # -> store name

# Positive food heuristics (rescues rows with bad categories) 
FOOD_REGEX = re.compile(
    r"\b(apple|banana|bread|milk|cheese|yogurt|beef|chicken|rice|pasta|"
    r"juice|water|coffee|tea|chips?|cookie|lettuce|broccoli|butter|ice ?cream)\b",
    re.I,
)

# Units suggest it’s a sellable food item (size pattern)

SIZE_REGEX = re.compile(r"\d+(?:\.\d+)?\s?(?:g|kg|ml|l|lb|ct)\b", re.I)


# ───   LOAD STORE PATCHES (once) ────────────────────────────────────────────
PATCH_FILE = Path(__file__).resolve().parent.parent / "store_patches.json"
if PATCH_FILE.exists():
    STORE_PATCH = json.loads(PATCH_FILE.read_text())
else:
    STORE_PATCH = {}
    
    
# ──────────────────────────────────────────────────────────
# 2️ HELPER FUNCTIONS
# ──────────────────────────────────────────────────────────

def _category_ok(cat_raw: str ) -> bool:
    """
    Accepts flyer strings like "['Grocery','Scene+']" or "Produce".
    Returns True if *any* token is an allowed food section AND none are black-listed.
    """
    toks = [t.strip(" []'\"").lower() for t in cat_raw.split(",") if t.strip(" []'\"")]
    if not toks:
        return False
    if any(tok in BAD_TOKENS for tok in toks):
        return False
    return any(any(allow in tok for allow in ALLOWED_CATEGORIES) for tok in toks)


def _is_edible_row(row, bad_extra:set, blank_cat_ok:bool) -> bool:
    """Combined whitelist / blacklist logic."""
    cat = str(row.get("categories", "")).lower()
    text = f"{row.get('name','')} {row.get('description','')}".lower()
    
   
    # hard blacklist first
    if any(tok in cat  for tok in bad_extra) or \
       any(tok in text for tok in bad_extra) or \
       any(tok in cat  for tok in BAD_TOKENS) or \
       any(p   in cat  for p   in BAD_PHRASES) or \
       any(p   in text for p   in BAD_PHRASES):
        return False 
    
    # keep if category ok OR (food kw and size pattern )
    cat_good = _category_ok(cat) or (blank_cat_ok and not cat.strip(" []"))
    kw_good = bool(FOOD_REGEX.search(text))
    size_good = bool(SIZE_REGEX.search(text))
    return cat_good or (kw_good and size_good)

# ──────────────────────────────────────────────────────────
#  3 MAIN LOADER
# ──────────────────────────────────────────────────────────

def load_weekly_flyers(raw_dir: str | Path, preview_out: str | Path| None = None) -> pd.DataFrame:
    """
    Read every *_products_*.csv in `raw_dir`, attach a `store` column,
    apply Phase-1 filters, and return one concatenated DataFrame.
    """
    raw_dir = Path(raw_dir)
    
    dfs = []
    for csv_path in raw_dir.glob("*_products_*.csv"):
        m = RAW_REGEX.search(csv_path.name)
        if not m:
            continue
        store = m.group(1).title()
        
        df = pd.read_csv(csv_path)
        if df.empty:
            continue
        df["store"] = store
        
        # column aliases
        cols = {c.lower(): c for c in df.columns}
        item_col = cols.get("item_type", "item_type")
        price_col = cols.get("price_text", "price_text")
        
        df = df[df[item_col] == 1]
        df = df[df[price_col].astype(str).str.contains(r"\d")]
        df = df[df["name"].notna() & df["name"].str.strip().ne("")]
        
        patch = STORE_PATCH.get(store, {})
        bad_extra = set(patch.get("extra_bad_categories", []))
        blank_ok = bool(patch.get("blank_category_ok", False))
        df = df[df.apply(_is_edible_row, axis=1,
                         bad_extra=bad_extra,
                         blank_cat_ok=blank_ok)]
        dfs.append(df)
        
    if not dfs:
        raise RuntimeError("No flyer rows passed Phase-1 filters.")
    
    combined = pd.concat(dfs, ignore_index=True)
    if preview_out:
        combined.to_parquet(preview_out, index=False)
    return combined