# parsing_VariadicTable_Highlight.py

和 [`parsing_VariadicTable.py`](parsing_VariadicTable.md) 畫的是同一張圖，
差別只有一件事：**符合條件的那一列會上底色**。

切表規則、輸出位置、字型、找不到時的診斷都一樣，那些寫在
[`parsing_VariadicTable.md`](parsing_VariadicTable.md)，這裡只講條件。

---

## 兩個入口

| 怎麼跑 | 用哪一組條件 |
|---|---|
| 工具的 `Execute Log Script` | 腳本裡的預設，**不用填任何東西** |
| 自己在命令列上跑 | `--rules` 給的，預設整組不算數 |

命令列那一段只把參數換算成和工具一模一樣的 `inputs`，然後呼叫**同一個**
`run()` —— 不複製任何解析或畫圖的邏輯。同一份 log，工具跑出來的圖和
`--log` 不帶 `--rules` 跑出來的圖是 byte 相同的。

## 預設條件

```python
DEFAULT_COLOUR = "#ffd6d6"              # color 沒填時用這個

HIGHLIGHT_RULES = (
    ("Result", "FAIL",  "#ffd6d6"),     # 淡紅
    ("Result", "ERROR", "#ffd6d6"),
    ("Result", "WARN",  "#fff0c2"),     # 淡黃
    ("Status", "FAIL",  "#ffd6d6"),
)
MATCH_MODE = "contains"   # 或 "equals"
MATCH_CASE = False
```

一條規則三格：**欄位標題、關鍵字、底色**。由上往下比，**第一條符合的就算
數**，所以特例寫前面。

這一組也原樣寫在 `DESCRIPTION` 裡，所以在工具的對話框選到這一支，右邊就
看得到現在會塗什麼 —— 不用翻程式。

## 自己帶條件

```bash
python parsing_VariadicTable_Highlight.py --log run.log --rules my_rules.json
```

`my_rules.json`：

```json
[
  {"title": "Result", "keyword": "FAIL", "color": "#ffd6d6"},
  {"title": "Owner",  "keyword": "TBD"}
]
```

| 欄位 | | 說明 |
|---|---|---|
| `title` | 必填 | 要看哪一欄（表頭上的名稱） |
| `keyword` | 必填 | 那一格要含有（或等於）什麼 |
| `color` | 選填 | 整列的底色。省略就用腳本裡的 `DEFAULT_COLOUR` |

**陣列的順序就是優先順序。** 給了 `--rules` 就整組取代腳本裡的預設。

`--rules` 吃檔名，也吃直接貼上來的一段 JSON（以 `[` 開頭就當 JSON）——
條件多的時候存成檔案比較實際，還進得了版控、分得給同事；臨時試一條不用
為它開一個檔：

```bash
python parsing_VariadicTable_Highlight.py --log run.log \
    --rules '[{"title":"Owner","keyword":"TBD"}]'
```

### 其他參數

| 參數 | 預設 | 做什麼 |
|---|---|---|
| `--log` | 必填 | 要處理的 log 檔 |
| `--rules` | 腳本裡的預設 | 條件表，JSON 或檔名 |
| `--match-mode` | `contains` | `contains`（含有）或 `equals`（一字不差）|
| `--match-case` | 關 | 比對時分大小寫 |
| `--title` | 全部 | 只處理這幾張表，逗號隔開 |
| `--source-path` | log 所在的資料夾 | log 的根目錄 |
| `-v` | — | 印出 debug 訊息 |

### 寫壞的時候

會指出是**第幾條的哪一格**，不是一句「格式錯誤」：

```
error: --rules：第 1 條有不認得的欄位 titel，只吃 title / keyword / color
error: --rules：第 2 條的 keyword 是必填的字串
error: --rules：最外層要是一個陣列 [ ... ]，現在是 dict
error: --rules：陣列是空的，一條規則也沒有
```

認不得的欄位直接擋下來 —— `titel` 這種打錯要是被當成「沒填」，那條規則會
安靜地不生效，而圖看起來一切正常。這種錯最難發現。

## 比對規則

| | |
|---|---|
| 每一條規則**各自找自己的欄位** | 一張表上同時對 `Result` 和 `Owner` 下條件是可以的 |
| 只看**表頭的第一列** | 表頭佔兩行時（第二行多半是單位）名稱在第一行 |
| 欄位名稱找不到 | 那一條跳過。一份 log 裡好幾張表，只有一兩張有 `Result` 欄是常態，不是錯誤 |
| 大小寫 | 預設不分（`fail` 也算），`--match-case` 可以打開 |
| 塗的範圍 | **整列**，而且左右貼齊圖的邊 |
| 顏色 | Pillow 認得的字串，`#ffd6d6`、`pink` 都行 |

塗整列而不是單一格：圖上那一列就是 log 裡的一行，把一行的一部分塗色，塗
出來的範圍會落在等寬字的格線上。只塗文字那一段也不行 —— 長短不一的列會塗
出一個鋸齒狀的色塊。

底色挑淡一點的 —— 字是黑的，底色一深就看不清楚。

## 要好幾套條件

複製這一支、改那張 `HIGHLIGHT_RULES`、取個看得懂的檔名。工具的清單上一眼
看得出誰是誰，而使用者只要選一支，不用記參數。
