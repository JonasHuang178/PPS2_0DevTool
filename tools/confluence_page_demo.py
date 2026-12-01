#!/usr/bin/env python3
"""最小可執行的「讀一頁 Confluence 內容」範例。

這支不是建置步驟，也不是 Qt 那條呼叫管線的一部分 —— 它只是讓你在命令列上指定
一個頁面，把內容印出來，用來確認網址、PAT 與權限到底通不通。

    pip install requests
    python tools/confluence_page_demo.py                    # 用設定區的 PAGE
    python tools/confluence_page_demo.py 123456             # 頁面 id
    python tools/confluence_page_demo.py "https://wiki.example.com/pages/viewpage.action?pageId=123456"
    python tools/confluence_page_demo.py 123456 > page.html # stdout 只有內文

認證、重試、退避、分頁、錯誤轉換全部交給 script_utils/confluence_utils.py，
這裡一行都不重寫。

stdout 只有內文，其餘訊息走 stderr，所以可以直接往後接管線或存檔。
"""

import sys

# ===========================================================================
# ⚠️ 設定區：以下都寫死，請改成你自己的值
# ===========================================================================

# Confluence Server 的根網址，不要帶 /rest/api，模組會自己拼。
CONFLUENCE_URL = "https://wiki.example.com"

# Confluence 的 personal access token。
# ⚠️ 和 Jira 的 PAT 是**兩回事**，不能互用。
CONFLUENCE_TOKEN = "PUT_YOUR_CONFLUENCE_PAT_HERE"

# 沒給命令列參數時要讀的頁面。數字 id 或一條頁面網址都可以。
PAGE = "123456"

# 要哪一種內文：
#   storage  頁面的原始碼（XHTML）。巨集是 <ac:structured-macro> 標籤，不展開
#   view     伺服器渲染後的 HTML。巨集已展開成實際內容
# 要「頁面上看到的字」用 view；要「頁面實際存了什麼」用 storage。
BODY_FORMAT = "storage"

# 自簽憑證的地端服務要設 False，否則 SSL 驗證會先失敗。
# 內部 CA 的正解是把 CA 憑證檔的路徑填在這裡，而不是關掉驗證。
VERIFY_SSL = False

# ===========================================================================
# 設定區結束
# ===========================================================================


# 讓 `from script_utils import confluence_utils` 找得到 —— scripts/ 不是安裝
# 進去的套件，要自己把它掛上 sys.path。
import os                                   # noqa: E402

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_REPO_ROOT, "scripts"))

from script_utils import confluence_utils   # noqa: E402  （掛好路徑才 import）


def resolve_page_id(target):
    """把「使用者給的東西」變成數字 id。

    使用者手上通常是一條從瀏覽器複製的連結，而 API 要的是數字 id，所以先讓
    page_id_from_url() 試一次；它不連線，取不到就回 None。

    /display/SPACE/Title 這種舊連結裡**根本沒有 id**，只有空間與標題 —— 那種
    情況要改用 find_page(space_key, title)，這支範例就直接講清楚而不是硬猜。
    """
    target = (target or "").strip()
    if not target:
        raise SystemExit("沒有指定頁面：請給數字 id 或頁面網址")

    # 本來就是數字 id。
    if target.isdigit():
        return target

    page_id = confluence_utils.page_id_from_url(target)
    if page_id:
        return page_id

    raise SystemExit(
        "這條網址裡沒有頁面 id：%s\n"
        "/display/<空間>/<標題> 這種舊連結不帶 id，請改用\n"
        "    confluence_utils.find_page(url, token, '<空間 key>', '<頁面標題>')\n"
        "或在瀏覽器開啟該頁後，從「頁面資訊」取得數字 id。" % target)


def main():
    # Windows 的主控台預設不是 UTF-8，中文會變亂碼或直接丟 UnicodeEncodeError。
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass            # Python 3.6 以下沒有 reconfigure，就維持原狀

    target = sys.argv[1] if len(sys.argv) > 1 else PAGE
    page_id = resolve_page_id(target)

    # 這幾行走 stderr，stdout 就只有內文。
    print("站台     : %s" % CONFLUENCE_URL, file=sys.stderr)
    print("PAT      : %d 字元" % len(CONFLUENCE_TOKEN), file=sys.stderr)
    print("頁面 id  : %s" % page_id, file=sys.stderr)
    print("內文格式 : %s" % BODY_FORMAT, file=sys.stderr)
    print("-" * 60, file=sys.stderr)

    try:
        # 先拿中介資料。Confluence 預設不回內文，所以 expand 要明講要哪幾段。
        page = confluence_utils.get_page_info(
            CONFLUENCE_URL, CONFLUENCE_TOKEN, page_id,
            expand="version,space",
            verify_ssl=VERIFY_SSL)

        print("標題     : %s" % page.get("title", "(無)"), file=sys.stderr)
        print("空間     : %s" % (page.get("space") or {}).get("key", "(無)"),
              file=sys.stderr)
        print("版次     : %s" % (page.get("version") or {}).get("number", "?"),
              file=sys.stderr)

        # 真正要的那一步。沒有內文時回空字串，不是 None 也不是錯誤。
        body = confluence_utils.get_page_body(
            CONFLUENCE_URL, CONFLUENCE_TOKEN, page_id,
            fmt=BODY_FORMAT,
            verify_ssl=VERIFY_SSL)

    except confluence_utils.ConfluenceError as exc:
        # ConfluenceError 帶 code（CONFLUENCE_401、CONFLUENCE_404…），
        # 失敗時那是最有用的一段。
        print("Confluence 呼叫失敗（%s）：%s"
              % (getattr(exc, "code", "CONFLUENCE"), exc), file=sys.stderr)
        return 1

    print("內文長度 : %d 字元" % len(body), file=sys.stderr)
    print("-" * 60, file=sys.stderr)

    if not body:
        # 空字串是「這頁沒有內文」，不是錯誤 —— 但 404 已經在上面拋掉了，所以
        # 走到這裡還是空的，多半是 token 看不到這個空間（Confluence 對沒有權限
        # 的頁面回 404 不回 403，權限不足有時會以「讀得到頁面但讀不到內文」的
        # 形式出現）。
        print("（這一頁沒有內文）", file=sys.stderr)
        return 0

    print(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
