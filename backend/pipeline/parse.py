from __future__ import annotations
import re 
from typing import Tuple
import math 
import pandas as pd 

#---------------------------------
# Regex & constants 
#---------------------------------
# size patterns like "750 g", "1kg", "473 mL","2 L","6 ct","6 x 60 g","12pk"

SIZE_SIMPLE_RE = re.compile(r"(?P<val>\d+(?:\.\d+)?)\s*(?P<unit>kg|g|l|ml|lb|oz|ct|pk|ea)\b", re.I)
SIZE_MULTIPACK_RE = re.compile(
    r"(?P<count>\d+)\s*[x×]\s*(?P<val>\d+(?:\.\d+)?)\s*(?P<unit>g|ml|oz)\b", re.I
)
# Loose range like "425-500 mL" → capture lower & upper; we’ll average for now (simple!)
SIZE_RANGE_RE = re.compile(
    r"(?P<low>\d+(?:\.\d+)?)\s*[-–]\s*(?P<high>\d+(?:\.\d+)?)\s*(?P<unit>kg|g|l|ml|lb|oz|ct|pk)\b",
    re.I,
)

# Multi-buy "3 for 8.00" or "2/$7" or odd "3/,5.00"
MULTIBUY_FOR_RE = re.compile(r"(?P<n>\d+)\s*(?:for|\/)\s*\$?\s*(?P<total>\d+(?:[\.,]\d+)?)", re.I)

# Simple price like "$4.99" or "4.99"
PRICE_SIMPLE_RE = re.compile(r"\$?\s*(?P<p>\d+(?:\.\d+)?)")

# per-weight flags in surrounding fields
PER_LB_RE = re.compile(r"/\s*lb\b", re.I)
PER_KG_RE = re.compile(r"/\s*kg\b", re.I)

# brand cleanups
BRAND_SUFFIXES_RE = re.compile(r"[®™]+$")
PROMO_JUNK_RE = re.compile(r"\b(selected varieties?|assorted|varieties)\b", re.I)

STORE_BRANDS = [
    "Compliments", "no name", "No Name", "President's Choice", "PC", "PC®",
    "Great Value", "Your Fresh Market", "Farm Boy", "Kirkland"  # add as we learn
]

LB_TO_KG = 0.45359237
OZ_TO_G = 28.349523125


#-----------------------------------
# Helpers 
#-----------------------------------

def _first_nonempty(*vals):
    for v in vals:
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None

def _clean_brand(b: str | None) -> str | None:
    if not b or not isinstance(b, str):
        return None 
    b = BRAND_SUFFIXES_RE.sub("", b).strip()
    return b or None

def _infer_brand_from_name(name: str | None) -> str | None:
    if not name:
        return None
    for sb in STORE_BRANDS:
        if sb.lower() in name.lower():
            return _clean_brand(sb)
    # Very light heuristic: if apostrophe word at start, treat as brand (e.g., "CHAPMAN'S ...")
    m = re.match(r"^\s*([A-Za-z][\w’']+)", name)
    if m:
        guess = m.group(1)
        # avoid generic words like "Lean", "Seedless", etc.
        if guess.lower() not in {"lean", "seedless", "fresh", "frozen"}:
            return _clean_brand(guess)
    return None 

def _strip_brand_and_size_from_name(name: str, brand: str | None) -> str:
    s = name 
    if brand:
        # remove brand prefix if present
        s = re.sub(rf"^\s*{re.escape(brand)}\s+", "", s, flags=re.I)
    # remove obvious size tokens from end
    s = SIZE_MULTIPACK_RE.sub("", s)
    s = SIZE_RANGE_RE.sub("", s)
    s = SIZE_SIMPLE_RE.sub("", s)
    # remove promo filler
    s = PROMO_JUNK_RE.sub("", s)
    # collapse spaces
    return re.sub(r"\s{2,}", " ", s).strip(" -–")

def _parse_size_from_text(text: str) -> tuple[float | None, str | None]:
    # 1) multipack first: "6 x 60g"
    m = SIZE_MULTIPACK_RE.search(text)
    if m: 
        count = float(m.group("count"))
        val = float(m.group("val"))
        unit = m.group("unit").lower()
        total_val = count * val
        return total_val, unit
    
    # 2) range "425-500 mL" -> average 
    m = SIZE_RANGE_RE.search(text)
    if m:
        low = float(m.group("low"))
        high = float(m.group("high"))
        unit = m.group("unit").lower()
        return (low + high) / 2.0, unit
    
    # 3) simple "750 g"
    m = SIZE_SIMPLE_RE.search(text)
    if m:
        return float(m.group("val")), m.group("unit").lower()
    
    return None, None 

def _parse_per_weight(price_text: str, pre: str | None, post: str | None) -> str | None:
    blob = " ".join([str(price_text or ""), str(pre or ""), str(post or "")])
    if PER_LB_RE.search(blob):
        return "lb"
    if PER_KG_RE.search(blob):
        return "kg"
    return None 

def _to_canonical(val: float, unit: str) -> tuple[float, str, str]:
    """
    Return (canon_val, canon_unit, kind)
    kind -> {"solid", "liquid", "each"}
    canon_unit for solids -> "g", liquids -> "ml", each -> "ea"
    """
    u = unit.lower()
    if u in {"kg"}:
        return val * 1000.0, "g", "solid"
    if u in {"g"}:
        return val, "g", "solid"
    if u in {"lb"}:
        return val * LB_TO_KG * 1000.0, "g", "solid"
    if u in {"oz"}:
        return val * OZ_TO_G, "g", "solid"
    if u in {"l"}:
        return val * 1000.0, "ml", "liquid"
    if u in {"ml"}:
        return val, "ml", "liquid"
    if u in {"ct", "pk", "ea"}:
        return val, "ea", "each"
    # fallback treat unknown as each 
    return val, "ea", "each"

def _safe_float(s) -> float | None:
    try: 
        s = str(s).replace(",", "").strip()
        return float(s)
    except Exception:
        return None 


#-----------------------------------
# Public API 
#-----------------------------------
def parse_entities(df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Add: name_orig, brand_std, product-name, size_value, size_unit
    Does NOT drop anything. Returns (kept_df, rejects_df) where rejects 
    are tows with neither a brand guess nor any size parsed (for inspection).
    """
    out = df.copy()
    out["name_orig"] = out.get("name")
    # choose text blob to parse size from: prefer name; fall back to description
    text = (out.get("name").fillna("") + " " + out.get("description", "").fillna("")).str.strip()
    
    # brand 
    brand_from_col = out.get("brand").apply(_clean_brand) if "brand" in out.columns else None 
    inferred = text.apply(_infer_brand_from_name)
    out["brand_std"] = brand_from_col.fillna(inferred) if brand_from_col is not None else inferred
    
    #size 
    sizes = text.apply(lambda t: _parse_size_from_text(t))
    out["size_value"] = [v for v, u in sizes]
    out["size_unit"] = [u for v, u in sizes]
    
    # product_name (strip brand + size tokens from name )
    out["product_name"] = out["name"].fillna("").astype(str)
    mask_have_name = out["product_name"].ne("")
    out.loc[mask_have_name, "product_name"] = [
                _strip_brand_and_size_from_name(n, b) for n, b in zip(out.loc[mask_have_name, "product_name"], out.loc[mask_have_name, "brand_std"])
    ]
    
    # rejects: nothing to parse at all (no numeric price will be handles in parse_prices)
    rej = out[(out["brand_std"].isna()) & (out["size_value"].isna())].copy()
    
    return out, rej 


def parse_prices(df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Add: price_current, price_original, is_on_sale, sale_details, price_is_per {None, 'each', 'lb', 'kg'}
    We inspect price_text plus pre/post fields.
    """
    out = df.copy()
    
    price_text = out.get("price_text", "").astype(str)
    pre = out.get("pre_price_text","")
    post = out.get("post_price_text", "")
    orig = out.get("original_price",None)
    
    # default column shells 
    out["price_current"] = pd.NA
    out["price_original"] = pd.NA
    out["is_on_sale"] = False 
    out["sale_details"] = out.get("sale_story", "").fillna("")
    out["price_is_per"] = None # "each", 'lb", "kg"
    
    # detect per-weight flags 
    per_units = [_parse_per_weight(pt, pr, po) for pt , pr, po in zip(price_text, pre, post)]
    out["price_is_per"] = ["lb" if u == "lb" else ("kg" if u == "kg" else "each") for u in per_units]
    
    
    def _parse_row(pt: str, pr: str, po: str, op):
        # 1) multi-buy
        pt_norm = pt.replace("/", "/$") # handle "3/, 5.00" -> "3/$5.00"
        m = MULTIBUY_FOR_RE.search(pt_norm)
        if not m and isinstance(pr, str):
            m = MULTIBUY_FOR_RE.search(pr)
        if not m and isinstance(po, str):
            m = MULTIBUY_FOR_RE.search(po)
        if m: 
            n = int(m.group("n"))
            total = float(m.group("total").replace(",","."))
            unit_price = total/ max(n, 1)
            return unit_price, _safe_float(op), True, f"{n} for ${total:.2f}"
        
        # 2) plain price number in price_text 
        m = PRICE_SIMPLE_RE.search(pt)
        if m: 
            return _safe_float(m.group("p")), _safe_float(op), bool(op) and _safe_float(op) != _safe_float(m.group("p")), ""
        
        # 3 ) percentage off like "50% OFF"
        if "%" in pt and (op := _safe_float(op)):
            m2 = re.search(r"(\d+(?:\.\d+)?)\s*%", pt)
            if m2:
                pct = float(m2.group(1)) / 100.0
                newp = round(op * (1 - pct), 2)
                return newp, op, True, pt
            
        # 4) nothing useful 
        return None, _safe_float(op), False, pt
    
    rows = [_parse_row(pt, pr, po, op) for pt, pr, po, op in zip(price_text, pre, post , orig)]
    out["price_current"] = [r[0] for r in rows]
    out["price_original"] = [r[1] for r in rows]
    out["is_on_sale"] = [r[2] for r in rows]
    # keep existing sale_details if present, else from parser 
    parsed_details = [r[3] for r in rows]
    out["sale_details"] = out["sale_details"].mask(out["sale_details"].eq(""), parsed_details)
    
    rej = out[out["price_current"].isna()].copy()
    return out, rej

def normalise_units(df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Convert size_value/size_unit to canonical:
      solids -> g, liquids -> ml, each -> ea
    Add: canon_val, canon_unit, canon_kind ∈ {'solid','liquid','each'}
    Also compute per-weight PPU from price_is_per if size missing.
    """
    out = df.copy()
    
    # canonical size for rows that have sizes 
    canon = out.apply(
        lambda r: _to_canonical(r["size_value"], r["size_unit"])
        if pd.notna(r.get("size_value")) and isinstance(r.get("size_unit"), str)
        else (None, None, None),
        axis=1,
        result_type="expand",
    )
    out[["canon_val", "canon_unit","canon_kind"]] = canon 
    
    # fallback: if we have a per-weight price(lb/kg) but no canon size,
    # leave size NaN; we'll still be able to compute PPU from per-weight.
    rej = out[pd.isna(out["canon_val"]) & out["price_current"].notna() & (out["price_is_per"].isin(["lb","kg"])) == False].copy()
    
    return out, rej 

def compute_ppu(df: pd.DataFrame) -> pd.DataFrame:
    """
     Compute PPU as:
      - if canon_unit in {'g','ml'}: price per 100 canonical units → ppu_100
      - if 'ea': price each → ppu_100 = price_current (semantic: per item)
      - if price_is_per == 'lb' or 'kg': convert to per-100g
    Add: ppu_100
    """
    out = df.copy()
    out["ppu_100"] = pd.NA 
    
    # case A: we have a canonical size (g/ml/ea)
    has_canon = out["canon_unit"].isin(["g", "ml", "ea"])
    def _ppu_row(r):
        pc = r.get("price_current")
        if pc is None or (isinstance(pc, float) and (math.isnan(pc))):
            return None 
        
        # from per-weight flag (no size)
        if pd.isna(r.get("canon_unit")) and r.get("price_is_per") in {"lb","kg"}:
            if r["price_is_per"] == "lb":
                per_kg = float(pc) / LB_TO_KG # $/lb -> $/kg (divide by 0.453592)
            else:
                per_kg = float(pc)
            return round(per_kg / 10.0, 4) # $ per 100 g
        
        #from canonical size 
        cu = r.get("canon_unit")
        cv = r.get("canon_val")
        if cu == "ea":
            return round(float(pc), 4) # per item 
        if cu in {"g", "ml"} and cv and cv > 0:
            return round(float(pc) * (100.0 / float(cv)), 6)
        return None 
    
    out.loc[:,"ppu_100"] = out.apply(_ppu_row, axis=1)
    
    return out 
    
    
    
        
    
    
    
    
        

    