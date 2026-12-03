# Unit yields and shift vectors

Each refinery is a network of process units. This page lists every unit the
model can represent, what it does to its feed, and how its yields respond to
feed quality.

!!! note "Where the numbers live"
    The coefficients below are **indicative literature ranges** (mainly
    Gary, Handwerk and Kaiser, *Petroleum Refining: Technology and
    Economics*) to explain the structure. The exact base and shift vectors
    used in each solve are defined in the engine's refinery unit module and
    are illustrative until calibrated against EIA regional yields (see
    [Validation plan](../validation.md)).

## Unit list

Canonical unit names match the EIA capacity ingest and the engine.

| Unit (`unit`) | Process | Typical feed | Main products | EIA capacity basis |
|---|---|---|---|---|
| `cdu` | Atmospheric distillation | Crude | Straight-run cuts, atmospheric residue | b/cd |
| `vdu` | Vacuum distillation | Atmospheric residue | VGO, vacuum residue | b/cd |
| `nht` | Naphtha hydrotreater | Heavy naphtha | Sweet naphtha | b/sd |
| `reformer` | Catalytic reforming | Sweet heavy naphtha | Reformate, H2, LPG | b/sd |
| `isomerization` | C5/C6 isomerisation | Light naphtha | Isomerate | b/sd |
| `kero_ht` | Kerosene hydrotreater | Kerosene | Jet / kerosene | b/sd |
| `diesel_ht` | Diesel hydrotreater | Diesel, LCO, coker gasoil | ULSD | b/sd |
| `gasoil_ht` | Gasoil / FCC feed hydrotreater | VGO, atmospheric gasoil | Pretreated FCC feed | b/sd |
| `fcc` | Fluid catalytic cracking | VGO (± atmospheric residue) | FCC gasoline, LCO, LPG olefins, slurry, coke | b/sd |
| `hydrocracker` | Hydrocracking | VGO, coker gasoil | Naphtha, jet, diesel | b/sd |
| `coker` | Delayed coking | Vacuum residue | Coker naphtha, coker gasoil, gas, coke | b/sd |
| `alkylation` | Alkylation | C3/C4 olefins + isobutane | Alkylate | b/sd of product |
| `hydrogen` | Steam methane reforming | Natural gas | H2 | MMcf/d |
| `sulfur` | Sulfur recovery (Claus) | H2S | Elemental sulfur | long t/d |

EIA reports CDU in barrels per calendar day (b/cd) and downstream units in
barrels per stream day (b/sd). The engine converts stream-day capacity to a
calendar-day basis with an on-stream factor.

## Distillation: `cdu` and `vdu`

Distillation has no shift vectors. Yields come straight from the crude's
pseudo-components cut at the standard TBP cut points (see
[Crude characterisation](crude-characterisation.md)):

- CDU makes `lpg`, `light_naphtha`, `heavy_naphtha`, `kerosene`, `diesel`,
  `atm_gasoil` and atmospheric residue (370 °C+).
- VDU splits atmospheric residue into `vgo` (370 to 565 °C) and
  `vacuum_residue` (565 °C+).

A refinery without a VDU (topping and most hydroskimming plants) sells its
atmospheric residue as fuel oil or as feedstock.

## Naphtha hydrotreater and reformer

The naphtha hydrotreater removes sulfur and nitrogen that would poison the
reformer catalyst. Yield is close to 100 wt%, with a small hydrogen
consumption.

The reformer converts naphthenes and paraffins to aromatics, raising octane
and producing hydrogen. Its C5+ reformate yield falls as severity (target
RON) rises and rises with feed naphthenes (N) and aromatics (A). A common
feed descriptor is \(N + 2A\) (vol%):

\[
Y_{\text{reformate}}^{\text{vol}} = Y^{\text{base}}
+ \delta_{N+2A}\,\big((N+2A) - (N+2A)^{\text{base}}\big),
\]

| Quantity | Indicative value |
|---|---|
| C5+ reformate yield at RON 98, N+2A ≈ 55 | ≈ 80 to 84 vol% |
| \(\delta_{N+2A}\) | ≈ +0.3 to +0.5 vol% per vol% |
| Hydrogen make | ≈ 1,000 to 1,500 scf/bbl feed (≈ 2 to 3 wt%) |
| Reformate RON | 95 to 102 (severity mode) |

Severity is modelled as discrete **operating modes** (for example RON 95,
98, 102), each a separate set of yield columns, and the LP chooses the mix.
That keeps the octane–yield trade-off linear.

## Isomerisation

Converts normal C5/C6 paraffins in light naphtha to branched isomers.
Isomerate yield ≈ 97 to 99 vol%, RON ≈ 82 to 87 depending on recycle. It
removes the low-octane light naphtha problem in gasoline pools and reduces
benzene precursors. No shift vectors in v1.

## Middle distillate hydrotreaters: `kero_ht`, `diesel_ht`

Hydrotreaters remove sulfur to meet jet (3,000 ppm max) and ULSD (15 ppm max)
limits. Liquid yield is ≈ 99 to 101 vol% (small volume swell). Hydrogen
consumption is linear in sulfur removed, plus a base term for olefin and
aromatic saturation:

\[
\eta_u = \eta_u^{0} + \eta_u^{S}\,\big(S_{\text{feed}} - S_{\text{product}}\big)
+ \eta_u^{\text{arom}}\,\chi_{\text{cracked}},
\]

where \(\chi_{\text{cracked}}\) is the fraction of cracked stocks (LCO,
coker gasoil) in the feed, which carry far more aromatics and olefins than
straight-run material. Indicative ULSD hydrogen use is 300 to 600 scf/bbl
for straight-run diesel and 800 to 1,500 scf/bbl for LCO.

Sulfur removed leaves as H2S and becomes load on the sulfur recovery unit.

## Gasoil hydrotreater (FCC pretreat): `gasoil_ht`

Pretreating FCC feed removes sulfur, nitrogen and metals and saturates
aromatics. It improves FCC conversion and lowers FCC gasoline sulfur, so the
pretreated stream carries better properties into the FCC shift vectors. The
hydrogen term has the same form as above.

## Fluid catalytic cracking: `fcc`

The FCC cracks VGO into gasoline-range material, LPG olefins and light cycle
oil (LCO). It is the unit where feed quality matters most, and where the
delta-base shift vectors do the most work.

### Base yields (indicative, clean VGO, ≈ 75 vol% conversion)

| Product | wt% of feed | vol% of feed |
|---|---|---|
| Dry gas (C2−, H2S) | 3 – 4 | – |
| C3/C4 (incl. olefins to alkylation) | 14 – 18 | 25 – 30 |
| FCC gasoline (C5–220 °C) | 45 – 50 | 55 – 60 |
| LCO (220–345 °C) | 15 – 20 | 15 – 20 |
| Slurry / decant oil (345 °C+) | 5 – 8 | 5 – 7 |
| Coke (burned in regenerator) | 4.5 – 6 | – |
| **Volume gain** | | **≈ +8 to +12%** |

Conversion is defined as 100 minus the LCO and slurry volume yields.

### Shift vectors

| Feed property | Effect | Indicative magnitude |
|---|---|---|
| CCR (wt%) | Coke ↑, conversion ↓ | coke +0.6 to +0.8 wt% per wt% CCR; conversion −1.5 to −2.5 vol% |
| Ni + V (ppm) | Hydrogen and coke ↑ (dehydrogenation), gasoline ↓ | small per ppm, material above ≈ 10 ppm |
| API gravity | Conversion ↑ with lighter feed | ≈ +0.5 to +1.0 vol% conversion per °API |
| Basic nitrogen (ppm) | Neutralises acid sites, conversion ↓ | ≈ −1 vol% per 300 to 500 ppm |
| K factor | Paraffinic feed cracks more easily | conversion ↑ with \(K_W\) |

Each row redistributes yield among products so the column sums to zero on a
mass basis. The coke make is fixed by the regenerator heat balance in a real
unit; in the LP it is a yield that also counts as refinery fuel.

FCC gasoline carries RON ≈ 91 to 93 and most of the sulfur in the gasoline
pool, which is why FCC naphtha post-treating (or pretreating the feed) is
what makes Tier 3 gasoline sulfur feasible.

## Hydrocracking: `hydrocracker`

The hydrocracker converts VGO and cracked gasoils to naphtha, jet and diesel
over a high-pressure hydrogen atmosphere. Products are sulfur-free and the
jet and diesel are high quality (high smoke point, high cetane).

| Quantity | Indicative value |
|---|---|
| Conversion (per pass to 370 °C−) | 60 to 100% |
| Hydrogen consumption | 1,500 to 2,500 scf/bbl (≈ 2.5 to 4 wt%) |
| Volume gain | ≈ +15 to +25% |
| Product split at max-distillate | naphtha 15–25, jet 25–35, diesel 30–45 vol% |

Shift vectors raise hydrogen use and lower conversion with feed nitrogen and
CCR. As with the reformer, max-naphtha and max-distillate operation can be
modelled as two modes.

## Delayed coking: `coker`

The coker thermally cracks vacuum residue into gas, naphtha, gasoil and
petroleum coke. Its yields are, to a good approximation, **linear in feed
Conradson carbon**, so the delta-base form is exact. The classic
correlations for delayed coking (wt% of feed) are:

\[
\begin{aligned}
Y_{\text{coke}} &= 1.6\,\text{CCR} \\
Y_{\text{gas}\,(C_4^-)} &= 7.8 + 0.144\,\text{CCR} \\
Y_{\text{naphtha}} &= 11.29 + 0.343\,\text{CCR} \\
Y_{\text{gasoil}} &= 100 - Y_{\text{coke}} - Y_{\text{gas}} - Y_{\text{naphtha}}
\end{aligned}
\]

For a vacuum residue with CCR = 20 wt%, that gives coke ≈ 32 wt%, gas ≈ 10.7
wt%, naphtha ≈ 18.2 wt% and gasoil ≈ 39.1 wt%.

In delta-base form the base vector is evaluated at a reference CCR and the
shift vector per wt% CCR is \((+1.6,\ +0.144,\ +0.343,\ -2.087)\), which sums
to zero. Feed sulfur partitions between coke (a large share), gas (as H2S)
and liquids, and feed metals report almost entirely to coke.

Coker naphtha and gasoil are olefinic and high in nitrogen, so they must be
hydrotreated before blending or further processing.

## Alkylation

Alkylation combines C3/C4 olefins (mainly from the FCC) with isobutane to
make alkylate, a high-octane (RON ≈ 93 to 96), zero-aromatic, low-RVP
gasoline component.

| Quantity | Indicative value |
|---|---|
| Alkylate per volume of C4 olefin | ≈ 1.7 to 1.8 vol |
| Isobutane consumed per volume of olefin | ≈ 1.1 to 1.2 vol |

Isobutane from the crude and FCC is used first; any shortfall is purchased
(\(i_{\text{buy}}\) in the objective).

## Hydrogen plant: `hydrogen`

Steam methane reforming makes hydrogen from natural gas when the reformer's
hydrogen is not enough. In the LP it is a capacity-limited supply priced at
the natural gas cost plus variable opex. Capacity is reported by EIA in
million standard cubic feet per day.

## Sulfur recovery: `sulfur`

Claus units with tail-gas treatment convert H2S from hydrotreaters, the FCC
and the coker into elemental sulfur at ≈ 99 to 99.9% recovery. SRU capacity
(long tons per day, converted to t/d) caps the total sulfur the refinery can
remove, which in turn caps how sour a crude it can run.

## Refinery fuel and losses

Every unit burns fuel in proportion to throughput, expressed as fuel oil
equivalent (FOE). Typical total refinery fuel is 4 to 8 wt% of crude for a
complex refinery and less for simple ones. FCC coke, dry gas and coker gas
are burned first; natural gas makes up the rest.
