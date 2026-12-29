"""MP-05 opt-in interpretation of gate-approved capture_story_on evidence.

No analytical thresholds or engine states are calculated here. The caller
must use the application capture, which verifies the lifecycle replay.
"""
import market_story_grounded as G
import market_story_interpretive as I

VERSION = "mp05-structured-v1"


def field(text, basis):
    return {"text": text, "basis": basis}


def price(x):
    return f"{x:,.2f}"


def signed(x):
    return f"{x:+.2f}%"


def reasons(gate):
    values = (gate or {}).get("reasons") or []
    return "; ".join(str(v).removeprefix("withheld: ") for v in values) or "comparison unavailable"


def withheld_summary(items):
    if not items:
        return "No additional withheld comparisons for this view."
    labels, causes = [], []
    for label, gate in items:
        labels.append(label)
        for cause in reasons(gate).split("; "):
            if cause not in causes:
                causes.append(cause)
    readable = ", ".join(causes).replace("observed_non_eq_series:", "non-EQ series ").replace(
        "delivery_baseline_insufficient:", "delivery baseline insufficient:")
    labels[-1] = ("and " if len(labels) > 1 else "") + labels[-1]
    return ", ".join(labels).capitalize() + " are withheld (" + readable + ")."


def direction(n):
    return "gain" if n > 0 else "decline" if n < 0 else "unchanged close"


def interpret(f, view, *, replay_verified=False):
    G.render(f, view)  # Check chronology, rules and canonical withholding.
    e = f["story_evidence"]
    a = e["availability"]
    if view == "daily":
        op, hi, lo, close = (f.get(k) for k in ("open", "high", "low", "close"))
        path = I.daily_path(f)
        prior = path[-1] if path and a.get("close_comparison_available") else None
        ret = f.get("result_pct") if a.get("close_comparison_available") else None
        volume = f.get("volume_ratio") if a.get("baseline_reliable") else None
        spread = f.get("spread_ratio") if a.get("baseline_reliable") else None
        delivery = f.get("delivery_pct") if a.get("delivery_available") else None
        median = f.get("delivery_pct_median_20") if a.get("delivery_baseline_reliable") else None
        qty = f.get("delivery_qty_ratio") if a.get("delivery_baseline_reliable") else None
        gap = G.daily_comparisons(f)
        pv_gate = e.get("daily_gate", {}).get("price_volume")
        delivery_gate = e.get("daily_gate", {}).get("delivery")
    elif view == "weekly":
        op, hi, lo, close = (f.get("wk_" + k) for k in ("open", "high", "low", "close"))
        path = I.weekly_path(f)
        prior = None
        ret = f.get("wk_open_to_close_pct") if a.get("weekly_candle_available") else None
        permitted = a.get("weekly_comparison_reliable") and e["weekly_gate"].get("allowed") is True
        volume = f.get("wk_volume_ratio") if permitted else None
        spread = f.get("wk_range_ratio") if permitted else None
        delivery = f.get("wk_delivery_pct") if a.get("weekly_candle_available") else None
        median = f.get("wk_delivery_pct_median_20") if permitted else None
        qty = f.get("wk_delivery_qty_ratio") if permitted else None
        gap = None
        pv_gate = delivery_gate = e.get("weekly_gate")
    else:
        raise ValueError("unknown view")
    if not all(G.number(v) for v in (op, hi, lo, close)):
        raise ValueError("candle unavailable")

    # A prior eligible session bar is independent of the rolling ratio gate.
    if view == "daily" and prior and G.number(prior["high"]) and G.number(prior["low"]):
        day = prior["day"]
        if close > prior["high"]:
            control = f"The close cleared the {day} high of {price(prior['high'])}, ending at {price(close)}"
            level, source = prior["high"], "prior session high"
        elif close < prior["low"]:
            control = f"The close fell below the {day} low of {price(prior['low'])}, ending at {price(close)}"
            level, source = prior["low"], "prior session low"
        else:
            control = f"The close of {price(close)} remained inside the {day} range of {price(prior['low'])} to {price(prior['high'])}"
            if G.number(ret) and ret > 0:
                level, source = prior["high"], "prior session high"
            elif G.number(ret) and ret < 0:
                level, source = prior["low"], "prior session low"
            else:
                level, source = prior["close"], "prior session close"
        control += f"; the session closed {'at its high' if close == hi else 'at its low' if close == lo else 'in the upper half of its range' if close > (hi+lo)/2 else 'in the lower half of its range' if close < (hi+lo)/2 else 'at the midpoint of its range'}."
        if G.number(ret):
            change = f"The close-to-close move was {signed(ret)}"
            if len(path) > 0 and G.number(prior["ret"]):
                change += f", against {signed(prior['ret'])} on {day}"
            change += "."
        else:
            change = "The close-to-close comparison is unavailable."
        if gap:
            change += " " + gap
        if gap and G.number(ret) and ret > 0 and f["gap_pct"] < 0 and close <= prior["high"]:
            change += " The recovery remained within the previous range after a lower opening."
        elif gap and G.number(ret) and ret < 0 and f["gap_pct"] > 0:
            change += " The higher opening gave way to a lower close."
    elif view == "weekly":
        label = "completed week" if a.get("week_complete") else "week to date"
        side = "above" if close > op else "below" if close < op else "at"
        loc = "upper" if close > (hi+lo)/2 else "lower" if close < (hi+lo)/2 else "middle"
        control = f"The {label} closed {side} its open of {price(op)}, at {price(close)} in the {loc} part of the {price(lo)}–{price(hi)} range."
        level, source = op, "weekly open"
        valid = [p for p in path if G.number(p["ret"])]
        if valid:
            first, last = valid[0], valid[-1]
            change = f"The first recorded session had a {direction(first['ret'])} ({signed(first['ret'])}) on {first['day']}; the last had a {direction(last['ret'])} ({signed(last['ret'])}) on {last['day']}."
            if any(p["ret"] < 0 for p in valid[:-1]) and last["ret"] > 0:
                decline = next(p for p in reversed(valid[:-1]) if p["ret"] < 0)
                change += f" The {signed(decline['ret'])} decline on {decline['day']} preceded the late recovery, which {'left the week below its open' if close < op else 'ended above the weekly open' if close > op else 'ended at the weekly open'}."
            elif any(p["ret"] > 0 for p in valid[:-1]) and last["ret"] < 0:
                gain = next(p for p in reversed(valid[:-1]) if p["ret"] > 0)
                change += f" The {signed(gain['ret'])} gain on {gain['day']} preceded the final decline, which {'left the week below its open' if close < op else 'left the week above its open' if close > op else 'left the week at its open'}."
        else:
            change = "No qualifying ordered session comparison is available."
    else:
        side = "above" if close > op else "below" if close < op else "at"
        control = f"The session closed {side} its open of {price(op)}, at {price(close)} within {price(lo)} to {price(hi)}."
        change = "No qualifying prior session comparison is available at this cutoff."
        raw = reasons(pv_gate)
        if "observed_non_eq_series:" in raw and not a.get("close_comparison_available"):
            change += " The recorded non-EQ interruption limits comparison with the returning EQ session."
        if gap:
            change += " " + gap
        level, source = op, "session open"

    notes, withheld = [], []
    if G.number(volume) and G.number(spread):
        v = "above" if volume > 1 else "below" if volume < 1 else "at"
        w = "above" if spread > 1 else "below" if spread < 1 else "at"
        notes.append(f"Volume was {volume:.2f}x and range {spread:.2f}x their prior-20 references.")
        if G.number(ret):
            notes.append(f"The {direction(ret)} came with {v}-reference volume and a {w}-reference range.")
    else:
        withheld.append(("prior-20 range and volume comparisons", pv_gate))
    if G.number(delivery):
        notes.append(f"Delivery was {delivery:.2f}% of traded quantity.")
    if G.number(delivery) and G.number(median) and G.number(qty):
        rel = "above" if delivery > median else "below" if delivery < median else "at"
        notes.append(f"Delivery share was {rel} its median of {median:.2f}%, with delivered quantity {qty:.2f}x reference.")
        if delivery > median and qty < 1:
            notes.append("The participation signals were mixed, with a higher delivery share but less delivered quantity than reference.")
    else:
        withheld.append(("prior-20 delivery comparisons", delivery_gate))
    if view == "weekly" and not a.get("weekly_comparison_reliable"):
        withheld.append(("prior-week price comparisons", pv_gate))
    if view == "daily" and not a.get("gap_and_intraday_available"):
        withheld.append(("gap and intraday comparisons", {"reasons": ["comparison unavailable at this cutoff"]}))
    if view == "daily" and not a.get("close_comparison_available"):
        withheld.append(("previous-close comparison", {"reasons": ["no qualifying previous-close reference at this cutoff"]}))

    alternative = "No competing reading is supported by the available evidence."
    if (view == "daily" and prior and G.number(ret) and ret > 0
            and G.number(volume) and volume < 1 and G.number(delivery)
            and G.number(median) and delivery > median
            and G.number(prior["low"]) and G.number(prior["high"])
            and prior["low"] <= close <= prior["high"]):
        alternative = ("The gain suggests recovery, while the close inside the prior range and "
                       "mixed volume and delivery comparisons also leave range trading possible.")
    events = e.get("lifecycle_events")
    if not replay_verified:
        lifecycle = field("Lifecycle replay verification is unavailable.", "unavailable")
    elif events is None:
        raise ValueError("verified replay missing event list")
    elif not events:
        lifecycle = field("Replay verified; no qualifying engine candidate through this cutoff.", "engine")
    else:
        lifecycle = field(" ".join(I._lifecycle(events)), "engine")

    if source == "prior session high" and close > level:
        test = f"A later close above the prior session high of {price(level)} would support holding the break. A close back below it would challenge that reading."
    elif source == "prior session high":
        test = f"A later close above the prior session high of {price(level)} would support recovery beyond the range. A close below it would leave that break unproven."
    elif source == "prior session low":
        test = f"A later close below the prior session low of {price(level)} would support downside continuation. A close back above it would challenge that reading."
    elif close > level:
        test = f"A later close above the {source} of {price(level)} would support this reading; a close below it would challenge it."
    elif close < level:
        test = f"A later close below the {source} of {price(level)} would support this reading; a close above it would challenge it."
    else:
        test = f"A later close on either side of the {source} of {price(level)} would clarify direction."
    return {
        "controlling_behaviour": field(control, "observed structure"),
        "change": field(change, "observed comparison"),
        "effort_result": {**field(" ".join(notes), "gate-controlled"), "withheld": withheld},
        "competing_explanation": field(alternative, "provisional"),
        "evidence_support": field("This reading is provisional; the observations do not establish a reversal.", "provisional"),
        "next_test": field(test, "provisional"),
        "lifecycle": lifecycle,
    }


def render(f, view):
    s = interpret(f, view, replay_verified=True)
    body = [s[k]["text"] for k in ("controlling_behaviour", "change", "effort_result")]
    if not s["competing_explanation"]["text"].startswith("No competing"):
        body.append(s["competing_explanation"]["text"])
    body.extend([s["evidence_support"]["text"], s["lifecycle"]["text"]])
    opened = withheld_summary(s["effort_result"]["withheld"])
    return ("Where the story stands\n" + "\n\n".join(x for x in body if x) +
            "\n\nWhat remains open\n" + opened +
            "\n\nWhat to watch\n" + s["next_test"]["text"])


def validate(text, facts, view):
    if text != render(facts, view):
        raise ValueError("structured narrative differs from evidence")
    return True
