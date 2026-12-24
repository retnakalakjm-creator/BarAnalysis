"""Historical G2.1 diagnostic, pre-consolidation only.

The evidence is pinned to c1738ba2e5c0d30d00e6b4c0199f09422ac6ce6b.
This script is preserved here for archival review, not current execution.
Run the original script from that commit to reproduce the disagreements.
See GATE_2_LAYER1_TRACE.md; current metrics.py is a canonical forwarder.
"""
import argparse, ast, hashlib, json, math, shutil, sqlite3, sys, tempfile
from pathlib import Path
import numpy as np
import pandas as pd
import metrics as M1
import metrics_v2 as M2
import state_engine as S

# Execute actual compute and transitive helper definitions from app.py without
# importing Flask/HTTP clients or executing web/report/ingestion code.
ROOT = Path(__file__).resolve().parent
tree = ast.parse((ROOT / "app.py").read_text())
functions = {n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
needed = {"compute"}
while True:
    deps = {x.id for f in needed for x in ast.walk(functions[f]) if isinstance(x,ast.Name)} & functions.keys()
    if deps <= needed: break
    needed |= deps
assignments = [n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in {"BASELINE_N","MIN_WEEK_SESSIONS"} for t in n.targets)]
app = {"pd":pd,"sqlite3":sqlite3}
exec(compile(ast.Module(body=assignments+[functions[f] for f in sorted(needed)],type_ignores=[]),"app.py","exec"),app)

def clean(v):
    if isinstance(v,dict): return {k:clean(x) for k,x in v.items()}
    if isinstance(v,(list,tuple)): return [clean(x) for x in v]
    if isinstance(v,np.generic): return clean(v.item())
    if isinstance(v,float) and not math.isfinite(v): return None
    return v

def baseline(df):
    if df is None: return None
    return dict(dates=df["date"].tolist(),n=len(df),range_mean=df["range"].mean(),volume_mean=df["volume"].mean(),delivery_n=int(df["deliv_qty"].notna().sum()),delivery_mean=df["deliv_qty"].mean())
def call(fn, *args, **kw):
    captures={}
    def profile(frame,event,retval):
        if event=="return" and frame.f_code.co_name in ("daily_metrics","_daily_metrics","compute") and "base" in frame.f_locals:
            captures["daily_baseline"]=baseline(frame.f_locals["base"])
    sys.setprofile(profile)
    try: return clean(fn(*args,**kw)),clean(captures)
    finally: sys.setprofile(None)

def trace(symbol,day,db):
    app["DB"]=str(db)
    result={}
    for name,fn,args,kwargs in [
        ("metrics.py",M1.compute_layer1,(symbol,day,str(db)),{}),
        ("metrics_v2.py EQ",M2.compute_layer1,(symbol,day,str(db)),{"primary_scope":"EQ"}),
        ("metrics_v2.py ALL research",M2.compute_layer1,(symbol,day,str(db)),{"primary_scope":"ALL"}),
        ("app.py compute",app["compute"],(symbol,day),{})]:
        raw,captured=call(fn,*args,**kwargs)
        result[name]={"output":raw,**captured}
    return result

def main():
    parser = argparse.ArgumentParser(description="Gate 2 diagnostic only: compare existing Layer 1 calculations")
    parser.add_argument("--db", type=Path, default=ROOT / "DIACABS_EQ_Pilot_20261203/diacabs_eq_pilot.sqlite")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    src = args.db
    if args.output.resolve() == src.resolve():
        raise ValueError("output cannot overwrite the source DB")
    digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    result={"source_sha256_before":digest(src),"app_functions":sorted(needed),"actual":{},"controls":{}}
    with tempfile.TemporaryDirectory() as temp:
        db=Path(temp)/"working.sqlite"; shutil.copy2(src,db)
        for date in ["2026-11-08","2026-11-09","2026-11-16","2026-11-27","2026-12-02","2026-12-03"]:
            result["actual"][date]=trace("DIACABS",date,db)
        state,events=S.replay(str(db),"DIACABS","2026-12-03",primary_scope="EQ")
        result["replay_events_through_2026-12-03"]=events
        result["replay_state"]=state
        # synthetic 26-week complete history (including special sessions);
        # row values are deliberately simple and are not real market data.
        with sqlite3.connect(db) as c:
            days=[d.strftime("%Y-%m-%d") for d in pd.date_range("2026-06-01","2026-12-04") if ((d.weekday()<5 and d.strftime("%Y-%m-%d") not in M2.HOLIDAYS_ALL) or d.strftime("%Y-%m-%d") in M2.SPECIAL_SESSIONS)]
            for day in days:
                c.execute("insert into bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,delivery_status) values(?,?,?,?,?,?,?,?,?,?,?,?)",("TRACE_SYNTH",day,100,100,105,95,100,1000,500,50,"EQ","ok"))
        result["controls"]["wtd_20_weeks"]=trace("TRACE_SYNTH","2026-12-03",db)
        result["controls"]["complete_20_weeks"]=trace("TRACE_SYNTH","2026-12-04",db)
        result["controls"]["muhurat_20_sessions"]=trace("TRACE_SYNTH","2026-11-08",db)
        with sqlite3.connect(db) as c:
            for date in [d for d in days if d < "2026-12-03" and d not in M2.SPECIAL_SESSIONS][-20:-15]:
                c.execute("update bars set deliv_qty=null,deliv_pct=null,delivery_status='placeholder' where symbol='TRACE_SYNTH' and date=?",(date,))
        result["controls"]["five_missing_delivery"]=trace("TRACE_SYNTH","2026-12-03",db)
        # mismatch source percentage, quantity/traded volume still unchanged.
        with sqlite3.connect(db) as c:
            c.execute("update bars set deliv_pct=80 where symbol='DIACABS' and date='2026-12-03'")
        result["controls"]["measured_delivery_mismatch"]=trace("DIACABS","2026-12-03",db)
    result["source_sha256_after"]=digest(src)
    assert result["source_sha256_before"] == result["source_sha256_after"]
    args.output.write_text(json.dumps(clean(result),indent=2,allow_nan=False,default=str))
if __name__=="__main__":
    raise SystemExit("Historical diagnostic only; use the pinned G2.1 commit.")
