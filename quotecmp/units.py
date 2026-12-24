"""Unit-of-measure parsing.

Supplier quotes arrive priced per piece, per 1,000 pieces, per box of 500,
per kg, per tonne...  Everything downstream wants a price per *base unit*
(the unit the RFQ is written in), so this module turns a messy uom string
into (kind, factor):

    kind = "count"  -> factor = how many base units the quoted price covers
    kind = "mass"   -> factor = how many kilograms the quoted price covers

Examples
    "pcs"              -> ("count", 1.0)
    "per 1,000 pcs"    -> ("count", 1000.0)
    "box of 500"       -> ("count", 500.0)
    "kg"               -> ("mass", 1.0)
    "per tonne"        -> ("mass", 1000.0)
"""

from __future__ import annotations

import re

COUNT_WORDS = {
    "pc", "pcs", "piece", "pieces", "each", "ea", "unit", "units", "no",
    "nos", "qty", "off", "item", "set", "sets",
}

MASS_WORDS = {
    "kg": 1.0, "kgs": 1.0, "kilo": 1.0, "kilos": 1.0, "kilogram": 1.0,
    "kilograms": 1.0, "g": 0.001, "gram": 0.001, "grams": 0.001,
    "t": 1000.0, "ton": 1000.0, "tons": 1000.0, "tonne": 1000.0,
    "tonnes": 1000.0, "mt": 1000.0,
}

# "box of 500", "carton(250)", "pack of 100", "drum of 200"
PACK_RE = re.compile(
    r"\b(?:box|boxes|carton|cartons|pack|packs|package|bag|bags|drum|drums|"
    r"pallet|pallets|roll|rolls|case|cases|bundle|bundles|pk)\b"
    r"\s*(?:of|\(|:)?\s*([\d,\.]+)",
    re.I,
)

NUM_RE = re.compile(r"([\d][\d,\.]*)")


def _num(text: str) -> float:
    return float(text.replace(",", "").strip())


def parse_uom(text: str | None, pack_qty: float | None = None) -> tuple[str, float]:
    """Return (kind, factor) for a uom string.

    ``pack_qty`` is the numeric pack-size column many sheets carry separately;
    it is used when the uom string names a container without a number
    ("box", "carton") or is a bare count word.
    """
    if text is None:
        text = ""
    raw = str(text).strip()
    low = raw.lower().replace("\u00a0", " ")

    if not low:
        return ("count", float(pack_qty) if pack_qty else 1.0)

    # Explicit container with an embedded size: "box of 500", "per carton(250)"
    m = PACK_RE.search(low)
    if m:
        return ("count", _num(m.group(1)))

    # Bare container word, size supplied in its own column
    if re.search(r"\b(box|carton|pack|bag|drum|pallet|roll|case|bundle|pk)\b", low):
        if pack_qty:
            return ("count", float(pack_qty))
        raise ValueError(f"uom {raw!r} names a container but no pack size is given")

    # Mass units, optionally scaled: "per tonne", "1000 kg"
    words = re.findall(r"[a-z]+", low)
    for w in words:
        if w in MASS_WORDS:
            scale = 1.0
            nums = NUM_RE.findall(low)
            if nums:
                # "1000 kg" means the price covers 1000 kg
                scale = _num(nums[0])
                if scale <= 0:
                    scale = 1.0
            return ("mass", MASS_WORDS[w] * scale)

    # Count units, optionally scaled: "per 1,000 pcs", "1000"
    if any(w in COUNT_WORDS for w in words) or not words:
        nums = NUM_RE.findall(low)
        if nums:
            factor = _num(nums[0])
            if factor <= 0:
                factor = 1.0
            return ("count", factor)
        return ("count", float(pack_qty) if pack_qty else 1.0)

    raise ValueError(f"unrecognised unit of measure: {raw!r}")
