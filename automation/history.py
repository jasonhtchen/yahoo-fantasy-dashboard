"""00: weekly sync, using the shared authenticated client."""
from pathlib import Path
from datetime import date, datetime, timezone
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from getpass import getpass
import json, os, sqlite3, time, uuid, math
import pandas as pd

ROOT = Path("data/warehouse")
DB = ROOT / "fantasy.sqlite3"
GAME_KEY = '478'
from league_config import profiles
LEAGUES = profiles(history=True)
SELECT = list(LEAGUES)
FORCE_WEEKS = set()   # Re-fetch selected final weeks, e.g. {3, 7}.
LOOKAHEAD = 1         # 0 stops at this week, 1 includes next week, 99 runs through end_week.
MODE = "sync"         # Use sync to fetch Yahoo data or offline to query the local database.
CATS = {'5':'fg_pct','8':'ft_pct','10':'three_pm','12':'pts','15':'reb',
        '16':'ast','17':'stl','18':'blk','19':'to'}
def utc():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')

SCHEMA = """
CREATE TABLE IF NOT EXISTS leagues (
 league_key TEXT PRIMARY KEY, league TEXT UNIQUE, season TEXT, league_name TEXT,
 my_team_key TEXT, num_teams INTEGER, start_week INTEGER, current_week INTEGER,
 end_week INTEGER, yahoo_date TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS teams (
 team_key TEXT PRIMARY KEY, league_key TEXT REFERENCES leagues, team_name TEXT,
 is_my_team INTEGER, updated_at TEXT);
CREATE TABLE IF NOT EXISTS categories (
 stat_id TEXT PRIMARY KEY, metric TEXT, higher_is_better INTEGER);
CREATE TABLE IF NOT EXISTS week_state (
 league_key TEXT REFERENCES leagues, week INTEGER, week_start TEXT, week_end TEXT,
 state TEXT, source_run TEXT, fetched_at TEXT, raw_path TEXT, PRIMARY KEY(league_key,week));
CREATE TABLE IF NOT EXISTS matchup_schedule (
 league_key TEXT, week INTEGER, team_a TEXT, team_b TEXT, status TEXT,
 points_a REAL, points_b REAL, winner_key TEXT, stat_winners_json TEXT,
 PRIMARY KEY(league_key,week,team_a), UNIQUE(league_key,week,team_b),
 FOREIGN KEY(league_key,week) REFERENCES week_state);
CREATE TABLE IF NOT EXISTS team_weekly (
 league_key TEXT, week INTEGER, team_key TEXT REFERENCES teams, team_name TEXT,
 opponent_key TEXT, opponent_name TEXT, is_my_team INTEGER, remaining_games INTEGER,
 completed_games INTEGER, live_games INTEGER, roster_adds_used REAL,
 fgm INTEGER,fga INTEGER,ftm INTEGER,fta INTEGER,
 fg_pct REAL,ft_pct REAL,three_pm INTEGER,pts INTEGER,reb INTEGER,ast INTEGER,
 stl INTEGER,blk INTEGER,"to" INTEGER,
 PRIMARY KEY(league_key,week,team_key), FOREIGN KEY(league_key,week) REFERENCES week_state);
CREATE TABLE IF NOT EXISTS sync_log (
 run_id TEXT, fetched_at TEXT, league_key TEXT, week INTEGER, result TEXT,
 detail TEXT, raw_path TEXT, PRIMARY KEY(run_id,league_key,week));
CREATE VIEW IF NOT EXISTS v_team_stats AS
 SELECT l.yahoo_date AS current_yahoo_date, w.week_end AS analysis_date,
 w.source_run AS run_id,l.league,l.season,w.week_start,w.week_end,w.fetched_at,t.*
 FROM team_weekly t JOIN week_state w USING(league_key,week)
 JOIN leagues l USING(league_key) WHERE w.state='final';
CREATE VIEW IF NOT EXISTS v_next_opponent AS
 SELECT l.league,l.league_key,l.current_week,m.week,w.week_start,w.week_end,
 l.my_team_key,t.team_key AS opponent_key,t.team_name AS opponent_name,w.fetched_at
 FROM matchup_schedule m JOIN leagues l USING(league_key)
 JOIN week_state w USING(league_key,week)
 JOIN teams t ON t.team_key=CASE WHEN m.team_a=l.my_team_key THEN m.team_b ELSE m.team_a END
 WHERE m.week=l.current_week+1 AND l.my_team_key IN (m.team_a,m.team_b);
CREATE VIEW IF NOT EXISTS v_next_history AS
 SELECT a.*,b.team_name AS target_name,b.team_key AS target_key,
 a.opponent_key=b.team_key AS actual_meeting,
 """ + ', '.join(f'b."{c}" AS "target_{c}"' for c in ['fgm','fga','ftm','fta',*CATS.values()]) + """
 FROM v_next_opponent n JOIN v_team_stats a ON a.team_key=n.my_team_key
 JOIN v_team_stats b ON b.team_key=n.opponent_key AND a.week=b.week
 WHERE a.week<n.week;
"""
def connect(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=20)
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(SCHEMA)
    with db:
        db.executemany("INSERT OR IGNORE INTO categories VALUES (?,?,?)",
                       [(k,v,int(v!='to')) for k,v in CATS.items()])
    return db

def check(condition, message):
    if not condition:
        raise ValueError(message)

def flat(items):
    if isinstance(items,dict): return items
    return {k:v for x in items if isinstance(x,dict) for k,v in x.items()}

def indexed(obj):
    if isinstance(obj,list): return obj
    seq=[obj[k] for k in sorted((k for k in obj if k.isdigit()),key=int)]
    check(int(obj.get('count',len(seq)))==len(seq),'Yahoo count mismatch')
    return seq

def num(x):
    if x in (None,'','-','--'): return None
    v=float(x)
    check(math.isfinite(v) and v>=0,'Invalid numeric value')
    return v

def integer(x):
    v=num(x)
    if v is None: return None
    check(v.is_integer(),'Expected an integer count')
    return int(v)

def shot(stats,pair,pct):
    counts=stats.get(pair)
    rate=num(stats.get(pct))
    check(rate is None or rate<=1,'Shooting percentage out of range')
    if counts in (None,'','-','--'):
        check(rate is not None,'Missing both the shooting percentage and attempts')
        return None,None,rate
    made,att=map(integer,str(counts).split('/'))
    check(made is not None and att is not None and made<=att,'Invalid makes or attempts')
    if att and rate is not None:
        check(abs(rate-made/att)<=0.00101,'Shooting percentage does not match makes and attempts')
    return made,att,(made/att if att else None)

def parse(payload,code,requested=None):
    lk,owner,count=LEAGUES[code]
    meta,body=payload['fantasy_content']['league']
    check(meta['league_key']==lk and int(meta['num_teams'])==count,'League or team count mismatch')
    board=body['scoreboard']
    week=int(board['week'])
    check(week==int(meta['current_week'] if requested is None else requested),'Yahoo returned an unexpected week')
    matchups=[x['matchup'] for x in indexed(board['0']['matchups'])]
    check(len(matchups)*2==count,'Too few matchups. Check for byes or playoffs')
    periods={(m['week_start'],m['week_end']) for m in matchups}
    check(len(periods)==1,'Week boundaries differ across matchups')
    start,end=periods.pop()
    check(date.fromisoformat(start)<=date.fromisoformat(end),'Invalid week dates')
    statuses={m['status'] for m in matchups}
    final=statuses=={'postevent'}
    state='final' if final else ('scheduled' if statuses=={'preevent'} else 'provisional')
    seen={}; pairs=[]; rows=[]
    for m in matchups:
        check(int(m['week'])==week,'Matchup week mismatch')
        group={}
        for item in indexed(m['0']['teams']):
            team=item['team']
            head,detail=flat(team[0]),flat(team[1:])
            k=head['team_key']
            check(k.startswith(lk+'.t.') and k not in seen,'Team belongs to another league or appears twice')
            seen[k]=head['name']
            group[k]=(head,detail)
        check(len(group)==2,'Expected two teams per matchup')
        a,b=sorted(group)
        def points(k):
            return num((group[k][1].get('team_points') or {}).get('total'))
        pairs.append((lk,week,a,b,m['status'],points(a),points(b),m.get('winner_team_key'),
                      json.dumps(m.get('stat_winners',[]),ensure_ascii=False)))
        if not final: continue
        for k,opp in [(a,b),(b,a)]:
            h,d=group[k]
            ts=d['team_stats']
            check(int(ts.get('week',week))==week,'Stats week mismatch')
            stats={str(x['stat']['stat_id']):x['stat'].get('value') for x in ts['stats']}
            check(set(CATS)<=stats.keys(),f'{k} is missing one or more of the nine categories')
            gm,ga,fg=shot(stats,'9004003','5')
            fm,fa,ft=shot(stats,'9007006','8')
            values=[integer(stats[i]) for i in list(CATS)[2:]]
            check(None not in values,f'{k} has missing counts. Missing values cannot be treated as zero')
            games=(d.get('team_remaining_games') or {}).get('total') or {}
            rem,done,live=[integer(games.get(i+'_games')) for i in ('remaining','completed','live')]
            check(not rem and not live,'Final matchup still has unplayed games')
            rows.append((lk,week,k,seen[k],opp,seen[opp],int(k==owner),rem,done,live,
                         num((h.get('roster_adds') or {}).get('value')),gm,ga,fm,fa,fg,ft,*values))
    check(len(seen)==count and owner in seen,'Team list or configured team_key mismatch')
    return meta,week,start,end,state,seen,pairs,rows

def save_week(db,code,parsed,rid,stamp,path,anchor):
    meta,w,start,end,state,seen,pairs,rows=parsed
    lk,owner,count=LEAGUES[code]
    if anchor is None:
        anchor=meta
    current=int(anchor['current_week'])
    check(int(anchor['start_week'])<=w<=int(anchor['end_week']),'Week outside the season')
    check(str(meta['season'])==str(anchor['season']),'Season mismatch')
    check(w<=current or state=='scheduled','Unexpected status for a future week')
    # Only a previously saved provisional week may wait one more cycle.
    if w == current-1 and state == 'provisional':
        previous=db.execute('SELECT state,week_start,week_end FROM week_state WHERE league_key=? AND week=?',
                            (lk,w)).fetchone()
        known={x[0] for x in db.execute('SELECT team_key FROM teams WHERE league_key=?',(lk,))}
        if (previous == ('provisional',start,end) and known == set(seen)
                and all(pair[4] in ('midevent','postevent','preevent') for pair in pairs)):
            return 'deferred'
    check(w>=current or state=='final','Past week is still open. Keeping previous data')
    old=db.execute('SELECT state,fetched_at FROM week_state WHERE league_key=? AND week=?',(lk,w)).fetchone()
    if old:
        check(old[0]!='final' or state=='final','Cannot replace final results with a snapshot')
        check(old[1]<=stamp,'Newer data already exists')
    known={x[0] for x in db.execute('SELECT team_key FROM teams WHERE league_key=?',(lk,))}
    check(not known or known==set(seen),'League team IDs have changed. Verify them before continuing')
    if w==current:
        db.execute("""INSERT INTO leagues VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(league_key) DO UPDATE SET league_name=excluded.league_name,
            current_week=excluded.current_week,end_week=excluded.end_week,
            yahoo_date=excluded.yahoo_date,updated_at=excluded.updated_at""",
            (lk,code,str(meta['season']),meta['name'],owner,count,int(meta['start_week']),
             current,int(meta['end_week']),meta.get('current_date'),stamp))
        db.executemany("""INSERT INTO teams VALUES (?,?,?,?,?) ON CONFLICT(team_key)
             DO UPDATE SET team_name=excluded.team_name,updated_at=excluded.updated_at""",
             [(k,lk,v,int(k==owner),stamp) for k,v in seen.items()])
    db.execute("""INSERT INTO week_state VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(league_key,week)
        DO UPDATE SET week_start=excluded.week_start,week_end=excluded.week_end,
        state=excluded.state,source_run=excluded.source_run,fetched_at=excluded.fetched_at,
        raw_path=excluded.raw_path""",(lk,w,start,end,state,rid,stamp,path))
    for table,records in [('matchup_schedule',pairs),('team_weekly',rows)]:
        db.execute(f'DELETE FROM {table} WHERE league_key=? AND week=?',(lk,w))
        if records:
            db.executemany(f'INSERT INTO {table} VALUES ('+','.join('?'*len(records[0]))+')',records)

def sync(db,get,selected,force,ahead,root):
    rid=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]
    print('Sync run',rid)
    def load(code,w=None,anchor=None):
        lk=LEAGUES[code][0]
        endpoint=f'league/{lk}/scoreboard'+('' if w is None else f';week={w}')
        raw=''
        try:
            payload=get(endpoint)
            stamp=utc()
            raw=f'raw/{rid}/{code}/'+('current' if w is None else f'w{w:02}')+'.json'
            path=root/raw
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
            parsed=parse(payload,code,w)
            with db:
                result=save_week(db,code,parsed,rid,stamp,raw,anchor) or parsed[4]
                db.execute('INSERT INTO sync_log VALUES (?,?,?,?,?,?,?)',
                           (rid,stamp,lk,parsed[1],result,endpoint,raw))
            print(code,'W'+str(parsed[1]),result,len(parsed[-1]),'final rows')
            return parsed[0]
        except Exception as e:
            msg=type(e).__name__+' '+str(e)[:170]
            with db:
                db.execute('INSERT OR REPLACE INTO sync_log VALUES (?,?,?,?,?,?,?)',
                           (rid,utc(),lk,w or 0,'error',msg,raw))
            print('Skipped write',code,w or 'current',msg)
            if isinstance(e,PermissionError): raise
            return None
    for code in selected:
        lk,_,n=LEAGUES[code]
        anchor=load(code)
        if not anchor: continue
        now=int(anchor['current_week'])
        last=min(int(anchor['end_week']),now+ahead)
        # Fetch next week first. Retry any gaps in prior weeks on the next sync.
        for w in [*range(now+1,last+1),*range(int(anchor['start_week']),now)]:
            if w<now and w not in force:
                complete=db.execute("""SELECT COUNT(*) FROM v_team_stats
                      WHERE league_key=? AND week=?""",(lk,w)).fetchone()[0]
                if complete==n: continue
            load(code,w,anchor)
    return rid
