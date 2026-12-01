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

一條關鍵訊息可以佔好幾列：**編號相同的列是同一條**。
  * 「輸出條件」留空的那一列，它的「輸出」就是預設輸出（所有條件都不成立時
    用的那一句）。一條最多一列這種。
  * 「輸出條件」有填的列，依**列的順序**編成 1、2、3……編號是程式發的，
    作者不用寫、也就不會寫錯。
  * 續列裡「項目名稱」「怎麼找」這些欄位留空就是「同上」，不必重複貼。

解析完的 JSON 直接對應 log_analyze_locked.py 要的那幾樣東西，但這支**不會**
去改那個腳本 —— 接線是下一步的事。
"""

import argparse
import json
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
# 一、把 storage 裡的表格拆成「列 × 格」
# ---------------------------------------------------------------------------

class _TableReader(HTMLParser):
    """從 storage 挑出表格。只收最外層的表，巢狀表的文字併進所在的格。

    用 html.parser 而不是正規表示式：格子裡會有 <p>、<br/>、&quot; 這些東西，
    巨集甚至會帶一整張表進來，用字串比對遲早會漏。

    每張表記下它在原文裡的位置（行, 欄），這樣才能回答「某段文字之後的第一張
    表是哪一張」—— storage 常常整頁擠成一行，所以位置要連欄一起比。
    """

    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.tables = []        # [{"at": (行, 欄), "rows": [[格, ...], ...]}]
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

        if len(self._open) != 1:
            # 不在表格裡，或在巢狀表裡 —— 巢狀表的文字還是會進外層的格。
            if tag == "br" and self._cell is not None:
                self._cell.append(" ")
            return

        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell = []
            for name, value in attrs:
                if name in ("colspan", "rowspan") and value not in (None, "1"):
                    self.spans.append((self.getpos(), name, value))
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag == "table":
            if not self._open:
                return
            at = self._open.pop()
            if not self._open:                      # 最外層關起來才收
                self.tables.append({"at": at, "rows": self._rows or []})
                self._rows = None
            return

        if len(self._open) != 1:
            return

        if tag in ("td", "th") and self._cell is not None:
            text = " ".join("".join(self._cell).split())
            if self._row is not None:
                self._row.append(text)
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
    """把一張表變成 [{欄位鍵: 值}, ...]，第一列當標頭。

    對欄靠的是標頭的**名稱**，不是第幾欄 —— 所以頁面上欄位的順序可以調、
    可以多一欄備註，解析不受影響。沒有名字的欄（標頭那一格是空的）直接忽略，
    那通常是畫表格時多留的一欄。
    """
    rows = table["rows"]
    if not rows:
        problems.append("%s 的表格是空的" % where)
        return []

    header = rows[0]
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
# 三、把列組成規則
# ---------------------------------------------------------------------------

_INHERIT = ("item", "how", "what", "multiple")


def build_extracts(rows, problems):
    """把「關鍵資訊」的列組成規則清單。

    編號相同的列是同一條；續列裡留空的欄位是「同上」。輸出條件留空的那一列
    是預設輸出（編號 0），其餘依列序編 1、2、3……
    """
    rules = []
    by_id = {}
    last_id = ""

    for row in rows:
        ident = row["id"] or last_id            # 編號留空 = 同上
        if not ident:
            problems.append("第 %d 列沒有編號，而且前面也沒有可以接的編號"
                            % row["_row"])
            continue
        last_id = ident

        rule = by_id.get(ident)
        if rule is None:
            rule = {"id": ident, "item": "", "how": "", "what": "",
                    "multiple": "", "default_output": "", "conds": [],
                    "_rows": []}
            by_id[ident] = rule
            rules.append(rule)

        rule["_rows"].append(row["_row"])
        for key in _INHERIT:
            if row[key] and not rule[key]:
                rule[key] = row[key]
            elif row[key] and row[key] != rule[key]:
                problems.append(
                    "編號 %s 的「%s」在第 %d 列又寫了一次、而且不一樣（%r vs %r）"
                    "—— 續列裡這幾欄留空就是同上"
                    % (ident, EXTRACT_FIELDS[key], row["_row"],
                       row[key], rule[key]))

        condition, output = row["condition"], row["output"]
        if condition:
            if not output:
                problems.append("編號 %s 第 %d 列有輸出條件、但「輸出」是空的"
                                % (ident, row["_row"]))
                continue
            rule["conds"].append({"number": len(rule["conds"]) + 1,
                                  "condition": condition, "output": output})
        elif output:
            if rule["default_output"]:
                problems.append(
                    "編號 %s 有兩列的輸出條件都是空的（第 %s 列）—— 預設輸出"
                    "只能有一列" % (ident, "、".join(str(n) for n in rule["_rows"])))
                continue
            rule["default_output"] = output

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
                "編號 %s 沒有預設輸出 —— 請補一列：輸出條件留空、「輸出」填上"
                "所有條件都不成立時要講的那一句" % rule["id"])

        del rule["_rows"]

    return rules


def build_cases(rows, problems):
    """把「案例清單」的列組成案例清單。列的順序就是優先順序，原樣保留。"""
    cases = []
    seen = set()

    for row in rows:
        case = dict((key, row[key]) for key in CASE_FIELDS)
        empty = [CASE_FIELDS[key] for key in sorted(CASE_FIELDS) if not row[key]]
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
# 四、內建範例：不連線也能確認解析規則
# ---------------------------------------------------------------------------

def _cell(text, tag="td"):
    return "<%s><p>%s</p></%s>" % (tag, text, tag)


def _table(header, rows):
    out = ["<tr>%s</tr>" % "".join(_cell(one, "th") for one in header)]
    for row in rows:
        out.append("<tr>%s</tr>" % "".join(_cell(one) for one in row))
    return "<table><tbody>%s</tbody></table>" % "".join(out)


# 刻意做得和真頁面一樣彎：項目符號當區段標題、標頭多一欄「備註」、續列的
# 編號與項目名稱留空、條件與輸出同列。
SAMPLE_STORAGE = (
    "<ul><li><p>關鍵資訊</p></li></ul>"
    + _table(
        ["編號", "項目名稱", "怎麼找", "要取什麼", "多筆處理",
         "輸出條件", "輸出", "備註"],
        [
            ["K-001", "測試模式", '在 log 裡找出現 "support mode:" 的那一行。',
             '取 "support mode:" 這個冒號後面的全部內容，到該行結尾為止。',
             "只取第一個", "", "此測試模式為 `&lt;取到的內容&gt;`", ""],
            ["", "", "", "", "", "如果這一條一次都沒命中。",
             "log 裡沒有記錄測試模式", ""],
            ["", "", "", "", "",
             '如果 log 裡有出現 "Test Case Fail"，而且取到的值包含 "debug mode"。',
             "本次測試為 Fail，並開啟 debug mode", ""],
            ["", "", "", "", "",
             '如果 log 裡有出現 "Test Case Fail"，而且取到的值不包含 "debug mode"。',
             "本次測試為 Fail，沒有開啟 debug mode", "優先度低"],
            ["K-003", "連接裝置", '在 log 裡找出現 "Device connected:" 的那些行。',
             '取 "Device connected:" 冒號後面的第一個字，遇到空白或括號就停。',
             "全部列出", "", "此次連接的裝置為 `&lt;取到的內容&gt;`", ""],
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
# 五、入口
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
