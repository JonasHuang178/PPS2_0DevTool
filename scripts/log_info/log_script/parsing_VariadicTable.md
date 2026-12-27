# parsing_VariadicTable.py

把 log 裡的 Variadic Table 抓出來，每一張存成**一張 PNG 和一份同名的純
文字**。

**圖是那幾行 log 的原樣**，連 `[ MSG ]` 前綴一起畫進去，像把那一段畫面截
下來 —— 不重排、不上色、不重畫框線。拿去貼報告時不會有「這是工具畫的還是
log 裡本來就有的」這種疑問。

要連「符合條件的整列上底色」一起，用 [`parsing_VariadicTable_Highlight.py`
](parsing_VariadicTable_Highlight.md)。

---

## 怎麼跑

### 從工具

選一份 log 按右鍵 → `Execute Log Script` → 選這一支 → Execute。
不用填任何東西，整份 log 裡的表格全部產一遍。

### 自己在命令列上

要只產其中幾張表、或只要圖時走這裡。腳本裡的常數不用動，所以別人從工具
按下去的結果不會被你的設定改掉。

```bash
python parsing_VariadicTable.py --log run.log --tables my_tables.json
```

| 參數 | 預設 | 做什麼 |
|---|---|---|
| `--log` | 必填 | 要處理的 log 檔 |
| `--tables` | 全部 | 要擷取哪幾張表，一段 JSON 或一個 `.json` 檔 |
| `--png-only` | 關 | 只產 PNG，不產純文字 |
| `--title` | 全部 | `--tables` 的簡寫，逗號隔開 |
| `--source-path` | log 所在的資料夾 | log 的根目錄 |
| `-v` | — | 印出 debug 訊息 |

命令列那一段只把參數換算成和工具一模一樣的 `inputs`，然後呼叫**同一個**
`run()` —— 不複製任何解析或畫圖的邏輯。

### 要哪幾張表：`--tables`

```bash
python parsing_VariadicTable.py --log run.log --tables my_tables.json
```

`my_tables.json`：

```json
[
  {"title": "Retry Summary"},
  {"title": "Power Cycle Result"}
]
```

| 欄位 | | 說明 |
|---|---|---|
| `title` | 必填 | 表的標題，可以用 `*` 等萬用字元。大小寫不計、前後空白不計 |

#### 萬用字元

`title` 可以寫樣式，用的是**檔名比對那一套**（`fnmatch`）：

| 寫法 | 意思 | 例 |
|---|---|---|
| `*` | 任意長度的任意字 | `*_result` 對上 `PCIe_result`、`SATA_result` |
| `?` | 剛好一個字 | `?ATA_result` 對上 `SATA_result` |
| `[abc]` | 其中一個字 | `Retry[12]` 對上 `Retry1`、`Retry2` |

**一格一個樣式**，要好幾個就寫成好幾筆：

```json
[
  {"title": "*_result"},
  {"title": "*Summary"}
]
```

比對不分大小寫（`*RESULT` 對得上 `PCIe_result`）。

**先比字面，字面比不中才當樣式。** 所以 `Support List Result [CFW]` 這種
帶中括號的名字，直接寫它自己就對得上 —— 雖然 `[CFW]` 在 `fnmatch` 眼裡是
「`C`、`F`、`W` 其中一個字」。表名裡帶中括號是常態（`[CFW]`、`[E2E]`…），
要是只當樣式比，那種名字會一張都對不上，而症狀看起來就像這份 log 裡根本
沒有那張表。

還剩下一種對不上的寫法：`[` 和 `*`／`?` **混在同一個樣式裡**（例如
`*[CFW]`）。那種情況字面比不中，於是走 fnmatch，而 `[CFW]` 在那裡就是字元
集合。要「結尾是 [CFW]」的話，寫完整的名字，或用 `*` 蓋掉整段。

樣式一張表都沒對上時會講出來，不會安靜地給你一個空結果：

```
這幾個指定的標題一張表都沒對上：*_reslut
這份 log 裡有：Retry Summary、PCIe_result、SATA_result、Link Summary
```

標題裡有逗號（`Odd, Name`）也沒關係 —— `--tables` 的每一筆各自是一個樣
式，不會被逗號切開。（`--title` 那個簡寫就會，它本來就是用逗號分隔的。）

不給 `--tables` 就整份 log 裡的表格全部產一遍。沒列到的表會在結果裡標成
「跳過（不在指定的標題裡）」，而不是安靜地消失 —— 標題打錯時看得出來。

`--tables` 吃檔名，也吃直接貼上來的一段 JSON（以 `[` 開頭就當 JSON）：

```bash
python parsing_VariadicTable.py --log run.log \
    --tables '[{"title":"Retry Summary"}]'
```

`--title` 是它的簡寫（`--title "Retry Summary,Power Cycle Result"`），兩
個都給時 `--tables` 算數。

寫壞的時候會指出是**第幾條的哪一格**：

```
error: --tables：第 1 條有不認得的欄位 titel，只吃 title
error: --tables：第 1 條的 title 是必填的字串
error: --tables：最外層要是一個陣列 [ ... ]，現在是 dict
```

## 先決條件

| | |
|---|---|
| Pillow | **只有要產 PNG 時才需要**（`pip install pillow`）。沒裝不會在載入時爆掉，而是按下去之後回一則說得清楚的錯誤。`OUTPUTS` 只留 `"text"` 的話不用裝 |
| 字型 | 系統現成的等寬字型，見下面「字型」 |
| `script_utils` | 複製到別的地方跑時（n8n 那條鏈就是），旁邊要有 `script_utils/`。**不需要 `log_info/`** —— 這支自己用 `pps_log_utils` 組那一筆 |

## 認得的格式

```
Variadic Table (Format 1) - Retry Summary
--------------------
| No | name | sum |
--------------------
|  1 | John  |  10 |
|  2 | terry |  20 |
--------------------
```

| 條件 | 規則 |
|---|---|
| 標題行 | `Variadic Table (Format N) - <標題>`。`Table` 與舊 log 的 `Tabvle` 都收，大小寫不計 |
| 框線 | 訊息整段只有 `-`（三個以上）。長度隨內容變，所以不比長度 |
| 資料列 | 以 `\|` 開頭。結尾的 `\|` 可有可無 |
| 表頭 | 上框線與中框線之間那一組（可以不只一行） |
| 掃哪幾段 | 預設只有 `main`（表格是執行當下印的） |
| 哪些 Format | 目前只有 Format 1；其他的會在結果裡說「跳過，沒有這個 format 的解析規則」 |

**切到哪裡為止**：從標題那一行往下，只要還是框線或 `|` 開頭的列就繼續，
**最後一條框線**就是結尾。不數「第幾條分隔線」—— 表頭變兩列、或空表少一
段，數數量的版本會從那裡斷掉，而斷掉的結果看起來是一張正常的小表。

最後一行不是框線，就表示 log 在這張表中間斷了。內容照樣留著，只是標記
出來。

## 輸出

一張表兩個檔案，放在同一個資料夾：

```
<log 的資料夾>/output/<腳本>/<pattern 名稱>/
├── VariadicTable_<標題>.png      圖
└── VariadicTable_<標題>.txt      同樣那幾行，純文字
```

純文字那一份是給 **grep、diff、貼進 Jira/Confluence** 用的 —— 圖好看，但
沒辦法搜尋，也沒辦法比較兩次跑出來差在哪。兩份的內容是同一批行，對不起來
的話拿文字去搜尋就沒有意義。

**只要圖**的話，把腳本最上面的 `OUTPUTS` 改成 `("png",)`；只要文字就改成
`("text",)`（這時連 Pillow 都不用裝）。兩個都拿掉會被擋下來 —— 跑完什麼都
沒留下，不如直接講。

`<腳本>` 是它在 `log_script/` 底下的**相對路徑**（去掉 `.py`），所以放在
子資料夾裡的腳本會多一層：

```
log_script/VUC_Validation/parsing_ICV.py
  -> <log 的資料夾>/output/VUC_Validation/parsing_ICV/<pattern 名稱>/…
```

兩個子資料夾裡可以有同名的腳本，只用檔名的話它們會寫進同一個地方。

從工具按下去和自己在命令列上跑，算出來的是**同一個**資料夾 —— 複本放進
子資料夾之後，兩個入口不會各寫一邊。

一個 `output/` 收所有腳本的產出，底下再依腳本、依 pattern 分 —— 同一個資
料夾裡放了好幾份 log 時，不分的話幾支腳本的產出會混在一起，而檔名裡看不
出是誰產的；log 本身也不會被一堆檔案淹掉。

| 情況 | 會怎樣 |
|---|---|
| 標題有空白 | 換成底線 |
| pattern 名稱讀不出來 | 用 `unknown-pattern` |
| 同一個標題在**同一次執行**裡出現兩次 | 第二組之後加序號（`_2.png` 配 `_2.txt`）。序號算在標題上，所以圖和文字一定配成對 |
| 同一隻 pattern 的**兩份 log** | 寫進同一個資料夾，同名的會被後跑的覆蓋。兩份都要留就在 `OUTPUT_DIR` 多一層 `{log}` |

純文字是 UTF-8、換行 `\n`（`TEXT_ENCODING` / `TEXT_NEWLINE`）。用 `\n` 是
因為 Windows 的記事本從 2018 起就看得懂，而 `\r\n` 會讓 Linux 上的 diff
每一行都顯示有差。公司內部的檢視工具真的只吃 `\r\n` 的話，改那一行。

## 可以改的

都在腳本最上面「要改行為，改這一段」。

| 常數 | 預設 | 做什麼 |
|---|---|---|
| `SEARCH_SECTIONS` | `("main",)` | 要掃 log 的哪幾段 |
| `TITLE_FILTER` | `""` | 只產哪幾張表，逗號隔開；空的 = 全部 |
| `TABLE_RE` | — | 標題行的樣子 |
| `SEPARATOR_RE` / `ROW_PREFIX` | `^-{3,}$` / `\|` | 框線與資料列怎麼認 |
| `NOISE_TOLERANCE` | `0` | 表格中間最多容忍幾行雜訊 |
| `FORMATS()` | `{1: parse_pipe_table}` | 一種 Format 一支解析函式 |
| `OUTPUTS` | `("png", "text")` | 要產哪些東西。拿掉一個就只產另一個 |
| `OUTPUT_DIR` / `OUTPUT_NAME` / `OUTPUT_TEXT_NAME` | 見上 | 輸出位置與兩種檔名。版型裡可以用 `{script}`、`{script_name}`、`{pattern}`、`{log}` |
| `TEXT_ENCODING` / `TEXT_NEWLINE` | `utf-8` / `\n` | 純文字那一份的編碼與換行 |
| `FONT_CANDIDATES` / `FONT_SIZE` | 見下 | 字型 |
| `MARGIN` / `LINE_SPACING` | `12` / `4` | 版面留白 |
| `BACKGROUND` / `TEXT_COLOR` | 白 / 黑 | 顏色 |
| `INCLUDE_TITLE_LINE` | `True` | 圖裡要不要含標題那一行 |
| `STRIP_TIMESTAMP` | `False` | 改成 `True` 就不畫時間戳 |

## 字型

清單依序找，找到哪個用哪個；改順序就是改偏好。預設
**Consolas（Windows）↔ DejaVu Sans Mono（Linux）** —— 兩邊各自現成的等寬
字型，風格接近，字寬略有差異（圖的寬度差幾個百分點）。

| 組合 | 特點 |
|---|---|
| Consolas ↔ DejaVu Sans Mono | **預設**。兩邊都現成，好看 |
| Courier New ↔ Liberation Mono | 兩邊**等寬相容**，圖的尺寸完全一樣；字形偏細 |
| JetBrains Mono / Cascadia Mono | 兩邊都要自己裝；裝了就一模一樣 |

## 說「找不到」的時候

不只回一句「找不到」，而是把**它看到了什麼**講出來：各區段各幾行、整份
log 哪幾行含有 `variadic`、那幾行去掉前綴之後長什麼樣、標題行的格式對不
對得上，最後附上比對用的規則。

照著報告做：關鍵字在別的區段 → 把那一段加進 `SEARCH_SECTIONS`；格式「對
不上」→ 照那一行原文改 `TABLE_RE`。
