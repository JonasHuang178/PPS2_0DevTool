#!/usr/bin/env python3
"""Log Info —— 報告機制的共用部分（Jira 與 Confluence 共用）。

**Report Function** 是這個功能的擴充機制：一個資料夾就是一個報告樣式。

    scripts/log_info/export_jira_report/
    ├── log_info_plan_jira_report.py     入口腳本（工具的，使用者不碰）
    ├── log_info_export_jira_report.py   入口腳本（工具的，使用者不碰）
    └── function/
        └── Normal/           {export_jira_report.py, demo.png}

    scripts/log_info/export_confluence_report/
    └── …                                同一個形狀，入口檔名不同

資料夾名稱就是畫面上顯示的名稱 —— 沒有另一份註冊表要維護。多一份註冊表就
多一個「資料夾加了但沒出現」的失敗方式，而那種失敗沒有任何錯誤訊息。

樣式只需要實作一個函式：

    def build_report(inputs):
        return "<table>…</table>"

`inputs` 的鍵：

    export            匯出文件（和 Export JSON 產出的那一份同形狀）
    log_paths         log 的完整路徑清單，順序與 export["logs"] 相同
    jira              查 Jira 用的小物件（JiraService）
    gitlab            組 GitLab 連結用的小物件（GitLabService）
    gitlab_repo_path  畫面上那一格填的專案路徑
    only_failed       畫面上 Only failed log 有沒有勾

回傳一段字串 —— 使用者會把它貼到目的地去。叫 `build_report` 而不是
`build_table`：Confluence 那邊貼的不只是一張表。

**兩種目的地共用這裡**。差別只有兩個，由 ReportKind 帶著走：樣式資料夾裡的
入口檔名，以及訊息裡怎麼稱呼它。「載入樣式、把 log 與 JSON 打成一包、提供查
Jira / 組 GitLab 連結的服務」這幾件事和目的地無關。

擴充腳本只回答一個問題，**不自己開連線、不碰憑證** —— 和 AI Analysis 的
device hook 同一條規則。它拿到的是已經解析好的資料；要查 Jira 就用
`inputs["jira"]`，伺服器位址與權杖由工具從設定檔取好綁進去，擴充腳本只出
一句 JQL。

為什麼不乾脆讓擴充腳本自己 import jira_utils：那樣每一個樣式都要自己處理
「設定檔的鍵叫什麼、沒設定怎麼辦、SSL 要不要驗」，而那幾件事每個樣式都該
一樣。更實際的是權杖——它一旦進了使用者可以隨意編輯的檔案，就會有人把它
印出來除錯。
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
           "FunctionKind", "ReportKind", "JIRA", "CONFLUENCE",
           "LOG_SCRIPT",
           "ENTRY_POINT", "FunctionError", "ArchiveError",
           "run_function", "suggest_archive_name", "build_archive",
           "ARCHIVE_JSON_NAME", "JiraService", "GitLabService",
           "services_from_config", "CONFIG_KEYS",
           "confluence_storage", "CONFLUENCE_HTML_MACRO"]

FUNCTION_DIR_NAME    = "function"

# 入口函式的預設名稱。叫 build_report 而不是 build_table：Confluence 那邊貼的
# 不只是一張表。
ENTRY_POINT = "build_report"


class FunctionKind(object):
    """一種「使用者自己寫的擴充」。三個差別：入口檔名、入口函式、怎麼稱呼它。

    做成一個物件而不是每一種各自複製一份 run_function()：那一支的規則
    （每次重新載入、回傳值要檢查、錯誤訊息要指名是哪一個資料夾）每一種都
    一模一樣，複製之後只會改到其中一個。
    """

    def __init__(self, label, script_name, entry_point=ENTRY_POINT):
        self.label = label
        self.script_name = script_name
        self.entry_point = entry_point


# 舊名字，留著不要讓既有的呼叫端壞掉。
ReportKind = FunctionKind

JIRA       = FunctionKind("Jira Report Function", "export_jira_report.py")
CONFLUENCE = FunctionKind("Confluence Report Function",
                          "export_confluence_report.py")

# 第三種：log 清單右鍵的 Execute Log Script。它不是報告 —— 拿到的是**一份**
# log，回傳的字串直接顯示在結果視窗裡。
#
# 它和前兩種的差別：報告樣式是「一個資料夾一個樣式，裡面的入口檔名固定」，
# Log Script 則是**一支 .py 就是一個腳本**（script_name 留空表示這件事）。
# 使用者丟一個檔案進去就多一個腳本，不必為它開一個資料夾。
LOG_SCRIPT = FunctionKind("Log Script", "", entry_point="run")

# 舊名字，留著不要讓既有的呼叫端壞掉。
FUNCTION_SCRIPT_NAME = JIRA.script_name
DEMO_IMAGE_NAME      = "demo.png"

# 壓縮包裡那份 JSON 的檔名。固定名稱 —— 日後「拿這包重新產生同一張表」要靠
# 它，而帶時間戳的檔名會讓那一步得先去猜檔名。
ARCHIVE_JSON_NAME = "log_info.json"


class FunctionError(Exception):
    """使用者的 export_jira_report.py 有問題：找不到、匯不進來、執行失敗、回傳不對。

    這一類錯誤一律指名是哪一個 function 出的問題（訊息裡帶資料夾名稱）——
    使用者手上同時有好幾個樣式，只說「執行失敗」他得自己一個一個試。
    """


class ArchiveError(Exception):
    """打包失敗：7z 不在、跑起來失敗、或要收的 log 不見了。"""


# ---------------------------------------------------------------------------
# 給擴充腳本用的服務
# ---------------------------------------------------------------------------

# 入口腳本要宣告的設定鍵。擺在這裡而不是寫在入口腳本裡：服務是這一支在建的，
# 「要哪些鍵」跟著建的人走，否則加一個鍵得記得改兩個地方。
CONFIG_KEYS = ("Jira_Server_URL", "Jira_Access_Token", "Jira_Verify_SSL",
               "Gitlab_Server_URL")


def _truthy(value):
    return str(value).strip().lower() in ("1", "true", "yes", "on")


class JiraService(object):
    """擴充腳本查 Jira 的窗口：它給 JQL，這裡負責其餘全部。

    權杖不當屬性公開，只當閉包用 —— 擴充腳本是使用者自己寫的檔案，而
    `inputs["jira"].token` 一旦存在，遲早會有人把它印進某個除錯訊息裡。
    """

    def __init__(self, base_url, token, verify_ssl=True):
        self._base_url = (base_url or "").rstrip("/")
        self._token = token or ""
        self._verify_ssl = verify_ssl

    @property
    def configured(self):
        """位址與權杖都有才算設定好。缺一個就查不了，而且錯誤訊息會很難懂。"""
        return bool(self._base_url and self._token)

    def search(self, jql, fields=None, max_items=None):
        """以 JQL 查 issue，回傳 issue 清單；沒設定好就回空清單。

        沒設定時回空而不是拋例外：Jira 的連結是報告的加分項，不是報告本身。
        整個工具沒有連 Jira 的部署也該產得出報告。真正呼叫失敗（權杖過期、
        連不上）仍然會拋出來 —— 那是設定壞了，不是「這筆查不到」。
        """
        if not self.configured:
            logger.debug("Jira 未設定，略過查詢：%s", jql)
            return []

        from script_utils import jira_utils
        return jira_utils.search_issues(self._base_url, self._token, jql,
                                        fields=fields, max_items=max_items,
                                        verify_ssl=self._verify_ssl)

    def browse(self, key):
        """一張 issue 的網頁位址。key 形如 PROJ-123。"""
        if not self._base_url or not key:
            return ""
        return "%s/browse/%s" % (self._base_url, key)


class GitLabService(object):
    """組 GitLab 連結用。只組網址，不打 API —— 連結不需要認證。

    **專案路徑由樣式自己給**（`群組/專案`），不在設定檔裡：一個樣式連到哪個
    專案是那個樣式的事，而設定檔是部署共用的。寫在樣式最上面，想換的人改一行
    就好，不必動到全工具的設定。
    """

    def __init__(self, server_url):
        self._server_url = (server_url or "").rstrip("/")

    @property
    def configured(self):
        """伺服器位址有沒有設定。專案路徑是呼叫時才給的，不算在這裡。"""
        return bool(self._server_url)

    def _url(self, repo_path, kind, value):
        repo_path = (repo_path or "").strip("/")
        if not self._server_url or not repo_path or not value:
            return ""
        return "%s/%s/-/%s/%s" % (self._server_url, repo_path, kind, value)

    def tree(self, repo_path, branch):
        """分支的頁面。branch 裡的斜線原樣保留 —— GitLab 的網址就是那樣寫的。"""
        return self._url(repo_path, "tree", branch)

    def commit(self, repo_path, sha):
        """commit 的頁面。

        `-dirty` 去掉：那是「建置時有未提交的改動」的標記，不是 commit 的一
        部分，帶著它連過去會是一個 404。
        """
        sha = (sha or "").strip()
        if sha.endswith("-dirty"):
            sha = sha[:-len("-dirty")]
        return self._url(repo_path, "commit", sha)


def services_from_config(config):
    """從請求的 config 建出兩個服務物件。"""
    jira = JiraService(config.get("Jira_Server_URL", ""),
                       config.get("Jira_Access_Token", ""),
                       # 沒設定就驗證。內部 CA 的正解是給 CA 路徑，不是關掉驗證，
                       # 所以預設不是「關」。
                       _truthy(config.get("Jira_Verify_SSL", "true")))
    gitlab = GitLabService(config.get("Gitlab_Server_URL", ""))

    logger.info("Jira %s；GitLab %s",
                "已設定" if jira.configured else "未設定",
                "已設定" if gitlab.configured else "未設定")
    return jira, gitlab


# ---------------------------------------------------------------------------
# export_jira_report.py
# ---------------------------------------------------------------------------

def run_function(kind, target, inputs):
    """載入使用者寫的那一支，呼叫它的入口函式，回傳它產出的字串。

    `target` 是**資料夾**（報告樣式：裡面的入口檔名由 kind 決定）或**檔案**
    （Log Script：一支 .py 就是一個腳本）。

    每次都重新載入，不留快取：使用者在工具開著的時候改那一支是常態，而快取
    會讓他以為自己的修改沒有效果。
    """
    if kind.script_name:
        name   = os.path.basename(os.path.normpath(target))
        script = os.path.join(target, kind.script_name)
        missing = "%s「%s」缺少 %s" % (kind.label, name, kind.script_name)
    else:
        name   = os.path.splitext(os.path.basename(target))[0]
        script = target
        missing = "%s「%s」不存在：%s" % (kind.label, name, target)

    if not os.path.isfile(script):
        raise FunctionError(missing)

    # 模組名稱帶上種類與資料夾名稱，否則兩個同名的入口檔會在 sys.modules 裡
    # 撞名，第二次載入的其實是第一次那一份。
    module_name = "report_function_%s_%s" % (
        re.sub(r"\W", "_", kind.label), re.sub(r"\W", "_", name))

    try:
        spec   = importlib.util.spec_from_file_location(module_name, script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception as exc:
        raise FunctionError("%s「%s」匯入失敗：%s" % (kind.label, name, exc))

    entry = getattr(module, kind.entry_point, None)
    if not callable(entry):
        raise FunctionError("%s「%s」沒有 %s()"
                            % (kind.label, name, kind.entry_point))

    logger.info("執行 %s「%s」", kind.label, name)

    try:
        body = entry(inputs)
    except Exception as exc:
        raise FunctionError("%s「%s」執行失敗：%s" % (kind.label, name, exc))

    # 回傳的東西要檢查。沒檢查的話 None 會變成畫面上的 "None"，而使用者會
    # 把那四個字貼出去才發現。
    if not isinstance(body, str):
        raise FunctionError("%s「%s」的 %s() 回傳 %s，應該回傳字串"
                            % (kind.label, name, kind.entry_point,
                               type(body).__name__))
    if not body.strip():
        raise FunctionError("%s「%s」的 %s() 回傳空內容"
                            % (kind.label, name, kind.entry_point))

    return body


# ---------------------------------------------------------------------------
# Confluence 的 storage format
# ---------------------------------------------------------------------------
#
# Confluence 的頁面內容不是 HTML，是一種叫 **storage format** 的 XHTML。要把
# 一整塊自己的 HTML 放進頁面，方法是包進 HTML 巨集：
#
#     <ac:structured-macro ac:name="html" ac:schema-version="1">
#       <ac:plain-text-body><![CDATA[ …整塊 HTML… ]]></ac:plain-text-body>
#     </ac:structured-macro>
#
# 這個形狀是從實際的頁面確認來的（手動插入 HTML 巨集、貼上報告、再用 REST
# API 把頁面的 storage format 讀回來），不是猜的 —— 巨集名稱各家 app 不同，
# 猜錯的話上傳會成功，但頁面上會出現一個「找不到巨集」的紅框。
#
# 不帶 ac:macro-id：那是 Confluence 自己產的識別碼，送上去時可以不給。

CONFLUENCE_HTML_MACRO = "html"

_CDATA_OPEN  = "<![CDATA["
_CDATA_CLOSE = "]]>"


def confluence_storage(html, macro_name=CONFLUENCE_HTML_MACRO):
    """把一整塊 HTML 包成可以直接送進 Confluence 頁面的 storage format。"""
    return ('<ac:structured-macro ac:name="%s" ac:schema-version="1">'
            '<ac:plain-text-body>%s%s%s</ac:plain-text-body>'
            '</ac:structured-macro>'
            % (macro_name, _CDATA_OPEN, _escape_cdata(html), _CDATA_CLOSE))


def _escape_cdata(text):
    """CDATA 區段不能含有 `]]>`，而它是唯一的結束標記。

    遇到的時候把那三個字切開，分成兩段 CDATA：`]]` 留在前一段，`>` 進下一段。
    CDATA 裡沒有跳脫字元可用，這是唯一的做法。

    報告的內容現在不會出現這三個字，但它來自 log，而 log 是別的程式產生的
    —— 哪天出現一次，整個頁面會從那一格開始壞掉，而那種壞法沒有錯誤訊息。
    """
    return text.replace(_CDATA_CLOSE,
                        "]]%s%s>" % (_CDATA_CLOSE, _CDATA_OPEN))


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
    staging = tempfile.mkdtemp(prefix="pps_report_")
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
