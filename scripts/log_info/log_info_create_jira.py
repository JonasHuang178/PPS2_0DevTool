#!/usr/bin/env python3
"""Log Info —— 用**一份** log 建立一張新的 Jira issue。

    python log_info_create_jira.py --help
    python log_info_create_jira.py --dump-config > run.json
    python log_info_create_jira.py --request run.json

log 清單上按右鍵 → Create Jira。做三件事，順序固定：

    1. 建立一張新的 issue（標題與描述由下面的模板產生）
    2. 把那個 log 檔案上傳成它的附件
    3. 描述裡用到 {log_link} 的話，再把描述更新成帶著附件連結的版本

**為什麼分三步**：描述裡要放附件的連結，而那個連結要等附件上傳完才知道；
附件又要等 issue 建好才有地方放。先建、再傳、最後補連結，是唯一的順序。

這一支**不是可重入的**：跑兩次就是兩張單。它由使用者按右鍵觸發，每按一次
就是他要再建一張。工具不會去猜「是不是已經建過了」—— 猜錯的那一次會讓
使用者以為建好了，而實際上沒有。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))

import script_io
import log_info
from log_info import export_document
from script_utils import jira_utils
from script_utils import logger


# ===========================================================================
# 模板 —— 要改建出來的單長什麼樣，改這一段就好
# ===========================================================================

# 建在哪一個專案、建成哪一種類型。
#
# **PROJECT_KEY 沒填的話這個功能不能用**，腳本會回一個說得出原因的錯誤，而
# 不是拿一個猜的值去建單 —— 建錯專案的單不會自己消失。
# 要把單建在哪個專案、建成什麼類型，**在工具的設定檔裡**（不在這個檔案）：
#
#     PPS2_0DevTool.json → Function → "Log Info" → Jira_Project_Key
#                                                  Jira_Issue_Type
#
# 放那裡而不是放這裡：那是「這台機器連到哪個站台的哪個專案」，和
# Jira_Server_URL 同一類；而這個檔案管的是「單長什麼樣」。換一個專案不該
# 要改程式碼。

# 標題。保持一行，太長的話 Jira 的清單上會被截斷。
SUMMARY_TEMPLATE = "[{result}] {pattern} {fw_version}"

# 描述。大括號裡的名字和下面列的一樣。
DESCRIPTION_TEMPLATE = """本次測試結果: {result}
所使用的 FW Version 是: {fw_version}
Pattern: {pattern} {version}
log: {log_link}"""

# 可以用的名字（標題與描述共用）：
#
#   result        最終判定（PASS / FAIL；抓不到時是 UNKNOWN）
#   fw_version    FW 版本（Device Info 的 Version-Minor）
#   fw_minor      只要 Minor 那一段
#   log_link      附件的連結（見 LOG_LINK_FORMAT）
#   log_name      log 的檔名
#   pattern       Pattern 名稱
#   category      Pattern 的 category
#   version       Pattern 的版號
#   author        Pattern 的作者
#   execute_time  執行時間（HH:MM:SS）
#
# 寫錯名字不會默默變成空白：建單之前就會失敗，並列出可以用的有哪些。

# 描述裡的換行要換成什麼。
#
# **描述欄存的是 HTML**（整批匯出那顆 Update to Jira 送的就是一整段 HTML），
# 而 HTML 裡的換行不會換行 —— 不轉的話幾行會擠成一行。
#
# 留言欄則是 wiki markup，兩個不一樣（見 log_info_comment_jira.py）。
LINE_BREAK = "<br/>\n"

# 描述裡附件連結的寫法。描述欄吃 HTML，所以是 <a>。
#
# 注意 wiki markup 那個 `[^檔名]` 在這裡**不能用** —— 那是留言欄的寫法。
LOG_LINK_FORMAT = '<a href="{url}">{name}</a>'

# 附件上傳失敗、或 Jira 沒回網址時，連結那一格放什麼。
LOG_LINK_FALLBACK = "{name}"

# Jira_Issue_Type 沒填時用的類型。
DEFAULT_ISSUE_TYPE = "Bug"

# 抓不到判定時填這個。
UNKNOWN_RESULT = "UNKNOWN"

# 要不要順便把 log 上傳成附件。關掉的話 {log_link} 只會剩檔名。
ATTACH_LOG = True

# 除了標題、描述、專案、類型之外還要帶的欄位，原樣送給 Jira。
#
#     EXTRA_FIELDS = {
#         "labels": ["pps2", "auto"],
#         "components": [{"name": "Firmware"}],
#         "customfield_10001": "E27T",
#     }
#
# 每個專案的必填欄位都不一樣，這裡是給那些欄位用的。缺了的話 Jira 會回 400
# 並指出是哪一個，那段訊息會原樣出現在錯誤訊息裡。
EXTRA_FIELDS = {}


# ===========================================================================


REQUEST_VERSION = "2.0.0"
ACTION          = "create_jira"
DESCRIPTION     = "用一份 log 建立一張 Jira issue，並把 log 上傳成附件"


def main():
    req = script_io.parse_request(
        action=ACTION,
        description=DESCRIPTION,
        request_version=REQUEST_VERSION,

        config=[
            script_io.cfg("Jira_Server_URL", required=True,
                          help="Jira 伺服器位址"),
            script_io.cfg("Jira_Access_Token", required=True,
                          help="Jira 存取權杖"),
            script_io.cfg("Jira_Verify_SSL",
                          help="Jira 連線是否驗證憑證，預設驗證"),
            # 不設 required：script_io 的缺項訊息只會說「缺少 Jira_Project_
            # Key」，而這一個最常見的狀況是「不知道要填在哪」。自己擋，訊息
            # 裡把設定檔的路徑講完整。
            script_io.cfg("Jira_Project_Key",
                          help="要把單建在哪個專案（例如 PPS2）"),
            script_io.cfg("Jira_Issue_Type",
                          help="建成什麼類型，預設 Bug"),
        ],
        params=[
            script_io.arg("log_paths", type=list, default=[],
                          help="要建單的那幾份 log 的完整路徑，一份一張單"),
            script_io.arg("log_path", default="",
                          help="單一份 log（舊版 Qt 用的名字）"),
        ],
    )

    logger.info("%s %s", log_info.FEATURE_NAME, log_info.FEATURE_VERSION)

    base_url   = req["config"]["Jira_Server_URL"]
    token      = req["config"]["Jira_Access_Token"]
    verify_ssl = str(req["config"].get("Jira_Verify_SSL", "true")
                     ).strip().lower() != "false"
    project    = str(req["config"].get("Jira_Project_Key", "")).strip()
    issue_type = str(req["config"].get("Jira_Issue_Type", "")).strip() \
        or DEFAULT_ISSUE_TYPE

    log_paths = list(req["params"]["log_paths"])
    if not log_paths and req["params"]["log_path"]:
        log_paths = [req["params"]["log_path"]]

    if not project:
        script_io.reply_fail(
            "還沒設定要把單建在哪個專案：請填設定檔 Function → "
            "「Log Info」→ Jira_Project_Key",
            code="JIRA_NO_PROJECT")
        return
    if not log_paths:
        script_io.reply_fail("沒有指定要用哪一份 log 建單",
                             code="LOG_FILE_NOT_FOUND")
        return

    missing = [one for one in log_paths if not os.path.isfile(one)]
    if missing:
        script_io.reply_fail("log 檔案不存在：%s" % "、".join(missing),
                             code="LOG_FILE_NOT_FOUND")
        return

    script_io.progress("解析 log…")

    # 一次解析整批（那一支本來就收一串路徑）。
    document, _ok, _failed = export_document.build_document(
        log_paths, req["source_path"])

    total = len(log_paths)
    issues = []

    for number, entry in enumerate(document["logs"], start=1):
        log_path = log_paths[number - 1]
        name = os.path.basename(log_path)

        if total > 1:
            script_io.progress("第 %d/%d 份：%s" % (number, total, name))

        try:
            issues.append(_create_one(base_url, token, verify_ssl, project,
                                      issue_type, entry, log_path, name,
                                      total))
        except jira_utils.JiraError as exc:
            # **一份失敗不中斷。** 建到第 6 份才壞的時候，前 5 張單已經在
            # Jira 上了，整個回 FAIL 會讓人以為一張都沒建，然後重跑一次 ——
            # 那就是 10 張單。
            logger.error("%s：%s", name, exc)
            issues.append({"log": name, "key": "", "url": "",
                           "error": str(exc)})
        except _TemplateError as exc:
            logger.error("%s：%s", name, exc)
            issues.append({"log": name, "key": "", "url": "",
                           "error": str(exc)})

    made = [one for one in issues if one["key"]]
    bad  = [one for one in issues if not one["key"]]

    if not made:
        script_io.reply_fail(
            "一張單都沒建成：%s" % (bad[0]["error"] if bad else "原因不明"),
            code="JIRA_CREATE_FAILED",
            data={"issues": issues})
        return

    lines = []
    if total > 1:
        lines.append("共 %d 份：%d 張單建好、%d 份失敗"
                     % (total, len(made), len(bad)))
        lines.append("")
    for one in issues:
        if one["key"]:
            lines.append("%s → %s" % (one["log"], one["key"]))
        else:
            lines.append("%s → 失敗：%s" % (one["log"], one["error"]))

    script_io.reply(
        message=("已建立 %d 張單" % len(made)) if total > 1
                else "已建立 %s" % made[0]["key"],
        detail=("%d 份失敗" % len(bad)) if bad else "",
        data={
            # 一份 log 一筆：{log, key, url, error}。Qt 端拿它畫可以點的連結，
            # 也拿它把 key 記回清單那一列。
            "issues": issues,
            # 單筆時的舊名字，留給只看一張單的呼叫端。
            "issue_key": made[0]["key"],
            "issue_url": made[0]["url"],
            "output":    "\n".join(lines),
        },
    )


class _TemplateError(Exception):
    """模板裡寫了不存在的名字。"""


def _create_one(base_url, token, verify_ssl, project, issue_type,
                entry, log_path, name, total):
    """建一張單：組模板 → create → 上傳附件 → 補連結。回 {log, key, url, error}。

    附件失敗**不算這一張失敗**：單已經建好了，回失敗會讓人再按一次，結果是
    第二張一模一樣的單。失敗的原因進 log，error 欄留空。
    """
    # 連結要等附件上傳完才知道，所以先用退路版本把描述組出來 —— 建單的時候
    # 一定要有描述（有些專案把它設成必填）。附件傳完之後再補上真正的連結。
    fallback = LOG_LINK_FALLBACK.format(url="", name=name)

    try:
        summary     = _render(SUMMARY_TEMPLATE, entry, name, fallback,
                              join=False)
        description = _render(DESCRIPTION_TEMPLATE, entry, name, fallback)
    except KeyError as exc:
        raise _TemplateError(
            "模板裡的 %s 不是可以用的名字，可以用的有：%s"
            % (exc, "、".join(sorted(_fields(entry, name, "")))))

    fields = dict(EXTRA_FIELDS)
    fields["summary"] = summary
    fields["description"] = description
    fields["issuetype"] = {"name": issue_type}

    if total == 1:
        script_io.progress("建立 issue…")

    created = jira_utils.create_issue(base_url, token, project, fields,
                                      verify_ssl=verify_ssl)
    key = (created or {}).get("key", "")
    if not key:
        raise jira_utils.JiraError("Jira 沒有回新單的 key，無法確認建立結果")

    logger.info("建立了 %s（%s）", key, name)

    attached, url = "", ""
    if ATTACH_LOG:
        if total == 1:
            script_io.progress("上傳 %s…" % name)
        try:
            uploaded = jira_utils.add_issue_attachment(base_url, token, key,
                                                       log_path,
                                                       verify_ssl=verify_ssl)
            url, attached = _attachment_of(uploaded, log_path)
        except jira_utils.JiraError as exc:
            logger.warn("%s 的附件上傳失敗：%s", key, exc)

    # 描述裡有用到連結、而且真的拿到網址了，才需要補這一刀。
    if url and "{log_link}" in DESCRIPTION_TEMPLATE:
        if total == 1:
            script_io.progress("補上附件連結…")
        link = LOG_LINK_FORMAT.format(url=url, name=attached)
        try:
            jira_utils.update_issue_description(
                base_url, token, key,
                _render(DESCRIPTION_TEMPLATE, entry, attached, link),
                verify_ssl=verify_ssl)
        except jira_utils.JiraError as exc:
            logger.warn("%s 補附件連結失敗：%s", key, exc)

    return {"log": name, "key": key,
            "url": "%s/browse/%s" % (base_url.rstrip("/"), key),
            "attached": attached, "summary": summary, "error": ""}


def _attachment_of(uploaded, log_path):
    """從上傳的回應裡取 (網址, 檔名)。檔名以 Jira 回的為準。"""
    url = ""
    name = os.path.basename(log_path)

    if isinstance(uploaded, list) and uploaded:
        first = uploaded[0]
        if isinstance(first, dict):
            url = first.get("content") or ""
            name = first.get("filename") or name

    return url, name


def _fields(entry, name, link):
    """模板可以用的名字。解析不出來的 log 也要有值，所以全部走空字串。"""
    info = entry["info"]
    device = info["device"]
    fw = "%s-%s" % (device["version"], device["minor"]) \
        if (device["version"] or device["minor"]) else ""

    return {
        "result":       info["log"]["result"] or UNKNOWN_RESULT,
        "fw_version":   fw,
        "fw_minor":     device["minor"],
        "log_link":     link,
        "log_name":     name,
        "pattern":      info["pattern"]["name"],
        "category":     info["pattern"]["category"],
        "version":      info["pattern"]["version"],
        "author":       info["pattern"]["author"],
        "execute_time": info["log"]["execute_time"],
    }


def _render(template, entry, name, link, join=True):
    """套模板。join 為真時再把換行換成 LINE_BREAK（標題不換行）。"""
    text = template.format(**_fields(entry, name, link))
    return LINE_BREAK.join(text.splitlines()) if join else text


if __name__ == "__main__":
    script_io.run(main)
