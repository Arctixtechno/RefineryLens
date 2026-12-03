# Product blending

Units make intermediate streams. Saleable products are blends of those
streams that must meet specifications. Blending is where much of a crude's
value is won or lost: a crude rich in high-smoke-point kerosene or
high-cetane diesel is worth more because its streams fit valuable pools
without upgrading.

## Pools

Pools and specs are defined in `src/refinerylens/model/pools.py`. Following
the spec, each pool carries only the two or three specifications that
usually bind.

| Pool | Components that can reach it | Specs in v1 | Price basis |
|---|---|---|---|
| `gasoline` | Reformate, FCC gasoline, alkylate, isomerate, treated light and heavy naphtha, HCK light naphtha, LPG (butane) | RON, RVP, sulfur | $/bbl |
| `jet` | Straight-run or hydrotreated kerosene, HCK jet | Sulfur, smoke point, freeze point | $/bbl |
| `ulsd` | Diesel HT product, treated kerosene, HCK jet and diesel | Sulfur, cetane index, cloud point | $/bbl |
| `hs_gasoil` | Untreated distillates, LCO, coker LGO | Sulfur | $/bbl |
| `vlsfo` | Residues, VGO, slurry, distillate cutter | Sulfur, viscosity | $/t |
| `hsfo` | Residues, slurry, distillate cutter | Sulfur, viscosity | $/t |
| `residue` | Atmospheric and vacuum residue, slurry | None; $15/t discount per wt% sulfur | $/t |
| `vgo` | VGO, coker HGO, HCK unconverted oil (sold as cracker feed) | None | $/bbl |
| `naphtha` | Surplus naphtha (petrochemical feed) | None | $/bbl |
| `lpg` | LPG, FCC olefins | None | $/bbl |
| `coke` | Petroleum coke | None | $/t |
| `sulfur` | SRU sulfur | None | $/t |
| `fuel_gas` | Unit fuel gas, vented H2 | None; credited at natural gas value | $/MMBtu equivalent |
| `burned` | FCC coke | None; burned in the regenerator | – |

## Specifications used

| Pool | Spec | Basis | Index | Reference |
|---|---|---|---|---|
| Gasoline | RON ≥ 91.5 | Volume | – | Proxy for an 87 (R+M)/2 grade |
| Gasoline | RVP ≤ 9.0 psi | Volume | \(RVP^{1.25}\) | EPA summer limit (conventional) |
| Gasoline | Sulfur ≤ 10 ppm | Mass | – | EPA Tier 3 average |
| Jet | Sulfur ≤ 0.30 wt% | Mass | – | ASTM D1655 |
| Jet | Smoke point ≥ 20 mm | Volume | – | ASTM D1655 (with naphthalene limit); see note |
| Jet | Freeze point ≤ −40 °C | Volume | Cold-flow index | ASTM D1655, Jet A |
| ULSD | Sulfur ≤ 15 ppm | Mass | – | EPA, ASTM D975 |
| ULSD | Cetane index ≥ 40 | Volume | – | ASTM D975 |
| ULSD | Cloud point ≤ −5 °C | Volume | Cold-flow index | Seasonal / regional, simplified |
| High-sulfur gasoil | Sulfur ≤ 0.5 wt% | Mass | – | Export gasoil |
| VLSFO | Sulfur ≤ 0.5 wt% | Mass | – | IMO 2020 |
| VLSFO, HSFO | Viscosity ≤ 380 cSt at 50 °C | Mass | Refutas VBN | ISO 8217 RMG 380 |
| HSFO | Sulfur ≤ 3.5 wt% | Mass | – | ISO 8217 / scrubber-fitted ships |

!!! info "Why RON 91.5 and not 87"
    US pump octane is posted as (R+M)/2, and most gasoline leaves the
    refinery as a blendstock (RBOB or CBOB) that gets about 10 vol% ethanol
    at the terminal. The model has no MON or ethanol step. It applies a
    single research-octane floor of 91.5 to the refinery blend, which is
    roughly what an 87 (R+M)/2 grade needs at typical sensitivity. Adding
    MON and an explicit ethanol credit is a later refinement. Benzene and
    aromatics limits are not modelled in v1.

!!! info "Smoke point"
    ASTM D1655 allows an 18 mm smoke point if naphthalenes are ≤ 3 vol%,
    otherwise 25 mm. The model uses a single 20 mm floor as a middle value,
    because naphthalenes are not tracked.

## Blending constraints

For a pool \(g\) with component streams \(s\) blended at flows
\(b_{s\to g}\) (t/d), the general form of a maximum spec
on a linearly blending property \(q\) is

\[
\sum_s \beta_s\, b_{s\to g}\,\big(q_{s} - q^{\max}_{g}\big) \;\le\; 0,
\]

and a minimum spec reverses the inequality. Writing it this way, rather than
as a ratio, keeps the constraint linear. \(\beta_s\) converts the blend flow
to the basis on which the property blends:

| Basis | \(\beta_s\) (flows in t/d) |
|---|---|
| Mass | 1 |
| Volume | barrels per tonne of stream \(s\), \(1/(0.158987\,SG_s)\) |

For properties that blend through an index \(I(q)\), the stream values and
the limit are both converted to the index first:

\[
\sum_s \beta_s\, b_{s\to g}\,\big(I(q_s) - I(q^{\max}_g)\big) \le 0.
\]

Because every stream's properties are known for a given crude, all \(q_s\)
and \(I(q_s)\) are constants, and the constraint is linear in the flows.

### Example: gasoline sulfur

With blend flows \(b_s\) in t/d and sulfur in wt%,

\[
\sum_s b_s\,(S_s - 0.0010) \le 0 .
\]

Untreated straight-run naphtha or coker naphtha cannot enter this pool, so
the LP routes it through the naphtha hydrotreater, sells it as naphtha, or
makes less gasoline. (FCC gasoline arrives already post-treated; see
[Unit yields](unit-yields.md#fluid-catalytic-cracking-fcc).) The dual value on this row is the marginal cost of the sulfur
spec.

### Octane

Research and motor octane do not blend perfectly linearly; real blends show
synergy and antagonism between component types. v1 blends RON
linearly by volume, which is the common first approximation. Blending
octane numbers (BONs) per component can replace raw octane later without
changing the LP structure.

## Spec giveaway and shadow prices

When a spec binds, its dual value tells you how much margin one unit of
relaxation is worth (for example, $/d per ppm of diesel sulfur or per octane
number). A non-binding spec has a zero dual: the pool already beats it, and
the margin between the blend quality and the limit is **giveaway**.
Reporting which specs bind is one of the main explanations the model gives
for a crude's value.
