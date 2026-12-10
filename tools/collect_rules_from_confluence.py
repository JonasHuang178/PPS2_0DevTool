#!/usr/bin/env python3
"""把 Confluence 規則頁上的表格收集成一份 JSON。

本程式不分析 log、不呼叫 AI，只做兩件事：照頁面階層的路徑找到起點，把那一支
底下所有規則頁的表格收成一個集合，然後寫出 JSON。

    # 從 ROOT_PAGE 一路往下收完，不挑 —— 不帶參數就是這個
    python tools/collect_rules_from_confluence.py            # 寫到 OUTPUT_JSON
    python tools/collect_rules_from_confluence.py -o out.json   # 改寫到別的檔
    python tools/collect_rules_from_confluence.py --demo --all

    # 只收某一支：用階層路徑（命令列優先於設定區的 PATHS）
    python tools/collect_rules_from_confluence.py "v1.0, ssd, feat, p1"
    python tools/collect_rules_from_confluence.py "v1.0, ssd, feat"      # p1 + p2
    python tools/collect_rules_from_confluence.py "v1.0"                 # 整個 v1.0
    python tools/collect_rules_from_confluence.py "v1.0, ssd" "v2.0, sd" # 兩支一起收

    python tools/collect_rules_from_confluence.py --demo "v1.0"   # 內建假樹，不連線
    python tools/collect_rules_from_confluence.py --file page.xml  # 單頁，存下來的 storage
    python tools/collect_rules_from_confluence.py --page 123456    # 單頁，用 id
    python tools/collect_rules_from_confluence.py "v1.0" -o rules.json

PATHS 有填就收那幾支，清空（或下 --all）就從 ROOT_PAGE 一路往下全收。

PATH_DEPTH 規定每一條路徑必須是幾層（預設 4，也就是 "v1.0, ssd, feat, p1"
這種指到葉頁的寫法），送出任何請求之前就先檢查。STRICT_PATHS 開著時，只要有
一條路徑走不到就**整個判失敗**、不產生 JSON、回傳 2 —— 少收一頁的 JSON 拿去
跑分析只會得到安靜的錯答案。

JSON 寫到設定區的 OUTPUT_JSON（預設 tools/rules.json，正好是
analyze_log.py 的 RULES_JSON 預設值）；命令列的 -o 優先，
OUTPUT_JSON 清空就回到印在 stdout。

回傳值：0 全部正常、1 有格式問題但 JSON 照產（或寫不進檔案、已改走
stdout）、2 路徑層數不對或走不到（什麼都沒產）。

路徑是**頁面標題**，用逗號分隔，一層一個；大小寫不符時會再試一次不分大小寫
（唯一的例外是 SPACE_KEY 模式的第一層，Confluence 那個端點本來就只做精確
比對）。路徑走到哪一頁，就從那一頁開始往下收 —— 那一頁自己也算。

    v1.0                    "v1.0, ssd, feat"  收 p1 與 p2
        ssd                 "v1.0, ssd"        收 feat（沒有表格，當分類頁跳過）
            feat                               加上 p1、p2
                p1          "v1.0"             收 p1、p2、p3
                p2
            Pre-process     階段頁，案例收到 phase_cases.pre
            Post-process    階段頁，案例收到 phase_cases.post
        sd
            feat
                p3

沒有任何表格的頁面當成**分類頁**，靜靜跳過；有表格但區段或欄位不對的才報錯。

⚠️ 一個節點一次請求：走路徑是一層一次，收子樹是一頁一次。整個 v1.0 收下來
是幾十次請求，所以 MAX_PAGES 留了上限。

--demo 使用內建的假頁面階層，不需要 requests、不需要 PAT、不需要連得到
Confluence，可以先用它確認解析規則符合實際頁面的長相，再換成真的頁面。

頁面長相（一頁，兩個區段，每個區段下面一張表）：

    - 測項說明
    本測項是一個測試 device 是否正常運作的基本功能測試。

    - 額外資訊
    | 編號 | 項目名稱 | 怎麼找 | 要取什麼 | 多筆處理 | 輸出條件 | 輸出 |

    - 案例清單
    | 編號 | 案例名稱 | 判定條件 | 根本原因 | 處理方式 | JIRA 連結 |

「測項說明」後面接的是**文字不是表格**，只有階層最後一層（實際測項那一頁）會
寫它。它不參與分析，收下來只為了印在最後的報告上。

log 框架跑的是 pre-process() / main-process() / post-process()，前後兩個階段各
有一份案例清單，寫在**獨立的頁面**上（PHASE_PAGES，實際是掛在 ssd 那一層的
Pre-process 與 Post-process）。那種頁面只有「案例清單」一個區段，沒有額外資訊
也沒有測項說明，而且它的案例**不併進主流程那一份**，另外放在：

    "phase_cases": {"pre": [...], "post": [...]}

路徑不必為它們改 —— 照樣指到測項頁（"v1.0, ssd, feat, p1"）。走路徑的時候每一
層的子頁本來就列過一遍了（而且帶著內文），階段頁就是從那份清單裡挑出來的，所以
這件事不會多發任何請求。認的是**頁面標題**而不是層數（不分大小寫），因此掛在哪
一層都找得到；同一條路徑上有好幾份時深的覆蓋淺的，和規則同一個規則。

區段標題只認 SECTION_EXTRACTS／SECTION_CASES 這兩個字串，**沒有別名**，但用什麼
標記都行（項目符號、標題、單純一行字）—— 腳本找的是「這段文字之後的第一張表」。
對欄靠標頭的名稱，所以欄位的順序可以不一樣、也可以多出沒用到的欄。

一條額外資訊的多個條件寫在**同一格**裡，用 1. 2. 3. 分段：

    | 輸出條件                      | 輸出                          |
    | 1. 一次都沒命中。              | 0. 此測試模式為 `<取到的內容>` |
    | 2. 有 Fail 且含 debug mode。   | 1. log 裡沒有記錄測試模式      |
    | 3. 有 Fail 且不含 debug mode。 | 2. 本次測試為 Fail，並開啟…    |
    |                               | 3. 本次測試為 Fail，沒有開啟… |

編號怎麼來（兩格一樣的規則）：

  * 每一段都自己帶 "1." "2." 這種前綴 → 就用它寫的號
  * 一段都沒帶號 → 依**段落順序**發 1、2、3……（所以 Confluence 的自動編號
    清單也可以，數字雖然不在文字裡，順序還在）
  * 有些帶有些沒帶 → 當成寫錯，進 problems

配對靠號碼：輸出條件 N 配輸出 N。**輸出的 0 號是預設輸出**（所有條件都不成立
時那一句）。想要預設輸出就得手打 "0."，自動編號清單從 1 開始、表達不出 0。

「輸出條件」整格空白時，「輸出」那一格就整格當預設輸出 —— 沒有條件要判斷的
規則就這樣寫一句話。

同一條規則也可以佔好幾列（**編號相同的列是同一條**，續列裡留空的欄位是
「同上」），各列的條件依序接在後面。JSON 裡的 number 是程式依序發的。

收好幾頁時會撞名：兩頁都定義「測試模式」的話，**先收到的贏**（路徑的先後，
同一支裡深度優先），後來的那一份丟掉並記進 problems。案例也一樣，依編號。
每一條規則與案例都帶 source，記著它是從哪一頁來的，撞名時才查得出來。

案例的順序就是優先順序，所以**收集的順序會影響判定結果** —— 路徑給的順序
就是優先順序。

輸出的 JSON 直接對應 analyze_log.py 需要的欄位，由該程式讀取；本程式只負責
收集與寫檔，不碰分析那一端。
"""

import argparse
import json
import re
import sys

from html.parser import HTMLParser
from urllib.parse import unquote, urlparse

# ===========================================================================
# ⚠️ 設定區：以下都寫死，部署前請改成實際的值
# ===========================================================================

# Confluence Server 的根網址。
# ⚠️ 不要帶 /display/... 也不要帶 /rest/api，兩種都會變成 404。
CONFLUENCE_URL = "https://wiki.example.com"

# Confluence 的 personal access token（和 Jira 的 PAT 是兩回事，不能互用）。
CONFLUENCE_TOKEN = "PUT_YOUR_CONFLUENCE_PAT_HERE"

# 路徑的第一層（v1.0、v2.0…）掛在哪裡，兩種填一種：
#   ROOT_PAGE   這些版本頁的**共同父頁面**，數字 id 或網址。有填就從它的子頁
#               裡找第一層，最精準
#   SPACE_KEY   沒有共同父頁時填空間 key，第一層用「空間 + 標題」直接查
# 兩個都填以 ROOT_PAGE 為準；兩個都沒填就只能用 --page／--file 跑單頁。
ROOT_PAGE = ""
SPACE_KEY = "ENG"

# 命令列沒給路徑時要收的路徑，**寫死在這裡**，一條一個字串。
# 這樣測試時直接 `python tools/collect_rules_from_confluence.py` 就好，不必每次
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
#   4      四層都要有，等於以前的行為
#
# 第二層有一個例外在呼叫端（run_all.py）：log 裡沒有 APP Release Version 時
# 第二層用 PATH_LEVEL_2_WHEN_MISSING（預設 "develop"）。那一頁也不在的時候，
# 就是這裡說的「第二層走不到」—— 照樣失敗。
REQUIRED_DEPTH = 2

# 有路徑走不到時要不要整個判失敗。
#   True   立刻停、不寫 JSON、回傳 2 —— 收到的規則少一頁就是錯的，
#          那種 JSON 拿去跑分析只會得到「安靜的錯答案」
#   False  記進 problems、跳過那一條、其餘照收（回傳 1）
STRICT_PATHS = True

# --page 的預設值。要讀單一頁面時用 --page（不給值就用這個）。
PAGE = "123456"

# 路徑的分隔符號。"v1.0, ssd, feat, p1" 就是靠它切的。
PATH_SEPARATOR = ","

# 路徑上的某一層，在 Confluence 上的**頁面標題**長什麼樣。
#
# Confluence 的標題在**整個空間**裡不能重複 —— 不是兄弟之間，是整個空間。所以
# 同一個空間裡要擺好幾個產品、而每個產品底下都有一頁叫 develop 的時候，那幾頁
# 的標題就得自己帶上下文。這個格式說「路徑的第 n 層，那一頁的標題怎麼組」：
#
#   "{path}"        第一層到這一層，用 TITLE_JOIN 串起來：預設
#                   valition、valition - develop、valition - develop - E27T
#   "{name}"        這一層自己的名字 —— 標題和路徑上寫的一模一樣。一個空間
#                   只擺一個產品的時候才夠
#
# **只帶一段前綴（"{top}-{name}"）不夠**：同一個產品底下 develop 和 v1.0 各有
# 一頁 E27T，兩邊組出來都是 valition-E27T，照樣撞。要唯一就得整條帶上
# （"{path}"）—— 名字會在同一個深度、不同的父頁底下重複出現，而撞名看的是
# 整個空間。
#
# 只影響「去哪一頁找」。路徑本身、覆蓋規則（誰的路徑是誰的前綴）、訊息裡印的
# 路徑，用的都還是路徑上那些名字 —— 標題怎麼擺是 Confluence 的限制，不是規則
# 的一部分，混在一起的話「規則屬於哪一層」會跟著頁面改名而變。
#
# 組出來的標題要以**這一層的名字**收尾（上面三種都是）。階段頁（PHASE_PAGES）
# 和路徑上的頁面住在同一個空間，一樣會撞名，所以它們的標題也得帶上下文，而
# 認那幾頁的時候是認結尾 —— 它們不在路徑上，沒有層數可以算。
TITLE_FORMAT = "{path}"

# {path} 用什麼把各層串起來。頁面標題怎麼寫這裡就要怎麼填，空白也算。
TITLE_JOIN = " - "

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
# **一個區段只認一個字串**，沒有別名 —— 頁面上就得寫這兩個字。原本收「關鍵訊息」
# 「案例說明」「案例」當別名，拿掉了：同一件東西有好幾個合法寫法，各頁就會各寫
# 一種，而規則散在階層的好幾層、彼此還會互相覆蓋，到時候「這兩頁的區段是不是同
# 一個」就得靠記憶判斷。少一個寫法比少一次誤判便宜。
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
# 相對路徑是**相對於本腳本所在的資料夾**（也就是 tools/），不是執行時的工作
# 指令 —— 這樣從哪個目錄跑都會寫到同一個地方，而且和 analyze_log.py
# 的 RULES_JSON 預設值對得上，兩支不用各自改。命令列給的 -o 則照一般習慣，
# 相對於執行時的工作目錄。
#
# 設成 "" 或 None 就回到印在 stdout（還是可以自己接 > rules.json）。
OUTPUT_JSON = "rules.json"

# 自簽憑證的地端服務要設 False，否則 SSL 驗證會先失敗。
VERIFY_SSL = False

# ===========================================================================
# 設定區結束
# ===========================================================================


# 讓 `from script_utils import confluence_utils` 找得到 —— scripts/ 不是安裝
# 進去的套件，要自己把它掛上 sys.path。
import os                                   # noqa: E402

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_REPO_ROOT, "scripts"))

# 診斷訊息、警告、進度一律走 script_utils/logger —— 專案裡唯一設定 logging 的
# 地方，全部等級都印在 stderr（openspec/specs/script-envelope「統一的診斷
# 輸出模組」、「輸出通道分離」）。stdout 只留給結果。
from script_utils import logger             # noqa: E402


# ---------------------------------------------------------------------------
# 一、把 storage 裡的表格拆成「列 × 格 × 段」
# ---------------------------------------------------------------------------

# 這些標籤收起來的時候算一個段落界線。少了這一步，<p>1. A</p><p>2. B</p>
# 會黏成 "1. A2. B"，條件就切不開了。
_BLOCK_TAGS = ("p", "li", "div", "h1", "h2", "h3", "h4", "h5", "h6")

_BREAK = "\n"               # 段落界線的記號，只在格子內部用


class _TableReader(HTMLParser):
    """從 storage 挑出表格。只收最外層的表，巢狀表的文字併進所在的格。

    用 html.parser 而不是正規表示式：格子裡會有 <p>、<br/>、&quot; 這些東西，
    巨集甚至會帶一整張表進來，用字串比對遲早會漏。

    每一格存的是**段落清單**，因為「輸出條件」和「輸出」要依 1. 2. 3. 切開，
    而那些號碼在 storage 裡是分散在各自的 <p> 或 <li> 裡的。

    每張表記下它在原文裡的位置（行, 欄），這樣才能回答「某段文字之後的第一張
    表是哪一張」—— storage 常常整頁擠成一行，所以位置要連欄一起比。
    """

    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.tables = []        # [{"at": (行, 欄), "rows": [[[段, ...], ...], ...]}]
        self.texts = []         # [((行, 欄), 文字)]，用來找區段標題
        self.spans = []         # 有 colspan/rowspan 的格，欄位會對不起來
        self._open = []         # 表格的巢狀堆疊
        self._rows = None
        self._row = None
        self._cell = None
        self._links = None      # 這一格裡 <a href> 的網址，照出現順序

    # -- 標籤 ---------------------------------------------------------------

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._open.append(self.getpos())
            if len(self._open) == 1:
                self._rows = []
            return

        if tag == "br" and self._cell is not None:
            self._cell.append(_BREAK)
            return

        if tag == "a" and self._links is not None:
            # 顯示文字照常進 self._cell，網址另外收 —— 「純紀錄」的欄要的是網址，
            # 而 Confluence 上貼網址常會被自動換成顯示成頁面標題的連結。
            for name, value in attrs:
                if name == "href" and value:
                    self._links.append(value)
            return

        if len(self._open) != 1:
            return                  # 不在表格裡，或在巢狀表裡

        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell = []
            self._links = []
            for name, value in attrs:
                if name in ("colspan", "rowspan") and value not in (None, "1"):
                    self.spans.append((self.getpos(), name, value))

    def handle_endtag(self, tag):
        if tag == "table":
            if not self._open:
                return
            at = self._open.pop()
            if not self._open:                      # 最外層關起來才收
                self.tables.append({"at": at, "rows": self._rows or []})
                self._rows = None
            return

        if tag in _BLOCK_TAGS and self._cell is not None:
            self._cell.append(_BREAK)
            return

        if len(self._open) != 1:
            return

        if tag in ("td", "th") and self._cell is not None:
            if self._row is not None:
                self._row.append(_segments("".join(self._cell), self._links))
            self._cell = None
            self._links = None
        elif tag == "tr" and self._row is not None:
            if self._rows is not None:
                self._rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
            return
        text = " ".join(data.split())
        if text:
            self.texts.append((self.getpos(), text))


class _Cell(list):
    """一格：段落清單，外加那一格裡的超連結網址。

    刻意**繼承 list** 而不是換成另一種型別 —— 既有的程式（cell_text、
    split_numbered、rows_as_dicts…）全都把一格當成「段落的清單」在用，改型別
    就得一處一處跟著改，而每一處都是一個改漏的機會。
    """

    def __init__(self, segments, links=None):
        list.__init__(self, segments)
        self.links = list(links or ())


def _segments(raw, links=None):
    """一格的原文 → _Cell。每一段內部的空白收成一個空格，空段丟掉。"""
    out = []
    for piece in raw.split(_BREAK):
        text = " ".join(piece.split())
        if text:
            out.append(text)
    return _Cell(out, links)


def cell_text(cell):
    """一格的全部文字（段落用空格接起來）。不需要分段的欄位用這個。"""
    return " ".join(cell)


def cell_link(cell):
    """一格裡第一條超連結的網址；沒有超連結就回那一格的文字。

    回文字而不是空字串：填的人直接打單號（PPS-1234）而不是貼網址，那也是有效
    的紀錄，不該因為「不是連結」就丟掉。
    """
    links = getattr(cell, "links", None)
    if links:
        return links[0]
    return cell_text(cell)


def read_page(storage):
    """解析一次 storage，回 (表格清單, 文字清單, colspan/rowspan 的格)。"""
    reader = _TableReader()
    reader.feed(storage)
    reader.close()
    return reader.tables, reader.texts, reader.spans


def table_after(tables, texts, name, problems):
    """找「文字就是 name 的那一行之後的第一張表」。找不到回 None。

    name 要**完全相同**（剝掉項目符號與前後空白之後）。不做模糊比對：區段標題
    認錯的代價是整張表被套上另一組欄位，而那會變成「標頭少了六欄」這種看起來像
    別的毛病的訊息。
    """
    hits = [at for at, text in texts if text.strip(" -*·•\t") == name]
    if not hits:
        problems.append("頁面上找不到區段標題「%s」（要完全相同，不能帶冒號"
                        "或其他標點）" % name)
        return None

    at = min(hits)
    later = [one for one in tables if one["at"] > at]
    if not later:
        problems.append("找到區段標題「%s」，但它後面沒有表格" % name)
        return None

    return min(later, key=lambda one: one["at"])


def text_after(texts, tables, name):
    """找「文字就是 name 的那一行之後的那段文字」。沒有那一行回 ""。

    到**下一個區段標題或第一張表**為止，哪個先到算哪個 —— 否則「測項說明」會把
    後面「額外資訊」那一行也一起吃進來。

    找不到不算錯，所以不收 problems：中間層的頁面本來就不會寫這一段。
    """
    stops = (SECTION_EXTRACTS, SECTION_CASES)

    hits = [at for at, text in texts if text.strip(" -*·•\t") == name]
    if not hits:
        return ""

    at = min(hits)
    end = min([one["at"] for one in tables if one["at"] > at] or [None])

    out = []
    for where, text in texts:
        if where <= at:
            continue
        if end is not None and where > end:
            break
        if text.strip(" -*·•\t") in stops:
            break
        out.append(text)

    return "\n".join(out).strip()


# ---------------------------------------------------------------------------
# 二、照標頭的名稱對欄
# ---------------------------------------------------------------------------

def rows_as_dicts(table, fields, where, problems, optional=None):
    """把一張表變成 [{欄位鍵: 段落清單}, ...]，第一列當標頭。

    對欄靠的是標頭的**名稱**，不是第幾欄 —— 所以頁面上欄位的順序可以調、
    可以多一欄備註，解析不受影響。沒有名字的欄（標頭那一格是空的）直接忽略，
    那通常是畫表格時多留的一欄。

    optional 裡的欄**有就收、沒有也不報錯**，而且那一列沒有這一欄時鍵不存在，
    不是空字串 —— 「這張表沒有這一欄」和「這一格是空的」要分得出來。
    """
    rows = table["rows"]
    if not rows:
        problems.append("%s 的表格是空的" % where)
        return []

    optional = optional or {}
    header = [cell_text(cell) for cell in rows[0]]
    wanted = dict((label, key) for key, label in fields.items())
    wanted.update(dict((label, key) for key, label in optional.items()))

    index = {}
    for position, label in enumerate(header):
        if not label:
            continue                            # 沒有名字的欄：忽略
        key = wanted.get(label)
        if key is None:
            continue                            # 多出來的欄（備註…）：忽略
        if key in index:
            problems.append("%s 的標頭有兩欄都叫「%s」" % (where, label))
            continue
        index[key] = position

    # 只有必填欄會算「少了」—— optional 的欄不在就是不在。
    missing = [fields[key] for key in sorted(fields) if key not in index]
    if missing:
        problems.append(
            "%s 的標頭少了這些欄：%s（目前讀到的標頭是 %s）"
            % (where, "、".join(missing), "｜".join(header) or "(空的)"))
        return []

    out = []
    for number, row in enumerate(rows[1:], start=2):
        if not any(cell for cell in row):
            continue                            # 整列空白：當成排版用的空列
        if len(row) != len(header):
            problems.append(
                "%s 第 %d 列有 %d 格，標頭有 %d 欄 —— 對不起來，多半是合併了"
                "儲存格" % (where, number, len(row), len(header)))
            continue
        out.append(dict([(key, row[position]) for key, position in index.items()]
                        + [("_row", number)]))
    return out


# ---------------------------------------------------------------------------
# 三、一格裡的 1. 2. 3.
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
# 四、把列組成規則
# ---------------------------------------------------------------------------

_INHERIT = ("item", "how", "what", "multiple")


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
                    "multiple": "", "default_output": "", "conds": []}
            by_id[ident] = rule
            rules.append(rule)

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
                              problems),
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
# 五、照階層路徑走，把一整支收起來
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
        # 住在同一個空間，一樣不能重複）。三種格式組出來都以這一層的名字收尾，
        # 所以認結尾就夠 —— 而且這裡本來就沒有祖先鏈可用：take() 看到的是
        # 「某一頁」，--page 看到的是單獨一頁。
        if TITLE_FORMAT != "{name}" and name.endswith(wanted):
            return phase
    return ""


class PathNotFound(Exception):
    """有路徑走不到，而且 STRICT_PATHS 開著 —— 整個收集作廢。"""


def page_title_of(path, depth):
    """路徑的第 depth 層（1 起算）在頁面上叫什麼標題。見 TITLE_FORMAT。"""
    names = list(path[:depth])
    if not names:
        return ""
    return TITLE_FORMAT.format(name=names[-1], top=names[0],
                               path=TITLE_JOIN.join(names))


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
        # 到這裡才 import，--demo／--file 就不需要 requests。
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
# 六、內建範例：不連線也能確認解析規則
# ---------------------------------------------------------------------------

def _cell(text, tag="td"):
    """一格。

    text 給 list 就一段一個 <p>，模擬頁面上分行寫的樣子；開頭是 "<" 的字串
    當成現成的標籤原樣放進去（拿來塞 <ol> 清單）。
    """
    if isinstance(text, (list, tuple)):
        body = "".join("<p>%s</p>" % one for one in text)
    elif text.startswith("<"):
        body = text
    else:
        body = "<p>%s</p>" % text if text else ""
    return "<%s>%s</%s>" % (tag, body, tag)


def _table(header, rows):
    out = ["<tr>%s</tr>" % "".join(_cell(one, "th") for one in header)]
    for row in rows:
        out.append("<tr>%s</tr>" % "".join(_cell(one) for one in row))
    return "<table><tbody>%s</tbody></table>" % "".join(out)


# 刻意做得和真頁面一樣彎：項目符號當區段標題、標頭多一欄「備註」、條件與輸出
# 寫在同一格用 1. 2. 3. 分段、K-006 的條件用 Confluence 的自動編號清單
# （文字裡沒有數字，只剩順序）。
_E_HEAD = ["編號", "項目名稱", "怎麼找", "要取什麼", "多筆處理",
           "輸出條件", "輸出", "備註"]
_C_HEAD = ["編號", "案例名稱", "判定條件", "根本原因", "處理方式"]

# 加了純紀錄欄的版本。假樹刻意**只有一部分頁面**有這一欄 —— 混著用才測得到
# 「舊頁面沒加也照跑」這件事。
_C_HEAD_JIRA = _C_HEAD + [CASE_OPTIONAL_FIELDS["jira"]]

# 三個條件 + 預設輸出，兩格都手打號碼。
_R_MODE = [
    "K-001", "測試模式", '在 log 裡找出現 "support mode:" 的那一行。',
    '取 "support mode:" 這個冒號後面的全部內容，到該行結尾為止。',
    "只取第一個",
    ["1. 如果這一條一次都沒命中。",
     '2. 如果 log 裡有出現 "Test Case Fail"，而且取到的值包含 "debug mode"。',
     '3. 如果 log 裡有出現 "Test Case Fail"，而且取到的值不包含 "debug mode"。'],
    ["0. 此測試模式為 `&lt;取到的內容&gt;`",
     "1. log 裡沒有記錄測試模式",
     "2. 本次測試為 Fail，並開啟 debug mode",
     "3. 本次測試為 Fail，沒有開啟 debug mode"],
    "優先度低"]

# 沒有條件：輸出整格就是預設輸出。
_R_DEVICE = [
    "K-003", "連接裝置", '在 log 裡找出現 "Device connected:" 的那些行。',
    '取 "Device connected:" 冒號後面的第一個字，遇到空白或括號就停。',
    "全部列出", "", "此次連接的裝置為 `&lt;取到的內容&gt;`", ""]

# 條件那一格用 Confluence 的自動編號清單：文字裡沒有數字，只剩順序。輸出
# 照樣要手打 0.，自動清單從 1 開始、表達不出預設輸出。
_R_VERSION = [
    "K-006", "套件版本",
    '在 log 裡找同一行裡先出現 "Package version"、後面又出現 '
    '"from JIRA key" 的那一行。',
    "取兩個值：版本號與 JIRA key，value 回陣列。",
    "只取第一個",
    "<ol><li><p>如果這一條一次都沒命中。</p></li></ol>",
    ["0. Package version is &lt;取到的內容1&gt; 是從 &lt;取到的內容2&gt; 找到的",
     "1. can not find version"],
    ""]

# p1 的專屬版本：項目名稱和 _R_MODE 一樣，所以會覆蓋掉 v1.0 的通則。
_R_MODE_P1 = [
    "K-001", "測試模式", '在 log 裡找出現 "support mode:" 的那一行。',
    '取 "support mode:" 冒號後面的全部內容。p1 這一頁的格式多一個前綴，'
    '取到的值要去掉開頭的 "pps2-"。',
    "只取第一個", "", "p1 的測試模式為 `&lt;取到的內容&gt;`", ""]

_R_FAILED_ITEM = [
    "K-004", "失敗的測項", '在 log 裡找出現 "Test Case Fail:" 的那些行。',
    '取 "Test Case Fail:" 冒號後面的測項名稱，遇到空白或左括號就停。',
    "全部列出", "", "失敗的測項為 `&lt;取到的內容&gt;`", ""]

_R_STATS = [
    "K-005", "測試結果統計", '在 log 裡找出現 "TestRunner finished:" 的那一行。',
    '取 "TestRunner finished:" 冒號後面的全部內容，到該行結尾為止。',
    "只取第一個", "", "此次測試結果為 `&lt;取到的內容&gt;`", ""]

_C_FAIL = ["CASE-001", "測試案例失敗", 'log 裡出現 "Test Case Fail" 這個字串。',
           "測試項目的實際結果與預期值不符，待測程式或測項條件其中一方有問題。",
           "比對該測項的預期值與實際值，再回報給該測項的負責人。"]
# 這一筆多了 JIRA 連結，而且是「貼網址被 Confluence 自動變成連結」的樣子 ——
# 顯示文字是單號加標題，收下來的要是 href 裡的網址。
_C_DEVICE = ["CASE-002", "裝置未連接", 'log 裡出現 "Device not found"。',
             "測試開始前裝置沒有被正確連上，或中途斷線。",
             "檢查傳輸線與電源，重新插拔裝置後再重跑一次。",
             '<a href="https://jira.example.com/browse/PPS-1234">'
             'PPS-1234: 裝置連線不穩</a>']
# 這一筆只打單號，沒有貼成連結 —— 那也是有效的紀錄。
_C_TIMEOUT = ["CASE-003", "連線逾時", 'log 裡出現 "Timeout" 或 "timed out"。',
              "與目標服務或裝置的連線在時限內沒有完成。",
              "確認網路與對端服務是否存活，必要時調高逾時秒數後重試。",
              "PPS-5678"]


# 階段頁上的案例。編號前綴刻意和主流程的 CASE-xxx 不一樣，但**就算一樣也不會
# 互相覆蓋** —— 它們在不同的桶裡。
_C_PRE_MOUNT = ["PRE-001", "掛載失敗", 'log 裡出現 "mount failed"。',
                "測試開始前 device 沒有被掛起來，後面的測項一個都不會跑。",
                "確認 device 有沒有被別的程序佔住，重新掛載後再跑一次。",
                "PPS-2001"]
_C_PRE_FW = ["PRE-002", "韌體版本不符",
             'log 裡出現 "firmware mismatch"。',
             "燒進去的韌體不是這一輪要測的版本，前置檢查就擋下來了。",
             "重新燒錄這一輪指定的版本，再從頭跑一次。"]
_C_POST_UNMOUNT = ["POST-001", "卸載逾時", 'log 裡出現 "unmount timeout"。',
                   "收尾時 device 還在忙，卸載等不到回應。",
                   "確認背景還有沒有沒結束的寫入，調長等待秒數後重跑收尾。"]
_C_POST_COLLECT = ["POST-002", "log 收集失敗",
                   'log 裡出現 "collect log failed"。',
                   "收尾要把 device 上的 log 撈回來，但路徑不存在或權限不足。",
                   "檢查收集路徑與權限，手動撈一次確認撈得到。"]


# CASE-001 的 p1 專屬版本：編號一樣，所以會覆蓋 v1.0 的那一份。
_C_FAIL_P1 = ["CASE-001", "測試案例失敗（p1）",
              'log 裡出現 "Test Case Fail" 這個字串。',
              "p1 這一支的測項條件比通則嚴，實際值差一個 LSB 就算失敗。",
              "先確認是不是量測誤差，再回報給 p1 的負責人。"]


def _rules_page(erows, crows, note=""):
    """組一頁規則頁的 storage。

    案例表的標頭**照列的長度挑** —— 有任何一列帶了純紀錄欄就用加長版的標頭。
    用旗標的話，加了欄位忘了改旗標就會得到「某列比標頭多一格」，而那個錯訊息
    講的是合併儲存格，離成因很遠。
    """
    wide = any(len(row) > len(_C_HEAD) for row in crows)
    head = ""
    if note:
        # 最後一層的頁面才有這一段，而且它在兩張表**前面** —— 順序照使用者
        # 頁面上的寫法。
        head = ("<ul><li><p>%s</p></li></ul>" % SECTION_NOTE
                + "".join("<p>%s</p>" % one for one in note.split("\n")))
    return (head
            + "<ul><li><p>額外資訊</p></li></ul>" + _table(_E_HEAD, erows)
            + "<ul><li><p>案例清單</p></li></ul>"
            + _table(_C_HEAD_JIRA if wide else _C_HEAD, crows))


def _cases_page(crows):
    """組一頁**階段頁**的 storage：只有案例清單，沒有另外兩個區段。

    有任何一列帶了純紀錄欄就用加長版的標頭，短的那幾列補空格 —— 真的表格是
    長方形的，某一列少一格會被當成合併儲存格，那是這個假樹不該製造的雜訊。
    """
    head = _C_HEAD_JIRA if any(len(row) > len(_C_HEAD) for row in crows) else _C_HEAD
    rows = [list(row) + [""] * (len(head) - len(row)) for row in crows]
    return ("<ul><li><p>%s</p></li></ul>" % SECTION_CASES
            + _table(head, rows))


# --file 以外的單頁範例：三條規則、兩個案例，全在一頁。
SAMPLE_STORAGE = _rules_page([_R_MODE, _R_DEVICE, _R_VERSION],
                             [_C_FAIL, _C_TIMEOUT])

# 分類頁：只有說明，沒有表格 —— 收集時要被靜靜跳過。
_CONTAINER = "<p>這一層只是分類，規則寫在底下的頁面。</p>"

# 內建的假頁面階層，供 --demo 使用：
#   v1.0 / ssd / feat / p1、p2        v1.0 / sd / feat / p3
#   v1.0 / ssd / Pre-process、Post-process      （階段頁，只有案例清單）
#   v2.0 / ssd、sd                    （v2.0 底下還沒寫規則）
FAKE_TREE = {
    # "0" 就是 ROOT_PAGE 那一頁：版本頁的共同父頁面。
    "0": {"title": "規則根", "parent": None, "storage": _CONTAINER},

    # 規則分散在各層：淺的是通則，深的是專屬。p1 的「測試模式」與 CASE-001
    # 和 v1.0 同名，所以會覆蓋掉 v1.0 的那一份。
    "100": {"title": "v1.0", "parent": "0",
            "storage": _rules_page([_R_MODE], [_C_FAIL])},
    "110": {"title": "ssd", "parent": "100",
            "storage": _rules_page([_R_DEVICE], [_C_DEVICE])},
    "111": {"title": "feat", "parent": "110",
            "storage": _rules_page([_R_VERSION], [_C_TIMEOUT])},
    "112": {"title": "p1", "parent": "111",
            "storage": _rules_page([_R_MODE_P1], [_C_FAIL_P1],
                                   note="本測項是一個測試 device 是否正常運作"
                                        "的基本功能測試。")},
    # 階段頁：掛在 ssd 這一層，是 feat 的兄弟。路徑指到 p1 時它們既不在路徑上、
    # 也不在 p1 的子樹裡 —— 靠 PHASE_PAGES 認標題才收得到。
    "115": {"title": "Pre-process", "parent": "110",
            "storage": _cases_page([_C_PRE_MOUNT, _C_PRE_FW])},
    "116": {"title": "Post-process", "parent": "110",
            "storage": _cases_page([_C_POST_UNMOUNT, _C_POST_COLLECT])},
    "113": {"title": "p2", "parent": "111",
            "storage": _rules_page([_R_FAILED_ITEM], [],
                                   note="本測項逐一跑完全部測項並收集失敗清單。"
                                        "\n跑完整輪約需四十分鐘，中途斷電要重跑。")},
    "120": {"title": "sd", "parent": "100", "storage": _CONTAINER},
    "121": {"title": "feat", "parent": "120", "storage": _CONTAINER},
    "122": {"title": "p3", "parent": "121",
            "storage": _rules_page([_R_STATS], [],
                                   note="本測項只看最後的統計數字，不看個別測項。")},
    "200": {"title": "v2.0", "parent": "0", "storage": _CONTAINER},
    "210": {"title": "ssd", "parent": "200", "storage": _CONTAINER},
    "220": {"title": "sd", "parent": "200", "storage": _CONTAINER},
}


_FAKE_ROOT = "0"


def _retitled(tree):
    """假樹的標題照 TITLE_FORMAT 重新命名一遍。

    假樹裡寫的是「每一層自己的名字」（v1.0、ssd…），也就是 TITLE_FORMAT 預設
    的那一種。換成帶上下文的格式時，真的 Confluence 上那些頁面是會改名的，假樹
    不跟著改的話 --demo 會在第一層就走不到 —— 而那看起來像設定寫錯，不像
    「假樹沒跟上」。
    """
    out = {}
    for page_id, row in tree.items():
        names = []
        node = page_id
        while node != _FAKE_ROOT and node in tree:
            names.insert(0, tree[node]["title"])
            node = tree[node]["parent"]
        new = dict(row)
        if names:
            new["title"] = page_title_of(names, len(names))
        out[page_id] = new
    return out


class FakePages(object):
    """--demo 用的：介面和 ConfluencePages 一樣，但不連線。

    介面一樣才有意義 —— 收集那一段程式是同一份，所以 --demo 驗到的行為就是
    真的跑起來的行為，差別只在資料從哪裡來。
    """

    def __init__(self, tree=None):
        self._tree = tree if tree is not None else FAKE_TREE
        if TITLE_FORMAT != "{name}":
            self._tree = _retitled(self._tree)

    def _page(self, page_id):
        row = self._tree[page_id]
        return {"id": page_id, "title": row["title"],
                "body": {"storage": {"value": row["storage"]}}}

    def root(self):
        return self._page(_FAKE_ROOT)

    def top(self, title):
        return _match_title(self.children(_FAKE_ROOT), title)

    def children(self, page_id):
        return [self._page(one) for one, row in sorted(self._tree.items())
                if row["parent"] == page_id]

    def subtree(self, page_id):
        out = []

        def walk(parent, depth):
            if depth > subtree_levels():
                return
            for child in self.children(parent):
                out.append({"depth": depth, "parent_id": parent,
                            "page": child})
                walk(child["id"], depth + 1)

        walk(page_id, 1)
        return out

    def page(self, page_id):
        return self._page(page_id)


# ---------------------------------------------------------------------------
# 七、入口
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
    elif args.demo:
        logger.info("來源     : 內建單頁範例（沒有連線）")
        storage, where = SAMPLE_STORAGE, "demo"
        page = {"id": "demo", "title": "內建範例"}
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

    if args.demo:
        logger.info("來源     : 內建假樹（沒有連線）")
        pages = FakePages()
    else:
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
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), configured)


def main():
    # Windows 的主控台預設不是 UTF-8，中文會變亂碼或直接丟 UnicodeEncodeError。
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass            # Python 3.6 以下沒有 reconfigure，就維持原狀

    parser = argparse.ArgumentParser(
        description="把 Confluence 規則頁的表格收集成一份 JSON",
        epilog='例：%(prog)s "v1.0, ssd, feat, p1" -o rules.json')
    parser.add_argument("paths", nargs="*", metavar="路徑",
                        help='頁面階層的路徑，逗號分隔，例如 "v1.0, ssd, feat"')
    parser.add_argument("--all", action="store_true",
                        help="不挑路徑，從 ROOT_PAGE 一路往下收完")
    parser.add_argument("--demo", action="store_true",
                        help="用內建資料，不連線、不需要 requests")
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
        # 先把目錄補出來 —— OUTPUT_JSON 寫成 "out/rules.json" 時，少了這一步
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


if __name__ == "__main__":
    sys.exit(main())
