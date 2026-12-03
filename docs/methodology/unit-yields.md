# Unit yields and shift vectors

Each refinery is a network of process units. This page lists every unit the
model represents, what it does to its feed, and the base and shift vectors
it uses. The numbers are the ones in `src/refinerylens/refinery/units.py`.

!!! note "Status of the numbers"
    The coefficients are typical textbook values (Gary, Handwerk and Kaiser,
    *Petroleum Refining: Technology and Economics*, and public FCC and coker
    correlations), chosen to be directionally right. They have **not yet
    been calibrated** against EIA regional yields (see
    [Validation plan](../validation.md)). The code is authoritative. If it
    changes, this page should follow.

## Conventions

- All yields are **mass fractions of feed**.
- Each unit closes its own mass balance exactly (feed + hydrogen consumed +
  purchased reactants = products) and its own sulfur balance (feed sulfur =
  product sulfur + sulfur leaving as H2S). Every LP solution therefore
  balances by construction, and the tests check this as well.
- Sulfur removed leaves as H2S, which is 94.1 wt% sulfur (32.06 / 34.08).
- Product streams are **segregated by feed**. FCC gasoline made from VGO is a
  different stream from FCC gasoline made from coker gasoil, each with its
  own properties (see [Delta-base LP](delta-base-lp.md)).

## Unit list

| Unit (`unit`) | Process | Accepted feeds | Main products | Variable opex |
|---|---|---|---|---|
| `cdu` | Atmospheric distillation | Crude | Straight-run cuts, atmospheric residue | $0.60/bbl |
| `vdu` | Vacuum distillation | `atm_residue` | `vgo`, `vacuum_residue` | $0.40/bbl |
| `nht` | Naphtha hydrotreater | `light_naphtha`, `heavy_naphtha`, `coker_naphtha` | `ln_treated`, `hn_treated` | $0.50/bbl |
| `reformer` | Catalytic reforming | `hn_treated`, `hck_heavy_naphtha` | `reformate`, H2, LPG, fuel gas | $1.50/bbl |
| `isomerization` | C5/C6 isomerisation | `ln_treated`, `hck_light_naphtha` | `isomerate` | $1.00/bbl |
| `kero_ht` | Kerosene hydrotreater | `kerosene` | `kero_treated` | $0.60/bbl |
| `diesel_ht` | Diesel hydrotreater | `kerosene`, `diesel`, `atm_gasoil`, `fcc_lco`, `coker_lgo` | `ulsd_component` | $0.90/bbl |
| `fcc` | Fluid catalytic cracking | `atm_gasoil`, `vgo`, `coker_hgo`, `hck_uco` | FCC gasoline, olefins, LPG, LCO, slurry, coke | $2.00/bbl |
| `hydrocracker` | Hydrocracking | `atm_gasoil`, `vgo`, `coker_hgo`, `fcc_lco` | Naphthas, jet, diesel, unconverted oil | $2.50/bbl |
| `coker` | Delayed coking | `vacuum_residue` | Coker naphtha, LGO, HGO, gas, petcoke | $2.00/bbl |
| `alkylation` | Alkylation | `fcc_olefins` + purchased isobutane | `alkylate` | $3.00/bbl of alkylate |
| `hydrogen` | Steam methane reforming | Natural gas | H2 | $60/t H2 + gas |
| `sulfur` | Sulfur recovery (Claus) | H2S | Elemental sulfur | $30/t S |

Capacities are b/d of feed, except alkylation (b/d of alkylate), the
hydrogen plant (MMcf/d, at 2.41 t H2 per MMcf) and sulfur recovery (short
tons per day). A refinery without a unit cannot route anything to it. If a
unit would make H2S and the refinery has no SRU, that unit is left out of
the network.

There is no separate FCC feed hydrotreater (`gasoil_ht`) in v1. FCC
gasoline is assumed to be post-treated to gasoline-pool sulfur, as explained
below.

## Distillation: `cdu` and `vdu`

Distillation has no shift vectors. Yields come straight from the crude's
pseudo-components, cut at the standard TBP cut points (see
[Crude characterisation](crude-characterisation.md)):

- The CDU makes `lpg`, `light_naphtha`, `heavy_naphtha`, `kerosene`,
  `diesel`, `atm_gasoil` and `atm_residue` (370 °C+).
- The VDU splits `atm_residue` into `vgo` (370 to 565 °C) and
  `vacuum_residue` (565 °C+), using the same assay.

A refinery without a VDU sells atmospheric residue into the fuel oil or
residue pools.

## Hydrotreaters: `nht`, `kero_ht`, `diesel_ht`

All three use one hydrotreating model. Given hydrogen consumption \(h\)
(t per t feed), light ends \(\ell\), feed sulfur \(s_{\text{in}}\) and
product sulfur target \(s_{\text{out}}\) (mass fractions), the liquid yield
\(L\) and H2S make follow from the mass and sulfur balances:

\[
L = \frac{1 + h - \ell - s_{\text{in}}/0.941}{1 - s_{\text{out}}/0.941},
\qquad
\text{H}_2\text{S} = \frac{s_{\text{in}} - L\,s_{\text{out}}}{0.941}.
\]

Hydrogen consumption is linear in feed sulfur \(S\) (wt%), which is how the
delta-base shift appears for these units:

| Unit | Feed | \(h\) (t H2 / t feed) | Product S | Light ends | Property changes |
|---|---|---|---|---|---|
| `nht` | Light naphtha | \(0.0005 + 0.0010\,S\) | 0.5 ppm | 0.3% | RVP set to 12 psi |
| `nht` | Heavy naphtha | \(0.0010 + 0.0012\,S\) | 0.5 ppm | 0.5% | RVP 2 psi |
| `nht` | Coker naphtha | \(0.0070 + 0.0012\,S\) (olefin saturation) | 0.5 ppm | 0.5% | RON 55, N+2A 40 |
| `kero_ht` | Kerosene | \(0.0005 + 0.0012\,S\) | 10 ppm | 0.5% | Smoke point +1 mm, SG × 0.995 |
| `diesel_ht` | Distillates, LCO, coker LGO | \(0.0010 + 0.0020\,S + 0.0002\max(0, 45 - \text{CI})\) | 8 ppm | 1.5% | Cetane index up, SG × 0.99 |

In the diesel hydrotreater, cetane index improves by
\(0.2\,(45 - \text{CI})\) for feeds below 45 (aromatic saturation, which
matters most for LCO at CI ≈ 22) and by 1 otherwise. The extra hydrogen term
charges for the same saturation.

## Catalytic reformer: `reformer`

The reformer converts naphthenes and paraffins to aromatics, raising octane
and making hydrogen. The shift variable is the feed's \(N + 2A\) (naphthenes
plus twice aromatics, vol%), with a base of 50:

\[
\begin{aligned}
Y_{\text{reformate}} &= \operatorname{clip}\big(0.80 + 0.0030\,(N{+}2A - 50),\ 0.68,\ 0.92\big) \\
Y_{\text{H}_2} &= \operatorname{clip}\big(0.026 + 0.00020\,(N{+}2A - 50),\ 0.015,\ 0.040\big) \\
Y_{\text{LPG}} &= 0.6\,(1 - Y_{\text{reformate}} - Y_{\text{H}_2}),\qquad
Y_{\text{fuel gas}} = 0.4\,(1 - Y_{\text{reformate}} - Y_{\text{H}_2})
\end{aligned}
\]

Reformate is RON 98 and RVP 4.5 psi, with SG = min(1.07 × feed SG, 0.84).
v1 runs a single severity. Several severity modes (for example RON 95, 98
and 102) would be a natural extension.

## Isomerisation: `isomerization`

Isomerate yield is about 97 wt% (RON 87, RVP 13 psi). The rest is LPG and
fuel gas, and hydrogen use is 0.4 wt% of feed. There are no shift vectors.

## Fluid catalytic cracking: `fcc`

The FCC is where feed quality matters most. The model uses three shift
variables:

- **Watson K** (\(K_W\), base 11.9). Paraffinic feeds crack more easily. The
  conversion shift is \(d_c = \operatorname{clip}(0.05\,(K_W - 11.9),\ -0.15,\ 0.10)\).
- **CCR above 0.5 wt%**: \(d_{\text{CCR}} = \max(\text{CCR} - 0.5, 0)\).
- **Ni + V above 1 ppm**: \(d_{\text{met}} = \max(\text{Ni+V} - 1, 0)\).

| Product | Base (wt%) | per unit \(d_c\) | per wt% \(d_{\text{CCR}}\) | per ppm \(d_{\text{met}}\) | Key properties |
|---|---|---|---|---|---|
| Fuel gas | 3.5 | +5 | – | +0.03 | – |
| FCC olefins (C3=/C4=) | 10.2 | +15 | – | – | to alkylation |
| LPG | 6.8 | +10 | – | – | – |
| FCC gasoline | 48.0 | +60 | −0.5 | −0.06 | RON 92, RVP 7 psi |
| LCO | 16.0 | −55 | −0.15 | – | CI 22, cloud −10 °C |
| Slurry | 9.5 | −45 | −0.15 | – | SG 1.05, 150 cSt |
| Coke (burned) | 5.5 | +10 | +0.8 | +0.03 | – |

The raw yields are then rescaled so that mass closes exactly once H2S is
accounted for. Feed sulfur is split as follows: about 25% to LCO, 20% to
slurry, 8% to coke, a token share to gasoline, and the rest to H2S. The
gasoline share is \(0.0008 \times Y_{\text{gasoline}}\), about 0.04% of feed
sulfur, which stands in for the gasoline post-treater that US refiners run to meet
Tier 3.

**Feed limits.** Blended FCC feed must have CCR ≤ 2.5 wt% and Ni+V ≤ 10 ppm.
These are linear constraints, because each stream's quality is a constant.

FCC coke is burned in the regenerator to supply heat, so it goes to a
"burned" outlet with no value.

## Hydrocracking: `hydrocracker`

Hydrogen consumption is the shift variable. It rises with feed sulfur and
with aromaticity (low \(K_W\)):

\[
h = \operatorname{clip}\big(0.022 + 0.004\,S + 0.006\,(12.0 - K_W),\ 0.015,\ 0.045\big).
\]

| Product | Base (wt%) | Key properties |
|---|---|---|
| Fuel gas | 2.5 | – |
| LPG | 4.0 | – |
| Light naphtha | 7.0 | RON 75, to isomerisation or gasoline |
| Heavy naphtha | 15.0 | N+2A 55, to reformer |
| Jet | 22.0 | Smoke point 28 mm, freeze −50 °C |
| Diesel | 28.0 | CI 58, cloud −15 °C |
| Unconverted oil (UCO) | 20.0 | \(K_W\) 12.6, excellent FCC feed |

Yields are rescaled to close the mass balance including the hydrogen
consumed, which produces the volume gain typical of hydrocracking. All
products carry about 10 ppm sulfur. **Feed limits:** CCR ≤ 1.5 wt% and
Ni+V ≤ 3 ppm.

## Delayed coking: `coker`

Coker yields are close to linear in feed Conradson carbon, so the
delta-base form is exact. The model uses the classic delayed-coking
correlations (wt% of feed):

\[
\begin{aligned}
Y_{\text{coke}} &= \operatorname{clip}(1.6\,\text{CCR},\ 10,\ 45) \\
Y_{\text{gas}\,(C_4^-)} &= 7.8 + 0.144\,\text{CCR} \\
Y_{\text{naphtha}} &= 11.29 + 0.343\,\text{CCR} \\
Y_{\text{gasoil}} &= 100 - Y_{\text{coke}} - Y_{\text{gas}} - Y_{\text{naphtha}}
\end{aligned}
\]

Gas is split 60/40 between fuel gas and LPG, and gasoil 45/55 between light
(LGO, to the diesel hydrotreater) and heavy (HGO, to FCC or hydrocracker).
Feed sulfur goes 35% to coke, 23% to HGO, 12% to LGO and 5% to naphtha,
with the remaining 25% leaving as H2S. Feed metals report to the coke.

For a vacuum residue with CCR = 20 wt%, the correlations give coke ≈ 32 wt%,
gas ≈ 10.7 wt%, naphtha ≈ 18.2 wt% and gasoil ≈ 39.1 wt%. Per wt% of CCR,
the shift vector is \((+1.6,\ +0.144,\ +0.343,\ -2.087)\), which sums to
zero.

Coker naphtha must go through the naphtha hydrotreater (it is olefinic and
high in nitrogen), and coker LGO through the diesel hydrotreater, before
either can be blended.

## Alkylation: `alkylation`

One tonne of FCC olefins plus 1.1 t of purchased isobutane makes 2.0 t of
alkylate (RON 95, RVP 4.5 psi), 0.08 t of LPG and 0.02 t of fuel gas.
Capacity and opex are counted on alkylate output. The isobutane is bought at
the deck's isobutane price.

## Hydrogen plant: `hydrogen`

Hydrogen from the reformer is used first. Any shortfall comes from the
hydrogen plant, capped at its capacity, at a cost of
\(156\ \text{MMBtu/t} \times P_{\text{NG}} + \$60/\text{t}\). Surplus
hydrogen is vented to fuel gas and credited at fuel gas value.

## Sulfur recovery: `sulfur`

All H2S must go to the SRU, since there is no other outlet. SRU capacity
(short tons of sulfur per day) therefore caps how much sulfur the refinery
can remove, and that caps how sour a crude it can run. Recovered sulfur is
sold at the deck price less $30/t SRU opex.

## Refinery fuel

v1 does not model each unit's fuel consumption explicitly. Fuel gas made by
the units is credited at its natural gas equivalent value
(\(47\ \text{MMBtu/t} \times P_{\text{NG}}\)), and unit fuel cost is treated
as part of variable opex. An explicit fuel balance, with fuel use
proportional to throughput, is listed as later work.
