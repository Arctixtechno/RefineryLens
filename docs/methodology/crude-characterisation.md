# Crude characterisation

A crude assay describes how a crude distils and what each fraction is like.
RefineryLens converts each published assay into a standard internal form so
that any cut, blend or property can be computed the same way for every crude.

## Standard schema

Each assay is stored as whole-crude properties plus one row per cut. The
standard cuts and their true boiling point (TBP) ranges are:

| Cut (`cut`) | TBP range, °C | Main destination |
|---|---|---|
| `lpg` | < 20 | LPG pool, refinery fuel |
| `light_naphtha` | 20 – 80 | Isomerisation, gasoline blending |
| `heavy_naphtha` | 80 – 165 | Naphtha hydrotreater, then reformer |
| `kerosene` | 165 – 235 | Kerosene hydrotreater, jet pool |
| `diesel` | 235 – 325 | Diesel hydrotreater, ULSD pool |
| `atm_gasoil` | 325 – 370 | Gasoil hydrotreater, diesel or FCC feed |
| `vgo` | 370 – 565 | FCC or hydrocracker feed |
| `vacuum_residue` | 565+ | Coker, fuel oil, asphalt |

Properties carried per cut, where the assay reports them:

| Property | Symbol | Units | Used for |
|---|---|---|---|
| Yield | \(w_k, v_k\) | wt%, vol% | Material balance |
| Specific gravity, API | \(SG_k\), API | – | Mass ↔ volume, blending |
| Sulfur | \(S_k\) | wt% | Hydrotreater duty, SRU, sulfur specs |
| Total acid number | TAN | mg KOH/g | Metallurgy limit |
| Nitrogen | \(N_k\) | ppm wt | FCC and hydrocracker shifts |
| Nickel + vanadium | Ni+V | ppm wt | FCC catalyst deactivation |
| Conradson carbon | CCR | wt% | FCC conversion, coke yield |
| Research octane | RON | – | Gasoline pool |
| Smoke point, freeze point | SP, FP | mm, °C | Jet pool |
| Cetane index, cloud point | CI, CP | –, °C | ULSD pool |
| Pour point, viscosity | PP, \(\nu\) | °C, cSt | Fuel oil, crude handling |

## Density relations

API gravity and specific gravity (60/60 °F) are related by

\[
\text{API} = \frac{141.5}{SG} - 131.5,
\qquad
SG = \frac{141.5}{\text{API} + 131.5}.
\]

Weight and volume yields of cut \(k\) convert through the cut and crude
gravities:

\[
w_k = v_k \,\frac{SG_k}{SG_{\text{crude}}}.
\]

The engine balances mass, so volumetric capacities (b/d) are converted to
mass using the density of the stream that flows through the unit:

\[
m\;[\text{t/d}] = Q\;[\text{b/d}] \times 0.158987\;\frac{\text{m}^3}{\text{bbl}}
\times 0.999\,SG\;\frac{\text{t}}{\text{m}^3}.
\]

(The factor 0.999 is the density of water at 60 °F in t/m³.)

## Pseudo-components

Rather than storing only eight cuts, the engine splits each crude into about
75 narrow-boiling **pseudo-components** along its TBP curve. Each
pseudo-component \(i\) has a boiling range \([T_i^{lo}, T_i^{hi}]\), a volume
fraction \(v_i\), a mass fraction \(w_i\) and its own properties.

The TBP curve (cumulative volume % distilled against temperature) is built
from the assay cut points using monotone interpolation, so the curve never
folds back on itself. Pseudo-component properties are interpolated from the
cut properties placed at each cut's mid-volume point.

Working with pseudo-components makes three operations exact sums instead of
approximations:

- **Re-cutting** at any cut point: a cut is the set of pseudo-components whose
  boiling range lies inside the new cut points, with a split fraction for the
  one that straddles each boundary.
- **Blending crudes**: the blend's pseudo-component fractions are the
  weighted sums of each crude's fractions.
- **Cut properties**: every property of a cut is an aggregate of its
  pseudo-components using the blending rules below.

### Re-cutting

For a cut with boundaries \(T_a < T_b\), the volume yield is

\[
v_{[a,b]} = \sum_i v_i \,\phi_i(T_a, T_b),
\qquad
\phi_i = \frac{\max\!\big(0,\ \min(T_b, T_i^{hi}) - \max(T_a, T_i^{lo})\big)}
              {T_i^{hi} - T_i^{lo}},
\]

where \(\phi_i\) is the fraction of pseudo-component \(i\) that falls inside
the cut. The test suite checks that cut yields from any set of contiguous cut
points sum to 100%.

## Property aggregation rules

Not every property adds linearly. Each property is blended on the basis
(volume or mass) and through the index on which it behaves close to
linearly.

| Property | Basis | Rule |
|---|---|---|
| SG | Volume | Linear |
| RON | Volume | Linear (blending octane numbers can replace RON later) |
| Sulfur, nitrogen, TAN, Ni+V, CCR | Mass | Linear |
| Viscosity | Mass | Refutas viscosity blending number (VBN) |
| Cetane index | – | Recomputed with ASTM D976 from blended density and mid-boiling point |
| Smoke point, freeze point, cloud point, pour point | Volume | Approximate correlations through blending indices |
| RVP | Volume | Blending index \(RVP^{1.25}\) |

A volume-basis linear property \(q\) of a mixture of components \(i\) is

\[
q_{\text{mix}} = \frac{\sum_i v_i\, q_i}{\sum_i v_i},
\]

and a mass-basis property uses \(w_i\) in place of \(v_i\).

### Viscosity (Refutas)

\[
\text{VBN}_i = 14.534\,\ln\!\big(\ln(\nu_i + 0.8)\big) + 10.975,
\qquad
\text{VBN}_{\text{mix}} = \sum_i w_i\,\text{VBN}_i,
\]
\[
\nu_{\text{mix}} = \exp\!\left(\exp\!\left(\frac{\text{VBN}_{\text{mix}} - 10.975}{14.534}\right)\right) - 0.8,
\]

with kinematic viscosity \(\nu\) in cSt at a common temperature.

### Cetane index (ASTM D976)

\[
\text{CI} = 454.74 - 1641.416\,D + 774.74\,D^2 - 0.554\,B + 97.803\,(\log_{10} B)^2,
\]

where \(D\) is density at 15 °C in g/mL and \(B\) is the mid-boiling
temperature (50% distilled) in °C.

### Cold-flow and volatility indices

Pour, cloud and freeze points are blended through a power-law index of
absolute temperature, of the general form

\[
I_i = \left(\frac{T_i + 273.15}{T_{\text{ref}}}\right)^{1/\beta},
\qquad
I_{\text{mix}} = \sum_i v_i I_i,
\]

with an exponent \(\beta\) fitted per property. RVP uses
\(I = RVP^{1.25}\). These are approximations and are among the weaker parts
of the model; see [Limitations](../reference/limitations.md).

## Whole-crude screening properties

Two whole-crude properties drive refinery feasibility directly:

- **Sulfur** sets hydrotreating and sulfur recovery load.
- **TAN** sets corrosion risk. Most refineries are limited to a crude TAN
  (or blend TAN) below about 0.5 to 1.0 mg KOH/g unless their metallurgy is
  upgraded. Each refinery carries a TAN ceiling in the LP.

A useful characterisation factor for paraffinicity is the Watson K factor,

\[
K_W = \frac{T_b^{1/3}}{SG},
\]

with \(T_b\) the mean average boiling point in °R. Paraffinic stocks have
\(K_W \approx 12.5\) to 13; naphthenic and aromatic stocks are lower.

## Synthetic assays

New grades often have no published assay, only API gravity and sulfur (and
sometimes pour point or TAN). The **new-grade estimator** builds a synthetic
assay by regression on the assay library:

1. For each cut \(k\), fit volume yield against whole-crude API and sulfur,
   \[
   \hat v_k = a_k + b_k\,\text{API} + c_k\,S_{\text{crude}},
   \]
   then clip at zero and renormalise so \(\sum_k \hat v_k = 100\).
2. Distribute sulfur across cuts with library-average sulfur distribution
   ratios \(r_k = S_k / S_{\text{crude}}\), scaled so the mass balance on
   sulfur closes to the stated whole-crude sulfur.
3. Estimate cut gravities from a library regression on API, then rescale so
   the volume-weighted SG matches the stated whole-crude SG.
4. Fill other properties (CCR, metals, nitrogen) from library regressions on
   residue yield and API, and flag them as estimated.

Synthetic assays are clearly marked in all outputs, and their results carry
wider uncertainty than those of measured assays.
