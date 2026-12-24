"""Payment-term parsing and the cash-flow value of a term.

Procurement sees terms like "net 30", "2/10 net 60", "30% advance, 70% net 45",
"COD", "100% prepaid".  Each has a different cash cost, and ignoring it is one
of the easiest ways to pick the wrong supplier: a 2% early-payment discount is
worth roughly 12% annualised on a net-60 term, which dwarfs a 1% price gap.

Everything here is expressed as *days of cash tied up*, then priced with the
buyer's cost of capital by the costing engine.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class PaymentTerms:
    raw: str
    advance_pct: float = 0.0      # share of goods value paid up front
    net_days: float = 0.0         # days to settle the balance
    discount_pct: float = 0.0     # early-payment discount, e.g. 0.02 for "2/10"
    discount_days: float = 0.0    # pay within this many days to earn it

    @property
    def has_discount(self) -> bool:
        return self.discount_pct > 0 and self.discount_days >= 0


ADVANCE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*(?:advance|prepaid|up\s*front|deposit|in\s*advance)")
NET_RE = re.compile(r"net\s*(\d+(?:\.\d+)?)")
DISCOUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)")
PREPAID_WORDS = ("prepaid", "prepay", "100% advance", "cash in advance", "cia")
ZERO_WORDS = ("cod", "cash on delivery", "cash", "immediate", "net 0", "on delivery", "due now")


def parse_terms(text: str | None) -> PaymentTerms:
    raw = (text or "").strip()
    low = raw.lower()
    if not low:
        return PaymentTerms(raw="", net_days=0.0)

    for w in PREPAID_WORDS:
        if w in low:
            return PaymentTerms(raw=raw, advance_pct=1.0, net_days=0.0)

    advance = 0.0
    m = ADVANCE_RE.search(low)
    if m:
        advance = min(float(m.group(1)) / 100.0, 1.0)

    net_days = 0.0
    m = NET_RE.search(low)
    if m:
        net_days = float(m.group(1))
    elif any(w in low for w in ZERO_WORDS):
        net_days = 0.0

    discount_pct = 0.0
    discount_days = 0.0
    m = DISCOUNT_RE.search(low)
    if m:
        # "2/10 net 60": discount / discount-days
        d_pct, d_days = float(m.group(1)), float(m.group(2))
        if 0 < d_pct < 100 and d_days <= 365:
            discount_pct = d_pct / 100.0
            discount_days = d_days
            if not net_days:
                net_days = discount_days

    # "30% advance, 70% net 45" -> advance 30%, balance net 45
    if advance >= 1.0:
        net_days = 0.0

    return PaymentTerms(
        raw=raw,
        advance_pct=advance,
        net_days=net_days,
        discount_pct=discount_pct,
        discount_days=discount_days,
    )


def cash_days(t: PaymentTerms, take_discount: bool) -> float:
    """Weighted average days until the money actually leaves the account."""
    balance = max(0.0, 1.0 - t.advance_pct)
    if take_discount and t.has_discount:
        return t.advance_pct * 0.0 + balance * t.discount_days
    return t.advance_pct * 0.0 + balance * t.net_days
