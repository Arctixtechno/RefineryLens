"""DuckDB DDL for every table the ingest layer writes.

These names and columns are the contract with the model layer (crude/, refinery/,
model/). Change them only together with the core code that reads them.

Conventions
-----------
* Process-unit capacities are barrels per calendar day (b/cd). Where EIA only
  publishes barrels per stream day we convert with EIA's own factor (b/cd = 0.95 b/sd).
* Hydrogen capacity is MMcfd, sulfur recovery is short tons per day.
* Temperatures are degrees C, yields are percent of whole crude.
* Sulfur is wt%, nitrogen / metals are ppm by weight, TAN is mg KOH/g.
"""

from __future__ import annotations

# Canonical unit names agreed with the core thread. Extra units (visbreaker, sda,
# gasoline_ht, other_ht, coke_production, ...) may also appear; the model ignores
# names it does not know.
CANONICAL_UNITS: tuple[str, ...] = (
    "cdu",
    "vdu",
    "fcc",
    "hydrocracker",
    "coker",
    "reformer",
    "alkylation",
    "isomerization",
    "nht",
    "kero_ht",
    "diesel_ht",
    "gasoil_ht",
    "resid_ht",
    "hydrogen",
    "sulfur",
)

ARCHETYPES: tuple[str, ...] = ("topping", "hydroskimming", "fcc", "fcc_coker", "hydrocracking")

STANDARD_CUTS: tuple[str, ...] = (
    "lpg",
    "light_naphtha",
    "heavy_naphtha",
    "kerosene",
    "diesel",
    "atm_gasoil",
    "vgo",
    "vacuum_residue",
)

# Columns of assay_cuts, in order. Parsers always emit every column (nulls allowed).
ASSAY_CUT_COLUMNS: tuple[str, ...] = (
    "assay_id",
    "cut",
    "std_cut",
    "tbp_start_c",
    "tbp_end_c",
    "yield_wt",
    "yield_vol",
    "density",
    "api",
    "sulfur_wt",
    "tan",
    "nitrogen_ppm",
    "ni_ppm",
    "v_ppm",
    "ccr_wt",
    "ron",
    "smoke_point_mm",
    "freeze_point_c",
    "cetane_index",
    "cloud_point_c",
    "pour_point_c",
    "viscosity_cst",
)

ASSAY_COLUMNS: tuple[str, ...] = (
    "assay_id",
    "name",
    "source",
    "origin_country",
    "api",
    "density",
    "sulfur_wt",
    "tan",
    "pour_point_c",
    "nitrogen_ppm",
    "ni_ppm",
    "v_ppm",
    "ccr_wt",
    "ref_date",
    "source_file",
    "yield_closure_wt",
)

DDL: dict[str, str] = {
    "refineries": """
        CREATE TABLE IF NOT EXISTS refineries (
            refinery_id   VARCHAR NOT NULL,
            year          INTEGER NOT NULL,
            corporation   VARCHAR,
            company       VARCHAR,
            site          VARCHAR,
            state         VARCHAR,
            padd          INTEGER,
            refining_district VARCHAR,
            cdu_bpcd      DOUBLE,
            cdu_operating_bpcd DOUBLE,
            cdu_idle_bpcd DOUBLE,
            archetype     VARCHAR,
            PRIMARY KEY (refinery_id, year)
        )""",
    "refinery_units": """
        CREATE TABLE IF NOT EXISTS refinery_units (
            refinery_id  VARCHAR NOT NULL,
            year         INTEGER NOT NULL,
            unit         VARCHAR NOT NULL,
            capacity     DOUBLE,
            capacity_uom VARCHAR,
            capacity_bpsd DOUBLE,
            source_label VARCHAR,
            PRIMARY KEY (refinery_id, year, unit)
        )""",
    "imports": """
        CREATE TABLE IF NOT EXISTS imports (
            period        DATE NOT NULL,
            company       VARCHAR,
            line_num      INTEGER,
            product_code  VARCHAR,
            product       VARCHAR,
            port_code     VARCHAR,
            port_city     VARCHAR,
            port_state    VARCHAR,
            port_padd     INTEGER,
            country_code  VARCHAR,
            country       VARCHAR,
            quantity_kbbl DOUBLE,
            sulfur        DOUBLE,
            api           DOUBLE,
            processing_company VARCHAR,
            processing_facility VARCHAR,
            processing_state VARCHAR,
            processing_padd INTEGER,
            is_crude      BOOLEAN,
            crude_class   VARCHAR,
            refinery_id   VARCHAR,
            match_score   DOUBLE
        )""",
    "prices": """
        CREATE TABLE IF NOT EXISTS prices (
            date      DATE NOT NULL,
            series_id VARCHAR NOT NULL,
            product   VARCHAR,
            location  VARCHAR,
            value     DOUBLE,
            unit      VARCHAR,
            PRIMARY KEY (date, series_id)
        )""",
    "padd_stats": """
        CREATE TABLE IF NOT EXISTS padd_stats (
            period    DATE NOT NULL,
            frequency VARCHAR NOT NULL,
            series_id VARCHAR NOT NULL,
            metric    VARCHAR,
            padd      VARCHAR,
            value     DOUBLE,
            unit      VARCHAR,
            PRIMARY KEY (period, frequency, series_id)
        )""",
    "assays": """
        CREATE TABLE IF NOT EXISTS assays (
            assay_id       VARCHAR PRIMARY KEY,
            name           VARCHAR,
            source         VARCHAR,
            origin_country VARCHAR,
            api            DOUBLE,
            density        DOUBLE,
            sulfur_wt      DOUBLE,
            tan            DOUBLE,
            pour_point_c   DOUBLE,
            nitrogen_ppm   DOUBLE,
            ni_ppm         DOUBLE,
            v_ppm          DOUBLE,
            ccr_wt         DOUBLE,
            ref_date       VARCHAR,
            source_file    VARCHAR,
            yield_closure_wt DOUBLE
        )""",
    "assay_cuts": """
        CREATE TABLE IF NOT EXISTS assay_cuts (
            assay_id       VARCHAR NOT NULL,
            cut            VARCHAR NOT NULL,
            std_cut        VARCHAR,
            tbp_start_c    DOUBLE,
            tbp_end_c      DOUBLE,
            yield_wt       DOUBLE,
            yield_vol      DOUBLE,
            density        DOUBLE,
            api            DOUBLE,
            sulfur_wt      DOUBLE,
            tan            DOUBLE,
            nitrogen_ppm   DOUBLE,
            ni_ppm         DOUBLE,
            v_ppm          DOUBLE,
            ccr_wt         DOUBLE,
            ron            DOUBLE,
            smoke_point_mm DOUBLE,
            freeze_point_c DOUBLE,
            cetane_index   DOUBLE,
            cloud_point_c  DOUBLE,
            pour_point_c   DOUBLE,
            viscosity_cst  DOUBLE,
            PRIMARY KEY (assay_id, cut)
        )""",
    "tbp_curve": """
        CREATE TABLE IF NOT EXISTS tbp_curve (
            assay_id    VARCHAR NOT NULL,
            pct_off_vol DOUBLE,
            pct_off_wt  DOUBLE,
            temp_c      DOUBLE NOT NULL,
            PRIMARY KEY (assay_id, temp_c)
        )""",
    "ingest_log": """
        CREATE TABLE IF NOT EXISTS ingest_log (
            run_at   TIMESTAMP NOT NULL,
            dataset  VARCHAR NOT NULL,
            source   VARCHAR,
            n_rows   BIGINT,
            status   VARCHAR,
            message  VARCHAR
        )""",
}
