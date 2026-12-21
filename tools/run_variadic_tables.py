#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_variadic_tables —— 拿 get_variadic_tables 的產物去跑那兩支腳本。

`get_variadic_tables.py` 產的 JSON **不能整份餵給消費端**：上色那一支的
`--rules` 要的是「最外層就是一個陣列」的規則清單，而那份 JSON 是一個 dict，
外面還包了三層（表 → 列 → runs）。這一支就是中間那段膠水 —— 把每一層拆開，
照順序去叫那兩支腳本。

    variadic_tables.json
      ├─ normal_table[]       → parsing_VariadicTable.py           （不上色）
      │    └─ variadic_table_name[] → 合起來當 --title
      └─ highlight_table[]
           └─ runs[]          → parsing_VariadicTable_Highlight.py （上色）
                ├─ title_filter → --title
                └─ rules        → --rules

## 一個 run 就是跑一次

上色那一支的 `--rules` 是**全域**的：每一條規則自己拿欄位標題去各張表的表頭
找，找不到就跳過那一條。所以「兩張表都有 Result 欄、但要塗不同顏色」一次跑不
出來 —— 得一張表跑一次。`runs` 已經照表分好組了，這一支就照著一個一個跑。

不上色那一支相反：它沒有規則，而 `--title` 收的是逗號隔開的多個標題，所以整份
`normal_table` 合起來**跑一次**就夠。分開跑反而更糟 —— 同一個標題第二次出現會
被加上 `_2` 這種序號，變成一堆看起來很像但其實重複的檔案。

## 兩支的叫法不一樣，因為它們的入口不一樣

  上色    `parsing_VariadicTable_Highlight.py` 有命令列（`--log`、`--rules`、
          `--title`…），所以這一支開一個子行程去跑它。這樣一次跑爆掉不會拖累
          後面幾次，全域設定（`--png-only` 之類）也不會從這一次漏到下一次，而且
          `--dry-run` 印出來的那一行可以直接貼到終端機。
  不上色  `parsing_VariadicTable.py` **沒有命令列** —— 整支只有一個
          `run(inputs)`，沒有 argparse 也沒有 `__main__`，它本來就是給畫面那邊
          呼叫的。所以這一支用 import 的，自己組一份和畫面一樣形狀的 `inputs`
          再呼叫 `run()`。

## Pattern 那一欄怎麼用（這是一個假設）

頁面上的 `Pattern` 被當成「這一列適用於哪一隻 log」，所以預設**只跑 Pattern 和
這份 log 對得上的列**（大小寫不計；格子空白＝所有 log 都套）。log 自己的
pattern 名稱是跟 `log_info/export_document.py` 問出來的 —— 和消費端決定輸出
資料夾用的是同一個值。

猜錯的話用 `--all-patterns` 把這個篩選整個關掉，一列都不會被濾掉；或是用
`--pattern` 直接指定要比對的名字。一列都對不上的時候會把兩邊的值都印出來，
不會默默什麼都不做。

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


# ===========================================================================
# 二、挑出這份 log 該套的列
# ===========================================================================

def rows_for(rows, where, pattern, all_patterns):
    """照 Pattern 挑列。--all-patterns 就整個不挑。

    格子空白＝不限，所有 log 都套 —— 產物那邊本來就允許 Pattern 是空的
    （只有 `#` 空了才算錯），空的最合理的意思就是「沒有限制」。
    """
    rows = list(rows)
    if all_patterns:
        return rows

    wanted = (pattern or "").strip().lower()
    out = []
    for row in rows:
        this = (row.get("pattern") or "").strip()
        if not this or this.lower() == wanted:
            out.append(row)

    skipped = len(rows) - len(out)
    if skipped:
        logger.info("%s：%d 列裡有 %d 列的 Pattern 和 %r 對不上，跳過"
                    % (where, len(rows), skipped, pattern))

    if rows and not out:
        logger.error("%s 的 %d 列裡沒有一列的 Pattern 對得上這份 log 的 %r。"
                     % (where, len(rows), pattern))
        logger.error("頁面上寫的是：%s"
                     % "、".join(sorted(set((row.get("pattern") or "(空白)")
                                            for row in rows))))
        # 「那加 --all-patterns」這句留到最後再講 —— 兩張表都沒對上的時候
        # 這裡會跑兩次，同一句講兩遍只是噪音。
    return out


# ===========================================================================
# 三、上色那一支：開子行程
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


def run_highlight(argv, dry_run):
    """跑一次。回 0＝好，非 0＝這一次不算數。"""
    shown = " ".join(shlex.quote(one) for one in argv)

    if dry_run:
        sys.stdout.write("%s\n" % shown)
        sys.stdout.flush()      # 接到管線裡的時候才不會和 stderr 的訊息錯開
        return 0

    logger.debug("跑：%s", shown)
    try:
        # 子行程自己會把結果印出來，這裡不接管它的輸出。
        done = subprocess.run(argv)
    except OSError as exc:
        logger.error("叫不動 %s：%s" % (argv[1], exc))
        return 1

    if done.returncode:
        logger.error("這一次回了 %d：%s" % (done.returncode, shown))
    return done.returncode


# ===========================================================================
# 四、不上色那一支：import 進來呼叫 run()
# ===========================================================================

def normal_titles(rows):
    """整份 normal_table 的表名合起來，去掉重複，順序照頁面上的。"""
    out = []
    seen = set()
    for row in rows:
        for name in row.get("variadic_table_name") or []:
            if name.lower() in seen:
                continue
            seen.add(name.lower())
            out.append(name)
    return out


def load_module(script):
    """import 那支腳本。

    `log_script` 那個資料夾裡沒有 `__init__.py`，所以是把資料夾本身放進
    sys.path、當一般模組 import，不是當套件。
    """
    folder = os.path.dirname(os.path.abspath(script))
    if folder not in sys.path:
        sys.path.insert(0, folder)
    return __import__(os.path.splitext(os.path.basename(script))[0])


def normal_inputs(script, document, log_path, titles):
    """組一份和畫面那邊傳進去同形狀的 inputs。

    鍵名和上色那一支的 `_standalone_inputs()` 一樣 —— 兩支腳本吃的是同一個
    形狀。`jira` 和 `gitlab` 給 None：這兩支都不用那兩個服務，給 None 就不會去
    碰使用者的設定檔，命令列上跑不該需要誰的 token。
    """
    name = os.path.splitext(os.path.basename(script))[0]
    return {
        "log":            document["logs"][0],
        "log_path":       log_path,
        "source_path":    document["source_path"],
        "jira":           None,
        "gitlab":         None,
        "script_name":    name,
        "script_relpath": name,
        "script_path":    os.path.abspath(script),
        # 畫面上那個輸入框的值。這一支就是靠它決定要處理哪幾張表。
        "argument":       ",".join(titles),
    }


def run_normal(script, document, log_path, titles, dry_run):
    """跑不上色那一支。回 0＝好，非 0＝這一次不算數。"""
    if dry_run:
        sys.stdout.write(
            "# %s 沒有命令列，這一支會 import 它並呼叫：\n"
            "#   run({..., \"argument\": %s})\n"
            % (os.path.basename(script), shlex.quote(",".join(titles))))
        sys.stdout.flush()
        return 0

    try:
        module = load_module(script)
    except ImportError as exc:
        logger.error("import 不到 %s：%s" % (script, exc))
        return 1

    inputs = normal_inputs(script, document, log_path, titles)
    try:
        sys.stdout.write("%s\n" % module.run(inputs))
    except Exception as exc:                        # noqa: BLE001
        # run() 自己把「畫不出來」這種事回成字串，所以跑到這裡的是真的沒料到
        # 的例外。印出來比讓它一路炸上去有用 —— 後面還有別的要跑。
        logger.error("%s 的 run() 爆了：%s: %s"
                     % (os.path.basename(script), type(exc).__name__, exc))
        if logger.is_verbose():
            raise
        return 1
    return 0


# ===========================================================================
# 五、log 的資料
# ===========================================================================

def build_document(log_path, source_path):
    """跟 log_info 問這份 log 的資料（裡面有 pattern 名稱）。"""
    from log_info import export_document

    document, _ok, _failed = export_document.build_document(
        [log_path], source_path)
    return document


def log_pattern(document):
    """這份 log 是哪一隻 pattern。認不出來回空字串。"""
    entries = document.get("logs") or []
    if not entries:
        return ""
    entry = entries[0]
    if not entry.get("parsed"):
        return ""
    return ((entry.get("info") or {}).get("pattern") or {}).get("name") or ""


# ===========================================================================
# 六、入口
# ===========================================================================

def script_folder(given):
    return given or SCRIPT_DIR or os.path.join(
        _SCRIPTS_ROOT, "log_info", "log_script")


def check_scripts(folder, names):
    """那幾支腳本在不在。回在的話的完整路徑 dict，不在回 None。"""
    if not os.path.isdir(folder):
        logger.error("找不到腳本資料夾：%s" % folder)
        logger.error("那兩支腳本在 add-log-info-tab 那個 branch 上，現在這個"
                     " branch 沒有它們。")
        logger.error("切過去，或用 --script-dir 指到有它們的地方。")
        return None

    out = {}
    for key, name in names.items():
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            logger.error("%s 裡找不到 %s" % (folder, name))
            return None
        out[key] = path
    return out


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
    parser.add_argument("--dry-run", action="store_true",
                        help="只印出會跑什麼，不真的跑")
    parser.add_argument("--list", action="store_true",
                        help="把產物裡有什麼攤出來就結束（不需要 --log）")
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
    source_path = args.source_path or os.path.dirname(log_path)

    want = {}
    if args.only in ("both", "highlight"):
        want["highlight"] = HIGHLIGHT_SCRIPT
    if args.only in ("both", "normal"):
        want["normal"] = NORMAL_SCRIPT
    scripts = check_scripts(script_folder(args.script_dir), want)
    if scripts is None:
        return 2

    # log 的資料。只有兩種情況需要：不上色那一支要用它組 inputs，還有要照
    # Pattern 挑列而又沒有用 --pattern 指定名字的時候。
    need_document = ("normal" in scripts
                     or not (args.all_patterns or args.pattern))
    document = None
    pattern = args.pattern

    if need_document:
        try:
            document = build_document(log_path, source_path)
        except ImportError as exc:
            logger.error("import 不到 log_info：%s" % exc)
            logger.error("那個套件也在 add-log-info-tab 那個 branch 上。")
            if not args.dry_run:
                return 2
            logger.warn("--dry-run：先當成 --all-patterns 把預覽印出來。")
            args.all_patterns = True
        else:
            if not (document.get("logs") or []):
                logger.error("log_info 讀不出這份 log 的資料：%s" % log_path)
                return 2
            if pattern is None:
                pattern = log_pattern(document)
                logger.info("pattern  : %s" % (pattern or "(認不出來)"))

    ran = 0
    failures = 0

    if "highlight" in scripts:
        rows = rows_for(data.get("highlight_table") or [], "highlight_table",
                        pattern, args.all_patterns)
        for row in rows:
            for one in row.get("runs") or []:
                ran += 1
                logger.info("上色     : #%s %s（%d 條規則）"
                            % (row.get("no") or "?", one["title_filter"],
                               len(one["rules"])))
                if run_highlight(highlight_argv(scripts["highlight"],
                                                log_path, one, args),
                                 args.dry_run):
                    failures += 1

    if "normal" in scripts:
        rows = rows_for(data.get("normal_table") or [], "normal_table",
                        pattern, args.all_patterns)
        titles = normal_titles(rows)
        if rows and not titles:
            logger.warn("normal_table 這幾列裡一個表名都沒有，沒東西可跑")
        elif titles:
            ran += 1
            logger.info("不上色   : %d 張表：%s"
                        % (len(titles), "、".join(titles)))
            if run_normal(scripts["normal"], document, log_path, titles,
                          args.dry_run):
                failures += 1

    if not ran:
        logger.error("一次都沒跑 —— 這份產物裡沒有這隻 log 要做的事。")
        if not args.all_patterns:
            logger.error("Pattern 不是「適用於哪一隻 log」的意思的話，加"
                         " --all-patterns 把那個篩選關掉再試一次。")
        return 2

    logger.info("跑了 %d 次，失敗 %d 次" % (ran, failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
