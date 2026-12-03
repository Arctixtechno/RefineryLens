# Delta-base refinery LP

This page states the linear program that RefineryLens solves for one crude
\(c\) at one refinery \(r\). Notation is collected in
[Notation](../reference/notation.md).

## The delta-base idea

A process unit's yields depend on the quality of its feed. An FCC fed with
high-CCR VGO makes more coke and less gasoline than one fed with clean VGO.
Industrial planning models capture this with a **base yield vector** measured
at a reference feed, plus **shift (delta) vectors** that move the yields
linearly as feed properties depart from the reference:

\[
Y_{u,j}(\mathbf{q}) \;=\; Y^{\text{base}}_{u,j}
\;+\; \sum_{p \in P_u} \delta_{u,j,p}\,\big(q_p - q_p^{\text{base}}\big),
\]

where

- \(Y_{u,j}\) is the mass yield of product \(j\) from unit \(u\) (fraction of feed),
- \(q_p\) is feed property \(p\) (for example CCR, Ni+V, API, N+2A),
- \(q_p^{\text{base}}\) is the property of the reference feed,
- \(\delta_{u,j,p}\) is the change in yield \(j\) per unit change of property \(p\).

Shift vectors must preserve the material balance, so for each property

\[
\sum_j \delta_{u,j,p} = 0 \quad \text{(mass basis)}.
\]

A gain in coke yield is matched by a loss elsewhere.

## Why single-crude runs stay linear

Multiply the yield equation by the unit feed rate \(F_u\):

\[
F_u Y_{u,j} = Y^{\text{base}}_{u,j} F_u
+ \sum_p \delta_{u,j,p}\big(F_u q_p - F_u q^{\text{base}}_p\big).
\]

If the unit is fed by several streams \(s\) with flows \(f_s\) and known
qualities \(q_{s,p}\), then \(F_u q_p = \sum_s f_s q_{s,p}\), which is linear
in the flows. The yield of each product is therefore linear in the stream
flows, and the problem remains an LP.

The nonlinearity appears only when stream qualities are themselves unknown,
for example when a pooled intermediate of variable composition feeds another
unit. That is the **pooling problem**, which commercial tools handle with
successive linear programming (SLP) or distributive recursion.

In RefineryLens every run fixes the crude, so every straight-run stream's
quality is known before the solve. Each downstream stream's quality is then
computed from the known feed, so the delta-base shift vectors collapse to
**stream-specific yields**:

\[
\tilde Y_{u,j,s} = Y^{\text{base}}_{u,j}
+ \sum_p \delta_{u,j,p}\,\big(q_{s,p} - q^{\text{base}}_p\big),
\]

and the unit's products are simply \(\sum_s \tilde Y_{u,j,s} f_{s\to u}\).
This is exact for single-crude runs and keeps the LP linear and fast.
Pooling and SLP are listed as later work.

## Decision variables

| Variable | Meaning | Units |
|---|---|---|
| \(x_c\) | Crude charged to the CDU | t/d |
| \(f_{s \to u}\) | Flow of stream \(s\) into unit \(u\) | t/d |
| \(b_{s \to g}\) | Flow of stream \(s\) into product pool \(g\) | t/d |
| \(z_g\) | Sales of product \(g\) | t/d |
| \(h_{\text{buy}}\), \(n_{\text{buy}}\), \(i_{\text{buy}}\) | Purchased hydrogen feedstock (natural gas), natural gas fuel, isobutane | t/d |
| \(e_{u}\) | Refinery fuel burned by unit \(u\) | t/d FOE |

## Objective

Maximise daily margin:

\[
\max\; Z = \sum_g P_g\, z_g
\;-\; C_c\, x_c
\;-\; \sum_u \text{opex}_u\, F_u
\;-\; P_{\text{NG}}\, n_{\text{buy}}
\;-\; P_{iC4}\, i_{\text{buy}}.
\]

Product prices \(P_g\) come from the price deck. For valuation, the crude
price \(C_c\) is set to zero and the crude rate is fixed, so that \(Z\) is
the margin *before* crude cost; netback per barrel follows by dividing by
the crude rate (see [Netback and shadow prices](economics.md)).

## Constraints

### 1. Crude charge and CDU

\[
x_c = X_{r} \cdot \rho_c \quad\text{(crude rate fixed at CDU capacity)},
\]

and each straight-run cut is produced in fixed proportion to the crude:

\[
m_{k} = w_{c,k}\, x_c \qquad \forall k \in \text{cuts}.
\]

### 2. Stream disposition

Every stream is either routed to a unit, blended into a pool, or burned as
fuel; nothing disappears:

\[
m_s = \sum_u f_{s\to u} + \sum_g b_{s\to g} + e_s \qquad \forall s.
\]

### 3. Unit yields

\[
m_{j} = \sum_{u} \sum_{s} \tilde Y_{u,j,s}\, f_{s\to u}
\qquad \forall j \in \text{unit products}.
\]

### 4. Unit capacities

Capacity is reported in b/d, so each feed is converted with its own density:

\[
\sum_s \frac{f_{s\to u}}{\kappa\, SG_s} \;\le\; \text{Cap}_u
\qquad \forall u,
\]

where \(\kappa = 0.158987 \times 0.999\) t per bbl per unit SG. A refinery
without a unit has \(\text{Cap}_u = 0\), which removes that unit from the
solution.

### 5. Product blending

\[
z_g = \sum_s b_{s\to g},
\qquad
\sum_s b_{s\to g}\,\big(q_{s,p} - q^{\max}_{g,p}\big) \le 0,
\qquad
\sum_s b_{s\to g}\,\big(q_{s,p} - q^{\min}_{g,p}\big) \ge 0,
\]

written on the right basis (mass or volume) for each property. See
[Product blending](blending.md).

### 6. Sulfur balance and SRU limit

Sulfur entering in crude leaves in products, in H2S to the sulfur recovery
unit, or in coke and fuel:

\[
S_c\, x_c = \sum_g \sum_s b_{s\to g} S_s
+ \sum_j m_j S_j^{\text{coke, fuel}}
+ \text{S}_{\text{SRU}},
\]
\[
\text{S}_{\text{SRU}} \le \text{Cap}_{\text{sulfur}}
\quad (\text{t/d of elemental sulfur}).
\]

Sulfur removed in each hydrotreater, FCC and coker is routed to the SRU as
H2S.

### 7. Hydrogen balance

The catalytic reformer produces hydrogen; hydrotreaters and the hydrocracker
consume it; any shortfall is met by the hydrogen plant (steam methane
reforming of purchased natural gas):

\[
\sum_{u \in \text{reformer}} \gamma_u F_u + H_{\text{SMR}}
\;\ge\; \sum_{u \in \text{HT, HC}} \eta_u F_u,
\qquad H_{\text{SMR}} \le \text{Cap}_{\text{hydrogen}}.
\]

\(\gamma_u\) is hydrogen make per tonne of reformer feed and \(\eta_u\) the
hydrogen consumption per tonne of feed, which rises with sulfur removed (see
[Unit yields](unit-yields.md)).

### 8. Refinery fuel

Each unit burns fuel in proportion to its throughput. Fuel gas from the
units is consumed first, and the balance is made up with purchased natural
gas:

\[
\sum_u \epsilon_u F_u = \sum_s e_s + n_{\text{buy}}.
\]

### 9. Metallurgy limits

\[
\text{TAN}_c \le \text{TAN}^{\max}_r,
\qquad
S_c \le S^{\max}_r .
\]

The TAN ceiling reflects crude unit metallurgy. The sulfur ceiling is
derived from available hydrotreating and sulfur recovery capacity. A crude
that breaks a limit is reported as **infeasible** at that refinery with the
reason, rather than given a value.

### 10. Non-negativity

All flows are non-negative.

## Solving

The model is built in Pyomo and solved with HiGHS (dual simplex by default).
Row duals are requested through a Pyomo `Suffix` so that shadow prices are
available after every solve.

After each solve the engine checks that the mass, sulfur and hydrogen
balances close within **0.5%**. A run that fails the check is flagged and is
not used in rankings.

## Model size

For one crude at one refinery the LP has on the order of a few hundred
variables and constraints, and solves in milliseconds. A full value matrix
(every crude × every refinery) is a few thousand independent solves, which
parallelise trivially.
