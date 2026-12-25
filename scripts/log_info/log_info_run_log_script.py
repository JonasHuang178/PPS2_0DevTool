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
            script_io.arg("log_paths", type=list, default=[],
                          help="要處理的那幾份 log 的完整路徑，清單上的順序"),
            # 舊名字留著：腳本和執行檔是分開複製的，新腳本配到舊版 Qt 的時候
            # 不該整個不能用。兩個都給以 log_paths 為準。
            script_io.arg("log_path", default="",
                          help="單一份 log（舊版 Qt 用的名字）"),
        ],
    )

    logger.info("%s %s", log_info.FEATURE_NAME, log_info.FEATURE_VERSION)

    script_path = req["params"]["script_path"]
    log_paths   = list(req["params"]["log_paths"])
    if not log_paths and req["params"]["log_path"]:
        log_paths = [req["params"]["log_path"]]

    if not os.path.isfile(script_path):
        script_io.reply_fail("找不到 Log Script：%s" % script_path,
                             code="LOG_SCRIPT_NOT_FOUND")
        return
    if not log_paths:
        script_io.reply_fail("沒有指定要處理哪一份 log",
                             code="LOG_FILE_NOT_FOUND")
        return

    missing = [one for one in log_paths if not os.path.isfile(one)]
    if missing:
        script_io.reply_fail("log 檔案不存在：%s" % "、".join(missing),
                             code="LOG_FILE_NOT_FOUND")
        return

    script_io.progress("解析 log…")

    # 用和匯出同一份組裝程式：腳本拿到的 `log` 與匯出 JSON 裡的每一筆同形狀，
    # 所以看過那份 JSON 的人就會寫腳本，不必再學第二種結構。
    #
    # **一次解析整批**，不是一份叫一次 —— 那一支本來就收一串路徑，而解析是
    # 這條路上最花時間的一段。
    document, _ok, _failed = export_document.build_document(
        log_paths, req["source_path"])

    jira, gitlab = report_common.services_from_config(req["config"])

    # 腳本的名字就是檔名去掉 .py。放在子資料夾裡的話，另外給一個帶著那一層
    # 的相對路徑 —— 兩個子資料夾裡可以有同名的腳本，只用檔名的話它們的產出
    # 會寫進同一個地方。
    name = os.path.splitext(os.path.basename(script_path))[0]
    relative = _relative_name(script_path) or name

    total = len(log_paths)
    sections = []
    failures = []

    for number, entry in enumerate(document["logs"], start=1):
        # entry["file"] 是 {"name", "path"}（path 是相對於來源資料夾的），
        # 而腳本要的是完整路徑 —— 用當初送進來的那一個，順序一樣。
        log_path = log_paths[number - 1]
        label = (entry.get("file") or {}).get("name") \
            or os.path.basename(log_path)

        if total > 1:
            script_io.progress("第 %d/%d 份：%s" % (number, total, label))
        else:
            script_io.progress("執行 Log Script…")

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

        try:
            output = report_common.run_function(report_common.LOG_SCRIPT,
                                                script_path, inputs)
        except report_common.FunctionError as exc:
            # **一份爆掉不拖垮整批。** 跑到第 6 份才壞的時候，前 5 份的產出
            # 已經在磁碟上了，整個回 FAIL 會讓人以為一個都沒成。
            logger.error("%s：%s", label, exc)
            failures.append((label, str(exc)))
            output = None

        if total > 1:
            head = "── %s" % label
            sections.append("%s\n%s" % (head, output if output is not None
                                         else "（失敗）%s" % failures[-1][1]))
        elif output is not None:
            sections.append(output)

    if failures and len(failures) == total:
        # 全部都失敗才算這一次失敗 —— 那通常是腳本本身的問題，不是某一份 log。
        script_io.reply_fail(
            "「%s」%s失敗：%s"
            % (name,
               ("對 %d 份 log 全部" % total) if total > 1 else "",
               failures[0][1]),
            code="LOG_SCRIPT_FAILED")
        return

    summary = []
    if total > 1:
        summary.append("共 %d 份：%d 份完成、%d 份失敗"
                       % (total, total - len(failures), len(failures)))
        for label, reason in failures:
            summary.append("  ✗ %s：%s" % (label, reason))
        summary.append("")

    output = "\n".join(summary + sections)

    script_io.reply(
        message="「%s」%s執行完成"
                % (name, ("對 %d 份 log " % total) if total > 1 else ""),
        detail=("%d 份" % total) if total > 1
               else os.path.basename(log_paths[0]),
        data={
            "script": name,
            "log_paths": log_paths,
            # 舊名字留著給只看單一份的呼叫端。
            "log_path": log_paths[0],
            "failed": [label for label, _reason in failures],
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
