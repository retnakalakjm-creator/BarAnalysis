# SV-05B.2 ownership fix — review record

## Baseline and scope

Derived from the retained SV05B2_Verification candidate. The original app
SHA-256 was 103b542bfbd430de00cafd51bfa51438e99664df1ddbcea2e79949c06bd10e9a.
Reference GitHub commit 2854e25d368370be97ba50f3f91e9a5bba7b23da
is a comparison baseline. This modified candidate is a separate source tree.

The original Windows normal run reported 117 file-lock errors. The diagnostic
wrapper introduced 64 closed-database errors by closing connections at context
exit. That wrapper is absent from this candidate's normal runner.

## Changes

- Add managed_connection for owned and borrowed SQLite connections. Owned
  connections retain transaction context behaviour and close on exit.
  Borrowed connections stay open and are not committed or rolled back.
- Use the helper in the metric, gate, state and application paths that used
  connection context managers. Keep the gate quarantine query inside its
  connection scope. Apply equivalent ownership handling to the isolated
  reference modules.
- Close test fixture connections explicitly while retaining transaction
  semantics. Add four ownership and rollback tests.
- Update the candidate manifests. The prior G3 manifest is retained as
  G3_V2_PRE_OWNERSHIP_MANIFEST.json.
- Replace the G2.7 forwarder regression's retained DIACABS values with
  synthetic EQ fixtures. The test still checks adapter delegation, EQ-only
  behavior, fail-closed interruption metadata and absence of calculations in
  the compatibility layer. Its five focused tests pass. The prior 477-test
  full run predates this test-only sanitization; this environment cannot load
  Flask, so the exact revised candidate's full suite needs a Windows rerun.
- Replace the G2.4 availability-parity regression's embedded pilot path,
  digest and real-data values with synthetic EQ fixtures. It keeps the
  availability contract, unchanged-reader parity, short-baseline, incomplete
  week and Delivery-integrity checks. Its five focused tests pass. This public
  test no longer claims real-DIACABS parity; those real-data checks remain
  separate review evidence.

No market formulas, lifecycle rules, prompt text or operational data were
changed. The application file hash changes because connection handling changed.

## Verification

Normal offline Linux root-module run, Python 3.12, 56 modules

| Result | Count |
|---|---:|
| Tests run | 477 |
| Passed | 467 |
| Failures | 0 |
| Errors | 0 |
| Skipped | 10 |

Skipped inputs

- SBIN retained database: 2 tests.
- Retained G3 review inputs: 8 tests across pilot, recovery and runner modules.

Reconciliation and replay-authority tests ran successfully in this Linux run.
The Windows run for the revised synthetic-only regression files and
pinned-source acceptance remain open. The earlier 477-test result predates
those two test-only sanitizations. This result does not establish production
approval, full real-data coverage or G3 acceptance.
