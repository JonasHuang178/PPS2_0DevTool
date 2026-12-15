#!/usr/bin/env python3
"""PPS log 檔案的讀取與解析。

這個模組認得 PPS 工具鏈產生的 log。它不屬於任何一個功能 —— 任何需要從 log
取值的腳本、CI、或別的 Python 呼叫端都可以用：

    from script_utils import pps_log_utils

    doc = pps_log_utils.parse_file(path)          # 可直接序列化成 JSON
    sections = pps_log_utils.split_sections(text) # 要原始行時用這個

命名刻意不是 `log_utils` —— 這個模組**讀** log 檔案，而 `logger` 是**寫**診斷
輸出的地方。兩個名字只差一個字而做的是相反的事，遲早有人 import 錯一個，而
症狀（「怎麼沒有這個函式」）看不出成因。

遵守共用模組的四條規則（見 AUTHORING 3.8）：不印 stdout、不結束行程、
不讀設定檔或環境變數、回傳資料結構而不是 JSON 字串。錯誤以**可區分的例外
型別**拋出，入口腳本才能依型別給出不同的訊息。

---------------------------------------------------------------------------
log 的結構
---------------------------------------------------------------------------

五個區段，邊界由**階段標記**決定（72 個 `=` 的分隔線只是內容，不是邊界）：

    行 1                                       ┐ front_info   無 timestamp
                                               ┘ ← 在下一行的前一行結束
    ----> Start Test....                       ┐ pre
    ----> Start Test....Pass ／ Fail           ┘ ← 含這一行；判定在這裡
    ----> Run Pattern....                      ┐ main
    ----> Run Pattern....Pass ／ Fail          ┘ ← 含這一行；判定在這裡
    ----> Exit Test....                        ┐ post
    ----> Exit Test....Pass ／ Fail             │ ← exit_test 的判定
    ----> Create Server Result....              │
    ----> Create Server Result....Pass ／ Fail  │ ← create_server_result 的判定
    ---->Pattern Result = …                     │ ← 一行
    ---->Copy Result info log folder = …        │ ← 兩行
    Copy Result File(…)                        ┘ ← 在下一行的前一行結束
    ====（72 個）                              ┐ back_info    無 timestamp
      Dump register / Local log / 結果區塊      │
    EOF                                        ┘

每一段**自己去找自己的開始標記**，所以：

  * 中間整段沒跑到是**正常的** —— pre 判定 FAIL 時不會有 main。那一段
    present 為 False，後面的段落照舊解析（見 skipped_sections）。
  * 區段之間可能有行誰都不屬於，那些行進 gaps，不會靜靜消失。

結束那一行屬於哪一段逐段看（SECTION_RULES 的第四欄）：階段標記的 Pass /
Fail 那一行屬於它結束的那一段；front_info 與 post 則在邊界的**前一行**結束，
因為那條邊界線是下一段的第一行。

post 裡面還有四個小區域（POST_REGION_RULES），掛在 post.regions 上。post
自己沒有帶 Pass / Fail 的結束標記，它的判定由 exit_test 與
create_server_result 彙總 —— 任一個 FAIL 就算 post 失敗（見 post_verdict）。

---------------------------------------------------------------------------
欄位的取值規則
---------------------------------------------------------------------------

三種形狀，各有一張表或一個函式：

  FIELD_RULES      一欄一行：在某一段找「行首是某個鍵 + 冒號」的那一行。
                   Device Info 的 7 欄。
  LINE_RULES       一行餵多欄：同一行一次填完。Git 的版本字串。
  由 test_result   判定、執行時間、Pattern Name，以及 Author / Version ——
  推導或另解一行   它們都在 post 的結果區塊附近，而且彼此相關。

整次執行的判定來自 post 之後結果區塊的 [Test Pass ] / [Test Fail ]，與各段
自己的階段判定是不同的兩件事。
"""

import collections
import datetime
import os
import re

from script_utils import logger

__all__ = ["SCHEMA_VERSION", "SECTION_ORDER", "SECTIONS", "FIELD_PATHS",
           "PpsLogError", "PpsLogNotFound",
           "Section", "split_sections", "parse_entry",
           "find_result_block", "parse_test_result", "empty_test_result",
           "empty_info", "parse_fields", "parse_text", "parse_file",
           "section_gaps", "skipped_sections", "truncated_at", "post_verdict",
           "stage_fields"]

# 輸出結構的版號。欄位增刪或改名時累加。
#
# 回傳的形狀是所有呼叫端共同依賴的契約，而「形狀改了」從欄位值上看不出來 ——
# 呼叫端只會看到某個欄位永遠是空的。
#
#   1  只有 info（鍵 : 值 的扁平結果）
#   2  加上 sections（五段切割）與 truncated_at
#   3  加上 test_result（post 末尾結果區塊的判定與執行時間）
SCHEMA_VERSION = 20


# ---------------------------------------------------------------------------
# 例外
# ---------------------------------------------------------------------------

class PpsLogError(Exception):
    """這個模組拋出的所有錯誤的基底。"""


class PpsLogNotFound(PpsLogError):
    """指定的 log 檔案不存在或不是一個檔案。"""


# ---------------------------------------------------------------------------
# 區段的邊界
# ---------------------------------------------------------------------------

# 鍵與值之間的分隔符號：半形與全形冒號都收。
#
# 兩個都收而不是只收一個：log 由別的程式產生，而規則是用中文輸入法打字
# 傳過來的 —— 原文到底是哪一個冒號無法從文字確認。只認一個而猜錯的症狀是
# 「這一欄永遠空白」，沒有任何錯誤訊息；兩個都收則沒有任何代價，因為鍵
# 本身還是要在行首一字不差地對上。
_SEPARATOR_CLASS = "[:\uff1a]"


# 分隔線：精確 72 個 `=`。
SEPARATOR = "=" * 72

# 階段標記。**完全比對，區分大小寫** —— 少一個點或大小寫不同都不算，而比對
# 不到的症狀是那一段把後面全部吃掉或整段消失，不是報錯。
#
# 每一個階段有一對標記：開始是標記本身，結束是同一個標記加上 Pass 或 Fail。
#
#     ----> Start Test....          ← 開始
#     ----> Start Test....Pass      ← 結束（這一階段通過）
#     ----> Start Test....Fail      ← 結束（這一階段失敗）
#
# ⚠ 箭頭後面有沒有空格**逐個不同**，照 log 原樣寫：前四個是 `----> ` 加空格，
#   Pattern Result 與 Copy Result 沒有空格。比對是一字不差的，寫錯一個空格
#   那一段就永遠比對不到，而症狀只是它的 present 永遠是 false ——
#   看起來像「這次執行沒跑到那一步」。
MARKER_START_TEST     = "----> Start Test...."
MARKER_RUN_PATTERN    = "----> Run Pattern...."
MARKER_EXIT_TEST      = "----> Exit Test...."
MARKER_CREATE_SERVER  = "----> Create Server Result...."
MARKER_PATTERN_RESULT = "---->Pattern Result = "      # 沒有空格，後面接值
MARKER_COPY_RESULT    = "---->Copy Result info log"    # 沒有空格

# 結束標記的後綴。順序有意義：先比 Pass 再比 Fail，兩個都不是就不算結束。
VERDICT_SUFFIXES = ("Pass", "Fail")

# 一行 log 的結構：
#
#   [2026/11/19 19:37:18:161411(0000:00:00:000001)] [  MSG    ] LOG MESSAGE
#    └──────── time ──────────┘ └── elapsed ──┘     └ level ┘   └ message ┘
#
# level 是補空白到固定寬度的，取出之後去掉前後空白。
# elapsed **原樣保留字串、不轉成數值** —— 單位還沒確認，猜錯的話會得到一個
# 看起來正常但是錯的數字，而那種錯誤沒有症狀。
ENTRY_RE = re.compile(
    r"^\[(?P<time>[^\]()]+)\((?P<elapsed>[^\]()]*)\)\]"
    r"\s*\[(?P<level>[^\]]*)\]"
    r" ?(?P<message>.*)$")


def parse_entry(line):
    """把一行帶 timestamp 的 log 拆成 dict，不是那個形狀就回傳 None。

    回傳 {"time", "elapsed", "level", "message"}；level 已去空白。
    """
    match = ENTRY_RE.match(line)
    if not match:
        return None

    return {
        "time":    match.group("time").strip(),
        "elapsed": match.group("elapsed").strip(),
        "level":   match.group("level").strip(),
        "message": match.group("message"),
    }


def _message_of(line):
    """取一行的 message 部分；沒有 timestamp 的行就是整行。"""
    entry = parse_entry(line)
    return entry["message"] if entry else line


def _is_separator(line):
    """這一行是不是那條 72 個 `=` 的分隔線。

    front_info 那一段整段沒有 timestamp，所以結束它的分隔線一定是光禿禿的
    一行；結束 post 的那一條**有沒有 timestamp 尚未確認**，所以兩種都認：
    比對的是 message 部分，而沒有 timestamp 的行，message 就是整行。

    兩種都認而不是挑一種，是因為猜錯的代價不對稱：猜錯而只認一種時，post
    會把 back_info 整段吃掉；兩種都認的誤判風險則是「某一行剛好只有 72 個
    等號」，那在 log 裡不會無緣無故出現。
    """
    return _message_of(line).strip() == SEPARATOR


def _marker(expected):
    """產生一個「message 完全等於 expected」的結束條件。

    比對 message 而不是整行：標記行帶 timestamp，而整行 substring 比對會在
    log 印出「等一下會看到 ----> Run Pattern....」這類訊息時提早切段。
    """
    def matches(line):
        # strip 兩端而不是只去尾端：level 欄位後面補幾個空白是排版，不是內容。
        # 只去尾端的話，`] [  MSG    ]   ----> Run Pattern....` 這種多一個空白的
        # 寫法就比不到，而症狀是那一段把後面整個吃掉 —— 不會報錯。
        #
        # 這不違反「完全相符、區分大小寫」：被忽略的只有前後的空白，
        # 字串本身的內容與大小寫仍然要一字不差。
        return _message_of(line).strip() == expected
    return matches


def _starts_with(prefix):
    """產生一個「message 以 prefix 開頭」的判定。給 Pattern Result 那種用。"""
    def matches(line):
        return _message_of(line).strip().startswith(prefix)
    return matches


def _stage_end(marker):
    """產生一個「message 等於 marker + Pass/Fail」的判定。

    回傳的函式吐出判定字串（"PASS" / "FAIL"）或 None —— 不是只吐布林，
    因為「這一行是結束標記」與「這一階段過了沒有」是同一行決定的，分兩次
    比對就會有兩套字串常數，而改了一邊沒改另一邊是靜默的。
    """
    def verdict_of(line):
        message = _message_of(line).strip()
        for suffix in VERDICT_SUFFIXES:
            if message == marker + suffix:
                return suffix.upper()
        return None
    return verdict_of


# 區段怎麼切。
#
# **這張表是唯一描述邊界的地方。** 規則改了只改這裡，底下的狀態機不動。
#
# 每一列是：
#
#   (區段名稱, 開始判定, 結束判定, 結束那一行算不算這一段)
#
# 開始判定為 None 代表「接在前一段之後」（只有 front_info 是這樣，它從第一
# 行開始）。有開始判定的區段**自己去找自己的開頭** —— 所以區段之間可能有行
# 誰都不屬於，那些行進 gaps，不會靜靜消失。
#
# 結束判定回傳：
#   None   這一行不是結束
#   True   是結束，但沒有判定（front_info / back_info）
#   "PASS" / "FAIL"   是結束，而且這一階段的判定是這個
INCLUSIVE = True
EXCLUSIVE = False


def _true_when(predicate):
    """把布林判定包成「回傳 True 或 None」的結束判定。"""
    def ends(line):
        return True if predicate(line) else None
    return ends


SECTION_RULES = (
    # front_info：第一行開始，到 `----> Start Test....` 的前一行。
    #
    # 72 個 `=` 那幾條分隔線**不再是邊界**，只是這一段裡的內容 —— 邊界由
    # 階段標記決定，分隔線的條數隨版面變，拿它當邊界每次改版都會錯位。
    ("front_info", None,
     _true_when(_marker(MARKER_START_TEST)), EXCLUSIVE),

    ("pre", _marker(MARKER_START_TEST),
     _stage_end(MARKER_START_TEST), INCLUSIVE),

    ("main", _marker(MARKER_RUN_PATTERN),
     _stage_end(MARKER_RUN_PATTERN), INCLUSIVE),

    # post：從 `----> Exit Test....` 到下一條分隔線的前一行。
    #
    # 結尾不綁在 Copy Result 的第二行，而綁在分隔線上：那條線本來就是
    # back_info 的第一行，兩者是同一個邊界。這樣 post 裡面四個小區域缺哪
    # 一個都不影響 post 的範圍，而「缺了哪一個」由小區域自己的 present
    # 表達 —— 綁在 Copy Result 上的話，那一步沒跑到就整段 post 都不見了。
    ("post", _marker(MARKER_EXIT_TEST),
     _true_when(_is_separator), EXCLUSIVE),

    # back_info：那條分隔線本身是它的第一行，一路到檔案結尾。
    ("back_info", _is_separator, None, INCLUSIVE),
)

SECTION_ORDER = tuple(name for name, _start, _end, _incl in SECTION_RULES)

# post 裡面的四個小區域，順序固定。
#
# 形狀和上面那張表一樣，差別只在搜尋範圍是 post 而不是整份檔案，而且
# 每一個都自己找自己的開頭（中間可以有別的行）。
POST_REGION_RULES = (
    ("exit_test", _marker(MARKER_EXIT_TEST),
     _stage_end(MARKER_EXIT_TEST), INCLUSIVE),

    ("create_server_result", _marker(MARKER_CREATE_SERVER),
     _stage_end(MARKER_CREATE_SERVER), INCLUSIVE),

    # Pattern Result 只有一行：開始那一行就是結束。
    ("pattern_result", _starts_with(MARKER_PATTERN_RESULT), None, INCLUSIVE),

    # Copy Result 預期兩行：
    #   ---->Copy Result info log folder = …
    #   Copy Result File(…)
    ("copy_result", _starts_with(MARKER_COPY_RESULT), None, INCLUSIVE),
)

POST_REGION_ORDER = tuple(name for name, _s, _e, _i in POST_REGION_RULES)

# 單行／固定行數的小區域各自佔幾行。沒列的就是靠結束標記決定。
POST_REGION_LINE_COUNT = {
    "pattern_result": 1,
    "copy_result":    2,
}

# 哪幾段的每一行帶 timestamp。只有這幾段會去數 entry。
TIMESTAMPED_SECTIONS = frozenset(["pre", "main", "post"])

# 哪幾段／小區域的結束標記帶 Pass / Fail，因此有自己的判定。
# post 自己沒有 Pass / Fail 的結束標記 —— 它的判定是 exit_test 與
# create_server_result 兩個小區域彙總出來的（見 post_verdict）。列在這裡
# 是為了讓 post 的 verdict 鍵也一定存在。
STAGE_SECTIONS = frozenset(["pre", "main", "post",
                            "exit_test", "create_server_result"])

# 彙總成 post 判定時要看的小區域。Pattern Result 與 Copy Result 沒有
# Pass / Fail 後綴，不參與判定。
POST_VERDICT_REGIONS = ("exit_test", "create_server_result")


class Section(object):
    """一個區段。

    行號都是**從 1 開始**的閉區間，與編輯器和 grep -n 對得起來 —— 回報
    「第 58 行」時，使用者打開檔案跳到第 58 行看到的就是那一行。
    """

    def __init__(self, name, present=False, start_line=0, end_line=0,
                 complete=False, lines=None, verdict=""):
        self.name = name
        self.present = present
        self.start_line = start_line
        self.end_line = end_line
        self.complete = complete
        self.lines = lines if lines is not None else []
        # 這一階段的判定（"PASS" / "FAIL"），來自結束標記的後綴。
        # 沒有判定的區段（front_info / back_info）是空字串。
        self.verdict = verdict
        # 只有 post 有：裡面四個小區域。
        self.regions = collections.OrderedDict()
        # 這個區域自己挖出來的值（Pattern Result 的值、Copy Result 的
        # folder 與檔名）。沒有的區域就是空的。
        self.values = collections.OrderedDict()

    def entries(self):
        """逐行回傳解析後的 entry，略過不是那個形狀的行。"""
        for line in self.lines:
            entry = parse_entry(line)
            if entry is not None:
                yield entry

    def to_dict(self, include_lines=False):
        """轉成可序列化的 dict。

        預設**不含原始行**：main 動輒上千行，塞進回應 JSON 之後那份 JSON
        會比 log 本身還大，而呼叫端要的通常只是「有沒有、在哪幾行」。
        """
        data = {
            "present":  self.present,
            "complete": self.complete,
        }

        if not self.present or not self.lines:
            # 不存在、或存在但一行都沒有（結束標記就在這一段的第一行，而那
            # 一行屬於下一段）的段落不給行號 —— 給 0 或 -1 的話，呼叫端照著
            # 去取行會拿到別的東西，而那比缺一個鍵難查。
            data["lines"] = None
            data["line_count"] = 0
        else:
            data["lines"] = [self.start_line, self.end_line]
            data["line_count"] = len(self.lines)

        if self.verdict:
            data["verdict"] = self.verdict
        elif self.name in STAGE_SECTIONS:
            # 有判定的區段即使沒抓到判定，鍵也要在 —— 不然呼叫端分不出
            # 「這一段沒有判定這回事」與「這一段的判定沒抓到」。
            data["verdict"] = ""

        if self.values:
            data.update(self.values)

        if self.regions:
            data["regions"] = collections.OrderedDict(
                (name, region.to_dict(include_lines=include_lines))
                for name, region in self.regions.items())

        if self.name in TIMESTAMPED_SECTIONS:
            # 這一段每一行都該帶 timestamp。兩個數字相減就是「有幾行不是
            # 那個形狀」—— 格式悄悄改了的時候，那個差值是唯一的徵兆。
            data["entry_count"] = sum(1 for _ in self.entries())

        if include_lines:
            data["text"] = list(self.lines)

        return data


class Sections(collections.OrderedDict):
    """區段名稱 → Section，另外帶一個 gaps 屬性。

    用屬性而不是多一個鍵：鍵的話，任何照 items() 迭代的呼叫端都會拿到一個
    不是 Section 的東西。
    """

    gaps = ()


def _scan(lines, rules, line_offset, line_counts=None):
    """照 rules 把 lines 切段，回傳 (OrderedDict of Section, gaps)。

    `line_offset` 是 lines[0] 在檔案裡的行號（從 1 開始），讓回傳的行號一律
    是檔案裡的絕對行號 —— 相對行號遲早會有人忘記換算，而換算錯的症狀是
    「跳到檔案的另一個地方」。

    `line_counts` 給固定行數的區段用（Pattern Result 一行、Copy Result 兩行）。

    這一個函式同時服務五大段與 post 裡的四個小區域：兩邊的規則形狀一樣，
    只是搜尋範圍不同。寫兩套的話，哪天改了邊界的處理方式而只改一套，
    另一套的錯法是靜默的。
    """
    total = len(lines)
    found = collections.OrderedDict()
    gaps = []
    pos = 0

    for name, begins, ends, inclusive in rules:
        if pos >= total:
            found[name] = Section(name, present=False)
            continue

        # ① 找開頭。沒有開始判定的區段接在前一段之後。
        if begins is None:
            start_at = pos
        else:
            start_at = None
            for index in range(pos, total):
                if begins(lines[index]):
                    start_at = index
                    break
            if start_at is None:
                # 這一段沒出現。後面的區段仍然要找 —— 中間少一步不代表
                # 後面幾步也沒跑，而把後面全部標成不存在會蓋掉真實情況。
                found[name] = Section(name, present=False)
                continue

            if start_at > pos:
                # 前一段結束到這一段開頭之間的行，誰都不屬於。
                # `after` 取**最後一段真的存在的**區段，不是上一列規則：
                # 中間整段沒跑（pre 失敗就沒有 main）的時候，寫成上一列
                # 會指著一個根本不存在的區段，而那種訊息比沒有訊息更誤導。
                previous = [key for key, sec in found.items() if sec.present]
                gaps.append({
                    "after": previous[-1] if previous else "",
                    "before": name,
                    "lines": [pos + line_offset, start_at - 1 + line_offset],
                    "line_count": start_at - pos,
                })

        # ② 找結尾。
        verdict = ""
        fixed = (line_counts or {}).get(name)

        if fixed is not None:
            # 固定行數。檔案在中途結束時給到最後一行，complete 為 False ——
            # 行數不足就是那次執行沒寫完，不是程式的錯。
            end_at = start_at + fixed - 1
            complete = end_at < total
            if not complete:
                end_at = total - 1
            pos = end_at + 1
        elif ends is None:
            # 最後一段：一路到結尾。
            end_at = total - 1
            complete = True
            pos = total
        else:
            end_at = None
            for index in range(start_at, total):
                outcome = ends(lines[index])
                if outcome is None:
                    continue
                end_at = index
                if outcome is not True:
                    verdict = outcome
                break

            if end_at is None:
                # 找不到結束標記：檔案在這一段中途結束。
                end_at = total - 1
                complete = False
                pos = total
            else:
                complete = True
                if inclusive:
                    pos = end_at + 1
                else:
                    end_at -= 1
                    pos = end_at + 1

        if end_at < start_at:
            # EXCLUSIVE 而結束標記就落在這一段的第一行：這一段存在但是空的。
            found[name] = Section(name, present=True,
                                  start_line=start_at + line_offset,
                                  end_line=start_at + line_offset - 1,
                                  complete=complete, verdict=verdict)
            continue

        found[name] = Section(
            name,
            present=True,
            start_line=start_at + line_offset,
            end_line=end_at + line_offset,
            complete=complete,
            lines=lines[start_at:end_at + 1],
            verdict=verdict)

    return found, gaps


# Copy Result 第一行的 folder、第二行的檔名。
COPY_FOLDER_RE = re.compile(
    re.escape(MARKER_COPY_RESULT) + r"\s*folder\s*=\s*(?P<folder>.*?)\s*$",
    re.IGNORECASE)
COPY_FILE_RE = re.compile(
    r"^\s*Copy\s+Result\s+File\s*\(\s*(?P<file>.*?)\s*\)", re.IGNORECASE)


def _region_values(regions):
    """把兩個單純區域裡的值挖出來，直接寫回那個 Section 的 values。

    挖出來的東西放在區域自己身上，而不是另外一張表：它只有那一個區域用得到，
    放遠了之後要改規則得兩個地方一起看。
    """
    region = regions.get("pattern_result")
    if region is not None and region.present and region.lines:
        message = _message_of(region.lines[0]).strip()
        # 開頭那一段是標記，後面全部是值。
        region.values["value"] = message[len(MARKER_PATTERN_RESULT):].strip()

    region = regions.get("copy_result")
    if region is not None and region.present and region.lines:
        for index, key, pattern in ((0, "folder", COPY_FOLDER_RE),
                                    (1, "file", COPY_FILE_RE)):
            if index >= len(region.lines):
                continue
            hit = pattern.match(_message_of(region.lines[index]).strip())
            if hit:
                region.values[key] = hit.group(key)


def post_verdict(regions):
    """由 post 的小區域彙總出 post 這一階段的判定。

    規則（使用者定義）：**exit_test 與 create_server_result 任一個 Fail，
    整個 post 就算 Fail**。所以是「有一個 FAIL 就 FAIL」，而不是「全部
    PASS 才 PASS」的反面 —— 兩者在「其中一個沒跑到」時不一樣，而那正是
    post 失敗時最常見的樣子：Exit Test 掛了，Create Server Result 根本沒
    開始。

    一個判定都沒有時回傳空字串，不是 PASS —— 「沒有資訊」和「通過」混成
    同一個值的話，log 格式改掉之後畫面上會顯示一次漂亮的 PASS。
    """
    verdicts = [regions[name].verdict
                for name in POST_VERDICT_REGIONS
                if name in regions and regions[name].verdict]
    if not verdicts:
        return ""
    if "FAIL" in verdicts:
        return "FAIL"
    return "PASS"


def split_sections(text):
    """把 log 切成五段，回傳 OrderedDict：區段名稱 → Section。

    五個鍵一定都在，沒出現的段落 present 為 False —— 用「鍵在不在」表達
    有沒有的話，每個呼叫端都要自己記得判斷，而漏掉的那次是靜默的。

    每一段的邊界由 SECTION_RULES 指定：front_info 從第一行開始，其餘四段
    各自去找自己的**開始標記**。所以區段之間可能有行誰都不屬於 —— 那些行
    由 section_gaps() 取得，不會靜靜消失。

    post 另外切成四個小區域（POST_REGION_RULES），掛在 post.regions 上。

    檔案在中途結束時（跑到一半掛掉的 log），當下那一段 complete 為 False。
    這**不是錯誤**：那正是「這次執行沒跑完」這個事實的表現方式。
    """
    lines = text.splitlines()

    sections, gaps = _scan(lines, SECTION_RULES, 1)

    post = sections.get("post")
    if post is not None and post.present and post.lines:
        regions, region_gaps = _scan(post.lines, POST_REGION_RULES,
                                     post.start_line, POST_REGION_LINE_COUNT)
        _region_values(regions)
        post.regions = regions
        post.verdict = post_verdict(regions)
        gaps += region_gaps

    # gaps 掛成屬性而不是塞一個 "__gaps__" 鍵：鍵的話，任何
    # `for name, section in sections.items()` 都會拿到一個不是 Section 的
    # 東西，而那種地雷踩到時離這裡很遠。屬性則是看不見的，照舊迭代不受影響。
    result = Sections(sections)
    result.gaps = gaps
    return result


def section_gaps(sections):
    """回傳不屬於任何區段的那些行（list of dict）。"""
    return getattr(sections, "gaps", []) or []


def skipped_sections(sections):
    """回傳**整段沒跑到**的區段名稱（list）。

    「沒跑到」與「檔案斷在這裡」是兩件不同的事，分成兩個鍵表達：

      * pre 失敗時不會有 main —— 沒有 `----> Run Pattern....`，但後面的
        post 與 back_info 都照樣寫完。這份 log 是**完整的**，只是少了一
        段。這種情況進 skipped。
      * 跑到一半掛掉的 log 是後面全部都沒有。那是 truncated。

    混成一個鍵的話，pre 失敗的正常 log 會被報成「在 main 中斷」，而使用者
    看到的是一份完好的 log 被說成壞的。
    """
    present = [name for name in SECTION_ORDER if sections[name].present]
    if not present:
        return []
    last = SECTION_ORDER.index(present[-1])
    return [name for name in SECTION_ORDER[:last]
            if not sections[name].present]


def truncated_at(sections):
    """回傳檔案在哪一段斷掉；沒有斷掉時回傳 None。

    判斷的依據是**最後一段存在的區段**：它沒寫完（找不到結束標記），或者
    它後面還有區段沒出現 —— 兩種都代表檔案在那裡結束了。

    不是「第一個 present 或 complete 為假的區段」：中間整段沒跑到（pre
    失敗就沒有 main）的 log 其實是完整的，那樣判斷會把它報成在 main 中斷。
    那種區段由 skipped_sections() 表達。

    沒有這個函式的話，呼叫端得自己比對五段的 present 與 complete 才知道
    發生什麼事 —— 那個判斷每個呼叫端都會重寫一次，而寫錯一次就靜默。
    """
    present = [name for name in SECTION_ORDER if sections[name].present]
    if not present:
        # 一段都沒有：空檔案，或連 `----> Start Test....` 都還沒寫到。
        return SECTION_ORDER[0]

    last = present[-1]
    if not sections[last].complete:
        return last
    if SECTION_ORDER.index(last) < len(SECTION_ORDER) - 1:
        return last
    return None


# ---------------------------------------------------------------------------
# 測試結果（post 末尾的結果區塊）
# ---------------------------------------------------------------------------
#
# post 之後不只一個分隔線夾出來的區塊：
#
#     ========================================================================  ← 結束 post
#       Dump register / 別的收尾資訊
#     ========================================================================
#
#     Local log ： …
#     ========================================================================  ← 結果區塊的開頭
#
#                                  [Test Fail ]
#     E27T, PPS2_E27T_RDT - PPS2_E27T_RDT
#     Time : 2026/12/03 17:34:07 -> 2026/12/03 18:30:00
#     ========================================================================  ← 結尾
#
# 所以結果區塊**不能靠數分隔線找**：數第幾條的話，哪天中間多一個區塊（或少
# 一個）就全錯，而錯的方式是靜默的 —— 取到另一個區塊裡的東西，或什麼都取
# 不到。
#
# 改成**以判定那一行為錨點**：先找 [Test Pass ] / [Test Fail ]，再往上、往下
# 各取最近的一條分隔線，中間就是區塊。判定那一行是真正要的東西，而且只出現
# 一次；分隔線是排版，數量隨版面變。以要的東西當錨點，中間夾幾個區塊都不影響。

# 判定：[Test Pass ] / [Test Fail ]。
#
# 方括號裡的前後空白是排版，不是內容，所以容許；Pass / Fail 這兩個字本身
# **區分大小寫**。其他字（例如 Abort）也收，原樣放進 verdict_text ——
# 認得的只有 Pass 與 Fail，但「出現了一個沒看過的判定」這件事比「找不到
# 判定」有用得多。
VERDICT_RE = re.compile(r"\[\s*Test\s+(?P<verdict>[A-Za-z]+)\s*\]")

# category 可能帶著共用程式庫的副檔名（`mp_cpp.so`）。那是檔名的一部分，
# 不是 category 本身 —— 同一個 category 在版本字串裡帶 `.so`、在別處不帶的話，
# 兩邊就比不起來，而分頁上也會出現 `mp_cpp.so` 這種給機器看的字。
#
# 只拿掉結尾那一個，不是把最後一個點之後的東西都砍掉：category 裡本來就可能
# 有點（`e27t.v2`），砍過頭的症狀是分頁名稱少一截，而那看起來像是 log 的問題。
LIBRARY_SUFFIX = ".so"


def _strip_library_suffix(category):
    """`mp_cpp.so` → `mp_cpp`；沒有那個結尾就原樣回傳。

    整個值就是 `.so` 時不動它：拿掉之後剩下空字串，而空的 category 在分頁上
    是「(no category)」—— 那比一個怪名字更難查。
    """
    if category.endswith(LIBRARY_SUFFIX) and category != LIBRARY_SUFFIX:
        return category[:-len(LIBRARY_SUFFIX)]
    return category


# Pattern Name：判定那一行的**下一行**，格式
#
#     <category>, <sub-category> - <pattern name>
#     E27T, PPS2_E27T_RDT - PPS2_E27T_RDT
#
# 逗號前是 category，逗號後用 " - " 切成 sub-category 與 pattern 名稱。
#
# 兩段**不一定相同** —— 看起來常常一樣，但它們是兩個不同的東西（一個是這隻
# pattern 歸在哪一組，一個是它自己的名字），當成「重複兩次」來處理的話，哪天
# 真的不一樣就會取錯。
#
# 靠「判定的下一行」定位而不是靠這一行自己的形狀：這一行沒有鍵、沒有固定的
# 字，只有一個逗號和一個連字號 —— 拿那種形狀去整段掃，掃到別的東西的機會
# 太高。位置反而是確定的。
PATTERN_NAME_RE = re.compile(
    r"^\s*(?P<category>[^,]+?)\s*,\s*(?P<name>.+?)\s*$")

# sub-category 與 pattern 名稱之間的分隔。前後各一個空白，和單純的連字號
# 分得開 —— 名稱裡本來就可能有連字號（`PPS2-E27T-RDT`）。
#
# 只切第一個：切不完的部分留在 pattern 名稱裡。名稱含有 " - " 比 sub-category
# 含有它更可能，而切錯的那一半看起來仍然像一個正常的值。
PATTERN_NAME_SEPARATOR = " - "

# 時間：Time : 開始 -> 結束
# 冒號半形與全形都收，和其他欄位規則一致 —— log 由 Windows 上的工具產生，
# 同一份檔案裡兩種冒號混用是常態，而只認一種的症狀是執行時間永遠是空的。
TIME_RE = re.compile(
    r"^\s*Time\s*" + _SEPARATOR_CLASS +
    r"\s*(?P<start>.+?)\s*->\s*(?P<end>.+?)\s*$")

# 上面那兩個時間的格式。
TIME_FORMAT = "%Y/%m/%d %H:%M:%S"


def _format_duration(seconds):
    """把秒數格式化成 HH:MM:SS，小時不進位成天。

    不寫成「1 天 2 小時」：測試跑超過一天時，26:03:04 一眼就能和別的執行
    比長短，而「1 day, 2:03:04」要先換算。負值（結束早於開始）保留負號 ——
    那是資料本身的問題，吞掉只會讓它更難發現。
    """
    sign = "-" if seconds < 0 else ""
    total = int(abs(seconds))
    return "%s%02d:%02d:%02d" % (sign, total // 3600,
                                 (total % 3600) // 60, total % 60)


def empty_test_result():
    """所有欄位都是空的結果結構。

    與 empty_info() 同一個理由：結構一律完整，缺的欄位是空字串或 None，
    呼叫端不必為每一欄寫存在性判斷。
    """
    return {
        "present":          False,
        "lines":            None,
        "verdict":          "",      # PASS / FAIL（大寫）
        "verdict_text":     "",      # log 裡的原文，例如 "Test Pass"
        "start_time":       "",
        "end_time":         "",
        "duration_seconds": None,
        "duration":         "",
        # 判定那一行的下一行。畫面上不顯示，只記錄。
        "pattern_category":     "",
        "pattern_sub_category": "",
        "pattern_name":         "",
        "pattern_name_line":    "",   # 整行原文
    }


def find_result_block(sections):
    """找出結果區塊，回傳 (起, 迄, 那幾行)；找不到回傳 None。

    行號是**檔案裡從 1 開始**的絕對行號，且是兩條分隔線**之間**的範圍
    （不含分隔線本身）—— 要的是「這兩個 = 內的資訊」。

    做法是以**判定那一行為錨點**：在 post 之後找 [Test Pass ] / [Test Fail ]，
    再往上、往下各取最近的一條分隔線。不數第幾條分隔線 —— post 之後可能還
    夾著別的區塊（Dump register、Local log），數字一改就全錯，而錯法是靜默的。

    只在 post **之後**找，不含 post 自己：真正的判定在收尾那一段，而 main 或
    post 裡每個步驟也可能印自己的 [Test Pass ]。從錯的地方抓到一個判定，畫面
    上看起來完全正常。

    往上找不到分隔線時，若 post 的最後一行是分隔線就用它當開頭 —— 區塊緊接
    在 post 後面的版面（分隔線同時結束 post、開啟區塊）也要能用。

    找不到的情況都回傳 None 而不是拋例外：log 可能根本沒跑到這裡、或這份
    log 不是這個版面，兩者都不是程式的錯誤。
    """
    post = sections.get("post")
    following = sections.get("back_info")
    if following is None or not following.present or not following.lines:
        return None

    lines = following.lines

    # 錨點：判定那一行。
    verdict_at = None
    for offset, line in enumerate(lines):
        if VERDICT_RE.search(_message_of(line)):
            verdict_at = offset
            break
    if verdict_at is None:
        return None

    # 往上找最近的分隔線。
    open_at = None
    for offset in range(verdict_at - 1, -1, -1):
        if _is_separator(lines[offset]):
            open_at = offset
            break

    # 往下找最近的分隔線。
    close_at = None
    for offset in range(verdict_at + 1, len(lines)):
        if _is_separator(lines[offset]):
            close_at = offset
            break
    if close_at is None:
        return None          # 區塊沒有收尾，不猜它到哪裡結束

    if open_at is None:
        # 開頭那一條就是結束 post 的那一條。
        if post is None or not post.present or not post.lines:
            return None
        if not _is_separator(post.lines[-1]):
            return None
        inner_from = 0
    else:
        inner_from = open_at + 1

    if inner_from > close_at - 1:
        return None          # 兩條分隔線相鄰，中間沒有東西

    return (following.start_line + inner_from,
            following.start_line + close_at - 1,
            lines[inner_from:close_at])


def parse_test_result(sections):
    """從結果區塊（post 之後那兩條分隔線之間）取出判定與執行時間。

    回傳 empty_test_result() 的形狀；找不到區塊時 present 為 False。

    執行時間是「結束 - 開始」。兩個時間任一個解析不出來時，duration 留空
    而**原文仍然保留在 start_time / end_time** —— 格式哪天改了，看得到原文
    才查得出來，只回傳一個空白的 duration 是查不出任何東西的。
    """
    result = empty_test_result()

    block = find_result_block(sections)
    if block is None:
        return result

    inner_start, inner_end, lines = block

    result["present"] = True
    result["lines"] = [inner_start, inner_end]

    verdict_at = None

    for index, line in enumerate(lines):
        message = _message_of(line)

        verdict = VERDICT_RE.search(message)
        if verdict and not result["verdict"]:
            word = verdict.group("verdict")
            result["verdict_text"] = "Test %s" % word
            result["verdict"] = word.upper()
            verdict_at = index

        times = TIME_RE.match(message)
        if times and not result["start_time"]:
            result["start_time"] = times.group("start")
            result["end_time"] = times.group("end")

    # Pattern Name 在判定的下一行。
    if verdict_at is not None and verdict_at + 1 < len(lines):
        raw = _message_of(lines[verdict_at + 1]).strip()
        result["pattern_name_line"] = raw

        hit = PATTERN_NAME_RE.match(raw)
        if hit:
            result["pattern_category"] = _strip_library_suffix(
                hit.group("category"))
            rest = hit.group("name")

            # 逗號後面是 `<sub-category> - <pattern name>`。
            halves = rest.split(PATTERN_NAME_SEPARATOR, 1)
            if len(halves) == 2:
                result["pattern_sub_category"] = halves[0].strip()
                result["pattern_name"] = halves[1].strip()
            else:
                # 沒有那個分隔。整段當成 pattern 名稱，sub-category 留空 ——
                # 這兩個值的用途不同（一個拿來分組、一個拿來查 Jira），把同
                # 一個字串同時填進兩邊，之後分不出哪一個是真的讀到的。
                result["pattern_name"] = rest.strip()
                logger.debug("Pattern Name 沒有 %r，整段當成名稱：%r",
                             PATTERN_NAME_SEPARATOR, rest)
        else:
            # 整行原文已經留著了。對不上就不硬拆 —— 拆錯的結果看起來像
            # 一個正常的名稱，而那沒有症狀。
            logger.debug("判定下一行不是 Pattern Name 的格式：%r", raw)

    if result["start_time"] and result["end_time"]:
        try:
            start = datetime.datetime.strptime(result["start_time"],
                                               TIME_FORMAT)
            end = datetime.datetime.strptime(result["end_time"], TIME_FORMAT)
        except ValueError:
            # 時間格式與 TIME_FORMAT 對不上。原文留著，算不出來就不算 ——
            # 猜一個格式去解析，解析成功但解析錯的那種結果沒有症狀。
            logger.debug("時間格式無法解析：%r -> %r",
                         result["start_time"], result["end_time"])
        else:
            seconds = (end - start).total_seconds()
            result["duration_seconds"] = seconds
            result["duration"] = _format_duration(seconds)

    return result


# ---------------------------------------------------------------------------
# 欄位規則表
# ---------------------------------------------------------------------------
#
# 畫面上每一欄一條規則，而不是一張「鍵 → 欄位」的對照表：這份 log 的欄位
# 分散在不同區段，取值方式也各不相同（有的是整行只有鍵值、有的要從一串字裡
# 挖出來），共用一張對照表的話每多一種取法就得把表的形狀改一次。
#
# 一條規則由四格構成：
#
#   (區段, 群組鍵, 欄位鍵, 取值用的 matcher)
#
# 區段限定到 front_info / pre / main / post / back_info 其中一個 —— 對整份
# 檔案掃的話，執行紀錄那幾百行裡任何一行只要長得像就會被取走，而那種取錯
# 沒有症狀（畫面上是一個看起來正常的值）。
#
# matcher 收一行的文字，回傳取到的值，或 None 表示這一行不是它要的。
# 新增一種取法就新增一個 matcher 工廠，表的形狀不動。

def prefix_value(key):
    """做一個 matcher：行首是 `key`，接著冒號，取冒號後面的全部。

    鍵裡的空白比對時放寬成「零或多個空白」：同一份 log 裡 `Chip ID` 與
    `ModelNumber` 一個有空格一個沒有，而那是產生 log 的程式的排版習慣，
    不是語意。`Chip ID` 這條規則因此也認得 `ChipID` 與 `Chip  ID`。

    大小寫不分，因為大小寫在這裡從來不帶意義，而比對失敗是靜默的。
    """
    pattern = re.compile(
        r"^\s*" + r"\s*".join(re.escape(part) for part in key.split())
        + r"\s*" + _SEPARATOR_CLASS + r"\s*(?P<value>.*?)\s*$",
        re.IGNORECASE)

    def match(line):
        hit = pattern.match(line)
        return hit.group("value") if hit else None

    # 讓規則表印得出來在找什麼 —— debug 時這比看 regex 快。
    match.describe = "行首 %s%s 之後" % (key, "：")
    return match


# ---------------------------------------------------------------------------
# 一行餵多欄的規則
# ---------------------------------------------------------------------------
#
# Git Info 的三欄來自 post 區段裡**同一行**版本字串：
#
#   Binary(E27T) Version : Pattern(E27T) -g3f9a1c7d-dirty Branch : develop \
#   (Dec 03 2026 - 15:58:04),......
#
# 一條規則一次填三欄，而不是三條規則各自去掃同一行：三條的話同一個版面要
# 寫三次 regex，哪天版面改了而只改到兩條，剩下那一欄會靜默取到舊格式的東西
# —— 或更糟，取到另一行長得像的字串。
#
# -dirty 是選用的，代表建置時工作區有未提交的改動。

GIT_VERSION_RE = re.compile(
    r"^\s*Binary\s*\(\s*(?P<category>[^)]*?)\s*\)"          # Binary(E27T)
    r"\s*Version\s*" + _SEPARATOR_CLASS + r"\s*"
    r"(?P<component>[^\s(]+)\s*"                              # Pattern（定值）
    r"\(\s*(?P<category2>[^)]*?)\s*\)"                        # (E27T)
    r"\s*-g(?P<sha>[0-9a-fA-F]+)(?P<dirty>-dirty)?"            # -g3f9a1c7d-dirty
    r"\s*Branch\s*" + _SEPARATOR_CLASS + r"\s*"
    r"(?P<branch>.+?)"                                         # develop
    r"\s*\(\s*(?P<build_date>[^)]*?)\s*\)",                   # (Dec 03 2026 - …)
    re.IGNORECASE)


def git_version_fields(message):
    """從版本字串取出 Git 的欄位，回傳 {(群組, 欄位): 值}；不是這一行回傳 None。

    畫面上的 **Category** 就是這裡的 category（`Binary(…)` 與 `Pattern(…)`
    括號裡那個，兩處應該相同）。那一欄原本叫 Name，但它放的從來不是名稱 ——
    叫 Category 才和值對得上，而名字對不上值的欄位，之後每個讀的人都要重新
    猜一次。

    只記錄不顯示的：component（`Version :` 後面那個定值）與 build_date。
    這一行就這些資訊，而「之後想顯示才回來改 regex」會變成第二次解讀同一行
    —— 兩次解讀遲早會不一致。

    sha 只放十六進位本體；sha_text 另外放 log 裡的原樣（可能帶 -dirty）。
    畫面顯示 sha_text：`-dirty` 代表那次建置有未提交的改動，而問「這是哪一個
    commit 建的」的人，最需要知道的就是這件事。

    兩個括號裡的 category 不一致時取前面那一個，並留一筆 debug —— 規則說
    「應該會一樣」，不一樣就是這一行的格式變了，而那值得留下線索。
    """
    hit = GIT_VERSION_RE.match(message)
    if hit is None:
        return None

    category = hit.group("category")
    if category != hit.group("category2"):
        logger.debug("版本字串兩處的 category 不一致：%r 與 %r",
                     category, hit.group("category2"))

    # 比對用原樣（兩處本來就該一字不差），回傳時才去掉 .so。
    category = _strip_library_suffix(category)

    dirty = bool(hit.group("dirty"))
    sha = hit.group("sha")

    return {
        ("git_pattern", "branch"):     hit.group("branch"),
        ("git_pattern", "sha"):        sha + ("-dirty" if dirty else ""),
        ("git_pattern", "category"):   category,
        ("git_pattern", "component"):  hit.group("component"),
        ("git_pattern", "build_date"): hit.group("build_date"),
    }


# 規則可以指定的「區段」裡多一個**衍生區域**：從 post 開頭到檔案結尾。
#
# 為什麼要它：版本字串、Author / Version 那幾行就在收尾那一帶，而那一帶被好
# 幾條分隔線切成多個區塊（post、Dump register、Local log、結果區塊）。某一行
# 落在哪一個區塊裡，從規則的角度沒有意義 —— 但綁死在單一區段的話，版面一改
# 那幾行就整批取不到，而症狀只是「畫面上這幾欄空白」，看起來像這份 log 沒有
# 這些資訊。
#
# 範圍開得寬是刻意的：這幾個 regex 都夠具體（要有 `- Author`、要有
# `Binary(...) Version` 加 `-g` 加 `Branch`），多掃幾十行不會掃到別的東西。
# 而且每條規則都取**第一個**對上的，post 的行排在前面，所以同一種字串在收尾
# 又出現一次時，取到的仍然是 post 裡那一個。
TAIL_REGION = "post_onwards"

# 舊名字，留著不要讓外部呼叫端壞掉。
RESULT_REGION = TAIL_REGION


# 第二個衍生區域：front_info 裡 `Device Information` 那一行之後的那一塊。
#
# 為什麼要它：device 的七個鍵（`Version`、`Minor`…）都是常見字，而 front_info
# 的開頭還有工具自己的檔頭。真實的 log 在 `[Device Information]` 之前就出現過一行
# `Version : <工具的版本>`，而規則取第一個對上的 —— 畫面上那一格於是顯示工具
# 的版本，看起來像是「有讀到，只是值不對」，比空白更難發現。
#
# 綁在區塊上之後，那一行之前出現幾次 `Version` 都不影響。
DEVICE_REGION = "device_info_block"

# 區塊的入口：**含有這段子字串**的那一行（大小寫不計）。不要求整行長成
# `[...]`，也不比對括號 —— 認的是那幾個字，`[Device Information]` 與
# `--- Device Information ---` 都算。
#
# 要完整的 `Device Information`，`[Device Info]` **不算**：那是舊版（或別的
# 程式產生）的檔頭，而它底下那幾行的語意不保證一樣。認錯區塊取到的值會原樣
# 顯示在畫面上，看起來像是對的。
DEVICE_HEADER_TEXT = "device information"

# 區塊結束：下一個 `[...]` 標頭（沒有下一個就到 front_info 結尾）。
BLOCK_HEADER_RE = re.compile(r"^\s*\[[^\]]*\]\s*$")


def device_region_lines(lines):
    """front_info 裡屬於 Device Information 區塊的那幾行。

    找不到那一行就回**空的**，七個欄位一起空白，並留一筆 warn。

    不退回「整段 front_info 再找一次」：那正是這個區塊要解決的問題 —— 檔頭
    別處的 `Version :` 會被當成機種版本，而畫面上看起來是有值的，沒有人會去
    懷疑它。欄位空白是看得見的，取到別人的值不是。
    """
    start = None
    for index, line in enumerate(lines):
        if DEVICE_HEADER_TEXT in line.lower():
            start = index + 1
            break

    if start is None:
        logger.warn("front_info 裡找不到 Device Information，device 七個欄位留空")
        return []

    block = []
    for line in lines[start:]:
        if BLOCK_HEADER_RE.match(line):
            break           # 下一個區塊開始了
        block.append(line)
    return block


def region_lines(sections, name):
    """規則要搜的那幾行。普通區段就是它自己，另外兩個是衍生區域。"""
    if name == DEVICE_REGION:
        return device_region_lines(region_lines(sections, "front_info"))

    if name != TAIL_REGION:
        section = sections.get(name)
        if section is None or not section.present or not section.lines:
            return []
        return list(section.lines)

    lines = []
    for part in ("post", "back_info"):
        section = sections.get(part)
        if section is not None and section.present and section.lines:
            lines += list(section.lines)
    return lines


LINE_RULES = (
    # (區段, 這一條會填哪些欄位, matcher)
    (TAIL_REGION,
     (("git_pattern", "branch"),
      ("git_pattern", "sha"),
      ("git_pattern", "category"),
      ("git_pattern", "component"),
      ("git_pattern", "build_date")),
     git_version_fields),
)


FIELD_RULES = (
    # 區段          群組       欄位             取值
    #
    # tool_version 只記錄不顯示 —— 和同一組裡的 author / version 不同。
    # 它是產生這份 log 的**工具**的版號，不是 pattern 的，兩個放在同一格
    # 會分不出來。
    ("front_info", "pattern", "tool_version",
     prefix_value("APP Release Version")),

    # device 的七欄只在 Device Information 區塊裡找（見 DEVICE_REGION）。
    (DEVICE_REGION, "device", "name",          prefix_value("DeviceName")),
    (DEVICE_REGION, "device", "capacity",      prefix_value("Capacity")),
    (DEVICE_REGION, "device", "version",       prefix_value("Version")),
    (DEVICE_REGION, "device", "model_number",  prefix_value("ModelNumber")),
    (DEVICE_REGION, "device", "serial_number", prefix_value("SerialNumber")),
    (DEVICE_REGION, "device", "chip_id",       prefix_value("Chip ID")),
    (DEVICE_REGION, "device", "minor",         prefix_value("Minor")),
)


# 畫面上 Log Info 那兩欄不是從某一行取字串，而是**由 test_result 推導**：
#
#   Result        → post 結果區塊裡的 [Test Pass ] / [Test Fail ]
#   Execute Time  → 同一個區塊裡 Time : 開始 -> 結束 相減的結果
#
# 所以它們不進 FIELD_RULES（那張表的每一條都是「在某一段找某一行」），而是
# 單獨一個函式。硬要塞進 FIELD_RULES 的話，matcher 就得看得到別的欄位算出來
# 的結果，那張表的每一條就不再是獨立的了。
#
# 兩欄共用一個來源，而來源只解析一次：判定與時長在 test_result 與 info 裡
# 一定一致。各算一次的話，哪天規則改了而只改到一邊，畫面與 JSON 會對不上，
# 而那種不一致沒有症狀。

LOG_FIELDS_FROM_TEST_RESULT = (
    # (欄位鍵, test_result 的哪一個鍵)
    ("result",       "verdict"),
    ("execute_time", "duration"),
)

# 同一個區塊裡的 Pattern Name，進 info["pattern"]。畫面上不顯示，只記錄。
PATTERN_FIELDS_FROM_TEST_RESULT = (
    ("name",         "pattern_name"),
    ("category",     "pattern_category"),
    ("sub_category", "pattern_sub_category"),
    ("name_line",    "pattern_name_line"),
)


# Pattern Info 的 Author / Version：post 裡的
#
#     PPS2_E27T_RDT-PPS2_E27T_RDT - Author : Jonas, Version : v1.1.0(g3f9a1c7d)
#
# 前面那一段是 `<sub-category>-<pattern name>`。靠 `Author` 這個**字面**切開，而不是
# 靠「第幾個連字號」：pattern 名稱裡本來就可能有連字號（PPS2-E27T-RDT），
# 數連字號會在那種名稱上切錯，而切錯之後 author 看起來仍然像一個正常的值。
#
# 名稱與 Author 之間是 `->`，箭頭完整，不收單獨一個 `-`：log 裡就是寫 `->`，
# 多收一種沒見過的寫法等於多一條沒有樣本蓋到的路。對不上時 Author / Version /
# SHA **三個一起空**（它們是同一條規則一次取出來的），而不是某一欄抓不到。
#
# 括號裡的 SHA 前面同樣有一個 g（和版本字串那一行一致）。
PATTERN_AUTHOR_RE = re.compile(
    r"^\s*(?P<prefix>.*?)\s*->\s*Author\s*" + _SEPARATOR_CLASS + r"\s*"
    r"(?P<author>[^,]+?)\s*,\s*"
    r"Version\s*" + _SEPARATOR_CLASS + r"\s*"
    r"(?P<version>[^()]+?)\s*"
    r"\(\s*g(?P<sha>[0-9a-fA-F]+)\s*\)",
    re.IGNORECASE)


def parse_pattern_author(sections, test_result):
    """取出 Pattern Info 的 Author / Version 與 pattern 的 SHA。

    搜的是 post 開頭到檔案結尾（TAIL_REGION）—— 這一行落在收尾那一帶的哪一個
    區塊裡，從規則的角度沒有意義。


    回傳 info["pattern"] 的部分欄位與找到的數量。

    有多行對上時，**優先取開頭含有已知 pattern 名稱的那一行**（名稱來自
    結果區塊判定下一行）。名稱是用來挑對的那一行，不是用來判定這一行算不算
    —— 寫成硬條件的話，Pattern Name 那一行格式一變，Author 與 Version 會跟著
    一起消失，而畫面上看起來只是「這份 log 沒有這兩欄」。

    sha 只記錄不顯示。
    """
    fields = {"author": "", "version": "", "sha": ""}
    found = 0

    lines = region_lines(sections, TAIL_REGION)
    if not lines:
        return fields, found

    name = test_result.get("pattern_name", "")
    hits = []
    for line in lines:
        hit = PATTERN_AUTHOR_RE.match(_message_of(line))
        if hit:
            hits.append(hit)

    if not hits:
        return fields, found

    chosen = hits[0]
    if name:
        matched = [hit for hit in hits if name in hit.group("prefix")]
        if matched:
            chosen = matched[0]
        else:
            logger.debug("Author 那一行的開頭 %r 不含 pattern 名稱 %r",
                         chosen.group("prefix"), name)
    if len(hits) > 1:
        logger.debug("有 %d 行對上 Author / Version 的格式，取一行",
                     len(hits))

    fields["author"] = chosen.group("author")
    fields["version"] = chosen.group("version")
    fields["sha"] = chosen.group("sha")
    found = sum(1 for value in fields.values() if value)
    return fields, found


def pattern_fields_from_result(result):
    """把 test_result 裡的 Pattern Name 轉成 info["pattern"] 的欄位。

    和 Log Info 那兩欄同一個理由：來源只解析一次，畫面、JSON 與 test_result
    不會對不上。
    """
    fields = {}
    found = 0
    for field, source in PATTERN_FIELDS_FROM_TEST_RESULT:
        value = result.get(source, "")
        fields[field] = value
        if value:
            found += 1
    return fields, found


# ---------------------------------------------------------------------------
# 階段判定 → info["stage"]（只記錄，畫面不顯示）
# ---------------------------------------------------------------------------
#
# 畫面上只有一個 Result（整次執行的判定）。這一組是**給人讀的字串**，記進
# JSON 供之後的 Export JSON 與 Jira 報告用。
#
# 文字在這裡決定而不是在呼叫端：`sections` 裡的 PASS / FAIL 是原樣的機器值，
# 要比對的程式讀那裡；要印給人看的讀這裡。兩邊各寫一份字串的話，改了一邊沒
# 改另一邊是靜默的。

# 三個階段 → sections 裡的區段名稱。
STAGE_FIELDS = (
    ("pre",  "pre",  "Pre Process"),
    ("main", "main", "Main Process"),
    ("post", "post", "Post Process"),
)

# 整段沒跑到時顯示這個，而不是留空白。
#
# 「沒跑到」與「抓不到判定」是兩件不同的事，而留空白會把它們混成同一個樣子：
# pre 失敗的 log 本來就不會有 main，那是正常的執行結果，不是解析失敗。
STAGE_NOT_RUN = "Not Run"

# post 判定 FAIL 時，順手指出是哪一個小區域掛的 —— 「post 失敗」這句話本身
# 不夠用，使用者接下來就是要問「是 Exit Test 還是 Create Server Result」。
POST_FAIL_LABELS = (
    ("exit_test",            "Exit Test"),
    ("create_server_result", "Create Server Result"),
)


def stage_fields(sections):
    """把各段的階段判定轉成 info["stage"]，回傳 (欄位, 找到的數量)。

    四個鍵都**只記錄到 JSON，畫面上不顯示**：`pre` / `main` / `post` 是給人
    讀的字串，`failed` 是第一個判定 FAIL 的階段（沒有就是空字串）。

    三種狀態分得開：

      有判定      "PASS" / "FAIL"（post 的 FAIL 會附上掛掉的小區域）
      整段沒跑到  "Not Run"
      其餘        空字串 —— log 斷在這一段，或這個版面沒有這個標記
    """
    skipped = set(skipped_sections(sections))
    fields = {}
    found = 0

    for field, name, _label in STAGE_FIELDS:
        section = sections.get(name)
        verdict = section.verdict if section is not None else ""

        if verdict == "FAIL" and name == "post":
            text = "FAIL (%s)" % _post_fail_detail(section)  # 是哪一個小區域掛的
        elif verdict:
            text = verdict
        elif name in skipped:
            text = STAGE_NOT_RUN
        else:
            text = ""

        fields[field] = text
        if text:
            found += 1

    # 第一個 FAIL 的階段。順序走 STAGE_FIELDS，所以拿到的是**最早**失敗的
    # 那一個 —— 後面的階段可能因為它而連帶失敗。
    fields["failed"] = ""
    for field, name, label in STAGE_FIELDS:
        section = sections.get(name)
        if section is not None and section.verdict == "FAIL":
            fields["failed"] = label
            found += 1
            break

    return fields, found


def _post_fail_detail(post):
    """post 判定 FAIL 時，回傳掛掉的那一個小區域的顯示名稱。"""
    regions = getattr(post, "regions", None) or {}
    for name, label in POST_FAIL_LABELS:
        region = regions.get(name)
        if region is not None and region.verdict == "FAIL":
            return label
    # 彙總出 FAIL 卻找不到是哪一個：理論上不會發生（FAIL 只能由小區域來），
    # 但寧可留一個誠實的問號，也不要留一個空括號讓人以為是漏字。
    return "?"


def log_fields_from_result(result):
    """把 test_result 的判定與時長轉成 info["log"]，回傳 (欄位, 找到的數量)。

    Execute Time 放的是**時長**（`00:01:45`），不是開始的時間點 —— 畫面上要
    看的是「這次跑了多久」。算不出來時留空白而不是退回去顯示原文的時間點：
    同一個欄位有時是時長有時是時間點，看的人無從分辨哪一種。原文仍然在
    test_result 的 start_time / end_time 裡。
    """
    fields = {}
    found = 0
    for field, source in LOG_FIELDS_FROM_TEST_RESULT:
        value = result.get(source, "")
        fields[field] = value
        if value:
            found += 1
    return fields, found


def parse_rule_fields(sections):
    """照 FIELD_RULES 取值，回傳 (部分的結果結構, 找到的欄位數)。

    回傳的結構只含這張表涵蓋的群組與欄位 —— 其餘欄位由別的規則填，
    呼叫端合併。

    同一段裡有多行都對上時取**第一行**，並留一筆 debug。取第一行而不是
    最後一行：這些欄位在 front_info 的檔頭區，而重複出現比較可能是後面的
    執行紀錄又提了一次，不是更正。真的撞到時 debug 那一行是唯一的線索。
    """
    info = {}
    found = 0

    # 同一個區段會被好幾條規則用到（device 那七條都是 DEVICE_REGION）。算一次
    # 存起來：衍生區域要切一次 front_info，而找不到那一行時那一刀
    # 還會留一筆 warn —— 不存的話同一句話會在 log 裡出現七次。
    regions = {}

    for section_name, group, field, matcher in FIELD_RULES:
        info.setdefault(group, {}).setdefault(field, "")

        if section_name not in regions:
            regions[section_name] = region_lines(sections, section_name)
        lines = regions[section_name]
        if not lines:
            continue

        hits = 0
        for line in lines:
            # 比對的是**訊息部分**，不是整行：pre / main / post 的每一行前面
            # 都有 timestamp 與 level，把它們算進去的話「行首是某個鍵」永遠
            # 不會成立。front_info / back_info 沒有 timestamp，_message_of()
            # 原樣回傳，所以兩種區段共用同一條路。
            value = matcher(_message_of(line))
            if value is None:
                continue
            hits += 1
            if hits == 1:
                info[group][field] = value
                found += 1

        if hits > 1:
            logger.debug("%s.%s 在 %s 有 %d 行對上，取第一行",
                         group, field, section_name, hits)

    # 一行餵多欄的規則
    for section_name, paths, matcher in LINE_RULES:
        for group, field in paths:
            info.setdefault(group, {}).setdefault(field, "")

        lines = region_lines(sections, section_name)
        if not lines:
            continue

        hits = 0
        for line in lines:
            values = matcher(_message_of(line))
            if values is None:
                continue
            hits += 1
            if hits > 1:
                continue
            for (group, field), value in values.items():
                info.setdefault(group, {})[field] = value
                if value:
                    found += 1

        if hits > 1:
            logger.debug("%s 在 %s 有 %d 行對上，取第一行",
                         matcher.__name__, section_name, hits)

    return info, found


# ---------------------------------------------------------------------------
# 欄位（其餘欄位，暫定）
# ---------------------------------------------------------------------------
#
# ⚠ 這張表與底下的 parse_fields() 是**暫定**的：欄位怎麼對應到 front_info 與
#   back_info 的規則尚未定案，目前是對整份檔案取值。規則定了之後，取值會縮到
#   那兩段裡（呼叫 parse_fields(sections["front_info"] 的文字)），這張表也會
#   跟著拆成「哪一段有哪些欄位」。
#
# 形狀：log 的段落名稱 → (結果中的群組鍵, {log 的鍵: 結果中的欄位鍵})

# 所有欄位現在都有規則了，這張表因此是空的。留著空表而不是連機制一起刪：
# 下一個「整行只有 [標頭]、底下是鍵值行」的 log 版面若出現，填這張表就能用。
SECTIONS = {}

# 子段落標頭：整行只有 [ ... ]。
_SUBSECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")

# 鍵值行：鍵 : 值。值可以是空的，也可以含冒號（只切第一個）。
_FIELD_RE = re.compile(r"^\s*([^:]+?)\s*:\s*(.*?)\s*$")


def FIELD_PATHS():
    """回傳結果結構中所有欄位的 (群組鍵, 欄位鍵)，供呼叫端逐欄走訪。

    寫成函式而不是常數：它完全由 SECTIONS 推導出來，兩份各自維護的話，
    改了 SECTIONS 卻漏改另一份的症狀是「某一欄永遠不會被處理」。
    """
    paths = []
    seen = set()
    # Log Info 兩欄與 Pattern Name 由 test_result 推導，不在任何一張表裡。
    for field, _source in LOG_FIELDS_FROM_TEST_RESULT:
        seen.add(("log", field))
        paths.append(("log", field))
    for field, _source in PATTERN_FIELDS_FROM_TEST_RESULT:
        seen.add(("pattern", field))
        paths.append(("pattern", field))
    for field in ("author", "version", "sha"):
        seen.add(("pattern", field))
        paths.append(("pattern", field))
    # Stage 三欄與 failed 由各段的階段判定推導，也不在任何一張表裡。
    for field, _name, _label in STAGE_FIELDS:
        seen.add(("stage", field))
        paths.append(("stage", field))
    seen.add(("stage", "failed"))
    paths.append(("stage", "failed"))
    # 兩張表都走：device 已經在 FIELD_RULES，其餘欄位還在 SECTIONS。
    for section_name, group, field, _matcher in FIELD_RULES:
        if (group, field) not in seen:
            seen.add((group, field))
            paths.append((group, field))
    for _section_name, rule_paths, _matcher in LINE_RULES:
        for group, field in rule_paths:
            if (group, field) not in seen:
                seen.add((group, field))
                paths.append((group, field))
    for group, fields in SECTIONS.values():
        for field in fields.values():
            if (group, field) not in seen:
                seen.add((group, field))
                paths.append((group, field))
    return paths


def _normalize(text):
    """比對用的正規化：轉小寫、前後去空白、中間連續空白壓成一個。

    log 的欄位是對齊過的，`Device Name    :` 與 `Device Name :` 是同一個鍵。
    """
    return re.sub(r"\s+", " ", text.strip().lower())


def empty_info():
    """回傳所有欄位都是空字串的結果結構。

    結果一律是**完整**的結構，缺的欄位是空字串而不是鍵不存在 —— 呼叫端因此
    不需要為每一個欄位寫「有沒有這個鍵」的判斷，而漏寫那個判斷的症狀
    （KeyError，或畫面上顯示 undefined）只會在剛好缺那一欄的 log 上出現，
    不會在測試用的那幾份上出現。
    """
    info = {}
    for group, field in FIELD_PATHS():
        info.setdefault(group, {})[field] = ""
    return info


def parse_fields(text):
    """從文字裡取出 SECTIONS 宣告的欄位，回傳 (結果結構, 找到的欄位數)。

    規則刻意寬鬆，因為 log 是別的程式產生的：

    - 不認得的子段落與鍵**略過**，不是錯誤
    - 認得的子段落裡缺的鍵留空字串
    - 比對時不分大小寫、忽略前後與中間多餘的空白
    - 同一個鍵出現多次時**後者覆蓋前者**
    - 子段落外的鍵值行一律略過 —— 執行紀錄那幾百行裡的 `[14:32:07.118]`
      不會被當成子段落，`Total elapsed 00:00:12.399` 也不會被當成欄位
    """
    info = empty_info()
    found = 0

    group = None
    fields = None

    for line in text.splitlines():
        subsection = _SUBSECTION_RE.match(line)
        if subsection:
            name = _normalize(subsection.group(1))
            if name in SECTIONS:
                group, fields = SECTIONS[name]
            else:
                group, fields = None, None
            continue

        if group is None:
            continue

        field = _FIELD_RE.match(line)
        if not field:
            continue

        key = _normalize(field.group(1))
        if key not in fields:
            continue

        info[group][fields[key]] = field.group(2)
        found += 1

    return info, found


# ---------------------------------------------------------------------------
# 對外的入口
# ---------------------------------------------------------------------------

def parse_text(text, path="", include_lines=False):
    """解析 log 的內容，回傳可直接序列化成 JSON 的 dict。"""
    sections = split_sections(text)

    # 欄位分兩條路：有規則的照 FIELD_RULES 在指定區段取值，還沒有規則的
    # 暫時沿用舊的猜測表（對整份檔案掃）。規則一組一組進來，進來的那一組
    # 就從舊表搬到新表。
    #
    # 兩條路並存而不是等規則湊齊再一次換掉：中途全換掉的話畫面會剩幾個
    # 有值的欄位，看不出哪一欄是「規則還沒給」哪一欄是「規則給錯了」。
    info, found = parse_fields(text)

    rule_info, rule_found = parse_rule_fields(sections)
    for group, fields in rule_info.items():
        info.setdefault(group, {}).update(fields)
    found += rule_found

    test_result = parse_test_result(sections)
    log_fields, log_found = log_fields_from_result(test_result)
    info.setdefault("log", {}).update(log_fields)
    found += log_found

    pattern_fields, pattern_found = pattern_fields_from_result(test_result)
    info.setdefault("pattern", {}).update(pattern_fields)
    found += pattern_found

    author_fields, author_found = parse_pattern_author(sections, test_result)
    info.setdefault("pattern", {}).update(author_fields)
    found += author_found

    stage, stage_found = stage_fields(sections)
    info.setdefault("stage", {}).update(stage)
    found += stage_found

    return {
        "schema_version": SCHEMA_VERSION,
        "source": {
            "path":       path,
            "line_count": len(text.splitlines()),
        },
        "sections": collections.OrderedDict(
            (name, sections[name].to_dict(include_lines=include_lines))
            for name in SECTION_ORDER),
        "truncated_at": truncated_at(sections),
        "skipped_sections": skipped_sections(sections),
        "gaps": section_gaps(sections),
        "test_result": test_result,
        "found": found,
        "info": info,
    }


def parse_file(path, include_lines=False):
    """讀取並解析一份 log，回傳可直接序列化成 JSON 的 dict。

    檔案不存在時拋出 PpsLogNotFound —— 共用模組不呼叫 sys.exit()，
    當函式庫用時那會把整個行程拖走（AUTHORING 3.8 第 2 條）。

    以 utf-8-sig 讀取：log 由 Windows 上的工具產生，而 Windows 的編輯器與
    部分 API 會在檔頭寫一個 BOM。用 utf-8 讀的話那三個位元組會變成第一行
    開頭的一個看不見的字元，症狀是「第一行的鍵就是比對不到」，而肉眼看
    那一行完全正常。utf-8-sig 在沒有 BOM 時行為與 utf-8 相同。

    無法解碼的位元組以替代字元取代而不是中止：log 常混進裝置吐出來的原始
    位元組，為了那幾個位元組讓整份 log 讀不到，使用者看到的會是「這份 log
    壞了」，而他要的那幾個欄位其實好端端地在前三十行。

    換行一律交給 Python 的 universal newlines 處理，所以 Windows 的 CRLF
    與 Unix 的 LF 都不必特別處理。
    """
    if not os.path.isfile(path):
        raise PpsLogNotFound("檔案不存在：%s" % path)

    with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
        text = handle.read()

    doc = parse_text(text, path=path, include_lines=include_lines)

    logger.debug("解析 %s：%d 行，%s，找到 %d 個欄位",
                 path, doc["source"]["line_count"],
                 ("完整" if doc["truncated_at"] is None
                  else "在 %s 中斷" % doc["truncated_at"]),
                 doc["found"])

    return doc
