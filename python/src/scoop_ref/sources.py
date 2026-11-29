"""Fetch and parse the original published sources, for live comparison with reference-data.

- National Academies DRI summary tables, NCBI Bookshelf NBK545442 (Appendix J of the 2019
  Sodium and Potassium report): RDA/AI, UL, CDRR and AMDR tables.
- USDA FoodData Central search API: nutrient ids and unit names as USDA publishes them.

Standard library only. Network errors propagate: if a source is down, the live tests fail.
"""
from __future__ import annotations

import html
import json
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Optional

USER_AGENT = "scoop-ref-source-check/0.1 (+https://github.com/kris-randen/Scoop)"
NCBI_TABLE = "https://www.ncbi.nlm.nih.gov/books/NBK545442/table/{table}/?report=objectonly"

# table id -> kind of values it holds
NASEM_TABLES = {
    "appJ_tab2": "TARGET",   # RDA/AI, vitamins
    "appJ_tab3": "TARGET",   # RDA/AI, elements
    "appJ_tab4": "TARGET",   # RDA/AI, water and macronutrients
    "appJ_tab7": "CDRR",     # sodium CDRR
    "appJ_tab8": "UL",       # UL, vitamins
    "appJ_tab9": "UL",       # UL, elements
}

# Column header keyword -> nutrient id. Order matters: first match wins.
COLUMN_KEYWORDS = [
    ("vitamin a", "vitamin_a"), ("vitamin c", "vitamin_c"), ("vitamin d", "vitamin_d"),
    ("vitamin e", "vitamin_e"), ("vitamin k", "vitamin_k"), ("thiamin", "thiamin"),
    ("riboflavin", "riboflavin"), ("niacin", "niacin"), ("vitamin b6", "vitamin_b6"),
    ("vitamin b 6", "vitamin_b6"), ("folate", "folate"), ("vitamin b12", "vitamin_b12"),
    ("vitamin b 12", "vitamin_b12"), ("pantothenic", "pantothenic_acid"), ("biotin", "biotin"),
    ("choline", "choline"), ("calcium", "calcium"), ("chromium", "chromium"), ("copper", "copper"),
    ("fluoride", "fluoride"), ("iodine", "iodine"), ("iron", "iron"), ("magnesium", "magnesium"),
    ("manganese", "manganese"), ("molybdenum", "molybdenum"), ("phosphorus", "phosphorus"),
    ("selenium", "selenium"), ("zinc", "zinc"), ("potassium", "potassium"), ("sodium", "sodium"),
    ("chloride", "chloride"), ("total water", "water"), ("water", "water"),
    ("carbohydrate", "carbohydrate"), ("total fiber", "fiber"), ("fiber", "fiber"),
    ("linoleic", "linoleic_acid"),  # see _column_nutrient: alpha-linolenic is checked first
    ("fat", "total_fat"), ("protein", "protein"),
]
SKIP_COLUMNS = ("arsenic", "boron", "nickel", "silicon", "vanadium", "sulfate", "carotenoid", "life stage")

UNIT_POWER = {"ug": -6, "µg": -6, "μg": -6, "mcg": -6, "mg": -3, "g": 0, "l": 3}


def fetch_text(url: str, timeout: float = 60) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", errors="replace")


# ------------------------------------------------------------------ HTML table parsing
class _TableParser(HTMLParser):
    """Collect rows of the first <table>: each cell as (text, text_without_superscripts, colspan)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[list[tuple[str, str, int]]] = []
        self.in_table = 0
        self.cell: Optional[list] = None
        self.sup = 0
        self.row: Optional[list] = None
        self.in_head = False
        self.head_rows = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self.in_table += 1
        elif not self.in_table:
            return
        elif tag == "thead":
            self.in_head = True
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = ["", "", int(a.get("colspan") or 1)]
        elif tag == "sup":
            self.sup += 1
        elif tag == "br" and self.cell is not None:
            self.cell[0] += " "; self.cell[1] += " "

    def handle_endtag(self, tag):
        if not self.in_table:
            return
        if tag == "table":
            self.in_table -= 1
        elif tag == "thead":
            self.in_head = False
        elif tag == "sup":
            self.sup = max(0, self.sup - 1)
        elif tag in ("td", "th") and self.cell is not None and self.row is not None:
            full, nosup, span = self.cell
            self.row.append((" ".join(full.split()), " ".join(nosup.split()), span))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.rows.append(self.row)
                if self.in_head:
                    self.head_rows += 1
            self.row = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell[0] += data
            if not self.sup:
                self.cell[1] += data


@dataclass(frozen=True)
class SourceValue:
    table: str
    nutrient_id: str
    life_stage_id: str
    kind: str  # RDA | AI | UL | CDRR
    value: Optional[float]  # in the nutrient's catalog unit; None = ND
    raw: str


def _column_nutrient(header: str) -> Optional[str]:
    h = header.lower().replace("-", " ").replace("–", " ")
    h = re.sub(r"\s+", " ", h)
    if any(s in h for s in SKIP_COLUMNS):
        return None
    if "linolenic" in h:
        return "alpha_linolenic_acid"
    for kw, nid in COLUMN_KEYWORDS:
        if kw in h:
            return nid
    return None


def _column_unit(header: str) -> Optional[str]:
    m = re.search(r"\(([^)]*?)(?:/d(?:ay)?)?\)", header)
    if not m:
        return None
    u = m.group(1).strip().lower().split()[0] if m.group(1).strip() else ""
    u = u.replace("/d", "")
    return u if u in UNIT_POWER else None


SECTION = {"infants": "infant", "children": "child", "males": "male", "females": "female",
           "pregnancy": "pregnancy", "lactation": "lactation"}


def _life_stage(section: Optional[str], label: str) -> Optional[str]:
    """Map a section ('Males') and an age label ('19–30 y', '> 70 y', '≤18 y') to a life_stage_id."""
    lab = label.replace("–", "-").replace("—", "-").replace(" ", "").lower()
    if not section:
        return None
    nums = [int(x) for x in re.findall(r"\d+", lab)]
    if section == "infant":
        if "mo" in lab and nums:
            return "infant_0_6m" if nums[0] == 0 else "infant_7_12m"
        return None
    if section == "child":
        return {1: "child_1_3y", 4: "child_4_8y"}.get(nums[0]) if nums else None
    if not nums:
        return None
    if ">" in lab or "+" in lab:
        return f"{section}_gt70y" if section in ("male", "female") else None
    if "≤" in lab or "<=" in lab or (nums[0] == 18 and len(nums) == 1):
        return f"{section}_14_18y"
    band = {9: "9_13y", 14: "14_18y", 19: "19_30y", 31: "31_50y", 51: "51_70y"}.get(nums[0])
    return f"{section}_{band}" if band else None


def _number(text: str) -> tuple[Optional[float], bool, bool]:
    """Parse a table cell -> (value or None for ND, is_ai (asterisk), parsed_ok)."""
    t = text.replace(" ", "").replace("\xa0", "").strip()
    is_ai = "*" in t
    t = t.replace("*", "").strip()
    if t.upper().startswith("ND"):
        return None, is_ai, True
    t = re.sub(r"(?<=\d)[ ,](?=\d{3}\b)", "", t)
    m = re.match(r"^(\d+(?:\.\d+)?)", t)
    if not m:
        return None, is_ai, False
    return float(m.group(1)), is_ai, True


CDRR_GROUPS = {
    "children 1-3": ["child_1_3y"],
    "children 4-8": ["child_4_8y"],
    "9-13": ["male_9_13y", "female_9_13y"],
    "14-18": ["male_14_18y", "female_14_18y"],
    "19": [f"{s}_{b}" for s in ("male", "female") for b in ("19_30y", "31_50y", "51_70y", "gt70y")],
}


def parse_cdrr_table(page: str) -> list[SourceValue]:
    """appJ_tab7 is prose-like: 'Sodium | Children, 1–3 y | Reduce intakes if above 1,200 mg/day'."""
    p = _TableParser()
    p.feed(page)
    out: list[SourceValue] = []
    for r in p.rows:
        text = " | ".join(c[1] for c in r)
        norm = re.sub(r"[\u2013\u2014\u2212]", "-", text).lower().replace(" ", "")
        m = re.search(r"above(\d[\d,\s]*)mg", re.sub(r"[\u2013\u2014\u2212]", "-", text).lower().replace(" ", ""))
        if not m:
            continue
        value = float(m.group(1).replace(",", ""))
        if "children" in norm and "1-3" in norm:
            key = "children 1-3"
        elif "children" in norm and "4-8" in norm:
            key = "children 4-8"
        elif "9-13" in norm:
            key = "9-13"
        elif "14-18" in norm:
            key = "14-18"
        elif "19" in norm:
            key = "19"
        else:
            continue
        for stage in CDRR_GROUPS[key]:
            out.append(SourceValue("appJ_tab7", "sodium", stage, "CDRR", value, text))
    return out


def parse_nasem_table(table_id: str, page: str, catalog_units: dict[str, str]) -> list[SourceValue]:
    kind = NASEM_TABLES[table_id]
    if kind == "CDRR":
        return parse_cdrr_table(page)
    p = _TableParser()
    p.feed(page)
    rows = p.rows
    if not rows:
        raise ValueError(f"{table_id}: no table rows found")
    # Header: expand colspans, then take the last header row that names nutrients (with unit fallbacks
    # from earlier header rows stacked per column).
    head_n = p.head_rows or 1
    width = max(sum(c[2] for c in r) for r in rows)
    stacked = [""] * width
    for r in rows[:head_n]:
        col = 0
        for full, _nosup, span in r:
            for k in range(span):
                if col + k < width:
                    stacked[col + k] = (stacked[col + k] + " " + full).strip()
            col += span
    columns = [(_column_nutrient(h), _column_unit(h), h) for h in stacked]

    out: list[SourceValue] = []
    section: Optional[str] = None
    for r in rows[head_n:]:
        cells = []
        for full, nosup, span in r:
            cells.extend([(full, nosup)] * span)
        label = cells[0][1] if cells else ""
        rest = [c for c in cells[1:] if c[1].strip()]
        lower = label.lower().strip()
        if lower.split(" ")[0] in SECTION and not rest:
            section = SECTION[lower.split(" ")[0]]
            continue
        # some tables put the section in the label: "Males 19–30 y"
        first = lower.split(" ")[0] if lower else ""
        if first in SECTION:
            section = SECTION[first]
        stage = _life_stage(section, label)
        if not stage:
            continue
        for (nid, unit, header), (full, nosup) in zip(columns[1:], cells[1:]):
            if not nid or not nosup.strip():
                continue
            val, is_ai, ok = _number(nosup)
            if not ok:
                continue
            if val is not None and unit and nid in catalog_units:
                cat = catalog_units[nid].lower()
                exp = UNIT_POWER[unit] - UNIT_POWER.get(cat, UNIT_POWER[unit])
                val = round(val * 10 ** exp, 9)
            k = kind if kind != "TARGET" else ("AI" if is_ai else "RDA")
            out.append(SourceValue(table_id, nid, stage, k, val, full))
    return out


def nasem_values(catalog_units: dict[str, str]) -> list[SourceValue]:
    vals: list[SourceValue] = []
    for t in NASEM_TABLES:
        vals.extend(parse_nasem_table(t, fetch_text(NCBI_TABLE.format(table=t)), catalog_units))
    return vals


# ------------------------------------------------------------------ USDA FoodData Central
FDC_SEARCH = "https://api.nal.usda.gov/fdc/v1/foods/search"
FDC_FOODS = ["Carrots, raw", "Arugula, raw", "Sugars, granulated", "Spinach, raw",
             "Egg, whole, raw, fresh", "Nuts, almonds", "Milk, whole, 3.25% milkfat, with added vitamin D",
             "Fish, salmon, Atlantic, farmed, raw"]


def fdc_api_key() -> str:
    return os.environ.get("FDC_API_KEY") or "DEMO_KEY"


def fdc_food(description: str, data_type: str = "SR Legacy") -> dict:
    q = urllib.parse.urlencode({"query": description, "dataType": data_type, "pageSize": 10,
                                "api_key": fdc_api_key()})
    data = json.loads(fetch_text(f"{FDC_SEARCH}?{q}"))
    for f in data.get("foods", []):
        if f.get("description") == description:
            return f
    raise LookupError(f"FDC: no exact match for {description!r}")
