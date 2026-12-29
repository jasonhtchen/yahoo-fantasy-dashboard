Windows | Python 3.9+，含 tkinter。只同步 SQLite，不執行 Notebook。
1. 啟動 Google Drive 電腦版，登入自己的帳號。解壓縮後執行 Setup.cmd。如果用 Anaconda，亦可在 Anaconda Prompt 進入解壓資料夾執行 python fantasy_sync.py。
2. 選原本程式每次更新的固定來源 fantasy_latest.sqlite3，不要選一次性下載檔。
3. 選「我的雲端硬碟」或其中的私人資料夾。程式會自行建立 Yahoo Fantasy Sync 子資料夾。確認目的地沒有共用，且未存放其他同名用途的檔案。副本包含整份資料庫。
4. 確認後立刻複製，再以目前帳號建立 YahooFantasySnapshotSync 排程，每 15 分鐘檢查。需登入 Windows，電腦清醒，Drive 需運作並連網。原本的資料收集排程要繼續執行。
5. 到 Drive 網頁搜尋 fantasy_latest.sqlite3。下一次原排程更新後，確認網頁時間有更新。若檔案過舊，查原排程、Drive 同步狀態和 %LOCALAPPDATA%\YahooFantasySnapshotSync\sync.log。重跑 Setup.cmd 可換路徑。Stop.cmd 僅移除該排程，保留所有檔案。
若已有自己的排程，也可以不跑 Setup.cmd，在成功產出 SQLite 之後呼叫以下指令。目的資料夾需先存在。
python fantasy_sync.py --once "來源檔完整路徑" "同步目的資料夾完整路徑"
