#!/usr/bin/env python3
"""最小可執行的「讀一頁 Confluence 內容」範例。

這支不是建置步驟，也不是 Qt 那條呼叫管線的一部分 —— 它只是讓你在命令列上指定
一個頁面，把內容印出來，用來確認網址、PAT 與權限到底通不通。

    pip install requests
    python tools/confluence_page_demo.py                    # 用設定區的 PAGE
    python tools/confluence_page_demo.py 123456             # 頁面 id
    python tools/confluence_page_demo.py "https://wiki.example.com/pages/viewpage.action?pageId=123456"
    python tools/confluence_page_demo.py "https://wiki.example.com/display/ENG/Release+Notes"
    python tools/confluence_page_demo.py 123456 > page.html # stdout 只有內文

三種形式都收：數字 id、帶 pageId 的網址、以及 /display/<空間>/<標題> 這種舊式
連結（網址裡沒有 id，改用空間 + 標題去查，所以會多一次請求）。

拿到 id 之後就是**一次** GET，標題、版次、空間與內文一起拿回來：

    <站台>/rest/api/content/<id>?expand=body.storage,version,space

expand 可以一次要好幾段，所以「先看 version 與 title，再看內文」不需要兩次
請求 —— 標題在預設回應裡就有，版次與空間各加一段 expand 即可。

認證、重試、退避、分頁、錯誤轉換全部交給 script_utils/confluence_utils.py，
這裡一行都不重寫。

stdout 只有內文，其餘訊息走 stderr，所以可以直接往後接管線或存檔。
"""

import sys

from urllib.parse import unquote, urlparse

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


def space_and_title_from_url(page_url):
    """從 /display/<空間>/<標題> 取出 (空間 key, 標題)。不是那種形式回 (None, None)。

    這是 Confluence Server 舊式的頁面連結，網址裡**沒有** id，但空間與標題都在
    路徑上，而那正好是 find_page() 要的兩個參數：

        /display/ENG/Release+Notes      → ("ENG", "Release Notes")
        /confluence/display/ENG/Spec    → ("ENG", "Spec")

    標題裡的空白在網址上是 "+"，其餘字元是百分號編碼，所以兩種都要還原。
    只取 /display/ 後面的頭兩段：正常的 display 連結就是這兩段。
    """
    parts = [one for one in urlparse(page_url).path.split("/") if one]
    if "display" not in parts:
        return (None, None)

    rest = parts[parts.index("display") + 1:]
    if len(rest) < 2:
        return (None, None)

    space_key = unquote(rest[0])
    title = unquote(rest[1].replace("+", " "))
    return (space_key or None, title or None)


def resolve_page_id(target):
    """把「使用者給的東西」變成數字 id。

    三條路，由不花錢的往花錢的排：

      1. 本來就是數字 id            → 直接用
      2. 網址裡帶得出 id            → page_id_from_url()，純函式不連線
      3. /display/<空間>/<標題>     → find_page()，**要連一次**才知道 id

    第 3 條是為了讓你直接貼瀏覽器上的網址：那種連結裡沒有 id，以前得去看頁面
    原始碼的 ajs-page-id 才拿得到。
    """
    target = (target or "").strip()
    if not target:
        raise SystemExit("沒有指定頁面：請給數字 id 或頁面網址")

    # 1. 本來就是數字 id。
    if target.isdigit():
        return target

    # 2. 網址裡帶得出 id（?pageId=、/pages/<id>/…）。
    page_id = confluence_utils.page_id_from_url(target)
    if page_id:
        return page_id

    # 3. 舊式 display 連結：用空間 + 標題去查。
    space_key, title = space_and_title_from_url(target)
    if space_key and title:
        print("網址裡沒有 id，改用空間 + 標題尋找：%s / %s"
              % (space_key, title), file=sys.stderr)

        page = confluence_utils.find_page(
            CONFLUENCE_URL, CONFLUENCE_TOKEN, space_key, title,
            verify_ssl=VERIFY_SSL)

        if page is None:
            raise SystemExit(
                "空間 %s 裡找不到標題為「%s」的頁面。\n"
                "標題要**完全相同**（含大小寫與全半角），請對照瀏覽器上那一頁的"
                "實際標題；\n網址上的標題有時是舊標題 —— 頁面改名後舊連結仍然"
                "可用，但查不到。" % (space_key, title))

        page_id = page.get("id")
        if not page_id:
            raise SystemExit("找到頁面了，但回應裡沒有 id，無法繼續")

        print("找到了，id = %s" % page_id, file=sys.stderr)
        return page_id

    raise SystemExit(
        "認不出這是什麼：%s\n"
        "請給數字 id、帶 pageId 的網址，或 /display/<空間>/<標題> 形式的連結。"
        % target)


def main():
    # Windows 的主控台預設不是 UTF-8，中文會變亂碼或直接丟 UnicodeEncodeError。
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass            # Python 3.6 以下沒有 reconfigure，就維持原狀

    # CONFLUENCE_URL 最常見的兩種填錯，先擋下來 —— 兩種的症狀都是 404，而那個
    # 404 看起來像「頁面不存在」，會讓人往 id 的方向查，離成因很遠。
    #
    # /display 不是 context path，它是 Confluence 顯示頁面的路由：
    #     https://host/confluence/display/ENG/Spec  →  填 https://host/confluence
    #     https://host/display/ENG/Spec             →  填 https://host
    # 規則就是「取 /display 之前的全部」。
    for bad, why in (("/display/", "/display 是頁面路由，不是站台根"),
                     ("/rest/api", "/rest/api 由模組自己拼，不要自己帶")):
        if bad in CONFLUENCE_URL:
            raise SystemExit(
                "CONFLUENCE_URL 不該包含 %s（%s）。\n目前是：%s\n請改成：%s"
                % (bad, why, CONFLUENCE_URL,
                   CONFLUENCE_URL.split(bad)[0] or "https://<你的站台>"))

    target = sys.argv[1] if len(sys.argv) > 1 else PAGE

    # 這幾行走 stderr，stdout 就只有內文。
    print("站台     : %s" % CONFLUENCE_URL, file=sys.stderr)
    print("PAT      : %d 字元" % len(CONFLUENCE_TOKEN), file=sys.stderr)
    print("指定的頁面: %s" % target, file=sys.stderr)
    print("內文格式 : %s" % BODY_FORMAT, file=sys.stderr)
    print("-" * 60, file=sys.stderr)

    try:
        # id 可能要連一次才問得出來（display 連結走 find_page），所以放在 try 裡。
        page_id = resolve_page_id(target)

        # 一次請求，標題／版次／空間／內文一起拿。打的是
        #     <站台>/rest/api/content/<id>?expand=body.<格式>,version,space
        #
        # Confluence 預設不回內文與版次，所以 expand 一定要明講 —— 而它對不
        # 認得的 expand 不報錯、只是安靜地不回那一段，所以下面自己先檢查
        # BODY_FORMAT，否則內文會是空字串而讓人以為頁面是空的。
        #
        # 用 get_page_info 而不是 get_page_body：後者只回內文字串，要連標題與
        # 版次一起拿就得再送一次請求。這裡寧可自己從回應裡挖那一段。
        if BODY_FORMAT not in confluence_utils.BODY_FORMATS:
            raise SystemExit("BODY_FORMAT 只能是 %s，目前是 %r"
                             % ("、".join(confluence_utils.BODY_FORMATS),
                                BODY_FORMAT))

        expand = "body.%s,version,space" % BODY_FORMAT
        print("請求     : %s/rest/api/content/%s?expand=%s"
              % (CONFLUENCE_URL.rstrip("/"), page_id, expand),
              file=sys.stderr)

        page = confluence_utils.get_page_info(
            CONFLUENCE_URL, CONFLUENCE_TOKEN, page_id,
            expand=expand,
            verify_ssl=VERIFY_SSL)

        # 先報中介資料：標題在預設回應裡就有，版次與空間來自 expand。
        print("標題     : %s" % page.get("title", "(無)"), file=sys.stderr)
        print("版次     : %s" % (page.get("version") or {}).get("number", "?"),
              file=sys.stderr)
        print("空間     : %s" % (page.get("space") or {}).get("key", "(無)"),
              file=sys.stderr)

        # 再挖內文。沒有內文時是空字串，不是 None 也不是錯誤。
        body = ((page.get("body") or {}).get(BODY_FORMAT) or {}).get("value") or ""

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
