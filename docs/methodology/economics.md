# Netback, crude value and shadow prices

The LP's solution is turned into a small set of economic measures. This page
defines each one and how to read it.

## Gross product worth (GPW)

Gross product worth is the revenue from the optimised product slate per
barrel of crude processed:

\[
\text{GPW}_{c,r} = \sum_g y_g(c, r)\, P_g ,
\]

where \(y_g(c,r)\) is the optimised yield of product \(g\) from crude \(c\)
at refinery \(r\), in barrels (or tonnes, for coke and sulfur) per barrel of
crude, and \(P_g\) is the product price in matching units. Because cracking
units have volume gain, \(\sum_g y_g\) on a volume basis can exceed 1.

## Netback

Netback subtracts the variable cost of processing and of delivering the
crude:

\[
\text{NB}_{c,r} = \text{GPW}_{c,r} - \text{OPEX}_r(c) - \text{Freight}_{c \to r}.
\]

In the engine, with all terms per barrel of crude:

\[
\text{NB}_{c,r} =
\frac{\displaystyle \sum_g P_g z_g \;-\; \sum_u \text{opex}_u F_u
\;-\; P_{\text{NG}} n_{\text{buy}} \;-\; P_{iC4} i_{\text{buy}}}
{\text{crude rate, bbl/d}}
\;-\; \text{freight}_{c\to r}.
\]

- **Variable opex** covers catalysts, chemicals, utilities and power that
  scale with throughput. Fixed costs (labour, maintenance, capital) do not
  change which crude is best and are left out.
- **Purchased natural gas** covers fuel and hydrogen-plant feed not met by
  internal fuel gas and reformer hydrogen.
- **Purchased isobutane** covers alkylation demand beyond internal supply.
- **Freight** is a per-barrel input, zero by default. The freight module,
  when present, supplies it per origin and destination, and the engine
  subtracts it as a plain $/bbl figure.

Netback is the most the refinery could pay for the crude, delivered, and
still cover variable costs.

## Value against a benchmark

Absolute netbacks depend on the whole price deck. What matters for crude
selection is how a crude compares with the alternative. RefineryLens
measures every crude against **WTI Cushing run at the same refinery**:

\[
\Delta V_{c,r} = \text{NB}_{c,r} - \text{NB}_{\text{WTI},r}.
\]

A positive \(\Delta V_{c,r}\) means refinery \(r\) earns more margin from a
barrel of \(c\) than from a barrel of WTI at equal crude prices. Equivalently,
it is the premium over WTI that \(r\) could pay for \(c\) and be no worse
off.

### Breakeven price

The **breakeven price** of crude \(c\) at refinery \(r\) is the delivered
price at which the refinery is indifferent between \(c\) and WTI:

\[
P^{\ast}_{c,r} = P_{\text{WTI}} + \Delta V_{c,r}.
\]

If the market price of \(c\) is below \(P^{\ast}_{c,r}\), the model says
\(c\) beats WTI at \(r\). Because v1 uses no paid crude differentials,
outputs are shown as \(\Delta V\) relative to the benchmark rather than as
absolute crude prices.

### Rankings

- **Best homes for a crude**: sort refineries by \(\Delta V_{c,r}\),
  excluding those where \(c\) is infeasible (TAN, sulfur limit).
- **Best crudes for a refinery**: sort crudes by \(\Delta V_{c,r}\) at a
  fixed \(r\).
- **Value matrix**: \(\Delta V_{c,r}\) for every crude against every
  refinery or archetype, shown as a heatmap.

Each ranking carries a reason: the unit or spec whose shadow price
contributes most to the gap against WTI (for example, "coker makes use of
the heavy residue" or "ULSD sulfur binds").

## Full-run versus marginal valuation

There are two ways to ask what a crude is worth to a refinery.

| | Full-run (v1) | Marginal (later) |
|---|---|---|
| Question | What if the refinery ran *only* this crude? | What is one more barrel worth on top of the current slate? |
| How | Fix the crude at CDU capacity and solve | Solve the base slate, add a small increment \(\Delta x_c\), re-solve |
| Value | \(\text{NB}_{c,r}\) | \(\partial Z / \partial x_c \approx \Delta Z / \Delta x_c\) |
| Strength | Simple, stable, comparable across refineries | Closer to how a trader prices a cargo |
| Weakness | Overstates the effect of extreme crudes | Needs a realistic base slate per refinery |

v1 uses full-run valuation because the base slate of each refinery is not
public. Marginal valuation follows once regional crude slates are calibrated
from EIA data.

## Shadow prices

Every constraint in the LP has a **dual value** \(\lambda\), the change in
optimal margin per unit relaxation of the constraint:

\[
\lambda_i = \frac{\partial Z^{\ast}}{\partial b_i},
\]

where \(b_i\) is the right-hand side of constraint \(i\).

### Unit capacity

For the capacity row of unit \(u\),

\[
\lambda_u = \frac{\partial Z^{\ast}}{\partial \text{Cap}_u}
\quad [\$/\text{d per b/d of capacity}] = [\$/\text{bbl}].
\]

It answers: *what is one more barrel per day of FCC (or coker, or
hydrocracker) capacity worth to this refinery on this crude?* By
complementary slackness, \(\lambda_u = 0\) whenever unit \(u\) has spare
capacity. A large \(\lambda_u\) marks the bottleneck that limits the crude's
value, and a unit outage scenario tests the same idea from the other side.

### Specifications

The dual on a product spec row is the marginal value of relaxing the spec
by one unit (for example, per ppm of sulfur or per octane number). Positive
duals identify which specs bind and how costly they are.

### Balances

The dual on the hydrogen balance is the refinery's marginal value of
hydrogen; on the sulfur recovery limit, the marginal cost of sulfur removal.

### Reading duals carefully

- **Duals are local.** They hold only until another constraint becomes
  binding. Larger changes need a re-solve (the scenarios do this).
- **Degeneracy.** Refinery LPs are often degenerate, so duals can be
  non-unique; small perturbations can move them between equally valid
  values. Reported shadow prices should be treated as indicative.
- **Sign convention.** Solvers differ in the sign they report for duals of
  maximisation problems. RefineryLens reports capacity shadow prices as the
  positive value of extra capacity.

## Price scenarios

A price scenario changes one or more product prices (for example, raise the
ULSD price by $5/bbl), re-solves every crude–refinery pair and reports the
change in \(\Delta V_{c,r}\). Crudes rich in the product that rose gain value
relative to WTI, and refineries able to make more of it gain most. Because
the LP re-optimises, the response includes routing changes, not just the
direct yield effect.

!!! warning "Not trading advice"
    Netbacks, values and shadow prices are model estimates built on
    simplified yields and illustrative or public data. They describe
    relative refining economics and are not recommendations to buy, sell
    or trade any commodity or security.
