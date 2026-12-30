# From a scheduled run to a trusted snapshot

[Overview](../README.md) · [Schema](schema.md) · [Dictionary](dictionary.md)

The daily run starts in [run_pipeline.py](../automation/run_pipeline.py). Its output is a database that a reader can query without calling Yahoo. This page traces the live workflow. The offline demo substitutes synthetic responses and temporary storage.

## Run sequence and failure handling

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
    alt Checks pass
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

## Where to investigate

| Question | Implementation | Diagnostic |
| --- | --- | --- |
| Can the job reach each league? | [Authentication](../automation/auth.py) and [configuration](../automation/league_config.py) | Check access, the league key and the expected team count before interpreting missing records. |
| Are dates aligned? | [Collection](../automation/collect.py) and [processing](../automation/process.py) | Compare the roster date, snapshot date and actual game date. |
| Is player history complete? | [Player features](../automation/player_history.py) | Inspect `feature_status` for live, cached or partial coverage. Missing values must not silently become zero. |
| What did the weekly sync retain? | [History](../automation/history.py) | Check `week_state` for final weeks and `sync_log` for deferred work. |
| Does zero mean no trades? | [Trade parser](../automation/trades.py) | Check the scan result before reading the count. A failed scan cannot establish an empty inbox. |
| Why is a matchup unresolved? | [All-Play](../automation/descriptive.py) | Check `unknown` and the underlying category denominators. |
| Is a successful run safe to use? | [Quality checks](../automation/audit_freeze.py) | Review `quality_report` and confirm the delivery belongs to the intended run. |

## Before using streaming recommendations

Yahoo historical box scores can fill gaps in player history when NBA Stats is unavailable. They do not establish future NBA schedule coverage. A full set of All-Play comparisons only verifies the number of team pairs.

Check the following fields for the relevant run. A missing game count means the schedule is unknown. Verify the eligible date and team schedule before counting an extra start.

```sql
SELECT run_id, league, edit_key, schedule_source,
       COUNT(*) AS entries,
       SUM(CASE WHEN games_left IS NULL OR b2b IS NULL THEN 1 ELSE 0 END) AS missing_fields
FROM waiver_watch
GROUP BY run_id, league, edit_key, schedule_source;
```

An empty result means there are no watch entries to inspect. Even complete rows can omit games. Compare the schedule with the actual NBA calendar. If the runtime version looks stale, use the Git commit recorded at execution time to identify the code. The run ID identifies the data batch.

## Three storage boundaries

1. **Local history** lives in `data/warehouse/fantasy.sqlite3`. Daily tables can contain several runs. The descriptive tables are rebuilt. A failed delivery does not roll back every earlier warehouse write.
2. **Local delivery** lives in `data/delivery/fantasy_latest.sqlite3`. Publication keeps the selected daily run, weekly facts and derived comparisons. Integrity and foreign-key checks run before the final file replacement.
3. **Optional synced copy** uses a separate sync task when configured. Google Drive upload time is separate. A successful pipeline run alone cannot verify cloud freshness.

A person can use the snapshot for SQL or downstream analysis. No automated ChatGPT call, lineup change or trade submission is part of this pipeline. Keep credentials, league settings, raw files and snapshots private.
