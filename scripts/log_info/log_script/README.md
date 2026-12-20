# Log Script

log 清單上**任一份** log 按右鍵 → `Execute Log Script` → 跳出清單，左邊選
一支、右邊看它在說什麼、按 Execute。腳本回傳的字串顯示在結果視窗裡。

```
log_script/
├── parsing_VariadicTable.py
├── parsing_VariadicTable_Highlight.py
└── <你的分類>/                          可以再分一層資料夾
    └── <你的腳本>.py
```

**一支 .py 就是一個腳本**，檔名就是清單上顯示的名稱 —— 沒有註冊表要維護。
多一份註冊表就多一個「檔案加了但沒出現」的失敗方式，而那種失敗沒有任何
錯誤訊息。

- 子資料夾**只往下找一層**（總共兩層：根目錄 + 一層資料夾），清單上顯示成
  `<子資料夾>/<腳本>.py`。**再深的不會出現在清單上** —— 那條路徑會長到看不
  懂，而分類一層就夠了。
- `_` 開頭的檔案與資料夾不列出來（範本、`__pycache__` 那類）。

## 每一支都要有 `DESCRIPTION`

對話框右邊顯示的就是腳本裡的這個變數，寫給使用者看：

```python
DESCRIPTION = """把 log 裡的 Variadic Table 抓出來，每一張存成一張 PNG。

輸出：<log 的資料夾>/output/<腳本>/<pattern 名稱>/VariadicTable_<標題>.png
"""
```

和 docstring 分開：docstring 是寫給**改這支腳本的人**看的（規則、取捨、
邊角案例），`DESCRIPTION` 是寫給**按下去的人**看的 —— 它會做什麼、產出什麼、
需要什麼。兩者混用的話，對話框右邊會變成一篇設計說明。

沒寫 `DESCRIPTION` 的話會退而顯示開頭的 docstring，再沒有就顯示一句「這一支
沒有寫 DESCRIPTION」—— 能跑，但清單上那一支等於沒有自我介紹。

說明和程式在同一個檔案裡，所以改了程式忘了改說明的那種不一致不會發生。

要做一個新的，**複製一支現成的改**。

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
| `script_name` | 這支的檔名（去掉 `.py`）|
| `script_relpath` | 它在 `log_script/` 底下的相對路徑（去掉 `.py`），例如 `VUC_Validation/parsing_ICV`。**要產檔案時用這個** —— 不同子資料夾裡的同名腳本才不會寫到同一個地方 |
| `script_path` | 這支的完整路徑 |
| `jira` | 查 Jira 用的小物件（沒設定時 `search()` 回空清單）|
| `gitlab` | 組 GitLab 連結用的小物件 |

三條規則，和報告樣式同一套（見
[`../export_jira_report/README.md`](../export_jira_report/README.md)）：

1. **只回答一個問題** —— 把那一份 log 變成一段文字。不讀設定、不碰憑證。
2. **回傳非空字串**。回傳 `None` 或其他型別，工具會指名是哪一支並中止，
   而不是把 `None` 四個字顯示給人看。
3. **例外不用自己攔**。拋出去工具會接住，訊息裡會帶上腳本名稱。

解析不出來的 log 也會交給腳本（`entry["parsed"]` 是 `false`）—— 「這份讀不
出來」往往正是使用者想用腳本查的事，先擋掉的話那條路就斷了。

## 現成的

| 檔案 | 做什麼 |
|---|---|
| `parsing_VariadicTable.py` | 把 main 區段裡的 Variadic Table 抓出來，每一張畫成一張 PNG |
| `parsing_VariadicTable_Highlight.py` | 同上，但符合條件的整列會上底色；工具吃預設，要客製就自己跑命令列 |

### parsing_VariadicTable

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
的，等寬字型照著畫就對齊了。不想要時間戳就把 `STRIP_TIMESTAMP` 改成 `True`。

輸出位置：

```
<log 的資料夾>/output/<腳本>/<pattern 名稱>/VariadicTable_<標題>.png
```

`<腳本>` 是它在 `log_script/` 底下的**相對路徑**（去掉 `.py`），所以放在子
資料夾裡的腳本會多一層：

```
log_script/VUC_Validation/parsing_ICV.py
  -> <log 的資料夾>/output/VUC_Validation/parsing_ICV/<pattern 名稱>/…
```

兩個子資料夾裡可以有同名的腳本，只用檔名的話它們會寫進同一個地方。

一個 `output/` 收所有腳本的產出，底下再依腳本、依 pattern 分 —— 同一個資料
夾裡放了好幾份 log 時，不分的話幾支腳本的圖會混在一起，而檔名裡看不出是誰
產的；log 本身也不會被一堆 `.png` 淹掉。

路徑裡的空白一律換成底線；pattern 名稱讀不出來時用 `unknown-pattern`。同一
個標題在**同一次執行**裡出現第二次會加序號，不覆蓋前一張。

**同一隻 pattern 的兩份 log**（不同 FW、或同一隻跑兩輪）會寫進同一個資料
夾，同名的圖會被後跑的那一次覆蓋。兩份都要留的話，在 `OUTPUT_DIR` 多一層
`{log}`（log 檔名去掉副檔名）："output/{script}/{pattern}/{log}"。

版型裡可以用的名字：`{script}`（相對路徑，預設）、`{script_name}`（只有
檔名）、`{pattern}`、`{log}`。

腳本最上面可以改的：`SEARCH_SECTIONS`（要掃哪幾段，預設只有 `main`）、
`TITLE_FILTER`（只產哪幾張，逗號隔開；空的 = 全部）、`NOISE_TOLERANCE`、
`FORMATS`（一種格式一支解析函式）、輸出位置與檔名、字型與版面。

**字型**：清單依序找，找到哪個用哪個，改順序就是改偏好。預設是
**Consolas（Windows）↔ DejaVu Sans Mono（Linux）** —— 兩邊各自的預設好看
等寬字型，風格接近，字寬略有差異（圖的寬度差幾個百分點）。

| 組合 | 特點 |
|---|---|
| Consolas ↔ DejaVu Sans Mono | **預設**。兩邊都現成，好看 |
| Courier New ↔ Liberation Mono | 兩邊**等寬相容**，圖的尺寸完全一樣；字形偏細 |
| JetBrains Mono / Cascadia Mono | 兩邊都要自己裝；裝了就一模一樣 |

畫圖需要 Pillow（`pip install pillow`）。沒裝不會在匯入時爆掉，而是按下去
之後回一則說得清楚的錯誤。

#### 說「找不到」的時候

找不到表格時，腳本不只回一句「找不到」，而是把**它看到了什麼**講出來：各
區段各幾行、整份 log 哪幾行含有 `variadic`、那幾行去掉前綴之後長什麼樣、
標題行的格式對不對得上，最後附上比對用的規則。報告直接指出下一步：關鍵字
在別的區段就把那一段加進 `SEARCH_SECTIONS`；格式「對不上」就照那一行原文
改 `TABLE_RE`。

### parsing_VariadicTable_Highlight

跟 `parsing_VariadicTable` 畫的是同一張圖，差別只在**符合條件的那一列會上
底色**。兩個入口：

| 怎麼跑 | 用哪一組條件 |
|---|---|
| 工具的 Execute Log Script | 腳本裡的預設，不用填任何東西 |
| 自己在命令列上跑 | `--rule` 指定的，預設整組不算數 |

#### 預設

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

一條規則三格：**欄位標題、關鍵字、底色**。由上往下比，第一條符合的就算
數，所以特例寫前面。這一組也原樣寫在 `DESCRIPTION` 裡，所以在工具的對話框
上選到這一支就看得到現在會塗什麼。

#### 自己帶條件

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

**陣列的順序就是優先順序**，第一條符合的就算數。給了 `--rules` 就整組取代
腳本裡的預設。

`--rules` 吃檔名，也吃直接貼上來的一段 JSON（以 `[` 開頭就當 JSON）——
條件多的時候存成檔案比較實際，還進得了版控、分得給同事；臨時試一條不用
為它開一個檔：

```bash
python parsing_VariadicTable_Highlight.py --log run.log \
    --rules '[{"title":"Owner","keyword":"TBD"}]'
```

寫壞的時候會指出是**第幾條的哪一格**，不是一句「格式錯誤」：

```
error: --rules：第 1 條有不認得的欄位 titel，只吃 title / keyword / color
error: --rules：第 2 條的 keyword 是必填的字串
error: --rules：最外層要是一個陣列 [ ... ]，現在是 dict
```

認不得的欄位會直接擋下來 —— `titel` 這種打錯要是被當成「沒填」，那條規則
會安靜地不生效，而圖看起來一切正常。

其他：`--match-mode contains|equals`、`--match-case`、`--title`（只處理某
幾張表，逗號隔開）、`--source-path`、`-v`。

命令列那一段只把參數換算成和工具一模一樣的 `inputs`，然後呼叫**同一個**
`run()` —— 不複製任何解析或畫圖的邏輯。所以同樣的 log，工具跑出來的圖和
`--log` 不帶 `--rules` 跑出來的圖是 byte 相同的。

#### 幾件事先講清楚

* **每一條規則各自找自己的欄位**，所以一張表上同時對 `Result` 和 `Owner`
  下條件是可以的。
* 看的是**表頭的第一列**。表頭佔兩行時（第二行多半是單位）名稱在第一行。
* 欄位名稱找不到時那一條就跳過 —— 一份 log 裡好幾張表，只有一兩張有
  `Result` 欄是常態，不是錯誤。
* 塗的是**整列**，而且左右貼齊圖的邊。只塗文字那一段的話，長短不一的列會
  塗出一個鋸齒狀的色塊。
* 底色吃 Pillow 認得的顏色字串：`#ffd6d6`、`pink` 都行。淡一點的比較好 ——
  字是黑的，底色一深就看不清楚。
