#!/usr/bin/env python3
"""把 make_report.py 產生的報告 JSON，讀成一段可以往別處貼的文字。

輸入是 make_report.py 以 -o 寫出來的那個檔案，輸出是純文字，版面如下：

    [Append Analysis Note]
    *測項說明*
    * 本測項是一個測試 device 是否正常運作的基本功能測試。

    *額外分析*
    * 處理方式：先確認是不是量測誤差，再回報給 p1 的負責人。
    * 根本原因：p1 這一支的測項條件比通則嚴，實際值差一個 LSB 就算失敗。

    *額外資訊*
    * 測試模式: p1 的測試模式為 `debug mode`
    * 韌體版本: 韌體版本是 1.4.2

    開頭那一行（OPENING）  →  測項說明  →  額外分析  →  額外資訊

星號是 Confluence 與 Jira 的粗體標記，所以貼進票裡會直接變成粗體小標。

用法：

    python tools/make_note.py 03_report.json
    python tools/make_note.py 03_report.json -o summary.txt
    python tools/make_note.py            # 用設定區的 REPORT_IN

和報告 JSON 裡那個 "report" 欄位的差別：那是給人在終端機上看的，有 [額外資訊]
這種標頭、有筆數；本程式組的是往別處貼的那一份，開頭是自己的標記、沒有筆數。
兩者的資料來源同一份，所以不會對不起來。

要調整的只有下面的設定區。所有文字都在那裡，程式碼只負責把值塞進去、決定
哪幾行要出現 —— 想改一個字不必動邏輯。
"""

import argparse
import json
import os
import sys

# 診斷訊息、警告、進度一律走 script_utils/logger —— 專案裡唯一設定 logging 的
# 地方，全部等級都印在 stderr（openspec/specs/script-envelope「統一的診斷
# 輸出模組」、「輸出通道分離」）。stdout 只留給結果。
# scripts/ 不是安裝進去的套件，要自己把它掛上 sys.path。
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from script_utils import logger            # noqa: E402  （掛好路徑才 import）


# ===========================================================================
# 設定區：版面與句子樣板
#
# {佔位字串} 會被換成值。打錯名字不會壞掉，錯誤訊息會指出哪個樣板錯、可用的有哪些。
# 不想要某一行，就把它設成空字串 "" —— 那一行整個不出現。
#
# 版面是「開頭 → 測項說明 → 判定案例 → 額外資訊一條一行」，每一區之間空一行。
# 設定區下面也照這個順序排，改版面的時候一眼對得起來。
# ===========================================================================

# 最上面那一行。預設是給人往別的地方貼的標記，想改成別的字就改這裡。
OPENING = "[Append Analysis Note]"

# 開頭可以用 {log_name}（log 的檔名，不含路徑）。OPENING 現在沒有用到它，
# 但留著 —— 哪天想寫成 "[Append Analysis Note] {log_name}" 直接加就行。
# JSON 裡沒有 log 這個鍵時 {log_name} 用這個字。
UNKNOWN_LOG_NAME = "log"

# 規則是從哪來的。想多一行就填，例如 "規則來源：{rules_source}"。
RULES_SENTENCE = ""
RULES_BASENAME = True          # True 只印檔名，False 印完整路徑

# 整次測試的判定 —— log 自己講的那一個（post 結果區塊裡的 [Test Pass ] /
# [Test Fail ]），不是案例判定。
#
# **預設不印** —— 貼進票裡的那一段不要這一行（整次過不過在那個系統上看得到，
# 票上再寫一次是雜訊）。想要就填，例如
#
#     RESULT_SENTENCE = "*測試結果* {verdict}（執行 {duration}）"
#
# 可用的佔位字串：{verdict}（PASS／FAIL）、{duration}（HH:MM:SS）、
# {start_time}、{end_time}。填了的話它排在最上面那一群（OPENING 之後、測項說明
# 之前）。
#
# 報告 JSON 裡沒有 test_result（舊版的報告產的）或那份 log 沒有結果區塊時，
# 這一行**整個不出現** —— 印一個空的「測試結果」比不印更糟，空白會被讀成
# 「沒過」。
RESULT_SENTENCE = ""


# --- 測項說明 -------------------------------------------------------------
# 說明前面那一行小標。星號是 Confluence／Jira 的粗體標記。不想要就設成 ""。
# 和 Confluence 上的區段標題（收集腳本的 SECTION_NOTE）用同一個字。
NOTE_LEAD = "*測項說明*"
# 直接用 Confluence 上那一段的原文，標點照它自己的。行首那個 "* " 是 Jira 的
# 項目符號，和「額外資訊」「額外分析」那兩區一致 —— 不想要條列就設成 "{note}"。
NOTE_SENTENCE = "* {note}"
# 有好幾份說明時（路徑停在中間層，底下有好幾個測項）才標出自哪一頁。
NOTE_WITH_SOURCE = "* {source}：{note}"
# 一份說明有**好幾段**時，第二段之後長什麼樣。和額外資訊同一個規則：星號只在
# 第一段，續段不帶。要每一段都是獨立的項目就填 "* {note}"。
NOTE_SENTENCE_CONT = "{note}"
# 一份說明有好幾段時，段落之間怎麼接。
#
#   "\n"（預設）  每一段各自一行、各自套樣板（第二段起用 NOTE_SENTENCE_CONT）
#   別的字串      整份先黏成一段，再套一次樣板 —— 例如填 "　" 會變成
#                 「* 第一段　第二段」這樣的一個項目
NOTE_PARAGRAPH_JOIN = "\n"


# --- 額外分析：一個案例一塊 -----------------------------------------------
# 清單前面那一行標題。
VERDICT_LEAD = "*額外分析*"
# 一個案例最多四行。欄位是空的那一行不出現，樣板設成 "" 的那一行也不出現。
# 可以用 {index}、{case_id}、{case_name}、{root_cause}、{action}、{evidence}。
#
# 輸出順序由 VERDICT_LINE_ORDER 決定，不是這裡的宣告順序。
# VERDICT_NAME 與 VERDICT_EVIDENCE 預設關掉：貼進票裡時只要「怎麼處理、為什麼」
# 這兩句。要把案例編號或 log 原文一起帶出來，填回內容即可。
VERDICT_NAME = ""
VERDICT_ACTION = "* 處理方式：{action}"
VERDICT_CAUSE = "* 根本原因：{root_cause}"
VERDICT_EVIDENCE = ""
# 命中好幾個案例時，要不要在清單前面先講幾個。例如 "命中 {count} 個案例："。
VERDICT_MANY_LEAD = ""
# 案例與案例之間要不要空一行。VERDICT_NAME 關掉時一定要空，不然兩個案例的
# 「處理方式／根本原因」會黏成四行，看不出哪兩行是同一個案例。
VERDICT_BLANK_BETWEEN = True
# 一個都沒命中時印什麼。
VERDICT_NONE = "* （沒有命中任何已知案例）"


# --- 額外資訊：一條一行 ---------------------------------------------------
# 哪幾個段落**本來就沒有**額外資訊，整區不出現（連「（沒有抓到…）」都不印）。
#
# 報告 JSON 的 section.name。Confluence 上的 Pre-process／Post-process 兩頁只有
# 案例清單，沒有額外資訊表，所以判那兩段時「沒有抓到」不是結果，是設計 —— 印出
# 來會讓看票的人以為規則收漏了，然後去翻一張不存在的表。
#
# 舊版（沒有 section 這個鍵）的報告不受影響：認不出段落就照原本的印。
SECTIONS_WITHOUT_EXTRACTS = ("pre", "post")

# 清單前面那一行標題。星號是 Confluence／Jira 的粗體標記。不想要就設成 ""。
EXTRACT_LEAD = "*額外資訊*"
# 每一條長什麼樣。可以用 {index}（從 1 開始）、{text}、{item}、{value}。
# 想要編號就改成 "{index}. {text}"。
#
# {item} 是該條規則的「項目名稱」，{text} 是 Confluence 上「輸出」那一格的句子。
# 兩個都印，所以**句子本身也寫了標題的話會看到兩次**（項目名稱 Test Mode、輸出寫
# 「目前的 Test Mode: <取到的內容>」→「* Test Mode: 目前的 Test Mode: Debug」）。
# 這是刻意的：項目名稱是這一行在講哪一條規則，由這裡保證一定有；句子裡要不要再
# 提一次是頁面自己的事。不想要前面那一段就設回 "* {text}"。
EXTRACT_ITEM = "* {item}: {text}"
# 一條的句子自己帶了換行時（Confluence 的「輸出」那一格寫了 <換行>），第二行
# 之後長什麼樣。
#
# **星號只在每一條的第一行**，續行不帶 —— 一條就是一個項目，換行是那個項目裡
# 的換行，不是下一個項目。想讓續行也變成獨立的項目就填 "* {text}"，想縮排就填
# "  {text}"（Jira 的縮排）；設成 "" 等於 "{text}"。
#
# {index} 是**那一條**的編號，所以同一條的每一行都是同一個號。{item} 這裡也能用，
# 但預設不帶 —— 項目名稱跟著星號走，一條只在第一行報一次。
EXTRACT_ITEM_CONT = "{text}"
# 一條都沒有時印什麼。不想印就設成 ""。
EXTRACT_NONE = "* （沒有抓到額外資訊）"

# 程式碼框的圍欄。句子裡有 <區段> 的規則，make_report.py 會把那一段圍起來
# （它那邊有同名的兩個設定，兩邊要一樣）。
#
# 圍欄那兩行、以及框裡的每一行，**不套上面的樣板也不去掉縮排** —— 框裡的東西
# 在 Jira 上不當標記，加了 "* " 框就破了，而縮排正是程式碼要看的東西。
#
# 設成 "" 就是不認圍欄，那時 <區段> 取回來的內容會和一般句子一樣被排版。
#
# 開頭和結尾都是 {code}：這段文字是貼到 Jira 的 comment 上，而 Jira 的程式碼
# 巨集兩邊同字，沒有 {/code} 這種寫法。兩邊同字也認得 —— 每遇到一次圍欄就翻一
# 次面（見 _code_fenced）。
#
# **兩邊要一起改**：make_report.py 的設定區也有同名的兩個設定，圍欄是它放進
# 報告 JSON 的，這裡只是認出來。兩邊不一致的症狀是「框沒了、縮排也沒了」，
# 而且不會有任何一行警告（那一支的設定區也寫著同一句）。
CODE_FENCE_OPEN = "{code}"
CODE_FENCE_CLOSE = "{code}"


# --- 版面 -----------------------------------------------------------------
# 最後面要不要加一行。
CLOSING = ""

# 同一區裡每一行之間怎麼接。這個版面是一行一條，所以是換行。
SENTENCE_JOIN = "\n"

# True：區與區之間空一行（這個版面要的）。False：全部黏成一整段。
PARAGRAPHS = True
PARAGRAPH_JOIN = "\n\n"

# 要不要把值尾巴的標點去掉。
#
# **現在的樣板都以 {佔位字串} 結尾**，值後面沒有東西了，所以標點要照資料自己的 ——
# 去掉反而把原文的句號吃掉。只有在把樣板改成
# 「根本原因是{root_cause}。」這種「值在中間、標點由樣板給」的寫法時才對，
# 不然會變成兩個句號。
STRIP_TAIL_MARKS = False
TAIL_MARKS = "。．.，,、；;：: \t\u3000"

# 沒給 JSON 路徑時讀哪一份。相對於這個檔案所在的資料夾（tools/），
# 從哪裡讀那份報告。和 make_report.py 的 REPORT_OUT（寫到哪）是一對，名字
# 刻意分開 —— 同一個名字在兩邊意思相反，合併成一個檔案的時候會安靜地打架。
REPORT_IN = "03_report.json"

# ===========================================================================


# 案例那幾行的輸出順序。要調換就改這個序列，不必動程式。
VERDICT_LINE_ORDER = ("name", "action", "cause", "evidence")

# 每一行用哪個樣板、需要哪些欄位有值才印得出來。
_VERDICT_LINES = {
    "name": (VERDICT_NAME, "VERDICT_NAME", ("case_id", "case_name")),
    "cause": (VERDICT_CAUSE, "VERDICT_CAUSE", ("root_cause",)),
    "action": (VERDICT_ACTION, "VERDICT_ACTION", ("action",)),
    "evidence": (VERDICT_EVIDENCE, "VERDICT_EVIDENCE", ("evidence",)),
}


_HERE = os.path.dirname(os.path.abspath(__file__))


def _fill(template, name, **values):
    """把值塞進樣板。樣板是人手改的，所以錯誤訊息要講清楚是哪一個、可以用什麼。

    make_report.py 和 make_note.py 各有一份**一模一樣**的這支 —— 兩邊都在套
    設定區的樣板，規則必須一致。合併成一個檔案之後刪掉其中一份即可；在那之前
    改了一邊就要改另一邊（這正是當初兩份慢慢飄掉、訊息長得不一樣的原因）。
    """
    try:
        return template.format(**values)
    except KeyError as exc:
        raise ValueError(
            "樣板 %s 裡有不認得的佔位字串 {%s}，可以用的只有：%s"
            % (name, exc.args[0],
               "、".join("{%s}" % key for key in sorted(values))))
    except (IndexError, ValueError) as exc:
        # ValueError 也接：格式規格打錯（{x:z}）走這一條，而不接的話使用者看到
        # 的是一個沒提到樣板名字的原始例外。
        raise ValueError(
            "樣板 %s 的大括號有問題（%s）；要印出大括號本身請寫成 {{ 與 }}"
            % (name, exc))


def clean(value):
    """去掉頭尾空白。要不要連標點一起去掉看 STRIP_TAIL_MARKS（預設不去）。"""
    text = str(value or "").strip()
    if STRIP_TAIL_MARKS:
        text = text.rstrip(TAIL_MARKS)
    return text


def note_lines(notes):
    """測項說明。原文照用 —— 標點是人家在 Confluence 上寫的，不要替他改。

    只有一份就不標來源：整份報告就是在講那一個測項，標了是雜訊。好幾份的時候
    不標才是問題，因為「這段在講哪個測項」會沒有答案。
    """
    out = []
    for one in notes:
        text = clean(one.get("text"))
        if not text:
            continue
        pieces = [piece.strip() for piece in text.split("\n") if piece.strip()]
        if NOTE_PARAGRAPH_JOIN != "\n":
            # 整份黏成一段，套一次樣板。
            pieces = [NOTE_PARAGRAPH_JOIN.join(pieces)]
        if not NOTE_SENTENCE:
            continue                # 設成 "" = 這一區不要內文，整份說明不印

        source = clean(one.get("source"))

        for position, piece in enumerate(pieces):
            if position == 0 and len(notes) > 1 and source and NOTE_WITH_SOURCE:
                out.append(_fill(NOTE_WITH_SOURCE, "NOTE_WITH_SOURCE",
                                 note=piece, source=source))
                continue
            # 第二段起用 CONT —— 來源只標在第一段上，每一段都標是雜訊。
            template = NOTE_SENTENCE if position == 0 else NOTE_SENTENCE_CONT
            name = "NOTE_SENTENCE" if position == 0 else "NOTE_SENTENCE_CONT"
            out.append(_fill(template or "{note}", name, note=piece))

    # 小標只在真的有說明時才出現 —— 沒寫說明的測項不該多一行空標題。
    if not out:
        return []
    return ([NOTE_LEAD] if NOTE_LEAD else []) + out


def _code_fenced(text):
    """一條的句子 → [(那一行, 在程式碼框裡嗎), ...]。

    圍欄那兩行算「在框裡」：它們也不能被加上 "* "，不然 Jira 看不出那是程式碼
    框。框裡的行原樣留著（只去掉行尾空白），框外的行照舊去掉前後空白、空行丟掉
    —— 一般句子因此和改之前完全一樣。

    開頭和結尾填一樣的字串（Jira 真正的寫法就是兩邊都 {code}）也認得：每遇到一
    次圍欄就翻一次面。沒關起來的框算到最後一行，不往回改 —— 少一行圍欄是人寫錯
    的，照原樣印出去看得到，猜著補反而把錯藏起來。
    """
    out = []
    inside = False
    for raw in text.split("\n"):
        mark = raw.strip()
        wanted = CODE_FENCE_CLOSE if inside else CODE_FENCE_OPEN
        fence = bool(CODE_FENCE_OPEN) and bool(wanted) and mark == wanted
        if fence:
            out.append((raw.rstrip(), True))
            inside = not inside
            continue
        if inside:
            out.append((raw.rstrip(), True))
            continue
        if mark:
            out.append((mark, False))
    return out


def extract_lines(extracts, section="", rules=None):
    """額外資訊，一條一行。

    section 是這份報告判的是哪一段；rules 是這一次**有幾條額外資訊規則**
    （報告 JSON 的 extract_rules），舊報告沒有那個鍵時是 None。

    規則一條都沒有的時候整區不出現，而不是印「（沒有抓到額外資訊）」：那句話
    是給「有規則、這次沒命中」用的，而這裡是 Confluence 上根本沒有那張表 ——
    印出來會讓看票的人去翻一張不存在的表。兩種分得開要靠 rules，因為
    extracts 是空陣列這件事本身講不出是哪一種。
    """
    if rules == 0:
        return []
    if not extracts and section in SECTIONS_WITHOUT_EXTRACTS:
        return []

    items = []
    count = 0
    for row in extracts:
        text = clean(row.get("text"))
        if not text:
            continue
        count += 1
        # 一條的句子可能自己帶換行（「輸出」那一格寫了 <換行> 或 <區段>）。
        # 第一行套 EXTRACT_ITEM、續行套 EXTRACT_ITEM_CONT，而程式碼框裡的行
        # 兩個都不套（見 _code_fenced）。
        first = True
        for piece, fenced in _code_fenced(text):
            if fenced:
                items.append(piece)             # 原樣，縮排留著
                continue
            template = EXTRACT_ITEM if first else EXTRACT_ITEM_CONT
            name = "EXTRACT_ITEM" if first else "EXTRACT_ITEM_CONT"
            first = False
            items.append(_fill(template or "{text}", name,
                               index=count,
                               text=piece,
                               item=clean(row.get("item")),
                               value=clean(row.get("value"))))

    if not items:
        # 標題要留著：它是版面的一部分，少了它「（沒有抓到…）」會變成孤行。
        items = [EXTRACT_NONE] if EXTRACT_NONE else []

    if not items:
        return []
    return ([EXTRACT_LEAD] if EXTRACT_LEAD else []) + items


def verdict_lines(verdict):
    """判定案例，一個案例一塊。

    欄位是空的那一行就不出現 —— 不會留下「根本原因：」這種只有標籤的殘行。
    """
    if not verdict:
        if not VERDICT_NONE:
            return []
        return ([VERDICT_LEAD] if VERDICT_LEAD else []) + [VERDICT_NONE]

    out = []
    if VERDICT_LEAD:
        out.append(VERDICT_LEAD)
    if len(verdict) > 1 and VERDICT_MANY_LEAD:
        out.append(_fill(VERDICT_MANY_LEAD, "VERDICT_MANY_LEAD",
                         count=len(verdict)))

    rows = [_VERDICT_LINES[key] for key in VERDICT_LINE_ORDER]

    for index, row in enumerate(verdict):
        if index and VERDICT_BLANK_BETWEEN:
            out.append("")
        values = {key: clean(row.get(key)) for key in
                  ("case_id", "case_name", "root_cause", "action", "evidence")}
        values["index"] = index + 1
        for template, name, needed in rows:
            if not template:
                continue
            # 缺一半的欄位（AI 只回了編號、查表沒查到）不要印出半句話。
            if not all(values.get(key) for key in needed):
                continue
            out.append(_fill(template, name, **values))
    return out


def _section_name(report):
    """報告判的是哪一段。舊版的報告沒有這個鍵，回空字串。"""
    section = report.get("section")
    if not isinstance(section, dict):
        return ""
    return clean(section.get("name"))


def _extract_rules(report):
    """這份報告有幾條額外資訊規則。舊版的報告沒有這個鍵，回 None。"""
    count = report.get("extract_rules")
    return count if isinstance(count, int) else None


def result_lines(report):
    """整次測試判定那一行。沒開、沒有那個鍵、或 log 裡沒有結果區塊時回 []。

    三種「沒有」都回空陣列而不是回一行空的：讀貼用文字的人看到「測試結果」
    後面是空白，會讀成「沒過」，而實際上是這份 log 看不到判定。
    """
    if not RESULT_SENTENCE:
        return []

    result = report.get("test_result")
    if not isinstance(result, dict) or not result.get("present"):
        return []

    return [_fill(RESULT_SENTENCE, "RESULT_SENTENCE",
                  verdict=clean(result.get("verdict")),
                  duration=clean(result.get("duration")),
                  start_time=clean(result.get("start_time")),
                  end_time=clean(result.get("end_time")))]


def build_paragraphs(report):
    """組出一到多區。回的是字串陣列，每個元素是一區。"""
    log_name = os.path.basename(clean(report.get("log"))) or UNKNOWN_LOG_NAME

    head = []
    if OPENING:
        head.append(_fill(OPENING, "OPENING", log_name=log_name))
    if RULES_SENTENCE:
        source = clean(report.get("rules_source"))
        head.append(_fill(RULES_SENTENCE, "RULES_SENTENCE",
                          rules_source=os.path.basename(source)
                          if RULES_BASENAME else source))
    head.extend(result_lines(report))

    groups = [
        head + note_lines(report.get("notes") or []),
        verdict_lines(report.get("verdict") or []),
        extract_lines(report.get("extracts") or [], _section_name(report),
                      _extract_rules(report)),
        [CLOSING] if CLOSING else [],
    ]

    return [SENTENCE_JOIN.join(one) for one in groups if one]


def build_text(report):
    """組出最後要輸出的那一段。"""
    paragraphs = build_paragraphs(report)
    if PARAGRAPHS:
        return PARAGRAPH_JOIN.join(paragraphs)
    return SENTENCE_JOIN.join(paragraphs)


def load_report(path):
    """讀報告 JSON。讀不到或形狀不對就講清楚是哪一種，不要只丟一個堆疊。"""
    if not os.path.isfile(path):
        raise SystemExit("找不到報告 JSON：%s\n"
                         "（那是 make_report.py 加 -o 寫出來的檔案）"
                         % path)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            report = json.load(handle)
    except ValueError as exc:
        raise SystemExit("報告 JSON 壞掉了（%s）：%s" % (path, exc))

    if not isinstance(report, dict):
        raise SystemExit("報告 JSON 的最外層應該是一個物件，拿到的是 %s"
                         % type(report).__name__)

    # 認不認得這份檔案，看的是 "verdict" 或 "report" —— **不能看 "extracts"**：
    # 02_rules.json 裡也有一個叫 extracts 的鍵（那是規則，不是抓到的訊息），拿它當
    # 依據的話，餵錯檔案會安靜地輸出「沒有抓到任何額外資訊」，而那句話讀起來
    # 完全合理，看不出是餵錯了。
    if not any(key in report for key in ("verdict", "report")):
        if "cases" in report:
            raise SystemExit(
                "%s 是 02_rules.json（規則），不是報告 JSON。\n"
                "報告是 make_report.py 加 -o 寫出來的那一份。" % path)
        raise SystemExit(
            "%s 看起來不是 make_report.py 的報告 JSON"
            "（找不到 verdict 或 report 這兩個鍵）。" % path)

    # extracts／verdict 是空的就當「什麼都沒抓到」，那有話可說，不算錯。
    return report


def input_path(from_argv):
    """命令列給的相對於執行時的工作目錄；設定區的相對於 tools/。"""
    if from_argv:
        return from_argv
    configured = (REPORT_IN or "").strip()
    if not configured:
        raise SystemExit("沒給 JSON 路徑，設定區的 REPORT_IN 也是空的")
    if os.path.isabs(configured):
        return configured
    return os.path.join(_HERE, configured)


def main_note():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(
        description="把 make_report.py 的報告 JSON 讀成一段白話",
        epilog="例：%(prog)s 03_report.json -o summary.txt")
    parser.add_argument("report", nargs="?", metavar="報告 JSON",
                        help="make_report.py 加 -o 寫出來的檔案；"
                             "不給就用設定區的 REPORT_IN")
    parser.add_argument("-o", "--out", metavar="檔案",
                        help="把這段話寫成純文字檔；不給就只印在畫面上")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（一律走 stderr）")
    args = parser.parse_args()
    logger.set_verbose(args.verbose)

    path = input_path(args.report)
    report = load_report(path)

    try:
        text = build_text(report)
    except ValueError as exc:
        logger.error("句子樣板有問題：%s" % exc)
        return 1

    if not text.strip():
        logger.error("組出來是空的 —— 設定區的樣板是不是全被設成空字串了？")
        return 1

    print(text)

    if args.out:
        folder = os.path.dirname(args.out)
        if folder and not os.path.isdir(folder):
            try:
                os.makedirs(folder)
            except (IOError, OSError) as exc:
                logger.warn("建不出資料夾 %s（%s），沒寫成檔案"
                            % (folder, getattr(exc, "strerror", exc)))
                return 0
        try:
            with open(args.out, "w", encoding="utf-8") as handle:
                handle.write(text + "\n")
        except (IOError, OSError) as exc:
            logger.warn("寫不進 %s（%s），沒寫成檔案"
                        % (args.out, getattr(exc, "strerror", exc)))
            return 0
        logger.info("寫出 : %s（%d 字）" % (args.out, len(text)))

    return 0


if __name__ == "__main__":
    sys.exit(main_note())
