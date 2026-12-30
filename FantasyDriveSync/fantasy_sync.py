"""Python 3.9+ | Windows setup or --once source.sqlite3 destination_directory"""
import sys, os, json, sqlite3, shutil, subprocess, tempfile, time, logging
from pathlib import Path
from contextlib import closing
from datetime import datetime

TASK = 'YahooFantasySnapshotSync'
HOME = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / TASK
CFG = HOME / 'paths.json'
NAME = 'fantasy_latest.sqlite3'

def read_db(p):
    return closing(sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True,timeout=5))

def inspect_db(p):
    with read_db(p) as db:
        if db.execute('pragma quick_check').fetchall()!=[('ok',)]:
            raise ValueError('SQLite integrity check failed')
        run,stamp = db.execute('select run_id,processed_at from pipeline_runs order by processed_at desc limit 1').fetchone()
        teams=dict(db.execute('select league,num_teams from leagues'))
        actual=dict(db.execute('select league,count(distinct team_key) from team_daily_snapshot where run_id=? group by league',(run,)))
        roles=set(db.execute('select distinct league,team_role from roster_snapshot where run_id=?',(run,)))
        if set(teams)!={'flk','orca','nccu'} or teams!=actual or not all((l,r) in roles for l in teams for r in ('my','opponent')):
            raise ValueError('Incomplete team counts or matchup rosters across the three leagues')
        return datetime.fromisoformat(stamp.replace('Z','+00:00')),run

def publish(source,folder):
    src=Path(source).resolve(strict=True)
    out=Path(folder).resolve(strict=True)/NAME
    if src==out.resolve() or (out.exists() and src.samefile(out)):
        raise ValueError('Choose separate locations for the local database and the synced copy')
    with tempfile.TemporaryDirectory() as td:
        snap=Path(td)/NAME
        deadline=time.monotonic()+60
        def guard(*args):
            if time.monotonic()>deadline:
                raise TimeoutError('Database busy')
        with read_db(src) as db, closing(sqlite3.connect(snap)) as copy:
            db.backup(copy,pages=256,progress=guard)
            copy.execute('pragma journal_mode=delete')
        stamp,run=inspect_db(snap)
        if out.exists():
            last,prior=inspect_db(out)
            if last>stamp:
                raise ValueError('The source is older than the synced copy. Keeping the newer copy')
            if (last,prior)==(stamp,run):
                return 'Already synced run '+run
        with tempfile.NamedTemporaryFile(dir=out.parent,suffix='.partial',delete=False) as f:
            part=Path(f.name)
        try:
            shutil.copyfile(snap,part)
            if part.read_bytes()!=snap.read_bytes():
                raise IOError('Could not verify the written copy')
            os.replace(part,out)
        finally:
            part.unlink(missing_ok=True)
        return 'Copied to the sync folder at '+stamp.isoformat()

def setup():
    import tkinter as tk
    from tkinter import filedialog as fd, messagebox as box
    root=tk.Tk()
    root.withdraw()
    src=fd.askopenfilename(title='Select the local fantasy_latest.sqlite3 updated by the scheduled pipeline',filetypes=[('SQLite','*.sqlite3'),('All','*.*')])
    if not src: return
    folder=fd.askdirectory(title='Select My Drive or a private folder inside it',mustexist=True)
    if not folder: return
    dest=Path(folder)/'Yahoo Fantasy Sync'
    if not box.askokcancel(TASK,f'Source: {src}\nDestination: {dest / NAME}\nConfirm that the destination is private. This will update the copy and create or update the Windows task to check every 15 minutes while you are signed in.'):
        return
    dest.mkdir(exist_ok=True)
    msg=publish(src,dest)
    script=HOME/'fantasy_sync.py'
    if Path(__file__).resolve()!=script:
        shutil.copyfile(__file__,script)
    CFG.write_text(json.dumps([src,str(dest)]),encoding='utf8')
    exe=Path(sys.executable).with_name('pythonw.exe')
    if not exe.exists(): exe=Path(sys.executable)
    command=f'"{exe}" "{script}" --run'
    subprocess.run(['schtasks.exe','/Create','/TN',TASK,'/SC','MINUTE','/MO','15','/TR',command,'/IT','/F'],check=True)
    box.showinfo(TASK,msg+'\nScheduled task created. Verify the sync in Google Drive on the web.')

if __name__=='__main__':
    HOME.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(filename=str(HOME/'sync.log'),level=logging.INFO,format='%(asctime)s %(message)s',encoding='utf8')
    try:
        if len(sys.argv)==1:
            setup()
        else:
            if sys.argv[1:] == ['--run']:
                paths=json.loads(CFG.read_text(encoding='utf8'))
            elif len(sys.argv)==4 and sys.argv[1]=='--once':
                paths=sys.argv[2:]
            else:
                raise ValueError(__doc__)
            msg=publish(*paths)
            logging.info(msg)
            if sys.stdout: print(msg)
    except Exception as err:
        logging.exception('Sync error')
        if len(sys.argv)==1:
            from tkinter import messagebox
            messagebox.showerror(TASK,f'Setup failed. {err}\nSee {HOME / "sync.log"}')
        raise
