# Yahoo Fantasy Basketball Dashboard

A Windows-first Python pipeline for comparing fantasy basketball teams across three Yahoo leagues. It turns daily rosters, historical box scores and transactions into a queryable SQLite snapshot. This release focuses on descriptive analysis. It does not place trades or predict wins.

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

This version targets game 478 and three fixed slot names (`flk`, `nccu`, `orca`). Some category preferences are specific to these slots. Use your own authorized data and follow each provider’s terms. The full pipeline requires an existing compatible historical warehouse at `data/warehouse/fantasy.sqlite3`. An empty database will not work. The historical notebooks illustrate the earlier workflow with synthetic identifiers. Do not run them against a production warehouse.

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

## Release history

v0.5 separated snapshot and game dates. v0.6 added the warehouse. v0.7 automated collection and delivery. v0.8 added full-league coverage and quality checks. v0.9 separates private league configuration from application code. Earlier commits in this public edition were rebuilt with sanitized identifiers and cleared notebook outputs. Their hashes differ from the original local history. This README takes precedence over older setup notes.
