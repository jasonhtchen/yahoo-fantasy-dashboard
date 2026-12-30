# SQLite schema and join guide

[Overview](../README.md) · [Architecture](architecture.md) · [All tables and views](dictionary.md)

The v0.9 offline fixture generates **30 tables and 15 views**. It uses synthetic responses. An existing live warehouse can include additional objects from earlier migrations. These diagrams select the keys needed to answer common questions.

## 1. Which teams played each week?

The diagram follows declared SQLite foreign keys. A column marked PK and FK participates in both constraints. The two columns `league_key` and `week` together identify a league week. The two team columns in the schedule are comparison endpoints.

```mermaid
erDiagram
    leagues ||--o{ teams : includes
    leagues ||--o{ week_state : tracks
    week_state ||--o{ team_weekly : groups
    teams ||--o{ team_weekly : records
    week_state ||--o{ matchup_schedule : schedules
    leagues {
        TEXT league_key PK
        TEXT league UK
        INTEGER num_teams
    }
    teams {
        TEXT team_key PK
        TEXT league_key FK
    }
    week_state {
        TEXT league_key PK, FK
        INTEGER week PK
        TEXT state
    }
    team_weekly {
        TEXT league_key PK, FK
        INTEGER week PK, FK
        TEXT team_key PK, FK
        INTEGER pts
    }
    matchup_schedule {
        TEXT league_key PK, FK
        INTEGER week PK, FK
        TEXT team_a PK
        TEXT team_b
    }
```

## 2. Which players belong to a team in a given run?

These are **logical joins** checked or used by application code. The PK markers describe actual primary keys. The lines do not imply additional SQLite foreign keys. The roster and game-day populations can differ. A feature row may also describe a free agent.

```mermaid
erDiagram
    pipeline_runs ||..o{ team_daily_snapshot : records
    team_daily_snapshot ||..o{ roster_snapshot : lists
    roster_snapshot |o..o{ player_features : matches
    pipeline_runs ||..o{ quality_report : checks
    pipeline_runs {
        TEXT run_id PK
        TEXT analysis_date
        TEXT player_game_date
    }
    team_daily_snapshot {
        TEXT run_id PK
        TEXT league_key PK
        TEXT team_key PK
    }
    roster_snapshot {
        TEXT run_id PK
        TEXT league_key PK
        TEXT player_key PK
        TEXT team_key
    }
    player_features {
        TEXT run_id PK
        TEXT league_key PK
        TEXT player_key PK
        TEXT window PK
    }
    quality_report {
        TEXT run_id PK
        TEXT item PK
        TEXT status
    }
```

Use the snapshot date for roster context and `player_game_date` for daily performance. In this pipeline, `player_daily.analysis_date` stores the game date. Join by batch and identifiers rather than equating those dates.

### Example · Measure seven-day feature coverage

The window condition belongs in the left join. This keeps rostered players with no matching feature row in the denominator. A zero-point performance still counts as observed.

```sql
SELECT r.league, COUNT(*) AS roster_rows,
       COUNT(f.pts) AS observed_pts,
       COUNT(*) - COUNT(f.pts) AS missing_pts
FROM latest_roster_snapshot AS r
LEFT JOIN latest_player_features AS f
  ON f.run_id = r.run_id AND f.league_key = r.league_key
 AND f.player_key = r.player_key AND f.window = '7d'
GROUP BY r.league;
```

## 3. Are the comparisons complete?

`matchup_schedule` stores actual matchups. `all_play_matchups` evaluates every unordered pair inside each league. Its logical key is the run, league, week, phase and both teams. Check the live phase separately from final weeks. A complete pair count can include undecided comparisons.

```sql
SELECT l.league, a.week,
       l.num_teams * (l.num_teams - 1) / 2 AS expected_pairs,
       COUNT(*) AS actual_pairs,
       SUM(CASE WHEN a.result_a = 'U' THEN 1 ELSE 0 END) AS unresolved
FROM all_play_matchups AS a
JOIN leagues AS l USING (league_key)
WHERE a.phase = 'live'
GROUP BY a.run_id, l.league_key, a.week
ORDER BY l.num_teams;
```

| Teams | Expected pairs |
| ---: | ---: |
| 10 | 45 |
| 12 | 66 |
| 14 | 91 |
| **36 across three leagues** | **202** |

## 4. Did both trade scans succeed?

Each league has one pending scan and one recent scan per run. Inspect the status first. For player details, join the corresponding header and child rows on **both** `run_id` and `transaction_key`. The ordinal identifies a player movement within a transaction.

```mermaid
erDiagram
    pipeline_runs ||..o{ trade_scan_status : checks
    pipeline_runs ||..o{ trade_proposals : observes
    pipeline_runs ||..o{ league_transactions : captures
    trade_proposals ||..o{ trade_players : includes
    league_transactions ||..o{ transaction_players : includes
```

```sql
SELECT kind, result, COUNT(*) AS scans, SUM(records) AS records_seen
FROM trade_scan_status
GROUP BY run_id, kind, result;
```

These examples target the delivery snapshot. To query a multi-run warehouse, explicitly select a run before aggregating. See the [dictionary](dictionary.md) for columns and key order.
