# Log Info

讀 log 檔案、取出其中的 Pattern / Log / Device / Git 資訊顯示在畫面上。

| 檔案 | 做什麼 |
|---|---|
| `__init__.py` | 功能名稱與版號、挑選的副檔名 |
| `log_info_list_source.py` | 列出來源路徑底下整棵樹的 `.log`（遞迴），並依檔名標出失敗的那幾份 |
| `log_info_parse.py` | 解析一份 log，取出四組資訊 |
| `log_info_export.py` | 把給定的那幾份 log 全部解析，寫成一份 JSON |
| `export_document.py` | 匯出文件的形狀（`build_document()`、篩選、機種識別）—— 三支匯出腳本共用 |
| `report_common.py` | 報告樣式的載入與執行、`.7z` 打包、Jira / GitLab 服務（Jira 與 Confluence 共用）|
| `log_info_plan_report.py` | 匯出報告前的規劃：壓縮檔建議檔名、機種版本一致性檢查（兩邊共用）|
| `log_info_run_log_script.py` | 右鍵的 Execute Log Script：對一份 log 執行使用者自己寫的腳本 |
| `log_info_comment_jira.py` | 右鍵的 Update Jira：把一份 log 上傳成附件，並依模板留一則 comment |
| `log_info_create_jira.py` | 右鍵的 Create Jira：依模板建一張新的 issue，並把 log 上傳成附件 |
| `export_jira_report/` | Jira 報告：兩支入口腳本與使用者的報告樣式（見[該目錄的 README](export_jira_report/README.md)） |

**log 的版面與解析不在這個目錄裡**，在
[`script_utils/pps_log_utils.py`](../script_utils/pps_log_utils.py)：
「讀 PPS log」是一種技術能力，不是這個分頁的私有邏輯，CI 與別的腳本都會
想要同一個東西。這個目錄裡的入口腳本只是把它接到請求／回應上。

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
| `v3.8.0` | 2026-12-13 | Jira Report Function 多兩個輸入：`inputs["jira"]`（查 Jira，樣式只出 JQL）與 `inputs["gitlab"]`（組連結）。Normal 的 branch / SHA 連到 GitLab，Pattern / Version 連到 Jira；列依 Pattern 名稱排序。新增設定鍵 `Jira_Verify_SSL`；GitLab 專案路徑寫在樣式最上面的 `GITLAB_REPO_PATH`，不在設定檔 |
| `v3.9.0` | 2026-12-13 | 只留 Normal 一個報告樣式，`_template` / `Summary Table` / `Fail Detail` 與 `samples/` 全部移除 |
| `v3.10.0` | 2026-12-13 | Normal：資料格與 Total Info 的值不再粗體（只剩欄位名、表頭與總計），產出的 HTML 在標籤之間換行；共用結果視窗改成自動換行。修正 `GITLAB_REPO_PATH` 被測試值蓋掉的問題（v3.9.0 誤帶 `Jonas_Huang/pps2-pattern`，正確的預設是空字串） |
| `v3.11.0` | 2026-12-13 | 報告樣式的入口檔案改名為 `export_jira_report.py`（原 `function.py`）；清單上檔名最後一段是 `FAIL` 的那幾列顯示紅色粗體 |
| `v3.12.0` | 2026-12-13 | Normal 查 Jira 改成**一次匯出一句 JQL**（名稱用 `OR` 串起來，25 個一句，上限 2000 筆），原本是一個 pattern 兩句；Test Case 的種類與名稱、版本的標題都改在本地比對 |
| `v3.12.1` | 2026-12-13 | Normal：Result 欄的 PASS / FAIL 改回粗體（整張表只有這一欄是人在掃的，沒有判定時仍是細體）|
| `v3.13.0` | 2026-12-13 | Export Jira Report 的 Export Argument 裡多一格輸入：樣式放一個 `input.txt`（檔案第一行就是那一格的標籤）就會出現，內容原樣進 `inputs["argument"]`。Normal 的標籤是 `Gitlab Repo Path`，預設值取自樣式的 `ARGUMENT_DEFAULT`（原 `GITLAB_REPO_PATH`）；對話框高度 440 → 600 |
| `v3.14.0` | 2026-12-13 | device 的七個欄位改成**只在含有 `Device Information` 的那一行之後找**（`SCHEMA_VERSION` 19）：檔頭在那一行之前還有 `Version :` 時，Version 會取到工具的版本而不是機種的。找不到那一行時七欄留空並留一筆 warn（`[Device Info]` 這種舊檔頭不算） |
| `v3.15.0` | 2026-12-13 | 那一格只剩標籤與輸入（說明拿掉，`input.txt` 現在只有一行）；預設值改由工具讀樣式的 `ARGUMENT_DEFAULT` 直接填進去 |
| `v3.16.0` | 2026-12-13 | `input.txt` 併回樣式：那一格固定叫 `Gitlab Repo Path` 且一直在，預設值讀樣式的 `GITLAB_REPO_PATH`（原 `ARGUMENT_DEFAULT`），參數改名 `argument` → `gitlab_repo_path` |
| `v3.17.0` | 2026-12-13 | Normal 的 Total Info 改成表驅動：列由最上面的 `TOTAL_ROWS`（顯示名稱 + 取值名字）決定，取值函式登記在 `TOTAL_VALUES`，與 Tab Info 的 `COLUMNS` 同一種寫法 |
| `v3.18.0` | 2026-12-14 | 新增報告樣式 **Validation**（由 Normal 複製）：Total Info 六列（多 CFW Version / MST Version / Total Passed，沒有 FW Package Version），明細表七欄（Result 換成 CFW / MST）。那五個的值還沒決定，先回空字串。`COLUMNS` 在這個樣式裡多一個「取值的名字」，取值函式登記在 `COLUMN_VALUES` |
| `v3.19.0` | 2026-12-14 | Validation：CFW Version 接上 Device Info 的 Version-Minor（與 Normal 的 FW Package Version 同一個值與同一條一致性檢查）；MST Version 從 log 的 main 區段找 `Find MST version is '…' from Jira key:`，都找不到顯示 `Not found`，值不一致就報錯 |
| `v3.20.0` | 2026-12-14 | Validation：CFW / MST 兩欄與 Total Passed 接上值。main 區段的 `Pattern support mode:` 決定哪一欄有東西（沒有的反灰），`Current mode is` 決定停在哪一組（前面的那一組算 PASS）；Total Passed 是 `[CFW]：25/40(62.5%), [MST]：0/0(0%)`，反灰不算分母、空白算分母不算分子 |
| `v3.20.1` | 2026-12-14 | Validation：整行 `Pattern support mode:` 找不到時兩格留白（原本是兩格反灰）—— 那是「看不出來」，不是「沒有這一項」 |
| `v3.21.0` | 2026-12-14 | 樣式多一個輸入 `inputs["only_failed"]`（畫面上 `Only failed log` 有沒有勾）。Validation 勾了的話 Total Passed 後面接一段 `(only failed log)` —— 那時候的通過率只是手上這幾份的 |
| `v3.22.0` | 2026-12-14 | 新增報告樣式 **Normal_FW_Compare**（同一隻 pattern 跑很多個 FW 版本）：不檢查 Device Version / Minor，改成只檢查 branch / SHA；依 pattern 名稱分頁，每一列是一個 FW 版本，Total Info 多 Pattern / FW Package Version（幾版 + 是哪幾版）/ Total Passed |
| `v3.23.0` | 2026-12-14 | 新增報告樣式 **Validation_FW_Compare**（Validation 的欄位 + FW Compare 的前提）；`Normal FW Compare` 更名 `Normal_FW_Compare` |
| `v3.23.1` | 2026-12-14 | Validation 的 MST Version 出現好幾個不再報錯，改成全部列出來（`2（a、b）`），與 Validation_FW_Compare 一致 |
| `v3.24.0` | 2026-12-15 | 四個樣式都**不再檢查 branch / SHA**（一批 log 可能是幾次建置分別跑出來的）：Normal / Validation 只剩 Device Version / Minor 的檢查，兩個 `_FW_Compare` 一條都不卡。不一樣的 branch / SHA 改成在 Total Info 那兩列全部列出來（`2（dev、main）`，每一個各自連 GitLab）|
| `v3.25.0` | 2026-12-15 | 判定下一行改讀成 `<category>, <sub-category> - <pattern name>`（`SCHEMA_VERSION` 20）：`info.pattern` 多一個 `sub_category`，`name` 改成 `" - "` 之後那一段 |
| `v3.26.0` | 2026-12-16 | 新增 **Export Confluence Report**：`export_confluence_report/` 與樣式 `Normal`（貼進 Confluence 的 HTML 巨集，分頁用 CSS 的 radio + label 自己做，不用 JavaScript）。共用的部分從 `jira_report.py` 改名 `report_common.py`，規劃腳本移到 `log_info_plan_report.py`（action `plan_jira_report` → `plan_report`）|
| `v3.27.0` | 2026-12-16 | 畫面上多一顆 **Export Confluence Report**。對話框兩種共用（`JiraReportDialog` 改名 `ReportDialog`，隨目的地而異的字串收進 `Kind`）|
| `v3.28.0` | 2026-12-16 | Confluence 的入口腳本多回一個 `storage`：同一份內容包成頁面的 storage format（`<ac:structured-macro ac:name="html">` + CDATA），給之後的自動上傳用 |
| `v3.29.0` | 2026-12-19 | Confluence 版補齊另外三個樣式（`Validation` / `Normal_FW_Compare` / `Validation_FW_Compare`），與 Jira 那邊一一對應；設定檔預留 `Confluence_Server_URL` / `_Access_Token` / `_Verify_SSL`（還沒有程式讀）|
| `v3.30.0` | 2026-12-19 | **Update to Jira** 做好了：結果視窗那顆按鈕問一個 issue key，把報告加在 description 最上面（不覆蓋），有打包就一併上傳附件。新增入口腳本 `log_info_update_jira.py`（action `update_jira`）、`jira_utils.add_issue_attachment()`、`http_utils.send()` 的 multipart 支援；外殼的 `showResultDialog()` 多收一個回呼 |
| `v3.31.0` | 2026-12-19 | log 清單多了**右鍵選單**：`Create Jira`（停用，還沒做）、`Update Jira`（那一份 log 的報告以一則 comment 加到指定的單上）、`Execute Log Script`（子選單，`log_script/<名稱>/log_script.py`，一個資料夾一個腳本）。`update_jira` 多一個 `mode` 參數（`description` / `comment`）|
| `v3.32.0` | 2026-12-19 | 右鍵的 `Update Jira` 改成自己一支 `log_info_comment_jira.py`：**把 log 檔案上傳成附件**，再依腳本最上面的模板留一則 comment（預設三行：判定 / FW 版本 / 附件連結）。原本是把 Normal 報告貼成 comment |
| `v3.32.1` | 2026-12-19 | 留言的模板改用 **wiki markup**（實測 Jira 的 comment 欄吃的是它，不是 HTML）：換行原樣保留，連結寫成 `[檔名|網址]` |
| `v3.32.2` | 2026-12-19 | 留言裡的附件改用 wiki markup 專給附件的寫法 `[^檔名]`（不綁絕對網址）；檔名以 Jira 回的為準，不是本機的 |
| `v3.33.0` | 2026-12-20 | 右鍵的 `Create Jira` 做好了（`log_info_create_jira.py`）：標題、描述、專案、類型、額外欄位都在腳本最上面的模板裡；建單 → 上傳 log → 補描述裡的附件連結。三個右鍵動作至此都是「問一句、跑一支腳本」，之後改行為不必重編 Qt |
| `v3.34.0` | 2026-12-20 | 新增 Log Script **Get Variadic Table**：把 main 區段裡的 `Variadic Table (Format N) - 標題` 抓出來畫成 PNG（`VariadicTable_<標題>.png`，放 log 旁邊）。目前只實作 Format 1，其餘 format 跳過並說明。需要 Pillow |
| `v3.34.1` | 2026-12-20 | Get Variadic Table 的 PNG 改成**畫 log 原樣**（連 `[ MSG ]` 前綴，像截圖），不再自己重畫表格；字型順位改成 Courier New ↔ Liberation Mono 這組等寬相容的，讓兩個系統畫出來的圖差不多 |
| `v3.34.2` | 2026-12-20 | 拿掉「自備字型檔」那個選項，字型只找系統的（Courier New / Liberation Mono，其後 Consolas / DejaVu）|
| `v3.34.3` | 2026-12-20 | Get Variadic Table 找不到表格時改成輸出診斷（各區段行數、整份 log 哪幾行含關鍵字、對不對得上、比對規則），並多了 `SEARCH_SECTIONS`；去前綴改用 parser 的 `parse_entry()`（原本找最後一個 `]`，訊息裡有中括號就會切壞）|
| `v3.34.4` | 2026-12-20 | Get Variadic Table 的預設字型換成 Consolas ↔ DejaVu Sans Mono（原本是 Courier New ↔ Liberation Mono，字形太細）；清單裡列出其他組合與取捨 |
| `v3.35.0` | 2026-12-20 | Log Script 的 `inputs` 多 `script_name` / `script_dir`；Get Variadic Table 的圖改放 `<log 的資料夾>/log-script_<腳本名稱>/<pattern 名稱>/` |
| `v3.36.0` | 2026-12-20 | Log Script 改成**一支 `.py` 一個腳本**（原本是一個資料夾一支 `log_script.py`），可再分一層子資料夾；右鍵的 `Execute Log Script` 改成開一個對話框（左邊清單、右邊顯示那一支的 docstring、底下 Execute）。`Get Variadic Table` 更名 `parsing_VariadicTable.py`，輸出資料夾跟著變成 `log-script_parsing_VariadicTable/<pattern>/` |
| `v3.36.1` | 2026-12-20 | 刪掉兩支示範腳本（`show_summary.py`、`VUC_Validation/parsing_ICV_Training_Data.py`）；多一支 `parsing_VariadicTable_Highlight.py`（前者的複本，待改）|
| `v3.36.2` | 2026-12-20 | 圖的輸出位置改成 `<log 的資料夾>/output/<腳本檔名>/<pattern 名稱>/`；版型多一個可用的 `{log}` |
| `v3.36.3` | 2026-12-20 | Log Script 的 `inputs` 多 `script_relpath`（在 `log_script/` 底下的相對路徑）；子資料夾裡的腳本輸出跟著多一層 `output/<子資料夾>/<腳本>/<pattern>/` |
| `v3.37.0` | 2026-12-20 | Log Script 的說明改讀腳本裡的 `DESCRIPTION`（寫給使用者看；沒有就退回 docstring），兩支現成的腳本都補上 |
| `v3.37.1` | 2026-12-20 | 兩支腳本的 `DESCRIPTION` 改成中文 |
| `v3.38.0` | 2026-12-20 | `parsing_VariadicTable_Highlight.py` 實作完成：依腳本最上面的 `HIGHLIGHT_RULES`（欄位標題、關鍵字、底色）把符合的整列塗底色，支援兩行表頭、`contains`/`equals` 與大小寫開關 |
| `v3.39.0` | 2026-12-20 | Highlight 腳本的規則改成「預設 + 命令列覆寫」：工具按下去吃腳本裡那組預設（也原樣寫進 `DESCRIPTION`），要客製就自己跑 `--rule 欄位=關鍵字:色碼`（可重複、順序即優先順序）。同時修掉每一條規則都比到第一條那一欄的問題 |
| `v3.40.0` | 2026-12-20 | Highlight 的客製條件從 `--rule 欄位=關鍵字:色碼` 改成 `--rules` 吃 JSON（檔名或直接一段）：`title`、`keyword` 必填，`color` 選填（省略用 `DEFAULT_COLOUR`）；陣列順序即優先順序，錯誤會指出第幾條的哪一格 |
| `v3.40.1` | 2026-12-20 | `log_script/` 的每一支腳本各有一份同名的 `.md`（用法、條件、可改的常數、產出位置）；`log_script/README.md` 收斂成機制說明與索引 |
| `v3.40.2` | 2026-12-20 | `parsing_VariadicTable_Highlight.md` 改成完整獨立的一份（原本只寫與另一支的差異）；`log_script/README.md` 加上「每一份都要能單獨看完」的規範 |
| `v3.41.0` | 2026-12-20 | 兩支 Variadic Table 腳本除了 PNG，也把同一批行存一份同名的 `.txt`（可 grep、可 diff、可貼 Jira）。由 `OUTPUTS` 決定產哪些，預設兩種都產；Highlight 多一個 `--png-only`。只留 `"text"` 時連 Pillow 都不用裝 |
| `v3.42.0` | 2026-12-20 | `parsing_VariadicTable.py` 也有命令列入口了（`--log` / `--tables` / `--png-only` / `--title` / `--source-path` / `-v`）。新的 `--tables` 吃一份 JSON（`[{"title": "..."}]`）指定要擷取哪幾張表，兩支腳本都有；Highlight 的 `--rules` 維持管底色 |
| `v3.42.1` | 2026-12-21 | Highlight 的底色在 `--rules` 解析時就驗過，寫錯（少打 `#` 之類）會指出是第幾條並說明合法寫法；寫死在 `HIGHLIGHT_RULES` 裡的錯字也在畫圖時擋下來，不再是 Pillow 的 traceback |
| `v3.43.0` | 2026-12-21 | 兩支 Variadic Table 腳本對齊：修掉子資料夾裡的複本從命令列跑會 `ModuleNotFoundError`（`sys.path` 原本寫死往上數三層），`script_relpath` 改成往上找 `log_script/` 以對齊工具算的路徑，Highlight 的 `DESCRIPTION` 補回格式示意／Format 1 限制／Pillow，參數順序與 `--png-only` 的處理位置也對齊 |
| `v3.44.0` | 2026-12-22 | 兩支 Variadic Table 腳本的 `--tables`／`--title` 支援萬用字元（`*`、`?`、`[abc]`，走 `fnmatch`）；一張表都沒對上的樣式會連同「這份 log 裡有哪些表」一起報出來。順便修掉 `--tables` 的標題被串成逗號字串再切回去，名稱裡有逗號就分不回來的問題 |
| `v3.44.1` | 2026-12-22 | 拿掉 `a\|b` 這種一格多樣式的寫法：和分開寫成兩筆是同一件事，卻多一個「表名裡剛好有 `\|` 怎麼辦」的問題。`*`、`?`、`[abc]` 不受影響 |
| `v3.45.0` | 2026-12-22 | Highlight 的 `--rules` 收空陣列 `[]`，意思是**這一輪不上色**：表照常抓、圖照常畫，一條規則也不套。用途是「這幾張表要出圖但不要顏色，而且要和這支腳本的其他圖放在同一個資料夾」—— 輸出資料夾是照腳本檔名分的，改叫 `parsing_VariadicTable` 的話那幾張圖會落到另一個資料夾去。以前 `[]` 被當成填錯擋下來 |
| `v3.45.1` | 2026-12-22 | 標題比對改成**先比字面、再當樣式**：`Support List Result [CFW]` 這種帶中括號的名字以前對不上自己（`fnmatch` 把 `[CFW]` 當成字元集合），而那是表名的常態寫法，症狀看起來像這份 log 裡沒有那張表。`*`／`?`／`[abc]` 的樣式行為不變。另外「一張表都沒對上」那段訊息改印**原字**，不再印小寫化過的樣子 |
| `v3.46.0` | 2026-12-25 | Execute Log Script 支援一次跑多份：清單每一列多一個勾選框，右鍵作用於勾起來的那幾份（一個都沒勾就作用於游標底下那一行），選單底下有「全部勾選／清除勾選」。一次送 `log_paths` 下去由入口腳本跑迴圈。腳本的 `run(inputs)` 拿到的還是一份 log，寫法不用改；一份失敗不拖垮整批，跑完列出哪幾份沒成 |
| `v3.46.1` | 2026-12-25 | Log list 上方多一個「只顯示 FAIL 的 log」：藏起非 FAIL 的列，右邊顯示份數（`6 份，其中 3 份 FAIL` ／ `顯示 3 / 6 份`）。切換過濾會把每一列的勾選清空 —— 先勾過濾、再從剩下的挑是這個流程的用法。三顆匯出鈕跟著只吃**看得到**的那幾份；過濾到一份不剩時停用。是不是 FAIL 仍由列表腳本的檔名規則決定 |
| `v3.47.0` | 2026-12-25 | Create Jira：專案與類型改由工具設定檔決定（`Function` → `Log Info` → `Jira_Project_Key` / `Jira_Issue_Type`），不再寫在腳本裡；支援一次對勾選的 N 份各建一張單（確認框列出每一份、預設不建、一份失敗不中斷、跑完給對照表）；建完的 key 記回清單那一列（`a.log → PPS2-123`），同一批再按一次會先提醒；結果框改用 HTML，key 可以直接點開。Update Jira 勾超過一份時停用並說明原因 |
| `v3.47.1` | 2026-12-25 | Log list 加搜尋框，規格照 Single Building 那一格：`Filter` + `Clear`、區分大小寫、`*`／`?` 是普通字元、過濾會清空勾選。和「只顯示 FAIL」疊加（兩個條件都成立才顯示）；比對的是檔名，不含建單後掛在後面的 `→ KEY` |
| `v3.47.2` | 2026-12-27 | 兩支 Variadic Table 腳本的命令列入口不再 `import log_info`：改成自己用 `pps_log_utils` 組那一筆 `inputs["log"]`（欄位與 `export_document._export_entry()` 完全相同，實測兩條路的內容一字不差）。複製到只有 `script_utils/` 的地方跑（n8n 那條鏈）不會再丟 `ModuleNotFoundError: No module named 'log_info'` |
