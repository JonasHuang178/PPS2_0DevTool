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

---

## `log_info_parse.py`

解析一份 log，取出 Pattern / Log / Device / Git 四組資訊。

```
scripts/log_info/log_info_parse.py
```

| | |
|---|---|
| action | `parse_log` |
| 設定鍵 | 無 |
| 參數 | `log_path`（必填）要解析的 log 檔案完整路徑 |

### 跑一次

```bash
cd scripts

echo '{"request_version":"2.0.0","action":"parse_log","source_path":"",
       "config":{},"params":{"log_path":"log_info/samples/sample_pass.log"}}' \
  | python log_info/log_info_parse.py --request-stdin
```

`log_info/samples/` 底下有兩份寫死內容的測試用 log：`sample_pass.log` 與
`sample_fail.log`。

### 回應

```json
{
  "result": "PASS",
  "message": "找到 19 個欄位",
  "detail": "log：…/sample_pass.log",
  "data": {
    "schema_version": 1,
    "found": 19,
    "info": {
      "pattern":            {"author": "…", "version": "…"},
      "log":                {"execute_time": "…", "result": "…"},
      "device":             {"name": "…", "capacity": "…", "version": "…",
                             "model_number": "…", "serial_number": "…",
                             "chip_id": "…"},
      "git_pattern":        {"name": "…", "branch": "…", "sha": "…"},
      "git_common_lib_c":   {"name": "…", "branch": "…", "sha": "…"},
      "git_common_lib_cpp": {"name": "…", "branch": "…", "sha": "…"}
    }
  }
}
```

`info` 的結構**一定完整**：解析不到的欄位是空字串，不是鍵不存在。呼叫端因此
不需要為每一個欄位寫存在性判斷，而漏寫那個判斷的症狀只會在剛好缺那一欄的
log 上出現。

`schema_version`（`LOG_SCHEMA_VERSION`，宣告在 `scripts/log_info/__init__.py`）
是 `info` 這個結構的版號，欄位增刪或改名時累加。

**找到 0 個欄位是 `PASS` 而不是 `FAIL`** —— 那代表「這份 log 不是這個版面」，
而腳本分不出它與「這份 log 壞了」的差別。回 FAIL 會讓使用者在前者看到一個
錯誤訊息框，但他什麼都沒做錯。

### 失敗

| 情況 | `error.code` | `message` |
|---|---|---|
| 沒給 `log_path` | （`script_io` 的必填檢查） | 缺少必填項目：參數 `log_path` |
| 檔案不存在 | `LOG_FILE_NOT_FOUND` | log 檔案不存在：… |

### 當成函式庫用

解析不在這個功能底下，在共用模組 `script_utils/pps_log_utils.py` —— 任何
Python 呼叫端都可以直接用，不必開子行程：

```python
from script_utils import pps_log_utils

info, found = pps_log_utils.parse_file("…/sample_pass.log")
print(info["device"]["name"])

# 已經有內容在手上（例如從 artifact 下載下來的）就不必先落地成檔案
info, found = pps_log_utils.parse_text(text)
```

錯誤以可區分的型別拋出，呼叫端依型別分支，不要比對訊息字串：

| 例外 | 什麼時候 |
|---|---|
| `pps_log_utils.PpsLogNotFound` | 路徑不存在或不是一個檔案 |
| `pps_log_utils.PpsLogError` | 以上所有錯誤的基底 |

### 換成真實的 log 格式

版面的對應表是 `scripts/script_utils/pps_log_utils.py` 的 `SECTIONS`：

```python
SECTIONS = {
    "pattern info": ("pattern", {
        "author":  "author",
        "version": "version",
    }),
    ...
}
```

形狀是「log 的段落名稱 → (結果中的群組鍵, {log 的鍵: 結果中的欄位鍵})」。
**那是唯一描述版面的地方** —— 改它就夠了，解析的程式碼、入口腳本與 Qt 端
都不必動。段落名稱與鍵名的比對不分大小寫、忽略前後與中間多餘的空白。

若真實格式根本不是「段落 + 鍵 : 值」（例如 JSON、XML，或值散在執行紀錄
中間），那要換掉 `parse_text()` 的實作，但 `parse_file()` / `parse_text()`
的介面與 `info` 的形狀不變 —— 入口腳本與 Qt 端一樣不必動。
