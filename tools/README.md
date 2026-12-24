# tools/ —— Confluence 規則 log 分析工具

這一組腳本在命令列上手動執行，**不是建置步驟**，也**不在 Qt 那條呼叫管線上**。
不執行它們，專案照樣建置得起來、功能照樣跑。功能腳本（Qt 會呼叫的那些）在
[`scripts/`](../scripts/)，和這裡是兩回事。

這份文件講怎麼用。設計理由寫在各支腳本的檔頭。

---

## 1. 一個檔案，四步

從 Confluence 上的規則表格、加上一份 log，到一段可以貼進票裡的文字。
**兩個輸入各自先變成一份 JSON，再合起來分析** —— 這是預設的跑法：

```bash
python tools/add_analysis_note.py mylog.log        # 四步跑完
```

| 步 | 做什麼 | 輸入 → 輸出 | 單獨跑 |
|---|---|---|---|
| 1 | 把一份 log 切成五段 | log → `01_log.json` | `add_analysis_note.py log` |
| 2 | 走頁面階層，把規則表格收下來 | Confluence → `02_rules.json` | `add_analysis_note.py rules` |
| 3 | 兩份 JSON 合起來分析（呼叫 AI） | `01_log.json` + `02_rules.json` → `03_report.json` | `add_analysis_note.py report` |
| 4 | 把報告排成一段可以往別處貼的文字 | `03_report.json` → `04_note.txt` | `add_analysis_note.py note` |

```
      mylog.log                    Confluence
          │                             │
          ▼                             ▼
      （第 1 步）                   （第 2 步）
          │                             │
          ▼                             ▼
    01_log.json ────┐           ┌──  02_rules.json
                    ▼           ▼
                   （第 3 步，問 AI）
                           │
                           ▼
                    03_report.json
                           │
                           ▼
                      （第 4 步）
                           │
                           ▼
                      04_note.txt
```

全部在 [`add_analysis_note.py`](add_analysis_note.py) 這一個檔案裡 —— **編輯的檔案
就是上傳的檔案**，沒有建置步驟。檔案裡用橫幅分成幾段，由上而下是：設定區 → 外部
設定檔 → script_utils 掛載 → host 轉接 → 第 1～4 步 → 流程驅動 → 命令列。

`tools/` 底下其餘幾個和這條流程無關。Variadic Table 那條自成一組，**一個檔案
四種跑法**（[`attach_variadic_tables.py`](attach_variadic_tables.py)）：
`get` 收表（[§8](#8-收表attach_variadic_tablespy-get)）、
`run` 跑圖（[§9](#9-跑圖attach_variadic_tablespy-run)）、
`both` 兩步跑完（[§10](#10-兩步跑完attach_variadic_tablespy-both)）、
不給子指令＝那個 FA 系統上跑的七步，把圖掛到票上
（[§11](#11-掛到票上attach_variadic_tablespy)）。
其餘兩個：[`make_app_icon.py`](make_app_icon.py) 是圖示產生器，
[`test.log`](test.log) 是範例 log。

### 訊息走 stderr，產出走 stdout

每一支的診斷、警告、進度都交給 [`script_utils/logger.py`](../scripts/script_utils/logger.py)
—— 專案裡唯一設定 logging 的地方，格式和 `scripts/` 底下所有程式、和 Qt 端的
debug console 對齊：

```
[2026-12-10 10:14:00.566] [ PY INFO  ] === 1/4 讀 log ===
[2026-12-10 10:14:00.568] [ PY INFO  ] 解析     : 51 行，五段完整，找到 21 個欄位
[2026-12-10 10:14:00.594] [ PY WARN  ] 路徑 v1.0 / validation 走不下去：「v1.0」底下沒有「validation」
[2026-12-10 10:14:00.596] [ PY ERROR ] 第 2 步（收規則）失敗，回傳值 2 —— 停在這裡
```

**那些全部走 stderr。stdout 只留給產出**，一行診斷都不混進去
（openspec/specs/script-envelope 的「輸出通道分離」）：

| 走 stdout 的 | |
|---|---|
| 第 3 步 | 沒帶 `-o` 時的 `03_report.json`、`--facts` 的 JSON、`--dry-run` 的 prompt |
| 第 2 步 | `-o` 和設定區的 `OUTPUT_JSON` 都沒有（或寫檔失敗）時的 `02_rules.json` |
| 第 4 步 | 要貼的那一段文字 |
| 第 1 步 | 切段摘要、`--json` 的那一份 |
| 流程驅動那一段 | 自己什麼都不印 —— 它的 stdout 完全空的，產出都在檔案裡 |

所以這樣是安全的，不會有半行訊息跑進去：

```bash
python tools/add_analysis_note.py report mylog.log --facts > facts.json
python tools/add_analysis_note.py note 03_report.json > 04_note.txt
```

`-v`（每一支都有）連 DEBUG 等級一起印，包含 `pps_log_utils` 自己那幾行：

```
[2026-12-10 10:14:11.958] [ PY DEBUG ] 解析 /…/mylog.log：51 行，完整，找到 21 個欄位
```

流程驅動那一段 的 `-v` 會往下傳給那三支。

> **底下的輸出範例都把 `[時間] [ PY INFO  ] ` 那個前綴省掉了**，只留訊息本身
> —— 不省的話每一行都多四十個字元，看的是同一件事。範例裡行首的 `⚠️` 代表
> 那一行實際上是 `[ PY WARN  ]`。

### 一個指令跑完：不給子指令

平常的跑法是一個 log 進去、一段可以貼的文字出來，中間四步不必自己接：

```bash
python tools/add_analysis_note.py mylog.log
```

```
log      : /…/mylog.log
產出     : /…/PPS2_0DevTool/tools

=== 1/4 讀 log ===
解析     : 51 行，五段完整，找到 21 個欄位
  第 2 層 APP Release Version : v1.0
  第 3 層 Category            : E27T
  第 4 層 Pattern Name        : PPS2_E27T_RDT
路徑     : validation / v1.0 / E27T / PPS2_E27T_RDT
寫出     : /…/tools/01_log.json

=== 2/4 收規則 ===
（rules "validation, v1.0, E27T, PPS2_E27T_RDT" 的輸出）

=== 3/4 分析 log ===
（report 子指令的 --log-json 01_log.json 的輸出）

=== 4/4 組貼上用的文字 ===
（第 4 步的輸出，也就是要貼的那一段）

四步都過了，產出：
  log JSON : /…/tools/01_log.json
  規則     : /…/tools/02_rules.json
  報告     : /…/tools/03_report.json
  貼上用   : /…/tools/04_note.txt
```

#### 去 Confluence 哪一條路徑，是 log 自己決定的

第一步解析完 log 之後，四層路徑就組好了：

| 層 | 從哪裡來 | 範例 |
|---|---|---|
| 第一層 | **固定**，設定區最上面的 `PATH_LEVEL_1` —— 產品那一頁 | `validation` |
| 第二層 | log 裡的 **APP Release Version** | `v1.0` |
| 第三層 | **Category** | `E27T` |
| 第四層 | **Pattern Name** | `PPS2_E27T_RDT` |

第三、四層來自判定那一行的**下一行**，格式是 `<category>, <sub-category> - <pattern name>`。中間那個 sub-category 記進 `info.pattern.sub_category`，但**不是**路徑的任何一層 —— 它和 pattern 名稱看起來常常一樣，可是那是兩個不同的東西（一個是歸在哪一組、一個是它自己的名字）。第四層取的是 ` - ` **後面**那一段。

所以同一支工具對不同的 log 會去收不同的規則 —— 規則跟著測項走，不跟著工具走。
二、三、四層各取解析結果 `info` 底下的哪一個欄位，寫在設定區的 `PATH_FIELDS`
（第一層不在這張表裡 —— 它是固定字串）：

```python
PATH_FIELDS = (
    ("pattern", "tool_version"),   # 第二層：APP Release Version
    ("pattern", "category"),       # 第三層：Category
    ("pattern", "name"),           # 第四層：Pattern Name
)
PATH_FIELD_LEVELS = (2, 3, 4)      # 上面那三個各是第幾層
```

那張表寫成設定而不是寫死：哪個欄位對應階層的哪一層，是「Confluence 上那棵樹
怎麼長的」的問題，不是解析 log 的問題。樹改了只要動這三行。

**缺值的時候**：

| | |
|---|---|
| log 裡沒有 APP Release Version | 第二層用 `PATH_LEVEL_2_WHEN_MISSING`（預設 `develop`）—— 還沒出版的 pattern 跑在那條分支上，那是正常狀況 |
| Category 或 Pattern Name 取不到 | **停**，回 `2`，並說哪一層缺了 —— 那兩個是「這份 log 是哪一個測項」的唯一依據，猜一個等於去收別人的規則 |

**Confluence 上那一頁不在的時候**（上面講的是 log 裡取不到值，這裡是頁面不存在）：

| 哪一層不在 | |
|---|---|
| 第一層（產品） | **停**，回 `1` |
| 第二層（版本） | **停**，回 `1` |
| 第三層（Category） | 只收前兩層的規則，**照樣分析**（收集腳本回 `1`，警告一句） |
| 第四層（Pattern Name） | 只收前三層的規則，照樣分析 |

**第二層是什麼，由 log 決定，決定好就不再改。** 有 APP Release Version 就用它、
沒有就用 `develop` —— 然後那一頁在 Confluence 上不存在就是停，不會再換一個名字
去試。「有 `v1.0` 這個版本但頁面還沒建」是要有人去建那一頁，不是悄悄去收別的
版本的規則。

第三、四層不在就不算錯：上層的通則本來就適用，而「這個測項還沒寫專屬規則」是
常態。哪幾層算「一定要有」寫在收集腳本的 `REQUIRED_DEPTH`（預設 `2`）。

截斷會印出來，不會變成「安靜地少收了幾頁」：

```
路徑 v1.0 / ssd / feat / nope：「v1.0 - ssd - feat」底下沒有「v1.0 - ssd - feat - nope」（第 4 層 nope）。那一層有：v1.0 - ssd - feat - p1、v1.0 - ssd - feat - p2 —— 第 4 層以下不收，只用前 3 層（v1.0 / ssd / feat）的規則。
```

要繞過這一段（驗規則、Confluence 的樹還沒長好）就用 `--path` 指一條，或把設定
區的 `COLLECT_ARGS` 改成 `["--all"]` 整棵收完。

| 它做的事 | |
|---|---|
| 第一步 | `pps_log_utils.parse_file(log, include_lines=True)` → `01_log.json`，並組出四層路徑 |
| 第二步 | `add_analysis_note.py rules "<四層路徑>" -o 02_rules.json` |
| 第三步 | `report 子指令的 --log-json 01_log.json --rules 02_rules.json -o 03_report.json` |
| 第四步 | `add_analysis_note.py note 03_report.json -o 04_note.txt` |
| 切段 | 第一步就切好了，第三步吃 `01_log.json`，**不會再讀一次 log** |
| 三支的輸出 | 照原樣流出來，不攔不改 —— 訊息和單獨跑那一支完全一樣 |

第一步在同一個行程裡做（它只是呼叫共用模組，沒有設定區也沒有全域狀態），後面
三步各開一個行程。

> **log 只解析一次。** 第一步那一份 JSON 既拿來組路徑，也直接交給第三步 ——
> 所以「決定去收哪些規則」和「送進 AI 的內容」看到的是同一份切段結果。各解析
> 一次的話，兩次之間沒有任何東西保證結果一樣，而不一樣的症狀是「路徑對、分析
> 的卻是別的東西」。

| 參數 | |
|---|---|
| `--out-dir DIR` | 四個產出寫到這裡。不給就是 `tools/`，也就是那三支腳本的預設位置 |
| `--skip-collect` | 不收規則，用產出資料夾裡現成的 `02_rules.json`（Confluence 連不上的時候） |
| `--phase pre\|main\|post` | 轉交給 第 3 步，指定判哪一段 |
| `--path "a, b, c, d"` | 不照 log 組路徑，直接用這一條（驗規則、或樹還沒長好時用） |
| `-v` / `--verbose` | 連 DEBUG 等級的訊息也印（一律 stderr）。會往下傳給那三支 |

| 回傳值 | |
|---|---|
| `0` | 四步都過了 |
| `1` | 某一步失敗。失敗的那一步自己已經印出原因，後面的步驟不跑 |
| `2` | 還沒開始就不成立（log 找不到或讀不了、`--out-dir` 建不出來、`--skip-collect` 但沒有 `02_rules.json`、log 裡沒有 Category／Pattern Name） |

收集腳本回 `1` 是「有格式問題但 JSON 照產」—— 那個照跑，只是把警告再喊一次；
回 `2` 是「什麼都沒產」，那就停。哪一步的哪個回傳值算過，寫在它設定區的 `STEPS`。

> **每一步開始前會先把自己的產出刪掉。** 不刪的話，那一步失敗時留在原地的是
> **上一次**的 `03_report.json`，而內容看不出來它是舊的 —— 不管是人還是下一步，
> 讀到的都是對不上這次 log 的東西。

> **後面三步是三個行程，不是把那三支 import 進來。** 那三支各有自己的設定區、
> argparse 和全域狀態（第 3 步 在同一個行程裡只載一次規則），串成
> 一個行程要嘛複製它們的 `main()`、要嘛去動它們的全域變數 —— 兩種都會讓
> 「單獨跑」和「串起來跑」慢慢長出差異，而那種差異只在出事的時候才被發現。

### 以前是打包出來的，現在不是

這個檔案曾經是 打包器 把六支來源（第 2 步、第 3 步、
第 4 步、流程驅動那一段、host 轉接那一段、第 1 步）打包出來的產生物 ——
每一支的原始碼存成一個字串，執行時各自 `exec` 進自己的模組命名空間。那是為了
「只收一個 .py」的系統，而分成六支是為了一步一步測。

兩件事都已經不需要了，所以**六支合併成這一個檔案，打包器刪掉**：

* 一步一步測還在 —— 靠的是四個子指令和四個產物 JSON，不是檔案分開
* 編輯的檔案就是上傳的檔案，沒有「產生物不要手改」這個陷阱
* traceback 指到真的行號（以前是 `exec` 進來的字串，行號對不上）
* 重複的定義只剩一份（`CODE_FENCE_OPEN` 以前有兩份，改一邊另一邊會安靜地不一致）

合併之前先把撞名清掉：383 個模組層級的名字裡有 8 個撞在一起，其中 `main`（四支
都叫這個）和 `REPORT_JSON`（一邊是「寫到哪」、一邊是「從哪讀」）**意思不一樣**，
已經拆成 `main_rules` / `main_report` / `main_note` / `main_all` / `main_log` 和
`REPORT_OUT` / `REPORT_IN`。其餘 6 個的定義逐字相同，接起來只是把同一個值再寫
一次。

> 流程那一層保留了一道間接：`COLLECT_SCRIPT = "get_rules.py"` 這幾個設定現在只是
> `_ENTRY_BY_SCRIPT` 的鍵，不是還存在的檔案。留著是因為每一步的回傳值語意都掛在
> `STEPS` 表上（收規則回 1 是「有格式問題但照產」、回 2 是「什麼都沒產」），改成
> 直接呼叫就得把那一套重寫一遍。

| 檔案 | 是什麼 |
|---|---|
| `01_log.json` | 切好段的 log（見 4.8）。產生物，不進 git 的話自己加到 `.gitignore` |
| `02_rules.json` | 收下來的規則。產生物，**不進 git**（見第 7 節） |
| `03_report.json` | 一次分析的結果（見 4.4）。只有給了 `-o` 才會產生。產生物，**不進 git** |
| `04_note.txt` | 流程驅動那一段 第三步寫出來的那段文字（就是要貼的內容）。產生物，**不進 git** |
| [`test.log`](test.log) | 範例 log，不給 log 來源時分析的就是它。**它沒有階段邊界**，所以現在直接跑它會被擋下（見 4.6） |
| [`samples/`](samples) | 六份真實版面的 log，用來驗切段：`sample_pass`、`sample_fail`（main 判定 FAIL）、`sample_pre_fail`（pre 就 FAIL，整段沒有 main）、`sample_post_fail`（main PASS，post 的 Create Server Result FAIL）、`sample_partial`（段落之間有一行誰都不屬於）、`sample_truncated`（檔案斷在 main） |
| [`samples/example_page.md`](samples/example_page.md) | **「額外資訊表格怎麼填」的範例集** —— 14 個例子，每個都有：log 的內容、表格長什麼樣、預期的 04_note.txt、以及為什麼要那樣寫。想知道某種需求怎麼表達就翻這一份 |
| [`samples/add_analysis_note.conf.example`](samples/add_analysis_note.conf.example) | **外部設定檔的範本** —— 複製到 `add_analysis_note.py` 旁邊、改名成 `add_analysis_note.conf`、填值、`chmod 600`。憑證就不必填進那個大家都讀得到的 .py 裡（見「憑證不要填在單一檔裡」）|
| [`samples/make_example_page.py`](samples/make_example_page.py) | 上面那份的產生器。範例集**不是手寫的**，是真的跑一次這條工具鏈產出來的（`parse_rules()` → `_render_rows()` → `build_text()`），所以和實際輸出一定一致。改範例改這一支，然後 `python tools/samples/make_example_page.py` |

### 搬到別的系統上跑：host 模式

有一種環境只會跑 `python add_analysis_note.py`，**一個參數都不給**，而且

| 那邊 | 這邊原本 |
|---|---|
| log 路徑向 `fa.log_file()` 要 | `sys.argv[1]` |
| 訊息交給 `fa.log(訊息)`，**只有一種等級** | `logger.info/warn/error/debug` → stderr |
| 結果交給 `fa.emit(文字)` | `print` → stdout |

轉接寫在 host 轉接那一段，跟著打包進單一檔。**流程那四步一行都沒
有改**，判斷依據是「`fa_helper` 匯不匯入得到」：

```
匯入得到  → host 模式：不看 argv，照上面那三條轉接
匯入不到  → 本機：照原本的命令列流程（python add_analysis_note.py mylog.log …）
```

同一個檔案兩種環境，所以前面三步在本機就能測，不必為了試一行改動上傳一次。

**logger 是從 `sys.modules` 頂掉的**，不是去改那四支的 import —— `script_utils`
底下的 `confluence_utils` 與 `ai_utils` 也會自己 log，換模組是唯一一個每個地方
都生效的做法。換掉的時機在那四支被 exec **之前**：它們寫的是
`from script_utils import logger`，import 當下就把名字綁死了。

那個系統只有一種等級，所以每一行前面會補等級名（`[INFO ]`、`[WARN ]`、
`[ERROR]`、`[DEBUG]`），不然 DEBUG 和 ERROR 在它的畫面上長得一樣。DEBUG 預設
不送（`HOST_VERBOSE = False`）。

**四個產物不寫在腳本旁邊**，預設每一次跑開一個臨時資料夾（`HOST_OUT_DIR = ""`）。
那個系統上的腳本資料夾可能是唯讀的，而且同一支可能同時跑好幾個單號 —— 共用一個
資料夾的話，每一步都會先刪掉舊檔再寫，兩個單號會互相蓋掉對方的 `02_rules.json`，
而且沒有人會喊。跑完那個資料夾**留著**並把路徑 log 出來（`CLEAN_UP = False`）：
出事的時候那四個檔案是唯一的線索。

| 流程回傳 | `04_note.txt` | 行程回傳 | `fa.emit` |
|---|---|---|---|
| 0 | 有 | 0 | 那段文字 |
| 0 | 沒有／讀不到 | 1 | 看 `HOST_EMIT_ON_FAIL` |
| 非 0 | — | 原值 | 看 `HOST_EMIT_ON_FAIL` |

#### 失敗的時候要不要貼到票上：`HOST_EMIT_ON_FAIL`

| 值 | 行為 |
|---|---|
| **`"ai"`**（預設）| **只有 AI 那一類的失敗才 emit** —— 沒回應、逾時、prompt 太長（413）、限流、端點或金鑰不對。其餘一律不 emit，只回非 0 |
| `"always"` | 任何失敗都 emit |
| `"never"` | 一律不 emit |

舊的 `true`／`false` 照樣收：`true` 等於 `"always"`、`false` 等於 `"never"`。

**為什麼預設不是全部都 emit**：收不到規則頁、路徑走不到、404 這一類，原因現在
全都在 [`run.log`](#出事之後要去哪裡看落地的那一份-log) 裡 —— 請求那一行、那一層
有哪些頁面、404 的四種成因都印了。把它貼到票上只是讓看票的人讀一段他幫不上忙
的訊息。AI 那一類不一樣：它是「這次分析沒做成」，而等著看分析的人就在票上。

不 emit 的時候會留一行 INFO 並指出 `run.log` 的路徑：

```
[INFO ] [20261219-210041-FA-1234] 這一次不 emit（HOST_EMIT_ON_FAIL = 'ai'）
                                   —— 原因看 var/20261219/210041-FA-1234/run.log。
```

真的 emit 的時候，內容不是一句固定的「分析失敗」，而是帶**這一次真正的 ERROR
那幾行**（最後 5 行，`FAIL_TEMPLATE` 排版）：

```
分析失敗（回傳 1）
AI 呼叫失敗（AI_413）：prompt 太長，AI 服務拒收（413）
第 3 步（分析 log）失敗，回傳值 1 —— 停在這裡，後面的步驟不跑。
```

**怎麼分辨是不是 AI 失敗**：第 3 步撞到 `ai_utils.AiError` 時呼叫
`note_ai_failure()` 記一筆，host 那一層問那一筆有沒有東西。不是去掃 ERROR 那幾行
的中文字串 —— 訊息改一個字那種判斷就失效，而失效的方向是「該 emit 的沒 emit」，
不會有人發現。

> ⚠️ **`AI_FAIL_REPORT` 和這個設定會互相影響，而預設值下 AI 失敗根本走不到這裡。**
>
> `AI_FAIL_REPORT = True`（預設）時，AI 打不通會**照樣產出報告**（判定那一筆寫
> 「AI 分析失敗」）、回 0 —— 那是成功路徑，emit 的是正常的 `04_note.txt`。
> 所以票上看到的是一份 note，不是錯誤文字。
>
> `HOST_EMIT_ON_FAIL = "ai"` 蓋到的是 `AI_FAIL_REPORT = False` 的那條路：
> 那時 AI 失敗會直接回 1，錯誤文字才會貼上去。
>
> | `AI_FAIL_REPORT` | AI 打不通時票上看到 |
> |---|---|
> | `True`（預設）| 正常的 `04_note.txt`，判定寫「AI 分析失敗」 |
> | `False` | 錯誤文字（因為 `HOST_EMIT_ON_FAIL = "ai"`）|

`fa.emit()` 之前會把 `sys.stdout` **換回來** —— host 模式下 stdout 被導去
`fa.log()`（第 4 步會 `print` 那段文字，丟掉的話出事時連它
組出什麼都看不到），而那個系統的 `emit()` 可能自己就是往 stdout 寫。

單號（`fa.issue_key()`）目前**只被 log**：流程裡還沒有需要它的地方。

**本機要驗 host 模式**，放一份同名的假 `fa_helper` 就行 —— 判斷依據只有「匯不
匯入得到」：

```bash
mkdir /tmp/try && cd /tmp/try
cp …/tools/add_analysis_note.py .
cp …/tools/samples/fa_helper_fake.py ./fa_helper.py
cp …/tools/samples/sample_pass.log .
ln -s …/scripts/script_utils .
python add_analysis_note.py                 # 沒有參數，和那個系統一樣
```

訊息會印成 `FA-LOG | …`、結果印成 `FA-EMIT | …` 並寫進 `emitted.txt`。
[`samples/fa_helper_fake.py`](samples/fa_helper_fake.py) 的檔頭也寫了同一段。
**不要把它留在那個系統的 import 路徑上** —— 名字一樣會蓋掉真的那一份，而症狀
是「跑得很順但結果沒送出去」。

最上面的設定區可以調 `HOST_OUT_DIR`、`HOST_VERBOSE`、`HOST_EMIT_ON_FAIL`、
`HOST_LOG_DIR`、`HOST_FILE_VERBOSE`；`HOST_MODULE`、`CLEAN_UP`、
`FAIL_TEXT`、`LEVEL_MARKS` 在 host 轉接那一段 的對接區。

### 憑證和那台機器的設定：旁邊的 `add_analysis_note.conf`

那個系統上的 `add_analysis_note.py` 多半是大家都讀得到的，而且上傳過去的那一份還躺在它的
資料庫和備份裡 —— `chmod` 磁碟上那一份也管不到那一層。所以把值**移出檔案**：

```
add_analysis_note.py        ← 大家讀得到，裡面沒有值
add_analysis_note.conf      ← chmod 600，只有跑它的那個帳號讀得到
script_utils/
```

設定檔長這樣（`#` 開頭是註解，整行刪掉就是「用設定區的值」）：

```
# Confluence：去哪裡找那幾頁
CONFLUENCE_URL   = https://wiki.example.com
CONFLUENCE_TOKEN = 你的 Confluence PAT
SPACE_KEY        = ENG
PATH_LEVEL_1     = validation
REQUIRED_DEPTH   = 2

# AI
AI_CONNECTION    = openai:https://你的端點/api/external/v1/chat:你的shareCode
AI_API_KEY       = 你的 key

# 那台機器自己的
HOST_LOG_DIR     = /var/log/add_analysis_note
HOST_VERBOSE     = false
```

```bash
chmod 600 add_analysis_note.conf
```

**優先序：設定檔 → 設定區。** 所以設定區照樣可以填，設定檔不在的時候就是它說了
算 —— 本機試跑不必為了它多準備一個檔案。

完整的清單在 [`samples/add_analysis_note.conf.example`](samples/add_analysis_note.conf.example)，
每一個都附了說明。認得的名字分三組：

| 組 | 名字 |
|---|---|
| Confluence 要去哪裡找那幾頁 | `CONFLUENCE_URL`、`CONFLUENCE_TOKEN`、`ROOT_PAGE`、`SPACE_KEY`、`PATH_LEVEL_1`、`PATH_LEVEL_2_WHEN_MISSING`、`TITLE_FORMAT`、`TITLE_JOIN`、`REQUIRED_DEPTH`、`NOTE_LINK_FORMAT` |
| AI | `AI_CONNECTION`、`AI_API_KEY`、`AI_FAIL_REPORT`、`MAIN_SECTIONS` |
| 那個系統上 | `HOST_OUT_DIR`、`HOST_LOG_DIR`、`HOST_VERBOSE`、`HOST_FILE_VERBOSE`、`HOST_EMIT_ON_FAIL` |

| | |
|---|---|
| 檔名／位置 | `add_analysis_note.py` 旁邊的 `add_analysis_note.conf`。要放別處就填最上面的 `CONFIG_PATH` |
| 格式 | 一行一個 `名字 = 值`，只切第一個 `=`。值裡有 `=`、`:`、`%` 都沒關係 |
| 前後空白 | 會被去掉。**要保留就用引號框起來**（成對的引號在 strip 之後才去掉），例如 `TITLE_JOIN = " / "` —— 不框的話 `" / "` 變成 `"/"`，每一層的標題就都對不上了 |
| 空值 | 等於沒設定，落回設定區（和 `get_env_var` 同一條規矩）|
| `AI_CONNECTION` | **整串寫在這裡**（`provider:端點:shareCode`）。shareCode 不另外設一個名字 —— 一件事只有一個地方可以改 |
| `TITLE_PREFIX_LEVELS` | **設定檔管不到**。它的值是 `{4: (2, 3)}` 這種巢狀結構，一行一個「名字 = 值」表達不了，硬塞只會變成另一套要學的小語法。它也是整組裡最少動的一個 —— 要改就改設定區 |

**值會轉成該有的型別**，不是一律當字串：

| 型別 | 哪幾個 | 收什麼 |
|---|---|---|
| 整數 | `REQUIRED_DEPTH` | `2` |
| 真假 | `AI_FAIL_REPORT`、`HOST_VERBOSE`、`HOST_FILE_VERBOSE` | `true`／`false`，也收 `yes`／`no`、`on`／`off`、`1`／`0` |
| 三選一 | `HOST_EMIT_ON_FAIL` | `ai`（預設）／`always`／`never`，也收舊的 `true`／`false` |
| 一串 | `MAIN_SECTIONS` | 逗號隔開，例如 `front_info, main` |
| 字串 | 其餘 | 原樣 |

> 為什麼要轉：**非空字串一律是真**。不轉的話 `HOST_VERBOSE = false` 會變成
> 「開著」，DEBUG 全部灌到那個系統的畫面上，而且不會有任何一行警告。
> `REQUIRED_DEPTH` 更直接 —— `"2" > 1` 是 `TypeError`，炸的地方離設定檔很遠。

喊話的情形（都走 stderr，所以在 `run.log` 裡看不到，命令列下才看得見）：

* 檔案**不在** —— 不喊，那不是錯誤，是「我沒要用它」。
* 檔案在、**讀不到** —— 喊一聲並退回設定區。不靜靜退回的理由：那會拿著
  `PUT_YOUR_...` 去打 API，症狀是一個看不懂的 401。
* 同群組／其他人也**讀得到** —— 喊一聲。放寬權限等於白搬一趟。
* 某一行**沒有 `=`**、或名字**不認得** —— 各喊一聲，那一行略過，其餘照吃。
  （打錯名字不會悄悄沒效果。）
* 值的**型別轉不過去**（`HOST_VERBOSE = 開`、`REQUIRED_DEPTH = 兩層`）—— 喊一聲，
  **那一個**退回設定區的值，其餘照吃。

> 不用 `configparser`：它預設把值裡的 `%` 當插值語法，而 API key 裡有 `%` 一點都
> 不稀奇 —— 那會變成一個看不懂的 `InterpolationSyntaxError`。也不用 JSON：這個檔
> 是手打的，JSON 的引號和逗號只會讓人打錯。

⚠️ 這件事解決的是「同事隨手 `cat` 就看到」。**它擋不住能用那個帳號執行程式的人**
—— 腳本自己要讀得到，所以那個身分一定讀得到。真要連執行者都擋，得把呼叫
Confluence／AI 那一段搬到另一台機器的服務去，那是另一個題目。

### 出事之後要去哪裡看：落地的那一份 log

那個系統的 `fa_helper.log()` 把訊息送到哪、留多久是它的事，而且**所有單號的訊息
混在一起**。所以 host 模式自己也留一份。填一個 `HOST_LOG_DIR` 就會長成這樣：

```
/var/log/add_analysis_note/
└── 20261219/                      ← 第一層：日期
    ├── runs.jsonl                 ← 這一天每一次執行各一行
    ├── 104233-FA-1234/            ← 第二層：時間-單號
    │   ├── run.log                ← 這一次的訊息全文（DEBUG 全開）
    │   ├── 01_log.json
    │   ├── 02_rules.json
    │   ├── 03_report.json
    │   └── 04_note.txt
    └── 110512-FA-1235/
        └── …
```

**run id 是兩邊唯一的橋。** 那個系統的畫面上，每一行訊息都帶著它：

```
[INFO ] [20261219-104233-FA-1234] === 2/4 收規則 ===
```

中括號裡那個字串**就是磁碟上資料夾的路徑**（`20261219/104233-FA-1234`）。看到
任何一行訊息，就知道去哪裡找那一次的檔案。

| 要查什麼 | 怎麼查 |
|---|---|
| 剛才那一次 | `ls -t /var/log/add_analysis_note/*/ \| head` —— 時間在名字前面，最新的排最前 |
| 某一個單號 | `ls -d /var/log/add_analysis_note/*/*FA-1234*` —— 跨幾天跑過都列得出來 |
| 今天哪幾次失敗 | `grep '"code": 1' /var/log/add_analysis_note/20261219/runs.jsonl` |
| 哪些是 AI 逾時 | `cat /var/log/add_analysis_note/*/runs.jsonl \| grep AI-FAILED` |

`runs.jsonl` 一行是一個 JSON 物件（JSON Lines），附加寫入所以兩次執行同時結束
也不會切掉對方：

```json
{"run": "20261219-104233-FA-1234", "start": "2026-12-19T10:42:33", "secs": 12.4, "issue": "FA-1234", "log": "/data/logs/E21T_run.log", "code": 0, "dir": "/var/log/add_analysis_note/20261219/104233-FA-1234", "section": "main", "test_result": "FAIL", "case_id": "CASE-003", "extracts": 3}
```

`section` 之後那幾個欄位是從 `03_report.json` 挖的，分析那一步就失敗的話就沒有 ——
那一行**照樣會寫**，因為「這一次失敗了」正是要查的事。

#### 兩路分開：畫面乾淨、檔案齊全

| | 那個系統的畫面 | `run.log` |
|---|---|---|
| 等級 | `HOST_VERBOSE`（預設只有 INFO 以上） | `HOST_FILE_VERBOSE`（預設 DEBUG 全開） |
| 內容 | 所有單號混在一起 | 只有這一次 |
| 留多久 | 那個系統決定 | 一直留著（這支不刪，見下） |

分開的理由：那個系統只有一種等級，DEBUG 全送會把畫面淹掉 —— 所以 `HOST_VERBOSE`
實務上永遠是 `False`。但出事時要看的正是 DEBUG 等級的東西：

* **prompt 全文** —— AI 當時看到的全部（那一段 log、額外資訊清單、案例清單）
* **AI 的原始回覆** —— 重問時被擋下來的那一份也留得住，所以「AI 回了什麼」和
  「程式為什麼不收」對得起來
* **shareCode** —— 全值，用來確認是不是換了一組

⚠️ `CONFLUENCE_TOKEN` 與 `AI_API_KEY` **不會**進 log（本來就沒有任何一行印它們）。
`run.log` 落在磁碟上，比畫面留存得久 —— 加訊息的時候別把這兩個寫進去。

#### 幾個細節

* **撞名會讓路**：同一個單號在同一秒跑兩次，第二次的資料夾是 `104233-FA-1234-2`，
  run id 跟著變成 `20261219-104233-FA-1234-2`。不讓路的話第二次會先刪掉第一次的
  產物再寫（每一步都先清），兩次都還在但兩次都讀不懂。
* **開檔之前的訊息也留得住**：單號、產物路徑那幾行在資料夾開出來之前就印了，
  程式先收著，開好之後補寫進去。
* **舊的 log 這支不刪**：磁碟會一直長（一次大約幾十 KB 到幾 MB，prompt 全文佔
  大宗）。要清的話交給外面的 logrotate 或一行 cron —— 第一層就是日期，所以刪一
  整天只要刪一個資料夾：

  ```bash
  find /var/log/add_analysis_note -maxdepth 1 -type d -name '2*' -mtime +30 -exec rm -rf {} +
  ```
* **命令列模式完全不受影響**：`fa_helper` 匯入不到時這一整套都不會啟動，訊息照舊
  走 stderr，不會多出 `run.log` 或 `runs.jsonl`。

---

## 2. 先裝 requests

第 2 步 和 第 3 步 都要連 REST API。
不裝的症狀是一句明確的錯誤，不是奇怪的行為：

```bash
pip install requests
```

```
AI 呼叫失敗（AI_ERROR）：缺少 requests 套件，無法呼叫 REST API。
```

第 4 步 只讀本機檔案，不需要 `requests`。收集腳本的 `--file`
（解析存下來的 storage 檔）也不需要 —— 那是唯一的離線模式。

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
> 收集腳本以 `[ PY WARN  ]` 印上面那行並回傳 `1`，而分析會「有格式問題但照跑」。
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
| 超連結 | **留得下來**，換成 Jira 的寫法（見下一節） |
| 進 prompt 嗎 | **不會** |
| 進 JSON 嗎 | 會，`"notes": [{"text", "source"}]` |
| 進最後的報告嗎 | **會**，`[測項說明]` 區塊 |

分析結果長這樣：

```
log 分析結果（test.log）
規則來源：/Users/.../tools/02_rules.json

[測項說明]
  本測項是一個測試 device 是否正常運作的基本功能測試。

[額外資訊] 1 筆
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

#### 說明裡的超連結：換成 Jira 的 `[顯示文字|網址]`

Confluence 上把 `Example` 連到 `http://www.google.com`，報告上會是：

```
*測項說明*
* 本測項請參考 [Example|http://www.google.com] 的第三節。
```

貼進 Jira 的 comment 就是一個點得到的連結。要換成別的寫法（或根本不要換）改
收集腳本設定區的 `NOTE_LINK_FORMAT`，填 `""` 就只留顯示文字、網址丟掉。

六種寫法各自的結果：

| Confluence 上怎麼寫 | 報告上是什麼 |
|---|---|
| 一般的外部連結 | `[Example\|http://www.google.com]` |
| 相對路徑（站內貼的 `/display/...`） | 補上站台根網址再包起來 |
| 把網址直接貼上去（顯示文字就是網址） | 裸網址，不包 —— `[網址\|網址]` 只是把同一串字印兩次，而 Jira 本來就會把裸網址變成連結 |
| 內部頁面連結（`<ac:link>`），**有**寫空間 | `[E27T 規格\|.../display/ENG/E27T+規格]` |
| 內部頁面連結，**沒有**寫空間 | 只留顯示文字 —— 那種連結指的是「當頁所在的空間」，而這支腳本抓內文沒拿到當頁的空間，用設定區的 `SPACE_KEY` 去湊會在跨空間的頁面上拼出一個看起來正常的死連結 |
| 同一頁裡的錨點（`#section3`） | 只留顯示文字 —— 離開那一頁就沒有意義 |

⚠️ 顯示文字裡**不要有 `|` 或 `]`**：Jira 的連結會從那個字斷掉。腳本照樣寫出去
（悄悄改掉人家寫的字更糟），但會留一筆 warn。

⚠️ 這件事**只有測項說明有**。案例表的「根本原因」「處理方式」那些格子裡的連結
仍然只留顯示文字 —— 那幾欄會原樣進 prompt，而 prompt 不該出現 Jira 的標記。
只有「JIRA 連結」那一欄取的是網址本身。

> **缺一欄不會報錯，這是最危險的一種壞法。** 少一欄會讓後面的值整排往左移，
> `輸出` 被當成 `輸出條件`，然後產出一份看起來合理、實際上錯的 prompt。
> 所以腳本仍然檢查標頭，即使你已經規定過不准缺。

`輸出條件` 和 `輸出` 兩格裡可以放多筆，用 `1.` `2.` `3.` 分隔，**照編號配對**。
`輸出` 的 `0.` 是預設句子（所有條件都不成立時用那句）；`輸出條件` 整格空白時，
`輸出` 整格就是預設句子。


### 額外資訊那一張表怎麼填（兩個例子）

七欄各自在回答一個問題，順序就是 AI 做事的順序：

| 欄 | 它在回答 | 誰在讀 |
|---|---|---|
| `編號` | 哪幾列是同一條（編號相同＝同一條，續列留空＝同上） | 收集腳本 |
| `項目名稱` | 這一條叫什麼 —— AI 回的 `item` 要和它一字不差 | **程式**（對不上就重問） |
| `怎麼找` | 在**哪一行** | AI |
| `要取什麼` | 那一行裡的**哪一段**（起點、終點） | AI |
| `多筆處理` | 命中好幾次時要**幾筆** | AI |
| `輸出條件` | 有哪幾種情況要分 | AI（只回成立的編號） |
| `輸出` | 每一種情況**印什麼句子** | **程式**（句子的每一個字都來自這裡） |

`怎麼找`、`要取什麼`、`多筆處理` 這三欄程式完全不讀，原樣送進 prompt 給 AI 看
—— 所以它們要寫得像**對人的指示**，而不是關鍵字。

#### 例一：取一個值，取不到要有自己的句子

log 裡那一行：

```
[2026/11/19 19:37:19:118003(0000:00:00:001186)] [ MSG    ] Test Mode: Debug
```

那一列這樣填（在 Confluence 上是一列七格，這裡排成一欄一行好讀）：

```
編號      K-001
項目名稱  測試模式
怎麼找    找含 "Test Mode:" 的那一行
要取什麼  取 "Test Mode:" 冒號後面到行尾的字，前後空白去掉。不要帶行首的時間戳
          與 [ MSG ]，也不要把 "Test Mode:" 本身帶進來
多筆處理  只取第一個
輸出條件  1. 這一條一次都沒命中。
輸出      0. 目前的 Test Mode: <取到的內容>
          1. 找不到 Test Mode
```

跑出來：

| log 裡的情形 | `value` | 貼出來 |
|---|---|---|
| 有那一行 | `Debug` | `* 目前的 Test Mode: Debug` |
| 整份 log 都沒有 | （空的） | `* 找不到 Test Mode` |

兩件事值得解釋：

**為什麼要在 `要取什麼` 裡講「不要帶時間戳」。** 取到的值會被程式拿去跟 log 原文
比對，比不到就要求 AI 重答。問題是下面三個答案**都是 log 裡真實存在的字串**，
三個都會通過比對：

| `要取什麼` 寫成 | AI 可能回 | 貼出來的句子 |
|---|---|---|
| 取冒號後面到行尾 | `Debug` | 目前的 Test Mode: Debug ✓ |
| 取測試模式（沒寫界線） | `Test Mode: Debug` | 目前的 Test Mode: Test Mode: Debug |
| 取那一行 | `[2026/11/19 19:37:19:118003(…)] [ MSG    ] Test Mode: Debug` | 整行含時間戳都進句子 |

所以 `要取什麼` 不是在說「要取哪個資訊」（那是 `項目名稱` 的事），是在說**起點和
終點**。這份 log 每一行都有時間戳和 level，界線沒寫清楚最常見的壞法就是把它們一
起帶進句子。

**為什麼「沒命中」要自己寫一條 `1.`。** 一次都沒命中而且沒有任何條件在講這件事
的時候，程式用的是內建樣板 `MISSING_TEMPLATE`（預設 `未找到`），印出來是
`* 測試模式: 未找到` —— 項目名稱那一段是 `EXTRACT_ITEM` 加的，所以這句樣板不必
自己再放一次 `<項目名稱>`。想要自己的措辭（`找不到 Test Mode`）就得寫一條條件說
「這一條一次都沒命中」，AI 判到它成立就回那個編號。

> `0.` 是**預設句子**（所有條件都不成立時那一句），一定要有。自動編號清單從 1
> 開始、表達不出 0，所以 `0.` 要手打。

#### 例二：同一行取兩個值

log 裡那一行：

```
[2026/11/19 19:37:20:445120(0000:00:00:002513)] [ MSG    ] Find the 'test.csv' from '/tmp/test'
```

```
編號      K-002
項目名稱  測試檔案
怎麼找    找含 "Find the" 且含 "from" 的那一行
要取什麼  取兩個值，依這個順序：1) 第一個單引號裡的檔名 2) "from" 後面單引號裡的
          路徑。單引號本身不要帶進來
多筆處理  只取第一個
輸出條件  （整格空白）
輸出      取得到 <取到的內容1>（在 <取到的內容2>）
```

跑出來：`* 取得到 test.csv（在 /tmp/test）`，報告 JSON 裡的 `value` 是
`test.csv、/tmp/test`。

`要取什麼` 說要取兩個值時，AI 的 `value` 回的是**陣列**，兩段各自拿去跟 log 比
對；`輸出` 就用帶序號的 `<取到的內容1>`、`<取到的內容2>` 指定插哪一段。不帶序號
的 `<取到的內容>` 等於第一段，所以單值規則不受影響。

`輸出條件` 整格空白 = 沒有情況要分，`輸出` 整格就是那一句（不必寫 `0.`）。

> **句子只用到 `<取到的內容1>` 的話，第二個值大概不會被取回來。** prompt 最後
> 那份輸出範例是照規則現組的，而「要取幾段」是**看句子裡出現到第幾號佔位字串**
> 決定的 —— 句子裡只有 `<取到的內容1>`，範例就會示範成單值，而範例和清單打架
> 時 AI 照的是範例。所以想取兩個值就把兩個都寫進句子；只想印檔名、路徑純粹留
> 紀錄的話，目前這張表表達不出來（見下面的待確認）。

#### 例一和例二的差別

| | 例一 | 例二 |
|---|---|---|
| 取幾個值 | 一個 | 兩個（`value` 是陣列） |
| 有幾種情況 | 兩種（取到、沒命中） | 一種 |
| `輸出` 要不要編號 | 要（`0.` 與 `1.`） | 不要（整格一句） |
| 佔位字串 | `<取到的內容>` | `<取到的內容1>`、`<取到的內容2>` |

#### `輸出` 裡要換行就寫 `<換行>`

格子裡**不能直接按 shift+enter 換行** —— 那個換行在這條路上活不下來：收集腳本
把格子裡的換行當成「第 `1.` 第 `2.` 段」的界線，所以一句話會被切成兩段（接著就
是「有些段落帶號碼、有些沒帶」或是「輸出 2. 沒有同號的輸出條件」）。就算躲過切
段，第 3 步 組 prompt 時還會把每個欄位收成一行（規則文字是「一行一欄
位」的格式）。

所以換行用一個記號帶過來，寫成 `<換行>`：

| 格子裡寫 | 貼出來的句子 |
|---|---|
| `Hello World<換行>This is Test` | `Hello World`（換行）`This is Test` |
| `版本 <取到的內容><換行>請找 p1 確認` | 兩行，第一行帶取到的值 |
| `裝置是 <取到的內容>` | 一行，和以前一樣 |

記號刻意寫成角括號的樣子，和那一格裡本來就有的 `<取到的內容>`、`<項目名稱>` 同
一套 —— 填表的人不用學新東西。**而且打錯是大聲壞的**：寫成 `<換行 >`、`<斷行>`
的話那幾個字會原樣印在報告上，第一次跑就被看到。

> **反斜線不是記號。** `\n` 在這裡是兩個普通字元，會原樣印出來 —— 因為輸出句子
> 裡很可能有 Windows 路徑（`D:\notes\temp` 要是認 `\n` 就會從 `D:` 斷掉，而填
> 表的人完全不會預期）。舊頁面還留著 `\n` 的話不會靜靜失效：第 3 步
> 會在 log 上提醒一行（`OLD_BREAK_HINT`），內容不動。

換的只有**樣板**，不是取到的值：值是 log 裡的原文，原封不動是它的要求（還要拿去
跟 log 比對），所以值裡剛好有 `<換行>` 四個字也照原樣留著。

記號在 第 3 步 的 `LINE_BREAK_MARK`，設成 `""` 就整件事關掉。終端機上
那份報告的第二行之後會縮排（`SUMMARY_EXTRACT_INDENT`），往別處貼的那一份不縮 ——
貼進 Jira 的 `*` 清單時，換行就是換行。

`輸出條件` 那一格不吃這個記號：條件只拿去給 AI 判斷、不會印出來。

#### 取一整個區段就寫 `<區段>`

取到的是**一整個區段**（程式碼、暫存器傾印、設定檔那幾行）時，句子裡用 `<區段>`
而不是 `<取到的內容>`：

```
項目名稱  暫存器傾印
怎麼找    找 "Dump register" 那一行，它下面到下一條 ==== 分隔線之前都算這個區段
要取什麼  取整個區段的原文，連換行一起
輸出      失敗時的暫存器傾印：<換行><區段>
```

貼出來：

```
* 失敗時的暫存器傾印：
{code}
  R0 : 0x00000000   R1 : 0xDEADBEEF
  R2 : 0x00000010   R3 : 0x00000000
{code}
```

兩者的差別**只在排版**：`<區段>` 會被圍進程式碼框，框裡每一行原樣保留縮排、不
加項目符號。寫法和 `<取到的內容>` 一樣 —— `<區段1>` 是第一段，不帶序號的等於第
一段，而且同一條規則可以混用：

```
輸出      錯在 <取到的內容1>，當時的暫存器：<換行><區段2>
```

```
* 錯在 Mismatch at LBA 0x000A3F00，當時的暫存器：
{code}
  R0 : 0x00000000   R1 : 0xDEADBEEF
  R2 : 0x00000010   R3 : 0x00000000
{code}
```

多行的值**過得了「值必須出自 log」那一關** —— 比對時兩邊的空白都會先收齊
（`COLLAPSE_WHITESPACE_WHEN_CHECKING`）。但 `要取什麼` 要講清楚是連換行一起取，
不然 AI 只會給你第一行。

圍欄字串是 第 3 步 的 `CODE_FENCE_OPEN`／`CODE_FENCE_CLOSE`，
第 4 步 有同名的兩個、要填一樣的值。

#### 「所有條件都不成立」就是編號 `0.`

AI 在這一步不寫句子，只回「哪幾條成立」的編號（`conds`），句子由程式照 `輸出`
那一格組。所以**沒有任何條件成立**也要回一筆：`conds` 給 `["0"]`，句子就是 `0.`
那一句。prompt 裡這件事講在三個地方 —— 規則 5.b、每一條規則的 `輸出` 標頭、
輸出範例後面那一句。

`輸出條件` 整格空白的規則（上面 `K-001`、`K-003` 那種）只會有編號 `0.`，所以
`conds` 永遠是 `["0"]`，prompt 裡那一行會直接這樣寫：

```
輸出（這一條沒有輸出條件，所以 conds 一律給 ["0"]，句子就是這一句）：此次連接的裝置為 `<取到的內容>`
```

#### 輸出範例是照這一份規則組出來的

prompt 最後那段「輸出範例」不是寫死的一份樣本，而是照**實際載入的**規則現組的
（`render_example()`）：一條規則一筆、`conds` 一律 `["0"]`、`多筆處理` 寫「全部
列出」的給兩筆、要取兩個值的 `value` 寫成陣列、`case_id` 取案例清單裡的第一個。

寫死的話範例會和清單打架，而**範例和清單打架時 AI 照的是範例**：

| 寫死的範例 | 實際的規則 | 結果 |
|---|---|---|
| `{"item": "失敗的測項", …}` | 清單裡沒有這個項目名稱 | `item 不是已定義的項目名稱` → 重問 |
| `{"item": "測試模式", "conds": ["1"]}` | 這一條沒有輸出條件 | `conds 裡的「1」不是這條規則的合法編號` → 重問 |
| `{"case_id": "PRE-001", …}` | 判的是 `post` 段 | `case_id` 不在合法編號裡 → 重問 |
| `"value": "debug mode"` | 這份 log 裡沒有這幾個字 | `value 在 log 裡找不到` → 重問 |

重問用完就整次失敗；沒用完的話看起來就是「AI 不照規則走」。範例裡的值因此一律
是佔位字串（`（照抄 log 裡取到的原文）`），不是看起來像真值的字。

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
額外資訊 : 3 條（共 1 個輸出條件）
案例     : 3 個
階段案例 : pre 2 個、post 2 個
測項說明 : 1 份
  v1.0                         額外資訊 1、案例 1
  v1.0 / ssd                   額外資訊 1、案例 1
  v1.0 / ssd / feat            額外資訊 1、案例 1
  v1.0 / ssd / feat / p1       額外資訊 1、案例 1、測項說明
  v1.0 / ssd / Pre-process     額外資訊 0、案例 2、pre 階段
  v1.0 / ssd / Post-process    額外資訊 0、案例 2、post 階段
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

刻意不讓它變成格式錯：回傳 1 的話 第 3 步 每次都會印「有格式問題但照
跑」，而你還在一支一支補頁面的期間，真正的格式錯會被這個蓋掉。

> **第 3 步 目前還不會用這兩份清單。** 收集端已經把它們放進 JSON，但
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

### 同一個空間要擺好幾個產品：`TITLE_FORMAT`

Confluence 的頁面標題在**整個空間**裡不能重複 —— 不是兄弟之間，是整個空間。所以
同一個空間裡擺兩個產品、而兩邊都有一頁叫 `develop` 的時候，第二頁建不起來。
**在上面多加一層產品頁解決不了**，父頁面不參與唯一性。

`TITLE_FORMAT` 說「路徑的第 n 層，那一頁的標題怎麼組」。兩種組法，組出來都以
**這一層自己的名字**收尾（階段頁認的是結尾，見下）：

| 設定 | 四層的標題 | 最長 |
|---|---|---|
| `"path"`（預設） | `validation`、`validation / develop`、`validation / develop / E27T`、`validation / develop / E27T / PPS2_E27T_RDT` | 41 字 |
| `"name"` | `validation`、`develop`、`E27T`、`PPS2_E27T_RDT` | 13 字 |

前綴和名字之間用 `TITLE_JOIN` 串（預設 `" / "`）。舊的寫法 `"{path}"`、`"{name}"`
還認得（等於 `path`／`name`）；其餘的值在**送出第一個請求之前**就失敗 —— 標題
組錯不會自己報錯，只會每一層都找不到頁面，而那個訊息會把人帶去查 Confluence
上的樹，毛病其實在設定區那一行。

#### 哪一層的前綴少帶幾層：`TITLE_PREFIX_LEVELS`

`"path"` 最長的那一頁是第四層，而那一段前綴裡真正在分辨誰是誰的，不是四層都
需要。`TITLE_PREFIX_LEVELS` 是「層號 → 這一層的前綴要帶哪幾層」，沒列到的層帶
整條路徑：

| 設定 | 第四層的標題 | 長度 |
|---|---|---|
| `{4: (2, 3)}`（預設） | `develop / E27T / PPS2_E27T_RDT` | 30 字 |
| `{4: (1, 2)}` | `validation / develop / PPS2_E27T_RDT` | 34 字 |
| `{4: (2,)}` | `develop / PPS2_E27T_RDT` | 23 字 |
| `{}` | `validation / develop / E27T / PPS2_E27T_RDT` | 41 字 |

第一層放進來沒有作用（它沒有前綴可帶），第二層列 `(1,)` 也等於整條路徑。

實測 2 個產品 × 2 個版本 × 各自 2 個 device × 2 個 Pattern，一共 30 頁，而且
**Pattern Name 刻意跨產品同名**（`P1`、`PPS2_RDT`）：

| 設定 | 空間裡重複的標題 | 最長 |
|---|---|---|
| `{4: (2, 3)}` | **0 個** | 25 字 |
| `{4: (1, 2)}` | 8 個 | 29 字 |
| `{4: (2,)}` | 4 個 | 25 字 |
| `{}` | **0 個** | 36 字 |
| `"name"`（整個 TITLE_FORMAT 換掉） | 很多 | 15 字 |

`{4: (1, 2)}` 撞得比 `{4: (2,)}` 還多，因為同一個產品底下兩個 device 各有一頁
`P1`，拿掉 device 它們就同名了 —— **拿掉哪一層，就是宣告那個維度不會讓標題撞
名**，拿掉的層數多寡不是重點：

| 設定 | 押的是什麼 |
|---|---|
| `{4: (2, 3)}` | 同一個版本＋同一個 device 底下的 Pattern Name 跨產品不重複。device 名字通常綁著產品（`E27T`／`E27B`），所以這一條很穩 |
| `{4: (1, 2)}` | Pattern Name 在同一個產品裡跨 device 不重複 |
| `{4: (2,)}` | 上面兩條都押 |
| `{}` | 什麼都不押 —— 唯一性由構造保證 |

通用名字（`common`、`P1`、`PPS2_RDT`）最容易撞。**別的樹形要自己重算一次。**

假設破掉的時候，撞名是 Confluence 在**建頁那一刻**擋下來的，建頁的人一定看得
到，所以不會先變成錯答案。但他改名之後腳本就找不到預期的標題，而**第三、四層
找不到是「記一筆 `problems`、回傳 1、照跑（只用前幾層的規則）」**—— 和「這個
測項還沒寫專屬規則」長得一樣，不響。第一、二層找不到才是硬失敗。要每一層都由
構造保證就填 `TITLE_PREFIX_LEVELS = {}`。

設定本身寫錯（鍵小於 2、值不是 tuple、前綴帶了比自己深的層）會在**送出第一個
請求之前**失敗。

**只影響「去哪一頁找」。** 路徑本身、`PATH_DEPTH`、覆蓋規則（誰的路徑是誰的
前綴）、訊息裡印的路徑，用的都還是路徑上那些名字：

```bash
python tools/add_analysis_note.py rules "v1.0, ssd, feat, p1"
```

```
路徑     : v1.0 / ssd / feat / p1          ← 路徑沒變
  v1.0 / ssd / v1.0 - ssd - Pre-process   額外資訊 0、案例 2、pre 階段
```

走不到的時候會把它**找的那個標題**印出來，和那是第幾層：

```
路徑 validation / nope / E27T / x 走不下去：「validation」底下沒有「validation / nope」（第 2 層 nope）。那一層有：validation / develop、validation / 1.2.3
```

階段頁（`Pre-process` / `Post-process`）和路徑上那幾頁住在同一個空間，一樣會撞
名，所以它們的標題也要帶上下文（`develop / Pre-process`）。認那兩頁的時候是
**認結尾** —— 它們不在路徑上，沒有層數可以算。所以 `TITLE_FORMAT` 組出來的標題
一定要以**這一層自己的名字**收尾。

> **複製一棵樹來開新產品，要先確認你的 Confluence 能不能改標題的「中間那一段」。**
> 原生的複製對話框只給前綴（Start titles with），`validation / develop` 複製出來
> 會變成 `B - validation / develop`，不是 `B / develop`。整條取代（search／replace）
> 在 Cloud 的 `pagehierarchy/copy` API 上有，Data Center 上那支是未公開 API
> （有人回 404、有人說可用），第三方的 Copy Page Tree 有這個選項。先在你們的
> 站台上試一頁，再決定要不要靠複製。

---

## 4. 填設定、開始跑

> 打包成單一檔上傳到那個系統時，下面這四個值**建議改放旁邊的 `add_analysis_note.conf`**，
> 不要填在檔案裡（見第 1 節「憑證不要填在單一檔裡」）。在 `tools/` 底下直接跑
> 這幾支的時候照下面填就好。

### 4.1 填四個值

第 2 步 的設定區：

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

第 3 步 的設定區：

```python
AI_CONNECTION = "openai:https://你的端點/api/external/v1/chat:你的shareCode"
AI_API_KEY = "PUT_YOUR_API_KEY_HERE"
```

`RULES_JSON = "02_rules.json"` 不用動 —— 它和收集腳本的 `OUTPUT_JSON` 預設值是
同一個位置（`tools/02_rules.json`），兩支已經接上了。

> 這兩個相對路徑都是**相對於 `tools/`，不是你在哪裡下指令** —— 寫死的設定要
> 「從哪裡跑都指到同一個地方」。命令列給的路徑則照一般習慣，相對於你下指令的位置。

### 4.2 跑

**最常用的兩條** —— 切段，然後收規則 + 分析：

```bash
python tools/add_analysis_note.py log mylog.log --json --text > 01_log.json
```

```bash
python tools/add_analysis_note.py report --paths "v1.0, ssd, feat, p1" --log-json 01_log.json
```

規則沒變、只換 log（**完全不連線**，快）：

```bash
python tools/add_analysis_note.py log other.log --json --text > 01_log.json
```

```bash
python tools/add_analysis_note.py report --log-json 01_log.json
```

同一份 log 換規則重試（連切段都不用重跑）：

```bash
python tools/add_analysis_note.py report --rules other_02_rules.json --log-json 01_log.json
```

只收規則，先看看收到什麼：

```bash
python tools/add_analysis_note.py rules "v1.0, ssd, feat, p1"
```

> **兩支的路徑參數寫法不一樣，這點容易記錯：**
>
> | | 怎麼給路徑 |
> |---|---|
> | 第 2 步 | **位置參數**：`"v1.0, ssd, feat, p1" "v1.0, sd, feat, p3"` |
> | 第 3 步 | **`--paths`**，要重複給：`--paths "..." --paths "..."` |
>
> 分析腳本那邊是旗標，因為它的位置參數已經給 log 用了。

| 想做的事 | 怎麼下 |
|---|---|
| 多條路徑一起收（收集腳本） | `"v1.0, ssd, feat, p1" "v1.0, sd, feat, p3"` |
| 多條路徑一起收（分析腳本） | `--paths "v1.0, ssd, feat, p1" --paths "v1.0, sd, feat, p3"` |
| `ROOT_PAGE` 底下全收，不挑 | 收集腳本下 `--all` |
| 臨時比對另一份規則 | `--rules other.json mylog.log` |
| 報告也留一份檔案 | `-o 03_report.json`（見 4.4） |
| 不想每次打路徑 | 寫死在收集腳本的 `PATHS`，然後不給 `--paths` |
| 不連線先看格式對不對 | 把一頁的 storage 存下來，收集腳本下 `--file page.xml` |
| 分析預設的 `tools/test.log` | 不給 log 參數 |
| 指定判定哪一段 | `--phase pre`／`--phase main`／`--phase post`（見 4.6） |
| 只看切段和 prompt，不呼叫 AI | `--dry-run` |
| 只把 log 裡的內容撈出來（判定、每一段） | `--facts`（見 4.7） |
| 一步跑完，不留 `01_log.json` | `report mylog.log`（結果和兩步相同，見 4.8） |

`--paths` 是**轉交**給收集腳本的：路徑寫法、層數檢查（`PATH_DEPTH`）、哪幾層
一定要有（`REQUIRED_DEPTH`）、走不到怎麼辦（`STRICT_PATHS`）全由那一支決定。

> **`--paths` 會覆寫 `02_rules.json`。** 不給 `--paths` 就只讀現成的那份，不連線。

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
| `2` | （收集腳本）路徑層數不對，或前兩層走不到，**什麼都沒產** |

### 4.4 報告也寫成一個 JSON 檔

分析腳本的 stdout **只有給人看的那段報告**。要同時留一份檔案就給 `-o`：

```bash
python tools/add_analysis_note.py report --log-json 01_log.json -o 03_report.json
```

畫面上照樣印報告，`-o` 是「**也**寫一份」，不是「改成寫檔」。資料夾不存在會自己
建。不想每次打就填設定區的 `REPORT_OUT`（空字串＝不寫，就是原本的行為）：

| | 相對於誰 |
|---|---|
| 命令列的 `-o` | **你下指令的位置**（照一般習慣） |
| 設定區的 `REPORT_OUT` | **`tools/`**，和 `RULES_JSON` 同一個規則 |

檔案裡同時放兩種形狀：

```json
{
  "title": "log 分析結果",
  "log": "/.../mylog.log",
  "log_json": "",
  "rules_source": "/.../tools/02_rules.json",
  "extract_rules": 3,
  "section":  { "name": "main", "lines": [20, 25], "why": "log 說這一段 FAIL" },
  "test_result": { "present": true, "verdict": "FAIL", "passed": false,
                   "duration": "00:01:45",
                   "start_time": "2026/11/19 19:37:18",
                   "end_time": "2026/11/19 19:39:03", "lines": [44, 47] },
  "notes":    [{ "text": "...", "source": "v1.0 / ssd / feat / p1" }],
  "extracts": [{ "item": "測試模式", "value": "debug mode", "text": "..." }],
  "verdict":  [{ "case_id": "CASE-001", "case_name": "...",
                 "root_cause": "...", "action": "...", "evidence": "..." }],
  "report":   "整段報告原文，和畫面上印的逐字相同"
}
```

`report` 給人看，其餘欄位給程式接下一棒 —— 兩者出自同一次分析，不會對不起來。
AI 回的 `conds`（它選了哪幾個編號）**不寫進去**，那是過程不是報告內容。

`extract_rules` 是**這一次有幾條額外資訊規則**，不是 `extracts` 有幾筆。兩個都
要是因為「有規則但這次沒命中」和「根本沒有那張表」要分得開（見 4.6）。

`test_result` 和 `verdict` 是**兩件不同的事**，所以分兩個鍵：

| | 是什麼 | 誰說的 |
|---|---|---|
| `test_result` | 整次測試過不過（`PASS` / `FAIL`） | **log 自己**（post 之後那個結果區塊） |
| `verdict` | 命中哪一個已知案例 | AI 照 Confluence 上的案例清單判的 |

`test_result.passed` 是布林的同一件事，給接手的程式用 —— 這樣那一端不必自己寫
一份 `== "PASS"`，也就不會哪天和這裡分岔。**找不到結果區塊時它是 `null`，不是
`false`**：「沒看到判定」和「沒過」是兩件事，用 `false` 表示前者會讓每一份切斷
的 log 都變成失敗。

`log_json` 是分兩步跑時（見 4.8）那份 log JSON 的路徑；直接讀 log 檔時是空字串。
`log` 那一欄兩種情況都有值，但兩步跑的時候它只是**記錄**——log 的內容是從
`log_json` 來的，不是從那個路徑讀的。

> **寫檔失敗不會讓整支失敗**（回傳值還是 `0`），只印一行 `[ PY WARN  ]`。
> 報告已經印出來、分析也真的做完了，為了一個寫檔權限把結果丟掉不划算 —— 但
> 看到那行 `WARN` 就是檔案沒寫成，不要以為有。

### 4.5 把報告讀成一段往別處貼的文字

第 4 步 吃的是 4.4 那個報告 JSON，吐的是純文字：

```bash
python tools/add_analysis_note.py report --log-json 01_log.json -o 03_report.json
```

```bash
python tools/add_analysis_note.py note 03_report.json
```

```bash
python tools/add_analysis_note.py note 03_report.json -o 04_note.txt
```

```
[Append Analysis Note]
*測項說明*
* 本測項是一個測試 device 是否正常運作的基本功能測試。

*額外分析*
* 處理方式：先確認是不是量測誤差，再回報給 p1 的負責人。
* 根本原因：p1 這一支的測項條件比通則嚴，實際值差一個 LSB 就算失敗。

*額外資訊*
* 測試模式: p1 的測試模式為 `debug mode`
* 韌體版本: 韌體版本是 1.4.2
```

星號是 Confluence 與 Jira 的粗體標記，貼進票裡會直接變成粗體小標。

和報告 JSON 裡那個 `report` 欄位的差別：那是給人在終端機上看的，有 `[額外資訊]`
這種標頭、有筆數；這一支組的是**往別處貼的那一份**。兩者出自同一份資料。

**所有文字都在設定區的樣板裡**，程式碼只負責塞值和決定哪幾行出現：

| 要改的 | 樣板 |
|---|---|
| 最上面那一行 | `OPENING = "[Append Analysis Note]"` |
| 整次測試的判定 | `RESULT_SENTENCE = ""` —— **預設不印**。要讓 log 自己講的那個判定（post 結果區塊的 `[Test Pass ]`／`[Test Fail ]`）也進到票裡就填，例如 `"*測試結果* {verdict}（執行 {duration}）"`；log 裡沒有結果區塊時那一行**整個不出現** |
| 三個小標（由上而下） | `NOTE_LEAD = "*測項說明*"`、`VERDICT_LEAD = "*額外分析*"`、`EXTRACT_LEAD = "*額外資訊*"` |
| 說明的內文 | `NOTE_SENTENCE = "* {note}"`（原文照用，行首帶項目符號） |
| 說明有好幾段時第二段起 | `NOTE_SENTENCE_CONT = "{note}"`，不帶星號 |
| 額外資訊每一條 | `EXTRACT_ITEM = "* {item}: {text}"` —— `{item}` 是項目名稱，`{text}` 是「輸出」那一格的句子；不想帶項目名稱就設回 `"* {text}"` |
| 一條裡換行之後那幾行 | `EXTRACT_ITEM_CONT = "{text}"`，不帶星號也不帶項目名稱 |
| 程式碼框的圍欄 | `CODE_FENCE_OPEN = "{code}"`、`CODE_FENCE_CLOSE = "{code}"` |
| 案例那幾行 | `VERDICT_ACTION = "* 處理方式：{action}"`、`VERDICT_CAUSE`、`VERDICT_NAME`、`VERDICT_EVIDENCE` |
| 案例那幾行的順序 | `VERDICT_LINE_ORDER = ("name", "action", "cause", "evidence")` |
| 一句一行 vs 一整段 | `SENTENCE_JOIN`、`PARAGRAPHS` |

任何一個樣板設成 `""` 就那一行整個不出現。欄位是空的那一行也不會出現 —— 不會留下
`根本原因：` 這種只有標籤的殘行。

三個小標與每一條的 `*` 都是 Confluence 與 Jira 的標記：`*字*` 是粗體，行首的
`* ` 是項目符號，所以貼進票裡會直接變成粗體小標加條列。

**星號與項目名稱只在每一條的第一行。** 一條額外資訊自己帶換行時（Confluence 的
「輸出」那一格寫了 `<換行>`），續行照 `EXTRACT_ITEM_CONT` 組，預設兩個都不帶 ——
一條就是一個項目，換行是那個項目裡的換行，不是下一個項目：

```
*額外資訊*
* 測試訊息: Hello World
This is Test
* 韌體版本: 韌體版本是 1.4.2
```

想讓續行也變成獨立的項目就填 `"* {text}"`，想縮排就填 `"  {text}"`（Jira 的縮
排）。`{index}` 是**那一條**的編號，同一條的每一行都是同一個號。測項說明的
`NOTE_SENTENCE_CONT` 同一個規則。

**程式碼框裡的行例外**：圍欄那兩行（`CODE_FENCE_OPEN`／`CODE_FENCE_CLOSE`）以
及框裡的每一行，不套樣板也不去掉縮排 —— 加了 `* ` 框就破了，而縮排正是程式碼
要看的東西。句子裡的 `<區段>` 就是這樣來的（見下一節）：

```
*額外資訊*
* 暫存器傾印: 失敗時的暫存器傾印：
{code}
  R0 : 0x00000000   R1 : 0xDEADBEEF
  R2 : 0x00000010   R3 : 0x00000000
{code}
* 測試模式: 目前的 Test Mode: Debug
```

圍欄字串在 第 3 步 和 第 4 步 **各有一份，要一樣**：前
者負責圍起來，後者靠它們認出哪幾行在框裡。這段文字最後是貼到 Jira 的 comment
上，而 **Jira 的程式碼巨集開頭和結尾都是 `{code}`**（沒有 `{/code}` 這種寫法）。
開頭想帶參數也行（`{code:java}`），結尾仍然是 `{code}`；整段不上色就兩邊都換成
`{noformat}`。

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

餵錯檔案會被擋下來 —— `02_rules.json` 裡也有一個叫 `extracts` 的鍵，不擋的話會安靜地
輸出「沒有抓到額外資訊」，而那句話讀起來完全合理。

### 4.6 log 的三個階段：判哪一段、用哪一份案例清單

一份 log 是一次執行的完整紀錄，裡面有五段：

```
====（72 個 =）              ┐
PPS 2.0 Pattern Execute Log  │ front_info   沒有 timestamp
====                         │ APP Release Version、[Device Information]
DeviceName / Capacity / ...  │
                             ┘ ← 在下一行的前一行結束
----> Start Test....         ┐ pre          pre-process()
Open device / Identify ...   │
----> Start Test....Pass     ┘ ← 含這一行；pre 的判定在這裡
----> Run Pattern....        ┐ main         main-process()
Step 1/4 ... [ ERR ] ...     │
----> Run Pattern....Fail    ┘ ← 含這一行；main 的判定在這裡
----> Exit Test....          ┐ post         post-process()
----> Exit Test....Pass      │ ← exit_test 的判定
----> Create Server Result.. │
----> Create Server Res..Fail│ ← create_server_result 的判定
---->Pattern Result = FAIL   │
---->Copy Result info log …  │
Copy Result File(…)          ┘ ← 在下一行的前一行結束
====                         ┐ back_info    沒有 timestamp
Dump register / R0 : ...     │
====                         │
Local log ： D:\PPS2\...      │
====                         │ ← 結果區塊的開頭
          [Test Fail ]       │   判定、Pattern Name、Author、Time
====                         │ ← 結果區塊的結尾
[Summary] Result : FAIL      ┘
```

**邊界是階段標記，72 個 `=` 的分隔線不是邊界**，只是內容。分隔線的條數隨版面
變（front_info 內含幾條、post 之後夾了幾個區塊都不固定），拿它當邊界每改一次
版面就錯位一次，而錯的方式是安靜的。每一個階段有一對標記：開始是標記本身，
結束是同一個標記加上 `Pass` 或 `Fail` —— **那一行同時是這一段的結尾和它的判定**，
所以每一段的 `verdict` 就在 JSON 裡（`sections.main.verdict`）。

`post` 自己沒有帶 `Pass` / `Fail` 的結束標記，它底下有四個小區域（`exit_test`、
`create_server_result`、`pattern_result`、`copy_result`，掛在 `sections.post.regions`
上）。**`exit_test` 與 `create_server_result` 任一個 `Fail`，整個 `post` 就算
`Fail`** —— 是「有一個 FAIL 就 FAIL」，不是「全部 PASS 才 PASS」的反面，因為
post 失敗時最常見的樣子正是「Exit Test 掛了，Create Server Result 根本沒開始」。

**中間整段沒跑到是正常的。** `pre` 判定 `FAIL` 時不會跑 pattern，所以沒有
`----> Run Pattern....` —— 那份 log 是**完整的**，只是少了一段。少的那一段在
`skipped_sections` 裡，`truncated_at` 仍然是 `null`（那是「檔案斷在這裡」用的）。
混成一件事的話，一份好端端的 log 會被報成壞的。段落之間還可能有行誰都不屬於
（例如 `----> Start Test....Pass` 和 `----> Run Pattern....` 之間的一行 `WRN`），
那些行進 `gaps`，不會靜靜消失。

**結果區塊在 `post` 之後，不在 `post` 裡面**，而且**不是靠數第幾條分隔線找的**：
`pps_log_utils` 以判定那一行為錨點 —— 先找 `[Test Pass ]` / `[Test Fail ]`，再往
上、往下各取最近的一條分隔線，中間就是區塊。區塊裡有整次執行的判定、Pattern
Name、Author / Version 與起訖時間，`parse_text()` 把它解析成 `test_result`。那是
**一整份**的結論，不是某一段的，所以挑段落用不到它（挑段落用各段自己的 `verdict`，見下）。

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

照 `pre → main → post` 的順序，挑**第一個失敗**的那一段。三段都沒失敗就判
`main`（整份 PASS 的 log 仍然要出報告，而額外資訊的規則寫在測項頁上、屬於 main）。

**「失敗」只看 JSON，這支腳本不碰 log 原文。** 用到的鍵只有三個：

| 鍵 | 怎麼用 |
|---|---|
| `sections.<段>.verdict` | `FAIL` 就是這一段失敗，`PASS` 就是沒失敗 |
| `sections.<段>.present` | 整段沒跑到的不算它失敗（失敗的是它前面那一段） |
| `truncated_at` | log 斷在這一段：沒有判定可讀，但那次執行確實沒跑完 |

判定是 log 框架直接講的：每一段的結束標記帶著後綴，那一行同時就是判定。

```
----> Run Pattern....Fail      ← main 的最後一行，判定就在這裡
```

`post` 自己沒有帶後綴的結束標記，它的判定由底下的 `exit_test` 與
`create_server_result` 彙總（任一個 `Fail` 就算 `post` `Fail`），`pps_log_utils`
已經把結果放進同一個鍵，所以這支腳本一樣只是讀。

**為什麼不自己掃 log。** 掃出來的東西和 log 自己說的不是同一回事，而兩者不一致
時掃出來的那個會贏 —— 錯得很安靜。原本掃的是 level 為 `ERR` 的行，兩個實際挑錯
的例子：

```
----> Run Pattern....
[ ERR ] Mismatch at LBA 0x0001, retrying      ← 錯了一次
----> Run Pattern....Pass                      ← 但 log 說這一段過了
...
----> Create Server Result....Fail             ← 真正壞的在這裡
```

掃 `ERR` 判到 `main`，拿測項頁的案例去判一段其實過了的內容，**一句警告都沒有**。
讀判定是 `main PASS`、`post FAIL` → 判 `post`，用 `Post-process` 頁。

```
----> Run Pattern....Pass
...
[ WRN ] Upload failed, server returned 503     ← 不是 ERR
----> Create Server Result....Fail
```

掃 `ERR` 三段都掃不到，於是退回預設判 `main`。讀判定一樣判到 `post`。

所以規則只有一個來源：切段與取判定都是 `pps_log_utils` 的事。log 的版面再改一次，
要動的也只有那一邊。

#### 讀不到判定的時候：停下來，不猜

一段有跑到、log 也沒斷在那裡（所以結束標記該印出來才對），但 `verdict` 不是
`PASS` 也不是 `FAIL` —— 那叫**判不出來**，不叫過了。這種段落不會被跳過：

```
pre 這一段判不出來：這份 JSON 沒有 verdict 這個鍵（舊版的切段產的）
判斷哪一段失敗只看 JSON 裡各段自己的判定（sections.pre.verdict），不掃 log 原文，所以讀不到就不猜。
可以做的三件事：
  1. 這份 JSON 重產一次：log <log> --json --text
     （舊版的切段還沒有這個鍵）
  2. 看一下那一段的結束標記長怎樣：log <log> --markers
  3. 真的要分析就手動指定：--phase pre
```

認不得的判定（`PASS` / `FAIL` 以外的字，例如 `Abort`）也一樣擋下來：

```
main 這一段判不出來：判定寫的是「Abort」，不是 PASS 也不是 FAIL
```

**跳過它去看下一段是不行的**：萬一它其實是失敗的那一段，報告會拿後面那一段的
案例清單去判，而那份報告看起來完全正常。寧可要一句話講清楚的錯誤。

`--phase` 是逃生門 —— 手動指定要判哪一段時不走自動判斷，所以舊版的 JSON 配
`--phase` 還是分析得動。`--facts` 也照吐，判不出來的段落列在
`decision.unreadable` 裡。

`--dry-run` 看得到切成什麼樣、挑了哪一段、為什麼：

```bash
python tools/add_analysis_note.py report samples/sample_fail.log --dry-run
```

```
切段     : 五段完整
  front_info  1 - 14          14 行
  pre         15 - 19          5 行
  main        20 - 25          6 行  ←判定
  post        26 - 35         10 行
  back_info   36 - 51         16 行
判定段落 : main（log 說這一段 FAIL）
測試結果 : Test Fail（第 44 - 47 行，執行 00:01:45，2026/11/19 19:37:18 → 2026/11/19 19:39:03）
  pattern  : PPS2_E21T_RDT（E21T）
prompt   : 4681 字元（送進去的是 main 段的第 20 - 25 行）
案例     : 3 個（CASE-001、CASE-002、CASE-003），來自 cases，只回一筆（清單順序＝優先順序）
```

不想讓它自己挑就用 `--phase`：

```bash
python tools/add_analysis_note.py report samples/sample_fail.log --phase pre
```

```
判定段落 : pre（--phase 指定）
prompt   : 1801 字元（送進去的是 pre 段的第 15 - 19 行）
案例     : 2 個（PRE-001、PRE-002），來自 phase_cases.pre，只回一筆（清單順序＝優先順序）
```

#### 送進 prompt 的只有要判定的那一段

| 判哪一段 | prompt 裡的 log | prompt 的內容 |
|---|---|---|
| `main` | 設定區的 `MAIN_SECTIONS`，**預設只有 `main`** | 擷取額外資訊 + 判定案例 |
| `pre`／`post` | **只有那一段** | 只有判定案例 |

log 一大，整份送進去 prompt 就跟著大，而判定本來就只看一段。同一份 51 行的 log：

| `MAIN_SECTIONS` | prompt |
|---|---|
| `("main",)`（預設） | 4681 字元 |
| `("front_info", "main")` | 5181 字元 |
| 五段全給（以前的行為） | 7595 字元 |

**代價在額外資訊。** 那些規則寫的是「在 log 裡找 `Device connected:` 那一行」，
而 `main` 以外的行現在不在 prompt 裡 —— 指到 `front_info` 那些欄位（DeviceName、
ModelNumber、SHA）的規則會變成「（沒找到）」。遇到這種就把那一段加回來：

```python
MAIN_SECTIONS = ("front_info", "main")
```

段落名稱打錯不會悄悄少送，直接失敗並列出可以用的名字：

```
設定區的 MAIN_SECTIONS 有不認得的段落名稱：mian
可以用的是：front_info、pre、main、post、back_info
```

**evidence 的行號範圍檢查（`CHECK_EVIDENCE_IN_SECTION`）只有在五段全給的時候
才開。** 行號是拿 AI 回的那一行去 prompt 裡的文字數出來的 —— 送的不是整份，數出
來的就是「第幾行**在送出去的那幾段裡**」，和絕對行號不是同一個座標系，開著會把
每一筆都擋掉。而只送那一段時那一關本來就沒東西可擋：prompt 裡每一行都在範圍內。
`CHECK_EVIDENCE_IS_LINE`（evidence 必須是 log 裡完整的一行）照樣在。

#### 看真的送出去的那一份 prompt

兩條路，拿到的是**同一個字串**（`--dry-run` 印的和交給 `ai_utils.ask()` 的是同一
個變數）：

```bash
# 一、不呼叫 AI，prompt 走 stdout —— 要存檔就重導
python tools/add_analysis_note.py report mylog.log --dry-run > prompt.txt

# 二、真的跑那一次，全文走 DEBUG（stderr）
python tools/add_analysis_note.py report mylog.log -v 2> run.log
```

```
prompt   : 4681 字元（送進去的是 main 段的第 20 - 25 行）     ← 一直都有
[2026-12-10 14:36:36.124] [ PY DEBUG ] prompt 全文：          ← 只有 -v 才有
你是一個 log 分析助手。請對下面這份 log 做兩件事：…
```

流程驅動那一段 / `add_analysis_note.py` 的 `-v` 會往下傳，所以整條流程跑一次也看得到。

**重問那一次送出去的不是這一份。** 回覆的形狀不對時會重問（`AI_REASK`，預設 1
次），那一次送的是這一份**再加上** `ai_utils.REASK_HINT`：

```
（原本那一整份）

只回覆結果本身，不要任何開場白、說明或註解。
```

prompt 有**三份**完整的樣板，照現行規則集挑 —— 空的那一半整段不出現，不是
帶著一份空清單送出去（AI 面對空清單會自己發明一個，然後被程式擋下、重問到用完）：

| 規則集 | 樣板 |
|---|---|
| 兩份清單都有 | `PROMPT_TEMPLATE`（兩件事） |
| 一條額外資訊都沒有 | `PROMPT_TEMPLATE_CASES_ONLY`（判 `pre`／`post` 的常態，判 `main` 時也走這一份） |
| 一個案例都沒有 | `PROMPT_TEMPLATE_EXTRACTS_ONLY`（那幾頁還沒寫案例，見 4.6） |

`pre`／`post` 那兩頁上**沒有額外資訊表**，所以：

- prompt 只剩「判定案例」那一半（`PROMPT_TEMPLATE_CASES_ONLY`）
- 報告裡**不會有 `[額外資訊]` 區塊**，印「0 筆」會讓人以為規則收漏了
- 貼用文字（第 4 步）的 `*額外資訊*` 那一區也整區不出現
  （`SECTIONS_WITHOUT_EXTRACTS`）—— 印「（沒有抓到額外資訊）」會讓看票的人
  去翻一張不存在的表。沒有 `section` 鍵的舊報告照原本印
- `[測項說明]` 仍然會印 —— 那講的是這個測項在做什麼，和哪一段失敗無關

```
log 分析結果（sample_fail.log）
規則來源：/…/tools/02_rules.json
判定段落：pre（第 35–38 行，--phase 指定）

[測項說明]
  本測項是一個測試 device 是否正常運作的基本功能測試。

[判定案例] 1 筆
  1. PRE-001 掛載失敗
     根本原因：測試開始前 device 沒有被掛起來，後面的測項一個都不會跑。
     處理方式：確認 device 有沒有被別的程序佔住，重新掛載後再跑一次。
     判定依據：[2026/11/19 19:37:19:001977(…)] [ WRN    ] Config key …
```

#### 案例清單是空的時候：照跑，報告上寫「找不到案例清單」

**哪一份清單都一樣** —— `cases`（測項頁那四層）、`phase_cases.pre`、
`phase_cases.post`。Confluence 上那一頁還沒寫是**正常狀況**，不是錯誤。清單空的
（是 `[]`，或那個鍵根本不在）時這一支照跑完：

```
案例     : 一個都沒有，來自 phase_cases.pre

⚠️ /…/02_rules.json 的 phase_cases.pre 一個案例都沒有 —— Confluence 上的
「Pre-process」那一頁還沒寫，或是寫了但表格的標頭對不上（收集腳本會在那一頁印提醒）
⚠️ 沒有案例可以對，所以不呼叫 AI —— 報告上那一筆判定寫「找不到案例清單」，其餘內容照出。
```

報告長這樣 —— 判定段落、整次的判定、執行時間、測項說明都還是真的，只有案例那
一筆寫明找不到：

```
判定段落：pre（第 15–18 行，log 說這一段 FAIL）

[判定案例] 1 筆
  1. NO-CASES 找不到案例清單
     根本原因：找不到案例清單，無法判定
     處理方式：請人工檢視這份 log
     判定依據：
```

第 4 步 出來的 Append Analysis Note 也看得到（它預設只印根本原因與處理
方式，所以「是什麼事」寫在根本原因那一欄）：

```
*額外分析*
* 處理方式：請人工檢視這份 log
* 根本原因：找不到案例清單，無法判定
```

**額外資訊照問照出。** 判 `main` 而 `cases` 是空的時候，送出去的是只做「第一
件事」的那份 prompt（`PROMPT_TEMPLATE_EXTRACTS_ONLY`），所以 `[額外資訊]` 區塊
照出，只有 `[判定案例]` 那一筆寫「找不到案例清單」：

```
案例     : 一個都沒有，來自 cases

⚠️ /…/02_rules.json 的 cases 一個案例都沒有 —— 路徑上那幾層頁面都沒有「案例清單」
那一張表，或是有表但標頭對不上（收集腳本會在那一頁印提醒）
⚠️ 沒有案例可以對，所以這一次只問額外資訊 —— 報告上那一筆判定寫「找不到案例清單」。
```

```
[額外資訊] 3 筆
  1. 此測試模式為 `debug mode`
  2. 此次連接的裝置為 `COM5`
  3. 未找到

[判定案例] 1 筆
  1. NO-CASES 找不到案例清單
```

四件刻意的事：

* **判定那一半不問 AI。** prompt 裡那句話是「只能從案例清單裡選」，清單空的就
  沒有東西可選 —— 問了只會逼它回 `UNKNOWN` 或自己編一個案例。所以那份 prompt
  裡連「第二件事」都沒有，而且要它 `verdict` 一律給 `[]`；它真的編了一筆回來
  會被擋下、重問。
* **兩份清單都空的時候才完全不呼叫 AI**（判 `pre`／`post` 的常態，那兩頁上沒有
  額外資訊表）。那一次連 `端點`／`shareCode`／`prompt` 三行都不印，印了看起來
  像送出去了。
* **不失敗退出。** 額外資訊、判定段落、整次的判定、執行時間、device／pattern
  那十幾格欄位都還是有用的，而使用者要的常常正是那些。為了缺一份清單把它們全
  部丟掉不划算。
* **不拿別的清單頂上去。** 三份清單一對一，`main` 的案例不會被拿去判 `pre`
  —— 那樣會得到一個**看起來完全正常**的錯答案：案例編號是真的、句子是真的，
  只是那一份清單根本不是在講這個階段。腳本裡也沒有內建的可以頂（見第 6 節）。

#### 額外資訊是空的時候：那一區輸出空字串

對稱的那一邊，處置一樣 —— **不失敗**。`extracts` 是 `[]`（Confluence 上那幾層
頁面都沒有「額外資訊」那一張表）時，案例照判，只有額外資訊那一區不出現：

```
⚠️ /…/02_rules.json 的 extracts 一條額外資訊都沒有 —— 路徑上那幾層頁面都沒有「額外資訊」
那一張表，或是有表但標頭對不上（收集腳本會在那一頁印提醒）
⚠️ 沒有額外資訊可以抓，所以報告上 [額外資訊] 那一區不出現（不是「0 筆」—— 那看起來像
這次沒命中）。
```

prompt 換成只做「第二件事」的那一份（`PROMPT_TEMPLATE_CASES_ONLY`，和判
`pre`／`post` 用的是同一份）。

**「0 筆」和「整區不出現」是兩件不同的事**，要分得開：

| | 意思 | 報告 | 貼用文字 |
|---|---|---|---|
| 有規則、這次沒命中 | 這份 log 裡沒有那些字串 | `[額外資訊] 0 筆`／`（無）` | `* （沒有抓到額外資訊）` |
| 根本沒有額外資訊規則 | Confluence 上沒有那張表 | 整區不出現 | 整區不出現 |

報告 JSON 多了一個 `extract_rules` 鍵（**這一次有幾條規則**，不是抓到幾筆）就是
為了讓 第 4 步 分得出這兩種 —— 光看 `extracts` 是空陣列講不出是
哪一種。沒有這個鍵的舊報告照原本的行為印。

> 兩份清單都空的時候**連 AI 都不呼叫**，報告只剩 log 自己講的事實（判定段落、
> 整次的判定、執行時間、device／pattern 那十幾格欄位）。那些照樣有用，所以也
> 不失敗。

#### 真的壞掉的時候才失敗

「那一頁還沒寫」和「這份 JSON 不能用」是兩件事。後者仍然直接失敗：

| 狀況 | 怎麼處置 |
|---|---|
| `cases` 是 `[]`（判 `main`） | 照跑，只問額外資訊，報告寫「找不到案例清單」 |
| `phase_cases.pre` 是 `[]`，或鍵不在 | 照跑，不呼叫 AI，報告寫「找不到案例清單」 |
| `extracts` 是 `[]` | 照跑，只判案例，額外資訊那一區不出現 |
| `extracts` 與 `cases` 都是 `[]` | 照跑，不呼叫 AI，報告只剩 log 的事實 |
| 整份 JSON 沒有 `phase_cases` | 失敗（這是舊版收集腳本產的，重跑一次就有） |
| `phase_cases` 不是物件 | 失敗 |
| `phase_cases.pre` 不是陣列 | 失敗 |
| `extracts` 或 `cases` 不是陣列 | 失敗 |
| 讀不到檔案、JSON 解不開 | 失敗 |

#### AI 那一通打不通的時候：照樣產出報告，回傳 0

逾時、連不上、回來的形狀重問完還是不對 —— 這些**也不算失敗**。設定區的
`AI_FAIL_REPORT`（預設 `True`）決定：

```
[ PY ERROR ] AI 呼叫失敗（AI_ERROR）：無法連線至 AI 服務：Read timed out. (read timeout=120)
[ PY WARN  ] 照樣產出報告 —— 判定那一筆寫「AI 分析失敗」，額外資訊這次沒有問到。（設定區的 AI_FAIL_REPORT）
```

報告和 `04_note.txt` 照出，判定那一筆由程式填 `AI_FAILED_CASE`：

```
[Append Analysis Note]
*測項說明*
* 本測項測 device 是否正常運作。

*額外分析*
* 處理方式：請人工檢視這份 log
* 根本原因：AI 服務沒有回應，這次沒有判定案例，也沒有擷取額外資訊

*額外資訊*
* （沒有抓到額外資訊）
```

**為什麼值得這樣做**：log 裡有一整串不用問 AI 就知道的事 —— 整次過不過、跑了多
久、失敗在哪一段、device 那 7 格、pattern 是誰的哪一版。AI 只負責擷取額外資訊與
判案例這兩件事，那一通掛了就把前面那些一起丟掉並不划算，而使用者要的常常正是
那些。`AI_FAIL_REPORT = False` 會回到舊行為：回傳 1，什麼都不產出。

⚠️ **回 0 之後，從回傳值上看不出 AI 掛過。** 看得出來的地方有三個：`04_note.txt`
上那一筆判定、stderr 上那行 ERROR、以及報告 JSON 的 `verdict[0].case_id` 是
`AI-FAILED`。靠回傳值判成敗的流程要留意這一點。

⚠️ 額外資訊那一區印的是「（沒有抓到額外資訊）」，和「有問、這次沒命中」**長得一
樣** —— 分得開的地方是判定那一筆寫著「AI 分析失敗」，兩行是一起讀的。想讓它整區
消失的話，那需要在報告 JSON 裡多一個狀態（現在只分得出「有幾條規則」，分不出
「問了沒有」）。

#### 切不出階段的時候

`tools/test.log` 就是這種 —— 它沒有任何一個 `---->` 階段標記：

```
這份 log 裡找不到階段邊界 —— 連第一段都沒切出來，所以 pre／main／post 一段都沒有。
期望的邊界是這幾個階段標記：「----> Start Test....」、「----> Run Pattern....」、
「----> Exit Test....」，而且要一字不差、區分大小寫（每一個還有一個加上 Pass 或
Fail 的結束標記）。
分隔線（72 個 '='；不是邊界，只有 post 之後的結果區塊靠它夾出來）。
（tools/log <log> --markers 會印出檔案裡長得像邊界的每一行，並指出差在哪裡）
```

**不默默把整份當成 `main`**：那會拿測項的案例去判一份不知道是什麼的檔案，而結果
看起來正常。最常見的成因不是「log 跑到一半掛了」，而是邊界字串差一個空白、少一個
點、大小寫不同 —— 那些肉眼看一行 log 看不出來，所以 `--markers` 印 `repr`。

### 4.7 從 log 直接拿到的內容：判定、每一段

案例判定是 AI 的**推論**。但有些東西 log 自己就講了，不需要推 —— 這一節是那一類。

#### 整次測試過不過

`post` 之後那個結果區塊裡有一行 `[Test Pass ]` / `[Test Fail ]`，那是 log 直接講的
事實。它會出現在三個地方：

```
測試結果 : Test Fail（第 44 - 47 行，執行 00:01:45，2026/11/19 19:37:18 → 2026/11/19 19:39:03）
  pattern  : PPS2_E21T_RDT（E21T）
```

1. `--dry-run` / 正常執行的診斷（stderr，就是上面那兩行）
2. 報告的「測試結果：」那一行（`SUMMARY_TEST_RESULT`）
3. `03_report.json` 的 `test_result` 區塊（見 4.4）

> **它不參與挑段落。** 它講的是一整份的成敗，拿它挑段落的話三段會得到同一個
> 答案，而要挑的是「哪一段壞的」—— 那是各段自己的 `verdict` 的事（見 4.6）。
>
> 兩個判定來自 log 的不同地方：整份的在 `post` **之後**那個結果區塊裡，各段的
> 在**那一段自己的最後一行**。所以 `pre` 就失敗的 log 兩個都拿得到 —— 那種 log
> 仍然會寫完 `post` 和結果區塊。

兩邊對不上的時候會警告一句，但**不改行為**：

| 狀況 | 做什麼 |
|---|---|
| log 說 `PASS`，但某一段的判定是 `FAIL` | 警告；判定照那一段走 |
| log 說 `FAIL`，但三段的判定都不是 `FAIL` | 警告；照預設判 `main` |
| 兩邊一致，或 log 裡沒有結果區塊 | 不警告 |

```
⚠️ log 說整份 FAIL，但 pre／main／post 三段的判定都不是 FAIL —— log 自己前後
不一致，案例會拿 main 去判。
```

第二種是 **log 自己前後不一致**：判不出來的段落在挑段落那一步就擋掉了（見
4.6），所以走到這一句的情況是三段都明確說了不是 `FAIL`，而整份的結果區塊卻寫
`FAIL`。不警告的話，案例會安靜地拿 `main` 去判，而結果看起來完全正常。不想要
這兩句就把設定區的 `WARN_ON_VERDICT_MISMATCH` 設成 `False`。

#### 每一段的內容：`--facts`

`--facts` 只把從 log 讀到的東西印成 JSON 就結束 —— 不讀規則、不挑段落、不呼叫
AI，連沒有階段邊界的 log 也照吐（那時候 `sections` 會是空的，而那正是你想看的）：

```bash
python tools/add_analysis_note.py report --log-json 01_log.json --facts > facts.json
```

```json
{
  "schema_version": 20,
  "log": "/.../sample_fail.log",
  "line_count": 51,
  "truncated_at": null,
  "verdict": "FAIL", "verdict_text": "Test Fail", "passed": false,
  "duration": "00:01:45", "duration_seconds": 105.0,
  "start_time": "2026/11/19 19:37:18", "end_time": "2026/11/19 19:39:03",
  "result_block_lines": [44, 47],
  "info": {
    "log":         { "result": "FAIL", "execute_time": "00:01:45" },
    "stage":       { "pre": "PASS", "main": "FAIL", "post": "PASS", "failed": "Main Process" },
    "device":      { "name": "0x5021", "capacity": "512 GB", "minor": "000057", ... },
    "pattern":     { "name": "PPS2_E21T_RDT", "sub_category": "PPS2_E21T_RDT",
                     "author": "Wendy Lin", "version": "v1.3.9", ... },
    "git_pattern": { "branch": "feature/e21t-retry", "sha": "0011223344556677-dirty", ... }
  },
  "sections": {
    "front_info": { "present": true, "complete": true, "lines": [1, 14],
                    "line_count": 14, "entry_count": null, "verdict": "",
                    "text": "…整段原文…" },
    "pre":        { "lines": [15, 19], "verdict": "PASS", "text": "…pre 那五行…", ... },
    "main":       { "lines": [20, 25], "verdict": "FAIL", ... },
    "post":       { "lines": [26, 35], "verdict": "PASS",
                    "regions": {
                      "exit_test":            { "lines": [26, 29], "verdict": "PASS" },
                      "create_server_result": { "lines": [30, 32], "verdict": "PASS" },
                      "pattern_result":       { "lines": [33, 33], "value": "FAIL" },
                      "copy_result":          { "lines": [34, 35],
                                                "folder": "D:\\PPS2\\logs",
                                                "file": "E21T_run.log" }
                    }, ... },
    "back_info":  { "lines": [36, 51], ... }
  },
  "skipped_sections": [],
  "gaps": [],
  "decision": {
    "source": "sections.<section>.verdict + truncated_at",
    "failed": { "main": "log 說這一段 FAIL" },
    "unreadable": {}
  }
}
```

三種來源在 JSON 上是分開的，混在一起的話接手的人分不出哪一個是 log 直接講的、
哪一個是這支腳本推的：

| 鍵 | 誰算的 |
|---|---|
| `verdict` / `duration` / `info` | **log 自己講的**，由 `pps_log_utils.py` 解析 |
| `sections` | 切段的結果，同樣來自 `pps_log_utils.py` |
| `decision` | 挑段落的結果：`failed`（哪幾段失敗、理由）與 `unreadable`（哪幾段判不出來）。原本叫 `fail_scan`，那時候判斷是自己掃 log 的 `ERR` 行 |

`info` 的欄位分組由設定區的 `FACTS_INFO_GROUPS` 決定 —— 列出來而不是把
`pps_log_utils` 的 `info` 整個倒出來，這樣上游多一組欄位不會無聲地改變這裡的
輸出形狀。

`log` 和 `stage` 不是同一件事，別看混了：`log` 是**整次執行**的判定（結果區塊
那一行的 `[Test Pass ]` / `[Test Fail ]`），`stage` 是**一段一段**的判定，三段
各一個字串，外加 `failed` —— 最早判定 FAIL 的那一段。整段沒跑到時是 `Not Run`
（pre 失敗的 log 本來就不會有 main，那是正常的執行結果，不是解析失敗），讀不到
時是空字串。`post` 的 FAIL 會附上掛掉的小區域，寫成 `FAIL (Exit Test)`。

舊版面產的 log JSON 沒有這一組（它是 `schema_version` 19 才有的），那時候
`stage` 就是一個空的 `{}` —— 只警告，照跑。

#### 想看給人讀的版面：第 1 步

第 1 步 是**開發用**的切段檢視器，不參與分析：

```bash
python tools/add_analysis_note.py log mylog.log               # 切段摘要 + 測試結果
python tools/add_analysis_note.py log mylog.log --json        # pps_log_utils 的完整 JSON
python tools/add_analysis_note.py log mylog.log --json --text # 同上，每段多帶原文（見 4.8）
python tools/add_analysis_note.py log mylog.log --lines       # 摘要 + 每段的前後幾行
python tools/add_analysis_note.py log mylog.log --markers     # 某一段切不開時看邊界差在哪
```

兩支的分工：

| 想要 | 用哪一支 |
|---|---|
| 人眼確認切段對不對、邊界差在哪 | 第 1 步（`--lines` / `--markers`） |
| 餵回 第 3 步 的那一份 | `log 子指令的 --json --text`（見 4.8） |
| 給**別人**接的扁平摘要 | `report --facts` |
| `pps_log_utils.parse_file()` 的原始輸出 | `log --json`（**不含**每段原文） |

> `--facts` 和 `--json --text` 是**兩種形狀**，不要搞混：`--facts` 是給下游讀的
> 摘要（扁平、`verdict` 在最上層），`--json --text` 是 `pps_log_utils` 的原始
> 輸出。把 `--facts` 的檔案餵給 `--log-json` 會被認出來並擋下，附上該用哪一個。

> 這一支是從 `claude/add-log-info-tab` 拿過來的，只多了一個 `--text`
> （三行：一個 argparse 參數、`parse_file()` 多傳一個 `include_lines`、docstring
> 多幾行）。其餘逐字相同，所以兩個分支合併時衝突只會落在那三行上。

### 4.8 兩步：切段、分析

這是預設的跑法（第 1 節那條流程），這一節講細節。

```bash
# 第一步：切段 → 01_log.json（不碰規則、不連線、不呼叫 AI）
python tools/add_analysis_note.py log mylog.log --json --text > 01_log.json

# 第二步：01_log.json + 02_rules.json → 03_report.json
python tools/add_analysis_note.py report --log-json 01_log.json -o 03_report.json
```

`--text` 是**必要的**：JSON 裡沒有每一段的原文，就組不出 prompt，也沒辦法把 AI
的回答拿去跟 log 比對（那是五層守門的前兩層）。忘了加會被明確擋下：

```
01_log.json 的 front_info 段沒有 text —— 這份 JSON 是 `log --json` 產的，少了 `--text`。
沒有原文就組不出 prompt，也沒辦法把 AI 的回答拿去跟 log 比對，所以不能只靠行號跑。
重跑一次：log <log> --json --text
```

#### 兩條路的結果一模一樣

```bash
python tools/add_analysis_note.py report mylog.log       --dry-run > a.txt
python tools/add_analysis_note.py report --log-json 01_log.json --dry-run > b.txt
diff a.txt b.txt          # 沒有差異
```

送進 AI 的 prompt 逐位元組相同 —— 兩條路在 `main()` 裡匯合成同樣的三樣東西
（切好的 `doc`、log 原文、log 的路徑），底下每一步都只看那三個，所以不會有
「JSON 那條路少走了某個檢查」。

> 唯一的差別是診斷那一行印的字元數會少 1：JSON 裡的原文是一行一行存的，併回來
> 之後結尾少一個換行。`--dry-run` 的 prompt、所有守門、報告都不受影響。

#### 那份 JSON 是自足的

第二步**不會**回頭讀 log 檔。JSON 裡的 `source.path` 只用來在報告上顯示，所以
兩步可以不在同一台機器、不在同一個時間跑，中間那個 log 檔被改了也不會讓兩邊看到
不同的內容。

#### 餵錯東西會被擋下來

| 餵進去的 | 訊息 |
|---|---|
| `log --json`（少 `--text`） | 指出少了 `--text`，附上重跑的指令 |
| `report --facts` 的輸出 | 認出是摘要，附上該用 `--json --text` |
| `--log-json` 和 log 路徑都給 | 擋下 —— 兩份不保證是同一個檔案的內容 |
| 少了 `source` / `sections` / `truncated_at` 任一個 | 指出少了哪一個 |
| 行號沒鋪滿整個檔案 | 指出第幾行沒有任何一段收它 |
| `schema_version` 和現在的 `pps_log_utils` 不同 | **只警告，照跑**（見下） |

`schema_version` 不同時只警告不擋：版號累加的理由是「欄位增刪或改名」，而這支
腳本只用 `sections`、`source`、`truncated_at`、`test_result` 這幾塊，版號不同不
表示這幾塊變了。想改成擋下來就把設定區的 `STRICT_LOG_JSON_VERSION` 設成 `True`。

```
⚠️ 01_log.json 的 schema_version 是 16，這支腳本配的 pps_log_utils 是 20：照跑，但某一段讀不到的話先想這件事。
```

#### 什麼時候一步跑就好

一步跑（`report mylog.log`，不給 `--log-json`）會自己切段，結果相同。
差別只在要不要留中間那份 JSON：

| 情況 | 走哪一條 |
|---|---|
| 臨時看一份 log 判什麼 | **一步** —— 少打一個指令 |
| 同一份 log 要配不同的規則試好幾次 | **兩步** —— 切段只做一次，規則改了重跑第二步 |
| 切段和分析不在同一台機器／同一個時間 | **兩步** —— JSON 自足，傳一個檔案就夠 |
| 要先人眼確認切段對不對 | **兩步** —— 先 `log --lines` 看，確認了再用同一份 JSON 分析 |
| log 很大而規則還在調 | **兩步** —— 第二步不必重讀、重切那份 log |
| 要留下「這份報告是配哪一份 log 出來的」 | **兩步** —— `03_report.json` 的 `log_json` 會記下路徑 |

---

## 5. 壞掉的時候照這個順序切

不要從最外層猜。由內往外，每一段都有自己的最小測試。

**一、頁面解析得動嗎** —— 在 Confluence 上用「檢視原始碼」把一頁的 storage
格式存成檔案，然後離線餵進去。這是唯一不需要連線的一步：

```bash
python tools/add_analysis_note.py rules --file page.xml
```

產出 JSON → 解析那一段是好的，問題在連線或階層。報錯的話，訊息會指到**具體
哪一欄**。

> 腳本裡沒有任何內建的頁面或規則可以拿來試，所以這一步要自己存一份 storage。
> 存一次就可以一直用 —— 那是真的頁面原文，比寫死在腳本裡的一份準。

**二、連線與權限通不通** —— 只讀一頁，不走階層：

```bash
python tools/add_analysis_note.py rules --page 123456
```

讀得到 → 網址、PAT、權限都通。讀不到就是下面那四種成因之一。

**三、階層走得到嗎** —— 這才開始走路徑：

```bash
python tools/add_analysis_note.py rules "v1.0, ssd, feat, p1"
```

走得到 → 收集這一段整個是好的，剩下的問題在 AI 那一端。

**四、AI 端點通不通** —— 拿一份 sample log 跑完整兩步：

```bash
python tools/add_analysis_note.py log tools/samples/sample_fail.log --json --text > 01_log.json
```

```bash
python tools/add_analysis_note.py report --log-json 01_log.json
```

回得出報告 → 端點、shareCode、金鑰都通。

### CONFLUENCE_404 的四種成因

404 是最常見的失敗，而它的訊息看起來像「頁面不存在」，會讓人往路徑的方向查 ——
實際上四種成因裡有三種和路徑無關：

1. 那個 id 不存在（`ROOT_PAGE`／`PAGE` 還是範本裡的 `123456`？）
2. **`CONFLUENCE_URL` 的 context path 不對** —— 見下
3. PAT 看不到那一頁 —— Confluence 對**沒有權限**的頁面回 404 不回 403
4. PAT 是 Jira 的

同一個 id 用 `--page` 再跑一次（只讀那一頁、不走階層）：讀得到就是路徑或起點
設錯，讀不到就是上面 1～4 其中一個。

#### context path 是什麼

API 的位址是「`CONFLUENCE_URL` + `/rest/api`」，就這麼拼起來：

| `CONFLUENCE_URL` | 實際打到的位址 |
|---|---|
| `https://wiki.example.com` | `https://wiki.example.com/rest/api` |
| `https://wiki.example.com/confluence` | `https://wiki.example.com/confluence/rest/api` |

**context path 就是主機名後面、`/rest/api` 前面的那一段。** 內部部署的 Confluence
很常掛在 `/confluence` 或 `/wiki` 底下；雲端版（`*.atlassian.net`）則是 `/wiki`。

少了那一段 → 打到一個不存在的位址 → 404。多帶了也一樣。而那個 404 的訊息看起來
像「頁面不存在」，所以人會去查路徑和頁面標題 —— **其實根本還沒連上**。

不確定的話：瀏覽器打開那個 wiki 的任何一頁，網址裡 `/display` 或 `/pages` **之前**
的那一段就是。例如

```
https://wiki.example.com/confluence/display/ENG/validation
                        └──────────┘
                         這一段要帶
```

⚠️ **已經填對了卻還是 404？檢查旁邊的 `add_analysis_note.conf`。** 設定檔會蓋掉
設定區，所以那裡若留著一行範例值（例如 `CONFLUENCE_URL = https://wiki.example.com`），
你在 `.py` 裡填的真網址就被換掉了。範本現在整份都是註解掉的，就是為了這件事 ——
只取消註解你真的要覆寫的那幾行。

> 範本值現在會被擋下來：`CONFLUENCE_URL`、`CONFLUENCE_TOKEN`、`SPACE_KEY`、
> `AI_API_KEY`、`AI_CONNECTION` 還留著出貨時那個值的話，第 2 步／第 3 步開跑前
> 就會直接說「這幾個還是範本裡的值」並停住，不會讓它變成一個 404。

---

## 6. 兩個要先知道的行為

### 收集失敗就不分析

**前兩層**（產品、版本）走不到的時候，整個判失敗、不產生 JSON、不分析：

```
判定失敗：路徑「validation / 不存在 / E27T / PPS2_E27T_RDT」走不到，不產生 JSON（STRICT_PATHS=True）。
規則沒收到（收集腳本回 2），不分析 —— 少收一頁的規則拿去跑分析只會得到安靜的錯答案。
```

> 這是故意的。**少收一頁的規則不會報錯** —— 分析照跑，只是答案悄悄變了。
> 那種錯比直接失敗難查得多。
>
> 要改成「跳過走不到的、其餘照收」就把 `STRICT_PATHS` 設成 `False`。

第三層以下走不到**不算失敗**：那一層以下不收，前面幾層照收，回 `1`（警告），
分析照跑。界線在 `REQUIRED_DEPTH`（預設 `2`，見第 4 節）。走不到底的時候
**不會**去收走得到的那一層底下的子樹 —— 那底下是所有 Category 的規則，收下去
就是去收別的測項的。

這條路徑上**舊的 `02_rules.json` 不會被動到**，所以上一次收下來的規則還在。

### 讀不到 02_rules.json 就直接失敗

**腳本裡沒有任何一條額外資訊、也沒有任何一個案例。** 判斷依據只有一個來源：
Confluence。所以讀不到規則 JSON（不存在、壞掉、裡面一條規則都沒有）的時候不分
析，直接失敗：

```
規則載入失敗：讀不到 .../tools/02_rules.json（No such file or directory）
（額外資訊與案例只能來自 Confluence，這個腳本裡沒有可以頂上去的 —— 先用 --paths 收一份，
或把 RULES_JSON 指到已經收好的那一份）
```

判 `pre`／`post` 的時候訊息會多講一句是哪一頁：

```
規則載入失敗：讀不到 .../tools/02_rules.json（No such file or directory）
（判定的是 pre 段，而那一段的案例清單只能來自 Confluence 上的「Pre-process」那一頁）
```

> 以前讀不到會退回 第 3 步 裡的一份內建規則，大聲標明之後照跑。那一份
> 已經整個拿掉了，連設定開關（`ON_MISSING_RULES`）一起。
>
> 理由是那條路生出來的是**看起來完全正常的錯答案**：報告照排、欄位照填、判定也
> 有，只有判斷依據是別人的，而報告上唯一的線索是一行「規則來源」。缺規則該停下
> 來，不該出一份。
>
> summary 裡那一行 `規則來源` 留著 —— 現在它永遠是一個檔案路徑。
>
> **收集腳本那一邊也一樣**：`--demo` 和它那棵假頁面樹已經整個拿掉了。要不連線
> 確認解析對不對，就把一頁的 storage 存下來用 `--file`（見第 5 節）—— 那是真
> 的頁面原文，不是寫死在腳本裡的一份。

> 三份清單之間也**不互相頂替**：判 `pre` 讀不到 Pre-process 那一頁的清單就失敗，
> 不會拿 `main` 的案例去判 `pre`（見 4.6）。
>
> 那一頁有、但案例是空的（還沒寫）**不算錯誤** —— 報告照出，只有那一筆判定寫
> 「找不到案例清單」。

---

## 7. 產生物不進 git

`.gitignore` 裡有這幾個，都是產生物：

| | 為什麼 |
|---|---|
| `tools/02_rules.json` | 內容是公司內部的測試規則 |
| `tools/03_report.json`、`tools/04_note.txt`、`tools/01_log.json` | 某一份 log 的分析結果，一次一次換 |
| `tools/variadic_tables.json` | 內容是公司內部那一頁的表格對應 |
| `tools/add_analysis_note.conf`、`tools/attach_variadic_tables.conf` | **憑證**。範本在 `samples/`，那兩份是刻意要追蹤的 |

`add_analysis_note.py` 本身**是追蹤的**。它以前是打包出來的，現在不是 ——
編輯的檔案就是上傳的檔案。

要帶著走就自己複製一份，或用 `-o` 寫到別的地方：

```bash
python tools/add_analysis_note.py rules --all -o ~/rules-backup.json
```

---

## 8. 收表：`attach_variadic_tables.py get`

和上面那條流程**沒有關係**，只是同樣住在 `tools/`、同樣讀 Confluence。它把一頁
上的兩張表收成一份 JSON，**產物是要餵給另一條流程的上色腳本的**：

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
jq -c '.highlight_table[0].runs[0].rules' tools/variadic_tables.json
```

挑出來的那一段可以一字不改貼進 `--rules`（它看到 `[` 開頭就當 JSON，不然當
檔名）。不過一個 `runs` 要跑一次，手動挑很快就煩了 —— 那是
[第 9 節 `attach_variadic_tables.py run`](#9-跑圖attach_variadic_tablespy-run) 在做的事。

### 退出碼

| | |
|---|---|
| 0 | 都好 |
| 1 | JSON 產出來了，但 `problems` 不是空的 |
| 2 | 根本沒跑成（設定還是範本值、連不上、檔案讀不開）|

### 設定

和 `add_analysis_note.py` 同一套「設定檔優先、設定區墊底」：這支讀旁邊的
`attach_variadic_tables.conf`，範本在
[`samples/attach_variadic_tables.conf.example`](samples/attach_variadic_tables.conf.example)。

`PAGE_ID` 可以留在 `.py` 的設定區（它不是機密）；`CONFLUENCE_TOKEN` 刻意留給
設定檔（`.py` 會進版控）。這支只讀頁面、不寫任何東西，所以**唯讀權限的服務
帳號權杖就夠了**。

**`--config` 可以改讀別的設定檔。** `attach_variadic_tables.py`（[§11](#11-掛到票上attach_variadic_tablespy)）
就是用它把自己那一份傳下來的 —— 那個佈署因此只要一份設定檔、一次 `chmod 600`，
不必在兩個地方各填一次權杖。優先序：`--config` → 設定區的 `CONFIG_PATH` →
旁邊的 `attach_variadic_tables.conf`。

那一份設定檔裡會有這一支看不懂的名字（`JIRA_TOKEN` 之類），**看到會安靜地跳過**
—— 那不是打錯，不該喊；打錯的名字照樣會被指出來。

---

## 9. 跑圖：`attach_variadic_tables.py run`

第 8 節那一份 JSON 和消費端之間**差一層**：`--rules` 要的是「最外層就是一個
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
| 產物裡 **0** 列 | 那一區段根本沒收到東西 —— 回頭看第 8 節的頁面格式 |
| 選到 **0** 列 | `Pattern` 對不上（上面會有逐字比對）|
| 找到 **0** 個 runs | 頁面上 `Rule` 那一格的**表名**和 `Variadic Table Name` 對不起來 |
| 找到 **0** 張表 | `Normal_Table` 那幾列的 `Variadic Table Name` 是空的 |

選到了卻無事可做算**失敗**（退出碼 1），`--all-patterns` 下也一樣 —— 那是頁面自己
的毛病，不是「這一列不是這隻 log 的」。

「表名在 `Variadic Table Name` 裡、但規則裡一條都沒提到它」現在會被
`attach_variadic_tables.py get` 記進產物的 `problems` 裡（以前只有生成當下一句 WARN，
產物裡找不到痕跡），所以驅動腳本一開頭就會把它印成「產物裡記著一條毛病」。

### 完整走一遍

**一、把頁面收成 JSON。** 設定和權杖見第 8 節。

```bash
python attach_variadic_tables.py get -o tools/variadic_tables.json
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

圖和純文字會落在 **log 旁邊**（不是 `tools/` 底下）：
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
python attach_variadic_tables.py get --file tools/samples/variadic_tables_page.xml -o /tmp/vt.json
```

```bash
python attach_variadic_tables.py run --json /tmp/vt.json --list
```

```bash
python attach_variadic_tables.py run --json /tmp/vt.json --log tools/samples/sample_variadic.log
```

那份 log 的 pattern 是 `PPS2_E21T_RDT`，裡面有兩張 Variadic Table
（`Retry Summary`、`Device Check`），樣本頁上第二列故意寫成別的 pattern ——
跑下去會看到它被跳過，正好把上面那個篩選演一遍。

---

## 10. 兩步跑完：`attach_variadic_tables.py both`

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

一樣是**開子行程**，理由和第 9 節那一段相同：一步爆掉不拖累另一步、兩支模組層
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

## 11. 掛到票上：`attach_variadic_tables.py`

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

想換成固定一句話就改 `EMIT_MODE`：

```ini
EMIT_MODE = hello
EMIT_HELLO = 這是我自訂的字串
```

| 設定 | 管什麼 |
|---|---|
| `HOST_LOG_LEVEL` | 送給那個系統的最低等級：`debug` / `info`（預設）/ `warn` / `error` / `off` |
| `EMIT_MODE` | `attachments`（預設，附件 markup）/ `report`（給人讀的一段）/ `hello`（固定送 `EMIT_HELLO`）|
| `EMIT_HELLO` | `EMIT_MODE = hello` 時送出去的那一串 |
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
| `hello` | 固定送 `EMIT_HELLO` —— 接通那個系統時用的 |

**另外兩種版型也會寫進 `run.log`**（`另一種版型 … 長這樣`），想換之前先看它長什麼
樣，不必為了這件事跑一次真的上傳。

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
`../scripts`。那個系統上的佈局是「腳本和 `script_utils` 擺在同一個資料夾」，所以
預設對準那一邊；在專案原樹裡跑的時候會自己多掛一條 `../scripts`，兩條都掛，誰在
就用誰。找不到的時候講清楚要放哪：

```
找不到 script_utils。把那個資料夾放到 /opt/pps2/attach_variadic_tables.py 旁邊，
或填最上面的 UTILS_PATH（也可以寫在 attach_variadic_tables.conf 裡）。
```

**那兩支子行程不必跟著設定**：它們是用絕對路徑叫起來的，Python 會把那個檔案所在
的資料夾放在 `sys.path[0]`，所以「全部擠在同一個資料夾」這種佈署自己就成立 ——
實測過，`UTILS_PATH` 與 `TOOLS_PATH` 兩行都空著照樣跑得完。

⚠️ **不要替子行程設 `PYTHONPATH`。** 看起來很順手（這一支已經知道 script_utils
在哪），但消費端那兩支的開頭是「先試 `from script_utils import logger`，失敗才
往上找自己的樹」—— 餵一個 script_utils 給它，那個 try 就會成功，於是往上找的那
一段不跑，而它還要 `from log_info import …`，那個只有它自己的樹裡才有。症狀是
消費端丟 `ModuleNotFoundError: log_info`，看起來像那個 branch 壞了。

### 憑證：一份設定檔可以管兩支

`attach_variadic_tables.conf`（範本在
[`samples/`](samples/attach_variadic_tables.conf.example)）。這一支自己只要
**Jira** 的網址和權杖，而且要**寫入權限**（上傳附件）。

但 **Confluence 那一組填在這裡也可以**：填了的話這一支會用 `--config` 把這一份
設定檔傳給 `attach_variadic_tables.py get`，整個佈署因此只要一份設定檔、一次
`chmod 600`。**權杖不上命令列**（`ps` 看得到）—— 傳的是檔案路徑，值由那一支
自己去讀。

| 名字 | `attach_variadic_tables.conf` | `attach_variadic_tables.conf` |
|---|---|---|
| `PAGE_ID`／`CONFLUENCE_URL`／`CONFLUENCE_TOKEN` | ✅ 它自己的 | ✅ 填了就**轉下去** |
| `JIRA_URL`／`JIRA_TOKEN` | — | ✅ |
| `VERIFY_SSL`／`TIMEOUT_SECONDS` | Confluence 的 | Jira 的 ⚠️ |
| `OUTPUT_JSON` | ✅ | — |
| `UTILS_PATH` | ✅ | ✅ |
| `TOOLS_PATH`／`SCRIPT_DIR` | — | ✅ |
| `HOST_*`／`SKIP_EXISTING`／`RUN_PNG_ONLY` | — | ✅ |

⚠️ `VERIFY_SSL` 與 `TIMEOUT_SECONDS` 這兩個名字**兩支都認得**，所以共用一份的
時候會同時套用到 Jira 與 Confluence。要各給各的值就分成兩份。

兩支看到**對方的**設定名會安靜地跳過（那不是打錯，不該喊），而打錯的名字照樣
會被指出來（`'JIRA_TOKN' 不是這支看得懂的設定，跳過`）。

優先序：三個 Confluence 的值**三個裡有任何一個填了**就整份傳下去，那一支自己
旁邊的 `attach_variadic_tables.conf` 就不讀了；都留空＝不傳，照舊讀它自己那一份。

### 本機怎麼驗

命令列模式（`fa_helper` 匯不到的時候）：

```bash
# 不真的傳，只看會傳什麼、照什麼順序
python tools/attach_variadic_tables.py --issue FA-1234 --log run.log \
    --out-dir /tmp/try --script-dir <那兩支在哪> --no-upload

# 連 Confluence 都不連（拿存下來的 storage 檔）
python tools/attach_variadic_tables.py --issue FA-1234 --log run.log \
    --out-dir /tmp/try --file page.xml --no-upload
```

要連 host 模式那一段（`fa.payload()` / `fa.emit()`）一起驗，照
`add_analysis_note.py` 那一套放一份假的 `fa_helper`：

```bash
mkdir /tmp/try && cd /tmp/try
cp .../tools/attach_variadic_tables.py .
cp .../tools/samples/fa_helper_fake.py ./fa_helper.py   # 改裡面的 LOG_NAME
cp .../your.log .
ln -s .../scripts .                                      # 讓那兩支也找得到
# attach_variadic_tables.conf 裡填 UTILS_PATH / TOOLS_PATH / SCRIPT_DIR 與 Jira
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

---

## 不屬於這一條流程的

| 檔案 | 做什麼 |
|---|---|
| `pps_log.py` | 把一份 log 切成五段印出來，核對邊界。`python3 tools/pps_log.py <log>` |
| `make_app_icon.py` | 產生 Qt 用的圖示資產 |

這兩支和上面那條流程沒有關係，只是同樣住在 `tools/` 底下。
