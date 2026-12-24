"""Read-only comparison of retained DIACABS source rows and database copies.

The journal and reconstructed database are temporary. This records evidence NOW;
it does not claim to recover source availability at the historical cutoff.
"""
import argparse
import datetime as dt
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'repo_snapshot' / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import knowledge_journal as J
import milestone1 as G
import metrics_v2 as M
import state_engine as S
import pilot_story_reader as R

FIELDS = ('prev_close','open','high','low','close','volume','deliv_qty','deliv_pct')


def ro(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)


def bars(path, date):
    with ro(path) as c:
        return {r[0]: r[1:] for r in c.execute(
            'SELECT date,' + ','.join(FIELDS) + ' FROM bars WHERE symbol=? AND date<=? ORDER BY date',
            ('DIACABS',date))}


def context_rows(path, date):
    with ro(path) as c:
        return c.execute("SELECT date,series,delivery_status,deliv_qty_token,deliv_pct_token "
                         "FROM bars WHERE symbol='DIACABS' AND date<=? ORDER BY date",(date,)).fetchall()


def non_eq_rows(path, date):
    with ro(path) as c:
        return c.execute("SELECT date,series FROM non_eq_observations WHERE symbol='DIACABS' AND date<=? "
                         "ORDER BY date,series",(date,)).fetchall()


def interruption_rows(path, date):
    with ro(path) as c:
        return c.execute("SELECT first_non_eq_session,first_eq_after,status FROM series_interruptions "
                         "WHERE symbol='DIACABS' AND first_non_eq_session<=? ORDER BY first_non_eq_session",
                         (date,)).fetchall()


def diff_value(a, b, path='', differences=None):
    if differences is None:
        differences = []
    if isinstance(a,dict) and isinstance(b,dict):
        for k in sorted(set(a)|set(b)):
            if k not in a or k not in b:
                differences.append({'path':path+'.'+k,'left':a.get(k),'right':b.get(k)})
            else:
                diff_value(a[k],b[k],path+'.'+k,differences)
    elif isinstance(a,(list,tuple)) and isinstance(b,(list,tuple)):
        if len(a)!=len(b):
            differences.append({'path':path+'.length','left':len(a),'right':len(b)})
        for i,(x,y) in enumerate(zip(a,b)):
            diff_value(x,y,f'{path}[{i}]',differences)
    elif isinstance(a,float) and isinstance(b,float) and math.isnan(a) and math.isnan(b):
        pass
    elif isinstance(a,(int,float)) and not isinstance(a,bool) and isinstance(b,(int,float)) and not isinstance(b,bool):
        if not math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-10):
            differences.append({'path':path,'left':a,'right':b})
    elif a!=b:
        differences.append({'path':path,'left':a,'right':b})
    return differences


def compare(reference, source_dir, legacy=None, as_of='2026-12-03'):
    files = sorted(source_dir.glob('*_DIACABS.csv'))
    if not files:
        raise ValueError('no retained DIACABS source files')
    with tempfile.TemporaryDirectory(prefix='diacabs-compare-') as tmp:
        journal = os.path.join(tmp,'journal.sqlite')
        reconstructed = os.path.join(tmp,'reconstructed.sqlite')
        J.initialize(journal)
        timestamps = []
        for path in files:
            trade = dt.datetime.strptime(path.name.split('_')[0],'%Y%m%d').date().isoformat()
            _, stamp = J.append(journal,trade,'initial',
                                'retained DIACABS row: '+path.name,'isolated comparison',path.read_bytes())
            timestamps.append(stamp)
        # Recording time is deliberately current. A historical as-of timestamp is NOT invented.
        cutoff = timestamps[-1]
        included = J.reconstruct(journal,reconstructed,as_of,cutoff)
        left, right = bars(reference,as_of), bars(reconstructed,as_of)
        metrics_reference = M.compute_layer1('DIACABS',as_of,db=str(reference),primary_scope='EQ')
        metrics_rebuilt = M.compute_layer1('DIACABS',as_of,db=reconstructed,primary_scope='EQ')
        state_ref, events_ref = S.replay(str(reference),'DIACABS',as_of,primary_scope='EQ')
        state_new, events_new = S.replay(reconstructed,'DIACABS',as_of,primary_scope='EQ')
        daily_gate = G.gate_daily(reconstructed,'DIACABS',as_of,20,require_series='EQ')
        weekly_gate = G.gate_weekly(reconstructed,'DIACABS',as_of,require_series='EQ')
        with ro(reconstructed) as c:
            be_count = c.execute("SELECT count(*) FROM non_eq_observations WHERE symbol='DIACABS' AND series='BE'").fetchone()[0]
            interruption = c.execute("SELECT first_non_eq_session,first_eq_after,status FROM series_interruptions "
                                     "WHERE symbol='DIACABS' ORDER BY first_non_eq_session").fetchall()
            integrity = c.execute('PRAGMA integrity_check').fetchone()[0]
        daily, weekly = metrics_rebuilt['daily'], metrics_rebuilt['weekly']
        short_day = '2026-11-16'
        short_d = M.compute_layer1('DIACABS',short_day,db=reconstructed,primary_scope='EQ')['daily'] if short_day<=as_of else {}
        short_story = R.story(reconstructed,'DIACABS',short_day,'daily') if short_day<=as_of else {}
        result = {
            'symbol':'DIACABS','as_of':as_of,'knowledge_cutoff_utc':cutoff,
            'knowledge_time_status':'RECORDED_NOW_HISTORICAL_AVAILABILITY_UNVERIFIED',
            'scope':'retained extracted DIACABS rows; not independent exchange provenance',
            'source_files':len(files),'source_revisions_in_reconstruction':len(included),
            'comparison_fields':FIELDS,'reference_bar_count':len(left),'reconstructed_bar_count':len(right),
            'bar_differences':diff_value(left,right,'bars'),
            'series_and_delivery_status_differences':diff_value(context_rows(reference,as_of),
                                                                context_rows(reconstructed,as_of),'context'),
            'non_eq_observation_differences':diff_value(non_eq_rows(reference,as_of),
                                                        non_eq_rows(reconstructed,as_of),'non_eq'),
            'interruption_differences':diff_value(interruption_rows(reference,as_of),
                                                   interruption_rows(reconstructed,as_of),'interruptions'),
            'metrics_differences':diff_value(metrics_reference,metrics_rebuilt,'metrics'),
            'state_differences':diff_value(state_ref,state_new,'state'),
            'event_differences':diff_value(events_ref,events_new,'events'),
            'reference_replay_event_count':len(events_ref),'reconstructed_replay_event_count':len(events_new),
            'be_evidence_count':be_count,'interruptions':interruption,'scratch_integrity_check':integrity,
            'layer1_availability':{
                'requested_named_daily_flags':{k:daily.get(k,'NOT_PRESENT') for k in ('baseline_unreliable','delivery_unavailable')},
                'requested_named_weekly_flag':{'week_complete':weekly.get('week_complete','NOT_PRESENT')},
                'related_daily_keys':sorted(k for k in daily if any(x in k for x in ('baseline','delivery','dly','usable','clean'))),
                'related_weekly_keys':sorted(k for k in weekly if any(x in k for x in ('baseline','complete','partial','status','ratio_basis'))),
                'actual_daily_values':{k:daily.get(k) for k in ('baseline_sessions_used','baseline_delivery_sessions_used',
                                                               'delivery_complete','delivery_metrics_meaningful')},
                'actual_weekly_values':{k:weekly.get(k) for k in ('week_status','week_partial','week_data_complete',
                                                                 'week_baseline_start','week_baseline_end','week_ratio_basis')},
                'daily_gate':daily_gate,'weekly_gate':weekly_gate,
            },
            'short_baseline_probe':{
                'trade_date':short_day,'evaluated':bool(short_d),'prior_baseline_sessions':short_d.get('baseline_sessions_used'),
                'spread_ratio':short_d.get('spread_ratio'),'volume_ratio':short_d.get('volume_ratio'),
                'story_where':short_story.get('where'),'story_open_question':short_story.get('open_question'),
                'price_gate':short_story.get('gate',{}).get('price_volume'),
            },
        }
        if legacy:
            old = bars(legacy,as_of)
            overlap = sorted(set(old)&set(right))
            with ro(legacy) as c:
                cols = {r[1] for r in c.execute('PRAGMA table_info(bars)')}
                events_count = c.execute("SELECT count(*) FROM state_events_v3 WHERE symbol='DIACABS' AND event_date<=?",(as_of,)).fetchone()[0]
                reports_count = c.execute("SELECT count(*) FROM reports WHERE symbol='DIACABS' AND date<=?",(as_of,)).fetchone()[0]
            result['legacy_copy'] = {
                'bar_count_through_as_of':len(old),'series_column_available':'series' in cols,
                'overlap_count':len(overlap),
                'overlap_differences':diff_value({d:old[d] for d in overlap},{d:right[d] for d in overlap},'overlap'),
                'stored_state_events_v3_count_through_as_of':events_count,
                'stored_reports_count_through_as_of':reports_count,
                'interpretation':'EQ replay is not comparable without verified series; no stored DIACABS events to compare'
            }
        return result


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--reference',type=Path,default=ROOT/'DIACABS_EQ_Pilot_20261203'/'diacabs_eq_pilot.sqlite')
    ap.add_argument('--source-dir',type=Path,default=ROOT/'DIACABS_EQ_Pilot_20261203'/'source')
    ap.add_argument('--legacy',type=Path)
    ap.add_argument('--as-of',default='2026-12-03')
    args=ap.parse_args()
    print(json.dumps(compare(args.reference,args.source_dir,args.legacy,args.as_of),indent=2,default=str,allow_nan=False))
