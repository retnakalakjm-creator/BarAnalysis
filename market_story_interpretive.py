"""MP-03 opt-in deterministic interpretation of verified Market Story evidence.

Uses the existing grounded renderer as the evidence and cutoff guard. No model,
retrieval, database writes or analytical rule changes.
"""
from datetime import date
import re

import market_story_grounded as G

VERSION = "mp03-interpretive-preview-v1"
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
                lines.append(f"The {_direction(ret)} followed the {_direction(old)} on {p['day']}. "
                             "The latest close reversed the direction of that move.")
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
                         f"a {last['ret']:.2f}% gain on {last['day']}. The final reported gain followed "
                         "that decline. These returns are close-to-close.")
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
    # This checks OHLC, cutoff, gates and frozen lifecycle rules before interpretation.
    base = G.render(f, view)
    sections = [part.split("\n", 1) for part in base.split("\n\n")]
    if len(sections) != 3:
        raise ValueError("unexpected grounded story sections")
    lines = daily_interpretation(f) if view == "daily" else weekly_interpretation(f)
    events = f["story_evidence"].get("lifecycle_events", [])
    lines.extend(lifecycle_reading(events))
    if lines:
        body = sections[0][1].splitlines()
        if view == "weekly":
            path = weekly_path(f)
            old_summary = G.weekly_synthesis([(p["day"], (
                "Unavailable" if p["ret"] is None else f"{p['ret']:+.2f}%",)) for p in path])
            if old_summary in body:
                body.remove(old_summary)
        body = [line for line in body if line != "Full dated evidence is in the companion lifecycle file."]
        if view == "daily":
            redundant = ("The close lay in the ", "The session closed at its ",
                         "Trading volume was ", "The price advance occurred with ")
            body = [line for line in body if not line.startswith(redundant)]
        # Put the interpretation next to the opening candle description.
        index = min(2, len(body))
        body[index:index] = ["Interpretation", *lines]
        sections[0][1] = "\n".join(body)
    # Keep the existing withheld reasons and evidence-based watch intact.
    if events and G.number(events[-1].get("level")):
        ev = events[-1]
        close = f.get("close" if view == "daily" else "wk_close")
        if G.number(close):
            level = ev["level"]
            side = "above" if close > level else "below" if close < level else "at"
            question = ("whether subsequent closes hold above or move below that level" if close > level
                        else "whether subsequent closes reclaim the level or remain below it" if close < level
                        else "which side of the level subsequent closes take")
            sections[2][1] = (f"The cutoff close was {side} the recorded level of {level:,.2f}. "
                              f"Watch {question}. A new lifecycle status requires the frozen engine's rules.")
    return "\n\n".join(title + "\n" + body for title, body in sections)


def validate(text, facts, view):
    if text != render(facts, view):
        raise ValueError("interpretive narrative differs from evidence")
    return True
