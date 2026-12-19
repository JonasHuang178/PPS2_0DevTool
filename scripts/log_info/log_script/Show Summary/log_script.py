#!/usr/bin/env python3
"""Log Script：Show Summary。

把一份 log 的重點整理成幾行字，顯示在結果視窗裡。

**這一支同時是範本** —— 要做自己的處理，複製這個資料夾改名，改 `run()` 就好。
資料夾名稱就是右鍵選單上顯示的名稱。

`inputs` 的鍵：

    log          那一份 log 的解析結果（和 Export JSON 裡的每一筆同形狀）
    log_path     那一份 log 的完整路徑
    source_path  來源資料夾
    jira         查 Jira 用的小物件（沒設定時 search() 回空清單）
    gitlab       組 GitLab 連結用的小物件

回傳一段**非空的字串**，工具會把它顯示在結果視窗裡。回傳別的型別或空字串
會被擋下來並指名是哪一個腳本 —— 不擋的話，使用者只會看到一個空白的視窗，
分不出是「腳本沒做事」還是「工具壞了」。
"""

import os

# 要顯示哪幾列。左邊是標籤，右邊是從 info 裡取值的路徑。
#
# 寫成一張表而不是一行一個 print：增刪、改名、調順序都改這裡，和報告樣式的
# TOTAL_ROWS 同一種寫法。
ROWS = (
    ("Pattern",        ("pattern", "name")),
    ("Category",       ("pattern", "category")),
    ("Version",        ("pattern", "version")),
    ("Author",         ("pattern", "author")),
    ("Result",         ("log", "result")),
    ("Execute Time",   ("log", "execute_time")),
    ("FW Version",     ("device", "version")),
    ("FW Minor",       ("device", "minor")),
    ("Branch",         ("git_pattern", "branch")),
    ("SHA",            ("git_pattern", "sha")),
)

# 取不到值時顯示的字。留空白的話，「這份 log 沒有這一欄」與「這個欄位我忘了
# 填」在畫面上長得一樣。
MISSING = "（無）"

# 階段判定那幾列。pre / main / post 任何一段失敗，值就在這裡看得到。
STAGES = (("Pre", "pre"), ("Main", "main"), ("Post", "post"))


def run(inputs):
    entry = inputs["log"]

    if not entry["parsed"]:
        # 解析不出來不是這個腳本的錯，但也不能假裝有結果。
        return "這份 log 解析不出內容：%s\n%s" % (
            os.path.basename(inputs["log_path"]),
            entry.get("error", {}).get("message", ""))

    info = entry["info"]

    out = [os.path.basename(inputs["log_path"]), ""]

    width = max(len(label) for label, _path in ROWS)
    for label, (group, field) in ROWS:
        out.append("%-*s : %s" % (width, label,
                                  info[group][field] or MISSING))

    out.append("")
    out.append("階段")
    for label, key in STAGES:
        out.append("  %-5s : %s" % (label, info["stage"][key] or MISSING))

    failed = info["stage"]["failed"]
    if failed:
        out.append("  失敗點 : %s" % failed)

    return "\n".join(out)
