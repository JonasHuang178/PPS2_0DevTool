#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""get_variadic_tables —— 把 Confluence 上那一頁的兩張表收成一份 JSON。

頁面長這樣：一個項目符號寫著表名，**下一個東西**就是那張表。

    - Normal_Table
    | # | Pattern | Variadic Table Name |
    | 1 | FOO     | alpha | beta       |      ← 格子裡用 | 分隔，順序有意義

    - Highlight_Table
    | # | Pattern | Variadic Table Name | Rule |

和 add_analysis_note.py 共用 `script_utils/confluence_table_utils`：那邊負責把
storage 拆成「表格 × 列 × 格 × 段」，這裡只放這一頁自己的規矩。

## 這一頁的規矩

* **分隔符號是 `|`**，`,` 和 `，` 當相容寫法照樣吃。
  為什麼不是逗號：`Rule` 那一欄可能是中文句子，而中文句子裡逗號和頓號都很常
  出現 —— 分隔符號不能是「值裡面也會有」的字。`|` 在表名和中文句子裡都不會
  自然出現。
* **換行只是排版**，沒有語意。所以一格是「一串有序清單」，不是「好幾組」。
  作法是每一行各自切、再接成一串，而不是先接成一行再切 —— 後者會把行尾那個
  分隔符號吃掉。
  擋不住的一件事：有人為了好看把一個名字從中間斷成兩半（`MY_LONG` 換行
  `_NAME`），那會變成兩項，而且**沒有辦法偵測**。換行只能斷在分隔符號旁邊。
* **`#` 就是 No**，不可以重複。
* **`Pattern` 只會有一行**，多於一行報錯。它是一個字串名，不驗語法。
* **`Rule` 的數量要和 `Variadic Table Name` 一樣多**，不一樣報錯 —— 那通常是
  少打了一項，現在不抓，以後會變成「規則莫名其妙套到別的表上」。
* **空格子跳過**，不算錯。
* **重複的值以第一個為主**（同一格、跨列都算，大小寫視為同一個）。
* 兩個區段就是 `Normal_Table` 和 `Highlight_Table`。標題出現兩次、版面順序不是
  「標題→表→標題→表」、出現合併儲存格 —— 這三件事都**不預期**，直接報錯。

## 怎麼指定頁面

`PAGE_ID` 寫在下面的設定區，直接改那一行。要臨時換一頁用 `--page`，要拿存下來
的 storage 離線跑用 `--file`。

## 憑證

和 add_analysis_note.py 同一套：**設定檔優先、設定區墊底**，設定檔是這個檔案
旁邊的 `get_variadic_tables.conf`（自己一份，不和 add_analysis_note 共用）。
權杖填在設定檔裡，設定區那一行留著範本值就好 —— 這個檔案會進版控。
"""

import argparse
import io
import json
import os
import stat
import sys


# ===========================================================================
# 設定區
# ===========================================================================

# script_utils 在哪。留空＝這個檔案的上一層底下的 scripts/。
UTILS_PATH = ""

# 外部設定檔。留空＝這個檔案旁邊的 get_variadic_tables.conf（沒有就不讀，不是
# 錯誤）。優先序：設定檔 → 這個設定區。
CONFIG_PATH = ""

# --- 要讀哪一頁 ----------------------------------------------------------

# 頁面 id。就是網址裡 pageId= 後面那一串，或是「頁面資訊」裡看到的那個數字。
PAGE_ID = "PUT_YOUR_PAGE_ID_HERE"

# --- Confluence ----------------------------------------------------------

# 站台網址，**要帶 context path**。API 的根是這個值後面接 /rest/api，所以
# 少一截或多一截都會變成 404，而 404 的訊息看起來像「找不到頁面」。
#
#   瀏覽器上看到 https://wiki.example.com/confluence/display/ENG/Foo
#   這裡就要填     https://wiki.example.com/confluence
#
# 判斷方法：隨便開一頁，取 /display 或 /pages 前面那一段。
CONFLUENCE_URL = "https://wiki.example.com"

# Confluence 的 personal access token。**填在設定檔裡，不要填在這裡** ——
# 這個檔案會進版控。這支只讀頁面，所以唯讀權限的服務帳號權杖就夠了。
CONFLUENCE_TOKEN = "PUT_YOUR_CONFLUENCE_PAT_HERE"

# 自簽憑證的站台設成 False。
VERIFY_SSL = True

# 一次請求等多久（秒）。
TIMEOUT_SECONDS = 30

# --- 頁面上的字 ----------------------------------------------------------

# 兩個區段的標題。要和頁面上**完全一樣**（前後的項目符號會自己剝掉）。
NORMAL_TITLE = "Normal_Table"
HIGHLIGHT_TITLE = "Highlight_Table"

# 欄位的標頭。對欄靠的是**名稱**不是第幾欄，所以頁面上欄序可以調、可以多一欄
# 備註。改這裡就等於改頁面上那一格要寫什麼字。
FIELD_NO = "#"
FIELD_PATTERN = "Pattern"
FIELD_NAMES = "Variadic Table Name"
FIELD_RULE = "Rule"

# --- 切割 ----------------------------------------------------------------

# 主要的分隔符號，也是文件上要教人寫的那一個。
SEPARATOR = "|"

# 相容寫法：用逗號寫的照樣吃，全形半形都收。
#
# **只用在「Variadic Table Name」那一欄，不用在「Rule」。** 原因就是選 `|` 的
# 那個原因：規則可能是中文句子，而中文句子裡逗號很常出現 ——
# 「溫度 > 10, 小於 20」是一條規則，不是兩條。表名裡則不會有逗號。
#
# 設成 () 就完全不吃逗號。
SEPARATOR_ALIASES = (",", "，")

# --- 產物 ----------------------------------------------------------------

# JSON 寫到哪個檔。相對路徑是**相對於這個腳本所在的資料夾**，不是執行時的工作
# 目錄 —— 這樣從哪裡跑都會寫到同一個地方。命令列的 -o 優先，而且照一般習慣，
# 相對於執行時的工作目錄。設成 "" 就印在 stdout。
OUTPUT_JSON = "variadic_tables.json"


# ===========================================================================
# 外部設定檔
# ===========================================================================

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_HERE)

_CONFIG_NAME = "get_variadic_tables.conf"

# 設定檔裡的值一律是字串，但有幾個設定不是字串 —— 不轉型別的話
# `VERIFY_SSL = False` 會變成字串 'False'，而那是 True。
_QUOTES = ("'", '"')


def _as_bool(value):
    text = value.strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    raise ValueError("要 true 或 false，收到 %r" % value)


def _as_int(value):
    return int(value.strip())


# 設定檔管得到哪些名字。值是轉型別的函式，None＝照字串收。
#
# 沒列在這裡的名字（UTILS_PATH、兩個標題、欄位名、分隔符號…）**只能改這個檔案
# 的設定區** —— 它們不是「每台機器不一樣」的東西，是「這一頁長什麼樣」的東西。
_CONFIG_KEYS = {
    "PAGE_ID": None,
    "CONFLUENCE_URL": None,
    "CONFLUENCE_TOKEN": None,
    "VERIFY_SSL": _as_bool,
    "TIMEOUT_SECONDS": _as_int,
    "OUTPUT_JSON": None,
}

# 還是範本值就擋下來。不擋的話會變成一個看起來像「找不到頁面」的 404。
_PLACEHOLDERS = {
    "PAGE_ID": "PUT_YOUR_PAGE_ID_HERE",
    "CONFLUENCE_URL": "https://wiki.example.com",
    "CONFLUENCE_TOKEN": "PUT_YOUR_CONFLUENCE_PAT_HERE",
}


def _config_file():
    return CONFIG_PATH or os.path.join(_HERE, _CONFIG_NAME)


def _complain(message):
    """設定檔的毛病走 stderr。

    這支在讀設定的時候還沒有 logger（logger 在 script_utils 底下，而
    UTILS_PATH 本身是設定區的東西），所以這幾行只能自己印。
    """
    sys.stderr.write("[設定檔] %s\n" % message)


def _read_config():
    """讀設定檔，回 {名字: 值}。檔案不在就回空的（不是錯誤）。

    一行一個 `名字 = 值`，`#` 開頭是註解。值前後的空白去掉；要保留空白就用
    引號包起來（`TITLE_JOIN = " / "`）。
    """
    path = _config_file()
    if not os.path.exists(path):
        return {}

    try:
        info = os.stat(path)
    except OSError as exc:
        _complain("看不到 %s：%s" % (path, exc))
        return {}

    # 裡面有權杖。別人讀得到就喊一聲 —— 不擋，擋了會讓人在不懂為什麼的情況下
    # 卡住，但這件事必須講。
    if info.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        _complain("%s 別人也讀得到（裡面有權杖）。建議 chmod 600 %s"
                  % (path, path))

    try:
        text = io.open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as exc:
        _complain("讀不開 %s：%s" % (path, exc))
        return {}

    out = {}
    for number, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            _complain("%s 第 %d 行沒有 '='，跳過：%s" % (path, number, line))
            continue

        name, _, value = line.partition("=")
        name = name.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] in _QUOTES and value[-1] == value[0]:
            value = value[1:-1]

        if name not in _CONFIG_KEYS:
            _complain("%s 第 %d 行的 %r 不是這支看得懂的設定，跳過"
                      % (path, number, name))
            continue

        convert = _CONFIG_KEYS[name]
        if convert is None:
            out[name] = value
            continue
        try:
            out[name] = convert(value)
        except (TypeError, ValueError) as exc:
            # 只有這一個名字退回設定區的值，其他照收 —— 一個打錯不該讓整份
            # 設定檔作廢。
            _complain("%s 第 %d 行的 %s 轉不過去（%s），改用設定區的值"
                      % (path, number, name, exc))
    return out


def _apply_config():
    globals().update(_read_config())


def _still_placeholder():
    """回還沒填的設定名清單。"""
    return [name for name, example in _PLACEHOLDERS.items()
            if globals().get(name) == example]


# ===========================================================================
# 掛上 script_utils
# ===========================================================================

_apply_config()

sys.path.insert(0, UTILS_PATH or os.path.join(_REPO_ROOT, "scripts"))

from script_utils import logger                     # noqa: E402
from script_utils import confluence_table_utils      # noqa: E402


# ===========================================================================
# 一、一格的字 → 一串有序清單
# ===========================================================================

def split_values(cell, aliases=()):
    """一格（段落清單）→ [值, ...]，順序照寫的順序。

    每一行各自切、再接成一串。**不是**先把行接成一句再切 —— 那樣會把行尾的
    分隔符號吃掉，`alpha |`＋`beta` 會變成一項 `alpha beta`。

    空項目直接丟掉（行尾多一個分隔符號、連打兩個、整格空白都算）。

    aliases 是「也當成分隔符號」的字。呼叫端逐欄決定 —— 逗號在表名那一欄是
    分隔符號，在規則那一欄是句子的一部分。
    """
    out = []
    for piece in cell:
        text = piece
        for alias in aliases:
            text = text.replace(alias, SEPARATOR)
        for value in text.split(SEPARATOR):
            value = value.strip()
            if value:
                out.append(value)
    return out


def dedupe(values, where, what, problems):
    """重複的值以第一個為主。大小寫視為同一個。

    不算錯（規格是「以第一個為主」），但要留一行 —— 悄悄少掉一項，之後沒人
    對得出來為什麼。
    """
    seen = {}
    out = []
    for value in values:
        key = value.lower()
        if key in seen:
            logger.warn("%s的「%s」裡 %r 重複了（已經有 %r），以第一個為主"
                        % (where, what, value, seen[key]))
            continue
        seen[key] = value
        out.append(value)
    return out


def one_line(cell, where, what, problems):
    """只會有一行的格子。多於一行報錯，回 None。"""
    if not cell:
        return ""
    if len(cell) > 1:
        problems.append("%s的「%s」有 %d 行，這一欄只能有一行：%s"
                        % (where, what, len(cell),
                           " ⏎ ".join(repr(one) for one in cell)))
        return None
    return cell[0].strip()


# ===========================================================================
# 二、一張表 → [{...}, ...]
# ===========================================================================

def read_table(table, where, with_rule, problems):
    """一張表 → 列的清單。有毛病的那一列跳過，其他照收。"""
    fields = {"no": FIELD_NO,
              "pattern": FIELD_PATTERN,
              "names": FIELD_NAMES}
    if with_rule:
        fields["rule"] = FIELD_RULE

    rows = confluence_table_utils.rows_as_dicts(table, fields, where, problems)

    out = []
    seen_no = {}
    for row in rows:
        at = "%s 第 %d 列" % (where, row["_row"])

        no = one_line(row["no"], at, FIELD_NO, problems)
        pattern = one_line(row["pattern"], at, FIELD_PATTERN, problems)
        if no is None or pattern is None:
            continue

        # 「# 就是 No，不可以重複」。重複的那一列整列不收 —— 收了的話用它的人
        # 得自己決定要哪一個，而那是我們現在就該回答的問題。
        if not no:
            problems.append("%s的「%s」是空的" % (at, FIELD_NO))
            continue
        if no in seen_no:
            problems.append("%s的「%s」是 %s，和第 %d 列撞號 —— 不可以重複"
                            % (at, FIELD_NO, no, seen_no[no]))
            continue
        seen_no[no] = row["_row"]

        names = dedupe(split_values(row["names"], SEPARATOR_ALIASES),
                       at, FIELD_NAMES, problems)
        one = {"no": no, "pattern": pattern, "variadic_table_name": names}

        if with_rule:
            # 規則那一欄**不吃逗號**，見 SEPARATOR_ALIASES 的說明。
            rule = dedupe(split_values(row["rule"]), at, FIELD_RULE, problems)
            # 數量對不上就報錯。少打一項現在不抓，之後會變成規則套到別的表上。
            if len(rule) != len(names):
                problems.append(
                    "%s的「%s」有 %d 項，「%s」有 %d 項 —— 兩邊要一樣多"
                    % (at, FIELD_RULE, len(rule), FIELD_NAMES, len(names)))
            one["rule"] = rule

        out.append(one)
    return out


# ===========================================================================
# 三、一整頁 → JSON
# ===========================================================================

def titles_at(texts, name, problems):
    """那個標題在頁面上的位置。沒有或出現不只一次都報錯，回 None。"""
    hits = [at for at, text in texts if text.strip(" -*·•\t") == name]
    if not hits:
        problems.append("頁面上找不到區段標題「%s」（要完全相同，不能帶冒號或"
                        "其他標點）" % name)
        return None
    if len(hits) > 1:
        problems.append("區段標題「%s」在頁面上出現 %d 次 —— 只能有一個"
                        % (name, len(hits)))
        return None
    return hits[0]


def parse_page(storage, problems):
    """一頁的 storage → {"normal_table": [...], "highlight_table": [...]}。"""
    tables, texts, spans = confluence_table_utils.read_page(storage)

    # 合併儲存格會讓欄位整排左移，解析出來的東西看起來合法但是錯的。不預期有，
    # 所以直接停，不要「盡量解析」。
    if spans:
        for at, kind, value in spans:
            problems.append("第 %d 行第 %d 欄有合併儲存格（%s=%s）—— 這一頁不"
                            "應該有合併儲存格" % (at[0], at[1], kind, value))
        return None

    normal_at = titles_at(texts, NORMAL_TITLE, problems)
    highlight_at = titles_at(texts, HIGHLIGHT_TITLE, problems)
    if normal_at is None or highlight_at is None:
        return None

    if len(tables) != 2:
        problems.append("頁面上有 %d 張表，預期剛好 2 張（%s 一張、%s 一張）"
                        % (len(tables), NORMAL_TITLE, HIGHLIGHT_TITLE))
        return None

    # 版面必須是「標題→表→標題→表」。兩個標題先連著寫、表格擺在後面的話，
    # 「標題之後的第一張表」會兩個都指到同一張。
    first, second = sorted(tables, key=lambda one: one["at"])
    if not (normal_at < first["at"] < highlight_at < second["at"]):
        # 位置連「欄」一起印：storage 常常整頁擠成一行，只印行號的話四個位置會
        # 全部長得一樣，看不出誰在誰前面。
        where = lambda at: "第 %d 行第 %d 欄" % at
        problems.append(
            "版面不是「標題→表→標題→表」：%s 在%s、第一張表在%s、%s 在%s、"
            "第二張表在%s"
            % (NORMAL_TITLE, where(normal_at), where(first["at"]),
               HIGHLIGHT_TITLE, where(highlight_at), where(second["at"])))
        return None

    return {
        "normal_table": read_table(first, NORMAL_TITLE, False, problems),
        "highlight_table": read_table(second, HIGHLIGHT_TITLE, True, problems),
    }


# ===========================================================================
# 四、入口
# ===========================================================================

def fetch(page_id):
    """去 Confluence 拿一頁的 storage。"""
    from script_utils import confluence_utils

    info = confluence_utils.get_page_info(
        CONFLUENCE_URL, CONFLUENCE_TOKEN, page_id, expand="body.storage",
        timeout=TIMEOUT_SECONDS, verify_ssl=VERIFY_SSL)
    body = ((info or {}).get("body") or {}).get("storage") or {}
    return info, body.get("value") or ""


def out_path(given):
    """-o 相對於工作目錄，設定區的值相對於腳本所在的資料夾。"""
    if given:
        return os.path.abspath(given)
    if not OUTPUT_JSON:
        return ""
    if os.path.isabs(OUTPUT_JSON):
        return OUTPUT_JSON
    return os.path.join(_HERE, OUTPUT_JSON)


def main():
    parser = argparse.ArgumentParser(
        description="把 Confluence 那一頁的 Normal_Table 與 Highlight_Table "
                    "收成一份 JSON",
        epilog="例：get_variadic_tables.py -o variadic_tables.json")
    parser.add_argument("--page", help="改讀別的頁面 id，不動設定區的 PAGE_ID")
    parser.add_argument("--file", help="離線模式：解析存下來的 storage 檔，"
                                      "不連線（驗解析用）")
    parser.add_argument("-o", "--out", help="JSON 寫到這個檔（相對於工作目錄）；"
                                           "不給就看設定區的 OUTPUT_JSON")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（走 stderr）")
    args = parser.parse_args()

    if args.verbose:
        logger.set_verbose(True)

    problems = []
    source = {}

    if args.file:
        # 離線模式不需要網址也不需要權杖，所以不檢查範本值。
        logger.info("來源     : %s" % args.file)
        try:
            storage = io.open(args.file, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError) as exc:
            logger.error("讀不開 %s：%s" % (args.file, exc))
            return 2
        source = {"file": os.path.abspath(args.file)}
    else:
        page_id = args.page or PAGE_ID

        # 範本值擋在這裡。不擋的話會變成一個看起來像「找不到頁面」的 404。
        missing = [name for name in _still_placeholder()
                   if not (name == "PAGE_ID" and args.page)]
        if missing:
            logger.error("下面這幾個設定還是範本裡的值，不是你的環境：")
            for name in missing:
                logger.error("  %s = %r" % (name, globals().get(name)))
            logger.error("填在設定區，或旁邊的 %s（設定檔優先）。"
                         % _config_file())
            return 2

        from script_utils import confluence_utils
        logger.info("來源     : %s 的頁面 %s" % (CONFLUENCE_URL, page_id))
        try:
            info, storage = fetch(page_id)
        except confluence_utils.ConfluenceError as exc:
            logger.error("拿不到頁面 %s：%s" % (page_id, exc))
            logger.error("404 的話先看 CONFLUENCE_URL 的 context path 對不對"
                         " —— API 的根是它後面接 /rest/api。")
            return 2
        source = {"page_id": str(page_id),
                  "page_title": (info or {}).get("title") or "",
                  "page_url": "%s/pages/viewpage.action?pageId=%s"
                              % (CONFLUENCE_URL.rstrip("/"), page_id)}
        logger.info("頁面     : %s" % source["page_title"])

    logger.info("storage  : %d 字元" % len(storage))

    parsed = parse_page(storage, problems)

    if parsed is None:
        logger.error("這一頁解不開：")
        for one in problems:
            logger.error("  %s" % one)
        return 1

    result = dict(source)
    result.update(parsed)
    result["problems"] = problems

    logger.info("%-8s : %d 列" % (NORMAL_TITLE, len(parsed["normal_table"])))
    logger.info("%-8s : %d 列" % (HIGHLIGHT_TITLE,
                                  len(parsed["highlight_table"])))
    for one in problems:
        logger.error("  %s" % one)

    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    target = out_path(args.out)
    if target:
        io.open(target, "w", encoding="utf-8").write(text)
        logger.info("寫出     : %s（%d 字元）" % (target, len(text)))
    else:
        sys.stdout.write(text)

    # 有毛病但東西產出來了：回 1，讓呼叫端知道這一份不完整。
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
