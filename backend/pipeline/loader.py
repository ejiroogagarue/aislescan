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
import re 

# ──────────────────────────────────────────────────────────
# 1️.) CONSTANTS / REGEX
# ──────────────────────────────────────────────────────────
ALLOWED_CATEGORIES = (
    "produce", "meat", "seafood","dairy","bakery",
    "frozen", "snacks", "beverages", "pantry", "deli"
)

RAW_PATTERN = re.compile(r"(.+?)_products_", re.I)  # -> store name

# Positive food heuristics (rescues rows with bad categories) 
FOOD_REGEX = re.compile(
    r"\b(apple|banana|bread|milk|cheese|yogurt|beef|chicken|rice|pasta|"
    r"juice|water|coffee|tea|chips?|cookie|lettuce|broccoli|butter|ice ?cream)\b",
    re.I,
)

# Units suggest it’s a sellable food item (size pattern)

SIZE_REGEX = re.compile(r"\d+(?:\.\d+)?\s?(?:g|kg|ml|l|lb|ct)\b", re.I)

# Negative keywords – anything that immediately disqualifies the row

NONFOOD_REGEX = re.compile(
    r"\b(diaper|detergent|shampoo|garbage\s?bag|q[- ]?tips?|gift\s*card|"
    r"scene\+|optimum|pads?|sand|toy|tv|electronics?|hair\s?colour|wipes?)\b",
    re.I,
)

# Categories that always mean “non-food” even if the row looks edible
BAD_CATEGORIES = {"hba", "pet supplies", "pharmacy", "baby needs"}

# ──────────────────────────────────────────────────────────
# 2️ HELPER FUNCTIONS
# ──────────────────────────────────────────────────────────

def _category_ok(cat: str | float) -> bool:
    if not isinstance(cat, str):
        return False 
    cat_lower = cat.lower()
    return any(tok in cat_lower for tok in ALLOWED_CATEGORIES)

def _is_edible_row(row:pd.Series) -> bool:
    """
    Combined whitelist/blacklist logic.
    Returns True if we believe the row is an edible food or drink.
    """
    text = f"{row.get('name', '')} {row.get('description', '')}".lower()
    
    #blacklist first 
    if NONFOOD_REGEX.search(text):
        return False 
    
    #whitelist heuristics 
    cat_good = _category_ok(str(row.get("categories", "")))
    kw_good = bool(FOOD_REGEX.search(text))
    size_good = bool(SIZE_REGEX.search(text))
    
    return cat_good or kw_good or size_good


# ──────────────────────────────────────────────────────────
#  3 MAIN LOADER
# ──────────────────────────────────────────────────────────

def load_weekly_flyers(raw_dir: str | Path) -> pd.DataFrame:
    """
    Read every *_products_*.csv in `raw_dir`, attach a `store` column,
    apply Phase-1 filters, and return one concatenated DataFrame.
    """
    raw_dir = Path(raw_dir)
    if not raw_dir.exists():
        raise FileNotFoundError(f"Raw directory not found: {raw_dir}")
    
    dfs: list[pd.DataFrame] = []
    
    for csv_path in raw_dir.glob("*_products_*.csv"):
        match = RAW_PATTERN.search(csv_path.name)
        if not match: 
            continue # skip unknown naming 
        store = match.group(1).title() # e.g. "walamrt" -> "Walmart"
        
        
        df = pd.read_csv(csv_path)
        if df.empty:
            continue
        
        df["store"] = store 
        
        # Normalise column-name access 
        colmap = {c.lower(): c for c in df.columns}
        item_type_col = colmap.get("item_type", "item_type")
        price_col = colmap.get("price_text", "price_text")
        category_col = colmap.get("categories", "categories")
        
        if item_type_col not in df.columns or price_col not in df.columns:
            raise KeyError(f"Expected columns missing in {csv_path.name}")
        
        # --- structural filter -----------------------
        df = df[df[item_type_col] == 1] # real items 
        df = df[df[price_col].astype(str).str.contains(r"\d")]  # has price 
        df =df[df["name"].notna() & df["name"].str.strip().ne("")] # has name 
        
        # --- content filter (combined) -------------
        df = df[df.apply(_is_edible_row, axis=1)]
        
        dfs.append(df)
        
    
    if not dfs:
        raise RuntimeError("No flyer rows passed Pahse-1 filters.")
    
    combined = pd.concat(dfs, ignore_index=True)
    return combined
        
        
        
    
    
    
# def _passes_category_gate(cat: str | float) -> bool: 
#     """
#     Returns True if the store-supplied category appears to be food/drink.
#     We treat NaN or empty strings as *not* passing (conservative).
#     """
#     if not isinstance(cat, str):
#         return False 
#     cat_lower = cat.lower()
#     return any(tok in cat_lower for tok in ALLOWED_CATEGORIES)

# def load_weekly_flyers(raw_dir: str | Path) -> pd.DataFrame:
#     """
#     Read every *_products_*.csv in `raw_dir`, add a `store` column,
#     filter to item_type == 1 and allowed categories , then return one 
#     concatenated DataFrame.
#     """
#     raw_dir = Path(raw_dir)
#     if not raw_dir.exists():
#         raise FileNotFoundError(f"Raw directory not found: {raw_dir}")
    
#     dfs = []
#     for csv_path in raw_dir.glob("*_products_*.csv"):
#         store_match = RAW_PATTERN.search(csv_path.name)
#         if not store_match:
#             # Skip unrecognised filenames 
#             continue
#         store = store_match.group(1).title() # e.g. "walmart" - "Walmart"
        
#         df = pd.read_csv(csv_path)
#         if df.empty:
#             continue
        
#         df["store"] = store 
#         # Some flyers use different case for column names - normalise: 
#         colmap = {c.lower(): c for c in df.columns}
#         item_type_col = colmap.get("item_type", "item_type")
#         category_col = colmap.get("categories", "categories")
        
#         # Basic guards 
#         if item_type_col not in df.columns:
#             raise KeyError(f"{item_type_col} missing in {csv_path.name}")
        
#         df = df[df[item_type_col] == 1]
#         df = df[df[category_col].apply(_passes_category_gate)]
        
#         dfs.append(df)
        
#     if not dfs:
#         raise RuntimeError("No flyer rows passed the Milestone-1 filters.")
    
#     combined = pd.concat(dfs, ignore_index=True)
#     return combined


