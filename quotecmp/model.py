"""Core data structures."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .terms import PaymentTerms


@dataclass
class Item:
    sku: str
    description: str
    base_uom: str = "pc"
    target_qty: float = 0.0
    weight_kg: float = 0.0          # per base unit, needed for kg-priced quotes
    hs_code: str = ""


@dataclass
class QuoteLine:
    supplier: str
    sku: str
    unit_price: float               # in `currency`, per `uom`
    currency: str
    uom: str = "pc"
    pack_qty: Optional[float] = None
    moq: float = 0.0
    tiers: list[tuple[float, float]] = field(default_factory=list)  # (min_qty, price)
    incoterm: str = "EXW"
    payment_terms: PaymentTerms = field(default_factory=lambda: PaymentTerms(raw=""))
    warranty_months: float = 0.0
    freight: float = 0.0
    freight_basis: str = "per_order"   # per_order | per_unit | pct_goods
    lead_time_days: float = 0.0
    customs: bool = True               # False for domestic suppliers: no duty, no clearance
    source: str = ""                   # file the line came from


@dataclass
class CostBreakdown:
    supplier: str
    sku: str
    incoterm: str
    headline_price: float
    headline_currency: str
    headline_uom: str
    price_per_base_unit: float        # base currency, per base unit
    order_qty: float
    goods: float
    freight: float
    insurance: float
    duty: float
    clearing: float
    payment_adjustment: float      # negative = credit for supplier credit days
    warranty_adjustment: float        # negative = credit for extra coverage
    payment_note: str
    total: float
    unit_cost: float
    lead_time_days: float
    notes: list[str] = field(default_factory=list)
    tier_applied: Optional[float] = None

    @property
    def landed_total(self) -> float:
        """Cash cost of getting the goods to the door: no terms or warranty credits."""
        return self.goods + self.freight + self.insurance + self.duty + self.clearing

    @property
    def landed_unit(self) -> float:
        return self.landed_total / self.order_qty if self.order_qty else 0.0

    @property
    def total_for_required(self) -> float:
        return self.unit_cost * self.order_qty
