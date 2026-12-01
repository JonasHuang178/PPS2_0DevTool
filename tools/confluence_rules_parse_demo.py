#!/usr/bin/env python3
"""把 Confluence 規則頁的表格解析成 JSON 的最小可執行範例。

這一支只做一件事：**確認讀得到、也解析得對**。它不分析 log、不問 AI，
解析完就把結果用 JSON 印在 stdout，讓你一眼看出哪一格沒被認出來。

    python tools/confluence_rules_parse_demo.py --demo          # 用內建範例，不連線
    python tools/confluence_rules_parse_demo.py --file page.xml  # 存下來的 storage
    python tools/confluence_rules_parse_demo.py                 # 用設定區的 PAGE
    python tools/confluence_rules_parse_demo.py 123456          # 頁面 id 或網址
    python tools/confluence_rules_parse_demo.py --demo > rules.json

--demo 不需要 requests、不需要 PAT、不需要連得到 Confluence，所以可以先用它
確認解析規則符合你的頁面長相，再換成真的頁面。

頁面長相（一頁，兩個區段，每個區段下面一張表）：

    - 關鍵資訊
    | 編號 | 項目名稱 | 怎麼找 | 要取什麼 | 多筆處理 | 輸出條件 | 輸出 |

    - 案例清單
    | 編號 | 案例名稱 | 判定條件 | 根本原因 | 處理方式 |

區段標題用什麼標記都行（項目符號、標題、單純一行字），只要那行的文字對得上
SECTION_EXTRACTS／SECTION_CASES —— 腳本找的是「這段文字之後的第一張表」。
對欄靠標頭的名稱，所以欄位的順序可以不一樣、也可以多出沒用到的欄。

一條關鍵訊息的多個條件寫在**同一格**裡，用 1. 2. 3. 分段：

    | 輸出條件                      | 輸出                          |
    | 1. 一次都沒命中。              | 0. 此測試模式為 `<取到的內容>` |
    | 2. 有 Fail 且含 debug mode。   | 1. log 裡沒有記錄測試模式      |
    | 3. 有 Fail 且不含 debug mode。 | 2. 本次測試為 Fail，並開啟…    |
    |                               | 3. 本次測試為 Fail，沒有開啟… |

編號怎麼來（兩格一樣的規則）：

  * 每一段都自己帶 "1." "2." 這種前綴 → 就用它寫的號
  * 一段都沒帶號 → 依**段落順序**發 1、2、3……（所以 Confluence 的自動編號
    清單也可以，數字雖然不在文字裡，順序還在）
  * 有些帶有些沒帶 → 當成寫錯，進 problems

配對靠號碼：輸出條件 N 配輸出 N。**輸出的 0 號是預設輸出**（所有條件都不成立
時那一句）。想要預設輸出就得手打 "0."，自動編號清單從 1 開始、表達不出 0。

「輸出條件」整格空白時，「輸出」那一格就整格當預設輸出 —— 沒有條件要判斷的
規則就這樣寫一句話。

同一條規則也可以佔好幾列（**編號相同的列是同一條**，續列裡留空的欄位是
「同上」），各列的條件依序接在後面。JSON 裡的 number 是程式依序發的。

解析完的 JSON 直接對應 log_analyze_locked.py 要的那幾樣東西，但這支**不會**
去改那個腳本 —— 接線是下一步的事。
"""

import argparse
import json
import re
import sys

from html.parser import HTMLParser

# ===========================================================================
# ⚠️ 設定區：以下都寫死，請改成你自己的值
# ===========================================================================

# Confluence Server 的根網址。
# ⚠️ 不要帶 /display/... 也不要帶 /rest/api，兩種都會變成 404。
CONFLUENCE_URL = "https://wiki.example.com"

# Confluence 的 personal access token（和 Jira 的 PAT 是兩回事，不能互用）。
CONFLUENCE_TOKEN = "PUT_YOUR_CONFLUENCE_PAT_HERE"

# 沒給命令列參數時要讀的頁面。數字 id 或一條頁面網址都可以。
PAGE = "123456"

# 兩個區段的標題文字。腳本找的是「這段文字之後的第一張表」。
SECTION_EXTRACTS = "關鍵資訊"
SECTION_CASES = "案例清單"

# 區段標題的別名 —— 頁面上寫哪一個都認得。
SECTION_ALIASES = {
    SECTION_EXTRACTS: ("關鍵資訊", "關鍵訊息"),
    SECTION_CASES: ("案例清單", "案例說明", "案例"),
}

# 表格的欄位名稱。頁面上欄位的**順序可以不一樣**、也可以多出沒用到的欄
# （備註之類），腳本是照標頭的名稱對欄的。
EXTRACT_FIELDS = {
    "id": "編號",
    "item": "項目名稱",
    "how": "怎麼找",
    "what": "要取什麼",
    "multiple": "多筆處理",
    "condition": "輸出條件",
    "output": "輸出",
}
CASE_FIELDS = {
    "id": "編號",
    "name": "案例名稱",
    "match": "判定條件",
    "root_cause": "根本原因",
    "action": "處理方式",
}

# 預設輸出在「輸出」那一格裡的號碼。
DEFAULT_NUMBER = 0

# 一段的開頭長什麼樣算帶了號碼："1." "2、" "3)" 都算。
_NUMBERED = re.compile(r"^(\d+)\s*[.、)）]\s*(.+)$", re.S)

# 自簽憑證的地端服務要設 False，否則 SSL 驗證會先失敗。
VERIFY_SSL = False

# ===========================================================================
# 設定區結束
# ===========================================================================


# 讓 `from script_utils import confluence_utils` 找得到 —— scripts/ 不是安裝
# 進去的套件，要自己把它掛上 sys.path。
import os                                   # noqa: E402

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_REPO_ROOT, "scripts"))


# ---------------------------------------------------------------------------
# 一、把 storage 裡的表格拆成「列 × 格 × 段」
# ---------------------------------------------------------------------------

# 這些標籤收起來的時候算一個段落界線。少了這一步，<p>1. A</p><p>2. B</p>
# 會黏成 "1. A2. B"，條件就切不開了。
_BLOCK_TAGS = ("p", "li", "div", "h1", "h2", "h3", "h4", "h5", "h6")

_BREAK = "\n"               # 段落界線的記號，只在格子內部用


class _TableReader(HTMLParser):
    """從 storage 挑出表格。只收最外層的表，巢狀表的文字併進所在的格。

    用 html.parser 而不是正規表示式：格子裡會有 <p>、<br/>、&quot; 這些東西，
    巨集甚至會帶一整張表進來，用字串比對遲早會漏。

    每一格存的是**段落清單**，因為「輸出條件」和「輸出」要依 1. 2. 3. 切開，
    而那些號碼在 storage 裡是分散在各自的 <p> 或 <li> 裡的。

    每張表記下它在原文裡的位置（行, 欄），這樣才能回答「某段文字之後的第一張
    表是哪一張」—— storage 常常整頁擠成一行，所以位置要連欄一起比。
    """

    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.tables = []        # [{"at": (行, 欄), "rows": [[[段, ...], ...], ...]}]
        self.texts = []         # [((行, 欄), 文字)]，用來找區段標題
        self.spans = []         # 有 colspan/rowspan 的格，欄位會對不起來
        self._open = []         # 表格的巢狀堆疊
        self._rows = None
        self._row = None
        self._cell = None

    # -- 標籤 ---------------------------------------------------------------

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._open.append(self.getpos())
            if len(self._open) == 1:
                self._rows = []
            return

        if tag == "br" and self._cell is not None:
            self._cell.append(_BREAK)
            return

        if len(self._open) != 1:
            return                  # 不在表格裡，或在巢狀表裡

        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell = []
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

        if tag in _BLOCK_TAGS and self._cell is not None:
            self._cell.append(_BREAK)
            return

        if len(self._open) != 1:
            return

        if tag in ("td", "th") and self._cell is not None:
            if self._row is not None:
                self._row.append(_segments("".join(self._cell)))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._rows is not None:
                self._rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
            return
        text = " ".join(data.split())
        if text:
            self.texts.append((self.getpos(), text))


def _segments(raw):
    """一格的原文 → 段落清單。每一段內部的空白收成一個空格，空段丟掉。"""
    out = []
    for piece in raw.split(_BREAK):
        text = " ".join(piece.split())
        if text:
            out.append(text)
    return out


def cell_text(cell):
    """一格的全部文字（段落用空格接起來）。不需要分段的欄位用這個。"""
    return " ".join(cell)


def read_page(storage):
    """解析一次 storage，回 (表格清單, 文字清單, colspan/rowspan 的格)。"""
    reader = _TableReader()
    reader.feed(storage)
    reader.close()
    return reader.tables, reader.texts, reader.spans


def table_after(tables, texts, names, problems):
    """找「文字是 names 之一的那一行之後的第一張表」。找不到回 None。"""
    hits = [at for at, text in texts if text.strip(" -*·•\t") in names]
    if not hits:
        problems.append("頁面上找不到區段標題：%s" % "／".join(names))
        return None

    at = min(hits)
    later = [one for one in tables if one["at"] > at]
    if not later:
        problems.append("找到區段標題「%s」，但它後面沒有表格" % names[0])
        return None

    return min(later, key=lambda one: one["at"])


# ---------------------------------------------------------------------------
# 二、照標頭的名稱對欄
# ---------------------------------------------------------------------------

def rows_as_dicts(table, fields, where, problems):
    """把一張表變成 [{欄位鍵: 段落清單}, ...]，第一列當標頭。

    對欄靠的是標頭的**名稱**，不是第幾欄 —— 所以頁面上欄位的順序可以調、
    可以多一欄備註，解析不受影響。沒有名字的欄（標頭那一格是空的）直接忽略，
    那通常是畫表格時多留的一欄。
    """
    rows = table["rows"]
    if not rows:
        problems.append("%s 的表格是空的" % where)
        return []

    header = [cell_text(cell) for cell in rows[0]]
    wanted = dict((label, key) for key, label in fields.items())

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


# ---------------------------------------------------------------------------
# 三、一格裡的 1. 2. 3.
# ---------------------------------------------------------------------------

def split_numbered(cell, where, problems):
    """一格的段落清單 → {號碼: 文字}。

    規則只有一條：**有人寫號就照他寫的，沒人寫號就照順序發。** 一半寫一半沒寫
    是寫錯 —— 那種情況下猜錯的代價是句子配到別的條件上，寧可報錯。

    沒寫號時依順序發 1、2、3……所以 Confluence 的自動編號清單（<ol>）也通，
    它的數字不在文字裡，但順序還在。
    """
    if not cell:
        return {}

    marked = [_NUMBERED.match(text) for text in cell]
    numbered = [one for one in marked if one]

    if not numbered:                            # 一段都沒帶號 → 照順序發
        return dict(enumerate(cell, start=1))

    if len(numbered) != len(cell):
        plain = [text for text, hit in zip(cell, marked) if not hit]
        problems.append(
            "%s這一格有些段落帶號碼、有些沒帶 —— 要嘛每一段都寫 1. 2. 3.，"
            "要嘛每一段都別寫。沒帶號的是：%s"
            % (where, "、".join(repr(one) for one in plain)))
        return {}

    out = {}
    for hit in numbered:
        number = int(hit.group(1))
        text = hit.group(2).strip()
        if number in out:
            problems.append("%s這一格有兩段都是 %d." % (where, number))
            continue
        out[number] = text
    return out


def pair_numbered(cond_cell, out_cell, where, problems):
    """把一列的「輸出條件」與「輸出」配成對。

    回 (預設輸出, [(條件, 輸出), ...])。配對靠號碼，輸出的 0 號是預設輸出。

    「輸出條件」整格空白時不配對：「輸出」整格就是預設輸出，這是沒有條件要
    判斷的規則的寫法。
    """
    if not cond_cell:
        if not out_cell:
            return ("", [])
        # 整格當一句。開頭寫了 "0." 的話把那個號拿掉，不要漏進句子裡。
        text = cell_text(out_cell)
        hit = _NUMBERED.match(text)
        if hit and int(hit.group(1)) == DEFAULT_NUMBER:
            text = hit.group(2).strip()
        return (text, [])

    conditions = split_numbered(cond_cell, "%s的「輸出條件」" % where, problems)
    outputs = split_numbered(out_cell, "%s的「輸出」" % where, problems)
    if not conditions:
        return ("", [])

    if DEFAULT_NUMBER in conditions:
        problems.append("%s的「輸出條件」不可以有 %d. —— %d 號是留給預設輸出的"
                        % (where, DEFAULT_NUMBER, DEFAULT_NUMBER))
        del conditions[DEFAULT_NUMBER]

    default = outputs.pop(DEFAULT_NUMBER, "")

    pairs = []
    for number in sorted(conditions):
        if number not in outputs:
            problems.append("%s的輸出條件 %d. 沒有同號的輸出" % (where, number))
            continue
        pairs.append((conditions[number], outputs.pop(number)))

    for number in sorted(outputs):
        problems.append("%s的輸出 %d. 沒有同號的輸出條件（%r）"
                        % (where, number, outputs[number]))

    expected = list(range(1, len(conditions) + 1))
    if sorted(conditions) != expected:
        problems.append(
            "%s的輸出條件號碼要從 1 開始、不能跳號 —— 目前是 %s，期待 %s"
            % (where, sorted(conditions), expected))

    return (default, pairs)


# ---------------------------------------------------------------------------
# 四、把列組成規則
# ---------------------------------------------------------------------------

_INHERIT = ("item", "how", "what", "multiple")


def build_extracts(rows, problems):
    """把「關鍵資訊」的列組成規則清單。

    編號相同的列是同一條；續列裡留空的欄位是「同上」。同一條的條件依列序接在
    後面，JSON 裡的 number 是程式發的 —— 格子裡寫的號只用來配對，不會外流。
    """
    rules = []
    by_id = {}
    last_id = ""

    for row in rows:
        ident = cell_text(row["id"]) or last_id      # 編號留空 = 同上
        if not ident:
            problems.append("第 %d 列沒有編號，而且前面也沒有可以接的編號"
                            % row["_row"])
            continue
        last_id = ident

        rule = by_id.get(ident)
        if rule is None:
            rule = {"id": ident, "item": "", "how": "", "what": "",
                    "multiple": "", "default_output": "", "conds": []}
            by_id[ident] = rule
            rules.append(rule)

        for key in _INHERIT:
            text = cell_text(row[key])
            if text and not rule[key]:
                rule[key] = text
            elif text and text != rule[key]:
                problems.append(
                    "編號 %s 的「%s」在第 %d 列又寫了一次、而且不一樣（%r vs %r）"
                    "—— 續列裡這幾欄留空就是同上"
                    % (ident, EXTRACT_FIELDS[key], row["_row"], text, rule[key]))

        where = "編號 %s（第 %d 列）" % (ident, row["_row"])
        default, pairs = pair_numbered(row["condition"], row["output"],
                                       where, problems)
        if default:
            if rule["default_output"]:
                problems.append("編號 %s 有兩個預設輸出（第 %d 列又給了一個）"
                                % (ident, row["_row"]))
            else:
                rule["default_output"] = default

        for condition, output in pairs:
            rule["conds"].append({"number": len(rule["conds"]) + 1,
                                  "condition": condition, "output": output})

    items = {}
    for rule in rules:
        if not rule["item"]:
            problems.append("編號 %s 沒有「項目名稱」" % rule["id"])
        elif rule["item"] in items:
            problems.append("「項目名稱」重複：%s（編號 %s 與 %s）"
                            % (rule["item"], items[rule["item"]], rule["id"]))
        else:
            items[rule["item"]] = rule["id"]

        if not rule["default_output"]:
            problems.append(
                "編號 %s 沒有預設輸出 —— 在「輸出」那一格補一段 %d.，寫所有"
                "條件都不成立時要講的那一句" % (rule["id"], DEFAULT_NUMBER))

    return rules


def build_cases(rows, problems):
    """把「案例清單」的列組成案例清單。列的順序就是優先順序，原樣保留。"""
    cases = []
    seen = set()

    for row in rows:
        case = dict((key, cell_text(row[key])) for key in CASE_FIELDS)
        empty = [CASE_FIELDS[key] for key in sorted(CASE_FIELDS) if not case[key]]
        if empty:
            problems.append("第 %d 列的案例少了這幾欄：%s"
                            % (row["_row"], "、".join(empty)))
            continue
        if case["id"] in seen:
            problems.append("案例編號重複：%s" % case["id"])
            continue
        seen.add(case["id"])
        cases.append(case)

    return cases


def parse_rules(storage):
    """storage → {"extracts": [...], "cases": [...], "problems": [...]}。"""
    problems = []
    tables, texts, spans = read_page(storage)

    for at, name, value in spans:
        problems.append("第 %d 行附近有 %s=%s 的儲存格 —— 合併過的儲存格會讓"
                        "欄位對不起來，請取消合併" % (at[0], name, value))

    extracts, cases = [], []

    table = table_after(tables, texts, SECTION_ALIASES[SECTION_EXTRACTS], problems)
    if table is not None:
        extracts = build_extracts(
            rows_as_dicts(table, EXTRACT_FIELDS, SECTION_EXTRACTS, problems),
            problems)

    table = table_after(tables, texts, SECTION_ALIASES[SECTION_CASES], problems)
    if table is not None:
        cases = build_cases(
            rows_as_dicts(table, CASE_FIELDS, SECTION_CASES, problems),
            problems)

    return {"extracts": extracts, "cases": cases, "problems": problems,
            "tables_found": len(tables)}


# ---------------------------------------------------------------------------
# 五、內建範例：不連線也能確認解析規則
# ---------------------------------------------------------------------------

def _cell(text, tag="td"):
    """一格。

    text 給 list 就一段一個 <p>，模擬頁面上分行寫的樣子；開頭是 "<" 的字串
    當成現成的標籤原樣放進去（拿來塞 <ol> 清單）。
    """
    if isinstance(text, (list, tuple)):
        body = "".join("<p>%s</p>" % one for one in text)
    elif text.startswith("<"):
        body = text
    else:
        body = "<p>%s</p>" % text if text else ""
    return "<%s>%s</%s>" % (tag, body, tag)


def _table(header, rows):
    out = ["<tr>%s</tr>" % "".join(_cell(one, "th") for one in header)]
    for row in rows:
        out.append("<tr>%s</tr>" % "".join(_cell(one) for one in row))
    return "<table><tbody>%s</tbody></table>" % "".join(out)


# 刻意做得和真頁面一樣彎：項目符號當區段標題、標頭多一欄「備註」、條件與輸出
# 寫在同一格用 1. 2. 3. 分段、K-006 的條件用 Confluence 的自動編號清單
# （文字裡沒有數字，只剩順序）。
SAMPLE_STORAGE = (
    "<ul><li><p>關鍵資訊</p></li></ul>"
    + _table(
        ["編號", "項目名稱", "怎麼找", "要取什麼", "多筆處理",
         "輸出條件", "輸出", "備註"],
        [
            # 三個條件 + 預設輸出，兩格都手打號碼。
            ["K-001", "測試模式", '在 log 裡找出現 "support mode:" 的那一行。',
             '取 "support mode:" 這個冒號後面的全部內容，到該行結尾為止。',
             "只取第一個",
             ["1. 如果這一條一次都沒命中。",
              '2. 如果 log 裡有出現 "Test Case Fail"，而且取到的值包含 "debug mode"。',
              '3. 如果 log 裡有出現 "Test Case Fail"，而且取到的值不包含 "debug mode"。'],
             ["0. 此測試模式為 `&lt;取到的內容&gt;`",
              "1. log 裡沒有記錄測試模式",
              "2. 本次測試為 Fail，並開啟 debug mode",
              "3. 本次測試為 Fail，沒有開啟 debug mode"],
             "優先度低"],
            # 沒有條件：輸出整格就是預設輸出。
            ["K-003", "連接裝置", '在 log 裡找出現 "Device connected:" 的那些行。',
             '取 "Device connected:" 冒號後面的第一個字，遇到空白或括號就停。',
             "全部列出", "", "此次連接的裝置為 `&lt;取到的內容&gt;`", ""],
            # 條件那一格用 Confluence 的自動編號清單：文字裡沒有數字，只剩
            # 順序。輸出照樣要手打 0.，自動清單從 1 開始、表達不出預設輸出。
            ["K-006", "套件版本",
             '在 log 裡找同一行裡先出現 "Package version"、後面又出現 '
             '"from JIRA key" 的那一行。',
             "取兩個值：版本號與 JIRA key，value 回陣列。",
             "只取第一個",
             "<ol><li><p>如果這一條一次都沒命中。</p></li></ol>",
             ["0. Package version is &lt;取到的內容1&gt; 是從 "
              "&lt;取到的內容2&gt; 找到的",
              "1. can not find version"],
             ""],
        ])
    + "<ul><li><p>案例清單</p></li></ul>"
    + _table(
        ["編號", "案例名稱", "判定條件", "根本原因", "處理方式"],
        [
            ["CASE-001", "測試案例失敗", 'log 裡出現 "Test Case Fail" 這個字串。',
             "測試項目的實際結果與預期值不符，待測程式或測項條件其中一方有問題。",
             "比對該測項的預期值與實際值，再回報給該測項的負責人。"],
            ["CASE-003", "連線逾時", 'log 裡出現 "Timeout" 或 "timed out"。',
             "與目標服務或裝置的連線在時限內沒有完成。",
             "確認網路與對端服務是否存活，必要時調高逾時秒數後重試。"],
        ])
)


# ---------------------------------------------------------------------------
# 六、入口
# ---------------------------------------------------------------------------

def load_storage(args):
    """把要解析的 storage 拿到手。回 (storage, 這一頁的資訊)。"""
    if args.demo:
        print("來源     : 內建範例（沒有連線）", file=sys.stderr)
        return SAMPLE_STORAGE, {"source": "demo"}

    if args.file:
        print("來源     : %s" % args.file, file=sys.stderr)
        with open(args.file, encoding="utf-8") as handle:
            return handle.read(), {"source": args.file}

    # 到這裡才需要 confluence_utils 與 requests —— --demo／--file 不必裝。
    from script_utils import confluence_utils

    for bad, why in (("/display/", "/display 是頁面路由，不是站台根"),
                     ("/rest/api", "/rest/api 由模組自己拼，不要自己帶")):
        if bad in CONFLUENCE_URL:
            raise SystemExit(
                "CONFLUENCE_URL 不該包含 %s（%s）。\n目前是：%s\n請改成：%s"
                % (bad, why, CONFLUENCE_URL,
                   CONFLUENCE_URL.split(bad)[0] or "https://<你的站台>"))

    target = (args.page or PAGE or "").strip()
    page_id = target if target.isdigit() else (
        confluence_utils.page_id_from_url(target) or "")
    if not page_id:
        raise SystemExit(
            "認不出這是什麼：%s\n請給數字 id 或帶 pageId 的網址；"
            "/display/<空間>/<標題> 形式請先用 tools/confluence_page_demo.py "
            "查出 id。" % target)

    print("來源     : %s/rest/api/content/%s"
          % (CONFLUENCE_URL.rstrip("/"), page_id), file=sys.stderr)

    page = confluence_utils.get_page_info(
        CONFLUENCE_URL, CONFLUENCE_TOKEN, page_id,
        expand="body.storage,version", verify_ssl=VERIFY_SSL)

    storage = ((page.get("body") or {}).get("storage") or {}).get("value") or ""
    return storage, {
        "source": "confluence",
        "id": page.get("id"),
        "title": page.get("title"),
        "version": (page.get("version") or {}).get("number"),
    }


def main():
    # Windows 的主控台預設不是 UTF-8，中文會變亂碼或直接丟 UnicodeEncodeError。
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass            # Python 3.6 以下沒有 reconfigure，就維持原狀

    parser = argparse.ArgumentParser(
        description="把 Confluence 規則頁的表格解析成 JSON")
    parser.add_argument("page", nargs="?", help="頁面 id 或網址")
    parser.add_argument("--demo", action="store_true",
                        help="用內建範例，不連線、不需要 requests")
    parser.add_argument("--file", help="解析存下來的 storage 檔")
    args = parser.parse_args()

    try:
        storage, where = load_storage(args)
    except Exception as exc:                    # noqa: BLE001
        # 連線類的錯誤帶 code（CONFLUENCE_401、CONFLUENCE_404…），印出來最有用。
        print("拿不到頁面內容（%s）：%s"
              % (getattr(exc, "code", type(exc).__name__), exc),
              file=sys.stderr)
        return 1

    print("storage  : %d 字元" % len(storage), file=sys.stderr)

    result = parse_rules(storage)
    result["page"] = where

    print("關鍵訊息 : %d 條（共 %d 個輸出條件）"
          % (len(result["extracts"]),
             sum(len(one["conds"]) for one in result["extracts"])),
          file=sys.stderr)
    print("案例     : %d 個" % len(result["cases"]), file=sys.stderr)
    print("表格     : 這一頁有 %d 張" % result["tables_found"], file=sys.stderr)

    if result["problems"]:
        print("-" * 60, file=sys.stderr)
        for one in result["problems"]:
            print("⚠️ %s" % one, file=sys.stderr)

    # JSON 走 stdout，可以直接存檔或往後接管線。
    print(json.dumps(result, ensure_ascii=False, indent=2))

    # 有問題時回 1，這樣 CI 或 shell 判斷得出來。
    return 1 if result["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
