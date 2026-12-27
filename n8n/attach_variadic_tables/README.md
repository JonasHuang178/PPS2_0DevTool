# attach_variadic_tables —— Variadic Table 的圖掛到 Jira 單上

Confluence 上的兩張表 → PNG → 上傳到那張 Jira 單。一個檔案四種跑法：`get` 收表、
`run` 跑圖、`both` 兩步、不給子指令＝七步跑完（host／n8n 的入口，向 `fa_helper`
要單號與 log）。

這支在命令列上手動執行（或由 n8n／那個 FA 系統叫起來），**不是建置步驟**，也
**不在 Qt 那條呼叫管線上**。

```
n8n/attach_variadic_tables/
├── attach_variadic_tables.py               這一支
├── attach_variadic_tables.conf.example     設定檔範本（複製到旁邊、改名成 .conf）
└── samples/                                sample log、離線用的 storage 檔
```

這份文件講怎麼用。設計理由寫在腳本的檔頭。

另一支腳本在 [`../add_analysis_note/`](../add_analysis_note/)。

---

## 1. 收表：`attach_variadic_tables.py get`

把一頁上的兩張表收成一份 JSON，**產物是要餵給另一條流程的上色腳本的**：

```
Confluence 那一頁
      │
      ▼
attach_variadic_tables.py get  ──→  variadic_tables.json
                                     │
                                     ▼
              scripts/log_info/log_script/parsing_VariadicTable_Highlight.py
                            （在 add-log-info-tab 那個 branch 上）
```

那支腳本有兩個各自獨立的輸入，所以這一頁的兩欄剛好各對一個：

| 這一頁的 | 對到 | 決定 |
|---|---|---|
| `Variadic Table Name` | `--title` | 要處理哪幾張表 |
| `Rule` | `--rules` | 哪一列要上色 |

不上色的那一支 `parsing_VariadicTable.py` 沒有 `Rule` 可以對 —— 它根本不收規則，
只收要擷哪幾張表（`--tables`）。所以 `Normal_Table` 對它，`Highlight_Table` 對上
色那一支。這就是這一頁為什麼分兩個區段。

用法：

```bash
python attach_variadic_tables.py get                     # 讀設定區的 PAGE_ID
python attach_variadic_tables.py get --page 123456789    # 臨時換一頁
python attach_variadic_tables.py get --file saved.xml    # 離線解析存下來的 storage
python attach_variadic_tables.py get --config other.conf # 改讀別的設定檔
```

### 頁面要長什麼樣

一個項目符號寫著表名，**下一個東西就是那張表**：

```
- Normal_Table

  | # | Pattern   | Variadic Table Name |
  | 1 | FOO_TABLE | alpha | beta        |
  | 2 | BAR_TABLE | gamma               |

- Highlight_Table

  | # | Pattern       | Variadic Table Name | Rule                          |
  | 1 | PPS2_E27T_RDT | table1 | table2     | table1|Result|unsupport|red   |
  |   |               |                     | table1|Result|cmderror|orange |
  |   |               |                     | table2|device info check|fail |
```

`Variadic Table Name` 填的是 **log 裡那張表的原始標題** —— `Variadic Table
(Format 1) - ` 後面那一段，含空白，照抄。**不是 PNG 的檔名。** 消費端產檔名時
會把空白換成底線，但標題的比對**不會換回來**，所以填 `Device_Info` 而
log 裡是 `Device Info` 就比不中，而且不會報錯，只是那張表沒有產出。

### 表名可以寫萬用字元

`Variadic Table Name` 的每一項都是一個 **fnmatch 樣式**，不是只能寫死的名字：

| 樣式 | 對上什麼 |
|---|---|
| `*` | 任意長度的字串（含空字串）|
| `?` | 剛好一個字 |
| `[abc]` | 中括號裡的其中一個字 |

比對**大小寫不計**。`*Summary` 對得上 `Retry Summary`、`Device?Check` 對得上
`Device Check`，而單獨一個 `*` 就是「這份 log 裡的每一張表」。

這一層和 `script_utils/confluence_table_utils.py` 都**不解讀格子裡的字** ——
樣式原樣進 JSON、原樣轉成 `--title` 與 `--tables`，真正比對的是消費端。所以
這邊沒有什麼要「支援」的，但有四件填表的人要知道的事：

1. **一個樣式裡不可以用 `\|` 寫成好幾個** —— 這一欄的 `\|` 永遠是分項目。要
   好幾個樣式就寫成好幾項。
2. **樣式裡不可以有逗號** —— `,` 和 `，` 在這一欄是相容的分隔符號。
3. **`Rule` 第一欄的表名是字面比對，不是樣式** —— 它要和 `Variadic Table
   Name` 裡的某一項打得**一模一樣**（大小寫不計），對不起來那條規則會被丟掉。
   表名寫 `*Summary`，規則那邊就也要寫 `*Summary`。
4. **`Rule` 的欄位標題和關鍵字不吃萬用字元** —— 欄位標題是拿去和表頭字面比對，
   關鍵字是「含有」或「一字不差」（看 `--match-mode`）。只有表名那一層走
   fnmatch。

還有兩個小地方：樣式裡的 `[` 會被當成字元集合的開頭（被比對的**標題本身**有
中括號沒問題，那一邊不解讀），而一格裡的連續空白會收斂成一個空格，所以樣式
不能靠多個空白去對。

### 兩欄的 `\|` 是兩個意思

這是填表最容易搞混的一點，先講：

| 欄 | `\|` 分開的是 | 換行的意思 |
|---|---|---|
| `Variadic Table Name` | **項目** | 只是排版，沒有語意 |
| `Rule` | 一條規則裡的**欄位** | **一行就是一條規則** |

一條規則有四欄：

```
<表名> | <欄位標題> | <關鍵字> | <底色>
<表名> | <欄位標題> | <關鍵字>              ← 底色不寫＝用消費端的預設
```

| 欄 | 是什麼 |
|---|---|
| 表名 | 這條規則要套在哪一張表上。必須是這一列 `Variadic Table Name` 裡真的有的名字 |
| 欄位標題 | 那張表**表頭上**的欄位名稱（`Result`、`device info check`…）。消費端拿它去表頭第一列裡找欄位位置 |
| 關鍵字 | 那一格要含有（或等於）什麼 |
| 底色 | 整列要塗的顏色。Pillow 認得的字串，`#ffd6d6` 或 `pink` 都行。**沒有 `default` 這個顏色** —— 要用預設就整欄不要寫 |

**為什麼這樣分配**，而不是反過來 —— 這是切錯的時候抓不抓得到的問題：

| | 切錯會怎樣 | 抓得到嗎 |
|---|---|---|
| 欄位（內層） | 欄位數不是 3 或 4 | **抓得到**，數一下就知道，而且指得出是哪一條 |
| 規則之間（外層） | 兩條黏成一條、一條斷成兩條 | **抓不到**，沒有「應該有幾條」可以對照 |

所以會出錯但抓得到的那一層交給符號，出錯就神不知鬼不覺的那一層交給換行 ——
換行記在 storage 的**結構**裡（`<p>`、`<br/>`、`<li>`），不是記在文字裡，所以
關鍵字裡不管打了什麼都污染不到隔壁那一條。

**為什麼分隔符號不是逗號**：關鍵字十之八九是從 log 抄出來的，而 log 裡逗號到處
都是。數過七份範例 log：`\|` 出現 **0** 次，逗號 **28** 次。分隔符號不能是
「值裡面本來就會有」的字。這也是為什麼逗號的相容寫法**只用在表名那一欄**。

### 規矩

| | |
|---|---|
| `#` | 就是 No，**不可以重複**（撞號的那一列不收）|
| `Pattern` | 一個字串名，不驗語法。**只能有一行** |
| `Variadic Table Name` | `\|` 分項，換行只是排版。填 log 裡的原始標題，每一項可以是 fnmatch 樣式。`,` 和 `，` 當相容寫法 |
| `Rule` | 一行一條，`\|` 分四欄。和表名**沒有數量關係** |
| 規則的表名 | 必須是**這一列 `Variadic Table Name` 裡真的有的那一項**（字面比對，不是樣式），否則報錯 |
| 底色 | 不寫就是消費端的 `DEFAULT_COLOUR`（JSON 裡是 `null`）。不認得的顏色只警告、照樣收 |
| 空格子 | 跳過，不算錯 |
| 重複的 | 以第一個為主，會留一行 WARN。表名看值本身；規則看「表名＋欄位標題＋關鍵字」這一組 |

規則和表名**沒有數量關係**：規則是靠表名指過去的，不是靠位置對應，所以一張表
要幾條規則就寫幾條（上面那個例子裡 `table1` 就有兩條）。

**表名打錯會報錯，欄位標題打錯不會。** 這一點要記得 —— 消費端的設計就是「那張
表沒有這一欄就跳過那條規則」，而且它文件明說那是正常情形不是錯誤，所以打錯欄位
標題的唯一症狀是「那一列沒有被塗色」。這個擋不住，只能填的人自己看。

**換行擋不住的一件事**（只在表名那一欄）：有人為了好看把一個名字從中間斷成兩半
（`MY_LONG` 換行 `_NAME`），那會變成兩項，而且沒有辦法偵測。換行只能斷在分隔
符號旁邊。

**欄位標題和關鍵字裡不可以有 `\|`**。切出五欄以上會報錯；剛好切出四欄（其中一欄
裡只有一個 `\|`）抓不到 —— 唯一的徵兆是最後一欄變成一個不像顏色的字串，所以
`KNOWN_COLORS` 那個清單的警告其實是這個風險的安全網，不只是防打錯字。

### 同一列裡可以混「要上色」和「不要上色」

`Highlight_Table` 的一列寫了四張表，`Rule` 只給其中兩張 —— 這是**支援的寫法**，
不是漏寫：

```
| # | Pattern       | Variadic Table Name           | Rule                        |
| 1 | PPS2_E27T_RDT | tableA | tableB                | tableA|Result|unsupport|red |
|   |               | tableC | tableD                | tableC|Result|fail|orange   |
```

`tableB` 和 `tableD` 沒有規則，於是**照 `Normal_Table` 的方式處理：出圖，不上色**。
產物裡它們不在 `runs` 裡，而是在同一列的 `plain_table_name`：

```jsonc
{ "no": "1", "pattern": "PPS2_E27T_RDT",
  "variadic_table_name": ["tableA", "tableB", "tableC", "tableD"],
  "runs": [ { "title_filter": "tableA", "rules": [ ... ] },
            { "title_filter": "tableC", "rules": [ ... ] } ],
  "plain_table_name": ["tableB", "tableD"] }
```

`attach_variadic_tables.py run` 把 `plain_table_name` 合成一份清單**跑一次**，走的是
**上色那一支**，規則給一個空陣列：

```bash
parsing_VariadicTable_Highlight.py --log <log> \
    --tables '[{"title": "tableB"}, {"title": "tableD"}]' --rules '[]'
```

為什麼不逼人把那兩張搬去 `Normal_Table`：一個 pattern 底下最常見的情形就是「四
張表都要圖，其中兩張要標顏色」，為了那兩張把另外兩張拆到另一個區段，等於把一件
事寫成兩列，而且兩列的 `Pattern` 還得各維護一份。

**為什麼走上色那一支、而不是不上色那一支** —— 為的是**輸出資料夾**。消費端的
輸出資料夾是照**腳本檔名**分的（`output/<腳本>/<pattern>/`），交給不上色那一支
的話，同一列寫在 `Highlight_Table` 裡的表，圖會散在兩個資料夾裡。填在哪一個區段
就進哪一個資料夾，有沒有上色是另一件事。

所以這四張圖全部落在 `output/parsing_VariadicTable_Highlight/<pattern>/`，
`tableB` 和 `tableD` 那兩張只是沒有底色。

`--only` 選的是**哪一支腳本**，也就是哪一個區段：`--only highlight` 跑整個
`Highlight_Table`（上色的加上沒上色的），`--only normal` 只跑 `Normal_Table`。

**要對面那個 branch 夠新**：上色那一支從前把空的規則陣列當成填錯擋下來
（`陣列是空的，一條規則也沒有`）。舊的 checkout 跑起來那一次會失敗 ——
`attach_variadic_tables.py run` 認得那句話，會直接說「那一份 checkout 太舊」，不會丟
一句看不懂的 argparse 原話出來。

代價講在前面：**「本來想上色但規則漏寫了」和「本來就不要上色」現在長得一樣**，
兩個都是安靜地出一張沒有顏色的圖。規則的表名**打錯**仍然會報錯（那條規則指到
一個不存在的名字），漏掉的那一種只會在 `attach_variadic_tables.py get` 的輸出裡留一行
INFO 說哪幾張走了不上色那條路。

### 這三件事直接報錯、不「盡量解析」

同一個標題出現兩次、版面不是「標題→表→標題→表」、出現合併儲存格。

合併儲存格那一條尤其要緊：它會讓欄位整排左移，解析出來的東西**看起來合法但是
錯的** —— 那種錯誤沒有任何徵兆，最難查。

### 產物

```jsonc
{
  "page_id": "123456789",
  "page_title": "...",
  "page_url": "...",
  "normal_table": [
    { "no": "1", "pattern": "FOO_TABLE",
      "variadic_table_name": ["Retry Summary", "Error Summary"] }
  ],
  "highlight_table": [
    { "no": "1", "pattern": "PPS2_E27T_RDT",
      "variadic_table_name": ["table1", "table2"],
      "runs": [
        { "title_filter": "table1",
          "rules": [
            { "title": "Result", "keyword": "unsupport", "color": "red" },
            { "title": "Result", "keyword": "cmderror",  "color": "orange" }
          ] },
        { "title_filter": "table2",
          "rules": [
            { "title": "device info check", "keyword": "fail", "color": "red" }
          ] }
      ],
      "plain_table_name": [] }
  ],
  "problems": []
}
```

**一個 `runs[]` 就是消費端跑一次**：`--title <title_filter> --rules <rules>`。
`rules` 的形狀就是它 `--rules` 吃的形狀，**可以一字不改餵進去** —— 它用白名單
擋不認得的欄位（只吃 `title` / `keyword` / `color`），所以這裡多塞一個 `table`
整份就會被退掉。表名在外層的 `title_filter`。

`rules` 裡的順序照頁面上寫的順序，**不能重排** —— 消費端是「由上往下，第一條
符合的就算數」，順序就是優先順序。

`runs` 的順序照 `variadic_table_name`，不是照規則出現的順序：那一欄的順序是
填表的人看得到的，規則的順序不是。

`color` 是 `null` 代表**沒寫** —— 消費端看到 `null` 會退回它自己的
`DEFAULT_COLOUR`（目前是 `#ffd6d6`）。**不要寫成字串 `"default"`**，那不是一個
顏色，消費端會在畫圖的時候才爆掉，離這裡很遠。

表名的大小寫照 `variadic_table_name` 裡寫的那個為準 —— 規則那邊打成 `TABLE1`
也會正規化成 `table1`。

`no` 是**字串**不是數字 —— 有人寫 `01` 的話要留得住。

`plain_table_name` 是這一列裡**沒有規則**的表名：照樣出圖，只是不上色（見上面
「同一列裡可以混『要上色』和『不要上色』」）。每一張表名不是在 `runs` 裡就是在
這裡，不會兩邊都有，也不會兩邊都沒有。

### 怎麼餵給上色腳本

**整份 JSON 不能直接給** —— `--rules` 的最外層必須是陣列，而這一份是 dict。
要挑出 `runs[].rules` 那一層：

```bash
jq -c '.highlight_table[0].runs[0].rules' n8n/attach_variadic_tables/variadic_tables.json
```

挑出來的那一段可以一字不改貼進 `--rules`（它看到 `[` 開頭就當 JSON，不然當
檔名）。不過一個 `runs` 要跑一次，手動挑很快就煩了 —— 那是
[第 2 節 `attach_variadic_tables.py run`](#2-跑圖attach_variadic_tablespy-run) 在做的事。

### 退出碼

| | |
|---|---|
| 0 | 都好 |
| 1 | JSON 產出來了，但 `problems` 不是空的 |
| 2 | 根本沒跑成（設定還是範本值、連不上、檔案讀不開）|

### 設定

和 `add_analysis_note.py` 同一套「設定檔優先、設定區墊底」：這支讀旁邊的
`attach_variadic_tables.conf`，範本在
[`samples/attach_variadic_tables.conf.example`](attach_variadic_tables.conf.example)。

`PAGE_ID` 可以留在 `.py` 的設定區（它不是機密）；`CONFLUENCE_TOKEN` 刻意留給
設定檔（`.py` 會進版控）。這支只讀頁面、不寫任何東西，所以**唯讀權限的服務
帳號權杖就夠了**。

**`--config` 可以改讀別的設定檔。** `attach_variadic_tables.py`（[§11](#4-掛到票上attach_variadic_tablespy)）
就是用它把自己那一份傳下來的 —— 那個佈署因此只要一份設定檔、一次 `chmod 600`，
不必在兩個地方各填一次權杖。優先序：`--config` → 設定區的 `CONFIG_PATH` →
旁邊的 `attach_variadic_tables.conf`。

那一份設定檔裡會有這一支看不懂的名字（`JIRA_TOKEN` 之類），**看到會安靜地跳過**
—— 那不是打錯，不該喊；打錯的名字照樣會被指出來。

---

## 2. 跑圖：`attach_variadic_tables.py run`

第 1 節那一份 JSON 和消費端之間**差一層**：`--rules` 要的是「最外層就是一個
陣列」的規則清單，而那份 JSON 是一個 dict，外面還包了三層。這一支就是中間那段
膠水。

```
variadic_tables.json
  ├─ normal_table[]       → parsing_VariadicTable.py           （不上色）
  │    └─ variadic_table_name[] → 合起來當 --tables
  └─ highlight_table[]    → parsing_VariadicTable_Highlight.py
       ├─ runs[]            一個 run 一次                      （上色）
       │    ├─ title_filter → --title
       │    └─ rules        → --rules
       └─ plain_table_name[] → 合起來跑一次：--tables + --rules []
                                                               （不上色）
```

### 消費端那兩支在哪

那兩支腳本（`parsing_VariadicTable.py`、`parsing_VariadicTable_Highlight.py`）
在 `scripts/log_info/log_script/`，**這個 branch 上就有**，所以不給
`--script-dir` 也跑得起來。

佈署到別的地方、或那一份 checkout 在另一個路徑時，用 `--script-dir` 指過去。
指到另一份 checkout 的時候**連設定區的 `UTILS_PATH` 一起改**比較省事 ——
`SCRIPT_DIR` 留空就會跟著 `UTILS_PATH` 走，因為那兩支腳本和 `script_utils`、
`log_info` 本來就在同一棵 `scripts/` 樹裡。找不到的時候會說：

```
找不到腳本資料夾：.../scripts/log_info/log_script
```

### 畫圖要有 Pillow，而且要裝對 Python

**這是「跑完了但 `output/` 裡沒有 PNG」最常見的原因。** 那兩支腳本畫不出來的
時候：

- 訊息印在 **stdout**（不是 stderr），
- 退出碼是 **0**（不是非零），
- 而且「畫不出來」會讓那一次**整個停下來** —— 連 `.txt` 都不會留。

所以光看退出碼是看不出來的。這一支因此做兩件事：

**一、開跑之前先問那個 Python。**

```
[ PY WARN  ] 要跑的那個 Python 沒有 Pillow，畫不出 PNG：No module named 'PIL'
[ PY WARN  ] 裝在**這一個** Python 裡：/usr/bin/python3 -m pip install pillow
```

關鍵是**那一個** Python —— 子行程用的是設定區的 `PYTHON`（留空就是跑這一支的那
個）。裝到別的 Python 裡一點用都沒有，所以訊息裡把完整路徑印出來，貼起來就能跑。

**二、每一次跑完檢查資料夾裡是不是真的多了檔案。**

```
[ PY ERROR ] 上色 Retry Summary：跑完了，但 .../output 裡一個檔也沒多出來。
[ PY ERROR ] 子行程自己回的是 0 —— 它把「畫不出來」當成訊息印在上面那幾行，不是當成錯誤。
[ PY ERROR ] 常見的兩個原因：沒裝 Pillow（上面會有一句 WARN），或是要的標題不在這份 log 裡。
```

這一次算**失敗**（退出碼 1），就算子行程回 0 也一樣。最後那一行也會講產出了幾
個檔：

```
[ PY INFO  ] 跑了 3 次，產出 8 個檔，0 件事沒做成
```

例外：`--all-patterns` 下單一一次沒產出只是 `WARN` —— 那個旗標本來就是「不要篩，
全部跑」，別隻 log 的列產不出東西是正常的。但**一次都沒產出**還是算失敗。

想看每一個檔落在哪裡就加 `-v`：

```
[ PY DEBUG ] 上色 Retry Summary：這一次動到 2 個檔（PNG 1 個），看的是 .../output
[ PY DEBUG ]   產出：.../output/parsing_VariadicTable_Highlight/PPS2_E21T_RDT/VariadicTable_Retry_Summary.png
```

### 「一次都沒跑」的時候會逐列交代

`Pattern` 對得上、卻還是「一次都沒跑」，最常見的是選到的列**無事可做**。
以前這件事是静悄悄的（兩層迴圈裡內層跑零次，外面看起來和「沒選到這一列」一樣），
現在會說：

```
[ PY ERROR ] highlight_table #1：選到這一列了，但 runs 是空的 —— 沒東西可跑。
[ PY ERROR ]   這一列的「Variadic Table Name」：Retry Summary、Device Check
[ PY ERROR ]   runs 是 attach_variadic_tables.py get 照「Rule 第一欄＝表名」分組出來的。那一格的
              表名跟上面這一欄對不起來（大小寫不計）的話，那條規則會被丟掉，這一列就變成空的。
[ PY ERROR ]   看上面「產物裡記著一條毛病」那幾行，或重跑一次 attach_variadic_tables.py get 看它的 WARN。
```

並且最後把帳算給你看：

```
[ PY ERROR ] 一次都沒跑 —— 這份產物裡沒有這隻 log 要做的事。
[ PY ERROR ] 這一輪到底看到什麼：
[ PY ERROR ]   highlight_table：產物裡 2 列，選到 1 列，找到 0 個 runs
[ PY ERROR ]   normal_table：產物裡 2 列，選到 1 列，找到 0 張表
[ PY ERROR ] 想看產物裡到底有什麼就跑：--list
```

三個數字分別指向不同的地方：

| 看到的 | 問題在哪 |
|---|---|
| 產物裡 **0** 列 | 那一區段根本沒收到東西 —— 回頭看第 1 節的頁面格式 |
| 選到 **0** 列 | `Pattern` 對不上（上面會有逐字比對）|
| 找到 **0** 個 runs | 頁面上 `Rule` 那一格的**表名**和 `Variadic Table Name` 對不起來 |
| 找到 **0** 張表 | `Normal_Table` 那幾列的 `Variadic Table Name` 是空的 |

選到了卻無事可做算**失敗**（退出碼 1），`--all-patterns` 下也一樣 —— 那是頁面自己
的毛病，不是「這一列不是這隻 log 的」。

「表名在 `Variadic Table Name` 裡、但規則裡一條都沒提到它」現在會被
`attach_variadic_tables.py get` 記進產物的 `problems` 裡（以前只有生成當下一句 WARN，
產物裡找不到痕跡），所以驅動腳本一開頭就會把它印成「產物裡記著一條毛病」。

### 完整走一遍

**一、把頁面收成 JSON。** 設定和權杖見第 1 節。

```bash
python attach_variadic_tables.py get -o n8n/attach_variadic_tables/variadic_tables.json
```

**二、先看一眼收到了什麼**（不需要 log，也不需要那兩支腳本）：

```bash
python attach_variadic_tables.py run --list
```

```
normal_table（不上色）
  #1   pattern=PPS2_E21T_RDT Retry Summary、Device Check
  #2   pattern=PPS2_E27T_RDT Other Table

highlight_table（上色）
  #1   pattern=PPS2_E21T_RDT Retry Summary、Device Check
       └ Retry Summary：Result 含 unsupport -> red、Result 含 cmderror -> orange
       └ Device Check：device info check 含 fail -> red
  #2   pattern=PPS2_E27T_RDT Other Table
       └ Other Table：Result 含 FAIL -> (預設)
```

**三、看它打算下什麼指令**（還是不會動到任何東西）：

```bash
python attach_variadic_tables.py run --log run.log --dry-run
```

印出來的每一行都可以直接貼到終端機 —— 想手動跑其中一次、或是想改個參數試試，
從這裡複製最快。

**四、真的跑：**

```bash
python attach_variadic_tables.py run --log run.log
```

圖和純文字會落在 **log 旁邊**（不是 這個資料夾底下）：
`<log 的資料夾>/output/<腳本檔名>/<pattern 名稱>/VariadicTable_<標題>.png`。
兩支腳本各自一個資料夾，所以上色和不上色的同名圖不會蓋到對方。

### 一個 `runs` 跑一次，`normal_table` 合起來跑一次

上色那一支的 `--rules` 是**全域**的：每一條規則自己拿欄位標題去各張表的表頭
找，找不到就跳過那一條。所以「兩張表都有 `Result` 欄、但要塗不同顏色」一次跑
不出來 —— 得一張表跑一次。`runs` 已經照表分好組了，這一支就照著一個一個跑。

不上色那一支相反：它沒有規則，而 `--tables` 收的是一整份標題清單，所以整份
`normal_table` 合起來跑一次就夠。分開跑反而更糟 —— 同一個標題第二次出現會被加
上 `_2` 這種序號，變成一堆看起來很像但其實重複的檔案。

### 兩支都是開子行程

| | 這一支下的旗標 |
|---|---|
| 上色 `parsing_VariadicTable_Highlight.py` | `--log` `--title` `--rules` |
| 不上色 `parsing_VariadicTable.py` | `--log` `--tables` |

兩支都開子行程的理由有三個：一次跑爆掉不會拖累後面幾次、全域設定
（`--png-only` 之類）不會從這一次漏到下一次、`--dry-run` 印出來的每一行都
可以直接貼。這一支也就不必 import 任何消費端的東西。

不上色那一支走 `--tables`（`[{"title": ...}, ...]`）而不是它的簡寫 `--title`：
表名裡本來就可能有逗號，串成一行就分不回來了。`--tables` 是 JSON，一張表一個
格子，而且欄位名稱打錯那一邊會擋下來。

> `parsing_VariadicTable.py` 的命令列入口是後來才加的。**checkout 舊的話跑不起
> 來** —— 這一支會先把檔案看一眼，沒有 `__main__` 就直接說「那一份 checkout 太
> 舊」，而不是丟一個和真正原因無關的 `ModuleNotFoundError` 出來。`--dry-run`
> 照樣印指令，只多一句 WARN。

### `Pattern` 那一欄被當成什麼（**這是一個假設**）

預設**只跑 `Pattern` 和這份 log 對得上的列**，大小寫不計（前後空白去掉，其餘
一字不差，不做部分比對）；**格子空白＝所有 log 都套**。

頁面上沒有定義這一欄的語意，這是從「消費端拿 pattern 名稱當輸出資料夾」推出來
的。猜錯的話：

```bash
python attach_variadic_tables.py run --log run.log --all-patterns   # 整個不篩
python attach_variadic_tables.py run --log run.log --pattern FOO    # 自己指定要比對的名字
```

#### 那個名字是從 log 的哪裡來的

結果區塊 `[Test Pass ]` / `[Test Fail ]` 的**下一行**：

```
[ MSG    ]                               [Test Fail ]
[ MSG    ] E27T, PPS2_E27T_RDT - PPS2_E27T_RDT
           └┬─┘  └──────┬─────┘   └──────┬─────┘
         category   sub_category      **name**
```

逗號前是 **category**；逗號後用 **` - `（前後各一個空白）**切開，前半是
**sub-category**、後半是 **pattern name**。

**頁面上 `Pattern` 那一欄要填的是 `name`**，也就是最後那一段。三個值長得很像
（`E27T` / `PPS2_E27T_RDT` / `PPS2_E27T_RDT`），填錯是最容易發生的事 —— 填成
category 的話一列都不會中。

這個值是跟 `script_utils/pps_log_utils.py` 問的，和消費端決定輸出資料夾用的是
**同一個值**（`log_info/export_document.py` 內部就是呼叫同一支），所以
`output/<腳本>/<這裡看到的名字>/` 一定對得起來。

#### 先看這份 log 的 pattern 是什麼

```bash
python attach_variadic_tables.py run --log run.log --show-pattern
```

```
log         : /path/to/run.log
那一行      : E21T, PPS2_E21T_RDT - PPS2_E21T_RDT
category    : E21T
sub_category: PPS2_E21T_RDT
name        : PPS2_E21T_RDT   ← 頁面上 Pattern 那一欄要填這個

產物裡的 Pattern 那一欄（對不對得上這份 log）：
  [v] highlight_table #1 PPS2_E21T_RDT　對得上
  [x] highlight_table #2 PPS2_E27T_RDT　對不上
  [v] normal_table #1 PPS2_E21T_RDT　對得上
  [x] normal_table #2 PPS2_E27T_RDT　對不上
```

**這一個不需要另外那個 branch** —— `pps_log_utils` 就在這個 branch 上。產物
讀得開的話會多比上面那一段，讀不開（或根本沒產物）就只印前面五行，不會因此
失敗。退出碼：0＝認得出 pattern，1＝認不出來。

那一段是為了回答「兩邊看起來一模一樣，它卻說對不上」—— 除了 ASCII 之外的
字元都會印成 `<U+XXXX ...>`，看不見的東西就現形了：

```
  [x] highlight_table #1 PPS2<U+FF3F 全形底線（不是 _ ）>E21T<U+FF3F 全形底線（不是 _ ）>RDT　對不上
```

從 Confluence 複製貼上、或是輸入法沒切回半形，最常帶進來的就是這幾個：零寬空格
（`U+200B`）、不斷行空格（`U+00A0`）、全形空格（`U+3000`）、全形底線
（`U+FF3F`）、en/em dash（`U+2013`/`U+2014`）。

#### 比對是怎麼比的

先把兩邊都整理一次再比：拿掉零寬字元（`U+200B`、`U+200C`、`U+200D`、
`U+2060`、`U+FEFF`）、把不斷行空格和全形空格當普通空格、連續空白收成一個、
不分大小寫。所以 `pps2_e21t_rdt` 和 `PPS2_E21T_RDT` 是同一個。

**但全形底線、全形字母、dash 不會被折成半形** —— 這些是真的不同的字，
折了反而會把「頁面上真的打錯字」變成您無聲息的 bug。它們會被從下面的訊息裡
指出來，要您去把那一格重打。

靠放寬才對上的（例如只差一個零寬空格）會照跑，但會多一句 `WARN` 叫您去
改頁面 —— 不擋住您現在要做的事，也不裝作沒看見。

#### 認不出來的時候

兩種情形，訊息會講是哪一種：

| 看到的 | 意思 |
|---|---|
| `log 裡找不到 Pattern Name 那一行` | log 被截斷，或整個結果區塊沒印出來 |
| `找到了那一行，但拆不出名字` | 那一行在，但不是 `<category>, <sub> - <name>` 的格式 |
| `這份 log 解析不出來` | 根本不是 PPS 2.0 的 log |

認不出 pattern **不會直接停下來** —— 接下來只有 `Pattern` 那一欄空白的列會被
選到（空白＝不限）。要整份都跑就加 `--all-patterns`。

#### 「對不上，跳過」這句話不一定是出事

一頁上本來就會有別隻 log 的列，所以**全部都跑成功的時候也會看到這一行**：

```
[ PY INFO  ] highlight_table：2 列裡有 1 列是這份 log（Pattern=PPS2_E21T_RDT）的，其餘 1 列是別隻 log 的，跳過
```

認它的 **level**，不要認「跳過」兩個字：

| level | 意思 |
|---|---|
| `INFO` | 正常。那一頁上有別隻 log 的列，選掉而已，最後會有「跑了 N 次」|
| `WARN` | 對上了，但兩邊只差在大小寫或看不見的字元 —— 請去把那一格重打 |
| `ERROR` | 真的一列都沒對上，後面會接「一次都沒跑」，退出碼 2 |

#### 一列都對不上的時候

會把兩邊的值都印出來，不會默默什麼都不做；而且會檢查是不是**填成 category 或
sub-category 了**，以及是不是差在看不見的字元：

```
highlight_table 的 2 列裡沒有一列的 Pattern 對得上這份 log 的 'PPS2_E21T_RDT'。
頁面上寫的是：E21T、PPS2_E27T_RDT
不過有 1 列對得上這份 log 的 category 'E21T' —— 頁面上那一欄要填的是
**pattern name**（判定下一行的 ` - ` 後面那一段），不是 category。
```

兩邊字面一模一樣的時候，會多幾行逐字比：

```
頁面上的 'PPS2＿E21T＿RDT' 裡有看不見的字元：U+FF3F 全形底線（不是 _ ） —— 把那一格重打一次
```

### 參數

| | |
|---|---|
| `--log` | 要處理的 log 檔。`--list` 以外都要 |
| `--json` | 產物在哪。不給就看設定區的 `INPUT_JSON`（預設和 `attach_variadic_tables.py get` 的 `OUTPUT_JSON` 對得上，所以兩支都不給參數就會接上）|
| `--list` | 把產物裡有什麼攤出來就結束。不需要 `--log`，也不需要那兩支腳本 |
| `--show-pattern` | 只看這份 log 的 pattern 是什麼、從哪一行來的，並把產物裡 `Pattern` 那一欄逐個比一次，然後結束。不需要那兩支腳本；產物讀不開就只印 log 那一半 |
| `--dry-run` | 只印出會跑什麼，不真的跑。**找不到那兩支腳本也照印**（路徑是推出來的），所以在還沒切 branch 的時候也能先看規劃 |
| `--only normal\|highlight\|both` | 只跑其中一支 |
| `--pattern` / `--all-patterns` | 見上一段 |
| `--script-dir` | 那兩支腳本在哪 |
| `--source-path` | log 的根目錄（預設是 log 所在的資料夾），直接轉給消費端。**它不會搬動輸出位置** —— 圖一律落在 log 旁邊的 `output/` 裡，那是消費端照 `log` 的路徑算的 |
| `--png-only` / `--match-mode` / `--match-case` | 轉給上色那一支 |
| `--manifest 檔案` | 把「哪一張表產出了哪幾個檔」寫成一份 JSON，照頁面順序（見下一段）|
| `-v` | 連 DEBUG 也印（走 stderr）|

這一支**沒有外部設定檔** —— 它不碰憑證，而兩個會因機器而異的值（log 在哪、那
兩支腳本在哪）本來就是命令列參數。要固定下來就改檔案最上面的設定區。

### `--manifest`：哪一張表產出了哪幾個檔

給了它就多寫一份 JSON，照**頁面順序**列出每一張表和它的檔案：

```jsonc
{
  "log": "/.../three.log",
  "output_dir": "/.../output",
  "dry_run": false,
  "tables": [
    { "section": "normal_table", "no": "1", "title": "Device Check",
      "coloured": false, "kind": "不上色",
      "files": [".../VariadicTable_Device_Check.png", ".../VariadicTable_Device_Check.txt"],
      "pngs":  [".../VariadicTable_Device_Check.png"] },
    { "section": "highlight_table", "no": "2", "title": "Retry Summary",
      "coloured": true, "kind": "上色", "files": [...], "pngs": [...] },
    { "section": "highlight_table", "no": "2", "title": "Support List Result [CFW]",
      "coloured": false, "kind": "不上色", "files": [...], "pngs": [...] }
  ]
}
```

**為什麼需要這一份**，而不是自己去掃輸出資料夾：

* **檔名是有損的** —— 標題裡的空白會換成底線、特殊字元會被替換、同一個標題的
  第二張還會加 `_2`。所以從檔名反推不回表名，除非在呼叫端把消費端那幾條命名
  規則再寫一次（而它們哪天改了，那邊不會知道）。
* **產出的順序不是頁面的順序** —— 這一支是先跑上色、後跑不上色，而頁面上
  `Normal_Table` 在前。所以照資料夾列出來、或照 mtime 排，都不是頁面順序。

`files` 是**看出來的**：每一次跑之前、跑之後各掃一次輸出資料夾，差集就是這一次
產出的檔。所以這一支完全不必知道消費端怎麼取檔名。

**代價：不上色那幾張會一張一次地跑。** 一次跑好幾張的話，那個差集是混在一起
的，分不回哪個檔是哪一張表。多開幾次子行程大約各十分之一秒（log 重解一遍）。
不給 `--manifest` 的時候行為完全不變（整份清單跑一次）。

| 情況 | manifest 裡 |
|---|---|
| 那張表在 log 裡沒有 | 那一筆還在，`pngs` 是空的 —— 「這一張這次沒有圖」看得出來 |
| `--dry-run` | 照樣寫，`dry_run` 是 `true`、每一筆的 `files` 是空的（看得到**打算**跑哪幾張）|
| 寫不出檔 | 算一件事沒做成（退出碼非 0）—— 靠它決定要上傳什麼的呼叫端，沒有它等於白跑 |

### 退出碼

| | |
|---|---|
| 0 | 都跑完，沒有一次失敗（`--show-pattern` 時：認得出 pattern）|
| 1 | 跑了，但至少有一次失敗（其他幾次照樣跑完，不會中途停）。**跑完但什麼都沒產出也算在內。** `--show-pattern` 時：認不出 pattern |
| 2 | 根本沒跑成（產物讀不開、找不到那兩支腳本、checkout 太舊、一列都沒對上）|

產物裡 `problems` 不是空的**不會擋下來**，只會 WARN —— 那一份裡解得開的部分
照樣能跑。

### 不用 Confluence 也能試

`samples/` 裡有一頁和一份 log，照這三行就能從頭跑到尾：

```bash
python attach_variadic_tables.py get --file samples/variadic_tables_page.xml -o /tmp/vt.json
```

```bash
python attach_variadic_tables.py run --json /tmp/vt.json --list
```

```bash
python attach_variadic_tables.py run --json /tmp/vt.json --log samples/sample_variadic.log
```

那份 log 的 pattern 是 `PPS2_E21T_RDT`，裡面有兩張 Variadic Table
（`Retry Summary`、`Device Check`），樣本頁上第二列故意寫成別的 pattern ——
跑下去會看到它被跳過，正好把上面那個篩選演一遍。

---

## 3. 兩步跑完：`attach_variadic_tables.py both`

第 8、9 節那兩支要照順序跑，中間用一份 JSON 接起來。每次都打兩行指令很煩，
所以有第四支：

```bash
python attach_variadic_tables.py both --log run.log \
    --script-dir ../info-tab/scripts/log_info/log_script
```

它**只做一件事**：依序叫那兩支，第一步沒成就不跑第二步。解析、比對、挑列、
組指令全部不在它裡面 —— 那些是那兩支自己的事。

### 為什麼不把兩支併成一支

兩支要的東西不一樣：收表那一支要 Confluence 的網址和權杖（它有自己的
`attach_variadic_tables.conf`），跑圖那一支**完全不碰憑證**，只要一份 log 和那兩支
消費腳本。併起來的話，每次只想重畫一張圖都得先過一遍憑證那一段，而「頁面沒改、
只是換一份 log」才是日常 —— 那種時候用 `--reuse` 連 Confluence 都不必連。

一樣是**開子行程**，理由和第 2 節那一段相同：一步爆掉不拖累另一步、兩支模組層
的設定不互相污染、印出來的每一行都能直接貼到終端機重跑。

### 旗標怎麼分

這一支自己只認四個，其餘**原樣轉給跑圖那一支**：

| 旗標 | 給誰 |
|---|---|
| `--page` / `--file` | 收表那一步（要讀哪一頁、或離線解析存下來的 storage）|
| `--json` | 兩步都給（中間那份 JSON 放哪）|
| `--reuse` | 跳過收表，直接用現有的那一份 |
| `-v` | 兩步都轉 |
| **其他全部** | 跑圖那一步：`--log`、`--script-dir`、`--only`、`--all-patterns`、`--pattern`、`--png-only`、`--match-mode`、`--match-case`、`--source-path`、`--manifest`、`--list`、`--show-pattern`、`--dry-run` |

收表那一支的旗標只有三個、跑圖那一支有十幾個 —— 少的那邊明著列，多的那邊整包
轉過去，兩邊都不必在這裡再維護一份清單。打錯的旗標由跑圖那一支的 argparse 擋
下來，訊息指得出是哪一個。

忘了給 `--log` 會**在連 Confluence 之前**就擋下來（`--list` 不需要 log，放行）
—— 不擋的話會先跑一趟網路，等三十秒才聽到第二步說要給 `--log`。

### 中間那份 JSON

不給 `--json` 的話兩步各用各的預設，而那兩個預設本來就是同一個檔
（兩支的設定區都寫 `variadic_tables.json`，相對於**腳本所在的資料夾**）。改過
其中一邊的人要記得給 `--json`，不然第二步讀到的是舊的那一份。

產物刻意留著不刪：事後要回頭看那一頁解出什麼，`--list` 還讀得到。

### 退出碼

| | |
|---|---|
| 0 | 兩步都好 |
| 1 | 跑完了，但有事情沒做成（收表解出來的那一份不完整，或跑圖有幾次失敗）|
| 2 | 根本沒跑成（收表那一步就掛了，第二步不會跑）|

收表回 1 是「產出來了但不完整」，所以照樣往下跑 —— 那一份裡解得開的部分還是能
用，而跑圖那一支會把產物裡記著的每一條毛病當 WARN 印出來。最後印一行
`收表回 N、跑圖回 M，這一次回 K`，兩步各自的結果都看得到。

### 常用的幾種跑法

```bash
# 從 Confluence 抓最新的那一頁，然後跑
python attach_variadic_tables.py both --log run.log --script-dir <那兩支在哪>

# 頁面沒改，只是換一份 log —— 不連 Confluence
python attach_variadic_tables.py both --reuse --log other.log --script-dir <那兩支在哪>

# 只想看會下什麼指令（收表照樣真的產出，跑圖只印）
python attach_variadic_tables.py both --log run.log --dry-run --script-dir <那兩支在哪>

# 離線頁面，不連線
python attach_variadic_tables.py both --file page.xml --log run.log --script-dir <那兩支在哪>
```

---

## 4. 掛到票上：`attach_variadic_tables.py`

### 那個系統上只想看到自己那一段字

兩條路是分開的：`fa.log()` 是過程、`fa.emit()` 是結果。要讓出去的只剩結果：

**兩條路要分別關**，這是最容易漏的一點：

```ini
HOST_LOG_LEVEL = off         # fa.log()：一行都不送（run.log 照樣寫滿）
HOST_EMIT_ON_FAIL = never    # fa.emit()：失敗時不要送那段「為什麼沒成」
```

這樣設完，出去的就只剩**成功時的 `EMIT_ITEM_FORMAT`**，一張圖一段：

```
- [^VariadicTable_Retry_Summary.png]
!VariadicTable_Retry_Summary.png|width=900,height=800!

- [^VariadicTable_Device_Check.png]
!VariadicTable_Device_Check.png|width=900,height=800!
```

一張圖都沒有的時候 emit 不會送（不是送一個空白段落）。失敗的那一次則是整個
不送 —— 票上不會多出任何東西。

想換成給人讀的那一段就改 `EMIT_MODE`：

```ini
EMIT_MODE = report
```

| 設定 | 管什麼 |
|---|---|
| `HOST_LOG_LEVEL` | 送給那個系統的最低等級：`debug` / `info`（預設）/ `warn` / `error` / `off` |
| `EMIT_MODE` | `attachments`（預設，附件 markup）/ `report`（給人讀的一段）|
| `HOST_EMIT_ON_FAIL` | 失敗時要不要 emit：`actionable`（預設）/ `upload` / `always` / `never` |

`HOST_LOG_LEVEL` **不影響 emit**（那是 `HOST_EMIT_ON_FAIL` 和 `EMIT_MODE` 的
事），也不影響 `run.log` —— 落地那一份永遠是全的，所以關掉之後出事照樣查得到
（前提是 `HOST_LOG_DIR` 有填）。

第 3、4 步（收表、跑圖）的訊息**本來就不送**，只有那兩行「第 N 步 …」會出去：
它們一次幾十行，是「這一次做了什麼」的細節，而那個系統的畫面上所有單號是混在
一起的。要看細節去 `run.log`。


那個 FA 系統上跑的那一支：**一個參數都不給**，單號和 log 都向 `fa_helper` 要，
跑完把圖上傳到那張 Jira 單，再把結果交給 `fa.emit()`。

```
1. fa.payload() / fa.issue_key() / fa.log_file()   單號、log 在哪
2. 開這一次的資料夾，把那份 log 複製進去
3. attach_variadic_tables.py get   Confluence 那一頁 → variadic_tables.json
4. attach_variadic_tables.py run   那份 JSON + log → 一堆 PNG + manifest.json
5. 讀 manifest（已經照頁面順序排好了）
6. jira_utils.add_issue_attachment()  照那個順序一張一張傳
7. fa.emit(…)
```

和 `add_analysis_note.py` 同一套 host 模式：**匯入得到 `fa_helper` 就是 host
模式**，匯不到就是命令列模式（`--issue` / `--log` 自己給）。所以整條路徑在本機
就測得完 —— 見下面「本機怎麼驗」。

### 為什麼要把 log 複製進這一次的資料夾

消費端算輸出位置用的是 **log 自己的資料夾**（`dirname(abspath(log_path))` +
`output/<腳本>/<pattern>/`）。所以同一隻 pattern 的兩張單，只要 log 放在同一個
資料夾，圖就會寫到同一個路徑、同一個檔名，**後跑的那一次直接蓋掉前一次** ——
而且沒有人會喊，上傳到票上的會是別張單的圖。log 在唯讀位置時更乾脆：連
`output/` 都建不出來。

複製一份進這一次自己的資料夾就兩件事一起解決，而且這一次的全部東西都在同一個
run id 底下。

### 這一次的資料夾

填了 `HOST_LOG_DIR` 就長這樣（**建議填**，臨時資料夾會被系統清掉，而「出事之後
才想去看」的時候它多半已經不在了）：

```
/var/log/attach_variadic_tables/
└── 20261222/                       ← 第一層：日期
    ├── runs.jsonl                  ← 這一天每一次執行各一行
    └── 160600-FA-1234/             ← 第二層：時間-單號
        ├── run.log                 ← 這一次的訊息全文（DEBUG 全開）
        ├── three.log               ← fa 給的那份 log，複製進來的
        ├── variadic_tables.json    ← 第 3 步的產物
        ├── manifest.json           ← 第 4 步的清單（照頁面順序）
        └── output/…/VariadicTable_*.png
```

**run id 是兩邊唯一的橋**：`20261222-160600-FA-1234` 加在每一行訊息前面，而那個
字串就是磁碟上資料夾的路徑。看到任何一行訊息就知道去哪裡找那一次的檔案。

`runs.jsonl` 寫在**日期那一層**（「這一天每一次執行各一行」）。`HOST_LOG_DIR`
沒填的時候整個資料夾是 `tempfile.mkdtemp()` 給的 `/tmp/variadic-XXXX`，這時索引
改寫在**資料夾裡面** —— 不然它的上一層是 `/tmp`，索引會變成 `/tmp/runs.jsonl`：
跑的人永遠不會去那裡找，而且那是所有人都寫得到的地方。

`runs.jsonl` 一次一行（JSON Lines，附加寫入）：

```json
{"run": "20261222-160600-FA-1234", "start": "2026-12-22T16:06:00", "secs": 1.2, "issue": "FA-1234", "log": "/data/logs/three.log", "code": 0, "dir": "/var/log/.../160600-FA-1234", "uploaded": ["VariadicTable_Device_Check.png", "…"], "skipped": [], "failed": [], "missing": [], "stage": ""}
```

| 要查什麼 | 怎麼查 |
|---|---|
| 某一個單號 | `ls -d /var/log/attach_variadic_tables/*/*FA-1234*` |
| 今天哪幾次失敗 | `grep '"code": [12]' .../20261222/runs.jsonl` |
| 哪幾次卡在上傳 | `grep '"stage": "upload"' .../*/runs.jsonl` |

**子行程自己的輸出也收進 run.log**（`|` 開頭那些行）。那幾支最有用的訊息都在
它們自己的輸出裡（「跳過（不在指定的標題裡）」、沒裝 Pillow 那一句、argparse
的錯誤），而 host 模式下那個系統只看得到 `fa.log()` —— 不收的話那些話會憑空
消失，留下一個「回了 2」卻沒有原因的紀錄。

### 只傳 PNG

`.txt` 照樣產出（留在這一次的資料夾裡當證據），但**不上傳** —— 票上要的是看得
懂的圖，純文字在那裡只是把附件清單洗長。要改用設定區的 `UPLOAD_SUFFIX`。

### `fa.emit()` 送什麼

預設是 **Jira wiki markup**，照上傳順序一張圖一段（`EMIT_MODE = attachments`）：

```
- [^VariadicTable_Device_Check.png]
!VariadicTable_Device_Check.png|width=900,height=800!

- [^VariadicTable_Retry_Summary.png]
!VariadicTable_Retry_Summary.png|width=900,height=800!
```

兩行各做一件事：`[^檔名]` 是附件連結（點了下載），`!檔名|width=…,height=…!` 是
把那張圖內嵌進去並指定顯示尺寸。**`!` 後面不可以有空白**，而且是 `|`（直線）不是
`l`（小寫 L）—— 打錯的話 Jira 不當它是巨集，票上會看到字面的文字。

版型在設定區：`EMIT_ITEM_FORMAT`（`{name}`／`{width}`／`{height}`）、
`EMIT_IMAGE_WIDTH`、`EMIT_IMAGE_HEIGHT`、`EMIT_ITEM_JOIN`。寫在**設定檔**裡的時候
`\n` 會換成真正的換行（設定檔一行一個設定，多行的值只能這樣寫）。

表名裡有中括號（`Support List Result [CFW]` → `…_[CFW].png`）的時候，`[^檔名]`
那一行有可能被 Jira 的連結語法咬到（`[` 巢狀）。真的壞掉就只留內嵌那一行：

```
EMIT_ITEM_FORMAT = !{name}|width={width},height={height}!
```

**引用的是「真的在那張單上」的那一份，照頁面順序** —— 包含這一次跳過的（它本來
就在票上），**不包含傳不上去的**（票上引用一個不存在的附件會變成一張破圖）。

| `EMIT_MODE` | 送什麼 |
|---|---|
| `attachments`（預設）| 上面那段 markup |
| `report` | 給人讀的那一段（上傳了哪幾張、哪幾張沒有圖）|

**沒選上的那一種也會寫進 `run.log`**（`另一種版型 … 長這樣`），想換之前先看它長
什麼樣，不必為了這件事跑一次真的上傳。

### 順序

Jira **不保證附件面板怎麼排**（看票的人可以改成照檔名或日期），所以「照頁面
順序上傳」這件事，票上不一定看得出來。因此順序由 `fa.emit()` 那一段文字講出來，
而那一段列的就是實際上傳的順序。

### 失敗的時候

| 情況 | 退出碼 | emit |
|---|---|---|
| 都成功 | 0 | 那一份清單 |
| 有幾張傳不上去、但至少一張成功 | 1 | 那一份清單**加上**「這幾張沒有傳上來」 |
| 一張都沒傳上去／整個沒跑起來 | 1 或 2 | 看 `HOST_EMIT_ON_FAIL`（預設 `actionable`）|

「有幾張傳不上去」也走成功那一段，是因為**只報成功的那幾張等於在票上說謊** ——
看票的人會以為圖齊了。

失敗那一段**先講為什麼**，再附子行程自己的錯誤行（去掉時間戳）：

```
Variadic Table 的圖這一次沒有掛上來（退出碼 2）。
跑圖那一步沒跑起來。最常見的原因是**規則頁上一列都沒對上這份 log 的 Pattern**
—— 那一欄要填判定下一行 ` - ` 後面那一段（pattern name），不是 category 或
sub-category。
這一次的紀錄：20261223-162221-FA-1234
- highlight_table 的 1 列裡沒有一列的 Pattern 對得上這份 log 的 'PPS2_E99T_RDT'。
- 頁面上寫的是：PPS2_E21T_RDT
```

#### ⚠️ 卡在 `run` 的兩種，退出碼不一樣

這是最容易問錯的一件事：

| 退出碼 | 意思 | emit 會說 |
|---|---|---|
| **2** | 跑圖那一支**沒跑起來** —— 規則頁上**一列都沒對上這份 log 的 Pattern**（或消費端不在／太舊）| 把兩邊的 Pattern 都印出來 |
| **1** | 它**跑完了，但一張圖都沒有** —— 規則頁上指定的那幾張表**不在這份 log 裡** | 把那幾張的名字列出來 |

**「log 裡找不到那幾張 Variadic Table」是 1，不是 2。** 兩個都卡在 `run`，所以只看
`stage` 會把兩件事當成同一件。

#### 「找不到」不算失敗：`NOT_FOUND_IS_OK`

**預設開著。** 這兩種的退出碼是 **0**（`code` 本身不變，見下）：

| 實際 `code` | 情況 |
|---|---|
| 2 | 規則頁上**一列都沒對上這份 log 的 Pattern** |
| 1 | 跑完了，但**規則頁上那幾張表不在這份 log 裡** |

外加「有傳上去、只是其中幾張 log 裡沒有」。這幾種都是**這份 log 和那一頁對不
起來** —— 而那是常態（一頁上本來就會有別隻 log 的列），不是工具壞了。

**照樣非 0 的**：設定沒填、log 路徑不對、Confluence 拿不到那一頁、清單讀不開、
**傳不上去**，以及消費端那兩支**不在或太舊**（那是真的壞了，只是症狀剛好也是
「什麼都沒產出」—— 靠它自己訊息裡的字樣認，見 `_BROKEN_MARKERS`）。

**收斂的只有退出碼。** `runs.jsonl`、結果 JSON 裡的 `"code"` 還是原本那個值，
`boot.log` 也照樣留一行（`回 2（卡在 run，退出碼 0）`）—— 「退出碼 0 但其實沒
產出」正是之後要查的那一種，而退出碼已經不會替它喊了。訊息也一樣完整：

```
[INFO ] NOT_FOUND_IS_OK：實際是 2（卡在 run），但那是「這份 log 裡沒有那些表」，
        不是壞了 —— 退出碼回 0。原因在上面那幾行和 run.log 裡。
[INFO ] 這一次回 2，退出碼 0（上傳 0、跳過 0、傳不上去 0、沒有圖 0）
```

要讓它照舊喊就設 `NOT_FOUND_IS_OK = false`。想連真的壞掉也不喊，那是
`EXIT_ZERO_ALWAYS`（見下面「從 n8n／CI 一次跑好幾筆」）。

#### `HOST_EMIT_ON_FAIL`

| 值 | 哪幾步失敗才貼 |
|---|---|
| `actionable`（預設）| `upload`、`run`、`get` —— **看票的人幫得上忙**的那幾步（圖還沒到、規則頁要改）|
| `upload` | 只有上傳那一步（以前的預設）|
| `always` | 任何失敗 |
| `never` | 一律不貼 |

不在 `actionable` 裡的（`config`／`log`／`copy`／`manifest`）是這台機器自己的事：
設定沒填、路徑不對、清單讀不開。那些貼到票上只是讓看票的人讀一段他幫不上忙的
訊息，而原因全都在 `run.log` 裡。

### 「跑不起來，而且什麼都沒說」

在那個系統上，`fa.log()` 是**唯一看得到的輸出通道** —— 走 stderr 的訊息沒有人
看得到。所以這一支的開頭刻意照 `add_analysis_note.py` 的順序：

```
設定檔 → 掛 script_utils → start()（匯入 fa_helper）→ 才 import script_utils
```

`start()` 之前不做任何會失敗的事，而 import 失敗**不在那裡爆掉**，是記下來等
`main()`／`host_main()` 用 `fa.log()` 講出來。以前是「檢查不過就 `sys.exit(2)`」，
在那個系統上等於無聲地結束。

開頭還會印**兩行**交代 —— 「跑不起來」「我明明填了卻沒生效」的原因多半就在這裡：

```
[INFO ] 環境     : python=/usr/bin/python3｜script_utils=/opt/pps2｜tools=/opt/pps2
[INFO ] 設定     : /opt/pps2/attach_variadic_tables.conf｜HOST_LOG_DIR=/var/log/attach_variadic_tables
```

第二行是**對帳用的**：它讀的是哪一份設定檔（不在的話會寫「（不在）」）、
`HOST_LOG_DIR` 最後收到什麼。`HOST_LOG_DIR=(空的 → 臨時資料夾)` 就表示那一行沒
生效 —— 見下面「填了 `HOST_LOG_DIR` 卻沒有 log」。

#### 填了 `HOST_LOG_DIR` 卻沒有 log

設定檔的毛病以前**只寫 stderr**，而那個系統看不到 stderr —— 所以「那一行打錯了」
會完全無聲：設定沒收到 → 退回臨時資料夾 → 跑的人說「我明明填了，卻沒有 log」。

現在那幾句會收著，等 `run.log` 開出來之後補講一次（`fa.log` 也看得到）：

```
[WARN ] [設定檔] /opt/pps2/attach_variadic_tables.conf 第 7 行沒有 '='，跳過：HOST_LOG_DIR: /var/log/…
```

`--selftest` 也會列出來：

```
[v] 設定檔                     /opt/pps2/attach_variadic_tables.conf
[x]   設定檔的毛病              1 條：… 第 7 行沒有 '='，跳過：HOST_LOG_DIR: …
[v]   HOST_LOG_DIR           (空的 —— 每次跑開臨時資料夾…)
```

三種會讓「填了卻沒生效」的情形：

| | |
|---|---|
| 那一行被跳過 | 少一個 `=`（打成 `:`）、名字打錯、值轉不過去 —— 現在都會講 |
| 讀的不是那一份設定檔 | `_config_file()` 是「**那個 `.py` 旁邊**的 `attach_variadic_tables.conf`」。腳本被複製到別處跑的話，conf 要跟著過去 |
| 資料夾開不出來 | 權限不足 —— 會看到 `開不出 …：Permission denied` |

四種會擋住它、而且**現在都講得出來**的情形：

| 看到什麼 | 怎麼修 |
|---|---|
| `這一支是不給參數叫起來的…但 import fa_helper 失敗` | 見下一段 |
| `找不到 script_utils。把那個資料夾放到 … 旁邊` | 把 `script_utils/` 放到那個 `.py` 旁邊，或填 `UTILS_PATH` |
| `script_utils 找到了（…），但 import 不起來：cannot import name 'jira_utils'` | 那份 `script_utils` 少了 `jira_utils.py`（它可能是為了別的腳本先佈上去的）|
| `那一份 script_utils 的 jira_utils 沒有 add_issue_attachment() —— 太舊了` | `add_issue_attachment()` 是後來才加的，換成和這個 branch 同一版 |

最後一種特別值得先問：import 得到不代表是夠新的那一份，不先檢查的話前面幾步全部
跑完、圖都畫好了，才在最後一步丟 `AttributeError`。

#### 先跑 `--selftest`

「跑不起來」的時候**第一件事**：在那台機器上、那個 `.py` 旁邊、用同一個 Python 跑

```bash
python attach_variadic_tables.py --selftest
```

它什麼都不跑、什麼都不碰，只把每一個可能擋住它的東西查一遍：

```
[v] python                   3.11.4｜/usr/bin/python3
[v] fa_helper                匯得到：/opt/pps2/fa_helper.py
[v] script_utils             /opt/pps2
[v]   jira_utils             /opt/pps2/script_utils/jira_utils.py
[v]   add_issue_attachment() 有
[v]   requests               2.31.0
[x]   parsing_VariadicTable.py /opt/pps2/log_script/parsing_VariadicTable.py
[v]   Pillow                 11.0.0
[v] 設定檔                     /opt/pps2/attach_variadic_tables.conf
[x]   Jira 的設定              還是範本值：JIRA_TOKEN

有 2 項沒過（上面 [x] 那幾行）。
```

回 0＝都過。**`--selftest` 在 host 模式下也認得**（它擋在分流之前）—— 不然在
「`fa_helper` 匯得到」的那台機器上就永遠跑不到它，而那正是最需要它的那一台。

host 模式啟動失敗的時候，同一份報告也會寫進 `boot.log`。

#### 「卡在 run：跑圖那一步沒跑成」

`boot.log`／`fa.log` 說這一句，表示 `attach_variadic_tables.py run` 回了 **2**（它回
**1** 是另一件事，見上面「卡在 run 的兩種」）。它回 2 只有四種原因，而**它自己都
印了診斷** —— 失敗的時候那幾行會往上送（最後 `CHILD_TAIL_ON_FAIL` 行，預設 20），
前面標著 `|`：

| 它說什麼 | 成因 | 怎麼修 |
|---|---|---|
| `一次都沒跑 —— 這份產物裡沒有這隻 log 要做的事` ＋ `沒有一列的 Pattern 對得上` | **最常見**：頁面上 `Pattern` 欄和這份 log 的 pattern name 對不上 | 改頁面那一格，或設定 `RUN_ALL_PATTERNS = true` 把篩選關掉 |
| `沒有命令列入口 / 認不得這些旗標 —— checkout 太舊` | 消費端那兩支太舊 | 更新 `add-log-info-tab` |
| `不收空的規則陣列 —— checkout 太舊` | 同上（`--rules []` 那個 commit）| 同上 |
| `讀不開 … / 不像 attach_variadic_tables.py get 的產物` | 第 3 步的產物壞了 | 看第 3 步自己的訊息 |

第一種的那幾行會直接把兩邊的值印出來（`頁面上寫的是：…`、`這份 log 的 '…'`），
所以一眼看得出是哪一邊要改。

#### `exit 2` 而且一行訊息都沒有

那條路是這樣的：那個系統**不給參數**把它叫起來 → `import fa_helper` 失敗 → 它
以為自己在命令列上跑 → 沒有 `--issue`／`--log` → **argparse 印一行 usage 到
stderr 然後 `exit 2`**，而那邊看不到 stderr。

最常見的成因：這一支和 `add_analysis_note.py` **不在同一個資料夾**，而
`fa_helper.py` 只在那一支旁邊（`sys.path[0]` 是「被叫起來的那個 `.py` 所在的
資料夾」，所以兩支的搜尋路徑不一樣）。

現在改成：

* `start()` 多找幾個地方 —— `HOST_MODULE_PATH`（新設定）、這個 `.py` 旁邊、
  **上一層**、工作目錄。
* 一個參數都沒有、而 `fa_helper` 又匯不到的時候**不走 argparse**，改印一段話：
  找過哪幾個資料夾、每一個有沒有那個檔、原因是什麼、怎麼修。
* `fa_helper.py` **在、但它自己匯不動**（它 import 了別的東西而那個東西不在）
  以前會被當成「不是 host 模式」而無聲地掉進命令列模式 —— 現在分得出來，而且
  把原話帶出來。
* 這幾行同時寫進 **`boot.log`**（`BOOT_LOG_NAME`）：`HOST_LOG_DIR` 底下，沒填
  就寫在那個 `.py` 旁邊。**只有出事的時候才寫**，所以平常不會長出這個檔。

所以下一次 `exit 2`，磁碟上一定留得下原因 —— 先看 `boot.log`。

### script_utils 放哪

和 `add_analysis_note.py` 同一套：**預設就是那個 `.py` 旁邊**，不是版控裡的
`../../scripts`。那個系統上的佈局是「腳本和 `script_utils` 擺在同一個資料夾」，所以
預設對準那一邊；在專案原樹裡跑的時候會自己多掛一條 `../../scripts`，兩條都掛，誰在
就用誰。找不到的時候講清楚要放哪：

```
找不到 script_utils。把那個資料夾放到 /opt/pps2/attach_variadic_tables.py 旁邊，
或填最上面的 UTILS_PATH（也可以寫在 attach_variadic_tables.conf 裡）。
```

**那兩支子行程不必跟著設定**：它們是用絕對路徑叫起來的，Python 會把那個檔案所在
的資料夾放在 `sys.path[0]`，所以「全部擠在同一個資料夾」這種佈署自己就成立 ——
實測過，`UTILS_PATH` 與 `SCRIPT_DIR` 兩行都空著照樣跑得完。

⚠️ **不要替子行程設 `PYTHONPATH`。** 看起來很順手（這一支已經知道 script_utils
在哪），但消費端那兩支的開頭是「先試 `from script_utils import logger`，失敗才
往上找自己的樹」—— 餵一個 script_utils 給它，那個 try 就會成功，於是往上找的那
一段不跑，而它還要 `from log_info import …`，那個只有它自己的樹裡才有。症狀是
消費端丟 `ModuleNotFoundError: log_info`，看起來像那個 branch 壞了。

### 憑證：整條流程只有一份設定檔

`attach_variadic_tables.conf`（範本是
[`attach_variadic_tables.conf.example`](attach_variadic_tables.conf.example)），放在
那支 `.py` 旁邊。收表那一步也在同一個檔案裡，所以 Confluence 與 Jira 兩組都填在
這一份——權杖只填一次、只 `chmod 600` 一次。

| 名字 | 哪一步要 |
|---|---|
| `PAGE_ID`／`CONFLUENCE_URL`／`CONFLUENCE_TOKEN` | 第 1 步「收表」（`--file` 離線時不需要）|
| `JIRA_URL`／`JIRA_TOKEN` | 最後一步「上傳」，**要寫入權限** |
| `VERIFY_SSL`／`TIMEOUT_SECONDS` | 兩邊共用 ⚠️ |
| `UTILS_PATH`／`SCRIPT_DIR` | 這台機器上的佈局 |
| `OUTPUT_JSON`／`INPUT_JSON` | 單獨跑 `get`／`run` 時那份中間 JSON 的檔名 |
| `HOST_*`／`SKIP_EXISTING`／`RUN_PNG_ONLY`／`RUN_ALL_PATTERNS`／`EMIT_*` | host 模式、上傳與 emit |

⚠️ `VERIFY_SSL` 與 `TIMEOUT_SECONDS` 這兩個名字**兩邊都認得**，所以會同時套用到
Jira 與 Confluence。要各給各的值就得分成兩份設定檔。

打錯的名字會被指出來（`'JIRA_TOKN' 不是這支看得懂的設定，跳過`），而
`CONFIG_PATH`（那是 `add_analysis_note.py` 的設定）會被安靜地跳過——兩支的設定檔
被接成同一個檔的時候不該為它喊。

優先序：三個 Confluence 的值**三個裡有任何一個填了**就整份傳下去，那一支自己
旁邊的 `attach_variadic_tables.conf` 就不讀了；都留空＝不傳，照舊讀它自己那一份。

### 本機怎麼驗

命令列模式（`fa_helper` 匯不到的時候）：

```bash
# 不真的傳，只看會傳什麼、照什麼順序
python attach_variadic_tables.py --issue FA-1234 --log run.log \
    --out-dir /tmp/try --script-dir <那兩支在哪> --no-upload

# 連 Confluence 都不連（拿存下來的 storage 檔）
python attach_variadic_tables.py --issue FA-1234 --log run.log \
    --out-dir /tmp/try --file page.xml --no-upload
```

要連 host 模式那一段（`fa.payload()` / `fa.emit()`）一起驗，照
`add_analysis_note.py` 那一套放一份假的 `fa_helper`：

```bash
mkdir /tmp/try && cd /tmp/try
cp .../attach_variadic_tables.py .
cp .../n8n/samples/fa_helper_fake.py ./fa_helper.py   # 改裡面的 LOG_NAME
cp .../your.log .
ln -s .../scripts .                                      # 讓那兩支也找得到
# attach_variadic_tables.conf 裡填 UTILS_PATH / SCRIPT_DIR 與 Jira
python attach_variadic_tables.py                         # 一個參數都不給
```

訊息會印成 `FA-LOG | …`、`fa.emit()` 收到的會寫進 `emitted.txt`。

### 參數（命令列模式才有）

| | |
|---|---|
| `--issue` / `--log` | 單號與 log（host 模式向 `fa_helper` 要）|
| `--out-dir` | 這一次的東西放哪（預設看 `HOST_LOG_DIR`）|
| `--script-dir` | 消費端那兩支在哪 |
| `--page` / `--file` | 轉給收表那一步（`--file` 是離線解析，不連 Confluence）|
| `--selftest` | 把每一個可能擋住它的東西查一遍並印出來，什麼都不跑。**host 模式也認得** |
| `--no-upload` | 跑完就停，不真的傳 —— 只把會傳什麼、照什麼順序印出來。這時**不檢查 Jira 的設定**（它根本不碰 Jira）|
| `-v` | 連 DEBUG 也印 |

### 退出碼

| | |
|---|---|
| 0 | 都傳上去了 |
| 1 | 跑完了，但有事情沒做成（幾張傳不上去、或某張表在這份 log 裡沒有圖）|
| 2 | 根本沒跑成（設定還是範本值、log 不是檔案、收表或跑圖整個沒跑起來、清單讀不開）|

### 從 n8n／CI 一次跑好幾筆

**非 0 會讓整串停下來** —— n8n 的 Execute Command、CI 的 step、`set -e` 的 shell
一律把非 0 當失敗。而這幾支的非 0 有一半是「跑完了但不完整」（某張表在這份 log
裡沒有圖、某一張傳不上去），不是「爆了」，後面那幾筆和它一點關係也沒有。

```bash
python attach_variadic_tables.py --issue FA-1234 --log run.log --exit-zero
```

`--exit-zero`（或設定檔的 `EXIT_ZERO_ALWAYS = true`）：**退出碼一律 0**，而且
**stdout 會印出一行 JSON** —— 判斷改讀它：

```json
{"run": "20261223-153919-FA-1234", "code": 0, "stage": "", "issue": "FA-1234",
 "log": "/…/run.log", "dir": "/…/20261223/153919-FA-1234",
 "uploaded": ["VariadicTable_Device_Check.png", "…"], "skipped": [],
 "failed": [], "missing": [], "attached": ["…"], "secs": 1.2,
 "emit": "- [^VariadicTable_Device_Check.png]\n!…!"}
```

| 要判斷什麼 | 讀哪一個 |
|---|---|
| 這一筆成不成 | `code`（0／1／2，意思同上表）|
| 卡在哪一步 | `stage`：`config`／`log`／`copy`／`get`／`run`／`manifest`／`upload` |
| 票上有哪幾張、什麼順序 | `attached` |
| 哪幾張沒傳上去 | `failed` |
| 哪幾張在規則頁上有、但這份 log 裡沒有 | `missing` |
| 要貼到票上的那一段 | `emit` |
| 這一次的檔案在哪 | `dir`（裡面有 `run.log`）|

**`emit` 兩種模式都會組**。命令列模式沒有 `fa_helper`，所以 `fa.emit()` 不會發生
—— 但從 n8n 叫起來的人一樣需要那段文字（他要自己貼上去），所以它在 JSON 裡。

**stdout 只有那一行 JSON**，所有訊息都走 stderr（`script-envelope`：stdout 是結果
通道），所以可以直接 `json.loads` 整個 stdout，不必濾訊息。

只要 JSON、不要動退出碼的話用 `--result-json <檔案或 ->`。

⚠️ 打開 `--exit-zero` 就**一定要讀 JSON** —— 連「設定錯」「圖一張都沒有」「全部
傳不上去」都會回 0，不讀的話失敗會變成完全沒有人知道。
