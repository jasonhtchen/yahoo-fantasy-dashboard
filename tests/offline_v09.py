"""Offline full-roster pipeline rehearsal. Everything is generated inside a temporary directory."""
from pathlib import Path
import os,sys,sqlite3,re,contextlib,tempfile,io
from unittest.mock import patch
import json
work=tempfile.TemporaryDirectory()
private=Path(work.name)/"YahooFantasyLocal"
private.mkdir()
os.environ["LOCALAPPDATA"]=work.name
rows={}
for i,(k,n) in enumerate(zip(("flk","nccu","orca"),(10,12,14))):
    key="478.l."+str(900001+i)
    rows[k]=dict(league_key=key,team_key=key+".t.2",team_count=n)
(private/"leagues.json").write_text(json.dumps(rows))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"automation"))
import run_pipeline as rp,history,player_history,descriptive,league_rosters,trades
DAY='2026-12-29'
def seq(items):
    return dict({str(i):v for i,v in enumerate(items)},count=len(items))
def stats(zero=False):
    d={c:'0' if zero else '1' for c in history.CATS}
    d.update({'9004003':'0/0' if zero else '1/1','9007006':'0/0' if zero else '1/1'})
    return [dict(stat=dict(stat_id=k,value=v)) for k,v in d.items()]
def player(i,kind,day):
    data=dict(player_key=f'478.p.{i}',name={'full':f'Name {i}'},editorial_team_abbr='AAA')
    return dict(player=[[data],dict(selected_position=[dict(date=day,position='PG')]),
                dict(player_stats={'0':dict(coverage_type=kind,date=day),'stats':stats(day==DAY and kind=='date')})])
def fake(ep):
    model={'yahoo:uri':'/fantasy/v2/'+ep}
    key=ep.split('/')[1]
    lk=key.split('.t.')[0]
    conf=next(c for c in history.LEAGUES.values() if c[0]==lk)
    meta=dict(league_key=lk,current_week=10,current_date=DAY,num_teams=conf[2],
              edit_key='2026-12-30' if conf[2]==14 else DAY)
    if ep.endswith('/scoreboard'):
        a=[]
        for i in range(1,conf[2]+1,2):
            teams=[]
            for j in [i,i+1]:
                t=lk+'.t.'+str(j)
                teams.append(dict(team=[[dict(team_key=t,name='Club '+str(j))],
                       dict(team_stats=dict(stats=stats()),team_remaining_games=dict(total=dict(
                         remaining_games=1,completed_games=1,live_games=0)))]))
            a.append(dict(matchup={'0':dict(teams=seq(teams)),'week':10,'week_start':'2026-12-28','week_end':'2027-01-03'}))
        model['league']=[meta,dict(scoreboard={'0':dict(matchups=seq(a))})]
    elif '/transactions;' in ep:
        model['league']=[meta,dict(transactions={'count':0})]
    elif ep.startswith('team/'):
        day=ep.split(';date=')[1][:10]
        kind=ep.split('type=')[1].split(';')[0]
        roster={'0':dict(players=seq([player(int(key.split('.')[-1]),kind,day)])),'date':day}
        model['team']=[[dict(team_key=key)],dict(roster=roster)]
    else:
        start,n=map(int,re.search(r'start=(\d+);count=(\d+)',ep).groups())
        kind=ep.split('type=')[-1]
        model['league']=[meta,dict(players=seq([player(100+i,kind,DAY) for i in range(start,start+n)]))]
    return {'fantasy_content':model}
def seed(db,*args):
    with db:
        for code,(lk,owner,n) in history.LEAGUES.items():
            db.execute('INSERT OR IGNORE INTO leagues VALUES (?,?,?,?,?,?,?,?,?,?,?)',(lk,code,'2026',code,owner,n,1,10,22,DAY,''))
            for i in range(1,n+1):
                k=lk+'.t.'+str(i)
                db.execute('INSERT OR IGNORE INTO teams VALUES (?,?,?,?,?)',(k,lk,'Club',int(k==owner),''))
    return 'sample'
def run():
    with contextlib.closing(history.connect(history.DB)) as db:
        seed(db)
    with patch.object(history,'sync',seed),patch.object(player_history,'collect_sources',return_value=dict(state='unavailable',reason='test')):
        rp.pipeline(fake)
        rp.pipeline(fake)
        before=rp.DEST.read_bytes()
        def broken(ep):
            if ep.startswith('team/'+history.LEAGUES['flk'][0]+'.t.10/'):
                raise TimeoutError('mock')
            return fake(ep)
        try: rp.pipeline(broken)
        except TimeoutError: pass
        else: raise AssertionError('Accepted missing roster')
        assert before==rp.DEST.read_bytes()
    with contextlib.closing(sqlite3.connect(rp.DEST)) as db:
        for table,n in [('roster_snapshot',36),('player_daily',36),('rostered_player_stats',72),
                        ('trade_scan_status',6),('all_play_matchups',202),('team_category_rank',324)]:
            assert db.execute('select count(*) from '+table).fetchone()[0]==n,table
        assert db.execute("select distinct roster_date from rostered_player_stats where league='orca'").fetchall()==[('2026-12-30',)]
        assert db.execute("select distinct analysis_date from player_daily").fetchall()==[('2026-12-28',)]
        assert db.execute("select sum(ties) from all_play_summary").fetchone()[0]==404
    lk,me,_=history.LEAGUES['flk']
    other=lk+'.t.9'
    tx=dict(transaction_key=lk+'.tr.1',type='pending_trade',status='proposed',
            trader_team_key=me,tradee_team_key=other)
    moves=seq([dict(player=[[dict(player_key='478.p.1',name={'full':'Example'})],
            dict(transaction_data=dict(type='trade',source_team_key=me,destination_team_key=other))])])
    data=dict(fantasy_content=dict(league=[dict(league_key=lk),dict(transactions=seq([
        dict(transaction=[tx,dict(players=moves)])]))]))
    headers,players=trades.parse(data,lk,me,True)
    assert len(headers)==len(players)==1 and players[0][-2:]==(me,other)
    assert descriptive.edge({'to':1},{'to':2},'to')==1
    assert descriptive.edge({'ft_pct':None},{'ft_pct':1},'ft_pct') is None
    assert descriptive.values([dict.fromkeys(descriptive.CATS,1)|dict(fgm=i,fga=n,ftm=0,fta=0) for i,n in [(1,1),(0,9)]])['fg_pct']==descriptive.Fraction(1,10)
if __name__=='__main__':
    if not __debug__: raise RuntimeError('Run without -O')
    cwd=os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            os.chdir(tmp)
            with contextlib.redirect_stdout(io.StringIO()):run()
        finally:os.chdir(cwd)
    print('PASS offline: 36 teams, dates, 202 pairs, 6 scans, failure preservation')
