"""Read-only grounded story reader for the BarAnalysis Flask application."""
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from flask import Blueprint, abort, current_app, render_template_string, request
from market_story_grounded import render, validate, VERSION

reader = Blueprint("grounded_reader", __name__)
PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<title>Market Story</title>
<style>body{font:16px system-ui;max-width:1000px;margin:2rem auto;padding:0 1rem;color:#213044}
nav,main{border:1px solid #ddd;border-radius:8px;padding:1rem;margin:1rem 0}
p{line-height:1.55}a{margin-right:1rem}select,button{padding:.4rem}</style>
<h1>Market Story</h1>
<nav><a href="/">Daily application</a><a href="/weekly">Weekly application</a>
<a href="{{url_for('grounded_reader.story',view='daily',symbol=symbol,cutoff=cutoff)}}">Daily Story</a>
<a href="{{url_for('grounded_reader.story',view='weekly',symbol=symbol,cutoff=cutoff)}}">Weekly Story</a></nav>
<form method="get"><input type="hidden" name="view" value="{{view}}">
<label>Symbol <select name="symbol">{% for s in symbols %}<option {% if s==symbol %}selected{% endif %}>{{s}}</option>{% endfor %}</select></label><button>Choose symbol</button></form>
<form method="get"><input type="hidden" name="view" value="{{view}}"><input type="hidden" name="symbol" value="{{symbol}}">
<label>Cutoff <select name="cutoff">{% for d in dates %}<option {% if d==cutoff %}selected{% endif %}>{{d}}</option>{% endfor %}</select></label>
<button>View story</button></form>
<main>{% if sections %}<h2>{{symbol}} · {{cutoff}} · {{view|title}}</h2>
{% for title,lines in sections %}<h3>{{title}}</h3>{% for line in lines %}<p>{{line}}</p>{% endfor %}{% endfor %}
<details><summary>Full dated lifecycle evidence ({{events|length}})</summary>
{% for e in events %}<p>{{e.event_date}} · {{e.status}} · {{e.level}}<br>{{e.candidate_id}}<br>{{e.evidence}}</p>
{% else %}<p>No events through this cutoff.</p>{% endfor %}</details>
{% if interpretation %}<details><summary>Structured interpretation</summary>
{% for key, value in interpretation.items() %}<p><strong>{{key.replace('_',' ')|title}}</strong>
({{value.basis}})<br>{{value.text}}</p>{% endfor %}</details>{% endif %}
<p>Reader version {{version}}</p>{% else %}<p>{{message}}</p>{% endif %}</main></html>"""

def story_sections(text):
    """Parse named sections without treating narrative paragraphs as headings."""
    first = "Where the story stands\n"
    second = "\n\nWhat remains open\n"
    third = "\n\nWhat to watch\n"
    if not isinstance(text, str) or not text.startswith(first):
        raise ValueError("invalid story sections")
    stands, sep, remainder = text[len(first):].partition(second)
    opened, sep2, watch = remainder.partition(third)
    if not sep or not sep2 or third in watch:
        raise ValueError("invalid story sections")
    sections = []
    for title, body in (("Where the story stands", stands),
                        ("What remains open", opened), ("What to watch", watch)):
        lines = [line for line in body.splitlines() if line.strip()]
        if not lines:
            raise ValueError("empty story section")
        sections.append((title, lines))
    return sections


@reader.get("/market-story")
def story():
    get_db, capture = current_app.extensions["grounded_capture"]
    view = request.args.get("view", "daily")
    if view not in ("daily", "weekly"):
        abort(400)
    # Open the existing database read-only. Never create or migrate it on GET.
    path = Path(get_db()).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        c.execute("BEGIN")
        symbols = [r[0] for r in c.execute("SELECT DISTINCT symbol FROM bars WHERE series='EQ' ORDER BY symbol")]
        symbol = request.args.get("symbol") or (symbols[0] if symbols else "")
        if symbol not in symbols:
            abort(404)
        dates = [r[0] for r in c.execute("SELECT date FROM bars WHERE symbol=? AND series='EQ' ORDER BY date DESC", (symbol,))]
        cutoff = request.args.get("cutoff") or (dates[0] if dates else "")
        if cutoff not in dates:
            abort(404)
        try:
            facts = capture(c, symbol, cutoff)
            renderer, validator, version = current_app.extensions.get(
                "story_presentation", (render, validate, VERSION))
            text = renderer(facts, view)
            validator(text, facts, view)
            sections = story_sections(text)
            projector = current_app.extensions.get("story_interpretation")
            interpretation = projector(facts, view) if projector else None
        except Exception:
            # Fail closed if replay, schema or evidence cannot be verified.
            current_app.logger.exception("Market Story evidence unavailable")
            return render_template_string(PAGE, symbols=symbols, symbol=symbol, dates=dates,
                cutoff=cutoff, view=view, sections=[], message="Story withheld. Evidence could not be verified."), 409
        finally:
            c.rollback()
    return render_template_string(PAGE, symbols=symbols, symbol=symbol, dates=dates, cutoff=cutoff,
        view=view, sections=sections, events=facts["story_evidence"]["lifecycle_events"], version=version,
        interpretation=interpretation)
