# Yahoo Fantasy Local v0.2｜Windows 操作說明

## 從 v0.1 升級
關閉執行中的舊版程式，將 ZIP 內 automation 整個資料夾放到專案根目錄，合併並替換同名檔案。若有自行修改的程式先備份。既有 Yahoo 設定位於專案外，會直接沿用。請勿上傳 .env 或含憑證的畫面。

1. 從專案根目錄執行 .\automation\check_auth.bat。會刷新 Token 並讀取三盟比分，可能同步更新本機 Refresh Token，沒有 SQLite 寫入。OAUTH OK 後應依序看到三盟 OK 和 AUTH CHECK PASSED。
2. 確認成功後執行 .\automation\run_pipeline.bat。首次寫入前會建立 data/warehouse/fantasy_before_v02.sqlite3，已存在時不覆蓋。成功後交付 data/delivery/fantasy_latest.sqlite3。
3. 確認最新日期和資料再安裝排程。若之前已安裝且路徑相同，不用重裝。
4. 本版每日包含六張資料表。player_daily 和 roster_snapshot 以 team_role 區分 my / opponent。rostered_player_stats 使用 Yahoo 可編輯日期 roster_date，含雙方各兩個期間。舊批次不會回補對手。備份還原前先停止排程，關閉所有 SQLite 連線並備份現況。

## 安裝與第一次執行

1. 若有未儲存的 Notebook 修改，先自行保存。結束手動的 00、01、02 執行，關閉寫入資料庫的程式。先把 data/warehouse/fantasy.sqlite3 備份一份。此套件會在既有 DB 增加每日資料表，也會透過 00 的邏輯更新週次。不要同步執行兩套流程。
2. 解壓縮後把整個 automation 資料夾放在 %USERPROFILE%\yahoo-fantasy-dashboard。正確位置為 %USERPROFILE%\yahoo-fantasy-dashboard\automation\setup.bat。不要多包一層。原本四份 ipynb 不用換。確認專案根目錄的 .gitignore 包含 /data/ 及 .env。
3. 已完成設定者跳過本步。首次使用才雙擊 setup.bat 一次。它只設定本機，不發出請求。依序輸入 Yahoo Client ID、Client Secret、最新 Refresh Token、原授權使用的完整 Redirect URI。前三欄不回顯，貼上後按 Enter，每欄不加引號。請勿輸入 Bearer 或短效 Access Token。
4. Postman 在 Authorization → Current Token → Yahoo Fantasy Token 下拉 → Manage Tokens，找既有 Token 詳情。Client ID/Secret 來自同一個 Yahoo Developer App。Callback 要與原授權相同，空白表單的範例網址無效，只有原本使用 oob 才填 oob。此版依 Yahoo 標準 Basic client authentication。若舊授權參數找不到，需查原設定或重新授權，請勿猜測。不要把憑證或設定截圖傳給任何人。
5. 先執行 check_auth.bat，確認 AUTH CHECK PASSED 後再雙擊 run_pipeline.bat，等待最後一行 SUCCESS。請以 data/delivery/fantasy_latest.sqlite3 的修改時間及 pipeline_runs 表中的 processed_at、analysis_date、player_game_date 確認日期。只有成功後才換檔。此檔包含聯盟、球員及傷勢資訊，僅私下使用。
6. 自願啟用定時執行時，雙擊 install_schedule.bat 並按 Y。它在 Windows 本地時區 07:00、15:30、22:00 以目前登入帳號執行 YahooFantasyLocal，不會替換同名排程。電腦需開機、可連網且帳號已登入，鎖定畫面可以。休眠或關機不能準時跑，已設定可行時補跑。開啟 taskschd.msc 看結果，退出碼 0 為成功。remove_schedule.bat 可取消，請確認刪除的任務名稱。若公司策略不允許註冊，可用工作排程器手動指定 cmd.exe，參數 /d /c run_pipeline.bat --scheduled，起始位置為上述 automation 資料夾。

## 憑證與故障排查

- 本機使用者設定檔 %LOCALAPPDATA%\YahooFantasyLocal\.env 為明文，位於 Git 專案外，請限制存取，不要分享。要停用時先移除排程再刪除設定檔。若擔心憑證外流，請在 Yahoo 撤銷授權。請勿與 Postman 交替刷新同一份 Token，Yahoo 可能換發新的 Refresh Token，本程式收到就會原子替換本機設定，Postman 不會跟著更新。若被撤銷或失效，需重新授權後再執行 setup。
- OAuth 400/401 先核對同一組 Client、Callback、最新 Refresh Token。403 核對聯盟權限。429 稍後重試。出錯看 data/automation_logs 最新紀錄。若 Windows 鎖住交付檔，關閉 DB 檢視器再重跑。缺依賴時在 automation 資料夾的 Anaconda Prompt 執行 python -m pip install -r requirements.txt。預設使用 %USERPROFILE%\anaconda3\python.exe。
- 每次啟動刷新一次，API 401 可再刷新一次。只做 Yahoo OAuth 與 Fantasy GET，不會操作交易。資料快照使用 SQLite backup，刪除舊日批次與同步日誌再 VACUUM，驗證成功才替換。主庫保留每日每個新 run_id 的資料，同一批次不重複寫入。跨批次分析請指定 run_id 或使用 latest_ 開頭的 View。主庫和 raw 會逐漸累積，這版不會自動清除。每週歷史依原 00 按週提交，失敗可能已更新部分週次，但不會發佈半成品。未來週取不到或季後賽輪空會停止交付，請看 sync_log。
- 01 保留換日判斷，三盟雙方當日全無活動才抓前一天。若兩天都無活動仍輸出，查看 activity_json。API 當下數字不保證比賽都已結束。
- 本套件使用 00 v0.1、01 v0.6-lite、02 v0.3 的獨立 Python 版本，沒有執行或覆蓋你本機的 Notebook。日後 Notebook 修改不會自動同步。日常順序為 auth.py → collect.py → process.py → history.py → run_pipeline.py 的 load_daily / publish。保留 data/raw、data/processed 動線，週歷史沒有額外產生 00 exports。
- 僅限目前設定的三個 2026 聯盟。未啟用 ChatGPT API、雲端服務、即時傷情追蹤或自動上傳。

## 檢查結果
```sql
SELECT * FROM pipeline_runs ORDER BY run_id DESC LIMIT 1;
SELECT league, count(*) FROM latest_team_daily_snapshot GROUP BY league;
SELECT league, opponent_name FROM v_next_opponent;
SELECT league, player_name, pts FROM latest_player_daily WHERE team_role='my' AND is_active_slot=1;
SELECT league,team_role,roster_date,window,count(*) FROM latest_rostered_player_stats GROUP BY 1,2,3,4;
```

核對另外三張表 latest_roster_snapshot、latest_fa_stats、latest_fa_comparison。歷史結算查 v_team_stats。
