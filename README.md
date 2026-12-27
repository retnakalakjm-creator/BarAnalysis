# BarAnalysis

BarAnalysis turns NSE market observations into traceable Daily and Weekly Market Stories. Python computes the metrics and gates, the State Engine records lifecycle transitions, and the story reader presents evidence through the selected cutoff.

## Current application

- `app.py` serves the Flask application.
- `/market-story` opens the grounded reader. Use its Daily and Weekly links to select the timeframe, symbol and cutoff.
- `metrics_v2.py` calculates metrics and availability gates.
- `state_engine.py` replays lifecycle events under the accepted rules.
- `milestone1.py` provides historical ingestion and migrations. Identity, VWAP and source provenance are handled by the corresponding modules.

The integrated grounded reader uses local evidence. It does not require an LLM provider or a vector database. Richer interpretive narration and performance work remain separate follow-ups.

## Windows setup

From the repository directory in PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install flask numpy pandas requests
.\.venv\Scripts\python.exe -c "import flask,numpy,pandas,requests,sqlite3; print('Dependencies OK')"
```

The application defaults to `vsa.db` in the working directory. Keep operational databases outside Git. Use a SQLite backup of the intended database in an isolated working directory for testing. Schema migrations and legacy application routes can write to the selected database.

From that isolated directory, run the application with the project Python and an absolute path to `app.py`, or run from an isolated checkout containing the test database:

```powershell
python app.py
```

Open [Market Story](http://127.0.0.1:5000/market-story). Daily and Weekly application routes are also available from the navigation.

## Verification

```powershell
python -B -m unittest discover -v
```

Some tests require private fixtures. Configure `BARANALYSIS_TEST_PILOT_DB` for a closed pilot SQLite copy, `DF03C_FIXTURES` for the historical CSV and UDiFF fixtures, and `DF03B_FIXTURES` for the security master and UDiFF ZIP. Keep private inputs outside Git. Review skipped tests and any failures in the result.

The G3 integration regression reported 504 tests with 10 skipped and no failures or errors on Windows. This does not establish production readiness or approve new narrative changes.

## Historical material

Design and acceptance documents retain their original milestone dates and scope. Older manifests describe their original snapshots and should not be used as hashes for the current application. The removed `repo_snapshot/` archive remains accessible in Git history. Preserve original evidence and use disposable database copies for validation.
