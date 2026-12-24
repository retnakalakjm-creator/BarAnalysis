"""DIACABS pilot story adapter. Research only; the reader does not intentionally write."""
import argparse, json
import milestone1 as G
import state_engine as S

def story(db, symbol, day, view='daily'):
    # Layer 1 and the engine use ordinary SQLite connections; this reader does not intentionally write.
    layer1=G.story_layer1(db,symbol,day)
    availability=layer1['availability']
    active,bar,prior=layer1['interruption'],layer1['bar'],layer1['prior']
    state,events = S.replay(db,symbol,day,primary_scope='EQ') if prior else (None,[])
    events_brief=[{'date':x['event_date'],'status':x['status'],'candidate_id':x['candidate_id']} for x in events]
    result={'symbol':symbol,'as_of':day,'scope':'EQ','research_pilot':True,
            'knowledge_time_status':'UNVERIFIED',
            'knowledge_time_note':'The source snapshot does not establish what was known at the historical cutoff.',
            'lifecycle_events':events_brief,'availability':availability}
    if availability['session_status']=='PAUSED':
        result.update(status='PAUSED',where=f"EQ analysis is paused: the source records {active['observed_series']} from {active['first_non_eq_session']}.",
          open_question='The date of EQ resumption is not yet known as of this reading.',
          watch='Wait for an observed EQ session; comparable baselines must rebuild after resumption.',
          last_eq_session=prior['date'] if prior else None)
        return result
    if availability['session_status']=='UNAVAILABLE':
        result.update(status='UNAVAILABLE',where=availability['gates'][0]['reason']+'.',
          open_question='The reason for the missing EQ observation is not established.',watch='Check the source data for this session.')
        return result
    metrics=layer1['metrics']
    d,w=metrics['daily'],metrics['weekly']
    result.update(status='AVAILABLE',availability=availability,gate=layer1['daily_gate'],
                  weekly_status=availability['week_status'],weekly_ratio_basis=availability['weekly_ratio_basis'])
    def failed(scope):
        return [x['reason'] for x in availability['gates'] if x['scope']==scope and not x['passed']]
    if view == 'weekly':
        result['weekly_gate'] = layer1['weekly_gate']
        comparison_allowed = availability['weekly_comparison_reliable']
        result['comparison_status'] = 'ALLOWED' if comparison_allowed else 'WITHHELD'
        if not availability['weekly_candle_available']:
            result.update(status='UNAVAILABLE',where='Weekly data is incomplete or unavailable.',
                          open_question='; '.join(failed('weekly_candle') + failed('weekly')),
                          watch='Check the source sessions and calendar.')
            return result
        partial=availability['week_in_progress']
        prefix='wtd_' if partial else 'week_'
        high,low,close=(w.get(prefix+k) for k in ('high','low','close'))
        result['where']=f"Week starting {w['week_start']} {'is in progress' if partial else 'is complete'}: high ₹{high:.2f}, low ₹{low:.2f}, latest close ₹{close:.2f}."
        if not comparison_allowed:
            result['status'] = 'DESCRIPTIVE_ONLY'
            result['open_question'] = 'Weekly comparisons are withheld: ' + '; '.join(failed('weekly'))
            result['watch'] = 'Review the Weekly gate before using prior-week or baseline comparisons.'
            return result
        pct=w.get(prefix+'result_pct')
        if availability['prior_week_return_available']: result['where']+=f" The close is {pct:+.2f}% against the prior-week close."
        result['open_question']=availability['weekly_ratio_basis']
        prev_low=w.get('prior_week_low')
        result['watch']=f"Watch the prior-week low, ₹{prev_low:.2f}, as a reference level." if availability['prior_week_low_available'] else 'No prior-week level is available.'
        return result
    if not availability['baseline_reliable']:
        result.update(status='DESCRIPTIVE_ONLY',where=f"EQ trading is recorded on {day}; the prior-period price comparison is unavailable.",
          open_question='Prior-20 comparison unavailable: ' + '; '.join(failed('daily_baseline')),
          watch='Check the recorded gate reasons and allow the required EQ history to rebuild.')
        if availability['delivery_available']:
            result['open_question']+=f". Delivery was {layer1['delivery_observation_pct']:.2f}%; it is supporting participation context."
        else:
            result['open_question']+='. Delivery unavailable: '+'; '.join(failed('delivery'))
        return result
    location=d.get('close_location_pct'); loc=f" The close was at {location:.1f}% of the day’s range." if availability['close_location_available'] else ''
    if not availability['close_comparison_available']:
        result.update(where=f"The EQ close was ₹{bar['close']:.2f}; the previous-session comparison is unavailable.",
                      open_question='; '.join(failed('daily_reference')),watch='Check the previous trading-session data.')
        return result
    result['where']=f"The close was ₹{bar['close']:.2f}, {d['close_to_close_pct']:+.2f}% against the previous trading close.{loc}"
    if availability['gap_and_intraday_available']:
        result['where']+=f" It opened {d['gap_pct']:+.2f}% from that close, then moved {d['open_to_close_pct']:+.2f}% from open to close."
    bits=[]
    for name,key in [('Range','spread_ratio'),('Volume','volume_ratio')]:
        v=d.get(key)
        bits.append(f'{name} was {v:.2f}× its prior-20 average')
    result['open_question']='; '.join(bits)+'.' if bits else 'Comparable range and volume measures are unavailable.'
    if availability['delivery_available']:
        result['open_question']+=f" Delivery was {layer1['delivery_observation_pct']:.2f}%; it is supporting participation context."
    else: result['open_question']+=' Delivery unavailable: '+'; '.join(failed('delivery'))
    if availability['week_in_progress']: result['open_question']+=' The week is still in progress.'
    result['watch']=f"Watch the prior close, ₹{bar['prev_close']:.2f}, as a reference for whether the latest advance is retained." if d['close_to_close_pct']>0 else f"Watch the prior close, ₹{bar['prev_close']:.2f}, as a reference for the latest decline."
    return result

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--db',required=True);ap.add_argument('--symbol',required=True);ap.add_argument('--date',required=True);ap.add_argument('--view',choices=['daily','weekly'],default='daily')
    a=ap.parse_args(); print(json.dumps(story(a.db,a.symbol,a.date,a.view),indent=2,ensure_ascii=False,default=str))
