# Delta-base refinery LP

This page states the linear program that RefineryLens solves for one crude
\(c\) at one refinery \(r\) (`src/refinerylens/model/lp.py`). Notation is
collected in [Notation](../reference/notation.md).

## The delta-base idea

A process unit's yields depend on the quality of its feed. An FCC fed with
high-CCR VGO makes more coke and less gasoline than one fed with clean VGO.
Industrial planning models capture this with a **base yield vector**
measured at a reference feed, plus **shift (delta) vectors** that move the
yields linearly as feed properties move away from the reference:

\[
Y_{u,j}(\mathbf{q}) \;=\; Y^{\text{base}}_{u,j}
\;+\; \sum_{p \in P_u} \delta_{u,j,p}\,\big(q_p - q_p^{\text{base}}\big),
\]

where

- \(Y_{u,j}\) is the mass yield of product \(j\) from unit \(u\) (fraction of feed),
- \(q_p\) is feed property \(p\) (for example CCR, Ni+V, Watson K, N+2A),
- \(q_p^{\text{base}}\) is the property of the reference feed,
- \(\delta_{u,j,p}\) is the change in yield \(j\) per unit change of property \(p\).

To preserve the material balance, the shifts must net to zero on a mass
basis. RefineryLens enforces this by rescaling each unit's yields so that
feed + hydrogen + purchased reactants = products, exactly.

## Why the LP stays linear

Multiply the yield equation by the unit feed rate \(F_u\):

\[
F_u Y_{u,j} = Y^{\text{base}}_{u,j} F_u
+ \sum_p \delta_{u,j,p}\big(F_u q_p - F_u q^{\text{base}}_p\big).
\]

If the unit is fed by several streams \(s\) with flows \(f_s\) and known
qualities \(q_{s,p}\), then \(F_u q_p = \sum_s f_s q_{s,p}\), which is linear
in the flows. The problem only becomes nonlinear when a stream's qualities
are themselves unknown, for example when a pooled intermediate of variable
composition feeds another unit. That is the **pooling problem**, which
commercial tools solve with successive linear programming (SLP) or
distributive recursion.

RefineryLens avoids it in two ways:

1. **Every run fixes the crude**, so every straight-run stream's quality is
   known before the LP is built.
2. **Unit products are segregated by feed.** Each (feed stream, unit) pair
   has its own product streams, with qualities computed from that feed.
   FCC gasoline from VGO and FCC gasoline from coker gasoil are separate
   streams.

The shift vectors therefore collapse to **stream-specific yields**:

\[
\tilde Y_{u,j,s} = Y^{\text{base}}_{u,j}
+ \sum_p \delta_{u,j,p}\,\big(q_{s,p} - q^{\text{base}}_p\big),
\]

and each product stream is a constant times one arc flow. This is exact for
a single crude. It also stays exact for a crude slate, because each crude's
cuts are kept as their own streams (see [Crude slates](#crude-slates)).

## Network

The network starts from the crude cuts and follows a routing table
(`refinery/streams.py`) through the units the refinery actually has, ending
in product pools. Each stream kind lists its allowed destinations: units,
pools, or the SRU for H2S. A unit the refinery lacks simply never appears.

## Decision variables

| Variable | Meaning | Units |
|---|---|---|
| \(f_a\) | Mass flow on arc \(a = (s \to d)\), from stream \(s\) to destination \(d\) (unit, pool or SRU) | t/d |
| \(H\) | Hydrogen made in the hydrogen plant | t/d |
| \(V\) | Surplus hydrogen vented to fuel gas | t/d |
| \(x_c\) | Crude rate of crude \(c\), slate runs only | b/d |

## Objective

Maximise daily margin before crude cost:

\[
\begin{aligned}
\max\; Z ={}& \sum_{a \to \text{pool } g} P_g(s_a)\, f_a
\;+\; (P_{\text{S}} - 30)\, S_{\text{SRU}}
\;+\; P_{\text{FG}}\, V \\
&- \sum_{u} \text{opex}_u\, Q_u
\;-\; 0.60\, Q_{\text{CDU}}
\;-\; (156\,P_{\text{NG}} + 60)\, H
\;-\; P_{iC_4}\, I .
\end{aligned}
\]

- \(P_g(s)\) is the realised price per tonne of stream \(s\) sold into pool
  \(g\). Products priced per barrel are converted with the stream's own
  density. The residue pool also deducts $15/t for each wt% of sulfur.
- \(P_{\text{FG}} = 47\,P_{\text{NG}}\) is the value of fuel gas per tonne
  (natural gas equivalent).
- \(S_{\text{SRU}}\) is the sulfur recovered (t/d), sold at the sulfur price
  less $30/t SRU opex.
- \(Q_u\) is the unit feed in b/d (alkylate output for alkylation), and
  \(\text{opex}_u\) the unit's variable opex in $/bbl.
- \(I\) is purchased isobutane (t/d) for alkylation.

In single-crude runs the crude cost is left out, so \(Z\) is the margin
before crude. In slate runs a crude cost term \(-\sum_c C_c x_c\) is added,
with \(C_c\) defaulting to the WTI price.

## Constraints

### 1. Crude rate

\[
Q_{\text{CDU}} = \text{Cap}_{\text{CDU}} \times \text{utilisation},
\]

with utilisation 1.0 by default. Straight-run cut \(k\) is produced at
\(w_{c,k}\) tonnes per tonne of crude.

### 2. Disposition

Everything made goes somewhere:

\[
\sum_{a \in \text{out}(s)} f_a = m_s \qquad \forall s,
\]

where \(m_s\) is the production of stream \(s\). That is either a crude cut
or \(\tilde Y_{u,j,s'} f_{s'\to u}\) for a unit product.

### 3. Unit capacity

Capacity is in b/d, so each arc is converted with its stream's barrels per
tonne, \(1/(0.158987\, SG_s)\):

\[
\sum_{a \to u} \frac{f_a}{0.158987\, SG_{s_a}} \;\le\; \text{Cap}_u
\qquad \forall u .
\]

Alkylation is rated on alkylate product, not feed.

### 4. Unit feed-quality limits

For units with feed limits (FCC: CCR ≤ 2.5 wt%, Ni+V ≤ 10 ppm;
hydrocracker: CCR ≤ 1.5 wt%, Ni+V ≤ 3 ppm):

\[
\sum_{a \to u} \big(q_{s_a,p} - q^{\max}_{u,p}\big)\, f_a \le 0 .
\]

### 5. Hydrogen balance

\[
\sum_{a} h_a\, f_a + V = H, \qquad 0 \le H \le 2.41\,\text{Cap}_{\text{H}_2},
\]

where \(h_a\) is hydrogen consumption per tonne of feed on arc \(a\). It is
negative for the reformer, which makes hydrogen. \(\text{Cap}_{\text{H}_2}\)
is in MMcf/d.

### 6. Sulfur recovery

H2S has no outlet except the SRU, so

\[
S_{\text{SRU}} = 0.941 \sum_{a \to \text{SRU}} f_a
\;\le\; 0.907\,\text{Cap}_{\text{sulfur}}
\quad (\text{Cap in short t/d}).
\]

Because every unit closes its own sulfur balance, the plant-wide sulfur
balance closes too.

### 7. Product specifications

For each pool \(g\) and spec on property \(p\) with limit \(L\):

\[
\sum_{a \to g} \beta_a\,\big(I(q_{s_a,p}) - I(L)\big)\, f_a \;\lessgtr\; 0,
\]

with \(\beta_a\) equal to barrels per tonne for volume-basis specs and 1
for mass-basis specs, and \(I(\cdot)\) the blending index where one is
used. See [Product blending](blending.md).

### 8. Metallurgy limits

Each refinery carries a crude TAN ceiling and a crude sulfur ceiling (see
[Archetypes](../archetypes.md)). For a single crude they are checked
**before** the solve. A crude that breaks one is reported as infeasible at
that refinery, with the reason, and gets no value. In slate runs they become
linear constraints on the blend:

\[
\sum_c \rho_c x_c\,(\text{TAN}_c - \text{TAN}^{\max}_r) \le 0,
\qquad
\sum_c \rho_c x_c\,(S_c - S^{\max}_r) \le 0 .
\]

### 9. Non-negativity

All flows are non-negative.

## Crude slates

`model/slate.py` solves several crudes in one LP. Each crude's cuts remain
separate streams, so the model is still linear. The LP chooses crude rates
\(x_c\) within optional bounds, subject to
\(\sum_c x_c = \text{Cap}_{\text{CDU}} \times \text{utilisation}\), with crude
prices given as the benchmark price plus a differential. This supports the
marginal valuation described in
[Netback and shadow prices](economics.md#full-run-versus-marginal-valuation).

## Solving and checks

The model is built in Pyomo and solved with HiGHS (`appsi_highs`). Row duals
are imported through a Pyomo `Suffix`, so shadow prices are available after
every solve.

After each solve the engine recomputes the mass balance (crude + hydrogen
made + isobutane bought against everything sold, burned or vented), the
sulfur balance and the hydrogen balance. It checks that each closes within
**0.5%**.

## Model size

For one crude at one refinery the LP has a few hundred arcs and
constraints, and solves in milliseconds. A full value matrix (every crude ×
every refinery, plus the benchmark at each refinery) is a set of
independent solves.
