# MP-02A — Verified state reuse experiment

This opt-in prototype caches complete replay state and events in a separate local
SQLite sidecar. The source database is opened read-only. No application route,
metric formula, state rule, migration or operational database is modified.

## Behaviour

- Fingerprints the requested symbol and cutoff, source rows used by the frozen
  replay, relevant global tables, database schema, engine code and runtime versions.
- Computes the fingerprint and replay against the same read transaction.
- On a miss, replays and checks the active persisted audit before caching.
- On a hit, checks the cached payload checksum and the active audit before returning.
- An invalid checksum causes a fresh replay. A conflicting audit raises an error.
- The cache is trusted local working storage. Checksums detect corruption and do
  not authenticate a maliciously modified cache. Do not share or publish it.

The fingerprint conservatively includes complete symbol-scoped metadata and
global reference rows. It can invalidate more often than strictly necessary.
Revisit the dependency list whenever the engines change. The cache has no
automatic eviction and is intended for a bounded experiment.

## Windows verification

From the checkout with the project dependencies installed

```powershell
python -B -m unittest test_verified_state_reuse -v
```

Use a closed, disposable pilot copy for the benchmark. Choose a new sidecar path
outside the repository. The benchmark compares the complete state and events
against fresh replay and reports individual timings.

```powershell
$pilot = $env:BARANALYSIS_TEST_PILOT_DB
$cache = Join-Path $env:TEMP ("mp02a-" + [guid]::NewGuid().ToString("N") + ".sqlite")
python -B benchmark_verified_state.py --db "$pilot" --cache "$cache" --symbol DIACABS --cutoff 2026-12-03
```

The first run should be a MISS and the second a HIT, both with parity PASS.
Measure on representative long histories as well as the pilot. Fingerprinting
and audit checks contribute to total latency. No end-to-end speed target is
claimed from synthetic timings.

## Remaining acceptance

Verify real-data parity, source corrections, audit conflicts and latency on
Windows. Compare complete story evidence and evidence hashes after integrating
an opt-in reader adapter. The existing reader still uses fresh replay.
