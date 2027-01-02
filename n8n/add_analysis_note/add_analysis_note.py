#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""add_analysis_note —— 依 Confluence 上的規則分析一份 log，產出往 Jira 貼的那一段。

    python add_analysis_note.py mylog.log        四步跑完
    python add_analysis_note.py                  沒有參數＝那個系統在跑（host 模式）

四步，每一步各有自己的產物，所以每一步都可以單獨再跑一次：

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

單獨跑某一步：

    python add_analysis_note.py log    mylog.log --json --text
    python add_analysis_note.py rules  "v1.0, ssd, feat, p1"
    python add_analysis_note.py report mylog.log --dry-run
    python add_analysis_note.py note   03_report.json

跑得動要兩件事：

    1. script_utils 這個資料夾放在這個檔案旁邊（或填下面的 UTILS_PATH）。
       共用模組層不在這個檔案裡 —— 那一層是給所有功能用的，裝一份就好。
    2. pip install requests。沒裝不會在匯入階段爆，會跑到第 2 步才說。

**憑證和那台機器自己的設定，建議放旁邊的 add_analysis_note.conf**，不要填在下面
的設定區（優先序：設定檔 → 設定區）。那個系統上這個 .py 多半是大家都讀得到的，
而設定檔可以 chmod 600。設定檔管得到的有：Confluence 要去哪裡找那幾頁
（網址、token、ROOT_PAGE／SPACE_KEY、四層的標題規則）、AI 的連線字串與 key、
還有 host 模式那幾個開關。範本見 samples/add_analysis_note.conf.example。

這個檔案就是來源本身 —— 編輯的檔案和上傳的檔案是同一個，沒有建置步驟。
六支的分界用底下那幾條橫幅標著。
"""

import argparse
import datetime
import json
import os
import re
import shutil
import sys
import tempfile
import types
import unicodedata

from urllib.parse import unquote, urlparse

_HERE = os.path.dirname(os.path.abspath(__file__))

# repo 根 —— 這個檔案住在 n8n/<功能>/ 底下，所以要往上兩層。只在專案原樹裡跑
# 的時候用得到（多掛一條 ../../scripts 找 script_utils，見「script_utils 掛在
# 哪」那一段）；那個系統上的佈局是「腳本和 script_utils 擺在同一個資料夾」，
# 走的是 UTILS_PATH 或這個檔案旁邊那一條。
_REPO_ROOT = os.path.dirname(os.path.dirname(_HERE))


# ===========================================================================
# 設定區：常要改的就這些
#
# 其餘幾十個（句子樣板、版面、要不要印哪一行）散在底下各步自己的設定區裡，
# 各步的橫幅下面就是。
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

# 外部設定檔。留空＝這個檔案旁邊的 add_analysis_note.conf（沒有就不讀，不是錯誤）。
#
# 優先序：設定檔 → 這個設定區。所以下面照樣可以填，設定檔不在的時候就是它說了算。
# 它蓋得到哪些名字、值會被轉成什麼型別，看下面的 _CONFIG_KEYS。
CONFIG_PATH = ""

# --- 頁面階層 ------------------------------------------------------------

# 【第一層，固定不變】產品那一頁的名稱。要改就改這一行。
#
# 先寫死一個產品。要改成跟著 log 走的話，log 裡有 ModelNumber（SSD-E27T-1TB）
# 和 Category（E27T）可以用 —— 把它加進下面的 PATH_FIELDS、層號填 1 就好。
PATH_LEVEL_1 = "validation"

# 第二層是 log 裡的 APP Release Version。log 裡沒有那一行（或那一行是空的）時
# 用這個字串 —— 還沒出版的 pattern 就是跑在那條分支上。
PATH_LEVEL_2_WHEN_MISSING = "develop"

# 路徑走不到底的時候，前幾層是「一定要有」的。
#
# 走不到的那一層**以下就不收**，前面幾層照收，並記一筆進 problems（回傳 1，
# 不是 2）—— 第三層（Category）在 Confluence 上還沒建，就拿第一、二層的規則
# 去分析；第四層還沒建，就拿一到三層的。那是「這個測項還沒寫專屬規則」，不是
# 錯誤，而上層的通則本來就適用。
#
#   2      前兩層一定要有（預設）。第一層是產品、第二層是版本 —— 那兩頁不存在
#          表示路徑或設定錯了，不是「還沒寫規則」，照 STRICT_PATHS 處理
#   None   都不要求，走到哪算哪
#   4      四層都要有
#
# 第二層有一個例外在呼叫端（流程驅動那一段）：log 裡沒有 APP Release Version 時
# 第二層用 PATH_LEVEL_2_WHEN_MISSING（預設 "develop"）。那一頁也不在的時候，
# 就是這裡說的「第二層走不到」—— 照樣失敗。
REQUIRED_DEPTH = 2

# 路徑上的某一層，在 Confluence 上的**頁面標題**長什麼樣。
#
# Confluence 的標題在**整個空間**裡不能重複 —— 不是兄弟之間，是整個空間。這支
# 腳本自己不需要那麼強：第二層以下是先列出父頁的子頁、再在那一串裡比標題，所以
# 對腳本而言「兄弟之間唯一」就夠了。標題要帶上下文純粹是 Confluence 的限制。
#
# 兩種組法。組出來都以**這一層自己的名字**收尾（階段頁認的是結尾，見下）：
#
#   "path"      整條路徑都帶（預設）。唯一性由構造保證 —— 路徑本來就不會重複
#   "name"      只有這一層自己的名字。一個空間只擺一個產品、而且同一個名字不會
#               在不同的父頁底下重複出現的時候才夠
#
# 也認得 "{path}" 與 "{name}" 這兩種寫法。其餘的值會在送出第一個請求之前就失敗
# —— 標題組錯不會自己報錯，只會每一層都找不到頁面，而那個訊息會把人帶去查
# Confluence 上的樹，毛病其實在這一行。
#
# 哪一層的前綴要少帶幾層，看下面的 TITLE_PREFIX_LEVELS。
#
# 只影響「去哪一頁找」。路徑本身、覆蓋規則（誰的路徑是誰的前綴）、訊息裡印的
# 路徑，用的都還是路徑上那些名字 —— 標題怎麼擺是 Confluence 的限制，不是規則
# 的一部分，混在一起的話「規則屬於哪一層」會跟著頁面改名而變。
#
# 階段頁（PHASE_PAGES）和路徑上的頁面住在同一個空間，一樣會撞名，所以它們的
# 標題也得帶上下文；認那幾頁的時候是**認結尾**（develop / Pre-process 認得）——
# 它們不在路徑上，沒有層數可以算。
TITLE_FORMAT = "path"

# "path" 的例外：這幾層的前綴**只帶指定的那幾層**，不帶整條路徑。
# "name" 不看這一個。
#
# 鍵是層號（1 起算），值是那一層的標題前綴要帶哪幾層 —— 一律照層號由小到大排，
# 和頁面上看到的順序一樣。沒列到的層帶整條路徑。
#
#   {}            每一層都帶整條路徑
#                   validation / develop / E27T / PPS2_E27T_RDT（41 字）
#   {4: (2, 3)}   第四層不帶產品，版本和 device 都留著（預設）
#                   validation
#                   validation / develop
#                   validation / develop / E27T
#                   develop / E27T / PPS2_E27T_RDT（30 字）
#   {4: (2,)}     第四層只帶版本 —— 連 device 也不帶
#                   develop / PPS2_E27T_RDT（23 字）
#   {4: (1, 2)}   第四層不帶 device，產品和版本都留著
#                   validation / develop / PPS2_E27T_RDT（34 字）
#
# **列進來的那幾層，唯一性是靠假設的，不是靠構造。** 前綴少掉一層就等於宣告
# 「少掉的那個維度不會讓標題撞名」：
#
#   {4: (2, 3)}   押「同一個版本＋同一個 device 底下的 Pattern Name，跨產品不
#                 重複」。device 名字通常綁著產品（E27T／E27B），所以這一條很穩
#   {4: (2,)}     再押一次「Pattern Name 跨 device 不重複」 —— 同一個產品底下
#                 兩個 device 各有一頁 P1 就撞了
#   {4: (1, 2)}   押「同一個產品＋版本底下，Pattern Name 跨 device 不重複」
#
# 通用名字（common、P1、PPS2_RDT）最容易撞。**別的樹形要自己重算一次。**
#
# 假設破掉的時候：撞名是 Confluence 在**建頁那一刻**擋下來的，建頁的人一定看得
# 到，所以不會先變成錯答案。但他改名之後腳本就找不到預期的標題，而第三、四層
# 找不到是「記一筆 problems、回傳 1、照跑（只用前幾層的規則）」—— 和「這個測項
# 還沒寫專屬規則」長得一樣，不響。第一、二層找不到才是硬失敗。
#
# 第一層放進來沒有作用（它沒有前綴可帶），第二層列 (1,) 也等於整條路徑。
TITLE_PREFIX_LEVELS = {4: (2, 3)}

# 前綴和這一層的名字之間用什麼串。頁面標題怎麼寫這裡就要怎麼填，空白也算
# —— 訊息裡印路徑用的也是 " / "，所以標題和路徑在 log 上會長得很像，認的時候
# 看前面那個欄位名（「路徑」還是「底下沒有」）。
TITLE_JOIN = " / "

# --- Confluence ----------------------------------------------------------

# Confluence Server 的根網址。
#
# ⚠️ 不要帶 /display/… 也不要帶 /rest/api，兩種都會變成 404。
#
# **但 context path 要帶。** API 的位址是「這個值 + /rest/api」：
#
#     https://wiki.example.com            → https://wiki.example.com/rest/api
#     https://wiki.example.com/confluence → https://wiki.example.com/confluence/rest/api
#
# 站台掛在子路徑下（內部部署很常見）卻沒帶那一段、或反過來多帶了，拿到的都是
# 404 —— 而 404 的訊息看起來像「頁面不存在」，於是人往路徑的方向查。
# 不確定的話：瀏覽器打開任何一頁，網址裡 /display 或 /pages 之前的那一段就是。
CONFLUENCE_URL = "https://wiki.example.com"

# Confluence 的 personal access token。**填在設定檔裡，不要填在這裡** ——
# 這個檔案會進版控。
#
# ⚠️ 和 Jira 的是**兩組不同的權杖**，不能互用，用錯的症狀一樣是 404。
#
# 這支對 Confluence 只讀不寫（find_page／get_page_info／get_page_body／
# get_child_pages／get_descendant_pages，沒碰 create_page 和 update_page），
# 所以**唯讀的權杖就夠**，最好是服務帳號而不是你個人的 —— 個人 PAT 在整個
# Confluence／Jira 上就等於「你」。
CONFLUENCE_TOKEN = "PUT_YOUR_CONFLUENCE_PAT_HERE"

# 路徑的第一層（v1.0、v2.0…）掛在哪裡，兩種填一種：
#   ROOT_PAGE   這些版本頁的**共同父頁面**，數字 id 或網址。有填就從它的子頁
#               裡找第一層，最精準
#   SPACE_KEY   沒有共同父頁時填空間 key，第一層用「空間 + 標題」直接查
# 兩個都填以 ROOT_PAGE 為準；兩個都沒填就只能用 --page／--file 跑單頁。
ROOT_PAGE = ""

SPACE_KEY = "ENG"

# 測項說明裡的超連結寫成什麼樣子。
#
# 04_note.txt 是貼進 Jira 的 comment 的，而 Jira 的連結寫法是 [顯示文字|網址]，
# 所以在這裡就換成那個形狀 —— JSON 裡存的已經是最終要貼出去的字。
#
# 為什麼不留到 make_note 再換：網址**只有解析 storage 的這一刻存在**。
# 要把它帶到後面，note 就得從一個字串改成「文字 + 連結清單」，而那會一路動到
# JSON 的形狀、make_report 的讀取、報告與終端機摘要四個地方。
#
# 設成 "" 就不換，只留顯示文字（網址丟掉）。
NOTE_LINK_FORMAT = "[{text}|{url}]"

# --- AI ------------------------------------------------------------------

# AI 的連線字串，格式 provider:端點:shareCode。**整串填在這裡** —— shareCode
# 不另外設一個名字。
#
# **填在設定檔裡，不要填在這裡** —— 這個檔案會進版控。
AI_CONNECTION = "openai:https://ai.example.com/api/external/v1/chat:PUT_YOUR_SHARE_CODE_HERE"

# AI 的 API key。**填在設定檔裡，不要填在這裡** —— 這個檔案會進版控。
AI_API_KEY = "PUT_YOUR_API_KEY_HERE"

# AI 那一通打不通（逾時、連不上、回來的形狀重問完還是不對）時，要不要照樣產出
# 報告。
#
#   True （預設）  照樣產出，判定那一筆寫 AI_FAILED_CASE，**回傳 0** —— 所以
#                  流程會往下跑完，04_note.txt 照樣寫得出來
#   False          回傳 1，什麼都不產出
#
# 為什麼預設照樣產出：log 裡有一整串**不用問 AI 就知道**的事 —— 整次過不過、跑
# 了多久、失敗在哪一段、device 那 7 格、pattern 是誰的哪一版。AI 只負責擷取額外
# 資訊與判案例這兩件事。那一通掛了就把前面那些一起丟掉並不划算，而使用者要的常
# 常正是那些。
#
# 代價講明白：**回 0 之後，從回傳值上看不出 AI 掛過**。看得出來的地方有三個 ——
# 04_note.txt 上那一筆判定、stderr 上那行 ERROR、以及報告 JSON 裡的 case_id。靠回
# 傳值判成敗的流程要留意這一點，不能接受就設成 False。
AI_FAIL_REPORT = True

# 判 main 的時候，prompt 裡放 log 的哪幾段。
#
#   ("main",)                    只有 main。預設 —— log 一大，整份送進去
#                                prompt 就跟著大，而判定本來就只看 main
#   ("front_info", "main")       再加前面那段欄位。額外資訊的規則指到
#                                DeviceName、ModelNumber、SHA 這種欄位時要它
#                                —— 那些行在 front_info，不在 main
#   ("front_info", "pre", "main", "post", "back_info")
#                                整份
#
# 名字打錯不會悄悄少送：不是 pps_log_utils.SECTION_ORDER 裡的名字就直接失敗。
# 判 pre／post 時不看這個設定 —— 那兩段一向只送自己那一段。
MAIN_SECTIONS = ("main",)

# 送進 prompt 的每一行 log，行首那一段前綴要帶多少。
#
# 帶 timestamp 的那幾段（pre／main／post），一行長這樣：
#
#   [2026/11/19 19:37:18:161411(0000:00:00:000001)] [  MSG    ] LOG MESSAGE
#    └──────── time 26 字 ──────┘ └ elapsed 17 字 ┘  └ level 11 字┘
#
# 前綴固定佔 60 個半形字元，而 message 本體常常才 30 到 60 字 —— 也就是說
# **log 那一段有一半以上是前綴**。prompt 太大時 AI 那一通會回不完整（回來的
# JSON 被截斷，形狀檢查擋下、重問到用完還是失敗），而前綴是最便宜的那一刀：
# 判案例看的是訊息內容與嚴重度，不是哪一年哪一月。
#
#   "full"    原樣送，什麼都不剝
#   "level"   剝掉 time 與 elapsed，留下 level（預設）
#             → `[  MSG    ] LOG MESSAGE`，一行省 48 字
#   "none"    連 level 也剝掉，只剩 message
#             → `LOG MESSAGE`，一行省 60 字
#
# 預設留 level 而不是全剝：`[  ERR    ]` 與 `[  MSG    ]` 的差別是判案例最直接
# 的依據之一，省那 12 個字不值得把它丟掉。要再小一點才換 "none"。
#
# **不帶 timestamp 的行（front_info／back_info，還有段落之間那些行）原樣保留**
# —— 它們沒有前綴可以剝，而 parse_entry() 認不出來的行一律不動。剝不剝都不會
# 動到行數，所以行號座標系不變，evidence 那幾關照常運作。
#
# 報告上的 evidence **不受影響**：AI 回的是剝好的那一行，程式會照原文對回去，
# 寫進 03_report.json 的仍然是含 timestamp 的完整原文（見 restore_evidence）。
PROMPT_LINE_PREFIX = "level"

# PROMPT_LINE_PREFIX 認得的值。順序就是「剝得由少到多」。
LINE_PREFIX_MODES = ("full", "level", "none")

# --- 那個系統上（host 模式） ---------------------------------------------

# 四個產物（01_log.json、02_rules.json、03_report.json、04_note.txt）寫到哪。
# 空字串＝每一次跑都開一個臨時資料夾。
#
# 名字和 run_all 的 OUT_DIR 刻意不同：單一檔最上面那個設定區一個名字只能
# 搬到一支去。刻意不用 run_all 的預設（腳本自己旁邊）：那個系統上的腳本資料夾可能是唯讀
# 的，而且同一支可能同時跑好幾個單號 —— 共用一個資料夾的話，每一步都會先刪掉
# 舊檔再寫，兩個單號互相蓋掉對方的 02_rules.json，而且沒有人會喊。
HOST_OUT_DIR = ""

# 要不要打開 DEBUG（等於命令列的 -v）。**這一個只管送給那個系統的那一路** ——
# 寫進 run.log 的那一路由 HOST_FILE_VERBOSE 決定，兩者分開。
#
# 分開是刻意的：那個系統只有一種等級，DEBUG 全送會把它的畫面淹掉，所以這一個
# 實務上永遠是 False；但 debug 要的細節（prompt 全文、AI 的原始回覆）正是
# DEBUG 等級的東西。分開之後畫面乾淨、檔案齊全。
HOST_VERBOSE = False

# 失敗的時候要不要 emit 一段錯誤文字到票上。
#
#   "ai"     （預設）只有 AI 那一類的失敗才 emit —— AI 沒回應、逾時、prompt 太長
#            （413）、限流、端點或金鑰不對。其餘一律不 emit，只回非 0
#   "always" 任何失敗都 emit
#   "never"  一律不 emit
#
# 為什麼預設是 "ai"：收不到規則頁、路徑走不到、404 這一類，**原因全都在 run.log
# 裡**（請求那一行、那一層有哪些頁面、404 的四種成因都印了），把它貼到票上只是
# 讓看票的人讀一段他幫不上忙的訊息。AI 那一類不一樣 —— 它是「這次分析沒做成」，
# 而等著看分析的人就在票上。
#
# 也收 true／false：true 等於 "always"、false 等於 "never"。
HOST_EMIT_ON_FAIL = "ai"

# run.log、runs.jsonl 和四個產物放哪。
#   ""（預設）  跟著 HOST_OUT_DIR 走；HOST_OUT_DIR 也空的話用臨時資料夾
#   路徑        就放這裡，底下再分日期與那一次
#
# 填一個固定路徑是建議做法 —— 臨時資料夾會被系統清掉，而「出事之後才想去看」
# 的時候它多半已經不在了。
HOST_LOG_DIR = ""

# run.log 要不要連 DEBUG 一起寫。
#   True（預設）  全寫 —— prompt 全文、AI 的原始回覆都在 DEBUG 等級，而那兩樣
#                 正是出事時唯一看得出成因的東西
#   False         只寫 INFO 以上，和送給那個系統的那一路一樣
HOST_FILE_VERBOSE = True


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

_CONFIG_NAME = "add_analysis_note.conf"

# 值兩端成對的引號要去掉。
_QUOTES = ("'", '"')


def _as_bool(value):
    """設定檔裡的 true／false。

    **不能直接拿字串當真假值** —— 非空字串一律是真，所以 `HOST_VERBOSE = False`
    會變成「開著」，而且不會有任何一行警告。
    """
    low = value.strip().lower()
    if low in ("1", "true", "yes", "on"):
        return True
    if low in ("0", "false", "no", "off"):
        return False
    raise ValueError("要 true 或 false（也收 yes／no、on／off、1／0）")


def _as_int(value):
    """設定檔裡的整數。轉不過去就讓 ValueError 冒出去，由呼叫端喊。"""
    return int(value.strip())


def _as_emit_policy(value):
    """HOST_EMIT_ON_FAIL：ai／always／never，也收 true／false。"""
    low = value.strip().lower()
    if low in ("ai", "always", "never"):
        return low
    if low in ("1", "true", "yes", "on"):
        return "always"
    if low in ("0", "false", "no", "off"):
        return "never"
    raise ValueError("要 ai、always 或 never（也收 true／false）")


def _as_tuple(value):
    """逗號隔開的幾個字串，例如 MAIN_SECTIONS = front_info, main。"""
    parts = tuple(piece.strip() for piece in value.split(",") if piece.strip())
    if not parts:
        raise ValueError("至少要給一個值")
    return parts


def _as_line_prefix(value):
    """PROMPT_LINE_PREFIX 的三個值之一。

    在讀設定檔的時候就擋下來，不等到組 prompt 那一刻：打錯字的症狀是「前綴沒
    被剝掉、prompt 還是一樣大」，而那看起來像這個設定沒有用，不像填錯。
    """
    low = value.strip().lower()
    if low in LINE_PREFIX_MODES:
        return low
    raise ValueError("要 %s 其中一個"
                     % "、".join(LINE_PREFIX_MODES))


# 設定檔可以蓋掉的名字 → 怎麼把那一行的字串變成該有的型別。
# None＝本來就是字串，原樣用。
#
# 設定區裡的 TITLE_PREFIX_LEVELS 不在這張表裡：它的值是 {4: (2, 3)} 這種巢狀
# 結構，一行一個「名字 = 值」表達不了，硬塞只會變成另一套要學的小語法。它也是
# 整組設定裡最少動的一個 —— 要改就改設定區。
_CONFIG_KEYS = {
    # --- Confluence：去哪裡找那幾頁 ---
    "CONFLUENCE_URL": None,
    "CONFLUENCE_TOKEN": None,
    "ROOT_PAGE": None,
    "SPACE_KEY": None,
    # --- 頁面階層 ---
    "PATH_LEVEL_1": None,
    "PATH_LEVEL_2_WHEN_MISSING": None,
    "TITLE_FORMAT": None,
    "TITLE_JOIN": None,
    "REQUIRED_DEPTH": _as_int,
    "NOTE_LINK_FORMAT": None,
    # --- AI ---
    "AI_CONNECTION": None,
    "AI_API_KEY": None,
    "AI_FAIL_REPORT": _as_bool,
    "MAIN_SECTIONS": _as_tuple,
    "PROMPT_LINE_PREFIX": _as_line_prefix,
    # --- 那個系統上 ---
    "HOST_OUT_DIR": None,
    "HOST_VERBOSE": _as_bool,
    "HOST_EMIT_ON_FAIL": _as_emit_policy,
    "HOST_LOG_DIR": None,
    "HOST_FILE_VERBOSE": _as_bool,
}

_config = None          # None＝還沒讀；dict＝讀過了（檔案不在就是空的）


def _config_file():
    return CONFIG_PATH or os.path.join(_HERE, _CONFIG_NAME)


def _read_config():
    """讀外部設定檔，回 {名字: 值}。檔案不在就回空的 —— 那不是錯誤。

    只切第一個 `=`，所以值裡面有 `=`、`:`、空白都沒關係（網址和 token 都會有）。
    """
    global _config
    if _config is not None:
        return _config

    _config = {}
    path = _config_file()
    if not os.path.isfile(path):
        return _config

    # 設定檔的意義就是「只有這個帳號讀得到」。放寬了就等於白搬一趟，喊一聲。
    try:
        if os.stat(path).st_mode & 0o077:
            print("⚠️ %s 同群組／其他人也讀得到（chmod 600 它）" % path,
                  file=sys.stderr)
    except OSError:
        pass

    try:
        with open(path, "r", encoding="utf-8") as handle:
            lines = handle.readlines()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        # 檔案在、卻讀不到：**不靜靜退回**去用設定區的值。那會拿著
        # PUT_YOUR_... 去打 API，症狀是一個看不懂的 401。
        print("⚠️ 設定檔讀不到：%s（%s）—— 這一次用設定區的值"
              % (path, getattr(exc, "strerror", exc)), file=sys.stderr)
        return _config

    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            print("⚠️ %s 第 %d 行看不懂（要 `名字 = 值`）：%s"
                  % (path, number, line), file=sys.stderr)
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in _QUOTES:
            value = value[1:-1]
        if key not in _CONFIG_KEYS:
            print("⚠️ %s 第 %d 行的 %s 不是認得的設定名，略過"
                  % (path, number, key), file=sys.stderr)
            continue
        if value == "":
            # 空值＝沒設定，和 script_utils.system_utils.get_env_var 同一條規矩。
            continue
        convert = _CONFIG_KEYS[key]
        if convert is not None:
            try:
                value = convert(value)
            except ValueError as exc:
                # 轉不過去就**不收這一行**，退回設定區的值。塞一個字串進去的話
                # 症狀會離現場很遠（"2" > 1 是 TypeError、非空字串一律為真）。
                print("⚠️ %s 第 %d 行的 %s 值看不懂（%s）：%s —— 這一個用設定區的值"
                      % (path, number, key, exc, line), file=sys.stderr)
                continue
        _config[key] = value

    return _config


def _apply_config():
    """把設定檔的值蓋到設定區上面。型別已經在 _read_config 轉好了。"""
    globals().update(_read_config())


# 範本值 —— 還留著這些就是「還沒填」，不是一個設定。
#
# 為什麼要特別擋：填著範本值去打 API，Confluence 回的是 **404**，而 404 的訊息
# 看起來像「頁面不存在」，於是人往路徑的方向查。實際上根本還沒連上。
_PLACEHOLDERS = {
    "CONFLUENCE_URL": "https://wiki.example.com",
    "CONFLUENCE_TOKEN": "PUT_YOUR_CONFLUENCE_PAT_HERE",
    "SPACE_KEY": "ENG",
    "AI_API_KEY": "PUT_YOUR_API_KEY_HERE",
}

# AI_CONNECTION 整串比對沒有用（端點本來就該換），看 shareCode 那一段就好。
_PLACEHOLDER_IN = {
    "AI_CONNECTION": "PUT_YOUR_SHARE_CODE_HERE",
}


def _still_placeholder(names):
    """那幾個設定裡還留著範本值的，回成一串 (名字, 現在的值)。"""
    found = []
    for name in names:
        value = globals().get(name)
        if name in _PLACEHOLDERS and value == _PLACEHOLDERS[name]:
            found.append((name, value))
        elif name in _PLACEHOLDER_IN and _PLACEHOLDER_IN[name] in str(value):
            found.append((name, value))
    return found


def _complain_placeholder(names, where):
    """還是範本值就喊清楚並回 True —— 由呼叫端決定要不要就此停住。"""
    found = _still_placeholder(names)
    if not found:
        return False
    logger.error("下面這幾個設定還是範本裡的值，不是你的環境：")
    for name, value in found:
        logger.error("  %s = %r", name, value)
    logger.error("填在 %s，或旁邊的 %s（設定檔優先）。", where, _CONFIG_NAME)
    logger.error("⚠️ 如果你已經在設定區填好了卻還是看到這一行，"
                 "檢查 %s 裡是不是也有同一個名字 —— 設定檔會蓋掉設定區。",
                 _config_file())
    return True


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


def _check_utils():
    """script_utils 找不到的時候講清楚要放哪，而不是丟一個 ImportError。"""
    for where in (_utils_parent(), os.path.join(_REPO_ROOT, "scripts")):
        if os.path.isdir(os.path.join(where, "script_utils")):
            return True
    print("找不到 script_utils。把那個資料夾放到 %s 旁邊，或填最上面的"
          " UTILS_PATH。" % os.path.abspath(__file__), file=sys.stderr)
    return False


_apply_config()
_mount_utils()


# ===========================================================================
# 那個系統上怎麼跑（原 host_entry.py）
# ===========================================================================

# ===========================================================================
# 對接區
# ===========================================================================

# 匯入得到這個名字就算「在那個系統上」。匯入不到就是本機，照命令列走。
HOST_MODULE = "fa_helper"


# 跑完要不要把那個臨時資料夾刪掉。
#   False  留著，並且把路徑 log 出來（預設）—— 出事的時候那四個檔案是唯一
#          的線索，而「成功了才刪」會剛好在最需要它們的時候刪掉
#   True   刪掉
CLEAN_UP = False


# --- 落地的那一份 log ----------------------------------------------------
#
# 那個系統的 fa_helper.log() 把訊息送到哪裡去、留多久，是它的事，而且所有單號
# 的訊息混在一起。所以自己也留一份：一次執行一個資料夾，裡面有那一次的訊息全文
# 和四個產物。
#
# 版面是三層 —— <HOST_LOG_DIR>/<日期>/<時間>-<單號>/
#
#     /var/log/add_analysis_note/20261219/104233-FA-1234/run.log
#                                              /01_log.json
#                                              /02_rules.json
#                                              /03_report.json
#                                              /04_note.txt
#
# 日期自己一層的好處：runs.jsonl 跟著那一天走，而且要清掉舊的 log 時刪一整天
# 只要刪一個資料夾（這支自己不刪，見檔尾）。


# 那一次的訊息全文寫成什麼檔名。空字串＝不寫（只送給那個系統）。
RUN_LOG_NAME = "run.log"


# 一行一次執行的索引檔，寫在日期那一層。空字串＝不寫。
#
# 一行是一個 JSON 物件，所以查「昨天哪幾次失敗」「哪些是 AI 逾時」都是一道
# grep 或 jq。跨天就 cat 起來：
#
#     cat /var/log/add_analysis_note/*/runs.jsonl | grep '"code": 1'
RUNS_INDEX_NAME = "runs.jsonl"

# run id 與資料夾名怎麼組。{date}／{time}／{issue} 會被換掉。
#   RUN_ID     訊息前綴用的，要能在那個系統的畫面上一眼認出是哪一次
#   RUN_LEAF   第二層資料夾的名字（第一層固定是 {date}）
RUN_ID_FORMAT = "{date}-{time}-{issue}"
RUN_LEAF_FORMAT = "{time}-{issue}"

# 拿不到單號時，名字裡那一段用什麼字。
RUN_NO_ISSUE = "no-issue"

# 同名資料夾最多往後找幾個（-2、-3…）。同一個單號在同一秒跑兩次才會用到。
DIR_COLLISION_LIMIT = 50

# 每一行訊息前面要不要帶 run id。
#
# 帶著它，那個系統的畫面上混了幾十個單號也撈得出同一次執行 —— 而且那個字串就是
# 磁碟上資料夾的名字，看到訊息就知道去哪裡找檔案。那是兩邊唯一的橋。
LOG_RUN_ID = True

# 每一行 log 的前綴。那個系統只有一種等級，不帶等級名的話 DEBUG 和 ERROR
# 在它的畫面上長得一模一樣。
LEVEL_MARKS = {
    "debug": "[DEBUG] ",
    "info": "[INFO ] ",
    "warn": "[WARN ] ",
    "error": "[ERROR] ",
}


# 失敗時 emit 的文字。%(code)s＝回傳值，%(errors)s＝這一次的 ERROR 那幾行。
#
# 不是一句固定的「分析失敗」：那個系統上看到結果的人多半看不到 log，而「收不到
# 規則」和「AI 逾時」要做的事完全不一樣。原因直接寫在結果裡，那個人才有東西可
# 以往下查。
FAIL_TEMPLATE = "分析失敗（回傳 %(code)s）\n%(errors)s"

# 一行 ERROR 都沒有留下的時候，%(errors)s 用這句。
FAIL_NO_ERRORS = "沒有留下錯誤訊息，詳情見 log。"

# 最多放幾行 ERROR（取最後幾行 —— 最後一行通常最接近真正的死因）。
FAIL_ERROR_LIMIT = 5

# 要不要把單號 log 出來。它目前**只被 log**，沒有進分析 —— 流程裡還沒有需要
# 單號的地方（貼到哪一張單是那個系統的事）。要用它就從 run() 裡那個變數接。
LOG_ISSUE_KEY = True


# ===========================================================================

_fa = None          # fa_helper 本身。host 模式才有值。
_errors = []        # 這一次跑出現過的 ERROR，失敗時要放進 emit 的文字裡。
_ai_failures = []   # 這一次撞到的 AI 失敗（HOST_EMIT_ON_FAIL = "ai" 看這個）。

_run_id = ""        # 這一次的名字。run() 一開始就定下來。
_run_leaf = ""      # 第二層資料夾的名字。
_run_day = ""       # 第一層資料夾的名字（日期）。
_log_handle = None  # run.log 的檔案物件。開得成才有值。
_log_pending = []   # run.log 還沒開之前的訊息，開好之後補寫進去。


def _safe_name(text, fallback):
    """把一段字變成能當檔名的樣子。

    單號是那個系統給的，形狀不保證 —— 真的出現 "/" 或空白的話，不處理就會
    寫到別的資料夾去，或是開檔直接失敗。
    """
    cleaned = re.sub(r"[^0-9A-Za-z._-]+", "_", (text or "").strip())
    cleaned = cleaned.strip("_.")
    return cleaned or fallback


def _write_log(line):
    """寫一行進 run.log。還沒開檔就先收著。

    log 不能把流程弄死：磁碟滿了、資料夾被收回去，都只是少一份線索，不該讓
    這一次分析失敗。所以這裡任何例外都吞掉。
    """
    if not RUN_LOG_NAME:
        return
    if _log_handle is None:
        # 開檔之前的那幾行（單號、產物路徑）也要留著 —— 出事在開檔之前的話，
        # 那幾行正是唯一的線索。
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


def start():
    """匯入得到 fa_helper 就是 host 模式；順手把 logger 換掉。回 True／False。

    換 logger 一定要在那四支被 exec **之前**：它們寫的是
    `from script_utils import logger`，import 當下就把那個名字綁住了，之後再
    換 sys.modules 也追不回來。所以容器的 main() 第一件事就是叫這一支。
    """
    global _fa

    try:
        _fa = __import__(HOST_MODULE)
    except ImportError:
        return False

    _install_logger()
    return True


def _say(level, msg, args=(), to_host=True):
    """一行訊息送出去，回那一行組好的文字。

    兩個去處，等級不同：
      fa.log()   那個系統的畫面。HOST_VERBOSE 關著時不送 DEBUG（shim 擋在
                 呼叫端），所有單號的訊息混在一起
      run.log    這一次自己的檔案。HOST_FILE_VERBOSE 開著就連 DEBUG 一起寫

    to_host=False 的那幾行只進檔案 —— prompt 全文、AI 的原始回覆那種，送到那
    個系統的畫面上只會把它洗掉，但它們正是出事時要看的東西。

    ERROR 順手記下來：失敗的時候 emit 的是原因，而原因就是這幾行。記在這裡而
    不是記在 shim 的 error() 裡，是因為這一支自己也會喊 ERROR（log 路徑不對、
    資料夾開不出來），那幾行一樣要進 emit。
    """
    text = msg
    if args:
        try:
            text = msg % args
        except (TypeError, ValueError):
            # 格式字串和參數對不上不該讓流程死在 log 這一行上。
            text = "%s %r" % (msg, args)
    if level == "error":
        _errors.append(text)

    mark = LEVEL_MARKS.get(level, "")
    # run id 擺在等級後面：那個系統的畫面上，等級還是第一眼看到的東西。
    tag = "[%s] " % _run_id if (LOG_RUN_ID and _run_id) else ""
    line = "%s%s%s" % (mark, tag, text)

    if to_host:
        _fa.log(line)
    if level != "debug" or HOST_FILE_VERBOSE:
        _write_log(line)
    return text


def to_file(msg, *args):
    """只寫進 run.log，不送那個系統 —— 給整段的東西用（prompt、AI 回覆）。

    那個系統的畫面一次只看得到幾十行，塞一份幾千字元的 prompt 進去等於把別的
    訊息全部洗掉。檔案沒有這個問題。
    """
    _say("debug", msg, args, to_host=False)


def note_ai_failure(code, message):
    """第 3 步撞到 AI 的失敗時叫這一支。

    不靠「掃 _errors 裡的中文字串」判斷 —— 訊息改一個字那種判斷就失效，而失效的
    方向是「該 emit 的沒 emit」，不會有人發現。
    """
    _ai_failures.append("%s：%s" % (code, message))


def _should_emit_on_fail():
    """這一次的失敗要不要 emit。見設定區的 HOST_EMIT_ON_FAIL。"""
    policy = HOST_EMIT_ON_FAIL
    if policy is True:              # 舊設定區直接填 True／False 也認
        policy = "always"
    elif policy is False:
        policy = "never"
    if policy == "always":
        return True
    if policy == "never":
        return False
    return bool(_ai_failures)       # "ai"


def _fail_text(code):
    """失敗時要 emit 的那一段。"""
    errors = _errors[-FAIL_ERROR_LIMIT:] if FAIL_ERROR_LIMIT else _errors
    return FAIL_TEMPLATE % {
        "code": code,
        "errors": "\n".join(errors) if errors else FAIL_NO_ERRORS,
    }


def _install_logger():
    """用一個同名模組頂掉 script_utils.logger。

    不是去改那四支的 import：script_utils 底下的 confluence_utils 與 ai_utils
    也會自己 log，從 sys.modules 換掉是唯一一個「每一個地方都生效」的做法。

    兩個地方都要設：sys.modules 的鍵，以及套件物件上的屬性。
    `from 套件 import 名字` 先看屬性、拿不到才去 import 子模組，只設一邊會
    變成 ImportError。
    """
    verbose = [bool(HOST_VERBOSE)]

    def debug(msg, *args):
        # **一定要走 _say**，就算不送那個系統也一樣 —— run.log 要的正是這一
        # 類訊息（prompt 全文、AI 的原始回覆）。送不送那個系統由 to_host 決
        # 定：它只有一種等級，DEBUG 全送的話畫面會被淹掉。
        _say("debug", msg, args, to_host=verbose[0])

    def info(msg, *args):
        _say("info", msg, args)

    def warn(msg, *args):
        _say("warn", msg, args)

    def error(msg, *args):
        _say("error", msg, args)

    def set_verbose(on):
        verbose[0] = bool(on)

    def is_verbose():
        return verbose[0]

    shim = types.ModuleType("script_utils.logger")
    shim.__all__ = ["debug", "info", "warn", "error", "set_verbose",
                    "is_verbose"]
    shim.debug = debug
    shim.info = info
    shim.warn = warn
    shim.error = error
    shim.set_verbose = set_verbose
    shim.is_verbose = is_verbose

    import script_utils

    sys.modules["script_utils.logger"] = shim
    script_utils.logger = shim


class _ToLog(object):
    """頂掉 sys.stdout：那個系統的結果通道是 emit()，不是 stdout。

    不直接丟掉：make_note 會把那段文字 print 出來（分開跑的時候
    stdout 就是結果通道），丟掉的話出事時連它組出什麼都看不到。
    """

    def __init__(self):
        self._buf = ""

    def write(self, text):
        self._buf += text
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip():
                _say("info", "%s", (line,))
        return len(text)

    def flush(self):
        if self._buf.strip():
            _say("info", "%s", (self._buf,))
        self._buf = ""

    def isatty(self):
        return False


def _base_dir():
    """三層版面最上面那一層。沒設定就回空字串（改走臨時資料夾）。"""
    return HOST_LOG_DIR or HOST_OUT_DIR or ""


def _day_dir():
    """<base>/<日期>。base 沒設定時回空字串。"""
    base = _base_dir()
    return os.path.join(base, _run_day) if base else ""


def _out_dir(leaf):
    """替這一次佔一個資料夾。回 (資料夾, 是不是臨時的, 實際用的 leaf)。

    三層：<base>/<日期>/<時間>-<單號>。base 沒設定就退回臨時資料夾。

    **同名要讓路**：同一個單號在同一秒跑兩次，名字會一模一樣 —— 共用一個資料夾
    的話，第二次會先把第一次的產物刪掉再寫（run_all 每一步都先清），而且兩份
    run.log 交錯在同一個檔案裡。兩次都還在、但兩次都讀不懂。所以撞名就往後找
    -2、-3，並且把新名字回傳 —— run id 跟著它走，log 和資料夾才對得起來。

    用 os.makedirs 建而不是先 isdir 再建：兩個行程同時搶同一個名字時，先建到
    的那個贏，另一個收到 FileExistsError 就繼續往後找。先問再建會兩個都以為
    自己贏了。
    """
    base = _base_dir()

    if not base:
        try:
            return tempfile.mkdtemp(prefix="add_analysis_note-%s-" % leaf), True, leaf
        except OSError as exc:
            _say("error", "開不出臨時資料夾：%s",
                 (getattr(exc, "strerror", exc),))
            return None, False, leaf

    day_dir = os.path.join(base, _run_day)
    for attempt in range(1, DIR_COLLISION_LIMIT + 1):
        name = leaf if attempt == 1 else "%s-%d" % (leaf, attempt)
        folder = os.path.join(day_dir, name)
        try:
            os.makedirs(folder)
            return folder, False, name
        except OSError as exc:
            if not os.path.isdir(folder):
                # 真的建不出來（權限、磁碟、路徑太長），不是撞名。
                _say("error", "產物資料夾建不出來：%s（%s）",
                     (folder, getattr(exc, "strerror", exc)))
                return None, False, leaf
            # 撞名，換下一個。

    _say("error", "%s 底下 %s 已經有 %d 個同名的了，放棄",
         (day_dir, leaf, DIR_COLLISION_LIMIT))
    return None, False, leaf


def _write_runs_index(record):
    """往日期那一層的 runs.jsonl 附加一行。

    一行一個 JSON 物件（JSON Lines）而不是一個大陣列：附加一行不必讀回整個
    檔案，兩次執行同時結束也不會把對方的內容切掉。
    """
    if not RUNS_INDEX_NAME:
        return
    folder = _day_dir()
    if not folder:
        return
    try:
        if not os.path.isdir(folder):
            os.makedirs(folder)
        with open(os.path.join(folder, RUNS_INDEX_NAME), "a",
                  encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except (IOError, OSError) as exc:
        _say("warn", "寫不進 %s（%s）",
             (RUNS_INDEX_NAME, getattr(exc, "strerror", exc)))


def _read(path):
    """讀一個 UTF-8 檔，讀不到回空字串。"""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        _say("error", "讀不到 %s（%s）", (path, getattr(exc, "strerror", exc)))
        return ""


def run(run_all):
    """host 模式的一次完整執行。回傳值就是行程的回傳值。"""
    global _run_id, _run_leaf, _run_day

    del _errors[:]              # 一個行程跑一次，但測試會連跑好幾輪。
    del _ai_failures[:]
    _log_pending[:] = []
    _close_run_log()

    payload = _fa.payload()
    issue_key = _fa.issue_key(payload)
    log_path = _fa.log_file()

    # 這一次的名字。**要在第一行訊息之前定下來** —— 不然開頭那幾行沒有 id，
    # 而開頭正是「單號是什麼、log 在哪」這些最該認得出來的訊息。
    #
    # 資料夾也在這裡就佔好，理由同上：撞名時實際用的是 -2，run id 要跟著改，
    # 所以得在任何一行訊息出去之前就知道最後用的是哪一個名字。
    started = datetime.datetime.now()
    issue_name = _safe_name(issue_key, RUN_NO_ISSUE)
    _run_day = started.strftime("%Y%m%d")
    fields = {"date": _run_day,
              "time": started.strftime("%H%M%S"),
              "issue": issue_name}
    _run_leaf = RUN_LEAF_FORMAT.format(**fields)
    _run_id = RUN_ID_FORMAT.format(**fields)

    out_dir, temporary, leaf = _out_dir(_run_leaf)
    if out_dir is None:
        return 1
    if leaf != _run_leaf:
        # 撞名讓了路，名字跟著走 —— log 上那個字串必須就是資料夾的名字。
        # 撞名的名字一定是「原本的名字 + -N」，所以多出來的那一段直接接上去。
        _run_id += leaf[len(_run_leaf):]
        _run_leaf = leaf

    _open_run_log(out_dir)

    if LOG_ISSUE_KEY:
        _say("info", "單號     : %s", (issue_key,))
    _say("info", "產物     : %s", (out_dir,))

    if not log_path or not os.path.isfile(log_path):
        _say("error", "fa_helper.log_file() 給的不是一個檔案：%r", (log_path,))
        # 索引照寫 —— 「這一次失敗了」正是之後要查的事，少一行等於這一次在
        # 索引上不存在。
        _write_runs_index(_run_record(started, issue_key, log_path or "",
                                      out_dir, 1,
                                      getattr(run_all, "REPORT_NAME",
                                              "03_report.json")))
        _close_run_log()
        return 1

    argv = [log_path, "--out-dir", out_dir]
    if HOST_VERBOSE:
        argv.append("-v")

    # 那四支都是 argparse + `return 整數`，所以把 argv 擺好再叫進入點和跑
    # 一次命令列等價。
    old_argv, old_stdout = sys.argv, sys.stdout
    sys.argv = ["add_analysis_note.py"] + argv
    sys.stdout = _ToLog()
    try:
        code = run_all.main_all()
    except SystemExit as exc:
        # 那幾支有些致命錯誤是 raise SystemExit("訊息")。跑命令列時那會印訊息
        # 並回 1，這裡要把同一件事做出來。
        code = exc.code
        if isinstance(code, str):
            _say("error", "%s", (code,))
            code = 1
        elif code is None:
            code = 0
    finally:
        # emit 之前一定要換回來：那個系統的 emit() 可能自己就是往 stdout 寫，
        # 頂著 _ToLog 的話結果會被當成 log 送掉。
        sys.stdout.flush()
        sys.stdout = old_stdout
        sys.argv = old_argv

    try:
        code = int(code)
    except (TypeError, ValueError):
        code = 1

    note_name = getattr(run_all, "NOTE_NAME", "04_note.txt")
    note = _read(os.path.join(out_dir, note_name)) if code == 0 else ""

    if code == 0 and note:
        _fa.emit(note)
    else:
        if code == 0:
            # 四步都回 0 卻沒有東西可以 emit —— run_all 自己會擋這種情況
            # （_produced），走到這裡表示檔案在那之後不見了。
            _say("error", "四步都過了，但 %s 是空的或讀不到 —— 沒有東西可以 "
                          "emit，所以回非 0。", (note_name,))
            code = 1
        if _should_emit_on_fail():
            _fa.emit(_fail_text(code))
        else:
            _say("info", "這一次不 emit（HOST_EMIT_ON_FAIL = %r）—— 原因看 %s。",
                 (HOST_EMIT_ON_FAIL, os.path.join(out_dir, RUN_LOG_NAME)
                  if RUN_LOG_NAME else out_dir))

    _write_runs_index(_run_record(
        started, issue_key, log_path, out_dir, code,
        getattr(run_all, "REPORT_NAME", "03_report.json")))

    if temporary and CLEAN_UP:
        _close_run_log()
        shutil.rmtree(out_dir, ignore_errors=True)
    elif temporary:
        _say("info", "那四個檔案留在 %s（CLEAN_UP = False）", (out_dir,))

    _close_run_log()
    return code


def _run_record(started, issue_key, log_path, out_dir, code, report_name):
    """runs.jsonl 那一行。欄位全部來自手上已經有的東西，不另外算。

    報告 JSON 讀不到（分析那一步就失敗了，最常見的情形）時，只有 log 那半邊
    會有值 —— 那一行照樣要寫出來，因為「這一次失敗了」正是要查的事。
    """
    record = {
        "run": _run_id,
        "start": started.strftime("%Y-%m-%dT%H:%M:%S"),
        "secs": round((datetime.datetime.now() - started).total_seconds(), 1),
        "issue": issue_key or "",
        "log": log_path,
        "code": code,
        "dir": out_dir,
    }
    record.update(_report_fields(out_dir, report_name))
    return record


def _report_fields(out_dir, report_name):
    """從 03_report.json 挖幾個好查的欄位。讀不到就回空的 —— 不是錯。"""
    try:
        with open(os.path.join(out_dir, report_name), "r",
                  encoding="utf-8") as handle:
            report = json.load(handle)
    except (IOError, OSError, ValueError):
        return {}

    if not isinstance(report, dict):
        return {}

    out = {}
    section = report.get("section")
    if isinstance(section, dict):
        out["section"] = section.get("name") or ""

    result = report.get("test_result")
    if isinstance(result, dict) and result.get("present"):
        out["test_result"] = result.get("verdict") or ""

    verdict = report.get("verdict")
    if isinstance(verdict, list) and verdict:
        first = verdict[0]
        if isinstance(first, dict):
            out["case_id"] = first.get("case_id") or ""

    extracts = report.get("extracts")
    if isinstance(extracts, list):
        out["extracts"] = len(extracts)

    return out


# ===========================================================================
# 這裡的順序是有講究的
#
# start() 要在任何 script_utils 子模組被 import **之前**叫：那幾支寫的是
# `from script_utils import logger`，import 當下就把那個名字綁住了，之後再換
# sys.modules 也追不回來。host 模式就是靠換掉它，訊息才會同時進那個系統的畫面
# 和這一次自己的 run.log。
# ===========================================================================

_HOST_MODE = start()

from script_utils import logger            # noqa: E402  （換完 logger 才 import）
from script_utils import ai_utils          # noqa: E402
from script_utils import pps_log_utils     # noqa: E402
from script_utils import confluence_table_utils  # noqa: E402

# ===========================================================================
# 第 1 步：讀 log —— 切段與檢視（原 show_log.py）
# ===========================================================================


# 某一段整段沒出現時，最可能的原因。只是提示，不是判斷 —— 真正的原因要看
# 上一段的判定，而那一欄就印在同一張表上。
SKIP_HINTS = {
    "main": "pre 判定 FAIL 時不會跑 pattern，所以沒有 `----> Run Pattern....`",
    "post": "連收尾都沒跑到；通常是工具自己掛掉或被中斷",
}


def _print_summary(doc, path):
    print("%s  %d 行" % (path, doc["source"]["line_count"]))
    print("")
    print("  %-11s %-10s %-14s %7s %7s %6s"
          % ("section", "present", "lines", "行數", "entry", "判定"))
    print("  " + "-" * 62)

    for name in pps_log_utils.SECTION_ORDER:
        section = doc["sections"][name]

        if not section["present"]:
            state = "-"
            lines = "-"
        elif section["lines"] is None:
            # 有這一段，但一行都沒有：結束標記就落在它的第一行，而那一行
            # 屬於下一段（EXCLUSIVE）。
            state = "yes"
            lines = "（空）"
        elif section["complete"]:
            state = "yes"
            lines = "%d - %d" % tuple(section["lines"])
        else:
            # 有這一段，但沒找到它的結束標記 —— 檔案在這裡斷掉。
            state = "yes"
            lines = "%d - %d *" % tuple(section["lines"])

        print("  %-11s %-10s %-14s %7s %7s %6s"
              % (name, state, lines,
                 section["line_count"],
                 section.get("entry_count", "-"),
                 section.get("verdict", "") or "-"))

        # post 底下四個小區域縮排列出來。
        for region_name, region in (section.get("regions") or {}).items():
            if not region["present"]:
                region_lines = "-"
            elif region["lines"] is None:
                region_lines = "（空）"
            else:
                region_lines = "%d - %d%s" % (region["lines"][0],
                                              region["lines"][1],
                                              "" if region["complete"] else " *")
            extra = " ".join("%s=%s" % (key, region[key])
                             for key in ("value", "folder", "file")
                             if key in region)
            # 小區域自己一種格式，不硬塞進上面那張表的欄位 —— 名稱比
            # 區段長，硬塞會被截掉，而截掉的名字看不出是哪一個。
            print("    └ %-22s %-14s %4s 行  %-5s %s"
                  % (region_name,
                     region_lines,
                     region["line_count"],
                     region.get("verdict", "") or "-",
                     extra))

    print("")
    skipped = doc.get("skipped_sections") or []
    if doc["truncated_at"] is None:
        if skipped:
            # 「整段沒跑到」不是壞檔案：pre 判定 FAIL 的時候本來就不會有
            # main。報成中斷的話，使用者會去找一份其實好端端的 log 的毛病。
            print("  log 完整，但這幾段整段沒跑到：%s" % "、".join(skipped))
            for name in skipped:
                hint = SKIP_HINTS.get(name)
                if hint:
                    print("    %s：%s" % (name, hint))
        else:
            print("  五段完整")
    else:
        print("  * log 在 %s 中斷（沒找到它的結束標記）" % doc["truncated_at"])
        print("    → 用 --markers 看檔案裡長得像邊界的行差在哪裡")
        if skipped:
            print("  另外這幾段整段沒跑到：%s" % "、".join(skipped))

    print("  找到 %d 個欄位" % doc["found"])

    gaps = doc.get("gaps") or []
    if gaps:
        print("")
        print("  不屬於任何區段的行：")
        for gap in gaps:
            print("    第 %d - %d 行（%d 行），在 %s 與 %s 之間"
                  % (gap["lines"][0], gap["lines"][1], gap["line_count"],
                     gap["after"] or "檔案開頭", gap["before"]))

    print("")
    _print_test_result(doc["test_result"])


def _print_test_result(result):
    """印出 post 末尾結果區塊裡的判定與執行時間。"""
    print("  測試結果")
    if not result["present"]:
        print("    （找不到結果區塊：post 的最後一行不是分隔線，"
              "或它後面沒有另一條）")
        return

    print("    行號     : %d - %d" % tuple(result["lines"]))
    print("    判定     : %s" % (result["verdict_text"] or "（找不到）"))

    if result["pattern_name_line"]:
        print("    Pattern  : %s" % (result["pattern_name"] or "（拆不出來）"))
        print("    Category : %s" % (result["pattern_category"] or "（拆不出來）"))
        print("    （原文）  : %s" % result["pattern_name_line"])
    else:
        print("    Pattern  : （判定那一行後面沒有下一行）")

    if result["start_time"]:
        print("    開始     : %s" % result["start_time"])
        print("    結束     : %s" % result["end_time"])
    else:
        print("    時間     : （找不到 Time : 開始 -> 結束 這一行）")

    if result["duration"]:
        print("    執行時間 : %s（%g 秒）"
              % (result["duration"], result["duration_seconds"]))
    elif result["start_time"]:
        # 有原文卻算不出來 —— 時間格式和 TIME_FORMAT 對不上。
        print("    執行時間 : （算不出來，時間格式應為 %s）"
              % pps_log_utils.TIME_FORMAT)


def _print_lines(doc, path, context):
    """印出每一段的前後幾行，用來核對邊界切在哪一行。"""
    with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
        lines = handle.read().splitlines()

    for name in pps_log_utils.SECTION_ORDER:
        section = doc["sections"][name]
        print("")
        print("--- %s ---" % name)

        if not section["present"]:
            print("  （不存在）")
            continue

        if section["lines"] is None:
            print("  （空：結束標記就在它的第一行，而那一行屬於下一段）")
            continue

        start, end = section["lines"]
        numbers = list(range(start, end + 1))

        # 中間省略：只看頭尾就夠了，邊界永遠在頭尾。
        if len(numbers) > context * 2:
            shown = numbers[:context] + [None] + numbers[-context:]
        else:
            shown = numbers

        for number in shown:
            if number is None:
                print("      …（省略 %d 行）" % (len(numbers) - context * 2))
            else:
                print("  %5d  %s" % (number, lines[number - 1]))


def _print_markers(doc, path):
    """印出所有「長得像邊界」的行，並指出它與期望的字串差在哪裡。

    某一段切不開時，原因幾乎都是標記字串與寫死的那一個不完全相同 ——
    多一個空白、少一個點、大小寫不同、`=` 不是 72 個。這些差異肉眼看一行
    log 是看不出來的，所以這裡印 repr（看得到空白與不可見字元）並直接比對。
    """
    with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
        lines = handle.read().splitlines()

    expected = {}
    for marker, label in (
            (pps_log_utils.MARKER_START_TEST,     "pre 的第一行"),
            (pps_log_utils.MARKER_RUN_PATTERN,    "main 的第一行"),
            (pps_log_utils.MARKER_EXIT_TEST,      "Exit Test 的第一行"),
            (pps_log_utils.MARKER_CREATE_SERVER,  "Create Server Result 的第一行")):
        if marker == pps_log_utils.MARKER_EXIT_TEST:
            # Exit Test 的開頭同時是 post 的開頭；它的結尾只結束這個小區域，
            # post 要到分隔線才結束。標錯的話會讓人以為 post 切在這裡。
            label = "Exit Test 的第一行（也是 post 的第一行）"
        expected[marker] = label
        for suffix in pps_log_utils.VERDICT_SUFFIXES:
            base = label.split("（")[0].replace("第一行", "最後一行")
            expected[marker + suffix] = "%s（判定 %s）" % (base, suffix.upper())
    expected[pps_log_utils.MARKER_PATTERN_RESULT] = "Pattern Result（這一行就是整段）"
    expected[pps_log_utils.MARKER_COPY_RESULT] = "Copy Result 的第一行"

    print("")
    print("期望的邊界：")
    for text, label in sorted(expected.items(), key=lambda pair: pair[1]):
        print("  %-34s %r" % (label, text))
    print("  %-34s %d 個 '='；**不決定區段邊界**，只有結果區塊是靠它夾出來的"
          % ("分隔線", len(pps_log_utils.SEPARATOR)))

    # 結果區塊實際夾在哪兩行之間（可能找不到）。
    block_open = block_close = None
    result = doc["test_result"]
    if result["present"]:
        block_open = result["lines"][0] - 1
        block_close = result["lines"][1] + 1

    print("")
    print("檔案裡長得像邊界的行：")

    hits = 0
    separators = 0
    for number, line in enumerate(lines, 1):
        entry = pps_log_utils.parse_entry(line)
        message = entry["message"] if entry else line
        stripped = message.strip()

        is_arrow = "---->" in stripped or "--->" in stripped
        is_equals = stripped and set(stripped) == set("=")
        if not (is_arrow or is_equals):
            continue

        hits += 1

        if is_equals:
            if stripped == pps_log_utils.SEPARATOR:
                separators += 1
                # 分隔線要數第幾條，因為 front_info 自己內含兩條。只說
                # 「相符」的話，看不出來它是不是**該**結束某一段的那一條。
                # 分隔線不再決定區段邊界，所以不照序號給角色；只標出
                # 實際夾住結果區塊的那兩條。
                role = ""
                if number == block_open:
                    role += "（結果區塊的開頭）"
                elif number == block_close:
                    role += "（結果區塊的結尾）"
                verdict = "相符：第 %d 條%s" % (separators, role)
            else:
                verdict = ("不符：%d 個 '='，期望 %d 個"
                           % (len(stripped), len(pps_log_utils.SEPARATOR)))
            shown = "%d 個 '='" % len(stripped)
        elif stripped in expected:
            verdict = "相符（%s）" % expected[stripped]
            shown = repr(message)
        elif stripped.startswith(pps_log_utils.MARKER_PATTERN_RESULT):
            verdict = "相符（%s）" % expected[pps_log_utils.MARKER_PATTERN_RESULT]
            shown = repr(message)
        elif stripped.startswith(pps_log_utils.MARKER_COPY_RESULT):
            verdict = "相符（%s）" % expected[pps_log_utils.MARKER_COPY_RESULT]
            shown = repr(message)
        else:
            verdict = "不符：沒有任何一個期望的字串與它一字不差"
            shown = repr(message)

        print("  第 %d 行  %s" % (number, shown))
        print("           → %s" % verdict)
        if entry is None and line.lstrip().startswith("["):
            # 看起來想當 entry（以 [ 開頭）卻沒被認出來：timestamp 的格式與
            # ENTRY_RE 對不上，比對到的是「整行」而不是 message —— 那本身
            # 就是切不開的原因，而且從輸出上看不出來，所以明講。
            #
            # 不以 [ 開頭的行不印這一句：front_info 裡的分隔線本來就沒有
            # timestamp，對它說「沒被認成 entry」是雜訊。
            print("           → 這一行以 [ 開頭卻沒被認成帶 timestamp 的"
                  "格式，所以比對的是整行")
            print("           → 整行：%r" % line)

    if not hits:
        print("  （一行都沒有：這份 log 裡沒有 '---->' 也沒有整行的 '='）")
    elif separators < 4:
        print("")
        print("  只有 %d 條符合的分隔線。分隔線**不再決定區段邊界**（邊界是"
              "階段標記），但 post 之後至少要有一條才找得到結果區塊"
              % separators)
    elif block_open is None:
        print("")
        print("  找不到結果區塊：post 之後沒有 [Test Pass ] / [Test Fail ]，"
              "或它上下沒有分隔線夾住")
    print("")


def main_log():
    parser = argparse.ArgumentParser(
        description="把一份 PPS log 切段並印出來（開發與驗證用）")
    parser.add_argument("log_path", help="要解析的 log 檔案")
    parser.add_argument("--json", action="store_true",
                        help="印出完整的 JSON，而不是摘要")
    parser.add_argument("--text", action="store_true",
                        help="搭配 --json：每一段多帶 text（那一段的原始行）。"
                             "report 子指令的 --log-json 吃的就是這一份")
    parser.add_argument("--lines", action="store_true",
                        help="摘要之後，再印出每一段的前後幾行，核對邊界")
    parser.add_argument("--markers", action="store_true",
                        help="找出長得像邊界的每一行，並指出差在哪裡"
                             "（某一段切不開時跑這個）")
    parser.add_argument("--context", type=int, default=3,
                        help="搭配 --lines：每段頭尾各印幾行（預設 3）")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（一律走 stderr）")
    args = parser.parse_args()
    logger.set_verbose(args.verbose)

    try:
        # include_lines 只在 --json 時有意義 —— 摘要／--lines／--markers 都是
        # 自己回頭讀檔的，不看 doc 裡的 text。帶著跑也沒壞處，只是白佔記憶體。
        doc = pps_log_utils.parse_file(args.log_path,
                                       include_lines=args.text and args.json)
    except pps_log_utils.PpsLogError as exc:
        # 這支是給人用的，所以直接印一行話就結束，不丟 traceback 出來。
        logger.error("錯誤：%s" % exc)
        return 1

    if args.json:
        print(json.dumps(doc, indent=2, ensure_ascii=False))
        return 0

    _print_summary(doc, args.log_path)

    if args.markers:
        _print_markers(doc, args.log_path)

    if args.lines:
        _print_lines(doc, args.log_path, args.context)

    # 中斷不是這支程式的錯誤，所以結束碼仍然是 0 —— 要在 CI 裡判定的話
    # 讀 JSON 的 truncated_at，不要靠結束碼。
    return 0


# ===========================================================================
# 第 2 步：收規則 —— 走 Confluence 頁面階層（原 get_rules.py）
# ===========================================================================

# ===========================================================================
# ⚠️ 設定區：以下都寫死，部署前請改成實際的值
# ===========================================================================


# 命令列沒給路徑時要收的路徑，**寫死在這裡**，一條一個字串。
# 這樣測試時直接 `python add_analysis_note.py rules` 就好，不必每次
# 都把路徑打一遍；要臨時換別的就在命令列給，命令列優先。
#
#   PATHS = []                                  ROOT_PAGE 底下**全部**收（預設）
#   PATHS = ["v1.0, ssd, feat, p1"]             只收 p1
#   PATHS = ["v1.0, ssd, feat"]                 收 p1 與 p2
#   PATHS = ["v1.0"]                            收整個 v1.0
#   PATHS = ["v1.0, ssd", "v2.0, sd"]           兩支一起，順序就是優先順序
#
# 空的清單就是「不挑，從 ROOT_PAGE 一路往下收完」，等於命令列的 --all。
PATHS = [
    "v1.0, ssd, feat, p1",
]

# 每一條路徑**必須**是幾層。填數字就會在送出任何請求之前先檢查，層數不對
# 就直接失敗 —— 路徑是人填的，少打一層的話它會指到上一層、然後把那一層底下
# 全部收進來，而那個結果看起來是「成功，只是多了一些」，最難發現。
# None = 不檢查，幾層都可以。全收模式（空路徑）不受這個限制。
PATH_DEPTH = 4

# 要不要收**路徑上每一頁**，不是只收終點那一頁。
#   True   v1.0、ssd、feat、p1 四頁都收 —— 規則分散在各層時要這個
#   False  只收 p1 那一頁
COLLECT_ALONG_PATH = True

# 同一個「項目名稱」或案例編號出現在兩頁時怎麼辦。
#   "override"  後收到的取代先收到的。路徑由淺到深收，所以**深的覆蓋淺的**：
#               v1.0 的通則被 p1 的專屬規則蓋掉，這才是階層該有的意思。
#               覆蓋不算錯，記在 JSON 的 overrides 裡，不進 problems
#   "keep"      先收到的贏，後來的丟掉並記進 problems（回傳 1）
ON_CONFLICT = "override"


# 有路徑走不到時要不要整個判失敗。
#   True   立刻停、不寫 JSON、回傳 2 —— 收到的規則少一頁就是錯的，
#          那種 JSON 拿去跑分析只會得到「安靜的錯答案」
#   False  記進 problems、跳過那一條、其餘照收（回傳 1）
STRICT_PATHS = True

# --page 的預設值。要讀單一頁面時用 --page（不給值就用這個）。
PAGE = "123456"

# 路徑的分隔符號。"v1.0, ssd, feat, p1" 就是靠它切的。
#
# **兩邊要一起改**：流程驅動那一段的設定區也有同名的一個，它靠它把四層組成字串、
# 這裡再切開。兩邊不一致的症狀是路徑切不開，而錯誤訊息會說「頁面不存在」。
PATH_SEPARATOR = ","


# 從起點往下最多走幾層。起點自己不算，所以 1 = 起點 + 它的直接子頁。
# None = 不限層數（實際上用一個大數字當保險，免得資料有環時無止境地走）。
SUBTREE_LEVELS = None

# SUBTREE_LEVELS 是 None 時實際用的層數。頁面樹深到這個程度已經不正常了。
_DEPTH_LIMIT = 50


def subtree_levels():
    """實際要往下走幾層。None 就用 _DEPTH_LIMIT。"""
    return _DEPTH_LIMIT if SUBTREE_LEVELS is None else SUBTREE_LEVELS

# 一次最多收幾頁，達到就停。一個節點一次請求，這道上限用來避免過長的等待。
MAX_PAGES = 300

# 兩個區段的標題文字。腳本找的是「這段文字之後的第一張表」。
#
# **一個區段只認一個字串**，沒有別名 —— 頁面上就得寫這兩個字。
#
# 不收別名的理由：同一件東西有好幾個合法寫法的話，各頁就會各寫一種，而規則散在
# 階層的好幾層、彼此還會互相覆蓋，到時候「這兩頁的區段是不是同一個」就得靠記憶
# 判斷。少一個寫法比少一次誤判便宜。
#
# 比對前會剝掉項目符號與前後空白，所以 "- 額外資訊" 和 "額外資訊" 都算；用什麼
# 排版（項目符號、標題、單純一行字）也都算。但標題不能帶冒號或其他標點。
SECTION_EXTRACTS = "額外資訊"
SECTION_CASES = "案例清單"

# 第三個區段：這個測項在做什麼，寫給讀報告的人看的一段白話。
#
# 和上面兩個不一樣，它**後面不是表格而是文字** —— 從這行標題之後，一路收到下一個
# 區段標題或第一張表為止。
#
# 只有階層最後一層（p1、p2、p3 這種實際測項的頁面）會寫它；中間層沒寫不算錯，就
# 只是沒有。一條路徑上有好幾頁都寫了的話，**深的那一頁贏**（和規則同一個道理）。
SECTION_NOTE = "測項說明"


# 階段頁：log 框架跑的是 pre-process() / main-process() / post-process()，前後
# 兩個階段各有一份案例清單，寫在**獨立的頁面**上，標題就是下面這兩個。
#
# 這種頁面和規則頁有三個不同：
#
#   * 它**只有「案例清單」**，沒有「額外資訊」也沒有「測項說明」。所以不去找那
#     兩個區段，少了不算錯 —— 照常找的話每一頁都會多記一條「找不到區段標題」，
#     回傳值變成 1，真正的格式錯就混在噪音裡了。反過來，階段頁上真的寫了「額外
#     資訊」才是寫錯地方，那個會記進 problems。
#   * 它的案例**不併進主流程那一份**，各自放在 JSON 的 phase_cases 底下。攪在
#     一起的話，判主流程的失敗時會把前置階段的案例一起考慮，而那種錯答案是看不
#     出異常的。
#   * 它不必在路徑上。路徑照樣指到測項頁（"v1.0, ssd, feat, p1"），階段頁放在
#     路徑上**任何一層的子頁**都找得到 —— 實際的擺法是掛在 ssd 這一層。
#
# 標題比對不分大小寫（"Pre-process" 和 "pre-process" 都算），其餘字元要完全
# 相同，連字號與空白都算。鍵是頁面標題，值是階段代號（會變成 JSON 的鍵）。
#
# 同一條路徑上有好幾份時**深的覆蓋淺的**，和規則同一個規則（依案例編號）。
PHASE_PAGES = {
    "Pre-process": "pre",
    "Post-process": "post",
}

# 表格的欄位名稱。頁面上欄位的**順序可以不一樣**、也可以多出沒用到的欄
# （備註之類），腳本是照標頭的名稱對欄的。
EXTRACT_FIELDS = {
    "id": "編號",
    "item": "項目名稱",
    "how": "怎麼找",
    "what": "要取什麼",
    "multiple": "多筆處理",
    "condition": "輸出條件",
    "output": "輸出",
}

# 額外資訊表「可有可無」的欄：有就收、沒有也不報錯（和案例表的 JIRA 連結同一個
# 機制），所以**舊頁面一頁都不用改**。
#
# 「適用案例」：填案例編號，逗號分隔，**留空＝一律適用**。填了就表示「只有那
# 幾個案例命中時，這一條才要出現在貼用文字裡」。
#
# 為什麼是「要不要印」而不是「要不要抓」：額外資訊與判定案例是同一通 prompt 裡
# 的兩件事，要等同一份回覆回來才知道判成哪個案例 —— 所以過濾一定是事後的。也
# 因為它是輸出的閘門，這一欄才擺在「輸出條件／輸出」旁邊，而不是掛在案例表上。
#
# **這一欄不進 prompt。** 進去的話 AI 會以為自己該判斷要不要抓，然後漏抓。
EXTRACT_OPTIONAL_FIELDS = {
    "only_cases": "適用案例",
}

# 「適用案例」那一格裡，案例編號之間用什麼隔開。
ONLY_CASES_SEPARATORS = ",，、;；"

CASE_FIELDS = {
    "id": "編號",
    "name": "案例名稱",
    "match": "判定條件",
    "root_cause": "根本原因",
    "action": "處理方式",
}

# 案例表「可有可無」的欄：有就收進 JSON，沒有也不報錯。
#
# 和 CASE_FIELDS 的差別只在這一點，而這一點很要緊 —— CASE_FIELDS 少一欄會讓整張
# 表不收（值整排左移，解析出來的東西看起來合法但是錯的）。純紀錄用的欄沒有這個
# 風險：它不參與分析、不進 prompt、不影響任何判斷，所以舊頁面沒加也照跑。
#
# JIRA 連結填網址或單號都行，腳本原樣收下不做格式檢查。格子裡是超連結時收的是
# **網址**而不是顯示文字 —— 在 Confluence 上貼網址常會被自動變成顯示成標題的
# 連結，收顯示文字就只會得到一句話。
CASE_OPTIONAL_FIELDS = {
    "jira": "JIRA 連結",
}

# 預設輸出在「輸出」那一格裡的號碼。
DEFAULT_NUMBER = 0

# 一段的開頭長什麼樣算帶了號碼："1." "2、" "3)" 都算。
_NUMBERED = re.compile(r"^(\d+)\s*[.、)）]\s*(.+)$", re.S)

# JSON 寫到哪個檔。命令列的 -o 優先；兩邊都沒給才印在 stdout。
#
# 相對路徑是**相對於本腳本所在的資料夾**（也就是 n8n/add_analysis_note/），不是執行時的工作
# 指令 —— 這樣從哪個目錄跑都會寫到同一個地方，而且和第 3 步
# 的 RULES_JSON 預設值對得上，兩支不用各自改。命令列給的 -o 則照一般習慣，
# 相對於執行時的工作目錄。
#
# 設成 "" 或 None 就回到印在 stdout（還是可以自己接 > 02_rules.json）。
OUTPUT_JSON = "02_rules.json"

# 自簽憑證的地端服務要設 False，否則 SSL 驗證會先失敗。
VERIFY_SSL = False

# ===========================================================================
# 設定區結束
# ===========================================================================


# 讓 `from script_utils import confluence_utils` 找得到 —— scripts/ 不是安裝
# 進去的套件，要自己把它掛上 sys.path。


# 診斷訊息、警告、進度一律走 script_utils/logger —— 專案裡唯一設定 logging 的
# 地方，全部等級都印在 stderr（openspec/specs/script-envelope「統一的診斷
# 輸出模組」、「輸出通道分離」）。stdout 只留給結果。


# ---------------------------------------------------------------------------
# 一、超連結怎麼印成 Jira 留言看得懂的樣子
# ---------------------------------------------------------------------------

# 顯示文字裡有這些字，Jira 的 [文字|網址] 就會從那裡斷掉。
_LINK_BREAKERS = "|]"


def absolute_url(url):
    """連結的網址 → 貼到別的系統上也點得到的網址。不能用就回 ""。

    04_note.txt 最後是貼在 Jira 上的，和 Confluence 不是同一個站 —— 相對路徑
    貼過去是死的，而死連結在票上和好的長得一模一樣，點下去才知道。
    """
    url = (url or "").strip()
    if not url:
        return ""
    if url.startswith("#"):
        return ""                       # 同一頁裡的錨點，離開這一頁就沒意義
    if urlparse(url).scheme:
        return url                      # http、https、mailto…
    if url.startswith("/"):
        return "%s%s" % (CONFLUENCE_URL.rstrip("/"), url)
    return ""                           # 看不懂的相對路徑，不猜


def page_url(anchor):
    """Confluence 內部頁面連結（<ac:link>）→ 網址。拼不出來就回 ""。

    **連空間 key 都寫明**的時候才拼。沒寫的那種指的是「當頁所在的空間」，而這
    支腳本抓內文只 expand 了 body.storage，根本沒拿到當頁的空間 —— 拿設定區的
    SPACE_KEY 去湊，會在跨空間的頁面上拼出一個看起來正常的死連結。
    拼不出來就只留顯示文字：少一個連結看得出來，連到別頁去看不出來。
    """
    title = anchor.get("title") or ""
    space = anchor.get("space") or ""
    if not title or not space:
        return ""
    return "%s/display/%s/%s" % (CONFLUENCE_URL.rstrip("/"), space,
                                 title.replace(" ", "+"))


def link_text(shown, url):
    """顯示文字 + 網址 → 要寫進測項說明裡的那一段字。"""
    shown = " ".join((shown or "").split())
    url = absolute_url(url)

    if not url:
        return shown                    # 只剩文字（錨點、拼不出來的內部連結）
    if not NOTE_LINK_FORMAT:
        return shown or url             # 設定關掉了
    if not shown or shown == url:
        # 顯示文字就是網址（把網址貼上去、Confluence 自動變成連結的那種）。
        # 寫成 [網址|網址] 只是把同一串字印兩次，而 Jira 本來就會把裸網址變成
        # 可以點的連結。
        return url

    hit = [one for one in _LINK_BREAKERS if one in shown]
    if hit:
        # 照樣寫出去，但要講 —— 悄悄改掉人家寫的字更糟，而 Jira 上看到的會是
        # 一段斷掉的連結，不講的話沒人知道為什麼。
        logger.warn("超連結的顯示文字裡有 %s，Jira 的連結會從那裡斷掉：%s"
                    % ("、".join(hit), shown))

    return NOTE_LINK_FORMAT.replace("{text}", shown).replace("{url}", url)


def _format_link(shown, anchor):
    """交給 confluence_table_utils 的掛鉤：格子外的連結要印成什麼。

    共用模組不准自己讀設定（script-envelope 第 266 條），所以「網址要怎麼從
    <ri:page> 拼出來」（要 CONFLUENCE_URL）和「要印成 Jira 的 [文字|網址]」
    （要 NOTE_LINK_FORMAT）這兩件事留在這裡，由它回呼。
    """
    return link_text(shown or anchor["title"],
                     anchor["url"] or page_url(anchor))


def read_page(storage):
    """解析一次 storage。見 confluence_table_utils.read_page。"""
    return confluence_table_utils.read_page(storage, format_link=_format_link)


def text_after(texts, tables, name):
    """找 name 那一行之後的那段文字。見 confluence_table_utils.text_after。

    停在哪裡由這裡決定 —— 共用模組不知道這個功能的區段叫什麼名字。
    """
    return confluence_table_utils.text_after(
        texts, tables, name, stops=(SECTION_EXTRACTS, SECTION_CASES))


# 其餘幾支一字未改，直接借用。取成本地名字而不是每個呼叫點都加前綴：這一步有
# 幾十個呼叫點，加前綴只是把同一個模組名抄幾十次。
cell_text = confluence_table_utils.cell_text
cell_link = confluence_table_utils.cell_link
table_after = confluence_table_utils.table_after
rows_as_dicts = confluence_table_utils.rows_as_dicts


# ---------------------------------------------------------------------------
# 二、一格裡的 1. 2. 3.
# ---------------------------------------------------------------------------

def split_numbered(cell, where, problems):
    """一格的段落清單 → {號碼: 文字}。

    規則只有一條：**有人寫號就照他寫的，沒人寫號就照順序發。** 一半寫一半沒寫
    是寫錯 —— 那種情況下猜錯的代價是句子配到別的條件上，寧可報錯。

    沒寫號時依順序發 1、2、3……所以 Confluence 的自動編號清單（<ol>）也通，
    它的數字不在文字裡，但順序還在。
    """
    if not cell:
        return {}

    marked = [_NUMBERED.match(text) for text in cell]
    numbered = [one for one in marked if one]

    if not numbered:                            # 一段都沒帶號 → 照順序發
        return dict(enumerate(cell, start=1))

    if len(numbered) != len(cell):
        plain = [text for text, hit in zip(cell, marked) if not hit]
        problems.append(
            "%s這一格有些段落帶號碼、有些沒帶 —— 要嘛每一段都寫 1. 2. 3.，"
            "要嘛每一段都別寫。沒帶號的是：%s"
            % (where, "、".join(repr(one) for one in plain)))
        return {}

    out = {}
    for hit in numbered:
        number = int(hit.group(1))
        text = hit.group(2).strip()
        if number in out:
            problems.append("%s這一格有兩段都是 %d." % (where, number))
            continue
        out[number] = text
    return out


def pair_numbered(cond_cell, out_cell, where, problems):
    """把一列的「輸出條件」與「輸出」配成對。

    回 (預設輸出, [(條件, 輸出), ...])。配對靠號碼，輸出的 0 號是預設輸出。

    「輸出條件」整格空白時不配對：「輸出」整格就是預設輸出，這是沒有條件要
    判斷的規則的寫法。
    """
    if not cond_cell:
        if not out_cell:
            return ("", [])
        # 整格當一句。開頭寫了 "0." 的話把那個號拿掉，不要漏進句子裡。
        text = cell_text(out_cell)
        hit = _NUMBERED.match(text)
        if hit and int(hit.group(1)) == DEFAULT_NUMBER:
            text = hit.group(2).strip()
        return (text, [])

    conditions = split_numbered(cond_cell, "%s的「輸出條件」" % where, problems)
    outputs = split_numbered(out_cell, "%s的「輸出」" % where, problems)
    if not conditions:
        return ("", [])

    if DEFAULT_NUMBER in conditions:
        problems.append("%s的「輸出條件」不可以有 %d. —— %d 號是留給預設輸出的"
                        % (where, DEFAULT_NUMBER, DEFAULT_NUMBER))
        del conditions[DEFAULT_NUMBER]

    default = outputs.pop(DEFAULT_NUMBER, "")

    pairs = []
    for number in sorted(conditions):
        if number not in outputs:
            problems.append("%s的輸出條件 %d. 沒有同號的輸出" % (where, number))
            continue
        pairs.append((conditions[number], outputs.pop(number)))

    for number in sorted(outputs):
        problems.append("%s的輸出 %d. 沒有同號的輸出條件（%r）"
                        % (where, number, outputs[number]))

    expected = list(range(1, len(conditions) + 1))
    if sorted(conditions) != expected:
        problems.append(
            "%s的輸出條件號碼要從 1 開始、不能跳號 —— 目前是 %s，期待 %s"
            % (where, sorted(conditions), expected))

    return (default, pairs)


# ---------------------------------------------------------------------------
# 三、把列組成規則
# ---------------------------------------------------------------------------

_INHERIT = ("item", "how", "what", "multiple")


def _split_only_cases(cell):
    """「適用案例」那一格 → 案例編號清單。空的回 []。

    逗號、頓號、分號都認（全形半形都有人打），順序照寫的、重複的去掉。編號本身
    不在這裡驗 —— 那要比對案例清單，而這一步只看得到額外資訊這一張表。驗在
    rules_text_from_json()，那裡兩張表都在手上。
    """
    text = cell_text(cell)
    for mark in ONLY_CASES_SEPARATORS[1:]:
        text = text.replace(mark, ONLY_CASES_SEPARATORS[0])

    out = []
    for piece in text.split(ONLY_CASES_SEPARATORS[0]):
        piece = piece.strip()
        if piece and piece not in out:
            out.append(piece)
    return out


def build_extracts(rows, problems):
    """把「額外資訊」的列組成規則清單。

    編號相同的列是同一條；續列裡留空的欄位是「同上」。同一條的條件依列序接在
    後面，JSON 裡的 number 是程式發的 —— 格子裡寫的號只用來配對，不會外流。
    """
    rules = []
    by_id = {}
    last_id = ""

    for row in rows:
        ident = cell_text(row["id"]) or last_id      # 編號留空 = 同上
        if not ident:
            problems.append("第 %d 列沒有編號，而且前面也沒有可以接的編號"
                            % row["_row"])
            continue
        last_id = ident

        rule = by_id.get(ident)
        if rule is None:
            rule = {"id": ident, "item": "", "how": "", "what": "",
                    "multiple": "", "default_output": "", "conds": [],
                    "only_cases": []}
            by_id[ident] = rule
            rules.append(rule)

        # 適用案例：這一欄是**整條規則**的屬性，不是某一列的。所以和 _INHERIT
        # 那幾欄一樣「續列留空＝同上」，但合併方式不同 —— 它收的是一個集合，
        # 續列再列幾個就併進來，不算「又寫了一次而且不一樣」。把一長串編號拆成
        # 好幾列寫是填表的人很自然會做的事（那一格會很寬）。
        if "only_cases" in row:
            for one in _split_only_cases(row["only_cases"]):
                if one not in rule["only_cases"]:
                    rule["only_cases"].append(one)

        for key in _INHERIT:
            text = cell_text(row[key])
            if text and not rule[key]:
                rule[key] = text
            elif text and text != rule[key]:
                problems.append(
                    "編號 %s 的「%s」在第 %d 列又寫了一次、而且不一樣（%r vs %r）"
                    "—— 續列裡這幾欄留空就是同上"
                    % (ident, EXTRACT_FIELDS[key], row["_row"], text, rule[key]))

        where = "編號 %s（第 %d 列）" % (ident, row["_row"])
        default, pairs = pair_numbered(row["condition"], row["output"],
                                       where, problems)
        if default:
            if rule["default_output"]:
                problems.append("編號 %s 有兩個預設輸出（第 %d 列又給了一個）"
                                % (ident, row["_row"]))
            else:
                rule["default_output"] = default

        for condition, output in pairs:
            rule["conds"].append({"number": len(rule["conds"]) + 1,
                                  "condition": condition, "output": output})

    items = {}
    for rule in rules:
        if not rule["item"]:
            problems.append("編號 %s 沒有「項目名稱」" % rule["id"])
        elif rule["item"] in items:
            problems.append("「項目名稱」重複：%s（編號 %s 與 %s）"
                            % (rule["item"], items[rule["item"]], rule["id"]))
        else:
            items[rule["item"]] = rule["id"]

        if not rule["default_output"]:
            problems.append(
                "編號 %s 沒有預設輸出 —— 在「輸出」那一格補一段 %d.，寫所有"
                "條件都不成立時要講的那一句" % (rule["id"], DEFAULT_NUMBER))

    return rules


def build_cases(rows, problems):
    """把「案例清單」的列組成案例清單。列的順序就是優先順序，原樣保留。"""
    cases = []
    seen = set()

    for row in rows:
        case = dict((key, cell_text(row[key])) for key in CASE_FIELDS)
        empty = [CASE_FIELDS[key] for key in sorted(CASE_FIELDS) if not case[key]]
        if empty:
            problems.append("第 %d 列的案例少了這幾欄：%s"
                            % (row["_row"], "、".join(empty)))
            continue
        if case["id"] in seen:
            problems.append("案例編號重複：%s" % case["id"])
            continue
        seen.add(case["id"])

        # 純紀錄的欄：有填就收，空白就不放這個鍵。空字串和「沒這一欄」在 JSON
        # 裡長得一樣，但讀的人想問的是「填了沒有」，所以不填就不出現。
        for key in CASE_OPTIONAL_FIELDS:
            if key not in row:
                continue                        # 這張表沒有這一欄
            value = cell_link(row[key])
            if value:
                case[key] = value

        cases.append(case)

    return cases


def parse_rules(storage, allow_container=False, cases_only=False):
    """storage → {"extracts": [...], "cases": [...], "note": "...", "problems": [...]}。

    allow_container 開著時，**整頁一張表都沒有就回 None** —— 階層裡的 v1.0、
    ssd 這種只拿來分類的頁面就是這樣，它們不是寫錯，不該報錯。

    cases_only 是階段頁（PHASE_PAGES）用的：那種頁面只有「案例清單」，所以不去
    找另外兩個區段。頁面上真的寫了「額外資訊」就記一條 problem —— 階段頁只負責
    案例，額外資訊寫在那裡不會被讀到，而「寫了卻沒生效」是最難發現的那種錯。
    """
    problems = []
    tables, texts, spans = read_page(storage)

    if allow_container and not tables:
        return None

    for at, name, value in spans:
        problems.append("第 %d 行附近有 %s=%s 的儲存格 —— 合併過的儲存格會讓"
                        "欄位對不起來，請取消合併" % (at[0], name, value))

    extracts, cases = [], []

    if cases_only:
        if any(text.strip(" -*·•\t") == SECTION_EXTRACTS for _, text in texts):
            problems.append("階段頁上寫了「%s」—— 階段頁只收「%s」，額外資訊"
                            "要寫在測項頁上才讀得到"
                            % (SECTION_EXTRACTS, SECTION_CASES))
    else:
        table = table_after(tables, texts, SECTION_EXTRACTS, problems)
        if table is not None:
            extracts = build_extracts(
                rows_as_dicts(table, EXTRACT_FIELDS, SECTION_EXTRACTS,
                              problems,
                              optional=EXTRACT_OPTIONAL_FIELDS),
                problems)

    table = table_after(tables, texts, SECTION_CASES, problems)
    if table is not None:
        cases = build_cases(
            rows_as_dicts(table, CASE_FIELDS, SECTION_CASES, problems,
                          optional=CASE_OPTIONAL_FIELDS),
            problems)

    return {"extracts": extracts, "cases": cases, "problems": problems,
            "note": "" if cases_only else text_after(texts, tables,
                                                     SECTION_NOTE),
            "tables_found": len(tables)}


# ---------------------------------------------------------------------------
# 四、照階層路徑走，把一整支收起來
# ---------------------------------------------------------------------------

def phase_keys():
    """階段代號，照 PHASE_PAGES 的書寫順序，去掉重複的。

    順序固定下來，JSON 裡的 phase_cases 與 stderr 的統計才每次都一樣 ——
    兩次收集的輸出要能直接 diff。
    """
    out = []
    for phase in PHASE_PAGES.values():
        if phase not in out:
            out.append(phase)
    return out


def phase_title(phase):
    """階段代號 → PHASE_PAGES 裡的頁面標題。訊息要講頁面上真正的標題。"""
    for page_title, one in PHASE_PAGES.items():
        if one == phase:
            return page_title
    return phase


def phase_of(title):
    """頁面標題 → 階段代號。不是階段頁就回空字串。

    不分大小寫：頁面標題是人打的，"Pre-process" 和 "pre-process" 指的是同一頁。
    區段標題那邊是完全比對，這裡放寬不衝突 —— 區段認錯會讓整張表套上另一組
    欄位（看起來像別的毛病），頁面標題認錯只會讓這一頁走錯桶，而桶是空的就
    一眼看得出來。
    """
    name = (title or "").strip().casefold()
    if not name:
        return ""
    for page_title, phase in PHASE_PAGES.items():
        wanted = page_title.strip().casefold()
        if name == wanted:
            return phase
        # TITLE_FORMAT 帶了上下文的時候，階段頁的標題也帶（它和路徑上那幾頁
        # 住在同一個空間，一樣不能重複）。三種組法組出來都以這一層的名字收尾，
        # 所以認結尾就夠 —— 而且這裡本來就沒有祖先鏈可用：take() 看到的是
        # 「某一頁」，--page 看到的是單獨一頁。
        if title_scheme() != "name" and name.endswith(wanted):
            return phase
    return ""


class PathNotFound(Exception):
    """有路徑走不到，而且 STRICT_PATHS 開著 —— 整個收集作廢。"""


# TITLE_FORMAT 認得的值 → 三種組法。"{path}" / "{name}" 也當別名收。
TITLE_SCHEMES = {
    "path": "path",
    "{path}": "path",
    "name": "name",
    "{name}": "name",
}


def title_scheme():
    """TITLE_FORMAT 說的是哪一種組法，順手檢查 TITLE_PREFIX_LEVELS。

    不認得就失敗，沒有「猜一個」：標題組錯的症狀是每一層都找不到頁面，而那個
    訊息會把人帶去查 Confluence 上的樹。
    """
    scheme = TITLE_SCHEMES.get((TITLE_FORMAT or "").strip())
    if not scheme:
        raise SystemExit(
            'TITLE_FORMAT 只認得 "path" 與 "name"（"{path}"、"{name}" 也還'
            "認得），現在填的是 %r。" % TITLE_FORMAT)

    for depth in sorted(TITLE_PREFIX_LEVELS):
        if not _is_level(depth) or depth < 2:
            raise SystemExit(
                "TITLE_PREFIX_LEVELS 的鍵要是 2 以上的層號（1 起算），這個不是："
                "%r" % (depth,))
        wanted = TITLE_PREFIX_LEVELS[depth]
        if isinstance(wanted, (str, int)):
            raise SystemExit(
                "TITLE_PREFIX_LEVELS[%r] 要是層號組成的 tuple（只有一層也要寫成"
                " (2,) 這樣），現在是 %r" % (depth, wanted))
        bad = [one for one in wanted if not _is_level(one) or one >= depth]
        if bad:
            raise SystemExit(
                "TITLE_PREFIX_LEVELS[%r] 裡這幾個不是「比 %d 淺的層號」：%r"
                % (depth, depth, bad))
    return scheme


def _is_level(value):
    """是不是一個層號（1 起算的整數）。bool 是 int 的子類，要單獨擋掉。"""
    return (not isinstance(value, bool) and isinstance(value, int)
            and value >= 1)


def prefix_levels_of(depth):
    """第 depth 層的標題前綴要帶哪幾層，由淺到深。沒設定就是整條路徑。"""
    wanted = TITLE_PREFIX_LEVELS.get(depth)
    if wanted is None:
        return list(range(1, depth))
    return sorted(set(wanted))


def page_title_of(path, depth):
    """路徑的第 depth 層（1 起算）在頁面上叫什麼標題。見 TITLE_FORMAT。"""
    names = list(path[:depth])
    if not names:
        return ""

    scheme = title_scheme()
    name = names[-1]

    # 第一層沒有上層可以帶，兩種組法都只剩自己的名字。
    if scheme == "name" or depth == 1:
        return name

    # 前綴帶哪幾層照 TITLE_PREFIX_LEVELS；沒設定的層就是整條路徑。
    prefix = [names[one - 1] for one in prefix_levels_of(depth)]
    return TITLE_JOIN.join(prefix + [name])


def parse_path(text):
    """"v1.0, ssd, feat, p1" → ["v1.0", "ssd", "feat", "p1"]。"""
    return [one.strip() for one in text.split(PATH_SEPARATOR) if one.strip()]


def check_depths(paths):
    """送出任何請求之前先檢查每一條路徑的層數。不對就直接失敗。

    放在連線之前：路徑打錯是最常見的手誤，而它的症狀（收到的頁面比預期多）
    看起來像成功，所以寧可在花掉第一次請求之前就擋下來。
    """
    if PATH_DEPTH is None:
        return

    bad = [path for path in paths if path and len(path) != PATH_DEPTH]
    if not bad:
        return

    logger.error("路徑必須是 %d 層（PATH_DEPTH），下面這幾條不對：" % PATH_DEPTH)
    for path in bad:
        logger.error("  %d 層：%s" % (len(path), " / ".join(path)))
    logger.error("要收整支而不是某一頁的話，把 PATH_DEPTH 設成 None，或改用 --all。")
    # 和「路徑走不到」一樣算什麼都沒產出，所以同樣回 2。
    raise SystemExit(2)


def storage_of(page):
    """從 content 物件挖出 storage 內文。沒帶內文回空字串。"""
    return ((page.get("body") or {}).get("storage") or {}).get("value") or ""


def _match_title(pages, title):
    """在一串頁面裡找標題相符的那一頁。先精確比，再試一次不分大小寫。"""
    for page in pages:
        if (page.get("title") or "") == title:
            return page
    lowered = title.lower()
    for page in pages:
        if (page.get("title") or "").lower() == lowered:
            return page
    return None


class ConfluencePages(object):
    """真的那一個：每個方法就是一次 Confluence 請求。

    內文一路帶著走（expand=body.storage），所以收完子樹不必再一頁一頁回去
    拿內容 —— 回應會大一些，但請求數少一半。
    """

    expand = "body.storage"

    def __init__(self):
        # 到這裡才 import，--file 就不需要 requests。
        from script_utils import confluence_utils
        self._api = confluence_utils

    def resolve_id(self, target, what):
        """把「使用者填的東西」變成數字 id：數字、帶 id 的網址、display 連結。

        三種都收：從瀏覽器網址列貼過來的網址、帶 pageId 的網址、純數字 id。
        設定與命令列都走這裡，所以不管從哪裡填，接受的寫法都一樣。
        """
        target = (target or "").strip()
        if target.isdigit():
            return target

        page_id = self._api.page_id_from_url(target)
        if page_id:
            return page_id

        # 舊式 /display/<空間>/<標題>：網址裡沒有 id，用空間 + 標題去查。
        parts = [one for one in urlparse(target).path.split("/") if one]
        if "display" in parts:
            rest = parts[parts.index("display") + 1:]
            if len(rest) >= 2:
                space_key = unquote(rest[0])
                page_title = unquote(rest[1].replace("+", " "))
                logger.info("%s 是 display 連結，改用空間 + 標題尋找：%s / %s"
                            % (what, space_key, page_title))
                page = self._api.find_page(
                    CONFLUENCE_URL, CONFLUENCE_TOKEN, space_key, page_title,
                    verify_ssl=VERIFY_SSL)
                if page is None:
                    raise SystemExit(
                        "%s：空間 %s 裡找不到標題為「%s」的頁面"
                        % (what, space_key, page_title))
                logger.info("%s 的 id = %s" % (what, page.get("id")))
                return page.get("id") or ""

        raise SystemExit(
            "%s 認不出這是什麼：%s\n"
            "請給數字 id、帶 pageId 的網址，或 /display/<空間>/<標題> 形式的連結。"
            % (what, target))

    def root(self):
        """ROOT_PAGE 那一頁本身 —— 全收模式的起點。

        只有 ROOT_PAGE 走得通：SPACE_KEY 是「空間 + 標題」的查法，給不出
        「整個空間的根」這種東西（空間可以有好幾個頂層頁面）。
        """
        if not ROOT_PAGE:
            raise SystemExit(
                "全收模式要有一個起點：請把 ROOT_PAGE 填成那些版本頁（v1.0、"
                "v2.0…）的共同父頁面，數字 id、網址或 display 連結都可以。\n"
                "只填 SPACE_KEY 的話請改用路徑模式，例如 PATHS = [\"v1.0\"]。")

        root_id = self.resolve_id(ROOT_PAGE, "ROOT_PAGE")
        logger.info("請求     : %s/rest/api/content/%s?expand=body.storage"
                    % (CONFLUENCE_URL.rstrip("/"), root_id))
        return self.page(root_id)

    def top(self, title):
        """路徑的第一層。ROOT_PAGE 有填就從它的子頁找，否則用空間 + 標題查。"""
        if ROOT_PAGE:
            root_id = self.resolve_id(ROOT_PAGE, "ROOT_PAGE")
            logger.info("請求     : %s/rest/api/content/%s/child/page"
                        % (CONFLUENCE_URL.rstrip("/"), root_id))
            return _match_title(self.children(root_id), title)

        if not SPACE_KEY:
            raise SystemExit("ROOT_PAGE 與 SPACE_KEY 都沒填，沒辦法找第一層"
                             "「%s」—— 兩個填一個" % title)

        logger.info("請求     : %s/rest/api/content?spaceKey=%s&title=%s&type=page"
                    % (CONFLUENCE_URL.rstrip("/"), SPACE_KEY, title))
        return self._api.find_page(CONFLUENCE_URL, CONFLUENCE_TOKEN,
                                   SPACE_KEY, title, expand=self.expand,
                                   verify_ssl=VERIFY_SSL)

    def children(self, page_id):
        return self._api.get_child_pages(
            CONFLUENCE_URL, CONFLUENCE_TOKEN, page_id, expand=self.expand,
            verify_ssl=VERIFY_SSL)

    def subtree(self, page_id):
        return self._api.get_descendant_pages(
            CONFLUENCE_URL, CONFLUENCE_TOKEN, page_id,
            max_depth=subtree_levels(), expand=self.expand,
            max_items=MAX_PAGES, verify_ssl=VERIFY_SSL)

    def page(self, page_id):
        return self._api.get_page_info(
            CONFLUENCE_URL, CONFLUENCE_TOKEN, page_id, expand=self.expand,
            verify_ssl=VERIFY_SSL)


def walk_path(pages, path, problems):
    """照標題一層一層往下走，回 (整條鏈, 每一層的子頁)。

    鏈是路徑上每一頁，由淺到深 —— 規則是分散在各層的（v1.0 放通則、ssd 放這
    類裝置共用的、p1 放最專屬的），所以路徑上每一頁都要收。

    第二個回傳值是**走路徑時順手拿到的子頁清單**，kids[i] 對應 chain[i]：往下
    一層的時候本來就得列出子頁才找得到下一頁，而 children() 是帶 body.storage
    的，內容早就在手上。階段頁就是從這裡挖出來的，所以那一段不會多發任何請求。
    終點那一層沒列過（kids 最後一個是 None）—— 它底下的頁面由子樹那一趟走到。

    走不到回 (None, None)，並**把那一層有哪些頁面列出來** —— 路徑寫錯時那是
    唯一有用的資訊，沒有它只能去瀏覽器上一層一層對。

    走不到的那一層比 REQUIRED_DEPTH 深時不算失敗：回到那一層為止的鏈（也就是
    len(chain) < len(path)），呼叫端拿前幾層的規則去分析。那種情況 kids 的最後
    一個**不是** None，而是走得到的最後一層的子頁 —— 階段頁要從那裡挖，而那時
    候呼叫端不會去走子樹（走了就會收到別的測項的規則）。
    """
    if not path:
        # 空路徑 = 不挑，從 ROOT_PAGE 本身開始收。
        node = pages.root()
        if node is None:
            problems.append("拿不到 ROOT_PAGE 那一頁")
            return None, None
        return [node], [None]

    node = pages.top(page_title_of(path, 1))
    if node is None:
        problems.append("找不到第一層「%s」—— %s"
                        % (page_title_of(path, 1),
                           "請確認它在 ROOT_PAGE 底下" if ROOT_PAGE
                           else "請確認它在空間 %s 裡" % SPACE_KEY))
        return None, None

    chain = [node]
    kids = []
    for depth, title in enumerate(path[1:], start=2):
        children = pages.children(node["id"])
        kids.append(children)
        wanted = page_title_of(path, depth)
        found = _match_title(children, wanted)
        if found is None:
            where = ("路徑 %s：「%s」底下沒有「%s」%s。那一層有：%s"
                     % (" / ".join(path), node.get("title"), wanted,
                        "" if wanted == title else "（第 %d 層 %s）" % (depth, title),
                        "、".join(one.get("title") or "?" for one in children)
                        or "（一頁都沒有）"))
            if REQUIRED_DEPTH is None or depth > REQUIRED_DEPTH:
                problems.append(
                    "%s —— 第 %d 層以下不收，只用前 %d 層（%s）的規則。"
                    % (where, depth, depth - 1, " / ".join(path[:depth - 1])))
                return chain, kids
            problems.append("%s 走不下去。" % where)
            return None, None
        node = found
        chain.append(node)

    kids.append(None)
    return chain, kids


def collect(pages, paths, problems):
    """走每一條路徑，把路徑上每一頁與終點底下的子樹收成一份大集合。

    回 {"extracts", "cases", "phase_cases", "notes", "pages", "overrides",
        "phase_missing"}。

    **路徑上每一頁都收**（由淺到深），因為規則是分散在各層的：v1.0 放通則、
    ssd 放這類裝置共用的、feat 放這個功能的、p1 放最專屬的。

    階段頁（PHASE_PAGES，實際是掛在 ssd 那一層的 Pre-process 與 Post-process）
    另外處理：路徑上每一層的子頁都看一遍，標題命中的就收它的案例，但放進
    phase_cases 自己那一桶，不併進主流程的 cases。路徑不必為它們改 —— 照樣
    指到測項頁就好。

    一條路徑上找不到某個階段頁，就記一句話進 phase_missing。**不進 problems、
    不影響回傳值** —— 那一層還沒寫就是還沒寫，不是格式錯；但它會讓那個階段的
    案例清單是空的，所以得看得見。

    撞名時誰贏看 ON_CONFLICT：
      "override"  後收到的取代先收到的 —— 路徑由淺到深收，所以**深的覆蓋
                  淺的**，這才是階層該有的意思。位置不動（案例的順序就是
                  優先順序，覆蓋只換內容不換位置），每次覆蓋記進 overrides
      "keep"      先收到的贏，後來的丟掉並記進 problems
    """
    extracts, cases, seen_pages, overrides = [], [], [], []
    notes = []                       # [{"text", "source"}]，一個測項一份
    by_item, by_case = {}, {}        # 名稱 → (放在清單的第幾個, 來自哪一頁)
    visited = set()

    # 階段代號 → 案例清單。桶先開好（就算一頁都沒收到也有這個鍵），這樣讀 JSON
    # 的人分得出「這個階段沒有案例」和「這份 JSON 是舊版、還沒有這個欄位」。
    phase_cases = dict((phase, []) for phase in phase_keys())
    by_phase = dict((phase, {}) for phase in phase_keys())
    phase_found = []                 # [(階段, 哪一頁)]，一條路徑算完就看一次
    phase_missing = []               # 給人看的提醒，不進 problems

    def put(bucket, index_by_key, key, row, where, what):
        """把一筆規則／案例放進 bucket，處理撞名。回 True 表示這一頁多了一筆。"""
        hit = index_by_key.get(key)
        if hit is None:
            index_by_key[key] = (len(bucket), where)
            bucket.append(row)
            return True

        position, other = hit
        if ON_CONFLICT == "override":
            bucket[position] = row              # 位置不動，只換內容
            index_by_key[key] = (position, where)
            overrides.append("%s %s：%s 覆蓋了 %s" % (what, key, where, other))
            return True

        problems.append("%s %s 在兩頁都有定義：%s 先收到了，%s 的這一份丟掉"
                        % (what, key, other, where))
        return False

    def take(page, where):
        """解析一頁，把它的規則併進大集合。"""
        page_id = page.get("id") or "?"

        # 「這一頁是階段頁」要記在 visited 檢查**之前**：兩條路徑共用同一個
        # ssd 時，第二條走到的是同一頁，收是不必再收，但那條路徑確實有這個
        # 階段頁 —— 記在後面的話第二條會被誤報成缺頁。
        phase = phase_of(page.get("title"))
        if phase:
            phase_found.append((phase, where))

        if page_id in visited:
            return                      # 兩條路徑重疊的話不要收兩次
        visited.add(page_id)

        result = parse_rules(storage_of(page), allow_container=True,
                             cases_only=bool(phase))
        if result is None:
            seen_pages.append({"id": page_id, "title": page.get("title"),
                               "path": where, "container": True,
                               "extracts": 0, "cases": 0, "note": False,
                               "phase": phase})
            return

        source = {"id": page_id, "title": page.get("title"), "path": where}
        kept_rules = kept_cases = 0

        for rule in result["extracts"]:
            rule["source"] = source
            if put(extracts, by_item, rule["item"], rule, where, SECTION_EXTRACTS):
                kept_rules += 1

        # 階段頁的案例進它自己那一桶。這個分流放在 take() 裡面，所以不管這一頁
        # 是從路徑、路徑上的子頁還是終點底下的子樹被發現的，結果都一樣。
        bucket, index_by_key, what = cases, by_case, "案例"
        if phase:
            bucket, index_by_key = phase_cases[phase], by_phase[phase]
            what = "%s 階段的案例" % phase

        for case in result["cases"]:
            case["source"] = source
            if put(bucket, index_by_key, case["id"], case, where, what):
                kept_cases += 1

        # 測項說明：**同一支上深的覆蓋淺的，不同支各留一份**。
        #
        # 規則是「誰的路徑是誰的前綴」—— v1.0 / ssd / feat 寫了一段、它底下的 p1
        # 也寫了，那是同一個測項被講得更細，深的贏；但 p1 和 p2 互不為前綴，是兩
        # 個測項，兩份都要留。用「一條路徑一份」當鍵在 --all 之下會錯，因為終點
        # 底下的子樹是好幾個測項共用一條路徑。
        if result["note"]:
            for one in [x for x in notes
                        if where.startswith(x["source"]["path"] + " / ")]:
                overrides.append("測項說明：%s 覆蓋了 %s"
                                 % (where, one["source"]["path"]))
                notes.remove(one)
            notes.append({"text": result["note"], "source": source})

        for one in result["problems"]:
            problems.append("%s：%s" % (where, one))

        seen_pages.append({"id": page_id, "title": page.get("title"),
                           "path": where, "container": False,
                           "extracts": kept_rules, "cases": kept_cases,
                           "note": bool(result["note"]), "phase": phase})

    for path in paths:
        mark = len(phase_found)         # 這一條路徑開始之前的位置
        chain, kids = walk_path(pages, path, problems)
        if chain is None:
            if STRICT_PATHS:
                raise PathNotFound(" / ".join(path) or "ROOT_PAGE")
            continue

        # 路徑上每一頁，由淺到深。COLLECT_ALONG_PATH 關掉就只收終點。
        for depth, node in enumerate(chain, start=1):
            if not COLLECT_ALONG_PATH and depth < len(chain):
                continue
            where = " / ".join(path[:depth]) or (node.get("title") or "root")
            take(node, where)

        # 階段頁：路徑上每一層的子頁裡，標題命中 PHASE_PAGES 的那些。
        #
        # kids 是 walk_path 走路徑時順手拿到的，而且帶著內文，所以這一圈**不發
        # 任何請求**。由淺到深走，所以同一條路徑上有好幾份時深的覆蓋淺的。
        for depth, children in enumerate(kids, start=1):
            parent = (" / ".join(path[:depth])
                      or (chain[depth - 1].get("title") or "root"))
            for child in children or ():
                if not phase_of(child.get("title")):
                    continue
                take(child, "%s / %s" % (parent, child.get("title") or "?"))

        # 終點底下的子樹：get_descendant_pages 是深度優先，parent_id 讓我們
        # 接得出路徑。路徑指到葉頁時這裡什麼都不會多收。
        #
        # 走不到底的時候**不收**：那時候「終點」是走得到的最後一層（例如版本
        # 頁），它底下是所有 Category 的子樹 —— 收下去就是去收別的測項的規則，
        # 而收到的規則看起來完全正常，分析照跑，最後給出一份張冠李戴的報告。
        if len(chain) == len(path):
            last = chain[-1]
            base = " / ".join(path) or (last.get("title") or "root")
            titles = {last["id"]: base}
            for row in pages.subtree(last["id"]):
                child = row["page"]
                parent = titles.get(row["parent_id"], base)
                child_where = "%s / %s" % (parent, child.get("title") or "?")
                titles[child["id"]] = child_where
                take(child, child_where)

        # 這一條路徑上找到了哪幾個階段。少的那些提醒一句 —— 頁面找到了但一個
        # 案例都沒收到是另一回事（那會進 problems），這裡只講「找不到那一頁」。
        got = set(one for one, _ in phase_found[mark:])
        label = " / ".join(path) or "ROOT_PAGE 底下全部"
        for phase in phase_keys():
            if phase in got:
                continue
            phase_missing.append(
                "找不到「%s」這一頁（%s）—— phase_cases.%s 會是空的"
                % (phase_title(phase), label, phase))

        if MAX_PAGES is not None and len(visited) >= MAX_PAGES:
            problems.append("收到 %d 頁就停了（MAX_PAGES）—— 可能還沒收完"
                            % MAX_PAGES)
            break

    return {"extracts": extracts, "cases": cases, "phase_cases": phase_cases,
            "notes": notes, "pages": seen_pages, "overrides": overrides,
            "phase_missing": phase_missing}


# ---------------------------------------------------------------------------
# 五、入口
# ---------------------------------------------------------------------------

def _check_url():
    """CONFLUENCE_URL 最常見的兩種填錯，先擋下來 —— 兩種的症狀都是 404。"""
    for bad, why in (("/display/", "/display 是頁面路由，不是站台根"),
                     ("/rest/api", "/rest/api 由模組自己拼，不要自己帶")):
        if bad in CONFLUENCE_URL:
            raise SystemExit(
                "CONFLUENCE_URL 不該包含 %s（%s）。\n目前是：%s\n請改成：%s"
                % (bad, why, CONFLUENCE_URL,
                   CONFLUENCE_URL.split(bad)[0] or "https://<站台根網址>"))


def run_single(args, problems):
    """單頁模式：--file 或 --page。回和 collect() 一樣的形狀。"""
    if args.file:
        logger.info("來源     : %s" % args.file)
        with open(args.file, encoding="utf-8") as handle:
            storage = handle.read()
        where = args.file
        page = {"id": None, "title": None}
    else:
        _check_url()
        pages = ConfluencePages()
        page_id = pages.resolve_id(args.page or PAGE, "--page")

        logger.info("請求     : %s/rest/api/content/%s?expand=body.storage"
                    % (CONFLUENCE_URL.rstrip("/"), page_id))
        page = pages.page(page_id)
        storage = storage_of(page)
        where = page.get("title") or page_id

    logger.info("storage  : %d 字元" % len(storage))

    # --page 指到階段頁時照階段頁解析（404 排查的流程就是「同一個 id 用 --page
    # 再跑一次」，那時候不該多報一條「找不到額外資訊」）。--file 認不出來 ——
    # 存下來的 storage 檔裡沒有頁面標題，所以那條路照規則頁解析。
    phase = phase_of(page.get("title"))
    result = parse_rules(storage, cases_only=bool(phase))
    source = {"id": page.get("id"), "title": page.get("title"), "path": where}
    for rule in result["extracts"]:
        rule["source"] = source
    for case in result["cases"]:
        case["source"] = source
    problems.extend(result["problems"])

    notes = []
    if result["note"]:
        notes.append({"text": result["note"], "source": source})

    phase_cases = dict((one, []) for one in phase_keys())
    if phase:
        phase_cases[phase] = result["cases"]

    return {"extracts": result["extracts"],
            "cases": [] if phase else result["cases"],
            "phase_cases": phase_cases,
            "notes": notes, "overrides": [],
            "pages": [{"id": page.get("id"), "title": page.get("title"),
                       "path": where, "container": False,
                       "extracts": len(result["extracts"]),
                       "cases": len(result["cases"]),
                       "note": bool(result["note"]), "phase": phase}]}


def run_paths(args, problems):
    """路徑模式：走階層、收整支。

    命令列沒給路徑就用設定區的 PATHS；兩邊都沒有（或下了 --all）就是全收 ——
    空路徑代表「從 ROOT_PAGE 本身開始」。
    """
    given = args.paths or PATHS
    if args.all or not given:
        paths = [[]]
        logger.info("範圍     : ROOT_PAGE 底下全部（%s）"
                    % ("--all" if args.all else "設定區的 PATHS 是空的"))
    else:
        if not args.paths:
            logger.info("路徑來源 : 設定區的 PATHS（命令列沒給）")
        paths = [parse_path(one) for one in given]
        check_depths(paths)

    # 標題組法不認得就在這裡失敗 —— 比第一個請求早。
    title_scheme()

    _check_url()
    logger.info("站台     : %s" % CONFLUENCE_URL)
    logger.info("第一層   : %s" % ("ROOT_PAGE %s 的子頁" % ROOT_PAGE if ROOT_PAGE
                                   else "空間 %s" % SPACE_KEY))
    pages = ConfluencePages()

    for path in paths:
        if path:
            logger.info("路徑     : %s" % " / ".join(path))
    logger.info("往下     : %s、最多 %s 頁"
                % ("不限層數" if SUBTREE_LEVELS is None
                   else "最多 %d 層" % SUBTREE_LEVELS,
                   MAX_PAGES if MAX_PAGES is not None else "不限"))
    logger.info("-" * 60)

    return collect(pages, paths, problems)


def output_path(from_argv):
    """決定 JSON 寫到哪裡。回空字串表示印在 stdout。

    命令列的 -o 優先，而且照一般習慣相對於執行時的工作目錄（argparse 拿到的
    就是原樣，不動它）。沒給 -o 才看設定區的 OUTPUT_JSON，而那個的相對路徑
    是相對於本腳本所在的資料夾 —— 寫死的設定要「從哪裡執行都一樣」。
    """
    if from_argv:
        return from_argv

    configured = (OUTPUT_JSON or "").strip()
    if not configured:
        return ""

    if os.path.isabs(configured):
        return configured
    return os.path.join(_HERE, configured)


def main_rules():
    # Windows 的主控台預設不是 UTF-8，中文會變亂碼或直接丟 UnicodeEncodeError。
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass            # Python 3.6 以下沒有 reconfigure，就維持原狀

    parser = argparse.ArgumentParser(
        description="把 Confluence 規則頁的表格收集成一份 JSON",
        epilog='例：%(prog)s "v1.0, ssd, feat, p1" -o 02_rules.json')
    parser.add_argument("paths", nargs="*", metavar="路徑",
                        help='頁面階層的路徑，逗號分隔，例如 "v1.0, ssd, feat"')
    parser.add_argument("--all", action="store_true",
                        help="不挑路徑，從 ROOT_PAGE 一路往下收完")
    parser.add_argument("--file", help="單頁模式：解析存下來的 storage 檔")
    parser.add_argument("--page", help="單頁模式：頁面 id 或網址")
    parser.add_argument("-o", "--out",
                        help="JSON 寫到這個檔（相對於執行時的工作目錄）；不給就用設定區的 OUTPUT_JSON")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（一律走 stderr）")
    args = parser.parse_args()
    logger.set_verbose(args.verbose)

    if (args.paths or args.all) and (args.file or args.page):
        raise SystemExit("路徑模式與單頁模式不能混用：給路徑或 --all，"
                         "或給 --file／--page")

    # --file 讀的是存下來的 storage 檔，不連線，所以不必檢查。
    if not args.file:
        names = ["CONFLUENCE_URL", "CONFLUENCE_TOKEN"]
        if not ROOT_PAGE:
            # 沒有 ROOT_PAGE 才會用「空間＋標題」找第一層，這時 SPACE_KEY 才算數。
            names.append("SPACE_KEY")
        if _complain_placeholder(names, "設定區的「Confluence」那一段"):
            # 回 2 而不是 1：和「什麼都沒產出」同一級，流程會停在這裡不往下跑。
            return 2

    # 哪個模式？由明確到預設：
    #   命令列的路徑／--all → --file／--page → 設定區的 PATHS → 全收
    # 所以不帶任何參數跑就是「從 ROOT_PAGE 全收」。
    use_paths = (bool(args.paths) or args.all
                 or (not args.file and not args.page))

    problems = []
    try:
        if use_paths:
            collected = run_paths(args, problems)
        else:
            collected = run_single(args, problems)
    except PathNotFound as exc:
        # 走不到就作廢：少收一頁的 JSON 拿去跑分析，得到的是安靜的錯答案 ——
        # 比直接失敗難查得多。walk_path 已經把「那一層有哪些頁面」記下來了。
        for one in problems:
            logger.warn("%s", one)
        logger.error("判定失敗：路徑「%s」走不到，不產生 JSON（STRICT_PATHS=True）。"
                     % exc)
        logger.error("要讓它跳過走不到的路徑、其餘照收，把 STRICT_PATHS 設成 False。")
        return 2
    except Exception as exc:                    # noqa: BLE001
        # 連線類的錯誤帶 code（CONFLUENCE_401、CONFLUENCE_404…），印出來最有用。
        if isinstance(exc, SystemExit):
            raise
        code = getattr(exc, "code", type(exc).__name__)
        logger.error("拿不到頁面內容（%s）：%s" % (code, exc))

        # 404 是最常見的失敗，而它的訊息看起來像「頁面不存在」，會讓人
        # 往路徑的方向查 —— 實際上四種成因裡有三種和路徑無關。
        if str(code).endswith("404"):
            logger.error("CONFLUENCE_404 的四種成因，請照上面印出的「請求」那一行對：")
            logger.error("  1. 那個 id 不存在 —— ROOT_PAGE／PAGE 還是範本裡的 123456？")
            logger.error("  2. CONFLUENCE_URL 的 context path 不對（少了或多了 "
                         "/confluence 這一段）")
            logger.error("  3. PAT 看不到那一頁 —— Confluence 對**沒有權限**的頁面回 "
                         "404 不回 403")
            logger.error("  4. PAT 是 Jira 的 —— 兩邊的 token 不能互用，"
                         "長度看起來一樣")
            logger.error("同一個 id 用 --page 再跑一次（只讀那一頁、不走階層）："
                         "讀得到就是路徑或起點設錯，讀不到就是上面 1～4 其中一個。")
        return 1

    result = {
        "extracts": collected["extracts"],
        "cases": collected["cases"],
        "phase_cases": collected.get("phase_cases")
                       or dict((one, []) for one in phase_keys()),
        "phase_missing": collected.get("phase_missing") or [],
        "notes": collected.get("notes") or [],
        "pages": collected["pages"],
        "overrides": collected.get("overrides") or [],
        "problems": problems,
    }

    rules_pages = [one for one in collected["pages"] if not one["container"]]
    logger.info("頁面     : 看了 %d 頁，其中 %d 頁有規則、%d 頁是分類頁"
                % (len(collected["pages"]), len(rules_pages),
                   len(collected["pages"]) - len(rules_pages)))
    logger.info("額外資訊 : %d 條（共 %d 個輸出條件）"
                % (len(result["extracts"]),
                   sum(len(one["conds"]) for one in result["extracts"])))
    logger.info("案例     : %d 個" % len(result["cases"]))
    logger.info("階段案例 : %s"
                % "、".join("%s %d 個" % (one, len(result["phase_cases"][one]))
                            for one in phase_keys()))
    logger.info("測項說明 : %d 份" % len(result["notes"]))

    for one in rules_pages:
        logger.info("  %-28s 額外資訊 %d、案例 %d%s"
                    % (one["path"], one["extracts"], one["cases"],
                       ("、%s 階段" % one["phase"]) if one.get("phase")
                       else ("、測項說明" if one.get("note") else "")))

    for one in result["notes"]:
        # 說明可能是好幾段，摘要只印第一行 —— 完整的在 JSON 裡。
        first = one["text"].splitlines()[0]
        logger.info("  %-28s %s%s"
                    % (one["source"]["path"], first[:40],
                       "…" if len(first) > 40 or "\n" in one["text"] else ""))

    if result["overrides"]:
        logger.info("-" * 60)
        for one in result["overrides"]:
            logger.info("↑ %s" % one)

    # 缺階段頁：印在 problems **前面**，而且自己講清楚回傳值不會變 —— 兩種訊息
    # 都用 ⚠️ 開頭，不說的話看起來像同一類。
    if result["phase_missing"]:
        logger.info("-" * 60)
        for one in result["phase_missing"]:
            logger.warn("%s", one)
        logger.info("（還沒寫那一頁不算格式錯，回傳值不變）")

    if problems:
        logger.info("-" * 60)
        for one in problems:
            logger.warn("%s", one)

    text = json.dumps(result, ensure_ascii=False, indent=2)

    out_path = output_path(args.out)
    if out_path:
        # 先把目錄補出來 —— OUTPUT_JSON 寫成 "out/02_rules.json" 時，少了這一步
        # 會在跑完所有請求之後才因為 FileNotFoundError 整個白跑。
        folder = os.path.dirname(out_path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)

        try:
            with open(out_path, "w", encoding="utf-8") as handle:
                handle.write(text + "\n")
        except (IOError, OSError) as exc:
            # 收完了才寫不出去，最慘的是連收到的東西一起丟掉 —— 所以改走
            # stdout，至少那份 JSON 還在。
            logger.warn("寫不進 %s（%s），改印在 stdout"
                        % (out_path, getattr(exc, "strerror", exc)))
            print(text)
            return 1

        logger.info("-" * 60)
        logger.info("寫出       : %s（%d 字元）" % (out_path, len(text)))
    else:
        print(text)

    # 有問題時回 1，這樣 CI 或 shell 判斷得出來。
    return 1 if problems else 0


# ===========================================================================
# 第 3 步：分析 —— 問 AI、驗結構、組報告（原 make_report.py）
# ===========================================================================

# ===========================================================================
# 設定區：以下都寫死，部署前請改成實際的值
# ===========================================================================

AI_VERIFY_SSL = False
AI_TIMEOUT_SECONDS = 120
AI_RETRIES = 1

# 一步跑完、又沒給 log 路徑時要分析哪一份。相對於這個檔案所在的資料夾。
#
# **空字串＝沒有預設**，那時候一定要在命令列給一個 log 路徑，不給會得到一句講
# 清楚的錯誤。走 --log-json（預設的跑法）時用不到這一個。
LOG_FILENAME = ""

# 規則 JSON 寫在哪、從哪讀，相對於這個檔案所在的資料夾。**寫死**。
#
# 預設值和 第 2 步的 OUTPUT_JSON 是同一個地方，所以
# 兩支接得上，不用各自改。
#
#   不給 --paths  →  直接讀這個檔（規則是上一次收下來的）
#   給了 --paths  →  先去 Confluence 收，**覆寫**這個檔，再讀它
#
# 命令列的 --rules 可以臨時指到別的檔（例如比對兩份規則的差別）。
RULES_JSON = "02_rules.json"

# 要不要把報告再寫成一個 JSON 檔。**空字串＝不寫**，只印在 stdout。
#
# 寫死的相對路徑是相對於這個檔案所在的資料夾，和 RULES_JSON 一致 ——
# 寫死的設定要「從哪裡跑都一樣」，不然換個目錄跑就多出一個檔，兩個看起來都成功。
# 命令列的 -o 優先，而且照一般習慣相對於執行時的工作目錄。
#
# 檔案裡同時放兩份東西（見 build_report_json）：
#   "report"   給人看的報告原文，和 stdout 印出來的逐字相同
#   其餘欄位    同一份報告的結構化資料，給程式接下一棒用
#
# 兩份都放是因為這兩種讀者要的東西不一樣，而且都從同一次分析來，不會對不起來：
# 人要的是整段排版好的字，程式要的是欄位。只放前者，接手的人得去剖析中文排版；
# 只放後者，就不是「把報告輸出成檔案」了。
REPORT_OUT = ""

# --paths 時要叫哪一支去收。同樣相對於這個檔案所在的資料夾。
#
# 刻意**不**在這裡放一份 PATHS 設定：那支腳本的設定區已經有 PATHS、ROOT_PAGE、
# SPACE_KEY、PATH_DEPTH、STRICT_PATHS 一整組，在這裡再放一份，兩邊遲早會不一樣，
# 而「規則少收了一頁」是不會報錯的 —— 分析照跑，只是答案悄悄變了。要寫死路徑就
# 寫在那一支的 PATHS 裡，這裡不給 --paths 的時候也就不會去連線。
# 同上：這是 _ENTRY_BY_SCRIPT 的鍵，不是一個還存在的檔案。
COLLECTOR = "get_rules.py"

# 讀不到 JSON（不存在、壞掉、空的、沒有任何規則）時就直接失敗 —— 沒有開關，
# 因為這個檔案裡沒有別的規則可以退回。判斷依據只有一個來源：Confluence。
AI_REASK = 1

# 額外資訊沒找到時，要不要輸出一筆標示。
REPORT_MISSING = True

# 物件出現清單外的鍵時，要不要當成格式錯誤。
STRICT_KEYS = True

# verdict 只接受一筆。案例清單可以定義很多個案例，但一份 log 只會得到一個判定
# —— 好幾個案例都成立時，以 CASES 裡先定義的那一個為準（清單順序＝優先順序）。
# AI 回超過一筆就擋下、觸發重問。
# 設成 False 會回到「符合幾個案例就回幾筆」，prompt 與檢查都會跟著換。
SINGLE_VERDICT = True

# --- log 的段落與階段 ----------------------------------------------------

# log 切成五段（front_info / pre / main / post / back_info）的事交給
# script_utils/pps_log_utils.py —— 邊界長什麼樣、結束那一行算哪一段，都寫在它的
# SECTION_RULES 裡，這個檔案不重寫一份。要看一份 log 被切成什麼樣，跑：
#
#     python add_analysis_note.py log <log>            切段摘要
#     python add_analysis_note.py log <log> --markers  某一段切不開時看邊界差在哪
#
# （那一支是從 claude/add-log-info-tab 拿過來的，只多了一個 --text）
#
# 這張表只決定「哪一段用哪一份案例清單」。值是規則 JSON 裡的案例來源：
#
#   ""      用 cases（測項頁那四層，例如 v1.0 / ssd / feat / p1）
#   "pre"   用 phase_cases.pre（Confluence 上的 Pre-process 頁）
#   "post"  用 phase_cases.post（Post-process 頁）
#
# front_info 與 back_info 不在這張表裡，所以永遠不會被選到。那兩段沒有
# timestamp，是 Pattern／Log／Device／Git 那些欄位的所在，不屬於任何一個執行
# 階段，Confluence 上也沒有對應的案例清單。
#
# **順序有意義**：自動判斷時照這個順序找第一個失敗的段落。
SECTION_PHASES = (
    ("pre",  "pre"),
    ("main", ""),
    ("post", "post"),
)

# 階段代號 → Confluence 上那一頁的標題。只用在錯誤訊息裡（「那一頁還沒寫」要講
# 得出是哪一頁）。真正決定哪一頁算哪一階段的是收集腳本的 PHASE_PAGES，不是這裡
# —— 這裡改了不會讓收集端換一頁去讀。
PHASE_PAGE_NAMES = {
    "pre":  "Pre-process",
    "post": "Post-process",
}

# --- 哪一段算失敗：**只看 JSON** -----------------------------------------
#
# 這一支不再自己去看 log 原文。判斷只用 JSON 裡的三個鍵：
#
#   sections.<段>.verdict   那一段自己的判定，"PASS" 或 "FAIL"。
#                           pps_log_utils 從結束標記的後綴取出來的 ——
#
#                               ----> Run Pattern....Fail
#                                     ↑ main 的最後一行，判定就在這裡
#
#                           post 自己沒有帶後綴的結束標記，它的判定由底下兩個
#                           小區域彙總（exit_test 與 create_server_result 任一
#                           個 Fail 就算 post Fail），同樣已經在這個鍵裡。
#   sections.<段>.present   整段沒跑到的不算它失敗 —— pre 判定 FAIL 時沒有
#                           main，而失敗的是 pre，不是那個根本沒開始的 main。
#   truncated_at            log 斷在這一段。那一段沒印出結束標記，所以沒有判定
#                           可讀，但那次執行確實沒跑完。
#
# **為什麼不自己掃 log**：掃出來的東西和 log 自己說的不是同一回事，而兩者不一
# 致時掃出來的那個會贏 —— 錯得很安靜。以掃 level 為 ERR 的行為例，兩個會挑錯的
# 情形：
#
#   * main 裡有一行 ERR 但重試成功，log 自己說 `----> Run Pattern....Pass`，
#     真正壞的是 post。掃 ERR 判到 main，拿測項頁的案例去判一段其實過了的
#     內容，而報告看起來完全正常（這一種連警告都沒有）。
#   * post 失敗但那一行印的是 WRN 不是 ERR。掃 ERR 三段都沒有，退回預設判
#     main —— 同樣是錯的那一段。
#
# 所以規則只有一個來源：切段與取判定都是 pps_log_utils 的事，這一支看到的是
# 已經切好、判定也已經取好的結果。log 的版面再改一次，要動的也只有那一邊。
#
# 讀不到判定時**不猜、不掃、不默默放過**，而是停下來講清楚（見
# unreadable_sections() 與 pick_section()）—— 猜一個意思的話，症狀是某一段被
# 判成過了而它其實沒跑完，而報告上看不出任何異狀。

# 判定的兩個值。比對前會 strip + upper，所以 log 那邊寫 Fail 或 FAIL 都收。
# 其他字（沒看過的判定）一律當成「讀不到」。
SECTION_VERDICT_PASS = "PASS"
SECTION_VERDICT_FAIL = "FAIL"

# 三段都沒有失敗時要判哪一段。整份 PASS 的 log 仍然要出一份報告，而額外資訊的
# 規則寫在測項頁上、屬於 main，所以預設是 main。
SECTION_DEFAULT = "main"

# --- log 自己講的判定 ----------------------------------------------------
#
# post **之後**有一個結果區塊，裡面有一行 [Test Pass ] / [Test Fail ]，由
# pps_log_utils.parse_test_result() 解出來，放在 doc["test_result"]。那個區塊是
# 靠判定那一行當錨點找的（往上往下各取最近的分隔線），不是數第幾條分隔線 ——
# post 之後還可能夾著 Dump register、Local log 之類的區塊，數量不固定。
#
# 這是 log 框架的規格，但它講的是**一整份**的成敗，不是某一段的 —— 所以它
# 不參與挑段落（拿它挑的話三段會得到同一個答案），只做兩件事：印在報告上、
# 和挑段落的結果互相對照。
#
# 對照不上時只警告、不改行為：兩邊問的是不同的問題（「這次測試過不過」與
# 「哪一段壞的」）。值得看一眼的是「log 說整份 FAIL，而三段都沒有失敗」——
# 那表示失敗的跡象在三段的判定和 ERR 都看不到，案例會拿 main 去判而結果
# 看起來正常。
WARN_ON_VERDICT_MISMATCH = True

# log 說 PASS 時，哪一種 verdict 算「過」。比對的是 test_result["verdict"]
# （pps_log_utils 把 log 裡的字轉成大寫之後的值）。
#
# 只列 PASS 而不是「不是 FAIL 就算過」：log 裡可能出現沒看過的判定（Abort
# 之類），而那種把它當成過，症狀是報告上寫著「通過」而測試其實沒跑完。
PASS_VERDICTS = ("PASS",)

# --- 吃現成的 log JSON ---------------------------------------------------
#
# --log-json 吃的是 log 子指令的 --json --text 產的那一份（也就是
# pps_log_utils.parse_text() 的回傳值，含每一段的原始行）。
#
# 這張清單是「最少要有哪些鍵」。少了就擋下來，而不是一路跑到「AI 什麼都沒抓
# 到」才出事 —— 那個症狀看起來像規則寫壞了，離成因很遠。
LOG_JSON_REQUIRED = ("schema_version", "source", "sections", "truncated_at")

# 吃進來的 schema_version 和現在這份 pps_log_utils 不一樣時要怎麼辦。
#
#   True   擋下來。
#   False  只警告，照跑。
#
# 預設只警告：版號累加的理由是「欄位增刪或改名」，而這支腳本只用 sections、
# source、truncated_at、test_result 這幾塊 —— 版號不同不表示這幾塊變了。擋下來
# 的代價是一份讀得動的 JSON 被拒絕，而那沒有替代路徑。
#
# 但一定要印 —— 版號不同而某一段讀不到的時候，那一行是唯一的線索。
STRICT_LOG_JSON_VERSION = False

# --facts 的 JSON 裡要帶 info 的哪幾組欄位。順序就是輸出的順序。
#
# 不是把 doc["info"] 整個倒出來：那邊的分組會隨 pps_log_utils 的規則表增減，
# 而這支腳本吐出去的 JSON 是給別人接的 —— 列出來的話，上游多一組欄位不會
# 無聲地改變這裡的輸出形狀。
#
# stage 是各段自己的判定（pre / main / post 各一個字串，加上最早失敗的那一段）。
# 它和 log 那一組不一樣：log 是**整次執行**的判定，stage 是一段一段的。舊版面
# 產的 JSON 沒有這一組，取不到時就是空的 dict —— 不會因此壞掉。
FACTS_INFO_GROUPS = ("log", "stage", "device", "pattern", "git_pattern")

# --- 值的來源檢查 --------------------------------------------------------

CHECK_VALUE_IN_LOG = True
CHECK_EVIDENCE_IS_LINE = True

# evidence 要落在這次判定的那一段裡。
#
# 判 main 的時候 prompt 送的是**整份** log（額外資訊的規則可能指到 front_info
# 那些欄位），所以光靠上面那一條「evidence 是 log 裡的完整一行」擋不住「引用了
# 別一段的行」—— 而那種錯答案在報告上看起來完全正常：案例對、句子通順、依據也
# 真的是 log 裡的一行，只是那一行屬於 post 而不是 main。
CHECK_EVIDENCE_IN_SECTION = True

# 比對時把連續空白視為一個空白。log 裡打了兩個空白、AI 回一個，不該算幻覺。
COLLAPSE_WHITESPACE_WHEN_CHECKING = True

# --- 案例欄位查表 --------------------------------------------------------

CHECK_ITEM_NAME = True

# ===========================================================================
# 欄位定義
#
# 注意 extracts 也分成兩組了：
#   AI_EXTRACT_SCHEMA  —— 要 AI 回的：item / value / conds
#   EXTRACT_KEYS       —— 最終輸出的：item / value / text
# text 由 _render_rows() 用樣板組出來，conds 不會出現在輸出裡。
# 一筆 AI 回的資料裡 conds 有幾個編號，就展開成幾筆輸出。
# ===========================================================================

AI_EXTRACT_SCHEMA = [
    ("item", "項目名稱", "這一筆是哪一條額外資訊，照抄該條規則的「項目名稱」，必須是清單裡定義過的名稱"),
    ("value", "取到的值", "從 log 裡取到的原文，必須真的出現在 log 裡；該條一次都沒命中時給空字串。"
                        "該條的「要取什麼」說要取兩個以上的值時，改回字串陣列，依它講的順序放"),
    ("conds", "成立的輸出條件編號", '陣列，放**全部**成立的輸出條件編號，字串形式，'
                                  '依編號由小到大，例如 ["1"] 或 ["1", "3"]；'
                                  '所有條件都不成立（或該條沒有輸出條件）時給 ["0"]；'
                                  '該條一次都沒命中而且沒有任何「沒命中」條件成立時給 ["X"]；'
                                  '"0" 與 "X" 只能單獨出現，不可以和別的編號放在一起；'
                                  '不可以給空陣列'),
]

AI_VERDICT_SCHEMA = [
    ("case_id", "案例編號", "命中的案例編號，例如 CASE-001，必須是案例清單裡定義過的編號；判不出來時給 UNKNOWN"),
    ("evidence", "判定依據", "支撐這一筆的那一行 log 原文，必須是 log 裡的完整一行，不要拼接、不要改字"),
]

AI_EXTRACT_KEYS = [key for key, _label, _note in AI_EXTRACT_SCHEMA]
AI_VERDICT_KEYS = [key for key, _label, _note in AI_VERDICT_SCHEMA]

# 最終輸出的鍵。
EXTRACT_KEYS = ["item", "value", "text"]
VERDICT_KEYS = ["case_id", "case_name", "root_cause", "action", "evidence"]

# conds 裡的兩個特殊值，只能單獨出現。
COND_DEFAULT = "0"      # 所有條件都不成立 → 用「輸出」那一句
COND_MISSING = "X"      # 沒命中，且沒有針對沒命中的條件 → 用「未找到：項目名稱」

# 沒命中時的句子樣板。<項目名稱> 會被換成該條規則的項目名稱。
#
# 預設不帶 <項目名稱>：貼用文字那一邊的 EXTRACT_ITEM 已經把項目名稱印在每一行
# 前面了（"* {item}: {text}"），這裡再放一次會變成「* 測試模式: 未找到：測試模
# 式」。要讓這句單獨被引用也看得懂，就填回 "未找到：<項目名稱>"。
MISSING_TEMPLATE = "未找到"

# 樣板裡被換成取到的值的那個佔位字串。
VALUE_PLACEHOLDER = "<取到的內容>"

# 一條規則要取兩個以上的值時（例如 K-006 的版本號 + JIRA key），AI 的 value 改回
# 字串陣列，樣板就用帶序號的佔位字串指定要插哪一段 —— <取到的內容1> 是第一段。
# 不帶序號的 <取到的內容> 在陣列的情形下等於第一段，所以單值規則完全不受影響。
VALUE_PLACEHOLDER_INDEXED = "<取到的內容%d>"

# 取到的是**一整個區段**（程式碼、暫存器傾印、設定檔那幾行）時用這一組佔位字
# 串。和 <取到的內容> 的差別只在排版：區段會被圍在程式碼框裡，框裡的每一行原樣
# 保留縮排、不加項目符號（第 4 步認同一組圍欄字串）。
#
# 寫法和 <取到的內容> 一樣：<區段1> 是第一段，不帶序號的 <區段> 等於第一段。
# 同一條規則可以兩種混用 —— 例如 "錯在 <取到的內容1>：<換行><區段2>"。
#
# 「要取什麼」要寫清楚是連換行一起取（見 samples/example_page.md 第九節）。值
# 多行照樣過得了「值必須出自 log」那一關：比對時兩邊的空白都會先收齊。
SECTION_PLACEHOLDER = "<區段>"
SECTION_PLACEHOLDER_INDEXED = "<區段%d>"

# 區段用什麼圍起來。這段文字最後是貼到 Jira 的 comment 上，所以用 Jira 的
# 程式碼巨集 —— **開頭和結尾都是 {code}**，Jira 沒有 {/code} 這種寫法（填了那
# 四個字會原樣印在票上）。
#
# 開頭想帶參數也行（{code:java}、{code:title=Dump}），結尾仍然是 {code}。要整段
# 不上色就兩邊都換成 {noformat}。
#
# **兩邊要一起改**：第 4 步也有同名的兩個設定，它靠它們認出哪幾
# 行在框裡（框裡的行不加項目符號、縮排留著）。
CODE_FENCE_OPEN = "{code}"
CODE_FENCE_CLOSE = "{code}"

# 一個區段最多帶幾個字元，超過就截斷並在框後面接一句 SECTION_CUT。
#
# **為什麼要有上限**：`<區段>` 取的是 log 裡的一整段（暫存器傾印、設定檔那幾
# 行），而那一段有多長由 log 決定，不是由規則決定 —— 一份 500 行的 dump 會整份
# 貼進票裡，把別的內容全部洗掉，而那個系統的畫面一次也只看得到幾十行。
#
# 前面那一段通常就夠判斷了（暫存器的前幾個、設定檔的前幾行），要全文的人看原始
# log —— 票上本來就有它的路徑。
#
# 800 是怎麼來的：一行暫存器傾印（兩個一行）約 38 個字元，所以
#
#   16 個暫存器 ＝  8 行 ≈ 312 字元
#   32 個暫存器 ＝ 16 行 ≈ 624 字元
#
# 800 讓 32 個暫存器的 dump **完整裝得下**，而那是 dump 的實際壞情況。設成 300
# 的話連最基本的 16 個都會被切掉尾巴 —— 等於幾乎每次都截斷，那個截斷提示就變成
# 噪音，失去「這次真的太長」的訊號意義。
#
# ⚠️ **這不是那條鏈上唯一的上限，也不是最緊的那一個。** 這支腳本不貼 Jira，它把
# 04_note.txt 交給 fa_helper.emit()，由那個系統貼上去 —— 而**那個 emit() 自己就
# 卡一個上限**。所以調大這個數字不保證票上就看得到那麼多。Jira Server/DC 的
# comment 內文是大型文字欄位，幾乎不會是綁住的那一個。
#
# 另外，這是**每一個區段各自**的上限，不是整份 note 的。一份 note 可以有好幾個
# 區段（好幾條規則，或一條規則「多筆處理＝全部列出」命中好幾次），最壞是
# N × SECTION_MAX_CHARS —— 總量目前沒有東西在擋。
#
# 0 或 None＝不截斷（改回以前的行為）。
SECTION_MAX_CHARS = 800

# 截斷之後接在**程式碼框後面**的那一句。可以用 {shown}、{total}、{rest} 三個數字。
#
# 擺在框外而不是框裡：框裡的每一行都是 log 的原文，塞一句我們自己寫的話進去，
# 看票的人會以為那也是 log 裡的內容。
#
# 設成 "" 就只截斷、不講 —— **不建議**：截掉的那一份看起來就只是一段「剛好到這
# 裡結束」的 dump，沒有人會知道後面還有東西。
SECTION_CUT = "（區段太長，以上是前 {shown} 字元，全文共 {total} 字元，請看原始 log）"

# 「輸出」那一格裡的換行記號。
#
# Confluence 的表格格子裡是可以按 shift+enter 換行的，但那個換行在這條路上活不
# 下來：收集腳本把格子裡的換行當成「第 1. 第 2. 段」的界線（_BREAK），而
# make_report 組 prompt 時又會把每個欄位收成一行（_one_line）—— 規則文字是
# 「一行一欄位」的格式，值裡有換行會被當成下一個欄位。所以換行要用一個**記號**
# 帶過來，由這裡換回真的換行。
#
# 記號寫成角括號的樣子，和那一格裡本來就有的 <取到的內容>、<項目名稱> 同一套 ——
# 填表的人不用學新東西。而且打錯是大聲壞的：寫成 <換行 > 的話那四個字會原樣印在
# 報告上，第一次就被看到，不像反斜線寫法是靜靜地不換行。
#
# **刻意不認 \n。** 反斜線在這裡是普通字元，因為輸出句子裡很可能有 Windows 路徑
# （D:\notes\temp 寫成 \n 就會從 D: 斷掉，而填表的人完全不會預期）。舊頁面還留著
# \n 的話程式會在 log 上提醒一行，見 OLD_BREAK_HINT。
#
# 換的是**樣板**，不是取到的值：值是 log 裡的原文，原封不動是它的要求（還要拿去
# 跟 log 比對）。設成 "" 就是整件事關掉，記號原樣印出來。
LINE_BREAK_MARK = "<換行>"

# 「輸出」裡還留著反斜線寫法時提醒的那一句。%(ident)s 是規則編號、
# %(mark)s 是現在的記號。
# 設成 "" 就不提醒。
OLD_BREAK_HINT = ('額外資訊 %(ident)s 的「輸出」裡有 \\n —— 那不再是換行，'
                  '會原樣印出來；現在的換行記號是 %(mark)s')

# value 回陣列時，最終輸出的 value 用這個把各段接起來 —— 輸出的 JSON 形狀不變
# （value 永遠是字串）。來源檢查則是各段分開拿去跟 log 對，不是對接好的字串。
MULTI_VALUE_JOIN = "、"

# ===========================================================================
# 規則文字的格式
#
# 這個檔案裡**沒有**任何一條額外資訊、也沒有任何一個案例 —— 判斷依據全部來自
# Confluence：第 2 步收成 JSON，rules_text_from_json()
# 再把它組成下面這種文字。讀不到那份 JSON 就直接失敗（見 load_rules）。
#
# **不留一份內建的規則當退路。** 讀不到就退回內建的那條路，生出來的是「看起來
# 完全正常的錯答案」：報告照排、欄位照填、判定也有，只有判斷依據是別人的，而報
# 告上唯一的線索是一行「規則來源」。缺規則該停下來，不該出一份。
#
# 組出來的那份文字是三件事的來源：
#   1. 送給 AI 的規則說明
#   2. item 的合法值清單（項目名稱）
#   3. **text 的句子樣板**（輸出清單裡的每一句）
# 所以要改句子，改的是 Confluence 上那一格，改完 prompt 與輸出一起變。
#
# 一條額外資訊組出來長這樣：
#
#     [額外資訊 K-001]
#     項目名稱：…
#     怎麼找：…
#     要取什麼：…
#     多筆處理：…
#     輸出條件：
#     1. 如果<條件>。
#     2. 如果<條件>。
#     輸出：
#     0. <所有條件都不成立時用的句子>
#     1. <條件 1 成立時用的句子>
#     2. <條件 2 成立時用的句子>
#
# 「輸出條件」與「輸出」是兩份各自編號的清單，靠編號配對。編號 0 保留給「所有
# 條件都不成立」，所以輸出清單一定要有 0，輸出條件裡則不可以出現 0。好處是一條
# 規則可能講出來的每一句話都排在同一個區塊裡，照編號一眼看完 —— 這些句子就是
# 最終輸出，看得清楚比什麼都重要。代價是編號要自己維護，所以載入時會檢查編號配
# 不配得起來（缺號、重號、跳號、多一句沒有條件的都會擋下），但**編號擺錯位置
# （該配 1 卻寫成 2）程式驗不出來** —— 那是語意，只有人看得出來。
#
# 沒有「輸出條件」的規則不會有清單，單行的 "輸出：<句子>" 就等於編號 0。
#
# 一個案例組出來長這樣。「案例名稱」、「根本原因」、「處理方式」三欄會被解析進
# CASE_TABLE，最終輸出直接用 Confluence 上的原文，AI 不經手：
#
#     [案例 CASE-001]
#     案例名稱：…
#     判定條件：…
#     根本原因：…
#     處理方式：…
#
# SINGLE_VERDICT 開著時，**案例清單的順序就是優先順序** —— 一份 log 同時踩到好
# 幾個案例（例如既有 Test Case Fail 又有 timed out）時，AI 要挑先定義的那一個。
# 那個順序來自 Confluence 表格的列序，所以「最該先處理的排前面」是頁面上的事，
# 不是這裡的事。判定條件寫得越不重疊，這個優先順序就越少派上用場。
# ===========================================================================


UNKNOWN_CASE_ID = "UNKNOWN"
UNKNOWN_CASE = {
    "case_name": "無法判定",
    "root_cause": "無法判定",
    "action": "請人工檢視這份 log",
}

# 案例清單是**空的**時候，報告上那一筆判定寫什麼。**哪一份清單都算**：階段頁
# （Pre-process／Post-process）的，和測項頁那四層的 cases，處置一樣。
#
# 清單空著**不算錯誤**：Confluence 上那些頁可能還沒寫。這一支照跑完，因為額外
# 資訊、判定段落、整次的判定、執行時間、device／pattern 那十幾格欄位都還是有用
# 的 —— 為了缺一份案例清單把它們全部丟掉不划算，而使用者要的常常正是那些。
#
# 判定那一半**不問 AI**：prompt 裡那句話是「只能從案例清單裡選」，清單是空的就
# 沒有東西可選，問了也只會逼它回 UNKNOWN 或自己編一個。所以案例清單空著、而額外
# 資訊還有的時候，送出去的是只做「第一件事」的那份 prompt
# （PROMPT_TEMPLATE_EXTRACTS_ONLY），verdict 這一筆由程式填。兩份清單都空的時候
# 連 AI 都不呼叫。
#
# **「是什麼事」要寫在 root_cause 裡**，因為 第 4 步預設只印
# root_cause 與 action 這兩行（case_name 與 evidence 預設關著）—— 只寫在
# case_name 裡的話，貼進票裡的那一段會變成兩行空話。
#
# action 刻意只寫「請人工檢視這份 log」，不叫人去補 Confluence：看票的人和維護
# 那幾頁的人常常不是同一個，而那一句對看票的人來說不是他能做的事。「要去補那
# 一頁」是維護的人要知道的事，而他看的是 NO_CASES_WHY 那一行警告（跑的時候印在
# stderr 上，話講得比這裡細）—— 不必再占掉貼進票裡的那兩行。
NO_CASES_CASE_ID = "NO-CASES"
NO_CASES_CASE = {
    "case_name": "找不到案例清單",
    "root_cause": "找不到案例清單，無法判定",
    "action": "請人工檢視這份 log",
}


AI_FAILED_CASE_ID = "AI-FAILED"
AI_FAILED_CASE = {
    "case_name": "AI 分析失敗",
    "root_cause": "AI 服務沒有回應，這次沒有判定案例，也沒有擷取額外資訊",
    "action": "請人工檢視這份 log",
}

MISSING_RULE_ON = ('如果某一條額外資訊在 log 裡一次都沒命中，仍要輸出一筆：item 是該條的項目名稱，'
                   'value 是空字串，conds 的給法是——該條的「輸出條件」裡有針對「沒命中」的條件成立時'
                   '放那些條件的編號，否則給 ["X"]。')
MISSING_RULE_OFF = "如果某一條額外資訊在 log 裡一次都沒命中，就不要為它輸出任何一筆。"

# 「evidence 整行照抄」那一句後面的括號，依 PROMPT_LINE_PREFIX 換。
#
# 這一句**一定要跟著剝法走**：prompt 裡的 log 已經沒有時間戳了，規則卻還寫著
# 「含時間戳」的話，AI 會照話去補一個回來 —— 然後 _check_evidence_is_line() 比
# 不到、重問、再補一次，重問次數用完還是失敗。而那個錯誤訊息講的是「evidence
# 不是 log 裡的完整一行」，離成因（prompt 裡兩句話互相矛盾）很遠。
#
# "none" 那一則連「訊息等級」也要講：只說「時間戳拿掉了」的話，AI 會把
# `[  MSG    ]` 當成還在，然後補一個它以為的等級上去。
EVIDENCE_VERBATIM = {
    "full": "含時間戳",
    # 這裡不寫死 `[  MSG    ]` 的寬度：level 是補到固定寬度的，而那個寬度由
    # log 自己決定。寫死一個的話，AI 會照它去湊，然後補出一行寬度對不上的
    # evidence，比不到原文。
    "level": "含行首那個方括號裡的訊息等級。"
             "下面的 log **已經把時間戳拿掉了**，不要自己補回去",
    "none": "下面的 log **已經把行首的時間戳與訊息等級都拿掉了**，"
            "照它現在的樣子抄，不要自己補回去",
}

# verdict 的筆數規則，依 SINGLE_VERDICT 換。編號要和 PROMPT_TEMPLATE 裡的位置對上。
VERDICT_COUNT_RULE_SINGLE = (
    "1. 只能從「案例清單」裡選，不可以自己發明案例，也不要把不符合的硬湊進來。"
    "**verdict 只准回一筆**，挑最符合的那一個案例 —— 就算有好幾個案例的判定條件都成立，"
    "還是只回一筆，不要回兩筆、不要把兩個案例併成一筆、不要自己折衷挑一個清單外的。"
    "好幾個都成立時，以「案例清單」裡**先定義的**那一個為準（清單的順序就是優先順序）。"
    "回超過一筆會被擋下來、要求你重答。")
VERDICT_COUNT_RULE_MULTI = (
    "1. 只能從「案例清單」裡選，不可以自己發明案例。符合幾個案例就輸出幾筆，"
    "不要勉強只挑一個，也不要把不符合的硬湊進來。")

VERDICT_ORDER_RULE_SINGLE = "6. verdict 就那一筆，沒有排序的問題。"
VERDICT_ORDER_RULE_MULTI = "6. verdict 的排序：照各筆 evidence 在 log 裡出現的先後。"


# 判 main 時 prompt 送的不只 main 那一段時，要明講「判定只能用哪幾行」。
# 判 pre／post 時送的就只有那一段，所以不必（送什麼就是範圍）。
SECTION_RULE = """0. 這份 log 由 pre-process／main-process／post-process 三段組成，而這次要判定的是 **{name}** 那一段，也就是第 {first} 到 {last} 行。判定與 evidence 都只能出自那個範圍 —— 其他行只是給上面「擷取額外資訊」用的，不要拿來判定案例。
"""
# 送進去的就只有那一段時用這一句。講「其他行不要拿來判定」反而像在說還有別的
# 行可以看 —— 而 prompt 裡一行都沒有，那會讓 AI 去找它看不到的東西。
SECTION_RULE_ONLY = """0. 下面這份 log 只有 **{name}** 那一段（它在整份 log 裡是第 {first} 到 {last} 行）。判定與 evidence 都出自它。
"""

SECTION_RULE_NONE = ""

PROMPT_TEMPLATE = """你是一個 log 分析助手。請對下面這份 log 做兩件事：擷取額外資訊、判定所屬案例。

第一件事 —— 擷取額外資訊，結果放進 extracts：
「額外資訊清單」裡每一條都有「項目名稱」、「怎麼找」、「要取什麼」、「多筆處理」、「輸出」這幾個欄位，有些還有編了號的「輸出條件」，請嚴格照著做：
1. 先照「怎麼找」在 log 裡定位。
2. 再照「要取什麼」描述的起點與終點取值 —— 界線以那一條寫的為準，不要自己擴大或縮小範圍。
3. 取到的內容必須是 log 裡**真實存在**的原文，原樣保留大小寫（前後空白去掉），不要翻譯、不要改寫、不要自行補字或補單位。你回的值會被拿去跟 log 原文比對，比不到就算你答錯、會要求你重答。log 裡沒有的內容就不要回，寧可留空字串。一條規則的「要取什麼」說要取兩個以上的值時，value 改回字串陣列，依它講的順序放，每一段都會分開拿去跟 log 比對。
4. 「多筆處理」寫「只取第一個」的，命中幾次都只輸出一筆，取 log 裡第一次出現的那一個；寫「全部列出」的，命中幾次就輸出幾筆，依在 log 裡出現的順序。
5. **不要自己寫句子。** 句子由程式照規則裡的樣板組，你只要回「哪幾條成立」的編號，放進 conds 陣列：
   a. 該條有「輸出條件」時，**每一條都要判斷過**，把所有成立的編號都放進 conds，不要只回第一個、不要因為前面已經成立就跳過後面。條件可能是在講取到的值，也可能是在講整份 log 裡有沒有某個字串，兩種都要照字面判斷，不要自己加條件也不要自己放寬。
   b. 所有條件都不成立（或該條沒有「輸出條件」）時，conds 給 ["{cond_default}"] —— 句子就用該條「輸出」裡編號 {cond_default} 那一句。**不要因為沒有條件成立就不輸出這一筆，也不要挑一個最接近的編號湊上去，更不要自己改寫編號 {cond_default} 那一句。**
   c. 該條一次都沒命中，而且沒有任何針對「沒命中」的條件成立時，conds 給 ["{cond_missing}"]。
   d. "{cond_default}" 與 "{cond_missing}" 都只能單獨出現 —— 有任何一條編號成立時，就不要再放這兩個。conds 不可以是空陣列。
6. extracts 的每一筆是一個物件，只有這 {extract_count} 個鍵，不要多也不要少：
{extract_key_doc}
   其中 item 只能是這幾個名稱之一：{item_names}
7. extracts 的排序：照「額外資訊清單」的條目順序，同一條的多筆連在一起、依 log 出現順序。同一個取到的值不要拆成好幾筆 —— 多個條件成立就放在同一筆的 conds 裡，程式會自己展開成多句。
{missing_rule}
不要輸出清單裡沒有的項目，也不要自己推論 log 裡沒寫的事情。

第二件事 —— 判定所屬案例，結果放進 verdict：
{section_rule}{verdict_count_rule}
2. 同一個案例在 log 裡命中多次時，合併成一筆，evidence 放第一次命中的那一行。
3. verdict 的每一筆是一個物件，**只有這 {ai_verdict_count} 個鍵**，不要多也不要少：
{ai_verdict_key_doc}
   case_id 只能是這幾個編號之一：{case_ids}
4. **不要回案例名稱、根本原因、處理方式。** 那三項由程式自己照案例清單填，你回了也會被忽略，而且會被當成格式錯誤要求重答。你只要選對 case_id。
5. evidence 必須是 log 裡的完整一行，整行照抄（{evidence_verbatim}），不要只回片段、不要把兩行拼在一起、不要改任何字。同樣會被拿去跟 log 比對。
{verdict_order_rule}
7. 如果沒有任何案例符合，verdict 就只輸出這一筆：{unknown_row}

共同規則：
只輸出一個 JSON 物件，最外層只有 extracts 與 verdict 兩個鍵，兩者的值都是物件陣列。
前後不要加任何說明文字、不要加 markdown 圍欄。所有值都必須是字串，不要用 null 或數字。

=== 額外資訊清單 ===
{extracts}

=== 案例清單 ===
{cases}

=== 輸出範例（形狀參考，內容請照這份 log 實際填） ===
{example}

{example_note}

=== 要分析的 log ===
{log}
"""

# 階段頁（Pre-process／Post-process）的規則集**只有案例清單** —— 那兩頁上沒有
# 「額外資訊」表，而額外資訊的規則寫在測項頁上、屬於 main。所以 prompt 只剩
# 「第二件事」。
#
# 寫成另一份完整的樣板，而不是把上面那一份拆成可組裝的區塊：樣板是人手改的，
# 拆成區塊之後「改了共用的那一段、順手改壞另一條路」的症狀只會在 pre／post
# 失敗的 log 上出現，不會在平常跑的那幾份上出現。兩份完整的樣板上下相鄰，
# 要比對措辭一眼看得出來。
PROMPT_TEMPLATE_CASES_ONLY = """你是一個 log 分析助手。下面這一段是一次測試的 {name} 階段（整份 log 的第 {first} 到 {last} 行）。請依「案例清單」判定它屬於哪一個案例。

{verdict_count_rule}
2. 同一個案例在這一段裡命中多次時，合併成一筆，evidence 放第一次命中的那一行。
3. verdict 的每一筆是一個物件，**只有這 {ai_verdict_count} 個鍵**，不要多也不要少：
{ai_verdict_key_doc}
   case_id 只能是這幾個編號之一：{case_ids}
4. **不要回案例名稱、根本原因、處理方式。** 那三項由程式自己照案例清單填，你回了也會被忽略，而且會被當成格式錯誤要求重答。你只要選對 case_id。
5. evidence 必須是下面那一段 log 裡的完整一行，整行照抄（{evidence_verbatim}），不要只回片段、不要把兩行拼在一起、不要改任何字。它會被拿去跟原文比對，比不到就算你答錯、會要求你重答。
{verdict_order_rule}
7. 如果沒有任何案例符合，verdict 就只輸出這一筆：{unknown_row}

共同規則：
只輸出一個 JSON 物件，最外層只有 extracts 與 verdict 兩個鍵。**extracts 一律給空陣列 []** —— 這個階段沒有要擷取的額外資訊。
前後不要加任何說明文字、不要加 markdown 圍欄。所有值都必須是字串，不要用 null 或數字。

=== 案例清單 ===
{cases}

=== 輸出範例（形狀參考，內容請照這一段實際填） ===
{example}

=== 要分析的 {name} 段 ===
{log}
"""

# 案例清單是空的（Confluence 上那幾頁還沒寫案例）而額外資訊還有的時候用這一份：
# prompt 只剩「第一件事」。判定那一筆不問 AI，由程式填 NO_CASES_CASE。
#
# 為什麼不乾脆照原樣送：那樣「第二件事」會帶著一份空的案例清單和一句「case_id
# 只能是這幾個編號之一：UNKNOWN」，而 AI 面對空清單會自己編一個編號 —— 那會在
# _check_names_are_defined() 被擋下，變成重問到用完還是失敗，而訊息講的是
# 「case_id 不是已定義的案例編號」，離成因很遠。和 PROMPT_TEMPLATE_CASES_ONLY
# 同一個道理，只是反過來。
#
# 同樣寫成一份完整的樣板，不把 PROMPT_TEMPLATE 拆成可組裝的區塊 —— 三份完整的
# 樣板上下相鄰，要比對措辭一眼看得出來。
PROMPT_TEMPLATE_EXTRACTS_ONLY = """你是一個 log 分析助手。請對下面這份 log 做一件事：擷取額外資訊。

「額外資訊清單」裡每一條都有「項目名稱」、「怎麼找」、「要取什麼」、「多筆處理」、「輸出」這幾個欄位，有些還有編了號的「輸出條件」，請嚴格照著做：
1. 先照「怎麼找」在 log 裡定位。
2. 再照「要取什麼」描述的起點與終點取值 —— 界線以那一條寫的為準，不要自己擴大或縮小範圍。
3. 取到的內容必須是 log 裡**真實存在**的原文，原樣保留大小寫（前後空白去掉），不要翻譯、不要改寫、不要自行補字或補單位。你回的值會被拿去跟 log 原文比對，比不到就算你答錯、會要求你重答。log 裡沒有的內容就不要回，寧可留空字串。一條規則的「要取什麼」說要取兩個以上的值時，value 改回字串陣列，依它講的順序放，每一段都會分開拿去跟 log 比對。
4. 「多筆處理」寫「只取第一個」的，命中幾次都只輸出一筆，取 log 裡第一次出現的那一個；寫「全部列出」的，命中幾次就輸出幾筆，依在 log 裡出現的順序。
5. **不要自己寫句子。** 句子由程式照規則裡的樣板組，你只要回「哪幾條成立」的編號，放進 conds 陣列：
   a. 該條有「輸出條件」時，**每一條都要判斷過**，把所有成立的編號都放進 conds，不要只回第一個、不要因為前面已經成立就跳過後面。條件可能是在講取到的值，也可能是在講整份 log 裡有沒有某個字串，兩種都要照字面判斷，不要自己加條件也不要自己放寬。
   b. 所有條件都不成立（或該條沒有「輸出條件」）時，conds 給 ["{cond_default}"] —— 句子就用該條「輸出」裡編號 {cond_default} 那一句。**不要因為沒有條件成立就不輸出這一筆，也不要挑一個最接近的編號湊上去，更不要自己改寫編號 {cond_default} 那一句。**
   c. 該條一次都沒命中，而且沒有任何針對「沒命中」的條件成立時，conds 給 ["{cond_missing}"]。
   d. "{cond_default}" 與 "{cond_missing}" 都只能單獨出現 —— 有任何一條編號成立時，就不要再放這兩個。conds 不可以是空陣列。
6. extracts 的每一筆是一個物件，只有這 {extract_count} 個鍵，不要多也不要少：
{extract_key_doc}
   其中 item 只能是這幾個名稱之一：{item_names}
7. extracts 的排序：照「額外資訊清單」的條目順序，同一條的多筆連在一起、依 log 出現順序。同一個取到的值不要拆成好幾筆 —— 多個條件成立就放在同一筆的 conds 裡，程式會自己展開成多句。
{missing_rule}
不要輸出清單裡沒有的項目，也不要自己推論 log 裡沒寫的事情。

共同規則：
只輸出一個 JSON 物件，最外層只有 extracts 與 verdict 兩個鍵。**verdict 一律給空陣列 []** —— 這一次沒有案例清單可以對，判定那一半由程式自己填，你不用（也不可以）選案例。
前後不要加任何說明文字、不要加 markdown 圍欄。所有值都必須是字串，不要用 null 或數字。

=== 額外資訊清單 ===
{extracts}

=== 輸出範例（形狀參考，內容請照這份 log 實際填） ===
{example}

{example_note}

=== 要分析的 log ===
{log}
"""

# ===========================================================================
# 輸出範例。**由實際載入的規則組出來**（render_example()），不是寫死的一份。
#
# 寫死的那一份會列到這份規則集裡根本不存在的項目名稱，也會給某一條規則用不到
# 的條件編號 —— 例如清單裡只有三條、都沒有「輸出條件」，範例卻示範了一筆
# item 是「失敗的測項」、一筆 conds 是 ["1"]。範例和清單打架時 AI 照的是範例，
# 於是回來的 item 不在清單裡、conds 不是合法編號，被擋下、重問，重問用完就整
# 次失敗；就算沒失敗，看起來也像「AI 不照規則走」。組出來的範例永遠一致。
#
# 範例裡的值一律用佔位字串。寫成看起來像真值的字（"debug mode"）會被 AI 照抄
# 進 value，然後在「值必須出自 log」那一關被擋下 —— 同樣是一次沒必要的重問。
# ===========================================================================

# 「多筆處理」寫了這四個字的規則，範例給兩筆。
ALL_MATCHES_PHRASE = "全部列出"

EXAMPLE_VALUE = "（照抄 log 裡取到的原文）"
EXAMPLE_VALUE_MORE = "（同一條命中的下一個，照抄原文）"
EXAMPLE_EVIDENCE = "（log 裡的完整一行，整行照抄）"
EXAMPLE_EVIDENCE_SECTION = "（這一段裡的完整一行，整行照抄）"

# 範例每一筆的 conds 都寫編號 0（所有輸出條件都不成立）：那是最常見的情形，
# 也是最容易被 AI 自己改掉的那一種。範例只能示範一種，所以底下這一句把
# 「實際要照哪幾條成立來放」補完。
EXAMPLE_NOTE = ('範例裡每一筆的 conds 都寫成 ["%s"]，那只是「這一條的輸出條件'
                '一條都不成立」時的樣子 —— 實際上有哪幾條成立就放哪幾個編號，'
                '一條都不成立才給 ["%s"]。範例裡的值是佔位字串，請換成 log 裡'
                '真正取到的原文。')

# ===========================================================================
# summary：最後印在畫面上給人看的那一段字。
#
# 要改版面、改措辭、改要顯示哪些欄位，**只改下面這幾個字串就好**，
# render_summary() 不用動。大括號 {xxx} 是佔位字串，會被換成實際內容；
# 要印出大括號本身請寫成 {{ 與 }}。打錯佔位字串不會壞掉，錯誤訊息會指出
# 哪個樣板錯、可用的有哪些。
#
# 每個樣板可以用的佔位字串：
#
#   SUMMARY_TEMPLATE        {title} {log_name} {rules_source} {section}
#                           {notes} {extract_block} {extract_count}
#                           {verdict_count} {extracts} {verdict}
#   SUMMARY_EXTRACT_BLOCK   {extract_count} {extracts}
#   SUMMARY_SECTION         {name} {first} {last} {why}
#   SUMMARY_EXTRACT_LINE    {index} {item} {value} {text}
#   SUMMARY_VERDICT_BLOCK   {index} {case_id} {case_name} {root_cause}
#                           {action} {evidence}
#
# 不想顯示某一段，就把它從 SUMMARY_TEMPLATE 裡刪掉；佔位字串用不到不會報錯。
# ===========================================================================

SUMMARY_TITLE = "log 分析結果"

SUMMARY_TEMPLATE = """{title}（{log_name}）
規則來源：{rules_source}
測試結果：{test_result}
判定段落：{section}
{notes}{extract_block}
[判定案例] {verdict_count} 筆
{verdict}"""

# 額外資訊那一區。判 pre／post 時整區不出現 —— 那兩頁上沒有額外資訊表，印一個
# 「0 筆（無）」會讓人以為規則收漏了，而實際上那是設計。
SUMMARY_EXTRACT_BLOCK = """
[額外資訊] {extract_count} 筆
{extracts}
"""
SUMMARY_EXTRACT_BLOCK_NONE = ""

# 「判定段落」那一行印什麼。{name} 是段落名稱，{first}／{last} 是它在整份 log
# 裡的行號（從 1 開始的閉區間，和編輯器、grep -n 對得起來），{why} 是為什麼選
# 到它 —— 自動判斷選錯段落時，那句話是唯一看得出成因的地方。
SUMMARY_SECTION = "{name}（第 {first}–{last} 行，{why}）"

# 切不出段落時那一行印什麼（log 裡一個階段標記都找不到）。不印空白 —— 空白會被
# 讀成「沒有這個欄位」，而實際上是這份 log 的版面對不上。
SUMMARY_SECTION_NONE = "（沒有切段）"

# 「測試結果」那一行印什麼 —— log 自己講的整次判定（post 之後那個結果區塊）。
#
# 這一行放在「判定段落」上面是故意的：讀報告的人第一個想知道的是「這次過不
# 過」，而那是 log 直接講的事實；案例判定是推論，排在事實後面。
SUMMARY_TEST_RESULT = "{verdict}（執行 {duration}，{start_time} → {end_time}）"

# 找不到結果區塊時那一行印什麼。不印空白 —— 空白看起來像「通過」。
SUMMARY_TEST_RESULT_NONE = "（log 裡沒有結果區塊，看不到整次的判定）"

# 有判定但算不出時長（時間那一行的格式和 pps_log_utils.TIME_FORMAT 對不上）。
SUMMARY_TEST_RESULT_NO_TIME = "{verdict}（執行時間算不出來）"

# 有結果區塊、但判定那幾個字是空的時候，{verdict} 用這句。極少見（log 的結果區塊
# 在那裡，但 PASS／FAIL 那幾個字讀不出來），不印空白是同一個理由。
SUMMARY_TEST_RESULT_NO_VERDICT = "（找不到）"

# Confluence 上「測項說明」那一段。一份就印一份，沒有就整個區塊不出現 ——
# 空標題比沒標題更讓人以為漏了東西。
SUMMARY_NOTE_BLOCK = """
[測項說明]
{notes}
"""

SUMMARY_NOTE_INDENT = "  "

# 只有**兩份以上**的時候才標來源。一份的時候標了只是雜訊 —— 整份報告就是在講
# 那一個測項；兩份以上不標才是問題，因為「這段在講哪個測項」會沒有答案。
SUMMARY_NOTE_SOURCE = "  〔{path}〕"

# 額外資訊每一筆一行。想連原始取到的值一起看，改成：
#   "  {index}. {text}    （{item}：{value}）"
SUMMARY_EXTRACT_LINE = "  {index}. {text}"

# 一筆的句子自己帶了換行時（「輸出」那一格寫了 <換行>，見 LINE_BREAK_MARK），
# 第二行之後縮這麼多 —— 不縮的話第二行會貼在行首，在終端機上看起來像另一個區塊的
# 標頭。寬度對著 "  1. " 排。往別處貼的那一份（第 4 步）不受這個
# 影響，那邊的版面在那支的設定區。
SUMMARY_EXTRACT_INDENT = "     "

# 每個案例一個區塊。欄位不想全印就把那幾行刪掉。
SUMMARY_VERDICT_BLOCK = """  {index}. {case_id} {case_name}
     根本原因：{root_cause}
     處理方式：{action}
     判定依據：{evidence}"""

# 案例區塊之間用什麼隔開。
SUMMARY_VERDICT_SEPARATOR = "\n"

# 一筆都沒有時，那一段印什麼。
SUMMARY_EMPTY = "  （無）"

# 額外資訊沒找到時，{value} 要印什麼（{text} 不受影響，那是樣板組的）。
SUMMARY_EMPTY_VALUE = "（沒找到）"

# ===========================================================================


# ---------------------------------------------------------------------------
# 解析自己的區塊格式
#
# 解析的是我們自己寫的 "[標頭]" 與 "欄位：值"，不是 log 內容 —— log 的判斷一律
# 交給 AI。這裡只是讓程式和 AI 讀同一份文字，案例表與句子樣板不必另外維護。
# ---------------------------------------------------------------------------

_EXTRACT_HEADER = "[額外資訊 "
_CASE_HEADER = "[案例 "
_COND_HEADER = "輸出條件："
_OUTPUT_FIELD = "輸出："
_ITEM_FIELD = "項目名稱："
_MULTI_FIELD = "多筆處理："


def _split_numbered(line):
    """把 "3. 某某某" 切成 (3, "某某某")。不是這個形狀就回 (None, None)。"""
    head, sep, rest = line.partition(".")
    if sep and head.isdigit():
        return int(head), rest.strip()
    return None, None


def _pair_by_number(rule):
    """把條件清單與輸出清單按編號配起來，填進 conds 與 default。

    編號是人手維護的，所以這裡把能驗的都驗掉：0 的歸屬、連號、有條件沒句子、
    有句子沒條件、空句子。驗不了的只有一種 —— 編號擺錯位置（該配 1 卻寫成 2），
    那會得到一句格式完美但意思不對的話，只有人看得出來。
    """
    ident = rule["ident"]
    conditions = rule.pop("conditions")
    outputs = rule.pop("outputs")

    if 0 in conditions:
        raise ValueError("額外資訊 %s 的輸出條件不可以用編號 0，"
                         "0 是保留給「所有條件都不成立」的" % ident)

    numbers = sorted(conditions)
    if numbers != list(range(1, len(numbers) + 1)):
        raise ValueError("額外資訊 %s 的輸出條件編號要從 1 連號編到 %d，現在是：%s"
                         % (ident, len(numbers),
                            "、".join(str(number) for number in numbers)))

    if not outputs.get(0):
        raise ValueError("額外資訊 %s 的輸出少了編號 0（所有條件都不成立時用的那一句）；"
                         "沒有輸出條件的規則可以直接單行寫「輸出：<句子>」" % ident)

    missing = [number for number in numbers if not outputs.get(number)]
    if missing:
        raise ValueError("額外資訊 %s 的輸出少了編號 %s；"
                         "每一條輸出條件都要有一句同編號的輸出"
                         % (ident, "、".join(str(number) for number in missing)))

    extra = [number for number in sorted(outputs)
             if number != 0 and number not in conditions]
    if extra:
        raise ValueError("額外資訊 %s 的輸出有編號 %s，但沒有同編號的輸出條件"
                         % (ident, "、".join(str(number) for number in extra)))

    rule["conds"] = [{"condition": conditions[number],
                      "template": outputs[number]} for number in numbers]
    rule["default"] = outputs[0]


def _warn_old_break(rule):
    """「輸出」裡還留著 \\n 就提醒一行。見 OLD_BREAK_HINT。

    只提醒、不改內容：那兩個字也可能真的就是要印出來的（Windows 路徑、C 的字
    串）。擋下來的話，一句本來印得出來的話會變成整次失敗。
    """
    if not OLD_BREAK_HINT:
        return
    texts = [rule["default"]] + [cond["template"] for cond in rule["conds"]]
    if any("\\n" in one for one in texts):
        logger.warn(OLD_BREAK_HINT % {"ident": rule["ident"],
                                      "mark": LINE_BREAK_MARK})


def _parse_extract_rules():
    """把 EXTRACTS 解析成 [{ident, item, conds, default}, ...]。

    「輸出條件」與「輸出」是兩份各自編號的清單，靠編號配對 —— 配對與檢查都在
    _pair_by_number()。conds 依編號 1..N 排好，所以 conds[N-1] 就是編號 N；
    default 是編號 0 那一句。
    """
    rules = []
    current = None
    section = None              # None／"conds"／"outputs"

    for raw in EXTRACTS.splitlines():
        line = raw.strip()

        if line.startswith(_EXTRACT_HEADER) and line.endswith("]"):
            current = {"ident": line[len(_EXTRACT_HEADER):-1].strip(),
                       "item": "", "multiple": "",
                       "conditions": {}, "outputs": {}}
            rules.append(current)
            section = None
            continue

        if current is None or not line:
            continue

        if line == _COND_HEADER:            # "輸出條件：" 底下是編號清單
            section = "conds"
            continue

        if line == _OUTPUT_FIELD:           # "輸出：" 單獨一行，底下是編號清單
            section = "outputs"
            continue

        if section is not None:
            number, text = _split_numbered(line)
            if number is not None:
                bucket = (current["conditions"] if section == "conds"
                          else current["outputs"])
                if number in bucket:
                    raise ValueError(
                        "額外資訊 %s 的%s有重複的編號 %d"
                        % (current["ident"],
                           "輸出條件" if section == "conds" else "輸出", number))
                if not text:
                    raise ValueError(
                        "額外資訊 %s 的%s編號 %d 後面沒有內容"
                        % (current["ident"],
                           "輸出條件" if section == "conds" else "輸出", number))
                bucket[number] = text
                continue
            # 清單裡冒出不帶編號的行 —— 當成清單結束，回去當一般欄位處理。
            section = None

        if line.startswith(_ITEM_FIELD):
            current["item"] = line[len(_ITEM_FIELD):].strip()
        elif line.startswith(_MULTI_FIELD):
            # 只有輸出範例用得到（「全部列出」的規則要示範兩筆）。這一欄的
            # 內容本身是給 AI 看的，照原樣送出去；除了這一件事，程式不讀它。
            current["multiple"] = line[len(_MULTI_FIELD):].strip()
        elif line.startswith(_OUTPUT_FIELD):
            # 單行寫法 "輸出：<句子>"，等於編號 0。
            current["outputs"][0] = line[len(_OUTPUT_FIELD):].strip()

    for rule in rules:
        if not rule["item"]:
            raise ValueError("額外資訊 %s 沒有「項目名稱」" % rule["ident"])
        _pair_by_number(rule)
        _warn_old_break(rule)

    items = [rule["item"] for rule in rules]
    duplicated = [name for name in items if items.count(name) > 1]
    if duplicated:
        raise ValueError("項目名稱重複：%s" % "、".join(sorted(set(duplicated))))
    if not rules and EXTRACTS.strip():
        # EXTRACTS **本身是空的**時候不算錯：階段頁（Pre-process／Post-process）
        # 上只有案例清單，沒有額外資訊表，所以那條路上一條規則都沒有是正常的。
        # 有內容卻一條都沒解析到才是格式壞了，而那個要大聲報 —— 不報的話，
        # 症狀是 AI 收到一份空清單然後自己發明項目名稱。
        raise ValueError("EXTRACTS 裡一條規則都沒解析到，檢查區塊格式")

    return rules


def _parse_case_table():
    """從 CASES 解析出 {case_id: {case_name, root_cause, action}}。"""
    table = {}
    fields = None
    case_id = None

    for raw in CASES.splitlines():
        line = raw.strip()
        if line.startswith(_CASE_HEADER) and line.endswith("]"):
            case_id = line[len(_CASE_HEADER):-1].strip()
            if case_id in table:
                raise ValueError("案例編號重複：%s" % case_id)
            fields = {}
            table[case_id] = fields
            continue
        if fields is None or "：" not in line:
            continue
        key, _, value = line.partition("：")
        fields.setdefault(key.strip(), value.strip())

    result = {}
    for case_id, fields in table.items():
        missing = [name for name in ("案例名稱", "根本原因", "處理方式")
                   if name not in fields]
        if missing:
            raise ValueError("案例 %s 缺少欄位：%s" % (case_id, "、".join(missing)))
        result[case_id] = {
            "case_name": fields["案例名稱"],
            "root_cause": fields["根本原因"],
            "action": fields["處理方式"],
        }

    if not result and not NO_CASES_WHY:
        # NO_CASES_WHY 有值時，空的是**已知而且允許**的：Confluence 上那份清單
        # 還沒寫，上游（_phase_cases() 或 rules_text_from_json()）已經把理由記
        # 下來了。這裡還拋的話，那個理由永遠傳不出去，使用者看到的會是「檢查
        # 區塊格式」—— 指向一個根本沒有問題的地方。
        raise ValueError("CASES 裡一個案例都沒解析到，檢查區塊格式")
    return result


# ---------------------------------------------------------------------------
# JSON → 規則文字
#
# 組出來的文字就是現行規則（EXTRACTS／CASES）本身 —— 這一支唯一的規則來源。
# 格式見上面「規則文字的格式」那一節；解析、檢查與樣板查找都走同一套程式碼，
# 所以 Confluence 上的規則享有和那份格式說明一樣的把關。欄位對照見檔頭。
# ---------------------------------------------------------------------------

# JSON 的鍵 → 規則文字的欄位名稱。順序就是寫出來的順序。
_EXTRACT_FIELD_ORDER = (
    ("item", "項目名稱"),
    ("how", "怎麼找"),
    ("what", "要取什麼"),
    ("multiple", "多筆處理"),
)
_CASE_FIELD_ORDER = (
    ("name", "案例名稱"),
    ("match", "判定條件"),
    ("root_cause", "根本原因"),
    ("action", "處理方式"),
)


def _one_line(value):
    """欄位值收成一行。

    規則文字是一行一欄位的格式，值裡有換行會被當成下一個欄位（或直接被忽略），
    所以在組字串的時候就收掉 —— 比解析時才發現好查。
    """
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return " ".join(value.split())


def _extract_block(rule, where):
    """一條額外資訊 → "[額外資訊 K-001] …" 區塊。"""
    ident = _one_line(rule.get("id")) or "?"
    lines = ["[額外資訊 %s]" % ident]

    for key, label in _EXTRACT_FIELD_ORDER:
        value = _one_line(rule.get(key))
        if not value and key != "item":
            # 項目名稱缺了下面的解析會擋；其餘三欄缺了只是 AI 少了線索，
            # 不該整批失敗，但要讓人看得到。
            logger.warn("%s 的 %s 沒有「%s」" % (where, ident, label))
            continue
        lines.append("%s：%s" % (label, value))

    conds = rule.get("conds") or []
    default = _one_line(rule.get("default_output"))

    if not conds:
        # 沒有條件：單行寫法，等於編號 0。
        lines.append("%s%s" % (_OUTPUT_FIELD, default))
        return "\n".join(lines)

    lines.append(_COND_HEADER)
    for number, cond in enumerate(conds, start=1):
        lines.append("%d. %s" % (number, _one_line(cond.get("condition"))))

    lines.append(_OUTPUT_FIELD)
    lines.append("%s. %s" % (COND_DEFAULT, default))
    for number, cond in enumerate(conds, start=1):
        lines.append("%d. %s" % (number, _one_line(cond.get("output"))))

    return "\n".join(lines)


def _case_block(case):
    """一個案例 → "[案例 CASE-001] …" 區塊。"""
    lines = ["[案例 %s]" % (_one_line(case.get("id")) or "?")]
    for key, label in _CASE_FIELD_ORDER:
        lines.append("%s：%s" % (label, _one_line(case.get(key))))
    return "\n".join(lines)


def _phase_cases(data, where, phase):
    """規則 JSON 的 phase_cases.<phase>。形狀不對就拋例外，**空的照回**。

    空的**不退回 cases**：那會拿 main 的案例去判 pre，得到一個看起來正常的
    錯答案（案例編號是真的、句子是真的，只是那一份清單根本不是在講這個階段）。

    但空的也**不失敗**：Confluence 上那一頁可能還沒寫，而為了缺一份清單就讓
    整次分析跑不動，連帶把判定段落、整次的判定、執行時間、device／pattern 那
    十幾格欄位一起丟掉，不划算。所以這裡回空清單，把「為什麼空的」記在
    NO_CASES_WHY 上，由呼叫端在報告上寫明「找不到案例清單」（見
    NO_CASES_CASE）。

    形狀不對（沒有 phase_cases、不是物件、不是陣列）仍然拋例外：那不是「那一頁
    還沒寫」，是這份 JSON 不能用。
    """
    global NO_CASES_WHY

    page = PHASE_PAGE_NAMES.get(phase, phase)

    buckets = data.get("phase_cases")
    if buckets is None:
        raise ValueError(
            "%s 裡沒有 phase_cases —— 這份規則 JSON 是舊版的收集腳本產的，"
            "重跑一次 %s 就有了" % (where, COLLECTOR))
    if not isinstance(buckets, dict):
        raise ValueError("%s 的 phase_cases 不是物件，而是 %s"
                         % (where, type(buckets).__name__))

    cases = buckets.get(phase)
    if cases is None:
        # 鍵不在和空陣列當同一件事處理：收集腳本在那一頁什麼都沒收到時，兩種
        # 都寫得出來，而使用者看到的現象是一樣的（那一頁還沒寫）。
        cases = []
    if not isinstance(cases, list):
        raise ValueError("%s 的 phase_cases.%s 不是陣列，而是 %s"
                         % (where, phase, type(cases).__name__))

    if not cases:
        NO_CASES_WHY = (
            "%s 的 phase_cases.%s 一個案例都沒有 —— Confluence 上的「%s」那一頁"
            "還沒寫，或是寫了但表格的標頭對不上（收集腳本會在那一頁印提醒）"
            % (where, phase, page))

    return cases


def _apply_only_cases(extracts, cases, where):
    """處理「適用案例」：驗編號、砍掉無效的規則。

    回 (留下來的規則, {項目名稱: [案例編號]})。第二個是給第 3 步在 AI 回來之後
    過濾用的 —— 那時候才知道這次判成哪個案例。

    兩道關卡，都在送出 prompt **之前**：

      1. 編號不在案例清單裡 → 那一個編號丟掉，喊一聲。改了案例編號卻忘了改這
         裡，是這個功能最容易壞的地方，而壞法是「那條規則從此永遠不出現」——
         不喊的話沒有人會發現。
      2. 一條規則填了適用案例、但**沒有一個有效** → **整條不放進 prompt**。

    第 2 關順便把「案例清單是空的」那個情境處理掉了：那時候每一個編號都不存在，
    所以掛了案例的規則全部不進 prompt，票上就只剩一律適用的那些。那正是講好的
    行為，而且連問都不問 —— prompt 還跟著小一點。

    **不算錯誤、不進 problems。** 案例清單還沒寫是正常狀況（見 NO_CASES_WHY），
    為了這個讓整次分析失敗不划算。
    """
    known = set()
    for case in cases:
        if isinstance(case, dict) and case.get("id"):
            known.add(case["id"])

    kept, only_cases = [], {}
    for rule in extracts:
        want = rule.get("only_cases") or []
        if not want:
            kept.append(rule)                   # 留空＝一律適用
            continue

        good = [one for one in want if one in known]
        bad = [one for one in want if one not in known]

        if bad:
            logger.warn("%s 的「%s」寫了案例編號 %s，但案例清單裡沒有 —— "
                        "那幾個當作沒填（案例清單有的是：%s）"
                        % (where, rule.get("item") or rule.get("id") or "?",
                           "、".join(bad),
                           "、".join(sorted(known)) or "（一個都沒有）"))

        if not good:
            logger.warn("  ↑ 這一條因此整條不放進 prompt —— 它只在那幾個案例下"
                        "才適用，而那幾個都不存在")
            continue

        only_cases[rule["item"]] = good
        kept.append(rule)

    return kept, only_cases


def rules_text_from_json(data, where, phase=""):
    """規則 JSON → (EXTRACTS 文字, CASES 文字, 測項說明)。

    順序原樣保留 —— cases 的順序就是優先順序。

    phase 給 "pre" 或 "post" 時，案例改讀 phase_cases.<phase>，而額外資訊
    **一條都不讀**：那兩頁上沒有「額外資訊」表，額外資訊的規則寫在測項頁上、
    屬於 main。所以這條路上「一條額外資訊都沒有」是正常的，不是收漏了。

    **清單是空的一律不算錯**，哪一份都一樣：把理由記在 NO_CASES_WHY／
    NO_EXTRACTS_WHY 上，有的那一半照問照出，缺的那一半在報告上寫明（案例寫
    NO_CASES_CASE，額外資訊那一區整區不出現）。兩份都空的時候連 AI 都不呼叫，
    報告就只剩 log 自己講的那些事實 —— 判定段落、整次的判定、執行時間、
    device／pattern 那十幾格欄位。那些照樣有用，所以也不失敗。
    """
    global NO_CASES_WHY, NO_EXTRACTS_WHY

    if not isinstance(data, dict):
        raise ValueError("%s 的最外層不是物件，而是 %s"
                         % (where, type(data).__name__))

    if phase:
        extracts = []
        cases = _phase_cases(data, where, phase)
    else:
        extracts = data.get("extracts")
        cases = data.get("cases")
        for name, rows in (("extracts", extracts), ("cases", cases)):
            if not isinstance(rows, list):
                raise ValueError("%s 的 %s 不是陣列，而是 %s"
                                 % (where, name, type(rows).__name__))
        if not extracts:
            NO_EXTRACTS_WHY = (
                "%s 的 extracts 一條額外資訊都沒有 —— 路徑上那幾層頁面都沒有"
                "「額外資訊」那一張表，或是有表但標頭對不上（收集腳本會在那一頁"
                "印提醒）" % where)
        if not cases:
            NO_CASES_WHY = (
                "%s 的 cases 一個案例都沒有 —— 路徑上那幾層頁面都沒有「案例清單」"
                "那一張表，或是有表但標頭對不上（收集腳本會在那一頁印提醒）"
                % where)

    # 測項說明：只為了印在最後的報告上，不進 prompt、不參與任何判定，所以沒有
    # 就是沒有，不算錯 —— 中間層的頁面本來就不會寫它。
    notes = data.get("notes")
    if not isinstance(notes, list):
        notes = []

    texts = []
    for one in notes:
        if not isinstance(one, dict):
            continue
        text = one.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        source = one.get("source")
        path = ""
        if isinstance(source, dict) and isinstance(source.get("path"), str):
            path = source["path"]
        texts.append({"text": text.strip(), "path": path})

    # 適用案例：驗編號、砍掉無效的規則。擺在這裡是因為**只有這個函式同時拿得到
    # 兩張表** —— 第 2 步只看得到額外資訊那一張，驗不了編號存不存在。
    extracts, only_cases = _apply_only_cases(extracts, cases, where)

    return ("\n\n".join(_extract_block(rule, where) for rule in extracts),
            "\n\n".join(_case_block(case) for case in cases),
            texts,
            only_cases)


# ---------------------------------------------------------------------------
# 規則的來源：JSON，讀不到就失敗
# ---------------------------------------------------------------------------

EXTRACTS = ""
CASES = ""
EXTRACT_RULES = []
RULE_BY_ITEM = {}
ITEM_NAMES = []
CASE_TABLE = {}

# {項目名稱: [案例編號]} —— 只在那幾個案例命中時才要印的額外資訊。
#
# 留空的規則不會出現在這張表裡（一律適用），填了但編號全錯的那些也不會（它們
# 連 prompt 都沒進去，見 _apply_only_cases）。所以這張表裡的每一條，都是「規則
# 有效、而且這次真的問了 AI」的。
ONLY_CASES_BY_ITEM = {}

# 這一次被「適用案例」擋掉的規則有幾條。由 filter_extracts_by_case() 填。
#
# 報告的 extract_rules 要減掉它 —— 那個鍵是第 4 步用來決定「額外資訊這一區要不
# 要整區不出現」的依據，而「這次沒有一條適用」和「Confluence 上根本沒有那張表」
# 對看票的人是同一件事：都不該印「（沒有抓到額外資訊）」，那句話會讓人去查一個
# 不存在的抓取失敗。
GATED_AWAY = 0

# 案例清單是空的時候，為什麼空的。空字串表示沒這回事。
#
# 由 _phase_cases()／rules_text_from_json() 填，load_rules() 每次重置。不是錯誤，
# 而是一個要寫進報告的事實 —— 分析照跑，報告上那一筆判定寫 NO_CASES_CASE。
NO_CASES_WHY = ""

# 額外資訊清單是空的時候，為什麼空的。同樣不是錯誤。
#
# 判 pre／post 時那一份本來就是空的（那兩頁上沒有額外資訊表），所以**只有判
# main 時才填** —— 每一次都填的話，stderr 上會多一句在講一件設計好的事。
# 報告那一區整區不出現（SUMMARY_EXTRACT_BLOCK_NONE 是空字串）。
NO_EXTRACTS_WHY = ""

# AI **最後一次**回來的原始文字。由 make_parser 的 parse 記下來 —— 那一支拿得到
# 原文，而 ai_utils.ask() 的例外裡沒有帶（它只帶 parse 丟出來的那句話）。
#
# 為什麼要留：AI 掛掉有兩種，而處理方式完全不同 ——
#
#   連線層（逾時、斷線、5xx）   一個字都沒回來，這裡是空的。要查的是網路與端點
#   內容層（回來的形狀不對）     回了，但不是我們要的 JSON。要查的是**它回了什麼**
#
# 第二種才是常見的那一種（prompt 太大→回覆被截斷、前面多一句「好的，以下是」、
# 把 markdown 圍欄帶上），而光看「AI 的回覆不是預期的格式」那句話分不出是哪一
# 種。原文以前只進 run.log 的 DEBUG，但那個檔案在那個系統上要另外去翻，而看票
# 的人根本翻不到 —— 所以現在也帶進報告與貼用文字。
#
# **重問那一次會蓋掉前一次。** 留最後一次是對的：重問還是失敗的話，最後那一份
# 才是「連提示都給了還是這樣」的證據。
_last_ai_reply = ""

# 這一次 AI 怎麼掛的。None＝沒掛。
#   {"code": 錯誤代號, "message": 錯誤訊息, "reply": AI 回來的原始文字}
# 進 03_report.json 的 ai_error，第 4 步再從那裡組出貼用文字的那一區。
AI_ERROR = None

RULES_SOURCE = ""          # summary 與 stderr 都會印，免得悄悄用了舊規則
NOTES = []                 # Confluence 上「測項說明」那一段，只印在報告上

# 這次判定的是哪一段，以及為什麼是那一段。報告與 03_report.json 都會印 —— 自動
# 判斷挑錯段落時，那句「為什麼」是唯一看得出成因的地方。
SECTION = ""               # "pre"／"main"／"post"，空的表示沒有切段
SECTION_WHY = ""
SECTION_RANGE = (0, 0)     # 在整份 log 裡的行號，從 1 開始的閉區間

# log 是從哪來的：直接讀檔時是空字串，--log-json 時是那份 JSON 的路徑。
# 報告 JSON 會記下來 —— 兩步跑的時候，「這份報告是配哪一份 log JSON 出來的」
# 從報告上看不出來的話，追起來只能靠時間戳猜。
LOG_JSON_SOURCE = ""

# log 自己講的整次判定（doc["test_result"]）。空 dict 表示還沒切段。
# 報告與 03_report.json 都會印 —— 它是 log 直接講的事實，和案例判定（推論）
# 分開列，讀報告的人才分得出哪一個是哪一個。
TEST_RESULT = {}


def apply_rules(extracts_text, cases_text, source, notes=None,
                only_cases=None):
    """把一組規則文字設成現行規則，並重算所有衍生的東西。

    解析失敗就原樣往外拋，由呼叫端決定怎麼收場 —— 這個函式不做那個決定。

    only_cases（{項目名稱: [案例編號]}）走的是**規則文字以外**的通道，和 notes
    同一個道理：規則文字會被攤平成 prompt、再由 _parse_extract_rules() 解析回
    物件，所以混在文字裡的東西都會被 AI 看到。「適用案例」不能被它看到 —— 看到
    了會以為自己該判斷要不要抓，然後漏抓。
    """
    global EXTRACTS, CASES, EXTRACT_RULES, RULE_BY_ITEM, ITEM_NAMES
    global CASE_TABLE, RULES_SOURCE, NOTES, ONLY_CASES_BY_ITEM

    EXTRACTS, CASES = extracts_text, cases_text
    NOTES = list(notes or ())
    ONLY_CASES_BY_ITEM = dict(only_cases or {})
    EXTRACT_RULES = _parse_extract_rules()
    RULE_BY_ITEM = {rule["item"]: rule for rule in EXTRACT_RULES}
    ITEM_NAMES = [rule["item"] for rule in EXTRACT_RULES]
    CASE_TABLE = _parse_case_table()
    RULES_SOURCE = source


def load_rules(path, phase=""):
    """讀規則 JSON 並套用。讀不到、壞掉、沒有規則，都直接失敗。

    沒有退路是刻意的：這個檔案裡沒有任何一條額外資訊或案例，判斷依據只能來自
    Confluence。少了那一份就不該有報告 —— 拿別的規則頂上去照樣會出一份排版正常
    的報告，而錯的是裡面每一句話。

    phase 是 SECTION_PHASES 給的那個值：空字串用 cases，"pre"／"post" 用
    phase_cases 的對應桶子。
    """
    full = path if os.path.isabs(path) else os.path.join(_HERE, path)

    global NO_CASES_WHY, NO_EXTRACTS_WHY, ONLY_CASES_BY_ITEM
    # 每次重置：這一支在同一個行程裡只載一次規則，但測試會連著呼叫好幾次，
    # 而上一次留下來的理由會讓下一次的報告寫上一份清單的事。
    NO_CASES_WHY = ""
    NO_EXTRACTS_WHY = ""
    ONLY_CASES_BY_ITEM = {}

    try:
        with open(full, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        extracts_text, cases_text, notes, only_cases = rules_text_from_json(
            data, full, phase)
        apply_rules(extracts_text, cases_text, full, notes, only_cases)
    except (IOError, OSError) as exc:
        why = "讀不到 %s（%s）" % (full, exc.strerror or exc)
    except ValueError as exc:
        # json.JSONDecodeError 也是 ValueError，和規則本身的錯一起接。
        why = "%s 的內容有問題：%s" % (full, exc)
    else:
        return

    if phase:
        raise SystemExit(
            "規則載入失敗：%s\n（判定的是 %s 段，而那一段的案例清單只能來自 "
            "Confluence 上的「%s」那一頁）"
            % (why, phase, PHASE_PAGE_NAMES.get(phase, phase)))

    raise SystemExit(
        "規則載入失敗：%s\n（額外資訊與案例只能來自 Confluence，這個腳本裡沒有"
        "可以頂上去的 —— 先用 --paths 收一份，或把 RULES_JSON 指到已經收好的"
        "那一份）" % why)


def collect_rules(paths):
    """叫 COLLECTOR 去 Confluence 收規則，覆寫 RULES_JSON。回它的回傳值。

    走子行程而不是 import 那支來用，有兩個理由：

      * 它的失敗訊息值錢 —— 路徑走不到時會列出「那一層有哪些頁面」，404 時會列
        出四種成因。import 進來自己接例外的話，這些得重寫一遍，然後慢慢飄掉。
      * 它的回傳值已經分三級（0 正常／1 有格式問題但照產／2 什麼都沒產），
        正好是這裡要的判斷依據。

    stdout／stderr 都直接繼承，所以收集過程會即時顯示，和單獨執行收集腳本一樣。
    """
    script = os.path.join(_HERE, COLLECTOR)
    if not os.path.isfile(script):
        raise SystemExit("找不到收集腳本：%s（設定區的 COLLECTOR）" % script)

    out = RULES_JSON if os.path.isabs(RULES_JSON) else os.path.join(_HERE, RULES_JSON)

    # sys.executable 而不是 "python"：在 venv 或 py launcher 下，"python" 不保證
    # 是現在跑著的這一個。
    command = [sys.executable, script] + list(paths) + ["-o", out]

    logger.info("收集規則 : %s" % " ".join(command[1:]))
    logger.info("=" * 60)
    code = _call_step(command)
    logger.info("=" * 60)
    return code, out


def allowed_conds(rule):
    """某條規則的 conds 裡可以出現的編號。"""
    values = [COND_DEFAULT]
    values += [str(index + 1) for index in range(len(rule["conds"]))]
    if REPORT_MISSING:
        values.append(COND_MISSING)
    return values


# ---------------------------------------------------------------------------
# log 的段落：切段、挑出要判定的那一段
#
# 切段本身一行都不在這裡 —— 那是 script_utils/pps_log_utils.py 的事。這一節只
# 做兩個決定：哪一段算失敗、要判哪一段。
# ---------------------------------------------------------------------------

PHASE_BY_SECTION = dict(SECTION_PHASES)
SECTION_NAMES = [name for name, _phase in SECTION_PHASES]


def stage_markers():
    """錯誤訊息裡要列的階段標記 —— 從 pps_log_utils 的名字拿，不寫死。

    **列標記本身，不數分隔線。** 邊界全部是階段標記，分隔線不是；而「有幾條
    分隔線」那種數字會跟著版面變，它又只出現在一句錯誤訊息裡 —— 沒有人會因為
    訊息裡的數字不對而發現它過期。

    照 MARKER_NAMES 的順序取，拿不到的就跳過：那個模組改名時，訊息會少列一個
    標記，但不會因為一句錯誤訊息而炸掉整支。
    """
    names = ("MARKER_START_TEST", "MARKER_RUN_PATTERN", "MARKER_EXIT_TEST")
    found = [getattr(pps_log_utils, name, "") for name in names]
    return [one for one in found if one]


def separator_phrase():
    """錯誤訊息裡那句分隔線扮什麼角色。

    分隔線不決定任何區段的邊界了，只有 post 之後那個結果區塊是靠它夾出來的。
    留著這個函式是因為訊息裡還是該提它一句 —— 看的人會先去數等號。
    """
    return "%d 個 '='；不是邊界，只有 post 之後的結果區塊靠它夾出來" % len(
        getattr(pps_log_utils, "SEPARATOR", "=" * 72))


def split_log(text, path=""):
    """切段。回 pps_log_utils 的整份文件，含每一段的原始行。

    吃**文字**而不是路徑（那個模組兩種入口都有）：log 原文在這支裡還要拿去驗
    AI 回的值，讀兩次的話「切段看到的」和「驗證比對的」有可能不是同一份位元組
    —— 症狀會是「evidence 明明在 log 裡卻說找不到」，而那看起來像把關寫錯了。

    include_lines=True 是必要的：要把其中一段單獨送進 prompt，也要拿那一段的
    行去數 level。預設不給原始行（main 動輒上千行）。
    """
    return pps_log_utils.parse_text(text, path=path, include_lines=True)


# 不屬於任何區段的那些行，在重建出來的 log 原文裡填什麼。
#
# 帶著行號：報告或 AI 的回答指到這一行時，看的人才對得起來。寫成一句話而
# 不是空字串 —— 空行會讓人以為 log 裡本來就是空的。
GAP_PLACEHOLDER = "[第 %d 行：不屬於任何區段，這份 JSON 沒有帶它的原文]"


def log_text_from_doc(doc, where):
    """把 sections 裡每一段的原始行照行號併回 log 原文。

    回來的文字結尾沒有換行（splitlines() 的結果再 join 回去），而原檔可能有一個
    —— 那不影響任何一步：prompt 貼的是行、比對走的也是 splitlines()，差的只有
    診斷那一行印的字元數。

    照行號填而不是照 SECTION_ORDER 串接：串接要先假設「五段剛好不重疊地鋪滿
    整個檔案」，而那**不是**真的 —— 每一段自己去找自己的開始標記，所以段落之
    間可以有行誰都不屬於（pps_log_utils 把那些行放進 doc["gaps"]）。假設鋪滿
    的症狀是行號整體位移 —— 之後每一條守門都會說「evidence 不在範圍裡」，而
    那看起來像 AI 答錯。照行號填的話，每一行都待在它原本的行號上。

    那些不屬於任何區段的行**原文沒有被帶過來** —— gaps 只有行號，沒有 text。
    所以它們填的是一行佔位字串（GAP_PLACEHOLDER）：行號因此全部正確，而 AI
    看到的是「這一行沒帶過來」這個事實，不是一行憑空生出來的 log。
    編不出來的 log 比少一行的 log 難查得多。

    真正的修法在 pps_log_utils 那邊：gaps 跟著 include_lines 一起帶 text。
    那個檔案由 log-info 那條線維護，這裡先把洞標出來。
    """
    count = doc["source"].get("line_count") or 0
    if not count:
        raise ValueError("%s 的 source.line_count 是 0 —— 這份 JSON 沒有內容"
                         % where)

    slots = [None] * count
    for name in pps_log_utils.SECTION_ORDER:
        section = doc["sections"].get(name) or {}
        span = section.get("lines")
        if not span:
            continue

        lines = section.get("text")
        if lines is None:
            raise ValueError(
                "%s 的 %s 段沒有 text —— 這份 JSON 是 `log 子指令的 --json` 產的，"
                "少了 `--text`。\n"
                "沒有原文就組不出 prompt，也沒辦法把 AI 的回答拿去跟 log 比對，"
                "所以不能只靠行號跑。\n"
                "重跑一次：add_analysis_note.py log <log> --json --text" % (where, name))

        first, last = span
        if last - first + 1 != len(lines):
            raise ValueError(
                "%s 的 %s 段行號說有 %d 行，text 卻有 %d 行 —— 這兩個對不上，"
                "整份的行號都不能信"
                % (where, name, last - first + 1, len(lines)))

        for offset, line in enumerate(lines):
            index = first - 1 + offset
            if index < 0 or index >= count:
                raise ValueError(
                    "%s 的 %s 段指到第 %d 行，但整份只有 %d 行"
                    % (where, name, index + 1, count))
            slots[index] = line

    holes = [number + 1 for number, line in enumerate(slots) if line is None]
    if holes:
        # 這些行在 log 裡真的存在，只是不屬於任何區段。填佔位字串並講一聲 ——
        # 直接報錯的話，一份好端端的 log（pre 判定 FAIL、main 整段沒跑）會
        # 整條流程跑不動；靜靜跳過的話，後面每一行的行號都會差。
        shown = "、".join(str(one) for one in holes[:10])
        logger.warn("%s 第 %s%s 行不屬於任何區段，--text 沒有帶它們的原文；"
                    "那幾行以佔位字串代替，行號不受影響。"
                    % (where, shown, " 等" if len(holes) > 10 else ""))
        logger.warn("要那幾行的原文，改走一步的路：report 子指令直接給 log 檔。")
        for number in holes:
            slots[number - 1] = GAP_PLACEHOLDER % number

    return "\n".join(slots)


def load_log_doc(path):
    """讀 log 子指令的 --json --text 產的 log JSON，回 (doc, log 原文, log 的路徑)。

    log 的路徑取自 JSON 裡的 source.path，只用在報告上顯示 —— **不會**回頭去
    讀那個檔案。整份 JSON 自足是這條路的重點：產 JSON 和跑分析可以不在同一台
    機器、不在同一個時間，而中間那個檔案被改了也不會讓兩邊看到不同的內容。
    """
    where = os.path.basename(path)

    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            doc = json.load(handle)
    except (IOError, OSError) as exc:
        raise SystemExit("讀不到 log JSON %s（%s）"
                         % (path, getattr(exc, "strerror", exc)))
    except ValueError as exc:
        raise SystemExit("log JSON 解析不了（%s）：%s" % (path, exc))

    if not isinstance(doc, dict):
        raise SystemExit("%s 最外層不是物件（是 %s）—— --log-json 吃的是 "
                         "log 子指令的 --json --text 的輸出"
                         % (where, type(doc).__name__))

    # --facts 產的那一份形狀不一樣（扁平的摘要），而它也有 sections，所以不特別
    # 認的話會卡在「少了 source」這種離成因很遠的訊息上。
    # fail_scan 是這個鍵的舊名字（那時候判斷是自己掃 log 的 ERR 行）。兩個都
    # 認：手邊的 --facts 檔案可能是改名前產的，而「餵錯檔案」要擋得住。
    if ("decision" in doc or "fail_scan" in doc
            or ("verdict" in doc and "source" not in doc)):
        raise SystemExit(
            "%s 看起來是 `report --facts` 產的摘要，不是 --log-json "
            "吃的那一份。\n"
            "--facts 是給別人接的輸出；要餵回來分析請用："
            "add_analysis_note.py log <log> --json --text" % where)

    missing = [key for key in LOG_JSON_REQUIRED if key not in doc]
    if missing:
        raise SystemExit(
            "%s 少了 %s —— --log-json 吃的是 log 子指令的 --json --text 的輸出"
            % (where, "、".join(missing)))

    version = doc.get("schema_version")
    if version != pps_log_utils.SCHEMA_VERSION:
        line = ("%s 的 schema_version 是 %r，這支腳本配的 pps_log_utils 是 %r"
                % (where, version, pps_log_utils.SCHEMA_VERSION))
        if STRICT_LOG_JSON_VERSION:
            raise SystemExit(line + "\n（設定區的 STRICT_LOG_JSON_VERSION 設成 "
                                    "False 就只警告不擋）")
        logger.warn(line + "：照跑，但某一段讀不到的話先想這件事。")

    try:
        log_text = log_text_from_doc(doc, where)
    except ValueError as exc:
        raise SystemExit("%s" % exc)

    # sections 的鍵要齊。齊不齊比值對不對重要 —— 後面每一處都直接
    # doc["sections"][name]，少一個就是 KeyError，而那只會丟 traceback。
    for name in pps_log_utils.SECTION_ORDER:
        if name not in doc["sections"]:
            raise SystemExit("%s 的 sections 少了 %s 這一段" % (where, name))

    return doc, log_text, doc["source"].get("path") or where


def section_verdict(doc, name):
    """那一段自己的判定，直接讀 JSON。回 "PASS"、"FAIL"，或讀不到時 ""。

    讀不到有三種：這一份 JSON 是舊版面產的（那時候還沒有這個鍵）、這一段斷在
    半路（結束標記還沒印出來）、或者後綴是個沒看過的字。三種都回 ""，由呼叫端
    退回備案 —— 把沒看過的字猜成 PASS 或 FAIL 都會得到一個看起來正常的錯答案。
    """
    section = doc["sections"].get(name) or {}
    verdict = (section.get("verdict") or "").strip().upper()
    if verdict in (SECTION_VERDICT_PASS, SECTION_VERDICT_FAIL):
        return verdict
    return ""


def section_failed(doc, name):
    """那一段算不算失敗。回 (True/False, 為什麼)。

    **只看 JSON，不碰 log 原文。** 兩種算失敗：

      1. sections.<段>.verdict 是 "FAIL"。那是 log 框架直接講的。
      2. truncated_at 指著這一段。那一段沒印出結束標記，所以沒有判定可讀，
         但那次執行確實沒跑完。

    verdict 是 "PASS" 就是沒失敗，**到此為止** —— 不再去 log 裡找別的跡象。
    重試成功的那一段裡有 ERR 行，但 log 自己說它過了，再掃一次只會把判定帶
    到錯的段落。

    整段沒跑到（present 為 False）一律**不算這一段失敗**：pre 判定 FAIL 時
    不會有 main，而失敗的是 pre，不是那個根本沒開始的 main。

    判定讀不到而且 log 也沒斷在這一段，這裡回 (False, "") —— 那不代表它過了，
    代表**判不出來**。那種段落由 unreadable_sections() 收集，pick_section()
    看到就停下來，不會默默跳過它去判下一段。
    """
    section = doc["sections"][name]
    if not section["present"]:
        return False, ""

    if section_verdict(doc, name) == SECTION_VERDICT_FAIL:
        return True, "log 說這一段 %s" % SECTION_VERDICT_FAIL

    if doc["truncated_at"] == name:
        return True, "log 在這一段中斷，沒找到它的結束標記"

    return False, ""


def unreadable_sections(doc):
    """判不出來的段落，回 [(段落, 為什麼讀不到)]。

    「判不出來」是：這一段有跑到、log 也沒斷在這裡（所以結束標記該印出來才
    對），但 verdict 不是 PASS 也不是 FAIL。

    和「沒失敗」分開表達，是因為它們在 JSON 上長得一樣（都不是 FAIL），而
    當成沒失敗處理的話，一份判不出來的 log 會安靜地拿預設的 main 去判。
    """
    unreadable = []
    for name in SECTION_NAMES:
        section = doc["sections"][name]
        if not section["present"] or doc["truncated_at"] == name:
            continue
        if section_verdict(doc, name):
            continue
        raw = (section.get("verdict") or "").strip()
        if raw:
            why = "判定寫的是「%s」，不是 %s 也不是 %s" % (
                raw, SECTION_VERDICT_PASS, SECTION_VERDICT_FAIL)
        elif "verdict" in section:
            why = "verdict 是空的（結束標記沒帶 %s／%s 後綴？）" % (
                SECTION_VERDICT_PASS, SECTION_VERDICT_FAIL)
        else:
            why = "這份 JSON 沒有 verdict 這個鍵（舊版的切段產的）"
        unreadable.append((name, why))
    return unreadable


def default_reason(doc):
    """三段都沒失敗時，那一句「為什麼判預設的那一段」。"""
    return "每一段的判定都不是 %s，照預設判 %s" % (SECTION_VERDICT_FAIL,
                                                  SECTION_DEFAULT)


def pick_section(doc, wanted=""):
    """決定要判定哪一段。回 (段落名稱, 為什麼)。

    --phase 指定了就照指定的；沒指定就照 SECTION_PHASES 的順序（pre → main →
    post）找第一個失敗的段落，都沒失敗就是 SECTION_DEFAULT。

    「失敗」只看 JSON 裡那一段自己的判定（見 section_failed()）。碰到判不出來
    的段落就停下來報錯，不跳過它 —— 理由在底下那段註解裡。

    挑段落的規則寫在這裡而不是 main() 裡，是為了讓它驗得了 —— main() 要連
    AI，這個函式只吃一份切好的文件。
    """
    if wanted:
        if wanted not in PHASE_BY_SECTION:
            raise SystemExit("--phase 只能是 %s，給的是「%s」"
                             % ("、".join(SECTION_NAMES), wanted))
        if not doc["sections"][wanted]["present"]:
            # 這一段不在，成因有兩種，給的話要給對的那一個：整段沒跑到
            # （pre 判定 FAIL 就不會有 main，log 其實是完整的），或是檔案
            # 真的斷在前面。講錯的話，使用者會去找一份好 log 的毛病。
            if wanted in (doc.get("skipped_sections") or []):
                raise SystemExit(
                    "這份 log 裡沒有 %s 這一段 —— 它整段沒跑到（log 是完整的）。\n"
                    "最可能的成因是前一段判定 FAIL，所以這一步根本沒開始。\n"
                    "（五段的行號範圍與各段判定可以用 log 子指令 看）"
                    % wanted)
            raise SystemExit(
                "這份 log 裡沒有 %s 這一段 —— log 在 %s 就中斷了。\n"
                "（五段的行號範圍可以用 log 子指令 看）"
                % (wanted, doc["truncated_at"] or "?"))
        return wanted, "--phase 指定"

    # 照 pre → main → post 的順序。碰到一段**判不出來**的就停下來 —— 跳過它
    # 去看下一段的話，萬一它其實是失敗的那一段，報告會拿後面那一段的案例清單
    # 去判，而那份報告看起來完全正常。寧可要一句話講清楚的錯誤。
    for name in SECTION_NAMES:
        failed, why = section_failed(doc, name)
        if failed:
            return name, why

        blocked = dict(unreadable_sections(doc)).get(name)
        if blocked:
            raise SystemExit(
                "%s 這一段判不出來：%s\n"
                "判斷哪一段失敗只看 JSON 裡各段自己的判定（sections.%s.verdict），"
                "不掃 log 原文，所以讀不到就不猜。\n"
                "可以做的三件事：\n"
                "  1. 這份 JSON 重產一次：add_analysis_note.py log <log> --json --text\n"
                "     （舊版的切段還沒有這個鍵）\n"
                "  2. 看一下那一段的結束標記長怎樣："
                "add_analysis_note.py log <log> --markers\n"
                "  3. 真的要分析就手動指定：--phase %s"
                % (name, blocked, name, name))

    if not doc["sections"][SECTION_DEFAULT]["present"]:
        # 一個階段都切不出來。最常見的成因不是「log 跑到一半掛了」，而是
        # 「這份檔案不是 PPS 的 log」或「邊界字串和寫死的那一個不完全相同」
        # —— 多一個空白、少一個點、`=` 不是 72 個，肉眼看一行 log 看不出來。
        # 所以這裡不默默把整份當成 main（那會拿測項的案例去判一份不知道是什麼
        # 的檔案，而結果看起來正常），而是講清楚少了什麼。
        if doc["truncated_at"] == pps_log_utils.SECTION_ORDER[0]:
            raise SystemExit(
                "這份 log 裡找不到階段邊界 —— 連第一段都沒切出來，所以 %s 一段"
                "都沒有。\n"
                "期望的邊界是這幾個階段標記：%s，而且要一字不差、區分大小寫"
                "（每一個還有一個加上 Pass 或 Fail 的結束標記）。\n"
                "分隔線（%s）。\n"
                "（add_analysis_note.py log <log> --markers 會印出檔案裡長得像邊界的每"
                "一行，並指出差在哪裡）"
                % ("／".join(SECTION_NAMES),
                   "、".join("「%s」" % one for one in stage_markers()),
                   separator_phrase()))

        raise SystemExit(
            "三段的判定都不是 %s，但預設要判的 %s 段不在這份 log 裡"
            "（log 在 %s 中斷）—— 用 --phase 指定要判哪一段"
            % (SECTION_VERDICT_FAIL, SECTION_DEFAULT,
               doc["truncated_at"] or "?"))

    return SECTION_DEFAULT, default_reason(doc)


def failed_sections(doc):
    """哪幾段失敗，回 [(段落, 原因)]。判斷的規則見 section_failed()。

    pick_section() 只回第一個，這裡回全部 —— 和整份的判定對照時，要分
    「一段都沒失敗」和「失敗的不只一段」，而前者才是值得警告的那一種。
    """
    failed = []
    for name in SECTION_NAMES:
        is_failed, why = section_failed(doc, name)
        if is_failed:
            failed.append((name, why))
    return failed


def verdict_of(doc):
    """log 自己講的整次判定，回 ("PASS"／"FAIL"／...，有沒有找到結果區塊)。"""
    result = doc.get("test_result") or {}
    return result.get("verdict", ""), bool(result.get("present"))


def section_text(doc, name):
    """某一段的原文（含時間戳的完整行），回字串；沒有那一段回空字串。

    和 section_lines() 的差別只有「不回行號」—— 那一支是給判定用的（行號要
    進 prompt 與守門），這一支是給 --facts 用的。
    """
    section = doc["sections"].get(name) or {}
    return "\n".join(section.get("text") or ())


def sections_text(doc, names):
    """那幾段的原文，照 log 裡的順序接起來。

    照 SECTION_ORDER 的順序而不是 names 的順序：設定裡怎麼寫都好，送進 AI 的
    順序要和 log 裡一樣 —— 倒過來的 log 讀起來像另一份 log。
    """
    parts = [section_text(doc, one) for one in pps_log_utils.SECTION_ORDER
             if one in names]
    return "\n".join(one for one in parts if one)


# ---------------------------------------------------------------------------
# 行首前綴：送進 prompt 之前剝掉，evidence 回來之後對回去
# ---------------------------------------------------------------------------

def trim_line_prefix(line, mode):
    """剝掉一行的行首前綴，回剝好的那一行。見 PROMPT_LINE_PREFIX。

    認不出前綴的行（front_info／back_info、段落之間那些行、佔位字串）**原樣
    回**：它們沒有前綴可以剝。這一支一進一出都是一行，不動行數。

    用 pps_log_utils.ENTRY_RE 拆，不自己寫一份 regex —— 一行 log 長什麼樣是那
    個模組的事，兩邊各寫一份的話，log 格式改了只有一邊會跟著改，而症狀是「剝
    了一半」這種不會報錯的錯。

    用 ENTRY_RE 而不是 parse_entry()：那一支回的 level 已經去過空白，而這裡要
    的是**原樣**的 level（見下）。
    """
    if mode == "full":
        return line

    match = pps_log_utils.ENTRY_RE.match(line)
    if match is None:
        return line

    if mode == "none":
        return match.group("message")

    # "level"：level 原樣帶著 —— 連同它補到固定寬度的那幾個空白，因為那是對齊
    # 用的，去掉之後每一行的 message 起點會參差不齊，AI 讀起來更費事。
    return "[%s] %s" % (match.group("level"), match.group("message"))


def trim_log_text(text, mode):
    """逐行剝前綴，回 (剝好的文字, {剝好的那一行: 原始那一行})。

    對照表是給 restore_evidence() 用的：AI 回的 evidence 是剝好的那一行，而
    報告上要寫回含 timestamp 的完整原文。

    鍵先 strip 過，和 _is_log_line() 認的是同一個形狀。**同一條剝好的行對到兩
    句不同的原文時，那個鍵的值設成 None** —— 那表示「對不回去」，restore 時原
    樣留著剝好的版本。會發生的情形是同一個訊息在 log 裡出現兩次（時間不同、
    內容一樣），那時候本來就分不出 AI 指的是哪一次，猜一個反而是編出來的。
    """
    if mode == "full":
        return text, {}

    back = {}
    lines = []
    for line in text.splitlines():
        trimmed = trim_line_prefix(line, mode)
        lines.append(trimmed)

        if trimmed == line:
            continue                    # 沒剝到，不必對回去

        key = trimmed.strip()
        if key in back and back[key] != line:
            back[key] = None            # 兩句原文撞同一個鍵，放棄這個鍵
        elif key not in back:
            back[key] = line

    return "\n".join(lines), back


def filter_extracts_by_case(data, only_cases):
    """砍掉「掛了案例、而那些案例這次都沒命中」的額外資訊。就地改 data 並回傳。

    見 EXTRACT_OPTIONAL_FIELDS 的「適用案例」。這一步**一定是事後的** —— 額外
    資訊與判定案例是同一通 prompt 裡的兩件事，要等同一份回覆回來才知道判成哪個
    案例，所以抓是一定會抓，差別只在印不印。

    比對的是 verdict 裡的 case_id。AI 一個案例都沒挑中時 verdict 是
    UNKNOWN，程式填的那幾筆則是 NO-CASES／AI-FAILED —— 三個都不是真的案例編號，
    所以掛了案例的規則全部砍掉，票上只剩一律適用的那些。那和「案例清單是空的」
    講好的處置一致：沒有案例成立，案例專屬的補充就沒有意義。

    **只砍 extracts，不動 verdict。** 判定是判定，補充是補充。
    """
    global GATED_AWAY
    GATED_AWAY = 0
    if not only_cases:
        return data

    hit = set()
    for row in data.get("verdict") or ():
        if isinstance(row, dict) and row.get("case_id"):
            hit.add(row["case_id"])

    kept, dropped = [], []
    for row in data.get("extracts") or ():
        want = only_cases.get(row.get("item"))
        if want and not (set(want) & hit):
            dropped.append("%s（只在 %s）" % (row.get("item"), "、".join(want)))
            continue
        kept.append(row)

    # 算的是**規則**不是筆數：一條規則可能回好幾筆（多筆處理＝全部列出），而
    # extract_rules 數的是規則。直接從對照表算，不靠 AI 回了幾筆。
    GATED_AWAY = sum(1 for want in only_cases.values()
                     if not (set(want) & hit))

    if dropped:
        # 講出來是必要的：票上少了幾行，而那是設計好的行為不是漏抓 —— 沒有這一
        # 行的話，維護規則的人會去查一個不存在的毛病。
        logger.info("適用案例 : 砍掉 %d 筆（這次命中的案例是 %s）：%s"
                    % (len(dropped), "、".join(sorted(hit)) or "（無）",
                       "；".join(dropped)))
    data["extracts"] = kept
    return data


def restore_evidence(data, back):
    """把 verdict 每一筆的 evidence 換回含 timestamp 的完整原文。

    就地改 data 並回傳它。對照表裡沒有、或對到兩句原文（值是 None）的，原樣
    留著剝好的那一行 —— 報告上少一個 timestamp，比寫一個指錯地方的 timestamp
    好得多。

    只動 verdict 的 evidence，不動 extracts 的 value：value 是行裡的一小段，
    不是一整行，本來就沒有前綴可以還原。
    """
    if not back:
        return data

    for row in data.get("verdict") or ():
        evidence = row.get("evidence")
        if not evidence:
            continue
        original = back.get(evidence.strip())
        if original:
            row["evidence"] = original
    return data


def collect_facts(doc, log_path):
    """把一份 log 裡「我們需要的內容」整理成可直接序列化的 dict。

    一份 log 讀一次就全部拿到，不用為了「這次要判定」才解析一遍 —— 所以這一支
    不碰規則、不挑段落、不呼叫 AI，連 log 沒有階段邊界也照吐（那時候 sections
    會是空的，而那正是你想看的東西）。

    欄位分三種來源，JSON 裡也分開放，混在一起的話接手的人分不出哪一個是 log
    直接講的、哪一個是這支腳本推的：

      verdict／duration／info   **log 自己講的**，由 pps_log_utils 解析。
      sections                  切段的結果，同樣來自 pps_log_utils。
      sections.<段>.verdict     **log 自己講的**那一段的判定，挑段落靠的是它。
      decision                  挑段落的結果：哪幾段失敗、哪幾段判不出來。
                                判斷只讀 JSON，不掃 log，所以這個鍵不叫
                                scan。`fail_scan` 這個鍵名也還收（見
                                load_log_doc 的形狀檢查），但不產出。
    """
    result = doc.get("test_result") or {}
    info = doc.get("info") or {}

    # dict 的插入順序就是輸出順序（Python 3.7 起保證），所以這裡的順序
    # 等於 SECTION_ORDER，JSON 讀起來和 log 的順序一致。
    sections = {}
    for name in pps_log_utils.SECTION_ORDER:
        section = doc["sections"][name]
        sections[name] = {
            "present":    section["present"],
            "complete":   section["complete"],
            "lines":      section.get("lines"),
            "line_count": section["line_count"],
            "entry_count": section.get("entry_count"),
            # 這一段自己的判定，來自階段標記的 Pass / Fail 後綴 —— log 框架
            # 直接講的，而 decision 是這一支照它算出來的結論 —— 兩回事，
            # 所以分開放。沒有判定的段落是空字串。
            "verdict":    section.get("verdict", ""),
            "text":       section_text(doc, name),
        }
        # post 底下的小區域原樣帶過去（exit_test / create_server_result 的
        # 判定、Pattern Result 的值、Copy Result 的資料夾與檔名）。只有 post
        # 有，所以缺鍵就不放 —— 放一個空的會讓人以為別的段落也該有。
        if section.get("regions"):
            sections[name]["regions"] = section["regions"]

    return {
        "schema_version": doc.get("schema_version"),
        "log": log_path,
        "line_count": doc["source"]["line_count"],
        "truncated_at": doc["truncated_at"],
        # --- log 自己講的整次判定 ---
        "verdict": result.get("verdict", ""),
        "verdict_text": result.get("verdict_text", ""),
        # 布林的 passed 另外給一個：接手的程式不必知道 PASS_VERDICTS 有哪些
        # 字，才不會各自寫一份 == "PASS" 而遲早和這裡分岔。
        # 找不到結果區塊時是 None，不是 False —— 「沒看到判定」和「沒過」
        # 是兩件事，用 False 表示前者會讓每一份切斷的 log 都變成失敗。
        "passed": (result.get("verdict", "") in PASS_VERDICTS
                   if result.get("present") else None),
        "duration": result.get("duration", ""),
        "duration_seconds": result.get("duration_seconds"),
        "start_time": result.get("start_time", ""),
        "end_time": result.get("end_time", ""),
        "result_block_lines": result.get("lines"),
        # --- 欄位。只收列在 FACTS_INFO_GROUPS 裡的那幾組 ---
        "info": dict((group, info.get(group, {}))
                     for group in FACTS_INFO_GROUPS),
        # --- 五段，含原文 ---
        "sections": sections,
        # 整段沒跑到的段落（pre 判定 FAIL 就不會有 main）。和 truncated_at
        # 分開放：那一份 log 是完整的，只是少了一段。
        "skipped_sections": doc.get("skipped_sections") or [],
        # 不屬於任何區段的那些行。只有行號，沒有原文 —— 帶過來是為了讓
        # 「那幾行去哪了」答得出來，不然它們會從 sections 裡安靜地消失。
        "gaps": doc.get("gaps") or [],
        # --- 挑段落的結果 ---
        "decision": {
            # 判斷的依據，寫死在 JSON 上給接手的程式看：這一支不碰 log 原文。
            "source": "sections.<section>.verdict + truncated_at",
            "failed": dict(failed_sections(doc)),
            # 判不出來的段落（有跑到、沒斷在那裡，但 verdict 不是 PASS／FAIL）。
            # 和 failed 分開放：空的 failed 配上非空的 unreadable 不是「都過了」。
            "unreadable": dict(unreadable_sections(doc)),
        },
    }


def print_test_result(doc):
    """把 log 自己講的判定印在診斷那幾行裡。

    和 log 子指令 的「測試結果」那一段看到的是同一份資料，排版壓成兩行
    —— 這裡是診斷，要看完整的就跑那一支。
    """
    result = doc.get("test_result") or {}

    if not result.get("present"):
        logger.info("測試結果 : （找不到結果區塊：post 之後沒有 [Test Pass ] / "
                    "[Test Fail ]，或它上下沒有分隔線夾住）")
        return

    when = ""
    if result.get("start_time"):
        when = "，%s → %s" % (result["start_time"], result["end_time"])
    logger.info("測試結果 : %s（第 %s 行，執行 %s%s）"
                % (result.get("verdict_text") or "（找不到判定）",
                   "%d - %d" % tuple(result["lines"]) if result.get("lines") else "?",
                   result.get("duration") or "算不出來",
                   when))

    if result.get("pattern_name") or result.get("pattern_category"):
        logger.info("  pattern  : %s（%s）"
                    % (result.get("pattern_name") or "（拆不出來）",
                       result.get("pattern_category") or "?"))


def warn_verdict_mismatch(doc):
    """整份的判定和挑段落的結果對不上時，警告一句。

    只警告，不改挑段落的結果 —— 兩邊問的是不同的問題（「這次測試過不過」與
    「哪一段壞的」），見設定區的 WARN_ON_VERDICT_MISMATCH。
    """
    if not WARN_ON_VERDICT_MISMATCH:
        return

    verdict, present = verdict_of(doc)
    if not present or not verdict:
        return

    failed = failed_sections(doc)

    if verdict in PASS_VERDICTS and failed:
        logger.warn("log 說整份 %s，但 %s 是失敗的（%s）—— 判定照那一段走。"
                    % (verdict,
                       "／".join(name for name, _why in failed),
                       "；".join(why for _name, why in failed)))
    elif verdict not in PASS_VERDICTS and not failed:
        # 整份 FAIL 而三段的判定都不是 FAIL：失敗的跡象連 log 自己的階段判定
        # 都沒表達出來。判不出來的段落在 pick_section() 就擋掉了，所以走到這裡
        # 的情況是三段都明確說了不是 FAIL —— 那是 log 自己前後不一致。
        logger.warn("log 說整份 %s，但 %s 三段的判定都不是 %s —— "
                    "log 自己前後不一致，案例會拿 %s 去判。"
                    % (verdict, "／".join(SECTION_NAMES), SECTION_VERDICT_FAIL,
                       SECTION_DEFAULT))


def section_lines(doc, name):
    """那一段的原文與行號範圍，回 (文字, 起, 迄)。

    一行都沒有的段落（結束標記就落在它的第一行）lines 是 None，所以不能直接
    解包 —— 那種段落回 (「」, 0, 0)，呼叫端照「沒有內容」處理。
    """
    section = doc["sections"][name]
    span = section.get("lines")
    if not span:
        return "", 0, 0
    return "\n".join(section.get("text") or ()), span[0], span[1]


def print_sections(doc, chosen="", why=""):
    """印出五段的行號範圍，以及這次挑中哪一段。

    版面刻意和 log 子指令 的摘要接近 —— 兩邊看到的是同一份切割，排版也
    一樣的話，拿兩邊的輸出互相核對才不用重新讀一次。
    """
    # 「整段沒跑到」和「檔案斷在這裡」要分開講：pre 判定 FAIL 的 log 沒有
    # main，但它是完整的。混成一句的話，一份好端端的 log 會被說成壞的。
    skipped = doc.get("skipped_sections") or []
    if doc["truncated_at"] is not None:
        state = "在 %s 中斷" % doc["truncated_at"]
        if skipped:
            state += "；另外 %s 整段沒跑到" % "、".join(skipped)
    elif skipped:
        state = "完整，但 %s 整段沒跑到" % "、".join(skipped)
    else:
        state = "五段完整"
    logger.info("切段     : %s" % state)

    for name in pps_log_utils.SECTION_ORDER:
        section = doc["sections"][name]
        span = section.get("lines")

        if not section["present"]:
            where = "-"
        elif not span:
            where = "（空）"
        else:
            where = "%d - %d%s" % (span[0], span[1],
                                   "" if section["complete"] else " *")

        mark = "  ←判定" if name == chosen else ""
        logger.info("  %-11s %-12s %5d 行%s" % (name, where,
                                                section["line_count"], mark))

    if chosen:
        logger.info("判定段落 : %s（%s）" % (chosen, why))


# ---------------------------------------------------------------------------
# prompt：規則文字裡的輸出條件要帶編號，所以不能直接貼原文
# ---------------------------------------------------------------------------

def render_extracts():
    """把 EXTRACTS 重新排版成 prompt 用的版本。

    編號是寫在規則裡的，所以條列的行原樣送出去，這裡只在兩個清單的標頭上補一句
    說明 —— AI 看到的編號就是 allowed_conds() 算出來的那些。
    """
    lines = []

    for raw in EXTRACTS.strip().splitlines():
        line = raw.rstrip()
        stripped = line.strip()

        if stripped == _COND_HEADER:
            lines.append("輸出條件（每一條都要判斷，成立的編號全部放進 conds）：")
            continue

        if stripped == _OUTPUT_FIELD:
            lines.append("輸出（編號和上面的輸出條件對應；上面那些條件**一條都"
                         "不成立**時用編號 %s 那一句，conds 給 [\"%s\"]）："
                         % (COND_DEFAULT, COND_DEFAULT))
            continue

        if stripped.startswith(_OUTPUT_FIELD):
            lines.append("輸出（這一條沒有輸出條件，所以 conds 一律給 [\"%s\"]，"
                         "句子就是這一句）：%s"
                         % (COND_DEFAULT, stripped[len(_OUTPUT_FIELD):].strip()))
            continue

        lines.append(line)

    return "\n".join(lines)


def _example_parts(rule):
    """這一條規則的「要取什麼」要取幾個值 —— 看它的句子樣板用到第幾段。

    樣板裡出現 <取到的內容2>（或 <區段2>）就是要兩段，value 在範例裡就要寫成
    陣列。單值規則的樣板只會有不帶序號的那個佔位字串，所以回一段。
    """
    templates = [rule["default"]] + [cond["template"] for cond in rule["conds"]]

    def uses(number):
        marks = (VALUE_PLACEHOLDER_INDEXED % number,
                 SECTION_PLACEHOLDER_INDEXED % number)
        return any(mark in one for one in templates for mark in marks)

    count = 1
    while uses(count + 1):
        count += 1
    return count


def _example_rows():
    """範例的 extracts：一條規則一筆，conds 一律編號 0。

    「全部列出」的規則給兩筆（item 相同、value 不同），因為那是它唯一特別的
    地方；一筆的範例看不出「同一條可以有好幾筆」。
    """
    rows = []
    for rule in EXTRACT_RULES:
        count = _example_parts(rule)
        value = ([EXAMPLE_VALUE] * count) if count > 1 else EXAMPLE_VALUE
        row = {"item": rule["item"], "value": value, "conds": [COND_DEFAULT]}
        rows.append(row)
        if ALL_MATCHES_PHRASE in rule.get("multiple", ""):
            more = dict(row)
            more["value"] = (([EXAMPLE_VALUE_MORE] * count) if count > 1
                             else EXAMPLE_VALUE_MORE)
            rows.append(more)
    return rows


def _example_json(rows, case_id, evidence):
    """把範例排成每一筆一行的 JSON —— 縮排版的話，一份範例就幾十行。

    case_id 給 None 表示 verdict 是空陣列（案例清單是空的那一條路）。
    """
    body = ",\n".join("    " + json.dumps(
        {key: row[key] for key in AI_EXTRACT_KEYS}, ensure_ascii=False)
        for row in rows)
    extracts = ('[\n%s\n  ]' % body) if rows else "[]"
    if case_id is None:
        verdict = "[]"
    else:
        verdict = '[\n    %s\n  ]' % json.dumps(
            {"case_id": case_id, "evidence": evidence}, ensure_ascii=False)
    return '{\n  "extracts": %s,\n  "verdict": %s\n}' % (extracts, verdict)


def _example_case_id():
    """範例的 case_id：合法編號裡的第一個（和 prompt 裡那一行列的順序相同）。

    寫死的話，判 post 的時候範例會給 PRE-001，而那一次的合法編號只有
    POST-xxx —— AI 照著範例填就被擋下、重問。
    """
    return sorted(CASE_TABLE)[0] if CASE_TABLE else UNKNOWN_CASE_ID


def render_example():
    """PROMPT_TEMPLATE 用的範例：一條規則一筆。"""
    return _example_json(_example_rows(), _example_case_id(), EXAMPLE_EVIDENCE)


def render_example_cases_only():
    """PROMPT_TEMPLATE_CASES_ONLY 用的範例。

    extracts 是空陣列 —— 範例裡放一筆的話，AI 會照著填一筆回來，然後在
    _check_names_are_defined() 被擋下（那個階段一個項目名稱都沒定義），變成
    一次沒有必要的重問。
    """
    return _example_json([], _example_case_id(), EXAMPLE_EVIDENCE_SECTION)


def render_example_extracts_only():
    """PROMPT_TEMPLATE_EXTRACTS_ONLY 用的範例。

    verdict 是空陣列 —— 範例裡放一筆的話，AI 會照著填一筆回來，然後在
    _check_verdict_count() 被擋下（這一次一個案例編號都沒定義），變成一次沒有
    必要的重問。和 render_example_cases_only() 反過來。
    """
    return _example_json(_example_rows(), None, "")


def _key_doc(schema):
    return "\n".join(
        '   - "%s"（%s）：%s' % (key, label, note)
        for key, label, note in schema
    )


def build_prompt(log_text, name="", first=0, last=0, whole=False):
    """組 prompt。name／first／last 是這次要判定的段落與它的行號範圍。

    whole＝送進去的是整份 log（不只那一段），那一句規則要換成「判定只能用
    哪幾行」的版本。

    三份樣板依現行規則集挑：

      兩份清單都有            PROMPT_TEMPLATE（兩件事）
      一條額外資訊都沒有      PROMPT_TEMPLATE_CASES_ONLY（階段頁只有案例清單）
      一個案例都沒有          PROMPT_TEMPLATE_EXTRACTS_ONLY（那幾頁還沒寫案例）

    照原樣送出去的話，空的那一半會帶著一份空清單和一句「只能是這幾個之一：」
    （後面什麼都沒有），而 AI 面對空清單會自己發明一個 —— 那會在
    _check_names_are_defined()／_check_verdict_count() 被擋下，變成重問到用完
    還是失敗，而錯誤訊息講的是「item 不是已定義的項目名稱」這種話，離成因很遠。
    """
    unknown_row = {"case_id": UNKNOWN_CASE_ID, "evidence": ""}

    common = dict(
        ai_verdict_count=len(AI_VERDICT_SCHEMA),
        ai_verdict_key_doc=_key_doc(AI_VERDICT_SCHEMA),
        case_ids="、".join(sorted(CASE_TABLE) + [UNKNOWN_CASE_ID]),
        verdict_count_rule=(VERDICT_COUNT_RULE_SINGLE if SINGLE_VERDICT
                            else VERDICT_COUNT_RULE_MULTI),
        verdict_order_rule=(VERDICT_ORDER_RULE_SINGLE if SINGLE_VERDICT
                            else VERDICT_ORDER_RULE_MULTI),
        unknown_row=json.dumps(unknown_row, ensure_ascii=False),
        # 設定值是在讀設定檔時驗過的（_as_line_prefix），所以這裡一定查得到；
        # get 的預設值是防著「設定區被手改成別的字」—— 那時候退回最保守的那一
        # 則（講得最清楚、對哪一種剝法都不會錯），而不是讓 KeyError 炸在組
        # prompt 這一步。
        evidence_verbatim=EVIDENCE_VERBATIM.get(PROMPT_LINE_PREFIX,
                                               EVIDENCE_VERBATIM["none"]),
        cases=CASES.strip(),
        log=log_text.strip(),
        name=name,
        first=first,
        last=last,
    )

    if not EXTRACT_RULES:
        return _fill(PROMPT_TEMPLATE_CASES_ONLY, "PROMPT_TEMPLATE_CASES_ONLY",
                     example=render_example_cases_only(), **common)

    if not CASE_TABLE:
        return _fill(
            PROMPT_TEMPLATE_EXTRACTS_ONLY, "PROMPT_TEMPLATE_EXTRACTS_ONLY",
            cond_default=COND_DEFAULT,
            cond_missing=COND_MISSING,
            extract_count=len(AI_EXTRACT_SCHEMA),
            extract_key_doc=_key_doc(AI_EXTRACT_SCHEMA),
            item_names="、".join(ITEM_NAMES),
            missing_rule=MISSING_RULE_ON if REPORT_MISSING else MISSING_RULE_OFF,
            extracts=render_extracts(),
            example=render_example_extracts_only(),
            example_note=EXAMPLE_NOTE % (COND_DEFAULT, COND_DEFAULT),
            **common)

    section_rule = SECTION_RULE_NONE
    if name and first:
        template, where = ((SECTION_RULE, "SECTION_RULE") if whole
                           else (SECTION_RULE_ONLY, "SECTION_RULE_ONLY"))
        section_rule = _fill(template, where,
                             name=name, first=first, last=last)

    return _fill(
        PROMPT_TEMPLATE, "PROMPT_TEMPLATE",
        cond_default=COND_DEFAULT,
        cond_missing=COND_MISSING,
        extract_count=len(AI_EXTRACT_SCHEMA),
        extract_key_doc=_key_doc(AI_EXTRACT_SCHEMA),
        item_names="、".join(ITEM_NAMES),
        missing_rule=MISSING_RULE_ON if REPORT_MISSING else MISSING_RULE_OFF,
        section_rule=section_rule,
        extracts=render_extracts(),
        example=render_example(),
        example_note=EXAMPLE_NOTE % (COND_DEFAULT, COND_DEFAULT),
        **common)


# ---------------------------------------------------------------------------
# 形狀檢查
# ---------------------------------------------------------------------------

def _check_objects(rows, keys, key):
    if not isinstance(rows, list):
        raise ValueError("%s 不是陣列，而是 %s" % (key, type(rows).__name__))
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("%s 第 %d 筆不是物件，而是 %s"
                             % (key, index + 1, type(row).__name__))
        missing = [name for name in keys if name not in row]
        if missing:
            raise ValueError("%s 第 %d 筆缺少鍵：%s"
                             % (key, index + 1, "、".join(missing)))
        if STRICT_KEYS:
            extra = [name for name in row if name not in keys]
            if extra:
                raise ValueError("%s 第 %d 筆有多餘的鍵：%s"
                                 % (key, index + 1, "、".join(extra)))
        for name in keys:
            value = row[name]
            # conds 是陣列，裡面允許 AI 回數字 —— 只為了少一次沒必要的重問，
            # 組句子前會統一轉成字串。
            if name == "conds":
                if not isinstance(value, list):
                    raise ValueError(
                        "%s 第 %d 筆的 conds 不是陣列，而是 %s；就算只有一條成立"
                        "也要放成陣列" % (key, index + 1, type(value).__name__))
                if not value:
                    raise ValueError(
                        "%s 第 %d 筆的 conds 是空陣列；所有條件都不成立時請給 [\"%s\"]"
                        % (key, index + 1, COND_DEFAULT))
                for item in value:
                    if isinstance(item, bool) or not isinstance(item, (str, int)):
                        raise ValueError(
                            "%s 第 %d 筆的 conds 裡有一個不是字串的編號：%r"
                            % (key, index + 1, item))
                continue
            # value 可以是字串，也可以是字串陣列（要取兩個以上值的規則）。
            # 陣列裡允許數字，組句子前會統一轉成字串。
            if name == "value" and isinstance(value, list):
                if not value:
                    raise ValueError(
                        "%s 第 %d 筆的 value 是空陣列；該條沒命中請給空字串"
                        % (key, index + 1))
                for part in value:
                    if isinstance(part, bool) or not isinstance(part, (str, int, float)):
                        raise ValueError(
                            "%s 第 %d 筆的 value 陣列裡有一段不是字串：%r"
                            % (key, index + 1, part))
                continue
            if not isinstance(value, str):
                raise ValueError("%s 第 %d 筆的 %s 不是字串，而是 %s"
                                 % (key, index + 1, name, type(value).__name__))


# ---------------------------------------------------------------------------
# 值的來源檢查：值必須出自 log
# ---------------------------------------------------------------------------

def _collapse(text):
    return " ".join(text.split())


def _in_log(value, log_text):
    if value in log_text:
        return True
    if COLLAPSE_WHITESPACE_WHEN_CHECKING:
        return _collapse(value) in _collapse(log_text)
    return False


def _is_log_line(value, log_lines):
    if value.strip() in log_lines:
        return True
    if COLLAPSE_WHITESPACE_WHEN_CHECKING:
        collapsed = _collapse(value)
        return any(_collapse(line) == collapsed for line in log_lines)
    return False


def _line_numbers_of(value, log_lines):
    """這一行在 log 裡的所有行號（從 1 開始）。重複的行就回好幾個。"""
    wanted = value.strip()
    collapsed = _collapse(wanted)

    numbers = []
    for number, line in enumerate(log_lines, 1):
        if line.strip() == wanted:
            numbers.append(number)
        elif COLLAPSE_WHITESPACE_WHEN_CHECKING and _collapse(line) == collapsed:
            numbers.append(number)
    return numbers


def _check_evidence_in_section(data, log_lines, first, last):
    """verdict 的 evidence 必須落在這次判定的那一段裡。

    「evidence 是不是 log 裡的完整一行」已經由 _check_values_come_from_log()
    驗過了，這一條驗的是**哪一行**。整份 log 都送進 prompt 的時候（設定區的
    MAIN_SECTIONS 給全部），「拿 post 的某一行來判定 main」是驗得出來的 ——
    而不驗就看不出來：案例編號是真的、句子通順、依據也真的是 log 裡的一行。
    只送那一段時呼叫端會關掉這一關（first／last 給 0），因為 prompt 裡每一行
    本來就都在範圍內。

    同一行文字在 log 裡出現好幾次時，只要**有一次**落在範圍內就算過。log 裡
    重複的行（"Close device"）本來就分不出 AI 指的是哪一次，判成錯會在正常的
    log 上誤擋。
    """
    for index, row in enumerate(data["verdict"]):
        evidence = row["evidence"]
        if not evidence:
            continue

        numbers = _line_numbers_of(evidence, log_lines)
        if not numbers:
            # 不在 log 裡的 evidence 由 CHECK_EVIDENCE_IS_LINE 負責報，它的
            # 訊息也比這裡的清楚。這裡不重複報一次。
            continue

        if any(first <= number <= last for number in numbers):
            continue

        raise ValueError(
            "verdict 第 %d 筆（%s）的 evidence 是 log 的第 %s 行，不在這次要"
            "判定的第 %d 到 %d 行裡 —— 判定只能用那一段：「%s」"
            % (index + 1, row["case_id"],
               "、".join(str(one) for one in numbers), first, last,
               evidence[:60]))


def _check_values_come_from_log(data, log_text):
    log_lines = [line.strip() for line in log_text.splitlines() if line.strip()]

    if CHECK_VALUE_IN_LOG:
        for index, row in enumerate(data["extracts"]):
            # 陣列的每一段都要各自出自 log —— 接好的字串不會出現在 log 裡，
            # 所以不能拿接好的去比。
            for part in _value_parts(row["value"]):
                if part and not _in_log(part, log_text):
                    raise ValueError(
                        "extracts 第 %d 筆（%s）的 value「%s」在 log 裡找不到，"
                        "不要回 log 裡沒有的內容"
                        % (index + 1, row["item"], part))

    if CHECK_EVIDENCE_IS_LINE:
        for index, row in enumerate(data["verdict"]):
            evidence = row["evidence"]
            if evidence and not _is_log_line(evidence, log_lines):
                raise ValueError(
                    "verdict 第 %d 筆（%s）的 evidence 不是 log 裡的完整一行："
                    "「%s」" % (index + 1, row["case_id"], evidence[:60]))


# ---------------------------------------------------------------------------
# 案例欄位：由程式查表填入，不由 AI 回
# ---------------------------------------------------------------------------

def _check_verdict_count(data):
    """SINGLE_VERDICT 開著時，verdict 只能有一筆。

    這是**程式**在守這條線，不是只在 prompt 裡拜託 AI —— 回兩筆就擋下、觸發重問。
    程式守不了的是「挑得對不對」：好幾個案例都成立時它有沒有照清單順序挑先定義的
    那一個，那是語意，驗不了。
    """
    rows = data["verdict"]

    if not CASE_TABLE:
        # 案例清單是空的：prompt 要它 verdict 給 []（判定那一筆由程式填）。
        # 自己編一個回來就擋下、重問 —— 不擋的話那個編號會在 _fill_case() 裡
        # 變成 KeyError，而那是個看不出成因的 traceback。
        if rows:
            raise ValueError(
                "這一次沒有案例清單可以對，verdict 應該給空陣列 []，"
                "但回了 %d 筆（%s）"
                % (len(rows), "、".join(row["case_id"] for row in rows)))
        return

    if not SINGLE_VERDICT:
        return

    if len(rows) != 1:
        found = "、".join(row["case_id"] for row in rows) or "一筆都沒有"
        raise ValueError(
            "verdict 回了 %d 筆（%s），但這份設定只接受一筆 —— "
            "好幾個案例都成立時，挑「案例清單」裡先定義的那一個，只回一筆"
            % (len(rows), found))


def _check_names_are_defined(data):
    if CHECK_ITEM_NAME:
        for index, row in enumerate(data["extracts"]):
            if row["item"] not in RULE_BY_ITEM:
                raise ValueError(
                    "extracts 第 %d 筆的 item「%s」不是已定義的項目名稱，"
                    "只能是：%s" % (index + 1, row["item"], "、".join(ITEM_NAMES)))

    for index, row in enumerate(data["verdict"]):
        case_id = row["case_id"]
        if case_id != UNKNOWN_CASE_ID and case_id not in CASE_TABLE:
            raise ValueError(
                "verdict 第 %d 筆的 case_id「%s」不是已定義的案例編號，"
                "只能是：%s" % (index + 1, case_id,
                               "、".join(sorted(CASE_TABLE) + [UNKNOWN_CASE_ID])))


def _fill_case(row):
    case_id = row["case_id"]
    source = UNKNOWN_CASE if case_id == UNKNOWN_CASE_ID else CASE_TABLE[case_id]
    return {
        "case_id": case_id,
        "case_name": source["case_name"],
        "root_cause": source["root_cause"],
        "action": source["action"],
        "evidence": row["evidence"],
    }


# ---------------------------------------------------------------------------
# 句子組裝：由程式用樣板組，AI 只回編號
# ---------------------------------------------------------------------------

def _value_parts(value):
    """把 AI 回的 value 正規化成「各段字串」的清單。

    單值規則回字串，就是一段；多值規則回陣列，就是幾段。數字也接受，統一轉字串。
    """
    if isinstance(value, list):
        return [part if isinstance(part, str) else str(part) for part in value]
    return [value if isinstance(value, str) else str(value)]


def _break_lines(template):
    """樣板裡的 <換行> 換成真的換行。見 LINE_BREAK_MARK。"""
    if not LINE_BREAK_MARK:
        return template
    return template.replace(LINE_BREAK_MARK, "\n")


def _fenced(part):
    """一段區段 → 圍在程式碼框裡的三行以上。太長就截斷並在框後面補一句。

    截斷是**照字元數**，不湊整行 —— SECTION_MAX_CHARS 說幾個字就是幾個字。切在
    半行中間的話，框裡最後那一行會看起來像壞掉的資料，但緊接著的那一句話就講明
    了是截斷，而湊整行會讓「上限 300」變成一個對不上的數字。
    """
    text = part
    cut = ""
    if SECTION_MAX_CHARS and len(text) > SECTION_MAX_CHARS:
        total = len(text)
        text = text[:SECTION_MAX_CHARS]
        if SECTION_CUT:
            cut = "\n" + _fill(SECTION_CUT, "SECTION_CUT",
                               shown=len(text), total=total,
                               rest=total - len(text))
        # 截斷了一定要講一聲：票上少掉的那一段是 log 的內容，而從票上看不出來。
        logger.warn("區段被截斷：%d → %d 字元（設定區的 SECTION_MAX_CHARS）"
                    % (total, len(text)))

    return "%s\n%s\n%s%s" % (CODE_FENCE_OPEN, text, CODE_FENCE_CLOSE, cut)


def _render_text(template, parts):
    """把樣板裡的佔位字串換成取到的值。

    先換帶序號的（<取到的內容1>、<取到的內容2>…），再換不帶序號的那個 ——
    不帶序號的一律等於第一段，單值規則因此和改之前完全一樣。<區段N> 同一套規
    則，只是換進去的那一段會被圍在程式碼框裡。

    <換行> 在**換值之前**先換成換行：這樣換的只有樣板。取到的值裡剛好也有這四
    個字的話照原樣留著 —— 值是 log 裡的原文，不該被樣板的記號改掉。
    """
    text = _break_lines(template)
    for number, part in enumerate(parts, start=1):
        # 先確定樣板裡真的有這個佔位字串才組框 —— _fenced() 會截斷並喊一聲，
        # 不分青紅皂白先算的話，一條規則只用 <區段> 也會收到 <區段1> 那一次的
        # 警告，同一件事喊兩遍。
        mark = SECTION_PLACEHOLDER_INDEXED % number
        if mark in text:
            text = text.replace(mark, _fenced(part))
        text = text.replace(VALUE_PLACEHOLDER_INDEXED % number, part)
    first = parts[0] if parts else ""
    if SECTION_PLACEHOLDER in text:
        text = text.replace(SECTION_PLACEHOLDER, _fenced(first) if first else "")
    return text.replace(VALUE_PLACEHOLDER, first)


def _template_for(rule, cond):
    if cond == COND_MISSING:
        return MISSING_TEMPLATE.replace("<項目名稱>", rule["item"])
    if cond == COND_DEFAULT:
        return rule["default"]
    return rule["conds"][int(cond) - 1]["template"]


def _render_rows(row, index):
    """照 conds 裡的每個編號各選一個樣板，組出一到多筆輸出。

    AI 在這一步只貢獻了編號和值，句子的每一個字都來自 EXTRACTS。
    conds 有幾個編號就回幾筆，item 與 value 相同、text 不同。
    """
    rule = RULE_BY_ITEM[row["item"]]
    allowed = allowed_conds(rule)

    # 去重並保序：AI 回了重複的編號不該變成重複的句子。
    conds = []
    for raw in row["conds"]:
        cond = str(raw).strip()
        if cond not in allowed:
            raise ValueError(
                "extracts 第 %d 筆（%s）的 conds 裡的「%s」不是這條規則的合法編號，"
                "只能是：%s" % (index + 1, row["item"], cond, "、".join(allowed)))
        if cond not in conds:
            conds.append(cond)

    special = [cond for cond in conds if cond in (COND_DEFAULT, COND_MISSING)]
    if special and len(conds) > 1:
        raise ValueError(
            "extracts 第 %d 筆（%s）的 conds 把「%s」和其他編號放在一起：%s；"
            "「%s」與「%s」只能單獨出現"
            % (index + 1, row["item"], special[0], "、".join(conds),
               COND_DEFAULT, COND_MISSING))

    # 編號由小到大，"0" / "X" 這時一定是單獨一個，不會進到排序裡比較。
    conds.sort(key=lambda cond: int(cond) if cond.isdigit() else 0)

    parts = _value_parts(row["value"])
    # 輸出的 value 永遠是字串：多段的接起來，單段的就是它本身。
    value = MULTI_VALUE_JOIN.join(parts) if len(parts) > 1 else parts[0]

    return [{
        "item": row["item"],
        "value": value,
        "text": _render_text(_template_for(rule, cond), parts),
    } for cond in conds]


# ---------------------------------------------------------------------------
# 串成一個 parse
# ---------------------------------------------------------------------------

def _fill(template, where, **values):
    """把值塞進樣板。樣板是人手改的，所以錯誤訊息要講清楚是哪一個、可以用什麼。

    第二個參數**一定要叫 where，不能叫 name**：`**values` 收的是樣板的佔位字
    串，而 `{name}` 是其中之一（build_prompt 與 section_summary 都傳 name=），
    參數同名的話 Python 會說「_fill() got multiple values for argument 'name'」。
    """
    try:
        return template.format(**values)
    except KeyError as exc:
        raise ValueError(
            "樣板 %s 裡有不認得的佔位字串 {%s}，可以用的只有：%s"
            % (where, exc.args[0],
               "、".join("{%s}" % key for key in sorted(values))))
    except (IndexError, ValueError) as exc:
        # ValueError 也接：格式規格打錯（{x:z}）走這一條，而不接的話使用者看到
        # 的是一個沒提到樣板名字的原始例外。
        raise ValueError(
            "樣板 %s 的大括號有問題（%s）；要印出大括號本身請寫成 {{ 與 }}"
            % (where, exc))


def render_notes():
    """把 NOTES 排成 summary 裡的「測項說明」區塊。沒有說明就回空字串。

    回空字串而不是「（無）」：這一段是 Confluence 上寫給人看的補充，沒寫很正常，
    印一個空標題反而像漏了東西。
    """
    if not NOTES:
        return ""

    lines = []
    for one in NOTES:
        if len(NOTES) > 1 and one.get("path"):
            lines.append(_fill(SUMMARY_NOTE_SOURCE, "SUMMARY_NOTE_SOURCE",
                               path=one["path"]))
        # 一份說明可能好幾段，每一段都要縮排，不然第二段會貼到行首看起來像標題。
        for piece in one["text"].split("\n"):
            piece = piece.strip()
            if piece:
                lines.append(SUMMARY_NOTE_INDENT + piece)

    return _fill(SUMMARY_NOTE_BLOCK, "SUMMARY_NOTE_BLOCK",
                 notes="\n".join(lines))


def render_section():
    """summary 裡「判定段落」那一行。"""
    if not SECTION:
        return SUMMARY_SECTION_NONE

    first, last = SECTION_RANGE
    return _fill(SUMMARY_SECTION, "SUMMARY_SECTION",
                 name=SECTION, first=first, last=last, why=SECTION_WHY)


def render_test_result():
    """summary 裡「測試結果」那一行 —— log 自己講的整次判定。"""
    result = TEST_RESULT or {}
    if not result.get("present"):
        return SUMMARY_TEST_RESULT_NONE

    verdict = (result.get("verdict_text") or result.get("verdict")
               or SUMMARY_TEST_RESULT_NO_VERDICT)

    # 算不出時長就換一句樣板，不要印一個空的括號 —— 空括號看起來像資料漏了，
    # 而實際上是 log 裡那一行的時間格式變了（原文仍在 03_report.json 裡）。
    if not result.get("duration"):
        return _fill(SUMMARY_TEST_RESULT_NO_TIME, "SUMMARY_TEST_RESULT_NO_TIME",
                     verdict=verdict)

    return _fill(SUMMARY_TEST_RESULT, "SUMMARY_TEST_RESULT",
                 verdict=verdict,
                 duration=result.get("duration", ""),
                 start_time=result.get("start_time", ""),
                 end_time=result.get("end_time", ""))


def no_cases_verdict():
    """案例清單是空的時候，報告上那一筆判定。

    形狀和 AI 回來、parse 過、_fill_case() 填完的那一筆一樣，所以
    render_summary() 與 build_report_json() 都不必知道這條路存在。

    額外資訊還有的時候也走這裡：那一次 AI 只回 extracts（prompt 要它 verdict
    給 []），判定這一筆由程式接上去。
    """
    return [{
        "case_id": NO_CASES_CASE_ID,
        "case_name": NO_CASES_CASE["case_name"],
        "root_cause": NO_CASES_CASE["root_cause"],
        "action": NO_CASES_CASE["action"],
        # 判定依據留空：沒有案例可以對，就沒有「依據哪一行」這回事。
        # 編一行 log 進去的話，看報告的人會以為真的判過了。
        "evidence": "",
    }]


def ai_failed_verdict():
    """AI 那一通打不通時，報告上那一筆判定。

    形狀和 no_cases_verdict() 一樣（也就是和 AI 回來、parse 過、_fill_case()
    填完的那一筆一樣），所以 render_summary() 與 build_report_json() 都不必知
    道這條路存在。
    """
    return [{
        "case_id": AI_FAILED_CASE_ID,
        "case_name": AI_FAILED_CASE["case_name"],
        "root_cause": AI_FAILED_CASE["root_cause"],
        "action": AI_FAILED_CASE["action"],
        # 判定依據留空：根本沒判過，編一行 log 進去會讓人以為判過了。
        "evidence": "",
    }]


def ai_failed_data():
    """AI 那一通打不通時，拿來組報告的那一份 data。

    extracts 給空的 —— 那些規則**根本沒被問**。額外資訊那一區因此印
    「（沒有抓到額外資訊）」（EXTRACT_RULES 不是空的，所以不會整區消失）。
    那句話和「有問、這次沒命中」長得一樣，分得開的地方是判定那一筆寫著
    AI 分析失敗 —— 兩行是一起讀的。
    """
    return {"extracts": [], "verdict": ai_failed_verdict()}


def no_cases_data():
    """兩份清單都空的時候，拿來組報告的那一份 data（完全沒有呼叫 AI）。

    extracts 給空的：那條路上一條額外資訊規則都沒有，而 render_summary() 看
    EXTRACT_RULES 是空的就整區不出現 —— 和正常判 pre／post 時一樣。
    """
    return {"extracts": [], "verdict": no_cases_verdict()}


def render_summary(data, log_name=""):
    """把 parse 後的 data 組成給人看的 summary 字串。

    這個函式只負責把資料塞進樣板，所有文字都在上面的 SUMMARY_* 常數裡。
    """
    lines = [
        _fill(SUMMARY_EXTRACT_LINE, "SUMMARY_EXTRACT_LINE",
              index=index + 1,
              item=row["item"],
              value=row["value"] or SUMMARY_EMPTY_VALUE,
              text=row["text"].replace("\n", "\n" + SUMMARY_EXTRACT_INDENT))
        for index, row in enumerate(data["extracts"])
    ]

    blocks = [
        _fill(SUMMARY_VERDICT_BLOCK, "SUMMARY_VERDICT_BLOCK",
              index=index + 1, **row)
        for index, row in enumerate(data["verdict"])
    ]

    extracts = "\n".join(lines) if lines else SUMMARY_EMPTY

    # 額外資訊那一區：規則集裡一條都沒有（階段頁）就整區不出現。「這次沒命中」
    # 和「這個階段根本沒有額外資訊規則」不一樣，而 0 筆看起來是前者。
    extract_block = SUMMARY_EXTRACT_BLOCK_NONE
    if EXTRACT_RULES:
        extract_block = _fill(SUMMARY_EXTRACT_BLOCK, "SUMMARY_EXTRACT_BLOCK",
                              extract_count=len(data["extracts"]),
                              extracts=extracts)

    return _fill(
        SUMMARY_TEMPLATE, "SUMMARY_TEMPLATE",
        title=SUMMARY_TITLE,
        log_name=log_name,
        rules_source=RULES_SOURCE,
        test_result=render_test_result(),
        section=render_section(),
        notes=render_notes(),
        extract_block=extract_block,
        extract_count=len(data["extracts"]),
        verdict_count=len(data["verdict"]),
        extracts=extracts,
        verdict=SUMMARY_VERDICT_SEPARATOR.join(blocks) if blocks else SUMMARY_EMPTY,
    )


def make_parser(log_text, first=0, last=0):
    """回一支 parse 給 ask() 用。包成閉包是因為檢查需要 log 原文。

    所有檢查都必須在這個 parse 裡面，失敗才吃得到 ask() 的重問；
    搬到 ask() 回來之後做，重問永遠觸發不到（見 ai_utils.as_json 的註解）。

    first／last 是「判定只能用這幾行」的範圍，相對於 log_text 本身。送進
    prompt 的就只有那一段時給 0 —— 送什麼就是範圍，不必再驗一次。
    """
    raw_lines = log_text.splitlines()

    def parse(text):
        # 原始回覆進 DEBUG —— 重問時這一支會被叫第二次，所以**被擋下來的那一
        # 份也留得住**。「AI 回了什麼」和「程式為什麼不收」要能對照，不然格式
        # 類的問題只能用猜的。
        logger.debug("AI 原始回覆（%d 字元）：\n%s", len(text or ""), text)

        # 也留一份在模組上。這裡是唯一拿得到原文的地方 —— ask() 失敗時丟的
        # AiError 只帶 parse 丟出來的那句話，沒有帶原文（見 _last_ai_reply）。
        # 記在檢查之前，所以**被擋下來的那一份也記得住**，而那正是要看的。
        global _last_ai_reply
        _last_ai_reply = text or ""

        data = ai_utils.as_json(text, require=("extracts", "verdict"))

        # 一、形狀
        _check_objects(data["extracts"], AI_EXTRACT_KEYS, "extracts")
        _check_objects(data["verdict"], AI_VERDICT_KEYS, "verdict")

        # 二、verdict 的筆數
        _check_verdict_count(data)

        # 三、案例編號的查表驗證
        _check_names_are_defined(data)

        # 四、值的來源驗證
        _check_values_come_from_log(data, log_text)

        # 五、evidence 落在這次判定的那一段裡
        if CHECK_EVIDENCE_IN_SECTION and first:
            _check_evidence_in_section(data, raw_lines, first, last)

        # 六、用樣板組句子（編號不合法會在這裡擋下）
        #     一筆的 conds 有幾個編號就展開成幾筆。
        rendered = []
        for index, row in enumerate(data["extracts"]):
            rendered.extend(_render_rows(row, index))
        data["extracts"] = rendered

        # 七、案例欄位查表填入
        data["verdict"] = [_fill_case(row) for row in data["verdict"]]
        return data

    return parse


# ---------------------------------------------------------------------------
# 把報告寫成 JSON 檔
# ---------------------------------------------------------------------------

def report_output_path(from_argv):
    """決定報告 JSON 寫到哪裡。回空字串表示不寫。

    命令列的 -o 優先，而且照一般習慣相對於執行時的工作目錄（argparse 拿到的就是
    原樣，不動它）。沒給 -o 才看設定區的 REPORT_OUT，而那個的相對路徑是相對於
    本腳本所在的資料夾 —— 和 RULES_JSON 同一個規則。
    """
    if from_argv:
        return from_argv

    configured = (REPORT_OUT or "").strip()
    if not configured:
        return ""

    if os.path.isabs(configured):
        return configured
    return os.path.join(_HERE, configured)


def build_report_json(data, report, log_path):
    """把一次分析的結果組成要寫進檔案的物件。

    鍵用的是 EXTRACT_KEYS／VERDICT_KEYS，不是把 data 的列整個倒出來 —— AI 回的
    列上還有 conds 這種只在過程中用到的鍵，那是「AI 選了哪幾個編號」，不是報告
    的內容，流出去只會讓接手的人以為那也是契約的一部分。
    """
    return {
        "title": SUMMARY_TITLE,
        "log": log_path,
        # 兩步跑的時候，log 的內容是從這一份 JSON 來的，不是從上面那個路徑讀
        # 的。直接讀檔時是空字串。
        "log_json": LOG_JSON_SOURCE,
        "rules_source": RULES_SOURCE,
        # 這一次**有幾條額外資訊規則**，不是抓到幾筆。接手的程式要分得出
        # 「這次沒命中」（有規則、extracts 是空的）和「根本沒有額外資訊規則」
        # —— 第 4 步的「額外資訊」那一區就靠它決定要不要整區
        # 不印。報告裡沒有這個鍵時，那一區照常印。
        # 扣掉被「適用案例」擋掉的那幾條（見 GATED_AWAY）—— 這個數字的意思是
        # 「這一次有幾條適用的規則」，第 4 步靠它決定那一區要不要整區不出現。
        "extract_rules": max(0, len(EXTRACT_RULES) - GATED_AWAY),
        # 判定的是哪一段。接手的程式要能分出「這份報告在講 pre」和「在講
        # main」，而從案例編號上看不出來 —— 編號是 Confluence 上寫的，哪一頁
        # 都可以叫 CASE-001。
        "section": {"name": SECTION,
                    "lines": list(SECTION_RANGE),
                    "why": SECTION_WHY},
        # log 自己講的整次判定（post 之後那個結果區塊）。和 section 分開放：一個是
        # log 直接講的事實，一個是這支腳本挑的段落，接手的程式要分得出來。
        "test_result": {
            "present":    bool(TEST_RESULT.get("present")),
            "verdict":    TEST_RESULT.get("verdict", ""),
            "passed":     (TEST_RESULT.get("verdict", "") in PASS_VERDICTS
                           if TEST_RESULT.get("present") else None),
            "duration":   TEST_RESULT.get("duration", ""),
            "start_time": TEST_RESULT.get("start_time", ""),
            "end_time":   TEST_RESULT.get("end_time", ""),
            "lines":      TEST_RESULT.get("lines"),
        },
        # AI 那一通怎麼掛的。**沒掛就是 None**，不是一個空物件 —— 接手的程式
        # 一個 if 就分得出來，而空物件還要再看裡面有沒有東西。
        #
        # 為什麼進報告而不是只留在 run.log：AI_FAIL_REPORT 開著的時候這一支
        # **回 0**，所以從回傳值上看不出 AI 掛過，而報告照樣產、照樣 emit 到票
        # 上。看票的人翻不到 run.log，所以「這一份報告是在 AI 掛掉的情況下產
        # 的、它回了這些東西」必須跟著報告走。
        "ai_error": AI_ERROR,
        "notes": [{"text": one.get("text", ""), "source": one.get("path", "")}
                  for one in NOTES],
        "extracts": [{key: row.get(key, "") for key in EXTRACT_KEYS}
                     for row in data["extracts"]],
        "verdict": [{key: row.get(key, "") for key in VERDICT_KEYS}
                    for row in data["verdict"]],
        "report": report,
    }


def write_report_json(path, payload):
    """寫檔。成功回 True，寫不進去回 False（報告已經印在 stdout 上了）。

    寫不進去**不讓整支失敗**：報告本身已經印出來了，分析也真的做完了，為了一個
    寫檔權限把結果丟掉不划算。但要大聲講，不然會以為檔案寫好了。
    """
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        try:
            os.makedirs(folder)
        except (IOError, OSError) as exc:
            logger.warn("建不出資料夾 %s（%s），報告沒寫成檔案"
                        % (folder, getattr(exc, "strerror", exc)))
            return False

    text = json.dumps(payload, ensure_ascii=False, indent=2)
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    except (IOError, OSError) as exc:
        logger.warn("寫不進 %s（%s），報告沒寫成檔案"
                    % (path, getattr(exc, "strerror", exc)))
        return False

    logger.info("報告     : %s（%d 字元）" % (path, len(text)))
    return True


def main_report():
    global SECTION, SECTION_WHY, SECTION_RANGE, TEST_RESULT, LOG_JSON_SOURCE
    global AI_ERROR

    # 每次重置。同一個行程裡只會跑一次，但 host 模式與測試會連著呼叫好幾次，
    # 而上一次留下來的 AI_ERROR 會讓這一次的報告附上**上一份** log 的錯誤 ——
    # 那種錯不會報，只會讓人去查一個已經修好的問題。
    AI_ERROR = None

    # Windows 的主控台預設不是 UTF-8，中文會變亂碼或直接丟 UnicodeEncodeError。
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(
        description="把切好段的 log JSON 和 Confluence 收下來的規則 JSON "
                    "合起來分析",
        epilog='例：add_analysis_note.py log mylog.log --json --text > 01_log.json'
               ' && %(prog)s --log-json 01_log.json -o 03_report.json')
    parser.add_argument("--log-json", metavar="JSON",
                        help="【預設的跑法】吃 log 子指令的 --json --text 產的"
                             "那一份：裡面已經切好段、帶著每一段的原文，"
                             "所以這一步不再讀 log 檔")
    parser.add_argument("log", nargs="?", metavar="log 路徑",
                        help="一步跑完用的：直接給 log，這支自己切段"
                             "（結果和 --log-json 相同）。"
                             "和 --log-json 不能一起給；兩個都不給就用設定區的"
                             " LOG_FILENAME（預設是空的，所以一定要給一個）")
    parser.add_argument("--paths", action="append", metavar="路徑",
                        help="頁面階層的路徑，逗號分隔，例如 "
                             '"v1.0, ssd, feat, p1"。給了就先去 Confluence 收一次'
                             "規則並覆寫 RULES_JSON；可以重複給好幾條")
    parser.add_argument("--rules", metavar="JSON",
                        help="臨時改讀別的規則 JSON，不動設定區的 RULES_JSON")
    parser.add_argument("-o", "--out", metavar="JSON",
                        help="把報告也寫成這個 JSON 檔（相對於執行時的工作目錄）；"
                             "不給就看設定區的 REPORT_OUT，那個也空的就只印在畫面上")
    parser.add_argument("--phase", metavar="段落", choices=SECTION_NAMES,
                        help="指定判定哪一段（%s）；不給就自動挑第一個失敗的"
                             "那一段（照 JSON 裡各段自己的判定，不掃 log）"
                             % "／".join(SECTION_NAMES))
    parser.add_argument("--dry-run", action="store_true",
                        help="把 prompt 印出來就結束，不呼叫 AI"
                             "（看切段對不對、送進去的是哪幾行）")
    parser.add_argument("--facts", action="store_true",
                        help="只把從 log 讀到的內容印成 JSON 就結束："
                             "整次的判定（PASS／FAIL）、執行時間、"
                             "device／pattern 欄位、五段的行號與原文。"
                             "不需要規則、不呼叫 AI")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（一律走 stderr）")
    args = parser.parse_args()
    logger.set_verbose(args.verbose)

    if args.log_json and args.log:
        raise SystemExit(
            "--log-json 和 log 路徑不能一起給：一份已經切好段了，一份要現場切，"
            "兩份不保證是同一個檔案的內容。\n"
            "（要分析 %s 就不要給 --log-json；要用那份 JSON 就不要給 log 路徑）"
            % args.log)
    if args.rules and args.paths:
        raise SystemExit("--rules 和 --paths 不能一起給：一個是「讀現成的這份」，"
                         "一個是「現在去收一份」。")

    # log 參數本來是規則 JSON 的位置（舊版的第一個參數），所以指到 .json 時特別
    # 提一句 —— 不然它會被當成 log 讀進去，然後得到一個「AI 什麼都沒抓到」的
    # 結果，而那個結果看起來像規則寫壞了，離成因很遠。
    if args.log and args.log.lower().endswith(".json"):
        logger.warn("第一個參數現在是 **log 的路徑**，不是規則 JSON。")
        logger.warn("要指定規則檔請用 --rules %s。" % args.log)

    # 規則：--paths 就現在去收，否則讀現成的那一份。
    #
    # 「收」和「載」分成兩步，中間夾著切段 —— 載的時候要知道判定哪一段（段落
    # 不同、案例清單就不同），而那要先把 log 切開才知道。
    if args.paths:
        code, out = collect_rules(args.paths)
        if code == 2:
            logger.error("規則沒收到（收集腳本回 2），不分析 —— 少收一頁的規則拿去跑"
                         "分析只會得到安靜的錯答案。")
            return 1
        if code == 1:
            logger.warn("收集腳本回報格式問題（見上面），JSON 照產，繼續分析。")
        rules_path = out
    else:
        rules_path = args.rules or RULES_JSON

    # log 從哪來：一份現成的 JSON（已經切好段），或一個 log 檔（現場切）。
    #
    # 兩條路在這裡就匯合成同樣的三樣東西 —— doc、log_text、log_path ——
    # 底下每一步都只看這三個，所以不會有「JSON 那條路少走了某個檢查」。
    if args.log_json:
        LOG_JSON_SOURCE = os.path.abspath(args.log_json)
        doc, log_text, log_path = load_log_doc(LOG_JSON_SOURCE)
    else:
        # log 的路徑照一般命令列習慣，相對於執行時的工作目錄；設定區的
        # LOG_FILENAME 則相對於這個檔案所在的資料夾，和 RULES_JSON 一致。
        if args.log:
            log_path = os.path.abspath(args.log)
        elif LOG_FILENAME:
            log_path = os.path.join(_HERE, LOG_FILENAME)
        else:
            logger.error("要分析哪一份 log？在命令列給一個路徑，"
                         "或填設定區的 LOG_FILENAME。")
            return 1

        if not os.path.isfile(log_path):
            logger.error("找不到 log：%s" % log_path)
            if os.path.isdir(log_path):
                logger.error("（那是一個目錄，不是檔案）")
            return 1

        # utf-8-sig：log 由 Windows 上的工具產生，而那邊的編輯器會在檔頭寫一個
        # BOM。用 utf-8 讀的話那三個位元組會變成第一行開頭的一個看不見的字元，
        # 症狀是「第一行就是比對不到」，而肉眼看那一行完全正常。沒有 BOM 時行為
        # 與 utf-8 相同。pps_log_utils 讀檔用的也是這一個，兩邊一致。
        with open(log_path, "r", encoding="utf-8-sig",
                  errors="replace") as handle:
            log_text = handle.read()

        doc = split_log(log_text, path=log_path)

    if not log_text.strip():
        logger.error("log 是空的：%s" % (LOG_JSON_SOURCE or log_path))
        return 1

    # 挑段落 → 載那一段的案例清單。
    TEST_RESULT = doc.get("test_result") or {}

    # --facts 在挑段落**之前**就結束：切不出階段的 log 會讓 pick_section()
    # 直接失敗，而那種 log 正是最需要看一眼內容的。
    if args.facts:
        print(json.dumps(collect_facts(doc, log_path),
                         ensure_ascii=False, indent=2))
        logger.info("--facts：log 的內容印在 stdout，沒有讀規則也沒有呼叫 AI。")
        return 0

    section, why = pick_section(doc, args.phase or "")
    phase = PHASE_BY_SECTION[section]

    sent_text, first, last = section_lines(doc, section)
    SECTION, SECTION_WHY, SECTION_RANGE = section, why, (first, last)

    if not first:
        # present 但一行都沒有：結束標記就落在它的第一行，而那一行屬於下一段。
        logger.error("%s 段一行都沒有，沒有東西可以判定 —— 它的結束標記就落在第一行。"
                     % section)
        logger.error("（--phase 可以指定別的段）")
        return 1

    load_rules(rules_path, phase)

    # 送進 prompt 的是哪些行：
    #
    #   pre／post 只送那一段。那兩頁上沒有額外資訊規則，所以沒有「規則指到別
    #             一段」的問題，而送整份只是讓 prompt 大好幾倍。
    #   main      看設定區的 MAIN_SECTIONS，預設也只送那一段。
    #
    # _check_evidence_in_section()（evidence 落在第幾行）只有在**整份** log 都
    # 送進去時才開：行號是拿 AI 回的那一行去 prompt 裡的文字數出來的，送的不是
    # 整份的話數出來的是「第幾行**在送出去的那幾段裡**」，和段落的絕對行號不是
    # 同一個座標系 —— 開著會把每一筆都擋掉。而送的只有那一段時，那一關本來就
    # 沒有東西可以擋：prompt 裡每一行都在範圍內。
    whole = set(MAIN_SECTIONS) == set(pps_log_utils.SECTION_ORDER)
    if phase:
        check_first, check_last = 0, 0
        sent_what = "%s 段的第 %d - %d 行" % (section, first, last)
    elif whole:
        sent_text = log_text
        check_first, check_last = first, last
        sent_what = "整份 log，判定限第 %d - %d 行" % (first, last)
    else:
        unknown = [one for one in MAIN_SECTIONS
                   if one not in pps_log_utils.SECTION_ORDER]
        if unknown:
            logger.error("設定區的 MAIN_SECTIONS 有不認得的段落名稱：%s"
                         % "、".join(unknown))
            logger.error("可以用的是：%s"
                         % "、".join(pps_log_utils.SECTION_ORDER))
            return 2
        sent_text = sections_text(doc, MAIN_SECTIONS)
        check_first, check_last = 0, 0
        if not sent_text.strip():
            logger.error("MAIN_SECTIONS 那幾段（%s）在這份 log 裡一行都沒有，"
                         "prompt 裡會沒有 log。" % "、".join(MAIN_SECTIONS))
            return 1
        sent_what = ("%s 段的第 %d - %d 行" % (section, first, last)
                     if tuple(MAIN_SECTIONS) == (section,)
                     else "%s 這幾段（%s 是第 %d - %d 行）"
                          % ("、".join(MAIN_SECTIONS), section, first, last))

    # 行首前綴剝到剩多少（見設定區的 PROMPT_LINE_PREFIX）。剝完的那一份才是
    # 「送出去的 log」—— 守門比對的也是它（make_parser 收的是同一個變數），所以
    # AI 照剝好的樣子回一行，不會被判成「不是 log 裡的完整一行」。
    #
    # 剝不動行數，所以 first／last 這組絕對行號照樣對得上。
    full_text = sent_text
    sent_text, prefix_back = trim_log_text(sent_text, PROMPT_LINE_PREFIX)

    prompt = build_prompt(sent_text, name=section, first=first, last=last,
                          whole=whole)
    provider, url, share_code = ai_utils.split_connection(AI_CONNECTION)
    # shareCode 全值進 DEBUG（所以只落在 run.log，不送那個系統的畫面）。
    # ai_utils 那邊只記長度 —— 對「冒號切在哪裡」夠用，但對「是不是換了一組」
    # 不夠。這是使用者明確要的。
    logger.debug("shareCode : %s", share_code)

    # 這幾行走 stderr，stdout 就只有 JSON。
    logger.info("log      : %s（%d 字元）" % (log_path, len(log_text)))
    if LOG_JSON_SOURCE:
        logger.info("log JSON : %s（已經切好段，沒有再讀 log 檔）" % LOG_JSON_SOURCE)
    print_sections(doc, section, why)
    print_test_result(doc)
    warn_verdict_mismatch(doc)
    # 這一次到底會不會問 AI。兩份清單都空的時候才完全不問 —— 只缺案例清單的
    # 話，額外資訊那一半照問（那正是使用者要的東西）。
    # 真的要打 AI 之前才檢查範本值：--dry-run 與 --facts 都不呼叫 AI，
    # 沒填 key 也該讓它們跑得起來。
    if not args.dry_run and not args.facts \
            and _complain_placeholder(("AI_CONNECTION", "AI_API_KEY"),
                                      "設定區的「AI」那一段"):
        return 1

    ask_ai = bool(EXTRACT_RULES or CASE_TABLE)

    # 端點／shareCode／prompt 這三行只有真的要問 AI 時才印。不問的時候印了會
    # 誤導 —— 看起來像「送出去了」，而其實那條路一個 byte 都不會送。
    if ask_ai:
        logger.info("端點     : %s" % url)
        logger.info("shareCode: %d 字元" % len(share_code))
        logger.info("prompt   : %d 字元（送進去的是 %s）"
                    % (len(prompt), sent_what))
        # 前綴剝掉之後省了多少。印出來是因為「prompt 太大」是這一支最常見的失敗
        # 成因，而要判斷「還要不要再剝」只能看這個數字 —— 省了八成的話剩下的大
        # 頭是規則清單，再剝也沒用。
        if PROMPT_LINE_PREFIX != "full":
            saved = len(full_text) - len(sent_text)
            logger.info("  ↑ 行首前綴剝到 %s，log 那一段 %d → %d 字元（省 %d，%.0f%%）"
                        % (PROMPT_LINE_PREFIX, len(full_text), len(sent_text),
                           saved,
                           100.0 * saved / len(full_text) if full_text else 0.0))
        # 全文走 DEBUG：-v 才印。真的送出去的就是這一份（下面交給
        # ai_utils.ask() 的是同一個變數），重問那一次送的是這一份再加上
        # ai_utils.REASK_HINT。要單獨拿這一份就用 --dry-run（走 stdout）。
        logger.debug("prompt 全文：\n%s", prompt)
    logger.info("規則來源 : %s" % RULES_SOURCE)
    for rule in EXTRACT_RULES:
        # 掛了案例的規則要在這裡就看得見：它可能整條不出現在票上，而那是設計好
        # 的行為。事後才從「票上少一行」回推，比現在多印幾個字貴得多。
        gated = ONLY_CASES_BY_ITEM.get(rule["item"])
        logger.info("規則     : %-6s %-7s 條件 %d 條，可回 %s%s"
                    % (rule["ident"], rule["item"], len(rule["conds"]),
                       "/".join(allowed_conds(rule)),
                       "，只在案例 %s" % "、".join(gated) if gated else ""))
    where_cases = ("，來自 phase_cases.%s" % phase) if phase else "，來自 cases"
    if CASE_TABLE:
        logger.info("案例     : %d 個（%s）%s%s"
                    % (len(CASE_TABLE), "、".join(sorted(CASE_TABLE)), where_cases,
                       "，只回一筆（清單順序＝優先順序）" if SINGLE_VERDICT
                       else "，符合幾個回幾筆"))
    else:
        # 0 個時不印空括號。「（）」看起來像清單讀壞了，而真正的情況是
        # 那一頁還沒寫 —— 底下那兩句 ⚠️ 會把成因講完。
        logger.info("案例     : 一個都沒有%s" % where_cases)

    if NO_EXTRACTS_WHY:
        # 額外資訊清單是空的。**不失敗** —— 報告上那一區整區不出現（空字串），
        # 其餘照出。判 pre／post 時不會走到這裡（那一份本來就是空的，見
        # NO_EXTRACTS_WHY 的註解）。
        logger.warn("%s", NO_EXTRACTS_WHY)
        logger.warn("沒有額外資訊可以抓，所以報告上 [額外資訊] 那一區不出現"
                    "（不是「0 筆」—— 那看起來像這次沒命中）。")

    if NO_CASES_WHY:
        # 案例清單是空的。**不失敗** —— 報告照出，那一筆判定寫明找不到清單，
        # 其餘（額外資訊、判定段落、整次的判定、執行時間、device／pattern 欄位）
        # 都還是真的。
        #
        # 判定那一半不問 AI：prompt 裡那句話是「只能從案例清單裡選」，清單空的
        # 就沒有東西可選，問了只會逼它回 UNKNOWN 或自己編一個。
        logger.warn("%s", NO_CASES_WHY)
        if ask_ai:
            logger.warn("沒有案例可以對，所以這一次只問額外資訊 —— 報告上那一筆"
                        "判定寫「%s」。" % NO_CASES_CASE["case_name"])
        else:
            logger.warn("沒有案例可以對，所以不呼叫 AI —— 報告上那一筆判定寫"
                        "「%s」，其餘內容照出。" % NO_CASES_CASE["case_name"])

    if not ask_ai:
        data = no_cases_data()

        if args.dry_run:
            # 沒有 prompt 可印（兩份清單都空的，印出來只會誤導），所以這條路上
            # --dry-run 直接把報告印在 stdout。
            logger.info("--dry-run：兩份清單都是空的，本來就不會呼叫 AI。")

    else:
        if args.dry_run:
            # prompt 走 stdout，上面那些診斷走 stderr，所以 > 出來的就只有 prompt。
            print(prompt)
            logger.info("--dry-run：prompt 印在 stdout，沒有呼叫 AI。")
            return 0

        ai_failed = False
        try:
            data = ai_utils.ask(
                url, prompt,
                share_code=share_code,
                api_key=AI_API_KEY,
                timeout=AI_TIMEOUT_SECONDS,
                retries=AI_RETRIES,
                verify_ssl=AI_VERIFY_SSL,
                parse=make_parser(sent_text, check_first, check_last),
                reask=AI_REASK,
            )
        except ai_utils.AiError as exc:
            ai_code = getattr(exc, "code", "AI")
            logger.error("AI 呼叫失敗（%s）：%s" % (ai_code, exc))
            # 記一筆給 host 那一層看：HOST_EMIT_ON_FAIL = "ai" 時，只有這一類
            # 失敗才會把錯誤文字 emit 到票上（見那個設定的說明）。
            note_ai_failure(ai_code, str(exc))
            # 連同 AI 回來的原文一起留著 —— 進 03_report.json 的 ai_error，第 4
            # 步再從那裡組出貼用文字裡的那一區（見 AI_ERROR_LEAD）。
            #
            # reply 空的是**有意義的資訊**，不是漏記：那表示一個字都沒回來（逾
            # 時、斷線、5xx），要查的方向是網路與端點，不是 prompt。
            AI_ERROR = {"code": ai_code,
                        "message": str(exc),
                        "reply": _last_ai_reply}
            if _last_ai_reply:
                logger.error("AI 回了 %d 字元，但不是能用的 JSON —— 原文會一起"
                             "附在報告與貼用文字裡。" % len(_last_ai_reply))
            else:
                logger.error("AI 一個字都沒有回來 —— 看網路與端點，"
                             "這一次不是 prompt 的問題。")
            if not AI_FAIL_REPORT:
                return 1
            # 報告照出，判定那一筆寫 AI 分析失敗。log 自己講的那些事實（判定段
            # 落、整次的判定、執行時間、device／pattern 那十幾格）不經過 AI，
            # 全部還在。
            logger.warn("照樣產出報告 —— 判定那一筆寫「%s」，額外資訊這次沒有問"
                        "到。（設定區的 AI_FAIL_REPORT）"
                        % AI_FAILED_CASE["case_name"])
            data = ai_failed_data()
            ai_failed = True

        if NO_CASES_WHY and not ai_failed:
            # 這一次送的是只做「第一件事」的那份 prompt，AI 回的 verdict 是空
            # 陣列（_check_verdict_count() 擋著，不是空的就重問），判定這一筆
            # 由程式接上去。
            data["verdict"] = no_cases_verdict()

    # evidence 換回含 timestamp 的完整原文。放在這裡而不是 make_parser 裡面：
    # 那幾關比對的是**送出去的**那一份（剝好的），換回原文之後就比不到了，而
    # 重問那一次送的也還是剝好的。所以「驗」用剝好的、「寫進報告」用原文，兩
    # 件事分開。
    #
    # 這一步對三條路都做得通：AI 回來的、兩份清單都空的、AI 掛了 —— 後兩條的
    # evidence 本來就是空字串，restore 不動它。
    restore_evidence(data, prefix_back)

    # 適用案例：砍掉這次沒命中的那些。放在 restore_evidence 之後、組報告之前，
    # 所以 03_report.json 與 04_note.txt 看到的是同一份 —— 報告裡留著一筆、票上
    # 卻沒有，會變成一個要解釋的落差。
    filter_extracts_by_case(data, ONLY_CASES_BY_ITEM)

    # 要看原始 JSON 就把這行的註解拿掉。
    # print(json.dumps(data, ensure_ascii=False, indent=2))

    try:
        report = render_summary(data, log_name=os.path.basename(log_path))
    except ValueError as exc:
        logger.error("summary 樣板有問題：%s" % exc)
        return 1

    # 先印再寫。報告是主產出，不能因為寫檔那一步出事就看不到。
    print(report)

    out_path = report_output_path(args.out)
    if out_path:
        write_report_json(out_path, build_report_json(data, report, log_path))

    return 0


# ===========================================================================
# 第 4 步：組文字 —— 報告排成往 Jira 貼的那一段（原 make_note.py）
# ===========================================================================

# 診斷訊息、警告、進度一律走 script_utils/logger —— 專案裡唯一設定 logging 的
# 地方，全部等級都印在 stderr（openspec/specs/script-envelope「統一的診斷
# 輸出模組」、「輸出通道分離」）。stdout 只留給結果。
# scripts/ 不是安裝進去的套件，要自己把它掛上 sys.path。


# ===========================================================================
# 設定區：版面與句子樣板
#
# {佔位字串} 會被換成值。打錯名字不會壞掉，錯誤訊息會指出哪個樣板錯、可用的有哪些。
# 不想要某一行，就把它設成空字串 "" —— 那一行整個不出現。
#
# 版面是「開頭 → 測項說明 → 判定案例 → 額外資訊一條一行」，每一區之間空一行。
# 設定區下面也照這個順序排，改版面的時候一眼對得起來。
# ===========================================================================

# 最上面那一行。預設是給人往別的地方貼的標記，想改成別的字就改這裡。
OPENING = "[Append Analysis Note]"

# 開頭可以用 {log_name}（log 的檔名，不含路徑）。OPENING 現在沒有用到它，
# 但留著 —— 哪天想寫成 "[Append Analysis Note] {log_name}" 直接加就行。
# JSON 裡沒有 log 這個鍵時 {log_name} 用這個字。
UNKNOWN_LOG_NAME = "log"

# 規則是從哪來的。想多一行就填，例如 "規則來源：{rules_source}"。
RULES_SENTENCE = ""
RULES_BASENAME = True          # True 只印檔名，False 印完整路徑

# 整次測試的判定 —— log 自己講的那一個（post 結果區塊裡的 [Test Pass ] /
# [Test Fail ]），不是案例判定。
#
# **預設不印** —— 貼進票裡的那一段不要這一行（整次過不過在那個系統上看得到，
# 票上再寫一次是雜訊）。想要就填，例如
#
#     RESULT_SENTENCE = "*測試結果* {verdict}（執行 {duration}）"
#
# 可用的佔位字串：{verdict}（PASS／FAIL）、{duration}（HH:MM:SS）、
# {start_time}、{end_time}。填了的話它排在最上面那一群（OPENING 之後、測項說明
# 之前）。
#
# 報告 JSON 裡沒有 test_result（舊版的報告產的）或那份 log 沒有結果區塊時，
# 這一行**整個不出現** —— 印一個空的「測試結果」比不印更糟，空白會被讀成
# 「沒過」。
RESULT_SENTENCE = ""


# --- 測項說明 ------------------------------------------------------------
# 說明前面那一行小標。星號是 Confluence／Jira 的粗體標記。不想要就設成 ""。
# 和 Confluence 上的區段標題（收集腳本的 SECTION_NOTE）用同一個字。
NOTE_LEAD = "*測項說明*"
# 直接用 Confluence 上那一段的原文，標點照它自己的。行首那個 "* " 是 Jira 的
# 項目符號，和「額外資訊」「額外分析」那兩區一致 —— 不想要條列就設成 "{note}"。
NOTE_SENTENCE = "* {note}"
# 有好幾份說明時（路徑停在中間層，底下有好幾個測項）才標出自哪一頁。
NOTE_WITH_SOURCE = "* {source}：{note}"
# 一份說明有**好幾段**時，第二段之後長什麼樣。和額外資訊同一個規則：星號只在
# 第一段，續段不帶。要每一段都是獨立的項目就填 "* {note}"。
NOTE_SENTENCE_CONT = "{note}"
# 一份說明有好幾段時，段落之間怎麼接。
#
#   "\n"（預設）  每一段各自一行、各自套樣板（第二段起用 NOTE_SENTENCE_CONT）
#   別的字串      整份先黏成一段，再套一次樣板 —— 例如填 "　" 會變成
#                 「* 第一段　第二段」這樣的一個項目
NOTE_PARAGRAPH_JOIN = "\n"


# --- 額外分析：一個案例一塊 ----------------------------------------------
# 清單前面那一行標題。
VERDICT_LEAD = "*額外分析*"
# 一個案例最多四行。欄位是空的那一行不出現，樣板設成 "" 的那一行也不出現。
# 可以用 {index}、{case_id}、{case_name}、{root_cause}、{action}、{evidence}。
#
# 輸出順序由 VERDICT_LINE_ORDER 決定，不是這裡的宣告順序。
# VERDICT_NAME 與 VERDICT_EVIDENCE 預設關掉：貼進票裡時只要「怎麼處理、為什麼」
# 這兩句。要把案例編號或 log 原文一起帶出來，填回內容即可。
VERDICT_NAME = ""
VERDICT_ACTION = "* 處理方式：{action}"
VERDICT_CAUSE = "* 根本原因：{root_cause}"
VERDICT_EVIDENCE = ""
# 命中好幾個案例時，要不要在清單前面先講幾個。例如 "命中 {count} 個案例："。
VERDICT_MANY_LEAD = ""
# 案例與案例之間要不要空一行。VERDICT_NAME 關掉時一定要空，不然兩個案例的
# 「處理方式／根本原因」會黏成四行，看不出哪兩行是同一個案例。
VERDICT_BLANK_BETWEEN = True
# 一個都沒命中時印什麼。
VERDICT_NONE = "* （沒有命中任何已知案例）"


# --- 額外資訊：一條一行 --------------------------------------------------
# 哪幾個段落**本來就沒有**額外資訊，整區不出現（連「（沒有抓到…）」都不印）。
#
# 報告 JSON 的 section.name。Confluence 上的 Pre-process／Post-process 兩頁只有
# 案例清單，沒有額外資訊表，所以判那兩段時「沒有抓到」不是結果，是設計 —— 印出
# 來會讓看票的人以為規則收漏了，然後去翻一張不存在的表。
#
# 舊版（沒有 section 這個鍵）的報告不受影響：認不出段落就照原本的印。
SECTIONS_WITHOUT_EXTRACTS = ("pre", "post")

# 清單前面那一行標題。星號是 Confluence／Jira 的粗體標記。不想要就設成 ""。
EXTRACT_LEAD = "*額外資訊*"
# 每一條長什麼樣。可以用 {index}（從 1 開始）、{text}、{item}、{value}。
# 想要編號就改成 "{index}. {text}"。
#
# {item} 是該條規則的「項目名稱」，{text} 是 Confluence 上「輸出」那一格的句子。
# 兩個都印，所以**句子本身也寫了標題的話會看到兩次**（項目名稱 Test Mode、輸出寫
# 「目前的 Test Mode: <取到的內容>」→「* Test Mode: 目前的 Test Mode: Debug」）。
# 這是刻意的：項目名稱是這一行在講哪一條規則，由這裡保證一定有；句子裡要不要再
# 提一次是頁面自己的事。不想要前面那一段就設回 "* {text}"。
EXTRACT_ITEM = "* {item}: {text}"
# 一條的句子自己帶了換行時（Confluence 的「輸出」那一格寫了 <換行>），第二行
# 之後長什麼樣。
#
# **星號只在每一條的第一行**，續行不帶 —— 一條就是一個項目，換行是那個項目裡
# 的換行，不是下一個項目。想讓續行也變成獨立的項目就填 "* {text}"，想縮排就填
# "  {text}"（Jira 的縮排）；設成 "" 等於 "{text}"。
#
# {index} 是**那一條**的編號，所以同一條的每一行都是同一個號。{item} 這裡也能用，
# 但預設不帶 —— 項目名稱跟著星號走，一條只在第一行報一次。
EXTRACT_ITEM_CONT = "{text}"
# 一條都沒有時印什麼。不想印就設成 ""。
EXTRACT_NONE = "* （沒有抓到額外資訊）"


# --- AI 掛掉時那一區 ------------------------------------------------------
#
# AI_FAIL_REPORT 開著時（預設），AI 那一通掛掉**不會讓流程停下來**：第 3 步回 0、
# 報告照產、04_note.txt 照寫、host 模式照樣 emit 到票上。判定那一筆寫的是「AI 分
# 析失敗」。
#
# 代價是看票的人只看到那一句，看不出**為什麼**掛 —— 而那兩種成因的處理方式完全
# 不同（連線不通要找網路，回覆形狀不對通常是 prompt 太大導致回覆被截斷）。run.log
# 裡有原文，但那個檔案在那個系統上要另外去翻，看票的人翻不到。
#
# 所以這一區把「怎麼掛的」連同 **AI 回來的原始文字**一起附在貼用文字最後面。
# 沒掛的時候整區不出現（報告的 ai_error 是 null）。
#
# 舊版的報告（沒有 ai_error 這個鍵）一樣不出現 —— 認不出來就當沒掛。

# 整區的開關。關掉就完全不印（錯誤仍然會進 03_report.json 的 ai_error）。
SHOW_AI_ERROR = True

# 區塊前面那一行標題。星號是 Confluence／Jira 的粗體標記。
AI_ERROR_LEAD = "*AI 分析失敗*"

# 「怎麼掛的」那一行。可以用 {error_code}（錯誤代號）與 {message}（錯誤訊息）。
#
# 刻意**不叫** {code}：程式碼框的標記本身就是 `{code}`（Jira 的 code 巨集，見
# CODE_FENCE_OPEN），兩個同名的話，改這一行的人分不出哪個是哪個。
AI_ERROR_LINE = "* {error_code}: {message}"

# AI 真的有回東西時，原文前面那一行。設成 "" 就不印標題、直接接原文。
AI_ERROR_REPLY_LEAD = "* AI 的回覆："

# 一個字都沒回來時印這一行（逾時、斷線、5xx）。這一句要講出**方向** —— 看票的
# 人分不出兩種成因，而「沒有回覆」和「回了但看不懂」要查的地方不一樣。
AI_ERROR_NO_REPLY = "* AI 沒有回覆（逾時或連不上），這一次沒有送出任何分析。"

# 原文要不要包在程式碼框裡。AI 回的東西裡常常有大括號、星號、底線 —— 不包起來
# 的話 Jira 會把它們當成標記去解析，排版會炸掉，而且**內容會被改掉**。
AI_ERROR_REPLY_FENCED = True

# 原文最多帶幾個字元，超過就截斷並在後面接 AI_ERROR_REPLY_CUT。
#
# **一定要有上限。** 「回覆被截斷」正是最常見的那一種失敗，而那種回覆常常是好
# 幾 KB 的半份 JSON —— 整份貼進票裡會把別的內容全部洗掉，那個系統的畫面一次也
# 只看得到幾十行。前面那一段通常就夠判斷是哪一種毛病了（開頭是不是 `{`、有沒
# 有多一句開場白、是不是從中間斷掉）。
#
# 0 或 None＝不截斷（不建議）。
AI_ERROR_REPLY_MAX = 800

# 截斷之後接的那一句。可以用 {shown}、{total}、{rest} 三個數字。
#
# 要講出**全文在哪裡** —— 不然看到「還有 3000 字元」只會知道少了東西，不知道
# 去哪裡看。run.log 要有東西得開 HOST_VERBOSE／-v（prompt 與回覆原文都走 DEBUG）。
AI_ERROR_REPLY_CUT = ("* （以上是前 {shown} 字元，全文共 {total} 字元；"
                      "剩下的 {rest} 字元在 run.log 裡，要 -v 才會寫進去）")


# --- 版面 ----------------------------------------------------------------
# 最後面要不要加一行。
CLOSING = ""

# 同一區裡每一行之間怎麼接。這個版面是一行一條，所以是換行。
SENTENCE_JOIN = "\n"

# True：區與區之間空一行（這個版面要的）。False：全部黏成一整段。
PARAGRAPHS = True
PARAGRAPH_JOIN = "\n\n"

# 要不要把值尾巴的標點去掉。
#
# **現在的樣板都以 {佔位字串} 結尾**，值後面沒有東西了，所以標點要照資料自己的 ——
# 去掉反而把原文的句號吃掉。只有在把樣板改成
# 「根本原因是{root_cause}。」這種「值在中間、標點由樣板給」的寫法時才對，
# 不然會變成兩個句號。
STRIP_TAIL_MARKS = False
TAIL_MARKS = "。．.，,、；;：: \t\u3000"

# 沒給 JSON 路徑時讀哪一份。相對於這個檔案所在的資料夾，
# 從哪裡讀那份報告。和第 3 步 的 REPORT_OUT（寫到哪）是一對，名字
# 刻意分開 —— 同一個名字在兩邊意思相反，合併成一個檔案的時候會安靜地打架。
REPORT_IN = "03_report.json"

# ===========================================================================


# 案例那幾行的輸出順序。要調換就改這個序列，不必動程式。
VERDICT_LINE_ORDER = ("name", "action", "cause", "evidence")

# 每一行用哪個樣板、需要哪些欄位有值才印得出來。
_VERDICT_LINES = {
    "name": (VERDICT_NAME, "VERDICT_NAME", ("case_id", "case_name")),
    "cause": (VERDICT_CAUSE, "VERDICT_CAUSE", ("root_cause",)),
    "action": (VERDICT_ACTION, "VERDICT_ACTION", ("action",)),
    "evidence": (VERDICT_EVIDENCE, "VERDICT_EVIDENCE", ("evidence",)),
}


def clean(value):
    """去掉頭尾空白。要不要連標點一起去掉看 STRIP_TAIL_MARKS（預設不去）。"""
    text = str(value or "").strip()
    if STRIP_TAIL_MARKS:
        text = text.rstrip(TAIL_MARKS)
    return text


def note_lines(notes):
    """測項說明。原文照用 —— 標點是人家在 Confluence 上寫的，不要替他改。

    只有一份就不標來源：整份報告就是在講那一個測項，標了是雜訊。好幾份的時候
    不標才是問題，因為「這段在講哪個測項」會沒有答案。

    說明裡可以手寫程式碼框（Confluence 上把 {code} 各自擺成一段），框裡的行
    **原樣保留縮排、不套樣板** —— 和「額外資訊」那一區認的是同一組圍欄字串。
    不這樣做的話每一行都會被 strip()，而縮排正是程式碼框的重點：一份對齊好的
    暫存器表或設定檔被推到最左邊，就看不出它原本的結構了。
    """
    out = []
    for one in notes:
        text = clean(one.get("text"))
        if not text:
            continue

        pieces = _code_fenced(text)
        # NOTE_PARAGRAPH_JOIN 是「整份黏成一段」的選項，但有程式碼框的時候黏不
        # 得 —— 黏起來框和內文會擠成一行，Jira 連框都認不出來。有框就照行走，
        # 並講一聲，不要靜靜地忽略一個設定。
        if NOTE_PARAGRAPH_JOIN != "\n":
            if any(fenced for _piece, fenced in pieces):
                logger.warn("測項說明裡有程式碼框，NOTE_PARAGRAPH_JOIN 這一次不"
                            "套用（黏成一段的話框會壞掉）")
            else:
                pieces = [(NOTE_PARAGRAPH_JOIN.join(
                    piece for piece, _fenced in pieces), False)]

        if not NOTE_SENTENCE:
            continue                # 設成 "" = 這一區不要內文，整份說明不印

        source = clean(one.get("source"))

        first = True
        for piece, fenced in pieces:
            if fenced:
                out.append(piece)       # 原樣，縮排留著，不加項目符號
                continue
            if first and len(notes) > 1 and source and NOTE_WITH_SOURCE:
                out.append(_fill(NOTE_WITH_SOURCE, "NOTE_WITH_SOURCE",
                                 note=piece, source=source))
                first = False
                continue
            # 第二段起用 CONT —— 來源只標在第一段上，每一段都標是雜訊。
            # first 只數**框外**的段落：框裡的行不是句子，不該把「第一句」這個
            # 位置用掉，不然框後面的第一句會拿到 CONT、少掉項目符號。
            template = NOTE_SENTENCE if first else NOTE_SENTENCE_CONT
            name = "NOTE_SENTENCE" if first else "NOTE_SENTENCE_CONT"
            out.append(_fill(template or "{note}", name, note=piece))
            first = False

    # 小標只在真的有說明時才出現 —— 沒寫說明的測項不該多一行空標題。
    if not out:
        return []
    return ([NOTE_LEAD] if NOTE_LEAD else []) + out


def _code_fenced(text):
    """一條的句子 → [(那一行, 在程式碼框裡嗎), ...]。

    圍欄那兩行算「在框裡」：它們也不能被加上 "* "，不然 Jira 看不出那是程式碼
    框。框裡的行原樣留著（只去掉行尾空白），框外的行照舊去掉前後空白、空行丟掉
    —— 一般句子因此和改之前完全一樣。

    開頭和結尾填一樣的字串（Jira 真正的寫法就是兩邊都 {code}）也認得：每遇到一
    次圍欄就翻一次面。沒關起來的框算到最後一行，不往回改 —— 少一行圍欄是人寫錯
    的，照原樣印出去看得到，猜著補反而把錯藏起來。
    """
    out = []
    inside = False
    for raw in text.split("\n"):
        mark = raw.strip()
        wanted = CODE_FENCE_CLOSE if inside else CODE_FENCE_OPEN
        fence = bool(CODE_FENCE_OPEN) and bool(wanted) and mark == wanted
        if fence:
            out.append((raw.rstrip(), True))
            inside = not inside
            continue
        if inside:
            out.append((raw.rstrip(), True))
            continue
        if mark:
            out.append((mark, False))
    return out


def extract_lines(extracts, section="", rules=None):
    """額外資訊，一條一行。

    section 是這份報告判的是哪一段；rules 是這一次**有幾條額外資訊規則**
    （報告 JSON 的 extract_rules），舊報告沒有那個鍵時是 None。

    規則一條都沒有的時候整區不出現，而不是印「（沒有抓到額外資訊）」：那句話
    是給「有規則、這次沒命中」用的，而這裡是 Confluence 上根本沒有那張表 ——
    印出來會讓看票的人去翻一張不存在的表。兩種分得開要靠 rules，因為
    extracts 是空陣列這件事本身講不出是哪一種。
    """
    if rules == 0:
        return []
    if not extracts and section in SECTIONS_WITHOUT_EXTRACTS:
        return []

    items = []
    count = 0
    for row in extracts:
        text = clean(row.get("text"))
        if not text:
            continue
        count += 1
        # 一條的句子可能自己帶換行（「輸出」那一格寫了 <換行> 或 <區段>）。
        # 第一行套 EXTRACT_ITEM、續行套 EXTRACT_ITEM_CONT，而程式碼框裡的行
        # 兩個都不套（見 _code_fenced）。
        first = True
        for piece, fenced in _code_fenced(text):
            if fenced:
                items.append(piece)             # 原樣，縮排留著
                continue
            template = EXTRACT_ITEM if first else EXTRACT_ITEM_CONT
            name = "EXTRACT_ITEM" if first else "EXTRACT_ITEM_CONT"
            first = False
            items.append(_fill(template or "{text}", name,
                               index=count,
                               text=piece,
                               item=clean(row.get("item")),
                               value=clean(row.get("value"))))

    if not items:
        # 標題要留著：它是版面的一部分，少了它「（沒有抓到…）」會變成孤行。
        items = [EXTRACT_NONE] if EXTRACT_NONE else []

    if not items:
        return []
    return ([EXTRACT_LEAD] if EXTRACT_LEAD else []) + items


def verdict_lines(verdict):
    """判定案例，一個案例一塊。

    欄位是空的那一行就不出現 —— 不會留下「根本原因：」這種只有標籤的殘行。
    """
    if not verdict:
        if not VERDICT_NONE:
            return []
        return ([VERDICT_LEAD] if VERDICT_LEAD else []) + [VERDICT_NONE]

    out = []
    if VERDICT_LEAD:
        out.append(VERDICT_LEAD)
    if len(verdict) > 1 and VERDICT_MANY_LEAD:
        out.append(_fill(VERDICT_MANY_LEAD, "VERDICT_MANY_LEAD",
                         count=len(verdict)))

    rows = [_VERDICT_LINES[key] for key in VERDICT_LINE_ORDER]

    for index, row in enumerate(verdict):
        if index and VERDICT_BLANK_BETWEEN:
            out.append("")
        values = {key: clean(row.get(key)) for key in
                  ("case_id", "case_name", "root_cause", "action", "evidence")}
        values["index"] = index + 1
        for template, name, needed in rows:
            if not template:
                continue
            # 缺一半的欄位（AI 只回了編號、查表沒查到）不要印出半句話。
            if not all(values.get(key) for key in needed):
                continue
            out.append(_fill(template, name, **values))
    return out


def _section_name(report):
    """報告判的是哪一段。舊版的報告沒有這個鍵，回空字串。"""
    section = report.get("section")
    if not isinstance(section, dict):
        return ""
    return clean(section.get("name"))


def _extract_rules(report):
    """這份報告有幾條額外資訊規則。舊版的報告沒有這個鍵，回 None。"""
    count = report.get("extract_rules")
    return count if isinstance(count, int) else None


def result_lines(report):
    """整次測試判定那一行。沒開、沒有那個鍵、或 log 裡沒有結果區塊時回 []。

    三種「沒有」都回空陣列而不是回一行空的：讀貼用文字的人看到「測試結果」
    後面是空白，會讀成「沒過」，而實際上是這份 log 看不到判定。
    """
    if not RESULT_SENTENCE:
        return []

    result = report.get("test_result")
    if not isinstance(result, dict) or not result.get("present"):
        return []

    return [_fill(RESULT_SENTENCE, "RESULT_SENTENCE",
                  verdict=clean(result.get("verdict")),
                  duration=clean(result.get("duration")),
                  start_time=clean(result.get("start_time")),
                  end_time=clean(result.get("end_time")))]


def ai_error_lines(report):
    """AI 掛掉時那一區。沒掛（或關掉了）回 []。

    報告的 ai_error 是 {"code", "message", "reply"}；舊版的報告沒有這個鍵，
    認不出來就當沒掛。

    **reply 空的和有東西是兩句不同的話**，不是同一句的有無：空的表示一個字都
    沒回來（逾時、連不上），要查網路與端點；有東西表示回了但不是能用的 JSON，
    要看它回了什麼。混成一句的話，看票的人會往錯的方向查。
    """
    if not SHOW_AI_ERROR:
        return []

    error = report.get("ai_error")
    if not isinstance(error, dict):
        return []

    code = clean(error.get("code")) or "AI"
    message = clean(error.get("message"))
    reply = error.get("reply")
    reply = reply if isinstance(reply, str) else ""

    out = []
    if AI_ERROR_LEAD:
        out.append(AI_ERROR_LEAD)
    if AI_ERROR_LINE:
        out.append(_fill(AI_ERROR_LINE, "AI_ERROR_LINE",
                         error_code=code, message=message))

    if not reply.strip():
        if AI_ERROR_NO_REPLY:
            out.append(AI_ERROR_NO_REPLY)
        # 只有標題、沒有任何內容時整區不出現 —— 一個孤零零的「*AI 分析失敗*」
        # 比不印還糟，看起來像下面那幾行漏掉了。
        return out if len(out) > (1 if AI_ERROR_LEAD else 0) else []

    if AI_ERROR_REPLY_LEAD:
        out.append(AI_ERROR_REPLY_LEAD)

    total = len(reply)
    shown = reply
    cut = ""
    if AI_ERROR_REPLY_MAX and total > AI_ERROR_REPLY_MAX:
        shown = reply[:AI_ERROR_REPLY_MAX]
        if AI_ERROR_REPLY_CUT:
            cut = _fill(AI_ERROR_REPLY_CUT, "AI_ERROR_REPLY_CUT",
                        shown=len(shown), total=total, rest=total - len(shown))

    # 原文原樣放進來，不套每一行的樣板：它不是我們寫的句子，加上項目符號會讓
    # 人以為那幾行是分析的結果。程式碼框也是為了這個 —— 框裡的東西 Jira 不解
    # 析，所以 AI 回的大括號與星號不會把版面吃掉。
    if AI_ERROR_REPLY_FENCED:
        # 回覆裡剛好有程式碼框的收尾標記時，框會在那裡提早關掉，後面那一段就
        # 散到票上去當標記解析 —— 版面炸掉，而且**不會有人喊**。把標記拆開再
        # 放進去：那一段本來就只是拿來看的診斷文字，差一個空白不影響判斷，
        # 版面散掉卻會讓整段讀不下去。
        if CODE_FENCE_CLOSE and CODE_FENCE_CLOSE in shown:
            logger.warn("AI 的回覆裡有 %r —— 那會讓程式碼框提早關掉，"
                        "所以那幾個字被拆開了（原文在 run.log 裡）"
                        % CODE_FENCE_CLOSE)
            shown = shown.replace(CODE_FENCE_CLOSE,
                                  CODE_FENCE_CLOSE[:-1] + " "
                                  + CODE_FENCE_CLOSE[-1:])
        out.append(_fenced(shown))
    else:
        out.append(shown)
    if cut:
        out.append(cut)
    return out


def build_paragraphs(report):
    """組出一到多區。回的是字串陣列，每個元素是一區。"""
    log_name = os.path.basename(clean(report.get("log"))) or UNKNOWN_LOG_NAME

    head = []
    if OPENING:
        head.append(_fill(OPENING, "OPENING", log_name=log_name))
    if RULES_SENTENCE:
        source = clean(report.get("rules_source"))
        head.append(_fill(RULES_SENTENCE, "RULES_SENTENCE",
                          rules_source=os.path.basename(source)
                          if RULES_BASENAME else source))
    head.extend(result_lines(report))

    groups = [
        head + note_lines(report.get("notes") or []),
        verdict_lines(report.get("verdict") or []),
        extract_lines(report.get("extracts") or [], _section_name(report),
                      _extract_rules(report)),
        # AI 掛掉那一區放在最後、CLOSING 之前：它是「這一份為什麼只有這些」的
        # 註腳，不是分析的結果。擺前面會把真正有內容的那幾區擠到下面去，而
        # log 自己講的那些事實（判定、執行時間、device 欄位）照樣是有用的。
        ai_error_lines(report),
        [CLOSING] if CLOSING else [],
    ]

    return [SENTENCE_JOIN.join(one) for one in groups if one]


def build_text(report):
    """組出最後要輸出的那一段。"""
    paragraphs = build_paragraphs(report)
    if PARAGRAPHS:
        return PARAGRAPH_JOIN.join(paragraphs)
    return SENTENCE_JOIN.join(paragraphs)


def load_report(path):
    """讀報告 JSON。讀不到或形狀不對就講清楚是哪一種，不要只丟一個堆疊。"""
    if not os.path.isfile(path):
        raise SystemExit("找不到報告 JSON：%s\n"
                         "（那是 report 子指令加 -o 寫出來的檔案）"
                         % path)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            report = json.load(handle)
    except ValueError as exc:
        raise SystemExit("報告 JSON 壞掉了（%s）：%s" % (path, exc))

    if not isinstance(report, dict):
        raise SystemExit("報告 JSON 的最外層應該是一個物件，拿到的是 %s"
                         % type(report).__name__)

    # 認不認得這份檔案，看的是 "verdict" 或 "report" —— **不能看 "extracts"**：
    # 02_rules.json 裡也有一個叫 extracts 的鍵（那是規則，不是抓到的訊息），拿它當
    # 依據的話，餵錯檔案會安靜地輸出「沒有抓到任何額外資訊」，而那句話讀起來
    # 完全合理，看不出是餵錯了。
    if not any(key in report for key in ("verdict", "report")):
        if "cases" in report:
            raise SystemExit(
                "%s 是 02_rules.json（規則），不是報告 JSON。\n"
                "報告是 report 子指令加 -o 寫出來的那一份。" % path)
        raise SystemExit(
            "%s 看起來不是 report 子指令的報告 JSON"
            "（找不到 verdict 或 report 這兩個鍵）。" % path)

    # extracts／verdict 是空的就當「什麼都沒抓到」，那有話可說，不算錯。
    return report


def input_path(from_argv):
    """命令列給的相對於執行時的工作目錄；設定區的相對於這個檔案所在的資料夾。"""
    if from_argv:
        return from_argv
    configured = (REPORT_IN or "").strip()
    if not configured:
        raise SystemExit("沒給 JSON 路徑，設定區的 REPORT_IN 也是空的")
    if os.path.isabs(configured):
        return configured
    return os.path.join(_HERE, configured)


def main_note():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(
        description="把 report 子指令的報告 JSON 讀成一段白話",
        epilog="例：%(prog)s 03_report.json -o summary.txt")
    parser.add_argument("report", nargs="?", metavar="報告 JSON",
                        help="report 子指令加 -o 寫出來的檔案；"
                             "不給就用設定區的 REPORT_IN")
    parser.add_argument("-o", "--out", metavar="檔案",
                        help="把這段話寫成純文字檔；不給就只印在畫面上")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（一律走 stderr）")
    args = parser.parse_args()
    logger.set_verbose(args.verbose)

    path = input_path(args.report)
    report = load_report(path)

    try:
        text = build_text(report)
    except ValueError as exc:
        logger.error("句子樣板有問題：%s" % exc)
        return 1

    if not text.strip():
        logger.error("組出來是空的 —— 設定區的樣板是不是全被設成空字串了？")
        return 1

    print(text)

    if args.out:
        folder = os.path.dirname(args.out)
        if folder and not os.path.isdir(folder):
            try:
                os.makedirs(folder)
            except (IOError, OSError) as exc:
                logger.warn("建不出資料夾 %s（%s），沒寫成檔案"
                            % (folder, getattr(exc, "strerror", exc)))
                return 0
        try:
            with open(args.out, "w", encoding="utf-8") as handle:
                handle.write(text + "\n")
        except (IOError, OSError) as exc:
            logger.warn("寫不進 %s（%s），沒寫成檔案"
                        % (args.out, getattr(exc, "strerror", exc)))
            return 0
        logger.info("寫出 : %s（%d 字）" % (args.out, len(text)))

    return 0


# ===========================================================================
# 流程驅動：一個 log，四步跑完（原 run_all.py）
# ===========================================================================

# 讓 `from script_utils import pps_log_utils` 找得到。打包成單一檔的時候，
# 這一行指到的路徑不存在也無妨 —— 那時路徑已經由單一檔自己掛好了。


# ===========================================================================
# 設定區
# ===========================================================================

# ---------------------------------------------------------------------------
# 去 Confluence 收規則時走的那四層路徑
# ---------------------------------------------------------------------------


# 第二、三、四層各取 pps_log_utils 解析結果 info 底下的哪一個欄位。
#   (群組, 欄位)，順序就是第二、三、四層 —— 第一層是上面那個固定字串。
#
# 這張表寫成設定而不是寫死：哪一個欄位對應頁面階層的哪一層，是 Confluence 上
# 那棵樹怎麼長的問題，不是解析 log 的問題。樹改了只要動這三行。
PATH_FIELDS = (
    ("pattern", "tool_version"),   # 第二層：APP Release Version
    ("pattern", "category"),       # 第三層：Category（E27T 這種）
    ("pattern", "name"),           # 第四層：Pattern Name（PPS2_E27T_RDT 這種）
)

# 畫面上印這三層時用的標籤，順序和 PATH_FIELDS 相同。
PATH_FIELD_LABELS = ("APP Release Version", "Category", "Pattern Name")

# 上面那三個欄位各是第幾層。沒列到的那一層（第一層）就是固定字串 PATH_LEVEL_1。
PATH_FIELD_LEVELS = (2, 3, 4)


# ---------------------------------------------------------------------------

# 後面三步的名字。這三個字串是 _ENTRY_BY_SCRIPT 的鍵 —— 留著這層間接，是因為
# 回傳值的語意都掛在下面那張 STEPS 表上（收規則回 1 是「有格式問題但照產」、
# 回 2 是「什麼都沒產」），改成直接呼叫就得把那套重寫一遍。
COLLECT_SCRIPT = "get_rules.py"
ANALYZE_SCRIPT = "make_report.py"
FORMAT_SCRIPT = "make_note.py"

# 收規則那一步除了路徑以外還要帶的參數。平常空的；要改成不挑路徑、整棵收完，
# 就填 ["--all"]（那時路徑不會送出去）。
COLLECT_ARGS = []

# 四個產出的檔名。後三個和那三支腳本設定區裡的預設同名，所以之後想單獨再跑一
# 次其中一支，不給參數也讀得到同一份。
LOG_NAME = "01_log.json"
RULES_NAME = "02_rules.json"
REPORT_NAME = "03_report.json"
NOTE_NAME = "04_note.txt"

# 產出寫到哪個資料夾。空字串＝這個檔案所在的資料夾，也就是那三支
# 腳本的預設位置。命令列的 --out-dir 優先。
OUT_DIR = ""

# 哪一步的哪些回傳值算過。第二個值是「算過但要再喊一次警告」的那些。
#   (標題, 腳本, 算過的回傳值, 要再喊一次警告的回傳值)
STEPS = (
    ("收規則", COLLECT_SCRIPT, (0, 1), (1,)),
    ("分析 log", ANALYZE_SCRIPT, (0,), ()),
    ("組貼上用的文字", FORMAT_SCRIPT, (0,), ()),
)

# 每一步前面那一行標題的樣子。{index}／{total}／{title}
STEP_BANNER = "=== {index}/{total} {title} ==="

# 第一步（在這個行程裡做的那一步）的標題。
PARSE_TITLE = "讀 log"

# 跑完最後那一段。
DONE_LEAD = "四步都過了，產出："
DONE_LINE = "  {label}: {path}"

# 標籤對齊到幾個半形字寬。中文字算兩個寬 —— 用 %-8s 補的話，中文標籤會短一半。
# 最長的是 "log JSON"（八個半形字寬）。
LABEL_WIDTH = 9

# 用哪一個 python 跑那三支。空字串＝跑這一支的那一個（sys.executable），
# 所以虛擬環境、python3 的位置都不用再操心。
PYTHON = ""

# ===========================================================================


def _pad(label):
    """把標籤補到 LABEL_WIDTH 個半形字寬。

    "產出" 是兩個全形字（四個字寬），"log" 是三個半形字（三個字寬）——
    照字數補的話兩行的冒號對不齊，而那三支腳本的診斷行全部是對齊的。
    """
    width = sum(2 if unicodedata.east_asian_width(one) in "WF" else 1
                for one in label)
    return label + " " * max(1, LABEL_WIDTH - width)


def _python():
    return PYTHON or sys.executable


def _script(name):
    return os.path.join(_HERE, name)


def _clear(path):
    """跑某一步之前先把它的產出刪掉。

    不刪的話，那一步失敗時留在原地的是**上一次**的檔案，而時間戳和內容都看不
    出來它是舊的 —— 接下來不管是人還是下一步，讀到的都是對不上這次 log 的東西。
    """
    if not os.path.isfile(path):
        return
    try:
        os.remove(path)
    except (IOError, OSError) as exc:
        logger.warn("刪不掉上一次的 %s（%s）—— 這一步要是失敗，留在那裡的會是舊檔"
                    % (path, getattr(exc, "strerror", exc)))


def _field(doc, group, field):
    """解析結果裡的某一個欄位，一律回字串。

    pps_log_utils 保證回來的是**完整**的結構（缺的欄位是空字串，不是鍵不
    存在），所以這裡的 get 只是防著「哪天多了一個群組」而已。
    """
    return ((doc.get("info") or {}).get(group) or {}).get(field) or ""


def derive_path(doc):
    """照解析結果組出四層路徑，回 (四層, 第二層是不是退回預設值, 缺哪幾層)。

    第二層（APP Release Version）找不到時退到 PATH_LEVEL_2_WHEN_MISSING ——
    還沒出版的 pattern 跑在那條分支上，那是正常狀況，不是錯誤。

    第三、四層**沒有退路**：category 和 pattern 名稱是「這份 log 是哪一個測項」
    的唯一依據。隨便挑一個或退到某個預設值，等於去收別人的規則 —— 而收到的
    規則看起來完全正常，分析也會照跑，最後給出一份有自信但張冠李戴的報告。
    停在這裡、說哪一層缺了，比那個便宜得多。
    """
    values = []
    fallback = False
    missing = []

    for index, (group, field) in enumerate(PATH_FIELDS):
        value = _field(doc, group, field).strip()
        if not value:
            if PATH_FIELD_LEVELS[index] == 2:
                value = PATH_LEVEL_2_WHEN_MISSING
                fallback = True
            else:
                missing.append("第 %d 層 %s（info[%r][%r]）"
                               % (PATH_FIELD_LEVELS[index],
                                  PATH_FIELD_LABELS[index], group, field))
        values.append(value)

    # 四層照這一行組起來：固定的那一層，加上 log 讀到的三個值。要再換層就改這裡。
    levels = [PATH_LEVEL_1, values[0], values[1], values[2]]

    return levels, fallback, missing


def _sections_line(doc):
    """切段那一行：五段都在，還是斷在哪一段。"""
    if doc.get("truncated_at"):
        return "斷在 %s" % doc["truncated_at"]
    skipped = doc.get("skipped_sections") or []
    if skipped:
        return "少了 %s" % "、".join(skipped)
    return "五段完整"


def write_log_json(doc, path):
    """把解析結果寫成 JSON，給第三步的 --log-json 吃。

    寫不出來就停，不像那三支那樣「印個警告照樣往下」—— 下一步的輸入就是這個
    檔案，沒有它第三步只能回頭自己再讀一次 log，那就變成同一份 log 解析兩次，
    而兩次之間沒有任何東西保證結果一樣。
    """
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(doc, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except (IOError, OSError, ValueError) as exc:
        logger.error("寫不出 %s（%s）" % (path, getattr(exc, "strerror", exc)))
        return False
    return True


def _why_path_failed(levels, fallback):
    """收規則那一步失敗之後，補一句「這條路徑是怎麼來的」。

    收集腳本自己已經把「哪一層走不下去、那一層有哪些頁面」印出來了，這裡不重複
    它 —— 只補它不可能知道的那一件事：這四層不是誰手打的，是從這份 log 讀出來
    的，所以「頁面不存在」的意思是 Confluence 上還沒有這個測項的那一頁。
    """
    logger.error("那一條路徑是照這份 log 組出來的：%s" % " / ".join(levels))
    if fallback:
        logger.error("第二層是 %r —— 這份 log 裡沒有 APP Release Version，照設定退到"
                     "這個值。" % levels[1])
    else:
        logger.error("第二層 %r 是 log 裡的 APP Release Version。Confluence 上走不到"
                     "的話，就是那一頁還沒建。" % levels[1])
    logger.error("要先驗規則、不想被路徑卡住，可以用 --path 指一條現成的，"
                 "或把設定區的 COLLECT_ARGS 改成 [\"--all\"]。")


def run_step(index, total, title, argv, ok_codes, warn_codes):
    """跑一步。回 True 表示可以往下走。

    子行程的 stdout／stderr 直接繼承，不收進來再印 —— 收進來就得決定什麼時候
    印、要不要分流，而那三支是「診斷走 stderr、產出走 stdout」的，攔一手就會
    把那個分法弄壞（例如 report --dry-run 的 prompt 走 stdout）。
    """
    logger.info(STEP_BANNER.format(index=index, total=total, title=title))
    # 標題要在子行程的輸出之前出現。logging 每寫一筆就 flush，所以 stderr
    # 這一邊不必管；stdout 這一邊這支已經不印東西了，但子行程會印（產出），
    # 而繼承來的那個描述器有自己的緩衝區 —— 保險起見照樣清一次。
    sys.stdout.flush()

    try:
        code = _call_step([_python()] + argv)
    except (IOError, OSError) as exc:
        logger.error("跑不起來 %s（%s）" % (argv[0], getattr(exc, "strerror", exc)))
        return False

    if code in warn_codes:
        logger.warn("這一步回 %d —— 上面那些問題照原樣留著，但產出有了，繼續往下。"
                    % code)

    if code in ok_codes:
        return True

    logger.error("第 %d 步（%s）失敗，回傳值 %d —— 停在這裡，後面的步驟不跑。"
                 % (index, title, code))
    return False


def _produced(path, what):
    """那一步說它成功了，確認檔案真的在。

    這一關擋的是「沒判失敗但沒寫出檔案」：那三支寫檔失敗時有幾條路是印一行
    警告、照樣回 0（報告已經印在畫面上了，對它們來說不算失敗），而警告碼 1
    本來就是照樣往下走。沒有這一關的話，下一步會去讀一個不存在的檔，而錯誤
    訊息會變成「找不到 03_report.json」，離成因兩步遠。
    """
    if os.path.isfile(path):
        return True
    logger.error("那一步沒有判失敗，但是 %s 沒有出現在 %s —— 上面應該有一行寫檔的警告。"
                 % (what, path))
    return False


def main_all():
    try:
        # 這一支自己只印診斷（走 logger，一律 stderr），stdout 從頭到尾留給
        # 子行程的產出。line_buffering 還是要開：stdout 被接到管線或檔案時是
        # 整塊緩衝的，而子行程的輸出和這一邊是兩個緩衝區 —— 不開的話
        # `add_analysis_note.py … > out.txt` 裡面的順序會亂掉。
        sys.stdout.reconfigure(encoding="utf-8", errors="replace",
                               line_buffering=True)
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, TypeError):
        pass

    parser = argparse.ArgumentParser(
        description="一個 log，四步跑完：讀 log → 收規則 → 分析 → "
                    "組成貼上用的文字",
        epilog="例：%(prog)s mylog.log --out-dir ./out")
    parser.add_argument("log", metavar="log 路徑",
                        help="要分析的 log 檔")
    parser.add_argument("--out-dir", metavar="資料夾",
                        help="四個產出寫到這裡；不給就用設定區的 OUT_DIR"
                             "（預設是這個檔案所在的資料夾）")
    parser.add_argument("--skip-collect", action="store_true",
                        help="不收規則，直接用產出資料夾裡現成的 %s"
                             % RULES_NAME)
    parser.add_argument("--phase", metavar="段落",
                        choices=("pre", "main", "post"),
                        help="指定分析哪一段（pre／main／post）；"
                             "不給就讓第 3 步自己挑")
    parser.add_argument("--path", metavar="四層路徑",
                        help="不照 log 的解析結果組路徑，直接用這一條，"
                             '逗號分隔，例如 "v1.0, ssd, feat, p1"')
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（一律走 stderr）")
    args = parser.parse_args()
    logger.set_verbose(args.verbose)

    # -v 要往下傳：那三支各自有自己的 logger 設定（同一個模組，不同的行程）。
    step_flags = ["-v"] if args.verbose else []

    log_path = os.path.abspath(args.log)
    if not os.path.isfile(log_path):
        logger.error("找不到 log：%s" % log_path)
        if os.path.isdir(log_path):
            logger.error("（那是一個目錄，不是檔案）")
        return 2

    out_dir = args.out_dir or OUT_DIR or _HERE
    out_dir = os.path.abspath(out_dir)
    if not os.path.isdir(out_dir):
        try:
            os.makedirs(out_dir)
        except (IOError, OSError) as exc:
            logger.error("建不出 --out-dir %s（%s）"
                         % (out_dir, getattr(exc, "strerror", exc)))
            return 2

    log_json_path = os.path.join(out_dir, LOG_NAME)
    rules_path = os.path.join(out_dir, RULES_NAME)
    report_path = os.path.join(out_dir, REPORT_NAME)
    note_path = os.path.join(out_dir, NOTE_NAME)

    # 路徑都換成絕對路徑再交出去。那三支的相對路徑規則不一樣（命令列的 -o 相對
    # 於工作目錄，--rules 相對於這個檔案所在的資料夾），絕對路徑在三支底下
    # 都是同一個意思。
    logger.info("%s: %s" % (_pad("log"), log_path))
    logger.info("%s: %s" % (_pad("產出"), out_dir))

    total = 1 + len(STEPS)

    # ---- 1. 讀 log -------------------------------------------------------
    logger.info(STEP_BANNER.format(index=1, total=total, title=PARSE_TITLE))
    _clear(log_json_path)
    try:
        doc = pps_log_utils.parse_file(log_path, include_lines=True)
    except pps_log_utils.PpsLogError as exc:
        logger.error("讀不了這份 log：%s" % exc)
        return 2

    logger.info("%s: %d 行，%s，找到 %d 個欄位"
                % (_pad("解析"), doc["source"]["line_count"],
                   _sections_line(doc), doc["found"]))

    levels, fallback, missing = derive_path(doc)
    width = max(len(one) for one in PATH_FIELD_LABELS)
    for index, label in enumerate(PATH_FIELD_LABELS):
        group, field = PATH_FIELDS[index]
        value = _field(doc, group, field).strip()
        logger.info("  第 %d 層 %-*s : %s"
                    % (PATH_FIELD_LEVELS[index], width, label,
                       value or "（log 裡沒有）"))

    if fallback:
        logger.info("  ↑ 第二層沒有，照設定用 %r" % PATH_LEVEL_2_WHEN_MISSING)

    if missing and not args.path:
        logger.error("組不出路徑：%s —— 這幾層沒有退路。" % "、".join(missing))
        logger.error("這份 log 的結果區塊裡應該有一行「Category, Pattern Name」。"
                     "先用 report <log> --facts 看看解析到了什麼。")
        return 2

    if args.path:
        levels = [one.strip() for one in args.path.split(PATH_SEPARATOR)]
        logger.info("%s: %s（--path 指定的，不是照 log 組的）"
                    % (_pad("路徑"), " / ".join(levels)))
    else:
        logger.info("%s: %s" % (_pad("路徑"), " / ".join(levels)))

    if not write_log_json(doc, log_json_path):
        return 1
    logger.info("%s: %s" % (_pad("寫出"), log_json_path))

    # ---- 2. 收規則 -------------------------------------------------------
    title, script, ok_codes, warn_codes = STEPS[0]
    if args.skip_collect:
        logger.info(STEP_BANNER.format(index=2, total=total, title=title))
        logger.info("--skip-collect：不收規則，用現成的 %s" % rules_path)
        if not os.path.isfile(rules_path):
            logger.error("但是那個檔案不在。先不帶 --skip-collect 跑一次，"
                         "或用 --out-dir 指到已經有 %s 的資料夾。" % RULES_NAME)
            return 2
    else:
        argv = [_script(script)] + step_flags + list(COLLECT_ARGS)
        if "--all" not in COLLECT_ARGS:
            argv.append(("%s " % PATH_SEPARATOR).join(levels))
        argv += ["-o", rules_path]
        _clear(rules_path)
        if not run_step(2, total, title, argv, ok_codes, warn_codes):
            _why_path_failed(levels, fallback)
            return 1
        if not _produced(rules_path, "規則 JSON"):
            return 1

    # ---- 3. 分析 ---------------------------------------------------------
    title, script, ok_codes, warn_codes = STEPS[1]
    argv = [_script(script), "--log-json", log_json_path,
            "--rules", rules_path, "-o", report_path] + step_flags
    if args.phase:
        argv += ["--phase", args.phase]
    _clear(report_path)
    if not run_step(3, total, title, argv, ok_codes, warn_codes):
        return 1
    if not _produced(report_path, "報告 JSON"):
        return 1

    # ---- 4. 組文字 -------------------------------------------------------
    title, script, ok_codes, warn_codes = STEPS[2]
    argv = [_script(script), report_path, "-o", note_path] + step_flags
    _clear(note_path)
    if not run_step(4, total, title, argv, ok_codes, warn_codes):
        return 1
    if not _produced(note_path, "貼上用的文字"):
        return 1

    logger.info(DONE_LEAD)
    for label, path in (("log JSON", log_json_path),
                        ("規則", rules_path),
                        ("報告", report_path),
                        ("貼上用", note_path)):
        logger.info(DONE_LINE.format(label=_pad(label), path=path))

    return 0


# ===========================================================================
# 四步之間怎麼接
# ===========================================================================

# 腳本檔名 → 進入點。流程那一份程式碼還是把「要跑哪一支」寫成一個命令列
# （[python, 腳本, 旗標…]），只是現在不另外開行程，查這張表直接呼叫。
#
# 保留那層間接而不是改寫成直接呼叫，是因為回傳值的語意都掛在上面：收規則回 1
# 是「有格式問題但 JSON 照產」（繼續跑、警告再喊一次）、回 2 是「什麼都沒產」
# （停）。那張 STEPS 表、ok_codes、warn_codes 因此一個字都不用動。
_ENTRY_BY_SCRIPT = {
    "get_rules.py": "main_rules",
    "make_report.py": "main_report",
    "make_note.py": "main_note",
}


def _call_step(command):
    """跑一步。command 是 [python, 腳本, 旗標…]，回那一步的回傳值。

    SystemExit 要自己接：那幾步有些致命錯誤是 `raise SystemExit("訊息")`，在子
    行程裡那會印訊息、回 1，這裡要把同樣的事做出來。
    """
    script = os.path.basename(command[1])
    name = _ENTRY_BY_SCRIPT.get(script)
    entry = globals().get(name) if name else None
    if entry is None:
        print("認不得這一步：%s" % script, file=sys.stderr)
        return 127

    old_argv = sys.argv
    sys.argv = [script] + list(command[2:])
    try:
        code = entry()
    except SystemExit as exc:
        code = exc.code
        if isinstance(code, str):
            print(code, file=sys.stderr)
            code = 1
    finally:
        sys.argv = old_argv

    if code is None:
        return 0
    try:
        return int(code)
    except (TypeError, ValueError):
        return 1


# ===========================================================================
# 命令列
# ===========================================================================

# 子指令 → 進入點。這裡只是把 sys.argv 擺好再叫它，等價於直接跑那一步。
_SUBCOMMANDS = (
    ("all", "main_all", "四步跑完（不給子指令時的預設）"),
    ("log", "main_log", "只切段並印出來，給人眼確認"),
    ("rules", "main_rules", "只去 Confluence 收規則"),
    ("report", "main_report", "只分析（--dry-run 可以只看 prompt）"),
    ("note", "main_note", "只把報告排成要貼的那一段"),
)


def _usage():
    print(__doc__.strip().splitlines()[0])
    print("")
    print("用法：")
    print("  add_analysis_note.py <log 路徑>              四步跑完")
    print("  add_analysis_note.py <子指令> [那一步的旗標]")
    print("")
    print("子指令：")
    for name, _, note in _SUBCOMMANDS:
        print("  %-8s %s" % (name, note))
    print("")
    print("每一個子指令自己的旗標：add_analysis_note.py <子指令> --help")


def main():
    if not _check_utils():
        return 1

    # host 模式沒有命令列：log 路徑、訊息、結果都走那個系統的 API。
    if _HOST_MODE:
        return run(sys.modules[__name__])

    argv = sys.argv[1:]
    if argv and argv[0] in ("-h", "--help"):
        _usage()
        return 0

    table = {name: entry for name, entry, _ in _SUBCOMMANDS}
    if argv and argv[0] in table:
        entry_name, rest = table[argv[0]], argv[1:]
    else:
        # 沒給子指令＝跑完整流程，維持 `add_analysis_note.py mylog.log` 這個用法。
        entry_name, rest = "main_all", argv

    sys.argv = [sys.argv[0]] + list(rest)
    return globals()[entry_name]()


if __name__ == "__main__":
    sys.exit(main())
