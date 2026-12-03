"""Command line: ``python -m refinerylens.ingest <command>``.

Examples::

    python -m refinerylens.ingest capacity data/raw/refcap26.xlsx
    python -m refinerylens.ingest capacity latest           # downloads refcapYY.xlsx
    python -m refinerylens.ingest imports data/raw/impa2509.xlsx
    python -m refinerylens.ingest prices --start 2020-01-01  # needs EIA_API_KEY
    python -m refinerylens.ingest padd
    python -m refinerylens.ingest assays ~/assays/
    python -m refinerylens.ingest refresh --report report.md
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from refinerylens.ingest import pipeline
from refinerylens.ingest.eia_api import EIAClient
from refinerylens.store.db import connect


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="refinerylens.ingest",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--db", help="DuckDB path (default $REFINERYLENS_DB or data/refinerylens.duckdb)"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("capacity", help="EIA Refinery Capacity Report file or URL ('latest')")
    p.add_argument("src")
    p.add_argument("--year", type=int)

    p = sub.add_parser("imports", help="EIA-814 company level imports file(s) or URL(s)")
    p.add_argument("src", nargs="+")

    p = sub.add_parser("prices", help="EIA API v2 spot prices (incremental)")
    p.add_argument("--start")

    p = sub.add_parser("padd", help="EIA API v2 PADD yields and utilisation")
    p.add_argument("--start")

    p = sub.add_parser("assays", help="Directory of Equinor/BP/ExxonMobil assay spreadsheets")
    p.add_argument("directory")
    p.add_argument("--publisher", choices=["equinor", "bp", "exxonmobil", "other"])

    sub.add_parser("link", help="Re-match all imports to refineries")

    p = sub.add_parser("refresh", help="Weekly refresh: every configured source + change report")
    p.add_argument(
        "--capacity",
        default=os.environ.get("REFINERYLENS_CAPACITY_SRC"),
        help="file/URL, or 'latest'",
    )
    p.add_argument(
        "--imports",
        nargs="*",
        default=[s for s in os.environ.get("REFINERYLENS_IMPORTS_SRC", "").split() if s],
    )
    p.add_argument("--assays-dir", default=os.environ.get("REFINERYLENS_ASSAYS_DIR"))
    p.add_argument("--no-prices", action="store_true")
    p.add_argument("--no-padd", action="store_true")
    p.add_argument("--report", help="write the markdown change report here")
    p.add_argument("--flag-pct", type=float, default=5.0)
    p.add_argument("--strict", action="store_true", help="exit 1 if any step fails")

    p = sub.add_parser("report", help="Print the change report for the current database")
    p.add_argument("--flag-pct", type=float, default=5.0)

    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    con = connect(args.db)

    if args.cmd == "capacity":
        src = pipeline.default_capacity_url() if args.src == "latest" else args.src
        print(f"refineries: {pipeline.ingest_capacity(con, src, args.year)}")
    elif args.cmd == "imports":
        for s in args.src:
            print(f"{s}: {pipeline.ingest_imports(con, s)} rows")
    elif args.cmd == "prices":
        print(f"price rows: {pipeline.ingest_prices(con, EIAClient(), start=args.start)}")
    elif args.cmd == "padd":
        print(f"padd rows: {pipeline.ingest_padd(con, EIAClient(), start=args.start)}")
    elif args.cmd == "assays":
        n, errors = pipeline.ingest_assays(con, args.directory, args.publisher)
        print(f"assays: {n}")
        for e in errors:
            print(f"  skipped {e}", file=sys.stderr)
    elif args.cmd == "link":
        print(f"relinked: {pipeline.relink_all_imports(con)}")
    elif args.cmd == "refresh":
        cap = pipeline.default_capacity_url() if args.capacity == "latest" else args.capacity
        res = pipeline.refresh(
            con,
            capacity=cap,
            imports=args.imports,
            assays_dir=args.assays_dir,
            prices=not args.no_prices,
            padd=not args.no_padd,
        )
        report = pipeline.change_report(con, res, flag_pct=args.flag_pct)
        if args.report:
            with open(args.report, "w", encoding="utf-8") as fh:
                fh.write(report)
        print(report)
        if args.strict and res.failed:
            return 1
    elif args.cmd == "report":
        print(pipeline.change_report(con, flag_pct=args.flag_pct))
    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
