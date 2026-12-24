"""Terminal, Markdown and CSV output."""

from __future__ import annotations

import csv
import io

from .costing import Options
from .model import CostBreakdown


def _price(x: float) -> str:
    return f"{x:,.4f}" if abs(x) < 100 else f"{x:,.2f}"


def _short(name: str, width: int = 26) -> str:
    return name if len(name) <= width else name[: width - 1] + "\u2026"


def rank(rows: list[CostBreakdown]) -> list[CostBreakdown]:
    return sorted(rows, key=lambda r: r.unit_cost)


def headline_rank(rows: list[CostBreakdown]) -> list[CostBreakdown]:
    return sorted(rows, key=lambda r: r.price_per_base_unit)


FOOTNOTE = (
    "  Effective = landed (goods + freight + insurance + duty + clearing) adjusted for the value\n"
    "  of payment terms and warranty coverage. Landed/u is the cash cost per unit."
)


def table_text(rows: list[CostBreakdown], opt: Options) -> str:
    rows = rank(rows)
    if not rows:
        return "no quotes to compare"
    best = rows[0].unit_cost
    base = opt.base_currency
    header = ["#", "Supplier", "Incoterm", "Headline quote", "Landed/u", "Effective/u", "vs best", "Total"]
    body = []
    for i, r in enumerate(rows, 1):
        body.append([
            str(i),
            _short(r.supplier),
            r.incoterm,
            f"{_price(r.headline_price)} {r.headline_currency} / {r.headline_uom}",
            f"{r.landed_unit:,.4f}",
            f"{r.unit_cost:,.4f}",
            "-" if i == 1 else f"+{(r.unit_cost - best) / best:.1%}",
            f"{r.total:,.0f}",
        ])
    widths = [max(len(str(c)) for c in col) for col in zip(header, *body)]
    lines = ["  ".join(h.ljust(w) for h, w in zip(header, widths)).rstrip(),
             "  ".join("-" * w for w in widths)]
    for row in body:
        lines.append("  ".join(str(c).ljust(w) for c, w in zip(row, widths)).rstrip())
    lines.append("")
    lines.append(f"  prices in {base} per unit unless stated. " + FOOTNOTE.strip())
    return "\n".join(lines)


def waterfall(r: CostBreakdown, opt: Options) -> str:
    base = opt.base_currency
    lines = [
        f"{r.supplier}  [{r.incoterm}]  {r.order_qty:,.0f} units",
        f"  headline              {_price(r.headline_price)} {r.headline_currency} / {r.headline_uom}",
        f"  per unit              {r.price_per_base_unit:,.4f} {base}  (after uom + fx)",
        f"    goods               {r.goods:>13,.2f}",
        f"  + freight             {r.freight:>13,.2f}",
        f"  + insurance           {r.insurance:>13,.2f}",
        f"  + duty                {r.duty:>13,.2f}",
        f"  + clearing            {r.clearing:>13,.2f}",
        f"  = landed              {r.landed_total:>13,.2f} {base}   ({r.landed_unit:,.4f}/unit)",
        f"  {'+' if r.payment_adjustment >= 0 else '-'} payment terms      "
        f"{abs(r.payment_adjustment):>13,.2f}   ({r.payment_note})",
        f"  {'+' if r.warranty_adjustment >= 0 else '-'} warranty           "
        f"{abs(r.warranty_adjustment):>13,.2f}",
        f"  = effective           {r.total:>13,.2f} {base}   ({r.unit_cost:,.4f}/unit)",
    ]
    for n in r.notes:
        lines.append(f"      note: {n}")
    return "\n".join(lines)


def table_markdown(rows: list[CostBreakdown], opt: Options) -> str:
    rows = rank(rows)
    best = rows[0].unit_cost if rows else 0
    base = opt.base_currency
    out = [
        f"| # | Supplier | Incoterm | Headline quote | Landed/u ({base}) | Effective/u ({base}) | vs best | Total ({base}) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        delta = "-" if i == 1 else f"+{(r.unit_cost - best) / best:.1%}"
        out.append(
            f"| {i} | {r.supplier} | {r.incoterm} | "
            f"{_price(r.headline_price)} {r.headline_currency}/{r.headline_uom} | "
            f"{r.landed_unit:,.4f} | {r.unit_cost:,.4f} | {delta} | {r.total:,.0f} |"
        )
    return "\n".join(out)


def table_csv(rows: list[CostBreakdown], opt: Options) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["rank", "supplier", "sku", "incoterm", "headline_price", "headline_currency",
                "headline_uom", "price_per_unit_base", "order_qty", "goods", "freight",
                "insurance", "duty", "clearing", "landed_total", "landed_unit_cost",
                "payment_adjustment", "warranty_adjustment", "effective_total",
                "effective_unit_cost", "lead_time_days"])
    for i, r in enumerate(rank(rows), 1):
        w.writerow([i, r.supplier, r.sku, r.incoterm, f"{r.headline_price:.6g}",
                    r.headline_currency, r.headline_uom, f"{r.price_per_base_unit:.6f}",
                    f"{r.order_qty:.0f}", f"{r.goods:.2f}", f"{r.freight:.2f}",
                    f"{r.insurance:.2f}", f"{r.duty:.2f}", f"{r.clearing:.2f}",
                    f"{r.landed_total:.2f}", f"{r.landed_unit:.6f}",
                    f"{r.payment_adjustment:.2f}", f"{r.warranty_adjustment:.2f}",
                    f"{r.total:.2f}", f"{r.unit_cost:.6f}", f"{r.lead_time_days:g}"])
    return buf.getvalue().strip()
