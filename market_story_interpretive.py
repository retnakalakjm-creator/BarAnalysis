"""MP-03 opt-in deterministic interpretation of verified Market Story evidence.

Uses the existing grounded renderer as the evidence and cutoff guard. No model,
retrieval, database writes or analytical rule changes.
"""
from datetime import date
import re

import market_story_grounded as G

VERSION = "mp03-interpretive-preview-v2"
_NUM = r"[+-]?(?:\d[\d,]*)(?:\.\d+)?"
_PCT = rf"(?:{_NUM}%|Unavailable)"
_RATIO = rf"(?:{_NUM}x|Unavailable)"
_PRICE = rf"(?:{_NUM}|Unavailable)"
_PREV = re.compile(
    rf"(\d{{4}}-\d{{2}}-\d{{2}}): result ({_PCT}), close within range ({_PCT}), "
    rf"volume vs prior 20 ({_RATIO}), high ({_PRICE}), low ({_PRICE}), close ({_PRICE})")
_WEEK = re.compile(
    rf"(\d{{4}}-\d{{2}}-\d{{2}}): result ({_PCT}), spread ({_RATIO}), "
    rf"volume ({_RATIO}) vs prior 20 sessions, close within range ({_PCT}), delivery ({_PCT})")


def _num(s):
    if s == "Unavailable":
        return None
    return float(s.rstrip("%x").replace(",", ""))


def daily_path(f):
    """Prior observations are independently dated and supplied newest first."""
    raw = f.get("previous_sessions")
    if not isinstance(raw, str) or raw == "Unavailable":
        return []
    rows = []
    for line in raw.split(" | "):
        match = _PREV.fullmatch(line.strip())
        if not match:
            raise ValueError("unrecognized prior-session evidence")
        d, ret, loc, vol, high, low, close = match.groups()
        date.fromisoformat(d)
        if d >= f["date"]:
            raise ValueError("future or current prior-session evidence")
        rows.append(dict(day=d, ret=_num(ret), loc=_num(loc), vol=_num(vol),
                         high=_num(high), low=_num(low), close=_num(close)))
    if [r["day"] for r in rows] != sorted(set(r["day"] for r in rows), reverse=True):
        raise ValueError("unordered prior-session evidence")
    return rows[::-1]


def weekly_path(f):
    raw = f.get("wk_daily_summary")
    if not isinstance(raw, str) or raw == "Unavailable":
        return []
    rows = []
    for line in raw.split(" | "):
        match = _WEEK.fullmatch(line.strip())
        if not match:
            raise ValueError("unrecognized weekly session evidence")
        d, ret, spread, vol, loc, delivery = match.groups()
        date.fromisoformat(d)
        if d > f["date"] or (f.get("wk_start") and d < f["wk_start"]):
            raise ValueError("weekly path outside cutoff week")
        rows.append(dict(day=d, ret=_num(ret), spread=_num(spread), vol=_num(vol),
                         loc=_num(loc), delivery=_num(delivery)))
    if [r["day"] for r in rows] != sorted(set(r["day"] for r in rows)):
        raise ValueError("unordered weekly path")
    return rows


def _direction(v):
    return "gain" if v > 0 else "decline" if v < 0 else "flat close"


def _participation(ret, loc, vol):
    """Interpret relative participation without assigning a class of trader."""
    if not G.number(ret):
        return None
    if ret > 0:
        if G.number(vol) and vol < 1:
            return "The advance came on below-reference volume, so participation was limited."
        if G.number(vol) and vol > 1:
            return "The advance drew above-reference volume."
    if ret < 0:
        if G.number(vol) and vol > 1:
            return "The decline came with above-reference volume."
        if G.number(vol) and vol < 1:
            return "The decline occurred on below-reference volume, limiting evidence of broad participation."
    if G.number(loc) and 0 <= loc <= 100 and ret != 0:
        return ("The close was in the lower half of the range." if loc < 50 else
                "The close was in the upper half of the range." if loc > 50 else
                "The close was at the range midpoint.")
    return None


def daily_interpretation(f):
    a = f["story_evidence"]["availability"]
    prior = daily_path(f)
    ret = f.get("result_pct") if a.get("close_comparison_available") else None
    loc = f.get("close_loc_pct") if a.get("close_location_available") else None
    vol = f.get("volume_ratio") if a.get("baseline_reliable") else None
    lines = []
    if prior:
        details = []
        for p in prior:
            if G.number(p["ret"]):
                volume = f", volume {p['vol']:.2f}x its reference" if G.number(p["vol"]) else ""
                details.append(f"{p['day']} {p['ret']:+.2f}%{volume}")
        if details:
            lines.append("Recorded prior close-to-close moves were " + "; ".join(details) + ".")
    if len(prior) >= 2:
        observed = [p for p in prior if G.number(p["ret"])]
        if len(observed) >= 2:
            first, last = observed[0], observed[-1]
            if first["ret"] < 0 < last["ret"]:
                lines.append(f"Across the recorded prior sessions, a decline on {first['day']} "
                             f"gave way to a gain on {last['day']}.")
            elif first["ret"] > 0 > last["ret"]:
                lines.append(f"The recorded path moved from a gain on {first['day']} "
                             f"to a decline on {last['day']}.")
    if G.number(ret):
        if prior and G.number(prior[-1]["ret"]):
            p = prior[-1]
            old = p["ret"]
            if old * ret < 0:
                lines.append(f"The latest {_direction(ret)} followed the {_direction(old)} on {p['day']}.")
            elif old < 0 and ret < 0:
                lines.append(f"Both the latest close and the close on {p['day']} fell from their previous closes.")
            elif old > 0 and ret > 0:
                lines.append(f"Both the latest close and the close on {p['day']} rose from their previous closes.")
        detail = _participation(ret, loc, vol)
        if detail:
            lines.append(detail)
    if prior and G.number(f.get("close")) and G.number(prior[-1]["high"]) and G.number(prior[-1]["low"]):
        p = prior[-1]
        cl = f["close"]
        if cl > p["high"]:
            lines.append(f"The close exceeded the reported high of {p['high']:,.2f} on {p['day']}.")
        elif cl < p["low"]:
            lines.append(f"The close fell below the reported low of {p['low']:,.2f} on {p['day']}.")
        elif p["low"] <= cl <= p["high"]:
            lines.append(f"The close remained within the {p['day']} range of {p['low']:,.2f} to {p['high']:,.2f}.")
    if (a.get("delivery_baseline_reliable") and a.get("delivery_available")
            and G.number(f.get("delivery_pct")) and G.number(f.get("delivery_pct_median_20"))
            and G.number(f.get("delivery_qty_ratio"))):
        pct, med, qty = (f[k] for k in ("delivery_pct", "delivery_pct_median_20", "delivery_qty_ratio"))
        if pct > med and qty < 1:
            lines.append("Delivery's share was above its prior median, although delivered quantity was below its prior reference.")
        elif pct < med and qty > 1:
            lines.append("Delivered quantity was above its prior reference even as delivery's share fell below its prior median.")
    return lines


def weekly_interpretation(f):
    a = f["story_evidence"]["availability"]
    if not a.get("weekly_candle_available"):
        return []
    path = weekly_path(f)
    lines = []
    known = [p for p in path if G.number(p["ret"])]
    if len(known) >= 2:
        down = min(known, key=lambda p: p["ret"])
        up = max(known, key=lambda p: p["ret"])
        last = known[-1]
        if down["ret"] < 0 < last["ret"] and down["day"] < last["day"]:
            lines.append(f"The {abs(down['ret']):.2f}% decline on {down['day']} was followed by "
                         f"a {last['ret']:.2f}% gain on {last['day']}. These returns are close-to-close.")
        elif up["ret"] > 0 > last["ret"] and up["day"] < last["day"]:
            lines.append(f"The {up['ret']:.2f}% gain on {up['day']} gave way to a "
                         f"{abs(last['ret']):.2f}% decline on {last['day']}.")
        elif all(p["ret"] > 0 for p in known):
            lines.append("All reported session returns in the week were positive.")
        elif all(p["ret"] < 0 for p in known):
            lines.append("All reported session returns in the week were negative.")
        else:
            lines.append("The reported daily path included both gains and declines.")
        if G.number(last["vol"]) and G.number(last["ret"]):
            detail = _participation(last["ret"], last["loc"], last["vol"])
            if detail:
                lines.append("On the final reported session, " + detail[0].lower() + detail[1:])
    gate = f["story_evidence"].get("weekly_gate") or {}
    if gate.get("allowed") is True and a.get("weekly_comparison_reliable") is True:
        hi, lo, close = (f.get(k) for k in ("wk_prior_high", "wk_prior_low", "wk_close"))
        if all(G.number(x) for x in (hi, lo, close)) and lo <= hi:
            if close > hi:
                lines.append(f"The weekly close exceeded the prior week's high of {hi:,.2f}.")
            elif close < lo:
                lines.append(f"The weekly close fell below the prior week's low of {lo:,.2f}.")
            else:
                lines.append("The weekly close remained within the prior week's range.")
    return lines


def lifecycle_reading(events):
    if not events:
        return []
    ev = events[-1]
    level = ev.get("level")
    if not G.number(level):
        return []
    lines = [f"The latest recorded lifecycle event was {ev['status']} on {ev['event_date']} "
             f"for the level {level:,.2f} ({ev['candidate_id']})."]
    if isinstance(ev.get("evidence"), str) and ev["evidence"].strip():
        lines.append("Recorded evidence: " + ev["evidence"].strip() + ".")
    return lines


def render(f, view):
    # The grounded renderer validates candle consistency, cutoffs and gates.
    base = G.render(f, view)
    sections = [part.split("\n", 1) for part in base.split("\n\n")]
    if len(sections) != 3:
        raise ValueError("unexpected grounded story sections")
    a = f["story_evidence"]["availability"]
    events = f["story_evidence"].get("lifecycle_events", [])
    stands = []
    watch = []
    if view == "daily":
        vals = [f.get(k) for k in ("open", "high", "low", "close")]
        if all(G.number(v) for v in vals):
            op, hi, lo, cl = vals
            stands.append(f"The session opened at {op:,.2f}, traded between {lo:,.2f} and "
                          f"{hi:,.2f}, and closed at {cl:,.2f}.")
        prior = daily_path(f)
        known = [p for p in prior if G.number(p["ret"])]
        ret = f.get("result_pct") if a.get("close_comparison_available") else None
        loc = f.get("close_loc_pct") if a.get("close_location_available") else None
        vol = f.get("volume_ratio") if a.get("baseline_reliable") else None
        if known:
            stands.append("The preceding recorded close-to-close moves were " +
                          ", ".join(f"{p['day']} ({p['ret']:+.2f}%)" for p in known) + ".")
        if G.number(ret):
            stands.append(f"The latest close-to-close move was {ret:+.2f}%.")
        if G.number(loc) and 0 <= loc <= 100:
            position = ("at the high" if loc == 100 else "at the low" if loc == 0 else
                        "in the upper half of the range" if loc > 50 else
                        "in the lower half of the range" if loc < 50 else "at the range midpoint")
            stands.append("The close was " + position + ".")
        if G.number(vol):
            stands.append(f"Volume was {vol:.2f}x its prior-20-session reference.")
        if a.get("delivery_available") and G.number(f.get("delivery_pct")):
            stands.append(f"Delivery accounted for {f['delivery_pct']:.2f}% of traded quantity.")
        # Add relationships, avoiding a second narration of the prior path.
        for line in daily_interpretation(f):
            if line.startswith(("Recorded prior close-to-close", "Across the recorded prior sessions",
                                )):
                continue
            if "reference volume" in line and G.number(vol):
                continue  # The numeric volume reference is already stated above.
            if line.startswith("Both the latest close") and G.number(ret):
                continue
            stands.append(line)
        if G.number(ret) and G.number(vol) and ret > 0 and vol < 1:
            stands.append("The advance came with below-reference participation.")
        elif G.number(ret) and G.number(vol) and ret < 0 and vol > 1:
            stands.append("The decline came with above-reference participation.")
        elif G.number(ret) and G.number(vol) and ret < 0 and vol < 1:
            stands.append("The decline came with below-reference participation.")
        if prior and G.number(f.get("close")):
            p = prior[-1]
            if G.number(p["high"]) and G.number(p["low"]):
                if f["close"] > p["high"]:
                    watch.append(f"Watch whether later closes stay above the {p['day']} high of "
                                 f"{p['high']:,.2f} or fall back below it.")
                elif f["close"] < p["low"]:
                    watch.append(f"Watch whether later closes remain below the {p['day']} low of "
                                 f"{p['low']:,.2f} or recover above it.")
    else:
        vals = [f.get("wk_" + k) for k in ("open", "high", "low", "close")]
        if a.get("weekly_candle_available") and all(G.number(v) for v in vals):
            op, hi, lo, cl = vals
            label = "The completed week" if a.get("week_complete") else "The week to date"
            stands.append(f"{label} opened at {op:,.2f}, ranged from {lo:,.2f} to "
                          f"{hi:,.2f}, and closed at {cl:,.2f}.")
            if G.number(f.get("wk_open_to_close_pct")):
                stands.append(f"The open-to-close change was {f['wk_open_to_close_pct']:+.2f}%.")
            if G.number(f.get("wk_close_loc_pct")):
                stands.append(f"The close was {f['wk_close_loc_pct']:.2f}% of the way from the low to the high.")
            if G.number(f.get("wk_delivery_pct")):
                stands.append(f"Delivery accounted for {f['wk_delivery_pct']:.2f}% of traded quantity.")
        path = weekly_path(f) if a.get("weekly_candle_available") else []
        if path:
            entries = [f"{p['day']} ({p['ret']:+.2f}%)" for p in path if G.number(p["ret"])]
            if entries:
                stands.append("Session close-to-close moves were " + ", ".join(entries) + ".")
        for line in weekly_interpretation(f):
            if line.startswith("The weekly close was "):
                continue
            stands.append(line.replace(" The final reported gain followed that decline.", ""))
        gate = f["story_evidence"].get("weekly_gate") or {}
        if gate.get("allowed") is True and a.get("weekly_comparison_reliable") is True:
            parts = [label + " " + G.fmt(f[k], "x") for k, label in (
                ("wk_range_ratio", "range"), ("wk_volume_ratio", "volume"),
                ("wk_delivery_qty_ratio", "delivered quantity")) if G.number(f.get(k))]
            if parts:
                stands.append("Prior-20-week references: " + "; ".join(parts) +
                              ". Volume and delivered quantity use per-session weekly averages.")
            previous = f.get("wk_previous_weeks")
            if isinstance(previous, str) and previous != "Unavailable":
                stands.append("Prior-week observations: " + previous + ".")
    if events:
        stands.extend(["Lifecycle through the cutoff:", *G.lifecycle_summary(events)])
        stands.extend(lifecycle_reading(events))
        ev = events[-1]
        close = f.get("close" if view == "daily" else "wk_close")
        level = ev.get("level")
        if G.number(close) and G.number(level):
            question = ("hold above or move below" if close > level else
                        "recover above or remain below" if close < level else "move above or below")
            watch = [f"Watch whether subsequent closes {question} the recorded level of {level:,.2f}. "
                     "A new lifecycle status requires the frozen engine's rules."]
    if not watch:
        prefix = "" if view == "daily" else "wk_"
        hi, lo = f.get(prefix + "high"), f.get(prefix + "low")
        if G.number(hi) and G.number(lo) and (view == "daily" or a.get("weekly_candle_available")):
            watch = [f"Watch whether later closes move beyond the recorded range of {lo:,.2f} "
                     f"to {hi:,.2f} or remain inside it."]
        else:
            watch = ["Review the next admitted observation before drawing a new conclusion."]
    # Preserve the grounded renderer's withholding reasons and lifecycle availability.
    return ("Where the story stands\n" + "\n".join(stands or ["Candle evidence is unavailable."]) +
            "\n\nWhat remains open\n" + sections[1][1] +
            "\n\nWhat to watch\n" + "\n".join(watch))


def validate(text, facts, view):
    if text != render(facts, view):
        raise ValueError("interpretive narrative differs from evidence")
    return True
