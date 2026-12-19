#!/usr/bin/env python3
"""把 tools 底下那四支打包成**一個** .py —— 給「只能上傳一個檔案」的系統用。

    python tools/build_bundle.py

產出 tools/add_analysis_note.py：一個檔案，把 log 丟給它就吐出要貼的那段文字。

    python add_analysis_note.py mylog.log

**它要和 script_utils 一起才跑得動。** 共用模組層不打包進去 —— 那一層是給所有
功能用的，在機器上裝一份就好，不該每個功能各帶一份複本：

    add_analysis_note.py          ← 上傳這一個
    script_utils/        ← 放在它旁邊（或填 add_analysis_note.py 最上面的 UTILS_PATH）

還要 `pip install requests`。沒裝不會在匯入階段爆，會跑到第 2 步問 AI 時才說。

**它是產生物，不要手改。** 要改行為就改 tools/ 底下那四支來源，再跑一次這一
支。產出的檔頭也寫著同一句話。

怎麼打包的
----------
不是把四支的程式碼接成一大塊 —— 那會撞名：`main` 以前四支都有（現在各叫各的），`_fill`、
`_HERE`、`_REPO_ROOT`、`_fill` 也各有兩三支。做法是把每一
支的原始碼**原封不動**存成一個字串，執行時各自 exec 進自己的模組命名空間，再
註冊到 sys.modules：

    sys.modules["make_report"]           ← run_all 要的是這個名字
    sys.modules["make_note"]

所以每一支在單一檔裡看到的命名空間，和它單獨被 import 時**一模一樣**：來源不
必改一個字，撞名也不可能發生。`from script_utils import …` 不被攔，直接走到機
器上裝好的那一份。

三步的流程本身**不重寫**。單一檔把 run_all.py 也包進去，只把它那一行
`subprocess.call([python, 腳本, …])` 換成「找出對應的模組、改好 sys.argv、
呼叫它的 main()」。所以流程、訊息、回傳值、刪舊檔那些規矩都是 run_all.py 那
一份，不會有第二份慢慢飄掉。

script_utils 要不要一起包得進來？SOURCES 每一筆的第三個欄位就是「在不在
script_utils 底下」，填 True 就會連那一層一起內嵌（產出檔會自己造一個假的
script_utils 套件頂上去）。現在刻意不這麼做：共用層裝在機器上，一份。

回傳值
------
    0   產出寫好了
    1   來源有問題（少檔案、含 ''' 不能內嵌、compile 不過）
"""

import io
import os
import sys


# ===========================================================================
# 設定區
# ===========================================================================

# 產出的檔名，寫在 tools/ 底下。
OUT_NAME = "add_analysis_note.py"

# 要內嵌的來源，**順序就是相依順序**（被依賴的排前面）。
#   (模組名, 路徑（相對於專案根）, 在不在 script_utils 這個套件底下)
SOURCES = (
    ("get_rules", "tools/get_rules.py", False),
    ("make_report", "tools/make_report.py", False),
    ("make_note", "tools/make_note.py", False),
    ("run_all", "tools/run_all.py", False),
    ("host_entry", "tools/host_entry.py", False),
)

# 進來就先 exec 的那幾支。現在是空的：四支都有副作用（make_report 一被 import
# 就去載 02_rules.json），所以全部延後，誰要用了才 exec。
EAGER = ()

# 真的要用到才 exec 的那幾支。make_report 一被 import 就會去載 02_rules.json
# （它自己那段 `if __name__ != "__main__"`），所以它一定要等第一步收完規則。
LAZY = ("get_rules", "make_report", "make_note",
        "run_all")

# 腳本檔名 → 模組名。run_all 把腳本路徑交給 subprocess，內嵌版靠這張表換回模組。
BY_SCRIPT = {
    "get_rules.py": "get_rules",
    "make_report.py": "make_report",
    "make_note.py": "make_note",
}

# 模組名 → 它的命令列進入點。
#
# 以前四支都叫 main()，所以這張表不存在。改成各叫各的名字，是為了讓五支的原始碼
# 可以直接接成一個檔案而不撞名（合併之後這張表就不需要了，見 README）。
ENTRY = {
    "get_rules": "main_rules",
    "make_report": "main_report",
    "make_note": "main_note",
    "run_all": "main_all",
}

# 產出檔最上面那個設定區：變數名 → 它住在哪一支的設定區。
# 使用者只改產出檔最上面那一段，這張表負責把值搬到真正在用它的那一支。
#
# 第四個欄位 True＝把來源裡那一行**現在的值**原樣抄到產出檔最上面，而不是留
# 空字串。給那種「本來就有一個有意義的預設、而且使用者常常要改」的設定用：
# 留空字串的話，使用者在最上面看到的是 `PATH_LEVEL_1 = ""`，得翻到五千行下面
# 才知道預設是什麼。值是打包時從來源讀的，所以不會有第二份會過期的複本。
SETTINGS = (
    ("PATH_LEVEL_1", "run_all",
     "頁面階層第一層的頁面名稱（固定不變的那一層，產品）", True),
    ("PATH_LEVEL_2_WHEN_MISSING", "run_all",
     "log 裡沒有 APP Release Version 時，第二層用這個字串", True),
    ("TITLE_FORMAT", "get_rules",
     "路徑的某一層在頁面上叫什麼標題。path＝整條串起來（一定唯一）、"
     "name＝只有這一層自己的名字", True),
    ("TITLE_PREFIX_LEVELS", "get_rules",
     "path 的例外：{層號: (前綴要帶的層號, ...)}。列到的那幾層唯一性就變成靠"
     "假設的，見那一支的設定區", True),
    ("TITLE_JOIN", "get_rules",
     "前綴和這一層的名字之間用什麼串", True),
    ("REQUIRED_DEPTH", "get_rules",
     "前幾層一定要有。走不到的那一層以下不收，前面幾層照收。要讓第二層也能"
     "往下退就填 0（填 None 等於不覆寫，見上面）", True),
    ("CONFLUENCE_URL", "get_rules",
     "Confluence 站台根網址，例如 https://wiki.example.com"),
    ("CONFLUENCE_TOKEN", "get_rules",
     "Confluence 的 personal access token（和 Jira 的 PAT 不能互用）"),
    ("ROOT_PAGE", "get_rules",
     "版本頁（v1.0、v2.0…）的共同父頁面，數字 id 或網址。--all 要從這裡起步"),
    ("SPACE_KEY", "get_rules",
     "空間代號。只在沒填 ROOT_PAGE、改用「空間＋標題」找第一層時用到"),
    ("NOTE_LINK_FORMAT", "get_rules",
     "測項說明裡的超連結寫成什麼樣子。預設是 Jira 的 [顯示文字|網址]；"
     "填 \"\" 就只留顯示文字，網址丟掉", True),
    ("MAIN_SECTIONS", "make_report",
     "判 main 時 prompt 裡放 log 的哪幾段。預設只有 main；額外資訊的規則指到"
     "前面那段欄位時改成 (\"front_info\", \"main\")", True),
    ("HOST_OUT_DIR", "host_entry",
     "那個系統上，四個產物寫到哪。空字串＝每次跑開一個臨時資料夾（腳本自己"
     "旁邊可能唯讀，而且同時跑兩個單號會互相蓋掉）", True),
    ("HOST_VERBOSE", "host_entry",
     "那個系統上要不要打開 DEBUG（等於命令列的 -v）", True),
    ("HOST_EMIT_ON_FAIL", "host_entry",
     "失敗的時候要不要 emit 一段錯誤文字（內容帶那幾行 ERROR）。"
     "False＝不 emit，只回非 0", True),
    ("HOST_LOG_DIR", "host_entry",
     "run.log、runs.jsonl 與四個產物放哪。底下再分 <日期>/<時間>-<單號> 兩層。"
     "留空＝跟著 HOST_OUT_DIR；兩個都空就用臨時資料夾（會被系統清掉，"
     "建議填一個固定路徑）"),
    ("HOST_FILE_VERBOSE", "host_entry",
     "run.log 要不要連 DEBUG 一起寫。True＝prompt 全文、AI 的原始回覆都留下來；"
     "送給那個系統的那一路不受影響（由 HOST_VERBOSE 決定）", True),
    ("AI_CONNECTION", "make_report",
     "AI 連線字串，格式 provider:endpoint:shareCode"),
    ("AI_API_KEY", "make_report", "AI 的 API key"),
    ("AI_FAIL_REPORT", "make_report",
     "AI 那一通打不通（逾時、連不上）時要不要照樣產出報告。True＝照樣產出，"
     "判定那一筆寫「AI 分析失敗」、回傳 0；False＝回傳 1，什麼都不產出", True),
)

# 三個引號的 r 字串當容器：內嵌的程式碼在產出檔裡**看得見原文**，不是 base64。
# 來源裡出現這三個字就包不起來，所以打包時會擋下來。
QUOTE = "'" * 3

# ===========================================================================


_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)


HEADER = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一個 log 進去，一段可以貼的文字出來。

    python @@OUT@@ mylog.log
    python @@OUT@@ mylog.log --out-dir ./out
    python @@OUT@@ mylog.log --skip-collect  # 用現成的 02_rules.json
    python @@OUT@@ mylog.log --phase pre     # 指定判哪一段

依序做四件事，和分開跑那三支腳本完全一樣（第一步在這個行程裡做）：

    1. 解析 log，順手組出去 Confluence 的那四層路徑  →  01_log.json
    2. 照那條路徑走頁面階層收規則                    →  02_rules.json
    3. 組 prompt、問 AI、四道守門、組報告            →  03_report.json
    4. 把報告排成要貼的那一段文字                    →  04_note.txt

那四層是：固定的 PATH_LEVEL_1（產品）、log 裡的 APP Release Version（沒有就用
PATH_LEVEL_2_WHEN_MISSING）、Category、Pattern Name。兩個都在下面的設定區。

那個系統（fa_helper 匯入得到的環境）上不吃命令列，`python @@OUT@@` 就跑：log
路徑向 fa.log_file() 要、訊息走 fa.log()、結果走 fa.emit()。轉接在內嵌的
host_entry 裡，對接的那五個函式與幾個開關都在它的「對接區」。

跑得動要兩件事：

    1. script_utils 這個資料夾放在這個檔案旁邊（或填下面的 UTILS_PATH）。
       共用模組層不在這個檔案裡 —— 那一層是給所有功能用的，裝一份就好。
    2. pip install requests。沒裝不會在匯入階段爆，會跑到第 2 步才說。

===========================================================================
 這個檔案是**產生物，不要手改**。
 它由 tools/build_bundle.py 把下面這幾支的原始碼原封不動包起來：

@@LISTING@@

 改行為請改那幾支，再跑一次 `python tools/build_bundle.py`。
 手改這個檔案的話，下一次打包就把你的修改蓋掉。
===========================================================================
"""

import os
import sys
import types


# ===========================================================================
# 設定區：要填的就這幾個。空字串＝不覆寫，用內嵌那一份的預設值。
#
# 每一個都會被搬到真正在用它的那一支的設定區（見 _SETTING_HOME）。名字打錯
# 不會悄悄沒效果 —— 搬不過去會印一行警告。
#
# 其餘幾十個設定（句子樣板、版面、要不要印哪一行）都在內嵌的原始碼裡，各支的
# 設定區照原樣存在。要改那些就改來源再重新打包。
# ===========================================================================

# script_utils 這個資料夾的**上一層**。留空＝它就在這個檔案旁邊。
# 這一個和下面那些不一樣：它不會被搬到某一支去，是這個檔案自己拿去掛 sys.path。
UTILS_PATH = ""

# 外部設定檔。留空＝這個檔案旁邊的 add_analysis_note.conf（沒有就不讀，不是錯誤）。
#
# **憑證建議放這裡，不要填在下面。** 這個 .py 多半是大家都讀得到的（而且還躺在
# 那個系統的資料庫和備份裡），設定檔則可以 chmod 600 只給跑它的那個帳號：
#
#     CONFLUENCE_URL   = https://wiki.example.com
#     CONFLUENCE_TOKEN = 你的 PAT
#     AI_SHARE_CODE    = 你的 shareCode
#     AI_API_KEY       = 你的 key
#
# 優先序：設定檔 → 下面的設定區 → 內嵌來源的預設值。所以下面照樣可以填，
# 設定檔不在的時候就是它說了算。
CONFIG_PATH = ""

@@SETTINGS@@
# ===========================================================================
'''


MIDDLE = '''

# 變數名 → 它住在哪一支的設定區。
_SETTING_HOME = {
@@HOMES@@}

# 進來就 exec 的那幾支。
_EAGER = (@@EAGER@@)

# 在 script_utils 這個（假的）套件底下的那幾支。
_IN_PACKAGE = (@@IN_PACKAGE@@)

# 腳本檔名 → 模組名。run_all 交給 subprocess 的是腳本路徑，這張表換回模組。
_BY_SCRIPT = {
@@BY_SCRIPT@@}

# 模組名 → 它的命令列進入點（四支各叫各的，才接得成一個檔案）。
_ENTRY = {
@@ENTRY@@}

_PACKAGE = "script_utils"

_loaded = {}


def _mount_utils():
    """讓 `from script_utils import …` 找得到裝在這台機器上的那一份。

    不靠 sys.path[0]：當腳本跑的時候 Python 會把這個檔案的目錄放進去，所以
    「script_utils 放旁邊」湊巧會動 —— 但這個檔案被別的程式 import 進去的時候
    沒有那一條，那時就是 ModuleNotFoundError。所以自己算、自己掛。
    """
    where = UTILS_PATH or os.path.dirname(os.path.abspath(__file__))
    if where not in sys.path:
        sys.path.insert(0, where)


def _check_utils():
    """找不到 script_utils 就說清楚它該在哪，而不是丟一串 traceback 出去。"""
    _mount_utils()
    try:
        import script_utils          # noqa: F401
    except ImportError:
        where = UTILS_PATH or os.path.dirname(os.path.abspath(__file__))
        print("找不到 script_utils —— 它要在這個資料夾底下：", file=sys.stderr)
        print("  %s" % where, file=sys.stderr)
        print("把 script_utils 整個資料夾放到那裡，或填這個檔案最上面的"
              " UTILS_PATH。", file=sys.stderr)
        return False
    return True


def _package():
    """假的 script_utils 套件。

    `from script_utils import ai_utils` 會先看 sys.modules 有沒有
    "script_utils.ai_utils"，再看套件上有沒有同名的屬性 —— 兩個都由這裡掛上，
    所以內嵌的程式碼一個字都不用改。__path__ 給空的：這個套件沒有檔案系統上的
    位置，而留著這個屬性才算一個套件。
    """
    pkg = sys.modules.get(_PACKAGE)
    if pkg is None:
        pkg = types.ModuleType(_PACKAGE)
        pkg.__path__ = []
        pkg.__doc__ = "內嵌於 %s 的 script_utils" % os.path.basename(
            os.path.abspath(__file__))
        # 還沒 exec 的那幾支，靠這個在被 import 的那一刻才載進來（PEP 562）。
        # 有了它，誰先誰後都無所謂 —— _EAGER 只是讓順序明確、問題早點浮出來，
        # 正確性不靠它。
        pkg.__getattr__ = _package_attr
        sys.modules[_PACKAGE] = pkg
    return pkg


def _package_attr(name):
    """script_utils.<名字> 被要到、而那一支還沒載的時候走這裡。"""
    if name in _IN_PACKAGE:
        return _module(name)
    raise AttributeError("內嵌的 script_utils 裡沒有 %s" % name)


# 外部設定檔沒填 CONFIG_PATH 時的檔名，找這個檔案旁邊。
_CONFIG_NAME = "add_analysis_note.conf"

# AI_CONNECTION 是 provider:端點:shareCode，三段裡只有第三段是憑證。設定檔可以
# 只給這一段，省得把端點也抄一份過去（抄兩份遲早有一份是舊的）。
_SHARE_CODE_KEY = "AI_SHARE_CODE"

# 值兩端成對的引號要去掉。寫成常數而不是字面值：這整段程式碼住在一個三引號
# 字串裡，引號在那裡面要跳脫，而跳脫過的引號看起來就不像引號了。
_QUOTES = ("'", '"')

_config = None          # None＝還沒讀；dict＝讀過了（檔案不在就是空的）


def _config_file():
    if CONFIG_PATH:
        return CONFIG_PATH
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        _CONFIG_NAME)


def _read_config():
    """讀外部設定檔，回 {名字: 值}。檔案不在就回空的 —— 那不是錯誤。

    格式刻意是最笨的那一種：一行一個 `名字 = 值`，`#` 開頭是註解，值取到行尾。

    不用 configparser：它預設會把值裡的 `%` 當成插值語法，而 API key 裡出現 `%`
    一點都不稀奇 —— 那會變成一個看不懂的 InterpolationSyntaxError。也不用 JSON：
    這個檔是手打的，JSON 的引號和逗號只會讓人打錯。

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
        mode = os.stat(path).st_mode
        if mode & 0o077:
            print("⚠️ %s 同群組／其他人也讀得到（chmod 600 它）" % path,
                  file=sys.stderr)
    except OSError:
        pass

    try:
        with open(path, "r", encoding="utf-8") as handle:
            lines = handle.readlines()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        # 檔案在、卻讀不到：**不靜靜退回**去用下面的預設值。那會拿著
        # PUT_YOUR_... 去打 API，症狀是一個看不懂的 401。
        print("⚠️ 設定檔讀不到：%s（%s）—— 這一次用 %s 裡的值"
              % (path, getattr(exc, "strerror", exc),
                 os.path.basename(os.path.abspath(__file__))),
              file=sys.stderr)
        return _config

    known = set(_SETTING_HOME) | {_SHARE_CODE_KEY}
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
        # 有人會照自己的習慣加引號，去掉成對的那一種就好。
        if len(value) > 1 and value[0] == value[-1] and value[0] in _QUOTES:
            value = value[1:-1]
        if key not in known:
            print("⚠️ %s 第 %d 行的 %s 不是認得的設定名，略過"
                  % (path, number, key), file=sys.stderr)
            continue
        if value == "":
            # 空值＝沒設定，和 script_utils.system_utils.get_env_var 同一條規矩。
            continue
        _config[key] = value

    return _config


def _with_share_code(connection, share_code):
    """把連線字串的第三段換成 share_code，前兩段原封不動。

    自己不切 —— 用 ai_utils 那一支。同一串字在兩個地方各拆一次，規則遲早分岔，
    而分岔的症狀是「分析成功、模型查不到」（那支的 docstring 就寫著這件事）。
    """
    from script_utils import ai_utils
    provider, url, _ = ai_utils.split_connection(connection)
    head = "%s:%s" % (provider, url) if provider else url
    return "%s:%s" % (head, share_code)


def _apply_settings(name, mod):
    """把設定搬進這一支。優先序：設定檔 → 這個檔案的設定區 → 來源的預設值。

    兩層都是「空字串＝不覆寫」，所以設定檔沒給的那幾個就自然落回下面填的值。
    """
    config = _read_config()

    for key, home in sorted(_SETTING_HOME.items()):
        if home != name:
            continue
        value = config.get(key) or globals().get(key, "")
        if value == "" or value is None:
            continue
        if not hasattr(mod, key):
            print("⚠️ 設定 %s 搬不過去：%s 裡沒有這個名字（來源改過了？）"
                  % (key, name), file=sys.stderr)
            continue
        setattr(mod, key, value)

    # shareCode 單獨給的時候，接在剛剛定案的 AI_CONNECTION 上 —— 要在上面那一圈
    # 之後，不然設定檔裡的 AI_CONNECTION 會把它蓋掉。
    share_code = config.get(_SHARE_CODE_KEY)
    if share_code and hasattr(mod, "AI_CONNECTION"):
        mod.AI_CONNECTION = _with_share_code(mod.AI_CONNECTION, share_code)


def _module(name):
    """把某一支 exec 進它自己的命名空間，回那個模組。只會 exec 一次。

    註冊 sys.modules 在 exec **之前**：內嵌的程式碼在 import 的途中又被 import
    回來時（相依成環、或 import 自己）才不會 exec 第二次。
    """
    if name in _loaded:
        return _loaded[name]

    # 內嵌的程式碼第一行 import 就可能是 `from script_utils import …`，所以
    # 路徑要先掛好。那一層有一起內嵌進來的話（_IN_PACKAGE 非空），還要先把那個
    # 假套件放進 sys.modules —— 它會蓋掉機器上真的那一份，是刻意的。
    _mount_utils()
    if _IN_PACKAGE:
        _package()

    source = _SOURCES[name]
    where = os.path.abspath(__file__)

    mod = types.ModuleType(name)
    # __file__ 指到這個單一檔。內嵌的那幾支拿它算 _HERE，所以 02_rules.json、
    # 03_report.json、test.log 這些預設路徑就落在這個檔案旁邊 —— 正是要的。
    mod.__file__ = where
    mod.__doc__ = None

    sys.modules[name] = mod
    if name in _IN_PACKAGE:
        sys.modules["%s.%s" % (_PACKAGE, name)] = mod
        setattr(_package(), name, mod)
    _loaded[name] = mod

    # compile 的檔名會出現在 traceback 裡 —— 寫清楚是哪一支的第幾行，不然
    # 所有的錯都指到這個單一檔的同一行。
    code = compile(source, "<%s 內嵌於 %s>" % (name, os.path.basename(where)),
                   "exec")
    exec(code, mod.__dict__)

    _apply_settings(name, mod)
    return mod


def _run_main(entry, argv, label):
    """改好 sys.argv 再呼叫那一支的進入點，回它的回傳值。

    那幾支都是 argparse + `return 整數` 的寫法，所以這樣叫和跑子行程等價。
    SystemExit 要自己接：它們有些致命錯誤是 `raise SystemExit("訊息")`，在子
    行程裡那會印訊息、回 1，這裡要把同樣的事做出來。
    """
    old_argv = sys.argv
    sys.argv = [label] + list(argv)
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


class _InProcess(object):
    """頂掉 run_all 的 subprocess。

    run_all 送進來的是 [python, <腳本路徑>, …]。這裡把腳本換成內嵌的模組、
    直接呼叫它的 main()，所以流程那一份程式碼完全不用動 —— 單一檔和分開跑
    的差別，就只有這一個類別。
    """

    def call(self, command):
        script = os.path.basename(command[1])
        name = _BY_SCRIPT.get(script)
        if name is None:
            print("內嵌版認不得這一支腳本：%s" % script, file=sys.stderr)
            return 127
        mod = _module(name)
        entry = getattr(mod, _ENTRY[name], None)
        if entry is None:
            print("內嵌的 %s 裡沒有進入點 %s（來源改過了？）"
                  % (name, _ENTRY[name]), file=sys.stderr)
            return 127
        return _run_main(entry, command[2:], script)


def main():
    if not _IN_PACKAGE and not _check_utils():
        return 1

    # 先問 host_entry：那個系統上要換掉 logger，而那四支一被 exec 就把
    # `from script_utils import logger` 綁死了，所以換要在它們之前。
    entry = _module("host_entry")
    host = entry.start()

    for name in _EAGER:
        _module(name)

    runner = _module("run_all")
    # 名字在呼叫的時候才查，所以 exec 完再換也來得及。
    runner.subprocess = _InProcess()

    # host 模式沒有命令列：log 路徑、訊息、結果都走那個系統的 API。
    if host:
        return entry.run(runner)
    return runner.main_all()


if __name__ == "__main__":
    sys.exit(main())
'''


def _render(template, values):
    """把樣板裡的 @@名字@@ 換掉。

    不用 % 或 .format()：樣板內容就是程式碼，裡面滿滿的 %s 和大括號 —— 用那兩
    種的話每一個都要跳脫，而漏跳脫的症狀是「打包時莫名的 TypeError」。
    """
    text = template
    for token, value in values.items():
        if token not in text:
            raise SystemExit("樣板裡沒有 %s —— 樣板和這裡對不上了" % token)
        text = text.replace(token, value)
    left = [one for one in text.split("@@")[1::2] if one.isupper()]
    if left:
        raise SystemExit("樣板裡還有沒換掉的佔位字串：%s"
                         % "、".join("@@%s@@" % one for one in left))
    return text


def _read(path):
    full = os.path.join(_ROOT, path)
    if not os.path.isfile(full):
        raise SystemExit("找不到來源：%s" % full)
    with io.open(full, "r", encoding="utf-8") as handle:
        return handle.read()


def _check(name, path, source):
    """內嵌得起來嗎。擋下來的兩種都會讓產出檔語法壞掉，而且錯誤訊息很難看。"""
    if QUOTE in source:
        raise SystemExit(
            "%s（%s）裡出現了 %s —— 內嵌用的就是這個引號，包不起來。\n"
            "把那幾個字改掉，或改 build_bundle.py 的 QUOTE。" % (name, path, QUOTE))
    if source.rstrip("\n").endswith("\\"):
        raise SystemExit("%s（%s）最後一行以反斜線結尾，r字串不能這樣結尾" % (name, path))
    try:
        compile(source, path, "exec")
    except SyntaxError as exc:
        raise SystemExit("%s（%s）自己就 compile 不過：%s" % (name, path, exc))


def _source_default(home, key):
    """從來源裡讀出 `key = …` 那一行的右手邊，原樣回傳。

    只認頂層、單行、第一次出現的那一個 —— 設定區就是那樣寫的。找不到就當成
    空字串並喊一聲：那表示 SETTINGS 和來源對不上了（改了名字或搬走了）。
    """
    for name, path, _pkg in SOURCES:
        if name != home:
            continue
        for line in _read(path).splitlines():
            if line.startswith("%s = " % key):
                return line.split(" = ", 1)[1].strip()
        break
    print("⚠️ %s 裡找不到頂層的 %s —— 產出檔最上面會留空字串"
          % (home, key), file=sys.stderr)
    return '""'


def _settings_block():
    lines = []
    for entry in SETTINGS:
        key, home, note = entry[:3]
        inline = len(entry) > 3 and entry[3]
        lines.append("# %s" % note)
        if inline:
            lines.append("%s = %s" % (key, _source_default(home, key)))
        else:
            lines.append('%s = ""' % key)
        lines.append("")
    return "\n".join(lines)


def _names(names):
    """幾個名字排成 tuple 的內容。空的要留空 —— `(,)` 是語法錯誤。"""
    if not names:
        return ""
    return ", ".join("%r" % name for name in names) + ","


def _listing():
    width = max(len(name) for name, _path, _pkg in SOURCES)
    return "\n".join("     %-*s  %s" % (width, name, path)
                     for name, path, _pkg in SOURCES)


def build():
    sources = []
    for name, path, in_package in SOURCES:
        source = _read(path)
        _check(name, path, source)
        sources.append((name, path, in_package, source))

    out = [_render(HEADER, {
        "@@OUT@@": OUT_NAME,
        "@@LISTING@@": _listing(),
        "@@SETTINGS@@": _settings_block(),
    })]

    out.append("\n\n# ====== 內嵌的原始碼（原封不動，一個字都沒改）======\n")
    out.append("_SOURCES = {}\n")
    for name, path, _in_package, source in sources:
        out.append("\n# --- %s（來源：%s，%d 行）---\n"
                   % (name, path, len(source.splitlines())))
        out.append("_SOURCES[%r] = r%s%s%s\n" % (name, QUOTE, source, QUOTE))

    out.append(_render(MIDDLE, {
        "@@HOMES@@": "".join('    %r: %r,\n' % (entry[0], entry[1])
                             for entry in SETTINGS),
        "@@EAGER@@": _names(EAGER),
        "@@IN_PACKAGE@@": _names([name for name, _path, in_package in SOURCES
                                  if in_package]),
        "@@BY_SCRIPT@@": "".join('    %r: %r,\n' % (script, name)
                                 for script, name in sorted(BY_SCRIPT.items())),
        "@@ENTRY@@": "".join('    %r: %r,\n' % (name, func)
                             for name, func in sorted(ENTRY.items())),
    }))

    text = "".join(out)

    try:
        compile(text, OUT_NAME, "exec")
    except SyntaxError as exc:
        raise SystemExit("打包出來的檔案 compile 不過（第 %s 行）：%s"
                         % (exc.lineno, exc.msg))

    return text, sources


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

    try:
        text, sources = build()
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        return 1

    out_path = os.path.join(_HERE, OUT_NAME)
    with io.open(out_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)

    width = max(len(name) for name, _p, _k, _s in sources)
    for name, path, _in_package, source in sources:
        print("  %-*s  %5d 行  %s" % (width, name, len(source.splitlines()), path))
    print("")
    print("寫出 : %s" % out_path)
    print("共   : %d 行、%d 字元（%d 支來源 %d 行）"
          % (len(text.splitlines()), len(text), len(sources),
             sum(len(source.splitlines()) for _n, _p, _k, source in sources)))
    print("")
    print("這一個檔案就是要上傳的東西。它旁邊要有 script_utils 這個資料夾")
    print("（或填它最上面的 UTILS_PATH）。試跑：")
    print("  python %s <log 路徑>" % OUT_NAME)
    return 0


if __name__ == "__main__":
    sys.exit(main())
