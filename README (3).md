# quotecmp — compare supplier quotes on landed cost, not headline price

`quotecmp` reads a folder of supplier quotations that all look different — CSV
exports, Excel workbooks, prices per piece, per box of 500, per kg, per tonne,
in different currencies and under different Incoterms — and turns them into one
ranking of what each supplier actually costs you per unit. It prices the things
that decide the order but rarely make it into the comparison sheet: freight and
insurance that only some Incoterms leave with you, customs duty and clearance,
the cash value of 30/60/90-day payment terms, early-payment discounts, volume
breaks, minimum order quantities, and the value of warranty coverage. Standard
library only, no install step.

## Why

Four quotes for the same part, four numbers that cannot be compared:

| Supplier | Quote as written |
|---|---|
| Nile Fasteners | EGP 4,180 per 1,000 pcs, EXW, cash on delivery, 6 months warranty |
| Ankara Metal | USD 41.90 per box of 500, FOB Istanbul, 2/10 net 60, 12 months |
| Shenzhen Haiyu | USD 0.0710 per pc (25k+), FOB Shenzhen, 30% advance / 70% net 45, 12 months |
| Hamburg Präzision | EUR 7.95 per 100 pcs, DDP Alexandria, net 60, 24 months |

Multiply each by 25,000 pieces and the spreadsheet says Shenzhen is cheapest at
USD 1,775, 16% under the next best headline (Ankara, USD 2,095). It is not: once
freight, 5% duty, clearance and the 30% advance are in, it lands at USD 2,472. The German quote at DDP,
with 60-day terms and twice the warranty, is the cheapest all-in at USD 2,023.

## Quick start

```bash
cd quote-compare
python3 -m quotecmp compare                 # rank every supplier for every item
python3 -m quotecmp compare --explain all   # plus the cost build-up per supplier
```

No dependencies, Python 3.9+. The samples in `data/` run out of the box:

```
CLAMP-32-50  Stainless hose clamp 32-50 mm, A2-70
25,000 pc   base currency USD   cost of capital 16%   duty 5% (HS-7326.90)

#  Supplier                    Incoterm        Headline quote            Landed/u  Effective/u  vs best  Total
-  --------------------------  --------------  ------------------------  --------  -----------  -------  -----
1  Hamburg Praezision GmbH     DDP Alexandria  7.9500 EUR / per 100 pcs  0.0867    0.0809       -        2,023
2  Nile Fasteners              EXW             4,180.00 EGP / 1,000 pcs  0.0863    0.0880       +8.8%    2,200
3  Shenzhen Haiyu Precision …  FOB Shenzhen    0.0710 USD / pcs          0.0999    0.0989       +22.2%   2,472
4  Ankara Metal San.           FOB Istanbul    41.9000 USD / box of 500  0.1117    0.1095       +35.3%   2,737

  prices in USD per unit unless stated. Effective = landed (goods + freight + insurance + duty + clearing) adjusted for the value
  of payment terms and warranty coverage. Landed/u is the cash cost per unit.

  headline price says   Shenzhen Haiyu Precision Hardware Co., Ltd.: 0.0710 USD/unit
  effective cost says   Hamburg Praezision GmbH: 0.0809 USD/unit (headline 0.0867)
  ordering on headline price costs 449 USD more.
```

Other output modes: `--format md`, `--format csv` (clean, pipeable).

## Worked example

Two of the four clamp quotes, 25,000 pieces, base currency USD, cost of capital
16% a year, 5% duty on HS-7326.90, insurance 0.5% of CIF, USD 180 fixed
clearance per shipment, 12-month warranty treated as the baseline.

**Shenzhen Haiyu — the cheapest headline, third cheapest all-in**

| Step | Calculation | Amount (USD) |
|---|---|---|
| Headline | 0.0710/pc × 25,000 | 1,775.00 |
| Freight | FOB Shenzhen: buyer pays, quoted per order | +420.00 |
| Insurance | 0.5% × (1,775.00 + 420.00) | +10.97 |
| Duty | 5% × (1,775.00 + 420.00 + 10.97) | +110.30 |
| Clearance | fixed per shipment | +180.00 |
| **Landed** | cash to get 25,000 pcs to Alexandria | **2,496.27** (0.0999/pc) |
| Payment terms | 30% advance / 70% net 45 → 31.5 days of supplier credit at 16% | −24.51 |
| Warranty | 12 months, same as baseline | 0.00 |
| **Effective** | | **2,471.76** (0.0989/pc) |

**Hamburg Präzision — the expensive headline, cheapest all-in**

| Step | Calculation | Amount (USD) |
|---|---|---|
| Headline | EUR 7.95 per 100 → 0.0795 EUR → ×1.09 FX | 2,166.38 |
| Freight, insurance, duty, clearance | DDP: seller's price already includes all of it | 0.00 |
| **Landed** | | **2,166.38** (0.0867/pc) |
| Payment terms | net 60 = 60 days of supplier credit at 16% | −56.98 |
| Warranty | 24 months vs 12 baseline, valued at 4%/year of goods value | −86.66 |
| **Effective** | | **2,022.74** (0.0809/pc) |

Two details worth noticing, both of which the tool surfaces rather than hides:

* Nile Fasteners has the lowest *cash* landed cost (0.0863/pc, marginally under
  Hamburg's 0.0867). It loses on effective cost because it wants cash on
  delivery and offers half the warranty. If you only count cash, it wins by 0.5%;
  if you count the terms, it loses by 8.8%. The tool shows both columns so the
  judgement stays with you.
* Ankara's "2/10 net 60" discount is worth 14.9% annualised
  (`2/98 × 365/50`), less than a 16% cost of capital, so the tool says skip the
  discount and keep the 60 days. Change `cost_of_capital` to 10% in
  `data/settings.json` and the same quote switches to taking the discount.

Quantity changes the answer as well. The same RFQ at 100,000 pieces puts
Shenzhen first (0.0802/pc) and Hamburg second (0.0809/pc), because the fixed
freight and clearance spread over four times the volume:

```bash
python3 -m quotecmp compare --qty 100000
```

## What it reads

`data/items.csv` describes the RFQ: what you are buying, in what base unit, how
many, how heavy, and the HS code that sets the duty rate.

```csv
sku,description,base_uom,target_qty,weight_kg_each,hs_code
CLAMP-32-50,"Stainless hose clamp 32-50 mm, A2-70",pc,25000,0.024,HS-7326.90
```

`data/settings.json` holds the buyer-side assumptions: base currency, FX rates,
cost of capital, insurance rate, fixed clearance cost, duty by HS code, and how
much warranty coverage is worth.

`data/quotes/` holds one file per supplier, and the three samples use the three
layouts that actually turn up:

1. **CSV with metadata in columns** (`nile_fasteners.csv`) — currency, Incoterm,
   payment terms repeated on every row.
2. **CSV with a comment header** (`hamburg_praezision.csv`) — `# currency: EUR`
   lines above the table.
3. **XLSX with a `Meta` sheet** (`shenzhen_haiyu.xlsx`) — key/value metadata on
   one sheet, prices with a volume-break column on another. Read with the
   standard library (zipfile + XML); no Excel install needed.

Column names do not have to match: the loader maps several spellings per
field (`Price`, `Unit Price`, `Rate`; `Vendor`, `Supplier`; `Part No`, `Item
Code`, `SKU`; `Min Order Qty`, `MOQ`; `Shipping Basis`, `Freight Basis`...). If a
supplier sends a bare price list with no commercial terms at all, put them in
`settings.json` under `supplier_overrides`, keyed by file name:

```json
"supplier_overrides": {
  "bare_price_list.csv": {
    "incoterm": "FOB Ningbo",
    "payment terms": "net 45",
    "warranty months": 18,
    "freight": 650
  }
}
```

Fields understood per line: item code, description, price, currency, unit of
measure (or a separate pack size), volume breaks
(`1000:0.0780; 10000:0.0740; 25000:0.0710`), MOQ, Incoterm, payment terms,
warranty months, freight and its basis (`per_order`, `per_unit`, `pct_goods`),
lead time, and whether customs applies (set it to `no` for a domestic supplier
so duty and clearance are not invented).

## The cost model

```
goods            price per base unit x order quantity
                 order quantity = max(required, MOQ); volume break applied at that quantity
+ freight        EXW / FCA / FOB only; other Incoterms mean the seller already paid it
+ insurance      EXW / FCA / FOB / CFR / CPT; rate x (goods + freight)
+ duty           rate(HS) x (goods + freight + insurance), unless DDP or domestic
+ clearing       fixed cost per shipment, unless DDP or domestic
- payment terms  goods x cost_of_capital x days / 365
- warranty       goods x warranty_value_rate x (months - baseline) / 12
= effective      ranked per base unit
```

Units are normalised first: `per 1,000 pcs` divides by 1,000, `box of 500`
divides by 500, `kg` multiplies by the item's unit weight, `tonne` by 1,000.
Payment terms are reduced to weighted cash days — `net 30` is 30 days, `30%
advance, 70% net 45` is 31.5 days, `100% advance` is zero.

**Conventions, stated so you can disagree with them:**

* Money is valued at the buyer's cost of capital. Paying 60 days later is worth
  `value × r × 60/365` — a credit, not a cost. Set `cost_of_capital` to your real
  borrowing or opportunity rate; 0 makes payment terms irrelevant.
* An early-payment discount is compared against the days it costs, annualised as
  `d/(1-d) × 365/(net - discount days)`. Take it only when that beats your cost
  of capital.
* Warranty is valued at `warranty_value_rate` per year of coverage away from the
  baseline — 4% of goods value by default, i.e. the claims and risk exposure you
  avoid. This is a judgement call, so it is one number in `settings.json`, and
  `--no-warranty-value` switches it off entirely.
* Duty is computed on the CIF value and only where customs applies. Real tariff
  regimes have preferences, quotas and antidumping duties; put the rate you
  actually pay in `duty_rates`.
* Financing applies to the goods value only, not to freight or duty, which are
  usually paid on arrival regardless of supplier terms.

## Options

```
--quotes DIR             folder of quote files           (default data/quotes)
--items FILE             RFQ items                       (default data/items.csv)
--settings FILE          assumptions                     (default data/settings.json)
--base CCY               report in this currency         (default from settings)
--qty N                  override the required quantity
--cost-of-capital 0.22   override the annual cost of capital
--no-warranty-value      ignore warranty coverage
--explain SKU|all        print the cost build-up per supplier
--format text|md|csv     output format
```

## Tests

```bash
python3 -m unittest discover -s tests -t .
bash run_demo.sh          # tests, then the full demo run in one go
```

42 tests. The costing tests assert hand-computed component values (goods,
freight, insurance, duty, clearance, payment credit, warranty credit) rather
than snapshotting output, so a change in the model has to be argued for. The
sample-data tests assert that the three file formats all parse and that the
rankings the README claims are the rankings the code produces.

## Layout

```
quotecmp/
  units.py      unit-of-measure parsing ("box of 500", "per tonne", "1,000 pcs")
  terms.py      payment-term parsing and cash-day maths
  ingest.py     CSV / XLSX reading, column aliases, metadata resolution
  costing.py    the landed-cost engine
  report.py     terminal, Markdown and CSV output
  cli.py        command line
data/           sample RFQ, settings and four supplier quotes
scripts/        regenerates the XLSX sample (needs openpyxl, only for that)
tests/          unit and end-to-end tests
```

## Limits

This is a comparison tool, not an ERP. It compares suppliers for one RFQ at a
time; it does not track orders, inventory or supplier performance, and it does
not model tooling costs, payment guarantees, quality rejection rates or
currency hedging. FX rates are whatever you put in `settings.json` with a date
next to them — the tool will not fetch them.

## License

MIT — see [LICENSE](LICENSE).
