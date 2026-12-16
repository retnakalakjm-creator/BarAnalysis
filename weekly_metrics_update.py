# ---------------------------------------------------------------------------
# UPDATE FOR metrics.py
#
# 1. Replace the whole existing `def weekly_metrics(df):` function in metrics.py
#    with the weekly_metrics function below.
# 2. Replace the existing `def compute_layer1(...)` function with the
#    compute_layer1 function at the bottom of this file.
#
# Nothing else in metrics.py changes.
# ---------------------------------------------------------------------------


def weekly_metrics(df, holidays=frozenset()):
    today = df.iloc[-1]["date"]
    cur_week = _week_start(today)
    d = df[~df["special"]].copy()
    d["week"] = d["date"].apply(_week_start)

    weeks = []
    for wk, g in d.groupby("week", sort=True):
        g = g.sort_values("date")
        vol = g["volume"].sum()
        dq = g["deliv_qty"].sum() if g["deliv_qty"].notna().all() else None
        weeks.append({
            "week": wk, "n": len(g),
            "high": g["high"].max(), "low": g["low"].min(),
            "close": g["close"].iloc[-1], "prev_close": g["prev_close"].iloc[0],
            "range": g["high"].max() - g["low"].min(), "volume": vol, "deliv_qty": dq,
            "dly_pct": dq / vol * 100 if (dq is not None and vol > 0) else None,
        })
    wt = pd.DataFrame(weeks)
    cur = wt[wt["week"] == cur_week]
    if cur.empty:
        return {"week_start": cur_week, "week_status": "unavailable"}
    cur = cur.iloc[0]

    # complete = the week's Friday has passed, or every remaining weekday is a marked holiday
    tday = pd.Timestamp(today)
    friday = pd.Timestamp(cur_week) + pd.Timedelta(days=4)
    if tday >= friday:
        status = "complete"
    else:
        rest = pd.bdate_range(tday + pd.Timedelta(days=1), friday)
        status = ("complete" if len(rest) and all(x.strftime("%Y-%m-%d") in holidays for x in rest)
                  else "week to date")
    partial = status == "week to date"

    prior_all = wt[(wt["week"] < cur_week) & (wt["n"] >= MIN_WEEK_SESSIONS)]
    prior = prior_all.tail(N)
    enough = len(prior) >= N
    prev = prior.iloc[-1] if len(prior) else None

    rng = cur["range"]
    w = {
        "week_start": cur_week,
        "week_status": status,
        "week_sessions": int(cur["n"]),
        "week_high": _none(cur["high"]), "week_low": _none(cur["low"]),
        "week_close": _none(cur["close"]),
        "week_result_pct": _none((cur["close"] - cur["prev_close"]) / cur["prev_close"] * 100),
        "week_close_location_pct": _none((cur["close"] - cur["low"]) / rng * 100) if rng > 0 else None,
        "week_dly_pct": _none(cur["dly_pct"]),
        "prior_weeks_used": len(prior),
    }
    if enough and not partial:
        # complete week: week total against the prior 20 week totals
        w["week_range_ratio"] = _ratio(rng, prior["range"].mean())
        w["week_volume_ratio"] = _ratio(cur["volume"], prior["volume"].mean())
        w["week_dly_qty_ratio"] = _ratio(cur["deliv_qty"], prior["deliv_qty"].mean())
        w["week_ratio_basis"] = "week total vs prior 20 week totals"
    elif enough and partial:
        # week to date: average per session against the prior 20 weeks' average per session
        n = cur["n"]
        w["week_range_ratio"] = None   # a partial week's range is not comparable with a full week's
        w["week_volume_ratio"] = _ratio(cur["volume"] / n, (prior["volume"] / prior["n"]).mean())
        w["week_dly_qty_ratio"] = _ratio(cur["deliv_qty"] / n, (prior["deliv_qty"] / prior["n"]).mean())
        w["week_ratio_basis"] = "average per session vs prior 20 weeks' average per session (week to date)"
    else:
        for k in ["week_range_ratio", "week_volume_ratio", "week_dly_qty_ratio"]:
            w[k] = None
        w["week_ratio_basis"] = "Unavailable: fewer than 20 prior comparable weeks"
    w["week_dly_pct_median_20"] = _none(prior["dly_pct"].median()) if enough else None

    if prev is not None:
        w["prior_week_high"] = _none(prev["high"])
        w["prior_week_low"] = _none(prev["low"])
        w["breached_prior_week_high"] = bool(cur["high"] > prev["high"])
        w["breached_prior_week_low"] = bool(cur["low"] < prev["low"])
        w["closed_above_prior_week_low"] = bool(cur["close"] > prev["low"])
        w["closed_below_prior_week_low"] = bool(cur["close"] < prev["low"])
        w["week_high_vs_prior"] = ("higher" if cur["high"] > prev["high"]
                                   else "lower" if cur["high"] < prev["high"] else "equal")
        w["week_low_vs_prior"] = ("higher" if cur["low"] > prev["low"]
                                  else "lower" if cur["low"] < prev["low"] else "equal")
    else:
        for k in ["prior_week_high", "prior_week_low", "breached_prior_week_high", "breached_prior_week_low",
                  "closed_above_prior_week_low", "closed_below_prior_week_low", "week_high_vs_prior",
                  "week_low_vs_prior"]:
            w[k] = None

    w["week_direction"] = _direction(cur["close"], prev["close"]) if prev is not None else None
    return w


def compute_layer1(symbol, day, db=DB):
    df = load_bars(symbol, day, db)
    try:
        with sqlite3.connect(db) as c:
            hol = frozenset(r[0] for r in c.execute("SELECT date FROM holidays"))
    except sqlite3.OperationalError:
        hol = frozenset()   # no holidays table yet
    return {"symbol": symbol, "daily": daily_metrics(df), "weekly": weekly_metrics(df, hol)}
