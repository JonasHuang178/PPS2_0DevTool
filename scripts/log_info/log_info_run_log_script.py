#!/usr/bin/env python3
"""Log Info —— 對**一份** log 執行使用者自己寫的 Log Script。

    python log_info_run_log_script.py --help
    python log_info_run_log_script.py --dump-config > run.json
    python log_info_run_log_script.py --request run.json

清單上任一份 log 按右鍵 → Execute Log Script → 選一個腳本。腳本回傳的字串
直接顯示在結果視窗裡。

機制與報告樣式同一套（見 `report_common`）：一個資料夾就是一個腳本，資料夾
名稱就是選單上顯示的名稱，沒有另一份註冊表要維護。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))

import script_io
import log_info
from log_info import export_document
from log_info import report_common
from script_utils import logger

REQUEST_VERSION = "2.0.0"
ACTION          = "run_log_script"
DESCRIPTION     = "對一份 log 執行指定的 Log Script，回傳它產出的文字"


def main():
    req = script_io.parse_request(
        action=ACTION,
        description=DESCRIPTION,
        request_version=REQUEST_VERSION,

        config=[
            # 腳本要連 Jira / GitLab 時用得到。全部選填 —— 沒設定就是沒有
            # 那些服務，腳本該照樣跑得動。
            script_io.cfg("Jira_Server_URL", help="Jira 伺服器位址"),
            script_io.cfg("Jira_Access_Token", help="Jira 存取權杖"),
            script_io.cfg("Jira_Verify_SSL",
                          help="Jira 連線是否驗證憑證，預設驗證"),
            script_io.cfg("Gitlab_Server_URL", help="GitLab 伺服器位址"),
        ],
        params=[
            script_io.arg("script_dir", required=True,
                          help="Log Script 的資料夾完整路徑"),
            script_io.arg("log_path", required=True,
                          help="要處理的那一份 log 的完整路徑"),
        ],
    )

    logger.info("%s %s", log_info.FEATURE_NAME, log_info.FEATURE_VERSION)

    script_dir = req["params"]["script_dir"]
    log_path   = req["params"]["log_path"]

    if not os.path.isdir(script_dir):
        script_io.reply_fail("找不到 Log Script 的資料夾：%s" % script_dir,
                             code="LOG_SCRIPT_NOT_FOUND")
        return
    if not os.path.isfile(log_path):
        script_io.reply_fail("log 檔案不存在：%s" % log_path,
                             code="LOG_FILE_NOT_FOUND")
        return

    script_io.progress("解析 log…")

    # 用和匯出同一份組裝程式：腳本拿到的 `log` 與匯出 JSON 裡的每一筆同形狀，
    # 所以看過那份 JSON 的人就會寫腳本，不必再學第二種結構。
    document, _ok, _failed = export_document.build_document(
        [log_path], req["source_path"])
    entry = document["logs"][0]

    jira, gitlab = report_common.services_from_config(req["config"])

    name = os.path.basename(os.path.normpath(script_dir))

    inputs = {
        "log":         entry,
        "log_path":    log_path,
        "source_path": document["source_path"],
        "jira":        jira,
        "gitlab":      gitlab,
        # 腳本自己的身分。要產檔案的腳本多半要用它組路徑，而從 __file__
        # 回推資料夾名稱是每一支都要寫一次的同一段。
        "script_name": name,
        "script_dir":  script_dir,
    }

    script_io.progress("執行 Log Script…")

    try:
        output = report_common.run_function(report_common.LOG_SCRIPT,
                                            script_dir, inputs)
    except report_common.FunctionError as exc:
        # 使用者自己的腳本出的錯。訊息裡已經指名是哪一個腳本。
        script_io.reply_fail(str(exc), code="LOG_SCRIPT_FAILED")
        return

    script_io.reply(
        message="「%s」執行完成" % name,
        detail=os.path.basename(log_path),
        data={
            "script": name,
            "log_path": log_path,
            "output": output,
        },
    )


if __name__ == "__main__":
    script_io.run(main)
