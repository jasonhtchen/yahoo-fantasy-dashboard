"""Extra teams use the same dates, endpoints and parsers as the six primary teams."""
import json
import re
from pathlib import Path
import history

def others(payload, code, opponent):
    league, own, size = history.LEAGUES[code]
    meta, body = payload['fantasy_content']['league']
    keys = [history.flat(t['team'][0])['team_key']
            for match in history.indexed(body['scoreboard']['0']['matchups'])
            for t in history.indexed(match['matchup']['0']['teams'])]
    if (meta['league_key'] != league or int(meta['num_teams']) != size
            or len(keys) != size or len(set(keys)) != size
            or not {own, opponent} <= set(keys) or own == opponent
            or not all(re.fullmatch(re.escape(league)+r'\.t\.\d+', k) for k in keys)):
        raise ValueError('Unexpected team list: '+code)
    return sorted(set(keys)-{own,opponent})

def expand(folder, m, get, windows, check_window, roster_keys):
    root = folder/'league_rosters'
    root.mkdir(exist_ok=True)
    index = {}
    players = set()
    for code, ctx in m['league_context'].items():
        board = json.loads((folder/(code+'_scoreboard.json')).read_text(encoding='utf8'))
        edit = ctx.get('edit_key') or ctx['current_date']
        index[code] = others(board,code,ctx['opponent_key'])
        for key in index[code]:
            for day in sorted({m['analysis_date'],m['player_game_date']}):
                path = f'team/{key}/roster;date={day}/players/stats;type=date;date={day}'
                data = get(path)
                if data['fantasy_content']['yahoo:uri'] != '/fantasy/v2/'+path:
                    raise ValueError('Unexpected daily URI')
                team = data['fantasy_content']['team']
                if history.flat(team[0])['team_key'] != key or team[1]['roster']['date'] != day:
                    raise ValueError('Unexpected daily roster '+key)
                roster_keys(team)
                (root/f'{key}_{day}.json').write_text(json.dumps(data),encoding='utf8')
            prior = None
            for w, kind in windows.items():
                path = f'team/{key}/roster;date={edit}/players/stats;type={kind}'
                data = get(path)
                if data['fantasy_content']['yahoo:uri'] != '/fantasy/v2/'+path:
                    raise ValueError('Unexpected rolling URI')
                keys = check_window(data['fantasy_content']['team'],key,edit,w)
                if prior is not None and keys != prior:
                    raise ValueError('Roster changed during collection '+key)
                players.update(keys)
                prior = keys
                (root/f'{key}_{w}.json').write_text(json.dumps(data),encoding='utf8')
    m['league_rosters'] = index
    return sorted(players)

def read(folder,key,tag):
    if not re.fullmatch(r'\d+\.l\.\d+\.t\.\d+',key) or not re.fullmatch(r'\d{4}-\d\d-\d\d|7d|14d',tag):
        raise ValueError('Unexpected roster file')
    data = json.loads((Path(folder)/'league_rosters'/f'{key}_{tag}.json').read_text(encoding='utf8'))
    if history.flat(data['fantasy_content']['team'][0])['team_key'] != key:
        raise ValueError('Roster file mismatch')
    return data
