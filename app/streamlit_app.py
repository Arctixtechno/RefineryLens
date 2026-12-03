"""RefineryLens Streamlit demo.

Run with:  streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import polars as pl
import streamlit as st

from refinerylens.crude.assay import STANDARD_CUTS
from refinerylens.crude.blend import blend
from refinerylens.crude.library import BENCHMARK, load_crudes
from refinerylens.model.prices import DEFAULT_DECK, PriceDeck
from refinerylens.model.ranking import best_crudes, best_homes, value_matrix
from refinerylens.model.run import run_crude
from refinerylens.model.scenarios import new_grade, price_scenario, shadow_prices, unit_outage
from refinerylens.model.slate import crude_prices_from_diffs, incremental_values, optimise_slate
from refinerylens.refinery.archetypes import ARCHETYPES, archetype_refineries
from refinerylens.refinery.library import load_refineries
from refinerylens.refinery.units import UNIT_LABELS

try:  # freight module (optional; delivered-basis netbacks when present)
    from refinerylens.freight import make_freight_fn

    FREIGHT_FN = make_freight_fn()
except Exception:  # noqa: BLE001 - any import/config problem just disables freight
    FREIGHT_FN = None

REPO_URL = "https://github.com/Arctixtechno/RefineryLens"
METHODOLOGY_URL = f"{REPO_URL}/blob/main/docs/methodology/overview.md"

# Palette (dataviz reference instance): one hue for magnitude, blue<->red diverging
BLUE, RED, NEUTRAL = "#257de0", "#ec4647", "#efefef"
INK, INK2, GRID = "#191919", "#666666", "#e7e7e7"
DIVERGING = [[0.0, RED], [0.5, NEUTRAL], [1.0, BLUE]]

DISCLAIMER = (
    "Directional model output on **illustrative data** (synthetic assays, fictional "
    "refineries, an illustrative price deck). Not investment or trading advice."
)

st.set_page_config(page_title="RefineryLens", layout="wide")


def style(fig: go.Figure, height: int = 420) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=10, t=40, b=10),
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(color=INK),
        legend=dict(orientation="h", y=1.08),
    )
    fig.update_xaxes(gridcolor=GRID, zeroline=False, title_font=dict(color=INK2))
    fig.update_yaxes(gridcolor=GRID, zeroline=False, title_font=dict(color=INK2))
    return fig


# ------------------------------------------------------------------ data
@st.cache_resource
def crudes():
    return load_crudes()


@st.cache_resource
def refineries():
    return {**load_refineries(), **archetype_refineries()}


def deck_from_state() -> PriceDeck:
    vals = {k: st.session_state.get(f"price_{k}", v[1]) for k, v in DEFAULT_DECK.items()}
    return PriceDeck.from_mapping(vals, label="Sidebar deck", illustrative=True)


def deck_key(deck: PriceDeck) -> tuple:
    return tuple(sorted(deck.prices.items()))


@st.cache_data(show_spinner="Solving the value matrix...")
def cached_matrix(dkey: tuple, scope: str, delivered: bool) -> pl.DataFrame:
    deck = PriceDeck.from_mapping(dict(dkey))
    refs = archetype_refineries() if scope == "Archetypes" else load_refineries()
    return value_matrix(crudes(), refs, deck, freight=FREIGHT_FN if delivered else None)


C, R = crudes(), refineries()
ref_label = {rid: f"{r.name}" for rid, r in R.items()}

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.title("RefineryLens")
    st.caption("What is a crude worth to each refinery?")
    st.info(DISCLAIMER)
    with st.expander("Price deck (illustrative)", expanded=False):
        for k, (unit, price, label) in DEFAULT_DECK.items():
            st.number_input(f"{label} (USD/{unit})", value=float(price), step=1.0, key=f"price_{k}")
    delivered = st.toggle(
        "Delivered basis (subtract freight)",
        value=FREIGHT_FN is not None,
        disabled=FREIGHT_FN is None,
        help="Subtracts indicative tanker/pipeline freight from each crude's netback, "
        "from its loading port to the refinery's region.",
    )
    if FREIGHT_FN is None:
        st.caption("Freight module not installed: netbacks are FOB refinery gate.")
    st.caption(
        f"Benchmark crude: **{BENCHMARK}**. Value = netback minus the benchmark's "
        "netback at the same refinery."
    )
    st.markdown(f"[Methodology]({METHODOLOGY_URL}) · [Source code]({REPO_URL})")

deck = deck_from_state()
FREIGHT = FREIGHT_FN if delivered else None


def freight_for(assay, refinery) -> float:
    return float(FREIGHT(assay, refinery)) if FREIGHT else 0.0


tabs = st.tabs(
    [
        "Crude x refinery",
        "Best homes",
        "Best crudes",
        "Value matrix",
        "Scenarios",
        "New grade",
        "Shadow prices",
        "Crude library",
        "Slate",
        "Weekly report",
        "About",
    ]
)

# ------------------------------------------------------------------ 1. single run
with tabs[0]:
    st.subheader("Run one crude at one refinery")
    c1, c2, c3 = st.columns([2, 3, 1])
    crude_name = c1.selectbox("Crude", list(C), index=list(C).index("Mars"))
    rid = c2.selectbox(
        "Refinery", list(R), format_func=ref_label.get, index=list(R).index("ill_tx_coking_a")
    )
    auto_fr = freight_for(C[crude_name], R[rid])
    freight = c3.number_input(
        "Freight USD/bbl",
        value=round(auto_fr, 2),
        step=0.25,
        key=f"fr_{crude_name}_{rid}_{delivered}",
        help="Defaults to the freight module's estimate when delivered basis is on.",
    )
    res = run_crude(C[crude_name], R[rid], deck, freight_usd_per_bbl=freight)
    if not res.feasible:
        st.error(f"Not runnable here: {res.reason_infeasible}")
    else:
        bench = run_crude(
            C[BENCHMARK],
            R[rid],
            deck,
            freight_usd_per_bbl=freight_for(C[BENCHMARK], R[rid]),
            enforce_limits=False,
        )
        m = st.columns(4)
        m[0].metric("Netback", f"${res.netback_usd_bbl:,.2f}/bbl")
        m[1].metric("Value vs benchmark", f"{res.netback_usd_bbl - bench.netback_usd_bbl:+.2f}")
        m[2].metric("Gross product worth", f"${res.gpw_usd_bbl:,.2f}/bbl")
        m[3].metric("Variable opex", f"${res.opex_usd_bbl:,.2f}/bbl")
        st.markdown("**Why:** " + (" · ".join(res.reasons) or "No notable drivers."))
        left, right = st.columns(2)
        prod = res.products.filter(pl.col("wt_pct_crude") > 0.01).sort("wt_pct_crude")
        fig = px.bar(
            prod.to_pandas(),
            x="wt_pct_crude",
            y="label",
            orientation="h",
            color_discrete_sequence=[BLUE],
            hover_data={"usd_per_bbl_crude": ":.2f", "vol_pct_crude": ":.1f"},
            labels={"wt_pct_crude": "wt% of crude", "label": ""},
            title="Product slate (wt% of crude)",
        )
        left.plotly_chart(style(fig), width="stretch")
        units = (
            res.units.filter(pl.col("capacity") > 0)
            .with_columns((pl.col("utilisation") * 100).alias("util_pct"))
            .sort("util_pct")
        )
        fig = px.bar(
            units.to_pandas(),
            x="util_pct",
            y="label",
            orientation="h",
            color_discrete_sequence=[BLUE],
            hover_data={"feed_bpd": ":,.0f", "capacity": ":,.0f", "shadow_usd_per_unit": ":.2f"},
            labels={"util_pct": "utilisation %", "label": ""},
            title="Unit utilisation",
        )
        fig.add_vline(x=100, line_color=INK2, line_dash="dot")
        right.plotly_chart(style(fig), width="stretch")
        st.markdown("**Binding constraints**")
        st.write(res.binding or ["None"])
        with st.expander("Product table and balances"):
            st.dataframe(res.products.to_pandas(), width="stretch")
            st.json({k: round(v, 6) for k, v in res.balances.items()})

# ------------------------------------------------------------------ 2. best homes
with tabs[1]:
    st.subheader("Best homes for a crude")
    crude_h = st.selectbox("Crude", list(C), index=list(C).index("WCS"), key="homes_crude")
    homes = best_homes(
        crude_h, crudes=C, refineries=load_refineries(), prices=deck, freight=FREIGHT
    )
    ok = homes.filter(pl.col("feasible"))
    if ok.height:
        fig = px.bar(
            ok.sort("value_vs_benchmark_usd_bbl").to_pandas(),
            x="value_vs_benchmark_usd_bbl",
            y="refinery",
            orientation="h",
            color_discrete_sequence=[BLUE],
            hover_data=["archetype", "reason"],
            labels={"value_vs_benchmark_usd_bbl": f"USD/bbl vs {BENCHMARK}", "refinery": ""},
            title=f"Value of {crude_h} by refinery",
        )
        st.plotly_chart(style(fig, 80 + 32 * ok.height), width="stretch")
    st.dataframe(
        homes.select(
            "rank",
            "refinery",
            "archetype",
            "padd",
            "value_vs_benchmark_usd_bbl",
            "netback_usd_bbl",
            "reason",
        ).to_pandas(),
        width="stretch",
        hide_index=True,
    )

# ------------------------------------------------------------------ 3. best crudes
with tabs[2]:
    st.subheader("Best crudes for a refinery")
    rid_c = st.selectbox("Refinery", list(R), format_func=ref_label.get, key="crudes_ref")
    ranked = best_crudes(R[rid_c], crudes=C, prices=deck, freight=FREIGHT)
    ok = ranked.filter(pl.col("feasible"))
    if ok.height:
        fig = px.bar(
            ok.sort("value_vs_benchmark_usd_bbl").to_pandas(),
            x="value_vs_benchmark_usd_bbl",
            y="crude",
            orientation="h",
            color_discrete_sequence=[BLUE],
            hover_data=["api", "sulfur_wt", "reason"],
            labels={"value_vs_benchmark_usd_bbl": f"USD/bbl vs {BENCHMARK}", "crude": ""},
            title=f"Crude slate ranking at {R[rid_c].name}",
        )
        st.plotly_chart(style(fig, 80 + 30 * ok.height), width="stretch")
    st.dataframe(
        ranked.select(
            "rank",
            "crude",
            "api",
            "sulfur_wt",
            "value_vs_benchmark_usd_bbl",
            "netback_usd_bbl",
            "reason",
        ).to_pandas(),
        width="stretch",
        hide_index=True,
    )

# ------------------------------------------------------------------ 4. value matrix
with tabs[3]:
    st.subheader("Value matrix")
    st.caption(
        "What each crude is worth at each refinery, relative to WTI Cushing run at the same "
        "plant" + (", after freight to the refinery's region." if delivered else ".")
    )
    v1, v2 = st.columns([2, 2])
    scope = v1.radio("Columns", ["Archetypes", "Illustrative refineries"], horizontal=True)
    sort_by = v2.radio("Sort crudes by", ["API (light to heavy)", "Best value"], horizontal=True)
    mat = cached_matrix(deck_key(deck), scope, delivered)
    ok = mat.filter(pl.col("feasible"))
    spread = (
        ok.group_by("crude")
        .agg(
            (
                pl.col("value_vs_benchmark_usd_bbl").max()
                - pl.col("value_vs_benchmark_usd_bbl").min()
            ).alias("spread"),
            pl.len().alias("homes"),
        )
        .filter(pl.col("homes") > 1)
        .sort("spread", descending=True)
    )
    top = ok.sort("value_vs_benchmark_usd_bbl", descending=True).row(0, named=True)
    k1, k2, k3 = st.columns(3)
    k1.metric("Pairs solved", f"{mat.height}", f"{ok.height} runnable", delta_color="off")
    k2.metric(
        "Highest value",
        f"{top['value_vs_benchmark_usd_bbl']:+.2f} $/bbl",
        f"{top['crude']} at {top['refinery'].replace(' (illustrative)', '')}",
        delta_color="off",
    )
    if spread.height:
        sp = spread.row(0, named=True)
        k3.metric(
            "Most location-sensitive",
            sp["crude"],
            f"{sp['spread']:.2f} $/bbl best-to-worst home",
            delta_color="off",
        )
    piv = mat.pivot(on="refinery", index="crude", values="value_vs_benchmark_usd_bbl")
    if sort_by.startswith("API"):
        order = [c.name for c in sorted(C.values(), key=lambda a: -a.api)]
    else:
        best = ok.group_by("crude").agg(pl.col("value_vs_benchmark_usd_bbl").max().alias("b"))
        bmap = dict(zip(best["crude"], best["b"], strict=True))
        order = sorted(C, key=lambda n: -(bmap.get(n) if bmap.get(n) is not None else -1e9))
    piv = piv.with_columns(pl.col("crude").cast(pl.Enum(order))).sort("crude")
    z = piv.drop("crude").to_numpy()
    cols = piv.drop("crude").columns
    lim = float(max(abs(pl.Series(z.ravel()).drop_nans().drop_nulls()).max() or 1, 1))
    fig = go.Figure(
        go.Heatmap(
            z=z,
            x=[c.replace(" (illustrative)", "").replace(" archetype", "") for c in cols],
            y=[
                f"{n}  ({C[n].api:.0f}° API, {C[n].sulfur_wt:.1f}% S)"
                for n in piv["crude"].cast(pl.Utf8).to_list()
            ],
            colorscale=DIVERGING,
            zmid=0,
            zmin=-lim,
            zmax=lim,
            xgap=2,
            ygap=2,
            text=[[("" if v != v or v is None else f"{v:+.1f}") for v in row] for row in z],
            texttemplate="%{text}",
            hovertemplate="%{y} at %{x}: %{z:+.2f} USD/bbl<extra></extra>",
            colorbar=dict(title="USD/bbl"),
        )
    )
    fig = style(fig, 120 + 34 * len(order))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(showgrid=False)
    st.plotly_chart(fig, width="stretch")
    st.caption(
        "Blank cells: crude excluded by the refinery's TAN or sulfur limit. Blue = worth "
        "more than the benchmark, red = less. Illustrative data; directional only."
    )
    with st.expander("Table view"):
        st.dataframe(mat.to_pandas(), width="stretch", hide_index=True)

# ------------------------------------------------------------------ 5. scenarios
with tabs[4]:
    st.subheader("Price scenario")
    s1, s2 = st.columns(2)
    key = s1.selectbox(
        "Price", [k for k in DEFAULT_DECK if k != "wti"], index=list(DEFAULT_DECK).index("ulsd") - 1
    )
    dv = s2.number_input("Change (USD per unit)", value=5.0, step=1.0)
    if st.button("Run price scenario"):
        df = price_scenario({key: dv}, crudes=C, refineries=archetype_refineries(), prices=deck)
        agg = df.group_by("crude").agg(pl.col("delta").mean().alias("avg_delta")).sort("avg_delta")
        fig = px.bar(
            agg.to_pandas(),
            x="avg_delta",
            y="crude",
            orientation="h",
            color_discrete_sequence=[BLUE],
            labels={"avg_delta": "change in value vs benchmark, USD/bbl", "crude": ""},
            title=f"Who gains if {key} moves {dv:+g}? (average across archetypes)",
        )
        st.plotly_chart(style(fig), width="stretch")
        st.dataframe(df.to_pandas(), width="stretch", hide_index=True)

    st.subheader("Unit outage")
    o1, o2 = st.columns(2)
    rid_o = o1.selectbox(
        "Refinery", list(load_refineries()), format_func=ref_label.get, key="outage_ref"
    )
    avail = [u for u, cap in R[rid_o].units.items() if cap > 0 and u != "cdu"]
    unit = o2.selectbox("Unit offline", avail, format_func=lambda u: UNIT_LABELS.get(u, u))
    if st.button("Run outage"):
        df = unit_outage(rid_o, unit, crudes=C, prices=deck)
        fig = px.bar(
            df.drop_nulls("netback_delta").sort("netback_delta").to_pandas(),
            x="netback_delta",
            y="crude",
            orientation="h",
            color_discrete_sequence=[RED],
            labels={"netback_delta": "change in netback, USD/bbl", "crude": ""},
            title=f"{UNIT_LABELS.get(unit, unit)} offline at {R[rid_o].name}",
        )
        st.plotly_chart(style(fig), width="stretch")
        st.dataframe(df.to_pandas(), width="stretch", hide_index=True)

# ------------------------------------------------------------------ 6. new grade
with tabs[5]:
    st.subheader("New-grade estimator")
    st.caption(
        "Enter API and sulfur (plus TAN/pour if known) to get a synthetic assay and "
        "its likely buyers. Estimates only."
    )
    g = st.columns(5)
    gname = g[0].text_input("Name", "New grade")
    gapi = g[1].number_input("API", value=32.0, step=0.5)
    gs = g[2].number_input("Sulfur wt%", value=0.15, step=0.05, format="%.2f")
    gtan = g[3].number_input("TAN", value=0.15, step=0.05)
    gpour = g[4].number_input("Pour point C", value=40.0, step=1.0)
    method = st.radio("Method", ["Correlation", "Library regression"], horizontal=True)
    assay, homes = new_grade(
        gapi,
        gs,
        gname,
        tan=gtan,
        pour_c=gpour,
        use_library=method == "Library regression",
        prices=deck,
    )
    a, b = st.columns(2)
    a.dataframe(
        assay.cuts().select("cut", "vol_frac", "wt_frac", "api", "sulfur_wt", "ccr_wt").to_pandas(),
        hide_index=True,
    )
    b.dataframe(
        homes.select("rank", "refinery", "value_vs_benchmark_usd_bbl", "reason").to_pandas(),
        hide_index=True,
    )

# ------------------------------------------------------------------ 7. shadow prices
with tabs[6]:
    st.subheader("Shadow-price explorer")
    p1, p2 = st.columns(2)
    rid_s = p1.selectbox("Refinery", list(R), format_func=ref_label.get, key="sp_ref")
    crude_s = p2.selectbox("Crude", list(C), key="sp_crude")
    try:
        sp = shadow_prices(R[rid_s], C[crude_s], prices=deck)
        sp = sp.filter(pl.col("capacity") > 0)
        fig = px.bar(
            sp.sort("shadow_usd_per_unit").to_pandas(),
            x="shadow_usd_per_unit",
            y="label",
            orientation="h",
            color_discrete_sequence=[BLUE],
            labels={"shadow_usd_per_unit": "USD/day per extra b/d (st/d for SRU)", "label": ""},
            title="Value of one more unit of capacity",
        )
        st.plotly_chart(style(fig), width="stretch")
        st.dataframe(sp.to_pandas(), hide_index=True, width="stretch")
    except ValueError as e:
        st.error(str(e))

# ------------------------------------------------------------------ 8. crude library
with tabs[7]:
    st.subheader("Crude library (illustrative)")
    st.dataframe(
        pl.DataFrame([a.summary() for a in C.values()]).to_pandas(),
        hide_index=True,
        width="stretch",
    )
    pick = st.multiselect("Compare TBP curves", list(C), default=["WTI Cushing", "Maya"])
    if pick:
        frames = [C[n].tbp_curve().with_columns(pl.lit(n).alias("crude")) for n in pick[:3]]
        fig = px.line(
            pl.concat(frames).to_pandas(),
            x="cum_vol_pct",
            y="temp_c",
            color="crude",
            color_discrete_sequence=["#257de0", "#f47230", "#00b894"],
            labels={"cum_vol_pct": "cumulative vol % distilled", "temp_c": "TBP, C"},
            title="TBP curves (first three selected)",
        )
        fig.update_traces(line_width=2)
        st.plotly_chart(style(fig), width="stretch")
    st.markdown("**Re-cut a crude**")
    rc1, rc2, rc3 = st.columns(3)
    rcrude = rc1.selectbox("Crude to re-cut", list(C), key="recut_crude")
    kero_end = rc2.slider("Kerosene end point (C)", 200, 290, 235)
    diesel_end = rc3.slider("Diesel end point (C)", 300, 370, 325)
    st.dataframe(
        C[rcrude]
        .recut({"kerosene": kero_end, "diesel": max(diesel_end, kero_end)})
        .select("cut", "t_lo", "t_hi", "vol_frac", "api", "sulfur_wt", "cetane_index", "freeze_c")
        .to_pandas(),
        hide_index=True,
    )
    st.markdown("**Blend two crudes**")
    b1, b2, b3 = st.columns(3)
    ba = b1.selectbox("Crude A", list(C), index=0, key="blend_a")
    bb = b2.selectbox("Crude B", list(C), index=list(C).index("Maya"), key="blend_b")
    fa = b3.slider("Share of A (vol)", 0.0, 1.0, 0.5)
    mix = blend([C[ba], C[bb]], [fa, 1 - fa])
    st.write(mix.summary())
    cut_list = ", ".join(f"{c.name} {c.t_lo:g}-{c.t_hi:g}C" for c in STANDARD_CUTS)
    st.caption(f"Standard cuts used: {cut_list}")

# ------------------------------------------------------------------ 9. slate
with tabs[8]:
    st.subheader("Slate optimiser")
    st.caption(
        "Set crude differentials to WTI and optional max rates; the LP picks the "
        "margin-maximising slate. LPs pick corner solutions, so set realistic limits."
    )
    rid_sl = st.selectbox(
        "Refinery", list(load_refineries()), format_func=ref_label.get, key="slate_ref"
    )
    ref_sl = R[rid_sl]
    default_diffs = {
        "WTI Cushing": 0.0,
        "LLS": 1.5,
        "Mars": -2.5,
        "Arab Medium": -3.0,
        "Maya": -8.0,
        "WCS": -11.0,
        "Eagle Ford Light": 0.5,
    }
    editor = st.data_editor(
        pl.DataFrame(
            {
                "crude": list(default_diffs),
                "diff_to_wti": list(default_diffs.values()),
                "max_bpd": [ref_sl.cdu_bpd] * len(default_diffs),
            }
        ).to_pandas(),
        num_rows="dynamic",
        hide_index=True,
        key=f"slate_editor_{rid_sl}",
        column_config={"crude": st.column_config.SelectboxColumn(options=list(C))},
    )
    rows = [r for r in editor.to_dict("records") if r.get("crude") in C]
    if rows and st.button("Optimise slate"):
        diffs = {r["crude"]: float(r["diff_to_wti"] or 0.0) for r in rows}
        bounds = {r["crude"]: (0.0, float(r["max_bpd"] or ref_sl.cdu_bpd)) for r in rows}
        res = optimise_slate(ref_sl, C, crude_prices_from_diffs(diffs, deck), deck, bounds=bounds)
        st.metric("Margin after crude cost", f"${res.margin_usd_bbl:,.2f}/bbl")
        st.dataframe(res.slate.to_pandas(), hide_index=True)
        st.markdown("**Why:** " + " · ".join(res.run.reasons))

    st.subheader("Which crudes beat the current slate?")
    st.caption(
        "Breakeven = the most the refinery could pay for a 10% swap into its current "
        "slate and keep the same margin (current slate assumed bought at WTI)."
    )
    cur = st.multiselect(
        "Current slate (equal shares)", list(C), default=["WTI Cushing", "Mars"], key="cur_slate"
    )
    if cur and st.button("Value alternatives"):
        share = ref_sl.cdu_bpd / len(cur)
        iv = incremental_values(ref_sl, {n: share for n in cur}, candidates=C, prices=deck)
        fig = px.bar(
            iv.sort("breakeven_vs_wti").to_pandas(),
            x="breakeven_vs_wti",
            y="crude",
            orientation="h",
            color_discrete_sequence=[BLUE],
            labels={"breakeven_vs_wti": "breakeven differential to WTI, USD/bbl", "crude": ""},
            title="Breakeven vs current slate",
        )
        st.plotly_chart(style(fig, 80 + 30 * iv.height), width="stretch")
        st.dataframe(iv.to_pandas(), hide_index=True)

# ------------------------------------------------------------------ 10. about
with tabs[9]:
    st.subheader("Auto-drafted weekly report")
    st.caption(
        "Drafts the weekly note from the change in the value matrix between two "
        "price decks. Here: the current sidebar deck versus a shocked one."
    )
    w1, w2, w3 = st.columns(3)
    wkey = w1.selectbox(
        "Price that moves",
        [k for k in DEFAULT_DECK if k != "wti"],
        index=list(DEFAULT_DECK).index("ulsd") - 1,
        key="rep_key",
    )
    wdv = w2.number_input("Move (USD per unit)", value=5.0, step=1.0, key="rep_dv")
    wscope = w3.radio("Refineries", ["Illustrative refineries", "Archetypes"], key="rep_scope")
    if st.button("Draft report"):
        from refinerylens.model.report import draft_weekly_report

        new_deck = deck.shocked({wkey: wdv})
        refs_r = archetype_refineries() if wscope == "Archetypes" else load_refineries()
        with st.spinner("Re-solving both weeks..."):
            m_old = value_matrix(C, refs_r, deck, freight=FREIGHT)
            m_new = value_matrix(C, refs_r, new_deck, freight=FREIGHT)
        text = draft_weekly_report(m_old, m_new, deck, new_deck)
        st.download_button("Download Markdown", text, file_name="refinerylens-weekly.md")
        st.markdown(text)

# ------------------------------------------------------------------ 11. about
with tabs[10]:
    st.subheader("About")
    st.markdown(
        f"Full write-up: [methodology]({METHODOLOGY_URL}) · [README and source]({REPO_URL})"
    )
    st.markdown(f"""
RefineryLens estimates what a crude oil is worth to each refinery configuration with a
delta-base refinery LP (Pyomo + HiGHS). {DISCLAIMER}

**Archetypes**
""")
    for k, v in ARCHETYPES.items():
        st.markdown(f"- **{v['label']}** (`{k}`): {v['description']}")
    st.markdown("""
**Method in one paragraph.** Each assay is held as ~75 narrow TBP pseudo-components; cuts,
re-cuts and blends are sums over them. For a crude x refinery pair the LP routes every cut
through the units the plant has (capacities, FCC/hydrocracker feed limits, hydrogen and
sulfur-recovery balances) into product pools with the specs that bind (gasoline RON, RVP,
sulfur; jet smoke/freeze/sulfur; ULSD sulfur/cetane/cloud; fuel oil sulfur/viscosity) and
maximises product revenue minus variable cost. Netback = that margin per barrel minus
freight. Mass, sulfur and hydrogen balances are checked on every solve.
""")
    st.markdown("**Calibration against EIA (first pass)**")
    from refinerylens.model.calibration import EIA_SOURCE, system_yields

    st.dataframe(system_yields(deck).to_pandas(), hide_index=True)
    st.caption(EIA_SOURCE + " Capacity-weighted archetypes on representative slates.")
