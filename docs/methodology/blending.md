# Product blending

Units make intermediate streams. Saleable products are blends of those
streams that must meet specifications. Blending is where much of a crude's
value is won or lost: a crude rich in high-smoke-point kerosene or
high-cetane diesel is worth more because its streams fit valuable pools
without upgrading.

## Pools

| Pool (`product`) | Main components | Binding specs in v1 |
|---|---|---|
| Gasoline (RBOB/CBOB) | Reformate, FCC gasoline, alkylate, isomerate, light naphtha, butane | Octane, RVP, sulfur |
| Jet / kerosene | Hydrotreated kerosene, hydrocracker jet | Smoke point, freeze point, sulfur |
| ULSD | Hydrotreated diesel, hydrocracker diesel, treated LCO, kerosene | Sulfur, cetane index, cloud point |
| Fuel oil | Atmospheric or vacuum residue, slurry, LCO cutter | Sulfur, viscosity |
| LPG | Propane, butane | – (sold at propane price) |
| Naphtha | Surplus light and heavy naphtha | – (sold as petrochemical feed) |
| Coke | Coker coke | – (fuel-grade, $/t) |
| Sulfur | SRU sulfur | – ($/t) |

The spec says to start with the two or three specifications that actually
bind for each pool and add more only when the validation shows they matter.

## Specifications used

Values are simplified from US regulations and ASTM standards. Each pool can
be given seasonal variants.

| Pool | Property | Limit | Source |
|---|---|---|---|
| Gasoline | Octane, (R+M)/2 of finished gasoline | ≥ 87 regular | ASTM D4814, retail posting |
| Gasoline | RVP (summer) | ≤ 9.0 psi (≤ 7.8 psi in some areas) | EPA |
| Gasoline | Sulfur | ≤ 10 ppm annual average | EPA Tier 3 |
| Gasoline | Benzene (later) | ≤ 0.62 vol% annual average | EPA MSAT2 |
| Jet A | Smoke point | ≥ 18 mm (≥ 25 mm unless naphthalenes limited) | ASTM D1655 |
| Jet A | Freeze point | ≤ −40 °C | ASTM D1655 |
| Jet A | Sulfur | ≤ 0.30 wt% | ASTM D1655 |
| ULSD | Sulfur | ≤ 15 ppm | EPA, ASTM D975 |
| ULSD | Cetane index | ≥ 40 | ASTM D975 |
| ULSD | Cloud point | Regional and seasonal | ASTM D975 guidance |
| Fuel oil | Sulfur | ≤ 0.5 wt% (VLSFO) or ≤ 3.5 wt% (HSFO) | IMO 2020 / ISO 8217 |
| Fuel oil | Viscosity | ≤ 380 cSt at 50 °C | ISO 8217 |

!!! info "Ethanol and blendstock octane"
    Most US gasoline leaves the refinery as a blendstock (RBOB or CBOB) and
    is blended with about 10 vol% ethanol at the terminal. Ethanol adds
    roughly 2 to 3 octane numbers, so a regular-grade blendstock is made to
    about 84 (R+M)/2. The model applies the octane spec to the blendstock
    with an ethanol credit, rather than to finished gasoline.

## Blending constraints

For a pool \(g\) with components \(s\), the general form of a maximum spec
on a linearly blending property \(q\) is

\[
\sum_s \beta_s\, b_{s\to g}\,\big(q_{s} - q^{\max}_{g}\big) \;\le\; 0,
\]

and a minimum spec reverses the inequality. Writing it this way, rather than
as a ratio, keeps the constraint linear. \(\beta_s\) converts the blend flow
to the basis on which the property blends:

| Property | Basis | \(\beta_s\) (flows in t/d) |
|---|---|---|
| Sulfur | Mass | 1 |
| Octane | Volume | \(1/SG_s\) |
| RVP | Volume, through \(RVP^{1.25}\) | \(1/SG_s\) |
| Smoke point, cetane index | Volume | \(1/SG_s\) |
| Freeze and cloud point | Volume, through blending index | \(1/SG_s\) |
| Viscosity | Mass, through Refutas VBN | 1 |

For properties that blend through an index \(I(q)\), the stream values and
the limit are both converted to the index first:

\[
\sum_s \beta_s\, b_{s\to g}\,\big(I(q_s) - I(q^{\max}_g)\big) \le 0.
\]

Because every stream's properties are known for a given crude, all \(q_s\)
and \(I(q_s)\) are constants, and the constraint is linear in the flows.

### Example: gasoline sulfur

With blend flows \(b_s\) in t/d and sulfur in ppm wt,

\[
\sum_s b_s\,(S_s - 10) \le 0 .
\]

FCC gasoline at 300 to 1,000 ppm cannot enter this pool untreated in any
meaningful quantity, so the LP either sends FCC feed through the gasoil
hydrotreater, routes FCC naphtha through post-treatment, or sells less
gasoline. The dual value on this row is the marginal cost of the sulfur
spec.

### Octane

Research and motor octane do not blend perfectly linearly; real blends show
synergy and antagonism between component types. v1 uses linear
volume-weighted (R+M)/2, which is the common first approximation. Blending
octane numbers (BONs) per component can replace raw octane later without
changing the LP structure.

## Spec giveaway and shadow prices

When a spec binds, its dual value tells you how much margin one unit of
relaxation is worth (for example, $/d per ppm of diesel sulfur or per octane
number). A non-binding spec has a zero dual: the pool already beats it, and
the margin between the blend quality and the limit is **giveaway**.
Reporting which specs bind is one of the main explanations the model gives
for a crude's value.
