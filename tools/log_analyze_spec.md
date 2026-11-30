# log 分析工具 功能規格

`tools/log_analyze.py`、`tools/log_analyze_strict.py`、`tools/log_analyze_locked.py`
這一組腳本的規格書。寫給下一個要接手的人或 AI。

讀完這份應該能回答：這些在做什麼、三支差在哪、該用哪一支、規則寫在哪、輸出長什麼樣、
要加東西該動哪一行、哪些設計是刻意的（**不要「順手改好」**）。

---

## 1. 這組在做什麼

讀一份測試 log，用**一次 AI 呼叫**同時做兩件事：

1. **擷取關鍵訊息**（`extracts`）—— 在 log 裡找預先定義好的訊息，取出值、整理成句子。
2. **判定所屬案例**（`verdict`）—— 比對預先寫好的案例清單，判斷這份 log 命中哪些案例，
   並把該案例裡**事先寫好的**根本原因與處理方式放進輸出。

AI 的角色是「分類 + 選編號」，不是自由發揮。輸出的文字來自規則與案例說明，
不是 AI 自己想的。

### 1.1 三支的關係

同一個功能的三個版本，**輸出的 JSON 形狀三支完全一樣**，差別只在「哪些欄位信得過」：

| 檔案 | 加了什麼 | AI 還經手什麼 |
|---|---|---|
| `log_analyze.py` | 原版 | 全部 8 個欄位都是 AI 回的 |
| `log_analyze_strict.py` | ＋第 1 招（值必須出自 log）<br>＋第 2 招（`case_name`/`root_cause`/`action` 由程式查表填） | `item`、`value`、`text`、`case_id`、`evidence` |
| `log_analyze_locked.py` | ＋第 4 招（`text` 由程式用樣板組）<br>＋`summary` 輸出 | `item`、`value`、`conds`、`case_id`、`evidence` |

四招的內容見 §7。第 3 招（允許值清單）**三支都沒有實作**。

### 1.2 該用哪一支

- **新的開發、要正式用** → `log_analyze_locked.py`。防護最完整，8 個輸出欄位裡有 6 個
  是程式保證的。
- **要看原始設計、對照理解** → `log_analyze.py`。最短、最好讀。
- `log_analyze_strict.py` 是中間產物，保留著是為了看「第 4 招加了什麼」。

三支**刻意各自獨立、不共用模組**。理由見 §10.7。

### 1.3 不做什麼

- **不做規則式比對。** 所有判斷都用自然語言寫在 prompt 裡交給 AI，刻意不用正規表示式。
  理由見 §10.1 —— 這是使用者明確要求的方向，**不要改成 regex**。
- **不解析 log 內容。** 程式唯一解析的是我們自己寫的規則區塊格式（`[關鍵訊息 K-001]`、
  `欄位：值`），log 的判斷一律交給 AI。這兩件事不要混為一談。
- **不處理 log 過長**。目前整份 log 原樣送進 prompt，沒有截斷或分段。見 §11。
- **不自己呼叫 HTTP API**。一律透過 `scripts/script_utils/ai_utils.py`。

---

## 2. 資料流

以 `log_analyze_locked.py` 為例（最完整的一支）：

```
tools/test.log ──┐
                 │
EXTRACTS（關鍵訊息規則，自然語言）──┤
                 ├──► build_prompt() ──► ai_utils.ask(parse=make_parser(log), reask=1)
CASES（案例說明，自然語言）────────┤                        │
                 │                        ┌───────────────┘
AI_EXTRACT_SCHEMA / AI_VERDICT_SCHEMA ──┘  │
                                           ├─ 1. as_json：是 JSON？有頂層兩鍵？
                                           ├─ 2. _check_objects：每筆鍵名與型別
                                           ├─ 3. _check_names_are_defined：item/case_id 查表
                                           ├─ 4. _check_values_come_from_log：value/evidence 出自 log
                                           ├─ 5. _render_rows：用樣板組 text（conds 展開）
                                           └─ 6. _fill_case：案例三欄查表填
                                                      │
                               任何一步丟 ValueError → 自動重問一次
                                                      │
                                      render_summary() ──► stdout 印出 summary
```

`EXTRACTS` 與 `CASES` 這兩段自然語言是**三件事的唯一來源**：

1. 送給 AI 的規則說明（`render_extracts()` 會補上條件編號）
2. 程式的查表資料（`RULE_BY_ITEM`、`ITEM_NAMES`、`CASE_TABLE`）
3. `text` 的句子樣板

改規則就只改這兩段文字，prompt、驗證、輸出會一起變。**不要另外維護一份對照表。**

### 檔案位置與執行

```powershell
pip install requests
python tools/log_analyze_locked.py                  # 讀 tools/test.log，summary 印在畫面
python tools/log_analyze_locked.py > summary.txt    # stdout 只有 summary，診斷訊息走 stderr
```

log 檔名固定由 `LOG_FILENAME` 指定，**固定找這支 py 的同一個資料夾**，不吃命令列參數。

`log_analyze.py` 與 `log_analyze_strict.py` 的 stdout 是 JSON，不是 summary。

---

## 3. 設定區（檔案最上方，全部寫死）

| 常數 | 哪幾支有 | 用途 |
|---|---|---|
| `AI_CONNECTION` | 三支 | 連線字串，形狀 `provider:端點:shareCode`，由 `ai_utils.split_connection()` 拆解 |
| `AI_API_KEY` | 三支 | 以 `X-Api-Key` 標頭送出；服務不需要金鑰時給空字串 |
| `AI_VERIFY_SSL` | 三支 | 自簽憑證的地端服務要給 `False` |
| `AI_TIMEOUT_SECONDS` | 三支 | 等 AI 回覆的秒數 |
| `AI_RETRIES` | 三支 | 連線層重試次數（逾時、斷線、429、5xx） |
| `AI_REASK` | 三支 | **內容層**重問次數：驗證不過時重問幾次 |
| `LOG_FILENAME` | 三支 | 要分析的 log 檔名 |
| `REPORT_MISSING` | 三支 | 關鍵訊息沒命中時，要不要輸出一筆標示 |
| `STRICT_KEYS` | 三支 | AI 多回一個鍵時要不要當成格式錯誤 |
| `CHECK_VALUE_IN_LOG` | strict / locked | 第 1 招：`value` 要不要驗證出自 log |
| `CHECK_EVIDENCE_IS_LINE` | strict / locked | 第 1 招：`evidence` 要不要驗證是 log 的完整一行 |
| `COLLAPSE_WHITESPACE_WHEN_CHECKING` | strict / locked | 比對時把連續空白視為一個 |
| `CHECK_ITEM_NAME` | strict / locked | 第 2 招：`item` 要不要驗證是已定義的項目名稱 |
| `SUMMARY_*` | locked | summary 的版面，見 §8 |

金鑰寫死在檔案最上方是使用者要求的（方便手改），**不要改成讀環境變數或設定檔**。

---

## 4. 輸出格式

三支的 JSON 形狀完全一樣：

```json
{
  "extracts": [
    {
      "item":  "測試模式",
      "value": "debug mode",
      "text":  "本次測試為 Fail，並開啟 debug mode"
    },
    {"item": "連接裝置", "value": "COM7", "text": "此次連接的裝置為 `COM7`"},
    {"item": "連接裝置", "value": "COM8", "text": "此次連接的裝置為 `COM8`"},
    {"item": "失敗的測項", "value": "", "text": "未找到：失敗的測項"}
  ],
  "verdict": [
    {
      "case_id":    "CASE-001",
      "case_name":  "測試案例失敗",
      "root_cause": "測試項目的實際結果與預期值不符，待測程式或測項條件其中一方有問題。",
      "action":     "比對該測項的預期值與實際值，先確認測項條件是否仍符合現行規格，再回報給該測項的負責人。",
      "evidence":   "[2026-11-28 10:05:21] ERROR Test Case Fail: Flash_Write_Verify (expected 0xA5, actual 0x00)"
    }
  ]
}
```

- 最外層只有 `extracts` 與 `verdict` 兩個鍵，值都是**物件陣列**。
- **兩段都可以多筆**：同一條擷取規則命中多次會有多筆；一條規則有多個輸出條件成立
  也會有多筆（`locked`，見 §5.2）；命中多個案例會有多筆。
- **所有值都是字串**，不用 `null`、不用數字。沒有值的地方給空字串。

### 欄位定義

`extracts` 每一筆：

| 鍵 | 中文 | 意義 | 下游什麼時候用 |
|---|---|---|---|
| `item` | 項目名稱 | 這一筆是哪一條規則（照抄該條的「項目名稱」） | 篩選用，例如只看 `item == "失敗的測項"` |
| `value` | 取到的值 | 從 log 裡取到的原文；沒命中時空字串 | 要比對、要塞報表的值 |
| `text` | 輸出句子 | 給人看的句子 | 要直接印出來或貼進郵件 |

`verdict` 每一筆：

| 鍵 | 中文 | 意義 |
|---|---|---|
| `case_id` | 案例編號 | 例如 `CASE-001`；判不出來時 `UNKNOWN` |
| `case_name` | 案例名稱 | 來自案例說明 |
| `root_cause` | 根本原因 | 來自案例說明，逐字不變 |
| `action` | 處理方式 | 來自案例說明，逐字不變 |
| `evidence` | 判定依據 | 支撐這一筆的那一行 log 原文 |

鍵名用**小寫英文**，中文只出現在值裡。

### 判不出案例時

`verdict` 只有一筆，`case_id` 是 `"UNKNOWN"`。

- `log_analyze.py`：整筆內容來自 `UNKNOWN_VERDICT` 常數，原樣 `json.dumps` 進 prompt。
- `strict` / `locked`：AI 只回 `{"case_id": "UNKNOWN", "evidence": ""}`，另外三欄由
  `_fill_case()` 從 `UNKNOWN_CASE` 常數填。

**這一筆必須自己通得過全套驗證**，否則判不出案例時會無限重問。改它的時候要一起測。

---

## 5. 規則怎麼寫

### 5.1 關鍵訊息（`EXTRACTS`）

一條一個區塊，欄位如下：

```
[關鍵訊息 K-001]
項目名稱：測試模式
怎麼找：在 log 裡找出現 "support mode:" 的那一行。
要取什麼：取 "support mode:" 這個冒號後面的全部內容，到該行結尾為止。冒號後面可能有一個
          以上的空白，要全部去掉；取到的內容前後空白也要去掉。例如 "support mode:  debug
          mode" 要取到的是 debug mode，不是 "  debug mode" 也不是整行。
多筆處理：只取第一個。
輸出條件：
- 如果這一條一次都沒命中，輸出：log 裡沒有記錄測試模式
- 如果 log 裡有出現 "Test Case Fail"，而且取到的值包含 "debug mode"，輸出：本次測試為 Fail，並開啟 debug mode
- 如果 log 裡有出現 "Test Case Fail"，而且取到的值不包含 "debug mode"，輸出：本次測試為 Fail，沒有開啟 debug mode
輸出：此測試模式為 `<取到的內容>`
```

| 欄位 | 必填 | 說明 |
|---|---|---|
| 項目名稱 | 是 | 會原樣填進 `item`，也是下游認規則用的值。**不可重複**，重複會在啟動時丟 `ValueError` |
| 怎麼找 | 是 | 用什麼特徵定位。把 log 裡的字串原文用雙引號框起來最準 |
| 要取什麼 | 是 | **最關鍵的一欄**。見下方寫法訣竅 |
| 多筆處理 | 是 | `只取第一個` 或 `全部列出` |
| 輸出條件 | 否 | 要依內容講不同的話才寫。見 §5.2 |
| 輸出 | 是 | 句子樣板，`<取到的內容>` 會被換成取到的值。有「輸出條件」時這一句是**編號 0 的預設** |

**「要取什麼」的寫法訣竅：先講界線，再附一個實例說「要取到的是 X，不是 Y」。**
這一欄說不清楚，AI 就會自己猜界線 —— 可能多吃逗號、少吃空格、或整行都給你。
現有五條規則各自示範一種界線：

- `K-001` 取到行尾（冒號後多個空白要吃掉）
- `K-002` 遇到空白、逗號或行尾就停（**特別交代不要吃逗號**）
- `K-003` 遇到空白或括號就停
- `K-004` 遇到空白或左括號就停
- `K-005` 取到行尾，但**逗號要保留**（`2 passed, 1 failed` 的逗號是內容的一部分）

同一個逗號在 `K-002` 和 `K-005` 裡待遇相反，這正是每條都要寫清楚的理由。

**「多筆處理」怎麼選**：整份 log 理當只有一個值的（模式、版本、結果統計）用
`只取第一個`；多筆本身就是資訊的（連接裝置、失敗測項）用 `全部列出`。
設 `全部列出` 但一次都沒命中時，仍然只有一筆（`未找到：…`），不是多筆。

### 5.2 輸出條件

要「依內容講不同的話」就寫 `輸出條件`，一個條件一行：

```
- 如果<條件>，輸出：<句子>
```

條件可以講三種事：

1. **取到的值** —— 「取到的值包含 "debug mode"」、「不包含」
2. **整份 log 裡有沒有某個字串** —— 「log 裡有出現 "Test Case Fail"」
3. **這一條一次都沒命中**

條件可以用「而且」相連（`K-001` 就是這樣寫的）。你**不用自己編號** ——
`locked` 的 `render_extracts()` 會在組 prompt 時自動加上「1.」「2.」，
編號和驗證用的合法清單永遠一致。

#### 條件是全部遍歷還是只取第一個

這一點三支不同，是後來改的：

| | `log_analyze.py` / `strict` | `log_analyze_locked.py` |
|---|---|---|
| AI 回什麼 | 直接回組好的 `text` | 回 `conds` 陣列，例如 `["2", "3"]` |
| 條件怎麼評估 | 由上而下，**第一個成立的就停** | **每一條都判斷**，成立的編號全部回 |
| 一條規則的輸出 | 一筆 | 幾個條件成立就幾筆（`item`、`value` 相同，`text` 不同） |

**規則之間（`K-001` 到 `K-005`）本來三支就都是全部遍歷**，互不影響、各自輸出自己的筆數。
實測一次回覆產生 8 筆（`連接裝置` 2 筆、`失敗的測項` 3 筆）。
「第一個成立就停」原本只發生在**同一條規則內部**的條件之間，`locked` 已經把這點也改成遍歷。

`conds` 的規則（`locked`）：

| 情況 | `conds` |
|---|---|
| 第 2、3 條成立 | `["2", "3"]` → 展開成兩筆 |
| 所有條件都不成立（或沒寫這一欄） | `["0"]` → 用「輸出」那一句 |
| 一次都沒命中，且沒有針對「沒命中」的條件成立 | `["X"]` → 用 `未找到：<項目名稱>` |

`"0"` 與 `"X"` 只能單獨出現，不可以和別的編號混放；`conds` 不可以是空陣列。
重複的編號會被去重（不視為錯誤，不值得花一次重問）。

#### 條件的順序有陷阱

雖然 `locked` 會全部遍歷，條件的寫法還是有個坑要避開：

**負面條件會被空值滿足。** 「取到的值不包含 X」在 `value` 是空字串時也成立。
所以如果「沒命中」那條排在後面，一份沒有 `support mode:` 的 log 會同時命中
「沒命中」和「值不包含 debug mode」，講出「本次測試為 Fail，沒有開啟 debug mode」
這種過度斷定的話。

**寫條件的順序照這個來：資料不存在 → 存在且符合 → 存在但不符合。**

**三支的 `K-001` 都已經照這個順序改好**（「沒命中」排第一）。順序本來是
「包含 → 不包含 → 沒命中」，踩得到這個坑：一份沒有 `support mode:` 的 log，
`value` 是空字串，第二條「值不包含 debug mode」先成立，就講出
「本次測試為 Fail，沒有開啟 debug mode」。

對 `log_analyze.py` 與 `strict` 來說這是**行為修正** —— 那兩支是第一個成立的就停，
順序直接決定結果。對 `locked` 來說順序只影響編號對應（遍歷時三個條件互斥，結果一樣）。
兩支的規則區塊註解裡也寫上了這條排序規則。

#### K-001 四種情境的實際結果

| log 的情況 | `value` | `text` |
|---|---|---|
| 有 Fail + `support mode: debug mode` | `debug mode` | 本次測試為 Fail，並開啟 debug mode |
| 有 Fail + `support mode: release mode` | `release mode` | 本次測試為 Fail，沒有開啟 debug mode |
| 沒有 `support mode:` 這一行 | `""` | log 裡沒有記錄測試模式 |
| 全部 PASS + `support mode: debug mode` | `debug mode` | 此測試模式為 \`debug mode\`（編號 0 的預設） |

**注意**：`K-001` 現有三個條件是**互斥**的，所以「全部遍歷」在它身上看不出差別。
要讓遍歷真的有意義，條件本身要能同時成立 —— 例如一條講取到的值、另一條講
log 裡有沒有 `timeout`，兩者互不相干。

### 5.3 案例（`CASES`）

```
[案例 CASE-001]
案例名稱：測試案例失敗
判定條件：log 裡出現 "Test Case Fail" 這個字串。
根本原因：測試項目的實際結果與預期值不符，待測程式或測項條件其中一方有問題。
處理方式：比對該測項的預期值與實際值，先確認測項條件是否仍符合現行規格，再回報給該測項的負責人。
```

- `案例名稱`、`根本原因`、`處理方式` 是要進輸出的固定內容。在 `strict` / `locked` 裡
  由程式查 `CASE_TABLE` 填，AI 完全不經手（第 2 招）。
- `判定條件` 只給 AI 判斷用，不會出現在輸出裡。
- 案例編號**不可重複**，重複會在啟動時丟 `ValueError`。
- `案例名稱`、`根本原因`、`處理方式` 缺一個會在啟動時丟 `ValueError`
  （`strict` / `locked` 要解析它們）。`判定條件` 只給 AI 看，缺了程式不會抱怨。
- **符合幾個案例就輸出幾筆**，不勉強只挑一個。
- **同一個案例命中多次 → 合併成一筆**，`evidence` 放第一次命中的那一行。
  失敗測項的細節由 `extracts` 的 `K-004`（`全部列出`）負責，所以合併不會丟資訊。
- `verdict` 的排序：照各筆 `evidence` 在 log 裡出現的先後。

---

## 6. AI 回什麼、程式填什麼

`locked` 的欄位分成兩組，這是看懂這支的關鍵：

| 常數 | 內容 | 用途 |
|---|---|---|
| `AI_EXTRACT_SCHEMA` | `item` / `value` / `conds` | 要 AI 回的 |
| `EXTRACT_KEYS` | `item` / `value` / `text` | 最終輸出的 |
| `AI_VERDICT_SCHEMA` | `case_id` / `evidence` | 要 AI 回的 |
| `VERDICT_KEYS` | `case_id` / `case_name` / `root_cause` / `action` / `evidence` | 最終輸出的 |

`conds` 不會出現在輸出裡，`text` 與案例三欄不會出現在 AI 的回覆裡。
prompt 裡明講了「不要回案例名稱、根本原因、處理方式，你回了也會被當成格式錯誤」。

八個輸出欄位的來源（`locked`）：

| 欄位 | 誰決定 | 可信度 |
|---|---|---|
| `item` | AI 選，程式驗證是已定義的名稱 | 只能是清單裡的值 |
| `value` | **AI 取，程式只驗證出自 log** | **取值範圍仍可能錯** |
| `text` | 程式用 `EXTRACTS` 的樣板組 | 逐字等於你寫的樣板 |
| `case_id` | AI 選，程式驗證是已定義的編號 | 只能是清單裡的值 |
| `case_name` | 程式查 `CASE_TABLE` | 逐字等於你寫的 |
| `root_cause` | 程式查 `CASE_TABLE` | 逐字等於你寫的 |
| `action` | 程式查 `CASE_TABLE` | 逐字等於你寫的 |
| `evidence` | AI 回，程式驗證是 log 的完整一行 | 只能是 log 裡的某一行 |

**AI 真正還能出錯的只剩兩件事**：取值的範圍（`value` 多吃或少吃字），
以及條件編號選錯（`conds` 給了不該成立的編號）。這兩件程式沒辦法驗
—— 那本來就是要 AI 做的判斷。

怎麼人工核對這兩件：

- `value` 對照 log 原文那一行，看界線對不對。
- `text` 與 `value` 就在同一筆並排，編號選錯通常自相矛盾（`value` 明明有
  `debug mode`，`text` 卻說「沒有開啟」），一眼看得出來。

---

## 7. 防走偏四招

「格式走偏」（回錯形狀）和「內容走偏」（形狀對但內容錯）是兩件事。
形狀由 §9 的驗證＋重問全包；內容靠這四招：

| 招 | 做什麼 | 實作在 |
|---|---|---|
| 第 1 招 | **值必須出自 log**。`value` 必須是 log 的子字串，`evidence` 必須是完整一行。比不到就擋下重問 | strict / locked |
| 第 2 招 | **照抄的欄位改由程式查表填**。AI 只回 `case_id`，案例三欄程式自己填 | strict / locked |
| 第 3 招 | **封閉值域**：給每個欄位列出允許值清單，不在清單裡就擋下 | **都沒實作** |
| 第 4 招 | **句子由程式組**。AI 只回條件編號，`text` 由程式套樣板 | locked |

第 1 招的比對細節：`COLLAPSE_WHITESPACE_WHEN_CHECKING = True` 時，
比對前把連續空白視為一個 —— log 裡打了兩個空白、AI 回一個，不該算幻覺。

第 3 招沒做是因為第 2 招＋第 4 招已經把大部分欄位變成查表，剩下 `value`
本來就不可能有封閉清單。要做的話，`item` 和 `case_id` 的驗證
（`_check_names_are_defined`）其實就是第 3 招的一部分。

---

## 8. summary 輸出（`locked` 專屬）

`locked` 的 stdout 印的是給人看的 summary，不是 JSON。
原始 JSON 的 `print` 留在 `main()` 裡**註解起來**，要時拿掉註解即可：

```python
    # 要看原始 JSON 就把這行的註解拿掉。
    # print(json.dumps(data, ensure_ascii=False, indent=2))
```

長這樣：

```
log 分析結果（test.log）

[關鍵訊息] 7 筆
  1. 本次測試為 Fail，並開啟 debug mode
  2. 本次測試為 Fail，沒有開啟 debug mode
  3. 此測試項目為 `PPS2_Stress`
  4. 此次連接的裝置為 `COM7`
  5. 此次連接的裝置為 `COM8`
  6. 失敗的測項為 `Flash_Write_Verify`
  7. 未找到：測試結果統計

[判定案例] 2 筆
  1. CASE-001 測試案例失敗
     根本原因：…
     處理方式：…
     判定依據：[2026-11-28 10:05:21] ERROR Test Case Fail: …
```

### 8.1 版面全在常數裡

`render_summary()` 只負責把資料塞進樣板，**文字一個字都不在函式裡**。
改版面只改這幾個常數：

| 常數 | 管什麼 | 可用的佔位字串 |
|---|---|---|
| `SUMMARY_TITLE` | 第一行的標題 | — |
| `SUMMARY_TEMPLATE` | 整體版面、分幾段、段落標題 | `{title}` `{log_name}` `{extract_count}` `{verdict_count}` `{extracts}` `{verdict}` |
| `SUMMARY_EXTRACT_LINE` | 關鍵訊息每一筆一行 | `{index}` `{item}` `{value}` `{text}` |
| `SUMMARY_VERDICT_BLOCK` | 每個案例一個區塊 | `{index}` `{case_id}` `{case_name}` `{root_cause}` `{action}` `{evidence}` |
| `SUMMARY_VERDICT_SEPARATOR` | 案例之間隔什麼 | — |
| `SUMMARY_EMPTY` | 一筆都沒有時印什麼 | — |
| `SUMMARY_EMPTY_VALUE` | 沒找到時 `{value}` 印什麼 | — |

幾個實際改法：

```python
# 連原始取到的值一起看
SUMMARY_EXTRACT_LINE = "  {index}. {text}    （{item}：{value}）"

# 案例之間空一行
SUMMARY_VERDICT_SEPARATOR = "\n\n"
```

**整段不要就把 `{verdict}` 那段從 `SUMMARY_TEMPLATE` 裡刪掉** ——
用不到的佔位字串不會報錯。案例只要結論不要細節，就把 `SUMMARY_VERDICT_BLOCK`
刪成一行。

### 8.2 樣板打錯不會壞掉

`_fill()` 把 `KeyError` 轉成講清楚的訊息，而不是丟 traceback：

```
summary 樣板有問題：SUMMARY_EXTRACT_LINE 裡有不認得的佔位字串 'txet'，
這個樣板可以用的只有：{index}、{item}、{text}、{value}
```

大括號沒成對也會擋下，並提示要印出大括號本身得寫 `{{` 與 `}}`。
這是刻意的 —— 樣板是給人手改的，錯誤訊息要直接說哪個樣板錯、能用哪些。

---

## 9. 格式驗證與重問

`ai_utils` 有兩層獨立的重試，界線不同：

| 層 | 觸發 | 次數 |
|---|---|---|
| 連線層 | 逾時、斷線、429、5xx | `AI_RETRIES`，指數退避 |
| 內容層 | `parse` 丟 `ValueError` | `AI_REASK`，第二次起在 prompt 尾端追加固定提示 |

內容層追加的是 `ai_utils.REASK_HINT` 這個**固定字串**，
**不是** `ValueError` 的訊息 —— 模型不會看到「你第 3 筆的 cond 錯了」這種具體回饋。
所以 prompt 本身要把規則講清楚，不能指望靠重問糾正。

### 9.1 `parse` 的順序

`log_analyze.py` 用 `parse_reply()`；`strict` / `locked` 用 `make_parser(log_text)`
回傳的閉包（檢查需要 log 原文）。`locked` 的順序：

1. `as_json(text, require=("extracts", "verdict"))` —— 剝 markdown 圍欄、解析 JSON、檢查頂層兩鍵
2. `_check_objects` × 2 —— 形狀（鍵名、型別）
3. `_check_names_are_defined` —— `item`、`case_id` 查表
4. `_check_values_come_from_log` —— `value`、`evidence` 出自 log
5. `_render_rows` —— 驗證 `conds` 並組出 `text`（這裡會展開成多筆）
6. `_fill_case` —— 案例三欄查表填

**關鍵設計：所有檢查都必須和 `as_json` 串在同一個 `parse` 裡。**
`ai_utils.as_json` 的註解明講了理由 —— 分兩段做的話，第二段的失敗發生在 `ask()`
之外，重問永遠觸發不到。**不要把任何檢查搬到 `ask()` 回來之後。**

### 9.2 擋得下什麼

每一種都觸發重問，訊息會指出第幾筆、哪個鍵：

| 壞回覆 | 訊息 | 哪幾支 |
|---|---|---|
| 根本不是 JSON | `不是合法的 JSON（…）：…` | 三支 |
| 缺頂層鍵 | `缺少必要欄位：verdict` | 三支 |
| 回成陣列而不是物件 | `extracts 第 1 筆不是物件，而是 list` | 三支 |
| 缺鍵 | `verdict 第 1 筆缺少鍵：evidence` | 三支 |
| 鍵名拼錯（`caseId`） | `verdict 第 1 筆缺少鍵：case_id` | 三支 |
| 多一個鍵（`STRICT_KEYS=True`） | `verdict 第 1 筆有多餘的鍵：severity` | 三支 |
| 值是 `null` 或數字 | `extracts 第 1 筆的 value 不是字串，而是 NoneType` | 三支 |
| `value` 不在 log 裡 | `extracts 第 1 筆（測試模式）的 value「normal mode」在 log 裡找不到…` | strict / locked |
| `evidence` 不是完整一行 | `verdict 第 1 筆（CASE-001）的 evidence 不是 log 裡的完整一行：…` | strict / locked |
| `item` 不是已定義的名稱 | `extracts 第 1 筆的 item「測試模組」不是已定義的項目名稱，只能是：…` | strict / locked |
| `case_id` 不是已定義的編號 | `verdict 第 1 筆的 case_id「CASE-009」不是已定義的案例編號，只能是：…` | strict / locked |
| `conds` 不是陣列 | `extracts 第 1 筆的 conds 不是陣列，而是 str；就算只有一條成立也要放成陣列` | locked |
| `conds` 是空陣列 | `extracts 第 1 筆的 conds 是空陣列；所有條件都不成立時請給 ["0"]` | locked |
| 編號超出範圍 | `extracts 第 1 筆（測試模式）的 conds 裡的「9」不是這條規則的合法編號，只能是：0、1、2、3、X` | locked |
| `"0"` 和別的編號混放 | `extracts 第 1 筆（測試模式）的 conds 把「0」和其他編號放在一起…` | locked |

`conds` 裡的數字（`[0]` 而不是 `["0"]`）**刻意容許**，組句子前統一轉字串 ——
只為了少一次沒必要的重問。重複編號也不擋，去重就好。

---

## 10. 刻意的設計決策（不要「順手改好」）

### 10.1 規則用自然語言，不用 regex

使用者明確要求：規則要用自然語言寫、未來會依需求持續新增，不要為了確定性改寫成
正規表示式或寫死的字串比對。

- **理由**：regex 會讓每次新增規則都變成改程式。確定性不是優先考量。
- **代價**（已知並接受）：同一份 log 不保證每次抓出完全一樣的字；AI 連不上時整份輸出都沒有。
- 曾經實作過 regex 版本，使用者要求改回 AI 版本。**不要再改回去。**

程式裡的 `_parse_extract_rules()` / `_parse_case_table()`（`strict` 裡叫
`_parse_blocks()` / `_build_case_table()` / `_build_item_names()`）解析的是
**我們自己寫的區塊格式**，不是 log 內容 —— 這不違反上面這條。目的是讓程式和 AI 讀同一份文字，
案例表與句子樣板不必另外維護。

### 10.2 兩段都用物件，不用位置陣列

欄位會隨需求增加（以後可能要加行號、時間戳、嚴重度），物件讓下游靠鍵名取值，
加欄位不會動到既有程式。兩段形狀一致，模型也比較不會把它們搞混。

曾經用過「固定順序的字串陣列」（`verdict[0]` 是案例編號），已改掉。

### 10.3 欄位定義只有一處

schema 是 `(鍵名, 中文標籤, 給 AI 的說明)` 的清單，同時當三件事用：

1. `_key_doc()` 把它攤成 prompt 裡的鍵名說明
2. `*_KEYS` 給 `_check_objects` 當驗證依據
3. 程式碼裡的結構文件

**加欄位只改 schema，prompt、驗證、文件三處會自動跟上。** 別在 prompt 裡手寫鍵名。

### 10.4 條件編號由程式產生

`EXTRACTS` 裡你寫 `- 如果…`，`render_extracts()` 組 prompt 時才編號成 `1.`、`2.`，
`allowed_conds()` 算合法清單用的是同一份資料。**不要在 `EXTRACTS` 裡自己寫編號**
—— 那會變成兩份要同步的東西，插一條規則就得重編。

### 10.5 stdout 單純

診斷訊息（`log      :`、`端點     :`、每條規則的合法編號）全部走 **stderr**，
所以 `> summary.txt` 或 `> result.json` 不會夾雜雜訊。

### 10.6 prompt 裡有一份形狀範例

`OUTPUT_EXAMPLE` 內容是假的，純粹讓 AI 看清鍵名與巢狀深度 —— 光用文字描述，
模型容易回錯形狀。

注意：範例裡的值刻意不寫死成真實答案。曾經寫死成
`"text": "此測試模式為 \`debug mode\`"`，那會和 `K-001` 的輸出條件矛盾，
模型可能照範例抄而不照條件判斷。`locked` 改回 `conds` 之後這個風險小了，
但範例的值仍然保持中性。

### 10.7 三支各自獨立，不共用模組

使用者明確要求「不要和之前的混一起，我想保留原本的 py」。三支各自是完整可跑的單檔，
刻意複製而不抽共用模組。

- **理由**：這是「一招一招加上去、每一步都要能單獨回頭比對」的實驗過程，
  抽共用模組會讓三支互相牽動，改 A 壞 B。
- **代價**：改規則要改三個檔案。如果只在用 `locked`，另外兩支就當歷史紀錄放著。

### 10.8 stdout 轉 UTF-8

Windows 主控台預設不是 UTF-8，不轉的話中文會變亂碼或直接丟 `UnicodeEncodeError`。
`main()` 開頭的 `sys.stdout.reconfigure(...)` 就是為此，包在 `try/except AttributeError`
裡是為了 Python 3.6 以下沒有這個方法。

### 10.9 沒有 temperature 可以調

`ai_utils._build_payload()` 只送 `shareCode` / `prompt` / `previousMessage` / `files`
—— **沒有 temperature、沒有 model 欄位**，模型由 shareCode 那端決定。
所以「把溫度調低讓它穩定一點」在這個服務上做不到，穩定性只能靠 prompt 與驗證。

---

## 11. 已知限制

| 限制 | 現況 |
|---|---|
| **log 長度** | 整份原樣送進 prompt，沒有截斷或分段。log 太大會超過模型上限 |
| **單檔** | 一次只分析一份 `tools/test.log`，不支援批次或資料夾 |
| **輸出去向** | 只印在 stdout，不寫檔（要存檔靠 shell 重導向） |
| **取值範圍** | 程式只驗證 `value` 出自 log，**驗不出界線對不對**（多吃一個逗號照樣過） |
| **條件判斷** | `conds` 選錯程式驗不出來，只能人工核對（見 §6） |
| **多筆判定的穩定性** | 「log 裡有 X **而且** 值包含 Y」這種相連條件，模型判斷的穩定性未實測 |
| **沒有 confidence** | 刻意不放 —— AI 自評的信心分數不可靠 |
| **重問沒有具體回饋** | 追加的是固定提示，不是錯誤訊息（見 §9） |

---

## 12. 驗證狀態

**已實測**（用假回覆與 prompt 組裝檢查）：

- 語法、`import`、`sys.path` 掛載、`py_compile`
- prompt 組裝：五條擷取規則、三個案例、帶編號的輸出條件、鍵名說明、形狀範例都正確組進去
- `render_extracts()` 產生的編號與 `allowed_conds()` 的合法清單一致
  （`K-001` 是 `1` 沒命中 / `2` 並開啟 / `3` 沒有開啟 / `0` 預設，可回 `0/1/2/3/X`）
- 規則層面全部遍歷：一次回覆產生 8 筆，來自 5 條規則
- `conds` 多編號展開：AI 回 7 筆、輸出 8 筆，`測試模式` 那筆展開成兩句
- `conds` 的四種壞回覆都正確擋下（非陣列、空陣列、超出範圍、`0` 混放），重複編號正確去重
- 三支的 `K-001` 條件順序一致（「沒命中」排第一），三支 prompt 都確認過；
  重排後三支的 `parse` 用假回覆各跑一次仍通過
- 第 1 招、第 2 招的驗證與查表填值
- `render_summary()`：正常、全空、改樣板、樣板打錯四種情況

**未實測**（需要可用的 AI 端點）：

- AI 的真實回覆 —— 設定區仍是 placeholder，實跑停在端點 DNS 解析失敗
- 取值界線 AI 是否照「要取什麼」遵守（`debug mode` 有無多餘空白、`PPS2_Basic`
  有無吃到逗號、`2 passed, 1 failed` 的逗號有無被誤刪）
- `全部列出` 是否真的回多筆
- 同案例是否真的合併成一筆
- **AI 是否真的把每個條件都判斷過**（而不是回第一個就交差）
- **條件編號選得對不對** —— 這是風險最高的一項

接手的人第一件事：把 `AI_CONNECTION`、`AI_API_KEY` 換成可用的值，跑一次，
照上面這份清單核對實際輸出。

---

## 13. 常見修改怎麼做

| 要做的事 | 改哪裡 |
|---|---|
| 加一條關鍵訊息 | `EXTRACTS` 貼一個新區塊。程式碼不用動 |
| 讓某條依內容講不同的話 | 在該條加 `輸出條件` 欄位，一條一行，不用自己編號 |
| 改某一句話的措辭 | 改 `EXTRACTS` 裡那一句樣板。`locked` 的輸出會逐字跟著變 |
| 加一個案例 | `CASES` 貼一個新區塊。程式碼不用動 |
| 改案例的原因／處理方式 | 改 `CASES`。`strict` / `locked` 直接查表，不經過 AI |
| 加一個輸出欄位（如行號） | 對應的 `*_SCHEMA` 加一列 |
| 改 summary 版面 | `SUMMARY_*` 常數，見 §8.1 |
| 要看原始 JSON | 把 `main()` 裡那行 `print(json.dumps(...))` 的註解拿掉 |
| 換要分析的 log | 覆蓋 `tools/test.log`，或改 `LOG_FILENAME` |
| 沒命中的項目不要出現 | `REPORT_MISSING = False` |
| 容忍 AI 多回欄位 | `STRICT_KEYS = False` |
| 關掉來源驗證（第 1 招） | `CHECK_VALUE_IN_LOG = False` / `CHECK_EVIDENCE_IS_LINE = False` |
| 不想付重問的錢 | `AI_REASK = 0` |

---

## 14. 相關檔案

| 檔案 | 說明 |
|---|---|
| `tools/log_analyze_locked.py` | **目前的主力版本**（四招中的 1、2、4 ＋ summary） |
| `tools/log_analyze_strict.py` | 中間版本（第 1、2 招），保留作對照 |
| `tools/log_analyze.py` | 原版，最短最好讀 |
| `tools/log_analyze_spec.md` | 這份規格書 |
| `tools/test.log` | 範例 log（兩台裝置、三個失敗測項、一個 timeout，可驗多筆） |
| `tools/ai_prompt_demo.py` | 最小的「試打 AI」範例，確認端點與金鑰通不通用的 |
| `scripts/script_utils/ai_utils.py` | 唯一的 AI 呼叫模組。`ask`、`ask_json`、`as_json`、`split_connection`、`strip_fence` |

`tools/` 底下這些檔案目前**都沒有 commit**（untracked）—— 使用者說這是額外的工具，
不要進版控。
