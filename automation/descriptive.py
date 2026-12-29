"""Rebuild derived tables from the current batch and final weekly facts only."""
from collections import defaultdict, Counter
from fractions import Fraction
from itertools import combinations
from statistics import mean, pstdev
import math

CATS = ('fg_pct','ft_pct','three_pm','pts','reb','ast','stl','blk','to')

def values(rows):
    result = {}
    for cat in CATS:
        if cat in ('fg_pct','ft_pct'):
            made, att = cat[:2]+'m',cat[:2]+'a'
            if any(r[att] is None or r[made] is None or not 0 <= r[made] <= r[att] for r in rows):
                result[cat] = None
                continue
            n = sum(r[att] for r in rows)
            result[cat] = Fraction(int(sum(r[made] for r in rows)),int(n)) if n else None
        else:
            nums = [r[cat] for r in rows]
            result[cat] = None if any(x is None for x in nums) else sum(nums)/len(nums)
    return result

def edge(a,b,cat):
    x,y = a[cat],b[cat]
    if x is None or y is None:
        return None
    return ((x>y)-(x<y)) * (-1 if cat=='to' else 1)

def insert(db,table,records):
    if records:
        marks=','.join('?' for _ in records[0])
        db.executemany(f'INSERT INTO {table} VALUES ({marks})',records)

def build(db,rid):
    groups=defaultdict(dict)
    labels={}
    for label,sql,args in [
        ('live','SELECT * FROM team_daily_snapshot WHERE run_id=?',(rid,)),
        ('final',"""SELECT t.* FROM team_weekly t JOIN week_state w USING(league_key,week)
                    WHERE w.state='final'""",())]:
        cur=db.execute(sql,args)
        names=[c[0] for c in cur.description]
        for row in cur:
            r=dict(zip(names,row))
            lk,w,k=r['league_key'],int(r['week']),r['team_key']
            if k in groups[lk,w,label]:
                raise ValueError('Duplicate team-week')
            groups[lk,w,label][k]=r
            labels[lk,k]=r['team_name']
    sizes=dict(db.execute('SELECT league_key,num_teams FROM leagues'))
    if {lk for lk,w,s in groups if s=='live'}!=set(sizes):
        raise ValueError('Missing league')
    pairs,summary,ranks,profiles=[],[],[],[]
    finals=defaultdict(list)
    for (lk,w,s),rows in groups.items():
        n=sizes[lk]
        if n!=len(rows) or n<2:
            raise ValueError(f'Incomplete week {lk} {w}')
        if s=='final':
            finals[lk].append(w)
        stats={k:values([r]) for k,r in rows.items()}
        scores={k:Counter() for k in rows}
        for a,b in combinations(sorted(rows),2):
            diff=[edge(stats[a],stats[b],c) for c in CATS]
            x,y,t,u=[diff.count(i) for i in (1,-1,0,None)]
            outcome='U' if u else ('W' if x>y else 'L' if x<y else 'T')
            scores[a][outcome]+=1
            scores[b][dict(W='L',L='W',T='T',U='U')[outcome]]+=1
            pairs.append((rid,lk,w,s,a,b,x,y,t,u,outcome))
        if sum(v['W']-v['L'] for v in scores.values()):
            raise ValueError('All-play balance')
        for k,v in scores.items():
            if sum(v.values())!=n-1:
                raise ValueError('All-play coverage')
            summary.append((rid,lk,w,s,k,rows[k]['team_name'],v['W'],v['L'],v['T'],v['U']))
            for c in CATS:
                val=stats[k][c]
                rank=None if val is None else 1+sum(edge(o,stats[k],c)==1 for o in stats.values())
                ranks.append((rid,lk,w,s,k,c,None if val is None else float(val),rank,
                              sum(o[c] is not None for o in stats.values())))
    for lk,weeks in finals.items():
        for period,selected in [('last3',sorted(weeks)[-3:]),('season',sorted(weeks))]:
            rosters=[groups[lk,w,'final'] for w in selected]
            if any(set(r)!=set(rosters[0]) for r in rosters):
                raise ValueError('Changing team universe')
            agg={k:values([r[k] for r in rosters]) for k in rosters[0]}
            for c in CATS:
                population=[float(row[c]) for row in agg.values() if row[c] is not None]
                for k,row in agg.items():
                    val=None if row[c] is None else float(row[c])
                    z=None
                    if val is not None and pstdev(population):
                        z=(val-mean(population))/pstdev(population)*(-1 if c=='to' else 1)
                    weekly=[values([r[k]])[c] for r in rosters]
                    valid=[float(v) for v in weekly if v is not None]
                    outcomes=[edge(values([r[k]]),values([r[r[k]['opponent_key']]]),c)
                              for r in rosters if r[k]['opponent_key'] in r]
                    played=sum(x is not None for x in outcomes)
                    profiles.append((rid,lk,k,labels[lk,k],period,c,len(selected),len(valid),val,z,
                                     pstdev(valid) if len(valid)>1 else None,played,
                                     (outcomes.count(1)+outcomes.count(0)/2)/played if played else None))
    tables={
        'all_play_matchups':('week INTEGER, phase TEXT, team_a TEXT, team_b TEXT, a_wins INTEGER,b_wins INTEGER,ties INTEGER,unknown INTEGER,result_a TEXT',pairs),
        'all_play_summary':('week INTEGER, phase TEXT, team_key TEXT,team_name TEXT,wins INTEGER,losses INTEGER,ties INTEGER,unresolved INTEGER',summary),
        'team_category_rank':('week INTEGER,phase TEXT,team_key TEXT,category TEXT,value REAL,rank INTEGER,valid_teams INTEGER',ranks),
        'team_strength_history':('team_key TEXT,team_name TEXT,period TEXT,category TEXT,weeks INTEGER,valid_weeks INTEGER,value REAL,z_score REAL,weekly_sd REAL,played INTEGER,category_points_rate REAL',profiles)}
    for table,(schema,data) in tables.items():
        db.execute(f'CREATE TABLE IF NOT EXISTS {table}(run_id TEXT,league_key TEXT,{schema})')
        db.execute(f'DELETE FROM {table}')
        insert(db,table,data)
    return Counter(p[3] for p in pairs), sum(p[-1]=='U' for p in pairs if p[3]=='live')
