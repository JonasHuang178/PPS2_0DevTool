# Export Confluence Report

把清單上的 log 整理成一段可以貼進 **Confluence HTML 巨集**的 HTML，必要時
連 log 帶一份 JSON 打成一包 `.7z`。

```
export_confluence_report/
├── log_info_export_confluence_report.py   入口腳本（工具的，使用者不碰）
└── function/
    └── Normal/        {export_confluence_report.py, demo.png}
```

機制、`inputs` 的形狀、怎麼寫一個樣式，和 Jira 那邊**完全一樣** ——
見 [`../export_jira_report/README.md`](../export_jira_report/README.md)。
差別只有兩個：

| | Jira | Confluence |
|---|---|---|
| 樣式裡的入口檔名 | `export_jira_report.py` | `export_confluence_report.py` |
| 產出貼到哪裡 | Jira 描述欄的原始碼模式 | 頁面裡的 **HTML 巨集** |

共用的部分在 [`../report_common.py`](../report_common.py)：載入樣式、`.7z`
打包、查 Jira / 組 GitLab 連結的服務。兩邊各寫一份的話，改了其中一邊是靜默的。

## 為什麼要貼進 HTML 巨集

Confluence 的編輯器把貼上的 HTML 當成純文字，所以不能直接貼進頁面。HTML
巨集會把內容原樣放進頁面，表格、連結、顏色才出得來。

**分頁也是自己做的**，不是 Confluence 的 tabs 巨集：巨集沒辦法用貼上的方式
產生，而且不是每個部署都裝了那個 app。`Normal` 用 CSS 的 radio + label 做
分頁，**不用 JavaScript** —— 巨集常常會把 script 濾掉，而 CSS 濾不掉。

同一頁要貼兩份報告時，第二份要改掉樣式最上面的 `REPORT_ID`：兩份用同一個
id 的話，點這邊的分頁、那邊也會跟著換。

## 入口腳本

| | |
|---|---|
| action | `export_confluence_report` |
| 設定鍵 | `SevenZip_Exe_Path`、`Jira_*`、`Gitlab_Server_URL`（全部選填）|
| 參數 | `function_dir`（必填）、`log_paths`、`only_failed`、`archive_path`、`gitlab_repo_path` |
| 回傳 | `html` / `log_count` / `dropped` / `archive_path` / `packed` / `version` / `minor` |

壓縮檔的建議檔名與機種版本一致性檢查，和 Jira 那邊共用
[`../log_info_plan_report.py`](../log_info_plan_report.py)（action `plan_report`）。
