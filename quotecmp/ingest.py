"""Read supplier quote files.

Each supplier sends a file in their own layout.  This module handles the three
shapes that turn up in practice:

  1. CSV with metadata in columns   ("currency", "incoterm", "payment terms"
     repeated on every row)
  2. CSV with a comment header block   (# currency: USD ...) followed by data
  3. XLSX with a "Meta" key/value sheet plus a data sheet

Anything the file does not state can be supplied in ``suppliers.json`` keyed by
file name, so a bare price list still works.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from .model import Item, QuoteLine
from .terms import parse_terms

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
RELNS = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
DOCREL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"

# canonical field -> accepted header spellings
ALIASES: dict[str, tuple[str, ...]] = {
    "supplier": ("supplier", "vendor", "supplier name", "vendor name", "company"),
    "sku": ("sku", "item", "item code", "item no", "item number", "part",
            "part no", "part number", "material", "code", "product code"),
    "description": ("description", "desc", "item description", "product",
                    "product description", "name"),
    "unit_price": ("unit price", "price", "unit price usd", "rate",
                   "price per unit", "unit cost", "price unit"),
    "currency": ("currency", "ccy", "curr"),
    "uom": ("uom", "unit", "u of m", "unit of measure", "uom/price",
            "uom price", "price basis", "per"),
    "pack_qty": ("pack qty", "pack size", "pack", "qty per box",
                 "qty per pack", "units per box"),
    "moq": ("moq", "min order", "minimum order", "min qty", "min order qty",
            "minimum order qty", "minimum quantity", "min order quantity"),
    "tiers": ("tiers", "price breaks", "qty breaks", "quantity breaks",
              "volume pricing", "price tiers"),
    "incoterm": ("incoterm", "incoterms", "delivery terms", "terms of delivery",
                 "trade term"),
    "payment_terms": ("payment terms", "payment", "terms", "payment term"),
    "warranty_months": ("warranty", "warranty months", "warranty period",
                        "warranty (months)", "warranty_months"),
    "freight": ("freight", "freight cost", "shipping", "shipping cost",
                "transport", "transport cost", "carriage"),
    "freight_basis": ("freight basis", "freight type", "shipping basis"),
    "lead_time_days": ("lead time", "lead time days", "delivery days",
                       "lead time (days)", "lead_time_days"),
    "customs": ("customs", "import", "domestic", "customs applicable",
                "cross border"),
}


def _norm_header(h: str) -> str:
    h = (h or "").strip().lower().replace("\u00a0", " ")
    h = re.sub(r"[_\-/]+", " ", h)
    h = re.sub(r"[^a-z0-9 %()]+", " ", h)
    return re.sub(r"\s+", " ", h).strip()


def _map_headers(headers: list[str]) -> dict[str, int]:
    norm = [_norm_header(h) for h in headers]
    mapping: dict[str, int] = {}
    for canon, spellings in ALIASES.items():
        for i, h in enumerate(norm):
            if h in spellings or h.rstrip(" ():") in spellings:
                mapping.setdefault(canon, i)
                break
    return mapping


def _num(value) -> float | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    s = s.replace("\u00a0", "").replace(" ", "")
    for sym in ("$", "€", "£", "EGP", "USD", "EUR", "GBP", "TRY", "SAR", "AED", "¥"):
        s = s.replace(sym, "")
    s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def _parse_tiers(text) -> list[tuple[float, float]]:
    """'1000:0.082; 10000:0.076; 25000:0.071' -> [(1000,0.082), ...]"""
    out: list[tuple[float, float]] = []
    if text is None:
        return out
    for chunk in re.split(r"[;|]", str(text)):
        parts = re.split(r"[:@=]", chunk)
        if len(parts) != 2:
            continue
        q, p = _num(parts[0]), _num(parts[1])
        if q and p:
            out.append((q, p))
    return sorted(out)


# ---------------------------------------------------------------- XLSX (stdlib)

def _xlsx_sheets(path: Path) -> dict[str, list[list[str]]]:
    """Minimal XLSX reader: every sheet as a grid of strings. stdlib only."""
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))

        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        rel_target = {r.get("Id"): r.get("Target") for r in rels}

        sheets: dict[str, list[list[str]]] = {}
        for sh in wb.find("m:sheets", NS):
            title = sh.get("name")
            target = rel_target.get(sh.get(DOCREL), "")
            target = target.lstrip("/")
            if not target.startswith("xl/"):
                target = "xl/" + target
            if target not in names:
                continue
            root = ET.fromstring(z.read(target))
            grid: list[list[str]] = []
            for row in root.iter(f"{{{NS['m']}}}row"):
                cells: dict[int, str] = {}
                for c in row.findall("m:c", NS):
                    ref = c.get("r", "")
                    col_letters = re.match(r"([A-Z]+)", ref)
                    idx = 0
                    if col_letters:
                        for ch in col_letters.group(1):
                            idx = idx * 26 + (ord(ch) - 64)
                        idx -= 1
                    t = c.get("t")
                    v = c.find("m:v", NS)
                    if t == "s" and v is not None:
                        val = shared[int(v.text)]
                    elif t == "inlineStr":
                        is_ = c.find("m:is", NS)
                        val = "".join(x.text or "" for x in is_.iter(f"{{{NS['m']}}}t")) if is_ is not None else ""
                    else:
                        val = v.text if v is not None else ""
                    cells[idx] = (val or "").strip()
                width = max(cells) + 1 if cells else 0
                grid.append([cells.get(i, "") for i in range(width)])
            sheets[title] = grid
        return sheets


def _meta_from_grid(grid: list[list[str]]) -> dict[str, str]:
    meta: dict[str, str] = {}
    for row in grid:
        if len(row) >= 2 and row[0]:
            meta[_norm_header(row[0])] = row[1]
    return meta


def _meta_from_comments(lines: list[str]) -> tuple[dict[str, str], list[str]]:
    meta: dict[str, str] = {}
    rest: list[str] = []
    for line in lines:
        if line.lstrip().startswith("#"):
            body = line.lstrip("#").strip()
            if ":" in body:
                k, v = body.split(":", 1)
                meta[_norm_header(k)] = v.strip()
        else:
            rest.append(line)
    return meta, rest


def _read_csv(path: Path) -> tuple[list[list[str]], dict[str, str]]:
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    meta, rest = _meta_from_comments(lines)
    rows = list(csv.reader(io.StringIO("\n".join(rest))))
    rows = [r for r in rows if any(c.strip() for c in r)]
    return rows, meta


def _read_xlsx(path: Path) -> tuple[list[list[str]], dict[str, str]]:
    sheets = _xlsx_sheets(path)
    meta: dict[str, str] = {}
    data_grid = None
    for title, grid in sheets.items():
        if title.strip().lower() in ("meta", "metadata", "quote info"):
            meta.update(_meta_from_grid(grid))
        elif data_grid is None:
            data_grid = grid
    if data_grid is None:
        data_grid = next(iter(sheets.values()), [])
    return data_grid, meta


def load_quotes(quotes_dir: Path, overrides: dict | None = None) -> list[QuoteLine]:
    overrides = overrides or {}
    lines: list[QuoteLine] = []
    files = sorted(
        p for p in quotes_dir.iterdir()
        if p.is_file() and p.suffix.lower() in (".csv", ".xlsx")
        and not p.name.startswith(".")
    )
    for path in files:
        if path.suffix.lower() == ".xlsx":
            grid, file_meta = _read_xlsx(path)
        else:
            grid, file_meta = _read_csv(path)
        if not grid:
            continue
        headers = grid[0]
        mapping = _map_headers(headers)
        if ("unit_price" not in mapping and "tiers" not in mapping) or "sku" not in mapping:
            raise ValueError(
                f"{path.name}: needs a price (or price-breaks) column and an item/sku column; "
                f"found {headers}"
            )

        ov = {_norm_header(k): v for k, v in overrides.get(path.name, {}).items()}

        def pick(canon: str, row: list[str], meta: dict[str, str], default=None):
            """row value -> file metadata -> suppliers.json override -> default"""
            idx = mapping.get(canon)
            if idx is not None and idx < len(row) and str(row[idx]).strip():
                return row[idx]
            for src in (meta, ov):
                for key in (canon,) + ALIASES.get(canon, ()):
                    if key in src and str(src[key]).strip():
                        return src[key]
            return default

        for row in grid[1:]:
            if not any(str(c).strip() for c in row):
                continue
            sku = str(pick("sku", row, file_meta, "") or "").strip()
            tiers = _parse_tiers(pick("tiers", row, file_meta))
            price = _num(pick("unit_price", row, file_meta))
            if price is None and tiers:
                price = tiers[-1][1]
            if not sku or price is None:
                continue
            customs_raw = str(pick("customs", row, file_meta, "yes")).strip().lower()
            customs = customs_raw not in ("no", "n", "false", "0", "domestic", "local")
            line = QuoteLine(
                supplier=str(pick("supplier", row, file_meta, path.stem)).strip(),
                sku=sku,
                unit_price=price,
                currency=str(pick("currency", row, file_meta, "USD")).strip().upper(),
                uom=str(pick("uom", row, file_meta, "pc")).strip(),
                pack_qty=_num(pick("pack_qty", row, file_meta)),
                moq=_num(pick("moq", row, file_meta)) or 0.0,
                tiers=tiers,
                incoterm=str(pick("incoterm", row, file_meta, "EXW")).strip(),
                payment_terms=parse_terms(str(pick("payment_terms", row, file_meta, ""))),
                warranty_months=_num(pick("warranty_months", row, file_meta)) or 0.0,
                freight=_num(pick("freight", row, file_meta)) or 0.0,
                freight_basis=str(pick("freight_basis", row, file_meta, "per_order")).strip().lower(),
                lead_time_days=_num(pick("lead_time_days", row, file_meta)) or 0.0,
                customs=customs,
                source=path.name,
            )
            lines.append(line)
    return lines


def load_items(path: Path) -> dict[str, Item]:
    rows, _ = _read_csv(path)
    headers = rows[0]
    mapping = {_norm_header(h): i for i, h in enumerate(headers)}

    def get(row, *names, default=""):
        for n in names:
            i = mapping.get(n)
            if i is not None and i < len(row):
                return row[i]
        return default

    items: dict[str, Item] = {}
    for row in rows[1:]:
        if not any(str(c).strip() for c in row):
            continue
        sku = str(get(row, "sku", "item", "item code")).strip()
        if not sku:
            continue
        items[sku] = Item(
            sku=sku,
            description=str(get(row, "description", "desc")).strip(),
            base_uom=str(get(row, "base uom", "uom", "unit", default="pc")).strip(),
            target_qty=_num(get(row, "target qty", "qty", "quantity")) or 0.0,
            weight_kg=_num(get(row, "weight kg each", "weight kg", "unit weight kg")) or 0.0,
            hs_code=str(get(row, "hs code", "hs")).strip(),
        )
    return items


def load_settings(path: Path) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)
