"""Hand-made fixtures that mimic each source's documented layout.

Spreadsheets are generated at test time (no binary blobs, no real publisher files in
the repo). All numbers are invented and only need to be self-consistent.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def write_xlsx(path: Path, sheets: dict[str, list[list]]) -> Path:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    wb.save(path)
    return path


# --------------------------------------------------------------------------- capacity

CAP_HEADER = [
    "CORPORATION",
    "COMPANY_NAME",
    "SURVEY",
    "PERIOD",
    "SITE",
    "STATE_NAME",
    "PADD",
    "RDIST_LABEL",
    "PRODUCT",
    "SUPPLY",
    "QUANTITY",
]


DSD = " Downstream Charge Capacity (barrels per stream day)"
PSD = " Production Capacity (barrels per stream day)"
CDU_CD = "Atmospheric Crude Distillation Capacity (barrels per calendar day)"
CDU_SD = "Atmospheric Crude Distillation Capacity (barrels per stream day)"


def _cap_rows():
    rows = []

    def add(corp, comp, site, state, padd, dist, product, supply, qty):
        rows.append([corp, comp, "EIA-820", 2026, site, state, padd, dist, product, supply, qty])

    # Deep conversion: FCC + coker, Texas Gulf Coast.
    a = ("Gulfco Holdings", "Gulfco Refining LP", "Port Example", "Texas", 3, "Texas Gulf Coast")
    add(*a, CDU_CD, "Operating", 300000)
    add(*a, CDU_CD, "Idle", 10000)
    add(*a, CDU_SD, "Operating", 320000)
    add(*a, "Vacuum Distillation" + DSD, "Operable", 160000)
    add(*a, "Thermal Cracking, Delayed Coking" + DSD, "Operable", 80000)
    add(*a, "Catalytic Cracking, Fresh Feed" + DSD, "Operable", 100000)
    add(*a, "Catalytic Cracking, Recycled Feed" + DSD, "Operable", 5000)
    add(*a, "Catalytic Hydrocracking, Gas Oil" + DSD, "Operable", 20000)
    add(*a, "Catalytic Reforming, High Pressure" + DSD, "Operable", 40000)
    add(*a, "Desulfurization, Naphtha/Reformer Feed" + DSD, "Operable", 45000)
    add(*a, "Desulfurization, Kerosene/Jet Fuel" + DSD, "Operable", 30000)
    add(*a, "Desulfurization, Diesel Fuel" + DSD, "Operable", 60000)
    add(*a, "Desulfurization, Other Distillate" + DSD, "Operable", 10000)
    add(*a, "Desulfurization, Heavy Gas Oil" + DSD, "Operable", 50000)
    add(*a, "Alkylates" + PSD, "Operable", 20000)
    add(*a, "Isomers (Isopentane and Isohexane)" + PSD, "Operable", 8000)
    add(*a, "Hydrogen (MMcfd) Production Capacity", "Operable", 90)
    add(*a, "Sulfur (short tons/day) Production Capacity", "Operable", 900)
    # Hydroskimmer, PADD 1.
    b = (None, "Skim Energy Inc", "Smalltown", "Pennsylvania", 1, "Appalachian No. 1")
    add(*b, CDU_CD, "Operating", 20000)
    add(*b, "Catalytic Reforming, Low Pressure" + DSD, "Operable", 4000)
    add(*b, "Desulfurization, Naphtha/Reformer Feed" + DSD, "Operable", 4500)
    # Topping plant, idle only, Alaska.
    c = (None, "North Topping Co", "Iceville", "Alaska", 5, "Alaska")
    add(*c, CDU_CD, "Idle", 5000)
    # Hydrocracking refinery, California.
    d = ("West Holdings", "West Coast Refining LLC", "Bay City", "California", 5, "California")
    add(*d, CDU_CD, "Operating", 150000)
    add(*d, "Vacuum Distillation" + DSD, "Operable", 90000)
    add(*d, "Catalytic Hydrocracking, Distillate" + DSD, "Operable", 30000)
    add(*d, "Catalytic Hydrocracking, Gas Oil" + DSD, "Operable", 30000)
    add(*d, "Catalytic Cracking, Fresh Feed" + DSD, "Operable", 20000)
    add(*d, "Catalytic Reforming, Low Pressure" + DSD, "Operable", 25000)
    # Footer / noise rows EIA files carry.
    rows.append([None] * len(CAP_HEADER))
    rows.append(["Source: U.S. Energy Information Administration, Form EIA-820"] + [None] * 10)
    return rows


@pytest.fixture
def capacity_xlsx(tmp_path) -> Path:
    title = [["Refinery Capacity Report, data as of January 1, 2026"]]
    return write_xlsx(
        tmp_path / "refcap26.xlsx", {"Refinery": title + [[]] + [CAP_HEADER] + _cap_rows()}
    )


@pytest.fixture
def capacity_wide_csv() -> Path:
    return FIXTURES / "refcap_wide_sample.csv"


# --------------------------------------------------------------------------- imports


@pytest.fixture
def imports_csv() -> Path:
    return FIXTURES / "eia814_sample.csv"


# --------------------------------------------------------------------------- assays


def equinor_rows():
    cuts = [  # name, start, end, wt, vol, sg, S, extra
        ("Butane and lighter", "IBP", "C5", 2.0, 3.0, 0.57, 0.0),
        ("Light naphtha", "C5", 65, 6.0, 7.5, 0.66, 0.001),
        ("Light naphtha", 65, 100, 6.0, 7.0, 0.72, 0.003),
        ("Heavy naphtha", 100, 150, 10.0, 11.0, 0.75, 0.01),
        ("Heavy naphtha", 150, 200, 9.0, 9.5, 0.78, 0.02),
        ("Kerosene", 200, 250, 9.0, 9.2, 0.81, 0.08),
        ("Gasoil", 250, 300, 8.0, 8.0, 0.84, 0.2),
        ("Gasoil", 300, 350, 8.0, 7.8, 0.86, 0.35),
        ("Atm gasoil", 350, 370, 3.0, 2.9, 0.875, 0.45),
        ("VGO", 370, 450, 11.0, 10.4, 0.90, 0.6),
        ("VGO", 450, 550, 10.0, 9.2, 0.93, 0.8),
        ("Residue", 550, "FBP", 18.0, 14.5, 1.0, 1.1),
        ("Atm residue", 350, "FBP", 42.0, 37.0, 0.95, 0.85),
        ("Long residue", 370, "FBP", 39.0, 34.1, 0.955, 0.87),
    ]
    head = [None, "Whole crude"] + [c[0] for c in cuts]
    start = ["Start (°C)", None] + [c[1] for c in cuts]
    end = ["End (°C)", None] + [c[2] for c in cuts]
    ywt = ["Yield (% wt)", 100.0] + [c[3] for c in cuts]
    yvol = ["Yield (% vol)", 100.0] + [c[4] for c in cuts]
    cum = ["Cumulative yield (% wt)", None] + [None] * len(cuts)
    dens = ["Density @ 15°C (g/cc)", 0.8350] + [c[5] for c in cuts]
    sul = ["Total sulphur (% wt)", 0.30] + [c[6] for c in cuts]
    merc = ["Mercaptan sulphur (ppm)", 20] + [5] * len(cuts)
    tan = ["Acidity (mg KOH/g)", 0.12] + [0.05] * len(cuts)
    nit = ["Total Nitrogen (ppm)", 900] + [None] * 9 + [500, 1500, 3000, 2200, 2400]
    visc = ["Viscosity 20°C (cSt)", 5.1] + [None] * len(cuts)
    ron = ["RON (Clear)", None, None, 78, 65, 55, 45] + [None] * 9
    smoke = ["Smoke point (mm)", None] + [None] * 5 + [24] + [None] * 8
    frz = ["Freezing point (°C)", None] + [None] * 5 + [-52] + [None] * 8
    cet = ["Cetane index", None] + [None] * 6 + [48, 53] + [None] * 6
    cloud = ["Cloud point (°C)", None] + [None] * 6 + [-20, -5] + [None] * 6
    pour = ["Pour point (°C)", -15] + [None] * 8 + [10, 30, 40, 45, 25, 28]
    ccr = ["Conradson carbon residue (% wt)", 2.5] + [None] * 10 + [0.5, 14.0, 6.0, 6.5]
    ni = ["Nickel (ppm)", 4.0] + [None] * 11 + [22.0, 9.5, 10.2]
    van = ["Vanadium (ppm)", 6.0] + [None] * 11 + [33.0, 14.1, 15.2]
    return [
        ["Equinor crude oil assay"],
        ["Crude", "Testcrude Light"],
        ["Reference", "TESTCRUDE2025"],
        ["Origin", "Norway"],
        ["Sample date", "2025-03-01"],
        [],
        head,
        start,
        end,
        ywt,
        yvol,
        cum,
        dens,
        sul,
        merc,
        tan,
        nit,
        visc,
        ron,
        smoke,
        frz,
        cet,
        cloud,
        pour,
        ccr,
        ni,
        van,
    ]


def bp_rows():
    names = ["IBP-C5", "C5-95", "95-175", "175-235", "235-350", "350-370", "370-550", "550+"]
    return [
        ["BP Crude Assay"],
        ["Crude name:", "Example Blend"],
        ["Country:", "Brazil"],
        ["Assay ref:", "EXBL24"],
        [],
        ["Cut (°C)", "Crude"] + names,
        ["Yield on crude (% wt)", 100] + [1.5, 10, 15, 12, 20, 3, 22, 16.5],
        ["Yield on crude (% vol)", 100] + [2.4, 12, 16.5, 12.4, 19.6, 2.8, 20.3, 14],
        ["API gravity", 29.5] + [None, 75, 55, 44, 35, 27, 21, 9],
        ["Sulphur (% wt)", 0.65] + [0.0, 0.002, 0.01, 0.08, 0.35, 0.6, 0.8, 1.4],
        ["Total acid number (mgKOH/g)", 0.9] + [None, 0.02, 0.1, 0.4, 0.9, 1.2, 1.5, 0.8],
        ["Nitrogen (ppm)", 2600] + [None] * 4 + [400, 1200, 2500, 6000],
        ["Nickel (ppm)", 14] + [None] * 7 + [70],
        ["Vanadium (ppm)", 18] + [None] * 7 + [95],
        ["Micro carbon residue (% wt)", 5.0] + [None] * 6 + [0.4, 25.0],
        ["Pour point (°C)", -9] + [None] * 4 + [-12, 15, 36, 60],
    ]


def exxon_rows():
    names = [
        "Butane and Lighter",
        "Lt. Naphtha C5-165F",
        "Hvy Naphtha 165-330F",
        "Kerosene 330-480F",
        "Diesel 480-650F",
        "Vacuum Gas Oil 650-1000F",
        "Vacuum Residue 1000F+",
    ]
    return [
        ["ExxonMobil Crude Assay"],
        ["Crude Name", "Sample Heavy"],
        ["Origin", "Canada"],
        ["Assay Date", "2024-11"],
        [],
        ["Cut", "Whole Crude"] + names,
        ["Yield on crude (wt%)", 100] + [1, 5, 12, 14, 18, 28, 22],
        ["Yield on crude (vol%)", 100] + [1.6, 6.6, 14, 15, 18.4, 26.4, 18],
        ["Gravity, API", 21.0] + [None, 82, 56, 41, 32, 20, 6],
        ["Sulfur (wt%)", 3.2] + [0, 0.01, 0.05, 0.3, 1.4, 3.0, 5.4],
        ["Total Acid Number (mgKOH/g)", 1.1] + [None] * 7,
        ["Nickel (ppm)", 60] + [None] * 6 + [270],
        ["Vanadium (ppm)", 150] + [None] * 6 + [680],
        ["Freeze Point (°F)", None] + [None, None, None, -58, None, None, None],
        ["Pour Point (°F)", -4] + [None, None, None, None, 14, 86, 140],
        ["Conradson Carbon Residue (wt%)", 10] + [None] * 5 + [0.8, 30],
    ]


@pytest.fixture
def equinor_xlsx(tmp_path) -> Path:
    return write_xlsx(tmp_path / "testcrude_light.xlsx", {"Summary": equinor_rows()})


@pytest.fixture
def bp_xlsx(tmp_path) -> Path:
    return write_xlsx(
        tmp_path / "example_blend.xlsx", {"Notes": [["Disclaimer text"]], "Assay": bp_rows()}
    )


@pytest.fixture
def exxon_xlsx(tmp_path) -> Path:
    return write_xlsx(tmp_path / "sample_heavy.xlsx", {"Summary": exxon_rows()})


@pytest.fixture
def assay_dir(tmp_path, equinor_xlsx, bp_xlsx, exxon_xlsx) -> Path:
    (tmp_path / "broken.xlsx").write_bytes(b"not a spreadsheet")
    return tmp_path
