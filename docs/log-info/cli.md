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

---

## 用命令列看一份 log 切成什麼樣

```bash
python3 tools/pps_log.py <log>              # 切段摘要
python3 tools/pps_log.py <log> --lines      # 再印出每段的前後幾行，核對邊界
python3 tools/pps_log.py <log> --json       # 完整的 JSON
```

```
scripts/log_info/samples/sample_truncated.log  43 行

  section     present    lines               行數   entry
  ------------------------------------------------------
  front_info  yes        1 - 33              33       -
  pre         yes        34 - 38              5       5
  main        yes        39 - 43 *            5       5
  post        -          -                    0       0
  back_info   -          -                    0       -

  * log 在 main 中斷（沒找到它的結束標記）
  找到 19 個欄位
```

拿到一份新的 log、或懷疑邊界切錯時，第一件事就是跑這支看行號對不對；
`--lines` 會把每一段的頭尾印出來，結束標記就落在每段的最後一行。

這支住在 `tools/` 而不是 `scripts/`，因為兩條硬性規則：共用模組不准印
stdout（AUTHORING 3.8），入口腳本不准有自訂的命令列參數（禁止清單）——
後者加了之後，命令列與 Qt 兩條路徑的行為就分岔了。

## log 的五段結構

`pps_log_utils` 認得的 log 由**五個區段組成，順序固定**：

```
行 1                ┐
====（72 個）       │ ← 第 1 條，屬於這一段
                    │ front_info          無 timestamp
====（72 個）       │ ← 第 2 條，屬於這一段
                    │
====（72 個）       ┘ ← 第 3 條才是結尾
                    ┐
                    │ pre                 每行有 timestamp
                    ┘ ← 在標記的前一行結束
----> Run Pattern....┐ ← 這一行屬於 main
                    │ main                每行有 timestamp
----> Exit Test.... ┘ ← 這一行屬於 main，結束這一段
                    ┐
                    │ post                每行有 timestamp
====（72 個）       ┘ ← 結束這一段
                    ┐
                    │ back_info           無 timestamp
EOF                 ┘
```

結束那一行**屬於哪一段要逐段看**：分隔線與 `----> Exit Test....` 屬於它們
結束的那一段，而 `----> Run Pattern....` 屬於**下一段**（`main` 的第一行）
—— `pre` 在它的前一行就結束了。

`front_info` 自己內含兩條分隔線，**第 3 條**才是它的結尾；`post` 遇到下一條
（整份檔案的第 4 條）就結束。所以結束條件除了「長什麼樣」還有「第幾次」，
兩者都寫在 `SECTION_RULES` 裡：

```python
#   (區段名稱, 這一行是不是結束標記, 第幾次出現才算結束, 那一行算不算這一段)
SECTION_RULES = (
    ("front_info", _is_separator,                3, INCLUSIVE),
    ("pre",        _marker(MARKER_RUN_PATTERN),  1, EXCLUSIVE),
    ("main",       _marker(MARKER_EXIT_TEST),    1, INCLUSIVE),
    ("post",       _is_separator,                1, INCLUSIVE),
    ("back_info",  None,                         0, INCLUSIVE),  # 到檔案結尾
)
```

`EXCLUSIVE` 表示結束那一行屬於**下一段**。

計數是**從每一段的開頭重新起算**，不是整份檔案累計 —— 每一段只管自己看到
幾次。少了這個次數，`front_info` 會在第 1 條就被切斷，而後面四段全部跟著
錯位；那種錯位不會報錯，只會讓每一段的行號都不對。

切段是**循序走一遍**，不是「找標頭」。整份檔案掃一遍就夠。

### 邊界的比對規則

| | 規則 |
|---|---|
| `====` | 精確 **72** 個 `=`；帶不帶 timestamp 都認。整份 log 共 4 條：前 2 條在 `front_info` 裡面，第 3 條結束 `front_info`，第 4 條結束 `post` |
| `----> Run Pattern....` | **完全相符，區分大小寫**（**四個點**）；比對的是 message 部分，不是整行。這一行是 `main` 的第一行，不屬於 `pre` |
| `----> Exit Test....` | 同上 |

比對 message 而不是整行，是為了讓「log 裡印出一句提到這個標記的訊息」不會
提早切段。兩個標記在一份 log 裡各只出現一次，狀態機取第一次。

### 一行 log 的結構

```
[2026/11/19 19:37:18:161411(0000:00:00:000001)] [  MSG    ] LOG MESSAGE
 └──────── time ──────────┘ └── elapsed ──┘     └ level ┘   └ message ┘
```

`parse_entry(line)` 把它拆成 `{time, elapsed, level, message}`，不是這個形狀
就回傳 `None`。`level` 已去掉補齊用的空白；**`elapsed` 原樣保留字串、不轉成
數值** —— 單位尚未確認，猜錯會得到一個看起來正常但是錯的數字。

### `sections` 與 `truncated_at`

```json
"sections": {
  "front_info": { "present": true, "complete": true,  "lines": [1, 33],  "line_count": 33 },
  "pre":        { "present": true, "complete": true,  "lines": [34, 38], "line_count": 5, "entry_count": 5 },
  "main":       { "present": true, "complete": false, "lines": [39, 43], "line_count": 5, "entry_count": 5 },
  "post":       { "present": false, "complete": false, "lines": null, "line_count": 0, "entry_count": 0 },
  "back_info":  { "present": false, "complete": false, "lines": null, "line_count": 0 }
},
"truncated_at": "main"
```

| 鍵 | 意思 |
|---|---|
| `present` | 這一段有沒有出現 |
| `complete` | 有沒有找到它的結束標記 |
| `lines` | `[起, 迄]`，**從 1 開始的閉區間**，與編輯器和 `grep -n` 對得起來；不存在時是 `null` |
| `entry_count` | 帶 timestamp 的行數，只有 `pre` / `main` / `post` 有 |
| `truncated_at` | 檔案在哪一段斷掉；五段都完整時是 `null` |

**五個鍵一定都在**，沒出現的段落 `present` 是 `false`。用「鍵在不在」表達有沒有
的話，每個呼叫端都要自己記得判斷，而漏掉的那次是靜默的。

`line_count` 與 `entry_count` 的差值是「有幾行不是 entry 的形狀」—— 例如
`post` 的最後一行是那條 `=`，它沒有 timestamp，所以 3 行只有 2 個 entry。
格式哪天悄悄改了，這個差值是唯一的徵兆。

**log 在中途斷掉不是錯誤**，回應仍然是 `PASS`：那代表那次執行沒跑完，而那正是
使用者要看的資訊。`message` 會附上「log 在 main 中斷」。

### 編碼

以 `utf-8-sig` 讀取：log 由 Windows 上的工具產生，而 Windows 的編輯器會在檔頭
寫一個 BOM。用 `utf-8` 讀的話那三個位元組會變成第一行開頭一個看不見的字元，
症狀是「第一行的鍵就是比對不到」，而肉眼看那一行完全正常。沒有 BOM 時
`utf-8-sig` 的行為與 `utf-8` 相同。

換行交給 Python 的 universal newlines，CRLF 與 LF 都不必特別處理。
無法解碼的位元組以替代字元取代而不中止。
