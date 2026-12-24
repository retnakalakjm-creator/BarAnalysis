# G2 acceptance evidence — source alignment pending

## Source and result

The retained candidate is under `SV05B2_Ownership_Fix_Sanitized/` at
`d1bde214b07b498ce6931ce3c15d5b87674c2cd1` on the review branch.
The root application at that revision differs from the candidate. The
candidate's file hashes were compared with the retained package manifest.

The supplied Windows v3 result reports 475 tests run, 465 passed, 10 skipped,
zero failures and zero errors. The skipped inputs were optional SBIN and G3
review inputs. This result applies to the candidate tree, not the repository
root. The reconciliation and replay-authority test modules are included in
that run.

A local rerun verified all 97 candidate manifest hashes and then attempted the
suite. It collected 378 tests with zero assertion failures, 11 import errors,
and 2 skips. All 11 errors came from missing `requests` in this Linux
environment before those modules could import the application. This is not a
replacement for the Windows result.

## Acceptance boundary

Root application alignment and a matching root-suite run remain outstanding.
Do not treat the candidate result as a full-suite result for the root.
Preserve the review branch and operational database until alignment is
resolved. Source promotion must use an authorized destination suitable for
the data included in the files.

The main branch was not changed by this review. G3 remains open and v3
generation remains on hold pending source verification. No production
publication or operational database migration is authorized by this record.
