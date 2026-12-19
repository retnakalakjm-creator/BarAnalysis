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
| G2.4 — Move existing eligibility and availability contract into canonical Layer 1 and prove parity | Consolidation | Implemented; unchanged-reader parity verified, awaiting review |
| G2.5 — Replace app.py compute() calculation body with a forwarder | Small | Pending |
| G2.6a — Consolidate weekly_facts() | Helper comparison | Pending |
| G2.6b — Consolidate week_table() aggregation | Helper comparison | Pending |
| G2.6c — Consolidate daily_summary_text() | Helper comparison | Pending |
| G2.6d — Consolidate previous_sessions_text() using historical Layer 1 calls | Separate, non-trivial historical evaluation | Pending |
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
