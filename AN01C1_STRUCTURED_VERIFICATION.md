# AN-01C.1 — Structured claim verification contract

**Owner-approved freeze, 31 December 2026.** Applies to the AN-01 qualification of BarAnalysis. This document amends the approved AN-01B reference contract and AN-01C Daily and Weekly prompts. It is the governing delta to the earlier text-only claim contract. It does not authorize changes to metrics, State Engine 3g, database schema, default reader or provider configuration.

## 1. Frozen inputs and denominator

18 views (7 primary, 11 supporting). Required strict improvement on 01, 02, 06, 08, 09, 10, with no regression elsewhere. Historical v2 failures remain separate controls. Case 11w is a WTD projection of 11b, not another replay. Case 12 alone supplies full comparative Weekly evidence. The four complete comparative-volume Weekly views remain 12, S13W, S14W and S15W. All nine unavailable comparison-field targets belong to S13W, S14W and S15W, three each. No changes to the case population or evidence hashes.

Approved source artifact: AN01B_C_Review_Pack.zip revision 1, SHA-256 480e53ded4b5d9b7004933f1cb06d81709f8210f75bce16979eabbe791ac1800. Individual file SHA-256:

- AN01B_Case_Manifest.json: d4add55dfb636ed49cb2dba2767c20d150e244503978d41cb1a44a0eecfab2e4
- AN01B_Permitted_Refs.json: c9ce9fdcc5f570970096a35d7054fd42edd0ea69126cda7eb1fb80769d0e2a7d
- AN01C_Daily_Prompt.md: b9d684130d5e01408c2821907a1a3999fffffee4c9f30f341096b4f3b8b0d755
- AN01C_Weekly_Prompt.md: 3dd1bd3e204339fee6e9f401df49f2efbbcebe8e741ca15ef2ec78e789f38ba5

At qualification record per-file source hashes and local modifications, prompt version/hash, evidence hash, and validation version. AN-01F checks model identity storage against the actual report schema and reuses G2.9 freshness/reuse; no schema change without separate approval.

## 2. Claim shape

Return exactly one JSON object containing a claims array. Require 3–12 claims, all three sections nonempty, a maximum of 55 words per claim and 280 total. Count by whitespace splitting claim text only. Each claim has section, text, claim_type, evidence_refs (nonempty list of exact strings from the selected view's permitted_refs), and the following type-specific structured fields. Reject wrong or missing required types, unknown claim types, prohibited categories, and conditional-field contradictions.

| Claim type | Additional fields |
|---|---|
| numerical_observation | value_ref, value (one finite numeric value, or exact date when applicable), unit |
| structural_observation | left_ref, relation (above, below, between), right_ref for above/below or low_ref and high_ref for between |
| lifecycle_status | replay_state; when events_present, event_index, candidate_id, event_date, status, level are required; when verified_empty or unavailable they are absent |
| provisional_interpretation | no additional fields |
| conditional_watch | level, source_ref, condition (support or challenge), relation (close_above or close_below) |
| withholding_disclosure | gate_ref, comparison_label, canonical_reason (string or null); target_ref required for an individually withheld comparison under an open general gate |

All structured ref fields must occur in evidence_refs. Numerical observation has exactly one asserted value, no values array. value_ref must carry the appropriate unit and admissible observation use; the remaining numerical-claim refs are context and must pass exact allowlist membership and view scope. Null is never a numerical observation, even as context when a ref is withholding_disclosure_only. For other claim types, every ref must satisfy its compatible use, including special restrictions below. One lifecycle event per claim; several event claims may be included when relevant. The validator does not require every historical event to be narrated.

Sections: where_story_stands, what_remains_open, what_to_watch. Route disclosure claims to what_remains_open and conditional watches to what_to_watch. On clean views an eligible lifecycle or supported provisional unresolved observation can fill what_remains_open. Do not fabricate a disclosure or force filler.

## 3. Reference and use compatibility

The sole naming scheme is the approved facts-relative path or dated composite selector, as listed in the machine-readable permitted_refs. No aliases, dynamic path evaluation or unavailable numeric substitutions. The trusted case-bundle projection contains all validation inputs and is derived outside the validator from the approved hash-bound captured evidence. A model output cannot supply or change this bundle. The full raw evidence JSON is not required by validate().

| Claim type | Compatible use tags |
|---|---|
| numerical_observation | observation, individual_session_in_weekly_path (value_ref only, contextual refs as in §2) |
| structural_observation | observation, individual_session_in_weekly_path, structural_observation |
| lifecycle_status | lifecycle_status |
| provisional_interpretation | interpretation, individual_session_in_weekly_path, structural_observation |
| conditional_watch | watch |
| withholding_disclosure | withholding_disclosure, withholding_disclosure_only, structural_observation |

The precise specialized rules override any broad compatibility entry. individual_session_in_weekly_path is eligible only in Weekly views for individual session descriptions or synthesis, never as a Weekly ratio. A claim citing only those refs may not describe a prior-20-week or vs-prior-weeks comparison. Do not blanket-reject Daily period terms in a Weekly story when clearly describing an eligible Daily observation. withholding_disclosure_only is eligible exclusively as an individual disclosure target (also in that disclosure's evidence_refs); it is never a numerical assertion or contextual comparison. structural_observation use licenses availability/structural context, not numeric assertions about Boolean or string flags. The numeric structural relation must use comparable raw numeric observations with compatible units. Availability flags may support disclosure or provisional context, and are not themselves ordered prices.

Daily excludes wk_* and Weekly gate refs. Weekly excludes Daily top-level ratios and Daily gate refs. Dated selectors in wk_daily_summary are allowed in Weekly only. The 737 entries include 81 individual_session_in_weekly_path, nine withholding_disclosure_only, and three structural_observation tags (tag counts may overlap with other uses).

## 4. Trusted bundle additions

Each case bundle contains case_id, symbol, view, cutoff, permitted_refs, reference_metadata, manifest flags, evidence_hash, and the following explicit metadata. The projection must retain raw values, units and uses. Gate identity comes from the captured gate name/scope, not from matching reason text or guessing availability-array indices.

```json
{
  "gate_state": {
    "daily_price_volume_open": true,
    "daily_delivery_open": true,
    "weekly_gate_open": true,
    "weekly_fields_present": {
      "wk_range_ratio": true,
      "wk_volume_ratio": true,
      "wk_delivery_qty_ratio": true,
      "wk_delivery_pct_median_20": true
    },
    "week_status": "complete",
    "weekly_candle_available": true
  },
  "replay_state": "events_present",
  "lifecycle_event_count": 1,
  "gate_reason_refs": {
    "daily_price_volume": null,
    "daily_delivery": null,
    "weekly": "story_evidence.weekly_gate.reasons",
    "availability_gates": []
  }
}
```

Illustrative values only. gate_reason_refs contains exact view-eligible reason paths or null for non-applicable/uncited gates. Availability aliases need a deterministic scope/name mapping derived from the original capture, with each gate's associated refs (including applicable availability reason ref) explicit in the bundle. A reason-list path refers to the list itself, not a fictitious element of an empty list. week_status is complete or week_to_date for these views. replay_state is events_present, verified_empty or unavailable. For unavailable the count is null, not zero; verified_empty is zero. In the frozen set replay is verified for all 18 views. If a future unavailable bundle admits a lifecycle disclosure, a distinct null-valued lifecycle list ref with lifecycle_status use is required, rather than fabricating an event. This is a synthetic negative/positive branch for AN-01D, not a nineteenth qualification case.

Validate bundle consistency before validating claims: unique and exact metadata refs, value/unit/uses present, recognized nonempty uses, view isolation, manifest agreement, finite numeric values where applicable, replay list/index/count consistency, and accurate gate/scope/field eligibility. An open general gate does not imply every field is present. Present flags must agree with numeric eligible refs for the requested view; unavailable individually withheld fields in Weekly under open gate must be null disclosure-only refs. Non-applicable gate flags are metadata, not disclosure obligations. Fail closed with E_BUNDLE_INVALID. Report any inconsistency of the frozen set as an AN-01B defect, without dropping or silently correcting a case.

## 5. Deterministic validation

- Numeric value and unit: compare value to its source using the captured display precision. INR, percent (including percent of range), multiple use two decimals, dates/categorical values are exact, event level equality at two decimals. Reject Boolean as numeric or nonfinite values. Compare rounded values using one documented, deterministic rounding policy consistent with the existing display formatting. Numeric assertions and watch levels use the same policy. Structural relations compare raw reference values: above is strict greater, below strict less, between strict interior. Wrong or incompatible comparisons are errors. Do not derive missing ratios or new levels.
- Conditional watch: level equals the rounded source_ref value, with watch use, INR eligible observed level, permissible relation and condition. No prediction or invented threshold. If no eligible level exists in a future case, the earlier qualitative-watch allowance requires a separately defined qualitative form before admission; all frozen views have eligible levels.
- Lifecycle: events_present binds exact story_evidence.lifecycle_events[i], matching candidate identity, event date, status and level. verified_empty requires the empty list ref and text stating no qualifying candidate, without event fields. unavailable requires unavailable wording and no invented candidate. At least one lifecycle_status claim is required for events_present and verified_empty. An unavailable replay may omit it. No "no qualifying candidate" when unavailable and no "unavailable"/"not verified" for a verified-empty replay.
- Withholding: Daily price/volume and delivery gates only on Daily, Weekly gate only on Weekly. Each applicable failed gate must be disclosed through a reason ref mapped to that gate; a matching string in an unrelated gate does not count. canonical_reason must equal one complete supplied reason string (or single supplied string) and be quoted, without implying other causes. For Weekly with general gate open, disclose every individually null comparison field using target_ref and matching weekly reason-list ref. With empty reason list and no applicable canonical availability reason, set canonical_reason to null and include the exact approved phrase "comparison unavailable; specific reason not supplied". Never infer a reason or use a null as a number. If any applicable canonical reason exists, quote it. Canonical reasons are verified against the entire applicable gate mapping, not merely the selected empty reason list. The hash-bound projection of field-specific canonical Layer 1 notes remains separate.
- WTD: distinguish available WTD candle from unavailable candle; withholding of completed-week comparisons is not candle unavailability. Preserve observed eligible Weekly path.
- Minimum guards: scan prohibited institutional/intent, prediction, unestablished lifecycle terms and obvious timeframe conflicts in context. Daily claim must not cite Weekly fields or describe 20-week / prior-20-week / week-to-date as Daily scope. Weekly comparison must not be described as a prior-20-session comparison; distinguish individual session path. Date scan covers ISO dates in claim text and structured fields, cutoff inclusive. Validate numerical claim text contains its declared value or two-decimal rendering as a whole numeric token, allowing conventional grouping and sign; reject the same numeric token suffixed by percent when declared unit is multiple. This is a minimum prose-number guard, not a full prose parser. Use a dedicated E_VALUE_MISMATCH or E_UNIT_MISMATCH for its targeted defects. Exact guard terms, documented rounding and negative tests are implementation details, not a new analytical threshold.
- validate(output, case_bundle) returns (ok, list[ValidationError]) without editing the input. Reject whole output on any error. The future caller persists rejected responses and error codes, serves labelled MP-05 fallback, never silently rewrites/truncates/relabels or accepts partial output. No provider or persistence integration in AN-01D.

## 6. Error taxonomy and controls

| Code | Trigger |
|---|---|
| E_BUNDLE_INVALID | trusted bundle inconsistent, dangling or polluted references, unknown uses, malformed metadata, gate/replay inconsistency |
| E_SCHEMA_SHAPE | wrong field type, missing required conditional fields or invalid structured shape |
| E_SECTION_UNKNOWN | unknown section |
| E_SECTION_EMPTY | any required section has zero claims |
| E_CLAIM_COUNT | fewer than 3 or more than 12 claims |
| E_WORD_LIMIT | claim exceeds 55 words or total exceeds 280 |
| E_CLAIM_TYPE_UNKNOWN | unknown claim_type |
| E_PROHIBITED_TYPE | institutional_intent, prediction, unestablished_lifecycle |
| E_PROHIBITED_CONTENT | prohibited prose guard under a permitted label |
| E_REFS_EMPTY | no evidence_refs |
| E_REF_NOT_ALLOWED | reference absent from selected case allowlist |
| E_REF_USE_MISMATCH | inadmissible reference use, including null comparison misuse |
| E_UNIT_MISMATCH | unit mismatch or minimal multiple/percent prose guard failure |
| E_VALUE_MISMATCH | incorrect declared value, raw structural relation or watch level, or missing numerical prose token |
| E_SECTION_ROUTING | withholding/watch in wrong section |
| E_FUTURE_DATE | date after cutoff |
| E_EVENT_NOT_FOUND | referenced event does not exist |
| E_EVENT_FIELD_MISMATCH | event identity/date/status/level differs |
| E_EMPTY_VS_UNAVAILABLE | false lifecycle replay-availability assertion |
| E_LIFECYCLE_MISSING | verified replay has no lifecycle_status claim |
| E_WITHHOLDING_MISSING | failed relevant gate or individually withheld field not disclosed |
| E_WITHHOLDING_REASON_INVENTED | reason invented, altered or suppressed; reason-null fallback misused |
| E_TIMEFRAME_CONFLICT | obvious view/period misuse |
| E_CANDLE_DISCLOSURE_ERROR | available observed WTD candle falsely described as unavailable |

One targeted negative fixture per code (24 codes), plus inverse controls for distinct empty/unavailable and supplied/unsupplied reason cases, wrong watch/structural relations, numeric prose-unit mismatch and specialized-use misuse. Assert the intended code appears; rejection for an unrelated parse failure is insufficient. Shape errors necessarily use invalid schema fixtures; semantic defects use schema-valid fixtures. Positive controls accept minimum valid Daily and Weekly claim sets covering all six types collectively, with additional controls for WTD, field-level null reason, complete comparisons, verified-empty and events-present replay. Synthetic unavailable replay tests do not expand the frozen qualification cohort. Historical seven v2 narratives are separately shape-rejected and recorded as historical controls, not evidence of defect-specific detection. All 18 bundles must pass structural audit.

Implementation layout: an01/validator.py, schema.py, errors.py, guards.py; fixtures/positives and fixtures/negatives; test_an01_validator.py. No provider calls, application integration, RAG, database or engine changes, human scoring, or production activation in AN-01D.

## 7. Exact prompt delta (append to both approved prompts, without other prompt revisions)

Each claim must include the per-type structured fields defined in the supplied contract: numerical_observation has value_ref, value, unit (one value per claim, no values array); structural_observation has left_ref, relation and right_ref or low_ref/high_ref; lifecycle_status has replay_state and, only for events_present, event_index, candidate_id, event_date, status, level; conditional_watch has level, source_ref, condition and relation; withholding_disclosure has gate_ref, comparison_label, canonical_reason and, for an individual unavailable comparison, target_ref; provisional_interpretation uses refs only. All named references must appear in evidence_refs. Report values to at most two decimals in the structured assertion and prose, maintain units and link each assertion to its actual source. For verified_empty state no qualifying candidate and omit event fields; for unavailable state unavailable. Separate distinct numeric assertions and distinct events into claims. Quote supplied canonical reasons exactly; use null and the approved reason-not-supplied phrase only under the approved empty-reason rule. Choose refs only from the view's permitted_refs array and respect the specialized uses and section routing. Use 3–12 claims and all three sections.

This document is the authoritative prompt delta for AN-01D design. AN-01 qualification must hash the actual effective prompt (base prompt plus this delta); do not silently reuse an earlier identity. No provider execution until separate qualification.

## 8. Boundary — owner-approved

| Responsibility | Verified by |
|---|---|
| Structured values, units, relationships | Deterministic validator |
| Lifecycle identity and transitions | Deterministic validator |
| Reference eligibility, view scope, cutoff | Deterministic validator |
| Prohibited content, obvious timeframe conflicts, minimum prose-number guard | Minimum deterministic guards |
| Prose ↔ structured assertion consistency | Human qualification review (AN-01E) |
| Analytical reasonableness, usefulness, added value | Blind comparative review (AN-01E) |

A passing validator means no violation of the tested deterministic rules; it does not mean the prose is correct, grounded, or useful.

For example a structured assertion of 0.85 multiple with prose saying 0.85% is targeted by the minimum unit guard, but broader prose contradictions remain possible. Rendering factual assertions directly from validated fields is a future production option outside AN-01D. Only validated AI stories are paired with MP-05 in AN-01E; fallback is labelled and excluded from AI comparisons. N/A dimensions require a recorded reason. Saved-story identity/reuse, not cross-regeneration consistency, remains the reproducibility criterion. Current reader configuration, MP-05 fallback, all accepted engines and prior OR results remain unchanged.
