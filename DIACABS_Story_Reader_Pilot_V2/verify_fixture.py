"""Synthetic lifecycle fixture. Its bars are invented and never represent DIACABS."""
import datetime as dt, json, os, sqlite3, tempfile
import milestone1 as M
import state_engine as S
from pilot_story_reader import story

tmp=tempfile.TemporaryDirectory()
db=os.path.join(tmp.name,'fixture.sqlite')
with sqlite3.connect(db) as c:
    c.executescript('''CREATE TABLE bars(symbol TEXT,date TEXT,prev_close REAL,open REAL,high REAL,low REAL,close REAL,volume REAL,deliv_qty REAL,deliv_pct REAL,PRIMARY KEY(symbol,date)); CREATE TABLE holidays(date TEXT PRIMARY KEY);''')
M.migrate_schema(db)
dates=[]; day=dt.date(2026,8,2)
while len(dates)<24:
    if day.weekday()<5 and day.isoformat() not in M.M.HOLIDAYS_ALL and day.isoformat() not in M.M.SPECIAL_SESSIONS: dates.append(day.isoformat())
    day-=dt.timedelta(days=1)
dates=sorted(dates)
with sqlite3.connect(db) as c:
    for d in dates:
        c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,series_source,delivery_status) VALUES ('FIXTURE',?,100,100,101,99,100,1000,500,50,'EQ','synthetic','ok')",(d,))
    c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,series_source,delivery_status) VALUES ('FIXTURE','2026-08-03',100,100,100.5,90,91,3000,1500,50,'EQ','synthetic','ok')")
    c.execute("INSERT INTO bars(symbol,date,prev_close,open,high,low,close,volume,deliv_qty,deliv_pct,series,series_source,delivery_status) VALUES ('FIXTURE','2026-08-06',91,91,92,90,91,1000,500,50,'EQ','synthetic','ok')")
    c.execute("INSERT INTO series_interruptions(symbol,observed_series,first_non_eq_session,last_eq_before,first_eq_after,status,cause,source_run_id) VALUES ('FIXTURE','BE','2026-08-04','2026-08-03','2026-08-06','closed','observed_non_eq_series:BE','synthetic')")
results={}
for day in ('2026-08-03','2026-08-04','2026-08-06'):
    state,events=S.replay(db,'FIXTURE',day,primary_scope='EQ')
    results[day]={'events':[{'date':x['event_date'],'status':x['status'],'id':x['candidate_id']} for x in events]}
assert [x['status'] for x in results['2026-08-03']['events']]==['CANDIDATE'],results
assert [x['status'] for x in results['2026-08-04']['events']]==['CANDIDATE','INTERRUPTED'],results
assert [x['status'] for x in results['2026-08-06']['events']]==['CANDIDATE','INTERRUPTED'],results
assert results['2026-08-04']['events'] == results['2026-08-06']['events'],results
assert results['2026-08-04']['events'][-1]['date']=='2026-08-04',results
paused=story(db,'FIXTURE','2026-08-04')
resumed=story(db,'FIXTURE','2026-08-06')
assert paused['status']=='PAUSED',paused
assert [x['status'] for x in paused['lifecycle_events']]==['CANDIDATE','INTERRUPTED'],paused
assert resumed['status']=='AVAILABLE',resumed
assert [x['status'] for x in resumed['lifecycle_events']]==['CANDIDATE','INTERRUPTED'],resumed
assert not resumed['gate']['price_volume']['allowed'],resumed
results['reader_checks']='PASS: pause, interrupted candidate, resumed with baseline unavailable'
print(json.dumps(results,indent=2))
