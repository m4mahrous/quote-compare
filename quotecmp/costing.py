"""The landed-cost engine.

Headline unit price is the number that gets compared in a meeting, and it is
almost never the number that decides the order.  This module turns a quote into
a cost per base unit with every commercial term priced:

    goods              price per base unit x quantity (volume breaks, MOQ)
  + freight            only if the incoterm leaves transport with the buyer
  + insurance          only if the incoterm leaves insurance with the buyer
  + duty               customs duty on the CIF value, unless the quote is DDP
  + clearing           fixed customs/brokerage cost per shipment
  - payment terms      deferred payment is worth money: value x r x days/365
  - warranty value     extra (or missing) coverage, priced at a stated rate
  --------------------------------------------------------------------------
  = landed cost        ranked across suppliers

Convention: money is valued at the buyer's cost of capital ``r``.  Paying 60
days later is worth ``value * r * 60/365`` (2.6% at r = 16%), so a long net term
is a credit, and paying cash on delivery earns nothing.  An early-payment
discount is compared against the days it costs you: a "2/10 net 60" discount is
worth ~14.9% annualised, so at a 16% cost of capital you should *not* take it.
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import CostBreakdown, Item, QuoteLine
from .terms import cash_days
from .units import parse_uom

BUYER_PAYS_FREIGHT = {"EXW", "FCA", "FOB"}
BUYER_PAYS_INSURANCE = {"EXW", "FCA", "FOB", "CFR", "CPT"}
SELLER_PAYS_DUTY = {"DDP", "DDPU"}


@dataclass
class Options:
    base_currency: str = "USD"
    fx: dict | None = None
    cost_of_capital: float = 0.15
    insurance_rate: float = 0.005
    clearing_fee: float = 0.0
    baseline_warranty_months: float = 12.0
    warranty_value_rate: float = 0.04
    value_warranty: bool = True
    duty_rates: dict | None = None

    def rate(self, ccy: str) -> float:
        fx = self.fx or {"USD": 1.0}
        if ccy not in fx:
            raise ValueError(
                f"no FX rate for {ccy} in settings.json (have {sorted(fx)}); "
                f"add it or quote in {self.base_currency}"
            )
        return float(fx[ccy])


def _select_price(line: QuoteLine, order_qty: float) -> tuple[float, float | None]:
    """Apply volume breaks. Returns (price, tier_min_applied)."""
    if not line.tiers:
        return line.unit_price, None
    applicable = [t for t in line.tiers if order_qty >= t[0]]
    if applicable:
        best = max(applicable, key=lambda t: t[0])
        return best[1], best[0]
    return line.tiers[0][1], line.tiers[0][0]


def annualised_discount(t) -> float:
    """Annualised value of an early-payment discount: d/(1-d) x 365/(net - d)."""
    if not t.has_discount:
        return 0.0
    window = max(t.net_days - t.discount_days, 1.0)
    return (t.discount_pct / (1 - t.discount_pct)) * (365.0 / window)


def compute(line: QuoteLine, item: Item, target_qty: float, opt: Options) -> CostBreakdown:
    notes: list[str] = []
    fx = opt.rate(line.currency)

    # --- quantity: MOQ can force you to buy more than you asked for
    order_qty = max(target_qty, line.moq or 0.0)
    if line.moq and target_qty < line.moq:
        notes.append(f"MOQ {line.moq:,.0f} > required {target_qty:,.0f}: buying {order_qty:,.0f}")

    # --- price -> per base unit, in the quote currency
    price, tier_min = _select_price(line, order_qty)
    if tier_min is not None and order_qty < line.tiers[0][0]:
        notes.append(f"order below first break {line.tiers[0][0]:,.0f}; priced at that break")

    kind, factor = parse_uom(line.uom, line.pack_qty)
    if kind == "mass":
        if not item.weight_kg:
            raise ValueError(
                f"{item.sku}: quote priced by weight ({line.uom}) but items.csv has no weight_kg_each"
            )
        per_kg = price / factor
        price_ccy = per_kg * item.weight_kg
        notes.append(f"priced {line.uom} -> {per_kg:,.4f} {line.currency}/kg -> {item.weight_kg:g} kg each")
    else:
        price_ccy = price / factor
        if factor != 1.0:
            notes.append(f"priced per {factor:,.0f} {item.base_uom}")

    price_base = price_ccy * fx
    goods = price_base * order_qty

    # --- logistics by incoterm ("FOB Shenzhen" -> "FOB")
    incoterm_full = (line.incoterm or "EXW").strip()
    incoterm = incoterm_full.upper().split()[0] if incoterm_full.split() else "EXW"

    freight_ccy = line.freight or 0.0
    if line.freight_basis == "per_unit":
        freight_ccy = freight_ccy * order_qty
    elif line.freight_basis == "pct_goods":
        freight_ccy = (goods / fx) * (freight_ccy / 100.0)

    if incoterm in BUYER_PAYS_FREIGHT:
        freight = freight_ccy * fx
        if freight == 0:
            notes.append("buyer arranges freight: none quoted, add it before deciding")
    else:
        freight = 0.0
        if freight_ccy:
            notes.append(f"{incoterm_full}: freight is seller-arranged, not added")

    insurance = opt.insurance_rate * (goods + freight) if incoterm in BUYER_PAYS_INSURANCE else 0.0

    duty_rate = 0.0
    if opt.duty_rates:
        duty_rate = float(opt.duty_rates.get(item.hs_code, 0.0))

    if not line.customs:
        duty = 0.0
        clearing = 0.0
        if duty_rate:
            notes.append("domestic purchase: no duty or customs clearance")
    elif incoterm in SELLER_PAYS_DUTY:
        duty = 0.0
        clearing = 0.0
        if duty_rate:
            notes.append(f"{incoterm_full}: duty ({duty_rate:.0%}) paid by seller")
    else:
        duty = duty_rate * (goods + freight + insurance)
        clearing = float(opt.clearing_fee)

    # --- payment terms: deferred cash is worth money, a discount costs days
    t = line.payment_terms

    def cash_cost(value: float, days: float) -> float:
        return value - value * opt.cost_of_capital * days / 365.0

    pay_skip = cash_cost(goods, cash_days(t, False))
    effective = pay_skip
    goods_paid = goods
    payment_note = t.raw or "no terms stated (assumed on delivery)"

    if t.has_discount:
        goods_disc = goods * (1 - t.discount_pct)
        pay_take = cash_cost(goods_disc, cash_days(t, True))
        ann = annualised_discount(t)
        if pay_take < pay_skip:
            goods_paid = goods_disc
            effective = pay_take
            payment_note = f"{t.raw} -> take {t.discount_pct:.1%}, pay day {t.discount_days:g}"
            notes.append(
                f"discount worth {ann:.1%} annualised vs {opt.cost_of_capital:.0%} cost of capital: take it"
            )
        else:
            payment_note = (
                f"{t.raw} -> skip the discount ({ann:.1%} annualised vs "
                f"{opt.cost_of_capital:.0%} cost of capital), pay day {t.net_days:g}"
            )

    payment_adjustment = effective - goods_paid
    if abs(payment_adjustment) > 0.005:
        days_used = cash_days(t, goods_paid < goods - 1e-9)
        notes.append(
            f"payment terms: {payment_adjustment:+,.2f} for {days_used:.0f} days of supplier credit"
        )

    # --- warranty: coverage is worth something, price the difference
    warranty_adj = 0.0
    if opt.value_warranty:
        delta_years = (line.warranty_months - opt.baseline_warranty_months) / 12.0
        warranty_adj = -goods_paid * opt.warranty_value_rate * delta_years
        if line.warranty_months and abs(delta_years) > 0.001:
            kind_word = "credit" if warranty_adj < 0 else "risk premium"
            notes.append(
                f"{line.warranty_months:g} mo warranty vs {opt.baseline_warranty_months:g} baseline: "
                f"{abs(warranty_adj):,.2f} {kind_word}"
            )
    warranty_adj = warranty_adj + 0.0  # normalise -0.0

    total = (
        goods_paid + freight + insurance + duty + clearing + payment_adjustment + warranty_adj
    )
    unit_cost = total / order_qty if order_qty else 0.0

    return CostBreakdown(
        supplier=line.supplier,
        sku=item.sku,
        incoterm=incoterm_full,
        headline_price=line.unit_price,
        headline_currency=line.currency,
        headline_uom=line.uom,
        price_per_base_unit=price_base,
        order_qty=order_qty,
        goods=goods_paid,
        freight=freight,
        insurance=insurance,
        duty=duty,
        clearing=clearing,
        payment_adjustment=payment_adjustment,
        warranty_adjustment=warranty_adj,
        payment_note=payment_note,
        total=total,
        unit_cost=unit_cost,
        lead_time_days=line.lead_time_days,
        notes=notes,
        tier_applied=tier_min,
    )
