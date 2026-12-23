#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""get_variadic_tables —— 把 Confluence 上那一頁的兩張表收成一份 JSON。

頁面長這樣：一個項目符號寫著表名，**下一個東西**就是那張表。

    - Normal_Table
    | # | Pattern | Variadic Table Name |
    | 1 | FOO     | alpha | beta       |      ← 格子裡用 | 分隔，順序有意義

    - Highlight_Table
    | # | Pattern | Variadic Table Name | Rule                          |
    | 1 | HI      | table1 | table2     | table1|Result|unsupport|red   |
    |   |         |                     | table1|Result|cmderror|orange |
    |   |         |                     | table2|device info check|fail |

產物餵給另一條流程的 `parsing_VariadicTable_Highlight.py`（`scripts/log_info/
log_script/`，在 add-log-info-tab 那個 branch 上）。那支腳本有兩個各自獨立的
輸入，所以這一頁的兩欄剛好各對一個：

    Variadic Table Name  →  --title   要處理哪幾張表
    Rule                 →  --rules   哪一列要上色

`Highlight_Table` 裡**沒有規則**的表名收在 `plain_table_name` 而不是 `runs`：
一樣交給這一支，規則給空陣列（照常輸出、不上色）——「四張表都要圖，其中兩張要
標顏色」不必拆成兩列，圖也全部落在同一個資料夾。

和 add_analysis_note.py 共用 `script_utils/confluence_table_utils`：那邊負責把
storage 拆成「表格 × 列 × 格 × 段」，這裡只放這一頁自己的規矩。

## 這一頁的規矩

* **`Variadic Table Name`：`|` 分開項目，換行只是排版。** 一格是「一串有序
  清單」，不是「好幾組」。作法是每一行各自切、再接成一串，而不是先接成一行再
  切 —— 後者會把行尾那個分隔符號吃掉。`,` 和 `，` 當相容寫法照樣吃。
  擋不住的一件事：有人為了好看把一個名字從中間斷成兩半（`MY_LONG` 換行
  `_NAME`），那會變成兩項，而且**沒有辦法偵測**。換行只能斷在分隔符號旁邊。
* **表名可以是萬用字元樣式。** 消費端拿每一項去 `fnmatch` 比對（`*` 任意長度、
  `?` 一個字、`[abc]` 其中一個，大小寫不計），所以 `*Summary` 對得上
  `Retry Summary`。這一層完全不解讀格子裡的字，樣式原樣進 JSON ——
  但有兩件事因此對不起來的時候要知道去哪裡找：一個樣式裡**不能**用 `|` 寫成
  好幾個（那是分項目用的，消費端也在「拿掉標題樣式的 | 分隔」那個 commit 之後
  不收了），而 `Rule` 第一欄的表名是**字面**比對不是樣式，兩邊要打得一模一樣。
* **`Rule`：一行一條規則，`|` 分開一條規則裡的四個欄位。**

      <表名> | <欄位標題> | <關鍵字> | <底色>
      <表名> | <欄位標題> | <關鍵字>            ← 底色不寫＝用消費端的預設

  同一個 `|` 在兩欄是兩個意思，兩欄的換行也是兩個意思 —— 為什麼這樣分配，見
  設定區 RULE_SEPARATOR 上面那一段。
  規則和表名**沒有數量關係**：規則是靠第一欄的名字指過去的，一張表要幾條規則
  就寫幾條。指到不存在的名字會報錯。
  **一條規則都沒有的表名不是錯**：那幾張照樣出圖、只是不上色，收在同一列的
  `plain_table_name` 裡。四張表只有兩張要上色是常態，不必為了另外兩張拆成
  兩列 —— 見 read_runs。
  規則**按表分組**成 runs，一個 run 就是消費端跑一次 —— 為什麼不是一次跑完：
  消費端的 `--rules` 是全域的，每條規則自己去各表的表頭找欄位，所以「兩張表都
  有 Result 欄、但要塗不同顏色」一次跑不出來。分組跑就表達得出來。
* **`#` 就是 No**，不可以重複。
* **`Pattern` 只會有一行**，多於一行報錯。它是一個字串名，不驗語法。
* **空格子跳過**，不算錯。
* **重複的以第一個為主**（大小寫視為同一個）。表名看值本身；規則看「表名＋
  關鍵字」這一對 —— 同一張表標兩個不同的關鍵字是正常的，同一張表同一個關鍵字
  寫兩次才是重複。
* 兩個區段就是 `Normal_Table` 和 `Highlight_Table`。標題出現兩次、版面順序不是
  「標題→表→標題→表」、出現合併儲存格 —— 這三件事都**不預期**，直接報錯。

## 怎麼指定頁面

`PAGE_ID` 寫在下面的設定區，直接改那一行。要臨時換一頁用 `--page`，要拿存下來
的 storage 離線跑用 `--file`。

## 憑證

和 add_analysis_note.py 同一套：**設定檔優先、設定區墊底**，設定檔是這個檔案
旁邊的 `get_variadic_tables.conf`（自己一份，不和 add_analysis_note 共用）。
權杖填在設定檔裡，設定區那一行留著範本值就好 —— 這個檔案會進版控。
"""

import argparse
import io
import json
import os
import stat
import sys


# ===========================================================================
# 設定區
# ===========================================================================

# script_utils 在哪。留空＝這個檔案的上一層底下的 scripts/。
UTILS_PATH = ""

# 外部設定檔。留空＝這個檔案旁邊的 get_variadic_tables.conf（沒有就不讀，不是
# 錯誤）。優先序：設定檔 → 這個設定區。
CONFIG_PATH = ""

# --- 要讀哪一頁 ----------------------------------------------------------

# 頁面 id。就是網址裡 pageId= 後面那一串，或是「頁面資訊」裡看到的那個數字。
PAGE_ID = "PUT_YOUR_PAGE_ID_HERE"

# --- Confluence ----------------------------------------------------------

# 站台網址，**要帶 context path**。API 的根是這個值後面接 /rest/api，所以
# 少一截或多一截都會變成 404，而 404 的訊息看起來像「找不到頁面」。
#
#   瀏覽器上看到 https://wiki.example.com/confluence/display/ENG/Foo
#   這裡就要填     https://wiki.example.com/confluence
#
# 判斷方法：隨便開一頁，取 /display 或 /pages 前面那一段。
CONFLUENCE_URL = "https://wiki.example.com"

# Confluence 的 personal access token。**填在設定檔裡，不要填在這裡** ——
# 這個檔案會進版控。這支只讀頁面，所以唯讀權限的服務帳號權杖就夠了。
CONFLUENCE_TOKEN = "PUT_YOUR_CONFLUENCE_PAT_HERE"

# 自簽憑證的站台設成 False。
VERIFY_SSL = True

# 一次請求等多久（秒）。
TIMEOUT_SECONDS = 30

# --- 頁面上的字 ----------------------------------------------------------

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


# ===========================================================================
# 外部設定檔
# ===========================================================================

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_HERE)

_CONFIG_NAME = "get_variadic_tables.conf"

# 設定檔裡的值一律是字串，但有幾個設定不是字串 —— 不轉型別的話
# `VERIFY_SSL = False` 會變成字串 'False'，而那是 True。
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


# 設定檔管得到哪些名字。值是轉型別的函式，None＝照字串收。
#
# 沒列在這裡的名字（UTILS_PATH、兩個標題、欄位名、分隔符號…）**只能改這個檔案
# 的設定區** —— 它們不是「每台機器不一樣」的東西，是「這一頁長什麼樣」的東西。
_CONFIG_KEYS = {
    "PAGE_ID": None,
    "CONFLUENCE_URL": None,
    "CONFLUENCE_TOKEN": None,
    "VERIFY_SSL": _as_bool,
    "TIMEOUT_SECONDS": _as_int,
    "OUTPUT_JSON": None,
    # 佈署上去的佈局和版控裡的不一樣時用得到（host 模式那一支就是這樣叫的）。
    "UTILS_PATH": None,
}

# 這幾個名字是 attach_variadic_tables.py 的。**兩支可以共用同一份設定檔**
# （它會用 --config 把自己那一份傳下來），所以看到它們要安靜地跳過 —— 那不是
# 打錯，不該喊；但也不能收下，`JIRA_TOKEN` 對這一支沒有意義。
#
# 刻意列名字而不是「不認得的一律安靜跳過」：打錯的設定名如果被當成沒填，症狀是
# 「我明明設了」，而那是這張清單真正要擋的事。
_FOREIGN_KEYS = (
    "JIRA_URL", "JIRA_TOKEN", "SCRIPT_DIR", "HOST_LOG_DIR", "HOST_VERBOSE",
    "HOST_FILE_VERBOSE", "HOST_EMIT_ON_FAIL", "SKIP_EXISTING", "RUN_PNG_ONLY",
    "TOOLS_PATH",
)

# 還是範本值就擋下來。不擋的話會變成一個看起來像「找不到頁面」的 404。
_PLACEHOLDERS = {
    "PAGE_ID": "PUT_YOUR_PAGE_ID_HERE",
    "CONFLUENCE_URL": "https://wiki.example.com",
    "CONFLUENCE_TOKEN": "PUT_YOUR_CONFLUENCE_PAT_HERE",
}


def _config_from_argv():
    """`--config` 指到哪一份。沒給回空字串。

    自己掃 argv 而不是等 argparse —— 這個旗標決定的正是「讀哪一份設定檔」，而
    設定檔要在 argparse 跑之前就讀完（`--help` 要印出設定檔的位置，而且設定區
    的值是其他預設值的來源）。先有蛋才有雞的那個蛋。

    掃錯不要緊：argparse 之後還會再認一次這個旗標，打錯的寫法在那裡會被擋下來。
    """
    argv = sys.argv[1:]
    for index, one in enumerate(argv):
        if one == "--config" and index + 1 < len(argv):
            return argv[index + 1]
        if one.startswith("--config="):
            return one.split("=", 1)[1]
    return ""


def _config_file():
    return _config_from_argv() or CONFIG_PATH or os.path.join(_HERE,
                                                              _CONFIG_NAME)


def _complain(message):
    """設定檔的毛病走 stderr。

    這支在讀設定的時候還沒有 logger（logger 在 script_utils 底下，而
    UTILS_PATH 本身是設定區的東西），所以這幾行只能自己印。
    """
    sys.stderr.write("[設定檔] %s\n" % message)


def _read_config():
    """讀設定檔，回 {名字: 值}。檔案不在就回空的（不是錯誤）。

    一行一個 `名字 = 值`，`#` 開頭是註解。值前後的空白去掉；要保留空白就用
    引號包起來（`TITLE_JOIN = " / "`）。
    """
    path = _config_file()
    if not os.path.exists(path):
        return {}

    try:
        info = os.stat(path)
    except OSError as exc:
        _complain("看不到 %s：%s" % (path, exc))
        return {}

    # 裡面有權杖。別人讀得到就喊一聲 —— 不擋，擋了會讓人在不懂為什麼的情況下
    # 卡住，但這件事必須講。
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
            # 只有這一個名字退回設定區的值，其他照收 —— 一個打錯不該讓整份
            # 設定檔作廢。
            _complain("%s 第 %d 行的 %s 轉不過去（%s），改用設定區的值"
                      % (path, number, name, exc))
    return out


def _apply_config():
    globals().update(_read_config())


def _still_placeholder():
    """回還沒填的設定名清單。"""
    return [name for name, example in _PLACEHOLDERS.items()
            if globals().get(name) == example]


# ===========================================================================
# 掛上 script_utils
# ===========================================================================

_apply_config()

sys.path.insert(0, UTILS_PATH or os.path.join(_REPO_ROOT, "scripts"))

from script_utils import logger                     # noqa: E402
from script_utils import confluence_table_utils      # noqa: E402


# ===========================================================================
# 一、一格的字 → 一串有序清單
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


def main():
    parser = argparse.ArgumentParser(
        description="把 Confluence 那一頁的 Normal_Table 與 Highlight_Table "
                    "收成一份 JSON",
        epilog="例：get_variadic_tables.py -o variadic_tables.json")
    parser.add_argument("--config", metavar="檔案",
                        help="改讀別的設定檔（預設是這個腳本旁邊的 %s）。"
                             "host 模式那一支就是用它把自己那一份傳下來的，"
                             "整個佈署因此只要一份設定檔" % _CONFIG_NAME)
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
        missing = [name for name in _still_placeholder()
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


if __name__ == "__main__":
    sys.exit(main())
