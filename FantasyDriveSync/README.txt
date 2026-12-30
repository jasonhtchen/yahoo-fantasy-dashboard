Google Drive snapshot sync for Windows

Requires Python 3.9 or later with tkinter. This job copies the SQLite snapshot only.
Keep the data collection schedule running separately.

1. Sign in to Google Drive for desktop and run Setup.cmd. With Anaconda, you
   can also run "python fantasy_sync.py" from this folder in Anaconda Prompt.
2. Select the local fantasy_latest.sqlite3 that the pipeline routinely updates.
   A one-time download will go stale.
3. Choose My Drive or a private folder inside it. Setup creates a Yahoo Fantasy
   Sync subfolder. Check that the destination is private and that replacing
   the file will not overwrite an unrelated database. The copy contains the
   entire snapshot.
4. Confirm to copy the snapshot immediately and create or update the
   YahooFantasySnapshotSync task. It checks every 15 minutes while you are
   signed in. Keep Windows awake and Drive running with internet access.
5. Search for fantasy_latest.sqlite3 in Google Drive on the web. After the
   next pipeline run, verify that the timestamp advances. If it does not,
   check the collection task, Drive sync status and the log at
   %LOCALAPPDATA%\YahooFantasySnapshotSync\sync.log.

Run Setup.cmd again to change paths. Stop.cmd removes only the scheduled
task and leaves the files in place.

For an existing scheduler, skip setup and run the following command after a
successful delivery. Replace the sample paths. The destination must exist.

python fantasy_sync.py --once "C:\project\data\delivery\fantasy_latest.sqlite3" "G:\My Drive\Yahoo Fantasy Sync"
