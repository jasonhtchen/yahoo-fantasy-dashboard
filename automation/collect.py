"""Phase 2.3 / 01 v0.7. OAuth handled by auth.py."""

import json

from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from getpass import getpass

BASE_URL = "https://fantasysports.yahooapis.com/fantasy/v2"

GAME_KEY = "478"

LEAGUES = {
    "flk": {
        "league_key": "478.l.900001",
        "team_key": "478.l.900001.t.2"
    },
    "nccu": {
        "league_key": "478.l.900002",
        "team_key": "478.l.900002.t.2"
    },
    "orca": {
        "league_key": "478.l.900003",
        "team_key": "478.l.900003.t.2"
    }
}

# v0.4 Lite: keep the existing registry and fetch/save workflow.
FA_PAGE_SIZE = 25
FA_MAX_PLAYERS = 100
# Optional: target categories in BOTH stat windows (same 7D sort).
# Enable when the general FA pool is insufficient for streaming.
COLLECT_CATEGORY_FA = False
CATEGORY_SORTS = {
    "flk": {"reb": "15", "ast": "16"},
    "nccu": {"reb": "15", "stl": "17"},
    "orca": {"blk": "18"},
}

def collect(fetch_yahoo_data):
    roster_date = datetime.now(
        ZoneInfo("America/Los_Angeles")
    ).date()

    # None: use Yahoo current_date after the first scoreboard request.
    # To analyze a specific completed game date, set e.g. "2026-12-06".
    ANALYSIS_DATE_OVERRIDE = None
    custom_date = (
        datetime.strptime(ANALYSIS_DATE_OVERRIDE, "%Y-%m-%d").date()
        if ANALYSIS_DATE_OVERRIDE else roster_date
    )

    print("US Roster Date:", roster_date)
    print("Provisional Analysis Date:", custom_date)

    data = fetch_yahoo_data(
        f"league/{LEAGUES['flk']['league_key']}/scoreboard"
    )

    league_meta = data["fantasy_content"]["league"][0]
    current_week = league_meta["current_week"]
    yahoo_current_date = datetime.strptime(
        league_meta["current_date"], "%Y-%m-%d"
    ).date()

    custom_date = (
        datetime.strptime(ANALYSIS_DATE_OVERRIDE, "%Y-%m-%d").date()
        if ANALYSIS_DATE_OVERRIDE else yahoo_current_date
    )

    print("Current Fantasy Week:", current_week)
    print("Yahoo Current Date:", yahoo_current_date)
    print("Analysis Date:", custom_date)
    print("Note: Yahoo date does not verify all NBA games are final.")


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

    base_endpoints = {}
    fa_groups = {}

    if FA_MAX_PLAYERS <= 0 or not 1 <= FA_PAGE_SIZE <= 25:
        raise ValueError("Use FA_MAX_PLAYERS > 0 and FA_PAGE_SIZE between 1 and 25")

    for name, config in LEAGUES.items():

        league = config["league_key"]
        team = config["team_key"]

        base_endpoints[f"{name}_scoreboard"] = (
            f"league/{league}/scoreboard"
        )

        base_endpoints[f"{name}_daily_stats"] = (
            f"team/{team}/roster;date={custom_date}"
            f"/players/stats;type=date;date={custom_date}"
        )

        for window, stats_type in {
            "7d": "average_lastweek",
            "14d": "average_biweekly"
        }.items():

            group = f"{name}_fa_{window}"
            fa_groups[group] = []

            for start in range(0, FA_MAX_PLAYERS, FA_PAGE_SIZE):
                count = min(FA_PAGE_SIZE, FA_MAX_PLAYERS - start)
                page = start // FA_PAGE_SIZE + 1
                # Keep the original filename for page 1.
                key = group if page == 1 else f"{group}_p{page:02d}"
                base_endpoints[key] = (
                    f"league/{league}/players;status=FA"
                    f";sort=AR;sort_type=lastweek;start={start};count={count}"
                    f"/stats;type={stats_type}"
                )
                fa_groups[group].append(key)

            if COLLECT_CATEGORY_FA:
                for label, stat_id in CATEGORY_SORTS[name].items():
                    key = f"{group}_{label}"
                    base_endpoints[key] = (
                        f"league/{league}/players;status=FA"
                        f";sort={stat_id};sort_type=lastweek;start=0;count=25"
                        f"/stats;type={stats_type}"
                    )
                    fa_groups[key] = [key]

    print("Base endpoints (before opponent and rolling stats):", len(base_endpoints))


    run_id = datetime.now(
        ZoneInfo("Asia/Taipei")
    ).strftime("%Y%m%d_%H%M%S_%f")

    output_dir = Path("data/raw") / str(custom_date) / run_id
    output_dir.mkdir(parents=True, exist_ok=True)

    results = {}
    quality = {}
    fa_keys = {}
    league_context = {}

    def has_activity(stats):
        for item in stats["stats"]:
            field = item["stat"]
            if str(field["stat_id"]) in {"9004003","9007006","10","12","15","16","17","18","19"}:
                for val in str(field.get("value")).split("/"):
                    if val not in ("None", "-", "--", "") and float(val) > 0:
                        return True
        return False


    def collection_requests():
        yield from base_endpoints.items()
        for league, cfg in LEAGUES.items():
            ctx = league_context[league]
            opp = ctx["opponent_key"]
            yield (league+"_opp_daily_stats",
                   f"team/{opp}/roster;date={custom_date}/players/stats;type=date;date={custom_date}")
            for role, key in (("my",cfg["team_key"]), ("opponent",opp)):
                for window, kind in WINDOWS.items():
                    yield (f"{league}_{role}_rolling_{window}",
                           f"team/{key}/roster;date={roster_day(ctx)}/players/stats;type={kind}")
        checks = [quality.get(l + prefix + "_daily_stats", {}) for l in LEAGUES for prefix in ("","_opp")]
        if not all(c.get("status") == "PASS" for c in checks):
            raise RuntimeError("Incomplete daily roster. Fix 01 and rerun.")
        if ANALYSIS_DATE_OVERRIDE or any(c["active_lines"] for c in checks):
            return
        prior = custom_date - timedelta(days=1)
        print(f"[ROLLOVER] No activity on {custom_date}. Fetching {prior} for all leagues.")
        for league, cfg in LEAGUES.items():
            opp = league_context[league]["opponent_key"]
            yield (f"{league}_opp_previous_daily_stats",
                   f"team/{opp}/roster;date={prior}/players/stats;type=date;date={prior}")
            yield (f"{league}_previous_daily_stats",
                   f"team/{cfg['team_key']}/roster;date={prior}/players/stats;type=date;date={prior}")


    endpoints = dict(base_endpoints)
    game_date = custom_date
    for name, endpoint in collection_requests():
        endpoints[name] = endpoint
        expected_day = custom_date
        if name.endswith("_previous_daily_stats"):
            expected_day = game_date = custom_date - timedelta(days=1)


        try:
            data = fetch_yahoo_data(endpoint)
            file_path = output_dir / f"{name}.json"

            # Preserve the raw Yahoo response, even if a quality check warns.
            file_path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8"
            )
            results[name] = "SUCCESS"
            print(f"[SUCCESS] {name}")

        except Exception as e:
            results[name] = "FAILED"
            quality[name] = {"status": "FAILED", "error": str(e)}
            print(f"[FAILED] {name}: {e}")
            raise RuntimeError(f"{name} failed: {e}") from e
        # Small structural checks, not a streaming readiness model.
        try:
            content = data["fantasy_content"]
            lg = name.split("_", 1)[0]
            cfg = LEAGUES[lg]

            if name.endswith("_scoreboard"):
                meta = content["league"][0]
                if meta["league_key"] != cfg["league_key"]:
                    raise ValueError("League key mismatch")
                if meta["current_date"] != str(yahoo_current_date):
                    raise ValueError("Yahoo current_date changed during collection")
                league_context[name.split("_", 1)[0]] = {
                    "current_date": meta["current_date"],
                    "edit_key": meta.get("edit_key"),
                    "opponent_key": opponent_of(data, cfg["team_key"])
                }
                quality[name] = {"status": "PASS"}

            elif "_rolling_" in name:
                _, role, _, window = name.split("_")
                ctx = league_context[lg]
                key = cfg["team_key"] if role == "my" else ctx["opponent_key"]
                keys = check_window(content["team"], key, roster_day(ctx), window)
                if window == "14d" and quality[name.replace("14d","7d")]["keys"] != keys:
                    raise ValueError("Roster changed during collection. Rerun 01.")
                quality[name] = {"status":"PASS", "keys":keys, "date":roster_day(ctx)}
            elif name.endswith("_daily_stats"):
                team = content["team"]
                meta = {k: v for item in team[0] if isinstance(item, dict)
                        for k, v in item.items()}
                roster = team[1]["roster"]
                roster_keys(team)
                expected_key = league_context[lg]["opponent_key"] if "_opp_" in name else cfg["team_key"]
                if meta["team_key"] != expected_key:
                    raise ValueError("Team key mismatch")
                if roster["date"] != str(expected_day):
                    raise ValueError("Roster date mismatch")
                active_lines = 0
                players = roster["0"]["players"]
                for i in range(int(players["count"])):
                    parts = players[str(i)]["player"]
                    stats = next((x["player_stats"] for x in parts[1:]
                                  if isinstance(x, dict) and "player_stats" in x), None)
                    if not stats or stats.get("0", {}).get("date") != str(expected_day):
                        raise ValueError("Player stats date missing or mismatched")
                    active_lines += int(has_activity(stats))
                quality[name] = {"status": "PASS", "date": roster["date"], "active_lines": active_lines}

            else:
                meta, collection = content["league"]
                if meta["league_key"] != cfg["league_key"]:
                    raise ValueError("League key mismatch")
                if meta["current_date"] != str(yahoo_current_date):
                    raise ValueError("FA snapshot date differs from scoreboard")
                players = collection["players"]
                count = int(players["count"])
                expected_window = ("average_lastweek" if "_fa_7d" in name
                                   else "average_biweekly")
                keys = []
                for i in range(count):
                    parts = players[str(i)]["player"]
                    player_meta = {k: v for item in parts[0]
                                   if isinstance(item, dict) for k, v in item.items()}
                    stats = next((x["player_stats"] for x in parts[1:]
                                  if isinstance(x, dict) and "player_stats" in x), None)
                    if not stats or stats.get("0", {}).get("coverage_type") != expected_window:
                        raise ValueError("FA statistics window mismatch")
                    keys.append(player_meta["player_key"])
                if len(set(keys)) != count:
                    raise ValueError("Duplicate player keys within page")
                fa_keys[name] = keys
                quality[name] = {"status": "PASS", "players": count}

        except (KeyError, ValueError, TypeError, IndexError) as e:
            quality[name] = {"status": "WARNING", "error": str(e)}
            print(f"[WARNING] {name}: {e}")

    success_count = sum(status == "SUCCESS" for status in results.values())
    print(f"\nCompleted: {success_count}/{len(endpoints)}")
    print(f"Saved to: {output_dir.resolve()}")

    # Summarize observed coverage without claiming the full market is collected.
    fa_summary = {}
    for group, pages in fa_groups.items():
        keys = [key for page in pages for key in fa_keys.get(page, [])]
        all_pages_valid = all(quality.get(page, {}).get("status") == "PASS"
                              for page in pages)
        fa_summary[group] = {
            "unique_players": len(set(keys)),
            "duplicate_across_pages": len(keys) - len(set(keys)),
            "all_pages_valid": all_pages_valid,
        }

    print("\nDATA QUALITY REPORT")
    for name in LEAGUES:
        daily = quality.get(f"{name}_daily_stats", {}).get("status", "NOT RUN")
        print(name.upper(), "| Daily date:", daily)
        for window in ("7d", "14d"):
            prefix = f"{name}_fa_{window}"
            pages = [p for group, items in fa_groups.items()
                     if group == prefix or group.startswith(prefix + "_")
                     for p in items]
            unique = {key for p in pages for key in fa_keys.get(p, [])}
            base = fa_summary[prefix]
            print(f"  FA {window}: {len(unique)} unique | general pages valid:"
                  f" {base['all_pages_valid']} | general duplicates:"
                  f" {base['duplicate_across_pages']}")
    print("Collection quality only: game final status, live FA eligibility, "
          "schedule and lineup eligibility are not verified.")

    suffix = "_previous_daily_stats" if game_date != custom_date else "_daily_stats"
    print("Snapshot:", custom_date, "| Player game date:", game_date)
    if set(results) != set(endpoints) or any(q["status"] != "PASS" for q in quality.values()):
        raise RuntimeError("Incomplete collection. Do not run 02 until 01 succeeds.")
    for league in LEAGUES:
        print(league, "nonzero player lines:", quality[league + suffix]["active_lines"])
    if not any(quality[l + suffix]["active_lines"] for l in LEAGUES):
        print("[CHECK] No activity on selected game date. Check for rest day or delayed stats.")
    manifest = {
        "player_game_date": str(game_date),
        "version": "0.6-lite",
        "run_id": run_id,
        "analysis_date": str(custom_date),
        "yahoo_current_date": str(yahoo_current_date),
        "league_context": league_context,
        "requests": results,
        "quality": quality,
        "fa_summary": fa_summary,
        "endpoints": endpoints,
        "fa_max_players": FA_MAX_PLAYERS, "fa_page_size": FA_PAGE_SIZE,
        "category_fa_enabled": COLLECT_CATEGORY_FA
    }
    import player_history
    import league_rosters
    manifest["collector_version"] = "freeze-0.6"
    manifest["extra_player_keys"] = league_rosters.expand(
        output_dir,manifest,fetch_yahoo_data,WINDOWS,check_window,roster_keys)
    manifest["nba_history"] = player_history.collect_sources(output_dir, manifest, fetch_yahoo_data, fa_keys)
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    return output_dir
