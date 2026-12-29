"""Phase 2.3 / 02 v0.4. Process only the requested run."""
from pathlib import Path
import json
from datetime import date, datetime
import re
import math
import pandas as pd

RAW_DIR = Path("data/raw")
LOAD_MODE = "latest"  # latest / date / run
TARGET_DATE = None    # e.g. "2026-12-08"
TARGET_RUN_ID = None  # e.g. "20261209_152604_219169"
LEAGUES = {
    "flk": {"league_key": "478.l.900001", "team_key": "478.l.900001.t.2"},
    "nccu": {"league_key": "478.l.900002", "team_key": "478.l.900002.t.2"},
    "orca": {"league_key": "478.l.900003", "team_key": "478.l.900003.t.2"},
}
print("Raw directory:", RAW_DIR.resolve())

from datetime import timedelta


WINDOWS = {"7d": "average_lastweek", "14d": "average_biweekly"}

def fields(parts):
    return {k:v for part in parts if isinstance(part, dict) for k,v in part.items()}

def opponent_of(payload, own):
    matches = payload["fantasy_content"]["league"][1]["scoreboard"]["0"]["matchups"]
    found = []
    for i in range(int(matches["count"])):
        match = matches[str(i)]["matchup"]
        teams = match["0"]["teams"]
        keys = [fields(teams[str(j)]["team"][0])["team_key"] for j in range(int(teams["count"]))]
        if own in keys:
            if len(set(keys)) != 2 or len(keys) != 2:
                raise ValueError("Expected a head-to-head matchup")
            found.extend(k for k in keys if k != own)
    if len(found) != 1 or not found[0].startswith(own.rsplit(".t.",1)[0]+".t."):
        raise ValueError(f"Cannot identify unique opponent for {own}")
    return found[0]

def roster_keys(team):
    players = team[1]["roster"]["0"]["players"]
    keys = [fields(players[str(i)]["player"][0])["player_key"] for i in range(int(players["count"]))]
    if not keys or len(keys) != len(set(keys)):
        raise ValueError("Empty or duplicated roster")
    return sorted(keys)

def check_window(team, key, day, window):
    if fields(team[0])["team_key"] != key or team[1]["roster"]["date"] != day:
        raise ValueError("Wrong roster team or date")
    keys = roster_keys(team)
    players = team[1]["roster"]["0"]["players"]
    for i in range(len(keys)):
        body = fields(players[str(i)]["player"][1:])
        if body["player_stats"]["0"]["coverage_type"] != WINDOWS[window]:
            raise ValueError("Wrong roster statistics window")
        if fields(body["selected_position"])["date"] != day:
            raise ValueError("Wrong lineup date")
    return keys

def roster_day(ctx):
    return ctx.get("edit_key") or ctx["current_date"]

NEW = "0.6-lite"
def pages(m):
    return math.ceil(m["fa_max_players"]/m.get("fa_page_size",25))


def read_json(path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def flatten_metadata(items):
    return {k: v for item in items if isinstance(item, dict)
            for k, v in item.items()}


def indexed_items(collection):
    return [collection[k] for k in sorted(
        (k for k in collection if k.isdigit()), key=int)]


def validate_snapshot(folder):
    manifest = read_json(folder / "manifest.json")
    if manifest["version"] not in {"0.4-lite", "0.5-lite", NEW}:
        raise ValueError("Unsupported manifest version: " + str(manifest["version"]))
    if manifest["run_id"] != folder.name or manifest["analysis_date"] != folder.parent.name:
        raise ValueError("Manifest date/run does not match folder")
    analysis_date = manifest["analysis_date"]
    day = date.fromisoformat(analysis_date)
    game = manifest["player_game_date"] if manifest["version"] != "0.4-lite" else analysis_date
    if date.fromisoformat(game) not in {day, day - timedelta(days=1)}:
        raise ValueError("Unexpected player game date")
    datetime.strptime(folder.name, "%Y%m%d_%H%M%S_%f")
    requests = manifest["requests"]
    quality = manifest["quality"]
    endpoints = manifest["endpoints"]
    if not requests or set(requests) != set(endpoints) or set(quality) != set(endpoints):
        raise ValueError("Manifest endpoint/request/quality sets differ")

    # Lite v0.4 uses 25 players per FA page and no suffix for page 1.
    max_players = manifest["fa_max_players"]
    if not isinstance(max_players, int) or max_players <= 0:
        raise ValueError("Invalid FA max players")
    page_count = pages(manifest)
    required = set()
    for league in LEAGUES:
        if manifest["version"] == NEW:
            required.add(league+"_opp_daily_stats")
            if game != analysis_date:
                required.add(league+"_opp_previous_daily_stats")
            required.update(f"{league}_{role}_rolling_{w}" for role in ("my","opponent") for w in WINDOWS)
        if game != analysis_date:
            required.add(f"{league}_previous_daily_stats")
        required.update([f"{league}_scoreboard", f"{league}_daily_stats"])
        for window in ("7d", "14d"):
            group = f"{league}_fa_{window}"
            required.update(group if p == 1 else f"{group}_p{p:02d}"
                            for p in range(1, page_count + 1))
            summary = manifest["fa_summary"][group]
            if not summary["all_pages_valid"] or summary["duplicate_across_pages"] != 0:
                raise ValueError(f"{group}: incomplete or duplicate FA pages")
    if not required <= set(requests):
        raise ValueError(f"Missing required requests: {sorted(required - set(requests))}")

    payloads = {}
    for name, status in requests.items():
        if status != "SUCCESS" or quality[name]["status"] != "PASS":
            raise ValueError(f"{name}: request or quality did not pass")
        payload = read_json(folder / f"{name}.json")
        content = payload["fantasy_content"]
        if content["yahoo:uri"] != "/fantasy/v2/" + endpoints[name]:
            raise ValueError(f"{name}: endpoint mismatch")
        league = name.split("_", 1)[0]
        cfg = LEAGUES[league]
        ctx = manifest["league_context"][league]
        key = ctx["opponent_key"] if "_opp_" in name or "_opponent_" in name else cfg["team_key"]
        if "_rolling_" in name:
            w = name.split("_")[-1]
            if endpoints[name] != f"team/{key}/roster;date={roster_day(ctx)}/players/stats;type={WINDOWS[w]}":
                raise ValueError(f"{name}: incorrect rolling endpoint")
            if check_window(content["team"],key,roster_day(ctx),w) != quality[name]["keys"]:
                raise ValueError(f"{name}: player keys changed")
        elif name.endswith("_daily_stats"):
            team = content["team"]
            roster_keys(team)
            if flatten_metadata(team[0])["team_key"] != key:
                raise ValueError(f"{name}: team mismatch")
            expected = game if name.endswith("_previous_daily_stats") else analysis_date
            uri = f"/fantasy/v2/team/{key}/roster;date={expected}/players/stats;type=date;date={expected}"
            if content["yahoo:uri"] != uri or team[1]["roster"]["date"] != expected or quality[name]["date"] != expected:
                raise ValueError(f"{name}: roster date mismatch")
        else:
            meta = content["league"][0]
            if meta["league_key"] != cfg["league_key"]:
                raise ValueError(f"{name}: league mismatch")
            if meta["current_date"] != ctx["current_date"] or meta["edit_key"] != ctx["edit_key"]:
                raise ValueError(f"{name}: Yahoo date context mismatch")
            if ctx["current_date"] != manifest["yahoo_current_date"]:
                raise ValueError(f"{name}: Yahoo current date mismatch")
            if manifest["version"] == NEW and name.endswith("_scoreboard"):
                if opponent_of(payload,cfg["team_key"]) != ctx["opponent_key"]:
                    raise ValueError(f"{league}: scoreboard opponent mismatch")
            if "_fa_" in name:
                players = content["league"][1]["players"]
                if len(indexed_items(players)) != quality[name]["players"]:
                    raise ValueError(f"{name}: player count mismatch")
        payloads[name] = payload

    # Independently verify FA uniqueness across the base pages.
    for league in LEAGUES:
        for window in ("7d", "14d"):
            group = f"{league}_fa_{window}"
            keys = []
            for page in range(1, page_count + 1):
                name = group if page == 1 else f"{group}_p{page:02d}"
                players = payloads[name]["fantasy_content"]["league"][1]["players"]
                keys.extend(flatten_metadata(p["player"][0])["player_key"]
                            for p in indexed_items(players))
            if len(keys) != len(set(keys)) or len(keys) != manifest["fa_summary"][group]["unique_players"]:
                raise ValueError(f"{group}: FA unique player count mismatch")
    return manifest, payloads


STAT_IDS = {
    "5": "fg_pct", "8": "ft_pct", "10": "three_pm", "12": "pts",
    "15": "reb", "16": "ast", "17": "stl", "18": "blk", "19": "to",
}


def as_number(value):
    if value is None or value in ("-", "", "--"):
        return None
    return float(value)


def split_attempts(value):
    if value is None or value in ("-", "", "--"):
        return None, None
    made, attempts = str(value).split("/")
    return as_number(made), as_number(attempts)


def parse_scoreboard(league, payload, manifest):
    content = payload["fantasy_content"]
    meta, body = content["league"]
    scoreboard = body["scoreboard"]
    matchups = indexed_items(scoreboard["0"]["matchups"])
    rows = []
    for item in matchups:
        matchup = item["matchup"]
        teams = [x["team"] for x in indexed_items(matchup["0"]["teams"])]
        if len(teams) != 2:
            raise ValueError(f"{league}: expected 2 teams per matchup")
        for i, team in enumerate(teams):
            team_meta = flatten_metadata(team[0])
            opp_meta = flatten_metadata(teams[1-i][0])
            team_data = flatten_metadata(team[1:])
            stats = {str(x["stat"]["stat_id"]): x["stat"]["value"]
                     for x in team_data["team_stats"]["stats"]}
            if not set(STAT_IDS) <= set(stats):
                raise ValueError(f"Missing 9-cat stats: {team_meta['team_key']}")
            games = team_data["team_remaining_games"]["total"]
            fgm, fga = split_attempts(stats.get("9004003"))
            ftm, fta = split_attempts(stats.get("9007006"))
            row = {
                "analysis_date": manifest["analysis_date"], "run_id": manifest["run_id"],
                "league": league, "league_key": meta["league_key"],
                "week": int(matchup["week"]), "week_start": matchup["week_start"],
                "week_end": matchup["week_end"], "team_key": team_meta["team_key"],
                "team_name": team_meta["name"], "opponent_key": opp_meta["team_key"],
                "opponent_name": opp_meta["name"],
                "is_my_team": team_meta["team_key"] == LEAGUES[league]["team_key"],
                "remaining_games": int(games["remaining_games"]),
                "completed_games": int(games["completed_games"]),
                "live_games": int(games["live_games"]),
                "roster_adds_used": as_number(team_meta.get("roster_adds", {}).get("value")),
                "fgm": fgm, "fga": fga, "ftm": ftm, "fta": fta,
            }
            row.update({label: as_number(stats[stat_id]) for stat_id, label in STAT_IDS.items()})
            rows.append(row)
    if len(rows) != int(meta["num_teams"]):
        raise ValueError(f"{league}: parsed team count does not match league metadata")
    return rows

def parse_daily_stats(league, payload, manifest):
    team = payload["fantasy_content"]["team"]
    team_meta = flatten_metadata(team[0])
    roster = team[1]["roster"]
    players = roster["0"]["players"]

    rows = []

    for item in indexed_items(players):
        player = item["player"]
        meta = flatten_metadata(player[0])
        body = flatten_metadata(player[1:])

        position = flatten_metadata(
            body["selected_position"]
        )
        daily = body["player_stats"]

        # Validate date
        if not (
            roster["date"]
            == position["date"]
            == daily["0"]["date"]
            == manifest["analysis_date"]
        ):
            raise ValueError(f"{league}: player date mismatch")

        # Extract statistics
        stats = {
            str(x["stat"]["stat_id"]): x["stat"]["value"]
            for x in daily["stats"]
        }

        if not set(STAT_IDS) <= set(stats):
            raise ValueError(
                f"Missing daily stats: {meta['player_key']}"
            )

        fgm, fga = split_attempts(stats.get("9004003"))
        ftm, fta = split_attempts(stats.get("9007006"))

        slot = position["position"]

        row = {
            "analysis_date": manifest["analysis_date"],
            "run_id": manifest["run_id"],
            "league": league,
            "league_key": LEAGUES[league]["league_key"],
            "team_key": team_meta["team_key"],
            "player_key": meta["player_key"],
            "player_name": meta["name"]["full"],
            "nba_team": meta.get("editorial_team_abbr"),
            "selected_position": slot,
            "eligible_positions": ",".join(
                x["position"]
                for x in meta.get("eligible_positions", [])
            ),
            "injury_status": meta.get("status"),
            "injury_note": meta.get("injury_note"),
            "is_active_slot": slot not in ("BN", "IL", "IL+"),
            "fgm": fgm,
            "fga": fga,
            "ftm": ftm,
            "fta": fta,
        }

        row.update({
            label: as_number(stats[stat_id])
            for stat_id, label in STAT_IDS.items()
        })

        row["has_daily_stats"] = any(
            row[c] is not None
            for c in ["fgm", "fga", "ftm", "fta", *STAT_IDS.values()]
        )

        rows.append(row)

    if len(rows) != int(players["count"]):
        raise ValueError(f"{league}: roster player count mismatch")

    return rows



def parse_fa_page(league, window, page, payload, manifest):
    league_meta, body = payload["fantasy_content"]["league"]
    players = body["players"]

    expected_coverage = {
        "7d": "average_lastweek",
        "14d": "average_biweekly"
    }[window]

    rows = []

    for item in indexed_items(players):
        player = item["player"]
        meta = flatten_metadata(player[0])
        daily = flatten_metadata(player[1:])["player_stats"]

        # Validate coverage type
        if daily["0"]["coverage_type"] != expected_coverage:
            raise ValueError(f"{league}: incorrect FA coverage")

        # Extract statistics
        stats = {
            str(x["stat"]["stat_id"]): x["stat"]["value"]
            for x in daily["stats"]
        }

        if not set(STAT_IDS) <= set(stats):
            raise ValueError(
                f"Missing FA stats: {meta['player_key']}"
            )

        fgm, fga = split_attempts(stats.get("9004003"))
        ftm, fta = split_attempts(stats.get("9007006"))

        row = {
            "analysis_date": manifest["analysis_date"],
            "run_id": manifest["run_id"],
            "league": league,
            "league_key": league_meta["league_key"],
            "player_key": meta["player_key"],
            "player_name": meta["name"]["full"],
            "nba_team": meta.get("editorial_team_abbr"),
            "eligible_positions": ",".join(
                x["position"]
                for x in meta.get("eligible_positions", [])
            ),
            "injury_status": meta.get("status"),
            "injury_note": meta.get("injury_note"),
            "window": window,
            "page": page,
            "fgm": fgm,
            "fga": fga,
            "ftm": ftm,
            "fta": fta,
        }

        row.update({
            label: as_number(stats[stat_id])
            for stat_id, label in STAT_IDS.items()
        })

        rows.append(row)

    if len(rows) != int(players["count"]):
        raise ValueError(f"{league}: FA page count mismatch")

    return rows

def display(frame):
    print(frame.shape)

def process(raw):
    snapshot_dir, manifest, raw_payloads = (raw, *validate_snapshot(raw))
    print("[SELECTED]", snapshot_dir)
    print("Analysis date:", manifest["analysis_date"])
    print("Run ID:", manifest["run_id"])
    print("Validated payloads:", len(raw_payloads))
    league_context_df = pd.DataFrame.from_dict(manifest["league_context"], orient="index")
    league_context_df.index.name = "league"
    display(league_context_df)

    team_stats_df = pd.DataFrame([
        row for league in LEAGUES
        for row in parse_scoreboard(league, raw_payloads[f"{league}_scoreboard"], manifest)
    ])

    if team_stats_df.duplicated(["league_key", "team_key"]).any():
        raise ValueError("Duplicate team keys within snapshot")
    if not team_stats_df.groupby("league")["is_my_team"].sum().eq(1).all():
        raise ValueError("Expected exactly one owned team per league")
    for league, frame in team_stats_df.groupby("league"):
        opponents = frame.set_index("team_key")["opponent_key"].to_dict()
        if any(opponents.get(opp) != team for team, opp in opponents.items()):
            raise ValueError(f"{league}: opponent relationship not reciprocal")
    for col in ["fg_pct", "ft_pct"]:
        if not team_stats_df[col].dropna().between(0, 1).all():
            raise ValueError(f"Invalid percentage: {col}")
    for made, attempts in [("fgm", "fga"), ("ftm", "fta")]:
        if (team_stats_df[made] > team_stats_df[attempts]).any() or (team_stats_df[[made, attempts]] < 0).any().any():
            raise ValueError(f"Invalid shooting counts: {made}/{attempts}")
    for col in ["three_pm", "pts", "reb", "ast", "stl", "blk", "to", "remaining_games", "completed_games", "live_games"]:
        if (team_stats_df[col] < 0).any():
            raise ValueError(f"Negative count: {col}")

    print("[PASS] Team Stats shape:", team_stats_df.shape)
    display(team_stats_df.groupby("league").size().rename("teams"))
    preview_cols = ["league", "team_name", "opponent_name", "remaining_games", *STAT_IDS.values()]
    display(team_stats_df.loc[team_stats_df["is_my_team"], preview_cols])

    game_date = manifest.get("player_game_date", manifest["analysis_date"])
    suffix = "_daily_stats" if game_date == manifest["analysis_date"] else "_previous_daily_stats"
    daily_sources = {l: l + suffix + ".json" for l in LEAGUES}

    enriched = manifest["version"] == NEW
    roles = {"my": "", "opponent": "_opp"} if enriched else {"my": ""}
    team_names = team_stats_df.set_index("team_key")["team_name"].to_dict()
    import league_rosters
    extra = manifest.get("league_rosters", {})
    def build_daily(day, key_suffix):
        records = [
            dict(row, team_role=role, team_name=team_names[row["team_key"]]) for league in LEAGUES
            for role, prefix in roles.items()
            for row in parse_daily_stats(league, raw_payloads[league + prefix + key_suffix],
                                         dict(manifest, analysis_date=day))
        ]
        for league, keys in extra.items():
            for key in keys:
                payload = league_rosters.read(snapshot_dir,key,day)
                for row in parse_daily_stats(league,payload,dict(manifest,analysis_date=day)):
                    records.append(dict(row,team_role="other",team_name=team_names[key]))
        return pd.DataFrame(records)

    roster_snapshot_df = build_daily(manifest["analysis_date"], "_daily_stats")
    player_daily_df = build_daily(game_date, suffix)
    player_daily_df["snapshot_date"] = manifest["analysis_date"]
    print("Player game date:", game_date, "| Roster snapshot:", manifest["analysis_date"])
    activity_cols = ["fga","fta","three_pm","pts","reb","ast","stl","blk","to"]
    activity = player_daily_df[activity_cols].apply(pd.to_numeric).gt(0).any(axis=1)
    counts = activity.groupby([player_daily_df["team_role"],player_daily_df["league"]]).sum()
    coverage = counts.loc["my"].astype(int).to_dict()
    role_counts = {r:counts.loc[r].astype(int).to_dict() for r in roles}
    if extra:
        role_counts["other"] = counts.loc["other"].astype(int).to_dict()
    print("Activity by team:", role_counts)
    print("Nonzero lines:", coverage)
    if not any(coverage.values()):
        print("[WARNING] No nonzero stats. Check schedule or rerun 01 v0.6-lite.")
    elif not all(coverage.values()):
        print("[CHECK] Some leagues have no activity. A team may have no games.")
    if not team_stats_df.eval("week_start <= @game_date <= week_end", engine="python").all():
        print("[WARNING] Player date outside the scoreboard week.")

    # Validate unique player records
    if player_daily_df.duplicated(
        ["league_key", "team_key", "player_key"]
    ).any():
        raise ValueError("Duplicate roster player keys")

    # Validate percentages
    for col in ["fg_pct", "ft_pct"]:
        if not player_daily_df[col].dropna().between(0, 1).all():
            raise ValueError(f"Invalid percentage: {col}")

    # Validate shooting attempts
    for made, attempts in [("fgm", "fga"), ("ftm", "fta")]:
        if (
            (player_daily_df[made] > player_daily_df[attempts]).any()
            or (player_daily_df[[made, attempts]] < 0).any().any()
        ):
            raise ValueError(f"Invalid shooting counts: {made}/{attempts}")

    # Validate counting stats
    for col in ["three_pm", "pts", "reb", "ast", "stl", "blk", "to"]:
        if (player_daily_df[col] < 0).any():
            raise ValueError(f"Negative count: {col}")

    print("[PASS] Daily Player Stats shape:", player_daily_df.shape)

    # Summary by league
    display(
        player_daily_df.groupby(["league","team_role"])["has_daily_stats"]
        .agg(roster_players="size", with_stats="sum")
    )

    # Show active players with daily stats
    preview_cols = [
        "league",
        "team_role", "player_name",
        "selected_position",
        "fgm", "fga", "ftm", "fta",
        *STAT_IDS.values()
    ]

    display(
        player_daily_df.loc[
            player_daily_df["has_daily_stats"]
            & player_daily_df["is_active_slot"],
            preview_cols
        ]
    )




    # 1. Collect all FA pages

    fa_rows = []
    page_count = pages(manifest)

    for league in LEAGUES:
        for window in ("7d", "14d"):
            group = f"{league}_fa_{window}"

            for page in range(1, page_count + 1):
                name = group if page == 1 else f"{group}_p{page:02d}"

                fa_rows.extend(
                    parse_fa_page(
                        league, window, page,
                        raw_payloads[name], manifest
                    )
                )

    fa_stats_df = pd.DataFrame(fa_rows)

    # 2. Data validation

    keys = ["league_key", "player_key"]

    if fa_stats_df.duplicated(keys + ["window"]).any():
        raise ValueError("Duplicate FA players within a window")

    for (league, window), frame in fa_stats_df.groupby(
        ["league", "window"]
    ):
        expected = manifest["fa_summary"][
            f"{league}_fa_{window}"
        ]["unique_players"]

        if len(frame) != expected:
            raise ValueError(f"{league}/{window}: FA count mismatch")

    for col in ["fg_pct", "ft_pct"]:
        if not fa_stats_df[col].dropna().between(0, 1).all():
            raise ValueError(f"Invalid percentage: {col}")

    stat_cols = [
        "fgm", "fga", "ftm", "fta",
        *STAT_IDS.values()
    ]

    for col in stat_cols:
        if not fa_stats_df[col].dropna().map(
            lambda v: math.isfinite(v) and v >= 0
        ).all():
            raise ValueError(f"Invalid FA statistic: {col}")

    for made, attempts in [("fgm", "fga"), ("ftm", "fta")]:
        if (fa_stats_df[made] > fa_stats_df[attempts]).any():
            raise ValueError(f"Invalid shooting counts: {made}/{attempts}")

    # 3. Prepare player metadata

    meta_cols = [
        "analysis_date", "run_id", "league",
        "player_name", "nba_team", "eligible_positions",
        "injury_status", "injury_note"
    ]

    fa_meta = fa_stats_df[
        keys + meta_cols
    ].drop_duplicates(keys)

    # 4. Prepare 7D and 14D statistics

    def window_stats(window):
        return fa_stats_df.loc[
            fa_stats_df["window"].eq(window),
            keys + stat_cols
        ].rename(columns={
            c: f"{c}_{window}" for c in stat_cols
        })

    fa_7d_df = window_stats("7d")
    fa_14d_df = window_stats("14d")

    # 5. Merge 7D and 14D

    fa_comparison_df = fa_meta.merge(
        fa_7d_df.merge(
            fa_14d_df,
            on=keys,
            how="outer",
            validate="one_to_one",
            indicator="window_match"
        ),
        on=keys,
        validate="one_to_one"
    )

    # 6. Display results

    print("[PASS] FA Stats shape:", fa_stats_df.shape)
    print("[PASS] FA Comparison shape:", fa_comparison_df.shape)

    display(
        fa_stats_df.groupby(["league", "window"])
        .size().unstack()
    )

    display(
        fa_comparison_df.groupby(
            ["league", "window_match"],
            observed=True
        ).size()
    )

    preview_cols = [
        "league", "player_name", "nba_team",
        "pts_7d", "pts_14d",
        "reb_7d", "reb_14d",
        "stl_7d", "stl_14d",
        "blk_7d", "blk_14d"
    ]

    display(fa_comparison_df[preview_cols].head(10))


    def rolling_rows():
        for league,cfg in LEAGUES.items():
            ctx = manifest["league_context"][league]
            targets = [("my",cfg["team_key"]),("opponent",ctx["opponent_key"])]
            targets.extend(("other",key) for key in extra.get(league,[]))
            for role,key in targets:
                for w in WINDOWS:
                    payload = (league_rosters.read(snapshot_dir,key,w) if role=="other"
                               else raw_payloads[f"{league}_{role}_rolling_{w}"])
                    team = payload["fantasy_content"]["team"]
                    if team[1]["roster"]["date"] != roster_day(ctx):
                        raise ValueError("Rolling date mismatch")
                    players = team[1]["roster"]["0"]["players"]
                    slots = {fields(p["player"][0])["player_key"]:
                             fields(fields(p["player"][1:])["selected_position"])["position"]
                             for p in indexed_items(players)}
                    # Use the same Yahoo statistic parser as the FA pool.
                    view = {"fantasy_content":{"league":[cfg,{"players":players}]}}
                    for row in parse_fa_page(league,w,1,view,manifest):
                        row.pop("page")
                        slot = slots[row["player_key"]]
                        yield dict(row,team_role=role,team_key=key,team_name=team_names[key],
                                   roster_date=roster_day(ctx), stats_as_of=ctx["current_date"],
                                   selected_position=slot,is_active_slot=slot not in ("BN","IL","IL+"))

    if enriched:
        rolling_df = pd.DataFrame(rolling_rows())
        if rolling_df.duplicated(["league_key","player_key","window"]).any():
            raise ValueError("Duplicate ownership within league/window")
        if not rolling_df.groupby(["league_key","team_key","player_key"])["window"].nunique().eq(2).all():
            raise ValueError("7d and 14d rosters differ. Rerun 01.")
        for col in stat_cols:
            if not rolling_df[col].dropna().map(lambda v: math.isfinite(v) and 0 <= v and
                    (col not in ("fg_pct","ft_pct") or v <= 1)).all():
                raise ValueError(f"Invalid rolling {col}")
        display(rolling_df.groupby(["league","team_role","roster_date","window"]).size().unstack())
    else:
        print("Legacy snapshot: my team only. No rolling stats.")


    PROCESSED_DIR = Path("data/processed")

    processed_dir = (
        PROCESSED_DIR
        / manifest["analysis_date"]
        / manifest["run_id"]
    )

    processed_dir.mkdir(parents=True, exist_ok=True)

    # 1. Register processed datasets

    datasets = {
        "team_stats": team_stats_df,
        "player_daily": player_daily_df,
        "roster_snapshot": roster_snapshot_df,
        "fa_stats": fa_stats_df,
        "fa_comparison": fa_comparison_df
    }

    if enriched:
        datasets["rostered_player_stats"] = rolling_df

    import player_history
    if enriched:
        datasets.update(player_history.process_history(snapshot_dir, manifest, fa_stats_df, rolling_df))
    # 2. Initialize processing manifest

    processing_manifest = {
        "processing_version": "0.4.2", "phase":"2.3",
        "team_roles":list(role_counts), "activity_by_role":role_counts,
        "opponent_daily_sources": {l:l+"_opp"+suffix+".json" for l in LEAGUES} if enriched else {},
        "rolling_roster_dates": {l:roster_day(manifest["league_context"][l]) for l in LEAGUES} if enriched else {},
        "source_version": manifest["version"],
        "analysis_date": manifest["analysis_date"],
        "run_id": manifest["run_id"],
        "source_snapshot": snapshot_dir.as_posix(),
        "processed_at": datetime.now().astimezone().isoformat(),
        "league_context": manifest["league_context"],
        "player_game_date": game_date,
        "daily_sources": daily_sources,
        "nonzero_lines": coverage,
        "datasets": {}
    }

    # Remove old completion marker before rewriting
    manifest_path = processed_dir / "processing_manifest.json"
    manifest_path.unlink(missing_ok=True)

    # 3. Export and validate datasets

    for name, df in datasets.items():

        file_path = processed_dir / f"{name}.csv"

        df.to_csv(
            file_path,
            index=False,
            encoding="utf-8-sig"
        )

        # Read back to verify shape
        check_df = pd.read_csv(file_path)

        if check_df.shape != df.shape:
            raise ValueError(f"Export shape mismatch: {name}")

        if list(check_df.columns) != list(df.columns):
            raise ValueError(f"Export columns mismatch: {name}")

        processing_manifest["datasets"][name] = {
            "filename": file_path.name,
            "rows": len(df),
            "columns": len(df.columns),
            "status": "CHECK" if name == "player_daily" and not any(coverage.values()) else "PASS"
        }

        print(f"[SAVED] {file_path.name}: {df.shape}")

    # 4. Save processing manifest last

    manifest_path.write_text(
        json.dumps(
            processing_manifest,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("[SAVED] processing_manifest.json")
    print("Data Processing Complete", "OK" if any(coverage.values()) else "CHECK DAILY STATS")
    print("Output directory:", processed_dir)


    return processed_dir
