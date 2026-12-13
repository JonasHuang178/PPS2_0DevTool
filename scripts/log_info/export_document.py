#!/usr/bin/env python3
"""Log Info —— 匯出文件（export JSON）的組裝。

「一份 log 的解析結果長什麼樣」在 `script_utils/pps_log_utils.py`（那是一種
技術能力）；**「一次匯出長什麼樣」在這裡**（那是這個功能的產出格式）。

兩支入口腳本共用這一份：

    log_info_export.py                              Export JSON 鈕
    export_jira_report/log_info_export_jira_report.py   Jira 報告（包進 .7z 的那份 JSON）

共用而不是各寫一份：兩邊產出的若不是同一個形狀，「用 .7z 裡那份 JSON 重新
產生同一張表」這件事就會在某一次改動之後默默不成立。

這是**功能自己的**模組，不是 script_utils —— 它描述的是 Log Info 的產出，
別的功能不會想要同一個形狀（見 AUTHORING 3.8 最後一段）。
"""

import collections
import datetime
import os

import log_info
from script_utils import logger
from script_utils import pps_log_utils

__all__ = ["build_document", "relative_path", "FAILED_VERDICT",
           "filter_failed", "device_identity", "DeviceMismatch"]


def relative_path(path, base):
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
        ("path", relative_path(path, base)),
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
    # 錨點寫成絕對路徑。檔案裡其餘路徑都相對於它，所以它自己必須是絕對的
    # —— 兩邊都相對的話，「相對於什麼」只能用讀檔的人當時的工作目錄去猜。
    if source_path:
        source_path = os.path.abspath(source_path)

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


# ---------------------------------------------------------------------------
# Jira 報告會用到的兩件事：篩選與機種識別
# ---------------------------------------------------------------------------

# 「failed」的定義：**整次執行的判定**，也就是結果區塊的 [Test Fail ]。
#
# 不是「任一階段 FAIL」—— 兩者選出來的集合不一樣（main 過了但 Create Server
# Result 掛掉的那一份只會落在後者），而使用者要的是「這次測試失敗的那幾份」。
FAILED_VERDICT = "FAIL"


def filter_failed(document):
    """就地把 document 縮成只剩判定 FAIL 的那幾筆，回傳剔掉幾筆。

    **解析不出來的 log 一併剔掉**：它沒有判定，既不是 PASS 也不是 FAIL。
    勾了「只要失敗的」卻收進一份沒有判定的 log，使用者會以為那一份是失敗的。

    篩選決定的是**整組工作集** —— 表格、JSON、打包的 log 三者用同一組。只篩
    打包的話，表上十列、包裡三份，而「拿這包重新產生同一張表」立刻不成立。
    """
    kept = [entry for entry in document["logs"]
            if entry["info"]["log"]["result"] == FAILED_VERDICT]
    dropped = len(document["logs"]) - len(kept)
    document["logs"] = kept
    document["log_count"] = len(kept)
    return dropped


class DeviceMismatch(Exception):
    """同一次匯出裡出現了一種以上的 Version / Minor 組合。"""

    def __init__(self, pairs):
        self.pairs = pairs
        Exception.__init__(
            self,
            "；".join("Version %s / Minor %s" % (version or "（空）",
                                                 minor or "（空）")
                      for version, minor in pairs))


def device_identity(document):
    """回傳這次匯出的 (Version, Minor)。

    檔名要帶機種版本，而一包裡每一份 log 都有自己的一組 —— 不一致時**拋出
    例外而不是挑一個**：檔名上寫其中一個，會讓拿到這包的人以為整包都是那個
    版本，而沒有任何地方會提醒他不是。

    空的那幾筆（解析不出來的 log）不算進比較裡，否則任何一份壞掉的 log 都會
    讓整次匯出失敗。
    """
    pairs = []
    for entry in document["logs"]:
        device = entry["info"]["device"]
        pair = (device["version"], device["minor"])
        if not pair[0] and not pair[1]:
            continue
        if pair not in pairs:
            pairs.append(pair)

    if not pairs:
        return "", ""
    if len(pairs) > 1:
        raise DeviceMismatch(pairs)
    return pairs[0]
