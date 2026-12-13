#!/usr/bin/env python3
"""Jira Report Function：Normal。

產出兩段接在一起的 HTML，貼進 Jira 的描述欄：

    Total Info   一張兩欄表：Tool branch / Tool SHA / FW Package Version /
                 Total Execution Time，上面一個日期標題
    Tab Info     jeditor 分頁，一個 category 一個分頁，每個分頁一張表
                 （# / Pattern / Version / Execution Time / Result / Comment），
                 最後一列是那個 category 的總執行時間

**一次匯出的 log 必須來自同一個韌體與同一份 binary**：Device Info 的
Version / Minor 與 Git Info 的 branch / SHA 全部一樣。不一樣就拋出例外
（工具會跳錯誤訊息框）—— Total Info 那張表只寫得下一組值，挑其中一組等於
對讀報告的人說謊。

category 不列入比對：那正是用來分頁的欄位，各份不同才有分頁可言。

解析不出內容的 log 也是錯誤，不是略過 —— 它沒有 category 可以歸、沒有時間
可以加總，默默跳過的話報告會少一列，而少的是哪一份沒有任何地方說得出來。
"""

import collections
import datetime
import re

# --- Total Info ------------------------------------------------------------

# 兩欄的寬度，與使用者提供的版型一致。
TOTAL_LABEL_WIDTH = "15%"
TOTAL_VALUE_WIDTH = "85%"
TOTAL_LABEL_BG    = "#ecf0f1"
TOTAL_VALUE_BG    = "#ffffff"

# --- Tab Info --------------------------------------------------------------

# 一欄一個 (標題, 寬度, 對齊)。寬度加起來是 100%。
#
# 寫成同一份資料而不是表頭一份、取值一份：中間插一欄只改了其中一邊，整張表
# 會從那一欄開始錯開一格，而那種錯位在 Jira 上才看得到。
COLUMNS = (
    ("#",              "4%",  "center"),
    ("Pattern",        "42%", "left"),
    ("Version",        "6%",  "center"),
    ("Execution Time", "7%",  "center"),
    ("Result",         "5%",  "center"),
    ("Comment",        "36%", "center"),
)

HEADER_BG = "#f1c40d"
DATA_BG   = "#ffffff"
BLANK_BG  = "#ffffff"

CELL_BORDER = "border-width:0px 1px 1px 0px;"

# 判定的顏色。認不得的判定不上色 —— 上了色等於宣稱我們看得懂它。
RESULT_COLORS = {"PASS": "#16a085", "FAIL": "#c0392b"}

# 沒有判定時顯示的字。解析不出來的 log 在更前面就擋掉了，這裡會遇到的是
# 「log 完整但判定抓不到」。
NO_RESULT = "-"

# 分頁容器的 id。固定字串 —— 同一批 log 重跑兩次得到同一份 HTML，比對兩份
# 報告時才不會每一行都顯示有差異。
TABS_ID = "BQrbVSzm"


def build_report(inputs):
    document = inputs["export"]

    logs = document["logs"]
    if not logs:
        raise ValueError("沒有 log 可以整理")

    unparsed = [entry["file"]["path"] for entry in logs if not entry["parsed"]]
    if unparsed:
        raise ValueError("這幾份 log 解析不出內容，無法整理進報告：%s"
                         % "、".join(unparsed))

    branch, sha, fw_version = _common_identity(logs)

    total_seconds = sum(_seconds_of(entry) for entry in logs)

    parts = [_total_info(branch, sha, fw_version, total_seconds),
             _tab_info(logs)]
    return "".join(parts)


# ---------------------------------------------------------------------------
# 一致性
# ---------------------------------------------------------------------------

# Device Info 只比這兩欄 —— Total Info 上寫的就是 Version-Minor。Serial
# Number 與 Chip ID 不比：同一批測試換過硬碟是正常的，比了只會擋下正常的匯出。
DEVICE_KEYS = ("version", "minor")

# Git Info 只比這兩個 —— category 是拿來分頁的，各份不同才有分頁可言。
GIT_KEYS = ("branch", "sha")

LABELS = {
    "name": "Device Name", "capacity": "Capacity", "version": "Version",
    "minor": "Minor", "model_number": "Model Number",
    "serial_number": "Serial Number", "chip_id": "Chip ID",
    "branch": "Branch", "sha": "SHA",
}


def _common_identity(logs):
    """回傳 (branch, sha, FW Package Version)，順便驗全部一樣。"""
    _require_same(logs, "git_pattern", GIT_KEYS)
    _require_same(logs, "device", DEVICE_KEYS)

    first = logs[0]["info"]
    return (first["git_pattern"]["branch"],
            first["git_pattern"]["sha"],
            "%s-%s" % (first["device"]["version"], first["device"]["minor"]))


def _require_same(logs, group, keys):
    """同一個欄位在每一份 log 裡都要是同一個值，否則拋出例外。

    訊息裡列出每一個值各自是哪幾份 log —— 只說「不一致」的話，使用者手上
    二十份 log，得自己一份一份開來比。
    """
    for key in keys:
        seen = collections.OrderedDict()
        for entry in logs:
            value = entry["info"][group][key]
            seen.setdefault(value, []).append(entry["file"]["path"])

        if len(seen) <= 1:
            continue

        detail = "；".join(
            "%s（%s）" % (value or "（空）", "、".join(paths))
            for value, paths in seen.items())
        raise ValueError("每一份 log 的 %s 應該相同，但出現了不同的值：%s"
                         % (LABELS.get(key, key), detail))


# ---------------------------------------------------------------------------
# Total Info
# ---------------------------------------------------------------------------

def _total_info(branch, sha, fw_version, total_seconds):
    # 標題是**產生這份報告的日期**，不是 log 的日期：同一批 log 整理兩次會是
    # 兩份報告，而讀報告的人要知道他看的是哪一次整理的。
    today = datetime.datetime.now().strftime("%Y%m%d")

    rows = [
        ("Tool branch", branch),
        ("Tool SHA", sha),
        ("FW Package Version", fw_version),
        ("Total Execution Time", _spell_duration(total_seconds)),
    ]

    out = ['<p dir="auto"><b style="font-size:24px; text-align:start">'
           '<a id="%s" name="%s"></a>%s</b></p>' % (today, today, today),
           '<table border="1" class="jeditorTable" '
           'style="width:100%; table-layout:fixed;"><tbody>']

    for label, value in rows:
        out.append(
            '<tr>'
            '<td dir="auto" style="background-color:%s; width:%s;">'
            '<b><span style="font-size:11pt;">%s</span></b></td>'
            '<td dir="auto" style="background-color:%s; width:%s;">'
            '<b><span style="font-size:11pt;">%s</span></b></td>'
            '</tr>'
            % (TOTAL_LABEL_BG, TOTAL_LABEL_WIDTH, _escape(label),
               TOTAL_VALUE_BG, TOTAL_VALUE_WIDTH, _escape(value)))

    out.append('</tbody></table>')
    return "".join(out)


# ---------------------------------------------------------------------------
# Tab Info
# ---------------------------------------------------------------------------

def _tab_info(logs):
    # 依 category 分組。組內保持清單原本的順序（那是排序那一步的產出，畫面上
    # 看到的就是那個順序）；分頁本身照名稱排序 —— 分頁列的順序若取決於哪一份
    # log 先出現，同一批 log 換個掃描順序就會換一個排法。
    buckets = {}
    for entry in logs:
        buckets.setdefault(entry["info"]["git_pattern"]["category"],
                           []).append(entry)

    groups = collections.OrderedDict(
        (name, buckets[name]) for name in sorted(buckets, key=_natural_key))

    out = ['<div class="jeditor-tabs" data-id="%s">' % TABS_ID,
           '<div class="tabs-nav">']

    for index, category in enumerate(groups):
        out.append('<div class="%stab-title" draggable="true" name="tab%d">'
                   '%s</div>'
                   % ("active " if index == 0 else "", index,
                      _escape(category or "(no category)")))

    out.append('</div><div class="tabs-data">')

    for index, (category, entries) in enumerate(groups.items()):
        out.append('<div class="%stab-data-panel" name="tab%d">'
                   % ("active " if index == 0 else "", index))
        out.append(_tab_table(entries))
        out.append('</div>')

    out.append('</div></div>')
    return "".join(out)


def _natural_key(name):
    """自然排序用的鍵：`E2T` 排在 `E10T` 之前，且不分大小寫。

    與左側 log 清單同一種排法。純字串排序會把 `E10T` 排到 `E2T` 前面，而
    使用者找分頁是照數字找的。
    """
    return [int(part) if part.isdigit() else part.lower()
            for part in re.split(r"(\d+)", name)]


def _tab_table(entries):
    out = ['<table border="1" class="jeditorTable" '
           'style="border-width: 1px 1px 1px 1px; width:100%;"><tbody>',
           '<tr>']

    for title, width, _align in COLUMNS:
        out.append('<td dir="auto" style="background-color:%s; %s '
                   'text-align:center; width:%s;"><b>%s</b></td>'
                   % (HEADER_BG, CELL_BORDER, width, _escape(title)))
    out.append('</tr>')

    total = 0
    for number, entry in enumerate(entries, 1):
        info = entry["info"]
        seconds = _seconds_of(entry)
        total += seconds

        values = (str(number),
                  info["pattern"]["name"],
                  info["pattern"]["version"],
                  _clock(seconds),
                  _result_cell(info["log"]["result"]),
                  "")

        out.append('<tr>')
        for (_title, width, align), value in zip(COLUMNS, values):
            # Result 那一格已經帶著 <span> 的顏色，不能再轉義一次。
            body = value if value.startswith("<span") else "<b>%s</b>" % _escape(value)
            out.append('<td dir="auto" style="background-color:%s; %s '
                       'text-align:%s; width:%s;">%s</td>'
                       % (DATA_BG, CELL_BORDER, align, width, body))
        out.append('</tr>')

    out.append(_total_row(total))
    out.append('</tbody></table>')
    return "".join(out)


def _total_row(total_seconds):
    """最後一列：只有 Execution Time 那一格有值，其餘留白。

    前兩欄合併成一格（colspan），與使用者提供的版型一致。
    """
    blank = ('<td colspan="2" dir="auto" rowspan="1" '
             'style="background-color:%s; border-color:%s; %s '
             'text-align:left; width:46%%;">&nbsp;</td>'
             % (BLANK_BG, BLANK_BG, CELL_BORDER))

    out = ['<tr>', blank]
    for index, (_title, width, _align) in enumerate(COLUMNS):
        if index < 2:
            continue        # 已經被上面那一格的 colspan 蓋掉
        body = ("<b>%s</b>" % _clock(total_seconds)
                if _title == "Execution Time" else "&nbsp;")
        out.append('<td dir="auto" style="background-color:%s; '
                   'border-color:%s; %s text-align:left; width:%s;">%s</td>'
                   % (BLANK_BG, BLANK_BG, CELL_BORDER, width, body))
    out.append('</tr>')
    return "".join(out)


def _result_cell(result):
    color = RESULT_COLORS.get(result)
    if not color:
        return "<b>%s</b>" % _escape(result or NO_RESULT)
    return ('<span style="color:%s;"><b>%s</b></span>'
            % (color, _escape(result)))


# ---------------------------------------------------------------------------
# 時間
# ---------------------------------------------------------------------------

_CLOCK_RE = re.compile(r"^\s*(\d+):(\d{1,2}):(\d{1,2})\s*$")


def _seconds_of(entry):
    """一份 log 的執行時間，單位秒。解析不出來算 0。

    算 0 而不是整份報告失敗：那一份的 Execution Time 欄位會顯示 0000:00:00，
    使用者看得到是哪一份沒有時間，而其餘十九份的報告照樣產得出來。
    """
    match = _CLOCK_RE.match(entry["info"]["log"]["execute_time"] or "")
    if not match:
        return 0
    hours, minutes, seconds = (int(part) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def _clock(seconds):
    """`0000:05:58` —— 小時補到四位。

    四位而不是兩位：一輪跑上幾天的情況存在，而兩位數的 99 小時之後會變成
    三位，整欄的寬度跟著跳。
    """
    return "%04d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60,
                               seconds % 60)


def _spell_duration(seconds):
    """`2 Hours 27 Minutes 30 Seconds`。

    前面是 0 的單位省略（`27 Minutes 30 Seconds`、`30 Seconds`）—— 跑了半分鐘
    的那一次寫成「0 Hours 0 Minutes 30 Seconds」，要讀三個數字才知道是半分鐘。
    中間的 0 不省略：`2 Hours 0 Minutes 30 Seconds` 省掉中間那一段會變成
    「2 Hours 30 Seconds」，一眼看過去像是兩個半小時。
    """
    units = ((seconds // 3600, "Hours"),
             (seconds // 60 % 60, "Minutes"),
             (seconds % 60, "Seconds"))

    parts = []
    for value, label in units:
        if not parts and value == 0 and label != "Seconds":
            continue        # 還沒開始，而且不是最後一個單位
        parts.append("%d %s" % (value, label))
    return " ".join(parts)


def _escape(value):
    """HTML 轉義。

    log 裡的值是從別人的機器上讀出來的文字，不是我們寫的常數 —— 裡面出現
    `<` 的那一天，整張表會從那一格開始變成一團亂碼，而原因完全看不出來。
    """
    return (str(value or "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;"))
