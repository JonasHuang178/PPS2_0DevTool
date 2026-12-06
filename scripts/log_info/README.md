# Log Info

讀 log 檔案、取出其中的 Pattern / Log / Device / Git 資訊顯示在畫面上。

目前只有一支入口腳本（列出來源路徑該層的 `.log`）與這個功能專屬的定義
（`__init__.py`）。解析 log 內容與兩個匯出動作的需求尚未定案。

這個功能**沒有報告可以承載版號**，所以名稱與版號記在每支入口腳本開頭的診斷輸出裡
（console 第一行）。

## 版本記錄

`FEATURE_VERSION`（`__init__.py`）。版號規則見
[`docs/contributing.md`](../../docs/contributing.md) 的「版號」一節。

| 版號 | 日期 | 說明 |
|---|---|---|
| `v2.0.0` | 2026-12-06 | 首次發版：列出來源路徑該層的 `.log` 檔案 |
