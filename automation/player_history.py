"""v0.3.7. Additional player history for both notebook and scheduled runs. No Yahoo session here."""
import gzip
import json
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from tempfile import NamedTemporaryFile
import pandas as pd

FIELDS = dict(MIN='min', FGM='fgm', FGA='fga', FTM='ftm', FTA='fta', FG3M='three_pm',
              PTS='pts', REB='reb', AST='ast', STL='stl', BLK='blk', TOV='to')
NUM = list(FIELDS.values())
IDENTITY = ['game_id','game_date','nba_id','nba_name','game_team']
COLUMNS = IDENTITY + NUM
WINDOWS = ['7d','14d','30d','season','last5']
TABLES = ['player_features','nba_game_log','feature_status','waiver_watch']

def minutes(v):
    if ':' in str(v):
        m,s = str(v).split(':')
        return float(m)+float(s)/60
    return float(v)

def normalize(payload, year):
    sets = payload.get('resultSets') or [payload.get('resultSet')]
    required = set(FIELDS) | {'PLAYER_ID','PLAYER_NAME','GAME_ID','TEAM_ABBREVIATION','GAME_DATE'}
    tab = next((z for z in sets if z and required.issubset(z['headers'])),None)
    if not tab:
        raise ValueError('NBA response has no player game log')
    rows = []
    for values in tab['rowSet']:
        x = dict(zip(tab['headers'], values))
        if x.get('MIN') in ('',None,'DNP') or x.get('WL','W') not in ('W','L'):
            continue
        g = str(x['GAME_ID']).zfill(10)
        if not g.startswith('002'+str(year)[-2:]):
            continue
        dt = date.fromisoformat(str(x['GAME_DATE'])[:10])
        if dt < date(year,7,1) or dt >= date(year+1,7,1):
            raise ValueError('season mismatch')
        vals = [minutes(x['MIN'])]+[int(x[k]) for k in list(FIELDS)[1:]]
        m,f,a,u,t,h,p = vals[:7]
        if not (0 <= m < 100 and min(vals)>=0 and h<=f<=a and u<=t and p==2*f+h+u):
            raise ValueError('invalid shooting line')
        if m==0 and not any(vals):
            continue
        rows.append([g,dt.isoformat(),str(x['PLAYER_ID']),x['PLAYER_NAME'],x['TEAM_ABBREVIATION']]+vals)
    frame=pd.DataFrame(rows,columns=COLUMNS)
    if not rows or frame.duplicated(['nba_id','game_id']).any():
        raise ValueError('missing or duplicate NBA lines')
    return frame

def _get_log(year,timeout):
    query=urlencode(dict(Counter=0,DateFrom='',DateTo='',Direction='ASC',LeagueID='00',
        PlayerOrTeam='P',Season=f'{year}-{(year+1)%100:02}',SeasonType='Regular Season',Sorter='DATE'))
    req=Request('https://stats.nba.com/stats/leaguegamelog?'+query,headers={
        'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36',
        'Accept':'application/json','Referer':'https://www.nba.com/','Origin':'https://www.nba.com'})
    with urlopen(req,timeout=timeout) as response:
        return json.load(response)

def request_log(year):
    import time
    from urllib.error import HTTPError, URLError
    for timeout in [20,40]:
        then=time.monotonic()
        try:
            return _get_log(year,timeout)
        except (TimeoutError,URLError,ConnectionError) as exc:
            code=getattr(exc,'code',None)
            print('[NBA request]',type(exc).__name__,code,'timeout',timeout,'elapsed',round(time.monotonic()-then,1))
            if timeout==40 or (isinstance(exc,HTTPError) and code not in (500,502,503,504)):
                raise
            time.sleep(1)

def save_bytes(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data)
    Path(f.name).replace(path)

def collect_history(folder, manifest, fetch=request_log):
    # A full regular-season request is shared across leagues. Exclude the open Yahoo day.
    asof=date.fromisoformat(manifest['analysis_date'])
    year=asof.year-int(asof.month<7)
    cache=Path('data/nba_cache')/f'{year}.json.gz'
    cutoff=asof-timedelta(days=1)
    info=dict(run_id=manifest['run_id'],season=str(year),cutoff=str(cutoff),source='NBA LeagueGameLog',
              state='unavailable',fetched_utc=None,last_game=None,reason=None)
    try:
        try:
            log=normalize(fetch(year),year)
            stamp=datetime.now(timezone.utc).isoformat()
            source='live'
            if cache.exists():
                try:
                    old=json.loads(gzip.decompress(cache.read_bytes()))
                    previous=max(z[1] for z in old['rows'])
                except (OSError, ValueError, KeyError, IndexError, TypeError, EOFError):
                    previous=''
                if previous>log.game_date.max():
                    raise ValueError('source regressed')
            save_bytes(cache,gzip.compress(json.dumps(dict(rows=log.values.tolist(),stamp=stamp)).encode()))
        except Exception as e:
            info['reason']=type(e).__name__
            if not cache.exists():
                raise
            old=json.loads(gzip.decompress(cache.read_bytes()))
            log=pd.DataFrame(old['rows'],columns=COLUMNS)
            stamp=old['stamp']
            source='cache'
        log=log[log.game_date<=str(cutoff)]
        if log.empty:
            raise ValueError('no prior games')
        last=log.game_date.max()
        if (cutoff-date.fromisoformat(last)).days>3:
            raise ValueError('stale NBA data')
        save_bytes(folder/'nba_games.json.gz',gzip.compress(json.dumps(
            dict(run_id=manifest['run_id'],rows=log.values.tolist())).encode()))
        info.update(state=source,fetched_utc=stamp,last_game=last)
    except Exception as e:
        info['reason']=str(e)[:80] if isinstance(e,ValueError) else type(e).__name__
    print('[NBA history]',info)
    return info

Y_WINDOWS={'30d':'average_lastmonth','season':'average_season'}
def yahoo_rows(payload,kind,keys,day=None):
    fc=payload['fantasy_content']
    if 'player' in fc:
        items=[fc['player']]
    else:
        ps=fc['players']
        items=[ps[str(i)]['player'] for i in range(int(ps['count']))]
    out={}
    for parts in items:
        key=next(d['player_key'] for d in parts[0] if isinstance(d,dict) and 'player_key' in d)
        st=next(d['player_stats'] for d in parts[1:] if isinstance(d,dict) and 'player_stats' in d)
        if key not in keys or key in out or st['0']['coverage_type']!=kind:
            raise ValueError('wrong Yahoo player or coverage_type')
        if day and st['0'].get('date')!=day:raise ValueError('wrong Yahoo day')
        raw={str(d['stat']['stat_id']):d['stat'].get('value') for d in st['stats']}
        def number(v):
            return None if v in [None,'-','--',''] else float(v)
        row={k:number(raw.get(str(i))) for i,k in zip([5,8,10,12,15,16,17,18,19],
            ['fg_pct','ft_pct','three_pm','pts','reb','ast','stl','blk','to'])}
        for code,base,i in [('9004003','fg',3),('9007006','ft',6)]:
            pair=str(raw.get(code)).split('/')
            if len(pair)!=2:
                pair=[raw.get(str(i+1)),raw.get(str(i))]
            row[base+'m'],row[base+'a']=map(number,pair)
            if None not in (row[base+'m'],row[base+'a']) and row[base+'m']>row[base+'a']:
                raise ValueError('invalid Yahoo attempts')
        row['gp']=number(raw.get('0'))
        # Yahoo daily MIN is a clock (37:36). Averages are decimal minutes (34.10).
        clock=raw.get('2')
        if isinstance(clock,str) and ':' in clock:
            clock=clock.strip()
            if not re.fullmatch(r'[0-9]{1,2}:[0-5][0-9]',clock):
                if day:
                    print('[Yahoo dates] invalid MIN',day,key)
                    continue
                raise ValueError('invalid Yahoo minutes')
            row['min']=minutes(clock)
        else:
            row['min']=number(clock)
        if day:
            if '0' not in raw or '2' not in raw or '12' not in raw:continue
            if row['gp'] in (None,0) and not any(row[k] for k in NUM):
                out[key]=None
                continue
            if any(row[k] is None or row[k]<0 for k in NUM):continue
            if row['gp'] not in (None,1) or row['min']>=100:continue
            if row['pts']!=2*row['fgm']+row['three_pm']+row['ftm']:continue
        if row['pts'] is not None:
            out[key]=row
    return out

# Yahoo game 478, 2026-27 NBA regular season. Use the day before analysis.
# Explicit boundaries avoid silently combining preseason and postseason games.
def season_dates(asof):
    import os
    start=os.getenv('FANTASY_SEASON_START','2026-10-20')
    end=os.getenv('FANTASY_SEASON_END','2027-04-11')
    start,end=map(date.fromisoformat,(start,end))
    if not start<asof<=end+timedelta(days=1) or (end-start).days>300:
        raise ValueError('Check FANTASY_SEASON_START and FANTASY_SEASON_END')
    return start,end

def collect_dates(folder,m,get,keys,averages):
    """Only completed Yahoo dates. Missing key/date never counts as a DNP."""
    import os,time
    first=date.fromisoformat(m['analysis_date'])
    opening,_=season_dates(first)
    horizon=(first-opening).days
    cache=Path('data/yahoo_daily')/keys[0].split('.')[0]
    cache.mkdir(parents=True,exist_ok=True)
    limit=int(os.getenv('FANTASY_DAILY_CALLS','180'))
    seconds=float(os.getenv('FANTASY_DAILY_SECONDS','135'))
    started=time.monotonic()
    calls=0
    dates={}
    gaps=0
    error=None
    # Read cached dates even when the network budget has been spent.
    # A new run fetches yesterday first, followed by gaps in 7/14/30 days and the season.
    for offset in range(1,horizon+1):
        day=str(first-timedelta(days=offset))
        path=cache/(day+'.json')
        found={}
        if path.exists():
            try:
                obj=json.loads(path.read_text(encoding='utf-8'))
                if obj['date']==day:found=obj['players']
            except (ValueError,OSError,KeyError,TypeError):pass
        pending=[k for k in keys if k not in found or offset==1]
        changed=False
        try:
            for i in range(0,len(pending),20):
                if error or calls>=limit or time.monotonic()-started>seconds:break
                batch=pending[i:i+20]
                if getattr(get,'__module__','')!='auth':time.sleep(.35)
                calls+=1
                response=get('players;player_keys='+','.join(batch)+'/stats;type=date;date='+day)
                try:
                    rows=yahoo_rows(response,'date',batch,day)
                except (ValueError,TypeError,KeyError,IndexError,StopIteration) as exc:
                    # Isolate malformed player lines without marking absent data as DNP.
                    rows={}
                    ps=response['fantasy_content']['players']
                    for j in range(int(ps['count'])):
                        try:
                            one={'fantasy_content':ps[str(j)]}
                            rows.update(yahoo_rows(one,'date',batch,day))
                        except (ValueError,TypeError,KeyError,IndexError,StopIteration):
                            continue
                    print('[Yahoo dates] partial response',day,type(exc).__name__)
                if len(rows)!=len(batch):
                    gaps+=len(batch)-len(rows)
                    print('[Yahoo dates] missing',day,len(batch)-len(rows),'of',len(batch))
                found.update(rows)
                changed=changed or bool(rows)
        except Exception as exc:
            error=type(exc).__name__
            print('[Yahoo dates] stopped',day,error)
        if found:
            if changed:save_bytes(path,json.dumps(dict(date=day,players=found)).encode())
            dates[day]={k:found[k] for k in keys if k in found}
    full=sum(len(rows)==len(keys) for rows in dates.values())
    print('[Yahoo daily coverage]',full,'/',horizon,'full days, start',opening)
    save_bytes(folder/'yahoo_daily.json.gz',gzip.compress(json.dumps(
        dict(run_id=m['run_id'],dates=dates,opening=str(opening))).encode()))
    print('[Yahoo dates]',calls,'requests,',len(dates),'calendar days')
    return dict(calls=calls,days=len(dates),full=full,target=horizon,gaps=gaps,error=error)

def apply_dates(folder,rid,asof,feat):
    raw=json.loads(gzip.decompress((folder/'yahoo_daily.json.gz').read_bytes()))
    if raw['run_id']!=rid:raise ValueError('Yahoo daily snapshot mismatch')
    dates=raw['dates']
    opening=date.fromisoformat(raw['opening']) if raw.get('opening') else season_dates(asof)[0]
    horizon=(asof-opening).days
    if not 1<=horizon<=300:raise ValueError('invalid season horizon')
    targets={'7d':min(7,horizon),'14d':min(14,horizon),'30d':min(30,horizon),'season':horizon}
    official=feat.loc[feat.window.eq('season')].set_index('player_key').gp.to_dict()
    updates=[]
    for key in feat.player_key.unique():
        games=[]
        covered=0
        for i in range(1,horizon+1):
            day=str(asof-timedelta(days=i))
            # A confirmed DNP is a complete day. An absent player key is a gap.
            if key not in dates.get(day,{}):break
            covered=i
            r=dates[day][key]
            if r is not None:games.append(dict(game_date=day,**r))
        frame=pd.DataFrame(games)
        for win in WINDOWS:
            length=targets.get(win)
            row=dict(player_key=key,window=win,history_days=min(covered,length or horizon),
                     history_target=length)
            if (win=='last5' and len(games)<5) or (length and covered<length):
                row['std_status']='pending'
            else:
                if win=='last5':
                    g=frame.head(5)
                elif games:
                    g=frame[frame.game_date>=str(asof-timedelta(days=length))]
                else:g=frame
                expected=official.get(key)
                if win=='season' and pd.notna(expected) and len(g)!=expected:
                    row['std_status']='gp_mismatch'
                elif not len(g):
                    row['std_status']='no_games'
                else:
                    row.update(metrics(g),match_status='yahoo_daily')
                    row['std_status']='ready' if len(g)>=2 else 'one_game'
            updates.append(row)
    if updates:
        idx=['player_key','window']
        block=pd.DataFrame(updates).set_index(idx)
        keys=pd.MultiIndex.from_frame(feat[idx])
        mask=keys.isin(block.index)
        for col in block:
            meta=col in ('history_days','history_target','std_status')
            use=mask if meta else mask & block.std_status.reindex(keys).isin(['ready','one_game']).to_numpy()
            if not use.any():continue
            if col in ('last_played','match_status','std_status'):
                if col not in feat:feat[col]=None
                feat[col]=feat[col].astype(object)
            else:block[col]=pd.to_numeric(block[col],errors='coerce').astype(float)
            feat.loc[use,col]=block[col].reindex(keys[use]).to_numpy()
    return feat

# Waivers are league-specific. Never derive release time from a calendar date.
WATCH_COLS = ['run_id','analysis_date','league','league_key','entry_key','state',
              'player_key','player_name','nba_team','injury_status','eligible_positions',
              'waiver_date_raw','checked_utc','detail','edit_key','games_left','b2b','schedule_source']

def remaining_schedule(m):
    """Optional official schedule. Missing dates remain unknown, never zero by default."""
    import os
    if not m.get('league_context'):return {},None
    today=date.fromisoformat(m['analysis_date'])
    last=today+timedelta(days=6-today.weekday())
    def parse(raw):
        days={}
        for d in json.loads(raw)['leagueSchedule']['gameDates']:
            key=datetime.strptime(d['gameDate'].split()[0],'%m/%d/%Y').date()
            if today<=key<=last:
                teams=set()
                for g in d['games']:
                    if 'postpon' in str(g.get('gameStatusText','')).lower():continue
                    teams.update(g[k]['teamTricode'] for k in ('homeTeam','awayTeam'))
                days[key]=teams
        if len(days)!=(last-today).days+1:raise ValueError('schedule incomplete')
        return days
    if os.getenv('FANTASY_SCHEDULE','auto')!='off':
        path=Path('data/yahoo_daily')/('schedule-'+str(today)+'.json')
        try:
            if path.exists():return parse(path.read_bytes()),'nba_cdn'
            req=Request('https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json',headers={'User-Agent':'Mozilla/5.0'})
            with urlopen(req,timeout=4) as resp:raw=resp.read(16000000)
            days=parse(raw)
            path.parent.mkdir(parents=True,exist_ok=True)
            save_bytes(path,raw)
            return days,'nba_cdn'
        except Exception as exc:print('[schedule]',type(exc).__name__)
    # Previously verified schedule for these two specific dates only.
    if today in (date(2026,12,26),date(2026,12,27)):
        return {date(2026,12,26):set('POR WAS CHA ATL IND UTA NOP BKN TOR ORL DET CHI PHX DAL MEM LAC'.split()),
                date(2026,12,27):set('OKC HOU WAS CLE CHA MIA BKN NYK MIL ORL UTA SAC POR DET ATL SAS IND DEN MIN GSW PHI LAC MEM LAL'.split())},'2026-12-26_27'
    return {},None

def waiver_scan(m,get,fa_keys):
    import time
    out=[]
    if m['analysis_date']!=m['yahoo_current_date']:return out
    days,source=remaining_schedule(m)
    for lg,ctx in m.get('league_context',{}).items():
        lk=ctx.get('opponent_key','').split('.t.')[0]
        prefix=dict(league=lg,league_key=lk,edit_key=ctx.get('edit_key'),schedule_source=source)
        fa={k for page,keys in fa_keys.items() if page.startswith(lg+'_fa_') for k in keys}
        rows={}
        warnings=[]
        def fetch(path):
            if getattr(get,'__module__','')!='auth':time.sleep(.35)
            content=get(path)['fantasy_content']['league']
            if content[0]['league_key']!=lk or content[0].get('current_date',m['analysis_date'])!=m['analysis_date']:
                raise ValueError('wrong snapshot')
            ps=content[1]['players']
            return [ps[str(i)]['player'] for i in range(int(ps['count']))]
        try:
            if not re.fullmatch(r'\d+\.l\.\d+',lk):raise ValueError('league key')
            for start in range(0,200,25):
                path=f'league/{lk}/players;status=W;start={start};count=25'
                try:items=fetch(path+'/ownership')
                except Exception as exc:
                    if isinstance(exc,TimeoutError):raise
                    warnings.append('ownership:'+type(exc).__name__)
                    items=fetch(path)
                for parts in items:
                    meta={k:v for part in parts[0] if isinstance(part,dict) for k,v in part.items()}
                    key=meta['player_key']
                    if not re.fullmatch(r'\d+\.p\.\d+',key) or key in rows:raise ValueError('bad or repeated key')
                    own=next((p['ownership'] for p in parts[1:] if isinstance(p,dict) and 'ownership' in p),{})
                    if isinstance(own,list):own={k:v for p in own if isinstance(p,dict) for k,v in p.items()}
                    kind=str(own.get('ownership_type','')).lower()
                    state='waiver' if kind in ('waivers','waiver','w','') and key not in fa else 'conflict'
                    if state=='conflict':warnings.append('conflicting availability')
                    row=dict(prefix,entry_key=key,player_key=key,player_name=meta['name']['full'],
                             nba_team=meta.get('editorial_team_abbr'),injury_status=meta.get('status'),
                             eligible_positions=meta.get('display_position'),waiver_date_raw=own.get('waiver_date'),
                             checked_utc=datetime.now(timezone.utc).isoformat(),state=state,
                             detail=kind or 'W filter only')
                    rows[key]=row
                if len(items)<25:break
            else:warnings.append('page limit')
            state='partial' if warnings else 'ok'
        except Exception as exc:
            state='partial' if rows else 'error'
            warnings.append(type(exc).__name__)
        # Use the same calendar for FA and waiver candidates. Leave unknown teams null.
        cal={}
        if days and ctx.get('edit_key'):
            for team in 'ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS'.split():
                play=sorted(d for d in days if str(d)>=ctx['edit_key'] and team in days[d])
                cal[team]=dict(today_game=int(ctx["edit_key"] in {str(d) for d in play}),games_left=len(play),b2b=int(any((b-a).days==1 for a,b in zip(play,play[1:]))))
        m.setdefault('stream_calendar',{})[lg]=cal
        for row in rows.values():row.update(cal.get(row['nba_team'],{}))
        out.append(dict(prefix,entry_key='scan' ,state=state,checked_utc=datetime.now(timezone.utc).isoformat(),
                        detail='; '.join(sorted(set(warnings))) or str(len(rows))+' players'))
        out.extend(rows.values())
        print('[Waivers]',lg,state,len(rows),warnings[:2])
        for r in rows.values():
            print(' ',r['player_name'],r['state'],'date(raw)',r.get('waiver_date_raw'),'games',r.get('games_left'),'B2B',r.get('b2b'))
    return out

def _watch_path(lk):
    if not re.fullmatch(r'\d+\.l\.\d+',lk):raise ValueError('invalid league')
    return Path('data/waiver_tracker')/(lk+'.json')

def load_pins(m):
    import csv
    cfg=Path('data/fantasy_watchlist.csv')
    if not cfg.exists():
        save_bytes(cfg,('league,player_key,player_name,compare_drop,skip_reason\n'
                        'flk,478.p.5506,Norman Powell,Tobias Harris,\n'
                        'nccu,478.p.10445,Egor Dëmin,,\n').encode('utf-8-sig'))
    with cfg.open(encoding='utf-8-sig',newline='') as file:
        reader=csv.DictReader(file)
        if not {'league','player_key','player_name','compare_drop','skip_reason'}.issubset(reader.fieldnames or []):
            raise ValueError('watchlist columns')
        pins={}
        for row in reader:
            lg=row['league'].strip().lower()
            key=row['player_key'].strip()
            if lg not in ('flk','nccu','orca') or not re.fullmatch(r'\d+\.p\.\d+',key):
                raise ValueError('watchlist league or key')
            pins[lg,key]={k:row[k].strip() for k in ('player_name','compare_drop','skip_reason')}
    return pins

def inject_pins(m,pins):
    watch=m['waiver_watch']
    for scan in list(watch):
        if scan.get('entry_key')!='scan' or not scan.get('league_key'):continue
        lg=scan['league']
        existing={r['entry_key'] for r in watch if r['league']==lg}
        for (l,key),pin in pins.items():
            if l!=lg or key in existing or not key.startswith(scan['league_key'].split('.')[0]+'.p.'):continue
            watch.append(dict(league=lg,league_key=scan['league_key'],player_key=key,entry_key=key,
                              player_name=pin['player_name'],nba_team=None,edit_key=scan.get('edit_key'),
                              schedule_source=scan.get('schedule_source'),state='conflict',detail='watchlist'))

def review_board(watch,feat,m):
    # One row per candidate plus a status line for every league, including zero available FAs.
    idx=['league','player_key']
    data=watch.copy()
    data[idx]=data[idx].astype(object)
    data['priority']=''
    data['compare_drop']=''
    data['skip_reason']=''
    for name in ['14d','season']:
        block=feat.loc[feat.window.eq(name),idx+['pts','three_pm','stl','blk','reb','ast','gp']].copy()
        data=data.merge(block.rename(columns={c:c+'_'+name for c in block if c not in idx}),on=idx,how='left')
    for lg,g in data.groupby('league'):
        active=g[g.state.isin(['fa','waiver'])]
        for stat in ['pts_14d','three_pm_14d','stl_14d','blk_14d','reb_14d','ast_14d','pts_season','three_pm_season','stl_season','blk_season','reb_season','ast_season']:
            scores=pd.to_numeric(active[stat],errors='coerce')
            for ix in scores[scores.gt(0)].nlargest(3,keep='all').index:
                data.at[ix,'priority']+=stat+' '
        for ix in active[active.b2b.eq(1)].index:data.at[ix,'priority']+='B2B '
    for pin in m.get('review_pins',[]):
        mask=data.league.eq(pin['league']) & data.player_key.eq(pin['player_key'])
        data.loc[mask,'priority']='WATCH '+data.loc[mask,'priority']
        for col in ['compare_drop','skip_reason']:data.loc[mask,col]=pin[col]
    def decision(r):
        if r.entry_key=='scan':return 'SCAN_'+r.state.upper()
        if r.state=='claimed':return 'ROSTERED'
        if r.state=='conflict':return 'VERIFY'
        if r.skip_reason:return 'SKIPPED_WITH_REASON'
        if r.state=='waiver':return 'WAIT_RECHECK'
        if pd.isna(r.pts_14d) and pd.isna(r.pts_season):return 'CHECK_DATA'
        return 'PENDING' if r.priority else 'SCREENED_ONLY'
    data['review_state']=data.apply(decision,axis=1)
    data['today_game']=None
    data['idle_today_review_only']=''
    for lg,g in data.groupby('league'):
        cal=m.get('stream_calendar',{}).get(lg,{})
        own=feat[(feat.league==lg)&(feat.team_role=='my')&(feat.window=='14d')]
        idle=', '.join(r.player_name for r in own.itertuples() if cal.get(r.nba_team,{}).get('today_game')==0)
        for ix,r in g.iterrows():
            flag=cal.get(r.nba_team,{}).get('today_game')
            data.at[ix,'today_game']=flag
            if flag==1:data.at[ix,'idle_today_review_only']=idle
        print('[FA REVIEW]',lg,'FA',int(g.state.eq('fa').sum()),'waivers',int(g.state.eq('waiver').sum()),
              'pending',int(g.review_state.eq('PENDING').sum()),'verify',int(g.review_state.eq('VERIFY').sum()),
              'scan',list(g[g.entry_key.eq('scan')].state),'watchlist',m.get('pin_status','unknown'))
        for r in g[g.priority.str.startswith('WATCH')].itertuples():
            print('[WATCH]',lg,r.player_name,r.review_state,'compare',r.compare_drop,'reason',r.skip_reason)
    fields=['priority','compare_drop','skip_reason','review_state','today_game','idle_today_review_only']
    for col in fields:watch[col]=data[col].values
    watch['pin_status']=m.get('pin_status','unknown')
    data['pin_status']=watch['pin_status']
    data['sort_order']=data.priority.str.startswith('WATCH').map({True:0,False:2})
    data.loc[data.entry_key.eq('scan'),'sort_order']=1
    data=data.sort_values(['sort_order','league','review_state','pts_14d'],ascending=[True,True,True,False])
    data=data.drop(columns='sort_order')
    ordered=['league','player_name','review_state','priority','state','compare_drop','skip_reason','today_game','games_left','injury_status','idle_today_review_only']
    data=data[ordered+[k for k in data if k not in ordered]]
    path=Path('data/delivery')/('FA_review_'+str(m['run_id'])+'.csv')
    if not re.fullmatch(r'[A-Za-z0-9_-]+',str(m['run_id'])):return
    try:save_bytes(path,data.to_csv(index=False).encode('utf-8-sig'))
    except OSError as exc:
        print('[FA REVIEW CSV unavailable]',type(exc).__name__)
        return
    print('[FA REVIEW]',path,'screen only, no automatic trades or win estimates')

def _carry(m):
    # Track across Yahoo midnight as well as a change during one long batch.
    watch=m['waiver_watch']
    for scan in list(watch):
        if scan['entry_key']!='scan' or not scan.get('league_key'):continue
        lg=scan['league'];lk=scan['league_key']
        path=_watch_path(lk)
        existing={r['entry_key'] for r in watch if r['league']==lg}
        if not path.exists():continue
        try:
            for prior in json.loads(path.read_text(encoding='utf8')):
                key=prior['player_key']
                if (prior['league_key']!=lk or key in existing or not re.fullmatch(r'\d+\.p\.\d+',key)
                    or not 0<=(date.fromisoformat(m['analysis_date'])-date.fromisoformat(prior['seen'])).days<=2):continue
                r={k:prior.get(k) for k in ('player_name','nba_team','eligible_positions','waiver_date_raw','seen')}
                r.update(league=lg,league_key=lk,player_key=key,entry_key=key,state='conflict',
                         edit_key=scan.get('edit_key'),schedule_source=scan.get('schedule_source'),detail='prior waiver')
                r.update(m.get('stream_calendar',{}).get(lg,{}).get(r['nba_team'],{}))
                watch.append(r)
                existing.add(key)
        except Exception as exc:
            scan.update(state='partial',detail='tracker read '+type(exc).__name__)
            print('[waiver tracker]',lg,scan['detail'])

def _recheck(m,get):
    import time
    watch=m['waiver_watch']
    for scan in watch:
        if scan['entry_key']!='scan' or not scan.get('league_key'):continue
        lk=scan['league_key']
        tracked={r['player_key']:r for r in watch if r.get('league_key')==lk and r.get('player_key')}
        keys=list(tracked)
        if not keys:continue
        for start in range(0,len(keys),20):
            batch=keys[start:start+20]
            found={}
            reason='ownership missing'
            try:
                if getattr(get,'__module__','')!='auth':time.sleep(.35)
                ep='league/'+lk+'/players;player_keys='+','.join(batch)+'/ownership'
                meta,data=get(ep)['fantasy_content']['league']
                if meta['league_key']!=lk or meta.get('current_date',m['analysis_date'])!=m['analysis_date']:
                    raise ValueError('league or day changed')
                ps=data['players']
                for i in range(int(ps['count'])):
                    parts=ps[str(i)]['player']
                    p={k:v for d in parts[0] if isinstance(d,dict) for k,v in d.items()}
                    key=p['player_key']
                    if key not in batch or key in found:raise ValueError('wrong player')
                    own=next(d['ownership'] for d in parts[1:] if isinstance(d,dict) and 'ownership' in d)
                    if isinstance(own,list):own={k:v for d in own if isinstance(d,dict) for k,v in d.items()}
                    kind=re.sub('[^a-z]','',str(own.get('ownership_type','')).lower())
                    state={'freeagents':'fa','freeagent':'fa','fa':'fa','waiver':'waiver',
                           'waivers':'waiver','w':'waiver','team':'claimed'}.get(kind,'conflict')
                    found[key]=(state,p,own)
            except Exception as exc:
                found={}
                reason='ownership '+type(exc).__name__
            for key in batch:
                r=tracked[key]
                state,p,own=found.get(key,('conflict',{},{}))
                if state=='conflict':
                    scan.update(state='partial' if scan['state']=='ok' else scan['state'])
                    r.update(state='conflict',detail=reason)
                else:
                    if p.get('name',{}).get('full'):r['player_name']=p['name']['full']
                    if p.get('display_position'):r['eligible_positions']=p['display_position']
                    r.update(state=state,detail='ownership recheck: '+state,injury_status=p.get('status'),
                             checked_utc=datetime.now(timezone.utc).isoformat())
                    if own.get('waiver_date'):r['waiver_date_raw']=own['waiver_date']
                    if state=='waiver':r['seen']=m['analysis_date']
                    if p.get('editorial_team_abbr'):
                        r['nba_team']=p['editorial_team_abbr']
                        r.update(games_left=None,b2b=None)
                        r.update(m.get('stream_calendar',{}).get(r['league'],{}).get(r['nba_team'],{}))
                r.setdefault('seen',m['analysis_date'])
                print('[Waiver recheck]',r['league'],r['player_name'],state,'games if eligible',r.get('games_left'),r['detail'])
        save_bytes(_watch_path(lk),json.dumps([r for r in tracked.values() if r['state']!='claimed']).encode())

def collect_sources(folder,m,get,fa_keys,mode=None):
    info=_sources(folder,m,get,fa_keys,mode)
    try:_recheck(m,get)
    except Exception as exc:
        print('[Waiver recheck incomplete]',type(exc).__name__)
        for r in m.get('waiver_watch',[]):
            if r['entry_key']=='scan' and r['state']=='ok':r['state']='partial'
    return info

def _sources(folder,m,get,fa_keys,mode=None):
    import os
    try:m['waiver_watch']=waiver_scan(m,get,fa_keys)
    except Exception as exc:
        print('[Waivers] failed',type(exc).__name__)
        m['waiver_watch']=[dict(league='all',entry_key='scan',state='error',detail=type(exc).__name__)]
    try:_carry(m)
    except Exception as exc:print('[Waiver tracker]',type(exc).__name__)
    if m.get('league_context') and m['analysis_date']==m['yahoo_current_date']:
        try:
            pins=load_pins(m)
            m['review_pins']=[dict(league=lg,player_key=key,**pin) for (lg,key),pin in pins.items()]
            inject_pins(m,pins)
            m['pin_status']='ok'
        except Exception as exc:
            m['pin_status']='ERROR '+type(exc).__name__
            print('[WATCHLIST ERROR]',m['pin_status'])
    if (mode or os.getenv('FANTASY_HISTORY','auto')).lower()=='yahoo':
        info=dict(state='unavailable',reason='Yahoo requested',season=str(int(m['analysis_date'][:4])-int(int(m['analysis_date'][5:7])<7)),
                  source='NBA skipped',run_id=m['run_id'])
    else:
        info=collect_history(folder,m)
    if info['state']!='unavailable' or m['analysis_date']!=m['yahoo_current_date']:
        return info
    roster=sorted(set(m.get('extra_player_keys',[])) | {k for n,q in m['quality'].items() if '_rolling_' in n for k in q.get('keys',[])})
    keys=roster+sorted({k for page in fa_keys.values() for k in page}-set(roster))
    keys=[k for k in keys if re.fullmatch(r'\d+\.p\.\d+',k)]
    keys+=sorted({r['player_key'] for r in m['waiver_watch'] if r['state'] in ('waiver','conflict')}-set(keys))
    if not keys:return info
    # Short averages remain usable even before historical daily cache is complete.
    import time
    wait_keys=sorted({r['player_key'] for r in m['waiver_watch'] if r['state'] in ('waiver','conflict')})
    short={}
    for window,kind in [('7d','average_lastweek'),('14d','average_biweekly')]:
        for pos in range(0,len(wait_keys),20):
            group=wait_keys[pos:pos+20]
            try:
                if getattr(get,'__module__','')!='auth':time.sleep(.35)
                response=get('players;player_keys='+','.join(group)+'/stats;type='+kind)
                short.setdefault(window,{}).update(yahoo_rows(response,kind,group))
            except Exception as exc:
                print('[Waivers short average]',window,type(exc).__name__)
                break
    m['waiver_averages']=short
    results={w:{} for w in Y_WINDOWS}
    errors=[]
    import time
    started=time.monotonic()
    # Try both windows on the roster first. Do not loop over all players on a failed batch.
    single=False
    for win,kind in Y_WINDOWS.items():
        values=results[win]
        for start in range(0,0 if single else len(keys),20):
            if time.monotonic()-started>120:
                errors.append('Yahoo budget reached')
                break
            group=keys[start:start+20]
            endpoint='players;player_keys='+','.join(group)+'/stats;type='+kind
            try:
                batch=yahoo_rows(get(endpoint),kind,group)
                if not batch and start==0:raise ValueError('no roster stats')
                values.update(batch)
            except Exception as exc:
                code=getattr(getattr(exc,'response',None),'status_code',None)
                if code is None:
                    found=re.fullmatch(r'Yahoo API HTTP (\d+)',str(exc))
                    if found:code=int(found.group(1))
                errors.append(f'{win}@{start} {type(exc).__name__} {code or ""}')
                print('[Yahoo batch failed]',errors[-1])
                if code in (401,403,429):break
                if start==0 and code not in (401,403,429):
                    # Probe the verified single-player form before switching to individual requests.
                    try:
                        k=group[0]
                        values.update(yahoo_rows(get('player/'+k+'/stats;type='+kind),kind,[k]))
                        print('[Yahoo single]',kind,k,'OK' if k in values else 'empty')
                        single=True
                    except Exception as probe:
                        errors.append(f'{win} probe {type(probe).__name__}')
                        print('[Yahoo probe failed]',type(probe).__name__)
                break
        if single or (errors and errors[-1].endswith(('401','403','429'))):break
    if single:
        # Interleave both windows so a timeout still leaves useful roster pairs.
        try:
            for key in keys:
                for win,kind in Y_WINDOWS.items():
                    if key in results[win]:continue
                    if time.monotonic()-started>240:raise TimeoutError('Yahoo budget')
                    if getattr(get,'__module__','')!='auth':time.sleep(.35)
                    result=get('player/'+key+'/stats;type='+kind)
                    results[win].update(yahoo_rows(result,kind,[key]))
        except Exception as exc:
            errors.append(f'{win} single {type(exc).__name__}')
            print('[Yahoo single stopped]',errors[-1])
    for win,values in results.items():
        print('[Yahoo averages]',win,len(values),'/',len(keys))
    if not any(results.values()):
        info['reason']=(info.get('reason') or '')+'; Yahoo '+(','.join(errors) or 'no usable rows')
        return info
    if not errors and not single:
        try:info['daily']=collect_dates(folder,m,get,keys,results)
        except Exception as exc:info['daily']=dict(error=type(exc).__name__)
    daily=info.get('daily',{})
    diagnostic='YahooDaily calls={} days={} gaps={} error={}'.format(
        daily.get('calls',0),daily.get('days',0),daily.get('gaps',0),
        daily.get('error') or ('skipped' if not daily else 'none'))
    diagnostic+=' complete={}/{}'.format(daily.get('full',0),daily.get('target','?'))
    print('[v0.3.7]',diagnostic)
    errors.append(diagnostic)
    save_bytes(folder/'yahoo_averages.json',json.dumps(dict(run_id=m['run_id'],data=results)).encode())
    info.update(state='yahoo_partial',source='Yahoo averages',cutoff=None,last_game=None,
                fetched_utc=datetime.now(timezone.utc).isoformat(),
                reason='; '.join(['NBA '+(info.get('reason') or 'unavailable'),*errors]))
    return info

def apply_yahoo(folder,rid,feat,info):
    raw=json.loads((folder/'yahoo_averages.json').read_text(encoding='utf-8'))
    if raw['run_id']!=rid:raise ValueError('Yahoo snapshot mismatch')
    for win in Y_WINDOWS:
        values=raw['data'].get(win,{})
        mask=feat.window.eq(win)&feat.player_key.isin(values)
        if not mask.any():continue
        block=pd.DataFrame([values[k] for k in feat.loc[mask,'player_key']],index=feat.index[mask])
        feat.loc[mask,block.columns]=block.astype(float)
        feat.loc[mask,'match_status']='yahoo_average'
    complete=feat.loc[feat.match_status.eq('yahoo_average')].groupby(['league_key','player_key']).size()
    info['matched']=int((complete==2).sum())
    info['state']='yahoo' if info['matched']==info['pool'] else 'yahoo_partial'
    return feat

def name_key(name):
    return re.sub('[^a-z0-9]','',unicodedata.normalize('NFKD',str(name)).encode('ascii','ignore').decode().lower())

EXTRA={'fg_pct_std':'REAL','ft_pct_std':'REAL','std_status':'TEXT',
       'history_days':'INTEGER','history_target':'INTEGER'}

def metrics(g):
    row=dict(gp=len(g),last_played=g.game_date.max() if len(g) else None)
    if g.empty:return row
    row.update(g[NUM].mean().round(5).to_dict())
    if len(g)>1:
        row.update(g[NUM].std(ddof=1).round(5).add_suffix('_std').to_dict())
    for a,b,k in [('fgm','fga','fg_pct'),('ftm','fta','ft_pct')]:
        row[k]=g[a].sum()/g[b].sum() if g[b].sum() else None
        qualified=g[g[b]>0]
        if len(qualified)>=2:
            row[k+'_std']=round((qualified[a]/qualified[b]).std(ddof=1),6)
    return row

def summarize(games,asof):
    data=[]
    for win in WINDOWS:
        if win=='season':g=games
        elif win=='last5':g=games.head(5)
        else:g=games[games.game_date>=str(asof-timedelta(days=int(win[:-1])))]
        if win=='last5' and len(g)<5:g=g.iloc[:0]
        data.append(dict(window=win,**metrics(g)))
    return data

def process_history(folder,m,fa,roster):
    info=dict(m.get('nba_history') or dict(state='not_collected'))
    asof=date.fromisoformat(m['analysis_date'])
    rid=m['run_id']
    cols=['league','league_key','player_key','player_name','nba_team','team_role']
    pool=pd.concat([roster[cols],fa.assign(team_role='fa')[cols]],ignore_index=True)
    rows=m.get('waiver_watch') or [dict(league='all',entry_key='scan',state='not_collected')]
    rows=list(rows)
    existing={(r['league'],r.get('player_key')) for r in rows}
    for pl in fa.drop_duplicates(['league','player_key']).to_dict('records'):
        lg=pl['league']
        if (lg,pl['player_key']) in existing:continue
        meta=next((r for r in rows if r['league']==lg and r['entry_key']=='scan'),None)
        if not meta:continue
        entry={k:pl.get(k) for k in ('league','league_key','player_key','player_name','nba_team','eligible_positions','injury_status')}
        entry.update(entry_key=pl['player_key'],state='fa',edit_key=meta.get('edit_key'),schedule_source=meta.get('schedule_source'))
        entry.update(m.get('stream_calendar',{}).get(lg,{}).get(pl['nba_team'],{}))
        rows.append(entry)
    watch=pd.DataFrame(rows).reindex(columns=WATCH_COLS)
    watch['run_id']=rid
    watch['analysis_date']=str(asof)
    pending=watch[watch.state.isin(['waiver','conflict','fa'])].copy()
    pending['team_role']=pending.state.replace({'conflict':'unconfirmed'})
    pool=pd.concat([roster[cols],pending[cols],fa.assign(team_role='fa')[cols]],ignore_index=True)
    claimed=watch[watch.state.eq('claimed')]
    idx=['league_key','player_key']
    if len(claimed):
        pool=pool[~(pool.team_role.eq('fa') & pd.MultiIndex.from_frame(pool[idx]).isin(pd.MultiIndex.from_frame(claimed[idx])))]

    pool=pool.drop_duplicates(['league_key','player_key'])
    logs=pd.DataFrame(columns=COLUMNS)
    if info['state'] in ('live','cache'):
        raw=json.loads(gzip.decompress((folder/'nba_games.json.gz').read_bytes()))
        logs=pd.DataFrame(raw['rows'],columns=COLUMNS)
        if (raw['run_id']!=rid or info['run_id']!=rid or logs.empty or
            logs.game_date.max()>=str(asof) or logs.game_date.max()!=info['last_game']
            or logs.duplicated(['game_id','nba_id']).any()):
            raise ValueError('NBA snapshot mismatch')
    # Match only unique names. Never join by surname alone or assume Yahoo ID = NBA ID.
    index={}
    for n,pid in logs[['nba_name','nba_id']].drop_duplicates().values:
        index.setdefault(name_key(n),set()).add(pid)
    links=[]
    for row in pool.to_dict('records'):
        ids=index.get(name_key(row['player_name']),set())
        pid=next(iter(ids)) if len(ids)==1 else None
        status=('matched' if pid else 'ambiguous' if ids else 'unavailable' if logs.empty else 'no_match')
        links.append(dict(**row,nba_id=pid,match_status=status,run_id=rid,analysis_date=str(asof)))
    link=pd.DataFrame(links)
    results=[]
    for pid,g in logs[logs.nba_id.isin(link.nba_id.dropna())].groupby('nba_id'):
        g=g.sort_values(['game_date','game_id'],ascending=False)
        results.extend(dict(nba_id=pid,**v) for v in summarize(g,asof))
    feat=link.merge(pd.DataFrame({'window':WINDOWS}),how='cross')
    if results:
        feat=feat.merge(pd.DataFrame(results),on=['nba_id','window'],how='left',validate='many_to_one')
    feat=feat.reindex(columns=list(link)+['window','gp','last_played']+NUM+
                      ['fg_pct','ft_pct']+[k+'_std' for k in NUM]+list(EXTRA))
    for col in EXTRA:
        if col not in feat:feat[col]=None if col=='std_status' else float('nan')
    feat['std_status']='pending'
    feat.loc[feat.gp.eq(0),'std_status']='no_games'
    feat.loc[feat.gp.eq(1),'std_status']='one_game'
    feat.loc[feat.pts_std.notna(),'std_status']='ready'
    logs=logs.copy()
    logs['run_id']=rid
    logs['analysis_date']=str(asof)
    info.update(run_id=rid,analysis_date=str(asof),matched=int(link.nba_id.notna().sum()),
                pool=len(link),game_rows=len(logs))
    if info['state']=='yahoo_partial':
        feat=apply_yahoo(folder,rid,feat,info)
        # Keep Yahoo's original 7d/14d in their own tables and expose copies for the fallback.
        shared=['league_key','player_key','window']
        short=pd.concat([roster,fa],ignore_index=True)
        short=short[short.pts.notna()].drop_duplicates(shared).set_index(shared)
        cols=[k for k in NUM[1:]+['fg_pct','ft_pct'] if k in short]
        aligned=short[cols].reindex(pd.MultiIndex.from_frame(feat[shared]))
        ok=aligned.pts.notna().to_numpy() & feat.window.isin(['7d','14d']).to_numpy()
        feat.loc[ok,cols]=aligned.to_numpy()[ok]
        feat.loc[ok,'match_status']='yahoo_average'
        if info.get('daily',{}).get('days'):
            feat=apply_dates(folder,rid,asof,feat)
            info['source']='Yahoo averages + daily'
    info={k:info.get(k) for k in ['run_id','analysis_date','state','season','source','fetched_utc',
                                      'cutoff','last_game','reason','matched','pool','game_rows']}
    print('[STD coverage] rows by window')
    print(pd.crosstab(feat.window,feat.std_status))
    print('[Last 5 complete]',int((feat.window.eq('last5') & feat.gp.eq(5)).sum()),'/',len(link))
    print('[Player features]',info)
    print(feat.groupby('window')[['pts','gp','min','pts_std']].count())
    for win,values in m.get('waiver_averages',{}).items():
        mask=feat.team_role.isin(['waiver','fa','unconfirmed']) & feat.window.eq(win) & feat.pts.isna() & feat.player_key.isin(values)
        if mask.any():
            block=pd.DataFrame([values[k] for k in feat.loc[mask,'player_key']],index=feat.index[mask])
            feat.loc[mask,block.columns]=block.astype(float)
            feat.loc[mask,'match_status']='yahoo_average'
    conflicts=watch.loc[watch.state.eq('conflict'),['league_key','player_key']]
    if len(conflicts):
        idx=['league_key','player_key']
        mask=feat.team_role.eq('fa') & pd.MultiIndex.from_frame(feat[idx]).isin(pd.MultiIndex.from_frame(conflicts))
        feat.loc[mask,'team_role']='unconfirmed'
    review_board(watch,feat,m)
    return dict(zip(TABLES,[feat,logs,pd.DataFrame([info]),watch]))

def load_history(db,folder,m):
    """Append feature snapshots, upsert corrected box scores, using the caller's transaction."""
    rid=m['run_id']
    for name in TABLES:
        df=pd.read_csv(folder/(name+'.csv'),encoding='utf-8-sig',dtype=str,
                       keep_default_na=False,na_values=[''])
        spec=m['datasets'][name]
        if df.shape!=(spec['rows'],spec['columns']) or (len(df) and
            (not df.run_id.eq(rid).all() or not df.analysis_date.eq(m['analysis_date']).all())):
            raise ValueError('wrong feature batch '+name)
        if name=='player_features':
            if set(df.window)!=set(WINDOWS) or not df.groupby(['league_key','player_key']).window.nunique().eq(len(WINDOWS)).all():
                raise ValueError('incomplete feature windows')
            linked=df.loc[df.match_status=='matched']
            if linked.nba_id.isna().any() or linked.gp.isna().any():
                raise ValueError('bad player mapping')
            pk='run_id,league_key,player_key,window'
        elif name=='nba_game_log':
            if len(df) and not df.game_date.lt(m['analysis_date']).all():
                raise ValueError('open or future game in history')
            pk='game_id,nba_id'
        elif name=='waiver_watch':
            pk='run_id,league,entry_key'
        else:
            if len(df)!=1 or int(df.iloc[0].game_rows)!=count:
                raise ValueError('history status mismatch')
            pk='run_id'
        if name=='nba_game_log':
            count=len(df)
        keys=pk.split(',')
        if df[keys].isna().any().any() or df.duplicated(keys).any():
            raise ValueError('invalid history keys')
        real=set(NUM+['fg_pct','ft_pct']+[k+'_std' for k in NUM])
        defs=[]
        for col in df:
            if not col.isidentifier():
                raise ValueError('invalid column')
            kind='REAL' if col in real else 'INTEGER' if col in ['gp','matched','pool','game_rows','games_left','b2b'] else 'TEXT'
            if name=='player_features':kind=EXTRA.get(col,kind)
            defs.append('"'+col+'" '+kind)
        db.execute(f'CREATE TABLE IF NOT EXISTS {name} ('+','.join(defs)+', PRIMARY KEY('+pk+'))')
        if name=='waiver_watch':
            known={x[1] for x in db.execute('PRAGMA table_info(waiver_watch)')}
            for col in df:
                if col not in known:db.execute(f'ALTER TABLE waiver_watch ADD COLUMN "{col}" TEXT')
        if name=='player_features':
            known={x[1] for x in db.execute('PRAGMA table_info(player_features)')}
            for col,kind in EXTRA.items():
                if col in df and col not in known:
                    db.execute(f'ALTER TABLE player_features ADD COLUMN "{col}" {kind}')
        db.execute(f'DELETE FROM {name} WHERE run_id=?',(rid,))
        sql=f'INSERT OR REPLACE INTO {name} ('+','.join('"'+c+'"' for c in df)+') VALUES ('+','.join('?' for _ in df)+')'
        db.executemany(sql,df.astype(object).where(df.notna(),None).itertuples(index=False,name=None))
        db.execute(f'CREATE VIEW IF NOT EXISTS latest_{name} AS SELECT * FROM {name} WHERE run_id=(SELECT MAX(run_id) FROM pipeline_runs)')

    db.execute('DROP VIEW IF EXISTS latest_stream_candidates')
    db.execute('''CREATE VIEW latest_stream_candidates AS
        SELECT f.*,w.waiver_date_raw,w.checked_utc,w.detail AS availability_detail,w.edit_key,w.games_left AS games_if_available,
               w.b2b AS b2b_if_available,w.schedule_source,
               CASE WHEN f.team_role='waiver' THEN 'wait_recheck'
                    WHEN f.team_role='fa' THEN 'fa_at_snapshot' ELSE 'recheck' END AS availability
        FROM latest_player_features f LEFT JOIN latest_waiver_watch w
        ON w.run_id=f.run_id AND w.league_key=f.league_key AND w.player_key=f.player_key
        WHERE f.team_role IN ('fa','waiver','unconfirmed')''')

    db.execute('DROP VIEW IF EXISTS latest_fa_review')
    db.execute('''CREATE VIEW latest_fa_review AS
        SELECT w.*,f.pts AS pts_14d,f.three_pm AS threes_14d,f.stl AS stl_14d,
               s.pts AS pts_season,s.stl AS stl_season
        FROM latest_waiver_watch w
        LEFT JOIN latest_player_features f ON f.league_key=w.league_key AND f.player_key=w.player_key AND f.window='14d'
        LEFT JOIN latest_player_features s ON s.league_key=w.league_key AND s.player_key=w.player_key AND s.window='season'
        ORDER BY CASE WHEN w.priority LIKE 'WATCH%' THEN 0 WHEN w.entry_key='scan' THEN 1 ELSE 2 END,w.league,w.review_state,f.pts DESC''')
