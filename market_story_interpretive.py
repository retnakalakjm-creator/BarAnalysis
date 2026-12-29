"""MP-03 opt-in deterministic interpretation of verified Market Story evidence.

Uses the existing grounded renderer as the evidence and cutoff guard. No model,
retrieval, database writes or analytical rule changes.
"""
from datetime import date
import re

import market_story_grounded as G

VERSION = "mp03-interpretive-preview-v3.1"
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


def _pct(value):
    return f"{value:+.2f}%"


def _position(loc):
    if not G.number(loc) or not 0 <= loc <= 100:
        return None
    return ("at the high" if loc == 100 else "at the low" if loc == 0 else
            "in the upper half of the range" if loc > 50 else
            "in the lower half of the range" if loc < 50 else "at the midpoint of the range")


def _participation(ret, vol, period):
    if not G.number(ret) or not G.number(vol):
        return None
    if ret > 0 and vol < 1:
        return f"The advance occurred on {vol:.2f}x its {period} volume reference, indicating below-reference participation."
    if ret < 0 and vol > 1:
        return f"The decline came on {vol:.2f}x its {period} volume reference, with trading above the reference level."
    if ret < 0 and vol < 1:
        return f"The decline came on {vol:.2f}x its {period} volume reference, with trading below the reference level."
    if ret > 0 and vol > 1:
        return f"The advance came on {vol:.2f}x its {period} volume reference, with trading above the reference level."
    return f"Volume was {vol:.2f}x its {period} reference."


def _path_sentence(path):
    """Describe dated observations in order without assuming missing sessions."""
    groups = []
    for p in path:
        if not G.number(p["ret"]):
            continue
        direction = "gain" if p["ret"] > 0 else "decline" if p["ret"] < 0 else "flat"
        if groups and groups[-1][0] == direction:
            groups[-1][1].append(p)
        else:
            groups.append((direction, [p]))
    sentences = []
    for index, (direction, group) in enumerate(groups):
        if direction == "flat":
            entries = " and ".join(p["day"] for p in group)
            sentence = f"Closes were unchanged on {entries}."
        else:
            entries = [f"{abs(p['ret']):.2f}% on {p['day']}" for p in group]
            detail = entries[0] if len(entries) == 1 else ", ".join(entries[:-1]) + " and " + entries[-1]
            verb = ("The recorded path began with" if index == 0 else
                    "It then turned to" if index == 1 else "The later recorded move was")
            if len(entries) > 1:
                noun = "gains" if direction == "gain" else "declines"
            else:
                noun = "a " + direction
            sentence = f"{verb} {noun} of {detail}."
        sentences.append(sentence)
    return " ".join(sentences) or None


def _daily(f, a):
    paragraphs, watch = [], []
    vals = [f.get(k) for k in ("open", "high", "low", "close")]
    if not all(G.number(v) for v in vals):
        return ["Session candle evidence is unavailable."], watch
    op, hi, lo, cl = vals
    ret = f.get("result_pct") if a.get("close_comparison_available") else None
    loc = f.get("close_loc_pct") if a.get("close_location_available") else None
    vol = f.get("volume_ratio") if a.get("baseline_reliable") else None
    prior = daily_path(f)
    path = [*prior, {"day": f["date"], "ret": ret}]
    lead = [f"The session opened at {op:,.2f}, traded between {lo:,.2f} and {hi:,.2f}, and closed at {cl:,.2f}."]
    if G.number(ret):
        lead.append(f"The close-to-close move was {_pct(ret)}.")
    pos = _position(loc)
    if pos:
        lead.append(f"The close was {pos}.")
    comparison = G.daily_comparisons(f) if "metrics" in f["story_evidence"] else None
    if comparison:
        lead.append(comparison)
    paragraphs.append(" ".join(lead))
    context = []
    path_text = _path_sentence(path)
    if path_text and any(G.number(p["ret"]) for p in prior):
        context.append(path_text)
    if prior and G.number(prior[-1]["high"]) and G.number(prior[-1]["low"]):
        p = prior[-1]
        if cl > p["high"]:
            context.append(f"The close exceeded the recorded {p['day']} high of {p['high']:,.2f}.")
            watch.append(f"Watch whether later closes hold above the {p['day']} high of {p['high']:,.2f} or fall back below it.")
        elif cl < p["low"]:
            context.append(f"The close fell below the recorded {p['day']} low of {p['low']:,.2f}.")
            watch.append(f"Watch whether later closes remain below the {p['day']} low of {p['low']:,.2f} or recover above it.")
        else:
            context.append(f"The close remained inside the {p['day']} range of {p['low']:,.2f} to {p['high']:,.2f}.")
    if context:
        paragraphs.append(" ".join(context))
    participation = []
    volume_text = _participation(ret, vol, "prior-20-session")
    if volume_text:
        participation.append(volume_text)
    if a.get("delivery_available") and G.number(f.get("delivery_pct")):
        participation.append(f"Delivery accounted for {f['delivery_pct']:.2f}% of traded quantity.")
        if a.get("delivery_baseline_reliable"):
            med, qty = f.get("delivery_pct_median_20"), f.get("delivery_qty_ratio")
            if G.number(med) and G.number(qty):
                rel = "above" if f["delivery_pct"] > med else "below" if f["delivery_pct"] < med else "at"
                participation.append(f"That share was {rel} the prior median of {med:.2f}%, "
                                     f"while delivered quantity was {qty:.2f}x its prior reference.")
    if participation:
        paragraphs.append(" ".join(participation))
    return paragraphs, watch


def _weekly(f, a):
    if not a.get("weekly_candle_available"):
        return ["Weekly candle evidence is unavailable."], []
    paragraphs, watch = [], []
    vals = [f.get("wk_" + k) for k in ("open", "high", "low", "close")]
    if not all(G.number(v) for v in vals):
        return ["Weekly candle evidence is unavailable."], []
    op, hi, lo, cl = vals
    label = "The completed week" if a.get("week_complete") else "The week to date"
    end = "closed" if a.get("week_complete") else "last closed"
    lead = [f"{label} opened at {op:,.2f}, ranged from {lo:,.2f} to {hi:,.2f}, and {end} at {cl:,.2f}."]
    if G.number(f.get("wk_open_to_close_pct")):
        lead.append(f"The open-to-close change was {_pct(f['wk_open_to_close_pct'])}.")
    pos = _position(f.get("wk_close_loc_pct"))
    if pos:
        lead.append(f"The close was {pos}.")
    paragraphs.append(" ".join(lead))
    path = weekly_path(f)
    context = []
    path_text = _path_sentence(path)
    if path_text:
        context.append(path_text)
    if path:
        last = path[-1]
        vol_text = _participation(last["ret"], last["vol"], "prior-20-session")
        if vol_text:
            context.append(f"For {last['day']}, " + vol_text[0].lower() + vol_text[1:])
    if G.number(f.get("wk_delivery_pct")):
        context.append(f"Weekly delivery accounted for {f['wk_delivery_pct']:.2f}% of traded quantity.")
    if context:
        paragraphs.append(" ".join(context))
    gate = f["story_evidence"].get("weekly_gate") or {}
    if gate.get("allowed") is True and a.get("weekly_comparison_reliable") is True:
        refs = [f"{label} {f[k]:.2f}x" for k, label in (
            ("wk_range_ratio", "range"), ("wk_volume_ratio", "volume"),
            ("wk_delivery_qty_ratio", "delivered quantity")) if G.number(f.get(k))]
        if refs:
            paragraphs.append("Against the prior-20-week references, " + ", ".join(refs) +
                              ". Volume and delivered quantity use per-session weekly averages.")
        hi0, lo0 = f.get("wk_prior_high"), f.get("wk_prior_low")
        if G.number(hi0) and G.number(lo0) and lo0 <= hi0:
            if cl > hi0:
                paragraphs.append(f"The close exceeded the prior week's high of {hi0:,.2f}.")
                watch.append(f"Watch whether later weekly closes hold above the prior week's high of {hi0:,.2f}.")
            elif cl < lo0:
                paragraphs.append(f"The close fell below the prior week's low of {lo0:,.2f}.")
                watch.append(f"Watch whether later weekly closes recover the prior week's low of {lo0:,.2f}.")
            else:
                paragraphs.append("The close remained within the prior week's range.")
    if not watch:
        watch.append(f"Watch whether later closes move beyond the recorded weekly range of {lo:,.2f} to {hi:,.2f}.")
    return paragraphs, watch


def _lifecycle(events):
    groups = {}
    for ev in events:
        groups.setdefault(ev["candidate_id"], []).append(ev)
    descriptions = {"CANDIDATE": "opened as a candidate", "CONFIRMED": "was confirmed",
                    "CHALLENGED": "was challenged", "FAILED": "failed",
                    "BROKEN": "broke after confirmation", "RECLAIMED": "was reclaimed",
                    "RETEST": "was retested", "EXPIRED": "expired",
                    "INTERRUPTED": "was interrupted without an outcome"}
    paragraphs = []
    for ident, seq in groups.items():
        level = seq[0].get("level")
        label = f" at {level:,.2f}" if G.number(level) else ""
        steps = []
        for ev in seq:
            status = ev["status"]
            action = descriptions.get(status, "was recorded as " + status)
            evidence = ev.get("evidence")
            detail = ""
            if isinstance(evidence, str) and evidence.strip():
                detail = evidence.strip().removeprefix(ev["event_date"] + ": ").rstrip(".")
            steps.append(f"On {ev['event_date']} it {action}" + (f" ({detail})" if detail else "") + ".")
        paragraphs.append(f"Level{label} ({ident}). " + " ".join(steps))
    return paragraphs


def render(f, view):
    # Validate evidence, rules version, cutoff and withheld comparisons first.
    base = G.render(f, view)
    sections = [part.split("\n", 1) for part in base.split("\n\n")]
    if len(sections) != 3:
        raise ValueError("unexpected grounded story sections")
    evidence = f["story_evidence"]
    a = evidence["availability"]
    paragraphs, watch = _daily(f, a) if view == "daily" else _weekly(f, a)
    events = evidence.get("lifecycle_events", [])
    if events:
        paragraphs.extend(_lifecycle(events))
        ev = events[-1]
        level = ev.get("level")
        close = f.get("close" if view == "daily" else "wk_close")
        if G.number(level) and G.number(close) and ev["status"] not in ("FAILED", "EXPIRED", "INTERRUPTED"):
            side = "hold above or move below" if close > level else "recover above or remain below" if close < level else "move above or below"
            watch = [f"Watch whether later closes {side} the recorded level of {level:,.2f}. "
                     "Any status change requires the frozen engine's rules."]
    if not watch:
        hi, lo = f.get("high"), f.get("low")
        if view == "daily" and G.number(hi) and G.number(lo):
            watch = [f"Watch whether later closes move outside the recorded range of {lo:,.2f} to {hi:,.2f}."]
        else:
            watch = ["Review the next admitted observation before drawing a new conclusion."]
    return ("Where the story stands\n" + "\n\n".join(paragraphs) +
            "\n\nWhat remains open\n" + sections[1][1] +
            "\n\nWhat to watch\n" + " ".join(watch))


def validate(text, facts, view):
    if text != render(facts, view):
        raise ValueError("interpretive narrative differs from evidence")
    return True
