#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_variadic_tables —— 拿 get_variadic_tables 的產物去跑那兩支腳本。

`get_variadic_tables.py` 產的 JSON **不能整份餵給消費端**：上色那一支的
`--rules` 要的是「最外層就是一個陣列」的規則清單，而那份 JSON 是一個 dict，
外面還包了三層（表 → 列 → runs）。這一支就是中間那段膠水 —— 把每一層拆開，
照順序去叫那兩支腳本。

    variadic_tables.json
      ├─ normal_table[]       → parsing_VariadicTable.py           （不上色）
      │    └─ variadic_table_name[] → 合起來當 --tables
      └─ highlight_table[]    → parsing_VariadicTable_Highlight.py
           ├─ runs[]            一個 run 一次：--title + --rules   （上色）
           │    ├─ title_filter → --title
           │    └─ rules        → --rules
           └─ plain_table_name[] → 合起來跑一次：--tables + --rules []
                                                                   （不上色）

`plain_table_name` 是 highlight_table 那一列裡**沒有規則**的表名：那幾張要出圖
但不要顏色。它們一樣交給**上色那一支**，規則給一個空陣列 —— 為的是輸出資料夾。
消費端的輸出資料夾是照**腳本檔名**分的（`output/<腳本>/<pattern>/`），交給不上色
那一支的話，同一列寫在 Highlight_Table 裡的表，圖會散在兩個資料夾裡。

所以這一支不碰 normal_table 以外的東西，但「不上色」這件事有兩個入口：
Normal_Table 那一欄，和 Highlight_Table 裡沒有規則的表名。

## 一個 run 就是跑一次

上色那一支的 `--rules` 是**全域**的：每一條規則自己拿欄位標題去各張表的表頭
找，找不到就跳過那一條。所以「兩張表都有 Result 欄、但要塗不同顏色」一次跑不
出來 —— 得一張表跑一次。`runs` 已經照表分好組了，這一支就照著一個一個跑。

不上色那一支相反：它沒有規則，而 `--tables` 收的是一整份標題清單，所以整份
`normal_table` 合起來**跑一次**就夠。分開跑反而更糟 —— 同一個標題第二次出現會
被加上 `_2` 這種序號，變成一堆看起來很像但其實重複的檔案。

## 兩支都是開子行程

兩支都有命令列入口，所以都用子行程跑：一次跑爆掉不會拖累後面幾次，全域
設定（`--png-only` 之類）不會從這一次漏到下一次，`--dry-run` 印出來的每一行
都可以直接貼到終端機。這一支也就不必 import 任何消費端的東西。

  上色    `parsing_VariadicTable_Highlight.py --log --title --rules`
  不上色  `parsing_VariadicTable.py --log --tables`

`--only` 選的是**哪一支腳本**，也就是哪一個區段：`--only highlight` 跑整個
highlight_table（上色的 runs，加上沒有規則的那幾張），`--only normal` 只跑
normal_table。

不上色那一支走 `--tables`（`[{"title": ...}, ...]`）而不是它的簡寫 `--title`：
表名裡本來就可能有逗號，串成一行就分不回來了。

`parsing_VariadicTable.py` 的命令列入口是後來才加的（add-log-info-tab 上「log_info：
parsing_VariadicTable 也加上命令列入口」那個 commit）。checkout 舊的話子行程會回
argparse 的「unrecognized arguments: --tables」—— 這一支認得出那一句，會轉成
「那一份 checkout 太舊」。

## Pattern 那一欄怎麼用（這是一個假設）

頁面上的 `Pattern` 被當成「這一列適用於哪一隻 log」，所以預設**只跑 Pattern 和
這份 log 對得上的列**（前後空白去掉、大小寫不計，其餘一字不差；格子空白＝所有
log 都套）。

log 自己的名字從結果區塊 `[Test Pass ]` / `[Test Fail ]` 的**下一行**來：

    E27T, PPS2_E27T_RDT - PPS2_E27T_RDT
    └┬─┘  └──────┬─────┘   └──────┬─────┘
  category   sub_category      **name**

要的是 **name**，` - `（前後各一個空白）後面那一段。這三個長得很像，頁面上填錯
成另外兩個的哪一個是最容易發生的事 —— 所以一列都沒對上的時候會回頭檢查是不是
填成 category 或 sub-category 了，並且直接講出來。

這個值走 `script_utils.pps_log_utils`，不是 log_info —— 那是 log_info 自己也在
用的同一支，所以和消費端決定輸出資料夾用的是同一個值，而且這一段不需要另外那個
branch。想先看這份 log 的 pattern 是什麼就用 `--show-pattern`。

猜錯的話用 `--all-patterns` 把這個篩選整個關掉，或是用 `--pattern` 直接指定要
比對的名字。

## 要有另外那個 branch

那兩支腳本在 `scripts/log_info/log_script/`，只在 **add-log-info-tab** 那個
branch 上。從 add-log-analyze-tools 直接跑會找不到檔案 —— 這一支會講清楚少了
什麼，不會丟一個光看訊息不知道要做什麼的 ImportError 出來。

要畫圖要有 Pillow（`pip install pillow`）。沒裝的話會在真的要畫的時候才說。
"""

import argparse
import io
import json
import os
import re
import shlex
import subprocess
import sys


# ===========================================================================
# 設定區
#
# 這一支**沒有外部設定檔** —— 它不碰憑證，而兩個會因機器而異的值（log 在哪、
# 那兩支腳本在哪）本來就是命令列參數。要固定下來就改下面這幾行。
# ===========================================================================

# script_utils 在哪。留空＝這個檔案的上一層底下的 scripts/。
UTILS_PATH = ""

# 那兩支腳本在哪個資料夾。留空＝上面那個 scripts/ 底下的
# log_info/log_script —— 那兩支腳本和 script_utils、log_info 本來就在同一棵樹
# 裡，所以把 UTILS_PATH 指到另一份 checkout，這一個會跟著過去。
# 命令列的 --script-dir 優先。
SCRIPT_DIR = ""

# 那兩支腳本的檔名。
HIGHLIGHT_SCRIPT = "parsing_VariadicTable_Highlight.py"
NORMAL_SCRIPT = "parsing_VariadicTable.py"

# 預設吃哪一份產物。相對路徑是**相對於這個腳本所在的資料夾**，和
# get_variadic_tables.py 的 OUTPUT_JSON 同一套，所以兩支不給參數就會對上。
INPUT_JSON = "variadic_tables.json"

# 子行程用哪一個 python。留空＝跑這一支的那一個（sys.executable）。
PYTHON = ""

# 頁面上那一欄的名字，只用在訊息裡。和 get_variadic_tables.py 的 FIELD_NAMES
# 是同一個欄位 —— 改那邊的話這裡跟著改，不然訊息會指到一個不存在的欄位。
FIELD_NAMES = "Variadic Table Name"


# ===========================================================================
# 掛上 script_utils
# ===========================================================================

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_HERE)

_SCRIPTS_ROOT = UTILS_PATH or os.path.join(_REPO_ROOT, "scripts")

sys.path.insert(0, _SCRIPTS_ROOT)

from script_utils import logger                     # noqa: E402


# ===========================================================================
# 一、讀產物
# ===========================================================================

def artifact_path(given):
    """--json 相對於工作目錄，設定區的值相對於腳本所在的資料夾。"""
    if given:
        return os.path.abspath(given)
    if os.path.isabs(INPUT_JSON):
        return INPUT_JSON
    return os.path.join(_HERE, INPUT_JSON)


def load_artifact(path):
    """讀產物。回 dict；讀不開或形狀不對回 None。"""
    try:
        text = io.open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as exc:
        logger.error("讀不開 %s：%s" % (path, exc))
        logger.error("這一份是 get_variadic_tables.py 產的 —— 先跑它。")
        return None

    try:
        data = json.loads(text)
    except ValueError as exc:
        logger.error("%s 不是合法的 JSON：%s" % (path, exc))
        return None

    if not isinstance(data, dict) or ("normal_table" not in data
                                      and "highlight_table" not in data):
        logger.error("%s 不像 get_variadic_tables.py 的產物 —— 最外層要是一個"
                     " dict，而且至少要有 normal_table 或 highlight_table。"
                     % path)
        return None

    return data


def describe(data):
    """產物是從哪一頁來的，印一行。"""
    if data.get("page_url"):
        return "%s（%s）" % (data.get("page_title") or "?", data["page_url"])
    if data.get("file"):
        return "離線檔 %s" % data["file"]
    return "(來源不明)"


def show(data):
    """--list：把這份產物裡有什麼攤出來，什麼都不跑。"""
    sys.stdout.write("來源：%s\n" % describe(data))

    sys.stdout.write("\nnormal_table（不上色）\n")
    for row in data.get("normal_table") or []:
        sys.stdout.write("  #%-3s pattern=%-12s %s\n"
                         % (row.get("no") or "?",
                            row.get("pattern") or "(空白)",
                            "、".join(row.get("variadic_table_name") or [])
                            or "(沒有表名)"))

    sys.stdout.write("\nhighlight_table（上色）\n")
    for row in data.get("highlight_table") or []:
        sys.stdout.write("  #%-3s pattern=%-12s %s\n"
                         % (row.get("no") or "?",
                            row.get("pattern") or "(空白)",
                            "、".join(row.get("variadic_table_name") or [])
                            or "(沒有表名)"))
        for one in row.get("runs") or []:
            sys.stdout.write("       └ %s：%s\n"
                             % (one["title_filter"],
                                "、".join("%s 含 %s -> %s"
                                          % (rule["title"], rule["keyword"],
                                             rule.get("color") or "(預設)")
                                          for rule in one["rules"])))
        # 沒有規則的那幾張：它們寫在上色那個區段裡，但跑的是不上色那一支。
        plain = row.get("plain_table_name") or []
        if plain:
            sys.stdout.write("       └ 不上色（沒有規則）：%s\n"
                             % "、".join(plain))


# ===========================================================================
# 二、挑出這份 log 該套的列
# ===========================================================================

# 看不見的字元。從 Confluence 複製貼上很容易帶進來，而它們在畫面上、在錯誤
# 訊息裡、在 repr 以外的任何地方都長得和沒有一樣 ——「對不上」卻看起來一模一樣
# 的情形，十次有九次是這些。
_INVISIBLE = {
    u"\u200b": u"U+200B 零寬空格",
    u"\u200c": u"U+200C 零寬不連字",
    u"\u200d": u"U+200D 零寬連字",
    u"\u2060": u"U+2060 word joiner",
    u"\ufeff": u"U+FEFF BOM",
    u"\u00a0": u"U+00A0 不斷行空格",
    u"\u3000": u"U+3000 全形空格",
    u"\u2013": u"U+2013 en dash（不是 - ）",
    u"\u2014": u"U+2014 em dash（不是 - ）",
    u"\uff0d": u"U+FF0D 全形減號（不是 - ）",
    u"\uff3f": u"U+FF3F 全形底線（不是 _ ）",
}


def _key(value):
    """比對用的樣子：拿掉看不見的字元、空白收斂、不分大小寫。

    比對放寬，但**不**默默放過 —— 真的是靠放寬才對上的，呼叫端會印一句
    WARN 叫人去把頁面改好。原樣留著給訊息用，不要拿 _key 的結果去顯示。
    """
    text = value or ""
    for ch in (u"\u200b", u"\u200c", u"\u200d", u"\u2060", u"\ufeff"):
        text = text.replace(ch, u"")
    text = text.replace(u"\u00a0", u" ").replace(u"\u3000", u" ")
    return u" ".join(text.split()).lower()


def _codepoints(value):
    """把一個值連同看不見的東西印出來：ASCII 照原樣，其他的印 U+XXXX。"""
    out = []
    for ch in value or "":
        if ch in _INVISIBLE or ord(ch) < 0x20 or ord(ch) > 0x7e:
            out.append(u"<%s>" % _INVISIBLE.get(ch, u"U+%04X" % ord(ch)))
        else:
            out.append(ch)
    return u"".join(out)


def _same_raw(a, b):
    """兩個值的原樣是不是真的一樣。

    不能只拿 `strip()` 比 —— `strip()` 把不斷行空格之類的東西也當空白
    吃掉了，那正好是我們要拿出來講的那一種字元。
    """
    return _codepoints((a or "").strip()) == _codepoints((b or "").strip())


def _oddities(value):
    """這個值裡有哪些看不見的字元。"""
    return sorted(set(_INVISIBLE[ch] for ch in (value or "") if ch in _INVISIBLE))


def _matches(rows, value):
    """這些列裡，Pattern 等於 value 的有幾列。空格子不算。"""
    wanted = _key(value)
    if not wanted:
        return 0
    return len([row for row in rows if _key(row.get("pattern")) == wanted])


def explain_mismatch(rows, pattern):
    """一列都沒對上的時候，逐字講清楚差在哪裡。回幾行話。"""
    lines = []
    wanted = pattern or ""
    squashed = re.sub(r"[\s_\-]+", "", _key(wanted))

    for value in sorted(set((row.get("pattern") or "") for row in rows)):
        if not value:
            continue
        here = re.sub(r"[\s_\-]+", "", _key(value))
        if here == squashed:
            lines.append(u"頁面上的 %r 和 log 的 %r 只差在空白或分隔符號："
                         % (value, wanted))
            lines.append(u"  頁面：%s" % _codepoints(value))
            lines.append(u"  log ：%s" % _codepoints(wanted))
        elif squashed and (here in squashed or squashed in here):
            lines.append(u"頁面上的 %r 是 log 的 %r 的一部分（或反過來）"
                         u"—— 這一欄要填完整的 pattern name" % (value, wanted))

    bad = _oddities(wanted)
    if bad:
        lines.append(u"這份 log 解析出來的 pattern 裡有看不見的字元：%s"
                     % u"、".join(bad))
    for value in sorted(set((row.get("pattern") or "") for row in rows)):
        bad = _oddities(value)
        if bad:
            lines.append(u"頁面上的 %r 裡有看不見的字元：%s —— 把那一格重打一次"
                         % (value, u"、".join(bad)))
    return lines


def rows_for(rows, where, pattern, all_patterns, alternates=()):
    """照 Pattern 挑列。--all-patterns 就整個不挑。

    格子空白＝不限，所有 log 都套 —— 產物那邊本來就允許 Pattern 是空的
    （只有 `#` 空了才算錯），空的最合理的意思就是「沒有限制」。

    alternates 是 [(這是什麼, 值), ...]：一列都沒對上的時候拿來做「差一點就
    對上」的檢查。log 的 pattern 名稱旁邊還有 category 和 sub-category，三個
    長得很像（`E27T` / `PPS2_E27T_RDT` / `PPS2_E27T_RDT`），填表的人填錯哪
    一個是最可能的失敗原因 —— 而「沒對上」這三個字本身說不出是哪一種。
    """
    rows = list(rows)
    if all_patterns:
        return rows

    wanted = _key(pattern)
    out = []
    loose = []
    for row in rows:
        this = row.get("pattern") or ""
        if not this.strip() or _key(this) == wanted:
            out.append(row)
            # 原樣不一樣、放寬之後才一樣 —— 頁面上那一格有看不見的東西。
            if this.strip() and not _same_raw(this, pattern):
                loose.append(this)

    for this in sorted(set(loose)):
        logger.warn("%s：頁面上的 %s 和 log 的 %s 只差在大小寫或看不見的字元，"
                    "這次還是算它對上 —— 建議把那一格重打一次"
                    % (where, _codepoints(this), _codepoints(pattern or "")))

    # 這一句是正常的，不是毛病：一頁上本來就會有別隻 log 的列。講「選到幾列」
    # 而不是「跳過幾列」—— 以前那句話讀起來像出事了，但它在全部都跑成功的時候
    # 也會印。
    if out and len(out) != len(rows):
        logger.info("%s：%d 列裡有 %d 列是這份 log（Pattern=%s）的，其餘 %d 列"
                    "是別隻 log 的，跳過"
                    % (where, len(rows), len(out), pattern or "(空)",
                       len(rows) - len(out)))

    if rows and not out:
        logger.error("%s 的 %d 列裡沒有一列的 Pattern 對得上這份 log 的 %r。"
                     % (where, len(rows), pattern))
        logger.error("頁面上寫的是：%s"
                     % "、".join(sorted(set((row.get("pattern") or "(空白)")
                                            for row in rows))))
        for what, value in alternates:
            hits = _matches(rows, value)
            if hits:
                logger.error("不過有 %d 列對得上這份 log 的 %s %r —— 頁面上"
                             "那一欄要填的是 **pattern name**（判定下一行的"
                             " ` - ` 後面那一段），不是 %s。"
                             % (hits, what, value, what))
        for line in explain_mismatch(rows, pattern):
            logger.error(line)
        # 「那加 --all-patterns」這句留到最後再講 —— 兩張表都沒對上的時候
        # 這裡會跑兩次，同一句講兩遍只是噪音。
    return out


# ===========================================================================
# 三、兩支都是開子行程
# ===========================================================================

def highlight_argv(script, log_path, one, args):
    """組一次上色的命令。

    `--rules` 直接貼 JSON（消費端看到 `[` 開頭就當 JSON，不然當檔名），所以
    不需要為它開暫存檔。這裡是用參數陣列交給子行程的，沒有經過 shell，引號和
    中文都不會被動到。
    """
    argv = [args.python, script,
            "--log", log_path,
            "--title", one["title_filter"],
            "--rules", json.dumps(one["rules"], ensure_ascii=False)]

    if args.source_path:
        argv += ["--source-path", args.source_path]
    if args.png_only:
        argv += ["--png-only"]
    if args.match_mode:
        argv += ["--match-mode", args.match_mode]
    if args.match_case:
        argv += ["--match-case"]
    if args.verbose:
        argv += ["-v"]
    return argv


def titles_of(rows, field="variadic_table_name"):
    """這幾列的表名合起來，去掉重複（大小寫不計），順序照頁面上的。

    兩個欄位共用同一支：normal_table 的 `variadic_table_name`，和
    highlight_table 裡沒有規則的 `plain_table_name`。兩邊都是「一次跑一整份
    清單」，所以去重的規矩要一樣 —— 同一個標題跑第二次會被消費端加上 `_2`，
    變成一堆看起來很像但其實重複的檔案。

    舊的產物沒有 `plain_table_name` 這個鍵，`.get()` 會回 None，等於這一列
    沒有這一類的表名。
    """
    out = []
    seen = set()
    for row in rows:
        for name in row.get(field) or []:
            if name.lower() in seen:
                continue
            seen.add(name.lower())
            out.append(name)
    return out


# 「不上色」對上色那一支的講法：規則給一個空陣列。
#
# 不是傳一條比不中的假規則 —— 那會在 --dry-run 印出來的指令裡留下一條看起來
# 像真的、實際上永遠不生效的規則，而哪天某張表剛好有那個欄位就會真的上色。
PLAIN_RULES = "[]"


def plain_argv(script, log_path, titles, args):
    """組「在 highlight_table 裡、但沒有規則」那一次的命令。

    走的是**上色那一支**，規則給空陣列 —— 要的就是它的輸出資料夾
    （`output/parsing_VariadicTable_Highlight/`）：那幾張表在頁面上寫在
    Highlight_Table 裡，圖就該和同一列其他表的圖放在一起，有沒有上色是另
    一件事。交給不上色那一支的話，同一列的圖會散在兩個資料夾。

    一次跑完一整份清單，所以走 `--tables`（兩支都收這個旗標）而不是 `--title`。

    --match-mode / --match-case 不轉過去：沒有規則就沒有東西要比對。
    """
    tables = [{"title": name} for name in titles]
    argv = [args.python, script,
            "--log", log_path,
            "--tables", json.dumps(tables, ensure_ascii=False),
            "--rules", PLAIN_RULES]

    if args.source_path:
        argv += ["--source-path", args.source_path]
    if args.png_only:
        argv += ["--png-only"]
    if args.verbose:
        argv += ["-v"]
    return argv


def normal_argv(script, log_path, titles, args):
    """組不上色那一次的命令。

    走 `--tables`（一個 `[{"title": ...}, ...]` 的陣列）而不是 `--title` 的逗號
    串：表名裡本來就可能有逗號，串成一行就分不回來了。`--tables` 是 JSON，
    每一張表自己一個格子，沒有這個問題，而且打錯欄位名稱那一邊會擋下來。
    """
    tables = [{"title": name} for name in titles]
    argv = [args.python, script,
            "--log", log_path,
            "--tables", json.dumps(tables, ensure_ascii=False)]

    if args.source_path:
        argv += ["--source-path", args.source_path]
    if args.png_only:
        argv += ["--png-only"]
    if args.verbose:
        argv += ["-v"]
    # 不上色那一支沒有 --match-mode / --match-case，它沒有規則要比對。
    return argv


def _entry(data, section, row, title, coloured, kind):
    """manifest 的一筆。`order` 是頁面上的位置，寫檔前照它排。

    頁面順序＝`Normal_Table` 整段在前、`Highlight_Table` 在後；段內照列的順序，
    列內照「Variadic Table Name」那一欄寫的順序。上色與不上色在同一列裡是交錯
    的（哪幾張有規則是填表的人決定的），所以順序只能照那一欄，不能照執行順序
    —— 這一支是先跑上色、後跑不上色的。
    """
    rows = data.get(section) or []
    try:
        at_row = rows.index(row)
    except ValueError:                  # 不該發生：row 就是從那一段挑出來的
        at_row = len(rows)

    names = [one.lower() for one in (row.get("variadic_table_name") or [])]
    key = (title or "").lower()
    at_name = names.index(key) if key in names else len(names)

    return {"section": section,
            "no": row.get("no") or "",
            "title": title,
            "coloured": coloured,
            "kind": kind,
            "files": [],
            "order": [0 if section == "normal_table" else 1, at_row, at_name]}


def write_manifest(path, data, log_path, watch, entries, dry_run):
    """把「哪一張表產出了哪幾個檔」寫成一份 JSON，照頁面順序排。

    為什麼要這一份：檔名是**有損**的（空白換底線、特殊字元替換、同名第二張加
    `_2`），所以呼叫端沒辦法從檔名反推回表名 —— 要嘛在它那邊重寫一次消費端那
    幾條命名規則，要嘛就是這一份。而且產出的**順序不是頁面的順序**（這一支先
    跑上色、後跑不上色），所以照資料夾列出來或照 mtime 排都不對。

    `files` 是**看出來的**：每一次跑之前後各掃一次輸出資料夾，差集就是這一次
    產出的檔。所以這一支完全不必知道消費端怎麼取檔名。
    """
    ordered = sorted(entries, key=lambda one: one["order"])
    for one in ordered:
        one.pop("order", None)
        one["pngs"] = [name for name in one["files"]
                       if name.lower().endswith(".png")]

    out = {"log": log_path,
           "output_dir": watch,
           "dry_run": bool(dry_run),
           "tables": ordered}

    text = json.dumps(out, ensure_ascii=False, indent=2) + "\n"
    try:
        io.open(path, "w", encoding="utf-8").write(text)
    except (OSError, UnicodeEncodeError) as exc:
        logger.error("寫不出 %s：%s" % (path, exc))
        return 1

    pngs = sum(len(one["pngs"]) for one in ordered)
    logger.info("清單     : %s（%d 張表、%d 個 PNG，照頁面順序）"
                % (path, len(ordered), pngs))
    return 0


# 「為什麼什麼都沒產出」那段說明講過了沒有。
_SAID_WHY = False

# 這一輪下來一共動到幾個檔。`--all-patterns` 下單一一次沒產出是正常的
# （那本來就是別隻 log 的列），但**一次都沒產出**不是。
_MADE = 0


def have_pillow(python):
    """那一個 Python 裝了 Pillow 沒有。回 (有沒有, 版本或錯誤)。

    要在開跑之前問，是因為沒裝的時候那兩支腳本**退出碼是 0**，訊息又印在
    stdout，所以子行程回什麼都看不出來 —— 一張圖都沒產卻報「成功」。
    """
    try:
        done = subprocess.run(
            [python, "-c", "import PIL; print(PIL.__version__)"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as exc:
        return False, "叫不動 %s：%s" % (python, exc)

    if done.returncode:
        detail = (done.stderr or b"").decode("utf-8", "replace").strip()
        return False, detail.splitlines()[-1] if detail else "import PIL 失敗"
    return True, (done.stdout or b"").decode("utf-8", "replace").strip()


def files_under(folder):
    """那棵樹裡每一個檔的 {路徑: (大小, mtime)}。資料夾不在就回空的。

    拿來做「這一次到底產了什麼」的前後比對。不自己推輸出資料夾的路徑 ——
    那是消費端的規則（`output/{腳本}/{pattern}`），推錯了反而會講出假話。
    """
    out = {}
    for root, _dirs, names in os.walk(folder):
        for name in names:
            full = os.path.join(root, name)
            try:
                stat = os.stat(full)
            except OSError:
                continue
            out[full] = (stat.st_size, stat.st_mtime)
    return out


def report_output(before, folder, where):
    """比對前後，把這一次產出的檔案講出來。回那幾個檔的路徑（排序過）。

    回清單而不只是數量：`--manifest` 要的就是這一份 —— 哪一次產出了哪幾個檔，
    是**看出來的**，不是照消費端的命名規則推出來的。推的話得在這裡重寫一次
    「空白換底線、特殊字元替換、同名加 _2」那幾條，而它們哪天改了這邊不會知道。
    """
    after = files_under(folder)
    made = sorted(name for name, mark in after.items()
                  if before.get(name) != mark)

    pngs = [name for name in made if name.lower().endswith(".png")]
    logger.debug("%s：這一次動到 %d 個檔（PNG %d 個），看的是 %s",
                 where, len(made), len(pngs), folder)
    for name in made:
        logger.debug("  產出：%s", name)

    if made and not pngs:
        logger.warn("%s：產了 %d 個檔，但一張 PNG 都沒有。"
                    % (where, len(made)))
    return made


def _no_runs(row):
    """選到的列裡 runs 是空的：這一列一條規則都沒有。回幾件事沒做成。

    那幾張表全在 `plain_table_name` 裡的話**不是問題**，回 0：整列都不上色是
    一種合法的寫法，而那幾張表會併進「不上色」那一次（一樣走上色那一支，只是
    規則給空陣列），所以這一列並沒有被跳過。

    連 `plain_table_name` 都是空的才算**失敗**（回 1）。這是最難自己看出來的
    一種：產物裡那一列看起來好好的（`#`、`pattern`、`variadic_table_name`
    都在），只有 `runs` 和 `plain_table_name` 兩個都是 `[]` —— 多半是這一列
    的表名那一欄本來就空著。`--all-patterns` 下也一樣：這是頁面自己的毛病，
    不是「這一列不是這隻 log 的」。
    """
    no = row.get("no") or "?"
    names = row.get("variadic_table_name") or []
    plain = row.get("plain_table_name") or []

    if plain:
        logger.info("highlight_table #%s：這一列一條規則都沒有，%d 張表全部"
                    "不上色：%s" % (no, len(plain), "、".join(plain)))
        return 0

    logger.error("highlight_table #%s：選到這一列了，但 runs 是空的 —— 沒東西可跑。"
                 % no)
    logger.error("  這一列的「%s」：%s"
                 % (FIELD_NAMES, "、".join(names) if names else "(空的)"))
    logger.error("  有規則的表名會進 runs，沒有規則的會進 plain_table_name"
                 "（照樣出圖，只是不上色）—— 兩個都是空的，表示這一列根本"
                 "沒有表名。")
    logger.error("  看上面「產物裡記著一條毛病」那幾行，或重跑一次 "
                 "get_variadic_tables.py 看它說了什麼。")
    return 1


def run_script(argv, dry_run, what="", watch=None, strict=True, record=None):
    """跑一次。回 0＝好，非 0＝這一次不算數。

    record 給了的話，把這一次產出的檔案路徑填進 record["files"]（`--manifest`
    用的）。沒產出就留空清單，呼叫端照樣看得到「這一張表這一次沒有圖」。

    watch 是要盯的輸出資料夾（給了就前後比一次）。**跑完什麼都沒產出算
    失敗**，就算子行程回 0 也一樣 —— 沒裝 Pillow 的時候它們就是回 0 但一個
    檔也不留，而「跑了 3 次，失敗 0 次」配上空的資料夾是最難查的一種回報。

    strict=False 時「什麼都沒產出」只是 WARN。`--all-patterns` 就是這種情形：
    那是「不要篩，全部跑」的意思，別隻 log 的列本來就產不出東西。
    """
    shown = " ".join(shlex.quote(one) for one in argv)

    if dry_run:
        sys.stdout.write("%s\n" % shown)
        sys.stdout.flush()      # 接到管線裡的時候才不會和 stderr 的訊息錯開
        return 0

    logger.debug("跑：%s", shown)
    before = files_under(watch) if watch else None
    try:
        # 子行程自己會把結果印出來，這裡不接管它的輸出，但 stderr 要留起來
        # —— argparse 的「認不得這個旗標」就印在那裡，而那一句指得出得很準。
        done = subprocess.run(argv, stderr=subprocess.PIPE)
    except OSError as exc:
        logger.error("叫不動 %s：%s" % (argv[1], exc))
        return 1

    stderr = (done.stderr or b"").decode("utf-8", "replace")
    if stderr:
        sys.stderr.write(stderr if stderr.endswith("\n") else stderr + "\n")

    if done.returncode:
        logger.error("這一次回了 %d：%s" % (done.returncode, shown))
        # 舊版的 checkout 最常撞到的就是這一個，而 argparse 的原話不會講「你那一
        # 份太舊」。按旗標名稱認，不按退出碼 —— argparse 回的也是 2。
        if "unrecognized arguments" in stderr:
            logger.error("那一份 %s 認不得這些旗標 —— checkout 太舊。"
                         % os.path.basename(argv[1]))
            logger.error("不上色那一支的命令列入口是 add-log-info-tab 上「log_info："
                         "parsing_VariadicTable 也加上命令列入口」那個 commit "
                         "之後才有的，把那個 branch 更新到最新再跑一次。")
        # 「不上色」那一次是拿 `--rules []` 跟上色那一支講的。舊版把空陣列當成
        # 填錯擋下來，而 argparse 的原話（「陣列是空的，一條規則也沒有」）看
        # 起來像是這一支把規則弄丟了，不像是對面那一份太舊。
        elif "陣列是空的" in stderr:
            logger.error("那一份 %s 不收空的規則陣列 —— checkout 太舊。"
                         % os.path.basename(argv[1]))
            logger.error("在 highlight_table 裡但沒有規則的表，是用 --rules []"
                         " 叫上色那一支「照常輸出、不上色」的，這樣那幾張圖才"
                         "會和同一列其他表的圖放在同一個資料夾。")
            logger.error("把 add-log-info-tab 更新到有「_parse_rules 收空陣列」"
                         "那個 commit 再跑一次。")
        return done.returncode

    if watch is None:
        return 0

    global _MADE
    files = report_output(before, watch, what or os.path.basename(argv[1]))
    made = len(files)
    _MADE += made
    if record is not None:
        record["files"] = files
    if made:
        return 0

    # 子行程說成功，但資料夾裡一個檔也沒多。
    say = logger.error if strict else logger.warn
    say("%s：跑完了，但 %s 裡一個檔也沒多出來。"
        % (what or os.path.basename(argv[1]), watch))

    if not strict:
        # --all-patterns：說一聲就好，不算失敗。
        return 0

    # 理由只講一次。三次都沒產出的時候，同一段話印三遍只是把子行程
    # 自己的訊息擠掉。
    global _SAID_WHY
    if not _SAID_WHY:
        _SAID_WHY = True
        logger.error("子行程自己回的是 0 —— 它把「畫不出來」當成訊息印在上面"
                     "那幾行，不是當成錯誤，所以要看它的輸出才知道發生了什麼。")
        logger.error("常見的兩個原因：沒裝 Pillow（上面會有一句 WARN），或是要"
                     "的標題不在這份 log 裡（子行程會印「跳過（不在指定的"
                     "標題裡）」）。")
    return 1


# ===========================================================================
# 五、log 的資料
# ===========================================================================

def parse_log(log_path):
    """解析一份 log。回 (doc, 錯誤訊息)，其中一個是 None。

    走 `script_utils.pps_log_utils`，**不是** log_info —— 那是 log_info 自己
    也在用的同一支（`export_document._export_entry()` 就是 `parse_file(path)`
    再包一層），所以兩邊拿到的 pattern 一定是同一個值。好處是這一段不需要另外
    那個 branch：--dry-run 和 --show-pattern 在哪裡都跑得起來。
    """
    from script_utils import pps_log_utils

    try:
        return pps_log_utils.parse_file(log_path), None
    except pps_log_utils.PpsLogError as exc:
        return None, str(exc)


def log_pattern(doc):
    """這份 log 的 pattern 那一包。認不出來回空的 dict。

    名字是**哪一個**，這件事要講清楚 —— log 裡那三個值長得很像：

        [Test Fail ]                                  ← 判定
        E27T, PPS2_E27T_RDT - PPS2_E27T_RDT           ← 判定的下一行
        └┬─┘  └──────┬─────┘   └──────┬─────┘
      category   sub_category      **name**

    這裡要的是 name，也就是 ` - `（前後各一個空白）後面那一段。消費端決定
    輸出資料夾用的也是它，所以兩邊一定一致。
    """
    if not doc:
        return {}
    return (doc.get("info") or {}).get("pattern") or {}


def pattern_diagnosis(doc, error):
    """認不出 pattern 的時候，把判斷過程攤出來，回幾行話。"""
    if error:
        return ["這份 log 解析不出來：%s" % error,
                "多半不是 PPS 2.0 的格式，或是檔案被截斷。"]

    line = log_pattern(doc).get("name_line") or ""
    if not line:
        return [
            "log 裡找不到 Pattern Name 那一行。",
            "它在結果區塊 [Test Pass ] / [Test Fail ] 的**下一行**，長這樣：",
            "    E27T, PPS2_E27T_RDT - PPS2_E27T_RDT",
            "log 被截斷、或整個結果區塊沒印出來，就會是這個樣子。",
        ]

    return [
        "找到了那一行，但拆不出名字：%r" % line,
        "格式要是 `<category>, <sub-category> - <pattern name>`，名字是 ` - `"
        "（前後各一個空白）後面那一段。",
    ]


def _compare_artifact(data, name):
    """產物裡 Pattern 那一欄的每一個值，和這份 log 的 name 逐字比一次。"""
    values = []
    for which in ("highlight_table", "normal_table"):
        for row in data.get(which) or []:
            values.append((which, row.get("no") or "?", row.get("pattern") or ""))
    if not values:
        sys.stdout.write("產物裡一列都沒有\n")
        return

    sys.stdout.write("產物裡的 Pattern 那一欄（對不對得上這份 log）：\n")
    for which, no, value in values:
        if not value.strip():
            mark, how = "v", "空格子＝不限，所有 log 都套"
        elif _key(value) != _key(name):
            mark, how = "x", "對不上"
        elif _same_raw(value, name):
            mark, how = "v", "對得上"
        else:
            mark, how = "v", "對得上，但是靠放寬比對才對得上的 —— 建議把那一格重打"
        sys.stdout.write("  [%s] %s #%s %s　%s\n"
                         % (mark, which, no,
                            _codepoints(value) or "(空白)", how))

    if name and not any(_key(v) == _key(name) or not v.strip()
                        for _, _, v in values):
        sys.stdout.write("\n沒有一列對得上。上面那幾行和下面這一行逐字比：\n")
        sys.stdout.write("  log ：%s\n" % _codepoints(name))
        for line in explain_mismatch([{"pattern": v} for _, _, v in values], name):
            sys.stdout.write("  %s\n" % line)


def show_pattern(log_path, data=None):
    """--show-pattern：這份 log 的 pattern 是什麼，以及是從哪一行來的。

    data 給得出來的話（產物讀得開），順便把頁面上那一欄的每一個值和它逐字比
    一次。眼睛看起來一樣、程式說對不上，差的幾乎都是看不見的字元 —— 兩邊都
    印成 U+XXXX 才看得出來。
    """
    doc, error = parse_log(log_path)
    info = log_pattern(doc)

    sys.stdout.write("log         : %s\n" % log_path)
    sys.stdout.write("那一行      : %s\n"
                     % (info.get("name_line") or "(找不到)"))
    sys.stdout.write("category    : %s\n" % (info.get("category") or "(空)"))
    sys.stdout.write("sub_category: %s\n"
                     % (info.get("sub_category") or "(空)"))
    sys.stdout.write("name        : %s   ← 頁面上 Pattern 那一欄要填這個\n"
                     % (info.get("name") or "(空)"))

    name = info.get("name") or ""
    if name and _codepoints(name) != name:
        sys.stdout.write("name 通字    : %s\n" % _codepoints(name))

    if data is not None:
        sys.stdout.write("\n")
        _compare_artifact(data, name)

    if info.get("name"):
        return 0
    sys.stdout.write("\n")
    for one in pattern_diagnosis(doc, error):
        sys.stdout.write("%s\n" % one)
    return 1


# ===========================================================================
# 六、入口
# ===========================================================================

def script_folder(given):
    return given or SCRIPT_DIR or os.path.join(
        _SCRIPTS_ROOT, "log_info", "log_script")


def check_scripts(folder, names, dry_run=False):
    """那幾支腳本在不在。回在的話的完整路徑 dict，不在回 None。

    --dry-run 不在意它們在不在 —— 它只是在規劃要下什麼指令，而「規劃」這件事
    在還沒有另外那個 branch 的時候最有用。所以那時候只喊一聲就照常往下走。
    """
    missing = [name for name in names.values()
               if not os.path.isfile(os.path.join(folder, name))]

    if missing:
        say = logger.warn if dry_run else logger.error
        if not os.path.isdir(folder):
            say("找不到腳本資料夾：%s" % folder)
        else:
            say("%s 裡找不到：%s" % (folder, "、".join(missing)))
        say("那兩支腳本在 add-log-info-tab 那個 branch 上，現在這個 branch "
            "沒有它們。")
        say("切過去，或用 --script-dir 指到有它們的地方。")
        if not dry_run:
            return None
        logger.warn("--dry-run：照樣把打算下的指令印出來，路徑是推出來的。")

    found = dict((key, os.path.join(folder, name))
                 for key, name in names.items())

    # 早一點擋：舊版的 parsing_VariadicTable.py 根本沒有命令列入口，直接跑的
    # 話它連 sys.path 都不會自己接，回的是一個和真正原因無關的
    # ModuleNotFoundError。與其讓使用者去追那個，不如先把檔案看一眼。
    for key, full in sorted(found.items()):
        if not os.path.isfile(full):
            continue
        try:
            with io.open(full, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError as exc:
            logger.warn("讀不開 %s：%s（繼續）" % (full, exc))
            continue
        if "__main__" in text:
            continue
        logger.error("%s 沒有命令列入口 —— 那一份 checkout 太舊。"
                     % os.path.basename(full))
        logger.error("這一支是用子行程叫它們的，兩支都要有 `__main__`。"
                     "parsing_VariadicTable.py 的入口是 add-log-info-tab 上"
                     "「log_info：parsing_VariadicTable 也加上命令列入口」"
                     "那個 commit 之後才有的。")
        logger.error("把那個 branch 更新到最新再跑一次。")
        if not dry_run:
            return None

    return found


def main():
    parser = argparse.ArgumentParser(
        description="拿 get_variadic_tables.py 的產物去跑那兩支 Variadic "
                    "Table 腳本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""例：
  %(prog)s --list
  %(prog)s --log run.log --dry-run
  %(prog)s --log run.log
  %(prog)s --log run.log --only highlight --all-patterns
""")
    parser.add_argument("--log", help="要處理的 log 檔（--list 以外都要）")
    parser.add_argument("--json", help="產物在哪（預設看設定區的 INPUT_JSON）")
    parser.add_argument("--only", choices=("both", "normal", "highlight"),
                        default="both",
                        help="只跑其中一支（預設 %(default)s）")
    parser.add_argument("--pattern",
                        help="拿這個名字去比對 Pattern 那一欄，不去問 log")
    parser.add_argument("--all-patterns", action="store_true",
                        help="不照 Pattern 挑列，整份都跑")
    parser.add_argument("--manifest", metavar="檔案",
                        help="把「哪一張表產出了哪幾個檔」寫成一份 JSON（照頁面"
                             "順序）。這時不上色那幾張會一張一次地跑，差集才"
                             "對得起來")
    parser.add_argument("--dry-run", action="store_true",
                        help="只印出會跑什麼，不真的跑")
    parser.add_argument("--list", action="store_true",
                        help="把產物裡有什麼攤出來就結束（不需要 --log）")
    parser.add_argument("--show-pattern", action="store_true",
                        help="只看這份 log 的 pattern 是什麼、從哪一行來的"
                             "（不需要產物，也不需要那兩支腳本）")
    parser.add_argument("--source-path", metavar="資料夾",
                        help="log 的根目錄（預設是 log 所在的資料夾）")
    parser.add_argument("--script-dir", metavar="資料夾",
                        help="那兩支腳本在哪（預設看設定區的 SCRIPT_DIR）")
    parser.add_argument("--png-only", action="store_true",
                        help="轉給上色那一支：只產 PNG")
    parser.add_argument("--match-mode", choices=("contains", "equals"),
                        help="轉給上色那一支：關鍵字是「含有」還是「一字不差」")
    parser.add_argument("--match-case", action="store_true",
                        help="轉給上色那一支：比對時分大小寫")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（走 stderr）")
    args = parser.parse_args()

    if args.verbose:
        logger.set_verbose(True)
    args.python = PYTHON or sys.executable

    if args.show_pattern:
        if not args.log:
            logger.error("--show-pattern 要給 --log")
            return 2
        if not os.path.isfile(args.log):
            logger.error("log 檔案不存在：%s" % args.log)
            return 2
        # 產物讀不開也沒關係 —— --show-pattern 本來就是要能在什麼都
        # 沒有的時候跟得起來的。讀得開就多比一段。
        quiet = os.path.isfile(artifact_path(args.json))
        return show_pattern(os.path.abspath(args.log),
                            load_artifact(artifact_path(args.json))
                            if quiet else None)

    path = artifact_path(args.json)
    data = load_artifact(path)
    if data is None:
        return 2
    logger.info("產物     : %s" % path)
    logger.info("來源     : %s" % describe(data))

    # 產物自己記著的毛病。不擋 —— 那一份裡解得開的部分照樣能跑 —— 但要講。
    for one in data.get("problems") or []:
        logger.warn("產物裡記著一條毛病：%s" % one)
    if data.get("problems"):
        logger.warn("那一份不完整，下面跑的是解得開的那部分。")

    if args.list:
        show(data)
        return 0

    if not args.log:
        logger.error("要給 --log（只想看產物裡有什麼就用 --list）")
        return 2
    if not os.path.isfile(args.log):
        logger.error("log 檔案不存在：%s" % args.log)
        return 2

    log_path = os.path.abspath(args.log)

    want = {}
    if args.only in ("both", "highlight"):
        want["highlight"] = HIGHLIGHT_SCRIPT
    if args.only in ("both", "normal"):
        want["normal"] = NORMAL_SCRIPT
    scripts = check_scripts(script_folder(args.script_dir), want, args.dry_run)
    if scripts is None:
        return 2

    # pattern 走 pps_log_utils，它和 script_utils 一起在這個 branch 上，所以
    # 這一段在哪裡都跑得起來 —— 挑列不必先有另外那個 branch。
    pattern = args.pattern
    alternates = []

    if pattern is None and not args.all_patterns:
        doc, error = parse_log(log_path)
        info = log_pattern(doc)
        pattern = info.get("name") or ""
        # category 和 sub_category 一起印：頁面上那一欄填錯成這兩個的哪一個，
        # 是最可能的失敗原因，三個都擺出來最省事。
        logger.info("pattern  : %s（category=%s, sub_category=%s）"
                    % (pattern or "(認不出來)",
                       info.get("category") or "(空)",
                       info.get("sub_category") or "(空)"))
        alternates = [("category", info.get("category")),
                      ("sub-category", info.get("sub_category"))]

        if not pattern:
            logger.warn("認不出這份 log 的 pattern：")
            for one in pattern_diagnosis(doc, error):
                logger.warn("  %s" % one)
            logger.warn("接下來只有 Pattern 那一欄空白的列會被選到。要整份都"
                        "跑就加 --all-patterns，或用 --pattern 自己指定。"
                        "細節看 --show-pattern。")

    # 輸出落在 **log 旁邊**的 output/ 裡（消費端的規則：那兩支算的是
    # `os.path.dirname(os.path.abspath(log_path))`）。盯整棵樹，不自己推裡面
    # 的層次 —— 推錯了比不推更糟。
    #
    # **不要拿 --source-path 當這裡的根。** 那個旗標只影響消費端怎麼解析 log
    # （它是 log 的根目錄），不影響輸出位置。以前這裡寫成
    # `args.source_path or dirname(log_path)`，於是只要給了 --source-path，
    # 盯的就是一個永遠不會有東西的資料夾 —— 圖明明產出來了，這一支卻報
    # 「跑完了，但一個檔也沒多出來」並回 1。
    watch = os.path.join(os.path.dirname(log_path), "output")
    logger.debug("輸出看這裡：%s", watch)
    if args.source_path and os.path.abspath(args.source_path) != \
            os.path.dirname(log_path):
        logger.debug("--source-path 是 %s，但輸出還是落在 log 旁邊 —— 那個旗標"
                     "只影響消費端怎麼解析 log", args.source_path)

    # 沒裝 Pillow 的時候那兩支腳本**退出碼是 0**，訊息只印在 stdout，一張
    # 圖也不留 —— 不先問的話這一支會跟著報「跑了 N 次，失敗 0 次」。
    if not args.dry_run:
        ok, detail = have_pillow(args.python)
        if ok:
            logger.debug("Pillow %s（%s）", detail, args.python)
        else:
            logger.warn("要跑的那個 Python 沒有 Pillow，畫不出 PNG：%s" % detail)
            logger.warn("裝在**這一個** Python 裡：%s -m pip install pillow"
                        % args.python)
            logger.warn("那兩支腳本畫不出來的時候退出碼是 0，所以下面每一次會另外"
                        "檢查資料夾裡是不是真的多了檔案。")

    ran = 0
    failures = 0
    # 「一次都沒跑」的時候要交代的帳：哪一張表、選到幾列、找到幾件事。
    tally = []
    # --manifest 的收集桶。None＝不收（也就不會改變「一次跑一整份清單」的行為）。
    entries = [] if args.manifest else None

    if "highlight" in scripts:
        rows = rows_for(data.get("highlight_table") or [], "highlight_table",
                        pattern, args.all_patterns, alternates)
        work = 0
        for row in rows:
            runs = row.get("runs") or []
            if not runs:
                # 選到了卻無事可做。以前這一列是静悄悄的 —— 兩層迴圈裡內層
                # 跑零次，外面看起來和「沒選到這一列」一模一樣。現在「整列
                # 都不上色」是合法的，所以要分情形，見 _no_runs。
                failures += _no_runs(row)
                continue
            for one in runs:
                work += 1
                ran += 1
                logger.info("上色     : #%s %s（%d 條規則）"
                            % (row.get("no") or "?", one["title_filter"],
                               len(one["rules"])))
                record = _entry(data, "highlight_table", row,
                                one["title_filter"], True, "上色") \
                    if entries is not None else None
                if run_script(highlight_argv(scripts["highlight"],
                                             log_path, one, args),
                              args.dry_run,
                              what="上色 %s" % one["title_filter"],
                              watch=watch, strict=not args.all_patterns,
                              record=record):
                    failures += 1
                if record is not None:
                    entries.append(record)

        # 沒有規則的那幾張：一次跑完，一樣走這一支（規則給空陣列），所以圖
        # 和同一列其他表的圖落在同一個資料夾裡。
        #
        # --manifest 的時候改成**一張一次**：要認得出哪一個檔是哪一張表，只能
        # 靠「跑之前、跑之後」的差集，而一次跑好幾張的話那個差集是混在一起的。
        # 代價是多開幾次子行程（一次大約十分之一秒，log 重解一遍）。
        plain_rows = [(row, name) for row in rows
                      for name in (row.get("plain_table_name") or [])]
        plain = titles_of(rows, "plain_table_name")
        if plain:
            batches = ([[one] for one in plain_rows] if entries is not None
                       else [plain_rows])
            for batch in batches:
                titles = [name for _row, name in batch]
                ran += 1
                logger.info("不上色   : %d 張表（在 highlight_table 裡，沒有"
                            "規則）：%s" % (len(titles), "、".join(titles)))
                record = _entry(data, "highlight_table", batch[0][0],
                                titles[0], False, "不上色") \
                    if entries is not None else None
                if run_script(plain_argv(scripts["highlight"], log_path,
                                         titles, args),
                              args.dry_run, what="不上色（highlight_table）",
                              watch=watch, strict=not args.all_patterns,
                              record=record):
                    failures += 1
                if record is not None:
                    entries.append(record)

        tally.append(("highlight_table",
                      len(data.get("highlight_table") or []), len(rows),
                      "%d 個 runs、%d 張不上色" % (work, len(plain))))

    if "normal" in scripts:
        rows = rows_for(data.get("normal_table") or [], "normal_table",
                        pattern, args.all_patterns, alternates)
        titles = titles_of(rows)
        if rows and not titles:
            logger.error("normal_table：選到 %d 列，但這幾列的「%s」全是空的 —— "
                         "沒有表名就沒東西可跑。" % (len(rows), FIELD_NAMES))
            for row in rows:
                logger.error("  #%s pattern=%r" % (row.get("no") or "?",
                                                   row.get("pattern") or ""))
            failures += 1
        elif titles:
            # --manifest 的時候一張一次，理由同上面那一段。
            lowered = set()
            jobs = []
            for row in rows:
                for name in row.get("variadic_table_name") or []:
                    if name.lower() in lowered:
                        continue
                    lowered.add(name.lower())
                    jobs.append((row, name))

            batches = ([[one] for one in jobs] if entries is not None
                       else [jobs])
            for batch in batches:
                names = [name for _row, name in batch]
                ran += 1
                logger.info("不上色   : %d 張表：%s"
                            % (len(names), "、".join(names)))
                record = _entry(data, "normal_table", batch[0][0], names[0],
                                False, "不上色") \
                    if entries is not None else None
                if run_script(normal_argv(scripts["normal"], log_path, names,
                                          args),
                              args.dry_run, what="不上色", watch=watch,
                              strict=not args.all_patterns, record=record):
                    failures += 1
                if record is not None:
                    entries.append(record)
        tally.append(("normal_table",
                      len(data.get("normal_table") or []), len(rows),
                      "%d 張表" % len(titles)))

    if not ran:
        logger.error("一次都沒跑 —— 這份產物裡沒有這隻 log 要做的事。")
        logger.error("這一輪到底看到什麼：")
        for which, total, picked, work in tally:
            logger.error("  %s：產物裡 %d 列，選到 %d 列，找到 %s"
                         % (which, total, picked, work))
        for which in ("highlight_table", "normal_table"):
            if which not in [one[0] for one in tally]:
                logger.error("  %s：這一輪沒看（--only %s）"
                             % (which, args.only))
        if not args.all_patterns:
            logger.error("Pattern 不是「適用於哪一隻 log」的意思的話，加"
                         " --all-patterns 把那個篩選關掉再試一次。")
        logger.error("想看產物裡到底有什麼就跑：--list")
        return 2

    if entries is not None:
        # 寫不出清單算一件事沒做成：呼叫端（host 模式那一支）就是靠它決定要上傳
        # 哪幾個檔、照什麼順序，沒有它等於這一次白跑。
        failures += write_manifest(os.path.abspath(args.manifest), data,
                                   log_path, watch, entries, args.dry_run)

    # 「沒做成」而不是「失敗」：裡面有一種是根本沒跑到的（選到了卻無事可做的
    # 列），算成「失敗 N 次」會和前面的「跑了 N 次」對不起來。
    logger.info("跑了 %d 次，產出 %d 個檔，%d 件事沒做成"
                % (ran, _MADE, failures))

    # 單一一次沒產出在 `--all-patterns` 下只是 WARN，但全部加起來還是零個檔的
    # 話，這一輪就是白跑的 —— 不該回 0。
    if not args.dry_run and ran and not _MADE and not failures:
        logger.error("跑了 %d 次，但 %s 裡一個檔也沒多出來。" % (ran, watch))
        return 1

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
