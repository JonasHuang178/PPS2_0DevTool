#!/usr/bin/env python3
"""Log Script：parsing_VariadicTable_Highlight。

和 parsing_VariadicTable 的差別只有一件事：**符合條件的那一列會上底色**。
條件寫在下面的 HIGHLIGHT_RULES。

為什麼條件寫在腳本裡而不是讓使用者在畫面上填：欄位名稱、關鍵字、顏色這
三樣對同一個團隊幾乎不會變，但要在畫面上填就得每次打三格、還要定義一套
語法。要好幾種條件的話，複製這一支、改那張表、取個看得懂的檔名 —— 清單上
一眼看得出誰是誰，而使用者只要選一支。

把 log 的 main 區段裡的 Variadic Table 抓出來，每一張畫成一張 PNG，並把
同一批行存一份同名的純文字（純文字沒有底色）。

畫出來的是**那幾行 log 的原樣**（連 `[ MSG ]` 前綴一起），像把那一段畫面
截下來 —— 不重排、不上色、不重畫表格框線。所以圖上看到的和 log 裡的一字
不差，拿去對照的時候不會有「這是工具畫的還是 log 裡本來就有的」這種疑問。

    [  MSG  ] Variadic Table (Format 1) - Retry Summary   <- 標題行
    [  MSG  ] --------------------                        <- 上框線
    [  MSG  ] | No | name | sum |                         <- 表頭
    [  MSG  ] --------------------                        <- 中框線
    [  MSG  ] |  1 | John  |  10 |                        <- 資料列
    [  MSG  ] |  2 | terry |  20 |
    [  MSG  ] --------------------                        <- 下框線

圖放在 log 旁邊的 `output/<腳本檔名>/<pattern 名稱>/`，檔名
`VariadicTable_<標題>.png`；標題裡的空白換成底線，同一個標題出現好幾次時，
第二張之後加序號。

**切到哪裡為止**：從標題那一行往下，只要還是分隔線或 `|` 開頭的列就繼續，
**最後一條分隔線**就是結尾。不數「第幾條分隔線」—— 哪天表頭變兩列、或空表
少一條線，數數量的版本就會從那裡斷掉，而斷掉的結果看起來是一張正常的小表。

要畫圖需要 Pillow（`pip install pillow`）。沒裝不會在匯入時爆掉，而是在真的
要畫的時候回一則說得清楚的錯誤。
"""

import fnmatch
import io
import os
import re
import sys

try:
    from script_utils import logger
except ImportError:
    # 自己在命令列上跑的時候，scripts/ 還不在 path 上（從工具進來的時候
    # 入口腳本已經放好了）。
    #
    # 往上找到放著 script_utils 的那一層，不是從這個檔案往上數固定層數 ——
    # 這支腳本可以放在 log_script/ 的子資料夾裡，數固定層數的話複本會少數
    # 一層，然後在 import 這一行就炸掉。
    _dir = os.path.dirname(os.path.abspath(__file__))
    while not os.path.isdir(os.path.join(_dir, "script_utils")):
        _parent = os.path.dirname(_dir)
        if _parent == _dir:
            raise           # 真的沒有，原本那個 ImportError 比較好懂
        _dir = _parent
    sys.path.insert(0, _dir)
    from script_utils import logger


# --- 要標底色的條件 --------------------------------------------------------
#
# 一條規則三格：(欄位標題, 關鍵字, 底色)。那一列在**那一欄**的內容符合
# 關鍵字時，整列塗上那個底色。
#
#     ("Result", "FAIL", "#ffd6d6")      Result 欄含有 FAIL -> 整列淡紅
#     ("Result", "PASS", "#d9f2d9")      Result 欄含有 PASS -> 整列淡綠
#
# 由上往下比，**第一條符合的就算數**，後面的不再看 —— 兩條都符合時，排在
# 前面的那一條是你寫的時候就決定的優先順序。
#
# 欄位標題找不到（那張表沒有這一欄）就當作沒有規則，照常輸出不上色。
# 規則沒指定底色時用這個。`--rules` 裡的 "color" 是選填的，省略就是這一個。
DEFAULT_COLOUR = "#ffd6d6"              # 淡紅

HIGHLIGHT_RULES = (
    ("Result", "FAIL",  "#ffd6d6"),     # 淡紅
    ("Result", "ERROR", "#ffd6d6"),
    ("Result", "WARN",  "#fff0c2"),     # 淡黃
    ("Status", "FAIL",  "#ffd6d6"),
)

# 關鍵字怎麼比。
#
#   "contains"  那一格**含有**關鍵字（預設）。`FAIL (timeout)` 也算
#   "equals"    整格一字不差
MATCH_MODE = "contains"

# 比對時分不分大小寫。預設不分 —— log 裡 `FAIL` 與 `Fail` 混用是常態。
MATCH_CASE = False


# 對話框右邊顯示的說明。寫給**使用者**看的 —— 上面那段 docstring 是寫給改
# 這支腳本的人看的。
DESCRIPTION = """把 log 裡的 Variadic Table 抓出來，每一張存成一張 PNG
和一份同名的純文字，並把符合條件的整列標上底色（純文字沒有底色）。

在 main 區段裡找這樣的區塊：

    Variadic Table (Format 1) - <標題>
    --------------------
    | No | name | sum |
    --------------------
    |  1 | John  |  10 |
    --------------------

圖是那幾行 log 的原樣（連 [ MSG ] 前綴一起），像把那一段畫面截下來。

預設的條件（由上往下比，第一條符合的就算數）：

    Result 欄含有 FAIL   -> 整列淡紅 #ffd6d6
    Result 欄含有 ERROR  -> 整列淡紅 #ffd6d6
    Result 欄含有 WARN   -> 整列淡黃 #fff0c2
    Status 欄含有 FAIL   -> 整列淡紅 #ffd6d6

大小寫不分（`fail` 也算），表裡沒有那個欄位的話那一條就跳過。

**從工具按下去就是跑這一組預設**，不用填任何東西。要換成自己的條件就在
命令列上跑這支腳本，用 --rules 給一份 JSON（檔名或直接一段都行）：

    python parsing_VariadicTable_Highlight.py --log <log 檔> --rules my.json

    [
      {"title": "Result", "keyword": "FAIL", "color": "#ffd6d6"},
      {"title": "Owner",  "keyword": "TBD"}
    ]

title 與 keyword 必填，color 省略就用腳本裡的 DEFAULT_COLOUR；陣列的順序
就是優先順序。只要給了 --rules，上面那組預設就整組不算數。

只要其中幾張表的話，--tables 給一份 [{"title": "*_result"}]；title 可以用
萬用字元（* 任意長度、? 一個字、[abc] 其中一個）。其餘行為和
parsing_VariadicTable 相同：圖是那幾行 log 的原樣。

輸出：<log 的資料夾>/output/<腳本>/<pattern 名稱>/ 底下的
VariadicTable_<標題>.png 與同名的 .txt

目前只支援 Format 1，其他 format 會列為「跳過」而不是用錯的規則硬解。
需要 Pillow（pip install pillow）。
"""


# ===========================================================================
# 要改行為，改這一段
# ===========================================================================

# 標題行。`Table` 與（舊 log 裡的）`Tabvle` 都認，大小寫不計。
TABLE_RE = re.compile(
    r"Variadic\s+Tab(?:le|vle)\s*\(\s*Format\s*(?P<format>\d+)\s*\)"
    r"\s*-\s*(?P<title>.+?)\s*$",
    re.IGNORECASE)

# 要掃 log 的哪幾段。預設只有 main —— 表格是執行當下印的。
#
# 找不到表格時，腳本會把**整份 log**掃一遍告訴你關鍵字出現在哪一段，照著
# 把那一段加進來就好（例如 ("main", "post")）。
SEARCH_SECTIONS = ("main",)

# 找不到表格時，用這個寬鬆的字去整份 log 裡找線索：有這個字卻沒被認出來，
# 就是格式對不上，報告裡會把那幾行原樣列出來。
LOOSE_KEYWORD = "variadic"

# 診斷訊息裡最多列幾行原文。
DIAGNOSTIC_LINES = 10

# 要處理哪幾張表。空字串 = 全部；多張用逗號隔開（大小寫不計、前後空白不計）。
#
# 畫面上之後會有地方可以輸入，到時候那個值會蓋過這一行 —— 所以這裡填的是
# 「沒有人特別指定時要做什麼」。
TITLE_FILTER = ""

# 分隔線：訊息整段只有 `-`（三個以上）。長度隨內容變，所以不比對長度。
SEPARATOR_RE = re.compile(r"^-{3,}$")

# 資料列：以 `|` 開頭。結尾的 `|` 可有可無 —— 有些工具最後一欄後面不補。
ROW_PREFIX = "|"

# 表格中間容許夾幾行不相干的訊息（多執行緒的 log 會插隊）。
#
# 預設 0：格式本來就以分隔線結尾，所以「遇到不相干的行就收尾」剛好停在對的
# 地方。真的會插隊就調成 2、3；不管調多少，跳過了幾行都會寫在結果裡。
NOISE_TOLERANCE = 0

# 輸出位置：log 所在資料夾底下的這幾層。
#
#     <log 的資料夾>/output/<腳本>/<pattern 名稱>/VariadicTable_<標題>.png
#
# `<腳本>` 是它在 log_script/ 底下的相對路徑（去掉 .py）。放在子資料夾裡的
# 腳本因此會多一層：`output/VUC_Validation/parsing_ICV/<pattern>/…` ——
# 兩個子資料夾裡可以有同名的腳本，只用檔名的話它們會寫進同一個地方。
#
# 一個 `output/` 收所有腳本的產出，底下再依腳本、依 pattern 分 —— 同一個
# 資料夾裡放了好幾份 log 時，不分的話幾支腳本的圖會混在一起，而檔名裡看不
# 出是誰產的；log 本身也不會被一堆 .png 淹掉。
#
# 注意：同一隻 pattern 的**兩份** log（不同 FW、或同一隻跑兩輪）會寫進同一
# 個資料夾，同名的圖會被後跑的那一次覆蓋。要兩份都留的話，在版型裡多一層
# `{log}`（log 檔名去掉副檔名），例如 "output/{script}/{pattern}/{log}"。
#
# 可以用的名字：{script}（相對路徑，預設）、{script_name}（只有檔名）、
# {pattern}、{log}。
OUTPUT_DIR  = "output/{script}/{pattern}"
OUTPUT_NAME = "VariadicTable_{title}.png"

# 一張表產出哪些東西。預設兩種都要。
#
#   "png"   畫成圖
#   "text"  同樣那幾行，存成純文字
#
# 純文字那一份是給 grep、diff、貼進 Jira/Confluence 用的 —— 圖好看，但沒
# 辦法搜尋，也沒辦法比較兩次跑出來差在哪。拿掉 "text" 就只產圖；拿掉
# "png" 就只產文字（這時連 Pillow 都不用裝）。
OUTPUTS = ("png", "text")

OUTPUT_TEXT_NAME = "VariadicTable_{title}.txt"

# 純文字那一份的編碼與換行。
#
# 換行用 \n：Windows 的記事本從 2018 起就看得懂，而 \r\n 會讓 Linux 上的
# diff 每一行都顯示有差。公司內部的檢視工具真的只吃 \r\n 的話，改這一行。
TEXT_ENCODING = "utf-8"
TEXT_NEWLINE  = "\n"

# pattern 名稱讀不出來時（log 解析不完整）用這個，不留空資料夾名。
UNKNOWN_PATTERN = "unknown-pattern"

# 路徑裡的空白換成這個；檔名不能用的字元換成 SAFE_REPLACEMENT。
SPACE_REPLACEMENT = "_"
SAFE_REPLACEMENT  = "-"

# 哪一種 format 用哪一支解析。沒登記到的 format **跳過**並在結果裡說明 ——
# 拿 Format 1 的規則去硬解，解出來的是一張看起來正常、實際上錯的表。
#
# 要支援新的格式：寫一支 parse_xxx(lines)，在這裡多一行。
def FORMATS():
    return {1: parse_pipe_table}


# --- 畫圖 -------------------------------------------------------------------

# 字型。依序找，找到哪個用哪個；全部找不到就用 Pillow 內建的點陣字（很小，
# 但不會失敗）。要換字型就改這張清單的順序，或在最前面插一行完整路徑。
#
# 現在這一組是 **Consolas（Windows）↔ DejaVu Sans Mono（Linux）**：兩邊各自
# 的「預設好看字型」，字形風格接近，字寬略有差異（圖的寬度會差幾個百分點）。
#
# 其他常見的選擇：
#
#   Courier New ↔ Liberation Mono   兩邊**等寬相容**，圖的尺寸完全一樣，
#                                   但字形偏細、打字機風格
#   JetBrains Mono / Cascadia Mono  兩邊都要自己裝；裝了之後兩邊一模一樣
#
# 要哪一種就把那一對搬到最前面。都找不到時會往下退，所以順序就是偏好順序。
FONT_CANDIDATES = (
    r"C:\Windows\Fonts\consola.ttf",                           # Consolas
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",      # DejaVu
    "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
    r"C:\Windows\Fonts\cour.ttf",                              # 以下是退路
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/usr/share/fonts/liberation/LiberationMono-Regular.ttf",
)

# 字級。想要圖大一點就調大，版面會跟著算。
FONT_SIZE = 16

# 四周留白，以及行與行之間多出來的高度。
MARGIN      = 12
LINE_SPACING = 4

BACKGROUND = (255, 255, 255)
TEXT_COLOR = (0, 0, 0)

# 標題那一行（`Variadic Table (Format 1) - …`）要不要也畫進去。
# 它本來就是那一段的一部分，所以預設要。
INCLUDE_TITLE_LINE = True

# 要不要把每一行開頭的時間戳拿掉，只留 `[ MSG ] …` 之後的部分。
# 預設不拿 —— 目標是「和 log 一字不差」。
STRIP_TIMESTAMP = False

# 拿掉時間戳時，從哪裡算起：第一個 `]` 之後。
TIMESTAMP_RE = re.compile(r"^\s*\[[^\]]*\]\s?")

# 沒有 timestamp 的行（只有 `[ MSG ] …`）要去掉的前綴：開頭連續的中括號。
BARE_PREFIX_RE = re.compile(r"^\s*(?:\[[^\]]*\]\s*)+")


# ===========================================================================


def run(inputs):
    log_path = inputs["log_path"]

    if "png" not in OUTPUTS and "text" not in OUTPUTS:
        return ("OUTPUTS 裡 \"png\" 和 \"text\" 都沒有，跑完不會留下任何東西。"
                "至少要留一個。")

    # 畫面上之後會傳進來的那個值優先；現在還沒有，所以多半是 TITLE_FILTER。
    wanted = _wanted_titles(inputs.get("argument") or TITLE_FILTER)

    sections = _sections(log_path)

    lines = []
    for name in SEARCH_SECTIONS:
        part = _section_lines(sections, name)
        logger.debug("%s 區段 %d 行", name, len(part))
        lines += part

    if not lines:
        return _diagnose(sections,
                         "要掃的區段（%s）一行都沒有。"
                         % "、".join(SEARCH_SECTIONS))

    tables = _find_tables(lines)
    logger.debug("找到 %d 張 Variadic Table", len(tables))

    if not tables:
        return _diagnose(sections,
                         "在 %s 區段裡找不到 Variadic Table。"
                         % "、".join(SEARCH_SECTIONS))

    folder = _output_dir(inputs)
    logger.debug("輸出到 %s", folder)

    out = []
    used = {}
    made = 0
    hit = set()         # 哪幾個樣式真的對上過，用來回報打錯的那些

    for table in tables:
        label = "Format %d「%s」" % (table["format"], table["title"])
        logger.debug("%s：%d 行，closed=%s，跳過 %d 行",
                     label, len(table["lines"]), table["closed"],
                     table["skipped"])

        matched = _title_matches(table["title"], wanted)
        hit.update(matched)

        if wanted and not matched:
            out.append("%s：跳過（不在指定的標題裡）" % label)
            continue

        parse = FORMATS().get(table["format"])
        if parse is None:
            out.append("%s：跳過，沒有這個 format 的解析規則" % label)
            continue

        rows, header = parse(table)
        if not rows and not header:
            out.append("%s：跳過，表格裡沒有任何一列" % label)
            continue

        picture = _picture_lines(table, header, rows)
        paths = _output_paths(folder, table["title"], used)

        if "png" in paths:
            try:
                _draw(paths["png"], picture)
            except RuntimeError as exc:
                return str(exc)     # 缺 Pillow 之類，整支停下來比畫一半有用

        if "text" in paths:
            _write_text(paths["text"], [text for text, _colour in picture])

        made += 1
        note = []
        if table["skipped"]:
            note.append("跳過 %d 行雜訊" % table["skipped"])
        if not table["closed"]:
            note.append("沒有收尾的分隔線，表格可能不完整")

        out.append("%s：%d 列 -> %s%s"
                   % (label, len(rows),
                      "、".join(os.path.basename(path)
                                for path in paths.values()),
                      ("（%s）" % "、".join(note)) if note else ""))

    # 樣式打錯（`*_reslut`）會得到一個空結果，而空結果看起來和「這份 log
    # 真的沒有那張表」一模一樣。把沒對上的樣式連同 log 裡有哪些表一起講
    # 出來，才看得出是打錯還是真的沒有。
    missed = [pattern for pattern in wanted if pattern not in hit]
    if missed:
        out.append("")
        out.append("這幾個指定的標題一張表都沒對上：%s"
                   % "、".join(missed))
        out.append("這份 log 裡有：%s"
                   % "、".join(table["title"] for table in tables))

    out.append("")
    out.append("共 %d 張表，輸出在：%s" % (made, folder))
    return "\n".join(out)


# --- 找不到的時候 -----------------------------------------------------------

def _diagnose(sections, headline):
    """沒找到表格時，把「我看到了什麼」講清楚。

    只說「找不到」對使用者沒有幫助 —— 他看得到 log 裡有那張表，需要知道的
    是「工具是在哪一段找、那一段有幾行、關鍵字到底出現在哪裡」。
    """
    out = [headline, ""]

    out.append("各區段的行數：")
    for name in ("front_info", "pre", "main", "post", "back_info"):
        section = sections.get(name) or {}
        mark = " <- 有掃" if name in SEARCH_SECTIONS else ""
        out.append("  %-11s %s%s"
                   % (name,
                      "%d 行" % len(_section_lines(sections, name))
                      if section.get("present") else "（沒有這一段）",
                      mark))

    # 整份 log 找線索：關鍵字在哪一段、那幾行長什麼樣。
    hits = []
    for name in ("front_info", "pre", "main", "post", "back_info"):
        for raw in _section_lines(sections, name, raw_only=True):
            if LOOSE_KEYWORD in raw.lower():
                hits.append((name, raw))

    out.append("")
    if not hits:
        out.append("整份 log 裡連「%s」這個字都沒有出現。" % LOOSE_KEYWORD)
        out.append("關鍵字比對的規則是：%s" % TABLE_RE.pattern)
        return "\n".join(out)

    out.append("整份 log 有 %d 行含有「%s」：" % (len(hits), LOOSE_KEYWORD))
    for name, raw in hits[:DIAGNOSTIC_LINES]:
        matched = "對得上" if TABLE_RE.search(_message_of(raw)) else "對不上"
        out.append("  [%s] %s" % (name, raw.strip()[:160]))
        out.append("      去掉前綴後：%s" % _message_of(raw)[:160])
        out.append("      標題行的格式：%s" % matched)
    if len(hits) > DIAGNOSTIC_LINES:
        out.append("  …還有 %d 行" % (len(hits) - DIAGNOSTIC_LINES))

    out.append("")
    out.append("怎麼處理：")
    out.append("  * 關鍵字出現在別的區段 -> 把那一段加進腳本最上面的 "
               "SEARCH_SECTIONS")
    out.append("  * 格式「對不上」-> 把上面那一行原文給我，或自己改 TABLE_RE")
    out.append("  * 比對用的規則是：%s" % TABLE_RE.pattern)
    return "\n".join(out)


# --- 找表格 -----------------------------------------------------------------

def _sections(log_path):
    """整份 log 的區段，`text` 是每一段的原文行。"""
    from script_utils import pps_log_utils

    doc = pps_log_utils.parse_file(log_path, include_lines=True)
    logger.debug("解析 %s：%d 行", os.path.basename(log_path),
                 doc["source"]["line_count"])
    return doc["sections"]


def _section_lines(sections, name, raw_only=False):
    """一段的行。預設回 [(原文, 訊息), …]；raw_only 時只回原文。

    兩個都要：**比對規則看訊息部分**（前綴長度會變，`[ WRN ]` 和 `[ MSG ]`
    不一樣長），**畫圖用原文**（目標是和 log 一字不差）。
    """
    section = sections.get(name) or {}
    if not section.get("present"):
        return []

    raws = section.get("text") or []
    return list(raws) if raw_only else [(raw, _message_of(raw)) for raw in raws]


def _message_of(line):
    """把 `[時間][ MSG ] 內容` 的前綴去掉，只留內容。

    走 parser 的 parse_entry()，不是自己找最後一個 `]` —— 訊息裡本來就可能
    有中括號（`| 1 | [OK] |`），找最後一個的話會把內容也切掉，而切掉之後
    那一行就永遠對不上規則，症狀是「log 裡明明有，工具卻說找不到」。

    沒有 timestamp 的行（有些工具只印 `[ MSG ] …`）parse_entry 認不得，
    退而把開頭那幾組中括號去掉。
    """
    from script_utils import pps_log_utils

    entry = pps_log_utils.parse_entry(line)
    if entry:
        return entry["message"].strip()
    return BARE_PREFIX_RE.sub("", line).strip()


def _find_tables(lines):
    """掃出每一張表，回傳 [{format, title, raw, lines, skipped, closed}, …]。

    `lines` 是 (原文, 訊息) 的清單。`raw` 是要畫進圖裡的原文（含標題那一
    行），`lines` 是用來解析的訊息部分。
    """
    tables = []
    index = 0

    while index < len(lines):
        raw, text = lines[index]
        hit = TABLE_RE.search(text)
        if not hit:
            index += 1
            continue

        table = {
            "format":  int(hit.group("format")),
            "title":   hit.group("title").strip(),
            "raw":     [raw],
            "lines":   [],
            "skipped": 0,
            "closed":  False,
        }

        index += 1
        noise = 0

        while index < len(lines):
            raw, text = lines[index]

            if SEPARATOR_RE.match(text) or text.startswith(ROW_PREFIX):
                table["raw"].append(raw)
                table["lines"].append(text)
                noise = 0
                index += 1
                continue

            # 不相干的行。容忍額度用完就收尾 —— 不相干的行不會進去，所以
            # 收尾時不必再回頭修剪。
            noise += 1
            if noise > NOISE_TOLERANCE:
                break
            table["skipped"] += 1
            index += 1

        # 格式以分隔線結尾。最後一行不是分隔線，表示 log 在這張表中間就斷了
        # —— 內容照樣留著（使用者最想看的那一張，往往剛好是最後、最容易不
        # 完整的那一張），只是標記起來。
        table["closed"] = bool(table["lines"]) and \
            bool(SEPARATOR_RE.match(table["lines"][-1]))

        tables.append(table)

    return tables


def _picture_lines(table, header, rows):
    """要畫進圖裡的那幾行，每一行帶一個底色（沒有規則符合時是 None）。

    底色是**整列**的，不是單一格 —— 圖上那一列就是 log 裡的一行，把一行的
    一部分塗色，塗出來的範圍會落在等寬字的格線上，而那不是任何人想看的。
    """
    raws = list(table["raw"])
    title_offset = 1                    # raw[0] 是標題行

    # 哪幾個 raw 的索引是資料列。header 與 rows 都是從 table["lines"] 解析
    # 出來的，而 lines 與 raw[1:] 一一對應，所以反過來標記得回去。
    colours = [None] * len(raws)
    resolved = _resolve_rules(header)

    if resolved:
        index = title_offset + _data_starts_at(table["lines"], len(header))
        for row in rows:
            while index < len(raws) and \
                    not _is_row(table["lines"][index - title_offset]):
                index += 1              # 跳過分隔線
            if index >= len(raws):
                break
            colours[index] = _colour_of(row, resolved)
            index += 1

    lines = list(zip(raws, colours))
    if not INCLUDE_TITLE_LINE:
        lines = lines[1:]
    if STRIP_TIMESTAMP:
        lines = [(TIMESTAMP_RE.sub("", text), colour) for text, colour in lines]

    # 右邊的空白在圖上看不出來，但會把圖撐寬。
    return [(text.rstrip(), colour) for text, colour in lines] or [("", None)]


def _is_row(text):
    return text.startswith(ROW_PREFIX)


def _data_starts_at(lines, header_rows):
    """資料列從 lines 的第幾個開始（跳過上框線、表頭、中框線）。"""
    seen_rows = 0
    for index, text in enumerate(lines):
        if SEPARATOR_RE.match(text):
            continue
        if seen_rows >= header_rows:
            return index
        seen_rows += 1
    return len(lines)


def _resolve_rules(header):
    """把規則表換算成 [(欄位位置, 關鍵字, 底色)]，順序照原本的。

    **每一條規則各自找自己的欄位** —— 一張表上同時對 `Result` 和 `Owner`
    下條件是常見的寫法，只認第一條的欄位會讓後面那些規則比到錯的格子。

    只看表頭的第一列：表頭佔兩行時，欄位名稱在第一行，第二行多半是單位。
    那張表沒有的欄位，那一條規則就跳過 —— 一份 log 裡好幾張表，只有一兩張
    有 `Result` 欄是常態，不是錯誤。
    """
    if not header:
        return []

    titles = [cell.strip() for cell in header[0]]
    resolved = []

    for title, keyword, colour in HIGHLIGHT_RULES:
        for index, cell in enumerate(titles):
            if _same(cell, title):
                resolved.append((index, keyword, colour))
                break

    return resolved


def _same(left, right):
    return left == right if MATCH_CASE else left.lower() == right.lower()


def _colour_of(row, resolved):
    """這一列該上什麼底色；沒有規則符合時回 None。由上往下，第一條算數。"""
    for column, keyword, colour in resolved:
        if column < len(row) and _matches(row[column], keyword):
            return colour
    return None


def _matches(value, keyword):
    left, right = (value, keyword) if MATCH_CASE \
        else (value.lower(), keyword.lower())
    return left == right if MATCH_MODE == "equals" else right in left


# --- Format 1 ---------------------------------------------------------------

def parse_pipe_table(table):
    """`| a | b |` 的表格，回傳 (資料列, 表頭列)。

    兩個都是**列的清單**（每一列是儲存格的清單）。表頭做成清單而不是單一
    列：有些表的表頭佔兩行（單位寫在第二行），只收一行的話第二行會掉到資料
    裡。

    分隔線把內容切成幾組，**第一組是表頭，其餘都是資料** —— 這個格式的表頭
    一定會印（上框線與中框線中間那一段）。只有表頭、沒有資料列的空表也因此
    畫得出來，而不是把表頭誤當成唯一的一列資料。
    """
    groups = [[]]
    for text in table["lines"]:
        if SEPARATOR_RE.match(text):
            if groups[-1]:
                groups.append([])
            continue
        groups[-1].append(_cells(text))

    groups = [group for group in groups if group]
    if not groups:
        return [], []

    return [row for group in groups[1:] for row in group], groups[0]


def _cells(text):
    """把 `|  1 | John |` 切成 ['1', 'John']。"""
    parts = text.split("|")

    # 頭尾的 `|` 會切出空字串，去掉；中間的空格是對齊用的，也去掉。
    if parts and not parts[0].strip():
        parts = parts[1:]
    if parts and not parts[-1].strip():
        parts = parts[:-1]
    return [part.strip() for part in parts]


# --- 畫圖 -------------------------------------------------------------------

def _font(size):
    from PIL import ImageFont

    for path in FONT_CANDIDATES:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue        # 檔案在但讀不了（壞檔、不是 TTF）就試下一個

    return ImageFont.load_default()


def _draw(path, lines):
    """把那幾行 log 原樣畫成一張 PNG，符合規則的那幾列加上底色。

    等寬字型 + 固定行高，所以圖上的對齊就是 log 裡的對齊 —— 表格的框線本來
    就是用 `-` 和 `|` 排出來的，照著畫就對了。
    """
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise RuntimeError(
            "要畫 PNG 需要 Pillow，但它沒有裝。請在工具用的那個 Python 裡執行："
            "python -m pip install pillow")

    font = _font(FONT_SIZE)
    scratch = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    widest = max(scratch.textlength(text, font=font) for text, _c in lines)
    line_height = FONT_SIZE + LINE_SPACING

    width  = int(widest) + MARGIN * 2
    height = line_height * len(lines) + MARGIN * 2

    image = Image.new("RGB", (width, height), BACKGROUND)
    draw = ImageDraw.Draw(image)

    top = MARGIN
    for text, colour in lines:
        if colour:
            # 整列塗滿：左右貼齊圖的邊，不只是文字那一段 —— 只塗文字寬度的
            # 話，長短不一的列會塗出一個鋸齒狀的色塊。
            #
            # 這裡也擋一次：寫死在 HIGHLIGHT_RULES 裡的錯字走不到 --rules
            # 那一關，而 Pillow 原本的 ValueError 只說「unknown color
            # specifier」，不會說是哪一條規則、也不會說該怎麼寫。
            try:
                draw.rectangle([0, top - LINE_SPACING // 2,
                                width, top + line_height - LINE_SPACING // 2],
                               fill=colour)
            except ValueError:
                raise RuntimeError(
                    "底色「%s」認不得。色碼要以 # 開頭（#ffd6d6、#fdd），"
                    "也可以用顏色名稱（pink、lightyellow）或 "
                    "rgb(255,214,214)。檢查 HIGHLIGHT_RULES。" % colour)
        draw.text((MARGIN, top), text, font=font, fill=TEXT_COLOR)
        top += line_height

    image.save(path)


# --- 檔名 -------------------------------------------------------------------

def _wanted_titles(raw):
    """要哪幾張表；空的回空 tuple（= 全部都要）。回的是**原字**。

    吃兩種形狀：`--tables` 解析出來的 list（一個元素一張表），或
    `TITLE_FILTER` / `--title` 那種逗號字串。

    list **不再串成一行再切回去** —— 表名裡本來就可能有逗號，串起來就分不
    回來了。逗號只在使用者自己用逗號寫的那種輸入裡當分隔符號。

    一格一個樣式。要好幾個就寫成好幾筆 —— `|` 之類的第二套分隔符號只是把
    同一件事換個寫法，卻多一個「表名裡剛好有這個字怎麼辦」的問題。

    **不轉小寫**，大小寫在比對的時候才忽略。以前這裡就轉掉，於是「一張表都
    沒對上」那段訊息印出來的是小寫化過的樣子，和使用者填的對不起來 ——
    他要嘛以為是工具把他的字改了，要嘛以為小寫就是對不上的原因。
    """
    parts = list(raw) if isinstance(raw, (list, tuple)) \
        else (raw or "").split(",")

    return tuple(one for one in (part.strip() for part in parts) if one)


def _one_title_matches(name, pattern):
    """一個標題對不對得上一個樣式。兩邊都已經是小寫。

    **先比字面，再當樣式**。順序不能反 —— `fnmatch` 會把 `[...]` 當成字元
    集合，所以 `Support List Result [CFW]` 這種名字拿去比它自己是**對不上
    的**（`[cfw]` 的意思變成「c、f、w 其中一個字」）。而表名裡帶中括號是
    常態（`[CFW]`、`[E2E]`…），那種名字一張都對不上，看起來就像這份 log
    裡根本沒有那張表。

    先比字面就同時保住兩件事：帶中括號的名字照樣對得上自己，而真的要拿
    `[abc]` 當字元集合的人也還是有（字面比不中才會走到 fnmatch）。
    """
    if name == pattern:
        return True
    return fnmatch.fnmatchcase(name, pattern)


def _title_matches(title, wanted):
    """`wanted` 裡哪幾個對上了這張表。沒有 wanted 時回空 list。"""
    name = title.strip().lower()
    return [pattern for pattern in wanted
            if _one_title_matches(name, pattern.lower())]


def _title_wanted(title, wanted):
    """這張表要不要做。`wanted` 是空的就全部都要。

    用 fnmatch 而不是自己刻樣式比對：`*` 之外順便有 `?`（一個字）和
    `[abc]`（其中一個字），而且這就是檔名比對那一套，大家對它的直覺是
    對的。只是它要排在字面比對後面，見 _one_title_matches。
    """
    if not wanted:
        return True

    name = title.strip().lower()
    return any(_one_title_matches(name, pattern.lower())
               for pattern in wanted)


def _safe_path(relative):
    """相對路徑的每一層各自處理成安全的名字，`/` 本身留著當分隔。"""
    return "/".join(_safe(part) for part in relative.split("/") if part)


def _safe(title):
    """標題變成檔名：空白換底線，檔名不能用的字元換掉。"""
    name = title.replace(" ", SPACE_REPLACEMENT)
    return re.sub(r'[\\/:*?"<>|]', SAFE_REPLACEMENT, name).strip(". ")


def _output_dir(inputs):
    """圖要放哪個資料夾（會順手建出來）。"""
    entry = inputs["log"]
    pattern = entry["info"]["pattern"]["name"] if entry["parsed"] else ""

    relative = OUTPUT_DIR.format(
        script=_safe_path(inputs.get("script_relpath")
                          or inputs.get("script_name") or "log-script"),
        script_name=_safe(inputs.get("script_name") or "log-script"),
        pattern=_safe(pattern) or UNKNOWN_PATTERN,
        log=_safe(os.path.splitext(
            os.path.basename(inputs["log_path"]))[0]))

    folder = os.path.join(os.path.dirname(os.path.abspath(inputs["log_path"])),
                          *relative.split("/"))
    # exist_ok：同一隻 pattern 的第二份 log 會用到同一個資料夾。
    os.makedirs(folder, exist_ok=True)
    return folder


def _output_paths(folder, title, used):
    """這張表要產的檔案，{"png": 路徑, "text": 路徑}，只含 OUTPUTS 要的。

    同一個標題第二張之後加序號，不覆蓋前一張。序號**算在標題上**而不是各
    自算，所以同一張表的圖和文字一定配成對（`_2.png` 配 `_2.txt`）。
    """
    name = _safe(title) or "untitled"
    used[name] = used.get(name, 0) + 1
    index = used[name]

    paths = {}
    for kind, template in (("png", OUTPUT_NAME), ("text", OUTPUT_TEXT_NAME)):
        if kind not in OUTPUTS:
            continue
        filename = template.format(title=name)
        if index > 1:
            stem, ext = os.path.splitext(filename)
            filename = "%s_%d%s" % (stem, index, ext)
        paths[kind] = os.path.join(folder, filename)

    return paths


def _write_text(path, lines):
    """把那幾行原樣寫成純文字。

    和圖上看到的是同一批行 —— 兩份對不起來的話，拿文字去搜尋就沒有意義。
    """
    with io.open(path, "w", encoding=TEXT_ENCODING, newline="") as handle:
        handle.write(TEXT_NEWLINE.join(lines) + TEXT_NEWLINE)


# ===========================================================================
# 自己在命令列上跑（工具不會走到這一段）
# ===========================================================================
#
# 工具只吃上面那組預設。要換條件就從這裡進來 —— 預設那組不用動，所以別人
# 從工具按下去的結果不會被你的條件改掉。
#
# 這一段只做一件事：把命令列參數換算成和工具一模一樣的 `inputs`，然後呼叫
# 同一個 run()。解析、畫圖的邏輯一行都不複製 —— 兩個入口共用一份程式，才
# 不會改了一邊忘了另一邊。

# `--rules` 吃的 JSON 形狀。一條規則一個物件：
#
#     [
#       {"title": "Result", "keyword": "FAIL", "color": "#ffd6d6"},
#       {"title": "Owner",  "keyword": "TBD"}
#     ]
#
# title 與 keyword 必填，color 選填（省略就用 DEFAULT_COLOUR）。
RULE_REQUIRED = ("title", "keyword")
RULE_OPTIONAL = ("color", "colour")     # 兩種拼法都認


def _parse_rules(text):
    """把 `--rules` 的內容換成 [(欄位, 關鍵字, 底色)]，順序照 JSON 的順序。

    壞掉的時候要指得出是**哪一條**的**哪一格** —— 一份十幾條的規則檔，
    一句「格式錯誤」等於叫人自己一條一條看。
    """
    import json

    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError("不是合法的 JSON：%s" % exc)

    if not isinstance(data, list):
        raise ValueError("最外層要是一個陣列 [ ... ]，現在是 %s"
                         % type(data).__name__)
    # 空陣列是合法的：**這一輪不上色**。這張表要出圖、但一條規則都不套 ——
    # 上色和不上色的差別只在規則，所以「沒有規則」就是「不上色」，不是填錯。
    #
    # 以前這裡擋下來，於是「要出圖但不要顏色」只能交給 parsing_VariadicTable，
    # 而輸出資料夾是照腳本檔名分的，那幾張圖就會落到另一個資料夾去 —— 同一列
    # 寫在 Highlight_Table 裡的表，圖卻分散在兩個地方。
    #
    # 打錯的風險不大：規則表是人寫的檔案，寫成 [] 要刻意。而且底下每一張表
    # 都會照常輸出，一眼看得出沒有顏色。
    if not data:
        logger.info("--rules 是一個空陣列 —— 這一輪不上色，照常輸出")
        return []

    rules = []

    for index, item in enumerate(data, 1):
        where = "第 %d 條" % index

        if not isinstance(item, dict):
            raise ValueError("%s要是一個物件 { ... }，現在是 %s"
                             % (where, type(item).__name__))

        unknown = [key for key in item
                   if key not in RULE_REQUIRED + RULE_OPTIONAL]
        if unknown:
            # 打錯的欄位名稱如果被當成沒填，規則會安靜地不生效 —— 寧可在
            # 這裡擋下來。
            raise ValueError("%s有不認得的欄位 %s，只吃 title / keyword / color"
                             % (where, "、".join(sorted(unknown))))

        values = {}
        for key in RULE_REQUIRED:
            value = item.get(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError("%s的 %s 是必填的字串" % (where, key))
            values[key] = value.strip()

        colour = item.get("color", item.get("colour"))
        if colour is None:
            colour = DEFAULT_COLOUR
        elif not isinstance(colour, str) or not colour.strip():
            raise ValueError("%s的 color 填了但是空的；不想指定就整個拿掉"
                             % where)
        else:
            colour = colour.strip()
            _check_colour(colour, where)

        rules.append((values["title"], values["keyword"], colour))

    return rules


def _rules_text(source):
    """`--rules` 給的是一段 JSON 還是一個檔名。

    以 `[` 或 `{` 開頭就當成 JSON —— 條件多的時候存成檔案比較實際（還進得
    了版控），但臨時試一條不想為它開一個檔。`{` 也算，是為了讓少寫外層
    陣列的人看到「最外層要是一個陣列」，而不是「找不到這個檔案」。
    """
    if source.lstrip()[:1] in ("[", "{"):
        return source

    if not os.path.isfile(source):
        raise ValueError("找不到這個檔案：%s（要直接給 JSON 的話，"
                         "整段要以 [ 開頭）" % source)

    with io.open(source, encoding="utf-8") as handle:
        return handle.read()


# `--tables` 吃的 JSON 形狀。一張要擷取的表一個物件：
#
#     [
#       {"title": "Retry Summary"},
#       {"title": "Power Cycle Result"}
#     ]
#
# title 必填，比對不分大小寫、前後空白不計。沒列到的表會在結果裡標成
# 「跳過（不在指定的標題裡）」，而不是安靜地消失。
TABLE_REQUIRED = ("title",)
TABLE_OPTIONAL = ()


def _parse_tables(text):
    """把 `--tables` 的內容換成要擷取的標題清單，順序照 JSON 的順序。

    壞掉的時候要指得出是**哪一條**的**哪一格** —— 一份十幾條的清單，一句
    「格式錯誤」等於叫人自己一條一條看。
    """
    import json

    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError("不是合法的 JSON：%s" % exc)

    if not isinstance(data, list):
        raise ValueError("最外層要是一個陣列 [ ... ]，現在是 %s"
                         % type(data).__name__)
    if not data:
        raise ValueError("陣列是空的，一張表也沒指定")

    titles = []

    for index, item in enumerate(data, 1):
        where = "第 %d 條" % index

        if not isinstance(item, dict):
            raise ValueError("%s要是一個物件 { ... }，現在是 %s"
                             % (where, type(item).__name__))

        unknown = [key for key in item
                   if key not in TABLE_REQUIRED + TABLE_OPTIONAL]
        if unknown:
            # 打錯的欄位名稱如果被當成沒填，那一條會安靜地不生效 —— 寧可
            # 在這裡擋下來。
            raise ValueError("%s有不認得的欄位 %s，只吃 title"
                             % (where, "、".join(sorted(unknown))))

        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("%s的 title 是必填的字串" % where)

        titles.append(title.strip())

    return titles


def _check_colour(colour, where):
    """顏色在這裡就驗，不要等到畫下去才爆。

    少打一個 `#` 是最常見的寫法錯誤，而 Pillow 到畫的那一刻才會丟
    ValueError —— 那時候已經產了幾張圖，而錯誤訊息裡沒有「第幾條」。
    """
    try:
        from PIL import ImageColor
    except ImportError:
        return          # 沒有 Pillow 就不畫圖，這個值也用不到

    try:
        ImageColor.getrgb(colour)
    except ValueError:
        raise ValueError(
            "%s的 color「%s」認不得。色碼要以 # 開頭（#ffd6d6、#fdd），"
            "也可以用顏色名稱（pink、lightyellow）或 rgb(255,214,214)"
            % (where, colour))


def _tables_text(source):
    """`--tables` 給的是一段 JSON 還是一個檔名。

    以 `[` 或 `{` 開頭就當成 JSON —— 條件多的時候存成檔案比較實際（還進得
    了版控），但臨時試一張不想為它開一個檔。`{` 也算，是為了讓少寫外層陣
    列的人看到「最外層要是一個陣列」，而不是「找不到這個檔案」。
    """
    if source.lstrip()[:1] in ("[", "{"):
        return source

    if not os.path.isfile(source):
        raise ValueError("找不到這個檔案：%s（要直接給 JSON 的話，"
                         "整段要以 [ 開頭）" % source)

    with io.open(source, encoding="utf-8") as handle:
        return handle.read()


# 這個資料夾的名字。從命令列跑的時候要靠它回推相對路徑，而工具那邊算
# script_relpath 用的是同一個根。
LOG_SCRIPT_DIR_NAME = "log_script"


def _relative_name():
    """這支腳本在 `log_script/` 底下的相對路徑（去掉 `.py`）。

    要和工具那邊算出來的 `script_relpath` 一致，產出才會落在同一個資料
    夾 —— 不然放在子資料夾裡的複本從命令列跑會寫到 `output/` 的根層，從工
    具跑又寫到 `output/<子資料夾>/`，同一支腳本兩個地方。
    """
    path = os.path.abspath(__file__)
    root = os.path.dirname(path)

    while os.path.basename(root) != LOG_SCRIPT_DIR_NAME:
        parent = os.path.dirname(root)
        if parent == root:      # 走到檔案系統頂端都沒看到，退回只用檔名
            return os.path.splitext(os.path.basename(path))[0]
        root = parent

    return os.path.splitext(os.path.relpath(path, root))[0].replace(os.sep, "/")


def _standalone_inputs(log_path, source_path):
    """組一份和 log_info_run_log_script.py 給的同形狀的 inputs。

    **自己用 pps_log_utils 組，不 import log_info。** 從工具按下去的時候那一
    筆是 log_info/export_document.py 做的，但那一支只住在完整的 scripts/ 樹
    裡；而這支腳本會被複製到別的地方跑（n8n 那條鏈就是把它當子行程叫），那邊
    常常只有 script_utils。少了這一層，症狀是
    `ModuleNotFoundError: No module named 'log_info'`，而錯誤訊息完全看不出
    「少複製了一個資料夾」。

    欄位和 export_document._export_entry() 一模一樣（file / parsed / found /
    info / error），所以腳本拿到的東西兩條路一致。解析失敗時照樣給一筆，
    parsed 是 False、info 是空殼 —— 直接略過的話，「跑了 3 份只看到 2 筆」
    沒有地方說得出少的是哪一份。
    """
    import collections

    from script_utils import pps_log_utils

    entry = collections.OrderedDict()
    entry["file"] = collections.OrderedDict((
        ("name", os.path.basename(log_path)),
        ("path", os.path.relpath(log_path, source_path)
                 if source_path else os.path.basename(log_path)),
    ))
    try:
        parsed = pps_log_utils.parse_file(log_path)
    except pps_log_utils.PpsLogError as exc:
        logger.warn("略過 %s：%s", log_path, exc)
        entry["parsed"] = False
        entry["error"] = collections.OrderedDict((
            ("code", "LOG_PARSE_FAILED"),
            ("message", str(exc)),
        ))
        entry["found"] = 0
        entry["info"] = pps_log_utils.empty_info()
    else:
        entry["parsed"] = True
        entry["found"] = parsed["found"]
        entry["info"] = parsed["info"]

    document = {"logs": [entry],
                "source_path": os.path.abspath(source_path)
                               if source_path else ""}

    name = os.path.splitext(os.path.basename(os.path.abspath(__file__)))[0]

    return {
        "log":            document["logs"][0],
        "log_path":       log_path,
        "source_path":    document["source_path"],
        # 這支腳本不用這兩個服務，所以不去碰設定檔 —— 命令列上跑不該需要
        # 使用者的 Jira token。
        "jira":           None,
        "gitlab":         None,
        "script_name":    name,
        "script_relpath": _relative_name(),
        "script_path":    os.path.abspath(__file__),
    }


def _main(argv=None):
    # 下面會換掉這三個的值，再呼叫同一個 run()。run() 自己不知道這些值是
    # 寫死的還是從命令列來的，所以兩個入口跑出來的結果一定一致。
    global HIGHLIGHT_RULES, MATCH_MODE, MATCH_CASE, OUTPUTS

    import argparse

    parser = argparse.ArgumentParser(
        description="把 log 裡的 Variadic Table 畫成 PNG，符合條件的整列上底色。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""不給 --rules 就用腳本裡的預設：
%s

--tables 挑要哪幾張表，--rules 設底色。--tables 的形狀：
  [{"title": "Retry Summary"}]

--rules 的形狀（title 與 keyword 必填，color 省略就用 %s）：
  [
    {"title": "Result", "keyword": "FAIL", "color": "#ffd6d6"},
    {"title": "Owner",  "keyword": "TBD"}
  ]

例：
  %%(prog)s --log run.log
  %%(prog)s --log run.log --rules my_rules.json
  %%(prog)s --log run.log --rules '[{"title":"Owner","keyword":"TBD"}]'
""" % ("\n".join("  %-8s 含有 %-6s -> %s" % rule for rule in HIGHLIGHT_RULES),
      DEFAULT_COLOUR))

    parser.add_argument("--log", required=True, help="要處理的 log 檔")
    parser.add_argument(
        "--tables", metavar="JSON 或檔名",
        help="要擷取哪幾張表，一段 JSON 或一個 .json 檔。不給就全部")
    parser.add_argument(
        "--rules", metavar="JSON 或檔名",
        help="底色條件表，一段 JSON 或一個 .json 檔。空陣列 [] ＝這一輪不上色。"
             "陣列的順序就是優先順序。"
             "給了就整組取代腳本裡的預設")
    parser.add_argument(
        "--png-only", action="store_true",
        help="只產 PNG，不產純文字（預設兩種都產）")
    parser.add_argument(
        "--match-mode", choices=("contains", "equals"), default=MATCH_MODE,
        help="關鍵字是「含有」還是「一字不差」（預設 %(default)s）")
    parser.add_argument(
        "--match-case", action="store_true",
        help="比對時分大小寫（預設不分）")
    parser.add_argument(
        "--title", default=TITLE_FILTER, metavar="標題",
        help="--tables 的簡寫：只處理這幾張表，逗號隔開。兩個都給時 --tables 算數")
    parser.add_argument(
        "--source-path", metavar="資料夾",
        help="log 的根目錄（預設是 log 所在的資料夾）")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="印出 debug 訊息")

    args = parser.parse_args(argv)

    if args.verbose:
        logger.set_verbose(True)

    if not os.path.isfile(args.log):
        parser.error("log 檔案不存在：%s" % args.log)

    if args.rules:
        try:
            HIGHLIGHT_RULES = tuple(_parse_rules(_rules_text(args.rules)))
        except ValueError as exc:
            parser.error("--rules：%s" % exc)

    MATCH_MODE = args.match_mode
    MATCH_CASE = args.match_case

    wanted = args.title
    if args.tables:
        try:
            wanted = _parse_tables(_tables_text(args.tables))
        except ValueError as exc:
            parser.error("--tables：%s" % exc)

    if args.png_only:
        OUTPUTS = ("png",)

    log_path = os.path.abspath(args.log)
    inputs = _standalone_inputs(
        log_path, args.source_path or os.path.dirname(log_path))
    inputs["argument"] = wanted

    try:
        print(run(inputs))
    except RuntimeError as exc:
        # 畫不出來（多半是沒裝 Pillow）。訊息本身已經說了該做什麼。
        sys.stderr.write("%s\n" % exc)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(_main())
