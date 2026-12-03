"""Command line: ``python -m refinerylens.freight``.

python -m refinerylens.freight quote guyana_liza padd1_ny_harbor
python -m refinerylens.freight quote saudi_ras_tanura padd3_houston --vessel Suezmax
python -m refinerylens.freight table --csv > freight.csv
python -m refinerylens.freight list
"""

from __future__ import annotations

import argparse
import csv
import sys

from . import freight_table, quote
from .locations import destinations, loading_ports
from .rates import RouteOptions


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m refinerylens.freight",
        description="Illustrative crude freight to US refineries.",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("quote", help="quote one origin -> destination")
    q.add_argument("origin")
    q.add_argument("destination")
    q.add_argument("--vessel", choices=["VLCC", "Suezmax", "Aframax"])
    q.add_argument("--avoid-suez", action="store_true")
    t = sub.add_parser("table", help="all origins x destinations")
    t.add_argument("--csv", action="store_true")
    t.add_argument("--avoid-suez", action="store_true")
    sub.add_parser("list", help="list loading points and destinations")
    args = ap.parse_args(argv)

    if args.cmd == "list":
        print("Loading points:")
        for p in loading_ports():
            print(f"  {p.id:20s} {p.name}")
        print("Destinations:")
        for d in destinations():
            print(f"  {d.id:20s} {d.name}")
        return 0

    opts = RouteOptions(avoid_suez=args.avoid_suez)
    if args.cmd == "quote":
        res = quote(args.origin, args.destination, vessel=args.vessel, options=opts)
        print(res.describe())
        for k, v in res.breakdown_usd_bbl.items():
            print(f"  {k:11s} ${v:6.2f}/bbl")
        print(f"  rates: {res.rates_label} (illustrative, directional only)")
        return 0

    rows = freight_table(options=opts)
    if args.csv:
        w = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    else:
        for r in rows:
            print(
                f"{r['origin']:18s} {r['destination']:20s} ${r['usd_per_bbl']:6.2f}"
                f"  {r['vessel'] or 'pipeline':9s} {r['distance_nm']:>7,} nm"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
