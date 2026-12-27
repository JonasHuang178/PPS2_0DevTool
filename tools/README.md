# tools/ —— 開發用的命令列工具

這兩支在命令列上手動執行，**不是建置步驟**，也**不在 Qt 那條呼叫管線上**。不執行
它們，專案照樣建置得起來、功能照樣跑。

| 檔案 | 做什麼 |
|---|---|
| [`pps_log.py`](pps_log.py) | 把一份 log 切成五段印出來，核對邊界。`python3 tools/pps_log.py <log>` |
| [`make_app_icon.py`](make_app_icon.py) | 產生 Qt 用的圖示資產（產物已提交進 repo，換圖才需要重跑） |

用法分別寫在各自的檔頭，另見 [`docs/log-info/cli.md`](../docs/log-info/cli.md) 與
[`docs/contributing.md`](../docs/contributing.md)。

## 不在這裡的

| 要找的 | 在哪 |
|---|---|
| Qt 會呼叫的功能腳本 | [`scripts/`](../scripts/) |
| n8n／FA 系統那條流程的腳本 | [`n8n/`](../n8n/) |
