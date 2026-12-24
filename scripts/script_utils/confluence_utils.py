#!/usr/bin/env python3
"""Confluence REST 的共用 API。

該放這裡的東西：對 Confluence REST API 的呼叫封裝（頁面、內文、子頁、CQL
搜尋），以資料結構回傳，不做 UI、不讀設定檔、不結束行程 —— 與其他共用模組
遵守同一組規則（見 openspec/specs/script-envelope）。

不該放這裡的東西：只服務單一應用功能的邏輯。那屬於該功能自己的目錄。

## 呼叫形狀

所有需要連線的公開函式，前兩個參數都是 `base_url` 與 `token`，與 jira_utils、
gitlab_utils 一致：

    text = confluence_utils.get_page_body(cfg["Confluence_Server_URL"],
                                          cfg["Confluence_Access_Token"],
                                          "123456")

認證走 `Authorization: Bearer <token>`（Confluence Server 的 personal access
token），和 jira_utils 同一套機制，但**權杖是各自獨立的** —— Confluence 的 PAT
不能拿去打 Jira，反過來也不行，所以設定檔要有兩組
（`Confluence_Server_URL` / `Confluence_Access_Token`）。權杖只進標頭，不進
log、不進 URL query —— query 會被伺服器與代理記進存取紀錄。

## API 版本

打的是 **`/rest/api/`**，也就是 Confluence **Server** 那一套；這個專案只對
Server 版，沒有 Data Center 也沒有 Cloud 的需求。

Cloud 的根路徑會多一層 `/wiki`（`/wiki/rest/api/`），而且另有一套形狀完全不同
的 `/wiki/api/v2/` —— 真要改打 Cloud 時，改動集中在 _API_PATH，公開介面不必動。

和 Jira 不同的是，**內文格式就是 storage（XHTML）字串**，沒有 Jira v2/v3 那種
「字串變成 ADF 巢狀 JSON」的斷層，所以這裡不需要那道守衛。

## 內文有三種格式，差別很大

`get_page_body()` 的 fmt 參數：

    storage       Confluence 的原生儲存格式。XHTML，巨集是 <ac:structured-macro>
                  的標籤，**不會展開**。這是頁面的原始碼，也是預設值。
    view          伺服器渲染後的 HTML，巨集**已展開**成實際內容。
    export_view   匯出用的渲染 HTML，比 view 少一些站台層的包裝。

要「頁面上看到的字」就用 view；要「頁面實際存了什麼」就用 storage。拿 storage
當 view 用的症狀是「巨集裡的表格怎麼都抓不到」—— 那些內容不在頁面裡，是渲染
時才長出來的。

三種都是**標記語言**，不是純文字。要純文字請由呼叫端自己處理 —— 這一層刻意不
做轉換：該保留表格結構還是攤平、巨集要不要留、清單符號怎麼辦，每個功能的答案
都不一樣，共用模組先砍一刀的話下一個呼叫端就得繞過去。

要把 storage 拆成**表格**（列 × 格 × 段）或抓格子外的文字，用
`confluence_table_utils` —— 它接在這一支後面，只吃字串、不連線：

    storage = confluence_utils.get_page_body(url, token, page_id)
    tables, texts, spans = confluence_table_utils.read_page(storage)

**寫入時格式不同**：只有 storage 與 wiki 能寫（見 BODY_WRITE_FORMATS）。
view 與 export_view 是渲染結果，寫回去會被當字面文字存起來。

## 共用的底層

建立 session、逾時、重試、JSON 解析與例外基底在 http_utils，與 gitlab_utils、
jira_utils 共用一份。留在這裡的是 Confluence 自己的部分：Bearer 認證、API 根
路徑、錯誤訊息怎麼挖（Confluence 放在 message，Jira 放在 errorMessages /
errors，GitLab 放在 message），以及 start / limit / _links.next 的分頁機制。

## 相依

需要 **requests**（見 requirements.txt）。匯入失敗時不在 import 階段爆掉，而是
延到真正呼叫時由 http_utils.require_requests() 拋出 ConfluenceError —— 入口腳本
的匯入發生在 script_io.run() 之前，在那裡拋例外不會有結果 JSON，Qt 端只會顯示
「腳本沒有回傳結果 (exit code 1)」，完全看不出是少裝了套件。
"""

import os
import re

from urllib.parse import parse_qs, unquote, urlparse

from script_utils import http_utils
from script_utils import logger

__all__ = [
    "ConfluenceError",
    "request",
    "get_paged",
    "page_id_from_url",
    "get_page_info",
    "get_page_body",
    "find_page",
    "get_child_pages",
    "get_descendant_pages",
    "search_pages",
    "create_page",
    "update_page",
    "ensure_page",
    "get_page_attachments",
    "attachment_download_url",
    "download_page_attachment",
]


DEFAULT_TIMEOUT = http_utils.DEFAULT_TIMEOUT

# Confluence Server。Cloud 要多一層 /wiki，見模組說明。
_API_PATH = "/rest/api"

# Confluence 的 limit 多數端點吃到 100（再大伺服器會自己壓回來）。
_PAGE_SIZE = 100

# 分頁的硬上限，防止伺服器回傳異常的 _links.next 時無限迴圈。
_MAX_PAGES = 1000

# get_page_body() 認得的內文格式，見模組說明。
BODY_FORMATS = ("storage", "view", "export_view", "styled_view")

# **可以寫回去**的內文格式。view 與 export_view 不在裡面：那是渲染結果，
# 寫回去 Confluence 會把整段 HTML 當字面文字存起來，頁面上就會看到一堆標籤。
BODY_WRITE_FORMATS = ("storage", "wiki")


class ConfluenceError(http_utils.HttpError):
    """Confluence 呼叫失敗。

    `code` 由基底依 CODE_PREFIX 產生，形如 `CONFLUENCE_401`；沒有 HTTP 狀態碼時
    （連線失敗、逾時、少裝套件）為 `CONFLUENCE_ERROR`。入口腳本可以直接：

        except confluence_utils.ConfluenceError as exc:
            script_io.reply_fail(str(exc), code=exc.code)
    """

    CODE_PREFIX = "CONFLUENCE"


# --- 內部 ------------------------------------------------------------------

def _api_root(base_url):
    """https://wiki.example.com/ -> https://wiki.example.com/rest/api"""
    if not isinstance(base_url, str) or not base_url.strip():
        raise ConfluenceError("Confluence 伺服器網址不可為空")
    return base_url.strip().rstrip("/") + _API_PATH


def _site_root(base_url):
    """伺服器根網址，用來把 _links 裡的相對路徑拼成完整網址。"""
    if not isinstance(base_url, str) or not base_url.strip():
        raise ConfluenceError("Confluence 伺服器網址不可為空")
    return base_url.strip().rstrip("/")


def _new_session(token):
    """建立帶 Bearer 認證標頭的 session。"""
    if not isinstance(token, str) or not token.strip():
        raise ConfluenceError("Confluence 存取權杖不可為空")

    return http_utils.new_session({"Authorization": "Bearer %s" % token})


def _parse_error_message(response):
    """從 Confluence 的錯誤回應裡挖出可讀的說明。

    Confluence 的錯誤體比 Jira 單純，但有兩種形狀：

        {"statusCode": 404, "message": "No content found with id 123"}
        {"statusCode": 403, "message": "...", "reason": "Forbidden"}

    挖不出來時回空字串讓呼叫端只給狀態碼 —— 不要把整頁 HTML 錯誤頁塞進結果
    JSON（規格要求 message 是單行）。
    """
    try:
        body = response.json()
    except ValueError:
        return ""

    if not isinstance(body, dict):
        return ""

    parts = []
    for key in ("message", "reason"):
        value = body.get(key)
        if isinstance(value, str) and value.strip():
            parts.append(value.strip())

    # 巢狀的 data.errors（驗證失敗時才有）。
    data = body.get("data")
    if isinstance(data, dict):
        errors = data.get("errors")
        if isinstance(errors, list):
            for one in errors:
                if isinstance(one, dict):
                    nested = one.get("message")
                    if isinstance(nested, dict):
                        nested = nested.get("translation")
                    if isinstance(nested, str) and nested.strip():
                        parts.append(nested.strip())

    return "；".join(parts)


def _check_response(response, url):
    if response.status_code < 400:
        return

    detail = _parse_error_message(response)
    hint = ""
    if response.status_code == 401:
        hint = "：token 無效或已過期"
    elif response.status_code == 403:
        hint = "：token 權限不足，或該空間限制了檢視權限"
    elif response.status_code == 404:
        # Confluence 的 404 很常見而且有兩種意思，分不出來時兩種都講。
        hint = "：找不到該頁面，或 token 沒有檢視權限（Confluence 對沒有權限的"\
               "頁面也回 404，不回 403）"

    message = "Confluence 回應 %d%s" % (response.status_code, hint)
    if detail:
        message += "（%s）" % " ".join(detail.split())

    raise ConfluenceError(message, status_code=response.status_code, url=url)


def _guard_html(response, url):
    """Confluence Server 前面若有 SSO，未通過認證時可能回 200 + 登入頁 HTML。

    不擋的話，JSON 解析會失敗並報「回應不是合法的 JSON」—— 那句話指不出真正的
    成因，使用者會往「Confluence 壞了」的方向查。
    """
    if "html" in response.headers.get("Content-Type", "").lower():
        raise ConfluenceError(
            "收到 HTML 而不是 JSON，多半是被導去登入頁："
            "請確認 token 有效，且這台 Confluence 不需要另外的網頁登入",
            status_code=response.status_code, url=url)


# --- 通用呼叫 --------------------------------------------------------------

def request(base_url, token, method, path, params=None, json_body=None,
            timeout=DEFAULT_TIMEOUT, verify_ssl=True):
    """對任意 Confluence API 端點送出一次請求，回傳解析後的資料結構。

    path 是 /rest/api 之後的部分，例如 "/content/123456"。

    這支是刻意保留的逃生口：需要的端點還沒有對應的封裝時，呼叫端不必等人補
    函式，也不必自己重寫一次認證、重試與錯誤轉換。

    verify_ssl 預設開啟，也收 CA 憑證檔的路徑（requests 原生支援）。內部 CA 的
    正解是給 CA 路徑，不是把驗證關掉。
    """
    http_utils.require_requests(ConfluenceError)

    url = _api_root(base_url) + path
    session = _new_session(token)
    try:
        logger.debug("Confluence %s %s", method, url)
        response = http_utils.send(session, method, url, params, json_body,
                                   timeout, verify_ssl, ConfluenceError)
        _check_response(response, url)
        _guard_html(response, url)
        return http_utils.parse_json(response, url, ConfluenceError)
    finally:
        session.close()


def get_paged(base_url, token, path, params=None, items_key="results",
              max_items=None, timeout=DEFAULT_TIMEOUT, verify_ssl=True):
    """取得一個分頁端點的全部項目，回傳 list。

    Confluence 的分頁和 Jira、GitLab 都不一樣，三者都無法共用：

        GitLab      看 X-Next-Page 標頭
        Jira        用 startAt / total 推進
        Confluence  用 start / limit 推進，並以 `_links.next` 是否存在判斷還有沒有

    以 `_links.next` 為主、「這頁沒滿」為輔：Confluence 的 `size` 是**這一頁**的
    筆數不是總數（沒有 total 可看），只靠「這頁空了」會在最後多送一次請求。

    items_key 預設 "results"，Confluence 幾乎所有分頁端點都用這個欄位名；留著
    參數是因為逃生口可能打到不照慣例的端點。

    端點直接回傳陣列時原樣回傳，不強求分頁結構。

    max_items 為「可能很大」的查詢設上限，達到即停止翻頁。None 表示不限。
    另有 _MAX_PAGES 作為硬上限：伺服器回傳異常的 next 連結時，沒有這道防線會
    變成無限迴圈，而使用者看到的只是一個永遠不結束的進度條。
    """
    http_utils.require_requests(ConfluenceError)

    url = _api_root(base_url) + path
    query = dict(params or {})
    limit = int(query.setdefault("limit", _PAGE_SIZE))

    items = []
    session = _new_session(token)
    try:
        start = int(query.get("start") or 0)
        for _ in range(_MAX_PAGES):
            query["start"] = start
            logger.debug("Confluence GET %s（start=%d）", url, start)

            response = http_utils.send(session, "GET", url, query, None,
                                       timeout, verify_ssl, ConfluenceError)
            _check_response(response, url)
            _guard_html(response, url)

            body = http_utils.parse_json(response, url, ConfluenceError)
            if body is None:
                break

            # 不分頁的端點直接回陣列。
            if isinstance(body, list):
                items.extend(body)
                break

            if not isinstance(body, dict):
                raise ConfluenceError(
                    "該端點的回應不是物件或陣列，無法分頁：%s" % path, url=url)

            page = body.get(items_key)
            if page is None:
                raise ConfluenceError(
                    "回應中沒有欄位 %r，請確認 items_key 是否正確（可用的有：%s）"
                    % (items_key, "、".join(sorted(body.keys())) or "無"),
                    url=url)
            if not isinstance(page, list):
                raise ConfluenceError("回應的 %r 不是清單，無法分頁：%s"
                                      % (items_key, path), url=url)

            items.extend(page)
            if max_items is not None and len(items) >= max_items:
                return items[:max_items]

            has_next = isinstance(body.get("_links"), dict) and \
                body["_links"].get("next")
            if not page or not has_next or len(page) < limit:
                break

            start += len(page)
        else:
            logger.warn("Confluence 分頁超過 %d 頁，提前停止：%s",
                        _MAX_PAGES, path)
    finally:
        session.close()

    logger.debug("Confluence %s 取得 %d 筆", path, len(items))
    return items


# --- 從網址認出頁面 ---------------------------------------------------------

# /pages/123456/Title 與 /spaces/KEY/pages/123456/Title 兩種路徑形式。
_URL_ID_PATTERN = re.compile(r"/pages/(?:[^/]+/)*?(\d+)(?:/|$)")


def page_id_from_url(page_url):
    """從 Confluence 頁面網址取出 pageId，取不到回傳 None。**不連線。**

    使用者手上通常只有一條從瀏覽器複製的連結，而 API 要的是數字 id。這支把
    常見的幾種形式都認下來：

        .../pages/viewpage.action?pageId=123456          → "123456"
        .../spaces/ENG/pages/123456/Release+Notes        → "123456"
        .../pages/123456/Release+Notes                   → "123456"
        .../display/ENG/Release+Notes                    → None（網址裡沒有 id）

    最後那種是舊版的 tiny / display 連結，網址裡根本沒有 id，只有空間與標題
    —— 那種情況請改用 find_page(space_key, title)，標題就是網址最後一段把
    "+" 換回空白、再做一次百分號解碼。

    回 None 而不是拋例外：「這條連結裡沒有 id」是呼叫端要分流處理的正常情況，
    不是錯誤。拋例外會逼每個呼叫點包一層 try。
    """
    if not isinstance(page_url, str) or not page_url.strip():
        return None

    parsed = urlparse(page_url.strip())

    # ?pageId=123456，大小寫依 Confluence 實際產生的連結為準，這裡寬鬆一點。
    for key, values in parse_qs(parsed.query).items():
        if key.lower() == "pageid" and values and values[0].strip().isdigit():
            return values[0].strip()

    match = _URL_ID_PATTERN.search(unquote(parsed.path))
    if match:
        return match.group(1)

    return None


# --- 頁面 -------------------------------------------------------------------

def get_page_info(base_url, token, page_id, expand=None,
                  timeout=DEFAULT_TIMEOUT, verify_ssl=True):
    """取得一個頁面的資訊。page_id 是數字 id（字串或 int 都收）。

    expand 指定要連帶展開哪些區塊（字串或字串序列），None 表示不展開 ——
    **Confluence 預設只回中介資料，不含內文**，要內文一定要
    expand="body.storage"（或改用 get_page_body()）。常用的有：

        body.storage      原生儲存格式的內文
        body.view         渲染後的 HTML 內文
        version           版次（更新頁面時要帶，見模組說明）
        space             所屬空間
        ancestors         祖先頁面，用來還原頁面在樹上的位置
        children.page     子頁面（只有第一頁，要全部請用 get_child_pages()）

    回傳 Confluence 原樣的 content 物件，不挑欄位也不攤平巢狀結構 —— 挑欄位是
    呼叫端的決定，共用模組先砍的話下一個呼叫端就得回來改這裡。
    """
    identifier = _clean_page_id(page_id)

    params = {}
    if expand:
        params["expand"] = expand if isinstance(expand, str) else ",".join(expand)

    return request(base_url, token, "GET", "/content/%s" % identifier,
                   params=params or None, timeout=timeout, verify_ssl=verify_ssl)


def _clean_page_id(page_id):
    """把 page_id 正規化成字串，順便擋掉空值與不是 id 的東西。

    擋在這裡而不是讓它拼進網址：頁面 id 打錯時 Confluence 回的是 404，訊息會說
    「找不到該頁面」，而真正的問題是呼叫端傳了一條網址或一個 None 進來。
    """
    if isinstance(page_id, int):
        return str(page_id)
    if not isinstance(page_id, str) or not page_id.strip():
        raise ConfluenceError("頁面 id 不可為空")

    identifier = page_id.strip()
    if not identifier.isdigit():
        raise ConfluenceError(
            "頁面 id 必須是數字，收到 %r。如果手上是一條頁面網址，"
            "請先用 page_id_from_url() 取出 id" % identifier)
    return identifier


def get_page_body(base_url, token, page_id, fmt="storage",
                  timeout=DEFAULT_TIMEOUT, verify_ssl=True):
    """取得一個頁面的內文，回傳字串。

    只向伺服器要指定的那一種內文，不把整個頁面的所有展開區塊都拉回來。

    fmt 是 storage／view／export_view／styled_view 之一，三種格式的差別見模組
    說明 —— 要「頁面上看到的字」用 view，要「頁面實際存了什麼」用 storage。
    回傳的是**標記語言**（XHTML 或 HTML），不是純文字 —— 要轉純文字由呼叫端
    自己處理，理由見模組說明。

    **沒有內文時回傳空字串**，不是 None 也不是錯誤 —— 「這頁是空的」是正常
    狀態，讓呼叫端每次都要先判斷 None 只是把同一段 if 複製到每個呼叫點。

    fmt 打錯在這裡就擋掉，不送出去換一個看不懂的結果：Confluence 對不認得的
    expand 不會報錯，它只是**安靜地不回那一段**，於是這支會回空字串，而呼叫端
    會以為頁面是空的。那種錯誤沒有任何訊息，最難查。
    """
    if fmt not in BODY_FORMATS:
        raise ConfluenceError("內文格式只能是 %s，收到 %r"
                              % ("、".join(BODY_FORMATS), fmt))

    page = get_page_info(base_url, token, page_id, expand="body.%s" % fmt,
                         timeout=timeout, verify_ssl=verify_ssl)

    body = ((page or {}).get("body") or {}).get(fmt) or {}
    value = body.get("value")

    if value is None:
        return ""
    if isinstance(value, str):
        return value

    raise ConfluenceError("body.%s.value 不是字串，收到 %s"
                          % (fmt, type(value).__name__))


def find_page(base_url, token, space_key, title, expand=None,
              timeout=DEFAULT_TIMEOUT, verify_ssl=True):
    """用「空間 + 標題」找一個頁面，回傳 content 物件；找不到回傳 None。

    手上只有一條 /display/SPACE/Title 形式的舊連結（網址裡沒有 id）時走這條。
    標題要**完全相同**，Confluence 這個端點本來就是精確比對，不是模糊搜尋 ——
    要模糊找請用 search_pages() 配 CQL 的 ~。

    expand 的意義同 get_page_info()，傳 "body.storage" 就能一次把內文帶回來，
    省掉「先找 id 再讀內文」的第二次請求。

    回 None 而不是拋例外：「這個標題還沒有頁面」是呼叫端要分流的正常情況
    （例如據此決定要不要建頁），不是錯誤。

    同一個空間裡標題不會重複（Confluence 強制唯一），所以比對到多筆時取第一筆
    並記一筆警告 —— 真的出現多筆表示打到的不是同一個空間，那值得留下痕跡。
    """
    if not isinstance(space_key, str) or not space_key.strip():
        raise ConfluenceError("空間 key 不可為空")
    if not isinstance(title, str) or not title.strip():
        raise ConfluenceError("頁面標題不可為空")

    params = {
        "spaceKey": space_key.strip(),
        "title": title.strip(),
        "type": "page",
    }
    if expand:
        params["expand"] = expand if isinstance(expand, str) else ",".join(expand)

    logger.debug("Confluence 以空間 %s + 標題尋找頁面", space_key.strip())
    results = get_paged(base_url, token, "/content", params=params,
                        max_items=10, timeout=timeout, verify_ssl=verify_ssl)

    if not results:
        logger.debug("空間 %s 裡沒有標題為該值的頁面", space_key.strip())
        return None

    if len(results) > 1:
        logger.warn("空間 %s 裡有 %d 個頁面符合同一個標題，取第一個（id=%s）",
                    space_key.strip(), len(results),
                    results[0].get("id", "?"))

    return results[0]


def get_child_pages(base_url, token, page_id, expand=None, max_items=None,
                    timeout=DEFAULT_TIMEOUT, verify_ssl=True):
    """列出一個頁面的**直接**子頁面，回傳 content 物件清單。

    只有一層，不遞迴。要往下走好幾層請用 get_descendant_pages()，深度在那裡是
    一個明講的參數 —— 共用模組不替呼叫端決定要走多深，但「怎麼走」可以共用。

    沒有子頁時回傳空清單，不是錯誤。
    """
    identifier = _clean_page_id(page_id)

    params = {}
    if expand:
        params["expand"] = expand if isinstance(expand, str) else ",".join(expand)

    return get_paged(base_url, token, "/content/%s/child/page" % identifier,
                     params=params or None, max_items=max_items,
                     timeout=timeout, verify_ssl=verify_ssl)


def get_descendant_pages(base_url, token, page_id, max_depth=1, expand=None,
                         max_items=None, timeout=DEFAULT_TIMEOUT,
                         verify_ssl=True):
    """往下走 max_depth 層，回傳每個子孫頁面一筆。

    回傳的是 [{"depth": 幾層, "parent_id": 父頁 id, "page": 原樣物件}, ...]，
    深度優先、同一層照 Confluence 給的順序。

    **不含起點那一頁** —— 起點是你本來就有的東西，要它的資料請自己呼叫
    get_page_info()。所以 max_depth 數的是「起點底下幾層」：

        max_depth=1   直接子頁（等於 get_child_pages()）
        max_depth=2   子頁 + 孫頁
        max_depth=3   再加一層

    回「包一層的 dict」而不是直接回原樣物件的清單：原樣物件裡**沒有**深度與
    父頁是誰，而走多層的呼叫端幾乎都要那兩個值（要印成樹、要按層分組、要知道
    某頁掛在哪裡）。包一層就不必讓每個呼叫端自己再查一次 ancestors。
    `page` 裡面仍然是 Confluence 原樣的物件，沒有挑過欄位。

    expand 會套用在**每一層**的查詢上，所以傳 "body.storage" 就能一次把整棵樹
    的內文都帶回來。

    ## 請求數

    **一個節點一次請求。** 這支是用 /child/page 逐層往下問的，所以一棵 50 個
    節點的樹就是 50 次請求 —— 寬或深的樹要有心理準備，必要時用 max_items 設上限
    （達到上限就停止往下走，回傳已經收集到的）。

    Confluence 另有 /content/<id>/descendant/page 可以一次要回**所有**子孫，
    但它沒辦法限制層數，而且回來是一包攤平的清單、看不出誰是誰的子頁（要自己
    從每筆的 ancestors 還原）。只要三層而不是整棵樹時，逐層問反而簡單也省流量。

    ## 為什麼要防重複

    Confluence 的頁面樹是真的樹（一頁只有一個父頁），正常不會繞回來。這裡仍然
    記著走過的 id：資料真的異常時，沒有這道防線就是無窮遞迴，而使用者看到的只是
    一個永遠不結束的進度條。
    """
    identifier = _clean_page_id(page_id)

    if not isinstance(max_depth, int) or max_depth < 1:
        raise ConfluenceError("max_depth 必須是大於 0 的整數，收到 %r" % (max_depth,))

    collected = []
    seen = {identifier}

    def full():
        return max_items is not None and len(collected) >= max_items

    def walk(parent_id, depth):
        if depth > max_depth or full():
            return

        children = get_child_pages(base_url, token, parent_id, expand=expand,
                                   timeout=timeout, verify_ssl=verify_ssl)

        for child in children:
            # 上限的檢查要在**加進去之前**、而且在迴圈的最上面。放在 append 之後
            # 只會讓這一層停下來，外層的迴圈回來之後照樣繼續加 —— 那樣
            # max_items=3 會收到 5 筆，而呼叫端沒有任何跡象可循。
            if full():
                return

            child_id = child.get("id")
            if not child_id:
                logger.warn("第 %d 層有一筆子頁沒有 id，跳過", depth)
                continue
            if child_id in seen:
                logger.warn("頁面 %s 在樹裡出現第二次，跳過以免無窮遞迴", child_id)
                continue

            seen.add(child_id)
            collected.append({"depth": depth, "parent_id": parent_id,
                              "page": child})

            walk(child_id, depth + 1)

    walk(identifier, 1)

    if full():
        logger.warn("子孫頁面達到上限 %d 筆，這棵樹可能還沒走完", max_items)

    logger.debug("頁面 %s 往下 %d 層共 %d 個子孫頁面",
                 identifier, max_depth, len(collected))
    return collected


def search_pages(base_url, token, cql, expand=None, max_items=None,
                 timeout=DEFAULT_TIMEOUT, verify_ssl=True):
    """以 CQL 搜尋內容，回傳 content 物件清單。

    CQL 是 Confluence 的查詢語言，和 Jira 的 JQL 是兩套不同的東西：

        type = page AND space = ENG AND title ~ "Release"
        type = page AND label = "spec" AND lastmodified > now("-7d")

    查詢字串由呼叫端自己組。這裡刻意不提供「把條件組成 CQL」的小工具 ——
    jira_utils 的 _quote_jql 是為了 ensure_issue 內部自己組查詢才存在的，
    這支沒有那種內部組字串的需求。**呼叫端若要把使用者輸入拼進 CQL，請自己
    處理引號跳脫**，否則標題裡一個雙引號就會讓整段查詢語法錯誤。

    max_items 為可能很大的查詢設上限。分頁由 get_paged 處理。
    """
    if not isinstance(cql, str) or not cql.strip():
        raise ConfluenceError("CQL 不可為空")

    params = {"cql": cql.strip()}
    if expand:
        params["expand"] = expand if isinstance(expand, str) else ",".join(expand)

    return get_paged(base_url, token, "/content/search", params=params,
                     max_items=max_items, timeout=timeout,
                     verify_ssl=verify_ssl)


# --- 建立與更新 -------------------------------------------------------------

def _body_payload(body, fmt):
    """組出寫入用的 body 區塊，順便擋掉只能讀不能寫的格式。

    擋在送出之前：view 的 HTML 寫回去 Confluence **不會報錯**，它會把整段當
    字面文字存起來，於是頁面上出現一堆 <p> 標籤。那是最難查的一種錯 ——
    API 回 200，錯誤只在人去看頁面時才發現。
    """
    if fmt not in BODY_WRITE_FORMATS:
        raise ConfluenceError(
            "寫入的內文格式只能是 %s，收到 %r。view 與 export_view 是渲染結果，"
            "只能讀不能寫 —— 寫回去會被當字面文字存起來"
            % ("、".join(BODY_WRITE_FORMATS), fmt))
    if not isinstance(body, str):
        raise ConfluenceError("內文必須是字串，收到 %s" % type(body).__name__)

    return {fmt: {"value": body, "representation": fmt}}


def create_page(base_url, token, space_key, title, body, parent_id=None,
                fmt="storage", timeout=DEFAULT_TIMEOUT, verify_ssl=True):
    """建立一個頁面，回傳 Confluence 的回應（含 id、title、_links…）。

    parent_id 是父頁面的數字 id，給了就掛在它底下，None 表示放在空間的根。
    Confluence 的頁面樹就是用 ancestors 表示的，這裡只需要直接父層，祖先鏈由
    伺服器自己補完。

    fmt 只能是 storage 或 wiki（見 BODY_WRITE_FORMATS）。storage 是 XHTML，
    wiki 是 Confluence 的 wiki markup（`h1. 標題` 那種）；要貼一段現成的
    HTML 片段就用 storage。

    **同一個空間裡標題不能重複**，撞名時 Confluence 回 400 並說
    "A page with this title already exists" —— 那句話會被挖進 ConfluenceError。

    ⚠️ **這支不是可重入的。** 重跑一次會撞名失敗（或在不同空間多建一頁），而
    規格要求參與流程的腳本可重入（見 openspec/specs/script-execution）。會出現
    在多步驟流程裡的呼叫端請改用 ensure_page()。
    """
    if not isinstance(space_key, str) or not space_key.strip():
        raise ConfluenceError("空間 key 不可為空")
    if not isinstance(title, str) or not title.strip():
        raise ConfluenceError("頁面標題不可為空")

    payload = {
        "type": "page",
        "title": title.strip(),
        "space": {"key": space_key.strip()},
        "body": _body_payload(body, fmt),
    }
    if parent_id is not None:
        payload["ancestors"] = [{"id": _clean_page_id(parent_id)}]

    logger.info("在空間 %s 建立頁面「%s」", space_key.strip(), title.strip())
    response = request(base_url, token, "POST", "/content", json_body=payload,
                       timeout=timeout, verify_ssl=verify_ssl)

    logger.info("已建立頁面 id=%s", (response or {}).get("id", "(未回傳 id)"))
    return response


def update_page(base_url, token, page_id, body=None, title=None,
                fmt="storage", minor_edit=True,
                timeout=DEFAULT_TIMEOUT, verify_ssl=True):
    """更新一個頁面的內文或標題，回傳更新後的頁面物件。

    body 與 title 至少要給一個；只給 body 就沿用現有標題，只給 title 就只改
    標題不動內文。

    ## 為什麼這支一定會先讀一次

    Confluence 的更新是**讀-改-寫**，不是單純的 PUT：payload 必須帶
    `version.number = 當前版次 + 1`，少帶或帶錯會回 **409 Conflict**。所以這裡
    一定先讀一次拿版次（連標題一起拿，因為 PUT 也強制要帶 title）。

    這同時是樂觀鎖：兩個人同時改同一頁，後送到的那個會收到 409 而不是默默蓋掉
    前一個人的修改。收到 409 的正解是重讀再改，不是重試 —— 所以 409 **不在**
    http_utils 的重試清單裡，重試只會換來同一個 409。

    ## 可重入性

    把同樣的內容寫兩次，頁面內容是一樣的，但 Confluence **每次都會長一個新
    版次** —— 它不會因為內容相同而跳過。流程重跑幾次，版本歷史就多幾筆。
    介意的話請用 ensure_page()，它會先比對內容，一樣就不寫。

    minor_edit 預設 True：次要修改不會寄出「頁面已更新」的通知信。腳本自動
    更新的頁面通常不該每次都轟炸所有關注者；真的要通知就傳 False。
    """
    identifier = _clean_page_id(page_id)

    if body is None and title is None:
        raise ConfluenceError("update_page() 至少要給 body 或 title 其中一個")
    if title is not None and (not isinstance(title, str) or not title.strip()):
        raise ConfluenceError("頁面標題不可為空字串；不要改標題就不要傳 title")

    current = get_page_info(base_url, token, identifier, expand="version",
                            timeout=timeout, verify_ssl=verify_ssl)

    version = ((current or {}).get("version") or {}).get("number")
    if not isinstance(version, int):
        raise ConfluenceError(
            "讀不到頁面 %s 的版次，無法更新 —— Confluence 的更新必須帶"
            "version.number，沒有版次就只能放棄而不是猜一個" % identifier)

    current_title = (current or {}).get("title")
    new_title = title.strip() if title is not None else current_title
    if not isinstance(new_title, str) or not new_title.strip():
        raise ConfluenceError(
            "頁面 %s 讀不到現有標題，請明確傳入 title —— Confluence 的更新"
            "強制要帶 title" % identifier)

    payload = {
        "id": identifier,
        "type": "page",
        "title": new_title,
        "version": {"number": version + 1, "minorEdit": bool(minor_edit)},
    }
    if body is not None:
        payload["body"] = _body_payload(body, fmt)

    logger.info("更新頁面 %s（版次 %d → %d）", identifier, version, version + 1)
    return request(base_url, token, "PUT", "/content/%s" % identifier,
                   json_body=payload, timeout=timeout, verify_ssl=verify_ssl)


def ensure_page(base_url, token, space_key, title, body, parent_id=None,
                fmt="storage", timeout=DEFAULT_TIMEOUT, verify_ssl=True):
    """讓某個空間裡有一頁標題與內容都如你所寫，回傳 (page, action)。

    這是 create_page() / update_page() 的可重入版本。規格要求參與流程的腳本
    可重入（見 openspec/specs/script-execution）：一條三步流程的第三步失敗、
    使用者重跑時，前面的建頁會再跑一次 —— 用 create_page 會撞名失敗，用
    update_page 會多長一個版次。

    action 是三個字串之一，不是布林：

        "created"     原本沒有這一頁，建了
        "updated"     已經有了，而且內容不同，改了
        "unchanged"   已經有了，內容一模一樣，**沒有送出寫入請求**

    用字串而不是像 ensure_issue 那樣回布林，是因為這裡有三種結果而不是兩種，
    而且「已存在且沒變」與「已存在但改了」要給使用者的訊息不一樣 —— 布林講不
    出第三種，呼叫端只能自己再比一次。

    ## 怎麼算「同一頁」

    **同空間 + 標題完全相同**，就是 find_page() 的判準。Confluence 強制同一個
    空間裡標題唯一，所以這個判準不像 Jira 的標題比對那樣需要本地複驗 ——
    伺服器已經保證了唯一性。

    ## fmt="wiki" 時不會有 "unchanged"

    比對內容要先讀回現有內文，而 Confluence **讀不出 wiki 格式** —— wiki 只是
    寫入時的輸入格式，存進去就被轉成 storage 了。所以 fmt="wiki" 時沒有東西
    可比，一律當成要更新，action 不會是 "unchanged"。要省下那次寫入請移到
    storage。
    """
    if not isinstance(space_key, str) or not space_key.strip():
        raise ConfluenceError("空間 key 不可為空")
    if not isinstance(title, str) or not title.strip():
        raise ConfluenceError("頁面標題不可為空")

    # 先檢查格式，不要讓一個打錯的 fmt 在查完頁面之後才爆。
    _body_payload(body, fmt)

    # wiki 讀不回來，就不要白費一次 expand（見 docstring）。
    comparable = fmt == "storage"
    expand = "version,body.storage" if comparable else "version"

    existing = find_page(base_url, token, space_key, title, expand=expand,
                         timeout=timeout, verify_ssl=verify_ssl)

    if existing is None:
        created = create_page(base_url, token, space_key, title, body,
                              parent_id=parent_id, fmt=fmt,
                              timeout=timeout, verify_ssl=verify_ssl)
        identifier = (created or {}).get("id")
        if not identifier:
            raise ConfluenceError("建立頁面的回應沒有 id，無法回讀該頁")
        # 回讀，讓三條路徑的回傳結構一致（同 jira_utils.ensure_issue 的理由）。
        return (get_page_info(base_url, token, identifier, expand=expand,
                              timeout=timeout, verify_ssl=verify_ssl), "created")

    identifier = existing.get("id")
    if not identifier:
        raise ConfluenceError("找到的頁面沒有 id，無法更新")

    if comparable:
        current = ((existing.get("body") or {}).get("storage") or {}).get("value")
        if current == body:
            logger.info("頁面「%s」內容沒有變化，不送出更新", title.strip())
            return (existing, "unchanged")

    update_page(base_url, token, identifier, body=body, fmt=fmt,
                timeout=timeout, verify_ssl=verify_ssl)

    # 同樣回讀，讓三條路徑的回傳結構一致 —— PUT 的回應不含 body。
    return (get_page_info(base_url, token, identifier, expand=expand,
                          timeout=timeout, verify_ssl=verify_ssl), "updated")


# --- 附件 -------------------------------------------------------------------

def get_page_attachments(base_url, token, page_id, filename=None,
                         max_items=None, timeout=DEFAULT_TIMEOUT,
                         verify_ssl=True):
    """列出一個頁面的附件，回傳附件物件清單。

    filename 可指定只要某個檔名的附件（伺服器端精確比對），None 表示全部。
    同一個檔名在 Confluence 裡只會有一筆（新版本是同一筆附件的新 version），
    所以用檔名過濾正常只會回 0 或 1 筆。

    每一筆的下載路徑在 `_links.download`，而那是**相對於站台根**的路徑，不是
    完整網址 —— 這點和 Jira 不同（Jira 的 `content` 已經是完整網址）。要拼成
    可下載的網址請用 attachment_download_url()：

        for item in get_page_attachments(url, token, "123456"):
            link = attachment_download_url(url, item)
            download_page_attachment(link, token, folder)

    沒有附件時回傳空清單，不是錯誤 —— 多數頁面本來就沒有附件。
    """
    identifier = _clean_page_id(page_id)

    params = {}
    if filename is not None:
        if not isinstance(filename, str) or not filename.strip():
            raise ConfluenceError("附件檔名不可為空字串；不要過濾就不要傳 filename")
        params["filename"] = filename.strip()

    return get_paged(base_url, token,
                     "/content/%s/child/attachment" % identifier,
                     params=params or None, max_items=max_items,
                     timeout=timeout, verify_ssl=verify_ssl)


def attachment_download_url(base_url, attachment):
    """把一筆附件的 `_links.download` 拼成完整網址。**不連線，純函式。**

    Confluence 的 `_links.download` 長這樣：

        /download/attachments/123456/report.md?version=2&modificationDate=...

    那是相對於站台根的路徑，而且 query 裡的 version 與 api 參數**都是必要的**
    —— 砍掉 query 會拿到別的版本或被拒絕，所以這裡原樣保留，只在前面補上站台
    根網址。

    已經是完整網址（http/https 開頭）時原樣回傳，所以重複套用是安全的。
    """
    if not isinstance(attachment, dict):
        raise ConfluenceError("附件必須是 get_page_attachments() 回的物件，收到 %s"
                              % type(attachment).__name__)

    links = attachment.get("_links")
    download = links.get("download") if isinstance(links, dict) else None

    if not isinstance(download, str) or not download.strip():
        raise ConfluenceError(
            "這筆附件沒有 _links.download，拼不出下載網址 —— 請確認傳進來的是"
            "附件物件而不是頁面物件")

    download = download.strip()
    if download.startswith("http://") or download.startswith("https://"):
        return download
    if not download.startswith("/"):
        download = "/" + download

    return _site_root(base_url) + download


def download_page_attachment(download_url, token, save_path,
                             timeout=DEFAULT_TIMEOUT, verify_ssl=True):
    """下載一個附件，回傳寫出的絕對路徑。

    第一個參數是**完整的附件下載網址**，請用 attachment_download_url() 從附件
    物件拼出來 —— 直接把 `_links.download` 丟進來會被擋下，因為那是相對路徑。

    save_path 是目的檔案的路徑；若它是一個已存在的目錄，則存進該目錄，檔名取自
    伺服器的 Content-Disposition，取不到才用網址尾巴。

    內容以**串流**寫入，不先進記憶體：附件可能是幾百 MB 的 log 或 dump，而腳本
    行程沒有多餘的空間可揮霍。

    目的檔案已存在直接覆蓋（重跑同一條流程要得到同樣的結果）；上層目錄不存在
    則拋出例外，不自動建立 —— 與 file_utils.write_file() 同一個理由：自動建立會
    讓打錯的路徑靜默生出一棵沒人要的目錄樹。需要時先呼叫
    system_utils.create_folder()。

    收到 HTML 時明確報錯（多半是被導去登入頁），不把登入頁存成附件 —— 那種檔案
    打開來才發現不對，而那時已經離成因很遠了。
    """
    http_utils.require_requests(ConfluenceError)

    if not isinstance(download_url, str) or not download_url.strip():
        raise ConfluenceError("附件下載網址不可為空")
    if not isinstance(save_path, str) or not save_path.strip():
        raise ConfluenceError("存檔路徑不可為空")

    link = download_url.strip()
    if not (link.startswith("http://") or link.startswith("https://")):
        raise ConfluenceError(
            "附件下載網址必須是完整網址，收到 %r。Confluence 的 _links.download "
            "是相對路徑，請先用 attachment_download_url(base_url, attachment) "
            "拼成完整網址" % link)

    session = _new_session(token)
    # 這條路由回的是檔案內容，不是 JSON。
    session.headers["Accept"] = "*/*"

    response = None
    try:
        logger.debug("下載附件 %s", link)
        response = http_utils.send(session, "GET", link, None, None,
                                   timeout, verify_ssl, ConfluenceError,
                                   stream=True)
        _check_response(response, link)
        _guard_html(response, link)

        destination = save_path
        if os.path.isdir(save_path):
            destination = os.path.join(
                save_path, http_utils.filename_from_response(response, link))

        written = 0
        with open(destination, "wb") as handle:
            for chunk in response.iter_content(chunk_size=65536):
                if chunk:
                    handle.write(chunk)
                    written += len(chunk)
    finally:
        if response is not None:
            response.close()
        session.close()

    absolute = os.path.abspath(destination)
    logger.info("附件已下載：%s（%d bytes）", absolute, written)
    return absolute
