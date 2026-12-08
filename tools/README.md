# tools/ —— Confluence 規則 log 分析工具

這一組腳本在命令列上手動執行，**不是建置步驟**，也**不在 Qt 那條呼叫管線上**。
不執行它們，專案照樣建置得起來、功能照樣跑。功能腳本（Qt 會呼叫的那些）在
[`scripts/`](../scripts/)，和這裡是兩回事。

這份文件講怎麼用。設計理由寫在各支腳本的檔頭。

---

## 1. 三支腳本，一條流程

從 Confluence 上的規則表格，到一份可以貼進票裡的分析結果：

| 腳本 | 做什麼 | 輸入 → 輸出 |
|---|---|---|
| [`collect_rules_from_confluence.py`](collect_rules_from_confluence.py) | 走頁面階層，把規則表格收下來 | Confluence → `rules.json` |
| [`analyze_log.py`](analyze_log.py) | 依規則分析一份 log（呼叫 AI） | `rules.json` + log → 報告 |
| [`format_report_note.py`](format_report_note.py) | 把報告排成一段可以往別處貼的文字 | 報告 JSON → 純文字 |

```bash
python tools/collect_rules_from_confluence.py "v1.0, ssd, feat, p1"
python tools/analyze_log.py mylog.log -o report.json
python tools/format_report_note.py report.json
```

第一步和第二步可以併成一次 —— `analyze_log.py` 給了 `--paths` 就會先去收規則：

```bash
python tools/analyze_log.py --paths "v1.0, ssd, feat, p1" mylog.log -o report.json
```

| 檔案 | 是什麼 |
|---|---|
| `rules.json` | 收下來的規則。產生物，**不進 git**（見第 7 節） |
| `report.json` | 一次分析的結果（見 4.4）。只有給了 `-o` 才會產生 |
| [`test.log`](test.log) | 範例 log，不給路徑時分析的就是它。**它沒有階段邊界**，所以現在直接跑它會被擋下（見 4.6） |
| [`samples/`](samples) | 三份真實版面的 log（`sample_pass` / `sample_fail` / `sample_truncated`），用來驗切段 |

---

## 2. 先裝 requests

`collect_rules_from_confluence.py` 和 `analyze_log.py` 都要連 REST API。
不裝的症狀是一句明確的錯誤，不是奇怪的行為：

```bash
pip install requests
```

```
AI 呼叫失敗（AI_ERROR）：缺少 requests 套件，無法呼叫 REST API。
```

`format_report_note.py` 只讀本機檔案，不需要 `requests`。
`--demo`、`--file` 這兩種離線模式也不需要。

---

## 3. Confluence 頁面要長什麼樣

一頁最多三個區段。`額外資訊` 和 `案例清單` 後面接**一張表**，`測項說明` 後面接
**文字**。

```
- 測項說明
本測項是一個測試 device 是否正常運作的基本功能測試。

- 額外資訊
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
- 額外資訊
- 案例清單
```

**沒有別名。** 只認上面這兩個字串，`關鍵資訊`、`關鍵訊息`、`案例說明` 都不算：

```
⚠️ 頁面上找不到區段標題「額外資訊」（要完全相同，不能帶冒號或其他標點）
```

> 同一件東西有好幾個合法寫法，各頁就會各寫一種。而規則散在階層的好幾層、
> 彼此還會互相覆蓋 —— 到時候「這兩頁的區段是不是同一個」就得靠記憶判斷。
> 少一個寫法比少一次誤判便宜。

> ⚠️ **這一欄原本叫 `關鍵資訊`。** 既有頁面要一頁一頁改標題，因為沒有別名。
> 忘了改的症狀不是整個失敗，而是：那一頁的額外資訊**收到 0 條**（案例照收），
> 收集腳本印上面那行 `⚠️` 並回傳 `1`，而分析會「有格式問題但照跑」。
> 所以看到那行警告就要去改頁面，不要只看回傳值。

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

### 階段頁：Pre-process 與 Post-process

log 框架跑的是 `pre-process()` / `main-process()` / `post-process()`，前後兩個
階段各有一份案例清單，寫在**獨立的頁面**上，掛在 `ssd` 這一層：

```
v1.0
    ssd
        feat
            p1
            p2
        Pre-process     ← 只有「案例清單」一個區段
        Post-process    ← 只有「案例清單」一個區段
```

| | |
|---|---|
| 頁面上有什麼 | **只有「案例清單」**，沒有「額外資訊」也沒有「測項說明」 |
| 少那兩個區段 | 正常，不報錯 |
| 寫了「額外資訊」 | **記一條 problem** —— 階段頁不讀它，寫了不會生效 |
| 進 JSON 嗎 | 會，但在自己的桶裡：`"phase_cases": {"pre": [...], "post": [...]}` |
| 會混進主流程的案例嗎 | **不會**。編號就算和 `CASE-001` 撞也不會互相覆蓋 |
| 路徑要改嗎 | **不用**，照樣指到測項頁（`"v1.0, ssd, feat, p1"`） |
| 那一頁還沒寫 | 提醒一行，**回傳值不變**（見下面） |

認的是**頁面標題**而不是層數，比對不分大小寫（`Pre-process` 和 `pre-process`
都算），其餘字元要完全相同 —— 連字號和空白都算，`Pre process` 不算。要改標題或
加階段就改設定區的 `PHASE_PAGES`。

路徑指到 `p1` 的時候，`Pre-process` 既不在路徑上、也不在 `p1` 的子樹裡。腳本是
從**路徑上每一層的子頁清單**裡認標題把它挑出來的，而那份清單走路徑時本來就列
過、還帶著內文，所以這件事**不會多發任何請求**。同一條路徑上有好幾份時深的覆蓋
淺的，和規則同一個規則。

跑起來長這樣：

```
頁面     : 看了 6 頁，其中 6 頁有規則、0 頁是分類頁
關鍵訊息 : 3 條（共 1 個輸出條件）
案例     : 3 個
階段案例 : pre 2 個、post 2 個
測項說明 : 1 份
  v1.0                         關鍵訊息 1、案例 1
  v1.0 / ssd                   關鍵訊息 1、案例 1
  v1.0 / ssd / feat            關鍵訊息 1、案例 1
  v1.0 / ssd / feat / p1       關鍵訊息 1、案例 1、測項說明
  v1.0 / ssd / Pre-process     關鍵訊息 0、案例 2、pre 階段
  v1.0 / ssd / Post-process    關鍵訊息 0、案例 2、post 階段
```

#### 那一頁還沒寫的時候

一條路徑上找不到某個階段頁，就提醒一行，然後照跑：

```
⚠️ 找不到「Post-process」這一頁（v1.0 / ssd / feat / p1）—— phase_cases.post 會是空的
（還沒寫那一頁不算格式錯，回傳值不變）
```

| | |
|---|---|
| 回傳值 | **不變**（該是 0 就還是 0） |
| 進 `problems` 嗎 | **不會** —— 還沒寫不是格式錯 |
| 進 JSON 嗎 | 會，`"phase_missing": ["找不到…"]` |
| `phase_cases` | 那個階段是空陣列，鍵還在 |

**一條路徑算一次。** 兩條路徑共用同一個 `ssd` 時不會誤報成缺頁（第二條走到的是
同一頁，不必再收，但那條路徑確實有這一頁）；`sd` 那一支沒寫就只唸 `sd` 那一條。

刻意不讓它變成格式錯：回傳 1 的話 `analyze_log.py` 每次都會印「有格式問題但照
跑」，而你還在一支一支補頁面的期間，真正的格式錯會被這個蓋掉。

> **`analyze_log.py` 目前還不會用這兩份清單。** 收集端已經把它們放進 JSON，但
> 「這次要判哪一個階段」還沒有做 —— 分析時用的仍然是主流程那一份 `cases`。

### 階層

路徑就是**頁面標題**，一層一個。規則可以散在各層：

```
v1.0            ← 通則寫這裡
    ssd
        feat
            p1  ← 特例寫這裡，同名的以這裡為準
            p2
        Pre-process   ← 階段頁，案例收到 phase_cases.pre
        Post-process  ← 階段頁，案例收到 phase_cases.post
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

[`collect_rules_from_confluence.py`](collect_rules_from_confluence.py) 的設定區：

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

[`analyze_log.py`](analyze_log.py) 的設定區：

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
python tools/analyze_log.py --paths "v1.0, ssd, feat, p1" mylog.log
```

規則沒變、只換 log（**完全不連線**，快）：

```bash
python tools/analyze_log.py mylog.log
```

只收規則，先看看收到什麼：

```bash
python tools/collect_rules_from_confluence.py "v1.0, ssd, feat, p1"
```

> **兩支的路徑參數寫法不一樣，這點容易記錯：**
>
> | | 怎麼給路徑 |
> |---|---|
> | `collect_rules_from_confluence.py` | **位置參數**：`"v1.0, ssd, feat, p1" "v1.0, sd, feat, p3"` |
> | `analyze_log.py` | **`--paths`**，要重複給：`--paths "..." --paths "..."` |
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
| 指定判定哪一段 | `--phase pre`／`--phase main`／`--phase post`（見 4.6） |
| 只看切段和 prompt，不呼叫 AI | `--dry-run` |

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
python tools/analyze_log.py -o report.json mylog.log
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

[`format_report_note.py`](format_report_note.py) 吃的是 4.4 那個報告 JSON，吐的是純文字：

```bash
python tools/analyze_log.py -o report.json mylog.log
python tools/format_report_note.py report.json
python tools/format_report_note.py report.json -o note.txt
```

```
[Append Note]
*測項說明*
本測項是一個測試 device 是否正常運作的基本功能測試。

*額外資訊*
* p1 的測試模式為 `debug mode`
* 韌體版本是 1.4.2

*額外分析*
* 處理方式：先確認是不是量測誤差，再回報給 p1 的負責人。
* 根本原因：p1 這一支的測項條件比通則嚴，實際值差一個 LSB 就算失敗。
```

星號是 Confluence 與 Jira 的粗體標記，貼進票裡會直接變成粗體小標。

和報告 JSON 裡那個 `report` 欄位的差別：那是給人在終端機上看的，有 `[關鍵訊息]`
這種標頭、有筆數；這一支組的是**往別處貼的那一份**。兩者出自同一份資料。

**所有文字都在設定區的樣板裡**，程式碼只負責塞值和決定哪幾行出現：

| 要改的 | 樣板 |
|---|---|
| 最上面那一行 | `OPENING = "[Append Note]"` |
| 三個小標 | `NOTE_LEAD = "*測項說明*"`、`EXTRACT_LEAD = "*額外資訊*"`、`VERDICT_LEAD = "*額外分析*"` |
| 說明的內文 | `NOTE_SENTENCE = "{note}"`（原文照用） |
| 額外資訊每一條 | `EXTRACT_ITEM = "* {text}"`，想編號就 `"{index}. {text}"` |
| 案例那幾行 | `VERDICT_ACTION = "* 處理方式：{action}"`、`VERDICT_CAUSE`、`VERDICT_NAME`、`VERDICT_EVIDENCE` |
| 案例那幾行的順序 | `VERDICT_LINE_ORDER = ("name", "action", "cause", "evidence")` |
| 一句一行 vs 一整段 | `SENTENCE_JOIN`、`PARAGRAPHS` |

任何一個樣板設成 `""` 就那一行整個不出現。欄位是空的那一行也不會出現 —— 不會留下
`根本原因：` 這種只有標籤的殘行。

三個小標與每一條的 `*` 都是 Confluence 與 Jira 的標記：`*字*` 是粗體，行首的
`* ` 是項目符號，所以貼進票裡會直接變成粗體小標加條列。

沒寫測項說明的測項不會多出一行空小標 —— 整個區段連標題一起消失。

**預設關掉兩行**：`VERDICT_NAME`（案例編號與名稱）和 `VERDICT_EVIDENCE`
（log 原文那一行）。貼進票裡時通常只要「怎麼處理、為什麼」兩句；要把它們帶出來，
填回內容即可：

```python
VERDICT_NAME = "* {case_id} {case_name}"
VERDICT_EVIDENCE = "* 判定依據：{evidence}"
```

> 案例編號關掉的時候，`VERDICT_BLANK_BETWEEN` 一定要是 `True`（預設就是）——
> 命中兩個案例時，少了那一行空白，四行「處理方式／根本原因」會黏成一團，
> 看不出哪兩行屬於同一個案例。

> **標點照資料自己的，樣板不補。** 現在每個樣板都以 `{佔位字串}` 結尾，值後面沒
> 東西了，補句號會變成兩個。只有把樣板改成「根本原因是`{root_cause}`。」這種
> 「值在中間」的寫法，才要把 `STRIP_TAIL_MARKS` 設成 `True`。

餵錯檔案會被擋下來 —— `rules.json` 裡也有一個叫 `extracts` 的鍵，不擋的話會安靜地
輸出「沒有抓到關鍵訊息」，而那句話讀起來完全合理。

### 4.6 log 的三個階段：判哪一段、用哪一份案例清單

一份 log 是一次執行的完整紀錄，裡面有五段：

```
====（72 個 =，第 1 條）     ┐
PPS 2.0 Pattern Execute Log  │ front_info   沒有 timestamp
====（第 2 條）              │ [Pattern/Log/Device/Git Info]
Author : ...  Result : FAIL  │
====（第 3 條才是結尾）      ┘
Open device / Identify ...   ┐ pre          pre-process()
----> Run Pattern....        ┤ ← 這一行屬於 main
Step 1/4 ... [ ERR ] ...     │ main         main-process()
----> Exit Test....          ┘ ← 這一行屬於 main
Collect SMART / Close device ┐ post         post-process()
====（第 4 條）              ┘
[Summary] Result : FAIL      ┐ back_info    沒有 timestamp
```

切段**一行程式都不在 tools/ 裡** —— 那是
[`script_utils/pps_log_utils.py`](../scripts/script_utils/pps_log_utils.py) 的事，
邊界長什麼樣、結束那一行算哪一段，全寫在它的 `SECTION_RULES` 裡。

判哪一段，就用哪一份案例清單。**一對一、不交集**：

| 段落 | 案例清單來自 | Confluence 上哪一頁 |
|---|---|---|
| `pre` | `phase_cases.pre` | `Pre-process` |
| `main` | `cases` | 測項頁那四層（`v1.0` / `ssd` / `feat` / `p1`） |
| `post` | `phase_cases.post` | `Post-process` |

`front_info` 與 `back_info` 不屬於任何階段，永遠不會被選到 —— 它們是那 19 格欄位
的所在，Confluence 上沒有對應的案例清單。

#### 自動挑哪一段

照 `pre → main → post` 的順序，挑**第一個失敗**的那一段。失敗的定義是
`FAIL_LEVELS`（預設 `("ERR",)`）：那一段裡有 level 是 `ERR` 的行，或者 log 就斷在
那一段。三段都沒失敗就判 `main`（整份 PASS 的 log 仍然要出報告，而額外資訊的規則
寫在測項頁上、屬於 main）。

> ⚠️ **`FAIL_LEVELS` 是 `analyze_log.py` 自己定的，不是 log 框架的規格。**
> `pps_log_utils.py` 明寫「各段的 PASS / FAIL 判定規則也尚未定案，所以這一版不
> 產生任何 result 欄位」。真的規則來了只改那一行。

比 `level` 欄位而不是整行搜 `"ERROR"`：`level` 是解析出來的欄位，所以訊息本文裡
出現 error 字樣的行（`no error`、`error handling test`）不會被誤判。

`--dry-run` 看得到切成什麼樣、挑了哪一段、為什麼：

```bash
python tools/analyze_log.py samples/sample_fail.log --dry-run
```

```
切段     : 五段完整
  front_info  1 - 34          34 行
  pre         35 - 38          4 行
  main        39 - 45          7 行  ←判定
  post        46 - 48          3 行
  back_info   49 - 52          4 行
判定段落 : main（有 ERR：Mismatch at LBA 0x000A3F00, expected 0x5）
prompt   : 6305 字元（送進去的是 整份 log，判定限第 39 - 45 行）
案例     : 3 個（CASE-001、CASE-002、CASE-003），來自 cases，只回一筆
```

不想讓它自己挑就用 `--phase`：

```bash
python tools/analyze_log.py samples/sample_fail.log --phase pre
```

```
判定段落 : pre（--phase 指定）
prompt   : 1712 字元（送進去的是 pre 段的第 35 - 38 行）
案例     : 2 個（PRE-001、PRE-002），來自 phase_cases.pre，只回一筆
```

#### 送進 prompt 的範圍，兩種階段不一樣

| 判哪一段 | prompt 裡的 log | prompt 的內容 |
|---|---|---|
| `main` | **整份** log | 擷取關鍵訊息 + 判定案例，並明講「判定只能用第 X 到 Y 行」 |
| `pre`／`post` | **只有那一段** | 只有判定案例 |

`main` 送整份是因為額外資訊的規則可能指到 `front_info` 的欄位（Device Name、SHA
之類），只送 `main` 那些一條都取不到。代價是 AI 看得到別段的行，所以多一層把關：
**evidence 必須落在判定那一段的行號範圍裡**（`CHECK_EVIDENCE_IN_SECTION`）。不驗
的話那種錯答案看起來完全正常 —— 案例對、句子通順、依據也真的是 log 裡的一行，
只是那一行屬於 `post`。

`pre`／`post` 那兩頁上**沒有額外資訊表**，所以：

- prompt 只剩「判定案例」那一半（`PROMPT_TEMPLATE_CASES_ONLY`）
- 報告裡**不會有 `[關鍵訊息]` 區塊**，印「0 筆」會讓人以為規則收漏了
- 貼用文字（`format_report_note.py`）的 `*額外資訊*` 那一區也整區不出現
  （`SECTIONS_WITHOUT_EXTRACTS`）—— 印「（沒有抓到額外資訊）」會讓看票的人
  去翻一張不存在的表。沒有 `section` 鍵的舊報告照原本印
- `[測項說明]` 仍然會印 —— 那講的是這個測項在做什麼，和哪一段失敗無關

```
log 分析結果（sample_fail.log）
規則來源：/…/tools/rules.json
判定段落：pre（第 35–38 行，--phase 指定）

[測項說明]
  本測項是一個測試 device 是否正常運作的基本功能測試。

[判定案例] 1 筆
  1. PRE-001 掛載失敗
     根本原因：測試開始前 device 沒有被掛起來，後面的測項一個都不會跑。
     處理方式：確認 device 有沒有被別的程序佔住，重新掛載後再跑一次。
     判定依據：[2026/11/19 19:37:19:001977(…)] [ WRN    ] Config key …
```

#### 讀不到那一份清單的時候

`pre`／`post` 的案例清單讀不到或是空的，**直接失敗，不退回內建規則**：

```
規則載入失敗：/…/rules.json 的內容有問題：/…/rules.json 的 phase_cases.pre
一個案例都沒有 —— Confluence 上的「Pre-process」那一頁還沒寫，或是寫了但表格
的標頭對不上（收集腳本會在那一頁印提醒）
（判定的是 pre 段，而那一段的案例清單只能來自 Confluence 上的「Pre-process」
那一頁，沒有內建的可以退回）
```

和 `main` 的處置不一樣（`main` 會退回內建規則，見第 6 節）：內建的那一份是 `main`
的案例，拿去判 `pre` 會得到一個**看起來完全正常**的錯答案 —— 案例編號是真的、
句子是真的，只是那一份清單根本不是在講這個階段。

#### 切不出階段的時候

`tools/test.log` 就是這種 —— 它沒有分隔線、也沒有那兩個 `---->` 標記：

```
這份 log 裡找不到階段邊界 —— 連第一段都沒切出來，所以 pre／main／post 一段都沒有。
期望的邊界是 72 個 '=' 的分隔線（要 4 條）、「----> Run Pattern....」、
「----> Exit Test....」，而且要一字不差。
（tools/pps_log.py <log> --markers 會印出檔案裡長得像邊界的每一行，並指出差在哪裡）
```

**不默默把整份當成 `main`**：那會拿測項的案例去判一份不知道是什麼的檔案，而結果
看起來正常。最常見的成因不是「log 跑到一半掛了」，而是邊界字串差一個空白、少一個
點、`=` 不是 72 個 —— 那些肉眼看一行 log 看不出來，所以 `--markers` 印 `repr`。

> `tools/pps_log.py` 在 `claude/add-log-info-tab` 分支上，不在這個分支。

---

## 5. 壞掉的時候照這個順序切

不要從最外層猜。由內往外，每一段都有自己的最小測試。

**一、解析規則對不對** —— 不連線，用內建的假頁面階層：

```bash
python tools/collect_rules_from_confluence.py --demo --all
```

產出 JSON → 解析那一段是好的，問題在連線或頁面。

**二、自己的頁面解析得動嗎** —— 在 Confluence 上用「檢視原始碼」把一頁的
storage 格式存成檔案，然後離線餵進去：

```bash
python tools/collect_rules_from_confluence.py --file page.xml
```

解析得動 → 頁面格式沒問題。報錯的話，訊息會指到**具體哪一欄**。

**三、連線與權限通不通** —— 只讀一頁，不走階層：

```bash
python tools/collect_rules_from_confluence.py --page 123456
```

讀得到 → 網址、PAT、權限都通。讀不到就是下面那四種成因之一。

**四、階層走得到嗎** —— 這才開始走路徑：

```bash
python tools/collect_rules_from_confluence.py "v1.0, ssd, feat, p1"
```

走得到 → 收集這一段整個是好的，剩下的問題在 AI 那一端。

**五、AI 端點通不通** —— 分析範例 log（不給路徑時用的就是 `tools/test.log`）：

```bash
python tools/analyze_log.py
```

回得出報告 → 端點、shareCode、金鑰都通。

### CONFLUENCE_404 的四種成因

404 是最常見的失敗，而它的訊息看起來像「頁面不存在」，會讓人往路徑的方向查 ——
實際上四種成因裡有三種和路徑無關：

1. 那個 id 不存在（`ROOT_PAGE`／`PAGE` 還是範本裡的 `123456`？）
2. `CONFLUENCE_URL` 的 context path 不對（少了或多了 `/confluence` 這一段）
3. PAT 看不到那一頁 —— Confluence 對**沒有權限**的頁面回 404 不回 403
4. PAT 是 Jira 的

同一個 id 用 `--page` 再跑一次（只讀那一頁、不走階層）：讀得到就是路徑或起點
設錯，讀不到就是上面 1～4 其中一個。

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

退回 `analyze_log.py` 裡的 `FALLBACK_EXTRACTS`／`FALLBACK_CASES`，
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

> **判 `pre`／`post` 的時候沒有這條退路**，直接失敗（見 4.6）。內建的那一份是
> `main` 的案例，拿去判 `pre` 會得到一個看起來完全正常的錯答案。

---

## 7. rules.json 不進 git

它是產生物，而且內容是公司內部的測試規則，所以在 `.gitignore` 裡。

要帶著走就自己複製一份，或用 `-o` 寫到別的地方：

```bash
python tools/collect_rules_from_confluence.py --all -o ~/rules-backup.json
```
