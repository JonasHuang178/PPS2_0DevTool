#!/usr/bin/env python3
"""Log Info —— 把剛產好的 Jira 報告寫進一張 issue。

    python log_info_update_jira.py --help
    python log_info_update_jira.py --dump-config > run.json
    python log_info_update_jira.py --request run.json

兩種寫法，由 `mode` 決定：

    description   把報告**加在**那張單描述的最上面（新的 + 換行 + 原本的）
    comment       新增一則 comment，不動描述

畫面上整批匯出的結果視窗按 Update to Jira 走 description；log 清單右鍵的
Update Jira 走 comment —— 一份 log 的東西插進整張單的描述最上面，會把那張
單的重點擠下去。

`archive_path` 非空時，再把那包 .7z 上傳成附件。

**加在最上面，不是覆蓋**：那張單原本的描述可能是別人寫的，覆蓋掉就沒了，
而 REST 寫進去的東西沒有「上一版」可以還原。

這一支**不是可重入的**：跑兩次就會有兩段報告、兩個附件。它由使用者按鈕
觸發，每按一次就是他要再送一次，所以不去猜「是不是已經送過了」—— 猜錯
的那一次會讓使用者以為送出去了，而實際上沒有。
"""

import os
import sys

# 入口腳本在 scripts/<功能>/<子機制>/ 之下，比別的功能多一層 —— 要往上三層
# 才是 scripts/。
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))

import script_io
import log_info
from script_utils import jira_utils
from script_utils import logger

REQUEST_VERSION = "2.0.0"
ACTION          = "update_jira"
DESCRIPTION     = "把報告加到 Jira issue 的描述最上面，必要時附上 .7z"

# 新報告與原本的描述之間。報告本身是一段 HTML，中間那一個換行只是讓兩段在
# 原始碼裡分得開 —— 顯示上的間隔由報告自己最後那幾個標籤決定。
SEPARATOR = "\n"

MODE_DESCRIPTION = "description"
MODE_COMMENT     = "comment"
MODES            = (MODE_DESCRIPTION, MODE_COMMENT)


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
            script_io.arg("content", required=True,
                          help="要加上去的報告（一段 HTML）"),
            script_io.arg("archive_path", default="",
                          help="要附加的 .7z 完整路徑；空字串代表不附加"),
            script_io.arg("mode", default=MODE_DESCRIPTION,
                          help="description（加在描述最上面）或 comment"),
        ],
    )

    logger.info("%s %s", log_info.FEATURE_NAME, log_info.FEATURE_VERSION)

    base_url     = req["config"]["Jira_Server_URL"]
    token        = req["config"]["Jira_Access_Token"]
    verify_ssl   = str(req["config"].get("Jira_Verify_SSL", "true")).strip().lower() != "false"
    key          = req["params"]["issue_key"].strip()
    content      = req["params"]["content"]
    archive_path = req["params"]["archive_path"]

    if not key:
        script_io.reply_fail("沒有指定要更新哪一張 issue", code="JIRA_NO_KEY")
        return

    mode = (req["params"]["mode"] or MODE_DESCRIPTION).strip().lower()
    if mode not in MODES:
        script_io.reply_fail("不認得的寫法 %r，只能是 %s"
                             % (mode, " 或 ".join(MODES)),
                             code="JIRA_BAD_MODE")
        return

    if mode == MODE_COMMENT:
        _add_comment(base_url, token, verify_ssl, key, content, archive_path)
        return

    script_io.progress("讀取 %s 的描述…" % key)

    try:
        old = jira_utils.get_issue_description(base_url, token, key,
                                               verify_ssl=verify_ssl) or ""
    except jira_utils.JiraError as exc:
        script_io.reply_fail("讀不到 %s 的描述：%s" % (key, exc),
                             code="JIRA_READ_FAILED")
        return

    merged = content + SEPARATOR + old if old.strip() else content

    script_io.progress("更新 %s…" % key)

    try:
        jira_utils.update_issue_description(base_url, token, key, merged,
                                            verify_ssl=verify_ssl)
    except jira_utils.JiraError as exc:
        script_io.reply_fail("更新 %s 失敗：%s" % (key, exc),
                             code="JIRA_UPDATE_FAILED")
        return

    attached = _attach(base_url, token, verify_ssl, key, archive_path)
    issue_url = "%s/browse/%s" % (base_url.rstrip("/"), key)

    script_io.reply(
        message="已加到 %s 的描述最上面" % key,
        detail=_attach_detail(archive_path, attached),
        data={
            "issue_key": key,
            "issue_url": issue_url,
            "attached":  attached,
        },
    )


def _add_comment(base_url, token, verify_ssl, key, content, archive_path):
    """新增一則 comment，必要時再附上壓縮檔。

    comment 不必先讀回舊的 —— 它本來就是一則一則往下接的。這也讓它比改描述
    安全：失敗了頂多沒有那一則，不會動到任何既有的內容。
    """
    script_io.progress("新增 %s 的 comment…" % key)

    try:
        jira_utils.add_issue_comment(base_url, token, key, content,
                                     verify_ssl=verify_ssl)
    except jira_utils.JiraError as exc:
        script_io.reply_fail("在 %s 新增 comment 失敗：%s" % (key, exc),
                             code="JIRA_COMMENT_FAILED")
        return

    attached = _attach(base_url, token, verify_ssl, key, archive_path)

    script_io.reply(
        message="已在 %s 新增一則 comment" % key,
        detail=_attach_detail(archive_path, attached),
        data={
            "issue_key": key,
            "issue_url": "%s/browse/%s" % (base_url.rstrip("/"), key),
            "attached":  attached,
        },
    )


def _attach(base_url, token, verify_ssl, key, archive_path):
    """上傳附件，回傳檔名；沒有要傳或傳失敗時回空字串。

    失敗不把整件事當成失敗 —— 報告已經在單上了，回報一個 FAIL 會讓使用者再
    按一次，結果是第二段一模一樣的內容。
    """
    if not archive_path:
        return ""

    script_io.progress("上傳附件…")
    try:
        jira_utils.add_issue_attachment(base_url, token, key, archive_path,
                                        verify_ssl=verify_ssl)
        return os.path.basename(archive_path)
    except jira_utils.JiraError as exc:
        logger.warn("附件上傳失敗：%s", exc)
        return ""


def _attach_detail(archive_path, attached):
    if attached:
        return "附件：%s" % attached
    if archive_path:
        return "內容已更新，但附件上傳失敗（見 log）"
    return ""


if __name__ == "__main__":
    script_io.run(main)
