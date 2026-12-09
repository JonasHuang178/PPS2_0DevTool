#!/usr/bin/env python3
"""Log Info —— 解析一份 log。

讀出 Pattern / Log / Device / Git 四組資訊，供畫面上的欄位顯示。

    python log_info_parse.py --help
    python log_info_parse.py --dump-config > run.json
    python log_info_parse.py --request run.json
"""

import os
import sys

# 入口腳本放在 scripts/<功能>/ 底下，而 Python 只把「腳本所在目錄」放進
# sys.path —— 少了下面這一行，命令列直接執行時 script_io 與 script_utils
# 都匯不到。Qt 會注入指向 scripts/ 的 PYTHONPATH，但那不能當成前提：
# 命令列與 CI 直接執行時沒有那個環境，而那是本專案明確支援的用法。
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import script_io
import log_info
from script_utils import logger
from script_utils import pps_log_utils

REQUEST_VERSION = "2.0.0"
ACTION          = "parse_log"
DESCRIPTION     = "解析一份 log，取出 Pattern / Log / Device / Git 資訊"


def main():
    req = script_io.parse_request(
        action=ACTION,
        description=DESCRIPTION,
        request_version=REQUEST_VERSION,

        # 這支腳本不需要任何自訂設定鍵。
        config=[],

        params=[
            script_io.arg("log_path", required=True,
                          help="要解析的 log 檔案完整路徑"),
        ],
    )

    # 版號記進診斷：這個功能的產出不會脫離產生它的環境，所以沒有一份報告
    # 可以承載版號 —— console 是唯一看得到它的地方（見 log_info 套件）。
    logger.info("%s %s", log_info.FEATURE_NAME, log_info.FEATURE_VERSION)

    log_path = req["params"]["log_path"]

    logger.info("解析 log：%s", log_path)
    script_io.progress("讀取 log…")

    script_io.progress("解析欄位…")

    # 共用模組以例外回報錯誤（它不能結束行程），由入口腳本決定怎麼呈現。
    # 依**型別**分支，不是比對訊息字串 —— 訊息會改，型別不會。
    try:
        doc = pps_log_utils.parse_file(log_path)
    except pps_log_utils.PpsLogNotFound as exc:
        script_io.reply_fail("log 檔案不存在：%s" % log_path,
                             detail=str(exc),
                             code="LOG_FILE_NOT_FOUND")

    found = doc["found"]

    logger.info("%d 行，%s，找到 %d 個欄位",
                doc["source"]["line_count"],
                ("五段完整" if doc["truncated_at"] is None
                 else "在 %s 中斷" % doc["truncated_at"]),
                found)

    # 一個欄位都沒找到仍然是 PASS，不是 FAIL。
    #
    # 「這份 log 不是這個版面」與「這份 log 壞了」不一樣，而腳本分不出是哪
    # 一種 —— 回 FAIL 會在前者跳出一個錯誤訊息框，但使用者什麼都沒做錯。
    # 畫面上一整排空欄位已經把事實說清楚了，message 再補一句。
    message = ("找到 %d 個欄位" % found) if found else "這份 log 沒有可辨識的欄位"

    # log 在中途斷掉是**事實陳述，不是錯誤**：那代表那次執行沒跑完，而使用者
    # 要看的正是「跑到哪裡斷的」。附在 message 後面，呼叫端不必自己判讀
    # truncated_at 也看得到。
    if doc["truncated_at"] is not None:
        message += "；log 在 %s 中斷" % doc["truncated_at"]

    # 整段沒跑到是另一回事，而且**不是**壞檔案：pre 判定 FAIL 的時候本來就
    # 不會有 main。和中斷共用一句話的話，一份完好的 log 會被說成壞的。
    skipped = doc.get("skipped_sections") or []
    if skipped:
        message += "；%s 整段沒跑到" % "、".join(skipped)

    # 判定與執行時間也附在 message 後面：那是看一份 log 時最先想知道的兩件
    # 事，而 data 要展開才看得到。找不到結果區塊時什麼都不加 —— 這在 log
    # 中斷時是正常的，而 truncated_at 已經說過一次了。
    result = doc["test_result"]
    if result["verdict_text"]:
        message += "；%s" % result["verdict_text"]
        if result["duration"]:
            message += "，執行 %s" % result["duration"]

    # 整份文件原樣回傳：sections（五段的行號範圍與完整與否）、truncated_at、
    # info（畫面上那些欄位）都在裡面。入口腳本不重組結構 —— 多一層重組就多
    # 一個會與共用模組不一致的地方。
    script_io.reply(
        message=message,
        detail="log：%s" % log_path,
        data=doc,
    )


if __name__ == "__main__":
    script_io.run(main)
