# Replay authority — review candidate

Replay is the only lifecycle decision source. The event tables are an audit of a replay, not a separate adjudicator. Lifecycle rules and the isolated knowledge journal are unchanged.

A persistence request is checked against a fresh EQ replay on the same transaction before any event tables are changed. An owned connection obtains a write reservation before replay; a borrowed connection must already have a transaction and is not committed by the callee. A changed input snapshot or a mismatched event list is rejected. A correction that reverts to an earlier event set produces a new active run when necessary.

Story evidence is always produced by replay. When the selected active audit run is for the same symbol, effective cutoff and rules version, its count, membership, event content and snapshot hash are checked against that replay. A contradiction or incomplete event-table schema withholds the story. The check neither changes the audit records nor applies an independent retraction. A missing run or a run with a different cutoff or rules version is not compared and is not evidence of consistency. Corrected bars may therefore require an explicitly persisted fresh replay before a story can resume. A damaged unchanged run requires review; it is not silently repaired.

This is an isolated review candidate. It does not integrate journal provenance or establish historical knowledge time, migrate the operational database, publish stories, or accept Gate 2. Persistence performs an additional replay; its performance impact needs assessment on the intended universe. Full-run state and outcome-ledger persistence are not made into a single transaction by this change.

Verification on disposable database copies: 13 replay-authority tests passed, including contradictory membership, stale input, write contention, a genuine correction, and correction reversal. The 43 existing milestone 5, milestone 5b, migration and state-engine tests also passed against the final code. Tests do not establish the real DIACABS lifecycle or active knowledge-journal integration.
