# G3 research-pilot acceptance protocol — FROZEN

**G3 remains OPEN. The 12-case list is provisional until every case's evidence is identified.** The owner accepted Gate 2 and this G3 protocol in the conversation. This record is not a production-publication authorization.

## Scope and decisions

Freeze the case set and its effective cutoff, source snapshot, scope, rules version, selected story and evidence before treating the set as final. Target 12 Daily and Weekly stories, including the five established boundary cases and the two required real-data cases below. Label real data and synthetic controls separately. BLOCKED is a valid result, not a pass. Do not replace a required real case with a synthetic case. Data acquisition, another symbol or narrowing the scope is a separate explicit owner decision.

1. Verify each case's market inputs, deterministic metrics, eligibility, daily/weekly structure and lifecycle against source evidence. Record PASS, FAIL or BLOCKED with a reason. Where possible independently recompute decisive source-to-metric figures; agreement between two callers of one engine is not independent market validation.
2. Review one generated prose instance per case against its captured Layer 1 evidence and Layer 2 events. A story must be traceable, numerically accurate and useful within available evidence. It must not assert an unsupported lifecycle conclusion. A missing or unclear item FAILS if it materially misleads. Wording preferences that do not affect accuracy or understanding are deferred and do not indefinitely extend the gate.
3. The following are automatic FAILS: (a) failing to name an applicable withheld comparison, even when an individual observation is available; (b) quoting, paraphrasing or reconstructing a withheld comparison in prose; (c) using or implying an observation after the effective cutoff. A valid individual observation may be stated when its rolling comparison is unavailable, but the unavailable comparison must be named explicitly.
4. Rerun the structured path with the same snapshot, effective cutoff and rules version. The captured metrics, availability, gate reasons and lifecycle references must match. Compare deterministic serialized evidence or its hash; do not require identical AI wording. One prose instance is generated and reviewed per case. Reviewing variance across additional provider generations is deferred.
5. When a prompt fix changes the narrative contract, record the failed case and its prompt version, the regenerated version and the new PASS/FAIL review. Never transfer a previous PASS to a different prose instance or prompt version. For the research pilot, assistant/self-review against these criteria is acceptable and must be identified; independent external review is a later production decision.

No-hindsight review is bounded by the **effective cutoff**. Passing it means the reviewed story does not use later effective-date bars; it does not establish what was historically known then. The knowledge journal and cross-file activation remain deferred.

## Mandatory unblock conditions

- **Real lifecycle: BLOCKED.** Admit source-verified EQ data for DIACABS or another explicitly selected symbol and a bounded date range. Fresh `state_engine.replay()` must produce at least one real candidate lifecycle event, grounded to the admitted bars, and the corresponding story must be reviewed against that replay. Synthetic controls do not satisfy this condition.
- **Real Weekly prior-20 comparison: BLOCKED.** Admit source-verified EQ data for DIACABS or another explicitly selected symbol with at least 20 complete, comparable prior EQ weeks in the applicable uninterrupted/post-resumption segment. A completed measured week and its canonical Weekly gate must permit the intended comparison; a week-to-date or insufficient-baseline result does not satisfy it. The source/calendar and resulting comparison must be reviewed.

G3 passes only when all required frozen cases pass correctness, each selected story passes the evidence review, structured reproducibility passes, and both real-data blockers have verified evidence. Partial results must be prominently headed **G3 — PARTIAL REVIEW (G3 OPEN)** and give the count, blockers and reasons. Do not describe partial passes as overall G3 acceptance.

RAG, knowledge-time reconstruction, whole-market coverage, calibration and production publication are outside this protocol. A pass establishes only the reviewed paths, cases, source scope and cutoffs; it is not proof of historical knowledge time or general market accuracy.
