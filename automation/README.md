# Yahoo Fantasy Local for Windows

Use the [project README](../README.md) for the offline demo and current prerequisites. This guide covers an existing live installation with a compatible historical warehouse. The scheduled job runs Python modules independently of the notebooks. Changes to notebook cells do not update the job.

## Prepare the installation

1. Save open notebooks and stop scheduled jobs, manual runs and other database writers. Back up `data/warehouse/fantasy.sqlite3` before upgrading. The pipeline adds daily data and refreshes weekly history in the same warehouse.
2. If upgrading from a ZIP, back up local edits and merge the supplied `automation` directory into the project root. Check that `automation/setup.bat` is directly inside that directory. Keep the four notebooks in the root. Exclude data and credentials from Git.
3. The batch files expect `%USERPROFILE%\anaconda3\python.exe`. From the project root, use that environment to run `python -m pip install -r automation/requirements.txt` if dependencies are missing.
4. Copy `automation/leagues.example.json` to `%LOCALAPPDATA%\YahooFantasyLocal\leagues.json` and configure the flk, nccu and orca profiles for Yahoo game 478. Retain existing valid settings. The sample identifiers are placeholders.

## Configure Yahoo access

Skip setup if your credentials are current. Otherwise run `automation\setup.bat` once. It saves local settings without contacting Yahoo. Enter the client ID, client secret, latest refresh token and full redirect URI from the original authorization, without quotation marks. The first three fields are hidden. Use the refresh token without a Bearer prefix. A short-lived access token will not work here.

In Postman, open **Authorization → Current Token → Manage Tokens** and inspect the existing Yahoo token. Use the same Yahoo Developer app and callback used during authorization. Use `oob` only if that was the original value. If the original settings are unavailable, authorize the app again.

The plaintext settings file is `%LOCALAPPDATA%\YahooFantasyLocal\.env`. Restrict access and keep credentials, logs and screenshots private. Yahoo can rotate refresh tokens. The job atomically updates the local file when it receives a replacement. Postman will still hold the previous value, so avoid refreshing the same token in both places.

## Validate before scheduling

1. Run `automation\check_auth.bat`. It refreshes the token and reads all three scoreboards without writing to SQLite. Expect `OAUTH OK`, three league checks and `AUTH CHECK PASSED`.
2. Run `automation\run_pipeline.bat`. Wait for `SUCCESS` and review any warnings. Check the modification time of `data/delivery/fantasy_latest.sqlite3` and compare `processed_at`, `analysis_date` and `player_game_date` in `pipeline_runs`. Keep the delivery private. It includes league, player and injury data.
3. To enable or update scheduling, run `automation\install_schedule.bat` and confirm with Y. The installer sets daily triggers at **13:30, 15:15 and 16:30 Taipei time** for `YahooFantasyLocal`. It replaces triggers on a matching task and stops if the existing action differs. Inspect the actual task in `taskschd.msc`. A last result of 0 indicates success.
4. Stay signed in with the computer awake and online. A locked session is fine. Missed runs can start later. If manual setup is necessary, use `cmd.exe` with arguments `/d /c run_pipeline.bat --scheduled` and set the working directory to the absolute path of the automation folder.
5. To disable scheduling, verify the task name and run `remove_schedule.bat`. Stop the task and close SQLite connections before restoring any database. Back up the current state first.

## Interpret a run

The pipeline authenticates, collects Yahoo responses, processes player data, synchronizes weekly results and publishes a validated SQLite snapshot. It reads Fantasy data without making roster moves or trades. Drive sync has its own setup. No ChatGPT API or live injury monitoring is required.

- Daily records use `run_id`. Filter by run or use the `latest_` views. Use `team_role` to distinguish your team from its opponent. Roster windows use Yahoo's editable roster date. Older batches may lack opponent data.
- If both sides show no activity across all three leagues, check the previous day's selection and `activity_json`. A live response can include unfinished games.
- Weekly updates commit independently. A failed run can update some warehouse rows while leaving the previous delivery intact. Inspect `sync_log`, `quality_report` and the latest log in `data/automation_logs`. The warehouse and raw files accumulate over time.
- The job publishes a filtered SQLite backup only after validation. If Windows locks the destination, close any database viewer and retry. The automated history step does not produce the standalone notebook exports.

## Troubleshooting

Check the client, redirect URI and most recent refresh token for OAuth 400 or 401 errors. For 403, verify league access. For 429, retry later. If authorization is revoked, authorize again and rerun setup. Revoke access at Yahoo if credentials may have been exposed.

## Read-only checks

```sql
SELECT * FROM pipeline_runs ORDER BY run_id DESC LIMIT 1;
SELECT league, count(*) FROM latest_team_daily_snapshot GROUP BY league;
SELECT league, opponent_name FROM v_next_opponent;
SELECT league, player_name, pts FROM latest_player_daily WHERE team_role='my' AND is_active_slot=1;
SELECT league,team_role,roster_date,window,count(*) FROM latest_rostered_player_stats GROUP BY 1,2,3,4;
```

Also inspect `latest_roster_snapshot`, `latest_fa_stats` and `latest_fa_comparison`. Query `v_team_stats` for final weekly results.
