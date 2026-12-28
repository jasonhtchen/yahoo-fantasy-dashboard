# Yahoo Fantasy 資料更新包 v0.3

適用於已安裝 automation v0.2 的三盟專案。只更新 01、02 及排程對應程式。03、04 留待後續開發。

## Windows 安裝

1. 等排程結束，關閉舊 Notebook。先備份專案內的 01、02 和 automation 資料夾。
2. 解壓縮後將兩本 Notebook 和 automation、tests 資料夾複製到原專案根目錄（原本有 data 和 automation 的那層）。**合併資料夾並覆蓋同名檔**。保留原來的 auth.py、history.py、run_pipeline.bat 和授權設定。確認 automation 之下直接看到 player_history.py。若舊 Notebook 有版本尾碼，之後請開啟本包的檔名。
3. 在原專案雙擊 automation/run_pipeline.bat 跑一次。沿用現有 Anaconda、授權和排程。首次寫入前會在 data/warehouse 留一份 fantasy_before_v03.sqlite3，請預留磁碟空間。
4. 確認出現 SUCCESS 和新的檔案時間，再看 NBA history 一行。照舊只需交付 data/delivery/fantasy_latest.sqlite3。失敗時請看 data/automation_logs 最新日誌。失敗後留在原處的交付檔可能是舊版。

手動學習時，在專案根目錄用新 kernel 依序執行 01_data_collection.ipynb 和 02_data_processing.ipynb。01 沿用手動輸入 Yahoo token 的做法，02 輸出 CSV 和 manifest。正式產生 SQLite 請走原本的 bat，會自行收集及處理，不用先跑 Notebook。舊版手動入庫工具未驗證九表格式。

## 看懂資料

- Yahoo 原六表與 7D、14D 保留。01 v0.7 每輪另向 NBA LeagueGameLog 請求一次例行賽球員紀錄，三盟共用。NBA 請求不含 Yahoo token。
- 02 v0.4 為各盟自己、當週對手及原有 FA 清單（預設每盟最多 100 人）建立 7d、14d、30d、season、last5。Orca 名單沿用隔日生效規則。last5 取最近五次出賽，日窗用日曆天。新統計一律截至 Yahoo 分析日前一天，與 Yahoo 原生平均可能不同。
- gp 是樣本場數。min 和各計數欄為場均，fg_pct、ft_pct 採累計命中除以出手。零出手留空。場均分鐘及計數欄的 _std 為逐場樣本標準差，少於兩場留空。百分比保留原始命中與出手供模擬。
- 只配對正規化後唯一姓名。不同拼法或尚無出賽紀錄可能為 no_match，同名為 ambiguous。缺值不當零，請用 matched / pool 判讀涵蓋率。NBA 全季逐場表按球員和賽事去重，重抓會更新更正值。歷次 player_features 依 run_id 保留。
- live 表示收到來源回應，cache 表示使用本機快取。核對 last_game 和 cutoff，最新比賽落後截止日逾三天即停用。unavailable 代表本輪無可用來源，not_collected 表示舊批次未收集。此時 Yahoo 六表仍可用。可查看 reason 及下一次排程狀態。快取在 data/nba_cache。
- 本包未新增新聞爬取或預測。模擬前另核對傷病、輪替、可用位置和加人額度。

## SQLite 檢查

```sql
SELECT * FROM latest_feature_status;
SELECT league, team_role, player_name, gp, "min", pts, pts_std, stl, stl_std
FROM latest_player_features
WHERE "window"='30d' AND match_status='matched'
ORDER BY league, team_role, pts DESC;
SELECT DISTINCT player_name, match_status FROM latest_player_features
WHERE match_status <> 'matched';
SELECT MAX(game_date) FROM latest_nba_game_log;
```

選用離線測試可在專案根目錄執行 python tests/check_upgrade.py。測試使用暫存資料夾和合成資料，不會連線或改動資料庫。
