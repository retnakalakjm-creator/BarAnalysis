# Gate 2 — Layer 1 consolidation diagnostic

**19 December 2026 — diagnostic complete; G2.2 accepted by the owner on the review branch; Gate 2 remains open.**

Gate 1 remains accepted for the isolated path. This diagnostic is pinned to
`c1738ba2e5c0d30d00e6b4c0199f09422ac6ce6b`, not a finding about a deployed process.
The diagnostic above remains pinned to its pre-consolidation source blobs. Subsequent G2.2 changes are recorded below; no app, ingestion, persistence or database change is authorized.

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

## Gate 2 consolidation plan (G2.2 focused candidate implemented)

This is a correctness consolidation, not a mechanical wrapper transfer.
Use `metrics_v2.py` as the canonical deterministic core because replay already
uses it, its EQ segment handling is correct on the pilot, and its calendar
and per-session baseline policies are stricter. Adoption is blocked until
the canonical correctness fixes and availability-contract acceptance pass.

### Ordered implementation tasks

| Task | Scope | Status |
|---|---|---|
| G2.1 — Trace all three calculation paths and record discrepancies | Diagnostic | Complete |
| G2.2 — Fix Daily and Weekly Delivery discrepancy handling inside metrics_v2.py | Focused canonical fix | Accepted; full Gate 2 review pending |
| Pre-G2.3 — Repair and establish current test baseline | Test fixtures/expectations only; no engine changes | Passed: 335 root cases + 29 isolated |
| G2.3 — Enforce EQ scope at the canonical ordinary-equity entry point for Daily and Weekly | Focused canonical fix | Accepted to proceed to G2.4 |
| G2.4 — Move existing eligibility and availability contract into canonical Layer 1 and prove parity | Consolidation | Accepted to proceed to G2.5 |
| G2.5 — Replace app.py compute() calculation body with a forwarder | Small | Accepted intermediate; no production release |
| G2.6a — Consolidate weekly_facts() | Helper comparison | Implemented; focused verification passed, awaiting review |
| G2.6b — Consolidate week_table() aggregation | Helper comparison | Implemented; focused verification passed, awaiting review |
| G2.6c — Consolidate daily_summary_text() | Helper comparison | Implemented; focused verification passed, awaiting review |
| G2.6d — Consolidate previous_sessions_text() using historical Layer 1 calls | Separate, non-trivial historical evaluation | Implemented; focused verification passed, awaiting review |
| G2.7 — Convert metrics.py calculations to compatibility forwarders; audit callers including replay | Consolidation | Pending |
| G2.8 — Compare Gate 1 and Gate 2 story payloads on a fresh source-reconciled working copy | Acceptance | Pending |
| G2.9 — Full project suite, five decisive cases, negative controls and before/after behaviour-change deliverable | Acceptance | Pending |

G2.2 and G2.3 must pass before any existing calculation path is retired
or redirected. G2.4 must complete before G2.5 (and before other ordinary
equity consumers are switched to the canonical publication contract).
No production activation or real database migration is implied.

### G2.2 — Delivery integrity must be enforced inside the metric engine

A source Delivery percentage that disagrees with quantity-derived percentage
under the accepted tolerance is not verified Delivery evidence. Correct
`metrics_v2.py` itself, not just a reader or presentation wrapper.

| Condition | Expected result |
|---|---|
| Valid measured Delivery, insufficient prior coverage | Individual observation available; rolling comparison withheld |
| Measured Delivery pair inconsistent | Individual Delivery and dependent comparisons withheld |
| Integrity mismatch within required prior window | Affected rolling Delivery comparison withheld; separately valid measured observation stays available |
| Delivery-only integrity problem | Independently valid price and volume unchanged |
| Source percentage differs from recomputed percentage | Preserve both separately as internal audit evidence, including mismatch reason; neither conflicting value is publication-ready and the narrative must not publish either |
| Ordinary Delivery coverage | 16/20 allows an otherwise eligible rolling calculation; 15/20 withholds |
| Percentage tolerance | Accept the existing rounded difference at 0.05 percentage points; withhold above it |
| Invalid or missing measured Delivery pair | No verified measured Delivery or dependent comparisons |
| Integrity mismatch in a required prior comparable week | Withhold affected Weekly comparisons; valid measured aggregate remains available |
| Integrity mismatch in the measured week | Withhold affected aggregate and comparisons; do not make a partial total appear complete |
| Active Delivery quarantine or open relevant conflict | Withhold affected evidence and rolling comparisons; valid price and volume remain available |
| Integrity mismatch inside the 250-session Delivery percentile window | Withhold Delivery percentile and its dependent delivery_extreme materiality trigger; preserve independently valid prior-20 Delivery and price/volume measures |

Apply the existing Gate 1 coverage and integrity rules; do not invent new
thresholds. This applies to **Daily and Weekly** calculations. A mismatch
in a required prior comparable week bars the affected Weekly Delivery
comparison, even when the measured week's Delivery is independently
valid. A valid measured Weekly Delivery percentage uses the sum of
delivered quantity divided by the sum of corresponding traded quantity
times 100, subject to the existing weekly coverage, integrity and
publication gates. A measured week with an unresolved applicable Delivery
mismatch cannot publish that affected aggregate as verified; do not
silently omit offending sessions to manufacture a complete total.
A valid descriptive Weekly/WTD observation does not authorize a gate-denied
rolling comparison.

Required Daily checks: the synthetic 3 December source percentage of 80%
(implied 56.7234%) no longer produces usable Delivery metrics; preserve both
for internal inspection only. A mismatched prior observation withholds
the affected rolling Delivery output; price and volume are unchanged.
Retest valid individual Delivery on 16 November and a valid measured
pair on 3 December. Required Weekly checks: use a synthetic complete
week with an otherwise sufficient 20-week baseline, inject a mismatch
in a prior week and separately in the measured week; assert withheld
weekly Delivery comparisons, independently valid price/volume unchanged,
and show the valid measured weekly total only when otherwise eligible.
Retain the existing coverage boundary controls (15/20 withheld; 16/20
ordinary valid Delivery coverage where all other eligibility rules pass).

### G2.3 — Explicit scope is an enforced contract, not a caller convention

Ordinary NSE equity analysis must use one canonical entry point that
hard-codes EQ scope and rejects any scope override. The underlying
general-purpose metric engine must require an explicit supported scope:
omitted/None scope fails closed rather than falling back to ALL.
An intentional ALL research path explicitly requests ALL and is not
reachable through ordinary equity analysis. Log explicitly non-EQ
general-engine invocations using ordinary application logging, not a
new audit subsystem.

Scope applies to all Daily and Weekly inputs and references, including
historical summaries and replay. No observed non-EQ interruption period,
pre-return segment, unknown-series session or incomplete resumption week
may enter a compatible post-return baseline. A mixed/interrupted
transition week is not an ordinary comparable baseline week.

Required audit: search equity code paths (`app.py`, `state_engine.py`,
story reader, metric loaders, historical helpers and other reachable
callers) for explicit ALL, None and omitted-scope calls, including the
actual parameter names `primary_scope` and `require_series`. Resolve
each unsafe hit or demonstrate that it belongs exclusively to deliberate
research/test code; retain a short caller disposition in the acceptance
record. Static search is not the sole guarantee: exercise entry-point
rejection of an attempted ALL/None override, and verify underlying
engine rejection of omitted/None scope. Use the shared five decisive
cases below for ordinary-equity results, including both Daily restart
and incomplete Weekly resumption. Retain an explicitly ALL-scoped
research negative control; it must not enter the ordinary equity path.

### G2.4 — Canonical availability acceptance

Use the existing Gate 1 `isolated_story_path/milestone1.py::story_layer1()`
availability dictionary as the reference, not a new schema or a simplified
example. The entire available/unavailable-session contract must match on
unchanged admissible pilot inputs, including field names, types, counts,
boolean decisions, ordered gate entries (scope/name/passed/reason) and
reason strings. Owner decision: do not add a scope-status field. EQ is resolved before availability; the gate-entry scope key denotes a gate category, not exchange series. Research-mode story contracts remain outside scope. Fields include `session_status`, `baseline_n`,
`baseline_window`, `baseline_reliable`, `delivery_available`,
`delivery_baseline_reliable`, `week_complete`, `weekly_comparison_reliable`,
`weekly_candle_available`, `week_in_progress`, `week_status`,
`weekly_ratio_basis`, `special_session`, `close_comparison_available`,
`close_location_available`, `gap_and_intraday_available`,
`prior_week_return_available`, `prior_week_low_available` and `gates`.
Compare complete dictionaries against Gate 1 on the same fresh copy,
not merely the presence of selected keys. Cover paused/missing EQ sessions
and independent Delivery denial too.

On 16 November assert baseline_n=8, baseline_window=20,
baseline_reliable=false, the min_prior_sessions gate reason exactly
"8 of 20 prior sessions", delivery_available=true (58.83% displayed),
and delivery_baseline_reliable=false. On 2 December assert 19/20 and
unreliable Daily ratios; on 3 December assert 20/20 and reliable Daily
price/volume and Delivery ratios. The latter does **not** imply Weekly
comparison approval: the WTD/short Weekly baseline stays withheld in
the Gate 1 publication contract. The measured-Muhurat and incomplete-week
cases below must also preserve their respective withholding semantics.
The original Gate 1 reader's reason-string negative control must still
work, and no ratio may be published for a denied applicable gate even
if an internal field exists. Corrected-integrity cases must pass G2.2;
do not require parity with a known defective raw legacy metric.
G2.4 is complete only when the contract tests pass, before forwarding
app.compute().

### G2.5–G2.7 — Forwarders, not deletion

The default definition of retirement is **forwarder-only**: keep the
existing public function while delegating calculations to canonical EQ
Layer 1. A compatibility forwarder may translate argument/field names
and format output, but must contain no independent metric arithmetic,
threshold, baseline eligibility rule or special-session decision branch.
Keep explicit research scope isolated. Deleting an exported function
is not required for this milestone. Audit remaining callers to determine
which use the canonical entry point directly and which retain an adapter.
The original three-engine diagnostic remains evidence pinned to its
original pre-consolidation source blobs, even after forwarders replace
the former implementations.

Retiring app.compute() (G2.5) is one narrow adapter change. G2.6 must
separately replace metric logic in each report-fact helper:

| Subtask | Required focused comparison |
|---|---|
| G2.6a — weekly_facts() | Completed, shortened, incomplete and interrupted weeks; WTD withholding; approved Weekly normalization and Delivery |
| G2.6b — week_table() | Canonical session grouping, weekly aggregation, complete/incomplete/resumption-week status and eligibility |
| G2.6c — daily_summary_text() | Daily direction, gap, retention, special-session treatment, available and withheld Daily ratios and individual Delivery |
| G2.6d — previous_sessions_text() | Historical session selection and a separate canonical Layer 1 evaluation at each historical session cutoff, with its own applicable prior-20 window and availability; append a later bar and verify that earlier effective-date results do not change on the same knowledge snapshot |

G2.6d is a non-trivial historical evaluation, not a single current-day
metrics call. Use existing canonical computations rather than a new
replay engine or a new historical-arrival-time system. For each helper,
compare against approved canonical facts and record intentional changes,
rather than forcing numerical parity with defective legacy paths.
G2.7 converts remaining metrics.py formulas to compatibility forwarders
and verifies no reachable duplicate deterministic calculation remains.
Do not introduce a fourth implementation.

### G2.8 — Shared five decisive regression cases

Use this same list for G2.3, G2.4, G2.8 and final G2.9 acceptance, on
the retained real DIACABS inputs (with existing labelled synthetic
controls where a real data case cannot detect a leak).

| Case | Evidence type | Canonical outcome | Evidence to compare |
|---|---|---|---|
| 16 Nov 2026 | DIACABS real | 8/20; no Daily ratios; valid individual Delivery 58.83% | Exact availability, Daily and Weekly story evidence |
| 2 Dec 2026 | DIACABS real | 19/20; no Daily ratios across interruption | Negative boundary control; deliberate ALL research result differs |
| 3 Dec 2026 | DIACABS real | 20/20; supported Daily ratios available, Weekly comparisons still withheld | Positive arithmetic control; exact availability and Daily/Weekly story payloads |
| 8 Nov 2026 Muhurat | DIACABS real; additional synthetic full-baseline control | Measured special session; ordinary Daily ratios withheld | Daily special classification and withheld ratios, including synthetic sufficient-baseline control |
| Week ending 8 Nov 2026 | DIACABS real; 3–6 and 8 Nov EQ rows present, 2 Nov absent during interruption | Incomplete resumption week, excluded from comparable Weekly baseline | Weekly status/eligibility and withholding; verify its exclusion from subsequent baseline counts |

Compare Gate 1 (A) and consolidated application story path (B) on a fresh
source-reconciled scratch copy for all five cases. Compare canonical
availability and equivalent deterministic story facts, not legacy
dictionary names or nondeterministic LLM prose. Assert the output changes
specifically when an eligible source bar changes, using the existing
negative control; also verify the withheld paths do not emit disallowed
ratios. Neither this effective-date comparison nor a working-copy run
proves historical pre-journal knowledge time.

### G2.9 — Required behaviour-change record and full acceptance

The following is the pre-implementation change register, not a claim
that any after-result has been implemented. Use it as the deliverable
template: for every row record observed before/after values or statuses,
test name/result and the resolved policy; add any other actual changes
discovered by the full suite.

| Behaviour | Before (traced legacy/raw path) | Required after | Policy basis |
|---|---|---|---|
| 16 Nov prior Daily sessions | 9 including 3 Aug | 8 starting 3 Nov | Agreed EQ restart |
| 2 Dec Daily ratios | Premature ratios shown by raw legacy/ALL computation | Withheld, 19/20 | Agreed EQ restart |
| Measured Muhurat ordinary ratios | Legacy raw computation produces ratios with enough prior data | Withheld | Existing normal-session rule |
| Session after Muhurat (9 Nov) return reference | metrics.py uses previous normal 6 Nov close (app uses file previous close) | Immediately preceding trading session, 8 Nov close | Existing v2 reference policy |
| Week ending 8 Nov | Legacy complete | Incomplete, not a comparable week | Agreed resumption-week rule |
| WTD range ratio | app raw range ratio with 20 weeks | Withheld | Gate 1 comparison contract |
| Weekly volume normalization | Legacy week-total vs week-total comparison | Canonical v2 per-session normalization for otherwise eligible comparisons | Existing v2 target; retain Gate 1 publication gate |
| Delivery baseline 15/20 | Legacy ratio available | Withheld | Existing 16/20 coverage policy |
| Measured Delivery discrepancy | v2 flags mismatch but retains ratio | Withhold affected Delivery; preserve price/volume and audit-only raw values | Gate 1 integrity contract |
| 16 Nov individual Delivery | metrics.py suppresses; app and v2 expose it | Show valid 58.83%; rolling Delivery withheld | Gate 1 independent observation contract |

State Engine impact is deliberate only when justified by corrected evidence: G2.2/G2.3 can change materiality and lifecycle outcomes; retain before/after event identities, statuses, dates and reasons for affected replay cases, and require explicit review of each changed transition in G2.9. Existing valid candidate/confirm/invalidate sequences must remain protected by tests; unexplained changes block acceptance. State-engine consumption of corrected Delivery evidence and the percentile is verified by two G2.2 controls. Full-suite verification and the reviewed before/after transition register in G2.9 establish that no unintended transition drift is observed in the tested cases; a passing suite alone cannot prove absence of drift throughout the market.

These are the governing targets from the accepted EQ/Gate 1 policy and
chosen v2 semantics, not permission to change unrelated formulas. Any
new behaviour not covered by the agreed policy must be resolved before
changing it; record the decision. The register remains pending until
actual consolidated-path results and test evidence are supplied.

**Gate 2 acceptance requires all of the following:**

1. The full project suite passes on the consolidation candidate, including
   G2.2–G2.7 targeted tests (Daily and Weekly integrity/scope, full availability
   contract parity, separate helper comparisons and caller audit).
2. All five decisive regression cases pass.
3. The before/after behaviour-change record is complete and reviewed.
4. A == B holds for the equivalent canonical story evidence and withholding
   decisions on all five cases, with the specific changed-bar negative
   control active and effective.

Report actual commands, counts, failures and environment limitations.
A focused-suite pass alone does not close Gate 2, nor does a skipped or
unexecutable full suite. A failure is not a reason to silently weaken
expectations or extend scope. No production release is authorized here.

## G2.2 implementation checkpoint — 19 December 2026

The root `metrics_v2.py` now validates the Delivery pair before using it
in any Daily/Weekly calculation. The existing 0.05 percentage-point
tolerance uses Gate 1's six-decimal difference rounding. Invalid/missing
pairs are unavailable, not zero. Mismatches, active Delivery quarantine
and open relevant conflicts withhold the affected observation/comparisons
independently of price and volume. The 20-session baseline and 250-session
rank cannot use a mismatched observation inside their respective required
windows. Weekly measured aggregates are withheld on an applicable
integrity mismatch; prior-week mismatch blocks the comparison but not
the independently valid measured aggregate. Audit-only dictionaries retain
source and recomputed values; approved percentage fields and ratios are
null when withheld. No claim is made that arbitrary consumers of a raw
internal dictionary are safe; G2.4–G2.6 must enforce publication boundaries.
Legacy research schemas without the optional status/authority tables
use numeric-pair validation; migrated schemas with a status require ok.
No G2.3 scope change, new schema, wrapper fix or state-rule change.

Evidence: `python -m unittest -v test_g22_delivery_integrity` — 12/12 pass,
including the five direct Delivery conditions, 15/16 coverage, precision
boundary, Daily and Weekly mismatch, quarantine/conflict, 250-session
materiality and a real DIACABS working-copy correction. The first nine
test functions were run before the patch: 11 failing assertions/subtests
across 9 functions. After the fix all nine passed; three additional tests
then passed, including the actual pilot and EQ lifecycle control.
The DIACABS pilot SHA-256 remains
`8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba`.

- `python -m unittest test_metrics_v2`: 47 tests, 45 pass and 2 skipped.
- `python -m unittest test_metrics_v2 test_state_engine`: before and after,
  77 tests, 49 pass, 2 skipped, 25 errors and 1 failure; identical named
  errors/failure. The 25 errors are pre-existing missing-series-column
  fixtures; the failure is
  test_reference_provisional_marks_a_day_after_the_inferred_budget_session
  (the source now treats the Budget session as circular-confirmed).
  Do not weaken the real EQ policy to make those fixtures pass. Correct
  test fixture/expectation incompatibilities before G2.3, as recorded in
  the baseline checkpoint below; the historical run above did not cover the full suite.
- Explicit EQ synthetic replay: candidate and confirmation dates/statuses
  are unchanged on the price/volume-driven control after an injected
  Delivery mismatch. Another direct test confirms that an older mismatch
  suppresses Delivery percentile and the delivery_extreme materiality
  trigger without changing the valid prior-20 ratio or volume ratio.
  This intentional evidence change can affect material-session decisions
  (including expiry); no blanket lifecycle parity claim. Review affected
  event changes before Gate 2 acceptance.

G2.2 is accepted by the owner as a focused canonical fix. Gate 2 remains OPEN. G2.3 has not started; its prerequisite is the repaired project test baseline. No G2.9 acceptance is implied.

Gate 3 stays deferred: replay through the last retained DIACABS date,
3 December, using root state_engine and EQ scope returned zero events.
No extension of the data range, real candidate test, or production claim.
Synthetic lifecycle evidence remains the Gate 1 evidence. No preserved
historical knowledge-time claim is added here.

No main branch or real database modification. RAG, cross-source schema,
versioned event store, external hash chains, migration and whole-market
coverage remain out of scope.

## Pre-G2.3 test-baseline checkpoint — 19 December 2026

Owner decision: fix pre-existing test incompatibilities now; do not weaken
G2.9 by excluding known failing cases. G2.2 was accepted; G2.3 has not
started. The full current suite is 40 root test modules plus five modules
in isolated_story_path. Historical review/snapshot directories are
archived copies, not additional current suites.

### Reproduction and classification

Pinned review-branch starting commit:
`3cfaf558ddfd4cb19832bb49e9db336ed1e50ad1`.
Ran `python -m unittest discover -s . -p 'test_*.py' -v` in a clean
current-root layout. Result: 335 tests, 247 passed, 19 failures, 67 errors,
2 optional real-data skips. A control using the pre-G2.2 metric blob
(`84e00f215e97c7f5073ea6d9aa7e6aa8d1951356`) and excluding the new
12-case G2.2 module ran 323 tests, with exactly the same 86 named
failures/errors and two skips. Thus the previously reported 26 were
only a subset of pre-existing failures; none of those named failures
was introduced by G2.2. After initial fixture repairs, full discovery
ran 335 cases with only two errors and two skips. Both remaining
errors were old test double signatures missing primary_scope; the
five review-followup tests passed after that repair.

| Test-only repair | Purpose; original contract retained |
|---|---|
| test_metrics_v2, test_g22_delivery_integrity, test_milestone_5 | Synthetic ordinary-equity fixtures carry explicit EQ; legacy schema remains an explicit fixture option; G2.2 fixtures no longer add the same column twice; forward inserts name columns |
| test_state_engine | Explicitly inject inferred Budget-session classification rather than changing the now circular-confirmed production calendar |
| test_milestone1, test_milestone1_gaps, test_gate_boundary | Explicit ALL research ingestion for historical all-series regression tests; supply a real prior session for the Delivery-only conflict ratio test |
| test_gate_c | Explicit BE research override must pass; the same BE fixture must fail the default EQ gate |
| test_gate_v4 | A quantity change with unchanged percentage creates both quantity and mismatch-status conflicts; no suppression of the original assertion |
| test_milestone_3b | Unverified calendar observations use WTD fields; assert completed-week fields and both sets of ratio fields remain unavailable |
| test_calibration | Assert the existing event-conditioned validation label, including the negative small-sample test |
| test_review_followups | Test doubles forward primary_scope to real Layer 1; keep original material-session expiry and broken-level assertions |

No production code, rule version, ingestion policy, source data or
persisted state was changed in this prerequisite.

### Final suite evidence

To rerun the complete 40-module root suite in four independent processes,
partition the sorted root test modules by index modulo four. These are
the exact final commands:

- `python -m unittest -v test_budget_session test_calibration_v1_review test_g22_delivery_integrity test_gate_v5 test_m2_weekly test_migration test_milestone_3c test_milestone_6 test_r12 test_review_followups`

- `python -m unittest -v test_calendar_2026_01_15 test_direction_reference test_gate_boundary test_index_availability test_m3_calendar test_milestone1 test_milestone_4 test_milestone_6b test_r13 test_special_index`

- `python -m unittest -v test_calendar_eligibility test_eq_eligibility test_gate_c test_index_followups test_metric_scope test_milestone1_gaps test_milestone_5 test_milestone_7_contracts test_ref_metadata test_state_engine`

- `python -m unittest -v test_calibration test_eq_enforcement test_gate_v4 test_lifecycle_replay test_metrics_v2 test_milestone_3b test_milestone_5b test_output_consistency test_review_followup_7a test_state_run_contract`

| Suite | Result |
|---|---|
| Root partition 0 | 60/60 |
| Root partition 1 | 57/57 |
| Root partition 2 | 118/118 |
| Root partition 3 | 98 passed, 2 optional real-data checks skipped |
| Optional SBIN real-data tests | 2/2 on a separate copy of the retained legacy database |
| Isolated story suite | 29/29 |

All 335 root cases accounted for; no cases dropped. One test was renamed
to reflect the explicit BE research override. Total 335/335 root cases,
including the two optional checks run separately, plus 29/29 isolated
cases. The isolated suite command was
`PYTHONPATH=. python -m unittest discover -s isolated_story_path -p 'test_*.py' -v`.
The optional command was
`VSA_DB="$PWD/sbin_regression_scratch.sqlite" python -m unittest -v test_metrics_v2.RealDataRegression`.
The SBIN checks are legacy regression witnesses, not newly source-reconciled
EQ admissions; the copied database and retained original have the same
SHA-256 after the optional test run:
`12e5e1d51e85f2712d48d43b00954afeb38bb92df8cba4fa2ce7f152dce4877f`.
The DIACABS pilot remains byte-identical to its admitted research fixture
(hash recorded in G2.2). All real checks used retained research/scratch
copies, not a live database.

The pre-G2.3 prerequisite passes. The G2.9 full-suite requirement remains
unqualified and must be rerun after consolidation, with the reviewed
state-engine transition register. G2.3 is the next task; no EQ scope
implementation, adapter retirement, versioned store, migration, RAG or
Gate 2 acceptance is included in this checkpoint.

## G2.3 implementation checkpoint — 19 December 2026

Starting checkpoint: `8dfe7eefba8ea49e02dc26fc99b45cb7e87049b8`.
The canonical engine's ordinary-equity entry is
`metrics_v2.compute_equity(symbol, day, db)`, hard-coded to EQ; its
signature accepts no scope override. Both general `compute_layer1`
and `load_bars` require explicit EQ or ALL; omitted, None, empty or
unsupported scope fails closed. Intentional ALL research loading is
logged through the module logger at INFO level. The CLI uses the
ordinary EQ entry. No metric formula, availability contract, state rule,
schema or persistence change. Legacy app and metrics.py remain separate
until their assigned consolidation steps (G2.5–G2.7). Gate 2 stays open.

### Caller audit and State Engine dependency

| Caller | Before G2.3 | Disposition |
|---|---|---|
| Root state_engine.replay, _state, _forward_sessions | Default ordinary replay EQ; explicit resolved scope passed to all general-engine metric/loader calls | Unchanged byte-for-byte; explicit ALL replay remains intentional research. New scope-spy test asserts every real Daily, Weekly and forward loading invocation in a default state run is EQ. |
| Isolated story reader, story_layer1 and Weekly gate | Explicit EQ for metrics, replay and story; isolated quality gate resolves scope explicitly | Unchanged reference; no availability modification. |
| Root milestone1.gate_daily | Unscoped loader saw all stored rows for quality/series rejection | Dedicated quality-observation loader shares existing bar validation; it does not invoke the general ALL research loader or calculate ratios. It intentionally observes even rejected/unknown-series rows to retain denial reasons. Negative control prevents use of the general loader. |
| acceptance_dec3, eq_eligibility_audit, universe_audit | Unscoped raw quality/presence diagnostics | Explicit quality-observation loader; retain the same observed row population, not ordinary-EQ baseline calculations. |
| calibration.py | Unscoped full-history v1 research session population; EQ replay already explicit internally | Explicit ALL research loading preserves frozen protocol v1 behaviour; this is not a story entry or a new calibration result. Existing difference between v1 full-history research population and EQ replay on interrupted histories is not resolved by this milestone; no calibration or threshold changes authorized. |
| gate2_layer1_trace.py | Compared explicit EQ vs implicit default ALL | ALL is now explicitly requested and labelled research; trace run succeeds. Earlier pinned diagnostic remains historical evidence. |
| app.py, metrics.py | Independent legacy calculation paths, not callers of metrics_v2 | Not retired or changed in G2.3; consolidation remains open. |
| Direct metric test fixtures | Omitted scope historically selected ALL | Explicit ALL for prior general-engine regression fixtures (including legacy SBIN); direct State Engine comparisons use EQ. Existing explicit EQ/ALL controls unchanged. |
| Isolated state_engine forward-session helper | Already passes resolved scope but also supplies history/day_required keywords not supported by the root loader | Pre-existing isolated-reference incompatibility for that unexercised helper, not a scope change; no ledger implementation or availability work in G2.3. |

Audit of current root and isolated direct `metrics_v2` call sites using
AST (including positional scope) found no omitted scope outside deliberate
G2.3 rejection tests. The standalone historical weekly_metrics_update.py
is a legacy patch fragment, not an active canonical caller. Archived
snapshot/review directories are not changed. The independent legacy app
does not yet use the canonical EQ entry; this checkpoint must not be
described as full application enforcement.

State Engine before/after full event-payload comparison on an identical
synthetic interruption fixture: candidate 6 July 2026; interrupted
8 July 2026 (both event payloads identical, root replay rules unchanged).
DIACABS replay through 3 December produced zero events before and after.
The retained source-reconciled pilot DB contains one symbol, DIACABS,
and 23 EQ bars; no other market symbol has an admitted interruption
fixture in that DB. Existing synthetic BE injection and Weekly segment
restart regression tests pass. No observed lifecycle change for these
controls; real multi-symbol transitions remain unverified. G2.9 retains
the required reviewed before/after register, including any actual
later transition changes and effects of G2.2 on materiality.

### Engine-direct decisive cases

Verified the general engine directly using explicit EQ on a scratch copy
of retained DIACABS data; the dedicated equity entry returns the identical
payload. Ratios shown in spread / volume / Delivery quantity order.

| Actual date | EQ prior normal sessions | Daily ratios | Weekly status / comparable weeks |
|---|---:|---|---|
| 16 Nov | 8/20, from 3 Nov | All withheld; individual Delivery 58.8283899681% | WTD, 1 prior week; ratios withheld |
| 2 Dec | 19/20, from 3 Nov | All withheld | WTD, 3 prior weeks; ratios withheld |
| 3 Dec | 20/20, from 3 Nov | 0.7609013755 / 0.8489062102 / 0.8950384537 | WTD, 3 prior weeks; ratios withheld |
| 8 Nov Muhurat | Special session; ordinary ratio not computed | All withheld | Incomplete; 2 Nov missing |
| Week ending 8 Nov | Actual incomplete resumption week | Not an ordinary baseline week | Only 9 Nov week counts by 16 Nov |

Explicit ALL research negative control on 2 Dec incorrectly for ordinary
equity reaches 3 Aug and yields 20 sessions and ratios 0.5482233503 /
1.1958604397 / 0.7182984809. It is reachable only through explicit scope,
not `compute_equity`. Synthetic sufficient-prior-baseline Muhurat
control separately confirms the ordinary ratios are withheld.
No historical knowledge-time or final publication claim is made.

### Verification

`python -m unittest -v test_g23_explicit_scope`: 8/8 passed.
The same test module against the starting checkpoint fails (14 failed
subtest/assertions, six errors including missing new entry; pre-existing
replay-scope spy already passes). This is a scope contract change, not
new baseline math. State Engine source SHA (git blob) unchanged:
`ff77773fa55aa66b32b9ec58ca03433de9bea49a`.

Full current root suite (41 modules) run in four partitions as before:

- `python -m unittest -v test_budget_session test_calibration_v1_review test_g22_delivery_integrity test_gate_v4 test_lifecycle_replay test_metrics_v2 test_milestone_3b test_milestone_5b test_output_consistency test_review_followup_7a test_state_run_contract`

- `python -m unittest -v test_calendar_2026_01_15 test_direction_reference test_g23_explicit_scope test_gate_v5 test_m2_weekly test_migration test_milestone_3c test_milestone_6 test_r12 test_review_followups`

- `python -m unittest -v test_calendar_eligibility test_eq_eligibility test_gate_boundary test_index_availability test_m3_calendar test_milestone1 test_milestone_4 test_milestone_6b test_r13 test_special_index`

- `python -m unittest -v test_calibration test_eq_enforcement test_gate_c test_index_followups test_metric_scope test_milestone1_gaps test_milestone_5 test_milestone_7_contracts test_ref_metadata test_state_engine`

Results: 105 tests (103 passed + two optional real SBIN skips), 58/58,
89/89, 91/91. Optional two SBIN checks separately passed using
`VSA_DB="../g2baseline/sbin_regression_scratch.sqlite" python -m unittest -v test_metrics_v2.RealDataRegression`.
Root 343/343 accounted for (335 baseline + eight new).
Isolated suite: 29/29 using `PYTHONPATH=. python -m unittest discover -s isolated_story_path -p 'test_*.py' -v`.
Diagnostic: `python gate2_layer1_trace.py --output g23_trace.json`
completed; original source checksum unchanged, both explicit scopes
reported, real DIACABS replay empty. DIACABS fixture hash remains
`8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba`;
SBIN scratch hash remains
`12e5e1d51e85f2712d48d43b00954afeb38bb92df8cba4fa2ce7f152dce4877f`.
No live database or main branch work. G2.3 candidate ready for review;
G2.4 availability remains next, not started.

## G2.4 implementation checkpoint — 19 December 2026

Starting checkpoint: `9bf514075dd5a3906c66a2de0b70d41e47b3fb82`.
The actual Gate 1 struct contains exactly 19 fields (listed in the
G2.4 definition above), with no EQ/ALL field. The nested gate-entry
`scope` distinguishes decision categories; the original reader's
top-level story scope remains EQ. Owner decision implemented: no new
availability fields, no scope override. The canonical story entry is
`metrics_v2.story_layer1(db_path, symbol, trade_date)` and uses
`compute_equity`. The standalone metric entry and all existing metric
functions remain unchanged (AST comparison found no existing function
body changes). This preserves pre-existing metric-only callers.

The canonical code ports the Gate 1 availability construction, reading
the already computed EQ weekly metrics. The Weekly publication gate
`gate_story_weekly` lives alongside Daily eligibility in root milestone1.
The initial full-suite run exposed a static metric-note catalogue check:
publication-only gate reasons were being scanned as metric notes when
the Weekly helper lived in metrics_v2. Keeping eligibility helpers
together in milestone1 resolves this distinction without changing
the catalogue, any existing test, reason strings, or reader output.
The root milestone1 Daily gate's existing raw quality path is unchanged;
its shared implementation now offers a separate fixed EQ-story entry
`gate_story_daily`, matching the isolated Gate 1 segment eligibility
and reason wording. The existing delivery_visible and shared integrity
checks are reused without modification. The isolated reference, reader,
state engine, app, calibration, schema, and G2.2/G2.3 rules are not
changed. Canonical story input uses root milestone1 with the ordinary
working-copy schema; the isolated reference is loaded separately in
the tests, avoiding module-name collisions.

### Exact provider and unchanged-reader parity

`test_g24_availability_parity.py` loads the original isolated
milestone1 and pilot_story_reader source files under independent module
names. The original reader function is executed twice, selecting only
the provider module (Gate 1 vs canonical metrics_v2); both runs use the
same unmodified Gate 1 State Engine replay on the same working DB.
No adapter transforms the fields, no reader edits, no metric or replay
mock in the real-data parity cases. The test compares the entire
serialized layer1 payload and entire serialized reader result (types,
all 19 fields, ordered gates/reasons, decisions, text and metadata),
and explicitly compares where/open_question/watch. This is not
the full G2.8 app integration or G2.9 acceptance.

SHA-256 of the identical serialized A/B reader outputs
(UTF-8 JSON, sort_keys=True, ensure_ascii=False, allow_nan=False):

| Decisive case | View | A/B status | Identical reader SHA-256 |
|---|---|---|---|
| 2026-11-16 | daily | DESCRIPTIVE_ONLY | `3fb55510134e76858bb99d855370553a12a3126c3e4e0f4fae78679422f09627` |
| 2026-12-02 | daily | DESCRIPTIVE_ONLY | `7ddca9d6b43a77cdd457252e94c9b8c2fdbea81156dafb3a419cf55c30624c98` |
| 2026-12-03 | daily | AVAILABLE | `1af60cafca1fb6ba75cab615d065b0f8816f86a9f777d386a7ef1db1655b05bd` |
| 2026-11-08 | daily | DESCRIPTIVE_ONLY | `9bbff2e7d55bb2f9d66ad6e35a889921edb9f3972615fc1ace684741ef674261` |
| 2026-11-08 | weekly | UNAVAILABLE | `3a6d4af7d8691457effd5b262a4a5c0337edbd4f0563e0dc5f38474fb96d3c91` |
| 2026-11-16 | weekly | DESCRIPTIVE_ONLY | `c2b778c2a7dfcd026a7697ae9104447382a634e6fbc74a8bc9706dac36d3afeb` |
| 2026-12-02 | weekly | DESCRIPTIVE_ONLY | `865f71a13169210c960fe7693432853431132023e1a0593efb27169af0b4fe4c` |
| 2026-12-03 | weekly | DESCRIPTIVE_ONLY | `1b42f80a3b2b6a4dc2c91c8483ce41dc44907992e00abf74761ca05c8111102f` |

All five decisive cases and three additional Weekly views match exactly.
16 Nov: 8/20; 58.83% individual Delivery displayed; no ratios.
2 Dec: 19/20; 33.12% individual Delivery displayed; no ratios.
3 Dec: 20/20; both price/volume and Delivery baseline reliable;
reader shows Range 0.76×, Volume 0.85× and 56.72% individual Delivery.
8 Nov Muhurat: baseline unavailable; reader descriptive only.
Week ending 8 Nov: incomplete, reader unavailable. All Weekly
comparisons remain withheld. No historical knowledge-time claim.

Additional exact parity: paused 4 Aug and missing 4 Dec (both views);
synthetic measured and baseline Delivery integrity denials preserve
valid price ratios and withhold affected Delivery. Canonical reason
negative control supplies a new withholding reason despite valid
numeric ratios; unchanged reader emits that reason and no ratio.
No scope override accepted; fixture copy checksum unchanged after
reader evaluation. Six focused test methods passed.

### G2.9 register — additional open items (not G2.4 blockers)

| Item | Evidence now | G2.9 disposition |
|---|---|---|
| Frozen Calibration v1 research population | Inspected active calibration.py summarise/main: JSON identifies protocol v1, event-conditioned estimand and predictive_claims_supported=false, but does not explicitly label ALL research population as not EQ-comparable. No other active publication caller found in current root/isolated code. | Add/verify explicit research-population, not EQ-comparable wording wherever published; do not change frozen calculation, thresholds or v1 protocol. Open. |
| Isolated forward-session helper | Previously documented unsupported history/day_required keywords in isolated state_engine.py; unexercised by reader replay. | Fix with a targeted forward-helper regression during consolidation if reachable, else explicit retained limitation. Open; no change now. |
| Lifecycle coverage | G2.3 before/after DIACABS 0→0, synthetic 6 July candidate / 8 July interruption identical full event payloads. Pilot contains DIACABS only. G2.4 state engine and metric calculations unchanged. | Real multi-symbol interruption behaviour remains unverified; keep actual event changes in G2.9 before/after register. Open. |


### Final verification after eligibility-helper placement

All six focused parity tests plus both existing NoteCatalogue tests
passed (8/8). All root test modules were run in four groups (sorted
module names, round-robin partition), with results 96/96, 101/103
(two environment-optional SBIN skips), 88/88, 62/62. Both skipped
SBIN real-data regressions passed separately using
`VSA_DB="../g2baseline/sbin_regression_scratch.sqlite" python -m unittest -v test_metrics_v2.RealDataRegression`.
This accounts for all 349 root tests, including all 343 G2.3 tests
and six new G2.4 tests. The isolated suite passed 29/29 using
`PYTHONPATH=. python -m unittest discover -s isolated_story_path -p 'test_*.py' -v`.
No test exclusions or existing test changes. No failure remains.
Focused parity is reproducible with
`python -m unittest -v test_g24_availability_parity` from repository root
with the retained DIACABS pilot at the test's declared path.
Fixture SHA-256 before and after is
`8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba`;
SBIN scratch SHA-256 is unchanged:
`12e5e1d51e85f2712d48d43b00954afeb38bb92df8cba4fa2ce7f152dce4877f`.
G2.4 implementation candidate is ready for review, not final G2.9
acceptance. No entry-point retirement or application integration yet.
No live DB changes, migration, main-branch changes, RAG or AI expansion.

## G2.5 implementation checkpoint — 19 December 2026

Starting commit `e011796ba21b2c02cbf126b6419eecfd14af6237`.
Owner authorised G2.5 and required the remaining G2.3 fail-closed
interruption metadata prerequisite. Isolated review branch only;
no production switch, real DB write, migration or main-branch change.

### Prerequisite and single-source check

The old `metrics_v2._segment_start()` returned None on OperationalError.
This confused absent/malformed interruption metadata with a valid empty
interruption table. It now verifies the columns required by interruption
segment/eligibility queries and raises a named RuntimeError on SQL
failure. A valid empty table still means no recorded interruption.
A known resumption still bounds the EQ segment. Explicit ALL research
does not require or use interruption metadata. Direct compute_equity,
explicit EQ compute_layer1, and EQ State Engine replay all reject both
missing and truncated metadata. No state rules changed. The common
synthetic EQ fixture in test_metrics_v2.py now declares the empty
interruption table as part of its known EQ history; no existing test
assertion, expected outcome, or selection was weakened.

Canonical Weekly publication reasons originate exclusively in
`milestone1.gate_story_weekly()`. The G2.4 `story_layer1()` calls it
and exposes its verdict/reasons in availability. The metrics engine
still emits numerical metric notes and week_ratio_basis (e.g. calendar
unverified, insufficient comparable weeks, normalization); those are
metric facts, not a second publication gate. The G2.5 publication
projection reads the existing availability flags, does not create another
gate reason, and has no independent threshold or baseline computation.
The frozen isolated Gate 1 gate remains separately present for reference
parity only, not in the application forwarding path.

### Consumer/shape audit and changes

Before: app.compute(symbol, day) returned a flat dict of Daily facts and
wk_* fields (54 keys on all five decisive cases). It read raw bars itself,
computed ratios, called previous_sessions_text and weekly_facts.
Consumers: get_report (daily_table and PROMPT_KEYS via build_prompt);
make_week_conclusion (wk_* prompt plus wk_daily_summary); weekly route
(wk_* LABELS/fmt, completion status and prior-week count); metrics.py
compare_with_app diagnostic; gate2_layer1_trace.py AST diagnostic.
The HTML templates receive formatted facts, table, and report text,
not a different metric engine payload.

After: app.compute retains signature and the 54-key flat dictionary.
Its sole call is metrics_v2.application_publication_facts(DB,symbol,day),
which projects story_layer1's existing decisions and canonical numeric
values. The forwarder only renames/reorganises fields or returns explicit
unavailability for absent fields. No arithmetic, threshold, branch,
SQL, cache, fallback number, or report-helper call. An AST assertion
checks those properties. Canonical publication uses Daily baseline,
Delivery observation and Delivery baseline independently, masks all
Weekly comparisons on gate denial, and masks incomplete Weekly candle
values. WTD descriptive values survive where candle availability allows.
Weekly result is not labelled a prior-week result when the actual
engine anchor is first_session_prev_close. Prior-return/close/gap and
retention use canonical availability, never exchange fallback values.
The 19-field Gate 1 availability payload and reader are unchanged.

| Legacy shape field | Canonical source / handling |
|---|---|
| date, special_session, OHLC, prev_close | canonical Daily / availability; prev_close is verified return reference |
| result_pct, gap_pct, close_loc_pct | close_to_close_pct, gap_pct, close_location_pct (own availability) |
| spread_ratio, volume_ratio, sessions_in_baseline | canonical values, Daily publication gate; count itself retained |
| delivery_pct | validated single-session observation from story_layer1 (source percentage) |
| delivery_qty_ratio, delivery_pct_median_20 | canonical dly_qty_ratio, dly_pct_median_20, independently gated |
| recent_high, recent_low | rolling_20_high/low when Daily baseline reliable |
| wk_start, wk_status, wk_sessions, wk_baseline_weeks_used | canonical week_start/status, week or WTD count, prior_weeks_used |
| wk_high, wk_low, wk_close, wk_close_loc_pct, wk_delivery_pct | available canonical completed or WTD candle values |
| wk_result_pct, wk_range_ratio, wk_volume_ratio, wk_delivery_qty_ratio, wk_delivery_pct_median_20 | comparison-gated canonical values; result also requires prior-week anchor |
| wk_prev_close, wk_prior_week_start/high/low/close, wk_high_vs_prior_week, wk_low_vs_prior_week | comparison-gated canonical prior-week reference |
| recent_high_date, recent_low_date, prev_session_low, wk_title, wk_asof, wk_open, wk_gap_pct, wk_open_to_close_pct, wk_recent_high_20w, wk_recent_low_20w | No equivalent canonical publication field; None, not invented |
| effort_result, previous_sessions, wk_effort_result, wk_previous_weeks, wk_daily_summary | No equivalent canonical publication field; Unavailable, not legacy helper calls |

The last two rows are deliberate temporary field-value gaps rather than
deleted keys. They affect the legacy report prompts (including title
and historical summaries) and Weekly displayed facts. Resolve the
applicable canonical fields/formatting with G2.6; do not restore duplicate
helper arithmetic. G2.5 is not permission to generate accepted production
Market Stories. Legacy cached reports can still exist; their publication
handling is outside G2.5/G2.8 integration. No report was generated or
LLM called. The Daily table now accepts a withheld return (None),
and Daily/Weekly page count messages tolerate unavailable counts and no
longer claim a short-baseline ratio is used. No template markup change.
All four G2.6 named helper bodies, additional legacy helpers, metrics.py,
state_engine.py, milestone1.py, isolated reference and reader unchanged.

### Observed before/after register — G2.5 evidence

Re-executed G2.4's committed app.compute and its actual transitive helpers
via AST on the same retained DIACABS copy and the same labelled synthetic
control construction as the original diagnostic. Compared G2.5's actual
function body. Raw values retained below (rounded only for this record).

| Register row | Before (G2.4 app) | After (G2.5 app) | Policy / evidence |
|---|---|---|---|
| 1. 16 Nov Daily prior sessions (real) | 9 | 8; ratios unavailable; individual Delivery 58.83% | EQ restart Nov 3, test_five_real_cases_and_canonical_value_mapping |
| 2. 2 Dec Daily ratios (real) | 20; spread 0.548223, volume 1.195860, DQ 0.718298 | 19; all three None; individual Delivery 33.12% | EQ restart, same test |
| 3. 8 Nov measured Muhurat (real + synthetic full history) | Real 5 prior, no ratios; synthetic 20 and all three 1.0 | Both explicitly special, ordinary count None and all three None, synthetic single Delivery 50% | Normal-session-only ratios, test_synthetic_full_baselines_muhurat_wtd_and_complete_week |
| 4. 9 Nov close reference (real) | app 371.35 (file prev close); 0.0807863% | same canonical immediate trading close and return (8 Nov); legacy metrics.py retirement is G2.7 | Verified immediate trading session reference, direct before/after; G2.3 baseline test |
| 5. Week ending 8 Nov (real) | complete; high 398.5; return +5.90%; later 3 Dec prior weeks 4 | incomplete_data; high and comparison unavailable; 3 Dec prior weeks 3 | Eq interruption, incomplete resumption week excluded, test_five_real_cases_and_canonical_value_mapping |
| 6. WTD range/volume (synthetic full history 3 Dec) | range 1.0, volume 0.842105, DQ 0.842105 | all None, 20 prior weeks; descriptive candle retained | Gate 1 comparisons withheld until complete, test_synthetic_full_baselines_muhurat_wtd_and_complete_week |
| 7. Weekly volume normalization (synthetic complete 4 Dec) | 1.052632 | 1.0 | v2 per-session normalization; same test |
| 8. Delivery coverage 15/20 (synthetic 3 Dec) | DQ 1.0 | DQ None; volume unchanged; single Delivery 50% | 16/20 and integrity policy; same test |
| 9. Measured Delivery mismatch (controlled DIACABS 3 Dec source 80%) | qty ratio 0.895038 and inferred percentage 56.7234% still displayed | both None, spread and volume unchanged | G2.2/Gate 1 withholding; executed before/after and G2.2 tests |
| 10. 16 Nov single Delivery (real) | app recomputed 58.82839%; legacy metrics.py suppresses | 58.83% verified source; rolling DQ unavailable | Independent observation; same real-case test; metrics.py remains G2.7 |

Additional intended differences: on real 8 Nov previous close/return
are withheld (legacy used 370.65 and +0.188857%). 16 Nov, 2 Dec and 3 Dec
WTD comparison returns/levels previously displayed even when baseline
was short; now withheld (3 Dec +0.289296%, prior low 345.85 -> None).
Real 3 Dec Daily spread 0.760901, volume 0.848906, DQ 0.895038 remain
available. Verified source Delivery is 56.72% instead of the more precise
legacy recomputed percentage; the engine has verified their consistency.
This is existing Gate 1 display policy. The field availability gaps and
three consumer formatting changes above are recorded for G2.6/G2.9.
The 9 Nov reference row does not retire legacy metrics.py or prove
its eventual corrected behaviour. No changes to lifecycle rules;
known metadata absence now fails explicitly rather than weakening scope.
No real multi-symbol lifecycle test claim.

### Verification and remaining limits

Eight new tests in test_g25_forwarder.py passed. Root suite executed
all 357 test identities (349 from G2.4 + 8), groups 67/67, 94/94,
131/133 (two optional real SBIN skips), 63/63. The two skipped cases
both passed separately with the retained SBIN scratch copy using
`VSA_DB="../g2baseline/sbin_regression_scratch.sqlite" python -m unittest -v test_metrics_v2.RealDataRegression`.
Isolated suite 29/29 using
`PYTHONPATH=. python -m unittest discover -s isolated_story_path -p 'test_*.py' -v`.
Total 386/386 accounted for; no old test identity missing.
Focused command: `python -m unittest -v test_g25_forwarder`.
Full root discovery was partitioned round-robin across four processes
by sorted test module names. The app function bodies and formatting
consumers were executed exactly from AST (same technique as G2 diagnostic)
because Flask is not installed in this execution environment.
No Flask server/browser, live report generation, cache invalidation,
full G2.8 story parity or historical knowledge-time proof is claimed.
Source-reconciled DIACABS SHA-256 unchanged:
`8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba`.
SBIN scratch SHA-256 unchanged:
`12e5e1d51e85f2712d48d43b00954afeb38bb92df8cba4fa2ce7f152dce4877f`.
Caller audit: all three app calls and metrics.py compare_with_app call
the sole forwarder; AST trace resolves that same definition. No consumer
bypasses it into the retired compute body. The separately existing
metrics.py and report helpers are intentionally still present until
G2.6/G2.7, not claimed retired. G2.5 ready for review; G2.6 not started.

The current diagnostic also completed using `python gate2_layer1_trace.py --output g25_trace.json` on the working copy. Source checksum before/after matched; DIACABS event replay remained empty. The historical pre-consolidation diagnostic remains pinned to its earlier checkpoint; the new trace is not an overwrite.

### Approved credential-configuration prerequisite before commit

The first attempt to commit G2.5 was blocked because app.py contained
pre-existing hard-coded provider credentials. Owner approved replacing
the literals with environment-variable lookups. Inspection identified
two providers, Gemini and Groq; both assignments now read
`GEMINI_API_KEY` and `GROQ_API_KEY` respectively at call time, with no
literal fallback. Missing/blank values raise the existing no-key error
before network access. No other provider/request logic changed.
Both previous literal values were checked locally and are absent
from all five proposed commit files; no credentials were sent to a
provider. Removing literals from the new tree does not revoke existing
credentials or erase past repository history. Owner must revoke/rotate
any genuine exposed credentials and configure replacement values outside
the repository before live cloud narrative generation. No credential
value or real request was used in tests. Existing provider error
handling and live API behaviour were not audited in this milestone.

Two additional tests (CredentialConfiguration) execute the actual
provider bodies with a fake transport: missing/blank configuration
makes no POST, and call-time environment configuration is used for
each provider. Focused G2.5 suite 10/10. After the approved security
change, the full root suite again ran with all 359 test identities
(357 previously verified plus two, no baseline identities missing).
Root groups: 67/67, 94/94, 131/133 (two optional SBIN skips), 65/65.
Both optional SBIN cases passed separately on the same retained scratch
copy; isolated suite 29/29. Total 388/388 accounted for. No Flask
server or live provider call. G2.6 and production migration remain
outside scope.

## G2.6 implementation checkpoint — 19 December 2026

Starting commit `142c14963efcbbaafbaee3801dbcc712cfccc5d4`. Owner
approved G2.6 following the scope clarifications below. This remains an
isolated review candidate with an explicit **no-production-publish hold**
through G2.8/G2.9. No main branch changes, reports on the real DB,
deployments, migrations, RAG, or lifecycle-rule changes.

### G2.5 clarifications (owner review)

* Credential configuration was two existing key literals changed to
  environment lookups (Gemini and Groq), to satisfy a GitHub security
  rejection of the original G2.5 upload. It was not an analytical
  prerequisite, and no test of the forwarder required it. It should
  have been a separate approved security prerequisite commit, not
  bundled with analytical changes. Retain the published review-branch
  history; no history rewrite performed. Report 386 analytical/
  existing regression tests (378 baseline + 8 new G2.5 tests), plus
  two separately classified security configuration tests = 388 total
  execution tests. The two are not evidence of analytical correctness.
* G2.5's 15 restored-key/withheld-value placeholders were a deliberately
  degraded intermediate application state, not an accepted feature loss.
  No production publication from that state. All 15 values must have
  a canonical path in G2.6 and be populated when supported, not forced
  available on a data-deficient or interrupted window.
* _segment_start() strict metadata checking was the agreed forwarder
  fail-closed prerequisite; direct EQ callers and replay needed it,
  not a new lifecycle rule. It does NOT close the separate isolated
  forward-session helper keyword-signature defect, which remains in
  the previously recorded G2.9 register.
* Flask 3.1.3 and the additional missing import requests 2.34.2 were
  installed into the execution environment. App imports, seven routes
  registered. HTTP acceptance remains required in G2.8, not redefined.
  The new smoke test uses Flask's real test client on a fresh DB copy
  and a mocked narrative boundary, exercises Daily GET, WTD Weekly GET,
  completed Weekly POST and readback. No actual provider or browser
  visual verification; no full five-case G2.8 evidence parity claim.

### Field decisions and one source

The four helpers now take explicit (symbol, effective cutoff) rather
than accepting arbitrary preprocessed DataFrames; the caller audit
found no surviving external application consumers of their old
signatures. The application compute signature and its 54-key flat
shape are unchanged. All internal report consumers continue through
compute. weekly_facts filters the same canonical projection through
compute (no second computation); week_table projects the canonical
table with legacy column aliases, plus eligibility/status/audit data.
This is an inspection table, not permission to publish an incomplete
candle. Canonical _weekly_table is extracted from _weekly_metrics,
with original aggregation and eligibility logic; _weekly_status
extracts the original calendar-completion rule and is shared. No
existing numerical ratio normalization or coverage rule changed.

Daily historical contexts call the same gated _publication_at for
each selected normal session at its own effective cutoff, not the
current denominator or a future row; previous weeks likewise use each
completed eligible week's last stored observation including recognized
special sessions as the cutoff. Selection remains within the current
EQ segment. Summary text lists up to three earlier normal sessions
(newest first, legacy order) or the observed normal sessions of the
current week (chronological); prior eligible weeks latest first.
No new state replay, no synthetic fill for absent sessions. Canonical
effort/result classification retains the original label boundaries
and now requires both approved operands. The old companion helpers
effort_label, result_label, week_status and previous_weeks_text also
delegate rather than retaining a second decision/calculation. Formatting
only in the canonical report context. G2.6d is individually tested,
not a general historical replay infrastructure.

| Deferred field(s) | Canonical restoration and eligibility |
|---|---|
| recent_high_date, recent_low_date | Same existing eligible 20-session baseline extrema, earliest matching date; Daily gate |
| prev_session_low | Valid previous-normal low from existing reference selection; no stale reference fallback, valid return reference required |
| effort_result | Original effort/result label boundaries, canonical Daily volume ratio and return, both available |
| previous_sessions | Each of up to 3 prior normal sessions independently gated at own date |
| wk_title, wk_asof | First/last normal candle dates and session count; WTD heading explicitly WTD; incomplete candle unavailable |
| wk_open | First normal session open of canonical candle |
| wk_gap_pct | Open relative to verified preceding week close; requires Weekly comparison and true prior-week anchor |
| wk_open_to_close_pct | Within available candle, descriptive (not a prior-week comparison) |
| wk_recent_high_20w, wk_recent_low_20w | Same canonical prior_all comparable-week baseline, enough and unbroken; Weekly comparison gate |
| wk_effort_result | Gated normalized weekly volume ratio and valid prior-week return |
| wk_previous_weeks | Up to 3 completed eligible preceding weeks at their own cutoffs |
| wk_daily_summary | Each observed ordinary session of current week evaluated separately at its own cutoff |

All 15 have an available positive-control value on the complete
synthetic 4 Dec 2026 week. Real DIACABS 3 Dec has 11/15 populated,
including actual extremum dates 5 Nov and 1 Dec, previous normal low
342.55, normal effort/decisive result, WTD title 30 Nov–3 Dec (4 sessions),
WTD open 364.80, open-to-close -0.219298%, and the three historical
summaries. Four legitimately withheld: wk_gap_pct,
wk_recent_high_20w, wk_recent_low_20w, wk_effort_result. Those are not
permanent placeholders: the eligible full-history positive case
establishes restoration. Availability flags from Gate 1 are unchanged;
only additive scalar facts and the application evidence projection
are extended. No reader edits.

### Four helper acceptance / before–after register

| G2.6 subgate | Before (pre-G2.5 app helper) | After | Verification |
|---|---|---|---|
| a weekly_facts | Synthetic 4 Dec total-volume ratio 1.052632; WTD 3 Dec range 1.0, volume 0.842105 | Per-session 1.0 on complete week; WTD comparisons None; verified shortened DIACABS 23–27 Nov 4 sessions complete | test_weekly_facts_and_table_share_canonical_week; test_all_15_fields_restore_when_evidence_permits; existing G2.5 synthetic control |
| b week_table | Real resumption 8 Nov 4 ordinary rows called complete, 3 Dec prior weeks 4 | Same observed normal rows, missing 2 Nov identified, incomplete_data / ineligible; 3 Dec prior eligible weeks 3; WTD raw audit candle distinguished from publication | test_weekly_facts_and_table_share_canonical_week |
| c daily_summary_text | 2 Dec included spread 0.55x, volume 1.20x on raw 20; 3 Dec valid 0.76x/0.85x; legacy 15/20 Delivery ratio 1.0 | 2 Dec both unavailable on 19/20; 3 Dec values preserved; 15/20 Delivery quantity comparison withheld, individual observation 50% remains; Muhurat excluded | test_historical_summaries_use_own_cutoffs_and_never_future_bar; test_15_of_20_delivery_and_muhurat_still_withheld |
| d previous_sessions_text | 3 Dec report printed 2 Dec volume 1.20x, prior normal highs/lows; 1 Dec and 30 Nov ratios unavailable | 2 Dec volume explicitly unavailable, same dates and supported OHLC/returns; immutable earlier effective-date payload after 4 Dec bar append on same DB copy | test_historical_summaries_use_own_cutoffs_and_never_future_bar |

These are actual before/after rows from old app AST diagnostic and
new helper execution, supplementing the ten-row G2.9 register
(rows 2/3/5/6/7/8/10); earlier unchanged rows remain for G2.7/G2.9.
The G2.5 positive case on 3 Dec remains same supported price/volume
and Delivery numbers. Test that checked all G2.5 temporary empty
fields was deliberately superseded in-place: it now requires real
restoration of the 11 supported fields and continued withholding of
the four denied fields, with a separate six-test G2.6 module including
the positive 15/15 test. No unrelated assertion or test identity removed.

### Verification

365 root test identities (359 previous + six G2.6), groups 66/66,
65/65, 124/124, 108/110 (two optional SBIN skips); both optional
SBIN checks passed separately with retained scratch DB via
`VSA_DB="../g2baseline/sbin_regression_scratch.sqlite" python -m unittest -v test_metrics_v2.RealDataRegression`.
29/29 isolated suite. Total 394/394 accounted for, including two
separately classified credential-configuration tests (392 analytical/
existing project regression tests). 16 focused G2.5/G2.6 passed.
The source-reconciled DIACABS and SBIN scratch hashes remain
`8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba`
and `12e5e1d51e85f2712d48d43b00954afeb38bb92df8cba4fa2ce7f152dce4877f`.
No production publication, actual provider call or real DB write.
G2.7 remains pending. G2.6 is a review candidate, not final Gate 2
acceptance.

After the full suite, the same six focused helper tests were strengthened
with the real four-session Nov 23 week, a non-zero synthetic Weekly
opening gap/intraday move (1.0%, 0.990099%, respectively), explicit
exclusion of week starting 2 Nov, and direct canonical Weekly context
parity; all six passed again. No implementation changed after the
full suite. Focused command: `python -m unittest -v test_g26_helpers`.


## G2.7 — Legacy metrics retirement (19 December 2026)

Review base: `f77cb672db8e003ba7e935d3152b4915803c88db`.
Only this retirement and its focused verification are in scope; no
G2.8 HTTP parity, G2.9 final acceptance, rule or production release.
The earlier three-path diagnostic is historical pre-consolidation
evidence pinned to `c1738ba2e5c0d30d00e6b4c0199f09422ac6ce6b`.
Its script is labelled historical and refuses current CLI execution.
The original diagnostic was NOT rerun. Targeted old-function calls
below compare the G2.6 legacy module on copies with the unchanged
G2.6 canonical engine; these are not a replacement three-engine trace.

### Preconditions and callers

The recursive Git tree at the review base was inspected. All locally
retained active Python blobs matched that tree byte-for-byte; the five
other non-snapshot Python files (two historical isolated review tests,
two DIACABS V2 reader/verification files, and check_limits.py) were
checked directly at that commit for imports/calls. repo_snapshot/src
is an archived prior review snapshot, not a live root import path;
its historical formulas/tests are retained, not edited or counted as
new application paths. No claim about privately held external scripts.

| G2.6 helper | Current callers in maintained code | Resolution |
|---|---|---|
| weekly_facts(symbol, day) | app.week_status, app.previous_weeks_text; test_g26_helpers.test_weekly_facts_and_table_share_canonical_week | all pass symbol and cutoff |
| week_table(symbol, day) | same G2.6 test | symbol and cutoff |
| daily_summary_text(symbol, day) | test_g26_helpers.test_historical_summaries_use_own_cutoffs_and_never_future_bar | symbol and cutoff |
| previous_sessions_text(symbol, day) | same historical summary test | symbol and cutoff |
| all four | application report consumers | use app.compute canonical projection, no direct DataFrame calls |

No current pre-existing fixture was rewritten during G2.7. G2.6's
previous_sessions_text selects the last three normal dates in the
current EQ segment and calls _publication_at separately at each
date through _historical_daily_lines. No state_engine replay, event
mutation, duplicate lifecycle rules or independently calculated ratios.

DIACABS 3 Dec availability weekly gate reason verbatim:
"week in progress (week to date), not a complete weekly candle;
weekly baseline not established (insufficient complete post-return
weeks)". Canonical week_ratio_basis: "Unavailable: fewer than 20 prior
comparable weeks"; prior_weeks_used=3. Four withheld application
fields are wk_gap_pct, wk_recent_high_20w, wk_recent_low_20w,
wk_effort_result. The existing positive complete synthetic 4 Dec
control restores all four, including nonzero gap and effort/result.
No real-data positive claim: the retained accepted EQ pilot is
DIACABS-only; SBIN scratch has no series column and must not be
reclassified by assumption. Real 20-week publication verification
requires independently admitted EQ history; not an implementation
placeholder or a reason to expand this milestone.

| metrics.py caller/export | Disposition |
|---|---|
| gate2_layer1_trace.py import and M1.compute_layer1 | historical diagnostic only; reproduce at pinned original commit, not current branch |
| metrics.py CLI and compute_layer1(symbol,day,db) | kept as canonical EQ forwarder, full canonical nested payload (additive provenance and WTD names) |
| load_bars(symbol,day,db) | kept as canonical loader with explicit EQ; old frame schema is superseded |
| daily_metrics(df), weekly_metrics(df,holidays) | no maintained external callers; explicit symbol/day/db replacement forwards canonical result section, refuses arbitrary unverified frames |
| _none, _ratio, _direction, _week_start | private, no external callers; direct aliases to canonical helpers, including canonical JSON-safe numeric semantics |
| _prior_normal | private retired selector; explicit error; canonical clean baseline selection lives in metrics_v2, no equivalent independent selector |
| compare_with_app and old CLI --compare | retired independent-engine diagnostic; function explicitly rejects; CLI uses canonical metric display and optional --db; pinned trace retains old comparison |
| weekly_metrics_update.py | discovered obsolete executable paste-in patch with duplicate Weekly and entry formulas; no active callers; converted to re-export of adapter functions, historical source preserved in Git |
| state_engine.py and isolated_story_path/state_engine.py | import metrics_v2 directly, unchanged |
| application, calibration, tests, prior pilot/isolated readers | no active imports of legacy metrics.py except the historical trace; no direct legacy arithmetic or disagreement tests in the G2.6 baseline |

Existing public compute signature remains. The helper API change is
intentional, because an arbitrary legacy preprocessed frame cannot
prove EQ scope, interruption metadata or calendar/Delivery eligibility.
External consumers of those old methods must supply symbol and cutoff.
The adapter emits deterministic engine evidence, not a publication
approval: WTD fields remain explicitly named and all story/report
callers continue to use the canonical availability gate. No new
rule, threshold, arithmetic, formula or fallback is in the adapter.

### Before/after findings (G2.9 register supplement)

| Register / evidence | Old legacy metrics.py | Canonical forwarder |
|---|---|---|
| 1 and 10: real 16 Nov | 9 prior; single DQ percentage suppressed | 8 prior; ratios None; raw computed 58.8283899681% (publication uses verified source 58.83%) |
| 2: real 2 Dec | 20 prior; spread .5482233503, vol 1.1958604397, DQ .7182984809; median 53.37249, z-score -4.156803; rolling high 398.5, low 316.5 and breakout flags False | 19 prior; ALL rolling-dependent fields including structural flags and z-score None; positive 3 Dec retains .7609013755/.8489062102/.8950384537 |
| 3: real 8 Nov | derived return +.188857%, gap +.903818%, location 44.5833%, prior count 5 | measured special session; derived values None; descriptive observation retained |
| 4: real 9 Nov | previous-normal anchor 370.65; return +.2697963%, gap +1.9020639% | immediate trading reference 371.35 (8 Nov), return +.0807863%, gap +1.7099771%; previous-normal context remains separate |
| 5: real 8 Nov / 3 Dec | incomplete resumption week called complete; high 398.5, prior weeks subsequently 4 | incomplete_data, high withheld; 3 prior comparable weeks on 3 Dec |
| 6: WTD, controlled 3 Dec | week_volume_ratio 1.0, week_dly_qty_ratio 1.0 in completed-week keys | week_* ratios None; raw wtd_volume_ratio 1.0 clearly separate, wtd_dly_qty_ratio None (11 Sep integrity quarantine); publication gate rejects WTD comparison |
| 7: complete synthetic 4 Dec | week_volume_ratio and week_dly_qty_ratio 1.0526316 (week totals) | normalized volume 1.0, range 1.0; DQ None because 11 Sep falls in baseline |
| 8: controlled 15/20 DQ | ratio 1.0, median 50% | both None; price-volume ratio 1.0 unaffected |
| 9: controlled measured mismatch and BE row | legacy could use mismatched DQ or non-EQ observations | canonical DQ percent/ratio/zscore withheld; BE insertion has no effect on EQ result, volume unaffected by Delivery defect |

Fresh detail beyond the earlier trace: legacy 2 Dec's structural flags
and z-score appeared as valid values on an ineligible old window;
now explicitly unavailable, as tested. The synthetic Weekly Delivery
ratio difference is independently explained by the existing date-based
11 Sep quarantine, not a new calculation change. The old private
selector ignored clean flags; it is retired, not retained alongside
canonical selection. Primitive helper spot checks for finite values,
zero denominator, direction and Monday grouping matched; aliases
inherit canonical type normalization (including Python int/bool and
NaN handling) instead of the legacy float coercion. All original
Daily/Weekly fields on the five real inspected dates exist in the
canonical payload; WTD descriptive values have distinct canonical keys.
No silent replacement with new formulas.

### Regression evidence and test disposition

No existing test identity removed, moved, weakened, or skipped anew.
No direct legacy arithmetic/disagreement test in the active G2.6
suite to convert; its existing metrics_v2 arithmetic tests retained.
Historical snapshot tests and G2.1 diagnostic record remain preserved.
Six new tests in test_g27_metrics_forwarder (exact canonical
delegation, real baseline boundaries and structural withholding,
special/reference/week status, delivery/non-EQ isolation, complete
and WTD controls/coverage, AST and explicit retired API checks).
Canonical metrics_v2.py, state_engine.py, app.py, milestone1.py
and all existing test files byte-identical to review base.

Re-executed the G2.6 regression baseline (not final G2.9 acceptance):
370 root test identities (365 baseline + five new initially),
groups 109/111 (two optional SBIN skips), 63/63, 95/95, 101/101;
the two SBIN tests separately passed against the retained scratch
DB, and 29/29 isolated tests passed. No baseline root or isolated
test identity missing. A sixth additional focused test added after
the grouped run passed along with all five others in a final
`python -m unittest -v test_g27_metrics_forwarder` run. Thus
400/400 distinct tests accounted for (398 analytical/existing
project regressions + 2 credential configuration tests).
CLI smoke on separate DIACABS copy: 20 prior, volume
0.8489062101977684. Source hashes unchanged:
DIACABS 8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba;
SBIN 12e5e1d51e85f2712d48d43b00954afeb38bb92df8cba4fa2ce7f152dce4877f.

G2.9 register remains open: Calibration v1 research population not
EQ-comparable, isolated forward-session helper unsupported keyword
signature, real multi-symbol lifecycle unverified. Neither research
protocol nor isolated helper was touched. Gate 3 deferred. No
production story, main branch, real DB or external AI call.
G2.7 awaits review; G2.8 and G2.9 explicitly not started.

## G2.8 — HTTP structural acceptance attempt (19 December 2026)

**NOT PASSED; Gate 2 remains open.** Review base
`2390ce550e10b4f851df6b278f3707af2bd37ef3`. No application wiring,
metric, lifecycle or frozen Gate 1 reader changes were made in this
verification attempt. No production story, live provider, real DB,
historical knowledge-time, Gate 3 or G2.9 acceptance claim.

### G2.7 clarification / additional G2.9 register

| Item | Verified disposition |
|---|---|
| Retired private selectors | Both remain present and raise NotImplementedError: _prior_normal: "Use canonical Layer 1 with symbol and cutoff"; compare_with_app: "Historical comparison: see GATE_2_LAYER1_TRACE.md". No silent None. |
| Private alias coverage | _none, _ratio, _direction, _week_start are assignments to the canonical function objects, not wrappers. test_no_legacy_calculations_or_unverified_frame checks object identity for all four and walks the entire AST of both adapter files. The AST rejects BinOp/loops/conditional expressions/comprehensions; it is not a blanket proof against arbitrary future thresholds. The identity checks rule out partial helper reimplementations. |
| Legacy arithmetic test history | No direct legacy arithmetic test found in the maintained G2.6 suite: none moved or removed by G2.7. That is a coverage gap in the pre-retirement active baseline, not evidence about every historic branch. Canonical arithmetic coverage lives in metrics_v2 tests. |
| External signature exposure | No known external callers of metrics.py outside the repository. Unknown notebooks may break. Operator: replace daily_metrics(df)/weekly_metrics(df, holidays) by metrics.daily_metrics(symbol, cutoff, db)/metrics.weekly_metrics(symbol, cutoff, db), or use metrics_v2.compute_equity with explicit symbol, cutoff and DB and select the section. Do not relabel arbitrary frames EQ. |
| 2 Dec old structural fields | Row 2 additionally includes invalid Delivery z-score -4.156803, rolling high 398.5, low 316.5 and breakout/closing flags; all now withheld at 19/20. |
| Hidden patch | Obsolete fourth duplicate weekly_metrics_update.py now re-exports canonical adapter. Original G2.1 traced active paths, not every archived or unused source file. |
| Sixth focused test | Added after G2.7 grouped run, then all six passed; included in this G2.8 full baseline run. |

Calibration v1 research population, isolated forward-session helper
signature, real multi-symbol lifecycle and real 20-week EQ positive
Weekly publication remain open for G2.9. No register item is accepted
or silently resolved by this audit.

### Method and full regression baseline

Run from review branch root:
`python gate2_g28_http_parity.py --output /tmp/g28_http_parity_evidence.json`.
Expected exit **1** at this checkpoint; the diagnostic is a separate
acceptance command, not a passing unittest. A missing field is not
treated as None or an empty list. The compact committed evidence
`G2_8_HTTP_PARITY_EVIDENCE.json` records selected comparisons, full
upstream payload digests and gate reasons. Full JSON is regenerated by
the command and includes both captured provider input and actual
render context. No synthetic equivalence constructed with the app
projection helper. Only the model transport is mocked; actual Flask
test client, handlers, compute, prompt builder and templates execute.
The frozen isolated reader uses its original provider and replay
under separate module names. Each real request gets a disposable
copy of the retained DIACABS pilot. Weekly GET and generation POST
(with real redirect) are tested. No provider on the denied cases.
HTTP 200s prove route execution, not story parity. This is in-process,
not a live server/HTTP-network serialization or middleware test.

Regressions: 371 root test identities, groups 109/111 (two optional
SBIN skips), 64/64, 95/95, 101/101. Both optional SBIN tests passed
separately with VSA_DB pointing to retained scratch. 29/29 isolated.
All 400/400 baseline identities accounted for (398 analytical/existing
regressions + 2 credential tests), zero missing, zero new skips, no
tests weakened. Commands: python -m unittest -v on four groups of
root test modules; python -m unittest discover -s isolated_story_path
-p 'test_*.py' -v with PYTHONPATH=.; python -m unittest -v
test_metrics_v2.RealDataRegression with VSA_DB. Both retained source
hashes unchanged from G2.7. Actual HTTP acceptance is independently FAIL.

### Results

| DIACABS case | Isolated vs traced canonical upstream (full availability, metrics, daily/weekly gates, Delivery observation) | Shared flattened scalar projection | Actual provider | Full boundary acceptance |
|---|---|---|---|---|
| 16 Nov Daily 8/20 | exact | match | invoked, ratios withheld | FAIL |
| 2 Dec Daily 19/20 | exact | match | invoked, ratios withheld | FAIL |
| 3 Dec Daily 20/20 | exact | match | invoked, eligible ratios present | FAIL |
| 8 Nov Muhurat Daily | exact | match | correctly not invoked | FAIL (full structured decision not exposed) |
| Week ending 8 Nov | exact | match | correctly not invoked, POST refuses | FAIL (full structured decision not exposed) |

All mapped common provider input fields match on the three ordinary
Daily requests; no denied ratio leaked. This is useful progress but
the route's actual narrative input is still the legacy flat facts:
availability and both detailed gate objects/reasons are dropped, no
State Engine replay is called, no lifecycle event references, and
Daily open_to_close_pct is absent. The provider receives the formatted
prompt, not all canonical upstream data. Gate 1 replay returned zero
events in each real case. Absence of the field or a replay call must
not be treated as a verified empty event list. The frozen reader's
brief event projection also omits level, although the replay events
carry it. The app has historical session text, but Gate 1's reader
never exposed an equivalent historical-session reference field;
this cannot be marked equal by substituting the app's own helper
on both sides. Denied routes must retain refusal: no call should be
forced solely to obtain a comparable mock input. Compare their
structured pre-narrative decisions once those are exposed.
Do not equate a missing payload with successful withholding.

### Negative control

3 Dec actual high=364, low=351; original close=364. A +2% close
would exceed the observed high, so change only close by -2% to
356.72 in disposable DB, retain valid OHLC. Both the isolated reader
and HTTP input reflect close, prior-close return (+4.9899048168%
to +2.8901067205%) and close location (100% to 44%). Raw canonical
open-to-close shifts from +3.4972988342% to +1.4273528575%, but
the actual provider input has no such field. Negative control
therefore fails full contract, despite correct shared propagation.
Unchanged prior rows, 20-session count, start/end, Delivery coverage,
rolling highs/lows, spread .7609013755, volume .8489062102, DQ
.8950384537, Delivery median and gap all verified invariant. A
close-only edit should not affect high-low spread or volume ratios.
No change to source hashes.

### Narrow remediation decision required

This is a presentation/consumer-boundary gap, not an arithmetic
or lifecycle-rule defect. Do not change Layer 1 formulas, audit
raw metrics into narrative prompts (including denied numbers),
weaken acceptance to upstream parity, force provider calls on
denied routes, or fabricate a Gate 1 historical reference. A narrowly
scoped G2.8 follow-up needs a structured publication evidence
projection with explicitly gated fields/reasons, real existing
read-only replay event references including levels, and an agreed
reference history contract (Gate 1 had none). Expose the same
pre-narrative evidence on denied routes without generating a
narrative, preserve legacy scalar compatibility, and rerun these
five cases and the negative control. Any positive lifecycle fixture
is controlled mechanism evidence, not Gate 3 real validation.
Await owner approval of that wiring/reference-contract decision.
No G2.9 final acceptance, migration, RAG or production release.

## G2.8 follow-up — structured Flask story evidence (working-copy candidate)

Review base: G2.7 commit 2390ce550e10b4f851df6b278f3707af2bd37ef3.
The failed G2.8 audit immediately above is historical evidence; it was
not overwritten. This follow-up adds an application-side publication
projection from existing gated facts and an EQ-scoped state replay.
The application passes the structure as JSON to the narrative builder,
and includes the same structure in the rendered page even if narrative
creation is denied. It contains availability, Daily/Weekly gate decisions
and reasons, gated scalar metrics (including open-to-close), existing
replay event IDs/dates/statuses/levels, and up to three earlier normal
EQ-session dates. No metric or State Engine rule changed. A replay error
blocks narrative generation. This is read-only replay; actual Flask
report writes in the tests go only to temporary databases.

The frozen Gate 1 reader has no structured history field. The new test
therefore defines a separate reference contract: independently select
up to three previous normal-session dates from its isolated EQ loader,
and independently project its existing replay's complete event rows.
The existing frozen reader is unmodified. This demonstrates parity for
that newly defined contract; it is not a claim that Gate 1 already
published that field. The prompt's previous_sessions dates are checked
against those references. The 54 original app.compute fields remain
unchanged; the old G2.6 smoke test still compares all 54 exactly, plus
the new evidence field separately.

Tests: test_g28_story_evidence asserts full field equality, including
reason strings, for the five agreed cases, actual Flask prompt JSON,
and the HTTP display evidence for denied cases. The 3 Dec negative
control changes close 364 to 356.72 on a disposable copy, keeps OHLC
valid, verifies close, result, location and open-to-close change in
both paths; prior bars and prior-session references, gap, baseline count,
spread, volume and delivery ratios and median remain unchanged. The
complete 23 Nov week exercises actual Weekly provider input while its
baseline remains withheld. Additional tests force a price gate denial,
a replay failure, and a synthetic non-empty CANDIDATE-to-CONFIRMED
lifecycle with level 90. This synthetic case does not validate a real
DIACABS lifecycle. Each change is handled without a live provider.

Limitations still requiring review: (1) existing cached text can have
been generated with older facts while the page now displays current
evidence. This test forces regeneration and does not establish cache
version alignment or prove older cached stories match current evidence;
production publication remains withheld. (2) The app reads facts, gates,
and replay through separate connections without a shared atomic SQLite
snapshot. These tests use static disposable DBs; concurrent ingestion
could produce a mixed observation. No historical knowledge-time claim.
(3) Flask test client is in-process; a live network server was not
exercised. (4) real nonempty DIACABS event and real 20-week Weekly
positive control remain outside this acceptance case. Calendar handling,
true close-only invariance and raw source values retain their existing
qualifications. No RAG, versioned store, migration, or publication.

The two previous G2.9 register limitations (Calibration v1 research
population; isolated forward-session helper unsupported keyword), plus
the earlier G2.7 findings and actual-lifecycle coverage remain open.
Source hashes of DIACABS pilot and SBIN scratch unchanged.

G2.8 focused tests pass on the working copy; final suite counts and
GitHub review publication must be recorded only after verification.

Final working-copy verification: 377 root identities across groups
102/102, 107/109 (2 optional SBIN skips), 94/94, 72/72; the two SBIN
checks passed separately; 29/29 isolated. Thus 406 distinct tests
accounted for, including the 400 baseline and six new G2.8 tests; two
of the total are credential configuration tests. No baseline identity
was removed. The only existing test edit preserves equality of all 54
original facts and separately checks the additional story evidence.
Final grouped suite and focused six tests were rerun after the complete
implementation and test changes. Full five-case HTTP parity and the
close-only control passed on static copies. The working-copy result is
ready for review, not production authorization or final Gate 2 sign-off.

## G2.9 publication-readiness working-copy candidate

Base: f954576fec02485af611f2c4e67c89dfcb98471f. This is a candidate
for review, not final Gate 2 acceptance or production publication.

### Storage finding and boundary

The application bars, interruptions, provenance and reports reside in
one application SQLite DB (app.DB). The isolated knowledge journal uses
its own journal DB. reconstruct(journal, db, effective_date, known_at)
creates a new scratch application DB and hard-links it into a previously
nonexistent target only after reconstruction completes. The app does not
share a transaction with the journal and cannot claim atomic cross-file
live correction. Treat the reconstructed DB as a staged candidate: no
journal-to-live-DB automatic activation is introduced here. A reviewed
cross-file activation/operations decision is required before release.
Receipt timestamps do not recover pre-journal historical arrival times.

### Working-copy implementation

* app.capture_story opens one connection, begins and establishes one read
  snapshot, passes that same connection into canonical metrics, gates,
  historical session selection and State Engine replay, then closes the
  transaction before invoking the provider. Borrowed connection helpers
  use nullcontext and do not commit/close the caller's transaction.
* Reports retain evidence_hash, evidence_schema_version, prompt_version,
  prompt_hash and created. Evidence hash identifies the structured facts
  supplied to the relevant Daily/Weekly prompt; prompt hash covers exact
  formatted user prompt, actual system instruction and prompt version.
  Existing unhashed or incompletely identified rows are unverified.
* Daily and Weekly reads expose CURRENT, STALE, EVIDENCE_NOT_VERIFIED,
  or GENERATION_INPUT_CHANGED. Previous report rows are retained.
  After the provider returns, a fresh read plus insert share one short
  BEGIN IMMEDIATE transaction; changed evidence is explicitly marked.
  CURRENT means current at its most recent snapshot check, not a future
  guarantee against a subsequent write.
* migrate_report_schema(path) must be called explicitly on a reviewed
  copy. Page requests never silently add the new columns; absent schema
  fails closed. Existing report rows remain and their new fields are NULL.
  No operational database migration is authorized by this candidate.
* Baseline start/end are added to the gated structured evidence when
  the prior baseline is reliable, otherwise withheld. G2.8's independent
  comparison is extended to compare the same fields on Gate 1 evidence.
* Series-aware milestone1.ingest_file now commits source run, bar,
  observations, conflicts, series transitions and interruption/alternate
  refresh in the same application-DB transaction. Nested derivations
  borrow the writer's connection. A supplied connection without an active
  transaction is rejected, leaving commit/rollback to its owner.
* The old app.ingest CSV path was disabled: it overwrote stored data and
  did not maintain the related series evidence. Consequently the legacy
  web upload/fetch path cannot ingest files until it is deliberately
  connected to the verified series-aware workflow. This is an intentional
  temporary operational limitation, not a completed ingestion UI.
* No WAL change was made to the operational DB; tests explicitly use WAL
  only on disposable copies. DELETE-mode single-snapshot reads are also
  exercised. User-visible model/provider calls were mocked in all tests.

### Focused acceptance evidence

Tests cover Daily and Weekly cached reports, stale detection, preserving
previous rows, an unhashed legacy report, evidence versus prompt identity,
a historical 2 Dec correction during 3 Dec provider execution, and a
forced replay failure. The provider-time writer succeeds in rollback mode,
confirming the read snapshot is closed before the external call. A
coordinated writer thread updates a historical bar between the first
metrics read and the later availability/replay reads in WAL mode; the
complete captured result equals the pre-write state, while a fresh result
matches the post-write state. A separate synthetic candidate/confirmation
control changes the originating candle between reads and verifies that
lifecycle event references do not mix. A connection counter verifies one
connection for the story snapshot. Ingestion has a paused-writer test
showing the source record and interruption stay invisible until commit,
and injected refresh failure rolls back all relevant application tables.
An unowned borrowed ingestion connection without a transaction is rejected.

Existing adapter AST tests retain their no-arithmetic/no-threshold intent:
the only permitted additional expression is explicit DB connection
selection, verified exactly. Existing G2.8 historical-session test keeps
all prior comparisons and adds the gated baseline boundaries. Fixture-only
report schema preparation is explicit. No actual model, real DB, main
branch or WAL-mode operational change was made.

The previous cached_week_text helper was also retired with an explicit
error because it returned cached prose without a freshness check. The
application's Daily/Weekly readers use snapshot_inputs and report_status
instead. No existing caller in the maintained code used the raw helper.

New report created timestamps are recorded as UTC ISO-8601 with a Z
suffix. Append-only here is the application write contract (new inserts;
existing rows are not updated or deleted), not a claim that privileged
operators cannot alter the SQLite file. Separate code-path calls to
compute_equity or replay with only a database path do not themselves
promise the story-wide snapshot; the application story path passes its
owned connection explicitly. The last status is valid at the snapshot
check time and cannot promise that no future correction will arrive.
CURRENT here reports evidence freshness; it does not mean that the
stored prompt_version matches the presently configured prompt. The
stored prompt_hash and prompt_version provide generation identity, but
a prompt-version refresh policy remains a separate owner decision.

A Weekly request selects a date before entering the snapshot. If a new
bar changes that selected week's latest date before the snapshot is
acquired, snapshot_inputs now fails closed with a reload message instead
of silently presenting the earlier cutoff as the selected week's latest.
A controlled interleaving test covers this case.

Final working-copy regression: 392 root test identities in groups
73/73, 100/100, 137/139 (two optional SBIN tests skipped), 80/80;
the two SBIN tests passed separately; isolated suite 29/29. Thus 421
unique tests accounted for, including all 406 G2.8 identities and 15
new publication-readiness tests; two total are credential tests. Full
suite used the final implementation after the UTC timestamp and Weekly
cutoff guard. A pre-existing ResourceWarning in test_milestone_7_contracts
reports an unclosed source file; that test passed. Source SHA-256 remains
8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba
(DIACABS) and 12e5e1d51e85f2712d48d43b00954afeb38bb92df8cba4fa2ce7f152dce4877f
(SBIN scratch). No operational database touched.

## G2.9 prompt-version policy — working-copy candidate

Base: 80a76f3d7d3836ecbd7607e6d1da52b01a9077c2. Owner approved
independent evidence and instruction-version statuses. This candidate
implements the Daily and Weekly display checks without changing any
Layer 1 formula, State Engine rule, schema, live database, or operating
journal mode. Production publication and final Gate 2 acceptance remain
outside this work.

* New generated rows identify their prompt contracts separately as
  daily-prompt-v1 and weekly-prompt-v1. Their evidence status is calculated
  independently of prompt_version and prompt_hash. A matching evidence hash
  stays CURRENT even if the narrative version is earlier or unknown.
* An explicit view-specific registry identifies the current, approved
  earlier and revoked versions. There are no earlier or revoked entries
  asserted by default; future entries require an approved policy change.
  Unknown identifiers, missing version or missing prompt hash display
  VERSION NOT VERIFIED. In particular, the previously shared legacy label
  story-prompt-v1 is not silently assumed to be a specifically approved
  Daily or Weekly version. Its reports remain evidence-current if the
  evidence verifies and remain available with the version-unverified label.
* A registered earlier version displays EARLIER VERSION independently of
  CURRENT/STALE/GENERATION_INPUT_CHANGED/EVIDENCE_NOT_VERIFIED, and its text
  remains available. A registered revoked version displays REVOKED and its
  text is withheld from Daily and Weekly output and from forbidden-opening
  context; the stored historical row is preserved. Revocation is also
  rechecked after the provider returns, so a report whose version is revoked
  mid-generation is saved for audit but not presented as usable.
* Evidence hash, prompt hash, version, system instruction, keys and formatted
  prompt are frozen before the provider call. New prompt hashes are SHA-256
  of canonical JSON containing the actual system and user prompt strings;
  the version is a separate stored identifier, and model/provider settings
  are not included. Existing story-prompt-v1 hashes were created under the
  former version-containing hash format and are retained unchanged. Prompt
  hashes are audit fingerprints, never compared with reconstructed prompts
  to determine version compatibility.
* Version increments and registration/revocation are manual, reviewed
  source-configuration decisions, not automatic detection of prompt edits.
  This candidate provides no operational prompt-governance UI. A version
  that is not explicitly revoked is not automatically certified against
  unknown historical defects.

Focused HTTP tests cover Daily and Weekly version labels and exact prompt
hashes; current evidence with earlier/unknown/legacy/missing prompt identity;
stale evidence with earlier version; missing evidence with a current or
revoked version; unknown hash values not affecting compatibility; retained
rows after regeneration; no revoked text in display or regeneration context;
active and mid-generation revocation; and frozen generation inputs despite
an intervening configuration change. Regeneration and mutable DB operations
are confined to disposable copies and the provider is mocked. Historic
knowledge-time, journal activation, the disabled legacy web importer,
real DIACABS candidate validation and real 20-week Weekly controls retain
their previously recorded limitations.

Final working-copy verification: 404 root test identities in groups
81/81, 71/71, 130/130 and 120/122 (two optional SBIN tests skipped);
the two SBIN checks passed separately; isolated suite 29/29. Thus 433
unique tests accounted for: the 421-test baseline plus 12 prompt-policy
tests. All prior root and isolated identities remain. The full suite ran
against the final exact-input hashing implementation. A 27-test focused
run also passed. Existing tests emit ResourceWarnings for unclosed test
files but pass. DIACABS and SBIN scratch SHA-256 remain unchanged at
8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba and
12e5e1d51e85f2712d48d43b00954afeb38bb92df8cba4fa2ce7f152dce4877f.
No real database migration, WAL change, live provider or production
publication occurred.

## G2.9 prompt-hash availability correction — working-copy candidate

Base: 68f46b038f5410ef02bf5ef5b9123453393312fe. This section
supersedes the preceding statement that a missing prompt hash makes the
narrative version unverified. The owner-approved contract assigns version
compatibility solely to prompt_version and the explicit Daily/Weekly
current, earlier and revoked registries. A missing/unknown version still
yields VERSION NOT VERIFIED; REVOKED still wins regardless of hash.
Evidence freshness remains independently determined by the evidence hash
and schema. The prompt audit displays HASH RECORDED or HASH NOT RECORDED
separately in Daily and Weekly views. HASH RECORDED means presence only;
it does not verify correctness or authenticity, compare against a newly
built prompt, or establish historical knowledge time.

Before the fix, two targeted tests were run against the prior code and
both failed on the reported missing-hash/version coupling. The old
missing-hash subcase is superseded by stronger independent checks; its
unknown-version and legacy-version assertions remain. New tests cover
current, explicitly earlier and revoked Daily and Weekly versions with
missing hashes, unknown version and missing hash, stale evidence with a
current version and missing hash, preserved old report rows, and a
recorded noncanonical fingerprint that does not alter compatibility.
The view never edits the stored hash. No schema migration, source data,
Layer 1, State Engine, prompt instructions or production configuration
was changed. The old registry remains empty for actual earlier/revoked
versions pending explicit policy decisions. Existing cross-file journal
activation, legacy web ingestion and real-data validation limitations
remain open; this candidate is not Gate 2 final acceptance.

Final working-copy verification: 407 root test identities in groups
81/81, 71/71, 130/130 and 123/125 (two optional SBIN checks skipped);
the two SBIN checks passed separately. Isolated suite 29/29. Thus 436
unique tests are accounted for: the 433-test baseline and three added
independence checks. No prior test identity was removed. The focused
prompt-policy suite passed 15/15. DIACABS and SBIN scratch hashes stayed
8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba and
12e5e1d51e85f2712d48d43b00954afeb38bb92df8cba4fa2ce7f152dce4877f.
No operational database, journal mode, real provider or main branch was
changed. This remains a review candidate, not production sign-off.

## Finding 3 — event retractions and journal scope (review only)

**Superseded decision text:** The replay-authority decision and reconciliation policy below supersede the earlier statement that event authority is undecided. The historical probe remains as evidence.

Review base: 50f1262ef535b6210c0bda217c277230deb8b374. The isolated
knowledge journal is not consulted by the app story path. It reconstructs
separate scratch databases. The current report evidence hash therefore
cannot detect journal-only revision, retraction or knowledge-time changes;
CURRENT is limited to captured application evidence and does not mean
journal-verified or historically point-in-time.

state_engine.persist_event_run records membership differences between
successive active event snapshots: absent keys become retracted, and
changed content with the same key becomes superseded. Existing regression
test_event_absent_from_a_corrected_replay_is_retracted_not_deleted
corrects a bar then calls run(); it supports that particular case, not
an invariant that all retractions are bar-coupled. The standard run()
passes its own replay output to persistence, but persist_event_run is a
callable API accepting a supplied event list with no provenance check
binding it to a replay or to bar changes. Revisions do not establish why
an event disappeared. A rule, calendar or other input change can also
alter replay without an OHLCV correction.

A controlled synthetic scratch-DB probe ran replay for T, persisted its
one candidate, then called persist_event_run with an empty supplied event
list at the same as-of date without changing bars. The active valid view
went from one event to zero and recorded one retracted revision. A fresh
app.capture_story still replayed and included that candidate, and its
report evidence hash was unchanged. This demonstrates a reachable API
inconsistency, not evidence that a real owner retracted an event, that
manually adjudicated retractions are an implemented policy, or that the
normal run() independently adjudicates them. No source or real DB changed.

Decision remains open: either explicitly adopt and enforce replay-only
runs as authoritative with persisted revisions as audit metadata, including
how to handle contradictory stored runs, or define persisted independent
retractions as authoritative and make the story path honour them. Do not
silently assume either. Until resolved, do not claim consistency between
active persisted membership and the current report, or final Gate 2 closure.
Journal integration and journal-state identity remain deferred unless the
owner chooses to pull them into this gate. Simply hashing a disconnected
journal is not evidence that its revisions governed the displayed bars.

Two focused synthetic policy tests use unregistered daily-prompt-v3 /
weekly-prompt-v3 against a current v5 and assert VERSION NOT VERIFIED,
not inferred EARLIER VERSION, while the report and evidence status remain
intact. The added cases are controls; no real prompt version is registered.


## Replay authority and explicit reconciliation — review candidate

Replay is the sole authority for lifecycle events. Persisted runs and revisions are audit records, not independent decisions. The disconnected knowledge journal is not represented in the active story evidence hash; journal integration and cross-file atomicity remain deferred.

A reviewer may explicitly invoke **Resolve with fresh replay** on a conflicting Daily or Weekly story. A review reason, acknowledgement and the specific selected active run are required. A stale or mismatched cutoff, unsupported rules version or stale selected run is rejected. The operation holds a SQLite write transaction, runs fresh EQ replay, appends a new active run and its per-run replay evidence, records the prior run, timestamp, policy `RECONCILED_V1`, reason and acknowledgement, and verifies the resulting selected run before commit. Earlier run, membership, revision and event-log records remain in place, including damaged records. The action does not write the outcome ledger. Normal page reads do not reconcile. The web action shows the stored and freshly replayed event details; a review fingerprint prevents applying an acknowledgement to changed event evidence. The Daily redirect after resolution does not call a narrative provider.

Existing runs are not tagged or migrated by this change. Their legacy/guarded policy classification remains follow-up work. Reconciliation is restricted to the selected active run at the same cutoff; missing or incompatible fundamental audit tables need separate review and are not automatically reconstructed. A real multi-symbol benchmark and lock-contention measurements remain a scale follow-up. No production database migration or production publication is implied. Gate 2 remains a review candidate pending verification and acceptance.


### Durable reconciliation and run policies — review candidate

A damaged source event remains unchanged and is recorded in `state_event_quarantine`. A reconciled run refers to its replay-validated per-run event records; later ordinary replay runs in that recovered lineage likewise reference their own records, so a damaged old key cannot be silently reused. The per-run key consists of the run identifier and event identity/fingerprint; it does not create a second lifecycle authority.

Reconciliation records `RECONCILED_REMOVED`, `RECONCILED_CHANGED` and `RECONCILED_ADDED` differences, with previous/new run IDs, event identity, old/new fingerprint sets, reason, acknowledgement, UTC timestamp and the previous run's internal-integrity classification. The difference record distinguishes the fingerprint computed from observable old content from the fingerprint stored on the old row; an unparseable or missing old record has an unknown observable fingerprint. An unambiguous status-identity change is recorded as changed with both identities; ambiguous identity changes remain separate removal and addition records. These are not ordinary replay retractions. `INTEGRITY_VERIFIED` means the prior membership, stored event contents and recorded hashes were internally consistent; it does not establish source provenance or protection from a privileged database operator. Missing membership or failed content checks is `INTEGRITY_FAILED`.

New runs carry separate `REPLAY_VALIDATED_V1` or `RECONCILED_V1` policy metadata. Missing metadata is read as `POLICY_UNKNOWN`, without rewriting old runs; `role` retains its existing active/historical meaning. A rules-version change is tested through the story route with a synthetic 3g-to-3h control. Larger-universe timing and lock contention remain unmeasured future scale work. Knowledge journal integration, cross-file activation, real DIACABS lifecycle and real 20-week Weekly control remain outside this candidate. No operational database migration or production release is authorized. Gate 2 remains pending review and acceptance.
