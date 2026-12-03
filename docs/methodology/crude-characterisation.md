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

Rather than storing only eight cuts, the engine (`crude/assay.py`) splits
each crude into about 70 narrow-boiling **pseudo-components** on a fixed
temperature grid: −50 to 20 °C, then 10 °C slices from 20 to 700 °C, then
wider slices to 900 °C. Each pseudo-component \(i\) has a boiling range
\([T_i^{lo}, T_i^{hi}]\), a volume fraction \(v_i\) and its own properties:
SG, RON, N+2A, sulfur, nitrogen, TAN, Ni+V, CCR and viscosity at 50 °C.

A publisher's assay is mapped onto this grid. Slices that straddle a grid
edge are split by linear interpolation along the TBP curve (cumulative
volume % distilled against temperature).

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
| SG, RON, N+2A | Volume | Linear |
| Sulfur, nitrogen, TAN, Ni+V, CCR | Mass | Linear |
| Viscosity at 50 °C | Mass | Refutas viscosity blending number (VBN) |
| API, Watson K | – | Derived from the cut's SG and mid-boiling point |
| Cetane index | – | ASTM D976 from the cut's density and mid-boiling point (diesel range) |
| Smoke point, freeze point | – | Correlations in mid-boiling point and Watson K (jet range) |
| Cloud point | – | Correlation in mid-boiling point and Watson K (diesel range) |

The mid-boiling point of a cut is the temperature at 50% of the cut's
volume. Cetane index and cloud point are computed only for cuts with a
mid-boiling point between 170 and 400 °C, and smoke and freeze point only
between 130 and 300 °C. Outside those ranges they are left empty.

When cuts are later **blended in product pools**, RVP and cold-flow
properties go through blending indices (below), because they do not blend
linearly.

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

### Cold-flow and distillate property correlations

Smoke, freeze and cloud points come from simple correlations in the cut's
mid-boiling point \(T_{50}\) (°C) and Watson K:

\[
\begin{aligned}
\text{SP [mm]} &= \operatorname{clip}\big(24 + 12\,(K_W - 11.8) - 0.04\,(T_{50} - 200),\ 5,\ 45\big) \\
\text{FP [°C]} &= -47 + 0.30\,(T_{50} - 200) + 8\,(K_W - 11.8) \\
\text{CP [°C]} &= -12 + 0.25\,(T_{50} - 290) + 10\,(K_W - 11.8)
\end{aligned}
\]

Heavier and more paraffinic cuts are waxier, so their freeze and cloud
points rise. More aromatic cuts (low \(K_W\)) smoke more, so their smoke
point falls. Straight-run naphtha RON and N+2A are estimated in the same way
from boiling point and \(K_W\). When a publisher reports these properties
directly, the measured value should replace the estimate. These
correlations are among the weaker parts of the model; see
[Limitations](../reference/limitations.md).

### Blending indices

Pour, cloud and freeze points blend by volume through a power-law index of
absolute temperature (exponent \(1/0.08 = 12.5\)):

\[
I = \left(\frac{1.8\,(T + 273.15)}{1000}\right)^{12.5},
\qquad
I_{\text{mix}} = \sum_i v_i I_i,
\]

with \(T\) in °C, so that \(1.8(T + 273.15)\) is the temperature in °R. RVP
blends by volume through \(I = RVP^{1.25}\).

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

with \(T_b\) the boiling point in °R (the engine uses the cut's
mid-boiling point). Paraffinic stocks have
\(K_W \approx 12.5\) to 13; naphthenic and aromatic stocks are lower.

## Synthetic assays

New grades often have no published assay, only API gravity and sulfur (and
sometimes TAN or pour point). The **new-grade estimator**
(`crude/synthetic.py`) has two methods.

**Correlation method** (`generate_assay`, the default). This builds a full
pseudo-component assay from API and sulfur alone:

1. The TBP curve is a Weibull distribution in temperature (shape 1.6,
   origin −40 °C). Its 50% point falls as API rises:
   \[
   V(T) = 1 - \exp\!\left[-\left(\frac{T + 40}{\eta}\right)^{1.6}\right],
   \qquad \eta = \frac{T_{50} + 40}{(\ln 2)^{1/1.6}} .
   \]
2. Slice SG follows from a constant Watson K, solved so that the whole
   crude matches the stated API.
3. Sulfur, nitrogen, metals, CCR and acids are distributed with shapes that
   match real crudes. Sulfur and nitrogen rise with boiling point, metals
   and CCR sit in the vacuum residue, and naphthenic acids peak in the
   diesel and VGO range. Each is scaled so the whole crude matches the
   stated value.

**Regression method** (`estimate_from_library`). This regresses standard-cut
yields, densities and sulfur distribution on API and sulfur across the
assay library, for example
\[
\hat v_k = a_k + b_k\,\text{API} + c_k\,S_{\text{crude}},
\]
renormalises the yields to 100%, and rebuilds a full assay from the
predicted cut table. Once real publisher assays are loaded, this is the
spec's "synthetic assay by regression on the library".

Both methods are approximations. Synthetic assays are labelled in all
outputs (for example "Uganda Lake Albert (est.)"), and their results carry
wider uncertainty than those of measured assays.
