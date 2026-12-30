# SQLite data dictionary

[Overview](../README.md) · [Join guide](schema.md) · [Pipeline](architecture.md)

Generated from the schema of the synthetic v0.9 delivery. No row values are included. Column types reflect SQLite declarations. An em dash indicates no declared primary key. In the column reference, PK numbers indicate composite key order.

**30 tables · 460 table columns · 15 views**

## Runs and checks

| Table | Row meaning | Primary key in order |
| --- | --- | --- |
| [`pipeline_runs`](#pipeline_runs) | Daily batch and the associated weekly sync ID | `run_id` |
| [`run_metrics`](#run_metrics) | Request counts, retries, cache use, warnings and pre-publication timing per run | `run_id` |
| [`quality_report`](#quality_report) | One validation item per run | `run_id`, `item` |
| [`feature_status`](#feature_status) | Player history source and coverage per run | `run_id` |

## League history

| Table | Row meaning | Primary key in order |
| --- | --- | --- |
| [`leagues`](#leagues) | One league and its current week | `league_key` |
| [`teams`](#teams) | One Yahoo fantasy team | `team_key` |
| [`categories`](#categories) | One scoring category and its ranking direction | `stat_id` |
| [`week_state`](#week_state) | One league week and its sync state | `league_key`, `week` |
| [`matchup_schedule`](#matchup_schedule) | One actual matchup per league week and first team | `league_key`, `week`, `team_a` |
| [`team_weekly`](#team_weekly) | One team in a league week | `league_key`, `week`, `team_key` |
| [`sync_log`](#sync_log) | One league week in a weekly sync attempt | `run_id`, `league_key`, `week` |

## Daily snapshots and availability

| Table | Row meaning | Primary key in order |
| --- | --- | --- |
| [`team_daily_snapshot`](#team_daily_snapshot) | One team in a daily run | `run_id`, `league_key`, `team_key` |
| [`roster_snapshot`](#roster_snapshot) | One rostered player per league and run | `run_id`, `league_key`, `player_key` |
| [`player_daily`](#player_daily) | One player per league and run on the game date | `run_id`, `league_key`, `player_key` |
| [`rostered_player_stats`](#rostered_player_stats) | One rostered player per league, run and rolling window | `run_id`, `league_key`, `player_key`, `window` |
| [`player_features`](#player_features) | One player per league, run and feature window | `run_id`, `league_key`, `player_key`, `window` |
| [`nba_game_log`](#nba_game_log) | One NBA player appearance per game when data is available | `game_id`, `nba_id` |
| [`fa_stats`](#fa_stats) | One free agent per league, run and window | `run_id`, `league_key`, `player_key`, `window` |
| [`fa_comparison`](#fa_comparison) | One free agent comparison per league and run | `run_id`, `league_key`, `player_key` |
| [`waiver_watch`](#waiver_watch) | One availability entry per league and run | `run_id`, `league`, `entry_key` |
| [`ownership_changes`](#ownership_changes) | One detected change of ownership between snapshots | — |

## Trades and transactions

| Table | Row meaning | Primary key in order |
| --- | --- | --- |
| [`trade_scan_status`](#trade_scan_status) | One scan kind per league and run | `run_id`, `league_key`, `kind` |
| [`trade_proposals`](#trade_proposals) | One pending proposal per run | `run_id`, `transaction_key` |
| [`trade_players`](#trade_players) | One player movement within a proposal | `run_id`, `transaction_key`, `ordinal` |
| [`league_transactions`](#league_transactions) | One observed recent transaction per run | `run_id`, `transaction_key` |
| [`transaction_players`](#transaction_players) | One player movement within a recent transaction | `run_id`, `transaction_key`, `ordinal` |

## Derived analytics

| Table | Row meaning | Primary key in order |
| --- | --- | --- |
| [`all_play_matchups`](#all_play_matchups) | One unordered team pair per league, week and phase | — |
| [`all_play_summary`](#all_play_summary) | One team record per league, week and phase | — |
| [`team_category_rank`](#team_category_rank) | One category rank per team, week and phase | — |
| [`team_strength_history`](#team_strength_history) | One category profile per team and period | — |

## Views

The latest views select the most recent batch or combine its player data. Weekly views use league history.

| View | Source or use |
| --- | --- |
| `latest_fa_comparison` | Latest batch of `fa_comparison` |
| `latest_fa_review` | Availability with 14-day and season features |
| `latest_fa_stats` | Latest batch of `fa_stats` |
| `latest_feature_status` | Latest batch of `feature_status` |
| `latest_nba_game_log` | Latest batch of `nba_game_log` |
| `latest_player_daily` | Latest batch of `player_daily` |
| `latest_player_features` | Latest batch of `player_features` |
| `latest_roster_snapshot` | Latest batch of `roster_snapshot` |
| `latest_rostered_player_stats` | Latest batch of `rostered_player_stats` |
| `latest_stream_candidates` | Player features with availability and schedule context |
| `latest_team_daily_snapshot` | Latest batch of `team_daily_snapshot` |
| `latest_waiver_watch` | Latest batch of `waiver_watch` |
| `v_next_history` | Same-week historical comparisons for the next opponent |
| `v_next_opponent` | Next scheduled opponent |
| `v_team_stats` | Team results from final weeks |

## Table columns

### pipeline_runs

Daily batch and the associated weekly sync ID.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | 1 |
| `analysis_date` | TEXT | — |
| `player_game_date` | TEXT | — |
| `processed_at` | TEXT | — |
| `history_run` | TEXT | — |
| `activity_json` | TEXT | — |
| `context_json` | TEXT | — |

### run_metrics

Request counts, retries, cache use, warnings and pre-publication timing per run.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | 1 |
| `version` | TEXT | — |
| `pre_publish_sec` | REAL | — |
| `yahoo_attempts` | INTEGER | — |
| `retries` | INTEGER | — |
| `cache_hits` | INTEGER | — |
| `peak_mib` | REAL | — |
| `warnings` | INTEGER | — |

### quality_report

One validation item per run.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | 1 |
| `item` | TEXT | 2 |
| `status` | TEXT | — |
| `detail` | TEXT | — |

### feature_status

Player history source and coverage per run.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | 1 |
| `analysis_date` | TEXT | — |
| `state` | TEXT | — |
| `season` | TEXT | — |
| `source` | TEXT | — |
| `fetched_utc` | TEXT | — |
| `cutoff` | TEXT | — |
| `last_game` | TEXT | — |
| `reason` | TEXT | — |
| `matched` | INTEGER | — |
| `pool` | INTEGER | — |
| `game_rows` | INTEGER | — |

### leagues

One league and its current week.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `league_key` | TEXT | 1 |
| `league` | TEXT | — |
| `season` | TEXT | — |
| `league_name` | TEXT | — |
| `my_team_key` | TEXT | — |
| `num_teams` | INTEGER | — |
| `start_week` | INTEGER | — |
| `current_week` | INTEGER | — |
| `end_week` | INTEGER | — |
| `yahoo_date` | TEXT | — |
| `updated_at` | TEXT | — |

### teams

One Yahoo fantasy team.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `team_key` | TEXT | 1 |
| `league_key` | TEXT | — |
| `team_name` | TEXT | — |
| `is_my_team` | INTEGER | — |
| `updated_at` | TEXT | — |

### categories

One scoring category and its ranking direction.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `stat_id` | TEXT | 1 |
| `metric` | TEXT | — |
| `higher_is_better` | INTEGER | — |

### week_state

One league week and its sync state.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `league_key` | TEXT | 1 |
| `week` | INTEGER | 2 |
| `week_start` | TEXT | — |
| `week_end` | TEXT | — |
| `state` | TEXT | — |
| `source_run` | TEXT | — |
| `fetched_at` | TEXT | — |
| `raw_path` | TEXT | — |

### matchup_schedule

One actual matchup per league week and first team.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `league_key` | TEXT | 1 |
| `week` | INTEGER | 2 |
| `team_a` | TEXT | 3 |
| `team_b` | TEXT | — |
| `status` | TEXT | — |
| `points_a` | REAL | — |
| `points_b` | REAL | — |
| `winner_key` | TEXT | — |
| `stat_winners_json` | TEXT | — |

### team_weekly

One team in a league week.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `league_key` | TEXT | 1 |
| `week` | INTEGER | 2 |
| `team_key` | TEXT | 3 |
| `team_name` | TEXT | — |
| `opponent_key` | TEXT | — |
| `opponent_name` | TEXT | — |
| `is_my_team` | INTEGER | — |
| `remaining_games` | INTEGER | — |
| `completed_games` | INTEGER | — |
| `live_games` | INTEGER | — |
| `roster_adds_used` | REAL | — |
| `fgm` | INTEGER | — |
| `fga` | INTEGER | — |
| `ftm` | INTEGER | — |
| `fta` | INTEGER | — |
| `fg_pct` | REAL | — |
| `ft_pct` | REAL | — |
| `three_pm` | INTEGER | — |
| `pts` | INTEGER | — |
| `reb` | INTEGER | — |
| `ast` | INTEGER | — |
| `stl` | INTEGER | — |
| `blk` | INTEGER | — |
| `to` | INTEGER | — |

### sync_log

One league week in a weekly sync attempt.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | 1 |
| `fetched_at` | TEXT | — |
| `league_key` | TEXT | 2 |
| `week` | INTEGER | 3 |
| `result` | TEXT | — |
| `detail` | TEXT | — |
| `raw_path` | TEXT | — |

### team_daily_snapshot

One team in a daily run.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `analysis_date` | TEXT | — |
| `run_id` | TEXT | 1 |
| `league` | TEXT | — |
| `league_key` | TEXT | 2 |
| `week` | REAL | — |
| `week_start` | TEXT | — |
| `week_end` | TEXT | — |
| `team_key` | TEXT | 3 |
| `team_name` | TEXT | — |
| `opponent_key` | TEXT | — |
| `opponent_name` | TEXT | — |
| `is_my_team` | REAL | — |
| `remaining_games` | REAL | — |
| `completed_games` | REAL | — |
| `live_games` | REAL | — |
| `roster_adds_used` | REAL | — |
| `fgm` | REAL | — |
| `fga` | REAL | — |
| `ftm` | REAL | — |
| `fta` | REAL | — |
| `fg_pct` | REAL | — |
| `ft_pct` | REAL | — |
| `three_pm` | REAL | — |
| `pts` | REAL | — |
| `reb` | REAL | — |
| `ast` | REAL | — |
| `stl` | REAL | — |
| `blk` | REAL | — |
| `to` | REAL | — |

### roster_snapshot

One rostered player per league and run.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `analysis_date` | TEXT | — |
| `run_id` | TEXT | 1 |
| `league` | TEXT | — |
| `league_key` | TEXT | 2 |
| `team_key` | TEXT | — |
| `player_key` | TEXT | 3 |
| `player_name` | TEXT | — |
| `nba_team` | TEXT | — |
| `selected_position` | TEXT | — |
| `eligible_positions` | TEXT | — |
| `injury_status` | TEXT | — |
| `injury_note` | TEXT | — |
| `is_active_slot` | REAL | — |
| `fgm` | REAL | — |
| `fga` | REAL | — |
| `ftm` | REAL | — |
| `fta` | REAL | — |
| `fg_pct` | REAL | — |
| `ft_pct` | REAL | — |
| `three_pm` | REAL | — |
| `pts` | REAL | — |
| `reb` | REAL | — |
| `ast` | REAL | — |
| `stl` | REAL | — |
| `blk` | REAL | — |
| `to` | REAL | — |
| `has_daily_stats` | REAL | — |
| `team_role` | TEXT | — |
| `team_name` | TEXT | — |

### player_daily

One player per league and run on the game date.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `analysis_date` | TEXT | — |
| `run_id` | TEXT | 1 |
| `league` | TEXT | — |
| `league_key` | TEXT | 2 |
| `team_key` | TEXT | — |
| `player_key` | TEXT | 3 |
| `player_name` | TEXT | — |
| `nba_team` | TEXT | — |
| `selected_position` | TEXT | — |
| `eligible_positions` | TEXT | — |
| `injury_status` | TEXT | — |
| `injury_note` | TEXT | — |
| `is_active_slot` | REAL | — |
| `fgm` | REAL | — |
| `fga` | REAL | — |
| `ftm` | REAL | — |
| `fta` | REAL | — |
| `fg_pct` | REAL | — |
| `ft_pct` | REAL | — |
| `three_pm` | REAL | — |
| `pts` | REAL | — |
| `reb` | REAL | — |
| `ast` | REAL | — |
| `stl` | REAL | — |
| `blk` | REAL | — |
| `to` | REAL | — |
| `has_daily_stats` | REAL | — |
| `team_role` | TEXT | — |
| `team_name` | TEXT | — |
| `snapshot_date` | TEXT | — |

### rostered_player_stats

One rostered player per league, run and rolling window.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `analysis_date` | TEXT | — |
| `run_id` | TEXT | 1 |
| `league` | TEXT | — |
| `league_key` | TEXT | 2 |
| `player_key` | TEXT | 3 |
| `player_name` | TEXT | — |
| `nba_team` | TEXT | — |
| `eligible_positions` | TEXT | — |
| `injury_status` | TEXT | — |
| `injury_note` | TEXT | — |
| `window` | TEXT | 4 |
| `fgm` | REAL | — |
| `fga` | REAL | — |
| `ftm` | REAL | — |
| `fta` | REAL | — |
| `fg_pct` | REAL | — |
| `ft_pct` | REAL | — |
| `three_pm` | REAL | — |
| `pts` | REAL | — |
| `reb` | REAL | — |
| `ast` | REAL | — |
| `stl` | REAL | — |
| `blk` | REAL | — |
| `to` | REAL | — |
| `team_role` | TEXT | — |
| `team_key` | TEXT | — |
| `team_name` | TEXT | — |
| `roster_date` | TEXT | — |
| `stats_as_of` | TEXT | — |
| `selected_position` | TEXT | — |
| `is_active_slot` | REAL | — |

### player_features

One player per league, run and feature window.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `league` | TEXT | — |
| `league_key` | TEXT | 2 |
| `player_key` | TEXT | 3 |
| `player_name` | TEXT | — |
| `nba_team` | TEXT | — |
| `team_role` | TEXT | — |
| `nba_id` | TEXT | — |
| `match_status` | TEXT | — |
| `run_id` | TEXT | 1 |
| `analysis_date` | TEXT | — |
| `window` | TEXT | 4 |
| `gp` | INTEGER | — |
| `last_played` | TEXT | — |
| `min` | REAL | — |
| `fgm` | REAL | — |
| `fga` | REAL | — |
| `ftm` | REAL | — |
| `fta` | REAL | — |
| `three_pm` | REAL | — |
| `pts` | REAL | — |
| `reb` | REAL | — |
| `ast` | REAL | — |
| `stl` | REAL | — |
| `blk` | REAL | — |
| `to` | REAL | — |
| `fg_pct` | REAL | — |
| `ft_pct` | REAL | — |
| `min_std` | REAL | — |
| `fgm_std` | REAL | — |
| `fga_std` | REAL | — |
| `ftm_std` | REAL | — |
| `fta_std` | REAL | — |
| `three_pm_std` | REAL | — |
| `pts_std` | REAL | — |
| `reb_std` | REAL | — |
| `ast_std` | REAL | — |
| `stl_std` | REAL | — |
| `blk_std` | REAL | — |
| `to_std` | REAL | — |
| `fg_pct_std` | REAL | — |
| `ft_pct_std` | REAL | — |
| `std_status` | TEXT | — |
| `history_days` | INTEGER | — |
| `history_target` | INTEGER | — |

### nba_game_log

One NBA player appearance per game when data is available.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `game_id` | TEXT | 1 |
| `game_date` | TEXT | — |
| `nba_id` | TEXT | 2 |
| `nba_name` | TEXT | — |
| `game_team` | TEXT | — |
| `min` | REAL | — |
| `fgm` | REAL | — |
| `fga` | REAL | — |
| `ftm` | REAL | — |
| `fta` | REAL | — |
| `three_pm` | REAL | — |
| `pts` | REAL | — |
| `reb` | REAL | — |
| `ast` | REAL | — |
| `stl` | REAL | — |
| `blk` | REAL | — |
| `to` | REAL | — |
| `run_id` | TEXT | — |
| `analysis_date` | TEXT | — |

### fa_stats

One free agent per league, run and window.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `analysis_date` | TEXT | — |
| `run_id` | TEXT | 1 |
| `league` | TEXT | — |
| `league_key` | TEXT | 2 |
| `player_key` | TEXT | 3 |
| `player_name` | TEXT | — |
| `nba_team` | TEXT | — |
| `eligible_positions` | TEXT | — |
| `injury_status` | TEXT | — |
| `injury_note` | TEXT | — |
| `window` | TEXT | 4 |
| `page` | REAL | — |
| `fgm` | REAL | — |
| `fga` | REAL | — |
| `ftm` | REAL | — |
| `fta` | REAL | — |
| `fg_pct` | REAL | — |
| `ft_pct` | REAL | — |
| `three_pm` | REAL | — |
| `pts` | REAL | — |
| `reb` | REAL | — |
| `ast` | REAL | — |
| `stl` | REAL | — |
| `blk` | REAL | — |
| `to` | REAL | — |

### fa_comparison

One free agent comparison per league and run.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `league_key` | TEXT | 2 |
| `player_key` | TEXT | 3 |
| `analysis_date` | TEXT | — |
| `run_id` | TEXT | 1 |
| `league` | TEXT | — |
| `player_name` | TEXT | — |
| `nba_team` | TEXT | — |
| `eligible_positions` | TEXT | — |
| `injury_status` | TEXT | — |
| `injury_note` | TEXT | — |
| `fgm_7d` | REAL | — |
| `fga_7d` | REAL | — |
| `ftm_7d` | REAL | — |
| `fta_7d` | REAL | — |
| `fg_pct_7d` | REAL | — |
| `ft_pct_7d` | REAL | — |
| `three_pm_7d` | REAL | — |
| `pts_7d` | REAL | — |
| `reb_7d` | REAL | — |
| `ast_7d` | REAL | — |
| `stl_7d` | REAL | — |
| `blk_7d` | REAL | — |
| `to_7d` | REAL | — |
| `fgm_14d` | REAL | — |
| `fga_14d` | REAL | — |
| `ftm_14d` | REAL | — |
| `fta_14d` | REAL | — |
| `fg_pct_14d` | REAL | — |
| `ft_pct_14d` | REAL | — |
| `three_pm_14d` | REAL | — |
| `pts_14d` | REAL | — |
| `reb_14d` | REAL | — |
| `ast_14d` | REAL | — |
| `stl_14d` | REAL | — |
| `blk_14d` | REAL | — |
| `to_14d` | REAL | — |
| `window_match` | TEXT | — |

### waiver_watch

One availability entry per league and run.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | 1 |
| `analysis_date` | TEXT | — |
| `league` | TEXT | 2 |
| `league_key` | TEXT | — |
| `entry_key` | TEXT | 3 |
| `state` | TEXT | — |
| `player_key` | TEXT | — |
| `player_name` | TEXT | — |
| `nba_team` | TEXT | — |
| `injury_status` | TEXT | — |
| `eligible_positions` | TEXT | — |
| `waiver_date_raw` | TEXT | — |
| `checked_utc` | TEXT | — |
| `detail` | TEXT | — |
| `edit_key` | TEXT | — |
| `games_left` | INTEGER | — |
| `b2b` | INTEGER | — |
| `schedule_source` | TEXT | — |
| `priority` | TEXT | — |
| `compare_drop` | TEXT | — |
| `skip_reason` | TEXT | — |
| `review_state` | TEXT | — |
| `today_game` | TEXT | — |
| `idle_today_review_only` | TEXT | — |
| `pin_status` | TEXT | — |

### ownership_changes

One detected change of ownership between snapshots.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | — |
| `previous_run` | TEXT | — |
| `league_key` | TEXT | — |
| `player_key` | TEXT | — |
| `player_name` | TEXT | — |
| `from_team` | TEXT | — |
| `to_team` | TEXT | — |

### trade_scan_status

One scan kind per league and run.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | 1 |
| `league_key` | TEXT | 2 |
| `kind` | TEXT | 3 |
| `checked_utc` | TEXT | — |
| `result` | TEXT | — |
| `records` | INTEGER | — |
| `error_type` | TEXT | — |

### trade_proposals

One pending proposal per run.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | 1 |
| `league_key` | TEXT | — |
| `transaction_key` | TEXT | 2 |
| `type` | TEXT | — |
| `status` | TEXT | — |
| `time_unix` | INTEGER | — |
| `trader_team_key` | TEXT | — |
| `tradee_team_key` | TEXT | — |
| `reflect_date` | TEXT | — |

### trade_players

One player movement within a proposal.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | 1 |
| `league_key` | TEXT | — |
| `transaction_key` | TEXT | 2 |
| `ordinal` | INTEGER | 3 |
| `player_key` | TEXT | — |
| `player_name` | TEXT | — |
| `action` | TEXT | — |
| `source_team_key` | TEXT | — |
| `destination_team_key` | TEXT | — |

### league_transactions

One observed recent transaction per run.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | 1 |
| `league_key` | TEXT | — |
| `transaction_key` | TEXT | 2 |
| `type` | TEXT | — |
| `status` | TEXT | — |
| `time_unix` | INTEGER | — |
| `trader_team_key` | TEXT | — |
| `tradee_team_key` | TEXT | — |
| `reflect_date` | TEXT | — |

### transaction_players

One player movement within a recent transaction.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | 1 |
| `league_key` | TEXT | — |
| `transaction_key` | TEXT | 2 |
| `ordinal` | INTEGER | 3 |
| `player_key` | TEXT | — |
| `player_name` | TEXT | — |
| `action` | TEXT | — |
| `source_team_key` | TEXT | — |
| `destination_team_key` | TEXT | — |

### all_play_matchups

One unordered team pair per league, week and phase.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | — |
| `league_key` | TEXT | — |
| `week` | INTEGER | — |
| `phase` | TEXT | — |
| `team_a` | TEXT | — |
| `team_b` | TEXT | — |
| `a_wins` | INTEGER | — |
| `b_wins` | INTEGER | — |
| `ties` | INTEGER | — |
| `unknown` | INTEGER | — |
| `result_a` | TEXT | — |

### all_play_summary

One team record per league, week and phase.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | — |
| `league_key` | TEXT | — |
| `week` | INTEGER | — |
| `phase` | TEXT | — |
| `team_key` | TEXT | — |
| `team_name` | TEXT | — |
| `wins` | INTEGER | — |
| `losses` | INTEGER | — |
| `ties` | INTEGER | — |
| `unresolved` | INTEGER | — |

### team_category_rank

One category rank per team, week and phase.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | — |
| `league_key` | TEXT | — |
| `week` | INTEGER | — |
| `phase` | TEXT | — |
| `team_key` | TEXT | — |
| `category` | TEXT | — |
| `value` | REAL | — |
| `rank` | INTEGER | — |
| `valid_teams` | INTEGER | — |

### team_strength_history

One category profile per team and period.

| Column | SQLite type | PK order |
| --- | --- | ---: |
| `run_id` | TEXT | — |
| `league_key` | TEXT | — |
| `team_key` | TEXT | — |
| `team_name` | TEXT | — |
| `period` | TEXT | — |
| `category` | TEXT | — |
| `weeks` | INTEGER | — |
| `valid_weeks` | INTEGER | — |
| `value` | REAL | — |
| `z_score` | REAL | — |
| `weekly_sd` | REAL | — |
| `played` | INTEGER | — |
| `category_points_rate` | REAL | — |
