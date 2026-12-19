# Snapshot manifest (weekly gate on the EQ path)

Generated: 2026-12-18T13:09:58+00:00  Python: 3.12.3

Result: Ran 198 tests, OK (skipped=2), from this snapshot

Acceptance: acceptance_eq_flow.py: 12/12 evidenced steps pass, exit 0; 2 deferred

Weekly gate: gate_weekly: complete candle, no interruption overlapping the week, baseline established, no interruption overlapping the baseline; reasons for every withholding

Not closed:
- Story layer: out of scope, not built; outputs are working-copy observations
- 3 December ratio: 19 baseline sessions unknown-series; unaccepted
- 155 open interruptions: unverified; not for stories
- Legacy metric CLIs (metrics.py, weekly_metrics_update.py) remain outside the EQ workflow and default to all series

Real database: not touched.

| file | bytes | sha256 |
|---|---|---|
| acceptance_dec3.py | 2851 | b327a5efe91c117a72fb2ccc668fafd01693275a2a49bc7f04bc1c61f2ce2c0b |
| acceptance_diacabs.py | 6307 | 93ddecc65b5d9e016db292f310363ae3905941e6aeb7aaf1a17cad9a1da21b59 |
| acceptance_eq_flow.py | 6464 | 35fb1efc433a84deb8067d1ea7a4543292e299ae9cabae9f4a159a213af2609d |
| app.py | 36898 | 50d5de5aef80f0c30b1750535393ce1ec161294ed5db88b1c220d21f0cf26d9a |
| app4.py | 41756 | 9ef1f3163b29f2c3d845a2b58def80818cf993ed1af265d9d112f993dfe9b267 |
| app5.py | 43272 | d1d3d7ba81dd150530ec69426aa1ac7aca7c2924cc77fb7394c2f2e7f9177b24 |
| app6.py | 44132 | f78ad5fe2a209616f4687149f5e3d8fb04d332d88d752faffee06b5b1778e751 |
| app7.py | 44821 | ec11e13480d771d80426cce3bb3040a4bb15c52945ecf62bc1495a1725e55dd8 |
| app8.py | 45361 | c30b420baebff53646fcec260387a374aae99f8b8222e8f0e0e3a9c948b63353 |
| app_backup_before_separate_weekly.py | 43810 | e05e5372ba0c5cc9bf296af83e59d27db61bbe2536613936d7f808a7bc0827c5 |
| app_backup_before_weekly_end.py | 39983 | 8f96a3d8a298f906fd5b0eb5f52ffe454908fc31c118eab6d2062f79a9c4814b |
| calibration.py | 9576 | 9c952129cdd264cc8e07730a7ae342fb907c8de13050cbe737fff63740881269 |
| eq_eligibility_audit.py | 16507 | fff97b25ad98ebc8de4ca7af8803968671e1204408093fb3dd2b1dbfb56bc84c |
| import_index.py | 3814 | e07e420c0570796da4909216074857ac99fe5beb756b6da6a1d60b9d1d5bb2a4 |
| metrics.py | 10014 | 050ee0d5baf1ba03c14b0f44629d98f07088e2cf38d74376ebb285015a8545fe |
| metrics_v2.py | 60820 | f4ff7e652a8790e3d3ef7d7321c43628ead91ee317a3e439730aa2f81f4b4985 |
| milestone1.py | 46429 | 14781e485bf6f3a534dec8a986d451432aefac3021a6f8fb98fbfd68d230aafe |
| state_engine.py | 41821 | 494f1cf428446e2750dd1ae1e9e3cbe19a1105ac67997b2b5c654dd9a636e9f2 |
| test_budget_session.py | 1706 | 8324053fd403da1af2c40c6f3733ed3cc84afe09ecea6c13257cce3a762e470d |
| test_calendar_2026_01_15.py | 1285 | f885e930fcc5f56321c168ff706da574719d2ae42c2ba537d6a7c257ba98780f |
| test_calendar_eligibility.py | 3213 | a13c7cd3dbf8441e25d67e936a73ee8edb994674be7682235d1db322c50d42a7 |
| test_calibration.py | 5388 | aef900bbb7b8771f03c058cc539527c7fbabdffdb9de2b35b11ae5474035eba6 |
| test_calibration_v1_review.py | 6418 | ae5f6c68487c929ecd2c633daefd718ec492ca1272929d5a662745b3b4104a66 |
| test_direction_reference.py | 4318 | 2047294229a602306d7192dbc3ae89518bf6c5cd964ca4a5ba8eab640a0f84e2 |
| test_eq_eligibility.py | 18722 | 28b1fbfc37ca3b1ef27f4051bf61674736186084c7044754ef093f73027d665d |
| test_eq_enforcement.py | 6833 | 3a2dd06c6816b9a30c83f4c2a1a860e29bb267002e68dde4687176fcee3e9fec |
| test_eq_flow.py | 6341 | a0935589f246451e97d169ea63fbf5b39f8a7e1413fea77dd56a46b7365814a0 |
| test_gate_boundary.py | 2404 | c51a541f140925c8b2d495938996a336ff721bcf0ad8e31932fb1d512f730faf |
| test_gate_c.py | 7539 | 2aea9c24472194f89a6760d07637dcf440cb5b3bce6d8ca012b91787944df3b7 |
| test_gate_v4.py | 6831 | 636a63b803033cc42920bd7158805320c8c6e05f969947da6ddc62cb1fddc9a2 |
| test_gate_v5.py | 4598 | 06706b8b74cf020aa28945d87a89accb424883eb399751fdbd22dc28bdd5e4a6 |
| test_gate_v6.py | 4353 | fd8f1024ea229b452d566c58c4389ff9bfc911baacacc544a36f1e3f484f3d70 |
| test_gate_weekly.py | 3448 | 926262e6574072f9078f6a7082072a28b828089b0fb196917b5e6c0b16b7f8dd |
| test_index_availability.py | 2526 | 51f8f74434b00b95d0432417432f504bb25f2de29ab514cc7cb5c46b11748587 |
| test_index_followups.py | 4282 | 9500370352de34e1be05cd78f1a50e1342f5c38d1b4bbe8e17a2a858831a5215 |
| test_ledger_interruption.py | 4116 | 5c050a2fd9bd7d9f50c598d4ad2b6e0b5daabd86de6eeeb4d3cad5ed314841fd |
| test_lifecycle_replay.py | 3365 | 77f3d89b334b54eaca630131db79c31ed659cacf80f216610684ac178fbea3d9 |
| test_m2_weekly.py | 4399 | f3dfb1f1669a122e6ffd3ec6bfb00abffd4fdc998535592f79804a973f1beff1 |
| test_m3_calendar.py | 4219 | c0a4b9c9003ede85b19b1ac1b0c59a23a843625338497efd1147869559332ede |
| test_metric_scope.py | 5210 | dd5474a035d3862608ada001149562f99756c5f03659a61dac5c9ee59b30f74e |
| test_metrics_v2.py | 32514 | 0e9940861de2174b1326a3239d4fd913bb3479be7baa452fdd06339cd4703561 |
| test_migration.py | 5226 | 3dc3973f3d035729a4e0263125c2a265fff6061f7bcadf6489d5d1ece4c27dae |
| test_milestone1.py | 12310 | b503050532398294477c18d1f1982536b4e17a69baaab18126a6320f82b32b79 |
| test_milestone1_gaps.py | 5335 | e9e5549491b9a1f885a93b4a1c1b43eefa1c9729a17075c25908d9a6fb075f5a |
| test_milestone1_rev3.py | 4695 | ee271267066ad94eb6113e88bd6558482260f3436f90d2d85baa2048d91d0b77 |
| test_milestone_3b.py | 2693 | 36554f83503ad1ebeb92524986e82535de3b9dc60b5762b858997eb506a47836 |
| test_milestone_3c.py | 2736 | 43d8d60ce1762a2ebe32c719a67858fe308cd692e603567601736e2f71aed114 |
| test_milestone_4.py | 3405 | f6d722775ee164ce308e7735e2313edc63869ff370f8c6d4798a9b2c99a806a5 |
| test_milestone_5.py | 4578 | e84757d4d90e8521f3073142ecd41e1e038b77fdffe995291ec4212e29855c28 |
| test_milestone_5b.py | 3106 | 25e85d582ba2fa211dacb910ae69a2a2846bbbe91776332169bbaa5997a8a2e8 |
| test_milestone_6.py | 3917 | 27256b4df874259627ae22331fbe152d1bbc7fcbb545fe9f699ec40d73d5bc9b |
| test_milestone_6b.py | 3857 | 34fcd99b3f3ba7e8eff958203639d0ccf6435a4cba2704d4f086d50694334b95 |
| test_milestone_7_contracts.py | 4304 | 6ddbda5ff2b5c06a9a0a2b8674e03edc62df78df5ea7349e8ee56547978b57db |
| test_output_consistency.py | 4094 | c14c45d6d5b151bf8ce1f40e9ad9b9eb500e684aa9025d5ac6afbc026a325787 |
| test_r12.py | 4205 | 4dc2b62d8d7996dae58a8cb15088d53ab72ad5c866bac1b9465e17c004384273 |
| test_r13.py | 2316 | 88bd26fcca48ce5c38737ea3e88cff09c03bee00142d15960dc66eb437b3c521 |
| test_ref_metadata.py | 1309 | a573d6472cf08ae3c68f8e9698e9b12c844c7abb37bfbe9c0562675ca95a4a4f |
| test_review_followup_7a.py | 5195 | 5d1609dda45244f3780a8ffa92974d61db8403166ed8e290369f5636ef0501d5 |
| test_review_followups.py | 4594 | 31dd78e729d4f830c231bfa9bea5f96be3be25ce976698fb073da38a6b605a41 |
| test_special_index.py | 1707 | 6c76b1162d52e089c449eb3739f21c096bb2e12590d30d4401456ac094ae1975 |
| test_state_engine.py | 19493 | 61f2816f1d1ce79a8d068c1ff3a63de2803e21801faa805cbe11332539ac09c3 |
| test_state_run_contract.py | 2398 | 4128490d7316768388ffd2781eb5905f6861820fc03f8a59cb3e0828f3337da1 |
| universe_audit.py | 5610 | 729279068588d06b86bc3da21c3dc0ce88b63b4deb6b0d773f7c76ba65cf674d |
| validate_working.py | 4314 | bb5e63a19035c9fc5c8beafca4f8012f4c875ddabec56b5c74e93f113daee6b1 |
| weekly_metrics_update.py | 5427 | a9888bdfdca1f54a50303acbb32af7a64da8dabe36926d3c3db11702bdcdc93a |
