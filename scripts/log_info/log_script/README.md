# Log Script

log 清單上**任一份** log 按右鍵 → `Execute Log Script` → 選一個腳本。腳本
回傳的字串直接顯示在結果視窗裡。

```
log_script/
├── Show Summary/          {log_script.py}
└── Get Variadic Table/    {log_script.py}
```

**一個資料夾就是一個腳本**，資料夾名稱就是選單上顯示的名稱 —— 沒有註冊表要
維護。多一份註冊表就多一個「資料夾加了但沒出現」的失敗方式，而那種失敗沒有
任何錯誤訊息。底線開頭的資料夾不列出來；缺 `log_script.py` 的**整個不列**
（選單上沒有「停用但看得見」的空間，報告樣式那邊才有）。

要做一個新的，**複製 `Show Summary/` 改**。

## `run(inputs)`

```python
def run(inputs):
    entry = inputs["log"]        # 那一份 log 的解析結果
    path  = inputs["log_path"]   # 它的完整路徑
    return "要顯示的文字"
```

| `inputs` 的鍵 | 內容 |
|---|---|
| `log` | 那一份 log 的解析結果，**和 Export JSON 裡的每一筆同形狀**（`file` / `parsed` / `found` / `info`）|
| `log_path` | 那一份 log 的完整路徑 |
| `source_path` | 來源資料夾 |
| `script_name` | 這個腳本的資料夾名稱（要產檔案時拿來組路徑）|
| `script_dir` | 這個腳本的資料夾完整路徑 |
| `jira` | 查 Jira 用的小物件（沒設定時 `search()` 回空清單）|
| `gitlab` | 組 GitLab 連結用的小物件 |

三條規則，和報告樣式同一套（見
[`../export_jira_report/README.md`](../export_jira_report/README.md)）：

1. **只回答一個問題** —— 把那一份 log 變成一段文字。不讀設定、不碰憑證。
2. **回傳非空字串**。回傳 `None` 或其他型別，工具會指名是哪一個腳本並中止，
   而不是把 `None` 四個字顯示給人看。
3. **例外不用自己攔**。拋出去工具會接住，訊息裡會帶上腳本名稱。

解析不出來的 log 也會交給腳本（`entry["parsed"]` 是 `false`）—— 「這份讀不
出來」往往正是使用者想用腳本查的事，先擋掉的話那條路就斷了。

## 現成的兩個

| 資料夾 | 做什麼 |
|---|---|
| `Show Summary` | 把那一份 log 的重點整理成幾行字（也是最小的範本）|
| `Get Variadic Table` | 把 main 區段裡的 Variadic Table 抓出來，每一張畫成一張 PNG |

### Get Variadic Table

認的是這個形狀（`Table` 與舊 log 的 `Tabvle` 都收）：

```
Variadic Table (Format 1) - Retry Summary
--------------------
| No | name | sum |
--------------------
|  1 | John  |  10 |
--------------------
```

**切到哪裡為止**：從標題那一行往下，只要還是分隔線或 `|` 開頭的列就繼續。
不數「第幾條分隔線」—— 表頭變兩列、或空表少一段，數數量的版本會從那裡斷
掉，而斷掉的結果看起來是一張正常的小表。最後一行不是分隔線就表示 log 在這
張表中間斷了，內容照樣留著，只是標記出來。

第一組（上框線與中框線之間）是表頭，其餘都是資料。

**圖是那幾行 log 的原樣**，連 `[ MSG ]` 前綴一起畫進去，像把那一段畫面截
下來 —— 不重排、不上色、不重畫框線。表格的框線本來就是用 `-` 和 `|` 排出來
的，等寬字型照著畫就對齊了。圖上看到的和 log 裡一字不差，對照的時候不會有
「這是工具畫的還是 log 裡本來就有的」這種疑問。

不想要時間戳的話把 `STRIP_TIMESTAMP` 改成 `True`，只留 `[ MSG ] …` 之後的
部分。

輸出位置：

```
<log 的資料夾>/log-script_<腳本名稱>/<pattern 名稱>/VariadicTable_<標題>.png
```

分這兩層是為了「同一個資料夾裡有好幾份 log」的情況：不分的話，兩支腳本、
兩隻 pattern 的產出會混在一起，而檔名裡看不出是誰產的。路徑裡的空白一律
換成底線；pattern 名稱讀不出來時用 `unknown-pattern`，不會留一個空的資料夾
名。同一個標題出現第二次會加序號，不覆蓋前一張。

腳本最上面可以改的：`TITLE_FILTER`（只產哪幾張，逗號隔開；空的 = 全部）、
`NOISE_TOLERANCE`（表格中間容許夾幾行不相干的訊息）、`FORMATS`（一種格式
一支解析函式）、字型與配色。

**字型**：清單依序找，找到哪個用哪個，改順序就是改偏好。預設這一組是
**Consolas（Windows）↔ DejaVu Sans Mono（Linux）** —— 兩邊各自的預設好看
等寬字型，風格接近，字寬略有差異（圖的寬度差幾個百分點）。

其他選擇，把那一對搬到清單最前面即可：

| 組合 | 特點 |
|---|---|
| Consolas ↔ DejaVu Sans Mono | **預設**。兩邊都現成，好看 |
| Courier New ↔ Liberation Mono | 兩邊**等寬相容**，圖的尺寸完全一樣；字形偏細、打字機風格 |
| JetBrains Mono / Cascadia Mono | 兩邊都要自己裝；裝了就一模一樣 |

字級是 `FONT_SIZE`，版面（留白、行距）會跟著算。

畫圖需要 Pillow（`pip install pillow`）。沒裝不會在匯入時爆掉，而是按下去
之後回一則說得清楚的錯誤。

#### 說「找不到」的時候

找不到表格時，腳本不只回一句「找不到」，而是把**它看到了什麼**講出來：各
區段各幾行、整份 log 哪幾行含有 `variadic`、那幾行去掉前綴之後長什麼樣、
標題行的格式對不對得上，最後附上比對用的規則。

```
在 main 區段裡找不到 Variadic Table。

各區段的行數：
  front_info  14 行
  pre          5 行
  main         6 行 <- 有掃
  post        16 行
  ...

整份 log 有 1 行含有「variadic」：
  [post] [2026/11/19 …] [ MSG ] Variadic Table (Format 1) - In Post
      去掉前綴後：Variadic Table (Format 1) - In Post
      標題行的格式：對得上
```

這張報告直接指出下一步：關鍵字在別的區段就把那一段加進 `SEARCH_SECTIONS`
（預設只掃 `main`）；格式「對不上」就看那一行原文去改 `TABLE_RE`。
