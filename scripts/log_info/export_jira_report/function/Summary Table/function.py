#!/usr/bin/env python3
"""Jira Report Function：Summary Table。

一份 log 一列，欄位是「追一個 Jira issue 時會想先看到的那幾項」：哪一份、
哪一台機器、什麼版本、過沒過、跑多久。

刻意不放 Chip ID 與 Serial Number：那兩項很長，貼進 Jira 之後整張表會被撐
到要橫向捲動，而它們在「看一眼這批跑得怎麼樣」這件事上派不上用場。要那些的
人有壓縮包裡的 JSON。
"""

# 表頭與取值的位置寫在同一份資料裡。分成兩份（一份表頭、一份取值）的話，
# 中間插一欄只改了其中一邊，整張表就會從那一欄開始錯開一格。
COLUMNS = (
    ("Log",        lambda entry, info: entry["file"]["path"]),
    ("Result",     lambda entry, info: info["log"]["result"]),
    ("Device",     lambda entry, info: info["device"]["name"]),
    ("Capacity",   lambda entry, info: info["device"]["capacity"]),
    ("Version",    lambda entry, info: info["device"]["version"]),
    ("Minor",      lambda entry, info: info["device"]["minor"]),
    ("Pattern",    lambda entry, info: info["pattern"]["version"]),
    ("Author",     lambda entry, info: info["pattern"]["author"]),
    ("Spent Time", lambda entry, info: info["log"]["execute_time"]),
)

# 解析不出內容的那幾份用這個字串，而不是留空白 —— 空白格看起來像是「這份
# log 沒有這一項」，而事實是「這份 log 整份讀不出來」。
UNPARSED = "（無法解析）"


def build_report(inputs):
    document = inputs["export"]

    lines = ["<table>", "<tbody>", "<tr>"]
    for title, _ in COLUMNS:
        lines.append("<th>%s</th>" % _escape(title))
    lines.append("</tr>")

    for entry in document["logs"]:
        info = entry["info"]
        lines.append("<tr>")
        for index, (_, pick) in enumerate(COLUMNS):
            if not entry["parsed"]:
                # 第一欄仍然放檔名：那是使用者唯一能用來指認「是哪一份」的
                # 東西，而讀不出來的那一份正是他最想去看的那一份。
                value = entry["file"]["path"] if index == 0 else UNPARSED
            else:
                value = pick(entry, info)
            lines.append("<td>%s</td>" % _escape(value))
        lines.append("</tr>")

    lines.append("</tbody>")
    lines.append("</table>")
    return "".join(lines)


def _escape(value):
    """HTML 轉義。

    log 裡的值是從別人的機器上讀出來的文字，不是我們寫的常數 —— 裡面出現
    `<` 的那一天，整張表會從那一格開始變成一團亂碼，而原因完全看不出來。
    """
    return (str(value or "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;"))
