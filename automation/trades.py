"""Read-only Yahoo scans. Preserve history in warehouse, export only this run."""
from datetime import datetime, timezone
import history

TABLES = ('trade_scan_status', 'trade_proposals', 'trade_players',
          'league_transactions', 'transaction_players')


def parse(payload, league, owner, pending):
    meta, body = payload['fantasy_content']['league']
    if meta['league_key'] != league:
        raise ValueError('Wrong league')
    raw = body['transactions']
    if not isinstance(raw, (dict, list)) or (isinstance(raw, dict) and 'count' not in raw):
        raise ValueError('Invalid transaction collection')
    headers, players = [], []
    for item in history.indexed(raw):
        parts = item['transaction']
        tx = parts[0]
        key = tx['transaction_key']
        if not key.startswith(league + '.'):
            raise ValueError('Wrong transaction')
        sender, receiver = tx.get('trader_team_key'), tx.get('tradee_team_key')
        if pending and (tx['type'] != 'pending_trade' or owner not in (sender, receiver)):
            raise ValueError('Wrong pending trade')
        headers.append((key, tx['type'], tx['status'], tx.get('trade_proposed_time', tx.get('timestamp')),
                        sender, receiver, tx.get('trade_roster_reflect_key')))
        details = history.flat(parts[1:])
        rows = history.indexed(details.get('players', []))
        if pending and not rows:
            raise ValueError('Missing trade players')
        for i, row in enumerate(rows):
            player = row['player']
            head = history.flat(player[0])
            move = history.flat(history.flat(player[1:])['transaction_data'])
            src, dst = move.get('source_team_key'), move.get('destination_team_key')
            if pending and (not src or not dst or {src, dst} != {sender, receiver}):
                raise ValueError('Invalid direction')
            players.append((key, i, head['player_key'], head['name']['full'], move['type'], src, dst))
    return headers, players


def sync(db, get, rid):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS trade_scan_status(
            run_id TEXT, league_key TEXT, kind TEXT, checked_utc TEXT, result TEXT,
            records INTEGER, error_type TEXT, PRIMARY KEY(run_id,league_key,kind))""")
        for name in TABLES[1::2]:
            db.execute(f"""CREATE TABLE IF NOT EXISTS {name}(
                run_id TEXT, league_key TEXT, transaction_key TEXT, type TEXT, status TEXT,
                time_unix INTEGER, trader_team_key TEXT, tradee_team_key TEXT,
                reflect_date TEXT, PRIMARY KEY(run_id,transaction_key))""")
        for name in TABLES[2::2]:
            db.execute(f"""CREATE TABLE IF NOT EXISTS {name}(
                run_id TEXT, league_key TEXT, transaction_key TEXT, ordinal INTEGER,
                player_key TEXT, player_name TEXT, action TEXT, source_team_key TEXT,
                destination_team_key TEXT, PRIMARY KEY(run_id,transaction_key,ordinal))""")
        for name in TABLES:
            db.execute(f'DELETE FROM {name} WHERE run_id=?', (rid,))
    for code, (league, owner, _) in history.LEAGUES.items():
        for kind, suffix, table, detail in [
            ('pending', 'type=pending_trade;team_key=' + owner, TABLES[1], TABLES[2]),
            ('recent', 'count=50', TABLES[3], TABLES[4])]:
            try:
                data = get(f'league/{league}/transactions;{suffix}')
                headers, players = parse(data, league, owner, kind == 'pending')
                result, n, err = 'ok', len(headers), None
            except Exception as exc:
                # An optional feed must not make a missing result look like zero.
                headers, players = [], []
                result, n, err = 'error', None, type(exc).__name__
            with db:
                for name, rows in [(table, headers), (detail, players)]:
                    db.executemany(f'INSERT INTO {name} VALUES (?,?,?,?,?,?,?,?,?)',
                                   [(rid, league, *row) for row in rows])
                db.execute('INSERT INTO trade_scan_status VALUES (?,?,?,?,?,?,?)',
                           (rid, league, kind, datetime.now(timezone.utc).isoformat(), result, n, err))
            print('[trade scan]', code, kind, result, n, err or '')
