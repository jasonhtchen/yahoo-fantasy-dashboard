# Yahoo Fantasy Basketball Analytics Pipeline

[![Offline Tests](https://github.com/jasonhtchen/yahoo-fantasy-dashboard/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/jasonhtchen/yahoo-fantasy-dashboard/actions/workflows/tests.yml)

I manage one team in each of three Yahoo Fantasy Basketball leagues. I built this pipeline to answer a question the weekly scoreboard leaves open. **Did I lose because my roster was weak, or because I faced an unusually strong opponent?**

The current release produces a validated SQLite snapshot for analysis. An interactive dashboard is planned for a future release.

[Architecture](#system-architecture) ·
[Data Model](#data-model) ·
[Quick Start](#try-it-offline) ·
[Roadmap](#product-roadmap) ·
[Release History](#release-history)

## What one loss can hide

**All-Play** compares my weekly totals with every other team in the league. In this example, I lost four categories to five against my scheduled opponent. The same numbers would have beaten all eight other teams.

![All-Play example showing a 4–5 loss in the scheduled matchup and an 8–1 record against the full league](docs/images/all-play-example.png)

*Illustrative report using synthetic data and the [All-Play calculations](automation/descriptive.py). The 4–5 score counts categories. The 8–1 record counts matchups.*

## Impact on my roster decisions

An 8–1 All-Play week gives me a reason to pause before dropping a player. I check whether a weak category persists across several weeks before making a change.

| Decision | How I use the results |
| --- | --- |
| Where does my team need help? | I track All-Play records and league ranks in each category across weeks. If I consistently rank near the bottom in rebounds, I know where to look for an upgrade, even after a win. |
| Should I hold or drop a player? | I compare his recent production with his longer-term averages and check which categories I would lose by cutting him. A scoring slump matters less if he still supplies the blocks I need. |
| Which free agent should I add? | I compare available players with the player I would drop. If rebounds are close, I look for a rebounding gain and check what it might cost me in free throw percentage. |
| When should I make the move? | I start with the first date the league lets me use a pickup. Then I check the remaining schedule against open lineup slots and count how many extra starts the swap would actually give me. |

NBA schedule coverage can be incomplete. I verify game dates and lineup eligibility in Yahoo before making a move.

## How it works

The Windows-first Python pipeline turns daily rosters, historical box scores and transactions into a queryable SQLite snapshot. This release focuses on descriptive analysis. Yahoo access is read-only. Lineup changes, player acquisitions, trade submissions and win predictions are outside the scope of this release.

[Architecture and troubleshooting](docs/architecture.md) · [ER diagrams and SQL examples](docs/schema.md) · [SQLite data dictionary](docs/dictionary.md)

## How to read the team names

I named each league profile after the team I manage. The lowercase codes appear in configuration files, Python code and SQL results.

| Profile code | My team | Teams in its league | All-Play pairs per week |
| --- | --- | ---: | ---: |
| `flk` | Foul Line King | 10 | 45 |
| `nccu` | NCCU Griffins | 12 | 66 |
| `orca` | Orca Runners | 14 | 91 |

For example, `WHERE league = 'orca'` in `latest_roster_snapshot` selects roster rows for the entire 14-team league. To narrow the result to Orca Runners, also filter by the configured `team_key`. The profile code is a local label. Yahoo identifies the league and the team separately through `league_key` and `team_key`.

Orca Runners has 13 possible opponents. Counting each pair once across that league gives 14 × 13 ÷ 2 = 91 comparisons. The three leagues together produce **202 comparisons across 36 teams** per weekly snapshot.

## System architecture

The Python pipeline combines daily roster data with weekly history. Analysts query a validated copy while the warehouse continues to receive updates.

```mermaid
flowchart TD
    schedule["Windows Task Scheduler"] --> job["Python pipeline"]
    config["Local OAuth and league settings"] --> job
    job --> collect["Collect and validate responses"]
    yahoo["Yahoo Fantasy API"] --> collect
    nba["NBA game logs or cached history"] --> features["Build player features"]
    collect --> batch["Raw JSON to CSV and manifest"]
    batch --> db[("SQLite warehouse")]
    features --> db
    yahoo --> weekly["Weekly sync and trade scans"]
    weekly --> db
    db --> metrics["Compute All-Play and category ranks"]
    metrics --> qa{"Coverage and integrity checks"}
    qa -->|Pass or warn| snap[("Validated SQLite snapshot")]
    qa -->|Fail| keep["Keep previous delivery"]
    snap --> analysis["Read-only SQL analysis"]
    snap -.-> sync["Optional Drive sync task"]
    classDef store fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef guard fill:#fef3c7,stroke:#b45309,color:#451a03
    class db,snap store
    class qa,keep guard
```

## Sequence diagram

Follow one scheduled run from top to bottom. A warning can accompany a new delivery. If the job fails before it replaces the file, readers still see the previous snapshot. Check the run ID and timestamp before using it.

```mermaid
sequenceDiagram
    participant Job as Python job
    participant API as Yahoo Fantasy
    participant DB as Warehouse
    participant File as Local snapshot
    participant Sync as Drive sync task
    Job->>API: Request league and player data
    API-->>Job: Return league-specific responses
    Job->>Job: Validate dates and transform raw files
    Job->>DB: Sync weekly history and load the daily batch
    Job->>DB: Store trade scans and build All-Play
    Job->>Job: Evaluate coverage and record warnings
    alt Checks allow delivery
        DB-->>Job: SQLite backup
        Job->>Job: Filter and validate temporary copy
        Job->>File: Replace previous snapshot
    else Hard failure before replacement
        Job->>Job: Report failure and retain previous file
    end
    opt Independent polling when configured
        Sync->>File: Check snapshot identity and integrity
        File-->>Sync: Return last completed delivery
        Sync->>Sync: Copy only a newer validated snapshot
    end
```

The optional Google Drive task runs independently. A successful local run does not confirm that the synced copy is current.

## Data model

```mermaid
erDiagram
    leagues ||--o{ teams : includes
    leagues ||--o{ week_state : tracks
    teams ||--o{ team_weekly : records
    week_state ||--o{ team_weekly : groups
    week_state ||--o{ matchup_schedule : schedules
```

These are the declared SQLite relationships for weekly history. Daily snapshots use a separate `run_id` to keep each collection batch together.

## What the numbers mean

| Stage | Output | What to check |
| --- | --- | --- |
| Collect | League context, daily rosters, free agents and transactions | Each league must match its configured team count. |
| Transform | Player features and team category ranks | Check game dates, coverage and missing values before comparing averages. |
| Compare | All-Play standings | Each pair of teams is compared once within its league. Ten, twelve and fourteen teams give 45 + 66 + 91 = 202 pairs. |
| Deliver | A validated SQLite snapshot | Check freshness, quality warnings and trade scan status. A successful run can still have incomplete data. |

## Try it offline

Use Python 3.11 on Windows with Git and a virtual environment. From the repository root in PowerShell run

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r automation\requirements.txt
& .\.venv\Scripts\python.exe -B tests\offline_v09.py
```

This rehearsal generates synthetic teams, mocks external data and checks the previous delivery survives a simulated failure. It needs no Yahoo account. The console output identifies the temporary rehearsal data. No real league data is included.

## Live mode for an existing installation

This release expects Yahoo game 478 and exactly three profile keys in `leagues.json`. Keep `flk`, `nccu` and `orca` as written in `automation/leagues.example.json`, even if your teams have different names. For each profile, supply your own `league_key`, `team_key` and `team_count`. The collector reads the current week from the `flk` scoreboard. Optional category-based free-agent searches use profile-specific settings and are disabled by default.

Use your own authorized data and follow each provider’s terms. The full pipeline requires an existing compatible historical warehouse at `data/warehouse/fantasy.sqlite3`. An empty database will not work. The historical notebooks illustrate the earlier workflow with synthetic identifiers. Do not run them against a production warehouse.

1. Set up the dependencies in the Python environment you use for live mode. Bundled Windows launchers assume Anaconda under your user profile.
2. Create the folder `%LOCALAPPDATA%\YahooFantasyLocal` outside the checkout. Copy `automation/leagues.example.json` to that folder as `leagues.json`. Enter the league and team keys for each slot and check the team counts.
3. Keep the four fields shown in `automation/.env.example` in a private `.env` in the same folder. Use your own registered OAuth app and authorized refresh token. Existing installations should keep their current files. Token refresh can update this file.
4. Run `python automation/run_pipeline.py --scheduled --check-auth` before a live run. With a validated warehouse, run `python automation/run_pipeline.py --scheduled`. Enable scheduling or optional Drive synchronization only after checking the output.

## Inspect a delivery

Open `data/delivery/fantasy_latest.sqlite3` read-only. Confirm the latest run dates before reading the metrics.

```sql
SELECT run_id, analysis_date, player_game_date, processed_at FROM pipeline_runs;
SELECT item, detail FROM quality_report WHERE status = 'WARN';
SELECT phase, COUNT(*) FROM all_play_matchups GROUP BY phase;
```

If the primary feed is unavailable, check the fallback coverage. A missing stat is not automatically zero. Keep raw responses, local settings, logs, database files and notebook outputs outside Git.

## Product Roadmap

The project is organized into three analytics
development phases.

- Phase 1 — Descriptive Analytics
- Phase 2 — Diagnostic Analytics
- Phase 3 — Predictive and Prescriptive Analytics

[View the full product roadmap](docs/ROADMAP.md)

## v0.9.0 release notes

### Known Issues

- The NBA Stats API may be unreachable intermittently. The pipeline uses Yahoo Fantasy historical data as a fallback. Check coverage before comparing player averages.
- NBA schedule coverage has not been fully validated. Streaming fields such as remaining games and back-to-backs may be missing. Confirm the schedule for the first eligible lineup date before making a move.
- Runtime version metadata may still refer to an earlier internal release. Check the Git commit used for the run when identifying the code version.

### Technical Improvements

- Validate NBA schedule coverage and add a fallback for missing games.
- Record the release version and Git commit with each run.
- Improve NBA data collection reliability and make partial coverage easier to identify.

## Release history

v0.5 separated snapshot and game dates. v0.6 added the warehouse. v0.7 automated collection and delivery. v0.8 added full-league coverage and quality checks. v0.9 separates private league configuration from application code. Earlier commits in this public edition were rebuilt with sanitized identifiers and cleared notebook outputs. Their hashes differ from the original local history. This README takes precedence over older setup notes.

