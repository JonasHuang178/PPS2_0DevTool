#!/usr/bin/env python3
"""Log Info —— 把清單上的 log 全部解析，匯出成一份 JSON。

    python log_info_export.py --help
    python log_info_export.py --dump-config > run.json
    python log_info_export.py --request run.json

匯出的是**畫面右側那幾組欄位**（`info`），一份 log 一個元素。要匯出哪幾份
由呼叫端給（`log_paths`），不是這支腳本自己去掃目錄 —— 畫面上看到的那一份
清單才是使用者要的那一份。中間重新掃一次的話，檔案在這期間增減，匯出的內容
就和他看著的畫面不一樣，而他不會知道。
"""

import json
import os
import sys

# 入口腳本放在 scripts/<功能>/ 底下，而 Python 只把「腳本所在目錄」放進
# sys.path —— 少了下面這一行，命令列直接執行時 script_io 與 script_utils
# 都匯不到。Qt 會注入指向 scripts/ 的 PYTHONPATH，但那不能當成前提：
# 命令列與 CI 直接執行時沒有那個環境，而那是本專案明確支援的用法。
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import script_io
import log_info
from log_info import export_document
from script_utils import logger

REQUEST_VERSION = "2.0.0"
ACTION          = "export_json"
DESCRIPTION     = "把清單上的 log 全部解析，匯出成一份 JSON"


def main():
    req = script_io.parse_request(
        action=ACTION,
        description=DESCRIPTION,
        request_version=REQUEST_VERSION,

        config=[],
        params=[
            script_io.arg("out_path", required=True,
                          help="匯出的 JSON 要寫到哪裡（完整路徑）"),
            script_io.arg("log_paths", type=list, default=[],
                          help="要匯出的 log 完整路徑清單，順序即畫面上的順序"),
        ],
    )

    logger.info("%s %s", log_info.FEATURE_NAME, log_info.FEATURE_VERSION)

    out_path    = req["params"]["out_path"]
    log_paths   = req["params"]["log_paths"]
    source_path = req["source_path"]

    if not log_paths:
        # 空清單是失敗而不是寫一份空檔案：使用者按下匯出是為了拿到內容，
        # 寫一份 logs 為空的檔案給他，他要到打開檔案才知道這一次白做了。
        script_io.reply_fail("沒有可匯出的 log", code="EXPORT_NO_LOGS")

    logger.info("匯出 %d 份 log → %s", len(log_paths), out_path)
    script_io.progress("解析 log…")

    document, ok, failed = export_document.build_document(
        log_paths, source_path)

    script_io.progress("寫入 JSON…")
    try:
        with open(out_path, "w", encoding="utf-8") as handle:
            json.dump(document, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except OSError as exc:
        # 寫檔失敗是真的失敗（目錄不存在、沒有權限、磁碟滿了），和「某一份
        # log 解析不出來」不同 —— 後者仍然產出一份檔案。
        script_io.reply_fail("寫入 JSON 失敗：%s" % out_path,
                             detail=str(exc), code="EXPORT_WRITE_FAILED")

    message = "匯出 %d 份 log" % len(log_paths)
    if failed:
        # 有幾份解析不出來仍然是 PASS：檔案已經產出，而且那幾份就在裡面
        # （parsed 為 false）。回 FAIL 會讓使用者以為沒有檔案。
        message += "（其中 %d 份解析不出內容）" % failed

    logger.info("%s，寫入 %s", message, out_path)

    script_io.reply(
        message=message,
        detail="匯出檔案：%s" % out_path,
        data={
            "out_path":  out_path,
            "log_count": len(log_paths),
            "parsed":    ok,
            "failed":    failed,
        },
    )


if __name__ == "__main__":
    script_io.run(main)
