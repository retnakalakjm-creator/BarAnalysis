# G3 v2 research review — frozen execution plan

**G3 OPEN.** This plan does not pass the earlier six v1 narratives or resolve the real lifecycle and real prior-20-week Weekly blockers. It prepares a separate review of the same seven eligible DIACABS cases. Three non-generation checks remain separate.

The `G3_APPLICATION_REVIEW_SET.md` and `G3_FROZEN_REVIEW_PROTOCOL.md` govern the case dates, EQ scope, rules `3g`, effective cutoffs and review criteria. The v2 run keeps the original six v1 reports and the case-03 uncertain attempt, and creates separate v2 report records. Each v2 prose instance remains `NOT_REVIEWED` until individually checked. The previous six v1 FAIL verdicts are retained; none transfers to v2.

## Evidence and prompts

Each preflight recomputes the frozen **v1-schema** evidence hashes from the copied database and checks them against the frozen reference. The application hashes the gated model inputs with `story-evidence-v2`, because the v2 prompt excludes withheld prior-week fields. Therefore a v2 evidence hash is not expected to equal the v1 hash. Both hashes and schemas are recorded; the market data and deterministic decisions are not replaced. Actual prompt hashes are recorded from each generation, because previous saved reports can affect the forbidden-opening context. The as-of filter excludes later effective dates, not evidence received later in real time. Historical knowledge time is still unverified.

## Safety and output

- The runner accepts the retained six-story source snapshot only if the database and original story records match the reviewed input. It makes an online SQLite backup, migrates the copy, and preflights all seven cases. Preflight makes no provider call. It does not write the source or an operational database.
- `--generate` starts a new Groq request for each unfinished v2 case. A confirmed HTTP 429 may be retried with the provider's wait, bounded to three retries and 30 seconds per automatic wait; longer waits stop for a later resume. Successful cases are never retried from the same continuation. A local guard protects against reusing a source folder in this kit; it cannot coordinate other copied kits or other machines. Keep other runners closed.
- Empty, truncated, malformed or ambiguous outcomes are retained as an attempt and stop for inspection. Do not edit a checkpoint or retry automatically. A provider may have processed an uncertain request. A saved success is validated against its raw response, prompt/evidence hashes and report row; it is not thereby a grounded story.
- Output includes the database copy, v1 story records and source checkpoint, v2 stories, preflight, and a checkpoint. Each v2 record carries its cutoff, prompt version and hash, evidence schema and hash, finish reason, provider, usage and exact prose. The database also retains received provider responses. Those can contain private narrative or provider data: keep output private, never upload it to Git or include API keys.
- Keep all previous review folders and local guards. If stopped on a rate limit, use the newest `G3_V2_Review_*` folder as `--from-dir` after the required wait. If the checkpoint says inspection is required, preserve it and seek review before any retry.

## Limits

The completion guard and two targeted contradiction checks do not prove prose is complete or grounded in every case. The 120-character threshold is a provisional technical heuristic, not a quality score. Provider finish reasons and usage for earlier v1 empty/truncated outputs were not retained and cannot be reconstructed. No raw response exists for a network failure that did not yield an HTTP response. Provider fallback after an attempted error is intentionally stopped for inspection rather than silent retry; this is a changed application behavior. Reports saved before this candidate have no finish metadata and remain historical v1 records, not newly validated reports.

No live provider calls, G3 passes, operational DB changes, production publication, RAG, or data acquisition are implied by this plan.
