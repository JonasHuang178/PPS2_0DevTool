# Log Info

讀 log 檔案、取出其中的 Pattern / Log / Device / Git 資訊顯示在畫面上。

| 檔案 | 做什麼 |
|---|---|
| `__init__.py` | 功能名稱與版號、挑選的副檔名 |
| `log_info_list_source.py` | 列出來源路徑底下整棵樹的 `.log`（遞迴） |
| `log_info_parse.py` | 解析一份 log，取出四組資訊 |
| `log_info_export.py` | 把給定的那幾份 log 全部解析，寫成一份 JSON |
| `export_document.py` | 匯出文件的形狀（`build_document()`、篩選、機種識別）—— 三支匯出腳本共用 |
| `jira_report.py` | Jira Report Function 的載入與執行、`.7z` 打包 |
| `export_jira_report/` | Jira 報告：兩支入口腳本與使用者的報告樣式（見[該目錄的 README](export_jira_report/README.md)） |
| `samples/` | 寫死內容的測試用 log（六份，見下表） |

**log 的版面與解析不在這個目錄裡**，在
[`script_utils/pps_log_utils.py`](../script_utils/pps_log_utils.py)：
「讀 PPS log」是一種技術能力，不是這個分頁的私有邏輯，CI 與別的腳本都會
想要同一個東西。這個目錄裡的入口腳本只是把它接到請求／回應上。

`samples/` 四份都照真實規格寫，各自蓋一種情況：

| 檔案 | 蓋到的情況 |
|---|---|
| `sample_pass.log` | 五段完整、四個小區域都在、每一階段都 Pass |
| `sample_fail.log` | 同上但 main 判定 Fail，git SHA 帶 `-dirty` |
| `sample_truncated.log` | 在 main 中途結束 —— 驗證不完整的 log 不會讓解析爆掉 |
| `sample_partial.log` | **區段之間有空隙**（進 `gaps`）、**Create Server Result 整段沒跑**（`present` 為 false）、`exit_test` 判定 Fail |
| `sample_pre_fail.log` | **pre 判定 Fail，所以沒有 main 這一段**（`skipped_sections: ["main"]`）—— 檔案是完整的，驗證「少一段」不會被報成中斷 |
| `sample_post_fail.log` | pre / main 都 Pass，但 `create_server_result` 判定 Fail → `post.verdict` 是 `FAIL`；版本字串的 category 帶 `.so`（`Binary(E24T.so)`），驗證那個結尾會被去掉 |

後兩份是刻意的壞資料：每次跑都會驗到「缺東西」那條路，不是只在手動測試裡成立。

這個功能**沒有報告可以承載版號**，所以名稱與版號記在每支入口腳本開頭的診斷輸出裡
（console 第一行）。

## 版本記錄

`FEATURE_VERSION`（`__init__.py`）。版號規則見
[`docs/contributing.md`](../../docs/contributing.md) 的「版號」一節。

| 版號 | 日期 | 說明 |
|---|---|---|
| `v2.0.0` | 2026-12-06 | 首次發版：列出來源路徑該層的 `.log` 檔案 |
| `v2.1.0` | 2026-12-06 | 加上 log 解析（`log_info_parse.py`、`SECTION_FIELDS`）與測試用的 sample log |
| `v2.2.0` | 2026-12-06 | 解析移到 `script_utils/pps_log_utils.py`，本功能只留功能專屬定義 |
| `v2.3.0` | 2026-12-07 | 五段切割（sections / truncated_at）；sample log 改成真實的五段結構，新增 `sample_truncated.log` |
| `v2.4.0` | 2026-12-08 | 測試結果：從 `post` 末尾結果區塊取出判定與 `Time : 開始 -> 結束`，並算出執行時間（`test_result`） |
| `v2.5.0` | 2026-12-08 | Device Info 7 欄改用 `FIELD_RULES`（限定在 `front_info`、行首鍵 + 冒號）；畫面新增 Minor 欄 |
| `v2.6.0` | 2026-12-08 | 移除 Git Info 的 Common lib C / Common lib CPP 兩個分頁（新版 log 沒有這兩組） |
| `v2.7.0` | 2026-12-08 | Log Info 兩欄改由 post 結果區塊推導：Result 吃判定，Execute Time 吃相減的時長 |
| `v2.8.0` | 2026-12-08 | Git Info 三欄改從 `post` 的 `Binary(…) Version : …` 那一行取值（`LINE_RULES`，一條規則一次填多欄），並取出 category 與 build_date |
| `v2.8.1` | 2026-12-08 | Git Info 的 Name 改成顯示 category；`Version :` 後面那個定值移到 `component`（只記錄） |
| `v2.9.0` | 2026-12-08 | Git Info 的 Name 不再取版本字串的 category（來源待定，畫面留空）；category 與 component 都只記錄 |
| `v2.10.0` | 2026-12-08 | Git Info 那一欄改名為 Category 並顯示 category；新增 Pattern Name（判定下一行，只記錄到 JSON） |
| `v2.11.0` | 2026-12-08 | Pattern Info 的 Author / Version 改從 `post` 取值，並記錄 pattern 的 SHA；舊的猜測表（`SECTIONS`）清空 |
| `v2.12.0` | 2026-12-08 | 記錄 `pattern.tool_version`：`front_info` 的 `APP Release Version`（只進 JSON，畫面不顯示） |
| `v2.13.0` | 2026-12-09 | 修正 `post` 的邊界：結束在 `----> Exit Test....` 之後的**第一條** 72 `=`。結果區塊因此落在 `post` 之後，取值範圍改成 `post` 加結果區塊 |
| `v2.14.0` | 2026-12-09 | 結果區塊改以判定那一行為錨點（`post` 之後最後一對分隔線，中間可夾 Dump register / Local log 等區塊）；取值範圍改成 `post` 到檔案結尾 |
| `v3.0.0` | 2026-12-09 | **重新定義五段的邊界**：改用 `----> Start Test....` / `----> Run Pattern....` / `----> Exit Test....` 等階段標記，分隔線不再是邊界。新增階段判定 `verdict`、`post` 的四個小區域（`regions`）與 `gaps`；新增 `sample_partial.log` |
| `v3.1.0` | 2026-12-09 | 支援三種失敗情境：pre 失敗時**沒有 main 這一段**（`skipped_sections`，不再誤報成中斷）、main 失敗、post 失敗（`post.verdict` 由兩個小區域彙總，任一個 Fail 就 Fail）。新增 `sample_pre_fail.log` 與 `sample_post_fail.log` |
| `v3.2.0` | 2026-12-10 | 畫面上的 Log Info 多三列：Pre / Main / Post Process（`info.stage`）。post 的 FAIL 會附上掛掉的小區域，整段沒跑到顯示 `Not Run`；視窗高度 830 → 920 |
| `v3.3.0` | 2026-12-10 | 那三列從畫面上移除（視窗高度改回 830）：畫面只留整次執行的 Result。`info.stage` 四個鍵保留，改成只記錄到 JSON |
| `v3.4.0` | 2026-12-10 | Export JSON：新增 `log_info_export.py`，把清單上全部的 log 匯出成一份 JSON（`EXPORT_SCHEMA_VERSION` 1，路徑相對於 `source_path`）。按鈕接上存檔對話框 |
| `v3.5.0` | 2026-12-13 | 來源清單改成**遞迴**掃描，顯示名稱改成相對於來源路徑的路徑；Export Jira Report 鈕開啟對話框（目前只有版面） |
| `v3.6.0` | 2026-12-13 | Export Jira Report 實作完成：**Jira Report Function** 機制（`export_jira_report/function/<名稱>/`）、`.7z` 打包（`SevenZip_Exe_Path`）、`Only failed log` 篩選、機種版本一致性檢查；結果視窗沿用共用的那一個（不給 `Open log folder`，多一顆停用中的 `Update to Jira`）。匯出文件的組裝抽到 `export_document.py` 給三支腳本共用 |
| `v3.7.0` | 2026-12-13 | 新增 Jira Report Function「Normal」（Total Info + 依 category 分頁的明細表）；category 結尾的 `.so` 去掉（`SCHEMA_VERSION` 18） |
| `v3.8.0` | 2026-12-13 | Jira Report Function 多兩個輸入：`inputs["jira"]`（查 Jira，樣式只出 JQL）與 `inputs["gitlab"]`（組連結）。Normal 的 branch / SHA 連到 GitLab，Pattern / Version 連到 Jira；列依 Pattern 名稱排序。新增設定鍵 `Gitlab_Pattern_Repo_Path` 與 `Jira_Verify_SSL` |
