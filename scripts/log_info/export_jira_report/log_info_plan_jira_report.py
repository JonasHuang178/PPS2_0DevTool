#!/usr/bin/env python3
"""Log Info —— Export Jira Report 的前置規劃。

    python log_info_plan_jira_report.py --help
    python log_info_plan_jira_report.py --dump-config > run.json
    python log_info_plan_jira_report.py --request run.json

勾了 `Save as .7z` 時，存檔對話框要帶一個預設檔名，而那個檔名裡有機種版本
—— 版本只有解析過才知道。存檔對話框必須在開工之前出現（使用者按下 Export
的反應就是它），所以「算檔名」被切成這一支先跑。

順便在這裡做**機種版本一致性檢查**：一次匯出裡混進了兩種 Version / Minor
的時候，在使用者選存檔位置之前就失敗，而不是讓他選完路徑、等打包跑完才說
不行。
"""

import os
import sys

# 入口腳本在 scripts/<功能>/<子機制>/ 之下，比別的功能多一層 —— 要往上三層
# 才是 scripts/。少了這一行，命令列直接執行時 script_io 與 log_info 都匯不到。
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

import script_io
import log_info
from log_info import export_document
from log_info import jira_report
from script_utils import logger

REQUEST_VERSION = "2.0.0"
ACTION          = "plan_jira_report"
DESCRIPTION     = "算出 Jira 報告壓縮檔的建議檔名，並檢查機種版本是否一致"


def main():
    req = script_io.parse_request(
        action=ACTION,
        description=DESCRIPTION,
        request_version=REQUEST_VERSION,

        config=[],
        params=[
            script_io.arg("function_name", required=True,
                          help="Jira Report Function 的名稱（資料夾名稱）"),
            script_io.arg("log_paths", type=list, default=[],
                          help="清單上的 log 完整路徑，順序即畫面上的順序"),
            script_io.arg("only_failed", type=bool, default=False,
                          help="只收判定為 Fail 的 log"),
        ],
    )

    logger.info("%s %s", log_info.FEATURE_NAME, log_info.FEATURE_VERSION)

    log_paths     = req["params"]["log_paths"]
    function_name = req["params"]["function_name"]
    only_failed   = req["params"]["only_failed"]
    source_path   = req["source_path"]

    if not log_paths:
        script_io.reply_fail("沒有可匯出的 log", code="JIRA_NO_LOGS")

    script_io.progress("解析 log…")

    try:
        document, version, minor, dropped = jira_report.prepare(
            log_paths, source_path, only_failed)
    except export_document.DeviceMismatch as exc:
        # 一次匯出的 log 預期全部來自同一個機種版本。不一致時直接失敗，不挑
        # 一個寫進檔名 —— 拿到這包的人會以為整包都是那個版本，而沒有任何地方
        # 會告訴他不是。
        script_io.reply_fail(
            "清單上的 log 機種版本不一致，無法匯出成一包",
            detail="出現了這幾組：%s" % exc,
            code="JIRA_DEVICE_MISMATCH")

    if not document["log_count"]:
        # 勾了「只要失敗的」但整串都是 Pass。這是失敗而不是產一份空報告：
        # 空的表格貼進 Jira 比沒有報告更難看懂。
        script_io.reply_fail(
            "沒有判定為 Fail 的 log（清單上 %d 份全部不是 Fail）" % dropped,
            code="JIRA_NO_FAILED_LOGS")

    suggested = jira_report.suggest_archive_name(function_name, version, minor)

    logger.info("建議檔名：%s", suggested)

    script_io.reply(
        message="建議檔名：%s" % suggested,
        data={
            "suggested_name": suggested,
            "log_count":      document["log_count"],
            "dropped":        dropped,
            "version":        version,
            "minor":          minor,
        },
    )


if __name__ == "__main__":
    script_io.run(main)
