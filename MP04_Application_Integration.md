# MP-04 application integration

The accepted MP-03 narrative can be displayed on the existing
`/market-story` route. Daily and Weekly remain separate views and preserve
the selected cutoff when switching views. The default remains the grounded
reader. Set `BARANALYSIS_INTERPRETIVE_STORY=1` before starting Flask to opt in.
Any other value leaves the default reader in place.

The narrative adapter changes presentation only. It uses the same captured
facts, validation and read-only source snapshot as the existing reader.
`BARANALYSIS_VERIFIED_STATE_CACHE` remains a separate opt-in setting for the
dedicated cache sidecar. The two options can be used together. Invalid evidence
or narrative is withheld with HTTP 409. No analytical rules, database schema,
provider calls or RAG are changed.

## Windows checks

From the candidate checkout with the existing Python environment:

```powershell
python -B -m unittest test_mp04_reader test_interpretive_story test_cached_story -v
```

To preview the web page, use a disposable, migrated copy of your database
named `vsa.db` in the checkout working directory. The Flask application uses
that relative path. Do not point the trial at the operational database.

```powershell
$env:BARANALYSIS_INTERPRETIVE_STORY = "1"
python -B -m flask --app app run --host 127.0.0.1 --port 5056
```

Open http://127.0.0.1:5056/market-story and choose a symbol and cutoff.
Stop the server with Ctrl+C. Remove the opt-in variable before restarting
with the default reader.

```powershell
Remove-Item Env:BARANALYSIS_INTERPRETIVE_STORY -ErrorAction SilentlyContinue
```

The focused integration tests use disposable synthetic databases. MP-03's
real-SBIN validator remains available for source replay validation. Windows
browser review and timing on the user's machine remain open.
