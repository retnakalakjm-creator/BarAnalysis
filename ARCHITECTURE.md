# BarAnalysis: Architecture and Status

Last updated: 12 December 2026 (data to 11 December 2026). Layer 2 at rules version 3g.

Project name: **BarAnalysis** (approved). Code stays in its current module files and imports
until the Weekly → Daily contracts are settled. A package structure is deferred.

## 1. Project goal

BarAnalysis produces consistent, auditable, daily and weekly Volume Spread Analysis (ProVSA)
readings for NSE equities, from the official bhavcopy data.

**Central principle.** *Python determines what happened. The State Engine remembers what happened.
RAG finds what happened before. The AI explains what it means.*

**Target architecture**

```
INPUT: daily OHLCV, deliverable quantity, delivery %, trading calendar (holidays and special
       sessions), index data
   |
LAYER 1: metric engine (deterministic; validity, baselines, structure, provenance)
   |
LAYER 2: state engine (deterministic lifecycle; append-only events; outcome ledger)
   |
RAG: historical knowledge retrieval (SQLite metadata filters first; similar AND contrasting
     examples; time-consistent as of the case date; outcomes taken from the ledger only)
   |
LAYER 3: reasoning (system rules + weekly background + daily metrics + state + retrieved
         examples; writes no figures; passes the grounding validator)
   |
OUTPUT: daily analysis, weekly analysis, evidence, risks, state snapshot
```

**Deterministic does not mean validated.** A rule can produce reproducible results while its
thresholds and predictive usefulness remain unproven. Each layer carries two separate statuses:
*deterministic* (reproducible, tested) and *validated* (calibrated on out-of-sample outcomes). As
of this document, every layer is deterministic and none is validated.

**Binding distinctions**

1. **Layer 2 is deterministic but not yet empirically validated.** Its outputs are descriptive
   until multi-stock calibration.
2. **RAG retrieval must be as-of-date consistent.** An analogue may be retrieved only if its
   outcome was known on or before the as-of date of the case being analysed. Otherwise the
   retrieval leaks future information.
3. **The outcome ledger is the only authority for outcome labels.** Labels never come from
   commentary, original analyses, or the model.
4. **No probabilities in the narrative until calibration supports them.**
5. **A grounding validator checks narrative figures and structural levels against their source
   data.** Every number in prose must appear in the payload. Every level must be a stored session
   low or high dated on or before the as-of date. A schema (for example `json_schema`) guarantees
   shape, not truth.
6. **The trading calendar is a first-class pipeline input.** Holidays, Muhurat and other special
   sessions affect every ratio and every previous-session reference.
7. **SQLite metadata filtering comes before any vector database.** A vector database is
   introduced only after historical analyses are cleaned, chunked, tagged and evaluated.
8. **An incomplete weekly candle is never treated as a completed one.** Layer 3 enforces this as
   well as Layer 1.
9. **Delivery supports participation analysis and never determines direction alone.**
10. **Language rules apply at the output layer.** The narrative describes observable mechanics,
    not classic VSA labels. Preferred descriptions include: "Limited upward progress despite
    reduced activity" (not "No Demand"); "Heavy activity with downward rejection" (not "Stopping
    Volume"); "Upward rejection and poor price retention" (not "Upthrust"); "Reduced selling
    pressure, subject to price response" (not "No Supply"). Historical records may keep their
    original terms internally.

The engine has three layers, in order:

1. **Layer 1, deterministic metrics.** Every number is computed in code from stored bars.
   No model does arithmetic.
2. **Layer 2, state and lifecycle.** Candidate hypotheses ("this heavy down session may have
   found a floor") are opened, tested, confirmed, broken or expired by code, from Layer 1
   numbers. Every change is logged. Nothing is erased.
3. **Layer 3, narrative (not started).** A language model writes the interpretation from the
   Layer 1 numbers and the Layer 2 state, and nothing else. Figures are never written by the
   model. Layer 3 currently exists only as the Flask app's prompts, which predate this design.

Guiding rules that apply to every layer:

- **No look-ahead.** Each reading uses only data stored up to the as-of date.
- **Nothing is erased.** Breaks, reclaims, failed candidates and quarantined bars are kept as
  records, with their dates.
- **Missing is not zero.** A value that cannot be computed is `None` with a reason, never a
  guessed number.
- **Probable, not confirmed.** A single session never confirms a reading. Confirmation needs a
  later session.
- **Thresholds are provisional.** They are named constants in one place, and they are not yet
  calibrated (see section 8).

## 2. Data

| Source | What | Where it goes |
|---|---|---|
| NSE bhavcopy, equity CSV or zip (`BhavCopy_NSE_CM_...`) | Daily OHLC, previous close, traded quantity | `bars` table in `vsa.db` |
| NSE security-wise delivery file (`sec_bhavdata_full_DDMMYYYY.csv`) | Adds deliverable quantity and delivery % | `bars` table (same rows) |
| NSE trading holiday circulars (2024: NSE/CMTR/59722; 2025: NSE/CMTR/65587; 2026: NSE/CMTR/71775) | Holidays, Muhurat sessions | Built into `metrics_v2.py` |
| NIFTY 50 index history CSV | Index closes for beta and excess return | `index_bars` table, via `import_index.py` |
| Optional: events, surveillance | Corporate events, ASM/GSM stages | Tables `events`, `surveillance` (not yet loaded) |

Database: `vsa.db` (SQLite). Tables in use: `bars`, `holidays`, `reports`, `index_bars`,
`state_events_v3`, `outcome_ledger_v2`. Older tables `state_events` (version 1), `state_events_v2` and `outcome_ledger` (version 3c, no path or correction fields) are kept for audit and are not read.

Series: the database stores EQ rows only. Series is assumed to be EQ.

## 3. Module map

| File | Layer | Purpose | Status |
|---|---|---|---|
| `app.py` (Flask app) | UI and early Layer 3 | Upload bhavcopy (zip or csv), fetch missing days from NSE, daily and weekly pages, narrative via model APIs | Working. Superseded in design by Layers 1 to 3, but still runs |
| `metrics_v2.py` | Layer 1 | All deterministic daily and weekly metrics, validity gates, calendar, context | Complete for the planned scope. 47 tests, including real-data checks. One usability rule and one calendar shared with the ledger |
| `import_index.py` | Data | Loads an NSE index CSV into `index_bars` | Complete, tested on the 15 Sep to 11 Dec 2026 NIFTY file |
| `state_engine.py` | Layer 2 | Candidate state machine, event log, outcome ledger | Complete as version 3g. Thresholds not calibrated. Ledger is a sample of about three candidates for SBIN |
| `test_metrics_v2.py` | Tests, Layer 1 | Regression fixtures | 47 tests, including 2 real-data checks (need `VSA_DB`) |
| `test_m2_weekly.py` | Tests, Layer 1 | Weekly completeness and prior-week validity (milestone 2) | 4 tests (synthetic calendar) |
| `test_m3_calendar.py` | Tests, Layer 1 | Calendar consistency, stored-bar override, Sunday special sessions, coverage flag (milestone 3) | 8 tests |
| `test_calendar_eligibility.py` | Tests, Layer 1 | Provenance split and unverified-calendar eligibility | 6 tests |
| `test_milestone_3b.py` | Tests, Layer 1 | Current-week verification first; unresolved sessions in weeks; quarantine symmetry | 3 tests |
| `test_milestone_3c.py` | Tests, Layer 1 | One calendar resolution per computation; prior-week diagnostic; special-session reason; baseline provenance | 4 tests |
| `test_milestone_4.py` | Tests, Layer 2 | ATR-independent confirmation; shallow retests on held levels; broken-level verification; expiry while ATR is unavailable | 5 tests |
| `test_milestone_5b.py` | Tests, Layer 2 | Latest ledger version only; backdated replays do not displace the active snapshot | 2 tests |
| `test_migration.py` | Tests, Layer 2 | Schema migration from the previous runs table; run classification; idempotence; views after unchanged runs; migrated valid events | 7 tests |
| `test_milestone_6.py` | Tests, Layer 1 | Volume validity; finite prices; delivery statuses; delivery-baseline coverage | 8 tests |
| `test_index_availability.py` | Tests, Layer 1 | Index return independent of the stock bar's validity and of corporate-action spans; invalid index closes withheld | 3 tests |
| `test_index_followups.py` | Tests, Layer 1 | Infinite index closes; calendar-consistent beta with no bridging; the matrix with a real beta, excess return and a corporate-action case | 7 tests |
| `test_ref_metadata.py` | Tests, Layer 1 | Calendar reference date kept when index data is absent | 2 tests |
| `test_r12.py` | Tests, Layer 1 | Partial-week `wtd_` naming (R12), transferred values, anchors and baseline statistics kept, complete-week naming | 5 tests |
| `test_calibration.py` | Tests, Layer 2 | Calibration protocol v1: labels, horizon exclusion, candidate identity, fixed split, rules-version isolation, evidence thresholds | 10 tests |
| `test_calibration_v1_review.py` | Tests, Layer 2 | Calibration review: one usability rule (including invalid volume); refusal of foreign rules versions; estimand; duplicate exclusions; challenged and broken labels | 8 tests |
| `test_budget_session.py` | Tests, Layer 1 | 1 Feb 2026 reference and provisional flag under the circular source and under an inferred source | 2 tests |
| `test_r13.py` | Tests, Layer 1 | Beta and excess return across a Muhurat boundary (R13) | 2 tests |
| `test_state_run_contract.py` | Tests, Layer 2 | State-output contract across new, unchanged and historical runs | 3 tests |
| `test_milestone_7_contracts.py` | Tests, Layer 1/2 | Weekly keys on every path; note catalogue (static and runtime); state-output contract | 7 tests |
| `test_special_index.py` | Tests, Layer 1 | Index return on a Muhurat session with valid closes; withheld without a valid reference | 2 tests |
| `test_output_consistency.py` | Tests, Layer 1 | The output contract (seven checks) across the main output paths, including a beta scenario and a corporate-action scenario | 7 tests |
| `test_review_followup_7a.py` | Tests, Layer 1/2 | Context-staleness naming; policy on special and holiday-dated output; `_opens()` without a reference; index return at a Muhurat boundary; open-to-close with a gap | 7 tests |
| `test_direction_reference.py` | Tests, Layer 1 | Trading-session return reference; 9 Nov Muhurat case; no fallback when the reference is missing or invalid; state engine reads the same field; policy recorded; 250-session coverage independent of today | 8 tests |
| `test_milestone_6b.py` | Tests, Layer 1 | Meaning of `ohlc_valid` on output; zero-volume delivery; declared coverage keys; 20-session and 250-session thresholds | 7 tests |
| `test_milestone_5.py` | Tests, Layer 2 | Superseded and retracted events; ledger validity after retraction; unchanged reruns; no deletion | 5 tests |
| `test_review_followups.py` | Tests, Layer 2 | Quiet clock on depth-unavailable material sessions; broken-level retests; broken level without ATR; rules-version views | 5 tests |
| `test_state_engine.py` | Tests, Layer 2 | State machine, ledger, calendar and usability-consistency fixtures | 30 tests |
| `weekly_metrics_update.py` | Superseded | First weekly version, kept for reference | Do not use. Replaced by `metrics_v2.py` |
| `app2.py` to `app8.py` | Superseded | Iterations of the Flask app's prompts | Reference only |

## 4. Layer 1: `metrics_v2.py` (metrics-v2, schema 1)

### 4.1 What it computes

**Daily (for the chosen session):**
- Session type: `normal`, `muhurat`, `special`, `weekend`, `unclassified_special`, `unresolved_special` (a stored bar on a listed holiday).
- Validity: `ohlc_valid` (close and open inside the high-low range, low above zero),
  `quarantined` (a price-continuity break, or invalid OHLC), `clean` (valid and not quarantined).
- Validity fields: `ohlc_valid` means the open, high, low and close pass the OHLC check, and nothing else. `volume_valid` is reported separately. A bar can have valid OHLC and still be unclean because its volume is invalid. The `clean` flag combines both.
- Returns (policy `immediately_previous_trading_session_v1`): `direction` (advanced, declined, unchanged), `close_to_close_pct` and `gap_pct` all use the immediately previous trading session, special sessions included, named in `return_reference_session` with its close in `return_reference_close`. The reference is never substituted: a missing or invalid reference withholds the return, with the note `return_reference_missing` or `return_reference_invalid`. `open_to_close_pct` is separate and describes how the session traded. The previous normal session is kept as context (`previous_normal_session`). `gap_vs_exchange_prev_close_pct` remains the gap against the exchange's own previous close.
- Close location: position of the close in the day's range, as a percentage. Withheld for bars
  narrower than 0.25% of price.
- Baseline ratios (20 prior clean normal sessions): spread, volume, delivered quantity. Also
  median-based volume and spread ratios.
- Delivery: delivery % (recomputed as delivered ÷ traded), the file's delivery %, the prior-20
  median, a 250-session percentile rank (withheld when the baseline has no variation), a z-score
  (withheld below a 1-point standard deviation floor), and a cross-check flag.
- Structure: 20-session high and low; whether today broke or closed beyond them; ATR (14
  sessions, true range); breach depth in ATR units; reclaim flags.
- Sequence features: bars since the 20-session low, lower lows in the last five sessions,
  up/down volume ratio over ten sessions and its state, price progress per million shares over
  ten sessions, tests of the 20-session low in ten sessions.
- Context: series, surveillance stage (or "unknown" if no table), events on the day and in the baseline, index-based beta over 60 clean sessions, index close-to-close, excess return.
- Index return (`index_c2c_pct`): the NIFTY close on today against its close on `index_reference_session`, which is the calendar's immediately previous trading session. Both index closes must be finite and positive; infinite and non-positive closes are excluded at load time. The index return depends on the calendar and on valid index closes, not on today's stock bar, and it is not suppressed by a corporate-action span. It is calculated on every path, including special sessions such as Muhurat: on a Muhurat session the stock's derived fields are observed-only, but the index return is still reported from the calendar-defined previous trading session when both index closes are valid. The calendar reference date (`index_reference_session`) is reported whenever the calendar is covered, even when index data is absent; only the index return is withheld, when the calendar is unverified, a close is missing, or the index is absent. Beta (`beta_60`) is estimated from up to 60 clean normal sessions, each as a return over one calendar interval: from the calendar-defined previous trading session to the session, with a valid stock and index close at both ends. Missing sessions are not bridged. The excess return (`excess_return_pct`) additionally needs the stock's close-to-close return, a valid stock bar, and a beta.
- Materiality gate: a list of triggers (high or low volume, new 20-session extremes, level
  reclaim or breach, wide spread, large gap, extreme delivery rank, event day). If nothing
  triggers, `abstain_reason` is `no_new_evidence`.
- Conflict flags: high effort on a weak up-close, high effort on a strong down-close, high
  delivery on a down move.
- Provenance: baseline start and end, missing-session count (and the first ten), calendar
  coverage flag, corporate-action window flag, `reference_provisional` (the previous session is an
  inferred special session), holiday-table conflicts, notes.

**Weekly (Monday to Friday week containing the session):**
- Status: `complete` or `week to date` (complete when the chosen day is a Friday, or when the
  remaining weekdays are marked holidays).
- Result against the prior week's close, close location, weekly delivery %, weekly ratios
  (volume and delivered quantity per session against the prior 20 weeks, range against the prior
  20 weeks for complete weeks only).
- Prior-week levels and breach flags. Breach depth in units of the average weekly range.
- Partial-week fields are published under `wtd_` names only, so they cannot be read as complete
  weekly figures.
- Excluded sessions are listed (`excluded_invalid_sessions`, `excluded_special_sessions`), and
  holidays in the week are listed (`holidays_in_week`).

### 4.2 Design decisions

| Decision | Reason |
|---|---|
| Muhurat and special sessions are sessions, not holidays | The circulars list the Diwali Laxmi Pujan date as a holiday, but Muhurat trading happened on it. |
| Previous close is checked against the stored previous trading session, including special sessions | NSE uses the Muhurat close as the next day's previous close (confirmed on 9 Nov 2026). |
| Direction is today's close against the previous session's close: higher is an up day, lower a down day, equal is unchanged. Open-to-close movement is reported separately and describes how the session traded; it does not set the direction | Project owner's rule, recorded 14 December 2026. The narrative may say that price fell from the open, but the day's direction is not changed by that |
| Returns and direction use the **immediately previous trading session** (decision, 14 December 2026); the previous normal session is context only | Owner's rule: direction is today's close against the previous session's close. Special sessions such as Muhurat are traded sessions and form the reference. An earlier design used the previous normal session; it is superseded. |
| Derived fields are withheld outside the calendar's covered years (2024 to 2026) | Without a complete calendar, a missing session cannot be detected, so returns could be wrong. |
| Quarantine on a price-continuity break (file previous close differs from the stored previous session by more than 0.5%) | Catches corporate actions and data errors. |
| Corporate-action window: while a break sits in the 20-session baseline, baseline-dependent ratios are withheld | A split or bonus distorts every ratio for 20 sessions. Proper fix (back-adjusted prices) is not yet built. |
| Weekly ratios are per session, against prior weeks per session | Holiday-shortened weeks would otherwise show false volume collapses. |
| Delivery z-score and percentile are withheld when the baseline has no variation | A pinned delivery series gives meaningless extremes. |
| Close location withheld for narrow bars | A 0.3-point range gives a spurious 100% close location. |
| Median-based volume ratio is provided next to the mean-based one | One spike inflates a mean baseline for 20 sessions. |
| One calendar for the whole engine (`_calendar`): the circulars plus the holidays table, except that a date with a stored bar is always a session | A manual holiday mark on a traded day was resolving the previous session differently in the loader and the daily check. Conflicts are reported in provenance. |
| Corrections are counted per run, not per stored row | A correction stays visible as a difference from an earlier version, so a row count would report it on every later run. Re-runs with unchanged data report zero. |

### 4.3 Verified behaviour

Status: deterministic and tested. Not validated: the metrics describe the data, and their predictive
value has not been measured.

Verified against real SBIN and SFL data, with the figures checked by hand:
- 24 Sep 2026: volume 1.94×, spread 1.04×, close location 16.67%, result −1.57%, delivery
  72.41% against a 55.26% median.
- 8 Nov 2026 (Muhurat) and 9 Nov 2026: 9 Nov's return reference is the Muhurat close of 1,016.00 (policy `immediately_previous_trading_session_v1`). Direction is advanced and close-to-close is +2.56%. The 6 Nov normal close of 1,018.50 is kept as context only.
- 1 Feb 2026 (Budget Sunday session): stated in NSE circular NSE/CMTR/72349 (11/2026), dated 16 January 2026 (live session, normal market 09:15 to 15:30). It no longer causes a 20-session blind spot.
- 21, 23 and 26 Oct 2026 for SFL: including the weekly partial and complete cases.

## 5. Layer 2: `state_engine.py` (rules version 3g)

Status: deterministic and tested. **Not empirically validated.** Thresholds are defaults. The outcome
ledger holds about three candidates for SBIN, which is not evidence. Outputs are descriptive until
multi-stock calibration.

### 5.1 Purpose

Turn Layer 1 readings into auditable hypotheses about a level. The state is derived by replaying
every session from the start of the data, so it can always be rebuilt.

### 5.2 Rules (all constants in `RULES`)

| Event | Rule |
|---|---|
| Open (material sessions only) | Median volume ratio above 2.5, result below zero, close location below 50%, and structure (broke the prior 20-session low, or at least 2 tests of it in the last 10 sessions). Level = that session's low. |
| Confirm (every session) | Close above the level with close location at least 50%, regardless of ATR availability. The level moves to `confirmed_levels`. |
| Break (every session) | A deep close: below the level by at least 0.25 ATR. Shallow closes below the level, or closes exactly at it, are RETEST events with no status change. If ATR is unavailable, the session makes no transition and is logged as UNVERIFIED or RETEST. |
| Challenge | Deep break with close location at least 15%, from CANDIDATE. |
| Fail | Deep break with close location below 15%, from CANDIDATE. Or a second deep break after a challenge. |
| Broken (confirmed level) | Deep close below a CONFIRMED or RECLAIMED level. Recorded with its date. |
| Reclaim | Close at least 0.25 ATR above a BROKEN level, with close location at least 85%. The 85% is stricter than the 50% for confirmation, because a reclaim reverses a recorded break. |
| Expire | CANDIDATE or CHALLENGED only: 10 material sessions with no change, or 20 usable sessions of age. A challenged level that expires goes to `ambiguous_levels`. |

### 5.3 Counters and state

- `age_sessions`: every usable session since opening.
- `quiet_material_sessions`: material sessions with no status change (expiry clock).
- `tests_by_cycle`: tests per cycle. A test is a session whose low is within 0.5 ATR of the level
  on either side, while the level is not broken, and the session is not a deep break. The reclaim
  session is not a test, because the level was broken going into it.
- `held_sessions`: usable sessions since confirmation on which the level was intact.
- `verification` (for confirmed levels): `held`, `broken`, or `unverified` (depth unavailable).
- Break and reclaim dates: every cycle is kept in `broken_dates` and `reclaimed_dates`, with
  `last_broken_on`, `last_reclaimed_on`, `break_count` and `reclaim_count`.

The state output has four buckets: `confirmed_levels` (kept permanently, including broken ones),
`failed_levels`, `ambiguous_levels`, and the `weekly_bias`.

### 5.4 Event log and ledger

The outcome ledger is the only authority for outcome labels. Commentary, original analyses and model
output never supply an outcome.

- `state_event_log`: every distinct event version, append-only, keyed by a SHA-256 hash of its content. A corrected event is a new version. Earlier versions are never deleted.
- `state_event_runs` and `state_event_membership`: each replay is a run. Its membership lists the event versions it asserts are valid. An unchanged replay (same snapshot) creates no run.
- `state_event_revisions`: `superseded` (the event is still present with different content) and `retracted` (the event is absent from the corrected replay), per run. Nothing is deleted.
- `state_events_valid`: event versions in the latest run for each stock. `outcome_ledger_valid`: ledger outcomes that match a valid event at the same level. **Calibration reads `outcome_ledger_valid`.** The older `state_events_v3` table is legacy and is not read.
- `outcome_ledger_v2` (read through `outcome_ledger_current` and `outcome_ledger_valid`): after each event, at horizons 1, 3, 5 and 10 usable sessions:
  - the close relative to the level,
  - the largest adverse move (lowest low) and the largest favourable move (highest high),
  - `bars_to_max_adverse` and `bars_to_max_favourable`: the bar on which each extreme first
    occurred. These keep the path order that longer horizons would otherwise lose.
  Only data stored by the as-of date is used, and a horizon is written only when all its sessions
  exist. Rows are keyed by a hash of their values. A corrected value is appended as a new row, and
  the earlier row is kept, so every correction can be audited. The run reports, for that run only,
  the rows added, the rows that replace an earlier version, and the distinct events affected. The run reports events it could not
  place (`ledger_skipped`), rather than dropping them silently.
- **Sample size.** One candidate is one hypothesis and one trial. The horizon rows of one event are
  nested windows, and events on one candidate share a level. Statistics over ledger rows overstate
  the evidence by roughly the number of horizons times the events per candidate. The SBIN run has
  40 rows (rules 3e) from about three candidates, one of which failed. Rules 3f added EXPIRED events that 3e never produced, so row counts on other stocks will change. Do not compare 3e and 3f row counts directly. Calibrate across stocks and periods,
  counting each candidate once.

### 5.5 Grounding

Each candidate's level must equal the low of the session that opened it, and that session must be
on or before the as-of date. Checked on every run.

## 6. Decision history (what changed and why)

Architecture decisions (12 December 2026):

| Decision | Reason |
|---|---|
| Project renamed to BarAnalysis | Approved by the project owner |
| Code stays in current module files; package structure deferred | Avoid import changes while the Weekly → Daily contracts are unsettled |
| Python determines state; the model explains it | An LLM can change historical levels, skip failures or mark a level confirmed without the rules |
| Target pipeline: Layer 1, Layer 2, RAG, Layer 3, output | Separates calculation, memory, retrieval and explanation |
| Seven binding distinctions (section 1) | Make validation status, leakage control and language rules explicit |
| "Deterministic" and "validated" are separate statuses | A reproducible rule may still lack predictive value |
| Seven-phase development sequence replaces the earlier one | See section 8 |


Recorded so the reasoning behind the current rules is not lost.

| Version | Change | Reason (from review) |
|---|---|---|
| Layer 1 v1 | First weekly and daily metrics | Initial build |
| Layer 1 v2 | Explicit calendar, Muhurat handling, quarantine, corporate-action window | Real-data failures: a holiday read as a session, a Muhurat close treated as a normal close |
| Layer 1 v2, later | Series and surveillance flags, events, robust baselines, index beta, materiality gate | Remaining P3 items |
| State v1 | Candidate, support, challenge, fail, expiry | Initial hypothesis rules |
| State v2 | Flapping control, ATR depth gate, materiality on opening only, grounding to opening session | Real case: a level changed status four times in five sessions |
| State v3 | Support confirms and keeps the level; breaks and reclaims recorded as cycles; test counts on a two-sided band | Real case: a supported level was discarded by age; a test count absorbed far-below dips |
| State v3b and 3c | Reclaim distance gate; two-sided test band; per-cycle test counts; held sessions | Real case: a 0.01 reclaim counted; test counts inflated by sessions far below a broken level |
| State v3c, ledger | Outcome ledger | Needed before thresholds can be calibrated |
| State v3d | Ledger: path-order fields; value-hash keys with corrections kept; skipped-event report; one replay; one usability rule shared with the metrics loader; sample-size statement | Review: nested horizons collapse path order at 5 and 10; events dropped silently; corrections never propagated |
| Layer 1 (milestone 6) | Volume and delivery validation: finite prices; volume must be finite and positive; delivery statuses `valid`, `zero`, `missing`, `invalid`; delivery baselines need 16 of 20 sessions covered, the 250-session percentile needs 80% | Review: non-finite and negative values could pass `clean`; a thin delivery baseline looked complete |
| Layer 1 return reference and state rules 3g | Direction, close-to-close and gap use the immediately previous trading session (Muhurat included), with no fallback; the previous normal session is context only; the index return uses the same reference; the policy is recorded in the output; state rules version 3g because Layer 2 inputs change | Owner decision (14 December 2026). Review: the fallback to older sessions introduced stale references; the reference basis changes candidate opening, so calibration samples must be kept apart by policy |
| State v3f (migration) | Schema migration for databases created before the `role` column: the column is added; existing runs are classified (latest `as_of` per stock is active, others historical); event views are recreated on every run, including unchanged ones | Review: an existing database failed with `no such column: role` |
| State v3f (milestone 5 follow-ups) | Ledger: the valid view uses the latest stored version of each outcome; superseded versions are kept. Runs: a replay whose `as_of` is older than the active snapshot is recorded as `historical` and does not create revisions or displace the active snapshot; the active snapshot is chosen by latest `as_of`, not by latest execution | Review: superseded outcomes could appear valid; a backdated replay could make later events appear retracted |
| State v3f (storage, milestone 5) | Historical corrections: content-hashed event versions; per-run membership; `superseded` and `retracted` revisions; `state_events_valid` and `outcome_ledger_valid` views. Rules unchanged, so the rules version stays 3f | Review: a corrected event with the same key was silently ignored; a vanished event was never marked; ledger rows for it looked valid |
| State v3f | Milestone 4 (R4, R7, R8, R9): confirmation regardless of ATR; shallow retests on held levels; broken-level verification `broken`; expiry clocks keep running while ATR is unavailable. Review follow-ups: the quiet clock uses the session's real materiality on depth-unavailable sessions; shallow closes back at a broken level are retests; `state_events_current` and `outcome_ledger_current` views expose only the current rules version | Review: a confirmation waited on ATR; a held level's shallow close was silent; expiry was skipped; calibration could mix rule versions |
| Special-session source for 1 February 2026 set to `circular_ref` (NSE/CMTR/72349, 16 January 2026, live session, normal market 09:15 to 15:30) | The date was previously inferred from the bhavcopy volume. The circular confirms it. Days that take it as their previous session are not provisional. Regression tests in `test_budget_session.py` cover the reference, the flag under the circular source, and the flag under an inferred source | Owner-supplied circular, checked against the NSE archive |
| State v3e | Corrections counted per run; one calendar shared by the loader and the daily check (a stored bar overrides a holiday-table entry, with conflicts reported); `reference_provisional`; `SPECIAL_SESSIONS` renamed, with its alias removed | Review: a correction re-reported on every later run; two calendars resolving different previous sessions |

## 7. How to run and test

Environment: Python 3.11+ on Windows. Packages: `pandas`, `numpy`, `flask`, `requests`.

Run the daily and weekly app:
```
python app.py
```

Compute one stock's metrics (JSON):
```
python metrics_v2.py SBIN 2026-11-09
```

Replay the state machine, log events and outcomes:
```
python state_engine.py SBIN 2026-11-09 --db "C:\Users\User\vsa\vsa.db"
```

Load the NIFTY index:
```
python import_index.py "NIFTY_50-12-09-2026-to-12-12-2026.csv" --db "C:\Users\User\vsa\vsa.db"
```

Run all tests (from the folder containing the modules and `vsa.db`):
```
python -m unittest -v test_metrics_v2 test_state_engine
```

Real-data checks run only when `VSA_DB` is set to the database path:
```
set VSA_DB=C:\Users\User\vsa\vsa.db
python -m unittest -v test_metrics_v2.RealDataRegression
```

Clear cached narrative reports (the Flask app caches them):
```
python -c "import sqlite3; c=sqlite3.connect('vsa.db'); c.execute(\"delete from reports where date not like 'WEEK:%'\"); c.commit()"
```

## 8. Development sequence

Replaces the earlier sequence. Phases run in order; each has its own completion test.

| Phase | Work | Priority | Completion test |
|---|---|---|---|
| 1 | Close the remaining Layer 1 items: corporate-action adjustment and the special-session table | Critical | Adjusted and special-session cases pass as fixtures |
| 2 | Validate Layer 2 against a multi-stock ledger, counting each candidate once | Critical | Calibration report, out of sample, per rule |
| 3 | Define Weekly → Daily input and output contracts, with grounding and completeness checks | Critical | Contract tests pass; incomplete weeks rejected |
| 4 | Historical ProVSA knowledge table, outcomes from the ledger, time-consistency enforced | High | Every analogue has an outcome known before its case's as-of date |
| 5 | Retrieval: similar and contrasting examples, SQLite metadata filters, as-of filter | High | Retrieval never returns a record dated after the as-of date |
| 6 | Rewrite Layer 3 prompts and structured output; grounding validator; language rules enforced | High | Validator rejects a planted wrong figure and a planted wrong level |
| 7 | Backtest, calibrate, evaluate consistency | Critical | Each rule's status updated to validated or retired, with evidence |

## 8a. Open items (carried over)

Items not yet closed, in addition to the phases above.

1. **Layer 2 calibration** (Phase 2). The SBIN ledger is about three candidates, not forty samples.
2. **Corporate-action adjustment** (Phase 1). Baselines are withheld for 20 sessions after a break.
3. **Special-session table** (Phase 1). Currently a code map with a source column.
5. **Layer 3 narrative** (Phases 3 and 6). Not started under this design. The Flask app's prompts must
   be rewritten to take Layer 1 and Layer 2 output as their only facts, and to write no figures.
6. **Context tables** (Phase 1). `events` and `surveillance` are optional and currently empty.
7. **Provenance tables.** Still missing: the weekly baseline's range-window dates and a schema version
   on the state tables.
8. **Calendar coverage** outside 2024 to 2026 is not built. Readings there are withheld by design.
9. **Calibration thresholds** (Phase 7). All thresholds in `RULES` are defaults.

## 8a-i. Pre-Phase-1 review milestone (confirmed by code inspection, 13 December 2026)

| # | Finding | Status | Milestone order |
|---|---|---|---|
| R0 | API keys were written in source files and pasted in chat | Rotate immediately; remove from history | Immediate |
| R1 | Weekly `complete` does not check that expected sessions have bars | **Fixed (milestone 2).** Expected sessions come from the calendar; a week is `incomplete_data` when the calendar has closed it and an expected session has no clean bar | 2 |
| R2 | Prior week chosen without proving it was complete | **Fixed (milestone 2).** The prior week is the immediately preceding calendar week and must be complete; an incomplete one gives no structural reference, and older weeks are not substituted. Baselines use complete weeks only | 2 |
| R3 | Holiday list overrides a stored bar in `_session_type` (contradicts `_calendar` docstring) | **Fixed (milestone 3).** A stored bar on a date either calendar source lists as a holiday is classified `unresolved_special`: a session, excluded from baselines and surfaced for investigation. Both sources are treated the same way. A holiday with no stored bar remains a holiday | 3 |
| R4 | Confirmation blocked when ATR is unavailable (`_transition` checks depth first) | **Fixed (milestone 4).** Confirmation needs only the close and its location, so it never waits for ATR. Breaks, challenges and failures still need ATR | 4 |
| R5 | Candidate can open from a stale return reference | **Resolved by the return-reference policy, with regression tests (milestone 7).** `_opens()` reads `close_to_close_pct`. That field is now the return against the immediately previous trading session and has no fallback, so when the reference is missing or invalid the field is `None` and `_opens()` returns false. A stale older session cannot reach the state engine. Tests assert both cases. The previous-normal fallback remains only as context, named `previous_normal_context_stale_*`, and is not read by Layer 2 | 7 |
| R6 | State event log does not invalidate events removed by a corrected replay | **Fixed (milestone 5).** Each event version is stored once, keyed by a SHA-256 content hash; earlier versions are kept. Each run records the versions it asserts valid. A version replaced by different content is `superseded`; one absent from the corrected replay is `retracted`. Both are recorded in `state_event_revisions`. An unchanged replay creates no run | 5 |
| R7 | Shallow closes on confirmed levels produce no RETEST | **Fixed (milestone 4).** A shallow close at or below a held level is logged as a RETEST, and the level stays held | 4 |
| R8 | BROKEN levels can show verification `held` | **Fixed (milestone 4).** A broken level that is not reclaimed shows verification `broken` | 4 |
| R9 | ATR-unavailable sessions skip the candidate age-expiry check | **Fixed (milestone 4).** Expiry checks run for every session that does not transition, including sessions where ATR is unavailable. The age clock is not paused | 4 |
| R10 | Non-finite or negative volume and delivery can pass `clean`; non-finite OHLC also needs attention | **Fixed (milestone 6).** Non-finite prices are never valid OHLC. A trading session needs a finite, positive volume, otherwise it is unclean (no ratio can be built). Delivery has four statuses: `valid`, `zero`, `missing` and `invalid`. Invalid delivery (negative, non-finite, or above traded volume) is removed, and the price bar is kept. Missing delivery is kept distinct from zero delivery | 6 |
| R11 | Daily delivery baselines lack a coverage count | **Fixed (milestone 6).** `baseline_delivery_sessions_used` is reported. Delivery ratios, median and z-score are published only when at least 16 of the 20 baseline sessions carry delivery data. The 250-session delivery percentile needs at least 80% coverage, reported as `delivery_coverage_250`; below that, the percentile is withheld with the note `delivery_250_insufficient`. Otherwise the note `delivery_baseline_insufficient` is given. Delivery coverage limits the reliability of the baseline; it never indicates direction | 6 |
| R12 | Partial-week aggregates not renamed to `wtd_` | **Fixed (milestone 7).** On a partial week the current-week measurements and counts are reported under `wtd_` names only: `wtd_high`, `wtd_low`, `wtd_close`, `wtd_sessions`, `wtd_delivery_sessions`, `wtd_volume_ratio`, `wtd_dly_qty_ratio`, `wtd_range_ratio`, plus the existing `wtd_` fields. The `week_` names are blank on a partial week. Status and completeness flags, the anchor (the prior week's reference price), the baseline statistics and the baseline provenance keep their `week_` names in both states. Tested in `test_r12.py` | 7 |
| R13 | Beta uses a different return basis from the excess return around special sessions | **Resolved (milestone 7).** A targeted test (`test_r13.py`) builds a history containing the 8 Nov 2026 Muhurat and measures on 11 Nov, so the Muhurat interval enters the beta sample. Beta is exactly 2.0 and the excess return is zero. A mutation check (index leg using the normal session at the boundary) makes both tests fail, so the test is sensitive to the defect. No inconsistency exists in the current code | 7 |
| R14 | Replay recomputes Layer 1 per session; value hash is SHA-1 | Recorded; performance and audit identity | Later |

Test status: the real-data regression tests run only when `VSA_DB` is set. The repository does not
contain the database, so they were run against a copy only. Suite counts are source-level counts.
Execution on the owner's machine is the authoritative result.

Implementation status: milestones 2, 3, 4, 5 and 6 complete (R1 to R4, R6 to R11), each with a failing test written first. Milestone 7 complete (R12 and R13 included): R5 resolved; the index-return availability qualification closed; the daily output-consistency checks, the weekly output keys, the note catalogue and the state-output checks are defined and tested (see suite status).

**Output-consistency checks (Milestone 7).** These are the output contract. Each must hold on every daily output, on every path (normal, Muhurat, holiday-dated, unresolved, invalid volume, corporate action, missing reference):
1. Every declared daily key (`DAILY_KEYS`) is present.
2. A return field is present only with its reference: `direction` and `close_to_close_pct` need `return_reference_close` and `return_reference_session`.
3. `direction` agrees with the sign of `close_to_close_pct` (advanced above zero, declined below, unchanged at zero).
4. `clean` implies valid OHLC and valid volume on a normal session.
5. `return_reference_policy` is recorded whenever the calendar is covered.
6. `excess_return_pct` needs both a stock return and a beta.
7. `index_c2c_pct` needs `index_reference_session`.
The daily checks are in `test_output_consistency.py`. The weekly keys, note catalogue and state-output checks are in `test_milestone_7_contracts.py`. Milestone 7 is closed (see suite status).

Decided (14 December 2026): direction and close-to-close use the immediately previous trading session, as recorded in the decision history. The paragraph below is kept for its reasoning and is superseded.

Superseded open decision: the owner's direction rule refers to the previous trading session. The engine's current reference is the previous normal session, which excludes special sessions such as Muhurat. On 9 Nov 2026 these differ: the previous trading session is the Muhurat (close 1016.00), while the previous normal session is 6 Nov (close 1018.50). The direction is the same either way (advanced), but the size of the move changes. Decide between the two before calibration: keep the normal session (current) or use the immediately previous trading session (matches the stated rule). Until decided, the reference is recorded as provisional wherever it crosses a special session.

Real-data index note: the NIFTY reference for 9 Nov 2026 is now the 8 Nov Muhurat close. The index moved +0.23% over that interval, against +0.06% over the normal session. The excess return is +2.37%.

Suite status: 214 tests, all passing, when run from a clean copy of this output folder, plus the real-data regression when `VSA_DB` is set. Milestone 7 closed, with R12 resolved as above. Scope of the milestone-7 checks, stated accurately: the weekly key check covers every declared key on six scenarios; the note catalogue guarantees that every template detected by a static scan of the source, and every note observed on the test matrix, is catalogued. The static scan is a source-text parser, not a full Python analysis, so it can miss notes built through multiline calls or helper functions; the runtime matrix cannot prove every branch was exercised. The state-output contract is checked for new, unchanged and historical runs. Calibration is the next phase.
- **Ratio ordering.** The current week's verification is checked before baseline sufficiency and corporate-action checks. An unverified current week never receives weekly ratios, even with 20 eligible prior weeks.
- **Completeness and aggregates use one population.** Presence means a clean normal or special bar. Unresolved and unclassified sessions are not presence. They are named in `week_unresolved_sessions`, make the week `incomplete_data`, and produce `sessions_unresolved`, never `unexplained_short_week`.
- **Quarantine symmetry.** Unresolved and unclassified sessions are both quarantined.
- **One calendar per computation.** The calendar is resolved once, in `load_bars`, and carried on the loaded frame (`df.attrs["calendar"]`). Session types, the continuity reference, provenance and the weekly completeness all read that one resolution. A test counts the resolutions per `compute_layer1` call.
- **Every applicable short-week reason is named.** A short week can carry several reasons: `sessions_excluded_invalid`, `sessions_unresolved`, `special_session_excluded`, `holiday_shortened_week`. `unexplained_short_week` appears only when none applies.
- **Prior-week diagnostic names both causes.** `prior_week_incomplete_<week>_missing_<n>_unresolved_<m>`.
- **Baseline provenance is independent of publishable ratios.** `week_baseline_start`, `week_baseline_end` and `week_baseline_full_delivery_weeks` are set whenever a baseline exists, even when the ratios are withheld.
- The dead helper `_table_holidays` is removed.

**Calendar eligibility rule (in force).** A week is *verified* only when all seven of its days (Monday to Sunday) fall in covered years. Outside verification:
- *Observed* weekly high, low and close may be shown.
- The week's status is `unverified_calendar`, never `complete`.
- It cannot be the prior-week structural reference (note: `prior_week_unverified_calendar_<week>`).
- It cannot enter a weekly baseline.
- Weekly ratios are reported as `Unavailable: calendar unverified`.

**Provenance.** `holiday_table_conflicts` lists only dates in the holidays table that also have a stored bar. `calendar_conflicts` lists conflicts from both sources. Both are reported.

**Synthetic fixtures.** Fixtures that use 2027 dates run on an explicit test calendar (`@synthetic_calendar`). This is a test convention, not a change to the production calendar. Calendar-coverage tests use the production calendar.

Carried-forward calendar cases from the milestone-2 review, now closed:
- **Sunday special sessions (closed).** A week ends on its last expected session. A Muhurat or other special session on the Sunday of the week keeps the week `week to date` until it is stored. The Friday reading of 6 Nov 2026 is no longer reported as complete while the 8 Nov Muhurat is pending.
- **Calendar coverage boundary (closed as a flag).** Weeks outside 2024 to 2026 carry `week_calendar_verified: false` and the note `calendar_unverified`. Their structure is not withheld, which is a deliberate choice that the owner should confirm.
- **Absent prior week (closed).** The note names the missing week and its expected session count, for example `prior_week_missing_2026-06-29_expected_5`.

Effect on the owner's database: any date listed in the `holidays` table that has a stored bar will now show `unresolved_special`. The 24 Sep 2026 row in the table is the case reported in the review. Its readings become observed-only until the entry is corrected or the bar is confirmed.

Previously planned next step, for reference: milestones 2 to 5 (R1 to R4 and R6 to R9), with a
regression test that fails before each fix. R5 is addressed at milestone 7.

Operating mode: this document is a review-and-verification record. No code changes are made under it
until implementation is explicitly authorised.

Deterministic correctness and analytical validity are separate. Fixing R1 to R14 makes the engine
reproducible and internally consistent. It does not validate the rules. Layer 1 and Layer 2 still need
their own validation work (Phases 1, 2 and 7).

## 8b. Former open items (superseded by section 8)

Ordered by importance to the project.

1. **Outcome ledger calibration.** The SBIN run is about three candidates, not forty samples. Thresholds (2.5, 50%, 15%, 0.25 ATR, 0.5 ATR, 85%, 10 and 20 sessions) are defaults. Calibrate across several stocks and periods, counting each candidate once, before relying on any state.
2. **Corporate-action adjustment.** Baselines are withheld for 20 sessions after a break. Proper
   fix: back-adjust stored prices for splits and bonuses, then recompute.
3. **Special-session list in a database table.** Currently a code map with a source column
   (`circular_ref` or `inferred_from_volume`; the Budget session is now `circular_ref`). Move to a table, as designed.
4. **Special-session list in a table** (see item 3). The 1 Feb 2026 date is no longer inferred.
   If a circular shows it was not a session, the bar must be quarantined and the reference
   logic re-run.
5. **Layer 3 (narrative).** Not started under this design. The Flask app's prompts must be
   rewritten to take Layer 1 and Layer 2 output as their only facts, and to write no figures.
6. **Context tables.** `events` and `surveillance` are optional and currently empty, so
   event-day and surveillance fields show as unavailable or unknown.
7. **Provenance tables.** Per-cycle and held-session counts are in place. Still missing: the
   weekly baseline's range-window dates, a schema version on the state tables.
8. **Holiday and calendar coverage** outside 2024 to 2026 is not built, so readings outside those
   years are withheld by design.

## 9. Conventions

- Dates are `YYYY-MM-DD` everywhere in code and in the database.
- Percentages are in percent units (1.5 means 1.5%), never fractions.
- Ratios are multiples of the baseline average (1.0 is normal).
- Every rule threshold is a named key in `RULES` (state) or a module constant (metrics). Change
  it there, bump the version, and re-run. Do not change it inline.
- Rules version appears in every state and ledger row. **Calibration reads one source only: `outcome_ledger_valid`.** It holds the latest stored version of each outcome, for the current rules version, whose event is valid in the active run. The other views (`outcome_ledger_current`, `outcome_ledger_latest`, `outcome_ledger_superseded`, `state_events_current`, `state_events_valid`) are building blocks and are not calibration sources.

## 10. Layer 2 calibration (Milestone 8)

Protocol: `CALIBRATION_PROTOCOL.md`, version v1, written before any calibration result was computed.
Harness: `calibration.py`. Tests: `test_calibration.py`. Pilot output: `CALIBRATION_PILOT_REPORT.json`.

**What the protocol fixes in advance:** the unit (one candidate per symbol and opening session, counted
once); the horizon (10 usable sessions after opening); the four labels (CONFIRMED, FAILED,
CHALLENGED_UNRESOLVED, NO_RESOLUTION) and their precedence; the primary outcome (close at the horizon
relative to the level); the split (training to 31 August 2026, validation after); rules-version
isolation (reports per version, never pooled); and the evidence thresholds (at least 30 validation
candidates, at least 3 symbols, the same direction as training, a median difference of at least 1.0
percentage point).

**Pilot result (not calibration).** SBIN and SFL, December 2025 to December 2026, rules version 3g:
11 evaluable candidates (0 excluded). Training: 6 CONFIRMED, 3 FAILED. Validation: 2 CONFIRMED.
Every label is `descriptive` or `in-sample signal`. None is `validated`. Two stocks over one year
cannot support calibration. The protocol's validation threshold (30 candidates across 3 symbols)
was not reachable with this data.

**Implication for the next step.** The opening rule is restrictive, so candidates are rare. Reaching
30 validation candidates will need a much larger universe of stocks and several years of bhavcopy.
That is a data-acquisition decision for the owner. The protocol thresholds must not be lowered to
fit the data available.

**Review changes (Milestone 8, before any larger dataset):**
- *One usability rule.* The harness and the replay use the same rule: a normal session that is clean (valid OHLC, valid positive volume, no unexplained price break). A test covers an invalid-volume normal session and a mixed history. The review's divergence claim was checked: for that case the two already agreed, and the test now guards it.
- *Rules-version provenance.* The harness reads the persisted store and refuses any store holding a rules version other than the current one. It cannot tell which historical version generated a row, so it does not compare versions. Version comparison needs a harness that reads the persisted runs.
- *Estimand.* v1 measures event-conditioned outcomes (protocol section 13). Every report carries `estimand: event_conditioned_v1` and `predictive_claims_supported: false`. A v1 result can be called `validated (event-conditioned)`, never a predictive validation. A predictive question needs a separately versioned v2 protocol with decision-point features.
- *Reporting.* The report has a dataset block (per symbol: usable sessions, first and last usable session), and a per-symbol breakdown of labels. The original pilot report is kept as `CALIBRATION_PILOT_REPORT_original_no_metadata.json`. Its counts match the revised report.
- *Duplicates and labels.* A candidate listed twice is refused, whether evaluable or excluded. Tests now cover the `CHALLENGED_UNRESOLVED` label and the `broken_within_horizon` flag.

**Milestone 8 status:** protocol written and frozen (v1, with the section 13 clarification); harness and tests in place; pilot run and reported as insufficient. Calibration itself awaits the multi-stock dataset. A predictive claim awaits protocol v2. Until then every Layer 2 state remains descriptive.

**Second review of Milestone 8 (accepted for v1, with caveats).** The reviewer retracted the usability
finding after checking the code: the zero-volume case never diverged, because the replay's quarantine
flag already includes volume validity. The mixed-history test now covers Muhurat, holiday-dated and traded
weekend sessions explicitly. The rules-version guard is database-wide by design: `store_rules_versions`
ignores its `symbols` argument, so a foreign-version row for an unrelated stock also blocks the run. The
predictive-claim test now names the exact permitted labels. Limitation recorded in protocol section 15: the
v1 split uses opening date, while outcomes use ten later sessions, so the training and validation
comparison is not independent out-of-sample evidence. A future protocol needs a purge and an embargo, fixed
before data collection. v1 and its pilot remain unchanged as the audit record. All Layer 2 states stay
descriptive. No large data acquisition until that protocol exists.

## 11. Maturity of the project (15 December 2026)

| Level | Status |
|---|---|
| Engineering correctness | Substantially established: deterministic rules, regression tests, output contracts (214 tests). |
| Event-conditioned evidence (v1) | Implemented. The pilot (SBIN and SFL, 11 candidates) is too small to support conclusions. The v1 split is not independent out-of-sample evidence (protocol v1, section 15). |
| Predictive evidence | Not established. Requires calibration v2. |

**Milestone 9: calibration v2 design (design only; revision 4; not frozen).** The estimand is accepted: the primary baseline is unconditional, and the event-free baseline is a named secondary selected comparison. Revision 4 replaces the per-symbol share of the pooled median with per-symbol counts and medians and leave-one-symbol-out pooled medians, and states that the symbol bootstrap does not capture common cross-symbol shocks. The per-symbol embargo is an operational rule in protocol section 8: for each symbol, `t*_X` is its tenth usable session strictly after `T1`, validation starts strictly after `t*_X`, and observations in `(T1, t*_X]` are excluded as starting points only (bars stay available for features). `CALIBRATION_PROTOCOL_V2_ADDENDUM_TEMPLATE.md` holds the universe and T0/T1/T2 fields, which the owner must complete; it is not published. Freezing then needs the final freeze review. Retained-history acceptance test (required by protocol v2 section 11; not yet implemented). Construct a validation decision `D` after `t*_X` whose historical feature calculation needs a bar from the embargo interval `(T1, t*_X]`. The test asserts three things: (a) the embargo-period bar is still present in the historical data; (b) the validation feature for `D` uses that bar; (c) no observation starting in `(T1, t*_X]` enters the validation population. Purpose: guard against an implementation that deletes embargo bars instead of excluding them as starting points. No data acquisition and no v2 code until the addendum is published and the synthetic acceptance tests are verified.
(the confirmation session's close), the decision-time features (as of that close), the horizon (the next ten usable
sessions), the chronological split with purge and embargo, the baseline, the universe rules, the evidence criteria
(including a bootstrap by symbol with a fixed seed), and the acceptance tests the implementation must pass. No data
has been acquired and no v2 code exists. The universe list and the split dates are fixed in a dated addendum before
collection. Confirmation is rare under the current rules, so the sample threshold will need many symbols and years.

## 12. Evidence for the v2 addendum (read-only coverage audit)

`universe_audit.py` is read-only. For each symbol in a window it reports stored sessions, first and last stored date,
expected sessions from the calendar, missing expected sessions, unclean sessions, usable sessions (the protocol's rule),
delivery coverage and index coverage. It writes nothing and acquires no data. Expected sessions stop at the latest stored
session, so future dates are not counted as missing.

### Current findings (audit_2026_bb6c29.json, requested 1 January to 31 December 2026)

- Expected window end 14 December 2026. Expected sessions 235: 233 normal plus two recognised specials (1 February and
  8 November).
- 3,025 symbols audited. 2,718 have latest data on 14 December. 2,301 first stored on 1 January; 724 first stored later.
  307 last stored before 14 December. These listing and suspension cases need the addendum's decisions.
- 1,833 symbols have 235 stored sessions and 233 usable sessions.
- Zero unclean sessions reported. Delivery coverage is 100% for 3,024 symbols; one (GSEC10ABSL) is partial.
- Calendar: 15 January 2026 is a Capital Market trading holiday (NSE circular CMTR72260, 12 January 2026, a partial
  modification of CMTR71775). The stored data correctly has no bar that day.
- 1 February 2026 (Budget Sunday session, NSE/CMTR/72349): present for SBIN and SFL. In the audit's sample, nine symbols
  still show it as missing. The sample lists only the first ten missing dates per symbol, so this is a lower bound.
- The universe includes ETFs, bonds and non-EQ series. Equity-series filtering is an owner decision.
- Symbol-level audit results do not establish whether a symbol's gaps are no-trade days or source-data gaps. A missing
  session is not treated as a confirmed no-trade day.

### Revision history of the Section 12 findings

The first version of this section (the audit of 15 December 2026, before the expected-session and calendar corrections)
contained statements that were later shown to be wrong, and they are withdrawn:

- *Withdrawn:* "Circular CMTR71775 lists no holiday on 15 January 2026, so the stored data is a gap." **Wrong.** Circular
  CMTR72260 (12 January 2026) declared 15 January a trading holiday. The raw SBIN file correctly has no bar that day.
- *Withdrawn:* "The pilot database has a 15 January data gap." **Wrong.** It was a calendar omission in the engine's static
  list, not missing data. The engine's static list still lacks 2026-01-15 (see open items).
- *Withdrawn:* "The full 2026 store has 15 January, but is missing 1 February for 2,289 of 2,301 symbols." **Superseded.**
  The 2,289 figure came from `audit_2026.json`. The newest audit shows 1 February present for SBIN and SFL and missing for
  nine symbols in the sample. The later data load resolved most of that gap.
- *Withdrawn:* "15 to 31 December are missing." **Tool defect, fixed.** Expected sessions now stop at the latest stored date.
- *Withdrawn:* "The 236 expected sessions" from a calendar count. **Wrong.** The audit's 235 is correct (233 normal plus
  two specials), once the 15 January holiday is applied.

### December 2025 to December 2026 window (audit_dec2025_2026.json, verified)

- Window 1 December 2025 to 31 December 2026; expected window end 14 December 2026; expected sessions 257 (22 in December
  2025 plus 235 in 2026).
- 3,039 symbols audited. 2,343 first stored in December 2025; the earliest stored date in the window is 1 December 2025,
  which equals the window start. The store may hold earlier history; the window does not show it.
- Of the 100 selected names, 99 are present (PGINVIT absent). 98 have all 257 expected sessions stored with no missing
  December 2025 dates. DIACABS has 195 stored sessions and 62 missing, all within its sample starting 4 August 2026 (a
  contiguous block). Whether that block is a suspension or a source gap is not established.
- Single-day first-stored clusters outside the selected sample: about 135 symbols on 17 August 2026, 100 on 20 April
  2026, 86 on 1 October 2026. These are not plausible listing batches. They are unexplained feed, symbol-change or loader
  effects, and first-stored date must not be used as a listing date until they are explained.

### Rerun of the December 2025 to 2026 audit (audit_dec2025_2026_1.json, verified)

- The rerun differs from the earlier December 2025 file in one field only: `index_coverage_of_expected_pct` for all
  3,039 symbols moved from 32.3% to 100.0%. Every other field is unchanged.
- The 32.3% earlier value reflected an incomplete NIFTY 50 series (about 83 of 257 expected sessions). The complete series
  now covers the whole window, including December 2025, which the beta calculation requires for its look-back.
- The open items are unchanged: the store start is not visible in this window (earliest stored date equals the window
  start, 1 December 2025); DIACABS's 62 missing sessions from 4 August 2026 are now explained as an ingestion filter (series BE, item 3 below);
  the single-day first-stored clusters remain unexplained; PGINVIT is absent from the audit because of the same filter (item 4).

### Provenance and checksums of audit evidence

Files are in `evidence/`, with SHA256SUMS. Verify with `sha256sum -c SHA256SUMS`.

| File | SHA-256 | Bytes | Window | Notes |
|---|---|---|---|---|
| audit_2026_bb6c29.json | efe1f235fe98830d99515273329bb259f9aabaf8748af3f36e54c76e62d00e7e | 1471112 | 1 Jan to 31 Dec 2026 | Newest 2026-only audit; source of the 98 complete names |
| audit_dec2025_2026.json | b6926c3e731b50f6bab738bd31ac73e82fa3b8d864bfe402ca23ccff170777b1 | 1480774 | 1 Dec 2025 to 31 Dec 2026 | First Dec 2025 run; index coverage 32.3% for all symbols |
| audit_dec2025_2026_1.json | 1dcfd6cb50b2d064c2c492c0d4ff9742928ec3aa4f40a3f9acc2e4eec3f68d52 | 1483813 | 1 Dec 2025 to 31 Dec 2026 | Rerun; index coverage 100.0% for all symbols |

Before-and-after comparison: between the two December 2025 files, the only field that differs in any of the 3,039 symbol
records is `index_coverage_of_expected_pct` (32.3 to 100.0). Top-level fields are identical. The file timestamps are
02:34 and 02:53 on 16 December 2026. The index change is attributed to the NIFTY series having been refreshed between runs.
That attribution is an inference from the data, not a recorded event; confirm the NIFTY import history before relying on it.
The command suggested for both runs was `universe_audit.py --db <vsa.db> --start 2025-12-01 --end 2026-12-31 --index "NIFTY 50"`.
The exact command the owner ran is not recorded here and must be confirmed before the runs are cited as reproducible.

### Monthly reconciliation of the 257 expected sessions (verified against the calendar)

| Period | Expected closes | Reconciliation (weekdays, minus holidays, plus specials) |
|---|---|---|
| December 2025 | 22 | 23 weekdays minus 25 December |
| January 2026 | 20 | 22 weekdays minus 15 and 26 January |
| February 2026 | 21 | 20 weekdays plus 1 February (special) |
| March 2026 | 19 | 22 weekdays minus 3, 26 and 31 March |
| April 2026 | 20 | 22 weekdays minus 3 and 14 April |
| May 2026 | 19 | 21 weekdays minus 1 and 28 May |
| June 2026 | 21 | 22 weekdays minus 26 June |
| July 2026 | 23 | 23 weekdays |
| August 2026 | 21 | 21 weekdays (15 August falls on a Saturday) |
| September 2026 | 21 | 22 weekdays minus 14 September |
| October 2026 | 20 | 22 weekdays minus 2 and 20 October |
| November 2026 | 20 | 21 weekdays minus 10 and 24 November, plus 8 November (special) |
| 1–14 December 2026 | 10 | 10 weekdays |
| **Total** | **257** | 22 in 2025 plus 235 in 2026 |

The total agrees with the audit's expected-session count and expected window end (14 December 2026). The earlier "236"
figure was an error that came from omitting the 15 January holiday.

### Status of the outstanding historical-data items (as of 16 December 2026)

1. **TMPV/TATAMOTORS history check.** Resolved for the stored window. The owner's query of the local `bars` table found
   no rows for `TATAMOTORS`. TMPV has 257 bars from 1 December 2025 through 14 December 2026, with none before 14 October 2025,
   so all 257 are post-demerger. The stored calibration window therefore contains only post-demerger TMPV observations, and no
   pre-/post-demerger price adjustment is required for it. This does not establish how any later-imported pre-demerger history
   should be reconciled. The alias from TATAMOTORS to TMPV stays in the documentation for traceability. Future pre-demerger
   TATAMOTORS history must not be concatenated with TMPV history as if the prices were continuous; that needs a separately
   verified corporate-action treatment. Supporting facts: NSE circular CML72968 lists TMPV with ISIN INE155A01022; the rename
   is effective 24 October 2025 (CML70875); the demerger record date was 14 October 2025.

2. **First-stored-date clusters.** Partly explained.
   - 1 October 2026 (86 symbols): 84 are ETFs or BEES-type funds. 83 of them start on 1 October 2026 and stop on 8 December
     2026, the last date of the SBIN source file. This is a source-coverage boundary, not a listing wave. Fund symbols
     should not be used for listing-date inference.
   - 17 August 2026 (135 symbols) and 20 April 2026 (100 symbols): ordinary names, with no matching boundary found. Series
     migration is a hypothesis only. Testing it needs the raw bhavcopy series field on the days either side of each cluster.

3. **DIACABS: ingestion defect, fully reconciled.** The owner checked all 62 missing dates against the original NSE daily
   Security-wise Price Volume files. DIACABS appears in every file under series BE. This includes nine dates from 4 to 14
   August and a further 53 dates from 17 August to 2 November 2026. The legacy `app.py` ingestion path (`ingest()`) retains only EQ rows, so all 62 BE records were discarded. Owner-confirmed:
   the stored records came through the owner's upload workflow (run `app.py`, upload the NSE bhavcopy files, which calls
   `ingest()`). The EQ filter therefore explains the 62 missing database records. There is no source-feed gap among these dates. The database remains unchanged pending the agreed series-aware ingestion correction.
   *Consistent with the import path (not yet confirmed from the file):* the database holds 195 DIACABS sessions. Since the `app.py` ingestion path keeps only EQ,
   the stored bars from 3 November 2026 onward must be EQ. That would mean DIACABS returned to EQ on 3 November. The owner should
   confirm the series of the 3 November session in the source file.

4. **PGINVIT: source coverage fully reconciled; ingestion defect established.** The owner checked all 257 expected NSE sessions
   from 1 December 2025 through 14 December 2026 against the original daily Security-wise Price Volume files. PGINVIT appears in
   every file, consistently under series IV. There are no missing source records and no series change in this window. The legacy
   `app.py` ingestion path keeps only EQ rows, and the owner's upload workflow populated the database through it, so all 257
   records were discarded. This is an ingestion limitation, not a source-feed gap. PGINVIT is an InvIT unit (ISIN INE0GGX23010), not an ordinary equity share. Its instrument classification and series must
   be preserved, and delivery-related metrics must be appropriately qualified. The database remains unchanged pending the
   series-aware ingestion correction. This establishes that the 257 source records exist. It does not validate every OHLCV value,
   nor the suitability of PGINVIT's delivery fields for VSA interpretation.

**Combined finding.** Both DIACABS (EQ to BE) and PGINVIT (IV throughout) were lost to one design limitation on the `app.py`
ingestion path: it assumes every instrument of interest has series EQ. Both source-feed investigations are closed. The remaining work is an
engineering milestone, not a source investigation.

**Ingestion correction (required before freezing the 100-instrument dataset).** The `bars` table stores no series or ISIN,
and `metrics_v2.load_context()` defaults the series to EQ. Required: (a) store the NSE series with each bar; (b) admit
manually selected instruments whose series changes (for example EQ to BE), keeping their history; (c) qualify series-sensitive
metrics, particularly delivery, by series, so that a non-EQ series is not read as an EQ series. Removing the EQ filter without
(a) is rejected because it would introduce ambiguity. This change is to be made with regression tests and agreed before any
code or database change.

5. **Official NSE reference reconciliation.** Partly resolved. Confirmed against NSE circulars: DIACABS ISIN INE989C01038
   (CML75467, series EQ) and TMPV ISIN INE155A01022 (CML72968, series EQ). PGINVIT per the owner's filing (item 4). The
   other 96 selected names are not yet reconciled against the official NSE equity file.

6. **15 January 2026 static calendar.** Resolved in the engine. `HOLIDAYS_BY_YEAR[2026]` now includes 2026-01-15, and
   `HOLIDAY_SOURCES[2026]` cites NSE/CMTR/72260 as the amendment to CMTR71775. Four regression tests were added
   (`test_calendar_2026_01_15.py`). Two existing tests encoded the old calendar and were updated: the 2026 holiday count
   changed from 18 to 19, and the provenance-split fixture now skips 15 January. The full suite (256 tests) passes from a
   clean copy. The local `holidays` table row for 2026-01-15 is verified by the owner: the table holds 15 rows, and none of them has a stored bar.

**Status:** the addendum is not published and T0, T1 and T2 are not set. No Calibration v2 implementation or data
acquisition has begun.

## 13. EQ eligibility audit (diagnostic only; not a gate)

`eq_eligibility_audit.py` is a read-only, point-in-time screen. Its six stages are: series and instrument (EQ, ordinary
equity); closing price strictly above 100 on the last completed session on or before T0; liquidity over the previous 60
normal sessions (1 crore average, 50 lakh median, at least 54 traded sessions, with no-trade days counted as zero);
restrictions (PCA, BE, BZ, GSM and ESM exclude; ASM flags) and full-session circuit locks (two or more fail, one flags);
historical coverage; and identity (a shared ISIN is flagged for consolidation). Stages without reference data are
UNVERIFIED, never inferred.

Current limits:
- The stored bars contain no series, instrument, restriction, band or ISIN data. On the stored bars alone, stages 1, 4
  and 6 are UNVERIFIED for every security. Stages 2, 3 and 5 can be computed.
- Traded value is volume x close, an approximation. NSE traded value should replace it once stored.
- A single security master is accepted only as a snapshot, with a recorded caveat. A point-in-time run needs an
  effective-dated master.
- Pilot check (SBIN, SFL, T0 = 8 December 2026): both pass price, liquidity and coverage. Restrictions, locks and identity
  are UNVERIFIED because no reference data was supplied.
- A bug found and fixed in testing: the lock check indexed bar rows by name instead of position, which would have
  crashed on any stock with a band history.

Required inputs before the screen can produce a universe: the effective-dated security master (series, instrument,
restriction and ISIN, with effective dates), the daily price-band history (upper and lower limits), and NSE traded value.
T0 is an owner decision. The universe is not frozen. Layer 2 states remain descriptive.

**Decision (owner, applied):** the EQ, price above 100, liquidity, restriction and circuit screens are not mandatory in the
analysis engine. The owner selects stocks manually. The engine analyses each selected stock using its available history, and
reports VSA signals, structure, state and data-quality limitations. It does not reject a stock for price, liquidity, series,
surveillance or trading category. `eq_eligibility_audit.py` is a diagnostic that describes the selected stocks; nothing calls
it to filter. Calibration v2 uses an owner-selected sample: its conclusions describe that sample only, not the wider NSE
market. The protocol (section 9) and addendum (A1) record this scope, the selection rationale, survivorship, and any
pre-registered subgroup analyses. Ticker changes are still linked by ISIN, so one security is counted once.

**Review corrections applied to the diagnostic audit (eq_eligibility_audit.py):**
- Missing reference data is never a pass. A blank restriction is UNVERIFIED. An explicit NONE passes. A stock absent from
  the supplied master is UNVERIFIED, not FAIL. An unrecognised restriction code is UNVERIFIED.
- Data quality comes from the engine's own load_bars flags (clean, special, ohlc_valid, volume_valid, prev_mismatch). The
  audit keeps no second definition of clean data. An unclean session in the lookback makes liquidity and coverage UNVERIFIED.
- Labels are DIAGNOSTIC_THRESHOLD_NOT_MET, DIAGNOSTIC_UNVERIFIED, DIAGNOSTIC_REVIEW_FLAG and DIAGNOSTIC_CLEAR. No label
  says EXCLUDED, and none is an analysis-availability status.
- Tests: 23 in test_eq_eligibility.py, all passing.

**Follow-up work, recorded and not yet done:**
1. `metrics_v2.load_context()` defaults the series to "EQ" (line near 389) and does not retrieve the stock's actual series.
   A non-EQ stock can be analysed, and its delivery metrics could then be read as meaningful for EQ. The series must come
   from the security master, and delivery-based metrics must carry a metadata caveat for non-EQ series. This changes core
   engine behaviour and needs its own tests.
2. The legacy `app.py` filters imported data to EQ and excludes certain ETF-like symbols. That does not affect the core
   metrics or state engine. Owner-confirmed: the upload route calls `ingest()`, which applies the EQ filter. The owner's workflow used this
   path, so it explains the DIACABS and PGINVIT database omissions. The automatic NSE download route also calls `ingest()`.
3. Calibration v2 implementation has not started. The addendum (owner decisions) is still required before freezing.

**Second review corrections (diagnostic audit):**
- Stage 4b PASS now requires a band record for every lookback session. A lock found in the supplied records is still
  reported (FAIL for two or more, FLAG for one). Missing band records with no lock found give UNVERIFIED, and the count is
  reported as `band_records_missing`. No band file at all gives UNVERIFIED with the full lookback counted as missing.
- Stage 3 is UNVERIFIED while any lookback session is absent or unclean. The approximate figures are reported for
  information. Absent sessions are not counted as a basis for PASS or FAIL.
- Consequence: the 54-of-60 traded-session check cannot bind under the current rule. A clean, complete lookback always has
  every session trading. The check is kept, and it becomes meaningful only when a source-confirmed no-trade input exists.
- The test runner block is at the end of test_eq_eligibility.py, and the file holds 31 tests, all passing.

**Follow-up (not done):** a source-confirmed no-trade input, which would let an absent session be counted as zero where NSE
confirms it. Until then, liquidity cannot be decided for any stock with an absent lookback session.
Items 3 and the legacy app review remain separate follow-up tasks, as recorded above.

**Final diagnostic correction and closure of the eligibility audit workstream.** Stage 4b now requires, for every lookback
session, a band record and a valid OHLC bar before a no-lock PASS. Lock evidence is judged on the engine's `ohlc_valid` flag,
not on `clean`, because a lock is a price event. A volume or previous-close problem does not block a lock finding; it is still
reported under stages 3 and 5. A lock found on valid evidence is reported whatever the coverage. Missing or invalid bars and
band records, with no lock found, give UNVERIFIED, with counts reported as `band_records_missing` and
`ohlc_missing_or_invalid`. Tests: 36 in test_eq_eligibility.py, all passing, including a missing bar and an invalid OHLC bar
despite complete band records.

**Audit status: closed as a diagnostic.** It is not a gate and does not decide analysis availability. Its remaining limits are
those recorded above: traded value is an approximation, absent sessions need a source-confirmed no-trade input before liquidity
can be decided, and any classification is a snapshot unless an effective-dated master is supplied.

**Separate open tasks, not part of this closure:** the core-engine series default in `metrics_v2.load_context()`; and Calibration v2, which waits for the owner's addendum
decisions (ISIN-keyed stock list, rationale, survivorship and ticker-change notes, T0, T1, T2, and subgroups or "none").

**Reporting correction (final).** `ohlc_missing_or_invalid` is now computed from the bars whether or not a band file is
supplied. With no band file, `band_records_missing` is the full lookback and `ohlc_missing_or_invalid` is the true count of
absent or invalid OHLC bars. The Stage 4b decision is unchanged. Tests: 38 in test_eq_eligibility.py, all passing.

## 14. Series-aware ingestion: design stage, revision 3 (16 December 2026)

Revision 1 is archived as `SERIES_AWARE_DATA_MODEL_DESIGN_rev1.md` and is superseded; it carries a superseded banner.
Revision 2 is superseded by revision 3 (`SERIES_AWARE_DATA_MODEL_DESIGN.md`).

Revision 3 corrects the review findings. ISIN is filled by a separate, logged enrichment that runs only after verified
reference mappings exist and never overwrites an established value; NULL-versus-value is not a conflict. Row-level evidence
is kept in `bar_source_evidence`. Reset rules follow each metric's own window (daily 20 clean post-transition sessions, weekly
20 complete post-transition weeks with the transition week excluded and labelled, 250-session percentiles and beta with their
existing coverage). Layer 2 processes a transition before the usability check and closes every active unconfirmed candidate
that crosses it. `series_transitions` has a specified schema and derivation contract. Calibration excludes transition-censored
candidates from resolved outcomes and censors baseline observations by the same forward-window rule. Thirty-one tests are
specified.

Not frozen. Pending before freeze: the DIACABS source rows (62 BE and a representative EQ set, with original columns and file
names) and the 3 November 2026 file. No code or database change has been made.

## 15. DIACABS source check (16 December 2026)

Findings are in `DIACABS_SOURCE_CHECK_FINDINGS.md`. Verified from the supplied 64 daily files: complete coverage for 3 August to
3 November 2026; EQ on 3 August, BE from 4 August to 2 November (62 sessions), and EQ again on 3 November, confirmed from source.
BE and BZ report delivery as the placeholder `-` for every row, so the policy is `not_reported` (NULL, with delivery_status
`source_placeholder`), not `not_comparable`. The 11 September 2026 file is internally inconsistent: stored DELIV_PER runs about 5.9
percentage points above DELIV_QTY / TTL_TRD_QNTY on most EQ rows, affecting 98 of the 100 selected names that day. Delivery for that
session is withheld pending an NSE original. A daily delivery integrity check is added to the design (rev 3.1, tests 32 and 33).

Still open before freeze: the settlement meaning of BE/BZ delivery; the 11 September values; the review's boundary and failure
decisions (metric windows at transitions with unknown intervals, open identity or series conflicts, and migration failure
contract). No code or database change has been made.

## 16. Revision 3.2: delivery integrity contract (16 December 2026)

`SERIES_AWARE_DATA_MODEL_DESIGN.md` section 15 specifies the daily delivery integrity check: eligible rows, a per-row threshold of 0.5
percentage points, a file-level threshold of 1% disagreement, a minimum of 500 comparable rows, individual withholding of mismatched rows
in verified files, withholding that does not silently shorten baselines, and corrections recorded as new runs that keep the original
evidence. Eight tests are specified (34 to 41). The 1% and 500 values are proposals for owner confirmation before freeze. Still open: transition
intervals of unknown length, open identity or series conflicts, and the migration failure contract. No code or database change has been made.

## 17. Revision 3.3: clarifications before freeze (16 December 2026)

`SERIES_AWARE_DATA_MODEL_DESIGN.md` section 16 clarifies the delivery integrity contract and overrides section 15 where they differ:
the 1% and 500-row values are provisional operating thresholds, not calibrated; duplicate keys withhold every delivery row in the file;
all applicable file reasons are recorded and the most restrictive eligibility applies; each delivery field is classified separately, and a
single placeholder is treated as a partial row; ordinary unavailability and integrity withholding use separate reason codes; correction
activation is atomic and moves a data-version pointer last; and every comparable row records its actual difference. Tests 32 (amended) and
42 to 48 are specified. The design remains unfrozen, pending the transition, conflict and migration-recovery questions and the owner's
confirmation of the provisional values. No code or database change has been made.

## 18. Revision 3.4: clarifications before freeze (16 December 2026)

`SERIES_AWARE_DATA_MODEL_DESIGN.md` section 17 overrides sections 15 and 16 where they differ. The 1% alert is evaluated only with at
least 500 comparable rows; below that the rate is reported but not evaluated, and test 43 is corrected accordingly. A zero-row file has a
NULL rate and is withheld. Corrections activate by field group, so a delivery-only correction cannot change price or volume sources.
Integrity and ordinary coverage reasons can coexist and are both retained. A daily ratio requires both the eligible post-transition window
and the 16-of-20 delivery coverage, each with its own reason. Staged replacements are inert until approved. Tests 49 to 54 are specified.
The design remains unfrozen pending transition intervals, identity and series conflicts, migration recovery, and the owner's confirmation of
the provisional values. No code or database change has been made.

## 19. Revision 3.5: activation cross-check and version pointers (16 December 2026)

`SERIES_AWARE_DATA_MODEL_DESIGN.md` section 18 adds three rules. First, a delivery-only correction is checked against the active traded
quantity for every bar it would change. A bar whose volume differs from the active volume is blocked, because a delivery-only correction
cannot resolve a volume difference. A bar whose implied delivery percentage disagrees with the replacement's stored value beyond the row
threshold is blocked too. Activation is all-or-nothing. Second, ordinary coverage is counted over the ordinary population, which excludes
integrity-withheld sessions, so that both reasons are reproducible from stored counts. This counting rule is provisional. Third, each data
version records the field-group pointers it used, so historical results resolve their original sources. Tests 55 to 60 are specified.

Still open before freeze: unknown transition intervals; open identity or series conflicts; the migration failure and recovery contract; and
the owner's confirmation of the provisional values and the counting rule. No code or database change has been made.

## 20. Revision 3.6: per-bar manifests and volume checks (16 December 2026)

`SERIES_AWARE_DATA_MODEL_DESIGN.md` section 19 refines section 18. A data version now holds an immutable per-bar manifest, not four global
pointers, so results spanning many bars resolve each bar's sources. Unavailable active volume (missing, invalid, non-finite, zero or negative)
blocks activation with a recorded reason. The activation transaction re-checks the active volume hashes from the cross-check and aborts if any
has changed. An empty ordinary population is `not_applicable`, not a 0-of-0 pass. Atomicity is justified as keeping one approved correction
reproducible, not as requiring one source run per window. Tests 59 (amended) and 61 to 65 are specified.

Still open before freeze: unknown transition intervals; open identity or series conflicts; migration failure and recovery; and the owner's confirmation
of the provisional values and the counting rule. No code or database change has been made.

## 21. Revision 3.7: exact evidence references and manifest integrity (16 December 2026)

`SERIES_AWARE_DATA_MODEL_DESIGN.md` section 20 replaces run-level references in manifests with `evidence_id`s. Each field group points to one
exact evidence record, including the placeholder record for `not_reported` delivery, the enrichment record for an ISIN enriched from a
reference, and the replacement's record for an approved correction. The evidence table is append-only and forms a hash chain. The manifest
hash is defined over evidence content hashes, with canonical serialization and fixed ordering, and a verification procedure is specified.
The design states what the hash proves and what it does not: it detects change, but does not establish authenticity without external signing
or write-once storage, which is an owner decision. Tests 66 to 71 are specified.

Still open before freeze: unknown transition intervals; open identity or series conflicts; the migration failure and recovery contract; and the
owner's decision on external signing. No code or database change has been made.

## 22. Revision 3.8: evidence coverage, identity references, external checkpoint (16 December 2026)

`SERIES_AWARE_DATA_MODEL_DESIGN.md` section 21 overrides section 20. The evidence content hash now covers every field each field group uses,
including the OHLC fields, and the original row bytes are hashed so a verifier can re-parse them. Series and ISIN have separate references, and an
enrichment is recorded as its own evidence with its decision. The initial protection is an external checkpoint of the manifest hash and chain head,
outside the database; digital signing or write-once storage is an optional stronger control, to be decided against the project's publishing needs.
Each version records its chain head, and verification covers only the prefix up to that head. Decimal parsing, scale and normalization are specified so
independent runs produce identical bytes. Tests 69 (amended) and 72 to 77 are specified.

**Correction:** revision 3.7 wrongly described the thresholds and counting rule as owner-confirmed. They are endorsed as review recommendations, and
owner acceptance is pending.

Still open before freeze: unknown transition intervals; open identity or series conflicts; the migration failure and recovery contract; and the owner
decisions in section 21.7. No code or database change has been made.

## 23. Operational design, revision 3.9: first milestone (17 December 2026)

`OPERATIONAL_DESIGN_REV3_9.md` (now revision 3.10) governs the first implementation milestone. It is deliberately narrower than the revision 3 series
documents. It covers series-aware ingestion, uncertain and exact transitions, conflicts recorded without overwrite, Delivery handled as
missing (never zero), a quarantine for the known 11 September 2026 Delivery issue, lifecycle outcomes that are unavailable across an
unresolved transition, and a copy-based migration that recovers by restoring an untouched backup. Hash chains, manifests, external
signing and advanced correction machinery are deferred. The narrowed set is 14 tests (revision 3.10 adds test 14, unknown series), against the 77 earlier specifications. Revision 3.10 quarantines the 11 September Delivery issue by trade date, makes unresolved conflicts block dependent outputs, excludes single-series transition weeks from baselines, and limits the meaning of "exact".

Status: for review. Implementation is not authorised. No code or database change has been made. Calibration v2 is unchanged.

## 24. First milestone: implementation on a working copy (17 December 2026)

Implementation was authorised. It followed test-first: the 14 tests in `milestone1/test_milestone1.py` were written against a skeleton
module and shown to fail before any implementation (14 errors). Then `milestone1/milestone1.py` was implemented.

Results:
- Unit tests: 14 of 14 pass (`milestone1/test_milestone1.py`).
- DIACABS acceptance: 21 of 21 checks pass on a working copy built from the 64 supplied source files, filtered to DIACABS and two control
  stocks (SBIN, SFL) (`milestone1/acceptance_diacabs.py`). The real database was not touched.
- Two acceptance expectations that were first written incorrectly were corrected: the 10 August week is an ordinary BE week, since the transition
  was on 4 August, and the 2 November week is the mixed transition week. The code was right in both cases.
- One failing check and one always-true check were found in the acceptance script and corrected before the run was counted.

Limits, stated plainly:
- Test 11 is verified at the gate level (`candidate_outcome_status`). It is not yet integrated into the state engine's replay.
- Test 12 verifies that a discarded working copy leaves the backup unchanged and that a fresh copy restores. It does not run a failing migration step.
- The legacy `app.py` `ingest()` was read, not executed. Reading shows two defects: an `ON CONFLICT ... DO UPDATE` that silently overwrites stored
  prices and volume, and a `COALESCE` that keeps an old Delivery value when a new one is a placeholder. The new module does neither.
- The milestone module does not yet apply the file-level 1% and 500-row checks, which remain deferred by design.
- Nothing has been run on the real `vsa.db`. A dry run needs a copy of that database, which has not been supplied.

Remaining before the real database is considered: a dry run on a copy of `vsa.db`, reconciliation of the selected instruments against their source
files, the owner's review of the working-copy result, and a separate decision to migrate. Calibration v2 is unchanged.

## 25. First milestone: review gaps addressed (17 December 2026)

The read-only review found gaps the prototype's tests did not exercise. Each was reproduced first with a targeted test (nine tests in
`milestone1/test_milestone1_gaps.py`, nine failing on the prototype), then fixed in `milestone1/milestone1.py` (revision 2).

Fixed:
- Existing NULL-series rows are filled from a matching source row, with the fill recorded in `enrichment_log`. Known values are never overwritten.
- Transitions are exact only between known-series observations with no missing expected session and no unknown-series bar between them.
  Otherwise they are uncertain, with the basis recorded (`missing_sessions:n`, `unknown_series_sessions:n`).
- The daily gate requires every expected session in the window to have a clean bar, and it withholds for any transition or uncertain
  interval overlapping the window. Conflicts withhold only the measures they affect (series and volume affect both; delivery-only conflicts
  affect only the delivery measure).
- Delivery is withheld for a series or volume conflict, an invalid value, a partial placeholder pair, or an unknown series.
- Lifecycle interruption tests overlap with the whole uncertain interval (last known old session, first known new session).
- The raw placeholder token is stored beside the bar (`deliv_qty_token`, `deliv_pct_token`).
- The DIACABS acceptance script takes its input from `--zip` or `BARANALYSIS_SOURCE_ZIP`, and exits 1 on any failed check. A forced failure
  was run to confirm the exit code.

Results: 23 of 23 unit tests pass (14 original, 9 gap tests). DIACABS acceptance: 21 of 21 checks pass on the working copy.

Still not done, and stated as limits:
- The lifecycle gate is not connected to the state engine's replay. It is a function, not yet an integrated behaviour.
- Identity is symbol-level. ISIN verification is not implemented, so an exact transition is exact at symbol level only.
- Migration failure is not injected into a migration step.
- The legacy `app.py` ingest path is read, not executed, and remains separate.
- The real `vsa.db` has not been exercised. A dry run needs a copy of that database.

No change has been made to the real database or to the repository.

## 26. First milestone: review issues and dry run on a copy of vsa.db (17 December 2026)

Three review issues were addressed and tested:
1. Import order. Existing rows are compared on price and volume before any Delivery or series is filled. A row fills NULL values
   only when its core fields match the stored bar. A row that disagrees, or lacks core fields, fills nothing; the reason is logged
   (`enrichment_log`, field `*`) and each disagreement is a conflict.
2. Engine rules. The daily gate uses the engine's own `load_bars` clean flags, and the engine's holiday set. Special sessions are not
   counted in baseline windows, as the engine does. A window with an unclean bar, a missing expected session, or an unknown series is
   withheld.
3. Delivery validation. A numeric pair is classed `ok` only if it is finite, non-negative, DELIV_PER is in [0, 100], DELIV_QTY does not
   exceed a positive traded quantity. Other classes are stored missing with their raw tokens and are never shown.

Lifecycle is connected to replay. `state_engine.py` now processes series boundaries before the usability test. An open candidate opened
on or before a boundary's old session is closed as SERIES_TRANSITION with no outcome, even if the boundary day is unusable, and no
candidate opens inside a boundary interval. Databases without `series_transitions` replay exactly as before.

Tests: 288 pass from a clean copy of the outputs (the full existing suite, the 37 milestone tests and 3 lifecycle replay tests).
DIACABS acceptance: 21 of 21 on the revision 3 module.

Dry run on a copy of vsa.db (the uploaded archive was not modified):
- Backup taken with the SQLite online backup API. Its content matches the extracted database (content hash equal). The file hash differs
  because the backup rewrites bytes, not content. The working copy was migrated, never the original.
- The 64 supplied daily files (whole-market, 3 Aug to 3 Nov 2026) were imported: 57,603 rows inserted; 162,460 matching rows enriched.
- No legacy non-NULL value changed (0 of the legacy values). Row count rose by exactly the inserted count.
- DIACABS: 62 BE sessions present with missing Delivery; exact transitions on 4 Aug and 3 Nov; 3 Aug and 3 Nov EQ.
- 11 September 2026: Delivery shown for none of 3,485 symbols. Price remains available.
- Six conflicts, all one event: IIFL on 16 Sep 2026, where the source file carries a second row under series T0. The stored EQ bar is kept
  and its outputs are marked under review. Same-day multi-series rows cannot be stored under the current (symbol, date) key. This is an open
  design point.
- 38 uncertain transitions, all from missing expected sessions (no unknown-series basis).
- Engine state tables (state_events_v3, outcome_ledger_v2) are identical to the backup. Integrity: ok.

Owner decision, not applied: 462,121 bars still have NULL series, because the source files cover only 3 Aug to 3 Nov 2026. On the latest
session the daily gate withholds 2,684 of 2,800 symbols for unknown series in the 20-session window. Sensitivity on a scratch copy: backfilling
legacy NULL series as EQ would allow 2,684 symbols. That backfill is justified only if the owner confirms that every legacy row came through
the EQ-only ingest path. The decision is open.

Limits: the lifecycle replay runs on real data but takes about 21 seconds per symbol, so a full-universe replay needs planning. The replay uses
the current rules version (3g), while the stored events are 3e; they are not reconciled here. Identity is symbol-level. The app import path
remains separate.

Not done: the real vsa.db has not been migrated, and no repository change beyond the outputs listed has been made.

## 27. EQ-only primary scope and as-of replay (17 December 2026)

Replay look-ahead fixed: `state_engine.py` applies a series boundary only when its first new-series observation is on or before the replay's
`as_of` date. Tests show that a later boundary does not change an earlier replay, and an earlier-revealed boundary applies. Lifecycle, milestone 4
and state engine tests pass (41).

Scope change (proposed, in `OPERATIONAL_DESIGN_REV3_11.md`): the primary analysis is EQ-only. Non-EQ observations are not written to bars; they are
recorded as interruptions, which are shown in stories, baselines restart after EQ resumes, and candidates spanning them are INTERRUPTED with no outcome.
DIACABS acceptance is rewritten accordingly: the 62 BE sessions are recognised as an interruption, not imported.

Provenance check: the legacy database contains 88 ETF-like symbols (3,943 rows) that the legacy `is_equity` import rule would have excluded. Legacy
rows therefore cannot be shown to share one origin. No bulk EQ backfill is justified; backfill only per-row evidence.

Open: owner acceptance of EQ-only scope; IIFL primary series or key; retirement or constraint of the legacy `app.py` ingest path; per-row import
timestamps to close ingestion-time look-ahead. The real database remains unchanged. Revision 3.10 remains the record of the earlier scope.

## 28. Revision 3.11: review clarifications (17 December 2026)

Revision 3.11 section 13 states two rules before acceptance. Simultaneous series: a non-EQ row creates an interruption only when no eligible EQ row
exists for that session; with both present, EQ is the proposed primary, the alternate is preserved, and the session is under review. Baseline counting:
a baseline is the N normal sessions immediately before the measured session, as the engine defines it, and the resumption session counts as the first
post-return session. For DIACABS the first comparable daily ratio is 3 December 2026; 2 December is withheld.

The milestone daily gate now follows the engine's convention (prior-session baseline, clean measured session). Three tests were corrected to that
convention, each keeping its original check. 29 milestone unit tests pass. The interruption table, EQ-only ingestion and baseline restart remain future work,
and the author's 41-test figure was not independently re-executed. Status: design candidate, not authorised for the real database.

## 29. Gate boundary and 3 December evidence (17 December 2026)

The daily gate now checks the measured session's series and requires every baseline session to share it. A transition beginning on the measured session
is inside the check. Focused tests cover the first new-series session, resumption, a same-series control and an unknown measured series. 84 tests pass from a
clean copy of the outputs folder.

For DIACABS, the 3 December 2026 first ratio is conditional: 20 baseline sessions are present and clean, but only 3 November has known series. Acceptance
(`acceptance_dec3.py`) fails until source evidence for 4 Nov to 2 Dec is supplied. No real-database change has been made.

## 30. Session type, EQ scope and Delivery as independent verdicts (17 December 2026)

The daily gate now returns separate price/volume and Delivery verdicts with reasons, plus observations. Session type: the measured bar and the ordinary
baseline must be normal; non-normal bars outside the baseline are visible observations, not withholding. EQ primary scope is supported by a `require_series`
parameter that the future EQ-only pipeline will set. Delivery follows the 16-of-20 ordinary rule over non-integrity sessions; integrity problems are reported
separately and never withhold price or volume. Nine focused tests check the reason for each case. 93 milestone, gate, lifecycle and engine tests pass from a
clean copy of the outputs folder.

Finding for the owner: under this reading, 3 December 2026 is still withheld, but only for unknown series. The 8 Nov Muhurat is an observation, not a blocker.

## 31. Gate v4: Delivery dependencies, fail-closed validity and later conflicts (17 December 2026)

The gate checks each selected baseline bar's engine session type explicitly. The Delivery verdict's dependencies are stated: normal sessions, known compatible
series, valid volume, no series or volume conflict, complete baseline, valid measured Delivery pair, and no open integrity problem, and not the OHLC clean flag.
Integrity withholds the ratio and suppresses the ordinary coverage calculation; coverage is computed only when no integrity problem is open. Delivery is fail closed:
an unrecognised status, or `ok` with invalid numbers, is not shown. The importer compares Delivery fields independently, so a later placeholder or invalid value is a
recorded conflict and never erases a stored numeric value. Display uses the agreed reader wording and ignores OHLC validity.

Verification: 52 gate and importer tests pass, and 103 milestone, gate, lifecycle and engine tests pass from a clean copy of the outputs folder. The DIACABS acceptance
passes 21 of 21. The 3 December check still withholds for unknown series. These are the author's results; this round was executed locally, and the commit should be
regenerated from `outputs/milestone1/`. The EQ primary-scope default and the EQ-only ingestion remain future work.

## 32. Targeted fixes and the EQ-only flow specification (17 December 2026)

Early-return reasons, a tolerance-based Delivery percentage policy (0.05 pp, inclusive boundary, both source values preserved), mismatch as an integrity problem,
and the display-versus-rolling separation are in place. The rolling verdict is independently withheld on insufficient history while the individual observation
displays. 109 milestone, gate, lifecycle and engine tests pass from a clean copy of the outputs folder; DIACABS acceptance passes 21 of 21. These are the
author's results executed locally; the commit should be regenerated from `outputs/milestone1/`.

`acceptance_eq_flow.py` specifies the EQ-only flow and currently passes 0 of 7 steps. Interruption recording, EQ-only ingestion, the interrupted lifecycle status and
baseline restart are future work. The real database remains untouched.

## 33. Gate stabilisation complete; EQ-only flow is the next milestone (18 December 2026)

`test_gate_v6.py` adds five tests: an independently ingested mismatched baseline row, with no separate conflict, withholds rolling Delivery while price and
volume stay available; tolerance cases with extra decimals (just above, just below, and six-place rounding at the boundary); and a valid stored observation
followed by a later mismatched source, where the stored values are kept, the disagreement is recorded with both run identifiers, Delivery display is withheld, and
price and volume remain. Test count from a clean copy of the outputs: 114 across the milestone, gate, lifecycle and engine modules.

Gate stabilisation is accepted as complete. Next milestone, in order: create `series_interruptions` with preserved source evidence; EQ-only ingestion by default;
simultaneous EQ and non-EQ handling with preserved alternates; interruptions connected to `state_engine.replay()`; Daily and Weekly baseline restart; the EQ-flow
acceptance exercising the real implementation; and a repeat dry run on a fresh working copy. The 19 DIACABS baseline sessions still need series provenance before the
3 December ratio can be accepted. The real database stays untouched.

## 34. EQ-only flow implemented on a fresh working copy (18 December 2026)

Implemented, with tests: EQ-only ingestion by default (`DEFAULT_PRIMARY_SCOPE = "EQ"`); non-EQ rows kept as evidence in `non_eq_observations`
with their run and row hash; interruptions derived only for securities with prior EQ history (`series_interruptions`, status open or closed; never-EQ
securities are `out_of_scope` and excluded); same-day non-EQ alternates kept in `same_day_alternates` with the EQ bar as primary and the session under
review; gate checks for interruptions overlapping the baseline or measured session and for alternates in the span; replay closes candidates opened before
an interruption as INTERRUPTED with no outcome and blocks openings inside it; the gate fails closed on an older schema. The superseded all-series mode
(`primary_scope="ALL"`) is kept explicit for the older tests and the superseded DIACABS script.

Acceptance (`acceptance_eq_flow.py`, fresh working copy from the 64 supplied source files): 9 of 9 evidenced steps pass, exit 0. Two steps are deferred to
later data: the 3 December ratio (needs EQ evidence after 3 Nov, and 19 baseline provenances still open) and the story step (outside this milestone).

Dry run on a fresh copy of the untouched backup: legacy values unchanged; 3,524 EQ-only rows added; DIACABS BE sessions absent from primary bars and kept as
62 evidence rows; one closed DIACABS interruption (BE 4 Aug to 3 Nov, last EQ 3 Aug); one same-day alternate (IIFL 16 Sep, T0); 0 conflicts; 0 of 2,637 EQ symbols
show 11 September Delivery; integrity ok; engine state tables identical. Derived interruption tables were rebuilt from the retained evidence after the
out-of-scope rule was applied, without re-import.

Open: 155 open interruptions across the market, with 32 closed, from the derived rebuild, still need review of their evidence before any story relies on them.
Interruption recording for a security's full history, and the story layer, remain outside this milestone. Test count from a clean copy: 123 passing. The snapshot
in `outputs/repo_snapshot/` contains the tested files with SHA-256 manifest. The real database remains untouched.

## 35. EQ-only review corrections (18 December 2026)

Replay is as-of aware for interruptions. An interruption counts as known at an as-of date only if its start is on or before that date, and its resumption counts
only if the resumption is on or before that date; otherwise it is open as of that date, even when the complete database records a closed interval. An as-of
date with no primary bar (inside an interruption) uses the last primary session for the weekly summary, and the event is recorded at the as-of date. Regression
tests (test_eq_enforcement) cover: an as-of date before the interruption (no effect); an as-of date inside an interruption that is closed in the complete database
(INTERRUPTED, no outcome); an as-of date after resumption (INTERRUPTED, no outcome, no confirmation or failure); and a database that has not yet loaded the resumption
(same result as the complete database as of the inside date).

EQ-only is enforced by default. The gate requires series EQ unless the caller passes `require_series` explicitly; replay walks EQ bars only unless `primary_scope="ALL"`
is passed. A database that already holds non-EQ bars is not replayed on those days and the gate withholds BE windows and measured sessions (tested). Out-of-scope interruption
records are excluded from replay and from the gate, and their cause now reads `non_eq_only_no_verified_prior_eq`, because the evidence does not prove the security was never EQ.

Acceptance (`acceptance_eq_flow.py`, fresh working copy): 12 of 12 evidenced steps pass, including as-of checks at 1 Sep and 3 Nov. Two steps are deferred to later data.
The acceptance does not itself assert lifecycle outcomes, because the fresh DIACABS copy holds no candidate; those outcomes are asserted in test_eq_enforcement with
fixtures that contain a genuine interruption gap.

Snapshot: `outputs/repo_snapshot/` contains 62 files with SHA-256 manifest, rebuilt after removing stale duplicate copies. 138 tests pass from inside it.

Known limits, not closed here:
- Metric baselines (`compute_layer1`, which uses `load_bars`) still read every stored bar. The EQ rule governs the replay day list and the gate, not the metric engine's input. A database holding non-EQ rows can therefore still influence metric values computed inside replay until the metric engine is scoped as well.
- Weekly interruption restart is not implemented and is not verified. Weekly restart remains unverified.
- The 155 open and 32 closed derived interruptions remain provisional, and they stay out of Market Stories until their evidence is reviewed.
- The 3 December ratio remains unaccepted. The real database remains untouched.

## 36. Metric inputs scoped to primary EQ (18 December 2026)

The metric engine's input is now scoped. `load_bars` and `compute_layer1` accept `primary_scope`. In EQ scope they read verified EQ bars only, from the
current primary segment, which starts at the latest EQ resumption known by the date. The engine's own default stays all-series for existing callers. The
state engine (replay, state summary, grounding and ledger forward sessions) and the gate pass EQ by default, and an explicit `primary_scope="ALL"` is the override.

Proofs (test_metric_scope): a non-EQ bar stored on an interruption session changes no EQ metric value, no replay event and no gate verdict; the same bar does change the
all-series metric, so the invariance is not vacuous. The weekly baseline restarts after an observed interruption: it never starts before the resumption, the partial
resumption week is excluded, and the first post-return baseline week is the following Monday. An all-series baseline does reach back across the gap (sensitivity).

Gate: a stored non-EQ bar is treated as absent in the EQ window, so it cannot change the verdict; unknown-series rows stay reported as unknown.

Evidence review (provisional): the 155 open interruptions all have their last known EQ session between August and November 2026. The open state means only that no known EQ
bar follows it in the loaded evidence. Legacy rows with unknown series could contain a later EQ resumption, so open records are unverified and stay out of stories. The
32 closed records resume on known EQ bars. Observed series are mostly BE and BZ for the open and closed sets; out-of-scope records are mostly SM, GS, ST and GB and do not
show a verified EQ history.

Status: 189 tests pass from a clean snapshot; EQ-flow acceptance 12 of 12 evidenced steps, 2 deferred. Not closed: the 3 December ratio (19 unknown-series sessions); the
open-interruption evidence; the weekly gate and story layer; and Market Stories. Replay results remain working-copy observations, not accepted Market Stories. The real
database is untouched.

## 37. Ledger across interruptions and full run on paused dates (18 December 2026)

Two defects reproduced and fixed. First, the ledger loaded only the current EQ segment, so a pre-interruption event after resumption was reported as skipped
("not a usable session"). The forward-session loader now reads the full primary history (`history="full"`), so earlier events keep their own forward sessions.
A forward horizon that would cross an observed interruption is skipped and named, so no outcome is read across a gap that is not in the primary history.
Second, the full run failed on a paused date, because the ledger loader required a bar on the as-of date. The loader now accepts `day_required=False` for the ledger,
so the run completes on a date inside an interruption, and the interrupted state and prior evidence remain in the event log.

Tests (test_ledger_interruption): pre-interruption horizons 1, 3 and 5 are kept and horizon 10, which would cross the interruption, is skipped with its reason; the full
run on a paused date succeeds, keeps the candidate evidence and records the interruption; and a paused run on a database without the resumption gives the same events as
the complete database. 192 tests pass from a clean snapshot. The EQ-flow acceptance passes 12 of 12 evidenced steps.

Still open: gate and story-layer integration checks for weekly restart; explicit EQ selection at every entry point, since the metric engine default remains all-series
for existing callers; the 19 DIACABS sessions with unknown series, which keep the 3 December ratio unaccepted; and the 155 open interruptions, which stay unverified. The
real database is untouched.

## 38. Explicit EQ scope at the entry points (18 December 2026)

Every non-test caller of the metric loader, replay, run and the ledger builder was checked. Entry points on the EQ workflow now carry their scope explicitly:
the calibration session list follows the replay's primary scope (previously it read all series while its replay read EQ, so the two could disagree); the state-and-ledger
`run()` passes one scope to replay, the ledger builder and grounding; the ledger builder and grounding take the scope as a parameter. The coverage audit and the eligibility
diagnostic read every stored row by design and say so explicitly. The legacy metric CLIs (`metrics.py`, `weekly_metrics_update.py`, the `metrics_v2` command line) are outside
the EQ workflow and still default to all series; they should not be used for EQ analysis.

Tests: a calibration session-list test with a sensitivity check. 193 tests pass from a clean snapshot; EQ-flow acceptance 12 of 12 evidenced steps, 2 deferred.

Still open: gate and story-layer integration checks for weekly restart; the 19 DIACABS unknown-series sessions, which keep the 3 December ratio unaccepted; the 155 open interruptions,
which remain unverified; Market Stories, which are out of scope. The real database is untouched.

## 39. Weekly gate integration on the EQ path (18 December 2026)

`gate_weekly` now exists, so weekly restart is checked at the gate, not only in the metric engine. It withholds the weekly verdict when the candle is in progress or
its data are incomplete; when an observed interruption overlaps the week (a resumption week is a mixed-series week); when the weekly baseline is not established from
complete post-return weeks; and when an interruption overlaps the baseline window. Each withholding carries its reason.

Tests (test_gate_weekly): the resumption week is withheld; a Tuesday in progress is withheld; an early post-return week has no established baseline; a later complete week
is allowed with a baseline that starts on or after the resumption; and an all-series sensitivity check shows that the unscoped baseline does cross the gap while the EQ
restart does not. 198 tests pass from a clean snapshot; the EQ-flow acceptance passes 12 of 12 evidenced steps.

Still open: the story layer (not built); the 19 DIACABS unknown-series sessions, which keep the 3 December ratio unaccepted; the 155 open interruptions, which remain
unverified and out of stories. The real database is untouched.

## 40. Open interruptions split by cause (18 December 2026)

Of the 155 open interruption records (fresh working copy, derived from the retained evidence):
- 68 have stored unknown-series rows after their start. Those rows could contain an EQ resumption that the EQ-only evidence cannot see. These records are unresolved, not
  open-ended: their status depends on legacy series that are not yet established.
- 87 have no stored rows at all after their start. They are open only because the evidence ends there. Nothing shows a resumption, and nothing shows that trading continued.

Neither group is evidence of an ongoing interruption. Neither may be used in a Market Story. Resolving the 68 requires per-row series provenance for the legacy unknown-series
rows; resolving the 87 requires later source data. The 32 closed records resume on known EQ bars and are the only interruptions with a verified end in the evidence.
