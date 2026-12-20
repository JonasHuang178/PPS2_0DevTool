#!/usr/bin/env python3
"""Confluence storage 格式的共用解析。

該放這裡的東西：把一頁的 storage（XHTML）拆成「表格 × 列 × 格 × 段」與「格子
外的那些字」，以及照標頭名稱對欄 —— 不連線、不讀設定檔、不做 UI、不結束行程
（見 openspec/specs/script-envelope）。

不該放這裡的東西：任何一個功能自己的慣例。格子裡的 `1. 2. 3.` 怎麼配對、區段
標題叫什麼名字、超連結要印成 Jira 的 `[文字|網址]` 還是純文字 —— 那些是入口
腳本的事，這裡只留**掛鉤**讓它傳進來。

## 和 confluence_utils 的分工

`confluence_utils` 負責把頁面**拿回來**，回的是 storage 字串；它的模組說明寫明
「這一層刻意不做轉換」。這個模組接在它後面，負責**看懂那個字串**：

    storage = confluence_utils.get_page_body(url, token, page_id)
    tables, texts, spans = confluence_table_utils.read_page(storage)

兩邊刻意分成兩個模組而不是併成一個：`confluence_utils` 的公開函式一律以
`base_url` 與 `token` 開頭（和 jira_utils、gitlab_utils 一致），需要網路、需要
權杖；這裡的每一支都只吃字串、只回資料結構，不碰網路也不碰憑證，拿一段存下來
的 storage 就能單獨測。

## 為什麼用 html.parser 而不是正規表示式

格子裡會有 `<p>`、`<br/>`、`&quot;` 這些東西，巨集甚至會帶一整張表進來。用字串
比對遲早會漏，而漏掉的症狀是「少了一列」—— 看起來像填表的人忘了寫。

## 錯誤怎麼回報

這裡的函式**不拋例外、不寫 log**，而是把毛病 append 進呼叫端給的 `problems`
清單（見 script-envelope 第 268 條「回傳資料結構」）。這樣填表的人一次看到整頁
的問題，而不是修一個、跑一次、再撞下一個。真正不該發生的事（參數型別錯）才留
給 Python 自己的例外。
"""

from html.parser import HTMLParser

__all__ = ["read_page", "table_after", "text_after", "rows_as_dicts",
           "cell_text", "cell_link"]


# ---------------------------------------------------------------------------
# 一、把 storage 裡的表格拆成「列 × 格 × 段」
# ---------------------------------------------------------------------------

# 這些標籤收起來的時候算一個段落界線。少了這一步，<p>1. A</p><p>2. B</p>
# 會黏成 "1. A2. B"，條件就切不開了。
_BLOCK_TAGS = ("p", "li", "div", "h1", "h2", "h3", "h4", "h5", "h6")

_BREAK = "\n"               # 段落界線的記號，只在格子內部用


def _plain_link(shown, anchor):
    """預設的連結呈現：只留顯示文字，網址丟掉。

    這一層**不可以**自己決定要印成 Jira 的 `[文字|網址]`，也不可以去拼頁面的
    網址 —— 拼網址要站台的 base url，而共用模組不准自己讀設定（script-envelope
    第 266 條）。要連結的人自己傳 format_link 進來。

    顯示文字是空的時候退回頁面標題：Confluence 的內部連結常常只有
    `<ri:page ri:content-title="…"/>`，沒有 plain-text-link-body。那種情況下
    回空字串會讓整句話中間憑空少一塊。
    """
    return shown or anchor["title"]


class _TableReader(HTMLParser):
    """從 storage 挑出表格。只收最外層的表，巢狀表的文字併進所在的格。

    用 html.parser 而不是正規表示式：格子裡會有 <p>、<br/>、&quot; 這些東西，
    巨集甚至會帶一整張表進來，用字串比對遲早會漏。

    每一格存的是**段落清單**，因為「輸出條件」和「輸出」要依 1. 2. 3. 切開，
    而那些號碼在 storage 裡是分散在各自的 <p> 或 <li> 裡的。

    每張表記下它在原文裡的位置（行, 欄），這樣才能回答「某段文字之後的第一張
    表是哪一張」—— storage 常常整頁擠成一行，所以位置要連欄一起比。
    """

    def __init__(self, format_link=None):
        HTMLParser.__init__(self, convert_charrefs=True)
        self._format_link = format_link or _plain_link
        self.tables = []        # [{"at": (行, 欄), "rows": [[[段, ...], ...], ...]}]
        self.texts = []         # [((行, 欄), 文字)]，用來找區段標題
        self.spans = []         # 有 colspan/rowspan 的格，欄位會對不起來
        self._open = []         # 表格的巢狀堆疊
        self._rows = None
        self._row = None
        self._cell = None
        self._links = None      # 這一格裡 <a href> 的網址，照出現順序
        self._free = None       # 不在格子裡的那些字，一個區塊收成一筆
        self._free_at = None    # 那一筆是從哪裡開始的（行, 欄）
        self._anchor = None     # 正在收的那個連結，見 _open_anchor

    # -- 標籤 ---------------------------------------------------------------

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._flush_free()          # 表格前面那段字先收起來，位置才排得對
            self._open.append(self.getpos())
            if len(self._open) == 1:
                self._rows = []
            return

        if tag == "br":
            if self._cell is not None:
                self._cell.append(_BREAK)
            elif self._anchor is None:
                self._flush_free()      # 格子外：shift+enter 就是換一段
            return                      # 連結的顯示文字裡不換行

        if tag == "a":
            if self._links is not None:
                # 格子裡：顯示文字照常進 self._cell，網址另外收 ——「純紀錄」的欄
                # 要的是網址，而 Confluence 上貼網址常會被自動換成顯示成頁面標題
                # 的連結。格子不走 _open_anchor，見 _close_anchor 的說明。
                for name, value in attrs:
                    if name == "href" and value:
                        self._links.append(value)
                return
            self._open_anchor(dict(attrs).get("href") or "")
            return

        # Confluence 的內部連結不是 <a>，是 <ac:link>：網址要自己從底下那個
        # <ri:page> 的屬性拼，顯示文字則在 <ac:plain-text-link-body> 的 CDATA
        # 裡（見 unknown_decl）。
        if tag == "ac:link" and self._links is None:
            self._open_anchor("")
            return

        if tag == "ri:page" and self._anchor is not None:
            pairs = dict(attrs)
            self._anchor["title"] = pairs.get("ri:content-title") or ""
            self._anchor["space"] = pairs.get("ri:space-key") or ""
            return

        if len(self._open) != 1:
            return                  # 不在表格裡，或在巢狀表裡

        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell = []
            self._links = []
            for name, value in attrs:
                if name in ("colspan", "rowspan") and value not in (None, "1"):
                    self.spans.append((self.getpos(), name, value))

    def handle_endtag(self, tag):
        if tag == "table":
            if not self._open:
                return
            at = self._open.pop()
            if not self._open:                      # 最外層關起來才收
                self.tables.append({"at": at, "rows": self._rows or []})
                self._rows = None
            return

        if tag in ("a", "ac:link") and self._anchor is not None:
            self._close_anchor()
            return

        if tag in _BLOCK_TAGS:
            if self._cell is not None:
                self._cell.append(_BREAK)
            else:
                self._flush_free()
            return

        if len(self._open) != 1:
            return

        if tag in ("td", "th") and self._cell is not None:
            if self._row is not None:
                self._row.append(_segments("".join(self._cell), self._links))
            self._cell = None
            self._links = None
        elif tag == "tr" and self._row is not None:
            if self._rows is not None:
                self._rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        self._take(data)

    def unknown_decl(self, data):
        """<![CDATA[…]]> 裡的字。

        Confluence 的內部連結把顯示文字放在這裡（<ac:plain-text-link-body>），
        而 html.parser 不把 CDATA 當成文字 —— 不接這個的話整個連結會從說明裡
        憑空消失，報告上只剩前後兩句話，看起來像填表的人漏打了字。
        """
        head = "CDATA["
        if data.startswith(head):
            self._take(data[len(head):])

    # -- 格子外的那些字 -----------------------------------------------------
    #
    # 一個區塊（<p>、<li>、一行…）收成 texts 的**一筆**，不是一塊文字一筆。
    #
    # 一塊一筆的話，句子中間只要有一個連結就會被切成三筆 —— 而 text_after()
    # 把每一筆當成一段，用 \n 接起來，所以「本測項請參考 X 的第三節。」在報告
    # 上會變成三行，第二、三行還沒有行首的星號。

    def _take(self, data):
        """一塊字：在格子裡就進格子，不在就進區塊的暫存。"""
        if self._cell is not None:
            self._cell.append(data)
            return
        if self._free is None:
            self._free = []
            self._free_at = self.getpos()
        self._free.append(data)

    def _flush_free(self):
        """區塊結束：把暫存收成 texts 的一筆。整塊是空白就不收。"""
        if self._free is None:
            return
        if self._anchor is not None:
            self._close_anchor()        # 連結還沒關就遇到區塊結束
        text = " ".join("".join(self._free).split())
        at = self._free_at
        self._free = None
        self._free_at = None
        if text:
            self.texts.append((at, text))

    def _open_anchor(self, url):
        """開始收一個連結。顯示文字照常進暫存，</a> 的時候才換成最終的字。

        記 start 而不是另開一個暫存：連結裡面可能還有 <strong> 這種標籤，而
        那些標籤的文字一樣會經過 _take()。
        """
        if self._anchor is not None:
            return                      # 連結包連結，不是合法的 HTML
        if self._free is None:
            self._free = []
            self._free_at = self.getpos()
        self._anchor = {"url": url, "title": "", "space": "",
                        "start": len(self._free)}

    def _close_anchor(self):
        """把剛剛收到的顯示文字交給 format_link 決定要印成什麼。

        只有格子**外**的文字走這裡。格子裡不換：那些字會原樣進呼叫端的文字
        （案例的「根本原因」「處理方式」都在裡面），而那裡不該出現連結標記。
        """
        anchor = self._anchor
        self._anchor = None
        start = anchor["start"]
        shown = "".join(self._free[start:])
        del self._free[start:]
        self._free.append(self._format_link(shown, anchor))

    def close(self):
        HTMLParser.close(self)
        self._flush_free()              # 最後一塊字沒有收尾的標籤


class _Cell(list):
    """一格：段落清單，外加那一格裡的超連結網址。

    刻意**繼承 list** 而不是換成另一種型別 —— 既有的程式（cell_text、
    split_numbered、rows_as_dicts…）全都把一格當成「段落的清單」在用，改型別
    就得一處一處跟著改，而每一處都是一個改漏的機會。
    """

    def __init__(self, segments, links=None):
        list.__init__(self, segments)
        self.links = list(links or ())


def _segments(raw, links=None):
    """一格的原文 → _Cell。每一段內部的空白收成一個空格，空段丟掉。"""
    out = []
    for piece in raw.split(_BREAK):
        text = " ".join(piece.split())
        if text:
            out.append(text)
    return _Cell(out, links)


def cell_text(cell):
    """一格的全部文字（段落用空格接起來）。不需要分段的欄位用這個。"""
    return " ".join(cell)


def cell_link(cell):
    """一格裡第一條超連結的網址；沒有超連結就回那一格的文字。

    回文字而不是空字串：填的人直接打單號（PPS-1234）而不是貼網址，那也是有效
    的紀錄，不該因為「不是連結」就丟掉。
    """
    links = getattr(cell, "links", None)
    if links:
        return links[0]
    return cell_text(cell)


def read_page(storage, format_link=None):
    """解析一次 storage，回 (表格清單, 文字清單, colspan/rowspan 的格)。

    format_link(shown, anchor) 決定格子**外**的超連結要印成什麼。anchor 是
    {"url", "title", "space"}：`url` 是 <a href> 的網址（Confluence 的內部連結
    沒有這個，是空字串），`title` 與 `space` 來自 <ri:page>，要自己拼網址的人
    用得到。不給就只留顯示文字（見 _plain_link）。

    格子**裡**的連結不走這裡 —— 那些字會原樣進呼叫端的文字，網址另外收在
    cell.links，用 cell_link() 取。
    """
    reader = _TableReader(format_link)
    reader.feed(storage)
    reader.close()
    return reader.tables, reader.texts, reader.spans


def table_after(tables, texts, name, problems):
    """找「文字就是 name 的那一行之後的第一張表」。找不到回 None。

    name 要**完全相同**（剝掉項目符號與前後空白之後）。不做模糊比對：區段標題
    認錯的代價是整張表被套上另一組欄位，而那會變成「標頭少了六欄」這種看起來像
    別的毛病的訊息。
    """
    hits = [at for at, text in texts if text.strip(" -*·•\t") == name]
    if not hits:
        problems.append("頁面上找不到區段標題「%s」（要完全相同，不能帶冒號"
                        "或其他標點）" % name)
        return None

    at = min(hits)
    later = [one for one in tables if one["at"] > at]
    if not later:
        problems.append("找到區段標題「%s」，但它後面沒有表格" % name)
        return None

    return min(later, key=lambda one: one["at"])


def text_after(texts, tables, name, stops=()):
    """找「文字就是 name 的那一行之後的那段文字」。沒有那一行回 ""。

    到 **stops 裡的某個標題或第一張表**為止，哪個先到算哪個 —— 否則一個區段會
    把後面那一個區段的標題也一起吃進來。stops 是呼叫端自己那幾個區段標題的
    名字，這一層不知道它們叫什麼。

    找不到不算錯，所以不收 problems：中間層的頁面本來就不會寫這一段。
    """
    hits = [at for at, text in texts if text.strip(" -*·•\t") == name]
    if not hits:
        return ""

    at = min(hits)
    end = min([one["at"] for one in tables if one["at"] > at] or [None])

    out = []
    for where, text in texts:
        if where <= at:
            continue
        if end is not None and where > end:
            break
        if text.strip(" -*·•\t") in stops:
            break
        out.append(text)

    return "\n".join(out).strip()


# ---------------------------------------------------------------------------
# 二、照標頭的名稱對欄
# ---------------------------------------------------------------------------

def rows_as_dicts(table, fields, where, problems, optional=None):
    """把一張表變成 [{欄位鍵: 段落清單}, ...]，第一列當標頭。

    對欄靠的是標頭的**名稱**，不是第幾欄 —— 所以頁面上欄位的順序可以調、
    可以多一欄備註，解析不受影響。沒有名字的欄（標頭那一格是空的）直接忽略，
    那通常是畫表格時多留的一欄。

    optional 裡的欄**有就收、沒有也不報錯**，而且那一列沒有這一欄時鍵不存在，
    不是空字串 —— 「這張表沒有這一欄」和「這一格是空的」要分得出來。
    """
    rows = table["rows"]
    if not rows:
        problems.append("%s 的表格是空的" % where)
        return []

    optional = optional or {}
    header = [cell_text(cell) for cell in rows[0]]
    wanted = dict((label, key) for key, label in fields.items())
    wanted.update(dict((label, key) for key, label in optional.items()))

    index = {}
    for position, label in enumerate(header):
        if not label:
            continue                            # 沒有名字的欄：忽略
        key = wanted.get(label)
        if key is None:
            continue                            # 多出來的欄（備註…）：忽略
        if key in index:
            problems.append("%s 的標頭有兩欄都叫「%s」" % (where, label))
            continue
        index[key] = position

    # 只有必填欄會算「少了」—— optional 的欄不在就是不在。
    missing = [fields[key] for key in sorted(fields) if key not in index]
    if missing:
        problems.append(
            "%s 的標頭少了這些欄：%s（目前讀到的標頭是 %s）"
            % (where, "、".join(missing), "｜".join(header) or "(空的)"))
        return []

    out = []
    for number, row in enumerate(rows[1:], start=2):
        if not any(cell for cell in row):
            continue                            # 整列空白：當成排版用的空列
        if len(row) != len(header):
            problems.append(
                "%s 第 %d 列有 %d 格，標頭有 %d 欄 —— 對不起來，多半是合併了"
                "儲存格" % (where, number, len(row), len(header)))
            continue
        out.append(dict([(key, row[position]) for key, position in index.items()]
                        + [("_row", number)]))
    return out
