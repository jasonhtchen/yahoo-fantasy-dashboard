"""Run from any working directory. Only the project-local warehouse is used."""
from pathlib import Path
import os,sys,sqlite3,json,traceback,contextlib,tempfile
from datetime import datetime
import pandas as pd
import audit_freeze,time
import auth,history,collect,process,player_history,trades

PROJECT=Path(__file__).resolve().parent.parent
TABLES={'team_stats':'team_daily_snapshot','roster_snapshot':'roster_snapshot',
        'player_daily':'player_daily','fa_stats':'fa_stats','fa_comparison':'fa_comparison',
        'rostered_player_stats':'rostered_player_stats'}
DEST=Path('data/delivery/fantasy_latest.sqlite3')

def load_daily(db,folder,weekly):
    m=json.loads((folder/'processing_manifest.json').read_text(encoding='utf-8-sig'))
    rid=m['run_id']
    if set(m['datasets'])!=(set(TABLES)|set(player_history.TABLES)) or folder.name!=rid: raise ValueError('Manifest mismatch')
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute("""CREATE TABLE IF NOT EXISTS pipeline_runs(
            run_id TEXT PRIMARY KEY, analysis_date TEXT, player_game_date TEXT,
            processed_at TEXT, history_run TEXT, activity_json TEXT, context_json TEXT)""")
        db.execute('INSERT OR REPLACE INTO pipeline_runs VALUES(?,?,?,?,?,?,?)',
                   (rid,m['analysis_date'],m['player_game_date'],m['processed_at'],weekly,
                    json.dumps(m['nonzero_lines']),json.dumps(m['league_context'])))
        for key,table in TABLES.items():
            f=pd.read_csv(folder/(key+'.csv'),encoding='utf-8-sig',keep_default_na=False,na_values=[''])
            spec=m['datasets'][key]
            day=m['player_game_date' if key=='player_daily' else 'analysis_date']
            if (f.shape!=(spec['rows'],spec['columns']) or set(f.run_id)!={rid}
                or set(f.league)!=set(history.LEAGUES) or set(f.analysis_date)!={day}):
                raise ValueError('Mixed or incomplete batch '+key)
            for name,g in f.groupby('league'):
                lk,team,size=history.LEAGUES[name]
                if set(g.league_key)!={lk}: raise ValueError('League mismatch')
                if key=='team_stats':
                    row=db.execute('SELECT current_week,yahoo_date FROM leagues WHERE league_key=?',(lk,)).fetchone()
                    if not row or set(g.week)!={row[0]} or row[1]!=day or len(g)!=size:
                        raise ValueError('History vs daily mismatch')
                    if set(g.loc[g.team_key==team,'opponent_key'])!={m['league_context'][name]['opponent_key']}:
                        raise ValueError('Scoreboard opponent mismatch')
                if key in ('roster_snapshot','player_daily','rostered_player_stats'):
                    expected={'my':team,'opponent':m['league_context'][name]['opponent_key']}
                    members = {r[0] for r in db.execute("SELECT team_key FROM teams WHERE league_key=?",(lk,))}
                    pairs = set(expected.items()) | {("other",k) for k in members-set(expected.values())}
                    if len(members)!=size or set(zip(g.team_role,g.team_key))!=pairs:
                        raise ValueError('Roster mismatch '+name)
                    if key=='rostered_player_stats':
                        if (set(g.roster_date)!={m['rolling_roster_dates'][name]} or
                            set(g.window)!={'7d','14d'} or not g.groupby(['team_key','player_key']).window.nunique().eq(2).all()):
                            raise ValueError('Incomplete rolling roster '+name)
                if key=='fa_stats' and set(g.window)!={'7d','14d'}: raise ValueError('Missing FA window')
            keys=['run_id','league_key','team_key' if key=='team_stats' else 'player_key']
            if key in ('fa_stats','rostered_player_stats'):keys.append('window')
            if f[keys].isna().any().any() or f.duplicated(keys).any():raise ValueError('Bad keys '+key)
            cols=[]
            for c in f:
                if not c.isidentifier(): raise ValueError('Bad column name')
                sqltype='TEXT' if c in ('run_id','league','league_key','team_key','player_key','nba_team',
                    'team_name','opponent_name','opponent_key','player_name','injury_status','injury_note',
                    'team_role','roster_date','stats_as_of','window','window_match','analysis_date','snapshot_date','selected_position',
                    'eligible_positions','week_start','week_end') else 'REAL'
                cols.append('"'+c+'" '+sqltype)
            db.execute(f'CREATE TABLE IF NOT EXISTS {table} ('+','.join(cols)+', PRIMARY KEY('+','.join(keys)+'))')
            known={row[1] for row in db.execute(f'PRAGMA table_info({table})')}
            for col,definition in zip(f,cols):
                if col not in known:
                    if col not in ('team_role','team_name'):
                        raise ValueError('Unexpected schema for '+table)
                    db.execute(f'ALTER TABLE {table} ADD COLUMN '+definition)
                    if col=='team_role':
                        db.execute(f"UPDATE {table} SET team_role='my' WHERE team_role IS NULL")
            db.execute(f'DELETE FROM {table} WHERE run_id=?',(rid,))
            quoted=','.join('"'+c+'"' for c in f)
            db.executemany(f'INSERT INTO {table} ({quoted}) VALUES ('+','.join('?'*len(f.columns))+')',
                           f.astype(object).where(pd.notna(f),None).itertuples(index=False,name=None))
            db.execute(f'CREATE VIEW IF NOT EXISTS latest_{table} AS SELECT * FROM {table} WHERE run_id=(SELECT MAX(run_id) FROM pipeline_runs)')
        player_history.load_history(db,folder,m)
    return rid

def publish(db,rid,dest=DEST):
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        tmp=Path(folder)/'publish.sqlite3'
        with contextlib.closing(sqlite3.connect(tmp)) as snap:
            db.backup(snap)
            snap.execute('PRAGMA journal_mode=DELETE')
            with snap:
                for table in [*TABLES.values(),*player_history.TABLES,'pipeline_runs']:
                    snap.execute(f'DELETE FROM {table} WHERE run_id<>?',(rid,))
                    if table!='nba_game_log' and not snap.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]:
                        raise ValueError('Empty snapshot '+table)
                for name in (*trades.TABLES,'quality_report','run_metrics','ownership_changes'):
                    snap.execute(f'DELETE FROM {name} WHERE run_id<>?',(rid,))
                snap.execute("DELETE FROM sync_log WHERE run_id<>(SELECT history_run FROM pipeline_runs WHERE run_id=?) OR result<>'deferred'",(rid,))
            snap.execute('VACUUM')
            if snap.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or snap.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('SQLite snapshot validation failed')
        os.replace(tmp,dest)
    state=db.execute('SELECT state,matched,pool,last_game FROM feature_status WHERE run_id=?',(rid,)).fetchone()
    print('NBA_HISTORY',*state)
    print('SUCCESS',rid,dest.resolve())

def pipeline(get):
    start=time.monotonic()
    raw=collect.collect(get)
    folder=process.process(raw)
    # Back up the previous warehouse once before the first v0.3 write.
    backup=history.DB.with_name("fantasy_before_freeze06.sqlite3")
    if not backup.exists():
        tmp=backup.with_suffix(".tmp")
        with contextlib.closing(sqlite3.connect(history.DB)) as src, contextlib.closing(sqlite3.connect(tmp)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
                raise ValueError("Backup integrity check failed")
        os.replace(tmp,backup)
    with contextlib.closing(history.connect(history.DB)) as db:
        weekly=history.sync(db,get,list(history.LEAGUES),set(),1,history.ROOT)
        if db.execute("SELECT COUNT(*) FROM sync_log WHERE run_id=? AND result='error'",(weekly,)).fetchone()[0]:
            raise RuntimeError('Weekly sync failed. See sync_log. Previous delivery kept.')
        rid=load_daily(db,folder,weekly)
        trades.sync(db,get,rid)
        warnings=audit_freeze.finish(db,rid,get,start)
        publish(db,rid)
        print('TOTAL_SECONDS',round(time.monotonic()-start,2),'DB_BYTES',DEST.stat().st_size,
              'PEAK_MIB',audit_freeze.peak_mib(),'WARNINGS',warnings)
        return db.execute("SELECT state, matched, pool, last_game FROM feature_status WHERE run_id=?", (rid,)).fetchone()

@contextlib.contextmanager
def lock():
    path=auth.CONFIG.parent/'pipeline.lock'
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+b') as f:
        if os.name=='nt':
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield

def main():
    os.chdir(PROJECT)
    if not ('--setup' in sys.argv or '--check-auth' in sys.argv) and not history.DB.is_file():
        print('Place automation inside the project with existing data/warehouse/fantasy.sqlite3')
        return 1
    logs=Path('data/automation_logs')
    logs.mkdir(parents=True,exist_ok=True)
    log=logs/(datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.log')
    print('Log:',log.resolve())
    try:
        with lock():
            if '--setup' in sys.argv:
                auth.setup()
                return 0
            if not auth.CONFIG.exists():
                print('Run setup.bat first.')
                return 1
            if '--check-auth' in sys.argv:
                client=auth.Yahoo()
                print("OAUTH OK")
                for code,(lk,own,size) in history.LEAGUES.items():
                    data=client.get(f'league/{lk}/scoreboard')
                    meta=data['fantasy_content']['league'][0]
                    if meta['league_key']!=lk or int(meta['num_teams'])!=size:
                        raise ValueError('League mismatch '+code)
                    print(code.upper(), 'OK',meta['current_date'])
                print("AUTH CHECK PASSED")
                return 0
            with log.open('w',encoding='utf-8') as out, contextlib.redirect_stdout(out):
                state, matched, pool, last = pipeline(auth.Yahoo().get)
        print(f'Player history: {state}, covered {matched}/{pool}, NBA last game {last}')
        if state not in ('live','cache'): print('WARNING: NBA feed unavailable. Check Yahoo daily coverage and last5 GP in player_features.')
        with contextlib.closing(sqlite3.connect(DEST.resolve().as_uri()+'?mode=ro',uri=True)) as outdb:
            print("QUALITY WARNINGS:",outdb.execute("SELECT warnings FROM run_metrics").fetchone()[0])
        print('SUCCESS:',DEST.resolve())
        return 0
    except Exception as e:
        msg=type(e).__name__+' '+(str(e)[:180] if isinstance(e,(RuntimeError,PermissionError,ValueError,sqlite3.Error)) else '')
        with log.open('a',encoding='utf-8') as out:
            traceback.print_tb(e.__traceback__,file=out)
            print('FAILED',msg,file=out)
        print('FAILED',msg,'See log. Do not treat an older delivery as new.')
        return 1

if __name__=='__main__':
    sys.exit(main())
