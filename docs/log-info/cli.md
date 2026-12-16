# Log Info —— 命令列

這個功能的入口腳本可以脫離 Qt 執行。Qt 走 `--request-stdin`，手動驗證走
`--dump-config` 產一份請求再用 `--request` 餵進去。

腳本的請求／回應格式見 [`scripts/AUTHORING.md`](../../scripts/AUTHORING.md)。

## `log_info_list_source.py`

列出來源路徑底下**整棵樹**的 `.log` 檔案（遞迴）。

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
  "message": "找到 3 個 .log 檔案",
  "detail": "來源路徑：/path/to/logs",
  "data": {
    "files": [
      {"name": "run1/a_FAIL.log", "path": "/path/…/run1/a_FAIL.log", "failed": true},
      {"name": "run2/run.log",    "path": "/path/…/run2/run.log",    "failed": false},
      {"name": "top.log",         "path": "/path/…/top.log",         "failed": false}
    ]
  }
}
```

`name` 是**相對於 `source_path` 的路徑**，不是檔名。遞迴之後同名檔案是常態
（每個資料夾裡都有一份 `run.log`），只給檔名的話清單上會出現好幾列一模一樣
的字，而使用者無從分辨。檔案就在來源路徑那一層時，這個值就等於檔名。

`failed` 是**依檔名**判定的：去掉副檔名、用 `_` 切開，最後一段是 `FAIL`
（不分大小寫）就是 `true`。畫面上那幾列顯示紅色粗體。

不開檔 —— 這一步只是列清單，開一百份 log 只為了決定清單的顏色，會讓切換
來源路徑從瞬間變成等好幾秒。真正的判定（`[Test Fail]`）在 `log_info_parse.py`
那一步，選到那一份時才做。兩者不一致時以後者為準。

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
       "config":{},"params":{"log_path":"/path/to/run.log"}}' \
  | python log_info/log_info_parse.py --request-stdin
```

### 回應

```json
{
  "result": "PASS",
  "message": "找到 20 個欄位；Test Fail，執行 00:01:45",
  "detail": "log：…/run.log",
  "data": {
    "schema_version": 3,
    "found": 19,
    "test_result": {
      "present":          true,
      "lines":            [49, 50],
      "verdict":          "FAIL",
      "verdict_text":     "Test Fail",
      "start_time":       "2026/11/19 19:37:18",
      "end_time":         "2026/11/19 19:39:03",
      "duration_seconds": 105.0,
      "duration":         "00:01:45"
    },
    "info": {
      "pattern":            {"author": "…", "version": "…", "sha": "…",
                             "name": "…", "category": "…",
                             "sub_category": "…", "name_line": "…",
                             "tool_version": "…"},
      "log":                {"execute_time": "…", "result": "…"},
      "device":             {"name": "…", "capacity": "…", "version": "…",
                             "minor": "…", "model_number": "…",
                             "serial_number": "…", "chip_id": "…"},
      "git_pattern":        {"category": "…", "branch": "…", "sha": "…",
                             "component": "…", "build_date": "…"}
    }
  }
}
```

`info` 的結構**一定完整**：解析不到的欄位是空字串，不是鍵不存在。呼叫端因此
不需要為每一個欄位寫存在性判斷，而漏寫那個判斷的症狀只會在剛好缺那一欄的
log 上出現。

`schema_version`（`SCHEMA_VERSION`，宣告在
`scripts/script_utils/pps_log_utils.py`）是**整個 `data` 結構**的版號，鍵增刪
或改名時累加：

| 版 | 變動 |
|---|---|
| 1 | 只有 `info` |
| 2 | 加上 `sections` 與 `truncated_at` |
| 3 | 加上 `test_result` |
| 4 | `info.device` 加上 `minor` |
| 5 | 移除 `info.git_common_lib_c` 與 `info.git_common_lib_cpp`（新版 log 沒有這兩組） |
| 6 | `info.log` 改由 `test_result` 推導；`execute_time` 的語意從**時間點**變成**時長** |
| 7 | `info.git_pattern` 改從 `post` 的版本字串取值，並加上 `category` 與 `build_date` |
| 8 | `git_pattern.name` 改成放 category；原本的定值移到 `component` |
| 9 | `git_pattern.name` 不再由版本字串填值（來源待定）；`category` 鍵回來，與 `component` 並存 |
| 10 | Git Info 那一欄改名為 **Category**（`git_pattern.name` 移除）；`info.pattern` 加上 Pattern Name 的三個鍵 |
| 11 | `info.pattern` 的 `author` / `version` 改從 `post` 取值，並加上 `sha` |
| 12 | `info.pattern` 加上 `tool_version`（`front_info` 的 `APP Release Version`） |
| 13 | `post` 改成結束在**第一條**分隔線；結果區塊因此落在 `post` 之後（`sections.post` 與 `test_result.lines` 的行號都變了） |
| 14 | 結果區塊改成以判定那一行為錨點（不再數分隔線）；取值範圍改成 `post` 到檔案結尾 |
| 15 | **重新定義五段的邊界**（改用 `----> Start Test....` 等階段標記，分隔線不再是邊界）；加上階段判定 `verdict`、`post.regions`（四個小區域）與 `gaps` |
| 16 | `post` 也有 `verdict`（由兩個小區域彙總）；加上 `skipped_sections`（整段沒跑到的區段），`truncated_at` 不再把它們誤報成中斷 |
| 17 | `info` 加上 `stage` 群組（各段的階段判定與 `failed`，只記錄不顯示） |
| 18 | category 結尾的 `.so` 去掉（`mp_cpp.so` → `mp_cpp`）。影響 `git_pattern.category` 與 `pattern.category` |
| 19 | `info.device` 的七個欄位只在**含有 `Device Information` 的那一行之後**找（原本是整段 `front_info`）—— 檔頭在那一行之前還有 `Version :` 時會取錯。找不到那一行時七欄留空，並留一筆 warn |
| 20 | 判定下一行的格式改讀成 `<category>, <sub-category> - <pattern name>`：`info.pattern` 多一個 `sub_category`，而 `name` 現在是 `" - "` **之後**那一段（原本把兩段當成同一個名稱重複兩次，相同就留一份）|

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

info, found = pps_log_utils.parse_file("…/run.log")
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

## `log_info_export.py`

把清單上的 log 全部解析一遍，寫成一份 JSON。

```
scripts/log_info/log_info_export.py
```

| | |
|---|---|
| action | `export_json` |
| 設定鍵 | 無 |
| 參數 | `out_path`（必填）寫到哪裡；`log_paths` 要匯出的 log 完整路徑清單 |

要匯出哪幾份**由呼叫端給**，這支腳本不自己去掃目錄 —— 畫面上那一份清單才是
使用者要的那一份。中間重新掃一次的話，檔案在這期間增減，匯出的內容就和他看著
的畫面不一樣，而他不會知道。

### 跑一次

```bash
cd scripts

echo '{"request_version":"2.0.0","action":"export_json",
       "source_path":"/path/to/logs","config":{},
       "params":{"out_path":"/tmp/out.json",
                 "log_paths":["/path/to/logs/run1.log",
                              "/path/to/logs/run2.log"]}}' \
  | python log_info/log_info_export.py --request-stdin
```

### 匯出的檔案

```json
{
  "schema_version": 1,
  "exported_at": "2026-12-10T15:10:29+08:00",
  "tool": {
    "name": "PPS 2.0 DevTool",
    "version": "v2.0.0",
    "feature": "Log Info",
    "feature_version": "v3.6.0",
    "parse_schema_version": 18
  },
  "source_path": "D:\\PPS2\\logs",
  "log_count": 6,
  "logs": [
    {
      "file": { "name": "sample_fail.log", "path": "sample_fail.log" },
      "parsed": true,
      "found": 25,
      "info": { "log": {…}, "pattern": {…}, "stage": {…}, "device": {…}, "git_pattern": {…} }
    }
  ]
}
```

| 鍵 | 用途 |
|---|---|
| `schema_version` | **這份匯出檔案**的版號（`log_info.EXPORT_SCHEMA_VERSION`） |
| `exported_at` | 匯出時間，ISO 8601 帶時區位移 —— 這份檔案會被寄給別人、貼進 Jira，少了位移就看不出差幾個小時 |
| `tool` | 產生這份檔案的工具與功能版號 |
| `tool.parse_schema_version` | 每一筆 `info` 的結構版號。與上面的 `schema_version` 是兩回事：那個是「整份檔案長什麼樣」，這個是「每一筆長什麼樣」 |
| `source_path` | **唯一的絕對路徑**，其餘路徑都相對於它 |
| `log_count` | `logs` 有幾筆 |
| `logs[]` | 一份 log 一個元素，順序就是畫面上的順序 |
| `logs[].file.path` | **相對於 `source_path`**。不在它底下時原樣留絕對路徑（Windows 跨磁碟機沒有相對路徑可言） |
| `logs[].parsed` | 這一份有沒有解析成功 |
| `logs[].error` | 只在 `parsed` 為 `false` 時有：`code` 與 `message` |
| `logs[].found` | 這一份找到幾個值 |
| `logs[].info` | 與畫面吃的**同一個形狀**（見上面 `info.*` 那幾張表），含只記錄不顯示的欄位 |

三個設計決定：

* **`logs` 是陣列，不是以檔名當鍵的物件。** 檔名會重複（不同目錄的同名 log），
  當鍵會默默蓋掉其中一份 —— 匯出 6 份得到 5 筆，而檔案裡看不出少了誰。陣列
  同時保住清單的順序。
* **解析失敗的 log 仍然留在陣列裡**，`parsed` 為 `false` 並附上原因，`info`
  是一份空殼。直接跳過的話，「清單 6 份、檔案裡 5 筆」沒有任何地方說得出少的
  是哪一份；`info` 給空殼而不是省略，讀的人才能無條件走
  `logs[i].info.device.name`。
* **路徑用相對的。** log 的絕對路徑裡通常有使用者名稱或磁碟機代號，換一台
  機器就對不上。一個絕對的錨點（`source_path`）加上相對的其餘部分，整份檔案
  在別台機器上仍然讀得懂。

### 失敗

| 情況 | `error.code` | 行為 |
|---|---|---|
| `log_paths` 是空的 | `EXPORT_NO_LOGS` | 不寫檔。寫一份空的給使用者，他要打開才知道這次白做了 |
| 寫檔失敗（目錄不存在、沒權限、磁碟滿） | `EXPORT_WRITE_FAILED` | 不寫檔 |
| 其中幾份 log 解析不出來 | 無 —— 仍然是 `PASS` | 檔案照樣產出，那幾份在裡面且 `parsed` 為 `false`。回 `FAIL` 會讓使用者以為沒有檔案 |

---

## `export_jira_report/` 的兩支入口腳本

把清單上的 log 整理成一段貼得進 Jira 的 HTML，必要時連 log 帶一份 JSON 打成
一包 `.7z`。報告長什麼樣由**使用者自己的** `export_jira_report.py` 決定 —— 機制、資料夾
結構與怎麼寫一個樣式，見
[`scripts/log_info/export_jira_report/README.md`](../../scripts/log_info/export_jira_report/README.md)。

```
scripts/log_info/log_info_plan_report.py                        （Confluence 也用這一支）
scripts/log_info/export_jira_report/log_info_export_jira_report.py
scripts/log_info/export_confluence_report/log_info_export_confluence_report.py
```

| | `log_info_plan_report.py` | `log_info_export_jira_report.py` |
|---|---|---|
| action | `plan_report` | `export_jira_report` |
| 設定鍵 | 無 | `SevenZip_Exe_Path`（選填，只有打包時用得到） |
| 參數 | `function_name`（必填）、`log_paths`、`only_failed` | `function_dir`（必填）、`log_paths`、`only_failed`、`archive_path`（空 = 不打包）、`gitlab_repo_path`（畫面上那一格填的 `群組/專案`，原樣交給樣式） |
| 回傳 | `suggested_name` / `log_count` / `dropped` / `version` / `minor` | `html` / `log_count` / `dropped` / `archive_path` / `packed` / `version` / `minor` |

規劃那一支只在勾了 `Save as .7z` 時跑：存檔對話框得在開工之前出現，而建議檔名
裡的機種版本只有解析過才知道。

### 跑一次

```bash
cd scripts

echo '{"request_version":"2.0.0","action":"export_jira_report",
       "source_path":"/path/to/logs","config":{},
       "params":{"function_dir":"log_info/export_jira_report/function/Normal",
                 "log_paths":["/path/to/logs/run1.log"],
                 "only_failed":false,"archive_path":""}}' \
  | python log_info/export_jira_report/log_info_export_jira_report.py --request-stdin
```

### 壓縮包裡有什麼

```
log_info.json          與 Export JSON 同形狀（篩選後的那幾份）
<log…>                 保留相對於來源路徑的子目錄層級
```

**不記錄是哪一個樣式產生的**：拿到這包的人不需要知道，要重新產生報告的話他用
工具再跑一次。固定檔名 `log_info.json` 而不是帶時間戳 —— 日後「拿這包重新產生
同一張表」才不必先去猜檔名。

### 失敗

| 情況 | `error.code` |
|---|---|
| `log_paths` 是空的 | `JIRA_NO_LOGS` |
| 勾了 `only_failed`，但一份 `[Test Fail]` 都沒有 | `JIRA_NO_FAILED_LOGS` |
| 清單上的 log 機種 Version / Minor 不一致 | `JIRA_DEVICE_MISMATCH` |
| 樣式資料夾不存在 | `JIRA_FUNCTION_NOT_FOUND` |
| `export_jira_report.py` 匯入／執行失敗，或回傳的不是非空字串 | `JIRA_FUNCTION_FAILED` |
| 7z 沒設定／不存在／執行失敗，或要打包的 log 不見了 | `JIRA_ARCHIVE_FAILED` |

機種版本不一致為什麼是失敗而不是挑一個：檔名上寫其中一個，拿到這包的人會以為
整包都是那個版本，而沒有任何地方會提醒他不是。解析不出機種的那幾份不列入比較，
否則任何一份壞掉的 log 都會讓整次匯出做不成。

打包失敗時整次回 `FAIL`，即使 HTML 已經產出來了 —— 使用者勾了 `.7z`，他要的是
「報告 + 壓縮包」。回 `PASS` 只給報告的話，他要到找不到那個檔案才會發現，而那
時候報告已經貼出去了。

---

## 用命令列看一份 log 切成什麼樣

```bash
python3 tools/pps_log.py <log>              # 切段摘要
python3 tools/pps_log.py <log> --lines      # 再印出每段的前後幾行，核對邊界
python3 tools/pps_log.py <log> --json       # 完整的 JSON
```

```
run_post_fail.log  46 行

  section     present    lines               行數   entry     判定
  --------------------------------------------------------------
  front_info  yes        1 - 14              14       -      -
  pre         yes        15 - 17              3       3   PASS
  main        yes        18 - 21              4       4   PASS
  post        yes        22 - 31             10      10   FAIL
    └ exit_test              22 - 25           4 行  PASS
    └ create_server_result   26 - 28           3 行  FAIL
    └ pattern_result         29 - 29           1 行  -     value=PASS
    └ copy_result            30 - 31           2 行  -     folder=D:\PPS2\logs file=E24T_run.log
  back_info   yes        32 - 46             15       -      -

  五段完整
  找到 21 個欄位
```

pre 判定 FAIL 的 log 少了 `main` 整段，但檔案是完整的：

```
run_pre_fail.log  42 行

  section     present    lines               行數   entry     判定
  --------------------------------------------------------------
  front_info  yes        1 - 14              14       -      -
  pre         yes        15 - 18              4       4   FAIL
  main        -          -                    0       0      -
  post        yes        19 - 27              9       9   PASS
    └ exit_test              19 - 21           3 行  PASS
    └ create_server_result   22 - 24           3 行  PASS
    └ pattern_result         25 - 25           1 行  -     value=FAIL
    └ copy_result            26 - 27           2 行  -     folder=D:\PPS2\logs file=E30T_run.log
  back_info   yes        28 - 42             15       -      -

  log 完整，但這幾段整段沒跑到：main
    main：pre 判定 FAIL 時不會跑 pattern，所以沒有 `----> Run Pattern....`
  找到 21 個欄位
```

檔案在中途斷掉又是另一回事：

```
run_truncated.log  24 行

  section     present    lines               行數   entry     判定
  --------------------------------------------------------------
  front_info  yes        1 - 14              14       -      -
  pre         yes        15 - 19              5       5   PASS
  main        yes        20 - 24 *            5       5      -
  post        -          -                    0       0      -
  back_info   -          -                    0       -      -

  * log 在 main 中斷（沒找到它的結束標記）
    → 用 --markers 看檔案裡長得像邊界的行差在哪裡
  找到 8 個欄位
```

拿到一份新的 log、或懷疑邊界切錯時，第一件事就是跑這支看行號對不對；
`--lines` 會把每一段的頭尾印出來，結束標記就落在每段的最後一行。

> 下面那幾段輸出是實際跑出來的樣子，用的 log 不在版控裡（檔名只是示意）。

這支住在 `tools/` 而不是 `scripts/`，因為兩條硬性規則：共用模組不准印
stdout（AUTHORING 3.8），入口腳本不准有自訂的命令列參數（禁止清單）——
後者加了之後，命令列與 Qt 兩條路徑的行為就分岔了。

## log 的五段結構

`pps_log_utils` 認得的 log 由**五個區段組成，順序固定**，邊界由**階段標記**
決定（72 個 `=` 的分隔線**不再是邊界**，只是內容）：

```
行 1                                       ┐
  ====（72 個）                            │
  PPS 2.0 …                                │
  ====（72 個）                            │ ① front_info      無 timestamp
  APP Release Version ： v1.0              │
  DeviceName ： 0x5027 …                   │
  ====（72 個）                            │
                                           ┘ ← 在 Start Test 的前一行結束

----> Start Test....                       ┐ ← 含這一行
  …                                        │ ② pre             每行有 timestamp
----> Start Test....Pass ／ Fail           ┘ ← 含這一行；判定在這裡

----> Run Pattern....                      ┐ ← 含這一行
  Step 1/4 …                               │ ③ main            每行有 timestamp
----> Run Pattern....Pass ／ Fail          ┘ ← 含這一行；判定在這裡

----> Exit Test....                        ┐ ← 含這一行    ┐
  …                                        │ 4-1 exit_test │
----> Exit Test....Pass ／ Fail            ┘ ← 判定在這裡  │
                                                           │
----> Create Server Result....             ┐               │ ④ post
  …                                        │ 4-2 create_…  │   每行有
----> Create Server Result....Pass ／ Fail ┘ ← 判定在這裡  │   timestamp
                                                           │
---->Pattern Result = …                    ← 4-3 只有這一行│
                                                           │
---->Copy Result info log folder = …       ┐ 4-4 兩行      │
Copy Result File(…)                        ┘               ┘ ← 在分隔線的前一行結束

====（72 個）                              ┐ ← 含這一行，是這一段的第一行
  Dump register …                          │
  ====（72 個）                            │
  Local log ： …                           │ ⑤ back_info       無 timestamp
  ====（72 個）                            │ ← 結果區塊的開頭
    [Test Fail ]                           │
    CATEGORY, …                            │
    Time : 開始 -> 結束                    │
  ====（72 個）                            │ ← 結果區塊的結尾
  [Summary] …                              │
EOF                                        ┘
```

每一段（除了 `front_info`）**自己去找自己的開頭**，所以區段之間可能有行誰都
不屬於 —— 那些行進 `gaps`，見下面。

```python
#   (區段名稱, 開始判定, 結束判定, 結束那一行算不算這一段)
SECTION_RULES = (
    ("front_info", None,                        _true_when(_marker(MARKER_START_TEST)), EXCLUSIVE),
    ("pre",        _marker(MARKER_START_TEST),   _stage_end(MARKER_START_TEST),          INCLUSIVE),
    ("main",       _marker(MARKER_RUN_PATTERN),  _stage_end(MARKER_RUN_PATTERN),         INCLUSIVE),
    ("post",       _marker(MARKER_EXIT_TEST),    _true_when(_is_separator),              EXCLUSIVE),
    ("back_info",  _is_separator,                None,                                   INCLUSIVE),
)
```

`EXCLUSIVE` 表示結束那一行屬於**下一段**。`post` 因此在分隔線的前一行結束，
而那條線是 `back_info` 的第一行 —— 同一個邊界，兩段共用一個判定。

**`post` 的結尾綁在分隔線上，不綁在 Copy Result 的第二行**：那一步沒跑到的話
（上傳失敗、中途中斷），綁在 Copy Result 上會讓整段 `post` 都不見；綁在分隔線
上則是「缺哪一個小區域」由小區域自己的 `present` 表達，`post` 的範圍不受影響。

### `post` 裡的四個小區域

`sections.post.regions` 底下，順序固定：

| 區域 | 開始 | 結束 | 取到的值 |
|---|---|---|---|
| `exit_test` | `----> Exit Test....` | `…Pass` / `…Fail` | `verdict` |
| `create_server_result` | `----> Create Server Result....` | `…Pass` / `…Fail` | `verdict` |
| `pattern_result` | `---->Pattern Result = ` | 同一行 | `value`（`= ` 後面全部） |
| `copy_result` | `---->Copy Result info log` | **固定兩行** | `folder`、`file` |

每一個都有自己的 `present` / `complete` / `lines`，所以缺一個不影響其他的。
`copy_result` 只有一行時 `complete` 是 `false`，`folder` 仍然取得到、`file`
是缺的 —— 行數不足就是那次執行沒寫完，不是程式的錯。

### 階段判定（`verdict`）

`pre`、`main`、`exit_test`、`create_server_result` 的結束標記**本身就帶
Pass / Fail**，所以每一段都有自己的判定：

```json
"sections": {
  "pre":  { "verdict": "PASS", … },
  "main": { "verdict": "FAIL", … },
  "post": { "regions": { "exit_test": { "verdict": "PASS", … } } }
}
```

判定與「這一行是結束標記」是**同一次比對**決定的，不是先切段再回頭找判定：
分兩次比對就有兩套字串常數，而改了一邊沒改另一邊是靜默的。

這四段的 `verdict` 鍵**一定在**（沒抓到就是空字串）—— 不然呼叫端分不出
「這一段沒有判定這回事」與「這一段的判定沒抓到」。

`post` 自己沒有帶 Pass / Fail 的結束標記，它的判定是**彙總**出來的：

| `exit_test` | `create_server_result` | `post.verdict` |
|---|---|---|
| `PASS` | `PASS` | `PASS` |
| `FAIL` | 任何（含整段沒跑到） | `FAIL` |
| `PASS` | `FAIL` | `FAIL` |
| 都沒有判定 | | `""`（空字串） |

規則是**任一個 Fail 就算 post 失敗**，不是「全部 PASS 的反面」—— 兩者在
「其中一個沒跑到」時不一樣，而那正是 post 失敗最常見的樣子：Exit Test 掛了，
Create Server Result 根本沒開始。一個判定都沒有時是空字串而不是 `PASS` ——
「沒有資訊」和「通過」混成同一個值的話，log 格式改掉之後畫面上會顯示一次
漂亮的 PASS。

整次執行的判定又是另一回事，在 `test_result.verdict`（結果區塊的
`[Test Pass ]` / `[Test Fail ]`）。

### 整段沒跑到（`skipped_sections`）

**某一段不存在，不代表這份 log 壞了。** 常見的三種情形：

| 情形 | 區段 | 表現 |
|---|---|---|
| pre 判定 `FAIL` | 不會有 `main`（沒有 `----> Run Pattern....`），但 `post` 與 `back_info` 照樣寫完 | `skipped_sections: ["main"]`，`truncated_at: null` |
| main 判定 `FAIL` | 五段都在 | `main.verdict: "FAIL"` |
| post 失敗 | `exit_test` 或 `create_server_result` 其中一個 `FAIL` | `post.verdict: "FAIL"`；沒跑到的小區域 `present: false` |

```json
"skipped_sections": ["main"],
"truncated_at": null
```

`skipped_sections` 與 `truncated_at` 是**兩個不同的事實**，所以是兩個鍵：

* **沒跑到**：中間少一段，但後面的段落都在 —— 檔案是完整的。
* **中斷**：最後一段沒寫完，或它後面的段落全都不在 —— 檔案在那裡結束。

`truncated_at` 因此看的是**最後一段存在的區段**，不是「第一個 `present` 為
假的區段」。後者會把 pre 失敗的正常 log 報成「在 main 中斷」，而使用者會去
找一份其實好端端的 log 的毛病。

### `gaps`：不屬於任何區段的行

每一段自己找自己的開頭，所以中間可能有行落在所有區段之外：

```json
"gaps": [
  { "after": "pre", "before": "main", "lines": [18, 18], "line_count": 1 }
]
```

這些行**不會靜靜消失**。漏掉的行如果不出現在任何地方，之後沒人會發現 ——
而「某一段少了幾行」正是邊界規則出錯時的第一個徵兆。

### 收尾那一帶

`post` 之後的分隔線**有幾條不固定**：收尾被切成好幾個區塊（Dump register、
Local log、結果區塊），全部在 `back_info` 裡。所以：

- **結果區塊不靠數分隔線找**，靠判定那一行當錨點（見下面的 `test_result`）
- 版本字串、`Author / Version` 那幾行落在哪一個區塊裡沒有意義，所以那些規則
  搜的是 **`post` 開頭到檔案結尾**（`TAIL_REGION`），不是單一區段

範圍開得寬是刻意的：那幾個 regex 都夠具體，多掃幾十行不會掃到別的東西；而且
每條規則取**第一個**對上的，`post` 的行排在前面，所以同一種字串在收尾又出現
一次時，取到的仍然是 `post` 裡那一個。

### 邊界的比對規則

| | 規則 |
|---|---|
| 階段標記 | **完全相符，區分大小寫**；比對的是 message 部分（前後空白會去掉），不是整行 |
| 結束標記 | 開始標記 + `Pass` 或 `Fail`。只認這兩個字，大小寫也要一樣 |
| `---->Pattern Result = ` / `---->Copy Result info log` | ⚠ **箭頭後面沒有空格**（其他四個有）。照 log 原樣寫 —— 寫錯一個空格那一段就永遠比對不到，而症狀只是它的 `present` 永遠是 `false`，看起來像「這次執行沒跑到那一步」 |
| `====` | 精確 **72** 個 `=`；帶不帶 timestamp 都認。**不決定區段邊界**，只有 `post` 的結尾／`back_info` 的開頭、以及結果區塊靠它 |

比對 message 而不是整行，是為了讓「log 裡印出一句提到這個標記的訊息」不會
提早切段。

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
| `truncated_at` | 檔案在哪一段斷掉；沒有斷掉時是 `null`。判斷依據是**最後一段存在的區段** |
| `skipped_sections` | 整段沒跑到、但後面的段落還在的區段（例如 pre 失敗時的 `main`）。空的時候是 `[]` |

**五個鍵一定都在**，沒出現的段落 `present` 是 `false`。用「鍵在不在」表達有沒有
的話，每個呼叫端都要自己記得判斷，而漏掉的那次是靜默的。

`line_count` 與 `entry_count` 的差值是「有幾行不是 entry 的形狀」—— 例如
`post` 的最後一行是那條 `=`，它沒有 timestamp，所以 3 行只有 2 個 entry。
格式哪天悄悄改了，這個差值是唯一的徵兆。

**log 在中途斷掉不是錯誤**，回應仍然是 `PASS`：那代表那次執行沒跑完，而那正是
使用者要看的資訊。`message` 會附上「log 在 main 中斷」。

### 欄位怎麼取值

畫面上每一欄一條規則，寫在 `FIELD_RULES`：

```python
#  區段          群組      欄位             取值
("front_info", "device", "name",     prefix_value("DeviceName")),
("front_info", "device", "chip_id",  prefix_value("Chip ID")),
```

每一條都**限定到一個區段**。對整份檔案掃的話，執行紀錄那幾百行裡任何一行只要
長得像就會被取走，而那種取錯沒有症狀 —— 畫面上是一個看起來正常的值。

`prefix_value("Chip ID")` 的意思是「行首是 `Chip ID`，接著冒號，取冒號後面的
全部」。比對時：

- **不分大小寫**（大小寫在這裡不帶意義，而比對失敗是靜默的）
- 鍵裡的空白放寬成「零或多個空白」，所以 `Chip ID` 也認得 `ChipID` 與
  `Chip  ID` —— 同一份 log 裡 `Chip ID` 有空格、`ModelNumber` 沒有，那是排版
  習慣不是語意
- **半形 `:` 與全形 `：` 都收**。只認一個而猜錯的症狀是「這一欄永遠空白」，
  沒有任何錯誤訊息；兩個都收沒有代價，因為鍵本身還是要在行首一字不差地對上
- 值取冒號後面**整段**並去掉前後空白，所以值裡含冒號（`09:11:46`）沒問題

同一段裡多行都對上時取**第一行**，並留一筆 debug 紀錄。取第一行而不是最後
一行：這些欄位在檔頭區，重複出現比較可能是後面又提了一次，不是更正。

進這張表的欄位（都在 `front_info`）：

| 欄位 | 行首的鍵 |
|---|---|
| `pattern.tool_version`（只記錄） | `APP Release Version` |
| Name | `DeviceName` |
| Capacity | `Capacity` |
| Version | `Version` |
| Minor | `Minor` |
| Model Number | `ModelNumber` |
| Serial Number | `SerialNumber` |
| Chip ID | `Chip ID` |

其餘欄位不是「行首鍵 + 冒號」這種形狀，各自有自己的取值方式，見底下幾節。

舊的「子段落標頭 + 鍵值行」猜測表（`SECTIONS`）已經空了 —— 所有欄位都有規則
了。機制留著沒刪：下一份長成那樣的 log 版面若出現，填那張表就能用。

#### Git Info 那三欄：post 的版本字串

三欄來自 `post` 區段裡**同一行**：

```
Binary(E27T) Version : Pattern(E27T) -g3f9a1c7d-dirty Branch : develop (Dec 03 2026 - 15:58:04),......
```

| 取到的 | 來自 | 顯示在畫面上 |
|---|---|---|
| `category` | 兩個括號裡那個（`E27T`） | ✅ **Category** |
| `branch` | `Branch :` 後面到左括號之前（`develop`） | ✅ Branch |
| `sha` | `-g` 後面的十六進位，有 `-dirty` 才帶（`3f9a1c7d-dirty`） | ✅ SHA |
| `component` | `Version :` 後面括號前那個字（`Pattern`，**定值**） | ❌ 只記錄 |
| `build_date` | 最後那個括號裡的建置時間 | ❌ 只記錄 |

畫面上那一欄叫 **Category**，不叫 Name：它放的從來不是名稱。名字對不上值的
欄位，之後每個讀的人都要重新猜一次 —— 所以 `.ui` 的 label、widget 名
（`liGitPatternCategoryLineEdit`）、C++ 的成員、JSON 的鍵一路都叫 category，
沒有任何一層還留著舊名字。

**一條規則一次填五欄**，不是五條規則各自去掃同一行（`LINE_RULES`，與
`FIELD_RULES` 分開）。五條的話同一個版面要寫五次 regex，哪天版面改了而只改到
三條，剩下兩欄會靜默取到舊格式的東西 —— 或更糟，取到另一行長得像的字串。

`-dirty` 是選用的，代表那次建置時工作區有未提交的改動。**`sha` 連 `-dirty`
一起顯示**：問「這是哪一個 commit 建的」的人，最需要知道的就是這件事；拆成
另一個布林欄位而畫面不顯示的話，那個資訊等於沒有。

category 在 `Binary(…)` 與 `Pattern(…)` 兩處各出現一次，**應該相同**。不同時
取前面那一個並留一筆 debug —— 不一樣就是這一行的格式變了，而那值得留線索。

`-dirty` 是**選用的**：沒有它時 `sha` 就是純十六進位（`3f9a1c7d`）。兩種都有
sample 蓋到 —— `sample_pass.log` 沒有 dirty，`sample_fail.log` 有。

`category`、`component` 與 `build_date` 取了但**不顯示**。這一行就這些資訊，而「之後想顯示
才回來改 regex」會變成第二次解讀同一行，兩次解讀遲早會不一致。

#### Pattern Name：判定的下一行（只記錄）

結果區塊裡，判定那一行的**下一行**：

```
                              [Test Pass ]
E27T, PPS2_E27T_RDT - PPS2_E27T_RDT
Time : 2026/12/03 17:34:07 -> 2026/12/03 18:30:00
```

那一行的格式是 `<category>, <sub-category> - <pattern name>`：

| `info.pattern` 的鍵 | 內容 |
|---|---|
| `category` | 逗號前那一段（`E27T`） |
| `sub_category` | 逗號後、`" - "` 之前（`PPS2_E27T_RDT`） |
| `name` | `" - "` 之後的 pattern 名稱（`PPS2_E27T_RDT`） |
| `name_line` | **整行原文**，一字不動 |

四個都**只記錄，畫面上不顯示**。

靠「判定的下一行」定位，而不是靠這一行自己的形狀：這一行沒有鍵、沒有固定的
字，只有一個逗號和一個連字號 —— 拿那種形狀去整段掃，掃到別的東西的機會太高。
位置反而是確定的。

`" - "`（前後各一個空白）**只切第一個**，切不完的留在 `name` 裡：名稱含有
` - ` 比 sub-category 含有它更可能。兩段看起來常常一樣，但它們是兩個不同的
東西，所以分開存 —— 當成「同一個名稱重複兩次」來處理的話，哪天真的不一樣
就會取錯。沒有那個分隔時整段當成 `name`，`sub_category` 留空並記一筆 debug。

格式整個對不上時 `category`、`sub_category` 與 `name` 留空，但
**`name_line` 一定有原文**：
對不上就不硬拆，拆錯的結果看起來像一個正常的名稱，而那沒有症狀。原文留著，
格式改了才查得出來改成什麼。

#### Pattern Info 的 Author / Version：post 的另一行

```
PPS2_E27T_RDT-PPS2_E27T_RDT -> Author ： Jonas, Version ： v1.1.0(g3f9a1c7d)
```

| `info.pattern` 的鍵 | 內容 | 顯示 |
|---|---|---|
| `author` | `Author :` 到逗號之前（`Jonas`） | ✅ Author |
| `version` | `Version :` 到左括號之前（`v1.1.0`） | ✅ Version |
| `sha` | 括號裡 `g` 後面的十六進位（`3f9a1c7d`） | ❌ 只記錄 |

開頭那一段是 `<sub-category>-<pattern name>`。**靠 `Author` 這個字面切開，不是靠「第幾
個連字號」**：pattern 名稱裡本來就可能有連字號（`PPS2-E27T-RDT`），數連字號會
在那種名稱上切錯，而切錯之後 `author` 看起來仍然像一個正常的值。

名稱與 `Author` 之間是 **`->`**（箭頭完整，單獨一個 `-` 不算）。冒號半形
全形都收。三個欄位是**同一條規則一次取出來的**，所以它們要嘛一起有值、
要嘛一起空 —— 三個一起空就是這一行整條沒對上，不是某個欄位抓不到。

有多行對上時，**優先取開頭含有已知 pattern 名稱的那一行**（名稱來自結果區塊
判定下一行）。名稱是用來**挑**對的那一行，不是用來判定這一行算不算 —— 寫成硬
條件的話，Pattern Name 那一行格式一變，Author 與 Version 會跟著一起消失，而
畫面上看起來只是「這份 log 沒有這兩欄」。挑不到相符的就取第一行並留 debug。

這一欄的 `sha` 與 `git_pattern.sha` 是**兩個不同的值**：這裡是 pattern 本身的
commit，那裡是建置出來的 binary 的。兩個都記著，不合併 —— 哪天兩者不一致，
正是要查的東西。

#### Log Info 那兩欄：由 `test_result` 推導

畫面上 Log Info 的兩欄不是從某一行取字串，而是來自 `post` 末尾的結果區塊：

| 欄位 | 來源 |
|---|---|
| Result | `test_result.verdict`（`[Test Pass ]` / `[Test Fail ]`） |
| Execute Time | `test_result.duration`（`Time : 開始 -> 結束` 相減） |

所以它們不在 `FIELD_RULES` 裡 —— 那張表的每一條都是「在某一段找某一行」，
而這兩欄是別的欄位算出來的結果。硬塞進去的話，matcher 就得看得到其他欄位的
結果，那張表的每一條就不再是獨立的了。

**`Execute Time` 放的是時長（`00:01:45`），不是開始的時間點。**算不出來時留
空白，而不是退回去顯示原文的時間點 —— 同一個欄位有時是時長、有時是時間點，
看的人無從分辨是哪一種。原文仍然在 `test_result.start_time` / `end_time`。

兩欄共用一個來源，而來源只解析一次：判定與時長在 `test_result` 與 `info` 裡
一定一致。各算一次的話，哪天規則改了而只改到一邊，畫面與 JSON 會對不上，而
那種不一致沒有症狀。

### `test_result`

判定與執行時間在**結果區塊**裡，而那是 `post` 之後**最後一對**分隔線之間的
幾行 —— 中間還夾著別的區塊：

```
========================================================================  ← 結束 post
  Dump register …
========================================================================
Local log ： …
========================================================================  ← 結果區塊的開頭
                              [Test Fail ]
E27T, PPS2_E27T_RDT - PPS2_E27T_RDT
Time : 2026/12/03 17:34:07 -> 2026/12/03 18:30:00
========================================================================  ← 結尾
```

所以**不數第幾條分隔線**，改成以**判定那一行為錨點**：在 `post` 之後找
`[Test Pass ]` / `[Test Fail ]`，再往上、往下各取最近的一條分隔線。

判定那一行是真正要的東西，而且只出現一次；分隔線是排版，數量隨版面變。數第
幾條的話，哪天中間多一個區塊（或少一個）就全錯，而錯法是靜默的 —— 取到另一
個區塊裡的東西，或什麼都取不到。

只在 `post` **之後**找，不含 `post` 自己：真正的判定在收尾那一段，而 `main`
或 `post` 裡每個步驟也可能印自己的 `[Test Pass ]`。從錯的地方抓到一個判定，
畫面上看起來完全正常。

往上找不到分隔線時，若 `post` 的最後一行是分隔線就用它當開頭 —— 區塊緊接在
`post` 後面的版面（同一條線既結束 `post` 又開啟區塊）也要能用。

| 鍵 | 意思 |
|---|---|
| `present` | 有沒有找到結果區塊 |
| `lines` | 兩條分隔線**之間**的 `[起, 迄]`，不含分隔線本身 |
| `verdict` | `PASS` / `FAIL`（大寫，給程式比對用） |
| `verdict_text` | log 裡的原文，例如 `Test Pass` |
| `start_time` / `end_time` | `Time :` 那一行的兩個時間，**原文** |
| `duration_seconds` | `end - start`，秒（浮點數） |
| `duration` | 同一個值的 `HH:MM:SS` 字串 |

判定的比對規則：方括號裡的前後空白是排版，所以容許（`[Test Pass ]` 與
`[Test Pass]` 都收），但 `Test` / `Pass` / `Fail` 這幾個字本身**區分大小寫**。
`Pass` 與 `Fail` 之外的字（例如 `Test Abort`）也會收下，`verdict` 是它的大寫
形式 —— 認得的只有這兩個，但「出現了一個沒看過的判定」比「找不到判定」有用
得多。

`duration` 不進位成天：跑超過一天會顯示 `26:03:04`，這樣與別次執行比長短不用
先換算。結束早於開始時保留負號（`-00:01:45`）—— 那是資料本身的問題，吞掉只會
讓它更難發現。

時間以 `%Y/%m/%d %H:%M:%S` 解析。解析不出來時 `duration` 留空，但
**`start_time` / `end_time` 的原文仍然保留** —— 格式哪天改了，看得到原文才查得
出來。猜一個格式去硬解會得到一個看起來正常但是錯的數字。

找不到結果區塊（`present` 是 `false`）在 log 中斷時是正常的：那一段根本沒跑到。
這不是錯誤，回應仍然是 `PASS`。

### 每一個鍵的用途

#### 最外層（所有腳本共用的回應信封）

| 鍵 | 用途 |
|---|---|
| `result` | **腳本本身**成功或失敗（`PASS` / `FAIL`）。測試判定 FAIL 時這裡仍然是 `PASS` —— 腳本成功讀到了一份 FAIL 的 log。Qt 只在 `PASS` 時套用畫面 |
| `message` | 給使用者看的一句話，顯示在狀態列。例：`找到 20 個欄位；Test Fail，執行 00:01:45` |
| `detail` | 補充說明（這裡放 log 的路徑），出錯時給人查 |
| `error.code` | 只在 `FAIL` 時有。機器判讀用的代號，例 `LOG_FILE_NOT_FOUND`。呼叫端**比對這個**而不是比對 `message`，訊息文字會改 |
| `data` | 解析結果本體，就是底下那一份 |

#### `data` 的頂層

| 鍵 | 用途 |
|---|---|
| `schema_version` | **這份結構的版號**。呼叫端據此判斷自己讀得懂不懂；鍵增刪改名或語意變了就累加 |
| `source` | 這份結果是從哪裡來的 |
| `sections` | 五段各自切在哪幾行、切完整了沒有 |
| `truncated_at` | log 在**哪一段**斷掉；沒有斷掉時 `null`。「中間少一段」不算中斷，見 `skipped_sections` |
| `skipped_sections` | **整段沒跑到**的區段（pre 失敗時的 `main`）。檔案是完整的，只是少了一段 |
| `gaps` | 不屬於任何區段的行（區段之間的空隙）。空的時候是 `[]` |
| `test_result` | post 末尾結果區塊的完整解析（判定、時間、pattern 名稱） |
| `found` | **找到幾個值**（不是幾個欄位）。含只記錄不顯示的。0 代表「這份 log 不是這個版面」 |
| `info` | **畫面在吃的那一份。** Qt 只讀這裡 |

#### `source`

| 鍵 | 用途 |
|---|---|
| `path` | 解析的檔案路徑，原樣帶回。一次選多份時用來對出這是哪一份 |
| `line_count` | 總行數。和 `sections` 的行號一起看，就知道有沒有哪幾行沒被任何一段收走 |

#### `sections.<front_info / pre / main / post / back_info>`

| 鍵 | 用途 |
|---|---|
| `present` | 這一段有沒有出現。**五個鍵一定都在**，沒出現的是 `false` 而不是少一個鍵 |
| `complete` | 有沒有找到它的結束標記。`false` 就是 log 斷在這一段 |
| `lines` | `[起, 迄]`，**從 1 開始的閉區間**，與編輯器和 `grep -n` 對得起來。不存在或空的段落是 `null` —— 給 0 或 -1 的話，照著去取行會拿到別的東西 |
| `line_count` | 這一段幾行 |
| `entry_count` | 帶 timestamp 的行數，**只有 `pre` / `main` / `post` 有**。與 `line_count` 的差值＝有幾行不是 entry 的形狀，格式悄悄改了時那是唯一的徵兆 |
| `verdict` | 這一階段的判定（`PASS` / `FAIL`）。`pre` / `main` / `exit_test` / `create_server_result` 來自結束標記的後綴；`post` 由那兩個小區域彙總（任一個 `FAIL` 就 `FAIL`）。這五個的鍵一定在，沒抓到是空字串 |
| `regions` | **只有 `post` 有**：裡面四個小區域，形狀與區段相同 |
| `text` | 整段的原始行，**只有 `include_lines=True` 時才有**。預設不給：main 動輒上千行，塞進回應會讓 JSON 比 log 本身還大 |

#### `test_result`

| 鍵 | 用途 |
|---|---|
| `present` | 有沒有找到結果區塊。log 中斷時是 `false`，那是正常的 |
| `lines` | 兩條分隔線**之間**的 `[起, 迄]`，不含分隔線本身 |
| `verdict` | `PASS` / `FAIL`，**大寫，給程式比對用**。沒看過的判定（`Test Abort`）也收，變成 `ABORT` |
| `verdict_text` | log 裡的原文（`Test Fail`），給人看 |
| `start_time` | `Time :` 那一行的開始時間，**原文**不轉換 |
| `end_time` | 同一行的結束時間，原文 |
| `duration_seconds` | `end - start`，秒（浮點數）。要排序或比大小用這個 |
| `duration` | 同一個值的 `HH:MM:SS` 字串，給人看。不進位成天（跑超過一天顯示 `26:03:04`） |
| `pattern_category` | 判定下一行逗號前那一段（`E21T`） |
| `pattern_sub_category` | 逗號後 `" - "` 之前那一段 |
| `pattern_name` | 逗號後 `" - "` 之後那一段 |
| `pattern_name_line` | **那一行的原文**，一字不動。格式整個對不上時上面兩個留空，這個仍然有值 —— 格式改了才查得出來改成什麼 |

#### `info.log`（Log Info 群組）

| 鍵 | 畫面 | 用途 |
|---|---|---|
| `result` | ✅ Result | 整次執行的判定，來自 `test_result.verdict` |
| `execute_time` | ✅ Execute Time | **執行時長**（`00:01:45`），不是開始的時間點。來自 `test_result.duration` |

#### `info.stage`（各階段的判定，**只記錄，畫面不顯示**）

| 鍵 | 畫面 | 用途 |
|---|---|---|
| `pre` | ❌ 只記錄 | `PASS` / `FAIL` / `Not Run` / 空字串 |
| `main` | ❌ 只記錄 | 同上 |
| `post` | ❌ 只記錄 | 同上，`FAIL` 會附上掛掉的小區域：`FAIL (Create Server Result)` |
| `failed` | ❌ 只記錄 | **最早**失敗的那一階段的顯示名稱（`Main Process`）。都沒失敗就是空字串 |

畫面上只有一個 Result（整次執行的判定，來自結果區塊）。這四個值是**給人讀
的字串**，留給之後的 Export JSON 與 Jira 報告用；要比對的程式讀
`sections.<段>.verdict`，那裡是原樣的 `PASS` / `FAIL`。

三種狀態刻意分得開：

| 值 | 意思 |
|---|---|
| `PASS` / `FAIL` | 這一段跑完了，判定是這個 |
| `Not Run` | **整段沒跑到**（pre 判定 FAIL 時的 main）。這是正常的執行結果 |
| 空字串 | log 斷在這一段，或這個版面沒有這個標記 |

`Not Run` 不用空字串表示，因為空字串會把「沒跑到」和「抓不到判定」混成同一個
樣子，而前者是 log 正確的樣子、後者是解析出問題。

#### `info.pattern`（Pattern Info 群組）

判定那一行的下一行是三個值：

```
E27T, PPS2_E27T_RDT - PPS2_E27T_RDT
 ↑           ↑              ↑
category  sub_category    name
```

`" - "`（前後各一個空白）只切第一個，切不完的留在 `name` 裡 —— 名稱含有
` - ` 比 sub-category 含有它更可能。沒有那個分隔時整段當成 `name`，
`sub_category` 留空。


| 鍵 | 畫面 | 用途 |
|---|---|---|
| `author` | ✅ Author | pattern 的作者 |
| `version` | ✅ Version | pattern 的版號 |
| `sha` | ❌ 只記錄 | **pattern 本身的** commit。與 `git_pattern.sha`（binary 的）是兩個不同的值 |
| `name` | ❌ 只記錄 | pattern 名稱（判定下一行 `" - "` **之後**那一段）|
| `category` | ❌ 只記錄 | 判定下一行逗號前那一段。與 `git_pattern.category` 應該相同，不一致就是有東西對不上 |
| `sub_category` | ❌ 只記錄 | 判定下一行 `" - "` **之前**那一段 |
| `name_line` | ❌ 只記錄 | 判定下一行的原文 |
| `tool_version` | ❌ 只記錄 | 產生這份 log 的**工具**版號（`front_info` 的 `APP Release Version`）。不是 pattern 的版號 —— 那是上面的 `version` |

#### `info.device`（Device Info 群組，全部顯示）

| 鍵 | 畫面 | log 裡的鍵 |
|---|---|---|
| `name` | ✅ Name | `DeviceName`（十六進位） |
| `capacity` | ✅ Capacity | `Capacity` |
| `version` | ✅ Version | `Version`（韌體版本，不是 pattern 的） |
| `minor` | ✅ Minor | `Minor` |
| `model_number` | ✅ Model Number | `ModelNumber` |
| `serial_number` | ✅ Serial Number | `SerialNumber` |
| `chip_id` | ✅ Chip ID | `Chip ID` |

這七個鍵**只在含有 `Device Information` 的那一行之後找**（到下一個 `[…]` 標頭
為止）。認的是那幾個字，不比對括號 —— `[Device Information]` 與
`--- Device Information ---` 都算，**`[Device Info]` 不算**。`Version`、`Minor` 這種常見字在檔頭的別處也會出現，而規則取第一個
對上的 —— 不綁區塊的話，檔頭先出現一行工具自己的 `Version :` 就會把機種版本
蓋掉，而畫面上看起來是「有讀到，只是值不對」，比空白更難發現。

找不到那一行時七個欄位**一起留空**，並留一筆 warn。不退回「整段再找一次」：
那正是這個區塊要解決的問題 —— 欄位空白是看得見的，取到別處的值不是。

#### `info.git_pattern`（Git Info 的 Pattern 分頁）

| 鍵 | 畫面 | 用途 |
|---|---|---|
| `category` | ✅ Category | `Binary(…)` 與 `Pattern(…)` 括號裡那個。**結尾的 `.so` 會去掉**（`mp_cpp.so` → `mp_cpp`）—— 那是檔名的一部分，不是 category 本身。整個值就是 `.so` 時不動它 |
| `branch` | ✅ Branch | 建置時所在的 git branch |
| `sha` | ✅ SHA | **binary 的** commit，有 `-dirty` 就帶著（代表建置時有未提交的改動） |
| `component` | ❌ 只記錄 | `Version :` 後面那個定值（`Pattern`）。格式改了才看得出來是從什麼變成什麼 |
| `build_date` | ❌ 只記錄 | 建置時間（`Nov 18 2026 - 09:02:41`） |

共通的兩條：**結構一律完整**，解析不到的欄位是空字串而不是鍵不存在（呼叫端
因此不必為每一欄寫存在性判斷，而漏寫那個判斷只會在剛好缺那一欄的 log 上出
問題）；**凡是「原文」欄位都一字不動保留**，拆不出來時拆出來的那幾個留空，
原文仍然在 —— 硬拆的結果看起來像正常值，而那沒有症狀。

### 編碼

以 `utf-8-sig` 讀取：log 由 Windows 上的工具產生，而 Windows 的編輯器會在檔頭
寫一個 BOM。用 `utf-8` 讀的話那三個位元組會變成第一行開頭一個看不見的字元，
症狀是「第一行的鍵就是比對不到」，而肉眼看那一行完全正常。沒有 BOM 時
`utf-8-sig` 的行為與 `utf-8` 相同。

換行交給 Python 的 universal newlines，CRLF 與 LF 都不必特別處理。
無法解碼的位元組以替代字元取代而不中止。
