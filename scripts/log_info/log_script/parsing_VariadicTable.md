# parsing_VariadicTable.py

把 log 裡的 Variadic Table 抓出來，每一張存成一張 PNG。

**圖是那幾行 log 的原樣**，連 `[ MSG ]` 前綴一起畫進去，像把那一段畫面截
下來 —— 不重排、不上色、不重畫框線。拿去貼報告時不會有「這是工具畫的還是
log 裡本來就有的」這種疑問。

要連「符合條件的整列上底色」一起，用 [`parsing_VariadicTable_Highlight.py`
](parsing_VariadicTable_Highlight.md)。

---

## 怎麼跑

工具裡：選一份 log 按右鍵 → `Execute Log Script` → 選這一支 → Execute。
不用填任何東西。

這一支沒有命令列入口（Highlight 那一支才有，因為它的條件需要客製）。

## 先決條件

| | |
|---|---|
| Pillow | `pip install pillow`。沒裝不會在載入時爆掉，而是按下去之後回一則說得清楚的錯誤 |
| 字型 | 系統現成的等寬字型，見下面「字型」 |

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

```
<log 的資料夾>/output/<腳本>/<pattern 名稱>/VariadicTable_<標題>.png
```

`<腳本>` 是它在 `log_script/` 底下的**相對路徑**（去掉 `.py`），所以放在
子資料夾裡的腳本會多一層：

```
log_script/VUC_Validation/parsing_ICV.py
  -> <log 的資料夾>/output/VUC_Validation/parsing_ICV/<pattern 名稱>/…
```

兩個子資料夾裡可以有同名的腳本，只用檔名的話它們會寫進同一個地方。

一個 `output/` 收所有腳本的產出，底下再依腳本、依 pattern 分 —— 同一個資
料夾裡放了好幾份 log 時，不分的話幾支腳本的圖會混在一起，而檔名裡看不出
是誰產的；log 本身也不會被一堆 `.png` 淹掉。

| 情況 | 會怎樣 |
|---|---|
| 標題有空白 | 換成底線 |
| pattern 名稱讀不出來 | 用 `unknown-pattern` |
| 同一個標題在**同一次執行**裡出現兩次 | 第二張之後加序號，不覆蓋 |
| 同一隻 pattern 的**兩份 log** | 寫進同一個資料夾，同名的圖會被後跑的覆蓋。兩份都要留就在 `OUTPUT_DIR` 多一層 `{log}` |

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
| `OUTPUT_DIR` / `OUTPUT_NAME` | 見上 | 輸出位置與檔名。版型裡可以用 `{script}`、`{script_name}`、`{pattern}`、`{log}` |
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
