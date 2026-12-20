#!/usr/bin/env python3
"""Log Info —— 對**一份** log 執行使用者自己寫的 Log Script。

    python log_info_run_log_script.py --help
    python log_info_run_log_script.py --dump-config > run.json
    python log_info_run_log_script.py --request run.json

清單上任一份 log 按右鍵 → Execute Log Script → 跳出腳本清單 → 選一個。
腳本回傳的字串直接顯示在結果視窗裡。

**一支 .py 就是一個腳本**，放在 `scripts/log_info/log_script/` 底下（可以再
分一層子資料夾分類）。檔名就是清單上顯示的名稱，沒有另一份註冊表要維護 ——
多一份註冊表就多一個「檔案加了但沒出現」的失敗方式，而那種失敗沒有任何
錯誤訊息。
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

# 腳本放在哪裡。算「相對路徑」時要用到。
LOG_SCRIPT_DIR = "log_script"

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
            script_io.arg("script_path", required=True,
                          help="要執行的那一支 .py 的完整路徑"),
            script_io.arg("log_path", required=True,
                          help="要處理的那一份 log 的完整路徑"),
        ],
    )

    logger.info("%s %s", log_info.FEATURE_NAME, log_info.FEATURE_VERSION)

    script_path = req["params"]["script_path"]
    log_path    = req["params"]["log_path"]

    if not os.path.isfile(script_path):
        script_io.reply_fail("找不到 Log Script：%s" % script_path,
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

    # 腳本的名字就是檔名去掉 .py。放在子資料夾裡的話，另外給一個帶著那一層
    # 的相對路徑 —— 兩個子資料夾裡可以有同名的腳本，只用檔名的話它們的產出
    # 會寫進同一個地方。
    name = os.path.splitext(os.path.basename(script_path))[0]
    relative = _relative_name(script_path) or name

    inputs = {
        "log":         entry,
        "log_path":    log_path,
        "source_path": document["source_path"],
        "jira":        jira,
        "gitlab":      gitlab,
        # 腳本自己的身分。要產檔案的腳本多半要用它組路徑，而從 __file__
        # 回推資料夾名稱是每一支都要寫一次的同一段。
        "script_name":    name,
        "script_relpath": relative,
        "script_path":    script_path,
    }

    script_io.progress("執行 Log Script…")

    try:
        output = report_common.run_function(report_common.LOG_SCRIPT,
                                            script_path, inputs)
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


def _relative_name(script_path):
    """腳本相對於 log_script/ 的路徑，去掉副檔名；不在那底下時回空字串。

        scripts/log_info/log_script/VUC_Validation/parsing_ICV.py
        -> "VUC_Validation/parsing_ICV"

    分隔符號一律用 `/`，Windows 上也是 —— 它會被拿去組輸出資料夾的版型
    字串，而那個字串是人寫的，不該因為作業系統而要寫成兩種。
    """
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        LOG_SCRIPT_DIR)
    try:
        relative = os.path.relpath(os.path.abspath(script_path), root)
    except ValueError:
        return ""           # Windows：兩邊在不同的磁碟機上

    if relative.startswith(os.pardir):
        return ""           # 不在 log_script/ 底下（命令列直接指定的）

    return os.path.splitext(relative)[0].replace(os.sep, "/")


if __name__ == "__main__":
    script_io.run(main)
