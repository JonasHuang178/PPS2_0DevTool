#!/usr/bin/env python3
"""Log Info —— 產生 Confluence 報告，必要時連 log 一起打包成 .7z。

    python log_info_export_confluence_report.py --help
    python log_info_export_confluence_report.py --dump-config > run.json
    python log_info_export_confluence_report.py --request run.json

做三件事：

    1. 把清單上的 log 全部解析成一份匯出文件（和 Export JSON 同一份形狀）
    2. 交給使用者選的 Confluence Report Function，拿回一段可以貼進 Confluence 的 HTML
    3. `archive_path` 非空時，把那幾份 log 與一份 JSON 打成一包 .7z

為什麼這裡要重新解析一次（規劃那一支已經解析過）：那一支只是為了算檔名，
而兩支腳本是兩次獨立的執行 —— 把解析結果在兩次之間傳遞的話，傳遞的格式就
成了第三種形狀，而它和匯出文件不一致的那一天不會有任何錯誤訊息。解析是純
函式，重跑一次得到的是同一份結果。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

import script_io
import log_info
from log_info import export_document
from log_info import report_common
from script_utils import logger

REQUEST_VERSION = "2.0.0"
ACTION          = "export_confluence_report"
DESCRIPTION     = "產生 Confluence 報告 HTML，必要時連 log 一起打包成 .7z"


def main():
    req = script_io.parse_request(
        action=ACTION,
        description=DESCRIPTION,
        request_version=REQUEST_VERSION,

        config=[
            # 7z 的位置是**部署**的事（每台機器裝在哪裡不一樣），所以在設定檔
            # 裡，不是參數。沒勾 .7z 的時候用不到它，因此不是 required。
            script_io.cfg("SevenZip_Exe_Path",
                          help="7z 執行檔的完整路徑；只有要打包時才會用到"),

            # 報告樣式要連到 Jira 與 GitLab 時用得到。全部選填 —— 沒設定就是
            # 報告裡沒有那些連結，報告本身照樣產得出來。
            script_io.cfg("Jira_Server_URL", help="Jira 伺服器位址"),
            script_io.cfg("Jira_Access_Token", help="Jira 存取權杖"),
            script_io.cfg("Jira_Verify_SSL",
                          help="Jira 連線是否驗證憑證，預設驗證"),
            # 專案路徑不在這裡 —— 那是使用者在畫面上填的
            # （inputs["gitlab_repo_path"]）。
            script_io.cfg("Gitlab_Server_URL", help="GitLab 伺服器位址"),
        ],
        params=[
            script_io.arg("function_dir", required=True,
                          help="Confluence Report Function 的資料夾完整路徑"),
            script_io.arg("log_paths", type=list, default=[],
                          help="清單上的 log 完整路徑，順序即畫面上的順序"),
            script_io.arg("only_failed", type=bool, default=False,
                          help="只收判定為 Fail 的 log"),
            script_io.arg("archive_path", default="",
                          help="要寫出的 .7z 完整路徑；空字串代表不打包"),
            # 畫面上 Gitlab Repo Path 那一格。log 裡只記了 branch 與 SHA，
            # 沒記它們屬於哪一個 repo，所以這個值只能由人給。
            script_io.arg("gitlab_repo_path", default="",
                          help="GitLab 專案路徑（群組/專案），空的代表不產生連結"),
        ],
    )

    logger.info("%s %s", log_info.FEATURE_NAME, log_info.FEATURE_VERSION)

    log_paths    = req["params"]["log_paths"]
    function_dir = req["params"]["function_dir"]
    only_failed  = req["params"]["only_failed"]
    archive_path = req["params"]["archive_path"]
    source_path  = req["source_path"]
    seven_zip    = req["config"].get("SevenZip_Exe_Path", "")

    if not log_paths:
        script_io.reply_fail("沒有可匯出的 log", code="CONFLUENCE_NO_LOGS")
    if not os.path.isdir(function_dir):
        script_io.reply_fail("Confluence Report Function 資料夾不存在：%s" % function_dir,
                             code="CONFLUENCE_FUNCTION_NOT_FOUND")

    script_io.progress("解析 log…")

    try:
        document, version, minor, dropped = report_common.prepare(
            log_paths, source_path, only_failed)
    except export_document.DeviceMismatch as exc:
        # 和規劃那一支同一個檢查。重複檢查而不是信任前一支：沒勾 .7z 的時候
        # 根本不會跑那一支，而那一次的報告同樣不該混進兩個機種版本。
        script_io.reply_fail(
            "清單上的 log 機種版本不一致，無法匯出成一份報告",
            detail="出現了這幾組：%s" % exc,
            code="CONFLUENCE_DEVICE_MISMATCH")

    if not document["log_count"]:
        script_io.reply_fail(
            "沒有判定為 Fail 的 log（清單上 %d 份全部不是 Fail）" % dropped,
            code="CONFLUENCE_NO_FAILED_LOGS")

    # 給樣式的 export_confluence_report.py 的輸入。log_paths 跟著篩選後的那幾份走，順序與
    # document["logs"] 相同 —— 擴充腳本想自己開檔時，index 對得上。
    #
    # 兩個服務物件由這裡建好再交出去：伺服器位址與權杖留在工具這一側，擴充
    # 腳本只出一句 JQL（見 report_common 的模組說明）。
    jira, gitlab = report_common.services_from_config(req["config"])

    inputs = {
        "export": document,
        "log_paths": [os.path.join(document["source_path"],
                                   entry["file"]["path"])
                      for entry in document["logs"]],
        "jira": jira,
        "gitlab": gitlab,
        "gitlab_repo_path": req["params"]["gitlab_repo_path"],
        # 樣式要知道手上這幾份是不是篩過的：只收 FAIL 的時候，任何「通過率」
        # 都只是這幾份的通過率，而讀報告的人會以為那是整輪的。
        "only_failed": only_failed,
    }

    script_io.progress("產生報告…")

    try:
        html = report_common.run_function(report_common.CONFLUENCE, function_dir,
                                   inputs)
    except report_common.FunctionError as exc:
        # 使用者自己的腳本出的錯。訊息裡已經指名是哪一個 function，這裡不再
        # 包一層「匯出失敗」—— 那只會把真正的原因推到第二行。
        script_io.reply_fail(str(exc), code="CONFLUENCE_FUNCTION_FAILED")

    packed = 0
    if archive_path:
        script_io.progress("打包 .7z…")
        try:
            packed = report_common.build_archive(archive_path, document, seven_zip)
        except report_common.ArchiveError as exc:
            # HTML 已經產出來了，但這裡仍然回 FAIL：使用者勾了 .7z，他要的是
            # 「報告 + 壓縮包」。回 PASS 只給報告的話，他要到找不到那個檔案
            # 才會發現，而那時候他已經把報告貼出去了。
            script_io.reply_fail("打包失敗：%s" % exc,
                                 code="CONFLUENCE_ARCHIVE_FAILED")

    message = "產生報告，涵蓋 %d 份 log" % document["log_count"]
    if dropped:
        message += "（只收失敗的，剔掉 %d 份）" % dropped
    if archive_path:
        message += "，已打包 %d 份" % packed

    logger.info("%s", message)

    script_io.reply(
        message=message,
        detail=("壓縮檔：%s" % archive_path) if archive_path else "",
        data={
            "html":         html,
            # 同一份內容的另一種包裝：直接送進 Confluence 頁面用的 storage
            # format（HTML 巨集 + CDATA）。畫面上要的是 html，之後的自動上傳
            # 要的是這一個 —— 兩個都從同一份產出包出來，不會對不上。
            "storage":      report_common.confluence_storage(html),
            "log_count":    document["log_count"],
            "dropped":      dropped,
            "archive_path": archive_path,
            "packed":       packed,
            "version":      version,
            "minor":        minor,
        },
    )


if __name__ == "__main__":
    script_io.run(main)
