"""Offline factual narrative candidate. Does not call providers or write databases."""
import math
import re
from datetime import date

VERSION = "g3-grounded-preview-v5.1"


def daily_comparisons(f):
    """Use the publication gate for gap and intraday observations."""
    e = f["story_evidence"]
    if not e["availability"].get("gap_and_intraday_available"):
        return None
    gap = f.get("gap_pct")
    intraday = e.get("metrics", {}).get("open_to_close_pct")
    if not number(gap) or not number(intraday):
        raise ValueError("gap/intraday marked available without values")
    return (f"The opening gap versus the previous close was {fmt(gap, '%', True)}. "
            f"The open-to-close move was {fmt(intraday, '%', True)}.")

def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)

def fmt(x, suffix="", signed=False):
    if not number(x):
        raise ValueError("non-finite or missing number")
    return (f"{x:+.2f}" if signed else f"{x:.2f}") + suffix

def parsed_pct(text):
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?%", text):
        return None
    return float(text[:-1])

def weekly_synthesis(path):
    """Summarize reported close-to-close moves in chronological order."""
    returns = [(day, parsed_pct(detail[0])) for day, detail in path]
    if not returns or any(v is None for _, v in returns) or len(returns) < 2:
        return None
    first, last = returns[0], returns[-1]
    prior = returns[:-1]
    def move(v):
        return "gain" if v > 0 else "decline" if v < 0 else "flat move"
    changes = [(d, v) for d, v in prior if v != 0]
    if not changes:
        return f"Earlier reported closes were unchanged before the {move(last[1])} on {last[0]}."
    strongest = min(changes, key=lambda x: x[1])
    if strongest[1] < 0 and last[1] > 0:
        return (f"After a {abs(strongest[1]):.2f}% decline on {strongest[0]}, "
                f"the final session gained {last[1]:.2f}% on {last[0]}. "
                "These are close-to-close moves.")
    if last[1] < 0 and any(v > 0 for _, v in prior):
        return f"Earlier gains gave way to a {abs(last[1]):.2f}% decline on {last[0]}."
    return f"The first reported session had a {move(first[1])} on {first[0]}, and the final session had a {move(last[1])} on {last[0]}."

def weekly_context(f, comparison_allowed):
    loc = f.get("wk_close_loc_pct")
    volume = f.get("wk_volume_ratio")
    parts = []
    if number(loc) and 0 <= loc <= 100:
        position = "at the high" if loc == 100 else "at the low" if loc == 0 else "in the upper half of the range" if loc > 50 else "in the lower half of the range" if loc < 50 else "at the midpoint of the range"
        parts.append("The weekly close was " + position + ".")
    if comparison_allowed and number(volume):
        relation = "below" if volume < 1 else "above" if volume > 1 else "at"
        parts.append(f"Weekly volume per session was {relation} the prior-20-week reference ({fmt(volume, 'x')}).")
    return parts


def lifecycle_summary(events):
    groups = {}
    for ev in events:
        groups.setdefault(ev["candidate_id"], []).append(ev)
    lines = []
    for ident, seq in groups.items():
        level = seq[0].get("level")
        level_text = fmt(level) if number(level) else "unavailable"
        # Retain changes of status and the last retest in the short account.
        significant = [ev for ev in seq if ev["status"] != "RETEST"]
        if seq[-1]["status"] == "RETEST":
            significant.append(seq[-1])
        steps = ", ".join(f"{ev['status'].lower()} on {ev['event_date']}" for ev in significant)
        lines.append(f"Level {level_text} ({ident}) was recorded as {steps}.")
    return lines

def render(f, view):
    if view not in ("daily", "weekly"):
        raise ValueError("unknown view")
    e = f["story_evidence"]
    a = e["availability"]
    cutoff = date.fromisoformat(f["date"])
    stands, open_items, watch = [], [], []
    def candle(prefix, label):
        vals = [f.get(prefix + k) for k in ("open", "high", "low", "close")]
        if not all(number(v) for v in vals):
            open_items.append(label + " OHLC is unavailable.")
            return False
        op, hi, lo, cl = vals
        if not lo <= min(op, cl) <= max(op, cl) <= hi:
            raise ValueError("inconsistent " + label + " candle")
        stands.append(f"{label} opened at {fmt(op)}, ranged from {fmt(lo)} to {fmt(hi)}, and closed at {fmt(cl)}.")
        direction = "above" if cl > op else "below" if cl < op else "at"
        stands.append(f"The close was {direction} the opening price.")
        return True
    def reasons(gate):
        return "; ".join(str(x).removeprefix("withheld: ").replace("observed_non_eq_series:", "non-EQ series ").replace("delivery_baseline_insufficient:", "delivery history insufficient:") for x in gate.get("reasons", []))
    if view == "daily":
        if candle("", "The session"):
            if a.get("close_comparison_available") and number(f.get("result_pct")):
                stands.append("The close-to-close change was " + fmt(f["result_pct"], "%", True) + ".")
            if a.get("close_location_available") and number(f.get("close_loc_pct")):
                stands.append("The close was " + fmt(f["close_loc_pct"], "%") + " of the way from the low to the high of the session range.")
            if a.get("delivery_available") and number(f.get("delivery_pct")):
                stands.append("Delivery accounted for " + fmt(f["delivery_pct"], "%") + " of traded quantity.")
            else:
                open_items.append("Delivery percentage is unavailable.")
        if a.get("close_location_available") and number(f.get("close_loc_pct")):
            if f["close_loc_pct"] == 100:
                stands.append("The session closed at its high.")
            elif f["close_loc_pct"] == 0:
                stands.append("The session closed at its low.")
            elif f["close_loc_pct"] < 50:
                stands.append("The close lay in the lower half of the session range.")
            elif f["close_loc_pct"] > 50:
                stands.append("The close lay in the upper half of the session range.")
        if a.get("close_comparison_available") is not True:
            open_items.append("The previous-close comparison is unavailable at this cutoff.")
        comparison = daily_comparisons(f)
        if comparison:
            stands.append(comparison)
        else:
            open_items.append("Gap and intraday comparisons are withheld at this cutoff.")
        if a.get("baseline_reliable"):
            if number(f.get("volume_ratio")):
                relation = "below" if f["volume_ratio"] < 1 else "above" if f["volume_ratio"] > 1 else "equal to"
                if a.get("close_comparison_available") and number(f.get("result_pct")) and f["result_pct"] > 0 and f["volume_ratio"] < 1:
                    stands.append("The price advance occurred with below-reference trading volume.")
                else:
                    stands.append("Trading volume was " + relation + " its prior-20-session reference.")
            parts = [label + " " + fmt(f[k], "x") for k, label in
                     (("spread_ratio", "range"), ("volume_ratio", "volume")) if number(f.get(k))]
            if parts:
                stands.append("Against the prior 20 sessions, " + " and ".join(parts) + ".")
        else:
            raw = (e.get("daily_gate") or {}).get("price_volume", {}).get("reasons", [])
            interrupted = any("non_eq_series" in str(r) for r in raw)
            why = "The baseline overlaps a non-EQ interruption." if interrupted else "The comparable session baseline is unavailable."
            open_items.append("Prior-20 session range and volume comparisons are withheld. " + why)
        if a.get("delivery_baseline_reliable"):
            if a.get("delivery_available") and number(f.get("delivery_pct")) and number(f.get("delivery_pct_median_20")) and number(f.get("delivery_qty_ratio")):
                pct = "above" if f["delivery_pct"] > f["delivery_pct_median_20"] else "below" if f["delivery_pct"] < f["delivery_pct_median_20"] else "equal to"
                qty = "below" if f["delivery_qty_ratio"] < 1 else "above" if f["delivery_qty_ratio"] > 1 else "equal to"
                stands.append("Delivery percentage was " + pct + " its prior median, while delivered quantity was " + qty + " its prior reference.")
            parts = [label + " " + fmt(f[k], suffix) for k, label, suffix in
                     (("delivery_qty_ratio", "delivered quantity", "x"), ("delivery_pct_median_20", "median delivery percentage", "%")) if number(f.get(k))]
            if parts:
                stands.append("Prior-20 session delivery reference: " + "; ".join(parts) + ".")
        else:
            open_items.append("Prior-20 session delivery comparisons are withheld until sufficient comparable delivery history is available.")
    else:
        if a.get("weekly_candle_available"):
            label = "The completed week" if a.get("week_complete") else "The week to date"
            if candle("wk_", label):
                stands.extend(weekly_context(f, e.get("weekly_gate", {}).get("allowed") is True and a.get("weekly_comparison_reliable") is True))
                for k, label, suffix, signed in (
                    ("wk_open_to_close_pct", "The weekly open-to-close change was ", "%", True),
                    ("wk_close_loc_pct", "The close was this far up the weekly range from the low: ", "%", False),
                    ("wk_delivery_pct", "Weekly delivery accounted for this share of traded quantity: ", "%", False)):
                    if number(f.get(k)):
                        stands.append(label + fmt(f[k], suffix, signed) + ".")
            summary = f.get("wk_daily_summary")
            if isinstance(summary, str) and summary != "Unavailable":
                lines = summary.split(" | ")
                parsed = []
                for line in lines:
                    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2}): (.+)", line.strip())
                    if not m or date.fromisoformat(m[1]) > cutoff:
                        raise ValueError("invalid weekly daily path")
                    parsed.append((m[1], m[2]))
                if [x[0] for x in parsed] != sorted(set(x[0] for x in parsed)):
                    raise ValueError("unordered weekly daily path")
                stands.append("Session details follow. Returns are close-to-close.")
                path = []
                for d, detail in parsed:
                    m = re.fullmatch(r"result (.*?), spread (.*?), volume (.*?) vs prior 20 sessions, close within range (.*?), delivery (.*)", detail)
                    if not m:
                        raise ValueError("unrecognized weekly session evidence")
                    ret, spread, vol, loc, delivery = m.groups()
                    path.append((d, (ret, spread, vol, loc, delivery)))
                    bits = []
                    if ret != "Unavailable": bits.append("the return was " + ret)
                    if loc != "Unavailable": bits.append("the close was at " + loc + " of the range from the low")
                    if delivery != "Unavailable": bits.append("delivery was " + delivery)
                    if spread != "Unavailable": bits.append("range was " + spread + " its prior-20-session reference")
                    if vol != "Unavailable": bits.append("volume was " + vol + " its prior-20-session reference")
                    stands.append(d + " — " + ("; ".join(bits) if bits else "session metrics unavailable") + ".")
                synthesis = weekly_synthesis(path)
                if synthesis:
                    stands.insert(1, synthesis)
            else:
                open_items.append("The ordered daily path is unavailable.")
        else:
            open_items.append("The weekly candle is unavailable.")
        if e.get("weekly_gate", {}).get("allowed") is True and a.get("weekly_comparison_reliable"):
            parts = [label + " " + fmt(f[k], "x") for k, label in (
                ("wk_range_ratio", "range"), ("wk_volume_ratio", "volume"),
                ("wk_delivery_qty_ratio", "delivered quantity")) if number(f.get(k))]
            if parts:
                stands.append("Prior-20-week references: " + "; ".join(parts) + ". Volume and delivered quantity use per-session weekly averages.")
            previous = f.get("wk_previous_weeks")
            if isinstance(previous, str) and previous != "Unavailable":
                for line in previous.split(" | "):
                    m = re.match(r"week of (\d{4}-\d{2}-\d{2}): ", line)
                    if not m or date.fromisoformat(m[1]) >= date.fromisoformat(f["wk_start"]):
                        raise ValueError("invalid prior-week reference")
                stands.append("Prior-week observations: " + previous + ".")
        else:
            why = reasons(e.get("weekly_gate") or {})
            open_items.append("Prior-20-week range, volume and delivery comparisons and prior-week price comparisons are withheld." + (" Reason: " + why + "." if why else ""))
    events = e.get("lifecycle_events", [])
    last = ""
    for ev in events:
        d = date.fromisoformat(ev["event_date"])
        if d > cutoff or ev["event_date"] < last or ev.get("rules_version") != "3g":
            raise ValueError("invalid lifecycle chronology or rules")
        last = ev["event_date"]
    if events:
        stands.append("Lifecycle through the cutoff:")
        stands.extend(lifecycle_summary(events))
        stands.append("Full dated evidence is in the companion lifecycle file.")
    if not events:
        open_items.append("No lifecycle events are recorded through this cutoff.")
    # Watch only recorded levels, without claiming an outcome or a trigger.
    if events:
        latest = events[-1]
        if number(latest.get("level")):
            watch.append(f"Track subsequent evidence for {latest['candidate_id']} at its recorded level of {fmt(latest['level'])}.")
    if not watch:
        prefix = "" if view == "daily" else "wk_"
        if number(f.get(prefix + "high")) and number(f.get(prefix + "low")) and (view == "daily" or a.get("weekly_candle_available")):
            watch.append("Watch how a later close relates to the recorded range of " + fmt(f[prefix + "low"]) + " to " + fmt(f[prefix + "high"]) + ".")
        else:
            watch.append("Review the next admitted observation before drawing a new conclusion.")
    sections = [("Where the story stands", stands), ("What remains open", open_items), ("What to watch", watch)]
    return "\n\n".join(title + "\n" + ("\n".join(lines) if lines else "No additional observations.") for title, lines in sections)

def validate(text, facts, view):
    # Exact whole-output comparison prevents added claims, altered figures or omitted sections.
    expected = render(facts, view)
    if text != expected:
        raise ValueError("narrative differs from evidence-derived rendering")
    return True
