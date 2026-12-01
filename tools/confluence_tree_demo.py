#!/usr/bin/env python3
"""最小可執行的「列出一頁底下的子頁面樹」範例，預設往下走到第三層。

這支不是建置步驟，也不是 Qt 那條呼叫管線的一部分 —— 它只是讓你在命令列上指定
一個起點頁面，把它底下的子頁、孫頁列出來。

    pip install requests
    python tools/confluence_tree_demo.py                    # 用設定區的 ROOT_PAGE
    python tools/confluence_tree_demo.py 123456             # 頁面 id
    python tools/confluence_tree_demo.py "https://host/confluence/display/ENG/Spec"
    python tools/confluence_tree_demo.py 123456 > tree.txt  # stdout 只有那棵樹

「三層」指的是**含起點**：起點、子頁、孫頁。改 TREE_LEVELS 就能加深或變淺。

走樹的是 confluence_utils.get_descendant_pages()，它用 /child/page 逐層往下問，
**一個節點一次請求** —— 寬或深的樹會送很多次，所以設定區留了 MAX_PAGES 當上限。

單一頁面的內容怎麼讀，見 tools/confluence_page_demo.py。
"""

import sys

from urllib.parse import unquote, urlparse

# ===========================================================================
# ⚠️ 設定區：以下都寫死，請改成你自己的值
# ===========================================================================

# Confluence Server 的根網址。
# ⚠️ 不要帶 /display/... 也不要帶 /rest/api，兩種都會變成 404。
#    規則是「取 /display 之前的全部」，例如
#    https://host/confluence/display/ENG/Spec  ->  https://host/confluence
CONFLUENCE_URL = "https://wiki.example.com"

# Confluence 的 personal access token（和 Jira 的 PAT 是兩回事，不能互用）。
CONFLUENCE_TOKEN = "PUT_YOUR_CONFLUENCE_PAT_HERE"

# 沒給命令列參數時的起點頁面。數字 id 或一條頁面網址都可以。
ROOT_PAGE = "123456"

# 含起點共走幾層：3 = 起點 + 子頁 + 孫頁。
# 設 1 就只印起點那一頁（不送任何子頁查詢），設 4 會再往下一層。
TREE_LEVELS = 3

# 要不要連每一頁的內文一起帶回來。
#   True   每一層的查詢都加 expand=body.<格式>，可以順便印出內文長度；
#          請求數不變（還是一個節點一次），但每次回應會大很多
#   False  只拿標題與 id，回應最小
WITH_BODY = True

# WITH_BODY 時要哪一種內文：storage（原始碼）或 view（渲染後，巨集已展開）。
BODY_FORMAT = "storage"

# 子孫頁面的筆數上限，達到就停止往下走。樹比想像中大時，這道上限讓你不會等到
# 天亮 —— 一個節點一次請求，上千個節點就是上千次。None 表示不限。
MAX_PAGES = 500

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


# 這一段和 confluence_page_demo.py 重複 —— 刻意的。範例要能單獨看懂、單獨複製
# 走，兩支互相 import 的話，讀的人得同時開兩個檔案，而且會不小心吃到另一支的
# 設定區。要共用的是 script_utils 裡的東西，不是範例之間。
def resolve_page_id(target):
    """把「使用者給的東西」變成數字 id：數字、帶 id 的網址、或 display 連結。"""
    target = (target or "").strip()
    if not target:
        raise SystemExit("沒有指定起點頁面：請給數字 id 或頁面網址")

    if target.isdigit():
        return target

    page_id = confluence_utils.page_id_from_url(target)
    if page_id:
        return page_id

    # 舊式 /display/<空間>/<標題>：網址裡沒有 id，用空間 + 標題去查。
    parts = [one for one in urlparse(target).path.split("/") if one]
    if "display" in parts:
        rest = parts[parts.index("display") + 1:]
        if len(rest) >= 2:
            space_key = unquote(rest[0])
            title = unquote(rest[1].replace("+", " "))
            print("網址裡沒有 id，改用空間 + 標題尋找：%s / %s"
                  % (space_key, title), file=sys.stderr)

            page = confluence_utils.find_page(
                CONFLUENCE_URL, CONFLUENCE_TOKEN, space_key, title,
                verify_ssl=VERIFY_SSL)
            if page is None:
                raise SystemExit(
                    "空間 %s 裡找不到標題為「%s」的頁面（標題要完全相同；"
                    "頁面改名後舊連結仍可用但查不到）" % (space_key, title))
            return page.get("id") or ""

    raise SystemExit(
        "認不出這是什麼：%s\n"
        "請給數字 id、帶 pageId 的網址，或 /display/<空間>/<標題> 形式的連結。"
        % target)


def body_length(page):
    """從 content 物件挖出內文長度；沒帶內文回 None。

    回 None 而不是 0：「沒有要內文」與「內文是空的」是兩件事，印出來要不一樣。
    """
    body = (page.get("body") or {}).get(BODY_FORMAT)
    if not isinstance(body, dict):
        return None
    value = body.get("value")
    return len(value) if isinstance(value, str) else None


def describe(depth, page, is_root=False):
    """排一行樹狀輸出：縮排、id、標題，以及內文長度（如果有帶）。"""
    indent = "  " * (depth - 1)
    line = "%s%s %s" % (indent, page.get("id", "?"), page.get("title", "(無標題)"))

    if is_root:
        line += "  ← 起點"

    length = body_length(page)
    if length is not None:
        line += "  [%s 字元]" % format(length, ",")

    return line


def main():
    # Windows 的主控台預設不是 UTF-8，中文會變亂碼或直接丟 UnicodeEncodeError。
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass            # Python 3.6 以下沒有 reconfigure，就維持原狀

    # CONFLUENCE_URL 最常見的兩種填錯，先擋下來 —— 兩種的症狀都是 404，而那個
    # 404 看起來像「頁面不存在」，會讓人往 id 的方向查，離成因很遠。
    for bad, why in (("/display/", "/display 是頁面路由，不是站台根"),
                     ("/rest/api", "/rest/api 由模組自己拼，不要自己帶")):
        if bad in CONFLUENCE_URL:
            raise SystemExit(
                "CONFLUENCE_URL 不該包含 %s（%s）。\n目前是：%s\n請改成：%s"
                % (bad, why, CONFLUENCE_URL,
                   CONFLUENCE_URL.split(bad)[0] or "https://<你的站台>"))

    if not isinstance(TREE_LEVELS, int) or TREE_LEVELS < 1:
        raise SystemExit("TREE_LEVELS 必須是大於 0 的整數，目前是 %r" % (TREE_LEVELS,))
    if WITH_BODY and BODY_FORMAT not in confluence_utils.BODY_FORMATS:
        raise SystemExit("BODY_FORMAT 只能是 %s，目前是 %r"
                         % ("、".join(confluence_utils.BODY_FORMATS), BODY_FORMAT))

    target = sys.argv[1] if len(sys.argv) > 1 else ROOT_PAGE

    # TREE_LEVELS 含起點，get_descendant_pages 的 max_depth 數的是起點**底下**
    # 幾層，所以差一。換算只在這一行，別處不必再想這件事。
    max_depth = TREE_LEVELS - 1

    # expand 會套在每一層的查詢上，所以要內文的話整棵樹一次就帶回來了。
    expand = "body.%s" % BODY_FORMAT if WITH_BODY else None

    print("站台     : %s" % CONFLUENCE_URL, file=sys.stderr)
    print("PAT      : %d 字元" % len(CONFLUENCE_TOKEN), file=sys.stderr)
    print("起點     : %s" % target, file=sys.stderr)
    print("層數     : %d（起點 + 往下 %d 層）" % (TREE_LEVELS, max_depth),
          file=sys.stderr)
    print("帶內文   : %s" % ("是（%s）" % BODY_FORMAT if WITH_BODY else "否"),
          file=sys.stderr)
    print("-" * 60, file=sys.stderr)

    try:
        page_id = resolve_page_id(target)

        # 起點那一頁自己要讀一次 —— get_descendant_pages() 只回子孫，不含起點。
        root = confluence_utils.get_page_info(
            CONFLUENCE_URL, CONFLUENCE_TOKEN, page_id,
            expand=expand, verify_ssl=VERIFY_SSL)

        rows = []
        if max_depth >= 1:
            rows = confluence_utils.get_descendant_pages(
                CONFLUENCE_URL, CONFLUENCE_TOKEN, page_id,
                max_depth=max_depth, expand=expand, max_items=MAX_PAGES,
                verify_ssl=VERIFY_SSL)

    except confluence_utils.ConfluenceError as exc:
        # ConfluenceError 帶 code（CONFLUENCE_401、CONFLUENCE_404…），
        # 失敗時那是最有用的一段。
        print("Confluence 呼叫失敗（%s）：%s"
              % (getattr(exc, "code", "CONFLUENCE"), exc), file=sys.stderr)
        return 1

    # 每一層幾筆，印在 stderr 當摘要。
    per_level = {}
    for row in rows:
        per_level[row["depth"]] = per_level.get(row["depth"], 0) + 1

    summary = "、".join("第 %d 層 %d 筆" % (level, per_level[level])
                       for level in sorted(per_level)) or "沒有子頁"
    print("子孫頁面 : 共 %d 筆（%s）" % (len(rows), summary), file=sys.stderr)
    if MAX_PAGES is not None and len(rows) >= MAX_PAGES:
        print("⚠️ 已達 MAX_PAGES=%d 的上限，這棵樹可能還沒走完" % MAX_PAGES,
              file=sys.stderr)
    print("-" * 60, file=sys.stderr)

    # 樹本身走 stdout，可以直接存檔或接管線。
    print(describe(1, root, is_root=True))
    for row in rows:
        # row["depth"] 是「起點底下第幾層」，+1 才是含起點的層號。
        print(describe(row["depth"] + 1, row["page"]))

    return 0


if __name__ == "__main__":
    sys.exit(main())
