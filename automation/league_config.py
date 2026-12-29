"""Validated local profiles for the three existing pipeline slots."""
import json
import os
import re
from pathlib import Path

def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Repeated configuration field")
    return obj

def validate(rows):
    if not isinstance(rows, dict) or set(rows) != {"flk","nccu","orca"}:
        raise ValueError("Expected flk, nccu and orca profiles")
    seen = set()
    for code, row in rows.items():
        if not isinstance(row,dict) or set(row) != {"league_key","team_key","team_count"}:
            raise ValueError("Invalid fields in " + code)
        league, team, n = row["league_key"], row["team_key"], row["team_count"]
        if not isinstance(league,str) or not re.fullmatch(r"478\.l\.[1-9][0-9]*",league) or league in seen:
            raise ValueError("Unexpected season, invalid or duplicate league in " + code)
        seen.add(league)
        if not isinstance(team,str) or not re.fullmatch(re.escape(league)+r"\.t\.[1-9][0-9]*",team):
            raise ValueError("Team does not match league in " + code)
        if type(n) is not int or n < 2:
            raise ValueError("Invalid team count in " + code)
    return rows

def read(path):
    if not path.is_file():
        raise FileNotFoundError("Set up YahooFantasyLocal/leagues.json first")
    return validate(json.loads(path.read_text(encoding="utf-8-sig"),object_pairs_hook=unique))

def profiles(history=False):
    rows = read(Path(os.environ["LOCALAPPDATA"])/"YahooFantasyLocal"/"leagues.json")
    result = {}
    for code in ("flk","nccu","orca"):
        row = rows[code]
        league, team = row["league_key"], row["team_key"]
        result[code] = (league,team,row["team_count"]) if history else dict(league_key=league,team_key=team)
    return result
