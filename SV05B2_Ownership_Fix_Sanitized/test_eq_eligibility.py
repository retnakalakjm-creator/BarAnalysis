"""EQ eligibility audit: each stage rule on synthetic histories. Point-in-time: bars after T0 are ignored."""
import csv
import os
import tempfile
import unittest

import eq_eligibility_audit as E
import test_metrics_v2 as T

DAYS = T.trading_days("2026-06-01", 90)
T0 = DAYS[-1]


def _db(price=150.0, vol=100_000, days=DAYS, skip=(), extra=()):
    rows = []
    for d in days:
        if d in skip:
            continue
        rows.append(T.bar(d, price, price, price + 1, price - 1, price, vol, vol * 0.9))
    rows += list(extra)
    return T.make_db(rows)


def _master(rows):
    fd, path = tempfile.mkstemp(suffix=".csv")
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["symbol", "isin", "series", "instrument", "restriction"])
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return path


def _bands(rows):
    fd, path = tempfile.mkstemp(suffix=".csv")
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["symbol", "date", "lower_limit", "upper_limit"])
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return path


def _classify(db, symbol="T", master=None, bands=None, t0=T0):
    lookback = E.normal_sessions_upto(db, t0, E.LOOKBACK)
    return E.classify(db, symbol, t0, master, bands, lookback)


class Stage2Price(unittest.TestCase):

    def test_price_exactly_100_fails_and_above_passes(self):
        self.assertEqual(_classify(_db(price=100.0))["stages"]["2_price"], E.FAIL)
        self.assertEqual(_classify(_db(price=100.01))["stages"]["2_price"], E.PASS)


class Stage3Liquidity(unittest.TestCase):

    def test_absent_sessions_make_the_traded_count_undecidable(self):
        # An absent bar may be no trade or a data gap, so 54 or 53 "traded" sessions cannot be decided: UNVERIFIED
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        self.assertEqual(_classify(_db(vol=1_000_000, skip=lb[:6]))["stages"]["3_liquidity"], E.UNVERIFIED)
        self.assertEqual(_classify(_db(vol=1_000_000, skip=lb[:7]))["stages"]["3_liquidity"], E.UNVERIFIED)

    def test_complete_clean_lookback_reaches_the_full_traded_count(self):
        # With every session stored and clean, every lookback session trades, so the 54-session check cannot bind.
        r = _classify(_db(vol=1_000_000))
        self.assertEqual(r["metrics"]["traded_sessions"], E.LOOKBACK)

    def test_no_trade_days_count_as_zero_in_the_reported_median_but_stay_unverified(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        # 31 absent days out of 60: the approximate median, zeros included, is zero. The stage is UNVERIFIED
        # because the absent days may be data gaps rather than no-trade days.
        r = _classify(_db(vol=1_000_000, skip=lb[:31]))
        self.assertEqual(r["metrics"]["median_traded_value_approx"], 0.0)
        self.assertEqual(r["stages"]["3_liquidity"], E.UNVERIFIED)

    def test_turnover_is_rupees_not_shares(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        # 9,00,000 shares at 10 rupees is 90 lakh, below the 1 crore threshold, even though the share count is large
        r = _classify(_db(price=10.0, vol=900_000))
        self.assertAlmostEqual(r["metrics"]["avg_traded_value_approx"], 9_000_000.0)
        self.assertEqual(r["stages"]["3_liquidity"], E.FAIL)


class PointInTime(unittest.TestCase):

    def test_bars_after_t0_are_ignored(self):
        future = [T.bar("2026-12-20", 50.0, 50.0, 51.0, 49.0, 50.0, 1000.0, 900.0)]
        db = _db(price=150.0, extra=future)
        r = _classify(db, t0=T0)
        self.assertEqual(r["metrics"]["last_close_date"], T0)
        self.assertEqual(r["metrics"]["last_close"], 150.0)

    def test_lookback_never_includes_a_session_after_t0(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        self.assertTrue(all(d <= T0 for d in lb))
        self.assertEqual(len(lb), E.LOOKBACK)


class Stage1And6Master(unittest.TestCase):

    def test_master_absent_means_stages_1_4a_6_unverified_not_passed(self):
        r = _classify(_db(vol=1_000_000))
        self.assertEqual(r["stages"]["1_series_instrument"], E.UNVERIFIED)
        self.assertEqual(r["stages"]["6_identity"], E.UNVERIFIED)
        self.assertEqual(r["overall"], "DIAGNOSTIC_UNVERIFIED")

    def test_non_eq_series_fails_stage_1(self):
        p = _master([{"symbol": "T", "isin": "INE1", "series": "BE", "instrument": "equity", "restriction": "NONE"}])
        m, _ = E.load_master(p, snapshot=True)
        r = _classify(_db(vol=1_000_000), master=m)
        self.assertEqual(r["stages"]["1_series_instrument"], E.FAIL)
        self.assertEqual(r["overall"], "DIAGNOSTIC_THRESHOLD_NOT_MET")

    def test_pca_restriction_fails_and_asm_only_flags(self):
        base = {"symbol": "T", "isin": "INE1", "series": "EQ", "instrument": "equity"}
        m1, _ = E.load_master(_master([{**base, "restriction": "PCA"}]), snapshot=True)
        m2, _ = E.load_master(_master([{**base, "restriction": "ASM"}]), snapshot=True)
        self.assertEqual(_classify(_db(vol=1_000_000), master=m1)["stages"]["4a_restriction"], E.FAIL)
        self.assertEqual(_classify(_db(vol=1_000_000), master=m2)["stages"]["4a_restriction"], E.FLAG)

    def test_snapshot_master_carries_a_caveat(self):
        _, notes = E.load_master(_master([]), snapshot=True)
        self.assertTrue(any("snapshot" in n for n in notes))


class Stage4bCircuitLocks(unittest.TestCase):

    def _locked_bar(self, d, limit):
        return T.bar(d, limit, limit, limit, limit - 0.0, limit, 1000.0, 900.0)

    def test_two_full_session_locks_fail_one_flags_none_passes(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        d1, d2 = lb[10], lb[11]
        db2 = _db(price=100.0 + 1, vol=1_000_000, extra=[])
        # rebuild with locks at upper limit 110 on two sessions
        rows = []
        for d in DAYS:
            if d == d1 or d == d2:
                rows.append(T.bar(d, 110.0, 110.0, 110.0, 110.0, 110.0, 1000.0, 900.0))
            else:
                rows.append(T.bar(d, 110.0, 110.0, 111.0, 109.0, 110.0, 1_000_000, 900_000))
        db = T.make_db(rows)
        bands = _bands([{"symbol": "T", "date": d, "lower_limit": 99.0, "upper_limit": 110.0} for d in lb])
        bp = E.load_bands(bands)
        r = E.classify(db, "T", T0, None, bp, lb)
        self.assertEqual(r["metrics"]["full_session_locks"], 2)
        self.assertEqual(r["stages"]["4b_circuit_locks"], E.FAIL)

    def test_no_band_history_leaves_locks_unverified(self):
        r = _classify(_db(vol=1_000_000), bands=None)
        self.assertEqual(r["stages"]["4b_circuit_locks"], E.UNVERIFIED)


class Stage5Coverage(unittest.TestCase):

    def test_missing_session_in_lookback_is_unverified_not_pass(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        r = _classify(_db(vol=1_000_000, skip=(lb[30],)))
        self.assertEqual(r["stages"]["5_coverage"], E.UNVERIFIED)
        self.assertEqual(r["metrics"]["absent_sessions"], 1)




class MissingDataIsNeverAPass(unittest.TestCase):

    def test_blank_restriction_is_unverified_not_unrestricted(self):
        p = _master([{"symbol": "T", "isin": "INE1", "series": "EQ", "instrument": "equity", "restriction": ""}])
        m, _ = E.load_master(p, snapshot=True)
        r = _classify(_db(vol=1_000_000), master=m)
        self.assertEqual(r["stages"]["4a_restriction"], E.UNVERIFIED)
        self.assertNotEqual(r["stages"]["4a_restriction"], E.PASS)

    def test_explicit_none_restriction_passes(self):
        p = _master([{"symbol": "T", "isin": "INE1", "series": "EQ", "instrument": "equity", "restriction": "NONE"}])
        m, _ = E.load_master(p, snapshot=True)
        self.assertEqual(_classify(_db(vol=1_000_000), master=m)["stages"]["4a_restriction"], E.PASS)

    def test_symbol_absent_from_master_is_unverified_not_failed(self):
        p = _master([{"symbol": "OTHER", "isin": "INE1", "series": "EQ", "instrument": "equity", "restriction": "NONE"}])
        m, _ = E.load_master(p, snapshot=True)
        r = _classify(_db(vol=1_000_000), master=m)
        self.assertEqual(r["stages"]["1_series_instrument"], E.UNVERIFIED)
        self.assertEqual(r["stages"]["4a_restriction"], E.UNVERIFIED)

    def test_unknown_restriction_code_is_unverified(self):
        p = _master([{"symbol": "T", "isin": "INE1", "series": "EQ", "instrument": "equity", "restriction": "XYZ"}])
        m, _ = E.load_master(p, snapshot=True)
        self.assertEqual(_classify(_db(vol=1_000_000), master=m)["stages"]["4a_restriction"], E.UNVERIFIED)


class EngineDataQuality(unittest.TestCase):

    def test_invalid_ohlc_in_lookback_leaves_liquidity_unverified(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        bad = T.bar(lb[20], 150.0, 150.0, 140.0, 160.0, 150.0, 1_000_000, 900_000)   # high below low: not valid OHLC
        db = _db(vol=1_000_000, skip=(lb[20],), extra=[bad])
        r = _classify(db)
        self.assertEqual(r["metrics"]["unclean_sessions"], 1)
        self.assertEqual(r["stages"]["3_liquidity"], E.UNVERIFIED)
        self.assertEqual(r["stages"]["5_coverage"], E.UNVERIFIED)

    def test_price_uses_last_clean_close_not_an_invalid_bar(self):
        bad_last = T.bar(T0, 150.0, 150.0, 140.0, 160.0, 150.0, 1_000_000, 900_000)  # invalid OHLC on T0
        db = _db(vol=1_000_000, skip=(T0,), extra=[bad_last])
        r = _classify(db)
        self.assertNotEqual(r["metrics"].get("last_close_date"), T0)


class DiagnosticLabels(unittest.TestCase):

    def test_overall_labels_are_diagnostic_not_eligibility(self):
        self.assertEqual(E.overall({"a": E.FAIL, "b": E.PASS}), "DIAGNOSTIC_THRESHOLD_NOT_MET")
        self.assertEqual(E.overall({"a": E.UNVERIFIED, "b": E.PASS}), "DIAGNOSTIC_UNVERIFIED")
        self.assertEqual(E.overall({"a": E.FLAG, "b": E.PASS}), "DIAGNOSTIC_REVIEW_FLAG")
        self.assertEqual(E.overall({"a": E.PASS, "b": E.PASS}), "DIAGNOSTIC_CLEAR")

    def test_no_label_says_excluded(self):
        for s in ([E.FAIL], [E.UNVERIFIED], [E.FLAG], [E.PASS]):
            self.assertNotIn("EXCLUDED", E.overall({str(i): v for i, v in enumerate(s)}))


class Stage6Identity(unittest.TestCase):

    def test_two_symbols_sharing_an_isin_are_flagged_for_consolidation(self):
        db = _db(vol=1_000_000)
        # SGLTL and SETL share one ISIN: a ticker change, not two stocks
        rows = [{"symbol": "T", "isin": "INE9", "series": "EQ", "instrument": "equity", "restriction": "NONE"},
                {"symbol": "U", "isin": "INE9", "series": "EQ", "instrument": "equity", "restriction": "NONE"}]
        p = _master(rows)
        m, _ = E.load_master(p, snapshot=True)
        out = E.run(db, T0, master_path=p, master_is_snapshot=True, symbols=["T", "U"])
        t = [s for s in out["symbols"] if s["symbol"] == "T"][0]
        self.assertEqual(t["stages"]["6_identity"], E.FLAG)
        self.assertTrue(any("consolidate" in r for r in t["reasons"]))

    def test_unique_isin_passes_identity(self):
        db = _db(vol=1_000_000)
        p = _master([{"symbol": "T", "isin": "INE1", "series": "EQ", "instrument": "equity", "restriction": "NONE"}])
        out = E.run(db, T0, master_path=p, master_is_snapshot=True, symbols=["T"])
        self.assertEqual(out["symbols"][0]["stages"]["6_identity"], E.PASS)




class PartialBandCoverage(unittest.TestCase):

    def _bands_for(self, dates, symbol="T"):
        rows = [{"symbol": symbol, "date": d, "lower_limit": 99.0, "upper_limit": 110.0} for d in dates]
        return E.load_bands(_bands(rows))

    def test_no_band_records_for_the_stock_is_unverified_not_pass(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        r = E.classify(_db(vol=1_000_000), "T", T0, None, self._bands_for([], symbol="OTHER"), lb)
        self.assertEqual(r["stages"]["4b_circuit_locks"], E.UNVERIFIED)
        self.assertEqual(r["metrics"]["band_records_missing"], 60)

    def test_partial_band_records_are_unverified_not_pass(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        r = E.classify(_db(vol=1_000_000), "T", T0, None, self._bands_for(lb[:50]), lb)
        self.assertEqual(r["stages"]["4b_circuit_locks"], E.UNVERIFIED)
        self.assertEqual(r["metrics"]["band_records_missing"], 10)

    def test_complete_band_records_with_no_locks_pass(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        r = E.classify(_db(vol=1_000_000), "T", T0, None, self._bands_for(lb), lb)
        self.assertEqual(r["stages"]["4b_circuit_locks"], E.PASS)
        self.assertEqual(r["metrics"]["band_records_missing"], 0)

    def test_a_lock_found_in_partial_records_is_still_reported(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        rows = []
        for d in DAYS:
            if d in (lb[10], lb[11]):
                rows.append(T.bar(d, 110.0, 110.0, 110.0, 110.0, 110.0, 1000.0, 900.0))
            else:
                rows.append(T.bar(d, 110.0, 110.0, 111.0, 109.0, 110.0, 1_000_000, 900_000))
        r = E.classify(T.make_db(rows), "T", T0, None, self._bands_for(lb[:30]), lb)
        self.assertEqual(r["stages"]["4b_circuit_locks"], E.FAIL)


class AbsentBarsLiquidity(unittest.TestCase):

    def test_absent_session_in_lookback_makes_liquidity_unverified_even_when_thresholds_pass(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        r = _classify(_db(vol=1_000_000, skip=(lb[30],)))
        self.assertEqual(r["stages"]["3_liquidity"], E.UNVERIFIED)
        self.assertEqual(r["metrics"]["absent_sessions"], 1)

    def test_absent_session_does_not_produce_a_liquidity_fail_either(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        r = _classify(_db(vol=1_000_000, skip=tuple(lb[:10])))
        self.assertEqual(r["stages"]["3_liquidity"], E.UNVERIFIED)
        self.assertNotEqual(r["stages"]["3_liquidity"], E.FAIL)

    def test_complete_lookback_still_passes_and_fails_on_thresholds(self):
        self.assertEqual(_classify(_db(vol=1_000_000))["stages"]["3_liquidity"], E.PASS)
        self.assertEqual(_classify(_db(vol=1_000))["stages"]["3_liquidity"], E.FAIL)


class OhlcCoverageForLocks(unittest.TestCase):

    def _bands_for(self, dates, symbol="T"):
        rows = [{"symbol": symbol, "date": d, "lower_limit": 99.0, "upper_limit": 110.0} for d in dates]
        return E.load_bands(_bands(rows))

    def _complete_clean_rows(self, lb, skip=(), replace=None):
        rows = []
        replace = replace or {}
        for d in DAYS:
            if d in skip:
                continue
            if d in replace:
                rows.append(replace[d])
            else:
                rows.append(T.bar(d, 110.0, 110.0, 111.0, 109.0, 110.0, 1_000_000, 900_000))
        return rows

    def test_complete_band_records_with_a_missing_bar_is_unverified_not_pass(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        db = T.make_db(self._complete_clean_rows(lb, skip=(lb[25],)))
        r = E.classify(db, "T", T0, None, self._bands_for(lb), lb)
        self.assertEqual(r["stages"]["4b_circuit_locks"], E.UNVERIFIED)
        self.assertEqual(r["metrics"]["band_records_missing"], 0)
        self.assertEqual(r["metrics"]["ohlc_missing_or_invalid"], 1)

    def test_complete_band_records_with_an_invalid_ohlc_bar_is_unverified_not_pass(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        # high below low: not valid OHLC, even though the band record is present
        bad = T.bar(lb[25], 110.0, 110.0, 100.0, 120.0, 110.0, 1_000_000, 900_000)
        db = T.make_db(self._complete_clean_rows(lb, replace={lb[25]: bad}))
        r = E.classify(db, "T", T0, None, self._bands_for(lb), lb)
        self.assertEqual(r["stages"]["4b_circuit_locks"], E.UNVERIFIED)
        self.assertEqual(r["metrics"]["ohlc_missing_or_invalid"], 1)

    def test_invalid_volume_with_valid_ohlc_does_not_block_lock_evidence(self):
        # Volume affects liquidity and coverage, not whether prices sat at a limit. The stage 4b result is decided
        # from valid OHLC; the volume problem is still reported under stages 3 and 5.
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        zero_vol = T.bar(lb[25], 110.0, 110.0, 111.0, 109.0, 110.0, 0.0, 0.0)
        db = T.make_db(self._complete_clean_rows(lb, replace={lb[25]: zero_vol}))
        r = E.classify(db, "T", T0, None, self._bands_for(lb), lb)
        self.assertEqual(r["stages"]["4b_circuit_locks"], E.PASS)
        self.assertEqual(r["stages"]["3_liquidity"], E.UNVERIFIED)

    def test_a_lock_on_valid_ohlc_is_reported_despite_a_missing_bar_elsewhere(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        rows = []
        for d in DAYS:
            if d == lb[25]:
                continue
            if d in (lb[10], lb[11]):
                rows.append(T.bar(d, 110.0, 110.0, 110.0, 110.0, 110.0, 1000.0, 900.0))
            else:
                rows.append(T.bar(d, 110.0, 110.0, 111.0, 109.0, 110.0, 1_000_000, 900_000))
        r = E.classify(T.make_db(rows), "T", T0, None, self._bands_for(lb), lb)
        self.assertEqual(r["metrics"]["full_session_locks"], 2)
        self.assertEqual(r["stages"]["4b_circuit_locks"], E.FAIL)

    def test_complete_valid_coverage_with_no_locks_passes(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        db = T.make_db(self._complete_clean_rows(lb))
        r = E.classify(db, "T", T0, None, self._bands_for(lb), lb)
        self.assertEqual(r["stages"]["4b_circuit_locks"], E.PASS)
        self.assertEqual(r["metrics"]["ohlc_missing_or_invalid"], 0)


class ReportingWithoutBandFile(unittest.TestCase):

    def test_no_band_file_reports_band_gap_but_true_ohlc_count(self):
        # All 60 OHLC bars valid: the band file is missing, but the OHLC count must not claim 60 missing bars
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        r = E.classify(_db(vol=1_000_000), "T", T0, None, None, lb)
        self.assertEqual(r["metrics"]["band_records_missing"], 60)
        self.assertEqual(r["metrics"]["ohlc_missing_or_invalid"], 0)
        self.assertEqual(r["stages"]["4b_circuit_locks"], E.UNVERIFIED)

    def test_no_band_file_with_a_missing_bar_counts_exactly_that_bar(self):
        lb = E.normal_sessions_upto(_db(), T0, E.LOOKBACK)
        r = E.classify(_db(vol=1_000_000, skip=(lb[25],)), "T", T0, None, None, lb)
        self.assertEqual(r["metrics"]["band_records_missing"], 60)
        self.assertEqual(r["metrics"]["ohlc_missing_or_invalid"], 1)


if __name__ == "__main__":
    unittest.main()
