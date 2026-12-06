# Log Info

讀 log 檔案、取出其中的 Pattern / Log / Device / Git 資訊顯示在畫面上。

| 檔案 | 做什麼 |
|---|---|
| `__init__.py` | 功能名稱與版號、挑選的副檔名、**log 版面的對應表與解析** |
| `log_info_list_source.py` | 列出來源路徑該層的 `.log` |
| `log_info_parse.py` | 解析一份 log，取出四組資訊 |
| `samples/` | 寫死內容的測試用 log（`sample_pass.log` / `sample_fail.log`） |

解析寫在 `__init__.py` 而不是入口腳本裡，別的呼叫端因此可以
`from log_info import parse_log` 直接用，不必開子行程。

> **`samples/` 裡的版面是暫定的。** 它是為了讓畫面先跑起來而設計的，不是
> 哪一支真實工具的輸出。換成真實格式時**只改 `__init__.py` 的
> `SECTION_FIELDS`**，解析的程式碼與 Qt 端都不必動。

兩個匯出動作（Export JSON / Export Jira Report）的需求尚未定案。

這個功能**沒有報告可以承載版號**，所以名稱與版號記在每支入口腳本開頭的診斷輸出裡
（console 第一行）。

## 版本記錄

`FEATURE_VERSION`（`__init__.py`）。版號規則見
[`docs/contributing.md`](../../docs/contributing.md) 的「版號」一節。

| 版號 | 日期 | 說明 |
|---|---|---|
| `v2.0.0` | 2026-12-06 | 首次發版：列出來源路徑該層的 `.log` 檔案 |
| `v2.1.0` | 2026-12-06 | 加上 log 解析（`log_info_parse.py`、`SECTION_FIELDS`）與測試用的 sample log |
