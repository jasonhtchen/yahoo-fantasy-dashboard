"""Offline smoke test. No credentials, network or project data are used."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'automation'))
import player_history as ph

def example(year):
    headers = ['PLAYER_ID','PLAYER_NAME','GAME_ID','TEAM_ABBREVIATION','GAME_DATE','WL',*ph.FIELDS]
    lines = [[1,'Test Player',f'002260000{i}','XYZ',d,'W','20:30',i+1,10,1,2,1,2*i+4,5,3,1,0,2]
             for i,d in enumerate(['2026-11-24','2026-11-25','2026-12-24','2026-12-25'])]
    return {'resultSets':[{'headers':headers,'rowSet':lines}]}

def offline(year):
    raise TimeoutError

def check():
    m=dict(analysis_date='2026-12-25',run_id='offline')
    folder=Path.cwd()
    assert ph.collect_history(folder,m,offline)['state']=='unavailable'
    m['nba_history']=ph.collect_history(folder,m,example)
    assert m['nba_history']['state']=='live'
    my=ph.pd.DataFrame([dict(league='test',league_key='1',player_key='1',player_name='Test Player',nba_team='XYZ',team_role='my')])
    fa=my.assign(player_key='2',player_name='Unknown')
    data=ph.process_history(folder,m,fa,my)
    f=data['player_features']
    r=f[(f.window=='30d') & (f.team_role=='my')].iloc[0]
    assert r.gp==2 and r['min']==20.5 and r.fg_pct==.25 and abs(r.pts_std-2**.5)<.00001
    assert len(data['nba_game_log'])==3
    assert f.loc[f.team_role=='fa','gp'].isna().all()
    assert ph.collect_history(folder,m,offline)['state']=='cache'
    assert ph.collect_history(folder,dict(m,analysis_date='2027-01-03'),offline)['state']=='unavailable'

if __name__=='__main__':
    cwd=Path.cwd()
    with TemporaryDirectory() as tmp:
        try:
            os.chdir(tmp)
            check()
        finally:
            os.chdir(cwd)
    print('PASS')
