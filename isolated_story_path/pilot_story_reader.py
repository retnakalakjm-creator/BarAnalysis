"""DIACABS pilot story adapter. Research only; the reader does not intentionally write."""
import argparse, json, sqlite3
import metrics_v2 as E
import milestone1 as G
import state_engine as S

def story(db, symbol, day, view='daily'):
    # This connection is read-only. Engine and metric helpers open ordinary SQLite
    # connections; the reader does not intentionally write through those helpers.
    c = sqlite3.connect('file:' + db + '?mode=ro', uri=True)
    c.row_factory = sqlite3.Row
    active = c.execute("""SELECT first_non_eq_session, observed_series FROM series_interruptions
        WHERE symbol=? AND status IN ('open','closed') AND first_non_eq_session<=?
        AND (first_eq_after IS NULL OR first_eq_after>?) ORDER BY first_non_eq_session DESC LIMIT 1""",
        (symbol,day,day)).fetchone()
    bar = c.execute("SELECT date,series,prev_close,open,high,low,close,volume FROM bars WHERE symbol=? AND date=?",(symbol,day)).fetchone()
    prior = c.execute("SELECT date,close FROM bars WHERE symbol=? AND series='EQ' AND date<=? ORDER BY date DESC LIMIT 1",(symbol,day)).fetchone()
    c.close()
    state,events = S.replay(db,symbol,day,primary_scope='EQ') if prior else (None,[])
    events_brief=[{'date':x['event_date'],'status':x['status'],'candidate_id':x['candidate_id']} for x in events]
    result={'symbol':symbol,'as_of':day,'scope':'EQ','research_pilot':True,
            'knowledge_time_status':'UNVERIFIED',
            'knowledge_time_note':'The source snapshot does not establish what was known at the historical cutoff.',
            'lifecycle_events':events_brief}
    if active:
        result.update(status='PAUSED',where=f"EQ analysis is paused: the source records {active['observed_series']} from {active['first_non_eq_session']}.",
          open_question='The date of EQ resumption is not yet known as of this reading.',
          watch='Wait for an observed EQ session; comparable baselines must rebuild after resumption.',
          last_eq_session=prior['date'] if prior else None)
        return result
    if not bar or bar['series']!='EQ':
        result.update(status='UNAVAILABLE',where='No verified EQ bar is available for the requested session.',
          open_question='The reason for the missing EQ observation is not established.',watch='Check the source data for this session.')
        return result
    gate=G.gate_daily(db,symbol,day,20,require_series='EQ')
    metrics=E.compute_layer1(symbol,day,db=db,primary_scope='EQ')
    d,w=metrics['daily'],metrics['weekly']
    result.update(status='AVAILABLE',gate=gate,weekly_status=w.get('week_status'),weekly_ratio_basis=w.get('week_ratio_basis'))
    if view == 'weekly':
        result['weekly_gate'] = G.gate_weekly(db, symbol, day, require_series='EQ')
        comparison_allowed = result['weekly_gate']['allowed']
        result['comparison_status'] = 'ALLOWED' if comparison_allowed else 'WITHHELD'
        if w.get('week_status') not in ('complete', 'week to date') or not w.get('week_data_complete'):
            result.update(status='UNAVAILABLE',where='Weekly data is incomplete or unavailable.',open_question='The week cannot yet be compared reliably.',watch='Check the source sessions and calendar.')
            return result
        partial=bool(w.get('week_partial'))
        prefix='wtd_' if partial else 'week_'
        high,low,close=(w.get(prefix+k) for k in ('high','low','close'))
        if any(v is None for v in (high,low,close)):
            result.update(status='UNAVAILABLE',where='The weekly candle is unavailable.',open_question='The required candle fields are missing.',watch='Check the source sessions.')
            return result
        result['where']=f"Week starting {w['week_start']} {'is in progress' if partial else 'is complete'}: high ₹{high:.2f}, low ₹{low:.2f}, latest close ₹{close:.2f}."
        if not comparison_allowed:
            result['status'] = 'DESCRIPTIVE_ONLY'
            result['open_question'] = 'Weekly comparisons are withheld: ' + '; '.join(result['weekly_gate']['reasons'])
            result['watch'] = 'Review the Weekly gate before using prior-week or baseline comparisons.'
            return result
        pct=w.get(prefix+'result_pct')
        if pct is not None: result['where']+=f" The close is {pct:+.2f}% against the prior-week close."
        result['open_question']=w.get('week_ratio_basis') or 'Check the weekly baseline before drawing a relative-volume conclusion.'
        prev_low=w.get('prior_week_low')
        result['watch']=f"Watch the prior-week low, ₹{prev_low:.2f}, as a reference level." if prev_low is not None else 'No prior-week level is available.'
        return result
    if not gate['price_volume']['allowed']:
        result.update(where=f"EQ trading is recorded on {day}; the prior-period price comparison is unavailable.",
          open_question='A comparable price and volume baseline is not yet available.',
          watch='Check the recorded gate reasons and allow the required EQ history to rebuild.')
        return result
    location=d.get('close_location_pct'); loc='' if location is None else f" The close was at {location:.1f}% of the day’s range."
    if d.get('close_to_close_pct') is None:
        result.update(where=f"The EQ close was ₹{bar['close']:.2f}; the previous-session comparison is unavailable.",open_question='The reference close could not be verified.',watch='Check the previous trading-session data.')
        return result
    result['where']=f"The close was ₹{bar['close']:.2f}, {d['close_to_close_pct']:+.2f}% against the previous trading close.{loc}"
    if d.get('gap_pct') is not None and d.get('open_to_close_pct') is not None:
        result['where']+=f" It opened {d['gap_pct']:+.2f}% from that close, then moved {d['open_to_close_pct']:+.2f}% from open to close."
    bits=[]
    for name,key in [('Range','spread_ratio'),('Volume','volume_ratio')]:
        v=d.get(key)
        if v is not None: bits.append(f'{name} was {v:.2f}× its prior-20 average')
    result['open_question']='; '.join(bits)+'.' if bits else 'Comparable range and volume measures are unavailable.'
    if gate['delivery']['allowed'] and d.get('dly_pct') is not None:
        result['open_question']+=f" Delivery was {d['dly_pct']:.2f}%; it is supporting participation context."
    else: result['open_question']+=' Delivery comparison is unavailable.'
    if w.get('week_partial'): result['open_question']+=' The week is still in progress.'
    result['watch']=f"Watch the prior close, ₹{bar['prev_close']:.2f}, as a reference for whether the latest advance is retained." if d['close_to_close_pct']>0 else f"Watch the prior close, ₹{bar['prev_close']:.2f}, as a reference for the latest decline."
    return result

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--db',required=True);ap.add_argument('--symbol',required=True);ap.add_argument('--date',required=True);ap.add_argument('--view',choices=['daily','weekly'],default='daily')
    a=ap.parse_args(); print(json.dumps(story(a.db,a.symbol,a.date,a.view),indent=2,ensure_ascii=False,default=str))
