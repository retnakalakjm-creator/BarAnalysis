# G3 — RESEARCH PILOT CLOSEOUT

## Decision

PASS for the reconciled research-pilot scope below. This supersedes the
inventory uncertainty in G3_Acceptance_Closeout_Review.md. It covers eleven
rendered case instances and one expected withholding control. It does not
authorize production publication.

## Inventory

The original G3_RESEARCH_REFERENCE.json in G3_Partial_Review_Bundle.zip
contains cases 01–10. Cases 11 and 12 are the owner-approved SBIN real-data
replacement slots. The seven MP-05 cases retain their reviewed versions.
This is a bounded assistant self-review, not independent external review.

| Case | Cutoff / view | Result | Basis |
|---|---|---|---|
| 01 | 16 Nov Daily | PASS | MP-05 acceptance review |
| 02 | 2 Dec Daily | PASS | MP-05 acceptance review |
| 03 | 3 Dec Daily | PASS | MP-05 acceptance review |
| 04 | 8 Nov Daily | PASS | Fresh MP-05 render, special session and interrupted baseline named |
| 05 | 8 Nov Weekly | PASS (withholding control) | Mixed-series week; candle unavailable, rendering withheld |
| 06 | 27 Nov Weekly | PASS | MP-05 acceptance review |
| 07 | 3 Dec Weekly | PASS | Fresh MP-05 render connects declines and recovery to week-to-date close; comparisons withheld |
| 08 | 3 Nov Daily | PASS | MP-05 acceptance review; session-open watch level remains a known limitation |
| 09 | 25 Nov Daily | PASS | MP-05 acceptance review |
| 10 | 20 Nov Weekly | PASS | MP-05 acceptance review |
| 11 | 8–12 May SBIN lifecycle | PASS | 8 May candidate at 1010.90 failed 11 May; distinct 971.10 candidate confirmed 12 May |
| 12 | 4 Sep SBIN Weekly | PASS | Complete measured week, 20 comparable prior weeks, permitted canonical gate and source aggregation |

## Additional checks for cases 04, 05 and 07

Used the original pilot SQLite snapshot from G3_Application_Review_Run_Kit.zip
(SHA-256 8ce17526d122a6bf118aff491a396c11357f814c595b242ec88cf038f7a060ba)
on a disposable migrated copy with pinned 9a5e07c code and rules 3g.
Captured twice at each cutoff through the application and compared complete
facts and rendered output or withholding. All three repeated identically.
The migrated copy remained byte-identical during the read-only checks.

Case 04: 374.00 open, 378.00 high, 366.00 low, 371.35 close,
68.00% delivery. The special session and BE interruption limit comparisons.
The story names the withheld comparisons and does not claim a reversal.

Case 05: The original reference is UNAVAILABLE. The weekly candle is
incomplete and the gate identifies the mixed-series interruption and
insufficient comparable weeks. The renderer withheld the candle. This is a
successful withholding control and does not count as a generated story.

Case 07: week to date, open 364.80, high 372.00, low 338.15, close 364.00.
The story relates the early decline and later recovery, reports delivery
55.10%, and names withheld weekly comparisons. No later sessions or
unrecorded lifecycle events are asserted.

## Real-data evidence

SBIN CSV SHA-256 f441f68c3a3f260cd85fdeb26424975943bde25d3351a5ed0a9fa68f6597e2a4.
NSE download origin is owner-attested. Exchange authenticity and historical
knowledge time were not independently authenticated. The September source
aggregation matched the canonical OHLC, range, volume and delivery references.
The December replay is a negative control with no new candidate at the three
cutoffs, and Windows/Linux events and stories matched.

## Boundaries

Retain the original failed LLM narratives as historical failures. MP-05's
known limitations remain recorded. State Engine 3g and metrics remain frozen.
The review applies only to the selected snapshots, cutoffs and prose instances.
RAG, production publication, whole-market coverage and independent external
review remain outside this decision.
