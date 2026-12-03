"""Command line: ``python -m refinerylens <command>``.

Commands
  run CRUDE REFINERY_ID        one crude at one refinery
  homes CRUDE                  best homes for a crude
  crudes REFINERY_ID           best crudes for a refinery
  matrix [--archetypes] [--db PATH] [--csv PATH]
  scenario KEY DELTA           price shock, e.g. ``scenario ulsd 5``
  outage REFINERY_ID UNIT      unit outage
  report [--db PATH --old RUN --new RUN] [--out FILE]
                               weekly report draft (demo: diesel +5, gasoline -3)
  list                         list crudes and refineries
"""

from __future__ import annotations

import argparse
import sys

import polars as pl

from refinerylens.crude.library import load_crudes
from refinerylens.model.prices import default_prices
from refinerylens.model.ranking import best_crudes, best_homes, value_matrix
from refinerylens.model.run import run_crude
from refinerylens.model.scenarios import price_scenario, unit_outage
from refinerylens.refinery.archetypes import archetype_refineries
from refinerylens.refinery.library import load_refineries

NOTICE = "Directional estimates on illustrative data. Not investment or trading advice."


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="refinerylens",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("run")
    s.add_argument("crude")
    s.add_argument("refinery_id")
    s = sub.add_parser("homes")
    s.add_argument("crude")
    s = sub.add_parser("crudes")
    s.add_argument("refinery_id")
    s = sub.add_parser("matrix")
    s.add_argument("--archetypes", action="store_true")
    s.add_argument("--db")
    s.add_argument("--csv")
    s = sub.add_parser("scenario")
    s.add_argument("key")
    s.add_argument("delta", type=float)
    s = sub.add_parser("outage")
    s.add_argument("refinery_id")
    s.add_argument("unit")
    sub.add_parser("list")
    s = sub.add_parser("report")
    s.add_argument("--db")
    s.add_argument("--old")
    s.add_argument("--new")
    s.add_argument("--out")
    a = p.parse_args(argv)

    pl.Config.set_tbl_rows(50)
    pl.Config.set_tbl_cols(12)
    pl.Config.set_tbl_width_chars(160)
    pl.Config.set_fmt_str_lengths(60)
    pl.Config.set_float_precision(2)
    crudes = load_crudes()
    refs = {**load_refineries(), **archetype_refineries()}
    prices = default_prices()

    if a.cmd == "list":
        print(pl.DataFrame([c.summary() for c in crudes.values()]))
        print(
            pl.DataFrame(
                [{k: v for k, v in r.to_dict().items() if k != "units"} for r in refs.values()]
            )
        )
    elif a.cmd == "run":
        r = run_crude(crudes[a.crude], refs[a.refinery_id], prices)
        if not r.feasible:
            print(f"Not runnable: {r.reason_infeasible}")
            return 1
        print(
            f"{r.crude} at {r.refinery_name}: netback {r.netback_usd_bbl:.2f} USD/bbl "
            f"(GPW {r.gpw_usd_bbl:.2f}, opex {r.opex_usd_bbl:.2f})"
        )
        print(r.products.select("label", "vol_pct_crude", "wt_pct_crude", "usd_per_bbl_crude"))
        print(r.units.select("label", "feed_bpd", "capacity", "utilisation", "shadow_usd_per_unit"))
        print("Why:", *r.reasons, sep="\n  - ")
    elif a.cmd == "homes":
        print(
            best_homes(a.crude, crudes, load_refineries(), prices).select(
                "rank", "refinery", "archetype", "value_vs_benchmark_usd_bbl", "reason"
            )
        )
    elif a.cmd == "crudes":
        print(
            best_crudes(refs[a.refinery_id], crudes, refs, prices).select(
                "rank", "crude", "api", "sulfur_wt", "value_vs_benchmark_usd_bbl", "reason"
            )
        )
    elif a.cmd == "matrix":
        m = value_matrix(
            crudes, archetype_refineries() if a.archetypes else load_refineries(), prices
        )
        print(
            m.pivot(
                on="archetype" if a.archetypes else "refinery_id",
                index="crude",
                values="value_vs_benchmark_usd_bbl",
            )
        )
        if a.csv:
            m.write_csv(a.csv)
        if a.db:
            from refinerylens.model.export import save_matrix

            print("saved run", save_matrix(m, prices, a.db))
    elif a.cmd == "scenario":
        print(
            price_scenario({a.key: a.delta}, crudes, archetype_refineries(), prices)
            .group_by("crude")
            .agg(pl.col("delta").mean())
            .sort("delta", descending=True)
        )
    elif a.cmd == "outage":
        print(
            unit_outage(a.refinery_id, a.unit, crudes, refs, prices).select(
                "crude", "base_netback", "scenario_netback", "netback_delta"
            )
        )
    elif a.cmd == "report":
        from refinerylens.model.report import draft_from_db, draft_weekly_report

        if a.db and a.old and a.new:
            text = draft_from_db(a.db, a.old, a.new)
        else:
            new_prices = prices.shocked(
                {"ulsd": 5.0, "gasoline": -3.0}, label="Demo week: diesel +5, gasoline -3"
            )
            text = draft_weekly_report(
                value_matrix(crudes, load_refineries(), prices),
                value_matrix(crudes, load_refineries(), new_prices),
                prices,
                new_prices,
            )
        if a.out:
            with open(a.out, "w") as fh:
                fh.write(text)
        print(text)
    print(NOTICE, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
