"""
Phase-2 helpers - entity & price parsing, unit normalisation, PPU.

All function are pure (no disk I/O) so they can be unit-tested.
"""

from __future__ import annotations
import re, math 
import pandas as pd 

#-----------------------------------------------------------
# Regexes & conversion tables 
#-----------------------------------------------------------

SIZE_PAT   = re.compile(r"(\d+(?:\.\d+)?)\s*[×x]?\s*(\d+(?:\.\d+)?\s*)?(g|kg|ml|l|lb|ct|ea)\b", re.I)
BRAND_PAT  = re.compile(r"^([\w'\-& ]{2,})\s")          # crude but works 90 %
MULTI_PAT  = re.compile(r"(\d+)\s*for\s*\$?(\d+(?:\.\d+)?)", re.I)
PER_LB_PAT = re.compile(r"/lb[^0-9]*(\d+(?:\.\d+)?)", re.I)

LB_TO_G = 453.592
UNIT_MAP = {"kg": 1000.0, "g": 1.0, "l": 1000.0, "ml": 1.0, "lb": LB_TO_G, "ct": 1.0, "ea":1.0}

#-----------------------------------------------------------
# 2.1 PRODUCE PARSER
#-----------------------------------------------------------

def parse_entities(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    keeps , rejects = [], []
    for _, row in df.iterrows():
        text = f"{row['name']} {row.get('description', '')}"
        m = SIZE_PAT.search(text)
        if not m:
            rejects.append(row)
            continue
        
        val1, val2, unit = m.groups()
        qty= float(val1)
        if val2:
            qty *= float(val2)
        unit = unit.lower()
        
        # crude brand split 
        brand_match = BRAND_PAT.match(row['name'])
        brand = brand_match.group(1).strip() if brand_match else ""
        
        keeps.append(
            row.to_dict() | {
                "brand": brand,
                "product_name": row['name'].replace(brand, "").strip(),
                "size_value": qty,
                "size_unit": unit,
            }
        )
    return pd.DataFrame(keeps), pd.DataFrame(rejects)

#----------------------------------------------------
# 2.2 PRICE PARSER 
#----------------------------------------------------
def parse_prices(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    keeps, rejects = [], []
    for _, row in df.iterrows():
        raw = str(row["price_text"])
        bundle_m = MULTI_PAT.search(raw) or MULTI_PAT.search(str(row.get("pre_price_text", "")))
        per_lb_m = PER_LB_PAT.search(str(row.get("post_price_text", "")))
        
        try: 
            if bundle_m:
                n, tot = map(float, bundle_m.groups())
                price_each = tot / n
                price_current = round(price_each, 2)
                price_type = "bunlde"
                sale_details = bundle_m.group(0)
            else:
                price_current = float(raw)
                price_type = "each"
                sale_details = ""
            # by-weight info is just parked in sale_details for now
            if per_lb_m:
                sale_details += f" | {per_lb_m.group(0)}"
        except ValueError:
            rejects.append(row)
            continue
        
        keeps.append(
            row.to_dict() | {
                "price_current": price_current,
                # Phase-1 has no original price; fill later when available 
                "price_original": None,
                "is_on_sale": bool(sale_details),
                "sales_details": sale_details.strip(),
                "price_type": price_type,
            }
        )
    return pd.DataFrame(keeps), pd.DataFrame(rejects)

#----------------------------------------------------
# 2.3 UNIT NORMALISER & 2.4 PPU
#----------------------------------------------------
def normalise_units(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    keeps, rejects = [], []
    for _, row in df.iterrows():
        unit = row["size_unit"].lower()
        if unit not in UNIT_MAP:
            rejects.append(row)
            continue
        canon_val = row["size_value"] * UNIT_MAP[unit] #grams or ml or ea
        canon_unit = "g" if unit in ("g","kg","lb") else ("ml" if unit in ("ml", "l") else "ea")
        keeps.append(row.to_dict() | {"canon_val": canon_val, "canon_unit": canon_unit})
    return pd.DataFrame(keeps), pd.DataFrame(rejects)

def compute_ppu(df: pd.DataFrame) -> pd.DataFrame:
    def _ppu(row):
        denom = 100 if row["canon_unit"] in ("g", "ml") else 1
        return round(row["price_current"] / (row["canon_val"]/ denom),2)
    df['ppu_100'] = df.apply(_ppu, axis=1)
    return df

#----------------------------------------------------
# 2.5 PHASE 2 PIPELINE ORCHESTRATOR
#----------------------------------------------------
def run_phase2(df: pd.DataFrame) -> pd.DataFrame:
    """
    Run the complete Phase 2 pipeline: parse entities, parse prices, 
    normalize units, and compute price per unit.
    
    Args:
        df: DataFrame from Phase 1
        
    Returns:
        DataFrame with all Phase 2 processing applied
    """
    # Step 1: Parse entities (extract brand, product name, size)
    df, rej1 = parse_entities(df)
    
    # Step 2: Parse prices (extract current price, sale details)
    df, rej2 = parse_prices(df)
    
    # Step 3: Normalize units (convert to canonical units)
    df, rej3 = normalise_units(df)
    
    # Step 4: Compute price per unit
    df = compute_ppu(df)
    
    return df
