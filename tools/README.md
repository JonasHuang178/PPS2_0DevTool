# tools/ —— 手動跑的腳本

> 這裡的腳本**都不是建置步驟**，也**都不在 Qt 那條呼叫管線上**。
> 不跑它們，專案照樣建置得起來、功能照樣跑。
>
> 它們是「在命令列上手動跑一次」的工具：確認憑證通不通、把 Confluence 上的規則
> 收下來、分析一份 log、換掉應用程式圖示。
>
> 功能腳本（Qt 會呼叫的那些）在 [`scripts/`](../scripts/)，和這裡是兩回事。

這份文件講**怎麼用**。設計理由在各支腳本的檔頭，log 分析那一組的規格書是
[`log_analyze_spec.md`](log_analyze_spec.md)。

---

## 1. 有哪些

### log 分析（主線）

從 Confluence 上的規則表格，到一份 log 的分析結果。

| 腳本 | 做什麼 |
|---|---|
| [`confluence_rules_parse_demo.py`](confluence_rules_parse_demo.py) | 走 Confluence 頁面階層，把規則表格收成 `rules.json` |
| [`log_analyze_confluence.py`](log_analyze_confluence.py) | 讀 `rules.json`，分析一份 log ← **要用的就是這支** |
| [`report_summary.py`](report_summary.py) | 把分析出來的報告 JSON 讀成一段可以往別處貼的文字（見 4.5） |

### 查問題用的四支小腳本

每一支只做一件事，壞掉的時候由內往外切（見第 5 節）。

| 腳本 | 一句話 |
|---|---|
| [`confluence_page_demo.py`](confluence_page_demo.py) | 讀**一頁** Confluence 內容 |
| [`confluence_tree_demo.py`](confluence_tree_demo.py) | 列出一頁底下的**子頁樹** |
| [`ai_prompt_demo.py`](ai_prompt_demo.py) | 直接問 AI 一句話 |
| [`confluence_rules_template.txt`](confluence_rules_template.txt) | Confluence 頁面的格式規範（可直接貼的 Wiki markup） |

### log 分析的前三代

**同一支的四個世代，不是四個功能。** 留著是為了對照「哪一招擋掉了哪一種錯」。

| 腳本 | 和前一代的差別 |
|---|---|
| [`log_analyze.py`](log_analyze.py) | 第一版：log 丟給 AI，AI 回 JSON |
| [`log_analyze_strict.py`](log_analyze_strict.py) | 把能用程式決定的事從 AI 手上拿回來（第 1～3 招） |
| [`log_analyze_locked.py`](log_analyze_locked.py) | 再加第 4 招：句子也由程式組，AI 只回條件編號 |
| [`log_analyze_confluence.py`](log_analyze_confluence.py) | 和 locked 唯一的差別：規則從 `rules.json` 來 |

> **要用的是 `log_analyze_confluence.py`。** 前三代的規則都寫死在各自檔案裡，
> 改了不會互相同步 —— 四個檔案四份規則，是最容易踩的坑。

`log_analyze_spec.md` 寫的是前三代的規格；第四代只改了「規則從哪裡來」，其餘
一模一樣，所以那份規格書仍然適用，差異記在 `log_analyze_confluence.py` 的檔頭。

### 其他

| 腳本 | 一句話 |
|---|---|
| [`make_app_icon.py`](make_app_icon.py) | 從來源圖產生圖示資產。**只有要換圖示時才跑** |

---

## 2. 先裝 requests

連 REST API 的那幾支都要。不裝的症狀是一句明確的錯誤，不是奇怪的行為：

```bash
pip install requests
```

```
AI 呼叫失敗（AI_ERROR）：缺少 requests 套件，無法呼叫 REST API。
```

`make_app_icon.py` 要的是 `pillow`，和上面無關。

---

## 3. Confluence 頁面要長什麼樣

一頁最多三個區段。`關鍵資訊` 和 `案例清單` 後面接**一張表**，`測項說明` 後面接
**文字**。

```
- 測項說明
本測項是一個測試 device 是否正常運作的基本功能測試。

- 關鍵資訊
| 編號 | 項目名稱 | 怎麼找 | 要取什麼 | 多筆處理 | 輸出條件 | 輸出 |

- 案例清單
| 編號 | 案例名稱 | 判定條件 | 根本原因 | 處理方式 | JIRA 連結 |
```

`JIRA 連結` 是**可有可無**的純紀錄欄，其餘欄位都必填。`測項說明` 整個區段也是
可有可無的 —— 見下面那一節。

腳本是**照標頭的名字**對欄的，所以：

| 可以 | 不可以 |
|---|---|
| 欄位順序和上面不一樣 | **缺標頭** |
| 多出用不到的欄（備註之類） | 合併儲存格 |
| 區段標題用項目符號、標題或單純一行字 | 區段標題寫別的字 |
| 區段標題前後有空白 | 區段標題帶冒號或其他標點 |
| 欄名前後有空白 | 編號欄用 Confluence 的自動編號清單 |
| 同一頁兩個區段順序顛倒 | 格子裡換行當成分隔 |

### 區段標題只認這兩個字串

```
- 關鍵資訊
- 案例清單
```

**沒有別名。** `關鍵訊息`、`案例說明`、`案例` 這幾種寫法以前收，現在不收了：

```
⚠️ 頁面上找不到區段標題「關鍵資訊」（要完全相同，不能帶冒號或其他標點）
```

> 同一件東西有好幾個合法寫法，各頁就會各寫一種。而規則散在階層的好幾層、
> 彼此還會互相覆蓋 —— 到時候「這兩頁的區段是不是同一個」就得靠記憶判斷。
> 少一個寫法比少一次誤判便宜。

用什麼排版都行（項目符號、標題 `h1`～`h6`、一般段落、粗體、有序清單），
腳本看的是那一行的文字，不是標籤。要改字串就改設定區的 `SECTION_EXTRACTS`
與 `SECTION_CASES`。

### JIRA 連結：只紀錄，不參與分析

案例表可以多一欄 `JIRA 連結`，填那個案例對應的 JIRA 單。

| | |
|---|---|
| 必填嗎 | **不必**。沒有這一欄的頁面照跑，不報錯 |
| 填什麼 | 網址或單號都行，不檢查格式 |
| 空白的格子 | JSON 裡就沒有 `jira` 這個鍵 |
| 進 prompt 嗎 | **不會**。分析完全不受影響 |

> **為什麼這一欄可以不填，別的欄不行？** 必填欄少一欄會讓值整排左移，解析出來
> 的規則看起來合法但是錯的。純紀錄欄沒有這個風險 —— 它不參與分析、不進 prompt、
> 不影響任何判斷，所以舊頁面沒加也照跑。

**格子裡是超連結時收的是網址，不是顯示文字。** 在 Confluence 上貼網址常會被自動
換成顯示成標題的連結，收顯示文字就只會得到一句話：

| 格子裡 | JSON 裡的 `jira` |
|---|---|
| `PPS-1234` | `PPS-1234` |
| 連結，顯示文字 `PPS-1234: 裝置連線不穩` | `https://jira.example.com/browse/PPS-1234` |
| 空白 | （沒有這個鍵） |

要加別的純紀錄欄就寫進設定區的 `CASE_OPTIONAL_FIELDS`，行為一樣。

### 測項說明：只有最後一層寫，印在報告上

這個區段後面接的是**文字，不是表格** —— 從標題那一行之後，收到下一個區段標題或
第一張表為止。

```
- 測項說明
本測項是一個測試 device 是否正常運作的基本功能測試。
跑完整輪約需四十分鐘，中途斷電要重跑。
```

| | |
|---|---|
| 誰寫 | **只有階層最後一層**（`p1`、`p2`、`p3` 這種實際測項的頁面） |
| 中間層沒寫 | 正常，不報錯 |
| 幾段 | 幾段都行，每一段在報告裡各自一行 |
| 進 prompt 嗎 | **不會** |
| 進 JSON 嗎 | 會，`"notes": [{"text", "source"}]` |
| 進最後的報告嗎 | **會**，`[測項說明]` 區塊 |

分析結果長這樣：

```
log 分析結果（test.log）
規則來源：/Users/.../tools/rules.json

[測項說明]
  本測項是一個測試 device 是否正常運作的基本功能測試。

[關鍵訊息] 1 筆
  1. p1 的測試模式為 `debug mode`
```

沒有說明的時候**整個區塊不出現** —— 印一個空標題反而像漏了東西。

**同一支上深的覆蓋淺的，不同支各留一份。** 規則是「誰的路徑是誰的前綴」：

| 情況 | 結果 |
|---|---|
| `feat` 寫了、底下的 `p1` 也寫了 | 同一個測項被講得更細 → `p1` 贏，記進 overrides |
| `p1` 和 `p2` 各寫一份 | 兩個測項 → 兩份都留 |

兩份以上的時候，報告會在每一份前面標出它來自哪一頁（`〔v1.0 / ssd / feat / p1〕`）；
只有一份就不標 —— 整份報告就是在講那一個測項，標了只是雜訊。

要改區段名稱就改設定區的 `SECTION_NOTE`。

> **缺一欄不會報錯，這是最危險的一種壞法。** 少一欄會讓後面的值整排往左移，
> `輸出` 被當成 `輸出條件`，然後產出一份看起來合理、實際上錯的 prompt。
> 所以腳本仍然檢查標頭，即使你已經規定過不准缺。

`輸出條件` 和 `輸出` 兩格裡可以放多筆，用 `1.` `2.` `3.` 分隔，**照編號配對**。
`輸出` 的 `0.` 是預設句子（所有條件都不成立時用那句）；`輸出條件` 整格空白時，
`輸出` 整格就是預設句子。

> ⚠️ **[`confluence_rules_template.txt`](confluence_rules_template.txt) 已經過期，
> 不要照它做。** 它寫的是更早的一版格式：三張表分三頁、用頁面標題認人、還有一個
> 現在不存在的 `預設輸出` 欄，而且明講「不要把三張表塞進同一頁」—— 和現在的腳本
> 正好相反。裡面可直接貼的 Wiki markup 仍可當排版參考，欄位請照上面這份。

### 階層

路徑就是**頁面標題**，一層一個。規則可以散在各層：

```
v1.0            ← 通則寫這裡
    ssd
        feat
            p1  ← 特例寫這裡，同名的以這裡為準
            p2
    sd
        feat
            p3
v2.0
    ssd
    sd
```

**路徑上每一頁都收，深的覆蓋淺的。** 覆蓋時位置不動 —— 案例的順序就是優先順序，
一覆蓋就跳到最後的話，優先順序會跟著變。沒有表格的頁面（純分類頁）自動跳過。

---

## 4. 填設定、開始跑

### 4.1 填四個值

[`confluence_rules_parse_demo.py`](confluence_rules_parse_demo.py) 的設定區：

```python
CONFLUENCE_URL = "https://wiki.example.com"          # 不要帶 /display 或 /rest/api
CONFLUENCE_TOKEN = "PUT_YOUR_CONFLUENCE_PAT_HERE"    # Confluence 的 PAT
```

> **Confluence 的 PAT 和 Jira 的是兩回事，不能互用。** 兩者長度看起來一樣，
> 用錯的症狀是 404 —— 看起來像「頁面不存在」。

起點二選一：

```python
ROOT_PAGE = ""        # 共同父頁面的 id／網址（有共同父頁就用這個）
SPACE_KEY = "ENG"     # 沒有共同父頁時，用「空間 + 第一層標題」查
```

[`log_analyze_confluence.py`](log_analyze_confluence.py) 的設定區：

```python
AI_CONNECTION = "openai:https://你的端點/api/external/v1/chat:你的shareCode"
AI_API_KEY = "PUT_YOUR_API_KEY_HERE"
```

`RULES_JSON = "rules.json"` 不用動 —— 它和收集腳本的 `OUTPUT_JSON` 預設值是
同一個位置（`tools/rules.json`），兩支已經接上了。

> 這兩個相對路徑都是**相對於 `tools/`，不是你在哪裡下指令** —— 寫死的設定要
> 「從哪裡跑都指到同一個地方」。命令列給的路徑則照一般習慣，相對於你下指令的位置。

### 4.2 跑

**最常用的一條** —— 收規則 + 分析，一次做完：

```bash
python tools/log_analyze_confluence.py --paths "v1.0, ssd, feat, p1" mylog.log
```

規則沒變、只換 log（**完全不連線**，快）：

```bash
python tools/log_analyze_confluence.py mylog.log
```

只收規則，先看看收到什麼：

```bash
python tools/confluence_rules_parse_demo.py "v1.0, ssd, feat, p1"
```

> **兩支的路徑參數寫法不一樣，這點容易記錯：**
>
> | | 怎麼給路徑 |
> |---|---|
> | `confluence_rules_parse_demo.py` | **位置參數**：`"v1.0, ssd, feat, p1" "v1.0, sd, feat, p3"` |
> | `log_analyze_confluence.py` | **`--paths`**，要重複給：`--paths "..." --paths "..."` |
>
> 分析腳本那邊是旗標，因為它的位置參數已經給 log 用了。

| 想做的事 | 怎麼下 |
|---|---|
| 多條路徑一起收（收集腳本） | `"v1.0, ssd, feat, p1" "v1.0, sd, feat, p3"` |
| 多條路徑一起收（分析腳本） | `--paths "v1.0, ssd, feat, p1" --paths "v1.0, sd, feat, p3"` |
| `ROOT_PAGE` 底下全收，不挑 | 收集腳本下 `--all` |
| 臨時比對另一份規則 | `--rules other.json mylog.log` |
| 報告也留一份檔案 | `-o report.json`（見 4.4） |
| 不想每次打路徑 | 寫死在收集腳本的 `PATHS`，然後不給 `--paths` |
| 不連線先看格式對不對 | 加 `--demo`（用內建假樹；分析腳本的 `--demo` 要配 `--paths`） |
| 分析預設的 `tools/test.log` | 不給 log 參數 |

`--paths` 是**轉交**給收集腳本的：路徑寫法、層數檢查（`PATH_DEPTH`）、走不到
怎麼辦（`STRICT_PATHS`）全由那一支決定。

> **`--paths` 會覆寫 `rules.json`。** 不給 `--paths` 就只讀現成的那份，不連線。

### 路徑一定要填滿四層

`PATH_DEPTH = 4`，所以送出任何請求**之前**就會先檢查層數，少一層直接判失敗：

```
路徑必須是 4 層（PATH_DEPTH），下面這幾條不對：
  2 層：v1.0 / ssd
要收整支而不是某一頁的話，把 PATH_DEPTH 設成 None，或改用 --all。
```

想用 `"v1.0, ssd"` 這種「收整支」的寫法，就照它說的把 `PATH_DEPTH` 設成 `None`
或改用 `--all`。

### 4.3 回傳值

| 值 | 意思 |
|---|---|
| `0` | 正常 |
| `1` | 有格式問題但 JSON 照產／分析失敗／log 找不到 |
| `2` | （收集腳本）路徑層數不對或走不到，**什麼都沒產** |

### 4.4 報告也寫成一個 JSON 檔

分析腳本的 stdout **只有給人看的那段報告**。要同時留一份檔案就給 `-o`：

```bash
python tools/log_analyze_confluence.py -o report.json mylog.log
```

畫面上照樣印報告，`-o` 是「**也**寫一份」，不是「改成寫檔」。資料夾不存在會自己
建。不想每次打就填設定區的 `REPORT_JSON`（空字串＝不寫，就是原本的行為）：

| | 相對於誰 |
|---|---|
| 命令列的 `-o` | **你下指令的位置**（照一般習慣） |
| 設定區的 `REPORT_JSON` | **`tools/`**，和 `RULES_JSON` 同一個規則 |

檔案裡同時放兩種形狀：

```json
{
  "title": "log 分析結果",
  "log": "/.../mylog.log",
  "rules_source": "/.../tools/rules.json",
  "notes":    [{ "text": "...", "source": "v1.0 / ssd / feat / p1" }],
  "extracts": [{ "item": "測試模式", "value": "debug mode", "text": "..." }],
  "verdict":  [{ "case_id": "CASE-001", "case_name": "...",
                 "root_cause": "...", "action": "...", "evidence": "..." }],
  "report":   "整段報告原文，和畫面上印的逐字相同"
}
```

`report` 給人看，其餘欄位給程式接下一棒 —— 兩者出自同一次分析，不會對不起來。
AI 回的 `conds`（它選了哪幾個編號）**不寫進去**，那是過程不是報告內容。

> **寫檔失敗不會讓整支失敗**（回傳值還是 `0`），只在 stderr 印一行 `⚠️`。
> 報告已經印出來、分析也真的做完了，為了一個寫檔權限把結果丟掉不划算 —— 但
> 看到那行 `⚠️` 就是檔案沒寫成，不要以為有。

### 4.5 把報告讀成一段往別處貼的文字

[`report_summary.py`](report_summary.py) 吃的是 4.4 那個報告 JSON，吐的是純文字：

```bash
python tools/log_analyze_confluence.py -o report.json mylog.log
python tools/report_summary.py report.json
python tools/report_summary.py report.json -o note.txt
```

```
[Append Note]
本測項是一個測試 device 是否正常運作的基本功能測試。

- p1 的測試模式為 `debug mode`
- 韌體版本是 1.4.2

- CASE-001 測試案例失敗（p1）
  根本原因：p1 這一支的測項條件比通則嚴，實際值差一個 LSB 就算失敗。
  處理方式：先確認是不是量測誤差，再回報給 p1 的負責人。
  判定依據：[ERROR] device not responding after 3 retries
```

和報告 JSON 裡那個 `report` 欄位的差別：那是給人在終端機上看的，有 `[關鍵訊息]`
這種標頭、有筆數；這一支組的是**往別處貼的那一份**。兩者出自同一份資料。

**所有文字都在設定區的樣板裡**，程式碼只負責塞值和決定哪幾行出現：

| 要改的 | 樣板 |
|---|---|
| 最上面那一行 | `OPENING = "[Append Note]"` |
| 測項說明 | `NOTE_SENTENCE = "{note}"`（原文照用） |
| 關鍵訊息每一條 | `EXTRACT_ITEM = "- {text}"`，想編號就 `"{index}. {text}"` |
| 案例那幾行 | `VERDICT_NAME`／`VERDICT_CAUSE`／`VERDICT_ACTION`／`VERDICT_EVIDENCE` |
| 一句一行 vs 一整段 | `SENTENCE_JOIN`、`PARAGRAPHS` |

任何一個樣板設成 `""` 就那一行整個不出現。欄位是空的那一行也不會出現 —— 不會留下
`根本原因：` 這種只有標籤的殘行。

> **標點照資料自己的，樣板不補。** 現在每個樣板都以 `{佔位字串}` 結尾，值後面沒
> 東西了，補句號會變成兩個。只有把樣板改成「根本原因是`{root_cause}`。」這種
> 「值在中間」的寫法，才要把 `STRIP_TAIL_MARKS` 設成 `True`。

餵錯檔案會被擋下來 —— `rules.json` 裡也有一個叫 `extracts` 的鍵，不擋的話會安靜地
輸出「沒有抓到關鍵訊息」，而那句話讀起來完全合理。

---

## 5. 壞掉的時候照這個順序切

不要從最外層猜。每一段都有自己的最小測試：

```bash
python tools/confluence_page_demo.py 你的頁面id
```

讀得到內容 → 網址、PAT、權限都通。

```bash
python tools/confluence_tree_demo.py 你的ROOT_PAGE
```

印得出樹 → 階層走得到。

```bash
python tools/confluence_rules_parse_demo.py "v1.0, ssd, feat, p1"
```

產出 `tools/rules.json` → 表格解析得動。這一步會把每個格式問題指到**具體哪一頁
哪一欄**。

```bash
python tools/ai_prompt_demo.py
```

回得出東西 → AI 端點、shareCode、金鑰都通。

### CONFLUENCE_404 的四種成因

404 是最常見的失敗，而它的訊息看起來像「頁面不存在」，會讓人往路徑的方向查 ——
實際上四種成因裡有三種和路徑無關：

1. 那個 id 不存在（`ROOT_PAGE`／`PAGE` 還是範本裡的 `123456`？）
2. `CONFLUENCE_URL` 的 context path 不對（少了或多了 `/confluence` 這一段）
3. PAT 看不到那一頁 —— Confluence 對**沒有權限**的頁面回 404 不回 403
4. PAT 是 Jira 的

同一個 id 用 `confluence_page_demo.py` 跑一次：讀得到就是收集腳本的設定問題，
讀不到就是上面 1～4 其中一個。

---

## 6. 兩個要先知道的行為

### 收集失敗就不分析

路徑有一條走不到，整個判失敗、不產生 JSON、不分析：

```
判定失敗：路徑「v1.0 / ssd / feat / 不存在」走不到，不產生 JSON（STRICT_PATHS=True）。
規則沒收到（收集腳本回 2），不分析 —— 少收一頁的規則拿去跑分析只會得到安靜的錯答案。
```

> 這是故意的。**少收一頁的規則不會報錯** —— 分析照跑，只是答案悄悄變了。
> 那種錯比直接失敗難查得多。
>
> 要改成「跳過走不到的、其餘照收」就把 `STRICT_PATHS` 設成 `False`。

這條路徑上**舊的 `rules.json` 不會被動到**，所以上一次收下來的規則還在。

### 讀不到 rules.json 會退回內建規則

退回 `log_analyze_confluence.py` 裡的 `FALLBACK_EXTRACTS`／`FALLBACK_CASES`，
但會大聲標明：

```
⚠️ 使用內建規則，不是 Confluence 的那一份 —— 讀不到 .../tools/rules.json
⚠️ 分析結果可能和 Confluence 上現在寫的不一樣。
```

而且 summary 裡有一行 `規則來源`，所以拿到結果的人也看得到用了哪一份。

> 真正要防的是「悄悄用了舊規則」，所以標明就夠了 —— 這支工具的使用者是測試人員，
> 分析整個停擺的成本比用到舊規則高。
>
> 要改成直接失敗就把 `ON_MISSING_RULES` 設成 `"fail"`。

---

## 7. rules.json 不進 git

它是產生物，而且內容是公司內部的測試規則，所以在 `.gitignore` 裡。

要帶著走就自己複製一份，或用 `-o` 寫到別的地方：

```bash
python tools/confluence_rules_parse_demo.py --all -o ~/rules-backup.json
```
