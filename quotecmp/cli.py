"""Command line entry point.

    python -m quotecmp compare --quotes data/quotes --items data/items.csv \
        --settings data/settings.json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .costing import Options, compute
from .ingest import load_items, load_quotes, load_settings
from .report import headline_rank, rank, table_csv, table_markdown, table_text, waterfall


def build_options(settings: dict, args) -> Options:
    return Options(
        base_currency=args.base or settings.get("base_currency", "USD"),
        fx=settings.get("fx", {"USD": 1.0}),
        cost_of_capital=args.cost_of_capital
        if args.cost_of_capital is not None
        else float(settings.get("cost_of_capital", 0.15)),
        insurance_rate=float(settings.get("insurance_rate", 0.005)),
        clearing_fee=float(settings.get("clearing_fee", 0.0)),
        baseline_warranty_months=float(settings.get("baseline_warranty_months", 12)),
        warranty_value_rate=float(settings.get("warranty_value_rate", 0.04)),
        value_warranty=not args.no_warranty_value,
        duty_rates=settings.get("duty_rates", {}),
    )


def cmd_compare(args) -> int:
    root = Path(args.root)
    settings = load_settings(root / args.settings)
    items = load_items(root / args.items)
    overrides = settings.get("supplier_overrides", {})
    lines = load_quotes(root / args.quotes, overrides)
    if not lines:
        print(f"no quote files found in {root / args.quotes}", file=sys.stderr)
        return 2

    opt = build_options(settings, args)

    by_sku: dict[str, list] = {}
    for line in lines:
        if line.sku not in items:
            print(f"warning: {line.source} quotes {line.sku!r}, not in items.csv - skipped",
                  file=sys.stderr)
            continue
        by_sku.setdefault(line.sku, []).append(line)

    exit_code = 0
    for sku, sku_lines in by_sku.items():
        item = items[sku]
        qty = args.qty or item.target_qty
        rows = [compute(line, item, qty, opt) for line in sku_lines]
        rows = rank(rows)

        if args.format == "csv":
            print(table_csv(rows, opt))
            continue

        print()
        print(f"{item.sku}  {item.description}")
        duty = (opt.duty_rates or {}).get(item.hs_code, 0.0)
        print(f"{qty:,.0f} {item.base_uom}   base currency {opt.base_currency}"
              f"   cost of capital {opt.cost_of_capital:.0%}"
              f"   duty {duty:.0%} ({item.hs_code or 'no hs code'})")
        print()
        print(table_markdown(rows, opt) if args.format == "md" else table_text(rows, opt))

        # the point of the tool: did the ranking change?
        head = headline_rank(rows)[0]
        winner = rows[0]
        if head.supplier != winner.supplier:
            print()
            print(f"  headline price says   {head.supplier}: {head.price_per_base_unit:,.4f} {opt.base_currency}/unit")
            print(f"  effective cost says   {winner.supplier}: {winner.unit_cost:,.4f} {opt.base_currency}/unit"
                  f" (headline {winner.price_per_base_unit:,.4f})")
            print(f"  ordering on headline price costs {head.total - winner.total:,.0f} {opt.base_currency} more.")

        if args.explain:
            if args.explain == "all" or args.explain == sku:
                print()
                for r in rows:
                    print(waterfall(r, opt))
                    print()
            elif args.explain not in items:
                print(f"warning: --explain {args.explain!r} matched no sku", file=sys.stderr)
                exit_code = 0

    return exit_code


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="quotecmp",
        description="Compare supplier quotations on total landed cost.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("compare", help="normalise quotes and rank suppliers")
    c.add_argument("--root", default=".", help="project root holding data/ (default: .)")
    c.add_argument("--quotes", default="data/quotes", help="folder of supplier quote files")
    c.add_argument("--items", default="data/items.csv", help="RFQ items file")
    c.add_argument("--settings", default="data/settings.json", help="settings file")
    c.add_argument("--base", default=None, help="base currency (default from settings)")
    c.add_argument("--qty", type=float, default=None, help="override required quantity")
    c.add_argument("--cost-of-capital", type=float, default=None,
                   help="annual cost of capital, e.g. 0.18 for 18%%")
    c.add_argument("--no-warranty-value", action="store_true",
                   help="ignore the value of warranty coverage")
    c.add_argument("--format", choices=["text", "md", "csv"], default="text")
    c.add_argument("--explain", default=None,
                   help="show the cost waterfall for one sku, or 'all'")
    c.set_defaults(func=cmd_compare)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
