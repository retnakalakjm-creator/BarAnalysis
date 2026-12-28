# MP-02B — Opt-in reader integration

The grounded Market Story reader can reuse MP-02A's verified lifecycle cache.
The default remains fresh replay. The analytical engines and their rules are
unchanged. The cache and source are separate SQLite files.

## Verify

From the checkout with the project dependencies installed:

```powershell
python -B -m unittest test_verified_state_reuse test_cached_story -v
```

Use a closed disposable pilot copy and a new sidecar path:

```powershell
$cache = Join-Path $env:TEMP ("mp02b-" + [guid]::NewGuid().ToString("N") + ".sqlite")
python -B benchmark_cached_story.py --db "$pilot" --cache "$cache" --symbol DIACABS --cutoff 2026-12-03
```

The benchmark compares the entire facts object, Daily and Weekly rendered text,
and evidence hashes against fresh capture. Times include both renders and
validation. It opens the source read-only and writes only the sidecar.

## Optional reader activation

For a disposable application checkout, set the environment variable to a
dedicated sidecar path before starting the application:

```powershell
$env:BARANALYSIS_VERIFIED_STATE_CACHE = $cache
```

The reader fingerprints, loads or replays, and checks audit records in the same
source snapshot. A cache or audit error withholds the story. The cache is
trusted local storage and is not an authenticated audit journal. Never point it
at an operational database. Remove the variable and restart to return to the
default reader.

## Acceptance remains open

Run Windows tests and real-data benchmarks on representative cutoffs and
longer histories. Verify source corrections and complete story parity. Measure
HTTP latency separately before operational activation. The fingerprint may
itself be expensive on large reference tables.
