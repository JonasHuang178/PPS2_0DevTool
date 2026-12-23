#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""attach_variadic_tables —— 把 Variadic Table 的圖掛到那張單上。

那個 FA 系統上跑的那一支：**一個參數都不給**，單號和 log 都向 `fa_helper` 要，
跑完把圖上傳到那張 Jira 單，再把結果交給 `fa.emit()`。

    1. fa.payload() / fa.issue_key() / fa.log_file()   單號、log 在哪
    2. 開這一次的資料夾，把那份 log 複製進去
    3. get_variadic_tables.py   Confluence 那一頁 → variadic_tables.json
    4. run_variadic_tables.py   那份 JSON + log → 一堆 PNG + manifest.json
    5. 讀 manifest（已經照頁面順序排好了）
    6. jira_utils.add_issue_attachment()  照那個順序一張一張傳
    7. fa.emit(…)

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

## 為什麼那兩步是開子行程

和 `run_variadic_tables.py` 叫消費端同一個理由：一步爆掉不拖累另一步、那幾支
模組層的設定不會互相污染、印出來的每一行都能直接貼到終端機重跑。憑證也因此
留在各自那一支裡 —— Confluence 的權杖只有 `get_variadic_tables.conf` 知道，這
一支只碰 Jira 的。

## script_utils 放哪

和 `add_analysis_note.py` 同一套（見「script_utils 掛在哪」那一段）：**預設就是
這個檔案旁邊**，不是版控裡的 `../scripts`。那個系統上的佈局是「腳本和
script_utils 擺在同一個資料夾」，所以預設對準那一邊；在專案原樹裡跑的時候再
多掛一條 `../scripts`，兩條都掛，誰在就用誰。找不到的時候講清楚要放哪，不是
丟一個 ImportError 出來。

那兩支子行程**不必跟著設定**：它們是用絕對路徑叫起來的，Python 會把那個檔案
所在的資料夾放在 `sys.path[0]`，所以同一個資料夾的佈局自己就成立。

## 憑證

和那幾支同一套：**設定檔優先、設定區墊底**，設定檔是這個檔案旁邊的
`attach_variadic_tables.conf`。這一支只要 Jira 的網址和權杖（上傳附件要寫入
權限）；Confluence 那一組填在 `get_variadic_tables.conf` 裡，這一支不碰。

## 只傳 PNG

`.txt` 照樣產出（留在這一次的資料夾裡當證據），但不上傳 —— 票上要的是看得懂的
圖，純文字在那裡只是把附件清單洗長。要改用 `UPLOAD_SUFFIX`。
"""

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
# 設定區
# ===========================================================================

# script_utils 在哪。**留空＝這個檔案旁邊**（那個系統上的佈局），在專案原樹裡
# 跑的時候會自己多掛一條 ../scripts。見「script_utils 掛在哪」那一段。
UTILS_PATH = ""

# 那兩支工具在哪。留空＝這個檔案旁邊。
TOOLS_PATH = ""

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

# --- Confluence（這三個是轉給收表那一步的）--------------------------------
#
# 這三個**不是這一支自己用的** —— 它不連 Confluence。填在這裡的話，這一支會把
# **這一份設定檔**用 `--config` 傳給 get_variadic_tables.py，於是整個佈署只要
# 一份設定檔、一次 chmod 600，不必在兩個地方各填一次權杖。
#
# 三個都留空＝不傳，那一支照舊讀它自己旁邊的 get_variadic_tables.conf。
# 兩邊都有的時候**這一份算數**（`--config` 蓋過它自己那一份）。
PAGE_ID = ""
CONFLUENCE_URL = ""
CONFLUENCE_TOKEN = ""

# --- Jira ----------------------------------------------------------------

# 站台網址，**要帶 context path**（API 的根是這個值後面接 /rest/api/2）。
JIRA_URL = "https://jira.example.com"

# Jira 的 personal access token。**填在設定檔裡，不要填在這裡** —— 這個檔案會
# 進版控。上傳附件要寫入權限，唯讀的權杖會在最後一步才回 403。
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

# --- 那個系統上（host 模式） ----------------------------------------------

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

# --- 被別人叫起來的時候（n8n、CI、排程…）---------------------------------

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


# ===========================================================================
# 外部設定檔
# ===========================================================================

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_HERE)

_CONFIG_NAME = "attach_variadic_tables.conf"
_QUOTES = ("'", '"')


def _as_bool(value):
    text = value.strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    raise ValueError("要 true 或 false，收到 %r" % value)


def _as_int(value):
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
    # 那個系統上這三個路徑多半和版控裡的佈局不一樣，所以它們也歸設定檔管 ——
    # 不然每次佈署都得改這個檔案本身。
    "UTILS_PATH": None,
    "TOOLS_PATH": None,
    # 轉給收表那一步的（見設定區）。這一支只看它們「有沒有填」，不看值。
    "PAGE_ID": None,
    "CONFLUENCE_URL": None,
    "CONFLUENCE_TOKEN": None,
    "JIRA_URL": None,
    "JIRA_TOKEN": None,
    "VERIFY_SSL": _as_bool,
    "TIMEOUT_SECONDS": _as_int,
    "SCRIPT_DIR": None,
    "HOST_LOG_DIR": None,
    "HOST_MODULE_PATH": None,
    "BOOT_LOG_NAME": None,
    "CHILD_TAIL_ON_FAIL": _as_int,
    "NOT_FOUND_IS_OK": _as_bool,
    "EXIT_ZERO_ALWAYS": _as_bool,
    "RESULT_JSON": None,
    "HOST_VERBOSE": _as_bool,
    "HOST_FILE_VERBOSE": _as_bool,
    "HOST_EMIT_ON_FAIL": None,
    "EMIT_MODE": None,
    "EMIT_HELLO": None,
    "EMIT_ITEM_FORMAT": _as_text,
    "EMIT_IMAGE_WIDTH": _as_int,
    "EMIT_IMAGE_HEIGHT": _as_int,
    "EMIT_ITEM_JOIN": _as_text,
    "SKIP_EXISTING": _as_bool,
    "RUN_PNG_ONLY": _as_bool,
    "RUN_ALL_PATTERNS": _as_bool,
}

# 這幾個名字是 get_variadic_tables.py 的。同一份設定檔兩支共用的時候，這一支
# 看到它們要安靜地跳過 —— 那不是打錯。反過來那一支也有同一張清單。
#
# 刻意列名字而不是「不認得的一律安靜跳過」：打錯的設定名如果被當成沒填，症狀是
# 「我明明設了」，而那是 _CONFIG_KEYS 那張清單真正要擋的事。
_FOREIGN_KEYS = ("OUTPUT_JSON", "CONFIG_PATH")

_PLACEHOLDERS = {
    "JIRA_URL": "https://jira.example.com",
    "JIRA_TOKEN": "PUT_YOUR_JIRA_PAT_HERE",
}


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
# 和 add_analysis_note.py 同一套（那一支的「script_utils 掛在哪」那一段）：
# **預設就是這個檔案旁邊**，而不是版控裡的 ../scripts。那個系統上的佈局是「腳本
# 和 script_utils 放在同一個資料夾」，所以預設要對準那一邊；在專案原樹裡跑的
# 時候再多掛一條 ../scripts。兩條都掛，誰在就用誰。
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
    elif to_host and (level != "debug" or HOST_VERBOSE):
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
# 流程
# ===========================================================================

def _tool(name):
    return os.path.join(TOOLS_PATH or _HERE, name)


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


def _share_config():
    """這一份設定檔裡有沒有 Confluence 那一組 —— 有就把它傳給收表那一步。

    看「有沒有填」而不是看值：值是什麼是那一支的事（它自己會擋還是範本值的
    情形）。三個裡面有任何一個填了就傳 —— 只填一半是填表的人漏了，而那一支會
    指出少了哪幾個，比這裡自己再判斷一次準。
    """
    return bool(PAGE_ID or CONFLUENCE_URL or CONFLUENCE_TOKEN)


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

    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
    except OSError as exc:
        _say("error", "叫不動 %s：%s", (os.path.basename(argv[1]), exc))
        return 2

    text = (done.stdout or b"").decode("utf-8", "replace")
    if _fa is None and text:
        # 命令列：原樣流過去，和沒有接管的時候一樣。
        sys.stderr.write(text if text.endswith("\n") else text + "\n")
    for line in text.splitlines():
        _say("debug", "  | %s", (line,), to_host=False)

    if done.returncode:
        _say("warn", "第 %d 步回了 %d", (number, done.returncode))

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

    return done.returncode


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
        blank = [name for name, example in _PLACEHOLDERS.items()
                 if globals().get(name) == example]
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

    get_argv = [python, _tool(GET_SCRIPT), "-o", artifact]
    if _share_config():
        # 權杖**不上命令列**（`ps` 看得到，而且會進那個系統的紀錄）—— 傳的是
        # 這一份設定檔的路徑，值由那一支自己去讀。
        get_argv += ["--config", _config_file()]
        _say("debug", "收表那一步改讀這一份設定檔：%s", (_config_file(),))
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
    _say("info", "環境     : python=%s｜script_utils=%s｜tools=%s",
         (sys.executable or "(不知道)", _utils_root() or "(找不到)",
          TOOLS_PATH or _HERE))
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
    for name in (GET_SCRIPT, RUN_SCRIPT):
        full = _tool(name)
        check("  " + name, os.path.isfile(full), full)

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
    blank = [name for name, example in _PLACEHOLDERS.items()
             if globals().get(name) == example]
    check("  Jira 的設定", not blank,
          "還是範本值：%s" % "、".join(blank) if blank else "填好了")
    check("  Confluence 那一組", True,
          "填在這一份裡，會轉給收表那一步" if _share_config()
          else "不在這一份裡 —— 收表那一支讀它自己的 get_variadic_tables.conf")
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


def main():
    import argparse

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
