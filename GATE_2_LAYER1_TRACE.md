# Gate 2 — Layer 1 consolidation diagnostic

**19 December 2026 — diagnostic complete; Gate 2 implementation not started.**

Gate 1 remains accepted for the isolated path. This diagnostic is pinned to
`c1738ba2e5c0d30d00e6b4c0199f09422ac6ce6b`, not a finding about a deployed process.
No calculation, report, ingestion or persistence implementation has changed.

## Method and reproduction

- Root source blobs: metrics.py `1cf83341fd3c4987f003895d309c96ae28a46d2a`;
  metrics_v2.py `84e00f215e97c7f5073ea6d9aa7e6aa8d1951356`;
  app.py `3ce6f1535257ebb5e46fe14d1933d0763aa51548`;
  state_engine.py `ff77773fa55aa66b32b9ec58ca03433de9bea49a`.
- Input: existing DIACABS EQ research pilot, 23 stored bars from 3 August to
  3 December 2026, including Muhurat and the observed interruption.
  SHA-256 before and after: `8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba`.
  Each run copies this DB into a temporary working directory. This is not an
  audit of the user's live database or historical source-arrival timestamps.
- Calls: metrics.compute_layer1; metrics_v2.compute_layer1 both with explicit EQ
  and default ALL; app.compute. App compute and its transitively required
  helper definitions are executed unchanged from the parsed Python source.
  Flask/requests are not installed here; web routes, AI calls, report writes,
  startup and ingestion are not exercised. A Python profile return hook
  captures actual baseline dates and means; these diagnostic means are not
  published metrics on short windows. No engine functions are rewritten.
- Real pilot dates: 8, 9, 16, 27 November and 2, 3 December.
  Synthetic controls: constant daily OHLCV and Delivery over 26 weeks,
  completed and incomplete week, measured Muhurat, five missing Delivery
  pairs inside prior 20 and a separately injected source percentage mismatch.
- Run from review branch root:
  `python gate2_layer1_trace.py --output /tmp/gate2_trace_results.json`.
  Output contains the unrounded payloads, baseline dates and replay results.
  This ran successfully locally. No full project suite rerun or CI claim.

## Real DIACABS results

Numbers are rounded here for presentation. “Unavailable” includes null.
The v2 column explicitly selects EQ, as the state engine normally does.
v2 default ALL has the same daily baseline population as legacy metrics/app
on this fixture.

### 16 November — insufficient post-return history

| Quantity | metrics.py | metrics_v2.py EQ | app.compute |
|---|---:|---:|---:|
| Prior sessions used | 9 | 8 | 9 |
| First baseline date | 3 Aug | 3 Nov | 3 Aug |
| Diagnostic mean spread | 17.00556 | 17.56875 | 17.00556 |
| Diagnostic mean volume | 1,808,906.44 | 1,642,449.75 | 1,808,906.44 |
| Diagnostic mean delivered qty | 980,219.33 | 886,131.63 | 980,219.33 |
| Spread / volume ratios | unavailable | unavailable | unavailable |
| Close location % | 33.0841 | 33.0841 | 33.0841 |
| Close-to-close % | -2.6577 | -2.6577 | -2.6577 |
| Gap % | 0 | 0 | 0 |
| Open-to-close % | -2.6577 | -2.6577 | absent field |
| Individual Delivery % | unavailable | 58.8284 | 58.8284 |
| Delivery ratio/median | unavailable | unavailable | unavailable |
| Prior weeks used | 2 | 1 | 2 |
| Week status | WTD | WTD | WTD |

Raw measured bar close ₹368.10, traded quantity 2,140,883,
delivered 1,259,447. All three exclude 8 Nov Muhurat from the ordinary
baseline. The legacy 9 includes the pre-interruption 3 August bar;
the correct current segment contains 8.

### 3 December — first full comparable daily baseline in this pilot

| Quantity | metrics.py | metrics_v2.py EQ | app.compute |
|---|---:|---:|---:|
| Prior sessions used | 20 | 20 | 20 |
| First / last baseline date | 3 Nov / 2 Dec | 3 Nov / 2 Dec | 3 Nov / 2 Dec |
| Mean spread | 17.085 | 17.085 | 17.085 |
| Mean volume | 2,106,705.05 | 2,106,705.05 | 2,106,705.05 |
| Mean delivered qty | 1,133,402.70 | 1,133,402.70 | 1,133,402.70 |
| Spread ratio | 0.760901 | 0.760901 | 0.760901 |
| Volume ratio | 0.848906 | 0.848906 | 0.848906 |
| Delivery qty ratio | 0.895038 | 0.895038 | 0.895038 |
| Delivery pct | 56.723431 | 56.723431 | 56.723431 |
| Delivery median % | 52.362892 | 52.362892 | 52.362892 |
| Close location % | 100 | 100 | 100 |
| Close-to-close % | +4.989905 | +4.989905 | +4.989905 |
| Gap % | +1.442169 | +1.442169 | +1.442169 |
| Open-to-close % | +3.497299 | +3.497299 | absent field |
| Prior weeks used | 4 | 3 | 4 |
| Week status | WTD | WTD | WTD |
| Raw WTD result % | +0.289296 | +0.289296 | +0.289296 |
| Weekly ratios | unavailable | unavailable | unavailable |

Measured close ₹364.00 and all 20 prior Delivery observations are present.
The raw WTD result is not an authorization to publish a comparison;
Gate 1's Weekly gate still governs publication.

### 2 December — decisive boundary failure

| Quantity | metrics.py | metrics_v2.py EQ | metrics_v2.py default ALL | app.compute |
|---|---:|---:|---:|---:|
| Prior sessions | 20 | 19 | 20 | 20 |
| Earliest bar | 3 Aug | 3 Nov | 3 Aug | 3 Aug |
| Spread ratio | 0.548223 | unavailable | 0.548223 | 0.548223 |
| Volume ratio | 1.195860 | unavailable | 1.195860 | 1.195860 |
| Delivery qty ratio | 0.718298 | unavailable | 0.718298 | 0.718298 |

The real failure is the premature comparison across an observed interruption.
EQ scope must be explicit at the ordinary equity entry point; choosing
metrics_v2 without that scope is not sufficient.

## Additional differences (actual and synthetic)

| Case | metrics.py | metrics_v2.py EQ | app.compute |
|---|---|---|---|
| Measured 8 Nov Muhurat, actual | gap +0.9038%, close location 44.5833% | derived Daily metrics withheld | same calculated gap/location as legacy metrics |
| 9 Nov after Muhurat, actual | return +0.2698%, gap +1.9021% (6 Nov close) | return +0.0808%, gap +1.7100% (8 Nov close) | matches v2 on this bar using file prev close |
| Measured 8 Nov, synthetic full prior baseline | spread/volume ratios 1.00 | withheld | spread/volume ratios 1.00 |
| Week ending 8 Nov, actual | complete | incomplete_data (resumption week missed 2 Nov) | complete |
| 27 Nov, actual, complete shortened week | 3 prior weeks | 2 prior weeks | 3 prior weeks |
| WTD with 20 weeks, synthetic | range unavailable; volume 1.00 per session | WTD range unavailable; WTD volume 1.00 per session | range 1.00, volume 0.842105 total vs full-week totals |
| Complete week, synthetic | volume 1.052632 totals | volume 1.00 per session | volume 1.052632 totals |
| 15/20 prior Delivery observations, synthetic | Delivery ratio 1.00 | Delivery ratio unavailable | Delivery ratio 1.00 |
| Source Delivery pct changed to 80 on 3 Dec (synthetic correction; implied remains 56.7234) | still gives Delivery ratio 0.895038, no mismatch field | flags mismatch but still gives ratio 0.895038 | still gives ratio, no mismatch field |

The app's get_report has a measured-special-session early return and
make_week_conclusion refuses incomplete weeks; the trace of compute does
not assert that the app published those raw special/partial ratios.
Raw compute results and prompt facts still come from a separate rule implementation.
App daily_summary_text and previous_sessions_text also calculate metrics;
weekly_facts/week_table independently aggregate data.

## Gate 2 consolidation plan (not implemented)

This is a correctness consolidation, not a mechanical wrapper transfer.
Use `metrics_v2.py` as the canonical deterministic core because replay already
uses it, its EQ segment handling is correct on the pilot, and its calendar
and per-session baseline policies are stricter. **Canonical adoption is
blocked until the two correctness fixes below pass their regression checks.**

### Ordered implementation tasks

| Task | Scope | Status |
|---|---|---|
| G2.1 — Trace all three calculation paths and record discrepancies | Diagnostic | Complete |
| G2.2 — Fix Delivery discrepancy handling inside metrics_v2.py | Focused canonical fix | Pending; prerequisite |
| G2.3 — Enforce EQ scope at the canonical ordinary-equity entry point | Focused canonical fix | Pending; prerequisite |
| G2.4 — Move existing eligibility and availability contract into the canonical Layer 1 | Consolidation | Pending |
| G2.5 — Retire app.py compute() calculation body; retain a thin adapter if needed | Small | Pending |
| G2.6 — Retire duplicated calculations in app.py metric/report-fact helpers | Medium; independent helper comparisons | Pending |
| G2.7 — Retire metrics.py calculations or convert to a compatibility adapter; audit callers including replay | Consolidation | Pending |
| G2.8 — Compare Gate 1 and Gate 2 story payloads on a fresh source-reconciled working copy | Acceptance | Pending |
| G2.9 — Run negative controls, regression suite and record intentional behaviour changes | Acceptance | Pending |

Tasks G2.2 and G2.3 must pass before any existing calculation path is
retired or redirected to the canonical engine. No production activation
or real database migration is implied by this plan.

### G2.2 — Delivery integrity must be enforced inside the metric engine

A source Delivery percentage that disagrees with quantity-derived percentage
under the accepted tolerance is not verified Delivery evidence. Correct
`metrics_v2.py` itself, not just a reader or presentation wrapper.
Preserve both source values for diagnosis; withhold the affected individual
Delivery observation and dependent rolling comparisons when the measured
session or applicable prior window has an unresolved integrity mismatch.
Preserve independently valid price and volume outputs. Apply the existing
Gate 1 coverage and integrity rules; do not invent a new threshold.

Required checks: the synthetic 3 December source percentage of 80%
(implied 56.7234%) must no longer produce a usable Delivery comparison.
A mismatched prior observation must also withhold the affected rolling
Delivery output; price and volume must be unchanged. Retest a valid
individual Delivery observation on 16 November with insufficient rolling history,
and a normal valid measured pair on 3 December.

### G2.3 — Explicit scope is an enforced contract, not a caller convention

Ordinary NSE equity analysis must use one canonical entry point that
enforces EQ scope. Prefer requiring an explicit scope in the underlying
general-purpose metric engine: omitted/None scope fails closed rather
than falling back to ALL. Any intentional ALL-series research path must
explicitly request ALL and must not be reachable through the ordinary
equity reader. Audit the loaders and call chain (including replay,
application adapters and historical summaries) for implicit ALL defaults
before retiring duplicate calculations.

Required checks: the ordinary equity entry point withholds the 2 December
ratios (19 comparable prior sessions) and allows the supported 3 December
ratios (20 comparable prior sessions). The 16 November count is eight.
An omitted/None scope cannot silently produce the premature ALL-series
result. An explicitly requested ALL research control may remain for
diagnostics, but is not accepted ordinary-equity output.

### G2.4–G2.7 — One implementation, separate application tasks

Freeze the intentional differences: interruption boundaries, immediately
previous trading-session reference including Muhurat, measured special
suppression, incomplete-data week handling, prior-week comparability,
per-session Weekly volume/Delivery normalization, Delivery coverage and
independent integrity withholding. Preserve independently valid individual
Delivery on short Daily baselines. The existing Weekly gate continues
to govern publication, including WTD comparisons that it denies.

Retiring `app.compute()` is a narrow adapter change (G2.5). Retiring the
report-fact helpers is separate work (G2.6), not assumed complete because
compute() delegates. Preserve presentation and compatible keys where
needed, and eliminate duplicate calculations in:

| Helper | Required focused comparison |
|---|---|
| `weekly_facts()` (and `week_table()` aggregation it uses) | Completed, shortened, incomplete and interrupted weeks; WTD withholding; approved Weekly normalization and Delivery |
| `daily_summary_text()` | Daily direction, gap, retention, special-session treatment, available and withheld Daily ratios and individual Delivery |
| `previous_sessions_text()` | Prior-session selection and each historical metric/availability result at that session's cutoff |

Each helper needs its own before/after comparison against canonical facts.
Record intentional behaviour changes rather than forcing parity with a
known defective calculation. Retire `metrics.py` calculations or make
it a compatibility adapter only after auditing callers. Do not introduce
a fourth metric implementation.

### G2.8–G2.9 — Acceptance

On a fresh source-reconciled scratch DB, compare Daily and Weekly Gate 1
and consolidated application story evidence/results, including 16 November
and 2/3 December. Assert that a changed bar changes the applicable result.
Run the relevant regression suite, including checks for the two canonical
fixes and each helper listed above; record the actual results and intentional
behaviour changes. Raw dictionaries of the old engines have different
schemas; A == B applies to equivalent canonical story payloads, not
legacy field names or nondeterministic LLM responses.

Gate 3 stays deferred: replay through the last retained DIACABS date,
3 December, using root state_engine and EQ scope returned zero events.
No extension of the data range, real candidate test, or production claim.
Synthetic lifecycle evidence remains the Gate 1 evidence. No preserved
historical knowledge-time claim is added here.

No main branch or real database modification. RAG, cross-source schema,
versioned event store, external hash chains, migration and whole-market
coverage remain out of scope.
