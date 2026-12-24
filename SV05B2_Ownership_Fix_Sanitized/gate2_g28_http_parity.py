"""G2.8 structural audit, not production publication.

Use independent frozen reader plus actual Flask HTTP test client, real prompt
builder and template renderer. Only the model transport is mocked. A missing
field is a failure, not None or an assumed empty list. Exit 1 on failed parity.
No application or Gate 1 source modifications.
"""
import argparse
import copy
import hashlib
import json
import shutil
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch

import app
import metrics_v2 as M
import state_engine as S
from test_g24_availability_parity import L, R, S as OLD_STATE, PILOT, serialized

SYMBOL = "DIACABS"
CASES = [
    ("2026-11-16", "daily"),
    ("2026-12-02", "daily"),
    ("2026-12-03", "daily"),
    ("2026-11-08", "daily"),
    ("2026-11-08", "weekly"),
]
SENTINEL = "G2.8 DISPOSABLE MOCK NARRATIVE"

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def same(a, b):
    return serialized(a) == serialized(b)

def observe_reference(db, day, view):
    layer_calls, replay_calls = [], []
    real_layer, real_replay = L.story_layer1, OLD_STATE.replay
    def layer(*args, **kwargs):
        v = real_layer(*args, **kwargs)
        layer_calls.append(copy.deepcopy(v))
        return v
    def replay(*args, **kwargs):
        v = real_replay(*args, **kwargs)
        replay_calls.append(copy.deepcopy(v[1]))
        return v
    with patch.object(R, "G", L), patch.object(R, "S", OLD_STATE), \
            patch.object(L, "story_layer1", side_effect=layer), \
            patch.object(OLD_STATE, "replay", side_effect=replay):
        story = R.story(db, SYMBOL, day, view)
    assert len(layer_calls) == 1
    events = replay_calls[0] if replay_calls else None
    return {"layer": layer_calls[0], "reader_result": story,
            "replay_event_references": None if events is None else [
                {k:e[k] for k in ("candidate_id", "event_date", "status", "level")} for e in events]}

def observe_http(db, day, view):
    computed, layers, prompts, templates = [], [], [], []
    real_compute, real_layer = app.compute, M.story_layer1
    real_prompt, real_render = app.build_prompt, app.render_template_string
    def compute(symbol, cutoff):
        result = real_compute(symbol, cutoff)
        computed.append({"symbol":symbol, "cutoff":cutoff, "facts":copy.deepcopy(result)})
        return result
    def layer(db_path, symbol, cutoff):
        result = real_layer(db_path, symbol, cutoff)
        if symbol == SYMBOL and cutoff == day:
            layers.append(copy.deepcopy(result))
        return result
    def prompt(symbol, f, avoid, keys):
        result = real_prompt(symbol, f, avoid, keys)
        prompts.append({"facts":copy.deepcopy(f), "keys":list(keys), "prompt":result})
        return result
    def render(template, **context):
        templates.append(copy.deepcopy(context))
        return real_render(template, **context)
    week = app.week_start_of(day)
    with patch.object(app,"DB",str(db)), patch.object(app,"compute",side_effect=compute), \
            patch.object(M,"story_layer1",side_effect=layer), \
            patch.object(app,"build_prompt",side_effect=prompt), \
            patch.object(app,"render_template_string",side_effect=render), \
            patch.object(S,"replay", wraps=S.replay) as replay, \
            patch.object(app,"call_groq",return_value=SENTINEL) as provider, \
            patch.object(app,"call_gemini",side_effect=AssertionError("unexpected provider")) as gemini, \
            patch.object(app,"call_ollama",side_effect=AssertionError("unexpected provider")) as ollama, \
            patch.object(app.requests,"post",side_effect=AssertionError("network forbidden")), \
            patch.object(app.requests,"get",side_effect=AssertionError("network forbidden")):
        client = app.app.test_client()
        if view == "daily":
            response = client.get("/",query_string={"symbol":SYMBOL,"date":day,"regen":"1"})
        else:
            # Test both displayed evidence and actual refusal at the POST route.
            response = client.get("/weekly",query_string={"symbol":SYMBOL,"week":week})
            post = client.post("/weekly/generate",data={"symbol":SYMBOL,"week":week,
                                "mode":"regenerate"},follow_redirects=True)
            assert post.status_code == 200
        calls = provider.call_count
        assert gemini.call_count == ollama.call_count == 0
        assert all(provider.call_args_list[i].args[1] == p["prompt"] for i,p in enumerate(prompts))
        replay_count = replay.call_count
    assert response.status_code == 200 and computed and layers and templates
    assert all(c["symbol"] == SYMBOL and c["cutoff"] == day for c in computed)
    assert all(same(layers[0],v) for v in layers)
    assert all(same(computed[0]["facts"],c["facts"]) for c in computed)
    return {"status_code":response.status_code, "post_status_code":post.status_code if view=="weekly" else None,
            "computed":computed[0]["facts"], "upstream_layer":layers[0],
            "prompt_calls":prompts, "provider_calls":calls, "replay_calls":replay_count,
            "rendered": [{k:v for k,v in c.items() if k in ("text","table","facts","can_generate","messages")}
                         for c in templates],
            "provider_marker_rendered": SENTINEL in response.get_data(as_text=True)}

def expected_fields(layer):
    """Test-only mapping from Gate 1 evidence; not app implementation or imported projection."""
    a = layer["availability"]
    d,w = layer["metrics"]["daily"],layer["metrics"]["weekly"]
    prefix = "wtd_" if a["week_in_progress"] else "week_"
    def val(source,key,allowed=True):
        return source.get(key) if allowed else None
    return {
        "date":d["date"], "special_session":a["special_session"],
        "close":d["close"], "prev_close":val(d,"return_reference_close",a["close_comparison_available"]),
        "open":d["open"], "high":d["high"], "low":d["low"],
        "result_pct":val(d,"close_to_close_pct",a["close_comparison_available"]),
        "gap_pct":val(d,"gap_pct",a["gap_and_intraday_available"]),
        "open_to_close_pct":val(d,"open_to_close_pct",a["gap_and_intraday_available"]),
        "close_loc_pct":val(d,"close_location_pct",a["close_location_available"]),
        "spread_ratio":val(d,"spread_ratio",a["baseline_reliable"]),
        "volume_ratio":val(d,"volume_ratio",a["baseline_reliable"]),
        "delivery_qty_ratio":val(d,"dly_qty_ratio",a["delivery_baseline_reliable"]),
        "delivery_pct":layer["delivery_observation_pct"],
        "delivery_pct_median_20":val(d,"dly_pct_median_20",a["delivery_baseline_reliable"]),
        "sessions_in_baseline":a["baseline_n"],
        "wk_status":a["week_status"],
        "wk_baseline_weeks_used":w.get("prior_weeks_used"),
        "wk_sessions":w.get(prefix+"sessions"),
        "wk_close":val(w,prefix+"close",a["weekly_candle_available"]),
        "wk_high":val(w,prefix+"high",a["weekly_candle_available"]),
        "wk_low":val(w,prefix+"low",a["weekly_candle_available"]),
        **{app_key:val(w,prefix+metric,a["weekly_comparison_reliable"])
           for app_key,metric in (("wk_range_ratio","range_ratio"),("wk_volume_ratio","volume_ratio"),
                                  ("wk_delivery_qty_ratio","dly_qty_ratio"))},
    }

def compare_case(db, day, view):
    ref = observe_reference(db,day,view)
    http = observe_http(db,day,view)
    expected = expected_fields(ref["layer"])
    # Compare independently obtained raw upstream structures field by field, not just the gate decision.
    upstream = {k:same(ref["layer"][k],http["upstream_layer"][k])
                for k in ("availability","metrics","daily_gate","weekly_gate","delivery_observation_pct")}
    actual = http["computed"]
    projection = {k:{"expected":v,"actual":actual.get(k),"present":k in actual,
                     "equal":k in actual and same(v,actual[k])}
                  for k,v in expected.items()}
    prompt = http["prompt_calls"][0] if http["prompt_calls"] else None
    sent = {} if prompt is None else {k:prompt["facts"][k] for k in prompt["keys"] if k in prompt["facts"]}
    # No provider expected for measured special session or incomplete week.
    denied = (view=="weekly" and not ref["layer"]["availability"]["week_complete"]) or ref["layer"]["availability"]["special_session"]
    checked = {k:{"expected":v,"actual":sent.get(k),"present":k in sent,
                  "equal":k in sent and same(v,sent[k])}
               for k,v in expected.items() if k in (
                 "close","result_pct","gap_pct","open_to_close_pct","close_loc_pct",
                 "spread_ratio","volume_ratio","delivery_qty_ratio","delivery_pct",
                 "wk_status","wk_range_ratio","wk_volume_ratio","wk_delivery_qty_ratio")}
    controls = {"expected_provider_refusal": http["provider_calls"]==0 if denied else http["provider_calls"]==1,
                "no_disallowed_ratios_in_prompt":all(sent.get(k) is None for k,v in expected.items()
                    if k.endswith("_ratio") and v is None)}
    # Missing at actual boundary is NOT equal to an upstream match.
    # The frozen reader never exposes separate historical session references.
    boundary = {
        "availability": "MATCH" if "availability" in sent and same(sent["availability"],ref["layer"]["availability"]) else "MISSING",
        "gate_decisions_and_reasons":"MATCH" if all(k in sent and same(sent[k],ref["layer"][k]) for k in ("daily_gate","weekly_gate")) else "MISSING",
        "lifecycle_event_references":"MATCH" if "lifecycle_events" in sent and same(sent["lifecycle_events"],ref["replay_event_references"]) else "MISSING",
        "historical_session_references":"NOT_COMPARABLE_GATE1_HAS_NO_HISTORY_FIELD",
        "daily_open_to_close":"MATCH" if checked["open_to_close_pct"]["equal"] else "MISSING",
    }
    if prompt is None:
        for k in ("availability","gate_decisions_and_reasons","lifecycle_event_references","daily_open_to_close"):
            boundary[k]="NOT_INVOKED_EXPECTED_REFUSAL" if denied else "MISSING_UNEXPECTED_NO_PROVIDER"
    common = all(v["equal"] for k,v in projection.items() if k!="open_to_close_pct")
    common_prompt = None if prompt is None else all(v["equal"] for k,v in checked.items() if k!="open_to_close_pct")
    # Refusal is correct, but cannot establish unobserved structural equivalence.
    passed = all(upstream.values()) and common and (common_prompt is not False) and all(controls.values()) and all(x=="MATCH" for x in boundary.values())
    return {"day":day,"view":view,"passed":passed,"upstream_equal":upstream,
            "common_projection_equal":common,"common_prompt_fields_equal":common_prompt,"projection":projection,"provider_input_comparison":checked,
            "boundary":boundary,"controls":controls,"reference":ref,"http":http}

def run():
    original_digest = digest(PILOT)
    with tempfile.TemporaryDirectory() as tmp:
        cases = []
        for i,(day,view) in enumerate(CASES):
            db = shutil.copy2(PILOT,Path(tmp)/f"case{i}.sqlite")
            cases.append(compare_case(db,day,view))
        before = cases[2]
        db = shutil.copy2(PILOT,Path(tmp)/"modified.sqlite")
        with sqlite3.connect(db) as c:
            old,high,low = c.execute("SELECT close,high,low FROM bars WHERE symbol=? AND date=?",(SYMBOL,"2026-12-03")).fetchone()
            new = round(old*0.98,2)
            assert low <= new <= high and new != old
            old_prior = c.execute("SELECT * FROM bars WHERE symbol=? AND date<? ORDER BY date",(SYMBOL,"2026-12-03")).fetchall()
            c.execute("UPDATE bars SET close=? WHERE symbol=? AND date=?",(new,SYMBOL,"2026-12-03"))
            assert c.execute("SELECT * FROM bars WHERE symbol=? AND date<? ORDER BY date",(SYMBOL,"2026-12-03")).fetchall()==old_prior
        after = compare_case(db,"2026-12-03","daily")
        r0,r1 = [x["reference"]["layer"]["metrics"]["daily"] for x in (before,after)]
        a0,a1 = [x["http"]["computed"] for x in (before,after)]
        sent0,sent1 = [x["http"]["prompt_calls"][0]["facts"] for x in (before,after)]
        changed = {}
        for source,target in (("close","close"),("close_to_close_pct","result_pct"),("close_location_pct","close_loc_pct"),
                              ("open_to_close_pct","open_to_close_pct")):
            changed[target] = {"reference_before":r0.get(source),"reference_after":r1.get(source),
                               "actual_before":sent0.get(target),"actual_after":sent1.get(target),
                               "present":target in sent0 and target in sent1,
                               "pass":target in sent0 and target in sent1 and r0[source]!=r1[source]
                                      and same(r0[source],sent0[target]) and same(r1[source],sent1[target])}
        # Close-only change must not alter range, volume, delivery or prior-window bounds.
        invariant = {}
        for source,target in (("spread_ratio","spread_ratio"),("volume_ratio","volume_ratio"),("dly_qty_ratio","delivery_qty_ratio"),
                              ("baseline_sessions_used","sessions_in_baseline"),("rolling_20_high","recent_high"),
                              ("rolling_20_low","recent_low"),("gap_pct","gap_pct"),("dly_pct_median_20","delivery_pct_median_20")):
            invariant[target] = {"before":a0[target],"after":a1[target],
                                 "pass":same(r0[source],r1[source]) and same(a0[target],a1[target]) and same(r1[source],a1[target])}
        prior_bounds_same = all(same(r0[k],r1[k]) for k in ("baseline_start","baseline_end","baseline_delivery_sessions_used"))
        negative = {"old_close":old,"new_close":new,"changed":changed,"unchanged":invariant,
                    "baseline_bounds_unchanged":prior_bounds_same,"prior_rows_unchanged":True,
                    "after":after,"pass":all(v["pass"] for v in changed.values()) and all(v["pass"] for v in invariant.values()) and prior_bounds_same}
    assert digest(PILOT)==original_digest
    return {"source_sha256":original_digest,"source_unchanged":True,"cases":cases,
            "negative_control":negative,"passed":all(c["passed"] for c in cases) and negative["pass"]}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    evidence=run()
    args.output.write_text(json.dumps(evidence,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    for c in evidence["cases"]:
        print(c["day"],c["view"],"upstream",c["upstream_equal"],"projection",c["common_projection_equal"],
              "provider_calls",c["http"]["provider_calls"],"boundary",c["boundary"],"PASS" if c["passed"] else "FAIL")
    print("Negative control",evidence["negative_control"]["changed"],"invariants",evidence["negative_control"]["unchanged"])
    raise SystemExit(0 if evidence["passed"] else 1)
