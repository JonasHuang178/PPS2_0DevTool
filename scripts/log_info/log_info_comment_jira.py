#!/usr/bin/env python3
"""Log Info —— 把**一份** log 上傳到 Jira，並留一則說明它的 comment。

    python log_info_comment_jira.py --help
    python log_info_comment_jira.py --dump-config > run.json
    python log_info_comment_jira.py --request run.json

log 清單上按右鍵 → Update Jira。做兩件事，順序固定：

    1. 把那個 log 檔案上傳成該 issue 的附件
    2. 留一則 comment，內容由下面的模板產生，裡面帶著剛才那個附件的連結

**先上傳再留言**：留言裡要放附件的網址，而那個網址要上傳完才知道。反過來
做的話，留言會指向一個還不存在的東西。

這一支**不是可重入的**：跑兩次就是兩個附件、兩則留言。它由使用者按右鍵觸發，
每按一次就是他要再送一次。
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
# 模板 —— 要改留言長什麼樣，改這一段就好
# ===========================================================================

# 大括號裡的名字會被換成那一份 log 的值，其餘原樣送出。可以用的名字：
#
#   result        最終判定（PASS / FAIL；抓不到時是 UNKNOWN）
#   fw_version    FW 版本（Device Info 的 Version-Minor）
#   fw_minor      只要 Minor 那一段
#   log_link      剛上傳的那個附件的連結（見 LOG_LINK_FORMAT）
#   log_name      log 的檔名
#   pattern       Pattern 名稱
#   category      Pattern 的 category
#   version       Pattern 的版號
#   author        Pattern 的作者
#   execute_time  執行時間（HH:MM:SS）
#   issue_key     這次要更新的 issue
#
# 寫錯名字不會默默變成空白：產留言時就會失敗，並指出可以用的有哪些。
COMMENT_TEMPLATE = """本次測試結果: {result}
所使用的 FW Version 是: {fw_version}
log: {log_link}"""

# 模板裡的換行要換成什麼。
#
# **留言那一欄吃的是 Jira 的 wiki markup**（實際試出來的），而 wiki markup
# 的換行就是換行，所以原樣保留。
#
# 注意描述欄和留言欄**不一樣**：描述存的是 HTML（整批匯出那顆 Update to
# Jira 送的就是一整段 HTML），留言是 wiki markup。同一份內容送錯地方，看到
# 的會是一堆標籤、或是擠成一行的字。
LINE_BREAK = "\n"

# 附件連結的寫法。
#
# wiki markup 有一個**專給附件用的**寫法：`[^檔名]` —— Jira 自己去找同一張
# 單上那個檔名的附件。用它而不是絕對網址，有兩個好處：附件之後被搬動或換了
# 儲存位置，連結照樣對；而且網址裡不會帶著只有登入的人開得了的東西。
#
# 其他寫法（兩個名字都還是可以用）：
#
#   "[{name}|{url}]"                 一般的 wiki markup 連結，指向絕對網址
#   '<a href="{url}">{name}</a>'     HTML（描述欄才吃）
LOG_LINK_FORMAT = "[^{name}]"

# 上傳失敗、或 Jira 沒回網址時，連結那一格放什麼。留檔名而不是留空 ——
# 空白會讓人以為那一行壞了，檔名至少說得出是哪一份。
LOG_LINK_FALLBACK = "{name}"

# 抓不到判定時填這個。空字串會讓那一行看起來像沒寫完。
UNKNOWN_RESULT = "UNKNOWN"


# ===========================================================================


REQUEST_VERSION = "2.0.0"
ACTION          = "comment_jira"
DESCRIPTION     = "把一份 log 上傳到 Jira issue，並留一則 comment"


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
        ],
        params=[
            script_io.arg("issue_key", required=True,
                          help="要更新的 issue，例如 PROJ-123"),
            script_io.arg("log_path", required=True,
                          help="要上傳的那一份 log 的完整路徑"),
        ],
    )

    logger.info("%s %s", log_info.FEATURE_NAME, log_info.FEATURE_VERSION)

    base_url   = req["config"]["Jira_Server_URL"]
    token      = req["config"]["Jira_Access_Token"]
    verify_ssl = str(req["config"].get("Jira_Verify_SSL", "true")
                     ).strip().lower() != "false"
    key        = req["params"]["issue_key"].strip()
    log_path   = req["params"]["log_path"]

    if not key:
        script_io.reply_fail("沒有指定要更新哪一張 issue", code="JIRA_NO_KEY")
        return
    if not os.path.isfile(log_path):
        script_io.reply_fail("log 檔案不存在：%s" % log_path,
                             code="LOG_FILE_NOT_FOUND")
        return

    script_io.progress("解析 log…")

    document, _ok, _failed = export_document.build_document(
        [log_path], req["source_path"])
    entry = document["logs"][0]

    script_io.progress("上傳 %s…" % os.path.basename(log_path))

    try:
        uploaded = jira_utils.add_issue_attachment(base_url, token, key,
                                                   log_path,
                                                   verify_ssl=verify_ssl)
    except jira_utils.JiraError as exc:
        # 附件失敗就不留言了：留言的第三行要放那個附件的連結，而那個連結
        # 會指向不存在的東西。留一則「log: 檔名」的言比沒有留言更難查。
        script_io.reply_fail("上傳 log 到 %s 失敗：%s" % (key, exc),
                             code="JIRA_ATTACH_FAILED")
        return

    url, name = _attachment_of(uploaded, log_path)

    # 連結要用 Jira 實際存下來的檔名，不是本機那一個：同一張單上已經有同名
    # 附件時，Jira 會自己改名，而 `[^舊檔名]` 會指到上一次那一份。
    link = LOG_LINK_FORMAT.format(url=url, name=name)
    if "{url}" in LOG_LINK_FORMAT and not url:
        link = LOG_LINK_FALLBACK.format(url=url, name=name)

    try:
        comment = _render(entry, key, name, link)
    except KeyError as exc:
        script_io.reply_fail(
            "COMMENT_TEMPLATE 裡的 %s 不是可以用的名字，可以用的有：%s"
            % (exc, "、".join(sorted(_fields(entry, key, name, link)))),
            code="JIRA_TEMPLATE_BAD_FIELD")
        return

    script_io.progress("新增 comment…")

    try:
        jira_utils.add_issue_comment(base_url, token, key, comment,
                                     verify_ssl=verify_ssl)
    except jira_utils.JiraError as exc:
        script_io.reply_fail("在 %s 新增 comment 失敗：%s" % (key, exc),
                             code="JIRA_COMMENT_FAILED")
        return

    script_io.reply(
        message="已上傳 %s 並在 %s 留言" % (name, key),
        detail="" if url else "Jira 沒有回附件網址，留言裡只放了檔名",
        data={
            "issue_key": key,
            "issue_url": "%s/browse/%s" % (base_url.rstrip("/"), key),
            "attached":  name,
            "comment":   comment,
        },
    )


def _attachment_of(uploaded, log_path):
    """從上傳的回應裡取 (網址, 檔名)。

    Jira 回的是一個陣列（一次可以傳好幾個），我們只傳一個，所以取第一筆。
    取不到網址不是錯誤 —— 預設的 `[^檔名]` 根本不需要網址，而需要網址的寫法
    會退回 LOG_LINK_FALLBACK。

    檔名以 Jira 回的為準，回不出來才用本機的檔名。
    """
    url = ""
    name = os.path.basename(log_path)

    if isinstance(uploaded, list) and uploaded:
        first = uploaded[0]
        if isinstance(first, dict):
            url = first.get("content") or ""
            name = first.get("filename") or name

    return url, name


def _fields(entry, key, name, link):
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
        "issue_key":    key,
    }


def _render(entry, key, name, link):
    """套模板，再把換行換成 LINE_BREAK。"""
    text = COMMENT_TEMPLATE.format(**_fields(entry, key, name, link))
    return LINE_BREAK.join(text.splitlines())


if __name__ == "__main__":
    script_io.run(main)
