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
from refinerylens.store.db import connect, db_path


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
    p.add_argument(
        "--model",
        action="store_true",
        help="after ingest, run the value matrix on real data and save it",
    )
    p.add_argument("--max-refineries", type=int, help="limit the model run to the N largest")

    p = sub.add_parser("model", help="Value matrix on ingested refineries/assays/prices")
    p.add_argument("--max-refineries", type=int)
    p.add_argument("--no-library", action="store_true", help="only ingested assays")
    p.add_argument("--threshold", type=float, default=1.0, help="flag moves >= $/bbl")

    sub.add_parser("validate", help="Validation inputs: EIA PADD yields, graded imports")

    p = sub.add_parser("report", help="Print the change report for the current database")
    p.add_argument("--flag-pct", type=float, default=5.0)

    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    path = str(args.db or db_path())
    con = connect(path)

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
        model_summary = None
        if args.model:
            con.close()
            model_summary = _run_model(path, res, args.max_refineries)
            con = connect(path)
        report = pipeline.change_report(con, res, flag_pct=args.flag_pct)
        if model_summary:
            report += "\n" + pipeline.model_report(model_summary)
        if args.report:
            with open(args.report, "w", encoding="utf-8") as fh:
                fh.write(report)
        print(report)
        if args.strict and res.failed:
            return 1
    elif args.cmd == "model":
        con.close()
        from refinerylens.ingest.bridge import run_model

        summary = run_model(
            path,
            include_library=not args.no_library,
            max_refineries=args.max_refineries,
            change_threshold=args.threshold,
        )
        print(pipeline.model_report(summary))
        return 0
    elif args.cmd == "validate":
        from refinerylens.ingest.bridge import eia_regional_yields, imports_with_grades

        print(eia_regional_yields(con))
        print(imports_with_grades(con))
    elif args.cmd == "report":
        print(pipeline.change_report(con, flag_pct=args.flag_pct))
    con.close()
    return 0


def _run_model(path, res, max_refineries):
    from refinerylens.ingest.bridge import run_model

    try:
        summary = run_model(path, max_refineries=max_refineries)
        res.steps["model"] = f"ok (run {summary['run_id']})"
        return summary
    except Exception as exc:
        logging.exception("model run failed")
        res.steps["model"] = f"failed: {exc}"
        res.failed.append("model")
        return None


if __name__ == "__main__":
    raise SystemExit(main())
