# DIACABS EQ-only pilot — 3 December 2026

Status: research pilot, independently checked within this isolated database. Not deployed or connected to an app. The existing vsa.db was not modified.

## Sources and scope

85 DIACABS daily rows were extracted from the sec_bhavdata_full files available in the user's GitHub repository: 64 files from commit a00cfd7484cdb0d43376a9586369ea8a54f64d9c, and 21 additional files from commit 2842b2f959f5b86967dd831da282b5fe083a6356. Each extracted CSV contains only the original file header and the DIACABS row. source/diacabs_rows.json identifies the original GitHub file, commit, blob SHA and row number. The importer hashes the extracted files; its hashes are NOT hashes of the complete original market files. GitHub file content was reviewed as supplied; exchange retrieval provenance was not independently verified.

The pilot covers 3 August–3 December 2026, not a complete historical database or market universe. It contains 23 primary EQ bars, including the 8 November special session, and 62 retained BE observations. The 11 September market-wide Delivery quarantine remains recorded in the schema. Database integrity_check and foreign_key_check passed.

## Interruption and baseline

The retained daily source rows show EQ on 3 August, BE from 4 August through 2 November, and EQ on 3 November. The database records the interruption with those endpoints; no circular-based confirmation is claimed. The gate withholds 3 November's prior baseline. The 20 normal EQ sessions from 3 November to 2 December are present; 8 November Muhurat is excluded. Previous-close continuity across the available post-return rows matches, and all 20 baseline Delivery pairs are valid under the pilot importer. The 3 December price/volume and Delivery gates both allow the daily baseline. The 20 baseline rows are in pilot_results.json.

## 3 December metrics

- Previous close 346.70; open 351.70; high 364.00; low 351.00; close 364.00.
- Close-to-close +4.9899%; gap +1.4422%; open-to-close +3.4973%; close location 100%.
- Baseline mean range 17.085; mean volume 2,106,705.05 shares; mean deliverable quantity 1,133,402.70 shares.
- Spread ratio 0.760901x; volume ratio 0.848906x; deliverable quantity ratio 0.895038x. These were independently recomputed from the stored baseline rows and matched the engine.
- 3 December Delivery: 1,014,439 of 1,788,395 shares, recomputed 56.72343%; source 56.72%.

## Limits

The data is admitted to this pilot only, not a production source-admission or investment outcome. The resumed session's reference and corporate actions require the project’s established policy. The Weekly value for 30 November–4 December is week-to-date as of 3 December; weekly comparable ratios are unavailable with only three prior comparable weeks. Replay ran, but produced no candidate events: the available pre-interruption EQ history is too short to prove an open candidate was interrupted. Market Story generation and its UI were not tested. This pilot does not by itself establish coverage before 3 August or after 3 December, nor does it validate prediction, future returns, or the whole-market universe. Existing engine and prototype remain development code.
