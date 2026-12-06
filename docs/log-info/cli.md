# Log Info —— 命令列

這個功能的入口腳本可以脫離 Qt 執行。Qt 走 `--request-stdin`，手動驗證走
`--dump-config` 產一份請求再用 `--request` 餵進去。

腳本的請求／回應格式見 [`scripts/AUTHORING.md`](../../scripts/AUTHORING.md)。

## `log_info_list_source.py`

列出來源路徑該層的 `.log` 檔案（不遞迴）。

```
scripts/log_info/log_info_list_source.py
```

| | |
|---|---|
| action | `list_source` |
| 設定鍵 | 無 |
| 參數 | 無 |
| 讀 | 請求 JSON 的 `source_path` |

### 跑一次

```bash
cd scripts

# 看介面
python log_info/log_info_list_source.py --help

# 產一份請求範本，填好 source_path 之後餵進去
python log_info/log_info_list_source.py --dump-config > run.json
python log_info/log_info_list_source.py --request run.json

# 或直接從 stdin（Qt 走這一條）
echo '{"request_version":"2.0.0","action":"list_source",
       "source_path":"/path/to/logs","config":{},"params":{}}' \
  | python log_info/log_info_list_source.py --request-stdin
```

### 回應

```json
{
  "result": "PASS",
  "message": "找到 2 個 .log 檔案",
  "detail": "來源路徑：/path/to/logs",
  "data": {
    "files": [
      {"name": "run2.log",  "path": "/path/to/logs/run2.log"},
      {"name": "run10.log", "path": "/path/to/logs/run10.log"}
    ]
  }
}
```

`files` 已依自然排序排好（數字段落依數值、不分大小寫），呼叫端不需要再排。
找到 0 個是 `PASS` 而不是 `FAIL` ——「這個目錄沒有 log」不是錯誤。

### 失敗

| 情況 | `error.code` | `message` |
|---|---|---|
| `source_path` 為空 | `SOURCE_PATH_EMPTY` | 未指定來源路徑 |
| `source_path` 不是目錄 | （未分類） | 路徑不是一個目錄：… |
