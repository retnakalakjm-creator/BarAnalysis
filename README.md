# SV-05B.2 — isolated connection-ownership candidate

This candidate is for offline regression verification. It derives from the retained G3 v2 candidate and differs from the pinned GitHub revision. Do not use it for provider generation or production deployment.

## Windows

Extract into a new folder. Activate the project virtual environment and enter
`SV05B2_Ownership_Fix`. Run

```powershell
python -c "import sys, flask, numpy, pandas, requests; print(sys.executable)"
python verify_candidate.py --check
python verify_candidate.py --output SV05B2_Ownership_Results
```

The runner uses disposable copies and blocks Python socket connections in test
workers. It does not patch SQLite. Keep the output directory and ZIP it for
review. Use a new output directory for each run.

Optional private inputs can cover otherwise skipped tests:

```powershell
python verify_candidate.py --sbin-db "C:\path\to\sbin_test_copy.sqlite" --review-dir "C:\path\to\six_story_review" --output SV05B2_WithInputs
```

Use closed test copies. The runner copies these to temporary storage. Do not
share private review inputs or provider responses.

## Scope

Owned connections commit or roll back as before and close on exit. Borrowed
connections remain open and their transaction stays caller-owned. The gate's
quarantine query now executes while its connection is in scope. The isolated
reference receives equivalent lifetime handling. Test fixtures explicitly
close SQLite context-managed connections. See OWNERSHIP_CHANGE_RECORD.md.

The G2.4 and G2.7 parity regressions use synthetic fixtures and no retained
DIACABS metrics, local pilot path, or database digest. Their focused tests pass.
The earlier 477-test result predates these test-only sanitizations. This
runtime lacks Flask, so the exact revised full suite needs a Windows rerun.
Source-pin reconciliation remains pending. No operational database or branch
ref was modified. G3 generation remains on hold.
