#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""attach_variadic_tables —— 把 Variadic Table 的圖掛到那張單上。

那個 FA 系統上跑的那一支：**一個參數都不給**，單號和 log 都向 `fa_helper` 要，
跑完把圖上傳到那張 Jira 單，再把結果交給 `fa.emit()`。

    1. fa.payload() / fa.issue_key() / fa.log_file()   單號、log 在哪
    2. 開這一次的資料夾，把那份 log 複製進去
    3. 收表   Confluence 那一頁 → variadic_tables.json
    4. 跑圖   那份 JSON + log → 一堆 PNG + manifest.json
    5. 讀 manifest（已經照頁面順序排好了）
    6. jira_utils.add_issue_attachment()  照那個順序一張一張傳
    7. fa.emit(…)

## 一個檔案

第 3、4 步原本是 `get_variadic_tables.py` 與 `run_variadic_tables.py` 兩支，
現在併進這一個檔案（`add_analysis_note.py` 那一套）。**要佈署的東西只有這一個
`.py` 和一份設定檔** —— 以前要把三支腳本一起複製過去，少一支的症狀是「跑到第
3 步才說找不到檔案」。

兩步照樣單獨跑得起來，旗標一個字都沒變：

    attach_variadic_tables.py get  -o variadic_tables.json
    attach_variadic_tables.py run  --json … --log …
    attach_variadic_tables.py both --log …        兩步跑完，不上傳
    attach_variadic_tables.py      …              七步跑完（預設）

和 `add_analysis_note.py` 同一套 host 模式：**匯入得到 `fa_helper` 就是 host
模式**，匯不到就是命令列模式（`--log` / `--issue` 自己給），所以整條路徑在本機
就測得完，不必為了試一行改動上傳一次。`samples/fa_helper_fake.py` 是本機用的
假貨，改名成 `fa_helper.py` 放旁邊就行。

## 為什麼要把 log 複製進這一次的資料夾

消費端算輸出位置用的是 **log 自己的資料夾**（`dirname(abspath(log_path))` +
`output/<腳本>/<pattern>/`）。所以同一隻 pattern 的兩張單，只要 log 放在同一個
資料夾，圖就會寫到同一個路徑、同一個檔名，**後跑的那一次直接蓋掉前一次** ——
而且沒有人會喊，上傳到票上的會是別張單的圖。log 在唯讀位置時更乾脆：連
`output/` 都建不出來。

複製一份進這一次自己的資料夾就兩件事一起解決，而且這一次的全部東西（訊息、
產物、log、圖）都在同一個 run id 底下，出事只要看一個地方。

## 這一次的資料夾長什麼樣

填了 `HOST_LOG_DIR` 就長這樣（**建議填**，臨時資料夾會被系統清掉，而「出事之後
才想去看」的時候它多半已經不在了）：

    /var/log/attach_variadic_tables/
    └── 20261222/                       ← 第一層：日期
        ├── runs.jsonl                  ← 這一天每一次執行各一行
        └── 104233-FA-1234/             ← 第二層：時間-單號
            ├── run.log                 ← 這一次的訊息全文（DEBUG 全開）
            ├── E21T_run.log            ← fa 給的那份 log，複製進來的
            ├── variadic_tables.json    ← 第 3 步的產物
            ├── manifest.json           ← 第 4 步的清單（照頁面順序）
            └── output/parsing_VariadicTable_Highlight/PPS2_E21T_RDT/
                ├── VariadicTable_Retry_Summary.png
                └── VariadicTable_Retry_Summary.txt

**run id 是兩邊唯一的橋**：`20261222-104233-FA-1234` 加在每一行訊息前面，而那個
字串就是磁碟上資料夾的路徑（`20261222/104233-FA-1234`）。看到任何一行訊息就知道
去哪裡找那一次的檔案。

## 那兩步現在是同一個行程裡呼叫

併成一個檔案之後，第 3、4 步不再開子行程 —— 查一張「腳本檔名 → 進入點」的表
直接呼叫（`_ENTRY_BY_SCRIPT`）。那層間接留著不是多餘：回傳值的語意掛在上面
（收表回 1 是「產出來了但那一頁有解不開的地方」，回 2 是「什麼都沒產」），
而 `_run_step()` 的判斷因此一個字都不用改。

它們印出來的東西照樣收進 run.log —— 呼叫的時候**在 fd 這一層**把 1 和 2 接走
（不是只換 `sys.stdout`），因為跑圖那一步自己會開子行程，而子行程繼承的是
作業系統的 fd；只換 Python 那一層的話，消費端印的東西會直接流到這一支的真正
輸出上，在那個系統上就是「設定全部關掉了，畫面上還是有字」。

走 logger 的訊息則由 `_IN_STEP` 擋下來：那兩步的 INFO／DEBUG 只進 run.log，
不送給那個系統（ERROR 例外，那是成因）。

**消費端那兩支（parsing_VariadicTable*.py）還是子行程**，那沒有變：它們是另一
棵樹裡的東西，有自己的 `log_info` 相依。

## script_utils 放哪

和 `add_analysis_note.py` 同一套（見「script_utils 掛在哪」那一段）：**預設就是
這個檔案旁邊**，不是版控裡的 `../scripts`。那個系統上的佈局是「腳本和
script_utils 擺在同一個資料夾」，所以預設對準那一邊；在專案原樹裡跑的時候再
多掛一條 `../scripts`，兩條都掛，誰在就用誰。找不到的時候講清楚要放哪，不是
丟一個 ImportError 出來。

消費端那兩支子行程**不必跟著設定**：它們是用絕對路徑叫起來的，Python 會把那個
檔案所在的資料夾放在 `sys.path[0]`，所以同一個資料夾的佈局自己就成立。

## 憑證

**設定檔優先、設定區墊底**，設定檔是這個檔案旁邊的
`attach_variadic_tables.conf`，而且**只有這一份** —— 收表那一步併進來之後，
Confluence 那一組（`PAGE_ID`／`CONFLUENCE_URL`／`CONFLUENCE_TOKEN`）也填在
這裡，不再有第二個 `get_variadic_tables.conf`，也不再需要把設定檔用
`--config` 傳下去。Jira 那一組（網址、權杖，上傳附件要寫入權限）照舊。

## 只傳 PNG

`.txt` 照樣產出（留在這一次的資料夾裡當證據），但不上傳 —— 票上要的是看得懂的
圖，純文字在那裡只是把附件清單洗長。要改用 `UPLOAD_SUFFIX`。
"""

import argparse
import datetime
import io
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile

# ===========================================================================
# 設定區：常要改的就這些
#
# 四個小組：這台機器上的佈局 → Confluence → Jira → 上傳 → 那個系統上。最後
# 兩小組是原本那兩支腳本的設定區，併進來之後擺在同一個設定區的尾巴。
#
# 寫法（兩支腳本同一套，改的時候照著走）：
#
#   * 大段用 `# ===` 橫幅（寬 77），小組用 `# --- 標題 ---`（寬 75）
#   * 每個設定上面先一句話講「它是什麼」，要補細節就空一行再寫
#   * 有幾個值可以選的列成 `#   值   說明`，預設的那一個標「（預設）」
#   * 憑證一律附「**填在設定檔裡，不要填在這裡**」
#   * 範本值一律是 PUT_YOUR_..._HERE 或 example.com，好讓 _PLACEHOLDERS 認得
# ===========================================================================

# script_utils 那個資料夾的**上一層**。
#
# **留空＝這個檔案旁邊**（那個系統上的佈局：腳本和 script_utils 擺在一起）；
# 在專案原樹裡跑的時候會自己多掛一條 ../scripts。兩條都掛，誰在就用誰，所以
# 「全部擠在同一個資料夾」這種佈署不用填。詳見「script_utils 掛在哪」那一段。
UTILS_PATH = ""

# 第 3、4 步的名字。那兩步已經併進這個檔案，這兩個字串現在只是
# _ENTRY_BY_SCRIPT 的鍵，以及印出來那一行「可以直接貼到終端機」的字樣。
GET_SCRIPT = "get_variadic_tables.py"
RUN_SCRIPT = "run_variadic_tables.py"

# 消費端那兩支（parsing_VariadicTable*.py）在哪。留空＝交給
# run_variadic_tables.py 自己的預設（它的設定區／scripts/log_info/log_script）。
#
# 那兩支在 add-log-info-tab 那個 branch 上；兩邊合併之前，這裡要指到有它們的
# 那一份 checkout。
SCRIPT_DIR = ""

# 子行程用哪一個 python。留空＝跑這一支的那一個。
PYTHON = ""

# --- Confluence（第 1 步「收表」用的） -----------------------------------
#
# 收表那一步併進這個檔案之後，這三個就是它直接讀的值，不再有第二個
# get_variadic_tables.conf，也不再需要把設定檔用 --config 傳下去。
#
# 離線（`--file`）不需要這三個 —— 那時候不連線，所以也不檢查範本值。

# 要讀哪一頁。瀏覽器網址列那個 pageId。
PAGE_ID = "PUT_YOUR_PAGE_ID_HERE"

# 站台網址，**要帶 context path**（API 的根是這個值後面接 /rest/api）。
CONFLUENCE_URL = "https://wiki.example.com"

# Confluence 的 personal access token。**填在設定檔裡，不要填在這裡** ——
# 這個檔案會進版控。
#
# ⚠️ 和 Jira 的是**兩組不同的權杖**，不能互用。只讀頁面，唯讀的服務帳號權杖
# 就夠。
CONFLUENCE_TOKEN = "PUT_YOUR_CONFLUENCE_PAT_HERE"

# --- Jira ----------------------------------------------------------------

# 站台網址，**要帶 context path**（API 的根是這個值後面接 /rest/api/2）。
JIRA_URL = "https://jira.example.com"

# Jira 的 personal access token。**填在設定檔裡，不要填在這裡** —— 這個檔案
# 會進版控。
#
# ⚠️ **上傳附件要寫入權限** —— 唯讀的權杖會在最後一步才回 403，而那時候圖都
# 畫好了。
JIRA_TOKEN = "PUT_YOUR_JIRA_PAT_HERE"

# 自簽憑證的站台設成 False。
VERIFY_SSL = True

# 一次請求等多久（秒）。附件是 multipart，比一般請求久一點。
TIMEOUT_SECONDS = 60

# --- 上傳 ----------------------------------------------------------------

# 要傳哪些副檔名。預設只傳 PNG —— 票上要的是看得懂的圖，`.txt` 在附件清單裡
# 只是把它洗長（檔案照樣留在這一次的資料夾裡）。
UPLOAD_SUFFIX = (".png",)

# 同名的附件已經在那張單上了就跳過。
#
# Jira **不會覆蓋**同名附件，它會在檔名後面加序號，所以同一張單跑第二次就會
# 多一份長得幾乎一樣的附件。一次 GET 換「重跑不會長出第二份」。
#
# 設成 False 就每次都傳（那張單上會有兩份）。
SKIP_EXISTING = True

# 不照 Pattern 挑列，整份產物都跑（＝給跑圖那一步 --all-patterns）。
#
# 跑圖那一支預設把頁面上的 `Pattern` 欄當成「這一列適用於哪一隻 log」，拿它和
# log 判定下一行的 **pattern name** 比。那個假設不成立的時候（那一欄寫的是別的
# 東西、或是頁面就是要對所有 log 都套），**一列都挑不到 → 它回 2 → 這一支回 2
# 並且說「跑圖那一步沒跑成」**。
#
# 設成 true 就把那個篩選整個關掉。
RUN_ALL_PATTERNS = False

# 要不要叫消費端只產 PNG（不產 .txt）。預設 False —— `.txt` 不上傳，但留在這
# 一次的資料夾裡是出事時的線索（圖上看不出來的空白、對齊都在那裡面）。
RUN_PNG_ONLY = False

# --- 那個系統上（host 模式） ---------------------------------------------

# fa_helper.py 在哪個資料夾。留空＝只靠 Python 自己的搜尋路徑（跑腳本的時候，
# `sys.path[0]` 就是**那個 .py 所在的資料夾**）。
#
# 為什麼需要這一個：`add_analysis_note.py` 跑得起來、這一支「exit 2 而且什麼都
# 沒說」，最可能的成因就是**兩支不在同一個資料夾**，而 fa_helper.py 只在那一支
# 旁邊。那時候這一支的 `import fa_helper` 會失敗 → 它以為自己是在命令列上跑 →
# 沒有 --issue／--log → argparse 印一行 usage 到 stderr 並且 exit 2，而那個系統
# 看不到 stderr。
#
# 填 add_analysis_note.py（或 fa_helper.py）所在的那個資料夾就行。
HOST_MODULE_PATH = ""

# --- 被別人叫起來的時候（n8n、CI、排程…） --------------------------------

# 「找不到」不算失敗 —— 退出碼回 0。
#
# 指的是這兩種（兩種都卡在 `run`，見 fail_reason()）：
#
#   規則頁上一列都沒對上這份 log 的 Pattern
#   跑完了，但規則頁上那幾張表不在這份 log 裡
#
# 外加「有傳上去，只是其中幾張 log 裡沒有」。這幾種都是**這份 log 和那一頁對不
# 起來**，不是工具壞了 —— 而對不起來是常態（一頁上本來就會有別隻 log 的列）。
#
# **不包含**這些，它們照樣非 0：設定沒填、log 路徑不對、Confluence 拿不到那一頁、
# 清單讀不開、傳不上去，以及消費端那兩支**不在或太舊**（那是真的壞了，只是症狀
# 剛好也是「什麼都沒產出」—— 靠它自己訊息裡的字樣認，見 _BROKEN_MARKERS）。
#
# 訊息照樣講得清清楚楚（fa.log／run.log／boot.log 都有），只是退出碼不喊。
NOT_FOUND_IS_OK = True

# 退出碼一律回 0。
#
# 為什麼要有這一個：這幾支的非 0 有一半是**「跑完了但不完整」**（某張表在這份
# log 裡沒有圖、某一張傳不上去），不是「爆了」。而 n8n 的 Execute Command、CI 的
# step、`set -e` 的 shell **一律把非 0 當失敗** —— 於是一筆不完整就把整串都停
# 下來，可是後面那幾筆和它一點關係也沒有。
#
# 打開之後真正的狀態**不會消失**，它在：
#   * stdout 那一行 JSON（RESULT_JSON —— 打開這一個的時候預設就會印）
#   * runs.jsonl 的 "code" 與 "stage"
#   * run.log／boot.log
# 叫的人要判斷就**讀那一行 JSON，不要讀退出碼**。
#
# ⚠️ 連「設定錯」「圖一張都沒有」「全部傳不上去」也會變成 0。所以打開它就一定要
# 讀 JSON，不然失敗會變成完全沒有人知道。
EXIT_ZERO_ALWAYS = False

# 把這一次的結果寫成一行 JSON。
#   ""        不寫
#   "-"       寫到 stdout（叫的人直接接走）
#   <路徑>    寫到那個檔（每一次覆蓋）
#
# 內容和 runs.jsonl 的那一行一樣：run、code、stage、issue、log、dir、uploaded、
# skipped、failed、missing、attached、secs。
#
# EXIT_ZERO_ALWAYS 打開而這一個留空的時候**自動當成 "-"** —— 不然狀態就真的沒有
# 任何地方看得到了。
RESULT_JSON = ""

# 子行程失敗的時候，把它自己輸出的最後幾行往上送（fa.log 與 boot.log）。
#
# 為什麼要有這一個：那兩支**自己把原因印得很清楚**（哪一列對不上、哪個標題在這份
# log 裡沒有、那一份 checkout 太舊…），但那些話走的是它們的 stdout／stderr，
# 被這一支收進 run.log 的 DEBUG 裡。於是那個系統上看到的只有「跑圖那一步沒跑成」
# —— 真正的原因在磁碟上，而看訊息的人不知道要去翻。
#
# 只在**失敗**的時候送，而且只送最後幾行（開了 -v 的話那份輸出有上百行，整份
# 送過去會把那個系統的畫面洗掉）。設成 0 就不送。
CHILD_TAIL_ON_FAIL = 20

# 最早的那幾行訊息寫到哪個檔（在 fa.log 接上之前就寫）。相對路徑是相對於
# HOST_LOG_DIR，**HOST_LOG_DIR 沒填就寫在這個 .py 旁邊**。留空＝不寫。
#
# 只有出事的時候才會寫到它，所以平常不會長出這個檔。
#
# 為什麼要有它：`fa.log()` 接上之前出的事，那個系統上一行都看不到。有這一份的話
# 「exit 2 而且什麼都沒說」至少在磁碟上留得下原因。
BOOT_LOG_NAME = "boot.log"

# run.log、runs.jsonl、產物、圖放哪。
#   ""（預設）  每一次跑開一個臨時資料夾
#   路徑        就放這裡，底下再分日期與那一次
#
# **建議填一個固定路徑** —— 臨時資料夾會被系統清掉，而「出事之後才想去看」的
# 時候它多半已經不在了。
HOST_LOG_DIR = ""

# 要不要把 DEBUG 也送給那個系統。**這一個只管送給它的那一路** —— 寫進 run.log
# 的那一路由 HOST_FILE_VERBOSE 決定，兩者分開。
#
# 分開是刻意的：那個系統只有一種等級，而且所有單號的訊息混在一起，DEBUG 全送
# 會把畫面淹掉，所以這一個實務上永遠是 False；但出事時要看的正是 DEBUG 等級的
# 東西（每一次下的指令、每一個產出的檔）。分開之後畫面乾淨、檔案齊全。
HOST_VERBOSE = False

# 送給那個系統的**最低等級**。低於它的那幾行只進 run.log。
#
#   "debug"   全送（等於 HOST_VERBOSE = true）
#   "info"    預設，和以前一樣
#   "warn"    只送 WARN 與 ERROR
#   "error"   只送 ERROR
#   "off"     一行都不送 —— **只有 emit 的那一段會出去**
#
# "off" 是給「那個系統上只想看到自己那一段字」的人用的：emit 不受這個設定影響，
# 失敗時的 emit 由 HOST_EMIT_ON_FAIL 決定。run.log 照樣寫滿，出事還是查得到。
HOST_LOG_LEVEL = "info"

# run.log 要不要連 DEBUG 一起寫。
HOST_FILE_VERBOSE = True

# 失敗的時候要不要 emit 一段文字到票上。
#
#   "actionable"（預設）只在**看票的人幫得上忙**的那幾步 emit：upload（傳不
#                       上去）、run（規則頁和這份 log 對不起來）、get（那一頁
#                       拿不到或解不開）。那幾種都是「頁面要改」或「圖還沒到」，
#                       而看票的人正是能處理的人
#   "upload"            只有上傳那一步（以前的預設）
#   "always"            任何失敗都 emit
#   "never"             一律不 emit
#
# 為什麼預設不是 "always"：設定沒填、log 路徑不對、清單讀不開 —— 這幾種是這台
# 機器自己的事，原因**全都在 run.log 裡**，貼到票上只是讓看票的人讀一段他幫不上
# 忙的訊息。
#
# 也收 true／false：true 等於 "always"、false 等於 "never"。
#
# **這一個和 HOST_LOG_LEVEL 是兩回事。** HOST_LOG_LEVEL 管 fa.log() 那一路
# （過程），這一個管 fa.emit() 那一路（結果）。只想讓 EMIT_ITEM_FORMAT 那一段
# 出去、失敗時什麼都不要送的話，兩個都要設：
#
#     HOST_LOG_LEVEL = off
#     HOST_EMIT_ON_FAIL = never
HOST_EMIT_ON_FAIL = "actionable"

# 每一行訊息前面要不要帶 run id。帶著它，那個系統的畫面上混了幾十個單號也撈得
# 出同一次執行 —— 而且那個字串就是磁碟上資料夾的名字。那是兩邊唯一的橋。
LOG_RUN_ID = True

# 那個系統只有一種等級，不帶等級名的話 DEBUG 和 ERROR 在它的畫面上長得一樣。
LEVEL_MARKS = {"debug": "[DEBUG] ", "info": "[INFO ] ",
               "warn": "[WARN ] ", "error": "[ERROR] "}

# 這一次的訊息全文寫到哪個檔。留空＝不寫。
RUN_LOG_NAME = "run.log"

# 一次一行的索引（JSON Lines），寫在日期那一層。留空＝不寫。
RUNS_INDEX_NAME = "runs.jsonl"

# run id 與資料夾名怎麼組。{date}／{time}／{issue} 會被換掉。
RUN_ID_FORMAT = "{date}-{time}-{issue}"
RUN_LEAF_FORMAT = "{time}-{issue}"

# 拿不到單號時，名字裡那一段用什麼字。
RUN_NO_ISSUE = "no-issue"

# 同名資料夾最多往後找幾個（-2、-3…）。同一個單號在同一秒跑兩次才會用到。
DIR_COLLISION_LIMIT = 50

# emit 出去的內容。
#
#   "attachments"（預設）  Jira wiki markup：**照上傳順序**，一張圖一段附件連結
#                          ＋內嵌圖。見 EMIT_ITEM_FORMAT
#   "report"               給人讀的那一段（上傳了哪幾張、照什麼順序、哪幾張沒有圖）
#   "hello"                固定送 EMIT_HELLO —— 接通那個系統時用的
EMIT_MODE = "attachments"

# EMIT_MODE 是 "hello" 時送出去的字串。
EMIT_HELLO = "Hello world"

# --- EMIT_MODE = "attachments" 的版型 ------------------------------------
#
# 一張圖一段，`{name}` 換成檔名、`{width}`／`{height}` 換成下面兩個值。
#
# 這是 **Jira 的 wiki markup**，兩行各做一件事：
#
#     - [^檔名.png]                        項目符號 + 附件連結（點了會下載）
#     !檔名.png|width=900,height=800!      內嵌那張圖，指定顯示尺寸
#
# ⚠️ 內嵌那一行的 `!` 後面**不可以有空白**，而且檔名和 width 之間是 `|`（直線），
# 不是 `l`（小寫 L）。這兩個打錯的話 Jira 不會把它當巨集，票上會看到字面的
# `!檔名.png|width=…!`。
EMIT_ITEM_FORMAT = "- [^{name}]\n!{name}|width={width},height={height}!"

# 內嵌圖的顯示尺寸。
EMIT_IMAGE_WIDTH = 900
EMIT_IMAGE_HEIGHT = 800

# 兩段之間放什麼。預設空一行。
EMIT_ITEM_JOIN = "\n\n"

# 失敗時 emit 的那一段最多列幾行原因、每一行最多幾個字元。票上是給人讀的，而
# requests 的連線錯誤一行就三百多個字元 —— 全文在 run.log 裡。
MAX_EMIT_ERRORS = 5
MAX_EMIT_ERROR_CHARS = 200

# 中間那兩份產物的檔名（都落在這一次的資料夾裡）。
ARTIFACT_NAME = "variadic_tables.json"
MANIFEST_NAME = "manifest.json"

# --- 第 1 步「收表」（原 get_variadic_tables.py 的設定區） ---------------

# 兩個區段的標題。要和頁面上**完全一樣**（前後的項目符號會自己剝掉）。
NORMAL_TITLE = "Normal_Table"
HIGHLIGHT_TITLE = "Highlight_Table"

# 欄位的標頭。對欄靠的是**名稱**不是第幾欄，所以頁面上欄序可以調、可以多一欄
# 備註。改這裡就等於改頁面上那一格要寫什麼字。
FIELD_NO = "#"
FIELD_PATTERN = "Pattern"
FIELD_NAMES = "Variadic Table Name"
FIELD_RULE = "Rule"

# --- 切割 ----------------------------------------------------------------
#
# 兩欄的 `|` 是**兩個不同的意思**，這點填表的人最容易搞混：
#
#   Variadic Table Name   alpha | beta | gamma      ← 分開「項目」
#   Rule                  alpha | ERROR | red       ← 分開一條規則的「欄位」
#
# 換行也是：表名那一欄的換行只是排版，規則那一欄**一行就是一條規則**。
#
# 為什麼這樣分配：切錯的時候，欄位數不對**抓得到**（固定 2 或 3 欄，數一下就
# 知道），而規則之間黏在一起或斷開**抓不到**（沒有「應該有幾條」可以對照）。
# 所以會出錯但抓得到的那一層交給符號，出錯就神不知鬼不覺的那一層交給換行 ——
# 換行記在 storage 的結構裡（<p>、<br/>、<li>），不是記在文字裡，所以關鍵字裡
# 不管打了什麼都污染不到隔壁那一條。

# 「Variadic Table Name」那一欄，項目之間。
SEPARATOR = "|"

# 「Rule」那一欄，一條規則裡的欄位之間。
#
# 預設和 SEPARATOR 同一個字，但刻意分成兩個名字 —— 它們是兩個不同的概念，哪天
# 要讓其中一個改掉的時候不會被迫兩個一起改。
RULE_SEPARATOR = "|"

# 相容寫法：用逗號寫的照樣吃，全形半形都收。
#
# **只用在「Variadic Table Name」那一欄。** 規則那一欄不吃 —— 關鍵字十之八九是
# 從 log 抄出來的，而 log 裡逗號到處都是（七份範例 log：`|` 出現 0 次、逗號
# 28 次）。
#
# 設成 () 就完全不吃逗號。
SEPARATOR_ALIASES = (",", "，")

# 認得的底色。**只用來警告，不會擋下來** —— 列不全的話擋人家的頁面更糟。
#
# 這個清單真正的用處是當「關鍵字或欄位標題裡混進一個 `|`」的安全網：那種情況會
# 剛好切出四欄，而最後一欄會是一個不像顏色的字串。欄位數對的時候這是唯一看得
# 出來的徵兆。
#
# 消費端（parsing_VariadicTable_Highlight.py）吃的是 Pillow 認得的字串，所以
# `#ffd6d6` 和 `pink` 都行。**沒有 `default` 這個顏色** —— 要用預設就整個欄位
# 不要寫，寫了 `default` 消費端會在畫圖的時候才爆掉，離這裡很遠。
#
# 設成 () 就完全不檢查。#RRGGBB 一律放行。
KNOWN_COLORS = ("red", "orange", "yellow", "green", "blue", "purple",
                "pink", "grey", "gray", "white")

# --- 產物 ----------------------------------------------------------------

# JSON 寫到哪個檔。相對路徑是**相對於這個腳本所在的資料夾**，不是執行時的工作
# 目錄 —— 這樣從哪裡跑都會寫到同一個地方。命令列的 -o 優先，而且照一般習慣，
# 相對於執行時的工作目錄。設成 "" 就印在 stdout。
OUTPUT_JSON = "variadic_tables.json"

# --- 第 2 步「跑圖」（原 run_variadic_tables.py 的設定區） ---------------

# 那兩支腳本的檔名。
HIGHLIGHT_SCRIPT = "parsing_VariadicTable_Highlight.py"
NORMAL_SCRIPT = "parsing_VariadicTable.py"

# 預設吃哪一份產物。相對路徑是**相對於這個腳本所在的資料夾**，和
# get_variadic_tables.py 的 OUTPUT_JSON 同一套，所以兩支不給參數就會對上。
INPUT_JSON = "variadic_tables.json"


# ===========================================================================
# 外部設定檔
#
# 格式刻意是最笨的那一種：一行一個 `名字 = 值`，`#` 開頭是註解，值取到行尾。
#
# 不用 configparser：它預設會把值裡的 `%` 當成插值語法，而 API key 裡出現 `%`
# 一點都不稀奇 —— 那會變成一個看不懂的 InterpolationSyntaxError。也不用 JSON：
# 這個檔是手打的，JSON 的引號和逗號只會讓人打錯。
#
# 只切第一個 `=`，所以值裡面有 `=`、`:`、空白都沒關係（網址和權杖都會有）。
# 值兩端成對的引號會去掉，要保留前後空白就靠那一對引號。
# ===========================================================================

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_HERE)

_CONFIG_NAME = "attach_variadic_tables.conf"
_QUOTES = ("'", '"')


def _as_bool(value):
    """設定檔裡的 true／false。

    **不能直接拿字串當真假值** —— 非空字串一律是真，所以 `HOST_VERBOSE = False`
    會變成「開著」，而且不會有任何一行警告。
    """
    text = value.strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    raise ValueError("要 true 或 false，收到 %r" % value)


def _as_int(value):
    """設定檔裡的整數。轉不過去就讓 ValueError 冒出去，由呼叫端喊。"""
    return int(value.strip())


def _as_text(value):
    r"""設定檔裡的 \n 與 \t 換成真正的換行與 tab。

    設定檔是**一行一個設定**，所以多行的值寫不進去 —— 而 EMIT_ITEM_FORMAT 本來
    就是兩行的東西（附件連結一行、內嵌圖一行）。不解的話 `\n` 會原樣留在字串裡，
    票上就看到字面的 `\n`，而那是用眼睛看設定檔**看不出來**的。

    不用 codecs 的 unicode_escape：它會把中文（UTF-8 的位元組）解壞。只換這兩個
    就夠，`\\n` 想要字面的反斜線加 n 的人自己寫 `\\\\n`。
    """
    return (value.replace("\\\\", "\x00")
                 .replace("\\n", "\n")
                 .replace("\\t", "\t")
                 .replace("\x00", "\\"))


# 設定檔管得到哪些名字。值是轉型別的函式，None＝照字串收。
#
# 沒列在這裡的名字只能改這個檔案的設定區 —— 它們不是「每台機器不一樣」的東西。
_CONFIG_KEYS = {
    # --- 這台機器上的佈局 ---
    # 那個系統上的路徑多半和版控裡的佈局不一樣，所以它也歸設定檔管 —— 不然
    # 每次佈署都得改這個檔案本身。
    "UTILS_PATH": None,
    # --- Confluence：第 1 步「收表」用的 ---
    # 轉給收表那一步的（見設定區）。這一支只看它們「有沒有填」，不看值。
    "PAGE_ID": None,
    "CONFLUENCE_URL": None,
    "CONFLUENCE_TOKEN": None,
    # --- Jira：最後一步「上傳」用的 ---
    "JIRA_URL": None,
    "JIRA_TOKEN": None,
    "VERIFY_SSL": _as_bool,
    "TIMEOUT_SECONDS": _as_int,
    # --- 消費端與中間那一份 JSON ---
    # 那一份 JSON 是第 1 步寫出、第 2 步讀進的。完整流程不看這兩個 —— 那時候
    # 檔名是這一次資料夾裡的 ARTIFACT_NAME；單獨跑 get／run 子指令才用得到。
    "SCRIPT_DIR": None,
    "OUTPUT_JSON": None,
    "INPUT_JSON": None,
    # --- 那個系統上：這一次的東西放哪 ---
    "HOST_LOG_DIR": None,
    "HOST_MODULE_PATH": None,
    "BOOT_LOG_NAME": None,
    "CHILD_TAIL_ON_FAIL": _as_int,
    # --- 被別人叫起來的時候（n8n、CI、排程…）---
    "NOT_FOUND_IS_OK": _as_bool,
    "EXIT_ZERO_ALWAYS": _as_bool,
    "RESULT_JSON": None,
    # --- 那個系統上：訊息與 emit ---
    "HOST_VERBOSE": _as_bool,
    "HOST_LOG_LEVEL": None,
    "HOST_FILE_VERBOSE": _as_bool,
    "HOST_EMIT_ON_FAIL": None,
    # --- emit 的內容與版型 ---
    "EMIT_MODE": None,
    "EMIT_HELLO": None,
    "EMIT_ITEM_FORMAT": _as_text,
    "EMIT_IMAGE_WIDTH": _as_int,
    "EMIT_IMAGE_HEIGHT": _as_int,
    "EMIT_ITEM_JOIN": _as_text,
    # --- 上傳 ---
    "SKIP_EXISTING": _as_bool,
    "RUN_PNG_ONLY": _as_bool,
    "RUN_ALL_PATTERNS": _as_bool,
}

# 不是這支的設定，但看到了要**安靜地**跳過 —— 那不是打錯。
#
# CONFIG_PATH 是 add_analysis_note.py 的設定（設定檔要去哪裡讀）。這一支的
# _config_file() 寫死讀旁邊的 attach_variadic_tables.conf，所以那個名字對這一支
# 沒有意義；但兩支的設定檔被接成同一個檔（symlink）的時候會看到它，那時候喊一聲
# 「不認得」只是噪音。
#
# 刻意列名字而不是「不認得的一律安靜跳過」：打錯的設定名如果被當成沒填，症狀是
# 「我明明設了」，而那是 _CONFIG_KEYS 那張清單真正要擋的事。
#
# ⚠️ **OUTPUT_JSON 不要再加回來。** 收表那一步還是獨立的 get_variadic_tables.py
# 的時候它確實是「別支的設定」；那一步併進這個檔案之後，它就是這一支自己的設定
# （設定區宣告、artifact_path() 在用、也列在 _CONFIG_KEYS 裡）。這張清單在迴圈裡
# **比 _CONFIG_KEYS 先檢查**，所以留在這裡會讓設定檔中的 OUTPUT_JSON 被無聲丟掉。
_FOREIGN_KEYS = ("CONFIG_PATH",)

# 範本值 —— 還留著這些就是「還沒填」，不是一個設定。
#
# 兩組分開列：Jira 那一組是最後一步（上傳）要的，Confluence 那一組是第 1 步
# （收表）要的。`--no-upload` 不碰 Jira、`--file` 不碰 Confluence，所以檢查
# 的時候只問那一步真的需要的那幾個，不要整份一起問。
_JIRA_PLACEHOLDERS = {
    "JIRA_URL": "https://jira.example.com",
    "JIRA_TOKEN": "PUT_YOUR_JIRA_PAT_HERE",
}

_CONFLUENCE_PLACEHOLDERS = {
    "PAGE_ID": "PUT_YOUR_PAGE_ID_HERE",
    "CONFLUENCE_URL": "https://wiki.example.com",
    "CONFLUENCE_TOKEN": "PUT_YOUR_CONFLUENCE_PAT_HERE",
}

_PLACEHOLDERS = dict(_JIRA_PLACEHOLDERS)
_PLACEHOLDERS.update(_CONFLUENCE_PLACEHOLDERS)


def _still_placeholder(group=None):
    """回還沒填的設定名清單。group 不給就整份都看。"""
    table = group if group is not None else _PLACEHOLDERS
    return [name for name, example in table.items()
            if globals().get(name) == example]


def _config_file():
    return os.path.join(_HERE, _CONFIG_NAME)


# 設定檔的毛病。讀設定的時候 fa.log 和 run.log 都還不存在，所以先收著，等
# run.log 開出來再補講一次（見 run_once）。
_CONFIG_NOTES = []


def _complain(message):
    """設定檔的毛病：先寫 stderr，並且收著等會兒補講。

    **只寫 stderr 是不夠的** —— 那個系統看不到 stderr，所以「HOST_LOG_DIR 那一行
    打錯了」會完全無聲：設定沒收到 → 退回臨時資料夾 → 跑的人說「我明明填了，
    卻沒有 log」。收著之後 run.log 和 fa.log 都會看到同一句。

    讀設定的時候 logger 還沒掛上（它在 script_utils 底下，而 UTILS_PATH 本身
    是設定區的東西），所以這裡不能用 _say()。
    """
    _CONFIG_NOTES.append(message)
    sys.stderr.write("[設定檔] %s\n" % message)


def _read_config():
    """讀設定檔，回 {名字: 值}。檔案不在就回空的（不是錯誤）。"""
    path = _config_file()
    if not os.path.exists(path):
        return {}

    try:
        info = os.stat(path)
    except OSError as exc:
        _complain("看不到 %s：%s" % (path, exc))
        return {}

    # 裡面有權杖。別人讀得到就喊一聲 —— 不擋，但這件事必須講。
    if info.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        _complain("%s 別人也讀得到（裡面有權杖）。建議 chmod 600 %s"
                  % (path, path))

    try:
        text = io.open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as exc:
        _complain("讀不開 %s：%s" % (path, exc))
        return {}

    out = {}
    for number, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            _complain("%s 第 %d 行沒有 '='，跳過：%s" % (path, number, line))
            continue

        name, _, value = line.partition("=")
        name = name.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] in _QUOTES and value[-1] == value[0]:
            value = value[1:-1]

        if name in _FOREIGN_KEYS:
            continue        # 另一支的設定，見 _FOREIGN_KEYS
        if name not in _CONFIG_KEYS:
            _complain("%s 第 %d 行的 %r 不是這支看得懂的設定，跳過"
                      % (path, number, name))
            continue

        convert = _CONFIG_KEYS[name]
        if convert is None:
            out[name] = value
            continue
        try:
            out[name] = convert(value)
        except (TypeError, ValueError) as exc:
            _complain("%s 第 %d 行的 %s 轉不過去（%s），改用設定區的值"
                      % (path, number, name, exc))
    return out


def _apply_config():
    globals().update(_read_config())


# ===========================================================================
# script_utils 掛在哪
#
# 兩支腳本同一套：**預設就是這個檔案旁邊**，而不是版控裡的 ../scripts。那個
# 系統上的佈局是「腳本和 script_utils 擺在同一個資料夾」，所以預設要對準那
# 一邊；在專案原樹裡跑的時候再多掛一條 ../scripts。兩條都掛，誰在就用誰。
#
# 找不到的時候講清楚要放哪，不是丟一個 ImportError 出來。
# ===========================================================================

def _utils_parent():
    return UTILS_PATH or _HERE


def _mount_utils():
    """讓 `from script_utils import …` 找得到裝在這台機器上的那一份。

    不靠 sys.path[0]：腳本被別的程式 import 進去的時候沒有那一條（本機用假的
    fa_helper 驗 host 模式時就是這樣跑的）。所以自己算、自己掛。
    """
    where = _utils_parent()
    if where not in sys.path:
        sys.path.insert(0, where)
    # 專案原樹裡跑的時候，script_utils 在 ../scripts 底下。
    scripts = os.path.join(_REPO_ROOT, "scripts")
    if os.path.isdir(os.path.join(scripts, "script_utils")) \
            and scripts not in sys.path:
        sys.path.insert(0, scripts)


def _utils_root():
    """真的找到 script_utils 的那一層；找不到回空字串。

    子行程也要用它 —— 那兩支自己算的是「它們的上一層底下的 scripts/」，和這一支
    的佈局不一定一樣，所以這裡把找到的那一層透過 PYTHONPATH 傳下去。
    """
    for where in (_utils_parent(), os.path.join(_REPO_ROOT, "scripts")):
        if os.path.isdir(os.path.join(where, "script_utils")):
            return where
    return ""


def _check_utils():
    """script_utils 找不到的時候講清楚要放哪，而不是丟一個 ImportError。"""
    if _utils_root():
        return True
    sys.stderr.write(
        "找不到 script_utils。把那個資料夾放到 %s 旁邊，或填最上面的"
        " UTILS_PATH（也可以寫在 %s 裡）。\n"
        % (os.path.abspath(__file__), _CONFIG_NAME))
    return False


_apply_config()
_mount_utils()


# ===========================================================================
# host 轉接：訊息兩路、這一次自己的資料夾
# ===========================================================================

HOST_MODULE = "fa_helper"

_fa = None          # fa_helper 本身。host 模式才有值。
_HOST_IMPORT_ERROR = ""  # fa_helper 匯不動的原因。匯得動就是空的。
_run_id = ""        # 每一行訊息的前綴，也是磁碟上的路徑。
_log_handle = None  # run.log 的檔案物件。開得成才有值。
_log_pending = []   # run.log 還沒開之前的訊息，開好之後補寫進去。
_errors = []        # 這一次喊過的 ERROR，失敗時 emit 的就是它們。

# 現在是不是正在跑第 3／4 步。True 的時候那兩步的訊息只進 run.log，不送給那個
# 系統 —— 它們是「這一次做了什麼」的細節（每一張表、每一個檔），一次幾十行，
# 送上去會把那個系統的畫面洗掉，而那裡所有單號的訊息是混在一起的。
#
# 併成一個檔案之前這件事是免費的：那兩步是子行程，輸出整批收進來再用
# to_host=False 寫檔。現在是同一個行程，logger 直接走 _say()，所以要自己擋。
_IN_STEP = False


_LOG_PREFIX_RE = re.compile(r"^\[[-0-9 :.]+\]\s*\[\s*PY\s+\w+\s*\]\s*")


def _is_error_line(line):
    """子行程那一行算不算「錯誤」。

    認的是它自己的 logger 印出來的等級（script_utils/logger 的
    `[ PY ERROR ]`），外加 argparse 的 `prog: error:` —— 那兩種才是成因，其餘的
    INFO／DEBUG 是過程。
    """
    return "[ PY ERROR ]" in line or ": error:" in line


def _strip_log_prefix(line):
    """去掉 `[2026-12-23 16:21:25.828] [ PY ERROR ] ` 這一段。

    票上是給人讀的：時間戳對看票的人沒有意義（要對時間就去 run.log），留著只會
    把每一行推長一倍。
    """
    return _LOG_PREFIX_RE.sub("", line).strip()


def _boot_log(message):
    """在 fa.log 接上之前，先把一行寫到磁碟上。

    那個系統看不到 stderr，而「exit 2 而且什麼都沒說」正是這種還沒接上通道就
    結束的情形 —— 所以最早的那幾行要有地方可以留。寫不出來就算了（這一支不能
    因為寫不了 log 而失敗）。
    """
    if not BOOT_LOG_NAME:
        return
    # HOST_LOG_DIR 沒填就寫在這個 .py 旁邊 —— 這幾行只在出事時才寫，而「出事」
    # 正是最需要它的時候；放在腳本旁邊最好找（那個資料夾唯讀的話就寫不成，而
    # 寫不成也不該讓這一支失敗）。
    path = BOOT_LOG_NAME if os.path.isabs(BOOT_LOG_NAME) \
        else os.path.join(HOST_LOG_DIR or _HERE, BOOT_LOG_NAME)
    try:
        folder = os.path.dirname(path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("[%s] %s\n"
                         % (datetime.datetime.now()
                            .strftime("%Y-%m-%d %H:%M:%S"), message))
    except Exception:               # noqa: BLE001
        pass


def _host_candidates():
    """去哪裡找 fa_helper。順序就是優先序。

    `sys.path` 本來就有「這個 .py 所在的資料夾」（跑腳本時的 sys.path[0]），所以
    同一個資料夾的情形不必管。這裡多找的是**上一層**和**工作目錄** —— 那一支和
    這一支不在同一層、而 fa_helper 只在那一支旁邊的時候，差的就是這一條。
    """
    out = []
    if HOST_MODULE_PATH:
        out.append(HOST_MODULE_PATH)
    out.append(_HERE)
    out.append(_REPO_ROOT)                      # 上一層
    try:
        out.append(os.getcwd())
    except OSError:
        pass
    return [one for one in out if one and os.path.isdir(one)]


def start():
    """匯入得到 fa_helper 就是 host 模式。回 True／False。

    **這一支要在 import script_utils 之前叫**，和 add_analysis_note.py 的順序
    一樣（那一支是 `_HOST_MODE = start()` 之後才 `from script_utils import …`）。
    理由是：在那個系統上，`fa.log()` 是唯一看得到的輸出通道。start() 之前出的
    任何事（script_utils 不在、jira_utils 少一支、權限不對）都只會寫到 stderr，
    而那裡**沒有人看得到** —— 症狀就是「它跑不起來，而且什麼都沒說」。

    所以這裡只做 `__import__`，不碰 logger（那時候它還沒 import）。logger 的
    轉接在 import 成功之後由 _install_logger() 做。
    """
    global _fa, _HOST_IMPORT_ERROR

    for where in _host_candidates():
        if where not in sys.path:
            sys.path.append(where)      # append：不要蓋掉任何既有的模組

    try:
        _fa = __import__(HOST_MODULE)
    except ImportError as exc:
        # 兩種完全不同的情形，訊息要分得出來：
        #   模組根本不在        → 這一支是在命令列上跑的（正常）
        #   在、但它自己匯不動   → **那是個問題**，而且以前會被當成前一種，
        #                        無聲地掉進命令列模式然後 exit 2
        _HOST_IMPORT_ERROR = str(exc)
        found = [os.path.join(one, HOST_MODULE + ".py")
                 for one in _host_candidates()
                 if os.path.isfile(os.path.join(one, HOST_MODULE + ".py"))]
        if found:
            _boot_log("%s.py 在 %s，但匯不動：%s"
                      % (HOST_MODULE, found[0], exc))
        return False
    except Exception as exc:            # noqa: BLE001
        # fa_helper 自己在 import 的時候爆掉（不是 ImportError）。吞掉會變成
        # 「以為在命令列上跑」，而那是最難查的一種。
        _HOST_IMPORT_ERROR = "%s: %s" % (type(exc).__name__, exc)
        _boot_log("%s 匯入時爆掉：%s" % (HOST_MODULE, _HOST_IMPORT_ERROR))
        return False
    return True


def _install_logger():
    """把 script_utils 的 logger 接到 _say()。

    為了 `jira_utils` —— 它自己也會 log（送出去的請求、回來的狀態碼），而那幾行
    在出事時正是要看的東西。不接的話它們會走 stderr，而那個系統的畫面上看不到
    stderr。

    換的是**模組物件上的屬性**，不是 sys.modules 裡那一份（add_analysis_note.py
    是換 sys.modules，因為它那四步是 exec 進來的，`from script_utils import
    logger` 會在那時候才綁名字）。這裡 jira_utils 綁的就是同一個模組物件，所以
    換屬性就夠，而且 import 之後再換也來得及。
    """
    if logger is None:
        return
    logger.debug = lambda msg, *a: _say("debug", msg, a)
    logger.info = lambda msg, *a: _say("info", msg, a)
    logger.warn = lambda msg, *a: _say("warn", msg, a)
    logger.error = lambda msg, *a: _say("error", msg, a)


def _write_log(line):
    """寫一行進 run.log。還沒開檔就先收著。

    log 不能把流程弄死：磁碟滿了、資料夾被收回去，都只是少一份線索，不該讓
    這一次上傳失敗。所以這裡任何例外都吞掉。
    """
    if not RUN_LOG_NAME:
        return
    if _log_handle is None:
        _log_pending.append(line)
        return
    try:
        _log_handle.write(line + "\n")
        _log_handle.flush()         # 中途被砍掉時，寫到哪裡算哪裡
    except Exception:               # noqa: BLE001
        pass


def _open_run_log(folder):
    """在那一次的資料夾裡開 run.log，並把先前收著的訊息補寫進去。"""
    global _log_handle

    if not RUN_LOG_NAME or _log_handle is not None:
        return
    try:
        handle = open(os.path.join(folder, RUN_LOG_NAME), "a",
                      encoding="utf-8")
    except (IOError, OSError) as exc:
        _say("warn", "開不出 %s（%s）—— 這一次只有那個系統那一份 log",
             (RUN_LOG_NAME, getattr(exc, "strerror", exc)))
        return

    _log_handle = handle
    pending, _log_pending[:] = list(_log_pending), []
    for one in pending:
        _write_log(one)


def _close_run_log():
    global _log_handle
    if _log_handle is None:
        return
    try:
        _log_handle.close()
    except Exception:               # noqa: BLE001
        pass
    _log_handle = None


_LEVEL_RANK = {"debug": 0, "info": 1, "warn": 2, "error": 3}


def _loud_enough(level):
    """這一行夠不夠格送給那個系統。"""
    floor = str(HOST_LOG_LEVEL).strip().lower()
    if floor in ("off", "none", "false"):
        return False
    if level == "debug" and not HOST_VERBOSE and floor != "debug":
        return False
    return _LEVEL_RANK.get(level, 1) >= _LEVEL_RANK.get(floor, 1)


def _say(level, msg, args=(), to_host=True, remember=True):
    """一行訊息送出去，回那一行組好的文字。

    兩個去處，等級不同：
      那個系統   `fa.log()`。HOST_VERBOSE 關著時不送 DEBUG，所有單號混在一起
      run.log    這一次自己的檔案。HOST_FILE_VERBOSE 開著就連 DEBUG 一起寫

    命令列模式沒有 fa，那一路改走 logger（stderr），run.log 那一路照舊 ——
    `--out-dir` 給了的話本機也留得下一份一模一樣的 run.log。

    ERROR 順手記下來：失敗的時候 emit 的是原因，而原因就是這幾行。
    """
    text = msg
    if args:
        try:
            text = msg % args
        except (TypeError, ValueError):
            # 格式字串和參數對不上不該讓流程死在 log 這一行上。
            text = "%s %r" % (msg, args)
    if level == "error" and remember:
        # remember=False 的那幾行不算「原因」—— 子行程的輸出是整批往上送的
        # （連它的 INFO／DEBUG 一起），收進 _errors 的話貼到票上會是一串時間戳
        # 和診斷雜訊，而不是成因。要記的那幾行由呼叫端自己挑，見 _run_step。
        _errors.append(text)

    # 第 3／4 步的訊息只落檔。ERROR 例外 —— 那是成因，看票的人要看得到。
    if _IN_STEP and level != "error":
        to_host = False

    mark = LEVEL_MARKS.get(level, "")
    tag = "[%s] " % _run_id if (LOG_RUN_ID and _run_id) else ""
    line = "%s%s%s" % (mark, tag, text)

    if _fa is None:
        # 命令列：照原本的 logger，等級和格式都和其他幾支一致。to_host=False
        # 的那幾行（子行程的輸出）不走這裡 —— 它們原樣往 stderr 流過去了，
        # 再經過 logger 一次會變成每一行印兩遍。
        #
        # logger 可能是 None —— script_utils 還沒 import 成功的時候，而那正是
        # 最需要講話的時刻（「找不到 script_utils」就是這樣報出來的）。
        if to_host:
            if logger is None:
                if level != "debug":
                    sys.stderr.write(line + "\n")
            else:
                getattr(logger, "warn" if level == "warn" else level)(
                    "%s", text)
    elif to_host and _loud_enough(level):
        _fa.log(line)

    if level != "debug" or HOST_FILE_VERBOSE:
        _write_log(line)
    return text


def _safe_name(text, fallback):
    """把一段字變成能當檔名的樣子。

    單號是那個系統給的，形狀不保證 —— 真的出現 "/" 或空白的話，不處理就會寫到
    別的資料夾去，或是開檔直接失敗。
    """
    cleaned = re.sub(r"[^0-9A-Za-z._-]+", "_", (text or "").strip())
    cleaned = cleaned.strip("_.")
    return cleaned or fallback


def _out_dir(day, leaf, given=""):
    """開這一次的資料夾，回 (路徑, 是不是臨時的, 實際用的名字)。

    撞名會讓路（`-2`、`-3`…）：同一個單號在同一秒跑兩次，不讓路的話兩次會寫進
    同一個資料夾，而第二次的 manifest 會蓋掉第一次的 —— 兩次都還在，但兩次都
    讀不懂。
    """
    root = given or HOST_LOG_DIR
    if not root:
        try:
            return tempfile.mkdtemp(prefix="variadic-"), True, leaf
        except OSError as exc:
            _say("error", "開不出臨時資料夾：%s", (exc,))
            return None, False, leaf

    base = os.path.join(root, day)
    for index in range(1, DIR_COLLISION_LIMIT + 1):
        name = leaf if index == 1 else "%s-%d" % (leaf, index)
        folder = os.path.join(base, name)
        try:
            os.makedirs(folder)
            return folder, False, name
        except OSError as exc:
            if not os.path.isdir(folder):
                _say("error", "開不出 %s：%s", (folder, exc))
                return None, False, leaf
            # 已經有了：讓路給下一個名字。
    _say("error", "%s 底下連續 %d 個名字都被佔著", (base, DIR_COLLISION_LIMIT))
    return None, False, leaf


def _write_runs_index(folder, record, temporary=False):
    """一次一行寫進日期那一層的 runs.jsonl。

    附加寫入（"a"）而且一次一行：兩次執行同時結束也不會切掉對方。失敗只少一份
    線索，不該讓這一次失敗，所以例外吞掉。

    **臨時資料夾那一條例外：寫在資料夾裡面。** 平常的佈局是
    `<HOST_LOG_DIR>/<日期>/<時間-單號>/`，索引寫在上一層（日期那一層）剛好是
    「這一天每一次執行各一行」。但 HOST_LOG_DIR 沒填的時候資料夾是
    `tempfile.mkdtemp()` 給的 `/tmp/variadic-XXXX`，它的上一層是 **/tmp** ——
    索引就會寫成 `/tmp/runs.jsonl`：
      * 跑的人永遠不會去那裡找
      * 那是所有人都寫得到的地方（別人先放一個同名的符號連結就有樂子了）
    所以臨時模式改寫進資料夾裡，那一次的東西全部待在一起。
    """
    if not RUNS_INDEX_NAME or not folder:
        return
    root = folder if temporary else os.path.dirname(folder.rstrip(os.sep))
    path = os.path.join(root, RUNS_INDEX_NAME)
    try:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as exc:        # noqa: BLE001
        _say("warn", "寫不進 %s：%s", (path, exc))


# ===========================================================================
# script_utils：**start() 之後**才 import
#
# 順序照 add_analysis_note.py（它是 `_HOST_MODE = start()` 之後才
# `from script_utils import …`）。在那個系統上 fa.log() 是唯一看得到的輸出，所以
# 任何會失敗的事都要等到它接上之後再做。
#
# import 失敗**不在這裡爆掉**：記下來，等 main()／host_main() 用 _say() 講出來。
# 以前這裡是「檢查不過就 sys.exit(2)」，而那在 host 模式下等於無聲地結束 ——
# 「它跑不起來，而且什麼都沒說」。
# ===========================================================================

_HOST_MODE = start()

logger = None
jira_utils = None
_IMPORT_ERROR = ""

try:
    from script_utils import logger                 # noqa: E402
    from script_utils import jira_utils             # noqa: E402
    # 第 1 步（收表）要用：把一頁 storage 拆成表格與格子。
    from script_utils import confluence_table_utils  # noqa: E402
except ImportError as _exc:                         # noqa: F841
    _IMPORT_ERROR = str(_exc)
else:
    if _HOST_MODE:
        _install_logger()


def _check_imports():
    """script_utils 搆不搆得到。搆不到就把「要放哪」講清楚，回 False。

    和 add_analysis_note.py 的 _check_utils() 同一個位置（main() 的第一件事），
    只是這一支要多報一件事：資料夾在、但裡面少了 jira_utils 之類的情形。那個
    系統上的 script_utils 可能是為了別的腳本佈的，不一定每一支都在。
    """
    if logger is not None and jira_utils is not None:
        # import 得到不代表是夠新的那一份。add_issue_attachment() 是
        # 「同步 script_utils：取 add-log-info-tab 的附件上傳」那個 commit 才加
        # 的，而那個系統上的 script_utils 可能是為了別的腳本先佈上去的舊抄本 ——
        # 不先問的話，前面幾步全部跑完、圖都畫好了，才在最後一步丟
        # AttributeError。
        if not hasattr(jira_utils, "add_issue_attachment"):
            _say("error", "那一份 script_utils 的 jira_utils 沒有 "
                          "add_issue_attachment()（%s）—— 太舊了。",
                 (getattr(jira_utils, "__file__", "?"),))
            _say("error", "上傳附件要那一支。換成和這個 branch 同一版的 "
                          "script_utils 再跑一次。")
            return False
        return True

    if not _utils_root():
        _say("error", "找不到 script_utils。把那個資料夾放到 %s 旁邊，"
                      "或填 UTILS_PATH（設定區或 %s 都可以）。",
             (os.path.abspath(__file__), _CONFIG_NAME))
    else:
        _say("error", "script_utils 找到了（%s），但 import 不起來：%s",
             (_utils_root(), _IMPORT_ERROR or "不知道為什麼"))
        _say("error", "這一支要的是 logger 和 jira_utils 這兩支。"
                      "那個資料夾裡少了哪一個檔，看上面那一行的名字。")
    return False


# ===========================================================================
# 第 1 步：收表 —— Confluence 那一頁 → JSON（原 get_variadic_tables.py）
# ===========================================================================

# ===========================================================================

def split_values(cell, aliases=()):
    """一格（段落清單）→ [值, ...]，順序照寫的順序。

    每一行各自切、再接成一串。**不是**先把行接成一句再切 —— 那樣會把行尾的
    分隔符號吃掉，`alpha |`＋`beta` 會變成一項 `alpha beta`。

    空項目直接丟掉（行尾多一個分隔符號、連打兩個、整格空白都算）。

    aliases 是「也當成分隔符號」的字。呼叫端逐欄決定 —— 逗號在表名那一欄是
    分隔符號，在規則那一欄是句子的一部分。
    """
    out = []
    for piece in cell:
        text = piece
        for alias in aliases:
            text = text.replace(alias, SEPARATOR)
        for value in text.split(SEPARATOR):
            value = value.strip()
            if value:
                out.append(value)
    return out


def dedupe(values, where, what, problems):
    """重複的值以第一個為主。大小寫視為同一個。

    不算錯（規格是「以第一個為主」），但要留一行 —— 悄悄少掉一項，之後沒人
    對得出來為什麼。
    """
    seen = {}
    out = []
    for value in values:
        key = value.lower()
        if key in seen:
            logger.warn("%s的「%s」裡 %r 重複了（已經有 %r），以第一個為主"
                        % (where, what, value, seen[key]))
            continue
        seen[key] = value
        out.append(value)
    return out


def parse_rule(text, where, names, problems):
    """一行 → (表名, 一條消費端形狀的規則)。解不開回 (None, None)。

        <表名> | <欄位標題> | <關鍵字> | <底色>
        <表名> | <欄位標題> | <關鍵字>            ← 底色不寫＝用消費端的預設

    四個欄位各是什麼：

      表名      這條規則要套在哪一張 variadic table 上。必須是這一列
                「Variadic Table Name」裡真的有的名字 —— 規則是靠名字指過去
                的，不是靠位置對應，所以兩邊的數量沒有關係。那一欄寫的是
                萬用字元樣式的話，這裡要**原樣照抄那個樣式**：這一欄比的是
                字面（大小寫不計），不是拿樣式再比對一次。
      欄位標題  那張表**表頭上**的欄位名稱（Result、device info check…）。
                消費端拿它去表頭第一列裡找欄位位置。**不吃萬用字元** ——
                它和表頭是字面比對。
      關鍵字    那一格要含有（或等於）什麼。**不吃萬用字元** —— 消費端比的是
                「含有」或「一字不差」（--match-mode）。
      底色      整列要塗的顏色。Pillow 認得的字串，#ffd6d6 或 pink 都行。

    表名打錯就報錯：那條規則會什麼都不做，而且不會有任何人發現 —— 這才是這張
    表真正會出的錯。欄位標題打錯**抓不到**（消費端的設計就是「那張表沒有這一欄
    就跳過那條規則」，那是正常情形不是錯誤），所以那個只能靠填的人自己看。
    """
    parts = [one.strip() for one in text.split(RULE_SEPARATOR)]

    if len(parts) < 3:
        problems.append(
            "%s的規則 %r 只有 %d 欄 —— 至少要「表名 %s 欄位標題 %s 關鍵字」"
            % (where, text, len(parts), RULE_SEPARATOR, RULE_SEPARATOR))
        return None, None
    if len(parts) > 4:
        problems.append(
            "%s的規則 %r 切出 %d 欄，最多 4 欄（表名 %s 欄位標題 %s 關鍵字 %s"
            " 底色）—— 欄位標題或關鍵字裡不可以有 %s"
            % (where, text, len(parts), RULE_SEPARATOR, RULE_SEPARATOR,
               RULE_SEPARATOR, RULE_SEPARATOR))
        return None, None

    table, title, keyword = parts[0], parts[1], parts[2]
    color = parts[3] if len(parts) == 4 else ""

    for value, what in ((table, "表名"), (title, "欄位標題"),
                        (keyword, "關鍵字")):
        if not value:
            problems.append("%s的規則 %r 的%s是空的" % (where, text, what))
            return None, None

    # 靠名字指過去，所以名字必須真的在。大小寫不計，和去重同一套。
    lowered = dict((one.lower(), one) for one in names)
    if table.lower() not in lowered:
        problems.append(
            "%s的規則 %r 指到的表名 %r 不在這一列的「%s」裡（這一列有：%s）"
            % (where, text, table, FIELD_NAMES,
               "、".join(names) if names else "(空的)"))
        return None, None

    # 底色只警告不擋：清單列不全的話擋人家的頁面更糟。
    if color and KNOWN_COLORS and not color.startswith("#") \
            and color.lower() not in KNOWN_COLORS:
        logger.warn("%s的規則 %r 的底色 %r 不在認得的清單裡（%s）—— 照樣收下，"
                    "但如果這不是顏色，檢查一下前面幾欄裡是不是混進了 %s"
                    % (where, text, color, "、".join(KNOWN_COLORS),
                       RULE_SEPARATOR))

    # 鍵名刻意就是消費端 --rules 吃的那三個。它用白名單擋不認得的欄位，所以
    # 這裡多一個鍵（譬如 table）整份就會被退掉 —— 表名留在外層的 title_filter。
    rule = {"title": title,
            "keyword": keyword,
            # 不寫就是 null，不是字串 "default" —— 消費端看到 null 會退回它自己
            # 的 DEFAULT_COLOUR，而「default」不是一個顏色，寫了它會在畫圖的
            # 時候才爆掉，離這裡很遠。
            "color": color or None}
    return lowered[table.lower()], rule


def read_runs(cell, where, names, problems):
    """規則那一格 → ([{title_filter, rules}, ...], [沒有規則的表名, ...])。

    runs 的一個元素＝消費端跑一次。**一行一條規則**，空行跳過。一張表可以有
    好幾條（你的 Result 欄要分別對 unsupport 和 cmderror 上不同顏色，那就是
    同一張表兩條）。

    `rules` 裡的順序照頁面上寫的順序 —— 消費端是「由上往下，第一條符合的就
    算數」，所以順序就是優先順序，不能重排。

    表名在「Variadic Table Name」裡、但一條規則都沒有的，**不進 runs**，而是
    進第二個回傳值：那幾張表照樣出圖，只是不上色。

    為什麼不是寫一條 problems 叫人搬去 Normal_Table：一個 pattern 底下最常見
    的情形就是「四張表都要圖，其中兩張要標顏色」，為了那兩張把另外兩張拆到
    另一個區段去，等於把一件事寫成兩列，而且兩列的 Pattern 還得各維護一份。
    這一欄本來就是「這一列有哪幾張表」，有沒有規則是另一件事。

    驅動腳本把它們交給**上色那一支**（`--rules []`），不是交給不上色那一支
    —— 消費端的輸出資料夾是照腳本檔名分的，所以填在哪一個區段就該進哪一個
    資料夾；同一列的圖散在兩個資料夾裡最難找。
    """
    by_table = {}
    seen = {}

    for line in cell:
        text = line.strip()
        if not text:
            continue
        table, rule = parse_rule(text, where, names, problems)
        if table is None:
            continue

        # 同一張表可以有好幾條規則，但「同一張表＋同一欄＋同一個關鍵字」出現
        # 兩次就是同一條寫了兩遍，照規矩留第一個。
        key = (table.lower(), rule["title"].lower(), rule["keyword"].lower())
        if key in seen:
            logger.warn("%s的規則 %r 和前面那條（%r）是同一張表、同一欄、同一個"
                        "關鍵字，以第一個為主" % (where, text, seen[key]))
            continue
        seen[key] = text
        by_table.setdefault(table, []).append(rule)

    # 照「Variadic Table Name」的順序排，不是照規則出現的順序 —— 那一欄的順序
    # 是填表的人看得到的，規則的順序不是。
    out = []
    plain = []
    for name in names:
        rules = by_table.get(name)
        if rules:
            out.append({"title_filter": name, "rules": rules})
        else:
            plain.append(name)

    # 留一行，但**不是** WARN：沒有規則是一種合法的寫法，不是毛病。只是它和
    # 「本來想上色卻把規則的表名打錯了」看起來一樣（那種會另外記一條
    # problems），所以哪幾張走了不上色那條路要講出來。
    if plain:
        logger.info("%s的「%s」裡有 %d 張沒有規則，照樣出圖、不上色：%s"
                    % (where, FIELD_NAMES, len(plain), "、".join(plain)))
    return out, plain


def one_line(cell, where, what, problems):
    """只會有一行的格子。多於一行報錯，回 None。"""
    if not cell:
        return ""
    if len(cell) > 1:
        problems.append("%s的「%s」有 %d 行，這一欄只能有一行：%s"
                        % (where, what, len(cell),
                           " ⏎ ".join(repr(one) for one in cell)))
        return None
    return cell[0].strip()


# ===========================================================================
# 二、一張表 → [{...}, ...]
# ===========================================================================

def read_table(table, where, with_rule, problems):
    """一張表 → 列的清單。有毛病的那一列跳過，其他照收。"""
    fields = {"no": FIELD_NO,
              "pattern": FIELD_PATTERN,
              "names": FIELD_NAMES}
    if with_rule:
        fields["rule"] = FIELD_RULE

    rows = confluence_table_utils.rows_as_dicts(table, fields, where, problems)

    out = []
    seen_no = {}
    for row in rows:
        at = "%s 第 %d 列" % (where, row["_row"])

        no = one_line(row["no"], at, FIELD_NO, problems)
        pattern = one_line(row["pattern"], at, FIELD_PATTERN, problems)
        if no is None or pattern is None:
            continue

        # 「# 就是 No，不可以重複」。重複的那一列整列不收 —— 收了的話用它的人
        # 得自己決定要哪一個，而那是我們現在就該回答的問題。
        if not no:
            problems.append("%s的「%s」是空的" % (at, FIELD_NO))
            continue
        if no in seen_no:
            problems.append("%s的「%s」是 %s，和第 %d 列撞號 —— 不可以重複"
                            % (at, FIELD_NO, no, seen_no[no]))
            continue
        seen_no[no] = row["_row"]

        names = dedupe(split_values(row["names"], SEPARATOR_ALIASES),
                       at, FIELD_NAMES, problems)
        one = {"no": no, "pattern": pattern, "variadic_table_name": names}

        if with_rule:
            # 規則和表名**沒有**數量關係 —— 規則是靠第一欄的表名指過去的，
            # 不是靠位置對應。見 parse_rule。
            #
            # 沒有規則的表名另外收成 plain_table_name：它們要走不上色那一支，
            # 和 runs 是兩條路。留在同一列而不是逼人搬去 Normal_Table ——
            # 見 read_runs。
            one["runs"], one["plain_table_name"] = read_runs(
                row["rule"], at, names, problems)

        out.append(one)
    return out


# ===========================================================================
# 三、一整頁 → JSON
# ===========================================================================

def titles_at(texts, name, problems):
    """那個標題在頁面上的位置。沒有或出現不只一次都報錯，回 None。"""
    hits = [at for at, text in texts if text.strip(" -*·•\t") == name]
    if not hits:
        problems.append("頁面上找不到區段標題「%s」（要完全相同，不能帶冒號或"
                        "其他標點）" % name)
        return None
    if len(hits) > 1:
        problems.append("區段標題「%s」在頁面上出現 %d 次 —— 只能有一個"
                        % (name, len(hits)))
        return None
    return hits[0]


def parse_page(storage, problems):
    """一頁的 storage → {"normal_table": [...], "highlight_table": [...]}。"""
    tables, texts, spans = confluence_table_utils.read_page(storage)

    # 合併儲存格會讓欄位整排左移，解析出來的東西看起來合法但是錯的。不預期有，
    # 所以直接停，不要「盡量解析」。
    if spans:
        for at, kind, value in spans:
            problems.append("第 %d 行第 %d 欄有合併儲存格（%s=%s）—— 這一頁不"
                            "應該有合併儲存格" % (at[0], at[1], kind, value))
        return None

    normal_at = titles_at(texts, NORMAL_TITLE, problems)
    highlight_at = titles_at(texts, HIGHLIGHT_TITLE, problems)
    if normal_at is None or highlight_at is None:
        return None

    if len(tables) != 2:
        problems.append("頁面上有 %d 張表，預期剛好 2 張（%s 一張、%s 一張）"
                        % (len(tables), NORMAL_TITLE, HIGHLIGHT_TITLE))
        return None

    # 版面必須是「標題→表→標題→表」。兩個標題先連著寫、表格擺在後面的話，
    # 「標題之後的第一張表」會兩個都指到同一張。
    first, second = sorted(tables, key=lambda one: one["at"])
    if not (normal_at < first["at"] < highlight_at < second["at"]):
        # 位置連「欄」一起印：storage 常常整頁擠成一行，只印行號的話四個位置會
        # 全部長得一樣，看不出誰在誰前面。
        where = lambda at: "第 %d 行第 %d 欄" % at
        problems.append(
            "版面不是「標題→表→標題→表」：%s 在%s、第一張表在%s、%s 在%s、"
            "第二張表在%s"
            % (NORMAL_TITLE, where(normal_at), where(first["at"]),
               HIGHLIGHT_TITLE, where(highlight_at), where(second["at"])))
        return None

    return {
        "normal_table": read_table(first, NORMAL_TITLE, False, problems),
        "highlight_table": read_table(second, HIGHLIGHT_TITLE, True, problems),
    }


# ===========================================================================
# 四、入口
# ===========================================================================

def fetch(page_id):
    """去 Confluence 拿一頁的 storage。"""
    from script_utils import confluence_utils

    info = confluence_utils.get_page_info(
        CONFLUENCE_URL, CONFLUENCE_TOKEN, page_id, expand="body.storage",
        timeout=TIMEOUT_SECONDS, verify_ssl=VERIFY_SSL)
    body = ((info or {}).get("body") or {}).get("storage") or {}
    return info, body.get("value") or ""


def out_path(given):
    """-o 相對於工作目錄，設定區的值相對於腳本所在的資料夾。"""
    if given:
        return os.path.abspath(given)
    if not OUTPUT_JSON:
        return ""
    if os.path.isabs(OUTPUT_JSON):
        return OUTPUT_JSON
    return os.path.join(_HERE, OUTPUT_JSON)


def main_get():
    parser = argparse.ArgumentParser(
        description="把 Confluence 那一頁的 Normal_Table 與 Highlight_Table "
                    "收成一份 JSON",
        epilog="例：get_variadic_tables.py -o variadic_tables.json")
    parser.add_argument("--page", help="改讀別的頁面 id，不動設定區的 PAGE_ID")
    parser.add_argument("--file", help="離線模式：解析存下來的 storage 檔，"
                                      "不連線（驗解析用）")
    parser.add_argument("-o", "--out", help="JSON 寫到這個檔（相對於工作目錄）；"
                                           "不給就看設定區的 OUTPUT_JSON")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（走 stderr）")
    args = parser.parse_args()

    if args.verbose:
        logger.set_verbose(True)

    problems = []
    source = {}

    if args.file:
        # 離線模式不需要網址也不需要權杖，所以不檢查範本值。
        logger.info("來源     : %s" % args.file)
        try:
            storage = io.open(args.file, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError) as exc:
            logger.error("讀不開 %s：%s" % (args.file, exc))
            return 2
        source = {"file": os.path.abspath(args.file)}
    else:
        page_id = args.page or PAGE_ID

        # 範本值擋在這裡。不擋的話會變成一個看起來像「找不到頁面」的 404。
        missing = [name for name in _still_placeholder(_CONFLUENCE_PLACEHOLDERS)
                   if not (name == "PAGE_ID" and args.page)]
        if missing:
            logger.error("下面這幾個設定還是範本裡的值，不是你的環境：")
            for name in missing:
                logger.error("  %s = %r" % (name, globals().get(name)))
            logger.error("填在設定區，或旁邊的 %s（設定檔優先）。"
                         % _config_file())
            return 2

        from script_utils import confluence_utils
        logger.info("來源     : %s 的頁面 %s" % (CONFLUENCE_URL, page_id))
        try:
            info, storage = fetch(page_id)
        except confluence_utils.ConfluenceError as exc:
            logger.error("拿不到頁面 %s：%s" % (page_id, exc))
            logger.error("404 的話先看 CONFLUENCE_URL 的 context path 對不對"
                         " —— API 的根是它後面接 /rest/api。")
            return 2
        source = {"page_id": str(page_id),
                  "page_title": (info or {}).get("title") or "",
                  "page_url": "%s/pages/viewpage.action?pageId=%s"
                              % (CONFLUENCE_URL.rstrip("/"), page_id)}
        logger.info("頁面     : %s" % source["page_title"])

    logger.info("storage  : %d 字元" % len(storage))

    parsed = parse_page(storage, problems)

    if parsed is None:
        logger.error("這一頁解不開：")
        for one in problems:
            logger.error("  %s" % one)
        return 1

    result = dict(source)
    result.update(parsed)
    result["problems"] = problems

    logger.info("%-8s : %d 列" % (NORMAL_TITLE, len(parsed["normal_table"])))
    logger.info("%-8s : %d 列" % (HIGHLIGHT_TITLE,
                                  len(parsed["highlight_table"])))
    for one in problems:
        logger.error("  %s" % one)

    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    target = out_path(args.out)
    if target:
        io.open(target, "w", encoding="utf-8").write(text)
        logger.info("寫出     : %s（%d 字元）" % (target, len(text)))
    else:
        sys.stdout.write(text)

    # 有毛病但東西產出來了：回 1，讓呼叫端知道這一份不完整。
    return 1 if problems else 0



# ===========================================================================
# 第 2 步：跑圖 —— JSON + log → PNG（原 run_variadic_tables.py）
# ===========================================================================

# 這一段要用的那一層：消費端那兩支的預設位置是從這裡算的。
_SCRIPTS_ROOT = os.path.join(_REPO_ROOT, "scripts")

# ===========================================================================

def artifact_path(given):
    """--json 相對於工作目錄，設定區的值相對於腳本所在的資料夾。"""
    if given:
        return os.path.abspath(given)
    if os.path.isabs(INPUT_JSON):
        return INPUT_JSON
    return os.path.join(_HERE, INPUT_JSON)


def load_artifact(path):
    """讀產物。回 dict；讀不開或形狀不對回 None。"""
    try:
        text = io.open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as exc:
        logger.error("讀不開 %s：%s" % (path, exc))
        logger.error("這一份是 get_variadic_tables.py 產的 —— 先跑它。")
        return None

    try:
        data = json.loads(text)
    except ValueError as exc:
        logger.error("%s 不是合法的 JSON：%s" % (path, exc))
        return None

    if not isinstance(data, dict) or ("normal_table" not in data
                                      and "highlight_table" not in data):
        logger.error("%s 不像 get_variadic_tables.py 的產物 —— 最外層要是一個"
                     " dict，而且至少要有 normal_table 或 highlight_table。"
                     % path)
        return None

    return data


def describe(data):
    """產物是從哪一頁來的，印一行。"""
    if data.get("page_url"):
        return "%s（%s）" % (data.get("page_title") or "?", data["page_url"])
    if data.get("file"):
        return "離線檔 %s" % data["file"]
    return "(來源不明)"


def show(data):
    """--list：把這份產物裡有什麼攤出來，什麼都不跑。"""
    sys.stdout.write("來源：%s\n" % describe(data))

    sys.stdout.write("\nnormal_table（不上色）\n")
    for row in data.get("normal_table") or []:
        sys.stdout.write("  #%-3s pattern=%-12s %s\n"
                         % (row.get("no") or "?",
                            row.get("pattern") or "(空白)",
                            "、".join(row.get("variadic_table_name") or [])
                            or "(沒有表名)"))

    sys.stdout.write("\nhighlight_table（上色）\n")
    for row in data.get("highlight_table") or []:
        sys.stdout.write("  #%-3s pattern=%-12s %s\n"
                         % (row.get("no") or "?",
                            row.get("pattern") or "(空白)",
                            "、".join(row.get("variadic_table_name") or [])
                            or "(沒有表名)"))
        for one in row.get("runs") or []:
            sys.stdout.write("       └ %s：%s\n"
                             % (one["title_filter"],
                                "、".join("%s 含 %s -> %s"
                                          % (rule["title"], rule["keyword"],
                                             rule.get("color") or "(預設)")
                                          for rule in one["rules"])))
        # 沒有規則的那幾張：它們寫在上色那個區段裡，但跑的是不上色那一支。
        plain = row.get("plain_table_name") or []
        if plain:
            sys.stdout.write("       └ 不上色（沒有規則）：%s\n"
                             % "、".join(plain))


# ===========================================================================
# 二、挑出這份 log 該套的列
# ===========================================================================

# 看不見的字元。從 Confluence 複製貼上很容易帶進來，而它們在畫面上、在錯誤
# 訊息裡、在 repr 以外的任何地方都長得和沒有一樣 ——「對不上」卻看起來一模一樣
# 的情形，十次有九次是這些。
_INVISIBLE = {
    u"\u200b": u"U+200B 零寬空格",
    u"\u200c": u"U+200C 零寬不連字",
    u"\u200d": u"U+200D 零寬連字",
    u"\u2060": u"U+2060 word joiner",
    u"\ufeff": u"U+FEFF BOM",
    u"\u00a0": u"U+00A0 不斷行空格",
    u"\u3000": u"U+3000 全形空格",
    u"\u2013": u"U+2013 en dash（不是 - ）",
    u"\u2014": u"U+2014 em dash（不是 - ）",
    u"\uff0d": u"U+FF0D 全形減號（不是 - ）",
    u"\uff3f": u"U+FF3F 全形底線（不是 _ ）",
}


def _key(value):
    """比對用的樣子：拿掉看不見的字元、空白收斂、不分大小寫。

    比對放寬，但**不**默默放過 —— 真的是靠放寬才對上的，呼叫端會印一句
    WARN 叫人去把頁面改好。原樣留著給訊息用，不要拿 _key 的結果去顯示。
    """
    text = value or ""
    for ch in (u"\u200b", u"\u200c", u"\u200d", u"\u2060", u"\ufeff"):
        text = text.replace(ch, u"")
    text = text.replace(u"\u00a0", u" ").replace(u"\u3000", u" ")
    return u" ".join(text.split()).lower()


def _codepoints(value):
    """把一個值連同看不見的東西印出來：ASCII 照原樣，其他的印 U+XXXX。"""
    out = []
    for ch in value or "":
        if ch in _INVISIBLE or ord(ch) < 0x20 or ord(ch) > 0x7e:
            out.append(u"<%s>" % _INVISIBLE.get(ch, u"U+%04X" % ord(ch)))
        else:
            out.append(ch)
    return u"".join(out)


def _same_raw(a, b):
    """兩個值的原樣是不是真的一樣。

    不能只拿 `strip()` 比 —— `strip()` 把不斷行空格之類的東西也當空白
    吃掉了，那正好是我們要拿出來講的那一種字元。
    """
    return _codepoints((a or "").strip()) == _codepoints((b or "").strip())


def _oddities(value):
    """這個值裡有哪些看不見的字元。"""
    return sorted(set(_INVISIBLE[ch] for ch in (value or "") if ch in _INVISIBLE))


def _matches(rows, value):
    """這些列裡，Pattern 等於 value 的有幾列。空格子不算。"""
    wanted = _key(value)
    if not wanted:
        return 0
    return len([row for row in rows if _key(row.get("pattern")) == wanted])


def explain_mismatch(rows, pattern):
    """一列都沒對上的時候，逐字講清楚差在哪裡。回幾行話。"""
    lines = []
    wanted = pattern or ""
    squashed = re.sub(r"[\s_\-]+", "", _key(wanted))

    for value in sorted(set((row.get("pattern") or "") for row in rows)):
        if not value:
            continue
        here = re.sub(r"[\s_\-]+", "", _key(value))
        if here == squashed:
            lines.append(u"頁面上的 %r 和 log 的 %r 只差在空白或分隔符號："
                         % (value, wanted))
            lines.append(u"  頁面：%s" % _codepoints(value))
            lines.append(u"  log ：%s" % _codepoints(wanted))
        elif squashed and (here in squashed or squashed in here):
            lines.append(u"頁面上的 %r 是 log 的 %r 的一部分（或反過來）"
                         u"—— 這一欄要填完整的 pattern name" % (value, wanted))

    bad = _oddities(wanted)
    if bad:
        lines.append(u"這份 log 解析出來的 pattern 裡有看不見的字元：%s"
                     % u"、".join(bad))
    for value in sorted(set((row.get("pattern") or "") for row in rows)):
        bad = _oddities(value)
        if bad:
            lines.append(u"頁面上的 %r 裡有看不見的字元：%s —— 把那一格重打一次"
                         % (value, u"、".join(bad)))
    return lines


def rows_for(rows, where, pattern, all_patterns, alternates=()):
    """照 Pattern 挑列。--all-patterns 就整個不挑。

    格子空白＝不限，所有 log 都套 —— 產物那邊本來就允許 Pattern 是空的
    （只有 `#` 空了才算錯），空的最合理的意思就是「沒有限制」。

    alternates 是 [(這是什麼, 值), ...]：一列都沒對上的時候拿來做「差一點就
    對上」的檢查。log 的 pattern 名稱旁邊還有 category 和 sub-category，三個
    長得很像（`E27T` / `PPS2_E27T_RDT` / `PPS2_E27T_RDT`），填表的人填錯哪
    一個是最可能的失敗原因 —— 而「沒對上」這三個字本身說不出是哪一種。
    """
    rows = list(rows)
    if all_patterns:
        return rows

    wanted = _key(pattern)
    out = []
    loose = []
    for row in rows:
        this = row.get("pattern") or ""
        if not this.strip() or _key(this) == wanted:
            out.append(row)
            # 原樣不一樣、放寬之後才一樣 —— 頁面上那一格有看不見的東西。
            if this.strip() and not _same_raw(this, pattern):
                loose.append(this)

    for this in sorted(set(loose)):
        logger.warn("%s：頁面上的 %s 和 log 的 %s 只差在大小寫或看不見的字元，"
                    "這次還是算它對上 —— 建議把那一格重打一次"
                    % (where, _codepoints(this), _codepoints(pattern or "")))

    # 這一句是正常的，不是毛病：一頁上本來就會有別隻 log 的列。講「選到幾列」
    # 而不是「跳過幾列」—— 以前那句話讀起來像出事了，但它在全部都跑成功的時候
    # 也會印。
    if out and len(out) != len(rows):
        logger.info("%s：%d 列裡有 %d 列是這份 log（Pattern=%s）的，其餘 %d 列"
                    "是別隻 log 的，跳過"
                    % (where, len(rows), len(out), pattern or "(空)",
                       len(rows) - len(out)))

    if rows and not out:
        logger.error("%s 的 %d 列裡沒有一列的 Pattern 對得上這份 log 的 %r。"
                     % (where, len(rows), pattern))
        logger.error("頁面上寫的是：%s"
                     % "、".join(sorted(set((row.get("pattern") or "(空白)")
                                            for row in rows))))
        for what, value in alternates:
            hits = _matches(rows, value)
            if hits:
                logger.error("不過有 %d 列對得上這份 log 的 %s %r —— 頁面上"
                             "那一欄要填的是 **pattern name**（判定下一行的"
                             " ` - ` 後面那一段），不是 %s。"
                             % (hits, what, value, what))
        for line in explain_mismatch(rows, pattern):
            logger.error(line)
        # 「那加 --all-patterns」這句留到最後再講 —— 兩張表都沒對上的時候
        # 這裡會跑兩次，同一句講兩遍只是噪音。
    return out


# ===========================================================================
# 三、兩支都是開子行程
# ===========================================================================

def highlight_argv(script, log_path, one, args):
    """組一次上色的命令。

    `--rules` 直接貼 JSON（消費端看到 `[` 開頭就當 JSON，不然當檔名），所以
    不需要為它開暫存檔。這裡是用參數陣列交給子行程的，沒有經過 shell，引號和
    中文都不會被動到。
    """
    argv = [args.python, script,
            "--log", log_path,
            "--title", one["title_filter"],
            "--rules", json.dumps(one["rules"], ensure_ascii=False)]

    if args.source_path:
        argv += ["--source-path", args.source_path]
    if args.png_only:
        argv += ["--png-only"]
    if args.match_mode:
        argv += ["--match-mode", args.match_mode]
    if args.match_case:
        argv += ["--match-case"]
    if args.verbose:
        argv += ["-v"]
    return argv


def titles_of(rows, field="variadic_table_name"):
    """這幾列的表名合起來，去掉重複（大小寫不計），順序照頁面上的。

    兩個欄位共用同一支：normal_table 的 `variadic_table_name`，和
    highlight_table 裡沒有規則的 `plain_table_name`。兩邊都是「一次跑一整份
    清單」，所以去重的規矩要一樣 —— 同一個標題跑第二次會被消費端加上 `_2`，
    變成一堆看起來很像但其實重複的檔案。

    舊的產物沒有 `plain_table_name` 這個鍵，`.get()` 會回 None，等於這一列
    沒有這一類的表名。
    """
    out = []
    seen = set()
    for row in rows:
        for name in row.get(field) or []:
            if name.lower() in seen:
                continue
            seen.add(name.lower())
            out.append(name)
    return out


# 「不上色」對上色那一支的講法：規則給一個空陣列。
#
# 不是傳一條比不中的假規則 —— 那會在 --dry-run 印出來的指令裡留下一條看起來
# 像真的、實際上永遠不生效的規則，而哪天某張表剛好有那個欄位就會真的上色。
PLAIN_RULES = "[]"


def plain_argv(script, log_path, titles, args):
    """組「在 highlight_table 裡、但沒有規則」那一次的命令。

    走的是**上色那一支**，規則給空陣列 —— 要的就是它的輸出資料夾
    （`output/parsing_VariadicTable_Highlight/`）：那幾張表在頁面上寫在
    Highlight_Table 裡，圖就該和同一列其他表的圖放在一起，有沒有上色是另
    一件事。交給不上色那一支的話，同一列的圖會散在兩個資料夾。

    一次跑完一整份清單，所以走 `--tables`（兩支都收這個旗標）而不是 `--title`。

    --match-mode / --match-case 不轉過去：沒有規則就沒有東西要比對。
    """
    tables = [{"title": name} for name in titles]
    argv = [args.python, script,
            "--log", log_path,
            "--tables", json.dumps(tables, ensure_ascii=False),
            "--rules", PLAIN_RULES]

    if args.source_path:
        argv += ["--source-path", args.source_path]
    if args.png_only:
        argv += ["--png-only"]
    if args.verbose:
        argv += ["-v"]
    return argv


def normal_argv(script, log_path, titles, args):
    """組不上色那一次的命令。

    走 `--tables`（一個 `[{"title": ...}, ...]` 的陣列）而不是 `--title` 的逗號
    串：表名裡本來就可能有逗號，串成一行就分不回來了。`--tables` 是 JSON，
    每一張表自己一個格子，沒有這個問題，而且打錯欄位名稱那一邊會擋下來。
    """
    tables = [{"title": name} for name in titles]
    argv = [args.python, script,
            "--log", log_path,
            "--tables", json.dumps(tables, ensure_ascii=False)]

    if args.source_path:
        argv += ["--source-path", args.source_path]
    if args.png_only:
        argv += ["--png-only"]
    if args.verbose:
        argv += ["-v"]
    # 不上色那一支沒有 --match-mode / --match-case，它沒有規則要比對。
    return argv


def _entry(data, section, row, title, coloured, kind):
    """manifest 的一筆。`order` 是頁面上的位置，寫檔前照它排。

    頁面順序＝`Normal_Table` 整段在前、`Highlight_Table` 在後；段內照列的順序，
    列內照「Variadic Table Name」那一欄寫的順序。上色與不上色在同一列裡是交錯
    的（哪幾張有規則是填表的人決定的），所以順序只能照那一欄，不能照執行順序
    —— 這一支是先跑上色、後跑不上色的。
    """
    rows = data.get(section) or []
    try:
        at_row = rows.index(row)
    except ValueError:                  # 不該發生：row 就是從那一段挑出來的
        at_row = len(rows)

    names = [one.lower() for one in (row.get("variadic_table_name") or [])]
    key = (title or "").lower()
    at_name = names.index(key) if key in names else len(names)

    return {"section": section,
            "no": row.get("no") or "",
            "title": title,
            "coloured": coloured,
            "kind": kind,
            "files": [],
            "order": [0 if section == "normal_table" else 1, at_row, at_name]}


def write_manifest(path, data, log_path, watch, entries, dry_run):
    """把「哪一張表產出了哪幾個檔」寫成一份 JSON，照頁面順序排。

    為什麼要這一份：檔名是**有損**的（空白換底線、特殊字元替換、同名第二張加
    `_2`），所以呼叫端沒辦法從檔名反推回表名 —— 要嘛在它那邊重寫一次消費端那
    幾條命名規則，要嘛就是這一份。而且產出的**順序不是頁面的順序**（這一支先
    跑上色、後跑不上色），所以照資料夾列出來或照 mtime 排都不對。

    `files` 是**看出來的**：每一次跑之前後各掃一次輸出資料夾，差集就是這一次
    產出的檔。所以這一支完全不必知道消費端怎麼取檔名。
    """
    ordered = sorted(entries, key=lambda one: one["order"])
    for one in ordered:
        one.pop("order", None)
        one["pngs"] = [name for name in one["files"]
                       if name.lower().endswith(".png")]

    out = {"log": log_path,
           "output_dir": watch,
           "dry_run": bool(dry_run),
           "tables": ordered}

    text = json.dumps(out, ensure_ascii=False, indent=2) + "\n"
    try:
        io.open(path, "w", encoding="utf-8").write(text)
    except (OSError, UnicodeEncodeError) as exc:
        logger.error("寫不出 %s：%s" % (path, exc))
        return 1

    pngs = sum(len(one["pngs"]) for one in ordered)
    logger.info("清單     : %s（%d 張表、%d 個 PNG，照頁面順序）"
                % (path, len(ordered), pngs))
    return 0


# 「為什麼什麼都沒產出」那段說明講過了沒有。
_SAID_WHY = False

# 這一輪下來一共動到幾個檔。`--all-patterns` 下單一一次沒產出是正常的
# （那本來就是別隻 log 的列），但**一次都沒產出**不是。
_MADE = 0


def have_pillow(python):
    """那一個 Python 裝了 Pillow 沒有。回 (有沒有, 版本或錯誤)。

    要在開跑之前問，是因為沒裝的時候那兩支腳本**退出碼是 0**，訊息又印在
    stdout，所以子行程回什麼都看不出來 —— 一張圖都沒產卻報「成功」。
    """
    try:
        done = subprocess.run(
            [python, "-c", "import PIL; print(PIL.__version__)"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as exc:
        return False, "叫不動 %s：%s" % (python, exc)

    if done.returncode:
        detail = (done.stderr or b"").decode("utf-8", "replace").strip()
        return False, detail.splitlines()[-1] if detail else "import PIL 失敗"
    return True, (done.stdout or b"").decode("utf-8", "replace").strip()


def files_under(folder):
    """那棵樹裡每一個檔的 {路徑: (大小, mtime)}。資料夾不在就回空的。

    拿來做「這一次到底產了什麼」的前後比對。不自己推輸出資料夾的路徑 ——
    那是消費端的規則（`output/{腳本}/{pattern}`），推錯了反而會講出假話。
    """
    out = {}
    for root, _dirs, names in os.walk(folder):
        for name in names:
            full = os.path.join(root, name)
            try:
                stat = os.stat(full)
            except OSError:
                continue
            out[full] = (stat.st_size, stat.st_mtime)
    return out


def report_output(before, folder, where):
    """比對前後，把這一次產出的檔案講出來。回那幾個檔的路徑（排序過）。

    回清單而不只是數量：`--manifest` 要的就是這一份 —— 哪一次產出了哪幾個檔，
    是**看出來的**，不是照消費端的命名規則推出來的。推的話得在這裡重寫一次
    「空白換底線、特殊字元替換、同名加 _2」那幾條，而它們哪天改了這邊不會知道。
    """
    after = files_under(folder)
    made = sorted(name for name, mark in after.items()
                  if before.get(name) != mark)

    pngs = [name for name in made if name.lower().endswith(".png")]
    logger.debug("%s：這一次動到 %d 個檔（PNG %d 個），看的是 %s",
                 where, len(made), len(pngs), folder)
    for name in made:
        logger.debug("  產出：%s", name)

    if made and not pngs:
        logger.warn("%s：產了 %d 個檔，但一張 PNG 都沒有。"
                    % (where, len(made)))
    return made


def _no_runs(row):
    """選到的列裡 runs 是空的：這一列一條規則都沒有。回幾件事沒做成。

    那幾張表全在 `plain_table_name` 裡的話**不是問題**，回 0：整列都不上色是
    一種合法的寫法，而那幾張表會併進「不上色」那一次（一樣走上色那一支，只是
    規則給空陣列），所以這一列並沒有被跳過。

    連 `plain_table_name` 都是空的才算**失敗**（回 1）。這是最難自己看出來的
    一種：產物裡那一列看起來好好的（`#`、`pattern`、`variadic_table_name`
    都在），只有 `runs` 和 `plain_table_name` 兩個都是 `[]` —— 多半是這一列
    的表名那一欄本來就空著。`--all-patterns` 下也一樣：這是頁面自己的毛病，
    不是「這一列不是這隻 log 的」。
    """
    no = row.get("no") or "?"
    names = row.get("variadic_table_name") or []
    plain = row.get("plain_table_name") or []

    if plain:
        logger.info("highlight_table #%s：這一列一條規則都沒有，%d 張表全部"
                    "不上色：%s" % (no, len(plain), "、".join(plain)))
        return 0

    logger.error("highlight_table #%s：選到這一列了，但 runs 是空的 —— 沒東西可跑。"
                 % no)
    logger.error("  這一列的「%s」：%s"
                 % (FIELD_NAMES, "、".join(names) if names else "(空的)"))
    logger.error("  有規則的表名會進 runs，沒有規則的會進 plain_table_name"
                 "（照樣出圖，只是不上色）—— 兩個都是空的，表示這一列根本"
                 "沒有表名。")
    logger.error("  看上面「產物裡記著一條毛病」那幾行，或重跑一次 "
                 "get_variadic_tables.py 看它說了什麼。")
    return 1


def run_script(argv, dry_run, what="", watch=None, strict=True, record=None):
    """跑一次。回 0＝好，非 0＝這一次不算數。

    record 給了的話，把這一次產出的檔案路徑填進 record["files"]（`--manifest`
    用的）。沒產出就留空清單，呼叫端照樣看得到「這一張表這一次沒有圖」。

    watch 是要盯的輸出資料夾（給了就前後比一次）。**跑完什麼都沒產出算
    失敗**，就算子行程回 0 也一樣 —— 沒裝 Pillow 的時候它們就是回 0 但一個
    檔也不留，而「跑了 3 次，失敗 0 次」配上空的資料夾是最難查的一種回報。

    strict=False 時「什麼都沒產出」只是 WARN。`--all-patterns` 就是這種情形：
    那是「不要篩，全部跑」的意思，別隻 log 的列本來就產不出東西。
    """
    shown = " ".join(shlex.quote(one) for one in argv)

    if dry_run:
        sys.stdout.write("%s\n" % shown)
        sys.stdout.flush()      # 接到管線裡的時候才不會和 stderr 的訊息錯開
        return 0

    logger.debug("跑：%s", shown)
    before = files_under(watch) if watch else None
    try:
        # 子行程自己會把結果印出來，這裡不接管它的輸出，但 stderr 要留起來
        # —— argparse 的「認不得這個旗標」就印在那裡，而那一句指得出得很準。
        done = subprocess.run(argv, stderr=subprocess.PIPE)
    except OSError as exc:
        logger.error("叫不動 %s：%s" % (argv[1], exc))
        return 1

    stderr = (done.stderr or b"").decode("utf-8", "replace")
    if stderr:
        sys.stderr.write(stderr if stderr.endswith("\n") else stderr + "\n")

    if done.returncode:
        logger.error("這一次回了 %d：%s" % (done.returncode, shown))
        # 舊版的 checkout 最常撞到的就是這一個，而 argparse 的原話不會講「你那一
        # 份太舊」。按旗標名稱認，不按退出碼 —— argparse 回的也是 2。
        if "unrecognized arguments" in stderr:
            logger.error("那一份 %s 認不得這些旗標 —— checkout 太舊。"
                         % os.path.basename(argv[1]))
            logger.error("不上色那一支的命令列入口是 add-log-info-tab 上「log_info："
                         "parsing_VariadicTable 也加上命令列入口」那個 commit "
                         "之後才有的，把那個 branch 更新到最新再跑一次。")
        # 「不上色」那一次是拿 `--rules []` 跟上色那一支講的。舊版把空陣列當成
        # 填錯擋下來，而 argparse 的原話（「陣列是空的，一條規則也沒有」）看
        # 起來像是這一支把規則弄丟了，不像是對面那一份太舊。
        elif "陣列是空的" in stderr:
            logger.error("那一份 %s 不收空的規則陣列 —— checkout 太舊。"
                         % os.path.basename(argv[1]))
            logger.error("在 highlight_table 裡但沒有規則的表，是用 --rules []"
                         " 叫上色那一支「照常輸出、不上色」的，這樣那幾張圖才"
                         "會和同一列其他表的圖放在同一個資料夾。")
            logger.error("把 add-log-info-tab 更新到有「_parse_rules 收空陣列」"
                         "那個 commit 再跑一次。")
        return done.returncode

    if watch is None:
        return 0

    global _MADE
    files = report_output(before, watch, what or os.path.basename(argv[1]))
    made = len(files)
    _MADE += made
    if record is not None:
        record["files"] = files
    if made:
        return 0

    # 子行程說成功，但資料夾裡一個檔也沒多。
    say = logger.error if strict else logger.warn
    say("%s：跑完了，但 %s 裡一個檔也沒多出來。"
        % (what or os.path.basename(argv[1]), watch))

    if not strict:
        # --all-patterns：說一聲就好，不算失敗。
        return 0

    # 理由只講一次。三次都沒產出的時候，同一段話印三遍只是把子行程
    # 自己的訊息擠掉。
    global _SAID_WHY
    if not _SAID_WHY:
        _SAID_WHY = True
        logger.error("子行程自己回的是 0 —— 它把「畫不出來」當成訊息印在上面"
                     "那幾行，不是當成錯誤，所以要看它的輸出才知道發生了什麼。")
        logger.error("常見的兩個原因：沒裝 Pillow（上面會有一句 WARN），或是要"
                     "的標題不在這份 log 裡（子行程會印「跳過（不在指定的"
                     "標題裡）」）。")
    return 1


# ===========================================================================
# 五、log 的資料
# ===========================================================================

def parse_log(log_path):
    """解析一份 log。回 (doc, 錯誤訊息)，其中一個是 None。

    走 `script_utils.pps_log_utils`，**不是** log_info —— 那是 log_info 自己
    也在用的同一支（`export_document._export_entry()` 就是 `parse_file(path)`
    再包一層），所以兩邊拿到的 pattern 一定是同一個值。好處是這一段不需要另外
    那個 branch：--dry-run 和 --show-pattern 在哪裡都跑得起來。
    """
    from script_utils import pps_log_utils

    try:
        return pps_log_utils.parse_file(log_path), None
    except pps_log_utils.PpsLogError as exc:
        return None, str(exc)


def log_pattern(doc):
    """這份 log 的 pattern 那一包。認不出來回空的 dict。

    名字是**哪一個**，這件事要講清楚 —— log 裡那三個值長得很像：

        [Test Fail ]                                  ← 判定
        E27T, PPS2_E27T_RDT - PPS2_E27T_RDT           ← 判定的下一行
        └┬─┘  └──────┬─────┘   └──────┬─────┘
      category   sub_category      **name**

    這裡要的是 name，也就是 ` - `（前後各一個空白）後面那一段。消費端決定
    輸出資料夾用的也是它，所以兩邊一定一致。
    """
    if not doc:
        return {}
    return (doc.get("info") or {}).get("pattern") or {}


def pattern_diagnosis(doc, error):
    """認不出 pattern 的時候，把判斷過程攤出來，回幾行話。"""
    if error:
        return ["這份 log 解析不出來：%s" % error,
                "多半不是 PPS 2.0 的格式，或是檔案被截斷。"]

    line = log_pattern(doc).get("name_line") or ""
    if not line:
        return [
            "log 裡找不到 Pattern Name 那一行。",
            "它在結果區塊 [Test Pass ] / [Test Fail ] 的**下一行**，長這樣：",
            "    E27T, PPS2_E27T_RDT - PPS2_E27T_RDT",
            "log 被截斷、或整個結果區塊沒印出來，就會是這個樣子。",
        ]

    return [
        "找到了那一行，但拆不出名字：%r" % line,
        "格式要是 `<category>, <sub-category> - <pattern name>`，名字是 ` - `"
        "（前後各一個空白）後面那一段。",
    ]


def _compare_artifact(data, name):
    """產物裡 Pattern 那一欄的每一個值，和這份 log 的 name 逐字比一次。"""
    values = []
    for which in ("highlight_table", "normal_table"):
        for row in data.get(which) or []:
            values.append((which, row.get("no") or "?", row.get("pattern") or ""))
    if not values:
        sys.stdout.write("產物裡一列都沒有\n")
        return

    sys.stdout.write("產物裡的 Pattern 那一欄（對不對得上這份 log）：\n")
    for which, no, value in values:
        if not value.strip():
            mark, how = "v", "空格子＝不限，所有 log 都套"
        elif _key(value) != _key(name):
            mark, how = "x", "對不上"
        elif _same_raw(value, name):
            mark, how = "v", "對得上"
        else:
            mark, how = "v", "對得上，但是靠放寬比對才對得上的 —— 建議把那一格重打"
        sys.stdout.write("  [%s] %s #%s %s　%s\n"
                         % (mark, which, no,
                            _codepoints(value) or "(空白)", how))

    if name and not any(_key(v) == _key(name) or not v.strip()
                        for _, _, v in values):
        sys.stdout.write("\n沒有一列對得上。上面那幾行和下面這一行逐字比：\n")
        sys.stdout.write("  log ：%s\n" % _codepoints(name))
        for line in explain_mismatch([{"pattern": v} for _, _, v in values], name):
            sys.stdout.write("  %s\n" % line)


def show_pattern(log_path, data=None):
    """--show-pattern：這份 log 的 pattern 是什麼，以及是從哪一行來的。

    data 給得出來的話（產物讀得開），順便把頁面上那一欄的每一個值和它逐字比
    一次。眼睛看起來一樣、程式說對不上，差的幾乎都是看不見的字元 —— 兩邊都
    印成 U+XXXX 才看得出來。
    """
    doc, error = parse_log(log_path)
    info = log_pattern(doc)

    sys.stdout.write("log         : %s\n" % log_path)
    sys.stdout.write("那一行      : %s\n"
                     % (info.get("name_line") or "(找不到)"))
    sys.stdout.write("category    : %s\n" % (info.get("category") or "(空)"))
    sys.stdout.write("sub_category: %s\n"
                     % (info.get("sub_category") or "(空)"))
    sys.stdout.write("name        : %s   ← 頁面上 Pattern 那一欄要填這個\n"
                     % (info.get("name") or "(空)"))

    name = info.get("name") or ""
    if name and _codepoints(name) != name:
        sys.stdout.write("name 通字    : %s\n" % _codepoints(name))

    if data is not None:
        sys.stdout.write("\n")
        _compare_artifact(data, name)

    if info.get("name"):
        return 0
    sys.stdout.write("\n")
    for one in pattern_diagnosis(doc, error):
        sys.stdout.write("%s\n" % one)
    return 1


# ===========================================================================
# 六、入口
# ===========================================================================

def script_folder(given):
    return given or SCRIPT_DIR or os.path.join(
        _SCRIPTS_ROOT, "log_info", "log_script")


def check_scripts(folder, names, dry_run=False):
    """那幾支腳本在不在。回在的話的完整路徑 dict，不在回 None。

    --dry-run 不在意它們在不在 —— 它只是在規劃要下什麼指令，而「規劃」這件事
    在還沒有另外那個 branch 的時候最有用。所以那時候只喊一聲就照常往下走。
    """
    missing = [name for name in names.values()
               if not os.path.isfile(os.path.join(folder, name))]

    if missing:
        say = logger.warn if dry_run else logger.error
        if not os.path.isdir(folder):
            say("找不到腳本資料夾：%s" % folder)
        else:
            say("%s 裡找不到：%s" % (folder, "、".join(missing)))
        say("那兩支腳本在 add-log-info-tab 那個 branch 上，現在這個 branch "
            "沒有它們。")
        say("切過去，或用 --script-dir 指到有它們的地方。")
        if not dry_run:
            return None
        logger.warn("--dry-run：照樣把打算下的指令印出來，路徑是推出來的。")

    found = dict((key, os.path.join(folder, name))
                 for key, name in names.items())

    # 早一點擋：舊版的 parsing_VariadicTable.py 根本沒有命令列入口，直接跑的
    # 話它連 sys.path 都不會自己接，回的是一個和真正原因無關的
    # ModuleNotFoundError。與其讓使用者去追那個，不如先把檔案看一眼。
    for key, full in sorted(found.items()):
        if not os.path.isfile(full):
            continue
        try:
            with io.open(full, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError as exc:
            logger.warn("讀不開 %s：%s（繼續）" % (full, exc))
            continue
        if "__main__" in text:
            continue
        logger.error("%s 沒有命令列入口 —— 那一份 checkout 太舊。"
                     % os.path.basename(full))
        logger.error("這一支是用子行程叫它們的，兩支都要有 `__main__`。"
                     "parsing_VariadicTable.py 的入口是 add-log-info-tab 上"
                     "「log_info：parsing_VariadicTable 也加上命令列入口」"
                     "那個 commit 之後才有的。")
        logger.error("把那個 branch 更新到最新再跑一次。")
        if not dry_run:
            return None

    return found


def main_run():
    parser = argparse.ArgumentParser(
        description="拿 get_variadic_tables.py 的產物去跑那兩支 Variadic "
                    "Table 腳本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""例：
  %(prog)s --list
  %(prog)s --log run.log --dry-run
  %(prog)s --log run.log
  %(prog)s --log run.log --only highlight --all-patterns
""")
    parser.add_argument("--log", help="要處理的 log 檔（--list 以外都要）")
    parser.add_argument("--json", help="產物在哪（預設看設定區的 INPUT_JSON）")
    parser.add_argument("--only", choices=("both", "normal", "highlight"),
                        default="both",
                        help="只跑其中一支（預設 %(default)s）")
    parser.add_argument("--pattern",
                        help="拿這個名字去比對 Pattern 那一欄，不去問 log")
    parser.add_argument("--all-patterns", action="store_true",
                        help="不照 Pattern 挑列，整份都跑")
    parser.add_argument("--manifest", metavar="檔案",
                        help="把「哪一張表產出了哪幾個檔」寫成一份 JSON（照頁面"
                             "順序）。這時不上色那幾張會一張一次地跑，差集才"
                             "對得起來")
    parser.add_argument("--dry-run", action="store_true",
                        help="只印出會跑什麼，不真的跑")
    parser.add_argument("--list", action="store_true",
                        help="把產物裡有什麼攤出來就結束（不需要 --log）")
    parser.add_argument("--show-pattern", action="store_true",
                        help="只看這份 log 的 pattern 是什麼、從哪一行來的"
                             "（不需要產物，也不需要那兩支腳本）")
    parser.add_argument("--source-path", metavar="資料夾",
                        help="log 的根目錄（預設是 log 所在的資料夾）")
    parser.add_argument("--script-dir", metavar="資料夾",
                        help="那兩支腳本在哪（預設看設定區的 SCRIPT_DIR）")
    parser.add_argument("--png-only", action="store_true",
                        help="轉給上色那一支：只產 PNG")
    parser.add_argument("--match-mode", choices=("contains", "equals"),
                        help="轉給上色那一支：關鍵字是「含有」還是「一字不差」")
    parser.add_argument("--match-case", action="store_true",
                        help="轉給上色那一支：比對時分大小寫")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（走 stderr）")
    args = parser.parse_args()

    if args.verbose:
        logger.set_verbose(True)
    args.python = PYTHON or sys.executable

    if args.show_pattern:
        if not args.log:
            logger.error("--show-pattern 要給 --log")
            return 2
        if not os.path.isfile(args.log):
            logger.error("log 檔案不存在：%s" % args.log)
            return 2
        # 產物讀不開也沒關係 —— --show-pattern 本來就是要能在什麼都
        # 沒有的時候跟得起來的。讀得開就多比一段。
        quiet = os.path.isfile(artifact_path(args.json))
        return show_pattern(os.path.abspath(args.log),
                            load_artifact(artifact_path(args.json))
                            if quiet else None)

    path = artifact_path(args.json)
    data = load_artifact(path)
    if data is None:
        return 2
    logger.info("產物     : %s" % path)
    logger.info("來源     : %s" % describe(data))

    # 產物自己記著的毛病。不擋 —— 那一份裡解得開的部分照樣能跑 —— 但要講。
    for one in data.get("problems") or []:
        logger.warn("產物裡記著一條毛病：%s" % one)
    if data.get("problems"):
        logger.warn("那一份不完整，下面跑的是解得開的那部分。")

    if args.list:
        show(data)
        return 0

    if not args.log:
        logger.error("要給 --log（只想看產物裡有什麼就用 --list）")
        return 2
    if not os.path.isfile(args.log):
        logger.error("log 檔案不存在：%s" % args.log)
        return 2

    log_path = os.path.abspath(args.log)

    want = {}
    if args.only in ("both", "highlight"):
        want["highlight"] = HIGHLIGHT_SCRIPT
    if args.only in ("both", "normal"):
        want["normal"] = NORMAL_SCRIPT
    scripts = check_scripts(script_folder(args.script_dir), want, args.dry_run)
    if scripts is None:
        return 2

    # pattern 走 pps_log_utils，它和 script_utils 一起在這個 branch 上，所以
    # 這一段在哪裡都跑得起來 —— 挑列不必先有另外那個 branch。
    pattern = args.pattern
    alternates = []

    if pattern is None and not args.all_patterns:
        doc, error = parse_log(log_path)
        info = log_pattern(doc)
        pattern = info.get("name") or ""
        # category 和 sub_category 一起印：頁面上那一欄填錯成這兩個的哪一個，
        # 是最可能的失敗原因，三個都擺出來最省事。
        logger.info("pattern  : %s（category=%s, sub_category=%s）"
                    % (pattern or "(認不出來)",
                       info.get("category") or "(空)",
                       info.get("sub_category") or "(空)"))
        alternates = [("category", info.get("category")),
                      ("sub-category", info.get("sub_category"))]

        if not pattern:
            logger.warn("認不出這份 log 的 pattern：")
            for one in pattern_diagnosis(doc, error):
                logger.warn("  %s" % one)
            logger.warn("接下來只有 Pattern 那一欄空白的列會被選到。要整份都"
                        "跑就加 --all-patterns，或用 --pattern 自己指定。"
                        "細節看 --show-pattern。")

    # 輸出落在 **log 旁邊**的 output/ 裡（消費端的規則：那兩支算的是
    # `os.path.dirname(os.path.abspath(log_path))`）。盯整棵樹，不自己推裡面
    # 的層次 —— 推錯了比不推更糟。
    #
    # **不要拿 --source-path 當這裡的根。** 那個旗標只影響消費端怎麼解析 log
    # （它是 log 的根目錄），不影響輸出位置。以前這裡寫成
    # `args.source_path or dirname(log_path)`，於是只要給了 --source-path，
    # 盯的就是一個永遠不會有東西的資料夾 —— 圖明明產出來了，這一支卻報
    # 「跑完了，但一個檔也沒多出來」並回 1。
    watch = os.path.join(os.path.dirname(log_path), "output")
    logger.debug("輸出看這裡：%s", watch)
    if args.source_path and os.path.abspath(args.source_path) != \
            os.path.dirname(log_path):
        logger.debug("--source-path 是 %s，但輸出還是落在 log 旁邊 —— 那個旗標"
                     "只影響消費端怎麼解析 log", args.source_path)

    # 沒裝 Pillow 的時候那兩支腳本**退出碼是 0**，訊息只印在 stdout，一張
    # 圖也不留 —— 不先問的話這一支會跟著報「跑了 N 次，失敗 0 次」。
    if not args.dry_run:
        ok, detail = have_pillow(args.python)
        if ok:
            logger.debug("Pillow %s（%s）", detail, args.python)
        else:
            logger.warn("要跑的那個 Python 沒有 Pillow，畫不出 PNG：%s" % detail)
            logger.warn("裝在**這一個** Python 裡：%s -m pip install pillow"
                        % args.python)
            logger.warn("那兩支腳本畫不出來的時候退出碼是 0，所以下面每一次會另外"
                        "檢查資料夾裡是不是真的多了檔案。")

    ran = 0
    failures = 0
    # 「一次都沒跑」的時候要交代的帳：哪一張表、選到幾列、找到幾件事。
    tally = []
    # --manifest 的收集桶。None＝不收（也就不會改變「一次跑一整份清單」的行為）。
    entries = [] if args.manifest else None

    if "highlight" in scripts:
        rows = rows_for(data.get("highlight_table") or [], "highlight_table",
                        pattern, args.all_patterns, alternates)
        work = 0
        for row in rows:
            runs = row.get("runs") or []
            if not runs:
                # 選到了卻無事可做。以前這一列是静悄悄的 —— 兩層迴圈裡內層
                # 跑零次，外面看起來和「沒選到這一列」一模一樣。現在「整列
                # 都不上色」是合法的，所以要分情形，見 _no_runs。
                failures += _no_runs(row)
                continue
            for one in runs:
                work += 1
                ran += 1
                logger.info("上色     : #%s %s（%d 條規則）"
                            % (row.get("no") or "?", one["title_filter"],
                               len(one["rules"])))
                record = _entry(data, "highlight_table", row,
                                one["title_filter"], True, "上色") \
                    if entries is not None else None
                if run_script(highlight_argv(scripts["highlight"],
                                             log_path, one, args),
                              args.dry_run,
                              what="上色 %s" % one["title_filter"],
                              watch=watch, strict=not args.all_patterns,
                              record=record):
                    failures += 1
                if record is not None:
                    entries.append(record)

        # 沒有規則的那幾張：一次跑完，一樣走這一支（規則給空陣列），所以圖
        # 和同一列其他表的圖落在同一個資料夾裡。
        #
        # --manifest 的時候改成**一張一次**：要認得出哪一個檔是哪一張表，只能
        # 靠「跑之前、跑之後」的差集，而一次跑好幾張的話那個差集是混在一起的。
        # 代價是多開幾次子行程（一次大約十分之一秒，log 重解一遍）。
        plain_rows = [(row, name) for row in rows
                      for name in (row.get("plain_table_name") or [])]
        plain = titles_of(rows, "plain_table_name")
        if plain:
            batches = ([[one] for one in plain_rows] if entries is not None
                       else [plain_rows])
            for batch in batches:
                titles = [name for _row, name in batch]
                ran += 1
                logger.info("不上色   : %d 張表（在 highlight_table 裡，沒有"
                            "規則）：%s" % (len(titles), "、".join(titles)))
                record = _entry(data, "highlight_table", batch[0][0],
                                titles[0], False, "不上色") \
                    if entries is not None else None
                if run_script(plain_argv(scripts["highlight"], log_path,
                                         titles, args),
                              args.dry_run, what="不上色（highlight_table）",
                              watch=watch, strict=not args.all_patterns,
                              record=record):
                    failures += 1
                if record is not None:
                    entries.append(record)

        tally.append(("highlight_table",
                      len(data.get("highlight_table") or []), len(rows),
                      "%d 個 runs、%d 張不上色" % (work, len(plain))))

    if "normal" in scripts:
        rows = rows_for(data.get("normal_table") or [], "normal_table",
                        pattern, args.all_patterns, alternates)
        titles = titles_of(rows)
        if rows and not titles:
            logger.error("normal_table：選到 %d 列，但這幾列的「%s」全是空的 —— "
                         "沒有表名就沒東西可跑。" % (len(rows), FIELD_NAMES))
            for row in rows:
                logger.error("  #%s pattern=%r" % (row.get("no") or "?",
                                                   row.get("pattern") or ""))
            failures += 1
        elif titles:
            # --manifest 的時候一張一次，理由同上面那一段。
            lowered = set()
            jobs = []
            for row in rows:
                for name in row.get("variadic_table_name") or []:
                    if name.lower() in lowered:
                        continue
                    lowered.add(name.lower())
                    jobs.append((row, name))

            batches = ([[one] for one in jobs] if entries is not None
                       else [jobs])
            for batch in batches:
                names = [name for _row, name in batch]
                ran += 1
                logger.info("不上色   : %d 張表：%s"
                            % (len(names), "、".join(names)))
                record = _entry(data, "normal_table", batch[0][0], names[0],
                                False, "不上色") \
                    if entries is not None else None
                if run_script(normal_argv(scripts["normal"], log_path, names,
                                          args),
                              args.dry_run, what="不上色", watch=watch,
                              strict=not args.all_patterns, record=record):
                    failures += 1
                if record is not None:
                    entries.append(record)
        tally.append(("normal_table",
                      len(data.get("normal_table") or []), len(rows),
                      "%d 張表" % len(titles)))

    if not ran:
        logger.error("一次都沒跑 —— 這份產物裡沒有這隻 log 要做的事。")
        logger.error("這一輪到底看到什麼：")
        for which, total, picked, work in tally:
            logger.error("  %s：產物裡 %d 列，選到 %d 列，找到 %s"
                         % (which, total, picked, work))
        for which in ("highlight_table", "normal_table"):
            if which not in [one[0] for one in tally]:
                logger.error("  %s：這一輪沒看（--only %s）"
                             % (which, args.only))
        if not args.all_patterns:
            logger.error("Pattern 不是「適用於哪一隻 log」的意思的話，加"
                         " --all-patterns 把那個篩選關掉再試一次。")
        logger.error("想看產物裡到底有什麼就跑：--list")
        return 2

    if entries is not None:
        # 寫不出清單算一件事沒做成：呼叫端（host 模式那一支）就是靠它決定要上傳
        # 哪幾個檔、照什麼順序，沒有它等於這一次白跑。
        failures += write_manifest(os.path.abspath(args.manifest), data,
                                   log_path, watch, entries, args.dry_run)

    # 「沒做成」而不是「失敗」：裡面有一種是根本沒跑到的（選到了卻無事可做的
    # 列），算成「失敗 N 次」會和前面的「跑了 N 次」對不起來。
    logger.info("跑了 %d 次，產出 %d 個檔，%d 件事沒做成"
                % (ran, _MADE, failures))

    # 單一一次沒產出在 `--all-patterns` 下只是 WARN，但全部加起來還是零個檔的
    # 話，這一輪就是白跑的 —— 不該回 0。
    if not args.dry_run and ran and not _MADE and not failures:
        logger.error("跑了 %d 次，但 %s 裡一個檔也沒多出來。" % (ran, watch))
        return 1

    return 1 if failures else 0



# ===========================================================================
# 流程
# ===========================================================================

def _tool(name):
    """那一步印出來的「腳本路徑」。

    那兩步已經在這個檔案裡，這個值不再用來找檔案 —— 它只進 argv[1]，給
    _call_step() 取檔名查表，以及讓 debug 那一行看起來還是一句可以照貼的指令。
    """
    return os.path.join(_HERE, name)


# **不要**替子行程設 PYTHONPATH。
#
# 看起來很順手：這一支已經找到 script_utils 在哪，傳下去那兩支就一定搆得到。
# 實測會壞事 —— 消費端那兩支的開頭是「先試 `from script_utils import logger`，
# 失敗才往上找自己的樹」。PYTHONPATH 餵了一個 script_utils 給它，那個 try 就會
# 成功，於是**往上找的那一段不跑**，而它還要 `from log_info import …`，那一個
# 只有它自己的樹裡才有。症狀是消費端丟 ModuleNotFoundError: log_info，看起來
# 像那個 branch 壞了。
#
# 而且本來就不需要：子行程是 `python <絕對路徑>/get_variadic_tables.py` 這樣叫
# 的，Python 會把**那個檔案所在的資料夾**放在 sys.path[0]，所以「腳本和
# script_utils 在同一個資料夾」的佈局自己就成立。要指到別處的那一份，那兩支各自
# 的設定區裡也有 UTILS_PATH。


# 第 3、4 步：腳本檔名 → 進入點
#
# 併成一個檔案之後那兩步不再開子行程。這張表留著那層間接，是因為回傳值的語意
# 掛在上面 —— 收表回 1 是「產出來了但那一頁有解不開的地方」（繼續跑、警告再喊
# 一次）、回 2 是「什麼都沒產」（停）。_run_step() 的判斷因此一個字都不用改，
# 而印出來那一行「可以直接貼到終端機」的字串也還是同一個樣子。
_ENTRY_BY_SCRIPT = {
    "get_variadic_tables.py": "main_get",
    "run_variadic_tables.py": "main_run",
}


def _call_step(argv):
    """跑一步，回 (退出碼, 它印到 stdout 的字)。認不得那一步回 (None, "")。

    argv 還是 [python, 腳本, 旗標…] 那個形狀 —— 查表直接呼叫，不開行程。

    **stdout 要接走**：那兩步最有用的訊息有些是 print 出來的（跑圖那一步的
    「跳過（不在指定的標題裡）」、收表的 JSON），而 _run_step() 要把它們收進
    run.log。走 logger 的訊息不必管：現在是同一個行程，它們本來就已經在
    run.log 和 fa.log 上了。

    SystemExit 要自己接：argparse 的錯誤是 SystemExit(2)，在子行程裡那是退出碼
    2，這裡要把同樣的事做出來，不是讓它把整支帶走。
    """
    name = _ENTRY_BY_SCRIPT.get(os.path.basename(argv[1]))
    entry = globals().get(name) if name else None
    if entry is None:
        _say("error", "認不得這一步：%s", (argv[1],))
        return None, ""

    global _IN_STEP

    # **要接在 fd 這一層，不能只換 sys.stdout。**
    #
    # 跑圖那一步自己會開子行程（消費端那兩支），而子行程繼承的是作業系統的
    # fd 1／2 —— 換掉 Python 的 sys.stdout 物件對它們一點用都沒有，它們印的
    # 東西會直接流到這一支的真正輸出上。host 模式下那就是「設定全部關掉了，
    # 畫面上還是有字」。
    #
    # 併成一個檔案之前這件事是免費的：那一步整個是子行程，attach 用
    # stdout=PIPE 一次收走全部，連它孫子的輸出一起。
    sink = tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")
    old_argv, old_in_step = sys.argv, _IN_STEP
    old_stdout, old_stderr = sys.stdout, sys.stderr
    sys.stdout.flush()
    sys.stderr.flush()
    saved_fd1, saved_fd2 = os.dup(1), os.dup(2)

    sys.argv = [os.path.basename(argv[1])] + list(argv[2:])
    _IN_STEP = True
    try:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
        # Python 這一層也指到同一個檔，印出來的順序才和子行程的交錯得上。
        sys.stdout = sys.stderr = sink
        try:
            code = entry()
        except SystemExit as exc:
            code = exc.code
            if isinstance(code, str):
                sink.write(code + "\n")
                code = 1
    finally:
        try:
            sink.flush()
        except ValueError:
            pass
        os.dup2(saved_fd1, 1)
        os.dup2(saved_fd2, 2)
        os.close(saved_fd1)
        os.close(saved_fd2)
        sys.argv, _IN_STEP = old_argv, old_in_step
        sys.stdout, sys.stderr = old_stdout, old_stderr

    sink.seek(0)
    text = sink.read()
    sink.close()

    if code is None:
        code = 0
    try:
        code = int(code)
    except (TypeError, ValueError):
        code = 1
    return code, text


def _run_step(number, title, argv):
    """跑一步子行程。回它的退出碼；叫不動回 2。

    **子行程的輸出要收進 run.log。** 那幾支最有用的訊息都在它們自己的輸出裡
    （「跳過（不在指定的標題裡）」、沒裝 Pillow 的那一句、argparse 的錯誤），
    而 host 模式下那個系統只看得到 `fa.log()` —— 不收的話那些話會憑空消失，
    留下一個「回了 2」卻沒有原因的紀錄。

    收進去的是 DEBUG 而且 `to_host=False`：那個系統的畫面一次只看得到幾十行，
    塞一份開了 `-v` 的子行程輸出進去等於把別的訊息全部洗掉。檔案沒有這個問題。

    代價是那幾行會**整批出現在這一步的訊息後面**，不是即時交錯 —— 一步大約
    一秒，換到的是「原因留得住」。命令列模式照原樣往 stderr 流，所以本機看到
    的和以前一樣。
    """
    shown = " ".join(shlex.quote(one) for one in argv)
    _say("info", "第 %d 步 %s", (number, title))
    _say("debug", "  %s", (shown,))

    code, text = _call_step(argv)
    if code is None:
        return 2
    if _fa is None and text:
        # 命令列：原樣流過去，和沒有接管的時候一樣。
        sys.stderr.write(text if text.endswith("\n") else text + "\n")
    for line in text.splitlines():
        _say("debug", "  | %s", (line,), to_host=False)

    if code:
        _say("warn", "第 %d 步回了 %d", (number, code))

        # 那一支自己印的原因往上送。它說的比這一支準 —— 這一支只知道「回了 2」，
        # 它知道是哪一列對不上、哪個標題不在這份 log 裡、還是那一份 checkout
        # 太舊。
        tail = [one for one in text.splitlines() if one.strip()]
        if CHILD_TAIL_ON_FAIL and tail:
            cut = tail[-CHILD_TAIL_ON_FAIL:]
            # 這兩行是標題，不是成因 —— remember=False，不然票上會多一行
            # 「（run_variadic_tables.py 自己說的）」而那句話對看票的人沒有用。
            if len(tail) > len(cut):
                _say("error", "  （%s 自己說的，最後 %d 行；全文在 %s）",
                     (os.path.basename(argv[1]), len(cut), RUN_LOG_NAME),
                     remember=False)
            else:
                _say("error", "  （%s 自己說的）",
                     (os.path.basename(argv[1]),), remember=False)
            for one in cut:
                _say("error", "  | %s", (one,), remember=False)
                _boot_log("  | %s" % one)
                # 票上只要它**真正的錯誤行**，而且去掉時間戳與等級的前綴 ——
                # 那幾行才是成因（「沒有一列的 Pattern 對得上」「頁面上寫的是」）。
                if _is_error_line(one):
                    _errors.append(_strip_log_prefix(one))

    return code


def copy_log(log_path, folder):
    """把那份 log 複製進這一次的資料夾，回新的路徑。複製不成回 None。

    **這是輸出位置的關鍵**：消費端把圖寫在「log 旁邊」，所以 log 在哪，圖就在
    哪。複製進來之後，這一次的圖就只屬於這一次 —— 同 pattern 的另一張單蓋不到，
    原本那個資料夾也不必寫得進去。
    """
    target = os.path.join(folder, os.path.basename(log_path))
    try:
        shutil.copyfile(log_path, target)
    except (OSError, shutil.SameFileError) as exc:
        _say("error", "複製不了 %s 到 %s：%s", (log_path, folder, exc))
        return None
    _say("debug", "log 複製進來：%s（%d bytes）",
         (target, os.path.getsize(target)))
    return target


def read_manifest(path):
    """讀 run_variadic_tables.py 寫的那一份清單。讀不開回 None。

    `tables` 已經**照頁面順序**排好了（Normal_Table 整段在前、段內照列、列內照
    「Variadic Table Name」那一欄），所以這一支照著走就是頁面順序，不必自己排。
    """
    try:
        data = json.loads(io.open(path, encoding="utf-8").read())
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        _say("error", "讀不開 %s：%s", (path, exc))
        return None

    if not isinstance(data, dict) or not isinstance(data.get("tables"), list):
        _say("error", "%s 不像 --manifest 的產物（最外層要是 dict，要有 "
                      "tables）", (path,))
        return None
    return data


def pick_files(manifest):
    """清單 → [(表名, 檔案路徑), ...]，照頁面順序。

    只收 UPLOAD_SUFFIX 那幾種副檔名（預設只有 .png）。一張表在這份 log 裡沒有
    對應的表時，`pngs` 會是空的 —— 那一張記進 missing，不是錯誤（那一頁本來就
    可能列著別隻 log 才有的表），但要講出來，emit 用得到。
    """
    picked = []
    missing = []

    for one in manifest.get("tables") or []:
        title = one.get("title") or "?"
        files = [name for name in (one.get("files") or [])
                 if name.lower().endswith(tuple(UPLOAD_SUFFIX))]
        if not files:
            missing.append(title)
            continue
        for name in files:
            picked.append((title, name))

    return picked, missing


def existing_names(issue_key):
    """那張單上已經有哪些附件檔名（小寫）。問不到回 None。

    問不到不算失敗 —— 那只表示「不知道有沒有重複」，而上傳本身還是做得到的。
    """
    try:
        items = jira_utils.get_issue_attachments(
            JIRA_URL, JIRA_TOKEN, issue_key,
            timeout=TIMEOUT_SECONDS, verify_ssl=VERIFY_SSL)
    except jira_utils.JiraError as exc:
        _say("warn", "問不到 %s 現有的附件（%s）—— 這一次不跳過重複的",
             (issue_key, exc))
        return None
    return set((one.get("filename") or "").lower() for one in items)


def upload(issue_key, picked):
    """照順序一張一張傳。回 (傳上去的, 跳過的, 傳不上去的, 在票上的)。

    最後那一份是 emit 要的：**真的在那張單上、照頁面順序**。它不等於「這一次傳
    上去的」—— 跳過的那幾張也在票上（只是不是這一次傳的），而傳不上去的**不能**
    放進去，票上引用一個不存在的附件會變成一張破圖。

    **順序就是呼叫的順序** —— Jira 不保證附件面板怎麼排（看票的人可以改成照
    檔名或日期），所以真正要靠的是 emit 那一段文字把順序講出來。傳上去的那一份
    清單照順序留著給它用。
    """
    done = []
    skipped = []
    failed = []
    attached = []       # 真的在那張單上的，照頁面順序 —— emit 要的就是這一份

    already = existing_names(issue_key) if SKIP_EXISTING else None

    for title, path in picked:
        name = os.path.basename(path)
        if already is not None and name.lower() in already:
            _say("info", "跳過   : %s（那張單上已經有同名的附件了）", (name,))
            skipped.append((title, name))
            # 跳過的照樣算「在票上」—— 它就在那裡，只是不是這一次傳的。emit
            # 要是漏掉它，票上那份清單就少一張，而圖明明在。
            attached.append((title, name))
            continue

        try:
            jira_utils.add_issue_attachment(
                JIRA_URL, JIRA_TOKEN, issue_key, path,
                timeout=TIMEOUT_SECONDS, verify_ssl=VERIFY_SSL)
        except jira_utils.JiraError as exc:
            _say("error", "傳不上去 %s：%s", (name, exc))
            failed.append((title, name))
            continue

        _say("info", "上傳   : %s（%s）", (name, title))
        done.append((title, name))
        attached.append((title, name))
        if already is not None:
            already.add(name.lower())

    return done, skipped, failed, attached


def attachment_text(attached):
    """Jira wiki markup：照順序，一張圖一段附件連結＋內嵌圖。

    `attached` 是**真的在那張單上、照頁面順序**的那一份（見 upload()）。順序是
    這一支唯一知道、而票上看不出來的東西 —— Jira 的附件面板不保證照上傳順序排，
    所以順序要靠這一段文字表達。

    版型在設定區的 EMIT_ITEM_FORMAT。**檔名不做任何跳脫** —— Jira 的 markup 沒有
    跳脫語法，而消費端取的檔名只會有字母、數字、底線、中括號、句點（空白會換成
    底線）。真要有別的字元，那是消費端的命名規則該管的事。
    """
    items = []
    for _title, name in attached:
        try:
            items.append(EMIT_ITEM_FORMAT.format(
                name=name, width=EMIT_IMAGE_WIDTH, height=EMIT_IMAGE_HEIGHT))
        except (KeyError, IndexError, ValueError) as exc:
            # 版型是設定值，打錯的話不該讓整條流程死在最後一步 —— 退回只有
            # 檔名的那一行，並且講清楚是版型的問題。
            _say("error", "EMIT_ITEM_FORMAT 套不上去（%s）：%r",
                 (exc, EMIT_ITEM_FORMAT))
            items.append("- [^%s]" % name)

    # 一張都沒有就回空字串，不是一個換行 —— 回換行的話 emit 會照樣送出去，
    # 票上多一個空白段落，而那沒有告訴任何人任何事。
    if not items:
        return ""
    return EMIT_ITEM_JOIN.join(items) + "\n"


def emit_text(issue_key, done, skipped, missing, failed):
    """給人讀的那一段（EMIT_MODE = "report"）。

    有幾張傳不上去的時候**也走這一支**（只要至少有一張傳上去了）：只報成功的
    那幾張等於在票上說謊 —— 看票的人會以為圖齊了。
    """
    lines = ["Variadic Table 的圖已經掛上來了（照 Confluence 頁面的順序）："]
    for index, (title, name) in enumerate(done, 1):
        lines.append("%d. %s —— %s" % (index, title, name))

    if skipped:
        lines.append("")
        lines.append("這幾張原本就在這張單上，沒有重複上傳：")
        for title, name in skipped:
            lines.append("- %s —— %s" % (title, name))

    if failed:
        lines.append("")
        lines.append("這幾張**沒有**傳上來（看 %s 那一次的紀錄）："
                     % (_run_id or "run.log"))
        for title, name in failed:
            lines.append("- %s —— %s" % (title, name))

    if missing:
        lines.append("")
        lines.append("這幾張在規則頁上有、但這份 log 裡沒有：%s"
                     % "、".join(missing))

    return "\n".join(lines) + "\n"


def _emit_payload(issue_key, done, skipped, missing, failed, attached):
    """這一次要 emit 的字串，照 EMIT_MODE 決定形狀。

    不管哪一種，**組出來的另外兩種也寫進 run.log** —— 換一種版型之前想先看看它
    長什麼樣，不必為了這件事跑一次真的上傳。
    """
    report = emit_text(issue_key, done, skipped, missing, failed)
    markup = attachment_text(attached)

    if EMIT_MODE == "hello":
        chosen = EMIT_HELLO
    elif EMIT_MODE == "report":
        chosen = report
    else:
        chosen = markup

    _say("debug", "emit 送出去的（EMIT_MODE=%r）：\n%s", (EMIT_MODE, chosen),
         to_host=False)
    for name, text in (("attachments", markup), ("report", report)):
        if text != chosen:
            _say("debug", "（另一種版型 %s 長這樣）：\n%s", (name, text),
                 to_host=False)
    return chosen


# 卡在哪一步 → 一句人話。`run` 那一步要看退出碼才說得準，所以不在這張表裡。
_FAIL_REASON = {
    "config": "這一支的設定還沒填好（Jira 的網址或權杖）。",
    "log": "FA 給的 log 路徑不是一個檔案。",
    "copy": "那份 log 複製不進這一次的資料夾。",
    "get": "收表那一步沒成 —— Confluence 那一頁拿不到，或那一頁解不開。",
    "manifest": "跑圖那一步的清單讀不開。",
    "upload": "圖都畫好了，但傳不上這張單。",
}


def fail_reason(code, stage, missing=()):
    """為什麼沒成，一兩句人話。回一串行。

    **`run` 那一步要分退出碼**，而且這正是最容易問錯的一件事：

      退出碼 2  跑圖那一支**沒跑起來** —— 最常見的是規則頁上一列都沒對上這份
                log 的 Pattern（那一欄要填判定下一行 ` - ` 後面那一段）。也可能
                是消費端那兩支不在、或那一份 checkout 太舊。
      退出碼 1  它**跑完了，但一張圖都沒有** —— 規則頁上指定的那幾張 Variadic
                Table 不在這份 log 裡（表名打錯、或這一隻 log 真的沒有那幾張）。

    「log 裡找不到那幾張表」是**1**，不是 2。兩個都卡在 `run`，所以只看 stage
    會把兩件事當成同一件。
    """
    lines = []
    if stage == "run":
        if code == 2:
            lines.append("跑圖那一步沒跑起來。最常見的原因是**規則頁上一列都沒"
                         "對上這份 log 的 Pattern** —— 那一欄要填判定下一行"
                         " ` - ` 後面那一段（pattern name），不是 category 或"
                         " sub-category。")
            lines.append("（也可能是消費端那兩支腳本不在，或那一份 checkout "
                         "太舊。run.log 裡那幾行 `|` 開頭的會直接講出來。）")
        else:
            lines.append("跑圖那一步跑完了，但**一張圖都沒有** —— 規則頁上指定"
                         "的那幾張 Variadic Table 不在這份 log 裡。")
    elif stage in _FAIL_REASON:
        lines.append(_FAIL_REASON[stage])
    elif stage:
        lines.append("卡在「%s」那一步。" % stage)

    if missing:
        lines.append("規則頁上有、但這份 log 裡沒有的：%s" % "、".join(missing))
    return lines


def fail_text(code, stage="", missing=()):
    """失敗的時候貼到票上的那一段。

    先講**為什麼**（看票的人只能從這裡知道要去改什麼），再附原始訊息。只貼原始
    訊息的話，看到的人得自己從「退出碼 2」反推成因 —— 而那正是這一段存在的理由。
    """
    lines = ["Variadic Table 的圖這一次沒有掛上來（退出碼 %d）。" % code]
    lines += fail_reason(code, stage, missing)
    if _run_id:
        lines.append("這一次的紀錄：%s" % _run_id)
    # 截短：票上是給人讀的，而 requests 的連線錯誤一行就三百多個字元，三行就
    # 把整段話淹掉。全文在 run.log 裡，上面那一行指得過去。
    for one in _errors[:MAX_EMIT_ERRORS]:
        text = one if len(one) <= MAX_EMIT_ERROR_CHARS else \
            one[:MAX_EMIT_ERROR_CHARS] + "…（全文在 run.log）"
        lines.append("- %s" % text)
    if len(_errors) > MAX_EMIT_ERRORS:
        lines.append("- …另外還有 %d 行，看 run.log"
                     % (len(_errors) - MAX_EMIT_ERRORS))
    return "\n".join(lines) + "\n"


# 「看票的人幫得上忙」的那幾步。actionable（預設）只在這幾步 emit。
#
#   upload  圖畫好了但傳不上去 —— 等著看圖的人就在票上，而他至少知道「還沒好」
#   run     規則頁和這份 log 對不起來（Pattern 填錯、表名不在這份 log 裡）——
#           **那一頁就是人改的**，所以這一步最該講
#   get     Confluence 那一頁拿不到或解不開 —— 同上
#
# 不在裡面的（config／log／copy／manifest）是這台機器自己的事：設定沒填、路徑
# 不對、清單讀不開。那些貼到票上只是讓看票的人讀一段他幫不上忙的訊息，而原因
# 全都在 run.log 裡。
_ACTIONABLE_STAGES = ("upload", "run", "get")


# 跑圖那一步「什麼都沒產出」的兩種成因，症狀一樣但性質完全不同：
#
#   這份 log 裡沒有那些表 ／ 一列都沒對上 Pattern   → 資料對不起來（算「找不到」）
#   消費端那兩支不在、太舊、或產物壞了               → **真的壞了**
#
# 靠它自己訊息裡的字樣認。字樣改了這裡會失效 —— 失效的方向是「把壞了當成找不
# 到」，所以這幾個字串要挑它**最穩定**的那幾句（都是給使用者看的結論句，不是
# 中間過程）。
_BROKEN_MARKERS = (
    "checkout 太舊",
    "找不到腳本資料夾",
    "沒有命令列入口",
    "不像 get_variadic_tables.py 的產物",
    "不是合法的 JSON",
    "叫不動",
)


def _not_found_only(result):
    """這一次的非 0 是不是**只因為「找不到」**。

    是的話退出碼回 0（見設定區的 NOT_FOUND_IS_OK）—— 那是這份 log 和那一頁對不
    起來，不是工具壞了，而對不起來是常態。

    四個條件都要成立：

      有非 0            零本來就不用處理
      沒有傳不上去的     那是真的失敗（Jira 拒絕、連不上）
      卡在 run 或沒卡住  其餘幾步（config／log／copy／get／manifest／upload）
                        都是真的失敗
      訊息裡沒有壞掉的字樣  消費端不在／太舊／產物壞了，症狀也是「什麼都沒產出」
    """
    if not NOT_FOUND_IS_OK or not result["code"]:
        return False
    if result["failed"]:
        return False
    if result["stage"] not in ("", "run"):
        return False
    for one in _errors:
        for marker in _BROKEN_MARKERS:
            if marker in one:
                return False
    return True


def should_emit_on_fail(stage):
    """失敗時要不要 emit。

      "actionable"（預設）  只在看票的人幫得上忙的那幾步（見 _ACTIONABLE_STAGES）
      "upload"              只有上傳那一步（舊的預設）
      "always" / "never"    照字面

    也收 true／false：true 等於 "always"、false 等於 "never"。
    """
    value = HOST_EMIT_ON_FAIL
    if value is True:
        value = "always"
    elif value is False:
        value = "never"
    value = str(value).strip().lower()

    if value == "always":
        return True
    if value == "never":
        return False
    if value == "upload":
        return stage == "upload"
    return stage in _ACTIONABLE_STAGES


def _result(code, done=(), skipped=(), missing=(), failed=(), attached=(),
            stage=""):
    """flow() 的回傳。用 dict 不用 tuple —— 五、六個位置的 tuple 在呼叫端讀不
    出誰是誰，而且加一個欄位就得改每一個 return。
    """
    return {"code": code, "done": list(done), "skipped": list(skipped),
            "missing": list(missing), "failed": list(failed),
            "attached": list(attached), "stage": stage}


def flow(issue_key, log_path, folder, script_dir="", upload_enabled=True,
         page="", storage=""):
    """第 2～6 步。回 _result()。

    page／storage 只有命令列模式會給（`--page`／`--file`），轉給收表那一步。
    host 模式一律讀設定區的 PAGE_ID —— 那個系統上沒有人在旁邊挑頁面。
    `--file` 是離線驗這條路徑用的：不連 Confluence 也能從頭跑到上傳前一步。
    """
    python = PYTHON or sys.executable

    # 權杖還是範本值的話，前面幾步會照跑，到最後一步才回 401 —— 那時候圖都畫
    # 好了，而訊息看起來像 Jira 壞掉。只在真的要上傳的時候檢查：--no-upload
    # 根本不碰 Jira，不該被憑證擋住。
    if upload_enabled:
        blank = _still_placeholder(_JIRA_PLACEHOLDERS)
        if blank:
            _say("error", "下面這幾個設定還是範本裡的值：%s",
                 ("、".join(blank),))
            _say("error", "填在 %s（設定檔優先）。", (_config_file(),))
            return _result(2, stage="config")

    copied = copy_log(log_path, folder)
    if copied is None:
        return _result(2, stage="copy")

    artifact = os.path.join(folder, ARTIFACT_NAME)
    manifest_path = os.path.join(folder, MANIFEST_NAME)

    # 設定值不用傳：併成一個檔案之後那一步讀的就是這一份設定檔，模組層已經
    # 套好了（_apply_config()）。權杖也因此從頭到尾沒上過命令列。
    get_argv = [python, _tool(GET_SCRIPT), "-o", artifact]
    if page:
        get_argv += ["--page", page]
    if storage:
        get_argv += ["--file", storage]
    if HOST_FILE_VERBOSE:
        get_argv += ["-v"]

    code = _run_step(3, "收表（%s → JSON）"
                     % ("離線檔" if storage else "Confluence"), get_argv)
    if code == 2:
        _say("error", "收表那一步沒跑成 —— 沒有產物可以餵，後面不跑了。")
        return _result(2, stage="get")

    # 「回 1」在那一支的約定裡是「產出來了但不完整」，但**別只看退出碼** ——
    # 它整個掛掉（例如 script_utils 不在 path 上，Python 丟 traceback）的時候
    # 退出碼也是 1，而那時候一個檔都沒有。只看退出碼的話，這裡會報「那一頁有
    # 解不開的地方」，而真正的原因（traceback）在子行程的輸出裡，訊息指錯方向
    # 比沒有訊息更花時間。
    if not os.path.isfile(artifact):
        _say("error", "收表那一步回了 %d，而且 %s 根本沒產出來 —— 那一步不是"
                      "「解不開幾列」，是整個沒跑起來。",
             (code, os.path.basename(artifact)))
        _say("error", "看上面那幾行它自己的輸出（run.log 裡 `|` 開頭的那些）。")
        return _result(2, stage="get")

    if code:
        _say("warn", "收表那一步回了 %d：產物出來了，但那一頁有解不開的地方。"
                     "下面跑的是解得開的那部分。", (code,))

    argv = [python, _tool(RUN_SCRIPT),
            "--json", artifact,
            "--log", copied,
            "--manifest", manifest_path]
    if script_dir or SCRIPT_DIR:
        argv += ["--script-dir", script_dir or SCRIPT_DIR]
    if RUN_ALL_PATTERNS:
        argv += ["--all-patterns"]
    if RUN_PNG_ONLY:
        argv += ["--png-only"]
    if HOST_FILE_VERBOSE:
        argv += ["-v"]

    run_code = _run_step(4, "跑圖（JSON + log → PNG）", argv)
    if run_code == 2:
        _say("error", "跑圖那一步沒跑成，沒有圖可以傳。")
        return _result(2, stage="run")

    manifest = read_manifest(manifest_path)
    if manifest is None:
        return _result(2, stage="manifest")

    picked, missing = pick_files(manifest)
    _say("info", "第 5 步 清單：%d 張表有圖、%d 張沒有",
         (len(picked), len(missing)))
    for title, path in picked:
        _say("debug", "  %s -> %s", (title, path))
    if missing:
        _say("warn", "這幾張在規則頁上有、但這份 log 裡沒有：%s",
             ("、".join(missing),))

    if not picked:
        _say("error", "一張圖都沒有 —— 沒東西可以傳。"
                      "看上面跑圖那一步的訊息（沒裝 Pillow、或這份 log 裡"
                      "沒有那幾張表）。")
        return _result(1, missing=missing, stage="run")

    if not upload_enabled:
        _say("info", "第 6 步 上傳：跳過（--no-upload）")
        for index, (title, path) in enumerate(picked, 1):
            _say("info", "  %d. %s —— %s", (index, title,
                                            os.path.basename(path)))
        return _result(1 if run_code else 0, missing=missing)

    _say("info", "第 6 步 上傳 %d 張到 %s", (len(picked), issue_key))
    done, skipped, failed, attached = upload(issue_key, picked)

    if failed:
        return _result(1, done=done, skipped=skipped, missing=missing,
                       failed=failed, attached=attached, stage="upload")
    # 跑圖那一步有幾次沒做成（某張表沒有圖之類）也要反映出來。
    return _result(1 if run_code else 0, done=done, skipped=skipped,
                   missing=missing, attached=attached)


# ===========================================================================
# 入口
# ===========================================================================

def _prepare(issue_key, out_dir=""):
    """定下這一次的名字、開資料夾、開 run.log。回 (資料夾, 是不是臨時的)。

    名字要在**第一行訊息之前**定下來 —— 不然開頭那幾行沒有 run id，而開頭正是
    「單號是什麼、log 在哪」這些最該認得出來的訊息。
    """
    global _run_id

    started = datetime.datetime.now()
    issue_name = _safe_name(issue_key, RUN_NO_ISSUE)
    fields = {"date": started.strftime("%Y%m%d"),
              "time": started.strftime("%H%M%S"),
              "issue": issue_name}
    leaf = RUN_LEAF_FORMAT.format(**fields)
    _run_id = RUN_ID_FORMAT.format(**fields)

    folder, temporary, used = _out_dir(fields["date"], leaf, out_dir)
    if folder is None:
        return None, False, started
    if used != leaf:
        # 撞名讓了路，run id 跟著走 —— 訊息上那個字串必須就是資料夾的名字。
        _run_id += used[len(leaf):]

    _open_run_log(folder)
    return folder, temporary, started


def _write_result(record):
    """這一次的結果寫成一行 JSON。見設定區的 RESULT_JSON。

    EXIT_ZERO_ALWAYS 打開而 RESULT_JSON 留空的時候自動寫到 stdout —— 退出碼被
    收斂掉之後，那一行就是唯一還看得出成敗的東西，不能同時兩個都沒有。

    **stdout 只有這一行。** 所有訊息都走 stderr／fa.log／run.log（見
    script-envelope：stdout 是結果通道），所以叫的人可以直接 `json.loads` 整個
    stdout，不必去濾訊息。
    """
    target = RESULT_JSON or ("-" if EXIT_ZERO_ALWAYS else "")
    if not target:
        return

    line = json.dumps(record, ensure_ascii=False)
    if target == "-":
        sys.stdout.write(line + "\n")
        sys.stdout.flush()
        return

    try:
        io.open(target, "w", encoding="utf-8").write(line + "\n")
    except (OSError, UnicodeEncodeError) as exc:
        _say("error", "寫不出 %s：%s", (target, exc))


def _finish(folder, record, temporary=False):
    _write_runs_index(folder, record, temporary)
    _close_run_log()


def run_once(issue_key, log_path, out_dir="", script_dir="",
             upload_enabled=True, page="", storage=""):
    """一次完整的流程。回退出碼。命令列與 host 模式共用這一支。"""
    del _errors[:]
    _log_pending[:] = []

    folder, temporary, started = _prepare(issue_key, out_dir)
    if folder is None:
        return 2

    # 設定檔的毛病補講一次 —— 讀設定的時候 run.log 還沒開，而那幾句常常就是
    # 「為什麼我填的東西沒生效」的答案。
    for one in _CONFIG_NOTES:
        _say("warn", "[設定檔] %s", (one,))

    _say("info", "單號     : %s", (issue_key,))
    _say("info", "log      : %s", (log_path,))
    _say("info", "產物     : %s%s", (folder, "（臨時資料夾）" if temporary
                                     else ""))
    if temporary:
        _say("warn", "HOST_LOG_DIR 沒填，這一次的東西放在臨時資料夾裡 —— "
                     "系統清掉之後就查不到了，建議填一個固定路徑。")

    if not log_path or not os.path.isfile(log_path):
        _say("error", "log 不是一個檔案：%r", (log_path,))
        result = _result(2, stage="log")
    else:
        result = flow(issue_key, log_path, folder, script_dir, upload_enabled,
                      page, storage)

    code = result["code"]
    done, skipped = result["done"], result["skipped"]
    missing, failed, stage = result["missing"], result["failed"], \
        result["stage"]
    attached = result["attached"]

    record = {"run": _run_id,
              "start": started.isoformat(timespec="seconds"),
              "secs": round((datetime.datetime.now() - started)
                            .total_seconds(), 1),
              "issue": issue_key or "",
              "log": log_path or "",
              "code": code,
              "dir": folder,
              "uploaded": [name for _title, name in done],
              "skipped": [name for _title, name in skipped],
              "failed": [name for _title, name in failed],
              "missing": missing,
              # 照頁面順序、真的在票上的那一份 —— emit 引用的就是它。
              "attached": [name for _title, name in attached],
              "stage": stage}

    # 要 emit 的那一段**兩種模式都組**，而且放進結果 JSON 裡。
    #
    # 命令列模式沒有 fa，所以 emit 不會發生 —— 但從 n8n／CI 叫起來的人一樣需要
    # 那段文字（他要自己貼到票上，或貼到別的地方去）。不放進 JSON 的話，那段
    # 文字就只存在於「有 fa_helper 的那台機器」上。
    payload = ""
    if code == 0 or done:
        payload = _emit_payload(issue_key, done, skipped, missing, failed,
                                attached)
    elif should_emit_on_fail(stage):
        payload = EMIT_HELLO if EMIT_MODE == "hello" \
            else fail_text(code, stage, missing)
    record["emit"] = payload

    if _fa is not None and payload:
        # 有東西在票上就報那一份清單。一張都沒傳上去才走「這一次沒成」那一段。
        _fa.emit(payload)

    _write_result(record)

    # 退出碼可以被收斂成 0，但 record／JSON／runs.jsonl 裡的 "code" **不動** ——
    # 那是這一次真正的結果，收斂掉的只是「要不要讓叫的人停下來」。
    exit_code = code
    if _not_found_only(result):
        # 「找不到」不算失敗：這份 log 和那一頁對不起來是常態（一頁上本來就會有
        # 別隻 log 的列），不是工具壞了。
        _say("info", "NOT_FOUND_IS_OK：實際是 %d（卡在 %s），但那是「這份 log "
                     "裡沒有那些表」，不是壞了 —— 退出碼回 0。原因在上面那幾行"
                     "和 %s 裡。", (code, stage or "沒卡住", RUN_LOG_NAME))
        exit_code = 0
    elif code and EXIT_ZERO_ALWAYS:
        # 叫的人（n8n 的 Execute Command、CI 的 step、set -e 的 shell）一律把非 0
        # 當失敗，而這幾支的非 0 有一半是「跑完了但不完整」。
        _say("info", "EXIT_ZERO_ALWAYS：實際是 %d，但退出碼回 0 —— 要判斷請讀"
                     "那一行 JSON 的 \"code\"／\"stage\"", (code,))
        exit_code = 0

    _say("info", "這一次回 %d%s（上傳 %d、跳過 %d、傳不上去 %d、沒有圖 %d）",
         (code, "，退出碼 0" if exit_code != code else "",
          len(done), len(skipped), len(failed), len(missing)))

    # 失敗的時候**再寫一行到 boot.log**。run.log 和 runs.jsonl 都在這一次的
    # 資料夾裡，而「它說 exit N」的下一步是去找那個資料夾在哪 —— boot.log 的
    # 位置是固定的（HOST_LOG_DIR 或這個 .py 旁邊），所以那一行就是入口。
    #
    # 收斂成 0 的也寫：「退出碼 0 但其實沒產出」正是之後要查的那一種，而退出碼
    # 已經不會替它喊了。
    if code:
        _boot_log("%s 回 %d（卡在 %s，退出碼 %d）：%s"
                  % (_run_id or "(沒有 run id)", code, stage or "?", exit_code,
                     folder))
        for one in _errors[:3]:
            _boot_log("  %s" % one)

    _finish(folder, record, temporary)
    return exit_code


def host_main():
    """那個系統上的入口：一個參數都不給。

    設定值的檢查不在這裡，在 flow() 裡面 —— 那時候 run id 和資料夾都已經定下來
    了，所以「這一次因為沒填權杖而失敗」這件事一樣會進 run.log 和 runs.jsonl。
    擋在這裡的話那一次在索引上不存在，而「這一次失敗了」正是之後要查的事。
    """
    if not _check_imports():
        # 那個系統上看不到 stdout，所以報告不是印給它看的 —— 是寫進 boot.log，
        # 讓「它說 exit 2」的下一步有東西可以看。
        _boot_log("host 模式啟動失敗，下面是 --selftest 的結果：")
        for line in _selftest_lines():
            _boot_log(line)
        return 2

    # 一行環境交代。那個系統上「跑不起來」最常見的原因都在這一行裡 ——
    # 哪一個 python、script_utils 從哪裡來、那兩支在不在。
    _say("info", "環境     : python=%s｜script_utils=%s",
         (sys.executable or "(不知道)", _utils_root() or "(找不到)"))
    # 設定檔讀到哪一份、HOST_LOG_DIR 收到什麼 —— 「我明明填了」最快的對帳方式。
    _say("info", "設定     : %s%s｜HOST_LOG_DIR=%s",
         (_config_file(), "" if os.path.isfile(_config_file()) else "（不在）",
          HOST_LOG_DIR or "(空的 → 臨時資料夾)"))

    payload = _fa.payload()
    return run_once(_fa.issue_key(payload), _fa.log_file())


def _selftest_rows():
    """把「跑不起來」的每一個可能成因一次查完。回 [(過了沒, 名字, 細節), …]。

    為什麼要有這一支：那個系統上只看得到退出碼和 `fa.log()`，而「exit 2」可以
    來自六七個地方。與其一次猜一個、改一行、再上傳一次，不如在**同一台機器、
    同一個 Python、同一個資料夾**裡把環境整個攤開來看。

    它不碰 Confluence、不碰 Jira、不動任何檔案 —— 只回答「該在的東西在不在」。
    """
    rows = []

    def check(name, ok, detail):
        rows.append((bool(ok), name, detail))

    check("python", True, sys.version.split()[0] + "｜" +
          (sys.executable or "(sys.executable 是空的！子行程會叫不動)"))
    check("這個 .py", True, os.path.abspath(__file__))
    try:
        check("工作目錄", True, os.getcwd())
    except OSError as exc:
        check("工作目錄", False, str(exc))

    # --- fa_helper -------------------------------------------------------
    where = [one for one in _host_candidates()
             if os.path.isfile(os.path.join(one, HOST_MODULE + ".py"))]
    if _fa is not None:
        check(HOST_MODULE, True, "匯得到：%s"
              % getattr(_fa, "__file__", "(沒有 __file__)"))
    elif where:
        check(HOST_MODULE, False,
              "%s.py 在 %s，但匯不動：%s"
              % (HOST_MODULE, where[0], _HOST_IMPORT_ERROR or "?"))
    else:
        check(HOST_MODULE, False,
              "找不到（命令列模式不需要它）。找過：%s"
              % "、".join(_host_candidates()))

    # --- script_utils ----------------------------------------------------
    root = _utils_root()
    check("script_utils", root, root or
          "找不到。找過：%s、%s" % (_utils_parent(),
                                  os.path.join(_REPO_ROOT, "scripts")))
    check("  logger", logger is not None,
          getattr(logger, "__file__", _IMPORT_ERROR or "沒有"))
    check("  jira_utils", jira_utils is not None,
          getattr(jira_utils, "__file__", _IMPORT_ERROR or "沒有"))
    if jira_utils is not None:
        check("  add_issue_attachment()",
              hasattr(jira_utils, "add_issue_attachment"),
              "有" if hasattr(jira_utils, "add_issue_attachment")
              else "沒有 —— 那一份 script_utils 太舊")
    check("  requests", *_probe("requests",
                                "—— jira_utils 要它才連得上 Jira"))

    # --- 那幾支腳本 -------------------------------------------------------
    #
    # 第 3、4 步已經併進這個檔案，所以查的是進入點在不在，不是旁邊有沒有那兩
    # 個 .py —— 佈署的時候只要複製這一支。
    for name, entry in sorted(_ENTRY_BY_SCRIPT.items()):
        check("  %s 那一步" % name[:-3], callable(globals().get(entry)),
              "併在這個檔案裡（%s）" % entry)

    folder = SCRIPT_DIR or "(交給 run_variadic_tables.py 的預設)"
    if SCRIPT_DIR:
        for name in ("parsing_VariadicTable.py",
                     "parsing_VariadicTable_Highlight.py"):
            full = os.path.join(SCRIPT_DIR, name)
            check("  " + name, os.path.isfile(full), full)
    else:
        check("  消費端那兩支", True, folder)

    check("  Pillow", *_probe(
        "PIL", "—— 消費端畫不出 PNG（而且它那時候的退出碼是 0）。"
               "要裝在**跑子行程的那個 python** 裡"))

    # --- 設定 -------------------------------------------------------------
    path = _config_file()
    check("設定檔", os.path.isfile(path),
          path + ("" if os.path.isfile(path) else "（不在 —— 用設定區的值）"))
    # 設定檔讀得進來不代表每一行都收下了。打錯的名字、少一個 `=`、轉不過去的
    # 值都只會被跳過 —— 而跳過的那一行就是「我明明填了卻沒生效」。
    check("  設定檔的毛病", not _CONFIG_NOTES,
          "沒有" if not _CONFIG_NOTES
          else "%d 條：%s" % (len(_CONFIG_NOTES), _CONFIG_NOTES[0]))
    for one in _CONFIG_NOTES[1:]:
        check("  ", False, one)
    blank = _still_placeholder(_JIRA_PLACEHOLDERS)
    check("  Jira 的設定", not blank,
          "還是範本值：%s" % "、".join(blank) if blank else "填好了")
    blank = _still_placeholder(_CONFLUENCE_PLACEHOLDERS)
    check("  Confluence 的設定", not blank,
          "還是範本值：%s（離線 --file 不需要）" % "、".join(blank)
          if blank else "填好了")
    check("  HOST_LOG_DIR", True, HOST_LOG_DIR or
          "(空的 —— 每次跑開臨時資料夾，出事之後多半已經被清掉了)")

    return rows


def _selftest_lines():
    """selftest 的結果，一行一個字串。"""
    return ["[%s] %-24s %s" % ("v" if ok else "x", name, detail)
            for ok, name, detail in _selftest_rows()]


def selftest():
    """印出來給人看。回 0＝都過。"""
    rows = _selftest_rows()
    bad = 0
    for ok, name, detail in rows:
        if not ok:
            bad += 1
        sys.stdout.write("[%s] %-24s %s\n" % ("v" if ok else "x", name,
                                               detail))
    sys.stdout.write("\n%s\n" % ("都過了。" if not bad
                                  else "有 %d 項沒過（上面 [x] 那幾行）。"
                                       % bad))
    return 1 if bad else 0


def _probe(name, missing_note):
    """那個套件在不在。回 (在不在, 要印的字)。

    真的 import 一次，不用 find_spec —— 「裝了但壞了」（相依缺一半）也要算進
    「不在」，而那只有真的 import 才看得出來。
    """
    try:
        module = __import__(name)
    except Exception as exc:                     # noqa: BLE001
        return False, "沒有（%s: %s）%s" % (type(exc).__name__, exc,
                                           missing_note)
    return True, getattr(module, "__version__", "有")


def _no_host_report():
    """一個參數都沒有、而 fa_helper 又匯不到 —— 把這件事講到看得見。

    這就是「exit 2 而且什麼都沒說」的那一條路：那個系統不給參數地叫起來，這一支
    卻以為自己在命令列上跑，於是 argparse 印一行 usage 到 **stderr**（那邊看不到）
    並且 exit 2。

    訊息同時寫 stderr 和 boot.log —— 兩個通道都走，因為在這個時間點我們還不知道
    哪一個看得到。
    """
    lines = [
        "這一支是不給參數叫起來的（那個系統的叫法），但 `import %s` 失敗 ——"
        " 所以它不知道自己在 host 模式。" % HOST_MODULE,
        "原因：%s" % (_HOST_IMPORT_ERROR or "找不到那個模組"),
        "找過這幾個資料夾：",
    ]
    for one in _host_candidates():
        mark = "有" if os.path.isfile(
            os.path.join(one, HOST_MODULE + ".py")) else "沒有"
        lines.append("  [%s] %s" % (mark, one))
    lines += [
        "最常見的成因：這一支和 add_analysis_note.py **不在同一個資料夾**，而"
        " %s.py 只在那一支旁邊。" % HOST_MODULE,
        "解法二選一：把這一支搬過去，或是在 %s 裡填"
        " HOST_MODULE_PATH = <那個資料夾>。" % _CONFIG_NAME,
        "（在本機手動跑的話，給 --issue 和 --log 就是命令列模式，不需要 %s。）"
        % HOST_MODULE,
    ]

    for one in lines:
        sys.stderr.write(one + "\n")
        _boot_log(one)
    return 2


# 子指令 → 進入點。那兩步的旗標原封不動 —— 這裡只是把 sys.argv 擺好再叫它，
# 和以前單獨跑那一支完全等價。
_SUBCOMMANDS = (
    ("get",  "main_get",  "只去 Confluence 收表，產出那一份 JSON"),
    ("run",  "main_run",  "只拿現成的 JSON + log 跑圖"),
    ("both", "main_both", "收表 + 跑圖，不上傳（原 variadic_tables.py）"),
)


def main_both():
    """收表 + 跑圖，不碰 Jira。原本是獨立的 variadic_tables.py。

    兩步之間靠那一份 JSON 接起來，所以這裡只要把兩步的旗標各自擺好，中間那個
    檔名兩邊填同一個。
    """
    parser = argparse.ArgumentParser(
        prog="attach_variadic_tables.py both",
        description="收表 + 跑圖：Confluence 那一頁 → JSON → 那幾張 PNG",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""不上傳。要上傳就不給子指令（七步跑完），或加 --no-upload 只到
畫圖為止。

  %(prog)s --log run.log
  %(prog)s --log run.log --file samples/variadic_tables_page.xml
  %(prog)s --log run.log --reuse          跳過收表，用現成的那一份 JSON
""")
    parser.add_argument("--log", required=True, help="要處理的 log")
    parser.add_argument("--json", help="中間那份 JSON 放哪（兩步都會收到）；"
                                       "不給就用設定區的 OUTPUT_JSON")
    parser.add_argument("--page", help="轉給收表那一步：改讀別的頁面 id")
    parser.add_argument("--file", help="轉給收表那一步：離線解析存下來的 "
                                      "storage 檔，不連線")
    parser.add_argument("--reuse", action="store_true",
                        help="跳過收表那一步，直接用現有的那一份 JSON")
    parser.add_argument("--script-dir", help="消費端那兩支在哪")
    parser.add_argument("--all-patterns", action="store_true",
                        help="轉給跑圖那一步：不照 Pattern 挑列")
    parser.add_argument("--png-only", action="store_true",
                        help="轉給跑圖那一步：只產 PNG")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="兩步都印 DEBUG")
    args = parser.parse_args()

    if args.verbose and logger is not None:
        logger.set_verbose(True)

    artifact = args.json or OUTPUT_JSON

    if not args.reuse:
        get_argv = [sys.executable, GET_SCRIPT, "-o", artifact]
        if args.page:
            get_argv += ["--page", args.page]
        if args.file:
            get_argv += ["--file", args.file]
        if args.verbose:
            get_argv += ["-v"]

        code = _run_step(1, "收表（%s → JSON）"
                         % ("離線檔" if args.file else "Confluence"), get_argv)
        if code == 2:
            return 2

    run_argv = [sys.executable, RUN_SCRIPT, "--json", artifact,
                "--log", args.log]
    if args.script_dir or SCRIPT_DIR:
        run_argv += ["--script-dir", args.script_dir or SCRIPT_DIR]
    if args.all_patterns:
        run_argv += ["--all-patterns"]
    if args.png_only:
        run_argv += ["--png-only"]
    if args.verbose:
        run_argv += ["-v"]

    return _run_step(2, "跑圖（JSON + log → PNG）", run_argv)


def _usage():
    print(__doc__.strip().splitlines()[0])
    print("")
    print("用法：")
    print("  attach_variadic_tables.py [旗標]            七步跑完（預設）")
    print("  attach_variadic_tables.py <子指令> [旗標]")
    print("")
    print("子指令：")
    for name, _entry, note in _SUBCOMMANDS:
        print("  %-6s %s" % (name, note))
    print("")
    print("每一個子指令自己的旗標：attach_variadic_tables.py <子指令> --help")
    print("整支的旗標：attach_variadic_tables.py --help")


def main():
    # 子指令先分流。擺在 argparse 之前，那幾步的旗標才不會和這一支的撞名
    # （兩邊都有 --log、--file、--page，意思也不完全一樣）。
    argv = sys.argv[1:]
    table = {name: entry for name, entry, _note in _SUBCOMMANDS}
    if argv and argv[0] in table:
        sys.argv = [sys.argv[0]] + argv[1:]
        return globals()[table[argv[0]]]()
    if argv and argv[0] in ("help", "--sub-help"):
        _usage()
        return 0

    # 一個參數都沒有＝那個系統的叫法。走到這裡表示 fa_helper 匯不到，而 argparse
    # 接下來只會印一行 usage 到 stderr 然後 exit 2 —— 那正是「什麼都沒說」。
    if len(sys.argv) <= 1:
        return _no_host_report()

    parser = argparse.ArgumentParser(
        description="把 Variadic Table 的圖掛到那張 Jira 單上（host 模式用的"
                    "那一支；命令列是為了在本機驗同一條路徑）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""那個系統上一個參數都不給（單號和 log 向 fa_helper 要）。
本機要驗就自己給：

  %(prog)s --issue FA-1234 --log run.log --out-dir /tmp/try --no-upload
  %(prog)s --issue FA-1234 --log run.log --script-dir ../info-tab/scripts/log_info/log_script
""")
    parser.add_argument("--issue", help="單號（host 模式向 fa_helper 要）")
    parser.add_argument("--log", help="要處理的 log（host 模式向 fa_helper 要）")
    parser.add_argument("--out-dir", help="這一次的東西放哪（預設看設定區的 "
                                          "HOST_LOG_DIR）")
    parser.add_argument("--script-dir", help="消費端那兩支在哪")
    parser.add_argument("--page", help="轉給收表那一步：改讀別的頁面 id")
    parser.add_argument("--file", help="轉給收表那一步：離線解析存下來的 "
                                      "storage 檔，不連 Confluence")
    parser.add_argument("--exit-zero", action="store_true",
                        help="退出碼一律回 0（n8n／CI 用）。真正的狀態在那一行"
                             " JSON 的 code／stage 裡 —— 這時預設就會印到 stdout")
    parser.add_argument("--result-json", metavar="檔案或 -",
                        help="把這一次的結果寫成一行 JSON。- ＝寫到 stdout")
    parser.add_argument("--selftest", action="store_true",
                        help="把「跑不起來」的每一個可能成因查一遍並印出來，"
                             "什麼都不跑、什麼都不碰。回 0＝都過")
    parser.add_argument("--no-upload", action="store_true",
                        help="跑完就停，不真的傳到 Jira（只把會傳什麼、照什麼"
                             "順序印出來）")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 也印")
    args = parser.parse_args()

    # --selftest 要在 _check_imports() **之前** —— 它存在的理由就是「有東西
    # 搆不到」，那時候 _check_imports() 會先回 2，報告就印不出來了。
    if args.selftest:
        return selftest()

    if not _check_imports():
        return 2

    if args.verbose:
        logger.set_verbose(True)

    # 命令列蓋過設定檔／設定區。
    global EXIT_ZERO_ALWAYS, RESULT_JSON
    if args.exit_zero:
        EXIT_ZERO_ALWAYS = True
    if args.result_json:
        RESULT_JSON = args.result_json

    if not args.log or not args.issue:
        parser.error("命令列模式要給 --issue 和 --log"
                     "（host 模式才會自己向 fa_helper 要）")

    return run_once(args.issue, os.path.abspath(args.log),
                    out_dir=args.out_dir or "",
                    script_dir=args.script_dir or "",
                    upload_enabled=not args.no_upload,
                    page=args.page or "",
                    storage=os.path.abspath(args.file) if args.file else "")


if __name__ == "__main__":
    # --selftest 要擋在**分流之前**：host 模式不看 argv（那個系統一個參數都不
    # 給），所以擺在 main() 裡的話，在「fa_helper 匯得到」的那台機器上就永遠
    # 跑不到 —— 而那正是最需要它的那一台。
    if "--selftest" in sys.argv[1:]:
        sys.exit(selftest())

    # start() 已經在模組層叫過了（見「script_utils：start() 之後才 import」）。
    sys.exit(host_main() if _HOST_MODE else main())
