# Export Confluence Report

把清單上的 log 整理成一段可以貼進 **Confluence HTML 巨集**的 HTML，必要時
連 log 帶一份 JSON 打成一包 `.7z`。

```
export_confluence_report/
├── log_info_export_confluence_report.py   入口腳本（工具的，使用者不碰）
└── function/
    ├── Normal/                 {export_confluence_report.py, demo.png}
    ├── Normal_FW_Compare/      同上
    ├── Validation/             同上
    └── Validation_FW_Compare/  同上
```

四個樣式和 Jira 那邊**一一對應**，內容也一樣（同樣的欄位、排序、超連結、
一致性檢查），差別只有分頁怎麼做：Jira 用 jeditor 的分頁，這邊自己帶 CSS。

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
| 回傳 | `html` / **`storage`** / `log_count` / `dropped` / `archive_path` / `packed` / `version` / `minor` |

壓縮檔的建議檔名與機種版本一致性檢查，和 Jira 那邊共用
[`../log_info_plan_report.py`](../log_info_plan_report.py)（action `plan_report`）。

## `storage`：給自動上傳用的那一份

`html` 是給人複製、貼進 HTML 巨集的；`storage` 是同一份內容包成 Confluence
頁面的 **storage format**，之後直接送 REST API 用：

```xml
<ac:structured-macro ac:name="html" ac:schema-version="1">
  <ac:plain-text-body><![CDATA[ …那一整塊 HTML… ]]></ac:plain-text-body>
</ac:structured-macro>
```

這個形狀是從實際頁面確認來的（手動插入 HTML 巨集、貼上報告，再用 REST API
把頁面讀回來），不是猜的 —— 巨集名稱各家 app 不同，猜錯的話上傳會成功，但
頁面上會出現一個「找不到巨集」的紅框。

兩份從同一份產出包出來（見 `report_common.confluence_storage()`），所以不會
有「畫面上看到的和上傳上去的不一樣」這種事。

## 設定檔

目前這個功能**不需要任何設定**（報告產出來讓人複製）。設定檔的 `Service`
底下預留了三個鍵給之後的自動上傳用，現在沒有任何程式讀它們：

| 鍵 | 之後用來 |
|---|---|
| `Confluence_Server_URL` | 伺服器位址 |
| `Confluence_Access_Token` | 個人存取權杖 |
| `Confluence_Verify_SSL` | 連線是否驗證憑證 |

只有這三個 —— 它們是「怎麼連上那台機器」，不管報告最後發到哪一頁。**「發到
哪裡」那一類的鍵先不放**：要發到固定一頁、還是在某一頁底下新建子頁，還沒
決定，而鍵名一旦先寫進設定檔，使用者就會去填它，填了卻沒有作用。
