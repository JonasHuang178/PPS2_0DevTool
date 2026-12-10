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

import collections
import datetime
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
from script_utils import logger
from script_utils import pps_log_utils

REQUEST_VERSION = "2.0.0"
ACTION          = "export_json"
DESCRIPTION     = "把清單上的 log 全部解析，匯出成一份 JSON"


def _relative_path(path, base):
    """回傳 path 相對於 base 的寫法；不在 base 底下時回傳原本的絕對路徑。

    相對路徑讓同一份匯出在別台機器上仍然讀得懂 —— log 的絕對路徑裡通常有
    使用者名稱或磁碟機代號，換一台就對不上。基準點是 `source_path`，它以
    絕對路徑留在檔案的最上層：**一個絕對的錨點，其餘全部相對於它**。沒有
    那個錨點的話，相對路徑相對於什麼就只能用猜的。

    不在 base 底下時原樣保留絕對路徑，而不是硬湊出一串 `..\\..\\`：
    Windows 上跨磁碟機根本沒有相對路徑可言（relpath 會拋例外），而一串
    `..` 在閱讀時也沒有比絕對路徑好懂。這種情況只有命令列呼叫才會發生，
    畫面上的清單一定來自 source_path 那一層。
    """
    if not base:
        return path
    try:
        relative = os.path.relpath(path, base)
    except ValueError:
        # Windows：兩邊在不同的磁碟機上。
        return path
    if relative.startswith(os.pardir):
        return path
    return relative


def _export_entry(path, base):
    """把一份 log 轉成匯出文件裡的一個元素。

    解析失敗的 log **仍然留在陣列裡**，`parsed` 為 false 並附上原因 ——
    直接跳過的話，「清單 6 份、檔案裡 5 筆」沒有任何地方說得出少的是哪一份。
    `info` 給一份空殼而不是省略，讀的人才能無條件走
    `logs[i]["info"]["device"]["name"]`。
    """
    entry = collections.OrderedDict()
    entry["file"] = collections.OrderedDict((
        ("name", os.path.basename(path)),
        ("path", _relative_path(path, base)),
    ))

    try:
        doc = pps_log_utils.parse_file(path)
    except pps_log_utils.PpsLogError as exc:
        logger.warn("略過 %s：%s", path, exc)
        entry["parsed"] = False
        entry["error"] = collections.OrderedDict((
            ("code", "LOG_PARSE_FAILED"),
            ("message", str(exc)),
        ))
        entry["found"] = 0
        entry["info"] = pps_log_utils.empty_info()
        return entry, False

    entry["parsed"] = True
    entry["found"] = doc["found"]
    entry["info"] = doc["info"]
    return entry, True


def build_document(log_paths, source_path):
    """組出整份匯出文件，回傳 (文件, 成功幾份, 失敗幾份)。

    `logs` 是**陣列**不是以檔名當鍵的物件：檔名會重複（不同目錄的同名 log），
    當鍵會默默蓋掉其中一份 —— 匯出 6 份得到 5 筆，而檔案裡看不出少了誰。
    陣列同時保住清單的順序，那個順序是排序那一步的產出。
    """
    logs = []
    ok = 0
    for path in log_paths:
        entry, parsed = _export_entry(path, source_path)
        logs.append(entry)
        if parsed:
            ok += 1

    document = collections.OrderedDict()
    # 這份檔案自己的版號，與解析結構的版號是兩回事：前者是「匯出長什麼樣」，
    # 後者是「每一筆的 info 長什麼樣」。混成一個的話，改了其中一邊，讀的人
    # 無從判斷另一邊有沒有跟著變。
    document["schema_version"] = log_info.EXPORT_SCHEMA_VERSION
    document["exported_at"] = _now_iso()
    document["tool"] = collections.OrderedDict((
        # 工具身分由環境變數傳進來（見 script_io.parse_request）。命令列直接
        # 執行時沒有這兩個變數，所以不能當成前提。
        ("name", os.environ.get("TOOLNAME", "")),
        ("version", os.environ.get("TOOLVERSION", "")),
        ("feature", log_info.FEATURE_NAME),
        ("feature_version", log_info.FEATURE_VERSION),
        ("parse_schema_version", pps_log_utils.SCHEMA_VERSION),
    ))
    document["source_path"] = source_path
    document["log_count"] = len(logs)
    document["logs"] = logs
    return document, ok, len(logs) - ok


def _now_iso():
    """現在時間，ISO 8601，帶本地時區位移。

    帶位移而不是只寫當地時間：這份檔案會被寄給別人、貼進 Jira，而「幾點」
    在沒有時區的情況下差幾個小時是看不出來的。
    """
    # astimezone() 把本地時區掛上去，位移由它算 —— 自己用 now() 減 utcnow()
    # 去推的話，那兩次呼叫之間的落差會變成秒數上的尾數，而且 utcnow() 在新版
    # Python 已經被標為淘汰。
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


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

    document, ok, failed = build_document(log_paths, source_path)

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
