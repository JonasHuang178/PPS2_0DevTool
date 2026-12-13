#!/usr/bin/env python3
"""Log Info —— Jira Report Function 的載入、執行與打包。

**Jira Report Function** 是這個功能的擴充機制：一個資料夾就是一個報告樣式。

    scripts/log_info/export_jira_report/
    ├── log_info_plan_jira_report.py     入口腳本（工具的，使用者不碰）
    ├── log_info_export_jira_report.py   入口腳本（工具的，使用者不碰）
    └── function/
        ├── _template/        複製這一份開始寫自己的
        ├── Summary Table/    {function.py, demo.png}
        └── Fail Detail/      {function.py, demo.png}

資料夾名稱就是畫面上顯示的名稱 —— 沒有另一份註冊表要維護。多一份註冊表就
多一個「資料夾加了但沒出現」的失敗方式，而那種失敗沒有任何錯誤訊息。

`function.py` 只需要實作一個函式：

    def build_report(inputs):
        return "<table>…</table>"

`inputs` 的鍵：

    export      匯出文件（和 Export JSON 產出的那一份同形狀）
    log_paths   log 的完整路徑清單，順序與 export["logs"] 相同

回傳一段字串 —— 使用者會把它貼進 Jira 的描述欄。叫 `build_report` 而不是
`build_table`：已經預計要有產生 Confluence page 的樣式，而那不是一張表。

擴充腳本只回答一個問題，不做 I/O、不碰憑證 —— 和 AI Analysis 的 device
hook 同一條規則。它拿到的是**已經解析好**的資料，不必自己讀 log。
"""

import datetime
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile

from log_info import export_document
from script_utils import logger

__all__ = ["FUNCTION_DIR_NAME", "DEMO_IMAGE_NAME", "FUNCTION_SCRIPT_NAME",
           "ENTRY_POINT", "FunctionError", "ArchiveError",
           "run_function", "suggest_archive_name", "build_archive",
           "ARCHIVE_JSON_NAME"]

FUNCTION_DIR_NAME    = "function"
FUNCTION_SCRIPT_NAME = "function.py"
DEMO_IMAGE_NAME      = "demo.png"
ENTRY_POINT          = "build_report"

# 壓縮包裡那份 JSON 的檔名。固定名稱 —— 日後「拿這包重新產生同一張表」要靠
# 它，而帶時間戳的檔名會讓那一步得先去猜檔名。
ARCHIVE_JSON_NAME = "log_info.json"


class FunctionError(Exception):
    """使用者的 function.py 有問題：找不到、匯不進來、執行失敗、回傳不對。

    這一類錯誤一律指名是哪一個 function 出的問題（訊息裡帶資料夾名稱）——
    使用者手上同時有好幾個樣式，只說「執行失敗」他得自己一個一個試。
    """


class ArchiveError(Exception):
    """打包失敗：7z 不在、跑起來失敗、或要收的 log 不見了。"""


# ---------------------------------------------------------------------------
# function.py
# ---------------------------------------------------------------------------

def run_function(function_dir, inputs):
    """載入 `function_dir/function.py` 並呼叫 `build_report(inputs)`。

    每次都重新載入，不留快取：使用者在工具開著的時候改 function.py 是常態，
    而快取會讓他以為自己的修改沒有效果。
    """
    name   = os.path.basename(os.path.normpath(function_dir))
    script = os.path.join(function_dir, FUNCTION_SCRIPT_NAME)

    if not os.path.isfile(script):
        raise FunctionError("Jira Report Function「%s」缺少 %s"
                            % (name, FUNCTION_SCRIPT_NAME))

    # 模組名稱帶上資料夾名稱，否則兩個 function.py 會在 sys.modules 裡撞名，
    # 第二次載入的其實是第一次那一份。
    module_name = "jira_report_function_%s" % re.sub(r"\W", "_", name)

    try:
        spec   = importlib.util.spec_from_file_location(module_name, script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception as exc:
        raise FunctionError("Jira Report Function「%s」的 %s 匯入失敗：%s"
                            % (name, FUNCTION_SCRIPT_NAME, exc))

    entry = getattr(module, ENTRY_POINT, None)
    if not callable(entry):
        raise FunctionError("Jira Report Function「%s」的 %s 沒有 %s()"
                            % (name, FUNCTION_SCRIPT_NAME, ENTRY_POINT))

    logger.info("執行 Jira Report Function「%s」", name)

    try:
        html = entry(inputs)
    except Exception as exc:
        raise FunctionError("Jira Report Function「%s」執行失敗：%s"
                            % (name, exc))

    # 回傳的東西要檢查。沒檢查的話 None 會變成畫面上的 "None"，而使用者會
    # 把那四個字貼進 Jira 才發現。
    if not isinstance(html, str):
        raise FunctionError("Jira Report Function「%s」的 %s() 回傳 %s，"
                            "應該回傳字串"
                            % (name, ENTRY_POINT, type(html).__name__))
    if not html.strip():
        raise FunctionError("Jira Report Function「%s」的 %s() 回傳空內容"
                            % (name, ENTRY_POINT))

    return html


# ---------------------------------------------------------------------------
# 壓縮包
# ---------------------------------------------------------------------------

# 檔名裡不能出現的字元（Windows 的那一組，取聯集而不是分平台 —— 壓縮包會
# 在不同機器之間傳）。
_ILLEGAL_IN_FILENAME = re.compile(r'[<>:"/\\|?*\s]+')


def _safe_component(text, fallback):
    """把一段文字變成能放進檔名的樣子。空白換底線，其餘非法字元一併換掉。"""
    cleaned = _ILLEGAL_IN_FILENAME.sub("_", (text or "").strip())
    cleaned = cleaned.strip("_")
    return cleaned or fallback


def suggest_archive_name(function_name, version, minor, when=None):
    """建議的壓縮檔名：

        parsed-logs_<Function>_<Version>-<Minor>_<yyyymmdd_HHMM>.7z
        parsed-logs_Summary_Table_EDFM10.3-000057_20260123_1530.7z

    機種版本進檔名，是為了讓這包從檔名就看得出是哪一批 log —— 不然一個資料
    夾裡放三包，要靠解開來看才分得出哪一包是哪一次。
    """
    when = when or datetime.datetime.now()
    return "parsed-logs_%s_%s-%s_%s.7z" % (
        _safe_component(function_name, "function"),
        _safe_component(version, "unknown"),
        _safe_component(minor, "unknown"),
        when.strftime("%Y%m%d_%H%M"))


def build_archive(archive_path, document, seven_zip):
    """把 log 與一份 JSON 打成一包 .7z，回傳收進去的 log 份數。

    收進去的是**篩選後**的那幾份（`document["logs"]`），不是呼叫端原本給的
    整串 —— 表格、JSON、壓縮包三者必須是同一組，否則「拿這包重新產生同一張
    表」在勾了「只要失敗的」那一次就不成立。

    `document["source_path"]` 是絕對的錨點，log 的實際位置由它併上
    `logs[i]["file"]["path"]` 還原。

    先複製到暫存目錄再打包，而不是把一串絕對路徑交給 7z：路徑丟給 7z 的話
    包裡會留下原始目錄層級（含磁碟機與使用者名稱），解開來得先穿過好幾層
    空目錄才看得到 log。
    """
    if not seven_zip:
        raise ArchiveError(
            "尚未設定 7z 執行檔路徑（設定檔 Function / Log Info / "
            "SevenZip_Exe_Path）")
    if not os.path.isfile(seven_zip):
        raise ArchiveError("7z 執行檔不存在：%s" % seven_zip)

    # 包裡的相對路徑用 export 文件裡那一份，而不是在這裡重算 —— 兩邊各算一次
    # 就會有「JSON 裡寫 run2/a.log、包裡卻在最上層」的那一天。
    staging = tempfile.mkdtemp(prefix="pps_jira_report_")
    copied  = 0
    try:
        for entry in document["logs"]:
            relative = entry["file"]["path"]
            if os.path.isabs(relative):
                # relative_path() 放棄時會給絕對路徑（跨磁碟機）。那一份收在
                # 最上層，用檔名 —— 絕對路徑沒辦法變成包裡的相對位置。
                relative = os.path.basename(relative)

            target = os.path.join(staging, relative)

            # 絕對路徑由「文件最上層那個錨點」併上相對路徑還原，而不是另外
            # 在 JSON 裡存一份絕對路徑 —— 匯出的路徑刻意是相對的（裡面不該
            # 有使用者名稱與磁碟機代號），為了打包又塞一份回去等於白做。
            source = os.path.join(document["source_path"], relative)

            if not os.path.isfile(source):
                # 解析時還在、打包時不見了。這是真的失敗：包裡少一份而使用者
                # 手上的表裡有那一列，兩者對不上卻沒有任何地方會提醒他。
                raise ArchiveError("要打包的 log 不存在：%s" % source)

            directory = os.path.dirname(target)
            if directory and not os.path.isdir(directory):
                os.makedirs(directory)
            shutil.copy2(source, target)
            copied += 1

        with open(os.path.join(staging, ARCHIVE_JSON_NAME), "w",
                  encoding="utf-8") as handle:
            json.dump(document, handle, ensure_ascii=False, indent=2)
            handle.write("\n")

        # 同名檔案先刪掉。7z 的 a 是「加進去」，對著既有的包會把舊內容一起
        # 留著 —— 使用者在存檔對話框按了「覆蓋」，看到的卻是兩次的聯集。
        if os.path.exists(archive_path):
            os.remove(archive_path)

        _run_seven_zip(seven_zip, archive_path, staging)
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    return copied


def _run_seven_zip(seven_zip, archive_path, staging):
    command = [seven_zip, "a", "-t7z", "-y", archive_path, "."]
    logger.info("打包：%s", " ".join(command))

    try:
        completed = subprocess.run(command, cwd=staging,
                                   stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT)
    except OSError as exc:
        raise ArchiveError("7z 執行失敗：%s" % exc)

    if completed.returncode != 0:
        output = (completed.stdout or b"").decode("utf-8", "replace").strip()
        # 把 7z 自己的輸出帶上去。只說「exit code 2」的話，使用者沒有任何
        # 線索可以查（路徑不能寫？磁碟滿了？）。
        raise ArchiveError("7z 回報失敗（exit code %d）：%s"
                           % (completed.returncode, output or "（沒有輸出）"))

    if not os.path.isfile(archive_path):
        raise ArchiveError("7z 回報成功，但壓縮檔不存在：%s" % archive_path)


# ---------------------------------------------------------------------------
# 兩支入口腳本共用的那幾步
# ---------------------------------------------------------------------------

def prepare(log_paths, source_path, only_failed):
    """解析 → （可選）篩選 → 機種版本一致性檢查。

    兩支入口腳本走同一條，而不是各寫一次：規劃檔名時算出來的版本必須和實際
    打包時的那一個相同，否則檔名會寫著一個版本、包裡是另一批 log。

    回傳 `(document, version, minor, dropped)`；版本不一致時拋出
    `export_document.DeviceMismatch`。
    """
    document, ok, failed = export_document.build_document(log_paths, source_path)

    dropped = 0
    if only_failed:
        dropped = export_document.filter_failed(document)
        logger.info("只收失敗的 log：留下 %d 份，剔掉 %d 份",
                    document["log_count"], dropped)

    version, minor = export_document.device_identity(document)
    logger.info("解析 %d 份（%d 份解析不出內容），機種 %s / %s",
                ok, failed, version or "（空）", minor or "（空）")

    return document, version, minor, dropped
