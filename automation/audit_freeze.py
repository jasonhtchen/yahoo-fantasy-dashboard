"""Release gates. Hard failures stop delivery, warnings remain queryable."""
import time
import sys
import json
from pathlib import Path
import descriptive

def peak_mib():
    try:
        if sys.platform=='win32':
            import ctypes as ct
            fields=(ct.c_ulong*2)()
            class Counters(ct.Structure):
                _fields_=[('size',ct.c_ulong),('faults',ct.c_ulong),('peak',ct.c_size_t),('rest',ct.c_size_t*7)]
            p=Counters()
            p.size=ct.sizeof(p)
            if ct.windll.psapi.GetProcessMemoryInfo(ct.c_void_p(-1),ct.byref(p),p.size):
                return round(p.peak/1048576,2)
        else:
            import resource
            return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/(1048576 if sys.platform=='darwin' else 1024),2)
    except (ImportError,AttributeError,OSError):
        pass
    return None

def check(db,rid):
    notes=[]
    def record(item,value,warn=False):
        notes.append((rid,item,'WARN' if warn else 'PASS',str(value)))
        print('[quality]',*notes[-1][1:])
    def rows(sql):
        return db.execute(sql,(rid,)).fetchall()
    teams=set(rows('SELECT league_key,team_key FROM team_daily_snapshot WHERE run_id=?'))
    for table in ['roster_snapshot','player_daily','rostered_player_stats']:
        counts=rows(f'SELECT league_key,team_key,count(*) FROM {table} WHERE run_id=? GROUP BY 1,2')
        if {(l,k) for l,k,n in counts}!=teams:
            raise ValueError('Missing team in '+table)
        record(table,len(counts))
    if rows("""SELECT r.league_key,r.player_key FROM rostered_player_stats r
        LEFT JOIN player_features f USING(run_id,league_key,player_key,window)
        WHERE r.run_id=? AND f.player_key IS NULL LIMIT 1"""):
        raise ValueError('Missing owned player in features')
    for window,n,valid in rows('SELECT window,count(*),count(pts) FROM player_features WHERE run_id=? GROUP BY window'):
        record('points_'+window,f'{valid}/{n}',valid<n)
    state,matched,pool=rows('SELECT state,matched,pool FROM feature_status WHERE run_id=?')[0]
    record('source',f'{state} {matched}/{pool}',state not in ('live','cache') or matched!=pool)
    scans=rows('SELECT league_key,kind,result,records FROM trade_scan_status WHERE run_id=?')
    if {(l,k) for l,k,s,n in scans}!={(l,k) for l,t in teams for k in ('pending','recent')}:
        raise ValueError('Missing transaction scan')
    for l,k,s,n in scans:
        record(l+'_'+k,n if s=='ok' else 'unknown',s!='ok')
    conflict=rows("""SELECT count(*) FROM rostered_player_stats r JOIN fa_stats f
        USING(run_id,league_key,player_key,window) WHERE r.run_id=? AND r.window='7d'""")[0][0]
    record('fa_ownership_conflicts_7d',conflict,conflict>0)
    previous=db.execute("SELECT max(run_id) FROM run_metrics WHERE run_id<?",(rid,)).fetchone()[0] if db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='run_metrics'").fetchone() else None
    db.execute("""CREATE TABLE IF NOT EXISTS ownership_changes(run_id TEXT,previous_run TEXT,
        league_key TEXT,player_key TEXT,player_name TEXT,from_team TEXT,to_team TEXT)""")
    db.execute("DELETE FROM ownership_changes WHERE run_id=?",(rid,))
    if previous:
        def ownership(run):
            return {(lk,p):(t,name) for lk,p,t,name in db.execute(
                'SELECT league_key,player_key,team_key,player_name FROM roster_snapshot WHERE run_id=?',(run,))}
        old,new=ownership(previous),ownership(rid)
        changes=[]
        for key in old.keys()|new.keys():
            a,an=old.get(key,(None,None))
            b,bn=new.get(key,(None,None))
            if a!=b:
                changes.append((rid,previous,*key,bn or an,a,b))
        db.executemany("INSERT INTO ownership_changes VALUES(?,?,?,?,?,?,?)",changes)
        record("ownership_changes",len(changes))
    else:
        record("ownership_changes","first snapshot")
    pairs,open_pairs=descriptive.build(db,rid)
    record('pairs',dict(pairs))
    record('unresolved_live',open_pairs,open_pairs>0)
    db.execute('CREATE TABLE IF NOT EXISTS quality_report(run_id TEXT,item TEXT,status TEXT,detail TEXT,PRIMARY KEY(run_id,item))')
    db.execute('DELETE FROM quality_report WHERE run_id=?',(rid,))
    db.executemany('INSERT INTO quality_report VALUES (?,?,?,?)',notes)
    return sum(n[2]=='WARN' for n in notes)

def finish(db,rid,get,start):
    client=getattr(get,'__self__',None)
    with db:
        db.execute('BEGIN IMMEDIATE')
        warnings=check(db,rid)
        db.execute("""CREATE TABLE IF NOT EXISTS run_metrics(run_id TEXT PRIMARY KEY,
                   version TEXT,pre_publish_sec REAL,yahoo_attempts INTEGER,retries INTEGER,
                   cache_hits INTEGER,peak_mib REAL,warnings INTEGER)""")
        db.execute('INSERT OR REPLACE INTO run_metrics VALUES(?,?,?,?,?,?,?,?)',
            (rid,'0.6-freeze',round(time.monotonic()-start,2),getattr(client,'calls',None),
             getattr(client,'retries',None),getattr(client,'hits',None),peak_mib(),warnings))
    return warnings
