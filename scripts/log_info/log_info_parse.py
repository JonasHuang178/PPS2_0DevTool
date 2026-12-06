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
        info, found = pps_log_utils.parse_file(log_path)
    except pps_log_utils.PpsLogNotFound as exc:
        script_io.reply_fail("log 檔案不存在：%s" % log_path,
                             detail=str(exc),
                             code="LOG_FILE_NOT_FOUND")

    logger.info("找到 %d 個欄位", found)

    # 一個欄位都沒找到仍然是 PASS，不是 FAIL。
    #
    # 「這份 log 不是這個版面」與「這份 log 壞了」不一樣，而腳本分不出是哪
    # 一種 —— 回 FAIL 會在前者跳出一個錯誤訊息框，但使用者什麼都沒做錯。
    # 畫面上一整排空欄位已經把事實說清楚了，message 再補一句。
    message = ("找到 %d 個欄位" % found) if found else "這份 log 沒有可辨識的欄位"

    script_io.reply(
        message=message,
        detail="log：%s" % log_path,
        data={
            "schema_version": pps_log_utils.SCHEMA_VERSION,
            "found": found,
            "info": info,
        },
    )


if __name__ == "__main__":
    script_io.run(main)
